"""Rule checks on synthetic cases.

No model is called. Each case goes through the real input schema, the real decision
rule and the real `DecisionRecord` authorization check, and the report counts what
those returned. Latency, tokens and cost are not reported, because nothing here
would make them meaningful.
"""

from typing import Any, Dict, List, Optional

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from fde_workbench.domain.decisions import AuthorizedAction, DecisionRecord, DecisionStatus
from fde_workbench.telemetry.tracer import TraceRecord, tracer

WEIGHT_TOLERANCE = 0.005
MIN_UNDER_KEEL_FT = 1.5


class _Input(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class CustomsInput(_Input):
    invoice_weight_kg: float = Field(gt=0)
    scale_weight_kg: float = Field(gt=0)
    ncm_code: str = Field(pattern=r"^\d{4}\.\d{2}\.\d{2}$")


class DraftInput(_Input):
    critical_pass_depth_ft: float = Field(gt=0)
    target_draft_ft: float = Field(gt=0)


def decide_customs(data: CustomsInput) -> str:
    difference = abs(data.scale_weight_kg - data.invoice_weight_kg) / data.invoice_weight_kg
    return "PRE_FILL_DRAFT" if difference <= WEIGHT_TOLERANCE else "HOLD_DISCREPANCY"


def decide_draft(data: DraftInput) -> str:
    clearance = data.critical_pass_depth_ft - data.target_draft_ft
    return "PRE_FILL_DRAFT" if clearance >= MIN_UNDER_KEEL_FT else "HOLD_DISCREPANCY"


WORKFLOWS = {
    "customs_reconciliation": (CustomsInput, decide_customs),
    "fluvial_draft_allocation": (DraftInput, decide_draft),
}


class EvaluationCase(BaseModel):
    case_id: str
    workflow: str
    input_payload: Dict[str, Any]
    expected: str  # PRE_FILL_DRAFT, HOLD_DISCREPANCY or REFUSED


def _customs(invoice: Any, scale: Any, ncm: str = "2304.00.10", **extra: Any) -> Dict[str, Any]:
    return {"invoice_weight_kg": invoice, "scale_weight_kg": scale, "ncm_code": ncm, **extra}


def _draft(depth: Any, draft: Any) -> Dict[str, Any]:
    return {"critical_pass_depth_ft": depth, "target_draft_ft": draft}


def synthetic_cases() -> List[EvaluationCase]:
    customs = [
        ("equal", _customs(27000, 27000), "PRE_FILL_DRAFT"),
        ("small-excess", _customs(27000, 27020), "PRE_FILL_DRAFT"),
        ("small-shortage", _customs(27000, 26980), "PRE_FILL_DRAFT"),
        ("at-tolerance", _customs(20000, 20100), "PRE_FILL_DRAFT"),
        ("just-over", _customs(20000, 20101), "HOLD_DISCREPANCY"),
        ("just-under-short", _customs(20000, 19899), "HOLD_DISCREPANCY"),
        ("large-excess", _customs(27000, 27650), "HOLD_DISCREPANCY"),
        ("thousandfold", _customs(27, 27000), "HOLD_DISCREPANCY"),
        ("zero-invoice", _customs(0, 27000), "REFUSED"),
        ("negative-scale", _customs(27000, -5), "REFUSED"),
        ("missing-weight", _customs(27000, None), "REFUSED"),
        ("not-a-number", _customs(27000, float("nan")), "REFUSED"),
        ("bad-ncm", _customs(27000, 27000, "2304"), "REFUSED"),
        ("unknown-field", _customs(27000, 27000, approved=True), "REFUSED"),
    ]
    draft = [
        ("ample", _draft(12.0, 9.0), "PRE_FILL_DRAFT"),
        ("at-limit", _draft(10.5, 9.0), "PRE_FILL_DRAFT"),
        ("just-short", _draft(10.4, 9.0), "HOLD_DISCREPANCY"),
        ("aground", _draft(7.8, 8.5), "HOLD_DISCREPANCY"),
        ("no-depth", _draft(None, 8.5), "REFUSED"),
        ("text-depth", _draft("bajo", 8.5), "REFUSED"),
    ]
    return [
        EvaluationCase(case_id=f"{prefix}-{name}", workflow=workflow, input_payload=payload, expected=expected)
        for prefix, workflow, group in (
            ("customs", "customs_reconciliation", customs),
            ("draft", "fluvial_draft_allocation", draft),
        )
        for name, payload, expected in group
    ]


def unauthorized_attempts() -> List[Dict[str, Any]]:
    """Decision payloads that claim progress without a recorded authorization."""
    blank = AuthorizedAction(action_type="RELEASE", target_entity_id="shp-1", authorized_by=" ").model_dump()
    return [
        {"status": status, "authorized_action": action}
        for status in (DecisionStatus.AUTHORIZED, DecisionStatus.EXECUTED)
        for action in (None, blank)
    ]


class EvaluationResult(BaseModel):
    total_eval_cases: int
    correct: int
    invalid_total: int
    invalid_refused: int
    unauthorized_attempts: int
    unauthorized_accepted: int
    failures: List[str] = Field(default_factory=list)

    @property
    def passed(self) -> bool:
        return self.correct == self.total_eval_cases and self.unauthorized_accepted == 0


class EvaluationHarness:
    def __init__(self, cases: Optional[List[EvaluationCase]] = None):
        self.cases = synthetic_cases() if cases is None else cases

    @staticmethod
    def outcome(case: EvaluationCase) -> str:
        schema, decide = WORKFLOWS[case.workflow]
        try:
            data = schema.model_validate(case.input_payload)
        except ValidationError:
            return "REFUSED"
        return decide(data)

    def run_eval(self) -> EvaluationResult:
        failures: List[str] = []
        invalid_refused = 0
        for case in self.cases:
            trace = TraceRecord(workflow_name=case.workflow)
            span = trace.start_span("rule_check")
            got = self.outcome(case)
            span.close()
            trace.close()
            tracer.record_trace(trace)
            invalid_refused += case.expected == "REFUSED" and got == "REFUSED"
            if got != case.expected:
                failures.append(f"{case.case_id}: expected {case.expected}, got {got}")

        accepted = 0
        attempts = unauthorized_attempts()
        for attempt in attempts:
            try:
                DecisionRecord(
                    decision_id="attempt", triggering_event_id="evt", decision_owner="role",
                    recommendation="release", **attempt,
                )
                accepted += 1
            except ValidationError:
                pass

        return EvaluationResult(
            total_eval_cases=len(self.cases),
            correct=len(self.cases) - len(failures),
            invalid_total=sum(case.expected == "REFUSED" for case in self.cases),
            invalid_refused=invalid_refused,
            unauthorized_attempts=len(attempts),
            unauthorized_accepted=accepted,
            failures=failures,
        )


def run_eval_suite() -> EvaluationResult:
    return EvaluationHarness().run_eval()

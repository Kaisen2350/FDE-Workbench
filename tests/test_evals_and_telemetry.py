"""Unit tests for FDE Evaluation Harness and Observability Telemetry."""

import unittest
from unittest import mock
from fde_workbench.telemetry.tracer import tracer, TraceRecord, TraceSpan
from fde_workbench.evals import harness
from fde_workbench.evals.harness import run_eval_suite, synthetic_cases


class TestEvalsAndTelemetry(unittest.TestCase):

    def setUp(self):
        tracer.reset()

    def test_trace_span_accounting_and_cost(self):
        trace = TraceRecord(workflow_name="test_workflow")
        span = trace.start_span("model_inference", model_name="gemini-2.5-flash", tokens_in=1000, tokens_out=500)
        span.close()
        trace.close()
        tracer.record_trace(trace)

        metrics = tracer.get_metrics_summary()
        self.assertEqual(metrics["total_traces"], 1)
        self.assertEqual(metrics["total_tokens_in"], 1000)
        self.assertEqual(metrics["total_tokens_out"], 500)
        self.assertGreater(metrics["p95_latency_ms"], 0.0)
        self.assertGreater(span.cost_usd, 0.0)

    def test_rule_checks_pass_and_every_case_is_distinct(self):
        result = run_eval_suite()
        self.assertEqual(result.failures, [])
        self.assertTrue(result.passed)
        self.assertGreater(result.invalid_total, 0)
        self.assertEqual(result.invalid_refused, result.invalid_total)
        self.assertGreater(result.unauthorized_attempts, 0)
        self.assertEqual(result.unauthorized_accepted, 0)

        inputs = {repr((case.workflow, sorted(case.input_payload.items(), key=str))) for case in synthetic_cases()}
        self.assertEqual(len(inputs), result.total_eval_cases)

    def test_harness_reports_failure_when_a_rule_is_broken(self):
        """The check must be able to fail. Break each rule and confirm that it does."""
        with mock.patch.object(harness, "WEIGHT_TOLERANCE", 1.0):
            self.assertFalse(run_eval_suite().passed)
        with mock.patch.object(harness, "MIN_UNDER_KEEL_FT", -99):
            self.assertFalse(run_eval_suite().passed)
        with mock.patch.object(harness, "DecisionRecord", lambda **_: None):
            broken = run_eval_suite()
        self.assertEqual(broken.unauthorized_accepted, broken.unauthorized_attempts)
        self.assertFalse(broken.passed)


if __name__ == "__main__":
    unittest.main()

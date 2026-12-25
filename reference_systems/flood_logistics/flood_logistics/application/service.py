"""Runs commands: checks the role, applies the rules, stores and audits in one transaction."""

import logging
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Dict, FrozenSet, List, NamedTuple, Optional

from pydantic import ValidationError

from flood_logistics.application import handlers, synthetic_gate
from flood_logistics.application.commands import NEEDS_BASE, OFFLINE, PAYLOADS, SUBJECTS, Operation
from flood_logistics.domain.errors import DomainError, NotAuthorized
from flood_logistics.domain.policies import Policy
from flood_logistics.domain.roles import Role, allowed
from flood_logistics.infrastructure import audit
from flood_logistics.infrastructure.database import Database
from flood_logistics.infrastructure.repository import Repository

log = logging.getLogger(__name__)


class Actor(NamedTuple):
    username: str
    roles: FrozenSet[Role]


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


PROBLEMS = {"missing": "falta este dato", "extra_forbidden": "dato no permitido", "enum": "opción no válida",
            "greater_than": "debe ser mayor que cero", "greater_than_equal": "no puede ser negativo",
            "string_too_long": "es demasiado largo", "too_long": "tiene demasiados elementos",
            "string_pattern_mismatch": "tiene caracteres no permitidos"}


def readable(error: ValidationError) -> str:
    # The offending value is left out on purpose: it may be personal data. So is an unknown field's name.
    return "; ".join(
        f"{'.'.join(map(str, e['loc'])) or 'datos'}: "
        + (e["msg"].removeprefix("Value error, ") if e["type"] == "value_error" else PROBLEMS.get(e["type"], "valor no válido"))
        if e["type"] != "extra_forbidden" else PROBLEMS["extra_forbidden"]
        for e in error.errors(include_input=False, include_url=False)[:3])


class Service:
    def __init__(self, db: Database, policy: Optional[Policy] = None, clock: Callable[[], datetime] = utc_now):
        self.db, self.policy, self.clock = db, policy or Policy(), clock

    def run(self, actor: Actor, command: str, payload: Dict[str, Any], **meta: Any) -> Dict[str, Any]:
        """Run one command with the caller online. Raises DomainError on refusal."""
        return self.execute(actor, Operation(op_id=meta.pop("op_id", str(uuid.uuid4())), command=command,
                                             payload=payload, **meta))

    def execute(self, actor: Actor, op: Operation) -> Dict[str, Any]:
        now = self.clock()
        roles = ",".join(sorted(r.value for r in actor.roles))
        # A device clock can be wrong. Never let it place an observation in the future.
        captured_at = min(op.captured_at, now) if op.captured_at else now
        context: Dict[str, Any] = {"op_id": op.op_id}
        if op.base_version is not None:
            context["base_version"] = op.base_version
        if op.captured_at:
            context.update(captured_at=captured_at.isoformat(), device_id=op.device_id)
            if op.captured_at - now > timedelta(minutes=5):
                context["device_clock_ahead"] = True
        fingerprint = audit.digest(audit.canonical([op.command, op.payload, op.base_version]))
        try:
            if op.command not in PAYLOADS:
                raise DomainError("UNKNOWN_COMMAND", "Acción desconocida.")
            if op.captured_by and op.captured_by != actor.username:
                raise DomainError("WRONG_USER", f"Esto lo cargó {op.captured_by}. Esa persona debe iniciar sesión para enviarlo.")
            if not allowed(actor.roles, op.command):
                raise NotAuthorized()
            with self.db.transaction() as tx:
                repo = Repository(tx, now, actor.username, roles, op.command, context)
                earlier = repo.processed(op.op_id)
                if earlier:
                    if earlier[0] != fingerprint or earlier[1] != actor.username:
                        raise DomainError("OPERATION_REUSED", "Ese identificador ya se usó para otra operación.")
                    return {**earlier[2], "repeated": True}
                try:
                    data = PAYLOADS[op.command].model_validate(op.payload)
                    synthetic_gate.check_payload(op.command, data)
                    if op.command in NEEDS_BASE and op.base_version is None:
                        raise DomainError("BASE_VERSION_REQUIRED", "Falta la versión del registro que se veía en pantalla.")
                    if op.base_version is not None and op.command in SUBJECTS:
                        kind, field = SUBJECTS[op.command]
                        if repo.get(kind, getattr(data, field)).version != op.base_version:
                            raise DomainError("STALE_VERSION", "Otra persona cambió este registro. Revíselo antes de seguir.")
                    result = handlers.HANDLERS[op.command](
                        handlers.Context(repo, actor, self.policy, now, captured_at, op), data)
                except ValidationError as error:
                    raise DomainError("INVALID_DATA", readable(error))
                result = {"outcome": "APPLIED", **result}
                repo.remember(op.op_id, fingerprint, result)
                return result
        except DomainError as error:
            self._record_refusal(actor, roles, op, error, now, context)
            raise

    def _record_refusal(self, actor: Actor, roles: str, op: Operation, error: DomainError, now: datetime,
                        context: Dict[str, Any]) -> None:
        # Its own transaction: the refused change has already been rolled back.
        with self.db.transaction() as tx:
            repo = Repository(tx, now, actor.username, roles, op.command if op.command in PAYLOADS else "unknown", context)
            repo.log("REFUSED", details={"code": error.code, **error.refs})
            if error.exception_kind:
                handlers.open_exception(repo, error.exception_kind, error.message, error.refs)

    def sync(self, actor: Actor, operations: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """Apply a device's queue in order. One bad operation never blocks the others."""
        results = []
        for raw in operations:
            op_id = str(raw.get("op_id", ""))[:64].encode("utf-8", "replace").decode()
            try:
                op = Operation.model_validate(raw)
                if not op.captured_by or not op.captured_at:
                    raise DomainError("INVALID_DATA", "Falta quién lo cargó y cuándo.")
                if op.command in PAYLOADS and op.command not in OFFLINE:
                    raise DomainError("ONLINE_ONLY", "Esta acción necesita conexión.")
                results.append({"op_id": op_id, **self.execute(actor, op)})
            except ValidationError as error:
                results.append({"op_id": op_id, "outcome": "REJECTED", "code": "INVALID_DATA", "message": readable(error)})
            except DomainError as error:
                results.append({"op_id": op_id, "outcome": "REJECTED", "code": error.code, "message": error.message})
            except Exception:  # the device keeps the operation and tries again
                log.exception("Operation %s failed", op_id)
                results.append({"op_id": op_id, "outcome": "RETRY", "message": "Error del servidor. Se volverá a intentar."})
        return results

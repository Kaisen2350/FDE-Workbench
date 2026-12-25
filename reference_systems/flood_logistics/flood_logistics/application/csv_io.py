"""CSV import and export. An import is checked in full first, and applies completely or not at all."""

import csv
import io
import re
from datetime import date, datetime
from decimal import Decimal
from typing import Any, Dict, Iterable, List, Sequence, Tuple

from pydantic import ValidationError

from flood_logistics.application import handlers
from flood_logistics.application.commands import PAYLOADS, Operation
from flood_logistics.application.service import Actor, Service, readable
from flood_logistics.domain.errors import DomainError, NotAuthorized
from flood_logistics.domain.models import Provenance
from flood_logistics.domain.roles import allowed
from flood_logistics.infrastructure import audit
from flood_logistics.infrastructure.repository import Repository

COLUMNS = {
    "lots": ["item_id", "warehouse", "supplied_by_org_id", "amount", "unit", "expires_on", "source_document"],
    "requests": ["shelter_id", "item_id", "amount", "unit", "urgency", "channel", "source_reference", "needed_by", "notes"],
}
COMMANDS = {"lots": "lot.receive", "requests": "request.create"}
MAX_ROWS = 1000


def parse_amount(text: str) -> Decimal:
    """Accept 1500, 12.5 and 12,5. Refuse 1.500: it could be 1500 or one and a half."""
    text = text.strip()
    if re.fullmatch(r"\d+", text) or re.fullmatch(r"\d+[.,]\d{1,2}", text):
        return Decimal(text.replace(",", "."))
    raise DomainError("AMBIGUOUS_NUMBER", f"«{text[:20]}» no es una cantidad clara. Escriba 1500 o 12,5, sin separador de miles.")


def parse_date(text: str) -> date:
    for pattern in ("%Y-%m-%d", "%d/%m/%Y"):
        try:
            return datetime.strptime(text.strip(), pattern).date()
        except ValueError:
            continue
    raise DomainError("INVALID_DATE", f"«{text[:20]}» no es una fecha válida. Use 2026-12-31 o 31/12/2026.")


def _rows(kind: str, text: str) -> List[Tuple[int, Dict[str, str]]]:
    """Each row with its line number in the file. Blank rows are skipped."""
    text = text.removeprefix("\ufeff")
    header = text.split("\n", 1)[0]
    reader = csv.DictReader(io.StringIO(text), delimiter=";" if header.count(";") > header.count(",") else ",")
    try:
        if [h.strip() for h in reader.fieldnames or []] != COLUMNS[kind]:
            raise DomainError("WRONG_COLUMNS", f"Las columnas deben ser: {', '.join(COLUMNS[kind])}.")
        reader.fieldnames = COLUMNS[kind]
        rows = [(reader.line_num, row) for row in reader if any(row.values())]
    except csv.Error:
        raise DomainError("UNREADABLE_FILE", "No se pudo leer el archivo. Guárdelo de nuevo como CSV UTF-8.")
    if not rows or len(rows) > MAX_ROWS:
        raise DomainError("WRONG_SIZE", f"El archivo debe tener entre 1 y {MAX_ROWS} filas.")
    return rows


def _payload(kind: str, row: Dict[str, Any], provenance: str) -> Dict[str, Any]:
    if None in row or None in row.values():
        raise DomainError("WRONG_COLUMNS", "La fila no tiene la cantidad de columnas esperada.")
    data: Dict[str, Any] = {k: v.strip() for k, v in row.items() if v.strip()}
    data["amount"] = parse_amount(data.get("amount", ""))
    data["provenance"] = provenance
    for field in ("expires_on", "needed_by"):
        if field in data:
            data[field] = parse_date(data[field])
    if kind == "requests":
        data["lines"] = [{k: data.pop(k) for k in ("item_id", "amount", "unit") if k in data}]
    return data


def import_csv(service: Service, actor: Actor, kind: str, text: str, commit: bool) -> Dict[str, Any]:
    """Without `commit`, report what would happen and change nothing."""
    if kind not in COLUMNS:
        raise DomainError("NOT_FOUND", "Tipo de importación desconocido.")
    if not allowed(actor.roles, f"import.{kind}"):
        raise NotAuthorized()
    provenance = Provenance.SYNTHETIC if service.policy.synthetic_only else Provenance.CUSTOMER_PROVIDED
    rows, command, now = _rows(kind, text), COMMANDS[kind], service.clock()
    roles = ",".join(sorted(r.value for r in actor.roles))
    file_hash = audit.digest(text)
    errors: List[Dict[str, Any]] = []
    created: List[str] = []

    class Undo(Exception):
        pass

    try:
        with service.db.transaction() as tx:
            repo = Repository(tx, now, actor.username, roles, f"import.{kind}", {"file_sha256": file_hash}, provenance)
            if repo.processed(f"csv-{kind}-{file_hash}"):
                raise DomainError("FILE_ALREADY_IMPORTED", "Este archivo ya fue importado.")
            for number, row in rows:
                op = Operation(op_id=audit.digest(f"{file_hash}:{number}"), command=command, payload={})
                try:
                    data = PAYLOADS[command].model_validate(_payload(kind, row, provenance.value))
                    result = handlers.HANDLERS[command](handlers.Context(repo, actor, service.policy, now, now, op), data)
                    created.append(result["id"])
                except ValidationError as error:
                    errors.append({"row": number, "message": readable(error)})
                except DomainError as error:
                    errors.append({"row": number, "message": error.message})
            if errors or not commit:
                raise Undo
            repo.remember(f"csv-{kind}-{file_hash}", file_hash, {"created": created})
    except Undo:
        pass
    return {"rows": len(rows), "errors": errors[:100], "imported": 0 if errors or not commit else len(created),
            "ready": not errors}


def safe_cell(value: Any) -> str:
    """Stop spreadsheets from running a cell as a formula."""
    text = "" if value is None else str(value)
    return "'" + text if text[:1] in ("=", "+", "-", "@", "\t", "\r") and not re.fullmatch(r"-?\d+(\.\d+)?", text) else text


def write_csv(columns: Sequence[str], rows: Iterable[Sequence[Any]]) -> str:
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(columns)
    writer.writerows([safe_cell(v) for v in row] for row in rows)
    return "\ufeff" + out.getvalue()  # the mark lets Excel read the accents

"""Append-only, hash-chained audit log, written in the same transaction as the change.

Extends the FDE-Workbench method with the actor, their roles and the outcome. It shows that
history was altered. It cannot stop someone who controls the database file from rewriting the
whole chain, so reports and backups carry the latest hash to compare against.
"""

import hashlib
import json
from datetime import datetime
from typing import Any, Dict, Optional

from flood_logistics.infrastructure.database import TABLES, Transaction

GENESIS = "0" * 64
COLUMNS = ("seq", "at", "actor", "roles", "command", "outcome", "record_kind", "record_id",
           "from_state", "to_state", "details", "prev_hash", "entry_hash")


def digest(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def canonical(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str)


def user_digest(username: str, roles: str, password_hash: str, active: int) -> str:
    return digest(canonical([username, roles, password_hash, active]))


def append(tx: Transaction, at: datetime, actor: str, roles: str, command: str, outcome: str,
           record_kind: str = "", record_id: str = "", from_state: str = "", to_state: str = "",
           details: Optional[Dict[str, Any]] = None) -> None:
    last = tx.one("SELECT seq, entry_hash FROM audit_log ORDER BY seq DESC LIMIT 1")
    seq, prev = (last[0] + 1, last[1]) if last else (1, GENESIS)
    fields = [seq, at.isoformat(), actor, roles, command, outcome, record_kind, record_id,
              from_state, to_state, canonical(details or {}), prev]
    tx.execute(f"INSERT INTO audit_log ({', '.join(COLUMNS)}) VALUES ({', '.join('?' * len(COLUMNS))})",
               fields + [digest(canonical(fields))])


def verify(tx: Transaction) -> Dict[str, Any]:
    """Check the chain, then check that every stored record matches its last audit entry."""
    prev, expected, count = GENESIS, {}, 0
    movements: Dict[int, str] = {}
    for count, row in enumerate(tx.all(f"SELECT {', '.join(COLUMNS)} FROM audit_log ORDER BY seq"), start=1):
        fields, entry_hash = list(row[:-1]), row[-1]
        if fields[0] != count or fields[11] != prev or digest(canonical(fields)) != entry_hash:
            return {"valid": False, "entries": count, "problem": f"La entrada {fields[0]} fue alterada, quitada o reordenada."}
        prev = entry_hash
        details = json.loads(fields[10])
        if "record_sha256" in details:
            expected[(fields[6], fields[7])] = details["record_sha256"]
        if "movement_sha256" in details:
            movements[details["movement"]] = details["movement_sha256"]
    for kind, table in TABLES.items():
        for record_id, payload, version, state in tx.all(f"SELECT id, payload, version, state FROM {table}"):
            content = json.loads(payload)
            if expected.pop((kind, record_id), None) != digest(payload) or (version, state) != (content["version"], content.get("state", "")):
                return {"valid": False, "entries": count, "problem": f"{kind} {record_id} no coincide con la auditoría."}
    for username, roles, password_hash, active in tx.all("SELECT username, roles, password_hash, active FROM users"):
        if expected.pop(("User", username), None) != user_digest(username, roles, password_hash, active):
            return {"valid": False, "entries": count, "problem": f"La cuenta {username} no coincide con la auditoría."}
    if expected:
        kind, record_id = next(iter(expected))
        return {"valid": False, "entries": count, "problem": f"Falta {kind} {record_id}."}
    stored = {row[0]: digest(canonical(list(row))) for row in tx.all(
        "SELECT seq, lot_id, kind, on_hand_delta, reserved_delta, ref, actor, at FROM stock_movements")}
    if stored != movements:
        return {"valid": False, "entries": count, "problem": "Los movimientos de stock no coinciden con la auditoría."}
    return {"valid": True, "entries": count, "head_hash": prev}

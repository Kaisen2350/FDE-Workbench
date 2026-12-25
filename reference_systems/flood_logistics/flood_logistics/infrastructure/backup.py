"""Backup and restore for SQLite. For PostgreSQL use pg_dump and pg_restore (see docs/operations.md)."""

import hashlib
import json
import os
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Any, Dict

from flood_logistics.domain.errors import DomainError
from flood_logistics.infrastructure import audit
from flood_logistics.infrastructure.database import Database


def _sha256(path: Path) -> str:
    with open(path, "rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def _inspect(path: Path) -> Dict[str, Any]:
    connection = sqlite3.connect(path)
    try:
        if connection.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise DomainError("BACKUP_DAMAGED", "La copia está dañada.")
    finally:
        connection.close()
    with Database(str(path)).reading() as tx:
        result = audit.verify(tx)
    if not result["valid"]:
        raise DomainError("AUDIT_BROKEN", f"La auditoría no verifica: {result['problem']}")
    return result


def back_up(db: Database, folder: str, now: datetime) -> Dict[str, Any]:
    """Copy a live database, then check the copy before calling it a backup."""
    if db.is_postgres:
        raise DomainError("USE_PG_DUMP", "Con PostgreSQL use pg_dump.")
    target_dir = Path(folder)
    target_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
    target = target_dir / f"flood-{now.strftime('%Y%m%dT%H%M%S%fZ')}.sqlite3"
    partial = target.with_suffix(".partial")
    source, copy = sqlite3.connect(db.url), sqlite3.connect(partial)
    try:
        source.backup(copy)
        copy.execute("PRAGMA journal_mode=DELETE")  # one self-contained file
    finally:
        copy.close()
        source.close()
    os.chmod(partial, 0o600)
    checked = _inspect(partial)
    for extra in ("-wal", "-shm"):
        Path(f"{partial}{extra}").unlink(missing_ok=True)
    manifest = {"file": target.name, "created_at": now.isoformat(), "sha256": _sha256(partial), "audit": checked}
    os.replace(partial, target)
    target.with_suffix(".json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return manifest


def restore(backup_file: str, database_path: str, now: datetime) -> Dict[str, Any]:
    """Put a checked backup in place. The current database is set aside, never deleted. Stop the server first.

    Everyone has to log in again. Accounts return to what they were at the time of the backup.
    """
    if database_path.startswith(("postgresql://", "postgres://")):
        raise DomainError("USE_PG_DUMP", "Con PostgreSQL use pg_restore.")
    source, target = Path(backup_file), Path(database_path)
    manifest = json.loads(source.with_suffix(".json").read_text(encoding="utf-8"))
    if _sha256(source) != manifest["sha256"]:
        raise DomainError("BACKUP_DAMAGED", "La copia no coincide con su manifiesto.")
    incoming = target.with_name(target.name + ".restoring")
    os.close(os.open(incoming, os.O_CREAT | os.O_WRONLY, 0o600))
    incoming.write_bytes(source.read_bytes())
    checked = _inspect(incoming)
    with Database(str(incoming)).transaction() as tx:
        tx.execute("DELETE FROM sessions")
    set_aside = None
    if target.exists():
        connection = sqlite3.connect(target)
        connection.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        connection.close()
        set_aside = target.with_name(f"{target.name}.before-{now.strftime('%Y%m%dT%H%M%SZ')}")
        os.replace(target, set_aside)
    for name in (target.name, incoming.name):
        for extra in ("-wal", "-shm"):
            target.with_name(name + extra).unlink(missing_ok=True)
    os.replace(incoming, target)
    return {"restored": str(target), "previous_database": str(set_aside) if set_aside else None, "audit": checked}

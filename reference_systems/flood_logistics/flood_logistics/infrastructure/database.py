"""One small adapter over SQLite and PostgreSQL. All SQL elsewhere runs unchanged on both."""

import os
import sqlite3
from contextlib import contextmanager
from typing import Any, Iterator, List, Sequence

from flood_logistics.domain.errors import DomainError

RECORD_COLUMNS = """
    id TEXT PRIMARY KEY,
    version BIGINT NOT NULL,
    state TEXT NOT NULL,
    parent TEXT NOT NULL,
    payload TEXT NOT NULL,
    updated_at TEXT NOT NULL
"""

TABLES = {
    "CoordinationOrganization": "organizations", "ResourceItem": "items", "InventoryLot": "lots",
    "Shelter": "shelters", "ReliefRequest": "requests", "Allocation": "allocations", "Vehicle": "vehicles",
    "RouteCondition": "route_conditions", "Dispatch": "dispatches", "EvidenceItem": "evidence",
    "DeliveryConfirmation": "confirmations", "ExceptionRecord": "exceptions", "SyncConflict": "sync_conflicts",
}

SCHEMA: List[str] = [f"CREATE TABLE IF NOT EXISTS {t} ({RECORD_COLUMNS})" for t in TABLES.values()] + [
    f"CREATE INDEX IF NOT EXISTS ix_{t}_parent ON {t} (parent)" for t in TABLES.values()] + [
    # Quantities are whole thousandths of the item's base unit, so sums are exact on any database.
    """CREATE TABLE IF NOT EXISTS stock_movements (
        seq BIGINT PRIMARY KEY, lot_id TEXT NOT NULL, kind TEXT NOT NULL,
        on_hand_delta BIGINT NOT NULL, reserved_delta BIGINT NOT NULL,
        ref TEXT NOT NULL, actor TEXT NOT NULL, at TEXT NOT NULL)""",
    "CREATE INDEX IF NOT EXISTS ix_stock_lot ON stock_movements (lot_id)",
    """CREATE TABLE IF NOT EXISTS audit_log (
        seq BIGINT PRIMARY KEY, at TEXT NOT NULL, actor TEXT NOT NULL, roles TEXT NOT NULL,
        command TEXT NOT NULL, outcome TEXT NOT NULL, record_kind TEXT NOT NULL, record_id TEXT NOT NULL,
        from_state TEXT NOT NULL, to_state TEXT NOT NULL, details TEXT NOT NULL,
        prev_hash TEXT NOT NULL, entry_hash TEXT NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS processed_operations (
        op_id TEXT PRIMARY KEY, fingerprint TEXT NOT NULL, actor TEXT NOT NULL,
        result TEXT NOT NULL, at TEXT NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS users (
        username TEXT PRIMARY KEY, roles TEXT NOT NULL, password_hash TEXT NOT NULL,
        active BIGINT NOT NULL, failed_logins BIGINT NOT NULL, locked_until TEXT NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS sessions (
        token_hash TEXT PRIMARY KEY, username TEXT NOT NULL, expires_at TEXT NOT NULL)""",
    "CREATE TABLE IF NOT EXISTS settings (name TEXT PRIMARY KEY, value TEXT NOT NULL)",
]


class Database:
    """`url` is a SQLite path, or a postgresql:// address.

    Writers run one at a time. One organization's traffic is small, and this removes the
    race where two approvers reserve the same stock.
    """

    def __init__(self, url: str, must_exist: bool = False):
        self.url = url
        self.is_postgres = url.startswith(("postgresql://", "postgres://"))
        if not self.is_postgres:
            if must_exist and not os.path.exists(url):
                raise DomainError("NO_DATABASE", f"No existe la base de datos {url}.")
            os.close(os.open(url, os.O_CREAT | os.O_RDWR, 0o600))  # a new file is private to this account
        with self.transaction() as tx:
            for statement in SCHEMA:
                tx.execute(statement)

    def _connect(self) -> Any:
        if self.is_postgres:
            import psycopg
            return psycopg.connect(self.url, autocommit=True)
        connection = sqlite3.connect(self.url, isolation_level=None, timeout=15)
        connection.execute("PRAGMA journal_mode=WAL")
        connection.execute("PRAGMA synchronous=FULL")  # a confirmed save survives a power cut
        return connection

    @contextmanager
    def transaction(self) -> Iterator["Transaction"]:
        connection = self._connect()
        try:
            if self.is_postgres:
                connection.execute("BEGIN")
                connection.execute("SELECT pg_advisory_xact_lock(726354)")
            else:
                connection.execute("BEGIN IMMEDIATE")
            try:
                yield Transaction(connection, self.is_postgres)
                connection.execute("COMMIT")
            except BaseException:
                connection.execute("ROLLBACK")
                raise
        finally:
            connection.close()

    @contextmanager
    def reading(self) -> Iterator["Transaction"]:
        connection = self._connect()
        try:
            connection.execute("BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY" if self.is_postgres else "BEGIN")
            yield Transaction(connection, self.is_postgres)
            connection.execute("ROLLBACK")
        finally:
            connection.close()


class Transaction:
    def __init__(self, connection: Any, is_postgres: bool):
        self._connection = connection
        self._is_postgres = is_postgres

    def execute(self, sql: str, params: Sequence[Any] = ()) -> Any:
        return self._connection.execute(sql.replace("?", "%s") if self._is_postgres else sql, tuple(params))

    def all(self, sql: str, params: Sequence[Any] = ()) -> List[tuple]:
        return self.execute(sql, params).fetchall()

    def one(self, sql: str, params: Sequence[Any] = ()) -> Any:
        return self.execute(sql, params).fetchone()

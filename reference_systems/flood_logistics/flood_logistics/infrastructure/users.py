"""Accounts and sessions, using only the standard library."""

import hashlib
import hmac
import secrets
from datetime import datetime, timedelta
from typing import Iterable, Optional

from flood_logistics.application.service import Actor
from flood_logistics.domain.errors import DomainError
from flood_logistics.domain.roles import Role
from flood_logistics.infrastructure import audit
from flood_logistics.infrastructure.database import Database

MAX_FAILURES = 5
LOCK = timedelta(minutes=15)
SESSION = timedelta(hours=12)
MIN_PASSWORD = 10


def _hash(password: str, salt: bytes) -> str:
    return hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1).hex()


def _encode(password: str) -> str:
    salt = secrets.token_bytes(16)
    return f"{salt.hex()}${_hash(password, salt)}"


_DUMMY = _encode(secrets.token_hex(16))


def _matches(password: str, stored: str) -> bool:
    salt, expected = stored.split("$")
    return hmac.compare_digest(_hash(password, bytes.fromhex(salt)), expected)


def save_user(db: Database, now: datetime, by: str, username: str, roles: Iterable[Role], password: str) -> None:
    """Create a user, or replace their roles and password. Existing sessions end."""
    names = ",".join(sorted({Role(r).value for r in roles}))
    if len(password) < MIN_PASSWORD:
        raise DomainError("WEAK_PASSWORD", f"La clave debe tener al menos {MIN_PASSWORD} caracteres.")
    if not names or not username.replace("-", "").replace("_", "").isalnum():
        raise DomainError("INVALID_USER", "Usuario o roles no válidos.")
    if "ADMIN" in names.split(",") and names != "ADMIN":
        raise DomainError("INVALID_USER", "Quien administra usuarios no puede operar. Use otra cuenta.")
    with db.transaction() as tx:
        tx.execute("DELETE FROM users WHERE username = ?", (username,))
        tx.execute("DELETE FROM sessions WHERE username = ?", (username,))
        tx.execute("INSERT INTO users (username, roles, password_hash, active, failed_logins, locked_until) VALUES (?, ?, ?, 1, 0, '')",
                   (username, names, _encode(password)))
        audit.append(tx, now, by, "", "user.save", "APPLIED", "User", username, details={"roles": names})


def deactivate_user(db: Database, now: datetime, by: str, username: str) -> None:
    with db.transaction() as tx:
        if tx.execute("UPDATE users SET active = 0 WHERE username = ?", (username,)).rowcount != 1:
            raise DomainError("UNKNOWN_USER", "No existe ese usuario.")
        tx.execute("DELETE FROM sessions WHERE username = ?", (username,))
        audit.append(tx, now, by, "", "user.deactivate", "APPLIED", "User", username)


def log_in(db: Database, now: datetime, username: str, password: str) -> str:
    """Return a session token. Only its hash is stored."""
    with db.transaction() as tx:
        row = tx.one("SELECT roles, password_hash, failed_logins, locked_until FROM users WHERE username = ? AND active = 1", (username,))
        locked = bool(row and row[3] and row[3] > now.isoformat())
        correct = _matches(password, row[1] if row else _DUMMY)
        token = ""
        if row and correct and not locked:
            token = secrets.token_urlsafe(32)
            tx.execute("UPDATE users SET failed_logins = 0, locked_until = '' WHERE username = ?", (username,))
            tx.execute("DELETE FROM sessions WHERE expires_at < ?", (now.isoformat(),))
            tx.execute("INSERT INTO sessions (token_hash, username, expires_at) VALUES (?, ?, ?)",
                       (audit.digest(token), username, (now + SESSION).isoformat()))
        elif row and not locked:
            failures = row[2] + 1
            until = (now + LOCK).isoformat() if failures >= MAX_FAILURES else ""
            tx.execute("UPDATE users SET failed_logins = ?, locked_until = ? WHERE username = ?",
                       (0 if until else failures, until, username))
        if row:  # unknown names are not logged: people sometimes type their password there
            audit.append(tx, now, username, row[0], "user.log_in", "APPLIED" if token else "REFUSED", "User", username)
    if not token:
        raise DomainError("LOGIN_FAILED", "Usuario o clave incorrectos, o cuenta bloqueada por 15 minutos.")
    return token


def actor_for(db: Database, now: datetime, token: Optional[str]) -> Optional[Actor]:
    if not token:
        return None
    with db.reading() as tx:
        row = tx.one("SELECT u.username, u.roles FROM sessions s JOIN users u ON u.username = s.username "
                     "WHERE s.token_hash = ? AND s.expires_at > ? AND u.active = 1", (audit.digest(token), now.isoformat()))
    return Actor(row[0], frozenset(Role(r) for r in row[1].split(","))) if row else None


def log_out(db: Database, token: str) -> None:
    with db.transaction() as tx:
        tx.execute("DELETE FROM sessions WHERE token_hash = ?", (audit.digest(token),))

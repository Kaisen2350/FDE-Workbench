"""This version holds invented data only, and no setting changes that.

Real data needs a code change here, after the gates at the end of docs/05-threat-model.md are met.
The gate covers what can be checked: provenance, accounts, and the names of organizations, places and routes.
It cannot tell whether other free text is invented.
"""

import json
import re
from typing import Any, Dict, Tuple

from flood_logistics.domain.errors import DomainError
from flood_logistics.domain.models import Provenance
from flood_logistics.infrastructure.database import TABLES, Database

USER_PREFIX = "demo-"
_MARK = re.compile(r"(?<![^\W\d_])(?:demo|fictici[oa]s?|inventad[oa]s?)(?![^\W\d_])", re.I)
# The fields that say who or where. Each must show that it is invented.
NAMED: Dict[str, Tuple[str, ...]] = {
    "organization.create": ("name",), "site.create": ("name", "district"), "lot.receive": ("warehouse",),
    "route.report": ("route",), "dispatch.plan": ("route",),
}


def _refuse(message: str) -> DomainError:
    return DomainError("SYNTHETIC_ONLY", f"Esta versión solo acepta datos inventados. {message}")


def check_payload(command: str, data: Any) -> None:
    if getattr(data, "provenance", Provenance.SYNTHETIC) != Provenance.SYNTHETIC:
        raise _refuse("No se pueden cargar registros de otra procedencia.")
    names = [getattr(data, field) for field in NAMED.get(command, ())]
    if command == "site.check":
        if data.location.latitude is not None or data.location.longitude is not None:
            raise _refuse("No se cargan coordenadas.")
        names.append(data.location.description)
    if not all(_MARK.search(name) for name in names):
        raise _refuse("Los nombres de organizaciones, lugares y rutas deben decir «ficticio» o «demo».")


def check_username(username: str) -> None:
    if not username.startswith(USER_PREFIX):
        raise _refuse(f"Los usuarios deben empezar con «{USER_PREFIX}».")


def check_database(db: Database) -> None:
    """Refuse to serve a database that holds anything not marked as invented."""
    with db.reading() as tx:
        for (username,) in tx.all("SELECT username FROM users"):
            check_username(username)
        for table in TABLES.values():
            for (payload,) in tx.all(f"SELECT payload FROM {table}"):
                if json.loads(payload)["provenance"] != Provenance.SYNTHETIC.value:
                    raise _refuse("Esta base tiene registros de otra procedencia. Use una base nueva.")

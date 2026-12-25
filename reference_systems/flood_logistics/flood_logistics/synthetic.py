"""Synthetic demonstration data. Every place, organization and quantity here is invented."""

from typing import Any, Dict, Optional

from flood_logistics.application.service import Actor, Service
from flood_logistics.domain.errors import DomainError
from flood_logistics.domain.roles import Role
from flood_logistics.infrastructure.users import save_user

USERS = {
    "demo-admin": [Role.ADMIN], "demo-carga": [Role.INTAKE], "demo-verifica": [Role.VERIFIER],
    "demo-deposito": [Role.WAREHOUSE], "demo-coordina": [Role.COORDINATOR], "demo-autoriza": [Role.APPROVER],
    "demo-campo": [Role.FIELD], "demo-campo2": [Role.FIELD], "demo-audita": [Role.AUDITOR],
}


def actor(name: str) -> Actor:
    return Actor(name, frozenset(USERS[name]))


def seed_reference(service: Service, password: str) -> Dict[str, str]:
    """Users, organizations, items, sites, vehicles and stock. No requests yet."""
    with service.db.reading() as tx:
        if tx.one("SELECT COUNT(*) FROM audit_log")[0]:
            raise DomainError("NOT_EMPTY", "La base ya tiene datos. La demostración necesita una base nueva.")
    for name, roles in USERS.items():
        save_user(service.db, service.clock(), "setup", name, roles, password)

    def run(who: str, command: str, base_version: Optional[int] = None, **payload: Any) -> str:
        return service.run(actor(who), command, payload, base_version=base_version)["id"]

    run("demo-admin", "organization.create", id="ORG-DEMO", name="Organización Demo (ficticia)")
    run("demo-admin", "organization.create", id="ORG-SEN", name="SEN (procedencia, datos ficticios)", is_sen=True)
    run("demo-admin", "item.create", id="AGUA-BIDON", name="Agua potable", category="WATER", base_unit="l",
        packs={"bidon": 20, "paquete": 12})
    run("demo-admin", "item.create", id="ARROZ", name="Arroz", category="FOOD", base_unit="kg", packs={"bolsa": 5})
    run("demo-admin", "item.create", id="FRAZADA", name="Frazada", category="BEDDING", base_unit="unidad", packs={"caja": 10})
    run("demo-admin", "item.create", id="CHAPA", name="Chapa de zinc 3 m", category="SHELTER_MATERIAL", base_unit="unidad")
    run("demo-admin", "item.create", id="KIT-HIGIENE", name="Kit de higiene", category="HYGIENE", base_unit="unidad",
        contents="2 jabones, 1 pasta dental, 4 cepillos, 1 detergente de 500 ml")
    for site, name, district in (("SITIO-A", "Refugio Ficticio Lapacho", "Distrito Demo Norte"),
                                 ("SITIO-B", "Refugio Ficticio Tajy", "Distrito Demo Sur")):
        run("demo-admin", "site.create", id=site, name=name, district=district)
        run("demo-verifica", "site.check", base_version=1, shelter_id=site, location={"description": f"Predio ficticio de {name}"},
            status="OPEN", source="Llamada al sitio (ficticia)")
    run("demo-verifica", "site.set_authorization", shelter_id="SITIO-A", status="ENABLED", source="Resolución ficticia 01")
    run("demo-verifica", "site.set_authorization", shelter_id="SITIO-B", status="NOT_ENABLED", source="Consulta ficticia 02")
    run("demo-admin", "vehicle.create", id="CAMION-1", label="Camion-1", mode="TRUCK", lent_by_org_id="ORG-DEMO")
    run("demo-admin", "vehicle.create", id="LANCHA-1", label="Lancha-1", mode="BOAT")
    run("demo-verifica", "route.report", route="RUTA-DEMO-1", status="PASSABLE", source="Informe vial ficticio")

    def lot(item: str, amount: int, unit: str, document: str, org: str = "ORG-DEMO", expires: Any = None) -> str:
        return run("demo-deposito", "lot.receive", item_id=item, warehouse="DEP-DEMO-1", supplied_by_org_id=org, amount=amount,
                   unit=unit, source_document=document, expires_on=expires)

    return {
        "water": lot("AGUA-BIDON", 100, "bidon", "REM-001", expires="2027-12-31"),
        "rice": lot("ARROZ", 200, "bolsa", "REM-002", expires="2027-06-30"),
        "rice_expired": lot("ARROZ", 10, "bolsa", "REM-003", expires="2026-11-30"),
        "blankets": lot("FRAZADA", 30, "caja", "REM-004"),
        "sheets_sen": lot("CHAPA", 200, "unidad", "REM-005", org="ORG-SEN"),
        "sheets": lot("CHAPA", 50, "unidad", "REM-006"),
        "hygiene": lot("KIT-HIGIENE", 80, "unidad", "REM-007"),
    }


def seed_demo(service: Service, password: str) -> None:
    seed_reference(service, password)

    def request(site: str, item: str, amount: int, unit: str, urgency: str, ref: str) -> str:
        return service.run(actor("demo-carga"), "request.create", {
            "shelter_id": site, "lines": [{"item_id": item, "amount": amount, "unit": unit}],
            "urgency": urgency, "channel": "LIST", "source_reference": ref})["id"]

    first = request("SITIO-A", "AGUA-BIDON", 40, "bidon", "CRITICAL", "LISTA-01")
    service.run(actor("demo-verifica"), "request.verify", {
        "request_id": first, "source_checked": True, "location_checked": True, "quantity_checked": True, "urgency_checked": True,
        "method": "Llamada de vuelta (ficticia)", "lines": [{"line_id": "L1", "verified_base": 800}]})
    request("SITIO-B", "FRAZADA", 60, "unidad", "HIGH", "LISTA-02")
    request("SITIO-B", "CHAPA", 80, "unidad", "NORMAL", "LISTA-03")

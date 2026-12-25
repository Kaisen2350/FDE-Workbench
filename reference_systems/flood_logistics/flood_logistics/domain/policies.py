"""Pure rules. No storage, no clock: everything they need is passed in."""

from datetime import date, datetime, timedelta
from typing import Iterable, List, Optional

from pydantic import BaseModel

from flood_logistics.domain.errors import DomainError
from flood_logistics.domain.models import (
    CoordinationOrganization, InventoryLot, ItemCategory, MunicipalStatus, ReliefRequest, ResourceItem,
    RouteCondition, RouteStatus, Shelter, SiteStatus)


class Policy(BaseModel):
    """Working assumptions, not confirmed field practice. An operator should set these."""
    site_check_hours: int = 12
    route_report_hours: int = 6
    duplicate_window_hours: int = 72
    overdue_hours: dict = {"CRITICAL": 12, "HIGH": 24, "NORMAL": 72}
    require_two_people: bool = True
    # The prototype marks every record synthetic. Real data waits for the legal review.
    synthetic_only: bool = True


def lot_problem(lot: InventoryLot, today: date) -> Optional[str]:
    if lot.state != "AVAILABLE":
        return f"El lote {lot.id} no está disponible ({lot.state})."
    if lot.expires_on and lot.expires_on < today:
        return f"El lote {lot.id} venció el {lot.expires_on.strftime("%d/%m/%Y")}."
    return None


def check_sen_rule(item: ResourceItem, supplier: CoordinationOrganization, site: Shelter) -> None:
    """SEN's rule covers only shelter materials that SEN provides. All other aid is unaffected."""
    if supplier.is_sen and item.category == ItemCategory.SHELTER_MATERIAL \
            and site.municipal_status != MunicipalStatus.ENABLED:
        raise DomainError(
            "SITE_NOT_ENABLED",
            "Los materiales de refugio de la SEN requieren que la municipalidad haya habilitado el sitio. "
            "Puede asignar materiales de otra procedencia.",
            "SITE_NOT_ENABLED", {"shelter_id": site.id})


def check_site_ready(site: Shelter, now: datetime, policy: Policy) -> None:
    check = site.current_check
    if check is None or now - check.observed_at > timedelta(hours=policy.site_check_hours):
        raise DomainError("SITE_CHECK_STALE",
                          f"Falta verificar la ubicación y el estado del sitio en las últimas {policy.site_check_hours} horas.")
    if check.status not in (SiteStatus.OPEN, SiteStatus.FULL):
        raise DomainError("SITE_NOT_OPERATING", f"La última verificación indica que el sitio está {check.status.value}.")


def assess_route(reports: Iterable[RouteCondition], now: datetime, policy: Policy) -> str:
    """Summarize what was reported. The answer is never "safe".

    Each source, as given by each person, counts once by its latest report. Old reports prove nothing either way.
    """
    latest = {}
    for report in sorted(reports, key=lambda r: r.observed_at):
        # Per person as well, so nobody replaces another person's closure by typing the same source name.
        latest[report.created_by, report.source.lower()] = report
    if not latest:
        return "NO_REPORTS"
    fresh = {r.status for r in latest.values() if now - r.observed_at <= timedelta(hours=policy.route_report_hours)}
    if not fresh:
        return "STALE"
    if len(fresh) > 1:
        return "CONFLICTING"
    return {"PASSABLE": "REPORTED_PASSABLE", "RESTRICTED": "REPORTED_RESTRICTED",
            "CLOSED": "REPORTED_CLOSED"}[fresh.pop().value]


def find_duplicate(new: ReliefRequest, existing: Iterable[ReliefRequest], policy: Policy) -> Optional[ReliefRequest]:
    """Same site, a shared item, close in time. A hint for a person, never an automatic merge."""
    items = {line.item_id for line in new.lines}
    window = timedelta(hours=policy.duplicate_window_hours)
    matches: List[ReliefRequest] = [
        r for r in existing
        if r.id != new.id and r.id not in new.not_duplicates and r.shelter_id == new.shelter_id and r.state in ("RECEIVED", "VERIFIED", "FULFILLED")
        and items & {line.item_id for line in r.lines} and abs(new.captured_at - r.captured_at) <= window]
    return max(matches, key=lambda r: r.captured_at, default=None)


def same_quantities(a: ReliefRequest, b: ReliefRequest) -> bool:
    def totals(r: ReliefRequest) -> dict:
        out: dict = {}
        for line in r.lines:
            out[line.item_id] = out.get(line.item_id, 0) + line.base_amount
        return out
    ta, tb = totals(a), totals(b)
    return all(ta[k] == tb[k] for k in ta.keys() & tb.keys())

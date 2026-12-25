"""Controlled units. Conversion happens only where it is physically or explicitly defined."""

from decimal import Decimal
from typing import Dict, NamedTuple, Optional

from flood_logistics.domain.errors import DomainError

SCALE = 1000  # quantities are exact to one thousandth of the item's base unit
MAX_AMOUNT = Decimal("1000000000")


class Unit(NamedTuple):
    dimension: str
    factor: Optional[Decimal]  # None: a pack, whose contents each item must define
    label: str


UNITS: Dict[str, Unit] = {
    "unidad": Unit("COUNT", Decimal(1), "unidad"),
    "g": Unit("MASS", Decimal(1), "gramo"),
    "kg": Unit("MASS", Decimal(1000), "kilogramo"),
    "ml": Unit("VOLUME", Decimal(1), "mililitro"),
    "l": Unit("VOLUME", Decimal(1000), "litro"),
    "m": Unit("LENGTH", Decimal(1), "metro"),
    "m2": Unit("AREA", Decimal(1), "metro cuadrado"),
    "caja": Unit("PACK", None, "caja"),
    "bolsa": Unit("PACK", None, "bolsa"),
    "paquete": Unit("PACK", None, "paquete"),
    "bidon": Unit("PACK", None, "bidón"),
    "palet": Unit("PACK", None, "palet"),
}


def get_unit(code: str) -> Unit:
    if code not in UNITS:
        raise DomainError("UNKNOWN_UNIT", f"La unidad «{code}» no está en la lista. Use: {', '.join(UNITS)}.")
    return UNITS[code]


def check_precision(amount: Decimal, base_unit: str) -> Decimal:
    if not amount.is_finite() or amount < 0 or amount > MAX_AMOUNT:
        raise DomainError("INVALID_QUANTITY", "La cantidad no es válida.")
    if amount * SCALE != (amount * SCALE).to_integral_value():
        raise DomainError("INVALID_QUANTITY", "La cantidad admite hasta tres decimales.")
    if UNITS[base_unit].dimension == "COUNT" and amount != amount.to_integral_value():
        raise DomainError("INVALID_QUANTITY", "Las unidades se cuentan en números enteros.")
    return amount


def to_base(amount: Decimal, unit: str, base_unit: str, packs: Dict[str, Decimal]) -> Decimal:
    """Convert to the item's base unit, or refuse. Never guesses what a pack contains."""
    source, target = get_unit(unit), get_unit(base_unit)
    if source.dimension == "PACK":
        if unit not in packs:
            raise DomainError("UNDEFINED_PACK",
                              f"Este artículo no define cuánto contiene una «{unit}». Cargue la cantidad en {base_unit}.")
        return check_precision(amount * packs[unit], base_unit)
    if source.dimension != target.dimension:
        raise DomainError("INCOMPATIBLE_UNIT", f"No se puede convertir {unit} a {base_unit}.")
    return check_precision(amount * source.factor / target.factor, base_unit)


def to_milli(amount: Decimal) -> int:
    return int(amount * SCALE)


def from_milli(value: int) -> Decimal:
    amount = Decimal(int(value)) / SCALE
    return amount.quantize(Decimal(1)) if amount == amount.to_integral_value() else amount.normalize()

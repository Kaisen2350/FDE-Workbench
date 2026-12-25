"""Data minimization guard for free text.

This catches ID numbers, phone numbers and e-mail addresses. It cannot recognize a
person's name, so the screens also tell operators not to write one.
"""

import re

from flood_logistics.domain.errors import DomainError

_PATTERNS = [
    re.compile(r"[\w.+-]+@[\w-]+\.\w+"),                                          # e-mail
    re.compile(r"(?<!\d)(?:\+?595|0)[\s.()-]*9\d{2}(?:[\s.()-]*\d){6}(?!\d)"),    # mobile phone, however it is spaced
    re.compile(r"(?<![\d.])\d{1,2}\.\d{3}\.\d{3}(?![\d.])"),                     # 1.234.567, the usual ID format
    re.compile(r"(?:\bc\.?\s?i\.?|\bc[eé]dula|\bruc)\W{0,12}\d(?:[\s.]?\d){4,}", re.I),
    re.compile(r"(?<![\w-])[1-9]\d{6}(?!\d)"),                                    # bare ID-length number, not a receipt like 001-0001234
]
# Freight costs run into millions and look like ID numbers, so amounts of money are set aside first.
_MONEY = re.compile(r"(?:\bgs\.?|₲|\bpyg)\s*[1-9][\d.]*|\b[1-9][\d.]*\s*(?:de\s+)?(?:gs\b|₲|guaran[ií]es)", re.I)


def check_text(value: str) -> str:
    value = value.strip()
    text = _MONEY.sub(" ", value)
    if any(p.search(text) for p in _PATTERNS):
        raise DomainError("PERSONAL_DATA",
                          "El texto parece contener una cédula, un teléfono o un correo. Quítelo y use una referencia anónima.")
    return value

"""Write the generated tables in docs/architecture from the code. Run after changing a contract."""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from flood_logistics.application.commands import OFFLINE, PAYLOADS  # noqa: E402
from flood_logistics.domain.models import RECORD_TYPES, Record  # noqa: E402
from flood_logistics.domain.roles import PERMISSIONS  # noqa: E402
from flood_logistics.domain.states import TRANSITIONS  # noqa: E402
from flood_logistics.domain.units import UNITS  # noqa: E402

START, END = "<!-- generated: {} -->", "<!-- end -->"


def fields(cls: type) -> str:
    return ", ".join(f"`{n}`" + ("" if f.is_required() else "?") for n, f in cls.model_fields.items())


def tables() -> dict:
    records = ["| Record | Fields beyond the common ones (`?` = optional or has a default) |", "|---|---|"]
    for kind, cls in RECORD_TYPES.items():
        own = {n: f for n, f in cls.model_fields.items() if n not in Record.model_fields}
        records.append(f"| {kind} | " + ", ".join(f"`{n}`" + ("" if f.is_required() else "?") for n, f in own.items()) + " |")
    states = []
    for kind, rows in TRANSITIONS.items():
        states += [f"### {kind}", "", "| From | To |", "|---|---|"]
        states += [f"| {s} | {', '.join(sorted(t)) or 'final'} |" for s, t in rows.items()] + [""]
    commands = ["| Command | Roles | Offline | Payload |", "|---|---|---|---|"]
    commands += [f"| `{c}` | {', '.join(sorted(r.value for r in PERMISSIONS[c]))} | {'yes' if c in OFFLINE else ''} | {fields(p)} |"
                 for c, p in PAYLOADS.items()]
    units = ["| Code | Dimension | Conversion |", "|---|---|---|"]
    units += [f"| `{c}` | {u.dimension} | {'only as each item defines it' if u.factor is None else f'{u.factor} × smallest unit'} |" for c, u in UNITS.items()]
    return {"DOMAIN_CONTRACTS.md": {"records": records, "units": units}, "STATE_MACHINES.md": {"states": states},
            "API_CONTRACTS.md": {"commands": commands}}


def render(text: str, blocks: dict) -> str:
    for name, lines in blocks.items():
        head, rest = text.split(START.format(name), 1)
        text = head + START.format(name) + "\n" + "\n".join(lines).rstrip() + "\n" + END + rest.split(END, 1)[1]
    return text


if __name__ == "__main__":
    for file, blocks in tables().items():
        path = ROOT / "docs" / "architecture" / file
        path.write_text(render(path.read_text(encoding="utf-8"), blocks), encoding="utf-8")

"""Run every test class in its own process, a few at a time. Same tests as unittest discover, sooner."""

import os
import re
import subprocess
import sys
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def classes() -> list:
    sys.path.insert(0, str(ROOT))
    names = set()

    def walk(suite: unittest.TestSuite) -> None:
        for test in suite:
            if isinstance(test, unittest.TestSuite):
                walk(test)
            else:
                names.add(f"{type(test).__module__}.{type(test).__qualname__}")
    walk(unittest.defaultTestLoader.discover(str(ROOT / "tests"), top_level_dir=str(ROOT)))
    return sorted(names)


def run(name: str) -> tuple:
    done = subprocess.run([sys.executable, "-W", "ignore", "-m", "unittest", name], cwd=ROOT, capture_output=True, text=True)
    return name, done.returncode, done.stderr


if __name__ == "__main__":
    # On PostgreSQL every test resets one shared schema, so the classes take turns.
    workers = 1 if os.environ.get("FLOOD_TEST_POSTGRES") else 3
    wanted = [n for n in classes() if not sys.argv[1:] or any(w in n for w in sys.argv[1:])]
    failed = total = skipped = 0
    with ThreadPoolExecutor(workers) as pool:
        for name, code, output in pool.map(run, wanted):
            count = next((int(x.split()[1]) for x in output.splitlines() if x.startswith("Ran ")), 0)
            left_out = sum(int(n) for n in re.findall(r"skipped=(\d+)", output))
            total += count
            skipped += left_out
            failed += code != 0
            print(f"{'FAIL' if code else 'ok  '} {name} ({count})" + (f", {left_out} SKIPPED" if left_out else ""))
            if code:
                print(output)
    print(f"{total - skipped} tests run, {skipped} skipped, {failed} of {len(wanted)} classes failed")
    sys.exit(1 if failed or total == skipped else 0)

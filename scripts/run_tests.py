"""Run the pytest suite and write reports/test_results.md from the actual JUnit XML output.

Usage:  python scripts/run_tests.py
"""

from __future__ import annotations

import platform
import subprocess
import sys
import xml.etree.ElementTree as ET
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
REPORT = ROOT / "reports" / "test_results.md"
XML = ROOT / "reports" / ".pytest_junit.xml"

SUITE_PURPOSE = {
    "test_dataset": "A. Dataset - size, uniqueness, required columns, label vocabularies, internal consistency, reproducibility",
    "test_evaluator": "B. Evaluator - correct/weak/incorrect detection, ambiguity flags, ground-truth isolation, metric maths",
    "test_automation": "C. Automation - valid, missing, invalid, unauthorised, unknown/uncertain records, DB failure, escalation, logging",
    "test_regression": "D. Regression - corrected responses stay correct; unsafe payment advice and unsupported claims stay blocked",
}


def main() -> int:
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    cmd = [sys.executable, "-m", "pytest", "-q", f"--junitxml={XML}", "tests"]
    proc = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True)
    tree = ET.parse(XML)
    per_file: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    failures: list[str] = []
    total_time = 0.0
    for case in tree.iter("testcase"):
        module = case.get("classname", "").split(".")[-1]
        total_time += float(case.get("time", 0))
        outcome = "passed"
        for tag in ("failure", "error"):
            if case.find(tag) is not None:
                outcome = "failed"
                failures.append(f"{module}::{case.get('name')}")
        if case.find("skipped") is not None:
            outcome = "skipped"
        per_file[module][outcome] += 1
        per_file[module]["total"] += 1

    totals = defaultdict(int)
    for counts in per_file.values():
        for k, v in counts.items():
            totals[k] += v

    lines = [
        "# Test results",
        "",
        f"Generated automatically by `python scripts/run_tests.py` on "
        f"{datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')} "
        f"(Python {platform.python_version()}, {platform.system()}).",
        "These numbers come from the JUnit XML that pytest wrote during this run.",
        "",
        f"**Result: {totals['passed']} passed, {totals['failed']} failed, {totals['skipped']} skipped "
        f"out of {totals['total']} tests** (pytest exit code {proc.returncode}).",
        "",
        "| Test file | What it verifies | Tests | Passed | Failed |",
        "|---|---|---|---|---|",
    ]
    for module in sorted(per_file):
        c = per_file[module]
        lines.append(f"| `tests/{module}.py` | {SUITE_PURPOSE.get(module, '')} | {c['total']} | {c['passed']} | {c['failed']} |")
    lines += ["", "Parameterised cases count individually.", ""]
    if failures:
        lines += ["## Failures", ""] + [f"- `{f}`" for f in failures] + [""]
    lines += ["## Pytest summary line", "", "```", proc.stdout.strip().splitlines()[-1] if proc.stdout else "", "```", ""]
    REPORT.write_text("\n".join(lines))
    XML.unlink(missing_ok=True)
    print(proc.stdout.strip().splitlines()[-1])
    return proc.returncode


if __name__ == "__main__":
    raise SystemExit(main())

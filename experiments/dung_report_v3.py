"""Dựng bảng, hình và `REPORT_v3.md` từ `results_v3/` (sau `run_v3.py metrics`). Bảng được chèn nguyên văn từ file.

.venv-cg/bin/python experiments/dung_report_v3.py
"""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

EXP = Path(__file__).resolve().parent
ROOT = EXP.parent
sys.path[:0] = [str(EXP), str(ROOT)]

from rgx3 import figures3, tables3  # noqa: E402

RESULTS = EXP / "results_v3"
ANALYSIS = [
    "rgx3/metrics3.py",
    "rgx3/tables3.py",
    "rgx3/figures3.py",
    "dung_report_v3.py",
    "report_v3.mau.md",
]


def analysis_commit() -> str:
    out = subprocess.run(
        ["git", "log", "-1", "--format=%h", "--", *ANALYSIS],
        cwd=EXP,
        capture_output=True,
        text=True,
        check=True,
    )
    return out.stdout.strip()


def main() -> None:
    tables3.build(RESULTS)
    figures3.build(RESULTS, EXP / "figures_v3")
    values = {"hash_phan_tich": analysis_commit()}

    def fill(m: re.Match) -> str:
        key = m.group(1)
        if key in values:
            return values[key]
        return (RESULTS / "tables" / f"{key}.md").read_text(encoding="utf-8")

    text = re.sub(r"\{\{(\w+)\}\}", fill, (EXP / "report_v3.mau.md").read_text(encoding="utf-8"))
    (EXP / "REPORT_v3.md").write_text(text, encoding="utf-8")
    print("đã ghi REPORT_v3.md")


if __name__ == "__main__":
    main()

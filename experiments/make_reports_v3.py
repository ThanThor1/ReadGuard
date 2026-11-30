"""Sinh `reports_v3/`: bản sao hợp đồng báo cáo của v2, thêm trường `group` (cải tiến C). SQL giữ nguyên.

Ba cụm đối chiếu của v2 chồng nhau, nên nhóm là thành phần liên thông của chúng (plan_v3.md mục 1).

    .venv-cg/bin/python experiments/make_reports_v3.py
"""

from __future__ import annotations

from pathlib import Path

import yaml

EXP = Path(__file__).resolve().parent
NHOM = {"sales": "doanh_thu_chiet_khau", "pricing": "doanh_thu_chiet_khau", "returns": "tra_hang"}


def main() -> None:
    clusters = yaml.safe_load((EXP / "clusters.yaml").read_text(encoding="utf-8"))
    group: dict[str, str] = {}
    for name, constraints in clusters.items():
        for c in constraints:
            for k, rid in c.items():
                if k != "type":
                    assert group.setdefault(rid, NHOM[name]) == NHOM[name], rid
    out = EXP / "reports_v3"
    out.mkdir(exist_ok=True)
    for p in sorted((EXP / "reports").glob("*.yaml")):
        text = p.read_text(encoding="utf-8")
        rid = yaml.safe_load(text)["id"]
        if rid in group:
            text += f"group: {group[rid]}\n"
        (out / p.name).write_text(text, encoding="utf-8")
    print(f"{len(list(out.glob('*.yaml')))} hợp đồng; {len(group)} báo cáo thuộc nhóm")


if __name__ == "__main__":
    main()

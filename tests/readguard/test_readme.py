"""M16 (SPEC §23.4): đoạn "dùng thử" trong `readguard/README.md` chạy được nguyên văn."""

import re
from pathlib import Path

from readguard import schema

README = Path(__file__).resolve().parents[2] / "readguard" / "README.md"


def test_doan_dung_thu_chay_duoc(capsys):
    code = re.search(r"```python\n(.*?)```", README.read_text(encoding="utf-8"), re.S).group(1)
    old = schema._cfg
    try:
        exec(compile(code, str(README), "exec"), {"__name__": "readme"})
    finally:
        schema._cfg = old
    out = capsys.readouterr().out
    assert "so_don full" in out and "ti_le_tra_hang clean" in out

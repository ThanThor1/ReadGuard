"""M12: bộ đếm của `gate_incidents` tách sự kiện nghi lỗi khớp chữ ký đã xác nhận (`readguard/engines/trino.py`)."""

import pyarrow as pa

from readguard.detect.base import Incident
from readguard.engines.trino import _n_match, _suspect_values
from readguard.ops.actions import Accepted
from readguard.ops.override import GateView
from readguard.ops.signature import Signature

INC = Incident("l_returnflag@10", "lineitem", "l_returnflag", "new_value", 10, None, "exact", {})


def test_dem_su_kien_khop_chu_ky():
    sus = pa.table(
        {
            "_lsn": pa.array([1, 2, 3, 4], pa.int64()),
            "column_name": ["l_returnflag", "l_returnflag", "l_returnflag", "l_discount"],
        }
    )
    events = pa.table(
        {
            "_lsn": pa.array([1, 2, 3, 4, 5], pa.int64()),
            "l_returnflag": ["X", "Y", "X", "N", "R"],
            "l_discount": [0.1, 0.1, 0.1, None, 0.1],
        }
    )
    cols = _suspect_values(sus, events)
    assert cols == [
        ("l_returnflag", "X"),
        ("l_returnflag", "Y"),
        ("l_returnflag", "X"),
        ("l_discount", None),
    ]
    sig = Signature("lineitem", "l_returnflag", "new_value", ("X",))
    view = GateView(
        13,
        [],
        {},
        {INC.incident_id: Accepted(INC.incident_id, sig, 13, "Lan", "mã mới")},
        {INC.incident_id: [INC.incident_id]},
    )
    assert _n_match(view, INC, "accepted", cols) == 2  # hai 'X'; 'Y' là nghi lỗi khác
    assert _n_match(view, INC, "open", cols) is None
    unit = Incident("p@4", "lineitem", "l_extendedprice", "unit", 4, None, "high", {})
    assert _n_match(view, unit, "accepted", cols) is None

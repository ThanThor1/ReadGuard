from __future__ import annotations

from datetime import timedelta
from pathlib import Path

import pytest

from contractgate.core.drift import detect
from contractgate.core.model import load_contract, load_reports
from contractgate.core.profile import learn_profiles
from contractgate.pipeline.generator import FIRST_DAY, make_batch

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="session")
def contract():
    return load_contract(ROOT / "config" / "contract_orders.yaml")


@pytest.fixture(scope="session")
def reports():
    return load_reports(ROOT / "config" / "reports.yaml")


@pytest.fixture(scope="session")
def normal_rows():
    rows, start = [], 1
    for b in range(5):
        src, _ = make_batch(start, FIRST_DAY + timedelta(days=b), "normal", batch_no=b)
        rows += src
        start += len(src)
    return rows


@pytest.fixture(scope="session")
def profiles(normal_rows, contract):
    return learn_profiles(normal_rows, contract)


def scenario_rows(scenario: str, batch_no: int = 5):
    src, _ = make_batch(10_000, FIRST_DAY + timedelta(days=batch_no), scenario, batch_no=batch_no)
    return src


@pytest.fixture(scope="session")
def scenario_labels(profiles, contract):
    return {
        s: detect(scenario_rows(s), profiles, contract).labels
        for s in ("normal", "unit_change", "new_value", "null_spike")
    }

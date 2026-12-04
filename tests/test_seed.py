# -*- coding: utf-8 -*-
from pathlib import Path
import sys
BACKEND = Path(__file__).resolve().parents[1] / "backend"
sys.path.insert(0, str(BACKEND))
from db import BUSINESS_TABLES, count_table, ensure_db
from seed import seed_data

def test_seed_nonempty(tmp_path, monkeypatch):
    monkeypatch.setenv("GEMFACET_DATA", str(tmp_path))
    ensure_db(); seed_data()
    for t in BUSINESS_TABLES:
        if t in ("stone_intake", "cut_plan", "rough_grind", "facet_cut", "clarity_grade", "cert_seal"):
            assert count_table(t) >= 1, t
    seed_data()
    assert count_table("stone_intake") >= 5

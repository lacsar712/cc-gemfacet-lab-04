# -*- coding: utf-8 -*-
from pathlib import Path
import sys
BACKEND = Path(__file__).resolve().parents[1] / "backend"
sys.path.insert(0, str(BACKEND))

from seed import seed_data
from db import ensure_db, health_snapshot, table_status_histogram
from services import stone_svc, cert_svc
from services.gem_gate import explain_blockers, can_seal_cert, snapshot
from services.policy import validate_status, policy_bundle


def test_stone_seed(tmp_path, monkeypatch):
    monkeypatch.setenv("GEMFACET_DATA", str(tmp_path))
    ensure_db(); seed_data()
    assert stone_svc.list_items()
    assert table_status_histogram("stone_intake").get("已点收", 0) >= 1


def test_blockers_draft_cert(tmp_path, monkeypatch):
    monkeypatch.setenv("GEMFACET_DATA", str(tmp_path))
    ensure_db(); seed_data()
    reasons = explain_blockers("ST-祖母19")
    assert reasons
    assert can_seal_cert("ST-祖母19")["ok"] is False


def test_amethyst_seal_ok(tmp_path, monkeypatch):
    monkeypatch.setenv("GEMFACET_DATA", str(tmp_path))
    ensure_db(); seed_data()
    assert can_seal_cert("ST-紫晶07")["ok"] is True
    snap = snapshot("ST-紫晶07")
    assert snap["flags"]["clarity_ok"] is True


def test_policy_cert_status(tmp_path, monkeypatch):
    monkeypatch.setenv("GEMFACET_DATA", str(tmp_path))
    ensure_db(); seed_data()
    assert "seal_gates" in policy_bundle()
    validate_status("cert_seal", "草稿证书")
    item = cert_svc.create_item(
        {"cert_no": "CE-TEST-9", "stone_no": "ST-紫晶07", "mount_no": "MT-01", "status": "草稿证书"},
        "tester",
    )
    assert cert_svc.update_status(item["id"], "已封存", "tester")["status"] == "已封存"
    health = health_snapshot()
    assert health["counts"]["stone_intake"] >= 1

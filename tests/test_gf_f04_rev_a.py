# -*- coding: utf-8 -*-
"""RG-RUB-04 · 失败测甲（红档 rev_a）。

案由：RG-RUB-04（粗磨号）对应原石 ST-RUB-04 仍在「粗磨中」，粗磨完工灯未亮；
旧精琢写口 facet_svc.create_item 不做开琢闸，未完工偷开仍会 INSERT facet_cut，
琢面现行行数上涨——粗磨册与琢面册分裂。

本测先钉死收口第一条：粗磨未完工试开精琢必须被拒（带卡在精琢芯片上的拒因码），
facet_cut 现行一行不涨，粗磨完工灯保持灭，拒因落旁路影子归档（未完工指纹包）。

红阶段（未改码）运行：create_item 直接返回新行，本测在「必须拒」处见红。
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

BACKEND = Path(__file__).resolve().parents[1] / "backend"
sys.path.insert(0, str(BACKEND))

import db  # noqa: E402
from services import facet_svc, rough_svc  # noqa: E402
from services import gem_gate  # noqa: E402

RUB_STONE = "ST-RUB-04"
RUB_ROUGH = "RG-RUB-04"
RUB_PLAN = "PL-RUB-04"


def _isolated_db(tmp_path, monkeypatch):
    """把 db 模块的库路径钉到本测临时库（db.DB_PATH 在 import 期定型，需直接 patch）。"""
    monkeypatch.setattr(db, "DATA_DIR", tmp_path)
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "gemfacet.sqlite3")
    db.ensure_db()
    return db


def seed_rub04(dbmod, rough_status: str = "粗磨中") -> dict:
    """立 RG-RUB-04 夹具：原石已点收、切向正式、粗磨未完工。"""
    ts = dbmod.now_iso()
    with dbmod.connect() as conn:
        conn.execute(
            "INSERT INTO stone_intake(stone_no, origin, carat_raw, status, note, actor, created_at, updated_at)"
            " VALUES (?,?,?,?,?,?,?,?)",
            (RUB_STONE, "缅甸抹谷·红宝石", 4.18, "已点收", "RG-RUB-04 未完工夹具", "rev-a", ts, ts),
        )
        conn.execute(
            "INSERT INTO cut_plan(plan_no, stone_no, cut_style, status, note, actor, created_at, updated_at)"
            " VALUES (?,?,?,?,?,?,?,?)",
            (RUB_PLAN, RUB_STONE, "枕形明亮式", "正式切向", "RG-RUB-04 切向", "rev-a", ts, ts),
        )
        conn.execute(
            "INSERT INTO rough_grind(rough_no, stone_no, plan_no, grit, status, note, actor, created_at, updated_at)"
            " VALUES (?,?,?,?,?,?,?,?,?)",
            (RUB_ROUGH, RUB_STONE, RUB_PLAN, 280.0, rough_status, "RG-RUB-04 粗磨未完工", "rev-a", ts, ts),
        )
        conn.commit()
    rough = gem_gate.latest_rough(RUB_STONE)
    assert rough is not None and rough["rough_no"] == RUB_ROUGH
    return rough


def _rub_facet_payload(facet_no: str = "FC-RUB-04-STEALTH-A") -> dict:
    return {
        "facet_no": facet_no,
        "stone_no": RUB_STONE,
        "face_count": 57,
        "status": "精琢中",
        "note": "未完工偷开精琢（rev_a 夹具）",
    }


def test_rev_a_unfinished_rough_open_facet_is_rejected_and_row_does_not_grow(tmp_path, monkeypatch):
    dbmod = _isolated_db(tmp_path, monkeypatch)
    rough = seed_rub04(dbmod, "粗磨中")
    assert rough["status"] != "粗磨完工"

    before_total = len(facet_svc.list_items())
    before_for_stone = [r for r in facet_svc.list_items() if r["stone_no"] == RUB_STONE]
    assert before_for_stone == []

    # 精琢席四下之「试开琢面」：走唯一精琢写口
    outcome: dict = {"kind": None, "value": None}
    try:
        item = facet_svc.create_item(_rub_facet_payload(), "rev-a-dispatcher")
        outcome["kind"] = "returned"
        outcome["value"] = item
    except Exception as exc:  # 闸拒
        outcome["kind"] = "raised"
        outcome["value"] = exc

    # 甲-1：未完工偷开必须被拒（旧码此处直接落行 → 红）
    assert outcome["kind"] == "raised", (
        "红灯复现：粗磨 RG-RUB-04 未完工，facet_svc.create_item 竟成功写入琢面记录："
        f"{outcome['value']!r}"
    )
    gate_exc = outcome["value"]
    assert isinstance(gate_exc, gem_gate.FacetGateError) or isinstance(gate_exc, ValueError)
    assert getattr(gate_exc, "reason_code", None) == "ROUGH_NOT_DONE", (
        f"拒因码必须卡在精琢闸 ROUGH_NOT_DONE，实际：{getattr(gate_exc, 'reason_code', None)!r} / {gate_exc}"
    )
    assert "粗磨" in str(gate_exc) and RUB_ROUGH in str(gate_exc), (
        f"拒因文案必须点明粗磨未完工与粗磨号 {RUB_ROUGH}，实际：{gate_exc}"
    )

    # 甲-2：收口核心「琢面现行不涨」——facet_cut 无 ST-RUB-04 行，总行数不变
    after_rows = facet_svc.list_items()
    after_for_stone = [r for r in after_rows if r["stone_no"] == RUB_STONE]
    assert after_for_stone == [], f"粗磨未完工竟留下琢面现行行：{after_for_stone}"
    assert len(after_rows) == before_total, (
        f"琢面现行行数上涨：before={before_total} after={len(after_rows)}"
    )

    # 甲-3：粗磨页完工标记仍为未完工（完工灯不灭不亮）
    lamp = rough_svc.completion_marker(RUB_STONE)
    assert lamp["done"] is False
    assert lamp["rough_no"] == RUB_ROUGH
    assert lamp["status"] == "粗磨中"
    still_rough = gem_gate.latest_rough(RUB_STONE)
    assert still_rough["status"] == "粗磨中"

    # 甲-4：拒因卡在精琢芯片（联检板上该石为 blocked，绝不可开琢绿）
    board = gem_gate.reconcile_facet_board()
    chip = board["chips"][RUB_STONE]
    assert chip["chip"] == "blocked"
    assert chip["openable"] is False
    assert chip["reason_code"] == "ROUGH_NOT_DONE"

    # 甲-5：偷琢尝试入琢台旁路凭证侧栏（旁层只读归档），带未完工指纹包
    shadows = gem_gate.shadow_list(limit=500)
    mine = [s for s in shadows if s["stone_no"] == RUB_STONE and s["reason_code"] == "ROUGH_NOT_DONE"]
    assert mine, "未完工偷开被拒后必须在 facet_shadow 旁路归档留痕"
    for s in mine:
        assert s["fingerprint"], "旁路凭证必须携带未完工指纹包"
        assert s["reason"] and "粗磨" in s["reason"]
        assert s.get("track") == "shadow"


def test_rev_a_also_blocks_when_rough_status_is_waiting(tmp_path, monkeypatch):
    """RG-RUB-04 若停在「待开磨」同样属粗磨未完工，闸口一并拦截。"""
    dbmod = _isolated_db(tmp_path, monkeypatch)
    seed_rub04(dbmod, "待开磨")
    with pytest.raises(Exception) as ei:
        facet_svc.create_item(_rub_facet_payload("FC-RUB-04-STEALTH-W"), "rev-a")
    assert getattr(ei.value, "reason_code", None) == "ROUGH_NOT_DONE"
    assert [r for r in facet_svc.list_items() if r["stone_no"] == RUB_STONE] == []

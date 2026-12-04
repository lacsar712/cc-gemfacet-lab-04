# -*- coding: utf-8 -*-
"""RG-RUB-04 · 争用失败测（红档 rev_c）。

案由：两台琢机（两端）对同一原石同时发「开琢」。旧 facet_svc.create_item 无开琢闸、
无占用登记、无同颗单轨约束，两个并发事务各插一行 facet_cut 且状态都是「精琢中」——
同颗琢面开出两行琢面中。

本测用线程屏障模拟两端同刻开琢：
1. 完工待琢石：两路并发 create_item → 固定后恰一行「精琢中」、恰一路成功、
   败路拿到 ACTIVE_TRACK_EXISTS 拒因；facet_occupancy 仅一条占用；对账无 duplicate_tracks。
2. RG-RUB-04 未完工：两路并发偷开 → 零正式行，两路均 ROUGH_NOT_DONE（粗磨闸先于占用）。

红阶段（未改码）运行：两路都成功、落两行精琢中 → 在单轨断言处见红。
"""
from __future__ import annotations

import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1] / "backend"
sys.path.insert(0, str(BACKEND))

import db  # noqa: E402
from services import facet_svc, rough_svc  # noqa: E402
from services import gem_gate  # noqa: E402

RUB_STONE = "ST-RUB-04"
RUB_ROUGH = "RG-RUB-04"
RUB_PLAN = "PL-RUB-04"
READY_STONE = "ST-RUB-RACE"
READY_ROUGH = "RG-RUB-RACE"
READY_PLAN = "PL-RUB-RACE"


def _isolated_db(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DATA_DIR", tmp_path)
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "gemfacet.sqlite3")
    db.ensure_db()
    return db


def _insert_chain(dbmod, stone: str, rough_no: str, plan_no: str, rough_status: str) -> int:
    ts = dbmod.now_iso()
    with dbmod.connect() as conn:
        conn.execute(
            "INSERT INTO stone_intake(stone_no, origin, carat_raw, status, note, actor, created_at, updated_at)"
            " VALUES (?,?,?,?,?,?,?,?)",
            (stone, "争用夹具矿", 5.0, "已点收", "rev-c", "rev-c", ts, ts),
        )
        conn.execute(
            "INSERT INTO cut_plan(plan_no, stone_no, cut_style, status, note, actor, created_at, updated_at)"
            " VALUES (?,?,?,?,?,?,?,?)",
            (plan_no, stone, "圆明亮式", "正式切向", "", "rev-c", ts, ts),
        )
        cur = conn.execute(
            "INSERT INTO rough_grind(rough_no, stone_no, plan_no, grit, status, note, actor, created_at, updated_at)"
            " VALUES (?,?,?,?,?,?,?,?,?)",
            (rough_no, stone, plan_no, 420.0, rough_status, "rev-c", "rev-c", ts, ts),
        )
        rid = int(cur.lastrowid)
        conn.commit()
    return rid


def _concurrent_open(stone: str, facet_nos: list[str]) -> list[dict]:
    """两路（可扩多路）同刻调用精琢写口，返回每路结局。"""
    barrier = threading.Barrier(len(facet_nos))
    outcomes: list[dict] = [None] * len(facet_nos)

    def worker(idx: int, facet_no: str) -> None:
        barrier.wait()
        try:
            item = facet_svc.create_item(
                {
                    "facet_no": facet_no,
                    "stone_no": stone,
                    "face_count": 57 + idx,
                    "status": "精琢中",
                    "note": f"争用开琢 {facet_no}",
                },
                f"race-end-{idx + 1}",
            )
            outcomes[idx] = {"ok": True, "item": item, "code": None}
        except Exception as exc:  # 闸/占用仲裁拒
            outcomes[idx] = {
                "ok": False,
                "error": exc,
                "code": getattr(exc, "reason_code", None),
                "detail": str(exc),
            }

    with ThreadPoolExecutor(max_workers=len(facet_nos)) as pool:
        list(pool.map(lambda args: worker(*args), list(enumerate(facet_nos))))
    return outcomes


def test_rev_c_two_ends_same_ready_stone_exactly_one_active_track(tmp_path, monkeypatch):
    dbmod = _isolated_db(tmp_path, monkeypatch)
    rough_id = _insert_chain(dbmod, READY_STONE, READY_ROUGH, READY_PLAN, "粗磨中")
    # 走粗磨完工写口：完工灯亮 + 鉴证快照凭证（工程轨前置齐备）
    rough_svc.update_status(rough_id, "粗磨完工", "rev-c")
    assert gem_gate.rough_completion_lamp(READY_STONE)["done"] is True

    outcomes = _concurrent_open(READY_STONE, ["FC-RACE-01", "FC-RACE-02"])

    rows = [r for r in facet_svc.list_items() if r["stone_no"] == READY_STONE]
    active = [r for r in rows if r["status"] == "精琢中"]

    # 丙核心（红灯症状）：旧码两行「精琢中」；固定后同颗琢面单轨
    assert len(active) == 1, (
        f"争用下同颗原石开出 {len(active)} 行琢面中："
        f"{[(r['facet_no'], r['status'], r['actor']) for r in active]}"
    )
    successes = [o for o in outcomes if o["ok"]]
    failures = [o for o in outcomes if not o["ok"]]
    assert len(successes) == 1, f"恰一路开琢成功，实际成功 {len(successes)}：{outcomes}"
    assert len(failures) == 1, f"败路必须被占用登记仲裁拒绝，实际结局 {outcomes}"
    assert failures[0]["code"] == "ACTIVE_TRACK_EXISTS", (
        f"败路拒因应为 ACTIVE_TRACK_EXISTS，实际 {failures[0]['code']} / {failures[0]['detail']}"
    )

    # 占用登记单条；对账无重复轨
    with dbmod.connect() as conn:
        occ = conn.execute(
            "SELECT * FROM facet_occupancy WHERE stone_no=? AND state='占用'", (READY_STONE,)
        ).fetchall()
        occ_all = conn.execute("SELECT COUNT(*) AS c FROM facet_occupancy WHERE stone_no=?", (READY_STONE,)).fetchone()["c"]
    assert len(occ) == 1, f"占用登记应恰一条在占，实际 {len(occ)}"
    assert occ_all == 1
    board = gem_gate.reconcile_facet_board()
    assert [d for d in board["duplicate_tracks"] if d["stone_no"] == READY_STONE] == []
    chip = board["chips"][READY_STONE]
    assert chip["chip"] == "tracked" and chip["openable"] is False


def test_rev_c_two_ends_unfinished_rub04_both_blocked_zero_rows(tmp_path, monkeypatch):
    dbmod = _isolated_db(tmp_path, monkeypatch)
    _insert_chain(dbmod, RUB_STONE, RUB_ROUGH, RUB_PLAN, "粗磨中")

    outcomes = _concurrent_open(RUB_STONE, ["FC-RUB-R4-A", "FC-RUB-R4-B"])

    rows = [r for r in facet_svc.list_items() if r["stone_no"] == RUB_STONE]
    assert rows == [], f"未完工争用偷开不得落正式琢面行：{rows}"
    assert all(not o["ok"] for o in outcomes), f"两路都必须被粗磨闸拒：{outcomes}"
    codes = {o["code"] for o in outcomes}
    assert codes == {"ROUGH_NOT_DONE"}, f"两路拒因都应卡在 ROUGH_NOT_DONE，实际 {codes}"

    # 两路拒痕均入旁路影子归档（指纹包），且粗磨灯仍灭
    shadows = [s for s in gem_gate.shadow_list(limit=500) if s["stone_no"] == RUB_STONE]
    assert len(shadows) == 2, f"两路拒绝各留一条旁路凭证，实际 {len(shadows)}"
    assert all(s["fingerprint"] for s in shadows)
    assert gem_gate.rough_completion_lamp(RUB_STONE)["done"] is False


def test_rev_c_three_ends_race_still_single_track(tmp_path, monkeypatch):
    """三路同刻进一步压占用登记（单轨不随端数破裂）。"""
    dbmod = _isolated_db(tmp_path, monkeypatch)
    rid = _insert_chain(dbmod, READY_STONE + "-3", "RG-RACE-3", READY_PLAN + "-3", "粗磨中")
    rough_svc.update_status(rid, "粗磨完工", "rev-c-3")
    outcomes = _concurrent_open(READY_STONE + "-3", ["FC-R3-1", "FC-R3-2", "FC-R3-3"])
    active = [
        r for r in facet_svc.list_items()
        if r["stone_no"] == READY_STONE + "-3" and r["status"] == "精琢中"
    ]
    assert len(active) == 1, f"三路争用开出 {len(active)} 行琢面中"
    assert sum(1 for o in outcomes if o["ok"]) == 1
    assert sum(1 for o in outcomes if not o["ok"]) == 2

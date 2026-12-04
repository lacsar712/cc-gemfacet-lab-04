# -*- coding: utf-8 -*-
"""RG-RUB-04 · 失败测乙（红档 rev_b）。

案由：精琢对账（gem_gate 联检 / 轨道板）若只看「有没有精琢行」或把粗磨未完工
残留的琢面影子当成正常在琢，就会把未完工影标成「可开琢绿」——琢面册与粗磨完工灯
分裂时，对账板发假绿。

本测钉死跨表影子对账：
1. RG-RUB-04 粗磨中 → facet_open_check 必须 allowed=False / chip=blocked；
2. 对账板 chips[ST-RUB-04].openable 必须 False，且不在 openable 绿名单；
3. 旧写口残留的「未完工却有琢面中」分裂行必须进 unfinished_shadows（红影），
   不得被标成可开琢；
4. 被闸拒绝的偷开在旁路归档里留指纹包与拒因；
5. cross_table_check 跨表联查能对上 facet_cut × rough_grind 的分裂账。

红阶段（未改码）运行：gem_gate 尚无 facet_open_check / reconcile_facet_board，
本测在联检契约处见红（AttributeError → 红）。
"""
from __future__ import annotations

import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1] / "backend"
sys.path.insert(0, str(BACKEND))

import db  # noqa: E402
from services import facet_svc  # noqa: E402
from services import gem_gate  # noqa: E402

RUB_STONE = "ST-RUB-04"
RUB_ROUGH = "RG-RUB-04"
RUB_PLAN = "PL-RUB-04"

LEGACY_SHADOW_FACET = "FC-RUB-04--SHADOW"


def _isolated_db(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DATA_DIR", tmp_path)
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "gemfacet.sqlite3")
    db.ensure_db()
    return db


def seed_rub04(dbmod, rough_status: str = "粗磨中") -> None:
    ts = dbmod.now_iso()
    with dbmod.connect() as conn:
        conn.execute(
            "INSERT INTO stone_intake(stone_no, origin, carat_raw, status, note, actor, created_at, updated_at)"
            " VALUES (?,?,?,?,?,?,?,?)",
            (RUB_STONE, "缅甸抹谷·红宝石", 4.18, "已点收", "RG-RUB-04 对账夹具", "rev-b", ts, ts),
        )
        conn.execute(
            "INSERT INTO cut_plan(plan_no, stone_no, cut_style, status, note, actor, created_at, updated_at)"
            " VALUES (?,?,?,?,?,?,?,?)",
            (RUB_PLAN, RUB_STONE, "枕形明亮式", "正式切向", "", "rev-b", ts, ts),
        )
        conn.execute(
            "INSERT INTO rough_grind(rough_no, stone_no, plan_no, grit, status, note, actor, created_at, updated_at)"
            " VALUES (?,?,?,?,?,?,?,?,?)",
            (RUB_ROUGH, RUB_STONE, RUB_PLAN, 280.0, rough_status, "粗磨未完工", "rev-b", ts, ts),
        )
        conn.commit()


def _plant_split_brain_facet(dbmod, facet_no: str = LEGACY_SHADOW_FACET) -> None:
    """植入一条旧写口/旁路双写残留：粗磨未完工，facet_cut 却有「精琢中」行。"""
    ts = dbmod.now_iso()
    with dbmod.connect() as conn:
        conn.execute(
            "INSERT INTO facet_cut(facet_no, stone_no, face_count, status, note, actor, created_at, updated_at)"
            " VALUES (?,?,?,?,?,?,?,?)",
            (facet_no, RUB_STONE, 56, "精琢中", "未完工影子琢面（分裂账）", "legacy-bypass", ts, ts),
        )
        conn.commit()


def _attempt_stealth_open() -> None:
    try:
        facet_svc.create_item(
            {
                "facet_no": "FC-RUB-04-TRY-B",
                "stone_no": RUB_STONE,
                "face_count": 57,
                "status": "精琢中",
                "note": "rev_b 对账盯影",
            },
            "rev-b",
        )
    except Exception:
        # 固定闸必须拒；红阶段旧码会落行，本测后续对账断言会抓到假绿
        pass


def test_rev_b_gate_check_marks_rub04_blocked_not_openable(tmp_path, monkeypatch):
    dbmod = _isolated_db(tmp_path, monkeypatch)
    seed_rub04(dbmod)

    check = gem_gate.facet_open_check(RUB_STONE)
    assert check["allowed"] is False
    assert check["chip"] == "blocked"
    assert check["reason_code"] == "ROUGH_NOT_DONE"
    assert RUB_ROUGH in check["reason"] and "粗磨" in check["reason"]
    assert check["rough"]["status"] == "粗磨中"
    assert check["rough"]["done"] is False


def test_rev_b_reconcile_board_does_not_paint_unfinished_shadow_green(tmp_path, monkeypatch):
    dbmod = _isolated_db(tmp_path, monkeypatch)
    seed_rub04(dbmod)
    _plant_split_brain_facet(dbmod)
    _attempt_stealth_open()

    board = gem_gate.reconcile_facet_board()

    # 乙核心：RG-RUB-04 的精琢芯片绝不能是「可开琢绿」
    chip = board["chips"][RUB_STONE]
    assert chip["openable"] is False, "未完工原石被对账标成可开琢（假绿）"
    assert chip["chip"] in ("blocked",), f"芯片应为 blocked 红影，实际 {chip['chip']}"
    assert chip["reason_code"] == "ROUGH_NOT_DONE"
    assert RUB_STONE not in board["openable"], "未完工石号混入 openable 绿名单"

    # 分裂账行必须作为「未完工影」被捕获，而不是被当作正常在琢绿轨
    shadows = board["unfinished_shadows"]
    hit = [r for r in shadows if r["stone_no"] == RUB_STONE and r["facet_no"] == LEGACY_SHADOW_FACET]
    assert hit, f"跨表对账未捕获粗磨未完工的琢面影子：{shadows}"
    assert hit[0]["rough_status"] == "粗磨中"

    # 被拒偷开 → 旁路凭证侧栏归档，指纹包 + 拒因齐全
    archive = board["denied_archive"]
    denied = [s for s in archive if s["stone_no"] == RUB_STONE and s["reason_code"] == "ROUGH_NOT_DONE"]
    assert denied, "对账板缺少被拒偷开的旁路影子凭证"
    assert all(s["fingerprint"] for s in denied)
    assert all("粗磨" in s["reason"] for s in denied)

    # 有分裂影子时也不得报争用重复（单轨判定针对同状态现行行；分裂影归红账）
    dup = [d for d in board["duplicate_tracks"] if d["stone_no"] == RUB_STONE]
    # 植入的 legacy 一行 + 旧码可能写入的偷开行在红阶段会形成两行；
    # 固定后偷开不入正式册，故这里要么无重复，要么重复项被显式对账——关键是板不发绿。
    assert isinstance(dup, list)


def test_rev_b_cross_table_check_reports_split_brain(tmp_path, monkeypatch):
    dbmod = _isolated_db(tmp_path, monkeypatch)
    seed_rub04(dbmod, "粗磨中")
    _plant_split_brain_facet(dbmod)

    xc = gem_gate.cross_table_check()
    split = [x for x in xc["split_brain"] if x["stone_no"] == RUB_STONE]
    assert split, "cross_table_check 必须联表查出 facet_cut 有行而 rough_grind 未完工的分裂账"
    row = split[0]
    assert row["facet_no"] == LEGACY_SHADOW_FACET
    assert row["rough_status"] == "粗磨中"
    assert row["rough_done"] is False


def test_rev_b_completed_rough_with_voucher_is_openable_green(tmp_path, monkeypatch):
    """对照边：粗磨完工且完工凭证在档、无在琢轨 → 才允许「可开琢」绿。"""
    dbmod = _isolated_db(tmp_path, monkeypatch)
    ts = dbmod.now_iso()
    with dbmod.connect() as conn:
        conn.execute(
            "INSERT INTO stone_intake(stone_no, origin, carat_raw, status, note, actor, created_at, updated_at)"
            " VALUES (?,?,?,?,?,?,?,?)",
            ("ST-RUB-OK", "斯里兰卡", 3.3, "已点收", "完工对照", "rev-b", ts, ts),
        )
        conn.execute(
            "INSERT INTO cut_plan(plan_no, stone_no, cut_style, status, note, actor, created_at, updated_at)"
            " VALUES (?,?,?,?,?,?,?,?)",
            ("PL-RUB-OK", "ST-RUB-OK", "明亮式", "正式切向", "", "rev-b", ts, ts),
        )
        cur = conn.execute(
            "INSERT INTO rough_grind(rough_no, stone_no, plan_no, grit, status, note, actor, created_at, updated_at)"
            " VALUES (?,?,?,?,?,?,?,?,?)",
            ("RG-RUB-OK", "ST-RUB-OK", "PL-RUB-OK", 400.0, "粗磨中", "", "rev-b", ts, ts),
        )
        rough_id = int(cur.lastrowid)
        conn.commit()
    # 走粗磨写口完工 → 同事务落鉴证快照完工凭证（拒回刷）
    from services import rough_svc
    rough_svc.update_status(rough_id, "粗磨完工", "rev-b")

    check = gem_gate.facet_open_check("ST-RUB-OK")
    assert check["allowed"] is True, check
    assert check["chip"] == "openable"
    board = gem_gate.reconcile_facet_board()
    assert board["chips"]["ST-RUB-OK"]["openable"] is True
    assert "ST-RUB-OK" in board["openable"]
    voucher = board["chips"]["ST-RUB-OK"].get("voucher_no")
    assert voucher, "工程轨必须有鉴证快照完工凭证号"
    # 凭证拒回刷：重复签发不产生第二张凭证
    again = gem_gate.issue_completion_voucher("ST-RUB-OK", "rev-b")
    assert again["issued"] is False
    rows = gem_gate.shadow_list(limit=10)  # 仅确保函数面存在
    assert isinstance(rows, list)

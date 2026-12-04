# -*- coding: utf-8 -*-
"""宝石切磨鉴证台 · 精琢面（宝石切磨主链，非渥堆/轧染/矿样同骨）。

f04 开琢闸：create_item 是「试开琢面」唯一写口，落行前必须过 gem_gate 联检
（原石点收 → 切向正式 → 粗磨完工灯/完工凭证 → 同颗单轨占用）。
未完工偷开一律拒入 facet_cut，只写 facet_shadow 旁路只读归档（未完工指纹包）；
并发两端由 facet_occupancy 唯一占用 + BEGIN IMMEDIATE 同事务仲裁，同颗只许一条琢面中。
"""
from __future__ import annotations

import sqlite3
from typing import Any

import db
from db import audit, connect, immediate_tx, now_iso
from services import gem_gate


def list_items(limit: int = 200) -> list[dict[str, Any]]:
    with connect() as conn:
        rows = conn.execute("SELECT * FROM facet_cut ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    return [dict(r) for r in rows]


def shadow_list(limit: int = 200) -> list[dict[str, Any]]:
    """旁路凭证侧栏只读集合（未完工偷琢拒痕）。"""
    return gem_gate.shadow_list(limit)


def board() -> dict[str, Any]:
    """精琢轨道对账板：未完工拦截与已开琢单轨拆开的读集合。"""
    return gem_gate.reconcile_facet_board()


def get_item(item_id: int) -> dict[str, Any] | None:
    with connect() as conn:
        r = conn.execute("SELECT * FROM facet_cut WHERE id=?", (item_id,)).fetchone()
    return dict(r) if r else None


def _normalize_payload(payload: dict[str, Any], actor: str) -> dict[str, Any]:
    data = dict(payload or {})
    data.setdefault("status", '精琢中')
    data.setdefault("note", '')
    data.setdefault("actor", 'system')
    if data.get("facet_no") in (None, ""):
        raise ValueError("facet_no不能为空")
    if data.get("stone_no") in (None, ""):
        raise ValueError("stone_no不能为空")
    if data.get("face_count") in (None, ""):
        raise ValueError("face_count不能为空")
    if data.get("status") in (None, ""):
        raise ValueError("status不能为空")
    data["face_count"] = float(data["face_count"])
    # 开琢前复核策略位：状态必须在 facet_cut 允许状态集内。
    from services.policy import validate_status
    validate_status("facet_cut", str(data["status"]))

    data["created_at"] = now_iso()
    data["updated_at"] = now_iso()
    if 'actor' in ['facet_no', 'stone_no', 'face_count', 'status', 'note', 'actor', 'created_at', 'updated_at']:
        data["actor"] = actor or data.get("actor") or "system"
    return data


def create_item(payload: dict[str, Any], actor: str) -> dict[str, Any]:
    """试开琢面写口：过开琢闸 → 占用登记 + 正式琢面行同事务双写（单轨仲裁）。"""
    data = _normalize_payload(payload, actor)
    stone_no = str(data["stone_no"])
    facet_no = str(data["facet_no"])
    status = str(data["status"])

    # 1) 开琢前策略位 + 粗磨完工灯 + 单轨初检（给出稳定拒因与芯片态）。
    decision = gem_gate.facet_open_check(stone_no)
    if not decision["allowed"]:
        # 未完工/前置不满足：偷琢影子记入琢台旁路凭证侧栏（旁层只读归档），正式册不涨。
        gem_gate.archive_denied_open(stone_no, decision, data, data.get("actor") or actor)
        raise gem_gate.FacetGateError(
            decision["reason_code"], decision["reason"],
            chip=decision.get("chip", "blocked"), stone_no=stone_no,
            extra={"facet_no": facet_no},
        )

    # 2) 同事务复核 + 占用登记（stone_no UNIQUE）+ 琢面行写入；并发败路在此被仲裁。
    item_id: int | None = None
    try:
        with immediate_tx() as conn:
            guarded = gem_gate._check_open_with_conn(conn, stone_no)
            if not guarded["allowed"]:
                # 事务随异常回滚（尚未写任何东西）；前置拒痕已在闸外旁路归档，
                # 此处只做并发仲裁拒入，不在持锁事务内开第二条写连接。
                raise gem_gate.FacetGateError(
                    guarded["reason_code"], guarded["reason"],
                    chip=guarded.get("chip", "blocked"), stone_no=stone_no,
                    extra={"facet_no": facet_no},
                )

            ts = now_iso()
            conn.execute(
                "INSERT INTO facet_occupancy(stone_no, facet_no, state, actor, created_at, updated_at)"
                " VALUES (?, ?, '占用', ?, ?, ?)",
                (stone_no, facet_no, data.get("actor") or actor, ts, ts),
            )
            cols = ['facet_no', 'stone_no', 'face_count', 'status', 'note', 'actor', 'created_at', 'updated_at']
            values = [data.get(c) for c in cols]
            ph = ", ".join("?" for _ in cols)
            cur = conn.execute(
                "INSERT INTO facet_cut (" + ", ".join(cols) + ") VALUES (" + ph + ")",
                values,
            )
            item_id = int(cur.lastrowid)
            # 直接录「精琢齐」的开卷：占用随即释放，不留在占轨。
            if status == gem_gate.FACET_DONE:
                conn.execute(
                    "UPDATE facet_occupancy SET state='释放', updated_at=? WHERE stone_no=? AND state='占用'",
                    (now_iso(), stone_no),
                )
    except sqlite3.IntegrityError as exc:
        # 并发两端同刻抢同一颗石：UNIQUE(stone_no) 占用登记只放行一路。
        loser = gem_gate.facet_open_check(stone_no)
        raise gem_gate.FacetGateError(
            "ACTIVE_TRACK_EXISTS",
            f"同颗琢面单轨：{stone_no} 的开琢占用已被另一琢机登记（{exc}），本端开琢驳回。",
            chip="tracked", stone_no=stone_no,
            extra={"facet_no": facet_no},
        ) from exc

    if item_id is None:
        raise ValueError("写入后读取失败")
    audit("facet_cut", item_id, "create", "精琢面开琢写入（过开琢闸+占用登记）", actor)
    item = get_item(item_id)
    if not item:
        raise ValueError("写入后读取失败")
    return item


def update_status(item_id: int, status: str, actor: str) -> dict[str, Any]:
    if not status:
        raise ValueError("状态不能为空")
    from services.policy import transition_note, validate_status
    validate_status("facet_cut", status)
    old = get_item(item_id)
    if not old:
        raise ValueError("记录不存在")
    with connect() as conn:
        conn.execute(
            "UPDATE facet_cut SET status=?, updated_at=? WHERE id=?",
            (status, now_iso(), item_id),
        )
        # 精琢齐 → 释放该石占用登记，单轨闭环。
        if status == "精琢齐":
            conn.execute(
                "UPDATE facet_occupancy SET state='释放', updated_at=? WHERE stone_no=? AND state='占用'",
                (now_iso(), old.get("stone_no")),
            )
        conn.commit()
    audit("facet_cut", item_id, "status", transition_note("facet_cut", str(old.get("status")), status), actor)
    item = get_item(item_id)
    if not item:
        raise ValueError("记录不存在")
    return item


def search_keyword(kw: str) -> list[dict[str, Any]]:
    kw = (kw or "").strip()
    rows = list_items(500)
    if not kw:
        return rows
    return [r for r in rows if kw in "|".join(str(v) for v in r.values())]


def summarize() -> dict[str, Any]:
    rows = list_items(500)
    by: dict[str, int] = {}
    for r in rows:
        st = str(r.get("status") or "未知")
        by[st] = by.get(st, 0) + 1
    return {"title": "精琢面", "total": len(rows), "by_status": by}


def page_bundle() -> dict[str, Any]:
    return {
        "service": "facet_svc.py",
        "title": "精琢面",
        "table": "facet_cut",
        "summary": summarize(),
        "note": "精琢面写口只服务本工序；下游可读须走 gem_gate 联读。",
    }


def stone_snapshot(stone_no: str) -> dict[str, Any]:
    with connect() as conn:
        stone = conn.execute("SELECT * FROM stone_intake WHERE stone_no=? ORDER BY id DESC LIMIT 1", (stone_no,)).fetchone()
        plan = conn.execute("SELECT * FROM cut_plan WHERE stone_no=? ORDER BY id DESC LIMIT 1", (stone_no,)).fetchone()
        rough = conn.execute("SELECT * FROM rough_grind WHERE stone_no=? ORDER BY id DESC LIMIT 1", (stone_no,)).fetchone()
        facet = conn.execute("SELECT * FROM facet_cut WHERE stone_no=? ORDER BY id DESC LIMIT 1", (stone_no,)).fetchone()
        clarity = conn.execute("SELECT * FROM clarity_grade WHERE stone_no=? ORDER BY id DESC LIMIT 1", (stone_no,)).fetchone()
        carat = conn.execute("SELECT * FROM carat_weigh WHERE stone_no=? ORDER BY id DESC LIMIT 1", (stone_no,)).fetchone()
        mount = conn.execute("SELECT * FROM mount_issue WHERE stone_no=? ORDER BY id DESC LIMIT 1", (stone_no,)).fetchone()
        cert = conn.execute("SELECT * FROM cert_seal WHERE stone_no=? ORDER BY id DESC LIMIT 1", (stone_no,)).fetchone()
    return {
        "stone_no": stone_no,
        "stone": dict(stone) if stone else None,
        "plan": dict(plan) if plan else None,
        "rough": dict(rough) if rough else None,
        "facet": dict(facet) if facet else None,
        "clarity": dict(clarity) if clarity else None,
        "carat": dict(carat) if carat else None,
        "mount": dict(mount) if mount else None,
        "cert": dict(cert) if cert else None,
    }


def gem_check_01() -> str:
    """鉴证台值班核对 1：精琢面与邻工序对照。"""
    s = summarize()
    return '精琢面核对1 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def gem_check_02() -> str:
    """鉴证台值班核对 2：精琢面与邻工序对照。"""
    s = summarize()
    return '精琢面核对2 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def gem_check_03() -> str:
    """鉴证台值班核对 3：精琢面与邻工序对照。"""
    s = summarize()
    return '精琢面核对3 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def gem_check_04() -> str:
    """鉴证台值班核对 4：精琢面与邻工序对照。"""
    s = summarize()
    return '精琢面核对4 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def gem_check_05() -> str:
    """鉴证台值班核对 5：精琢面与邻工序对照。"""
    s = summarize()
    return '精琢面核对5 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def gem_check_06() -> str:
    """鉴证台值班核对 6：精琢面与邻工序对照。"""
    s = summarize()
    return '精琢面核对6 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def gem_check_07() -> str:
    """鉴证台值班核对 7：精琢面与邻工序对照。"""
    s = summarize()
    return '精琢面核对7 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def gem_check_08() -> str:
    """鉴证台值班核对 8：精琢面与邻工序对照。"""
    s = summarize()
    return '精琢面核对8 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def gem_check_09() -> str:
    """鉴证台值班核对 9：精琢面与邻工序对照。"""
    s = summarize()
    return '精琢面核对9 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def gem_check_10() -> str:
    """鉴证台值班核对 10：精琢面与邻工序对照。"""
    s = summarize()
    return '精琢面核对10 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def gem_check_11() -> str:
    """鉴证台值班核对 11：精琢面与邻工序对照。"""
    s = summarize()
    return '精琢面核对11 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def gem_check_12() -> str:
    """鉴证台值班核对 12：精琢面与邻工序对照。"""
    s = summarize()
    return '精琢面核对12 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def gem_check_13() -> str:
    """鉴证台值班核对 13：精琢面与邻工序对照。"""
    s = summarize()
    return '精琢面核对13 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def gem_check_14() -> str:
    """鉴证台值班核对 14：精琢面与邻工序对照。"""
    s = summarize()
    return '精琢面核对14 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def gem_check_15() -> str:
    """鉴证台值班核对 15：精琢面与邻工序对照。"""
    s = summarize()
    return '精琢面核对15 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def gem_check_16() -> str:
    """鉴证台值班核对 16：精琢面与邻工序对照。"""
    s = summarize()
    return '精琢面核对16 total=' + str(s['total']) + ' by=' + str(s['by_status'])


def gem_bundle() -> list[str]:
    return [fn() for fn in [gem_check_01, gem_check_02, gem_check_03, gem_check_04, gem_check_05, gem_check_06, gem_check_07, gem_check_08, gem_check_09, gem_check_10, gem_check_11, gem_check_12, gem_check_13, gem_check_14, gem_check_15, gem_check_16]]

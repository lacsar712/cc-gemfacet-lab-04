# -*- coding: utf-8 -*-
"""宝石切磨鉴证台 · 粗磨台（宝石切磨主链，非渥堆/轧染/矿样同骨）。"""
from __future__ import annotations

from typing import Any

from db import audit, connect, now_iso


def list_items(limit: int = 200) -> list[dict[str, Any]]:
    with connect() as conn:
        rows = conn.execute("SELECT * FROM rough_grind ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    return [dict(r) for r in rows]


def get_item(item_id: int) -> dict[str, Any] | None:
    with connect() as conn:
        r = conn.execute("SELECT * FROM rough_grind WHERE id=?", (item_id,)).fetchone()
    return dict(r) if r else None


def create_item(payload: dict[str, Any], actor: str) -> dict[str, Any]:
    data = dict(payload or {})
    data.setdefault("status", '待开磨')
    data.setdefault("note", '')
    data.setdefault("actor", 'system')
    if data.get("rough_no") in (None, ""):
        raise ValueError("rough_no不能为空")
    if data.get("stone_no") in (None, ""):
        raise ValueError("stone_no不能为空")
    if data.get("plan_no") in (None, ""):
        raise ValueError("plan_no不能为空")
    if data.get("grit") in (None, ""):
        raise ValueError("grit不能为空")
    if data.get("status") in (None, ""):
        raise ValueError("status不能为空")
    data["grit"] = float(data["grit"])

    data["created_at"] = now_iso()
    data["updated_at"] = now_iso()
    if 'actor' in ['rough_no', 'stone_no', 'plan_no', 'grit', 'status', 'note', 'actor', 'created_at', 'updated_at']:
        data["actor"] = actor or data.get("actor") or "system"
    cols = ['rough_no', 'stone_no', 'plan_no', 'grit', 'status', 'note', 'actor', 'created_at', 'updated_at']
    values = [data.get(c) for c in cols]
    ph = ", ".join("?" for _ in cols)
    with connect() as conn:
        cur = conn.execute(
            "INSERT INTO rough_grind (" + ", ".join(cols) + ") VALUES (" + ph + ")",
            values,
        )
        conn.commit()
        item_id = int(cur.lastrowid)
    audit("rough_grind", item_id, "create", "粗磨台写入", actor)
    item = get_item(item_id)
    if not item:
        raise ValueError("写入后读取失败")
    return item


def update_status(item_id: int, status: str, actor: str) -> dict[str, Any]:
    if not status:
        raise ValueError("状态不能为空")
    from services.policy import transition_note, validate_status
    validate_status("rough_grind", status)
    old = get_item(item_id)
    if not old:
        raise ValueError("记录不存在")
    with connect() as conn:
        conn.execute(
            "UPDATE rough_grind SET status=?, updated_at=? WHERE id=?",
            (status, now_iso(), item_id),
        )
        # 完工灯点亮的同一事务内写鉴证快照完工凭证（每石一张，拒回刷）。
        if status == "粗磨完工":
            row = conn.execute("SELECT * FROM rough_grind WHERE id=?", (item_id,)).fetchone()
            from services import gem_gate
            gem_gate.issue_rough_voucher_tx(conn, dict(row), actor)
        conn.commit()
    audit("rough_grind", item_id, "status", transition_note("rough_grind", str(old.get("status")), status), actor)
    item = get_item(item_id)
    if not item:
        raise ValueError("记录不存在")
    return item


def completion_marker(stone_no: str) -> dict[str, Any]:
    """粗磨页/精琢闸共用的完工标记读口：完工灯状态 + 鉴证快照凭证。"""
    from services import gem_gate
    return gem_gate.rough_completion_lamp(stone_no)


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
    return {"title": "粗磨台", "total": len(rows), "by_status": by}


def page_bundle() -> dict[str, Any]:
    return {
        "service": "rough_svc.py",
        "title": "粗磨台",
        "table": "rough_grind",
        "summary": summarize(),
        "note": "粗磨台写口只服务本工序；下游可读须走 gem_gate 联读。",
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
    """鉴证台值班核对 1：粗磨台与邻工序对照。"""
    s = summarize()
    return '粗磨台核对1 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def gem_check_02() -> str:
    """鉴证台值班核对 2：粗磨台与邻工序对照。"""
    s = summarize()
    return '粗磨台核对2 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def gem_check_03() -> str:
    """鉴证台值班核对 3：粗磨台与邻工序对照。"""
    s = summarize()
    return '粗磨台核对3 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def gem_check_04() -> str:
    """鉴证台值班核对 4：粗磨台与邻工序对照。"""
    s = summarize()
    return '粗磨台核对4 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def gem_check_05() -> str:
    """鉴证台值班核对 5：粗磨台与邻工序对照。"""
    s = summarize()
    return '粗磨台核对5 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def gem_check_06() -> str:
    """鉴证台值班核对 6：粗磨台与邻工序对照。"""
    s = summarize()
    return '粗磨台核对6 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def gem_check_07() -> str:
    """鉴证台值班核对 7：粗磨台与邻工序对照。"""
    s = summarize()
    return '粗磨台核对7 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def gem_check_08() -> str:
    """鉴证台值班核对 8：粗磨台与邻工序对照。"""
    s = summarize()
    return '粗磨台核对8 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def gem_check_09() -> str:
    """鉴证台值班核对 9：粗磨台与邻工序对照。"""
    s = summarize()
    return '粗磨台核对9 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def gem_check_10() -> str:
    """鉴证台值班核对 10：粗磨台与邻工序对照。"""
    s = summarize()
    return '粗磨台核对10 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def gem_check_11() -> str:
    """鉴证台值班核对 11：粗磨台与邻工序对照。"""
    s = summarize()
    return '粗磨台核对11 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def gem_check_12() -> str:
    """鉴证台值班核对 12：粗磨台与邻工序对照。"""
    s = summarize()
    return '粗磨台核对12 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def gem_check_13() -> str:
    """鉴证台值班核对 13：粗磨台与邻工序对照。"""
    s = summarize()
    return '粗磨台核对13 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def gem_check_14() -> str:
    """鉴证台值班核对 14：粗磨台与邻工序对照。"""
    s = summarize()
    return '粗磨台核对14 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def gem_check_15() -> str:
    """鉴证台值班核对 15：粗磨台与邻工序对照。"""
    s = summarize()
    return '粗磨台核对15 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def gem_check_16() -> str:
    """鉴证台值班核对 16：粗磨台与邻工序对照。"""
    s = summarize()
    return '粗磨台核对16 total=' + str(s['total']) + ' by=' + str(s['by_status'])


def gem_bundle() -> list[str]:
    return [fn() for fn in [gem_check_01, gem_check_02, gem_check_03, gem_check_04, gem_check_05, gem_check_06, gem_check_07, gem_check_08, gem_check_09, gem_check_10, gem_check_11, gem_check_12, gem_check_13, gem_check_14, gem_check_15, gem_check_16]]

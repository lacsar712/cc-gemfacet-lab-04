# -*- coding: utf-8 -*-
"""宝石切磨鉴证台 · 净度鉴级（宝石切磨主链，非渥堆/轧染/矿样同骨）。"""
from __future__ import annotations

from typing import Any

from db import audit, connect, now_iso


def list_items(limit: int = 200) -> list[dict[str, Any]]:
    with connect() as conn:
        rows = conn.execute("SELECT * FROM clarity_grade ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    return [dict(r) for r in rows]


def get_item(item_id: int) -> dict[str, Any] | None:
    with connect() as conn:
        r = conn.execute("SELECT * FROM clarity_grade WHERE id=?", (item_id,)).fetchone()
    return dict(r) if r else None


def create_item(payload: dict[str, Any], actor: str) -> dict[str, Any]:
    data = dict(payload or {})
    data.setdefault("status", '待鉴')
    data.setdefault("note", '')
    data.setdefault("actor", 'system')
    data.setdefault("rank", '待定')
    if data.get("clarity_no") in (None, ""):
        raise ValueError("clarity_no不能为空")
    if data.get("stone_no") in (None, ""):
        raise ValueError("stone_no不能为空")
    if data.get("grade") in (None, ""):
        raise ValueError("grade不能为空")
    if data.get("rank") in (None, ""):
        raise ValueError("rank不能为空")
    if data.get("status") in (None, ""):
        raise ValueError("status不能为空")
    data["grade"] = float(data["grade"])

    data["created_at"] = now_iso()
    data["updated_at"] = now_iso()
    if 'actor' in ['clarity_no', 'stone_no', 'grade', 'rank', 'status', 'note', 'actor', 'created_at', 'updated_at']:
        data["actor"] = actor or data.get("actor") or "system"
    cols = ['clarity_no', 'stone_no', 'grade', 'rank', 'status', 'note', 'actor', 'created_at', 'updated_at']
    values = [data.get(c) for c in cols]
    ph = ", ".join("?" for _ in cols)
    with connect() as conn:
        cur = conn.execute(
            "INSERT INTO clarity_grade (" + ", ".join(cols) + ") VALUES (" + ph + ")",
            values,
        )
        conn.commit()
        item_id = int(cur.lastrowid)
    audit("clarity_grade", item_id, "create", "净度鉴级写入", actor)
    item = get_item(item_id)
    if not item:
        raise ValueError("写入后读取失败")
    return item


def update_status(item_id: int, status: str, actor: str) -> dict[str, Any]:
    if not status:
        raise ValueError("状态不能为空")
    from services.policy import transition_note, validate_status
    validate_status("clarity_grade", status)
    old = get_item(item_id)
    if not old:
        raise ValueError("记录不存在")
    with connect() as conn:
        conn.execute(
            "UPDATE clarity_grade SET status=?, updated_at=? WHERE id=?",
            (status, now_iso(), item_id),
        )
        conn.commit()
    audit("clarity_grade", item_id, "status", transition_note("clarity_grade", str(old.get("status")), status), actor)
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
    return {"title": "净度鉴级", "total": len(rows), "by_status": by}


def page_bundle() -> dict[str, Any]:
    return {
        "service": "clarity_svc.py",
        "title": "净度鉴级",
        "table": "clarity_grade",
        "summary": summarize(),
        "note": "净度鉴级写口只服务本工序；下游可读须走 gem_gate 联读。",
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
    """鉴证台值班核对 1：净度鉴级与邻工序对照。"""
    s = summarize()
    return '净度鉴级核对1 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def gem_check_02() -> str:
    """鉴证台值班核对 2：净度鉴级与邻工序对照。"""
    s = summarize()
    return '净度鉴级核对2 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def gem_check_03() -> str:
    """鉴证台值班核对 3：净度鉴级与邻工序对照。"""
    s = summarize()
    return '净度鉴级核对3 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def gem_check_04() -> str:
    """鉴证台值班核对 4：净度鉴级与邻工序对照。"""
    s = summarize()
    return '净度鉴级核对4 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def gem_check_05() -> str:
    """鉴证台值班核对 5：净度鉴级与邻工序对照。"""
    s = summarize()
    return '净度鉴级核对5 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def gem_check_06() -> str:
    """鉴证台值班核对 6：净度鉴级与邻工序对照。"""
    s = summarize()
    return '净度鉴级核对6 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def gem_check_07() -> str:
    """鉴证台值班核对 7：净度鉴级与邻工序对照。"""
    s = summarize()
    return '净度鉴级核对7 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def gem_check_08() -> str:
    """鉴证台值班核对 8：净度鉴级与邻工序对照。"""
    s = summarize()
    return '净度鉴级核对8 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def gem_check_09() -> str:
    """鉴证台值班核对 9：净度鉴级与邻工序对照。"""
    s = summarize()
    return '净度鉴级核对9 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def gem_check_10() -> str:
    """鉴证台值班核对 10：净度鉴级与邻工序对照。"""
    s = summarize()
    return '净度鉴级核对10 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def gem_check_11() -> str:
    """鉴证台值班核对 11：净度鉴级与邻工序对照。"""
    s = summarize()
    return '净度鉴级核对11 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def gem_check_12() -> str:
    """鉴证台值班核对 12：净度鉴级与邻工序对照。"""
    s = summarize()
    return '净度鉴级核对12 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def gem_check_13() -> str:
    """鉴证台值班核对 13：净度鉴级与邻工序对照。"""
    s = summarize()
    return '净度鉴级核对13 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def gem_check_14() -> str:
    """鉴证台值班核对 14：净度鉴级与邻工序对照。"""
    s = summarize()
    return '净度鉴级核对14 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def gem_check_15() -> str:
    """鉴证台值班核对 15：净度鉴级与邻工序对照。"""
    s = summarize()
    return '净度鉴级核对15 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def gem_check_16() -> str:
    """鉴证台值班核对 16：净度鉴级与邻工序对照。"""
    s = summarize()
    return '净度鉴级核对16 total=' + str(s['total']) + ' by=' + str(s['by_status'])


def gem_bundle() -> list[str]:
    return [fn() for fn in [gem_check_01, gem_check_02, gem_check_03, gem_check_04, gem_check_05, gem_check_06, gem_check_07, gem_check_08, gem_check_09, gem_check_10, gem_check_11, gem_check_12, gem_check_13, gem_check_14, gem_check_15, gem_check_16]]

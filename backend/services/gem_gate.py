# -*- coding: utf-8 -*-
"""琢链只读联检 + 开琢闸（宝石切磨鉴证）。

f04（RG-RUB-04）收口：
- 粗磨完工灯（rough_grind.status == 粗磨完工）是开精琢的唯一前置凭证；
- 完工时写鉴证快照表 gate_snapshot（每石一张凭证，拒回刷）；
- 开琢前复核策略位与 facet_occupancy 占用登记，同颗原石只许一条在琢轨；
- 未完工偷开不入 facet_cut 正式集合，只落 facet_shadow 旁路只读归档（带未完工指纹包）；
- reconcile_facet_board 跨表对账，把「未完工」与「已开琢」拆成不同芯片，绝不发假绿。
"""
from __future__ import annotations

import hashlib
import uuid
from typing import Any

from db import connect, now_iso

ROUGH_DONE = "粗磨完工"
FACET_ACTIVE = "精琢中"
FACET_DONE = "精琢齐"

REASON_TEXT = {
    "OK": "策略位与完工凭证齐备，可开精琢。",
    "STONE_MISSING": "原石号不存在。",
    "STONE_NOT_READY": "原石尚未点收，不得开精琢。",
    "PLAN_MISSING": "尚无切向规划，不得开精琢。",
    "PLAN_NOT_FIXED": "切向仍为试切，正式切向后才许开精琢。",
    "ROUGH_MISSING": "尚无粗磨记录，粗磨未完工，禁止开精琢。",
    "ROUGH_NOT_DONE": "粗磨未完工，完工灯未亮；本链只收粗磨完工，禁止开精琢。",
    "ACTIVE_TRACK_EXISTS": "同颗琢面单轨：已有在琢精琢轨，禁止重复开琢。",
}


class FacetGateError(ValueError):
    """开琢闸拒入异常：携带稳定拒因码与精琢芯片态，写口 / HTTP / 对账共用。"""

    def __init__(
        self,
        reason_code: str,
        reason: str,
        *,
        chip: str = "blocked",
        stone_no: str | None = None,
        extra: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(reason)
        self.reason_code = reason_code
        self.reason = reason
        self.chip = chip
        self.stone_no = stone_no
        self.extra = extra or {}


def gate_fingerprint(parts: dict[str, Any]) -> str:
    """未完工指纹包：对工序关键字段做规范化摘要，供旁路凭证与跨表对账比对。"""
    raw = "|".join(f"{k}={parts[k]}" for k in sorted(parts))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:24]


def _one(sql: str, args: tuple[Any, ...]) -> dict[str, Any] | None:
    with connect() as conn:
        r = conn.execute(sql, args).fetchone()
    return dict(r) if r else None

def latest_stone(stone_no: str):
    return _one("SELECT * FROM stone_intake WHERE stone_no=? ORDER BY id DESC LIMIT 1", (stone_no,))

def latest_plan(stone_no: str):
    return _one("SELECT * FROM cut_plan WHERE stone_no=? ORDER BY id DESC LIMIT 1", (stone_no,))

def latest_rough(stone_no: str):
    return _one("SELECT * FROM rough_grind WHERE stone_no=? ORDER BY id DESC LIMIT 1", (stone_no,))

def latest_facet(stone_no: str):
    return _one("SELECT * FROM facet_cut WHERE stone_no=? ORDER BY id DESC LIMIT 1", (stone_no,))

def latest_clarity(stone_no: str):
    return _one("SELECT * FROM clarity_grade WHERE stone_no=? ORDER BY id DESC LIMIT 1", (stone_no,))

def latest_carat(stone_no: str):
    return _one("SELECT * FROM carat_weigh WHERE stone_no=? ORDER BY id DESC LIMIT 1", (stone_no,))

def latest_mount(stone_no: str):
    return _one("SELECT * FROM mount_issue WHERE stone_no=? ORDER BY id DESC LIMIT 1", (stone_no,))

def latest_cert(stone_no: str):
    return _one("SELECT * FROM cert_seal WHERE stone_no=? ORDER BY id DESC LIMIT 1", (stone_no,))

def stone_ready(stone_no: str) -> bool:
    s = latest_stone(stone_no)
    return bool(s and s.get("status") == "已点收")

def plan_fixed(stone_no: str) -> bool:
    p = latest_plan(stone_no)
    return bool(p and p.get("status") == "正式切向")

def rough_done(stone_no: str) -> bool:
    r = latest_rough(stone_no)
    return bool(r and r.get("status") == "粗磨完工")

def facet_aligned(stone_no: str) -> bool:
    f = latest_facet(stone_no)
    return bool(f and f.get("status") == "精琢齐" and int(f.get("face_count") or 0) >= 52)

def clarity_pass(stone_no: str) -> bool:
    c = latest_clarity(stone_no)
    return bool(c and c.get("status") == "净度已过" and c.get("rank") in ("FL", "VVS", "VS", "SI"))

def carat_done(stone_no: str) -> bool:
    w = latest_carat(stone_no)
    return bool(w and w.get("status") == "已复称")

def mount_issued(stone_no: str) -> bool:
    m = latest_mount(stone_no)
    return bool(m and m.get("status") == "已出证")

def explain_blockers(stone_no: str) -> list[str]:
    reasons: list[str] = []
    s = latest_stone(stone_no)
    if not s:
        return ["原石号不存在"]
    if s.get("status") != "已点收":
        reasons.append("原石仍待点收")
    p = latest_plan(stone_no)
    if not p:
        reasons.append("尚无切向规划")
    elif p.get("status") != "正式切向":
        reasons.append("切向仍为试切")
    r = latest_rough(stone_no)
    if not r:
        reasons.append("尚无粗磨记录")
    elif r.get("status") == "待开磨":
        reasons.append("粗磨尚未开台")
    elif r.get("status") == "粗磨中":
        reasons.append("粗磨仍在进行")
    elif r.get("status") != "粗磨完工":
        reasons.append(f"粗磨状态异常：{r.get('status')}")
    f = latest_facet(stone_no)
    if not f:
        reasons.append("尚无精琢记录")
    elif f.get("status") == "精琢中":
        reasons.append("精琢仍未齐")
    elif f.get("status") != "精琢齐":
        reasons.append("精琢未齐")
    c = latest_clarity(stone_no)
    if not c:
        reasons.append("尚无净度鉴级")
    elif c.get("status") == "待鉴":
        reasons.append("净度仍待鉴")
    elif c.get("status") == "退琢":
        reasons.append("净度判为退琢")
    elif c.get("status") != "净度已过":
        reasons.append("净度未过")
    w = latest_carat(stone_no)
    if not w:
        reasons.append("尚无克拉复称")
    elif w.get("status") != "已复称":
        reasons.append("克拉未复称")
    m = latest_mount(stone_no)
    if not m:
        reasons.append("尚无镶托出证")
    elif m.get("status") != "已出证":
        reasons.append("镶托仍为草稿")
    return reasons

def can_seal_cert(stone_no: str) -> dict[str, Any]:
    blockers = explain_blockers(stone_no)
    return {"ok": not blockers, "blockers": blockers, "stone_no": stone_no}

def snapshot(stone_no: str) -> dict[str, Any]:
    return {
        "stone_no": stone_no,
        "stone": latest_stone(stone_no),
        "plan": latest_plan(stone_no),
        "rough": latest_rough(stone_no),
        "facet": latest_facet(stone_no),
        "clarity": latest_clarity(stone_no),
        "carat": latest_carat(stone_no),
        "mount": latest_mount(stone_no),
        "cert": latest_cert(stone_no),
        "flags": {
            "stone_ok": stone_ready(stone_no),
            "plan_ok": plan_fixed(stone_no),
            "rough_ok": rough_done(stone_no),
            "facet_ok": facet_aligned(stone_no),
            "clarity_ok": clarity_pass(stone_no),
            "carat_ok": carat_done(stone_no),
            "mount_ok": mount_issued(stone_no),
        },
        "blockers": explain_blockers(stone_no),
    }

def lab_overview() -> dict[str, Any]:
    with connect() as conn:
        stones = [dict(r) for r in conn.execute(
            "SELECT stone_no, status FROM stone_intake ORDER BY id DESC LIMIT 40"
        ).fetchall()]
        pending_rough = int(conn.execute(
            "SELECT COUNT(*) AS c FROM rough_grind WHERE status!='粗磨完工'"
        ).fetchone()["c"])
        draft_cert = int(conn.execute(
            "SELECT COUNT(*) AS c FROM cert_seal WHERE status='草稿证书'"
        ).fetchone()["c"])
        reject = int(conn.execute(
            "SELECT COUNT(*) AS c FROM clarity_grade WHERE status='退琢'"
        ).fetchone()["c"])
    risky = [
        {"stone_no": x["stone_no"], "blockers": explain_blockers(x["stone_no"])}
        for x in stones[:15]
        if explain_blockers(x["stone_no"])
    ]
    return {
        "stones": stones,
        "pending_rough": pending_rough,
        "draft_certs": draft_cert,
        "reject_clarity": reject,
        "risky": risky,
        "note": "总览只读；非纺织/渥堆字段。",
    }

def triage_queue(limit: int = 20) -> list[dict[str, Any]]:
    with connect() as conn:
        rows = [str(r["stone_no"]) for r in conn.execute(
            "SELECT stone_no FROM stone_intake ORDER BY id DESC LIMIT ?", (limit,)
        ).fetchall()]
    out: list[dict[str, Any]] = []
    for stone_no in rows:
        blockers = explain_blockers(stone_no)
        if blockers:
            out.append({"stone_no": stone_no, "blocker_count": len(blockers), "top": blockers[:3]})
    out.sort(key=lambda x: (-x["blocker_count"], x["stone_no"]))
    return out

def gem_report(stone_no: str) -> dict[str, Any]:
    return {
        "stone_no": stone_no,
        "snapshot": snapshot(stone_no),
        "seal": can_seal_cert(stone_no),
        "blockers": explain_blockers(stone_no),
    }

def self_check() -> dict[str, Any]:
    return {
        "helpers": [
            "stone_ready", "plan_fixed", "rough_done", "facet_aligned",
            "clarity_pass", "carat_done", "mount_issued", "explain_blockers", "can_seal_cert",
        ],
    }


# ---------------------------------------------------------------------------
# f04 开琢闸：粗磨完工灯 / 鉴证快照凭证 / 策略位 + 占用登记 / 旁路影子归档
# ---------------------------------------------------------------------------

def rough_completion_lamp(stone_no: str) -> dict[str, Any]:
    """粗磨完工灯（rough_svc 与精琢闸共用的完工标记读口）。"""
    r = latest_rough(stone_no)
    voucher = _one("SELECT * FROM gate_snapshot WHERE stone_no=? ORDER BY id DESC LIMIT 1", (stone_no,))
    if not r:
        return {
            "stone_no": stone_no, "rough_no": None, "status": None, "done": False,
            "lamp": "缺粗磨记录，完工灯灭", "voucher": None,
        }
    done = r.get("status") == ROUGH_DONE
    return {
        "stone_no": stone_no,
        "rough_no": r.get("rough_no"),
        "status": r.get("status"),
        "done": done,
        "lamp": "粗磨完工灯亮" if done else f"粗磨完工灯灭（{r.get('status')}）",
        "updated_at": r.get("updated_at"),
        "voucher": voucher,
    }


def rough_voucher_fingerprint(rough: dict[str, Any]) -> str:
    return gate_fingerprint({
        "stage": "rough_done",
        "stone_no": rough.get("stone_no"),
        "rough_no": rough.get("rough_no"),
        "rough_status": rough.get("status"),
        "rough_updated_at": rough.get("updated_at"),
        "grit": rough.get("grit"),
    })


def issue_rough_voucher_tx(conn: Any, rough: dict[str, Any], actor: str = "system") -> dict[str, Any]:
    """在粗磨状态更新的同一事务内写鉴证快照完工凭证；同石已有凭证则拒回刷、不覆盖。"""
    ts = now_iso()
    existing = conn.execute(
        "SELECT * FROM gate_snapshot WHERE stone_no=?", (rough["stone_no"],)
    ).fetchone()
    if existing is not None:
        return {"voucher": dict(existing), "issued": False, "replayed": True}
    fp = rough_voucher_fingerprint(rough)
    voucher_no = "VSNAP-" + str(rough["stone_no"]).replace("-", "").replace("_", "")
    cur = conn.execute(
        "INSERT INTO gate_snapshot(voucher_no, stone_no, stage, rough_no, rough_status, fingerprint,"
        " detail, actor, created_at, updated_at) VALUES (?,?, 'rough_done',?,?,?,?,?,?,?)",
        (
            voucher_no, rough["stone_no"], rough.get("rough_no"), rough.get("status"), fp,
            f"完工凭证：{rough.get('rough_no')} 状态 {rough.get('status')}（{fp}）",
            actor or "system", ts, ts,
        ),
    )
    row = conn.execute("SELECT * FROM gate_snapshot WHERE id=?", (int(cur.lastrowid),)).fetchone()
    return {"voucher": dict(row), "issued": True, "replayed": False}


def issue_completion_voucher(stone_no: str, actor: str = "system") -> dict[str, Any]:
    """独立签发口：粗磨必须已完工，否则拒写凭证（未完工不得造完工凭证）。"""
    r = latest_rough(stone_no)
    if not r:
        raise FacetGateError("ROUGH_MISSING", f"原石 {stone_no} 尚无粗磨记录，不能写完工凭证。",
                             chip="blocked", stone_no=stone_no)
    if r.get("status") != ROUGH_DONE:
        raise FacetGateError(
            "ROUGH_NOT_DONE",
            f"粗磨未完工：{r.get('rough_no')} 当前状态「{r.get('status')}」，完工凭证拒写。",
            chip="blocked", stone_no=stone_no,
        )
    with connect() as conn:
        result = issue_rough_voucher_tx(conn, r, actor)
        conn.commit()
    return result


def _deny(code: str, reason: str, chip: str, **extra: Any) -> dict[str, Any]:
    d: dict[str, Any] = {"allowed": False, "reason_code": code, "reason": reason, "chip": chip}
    d.update(extra)
    return d


def _decision_for_parts(
    stone_no: str,
    *,
    stone: dict[str, Any] | None,
    plan: dict[str, Any] | None,
    rough: dict[str, Any] | None,
    occupancy: dict[str, Any] | None,
    facets: list[dict[str, Any]],
) -> dict[str, Any]:
    """开琢前置策略位复核：点收 → 正式切向 → 粗磨完工灯 → 同颗单轨占用。"""
    if stone is None:
        return _deny("STONE_MISSING", REASON_TEXT["STONE_MISSING"], "blocked")
    if stone.get("status") != "已点收":
        return _deny(
            "STONE_NOT_READY",
            f"原石 {stone_no} 仍为「{stone.get('status')}」，未点收不得开精琢。",
            "blocked",
        )
    if plan is None:
        return _deny("PLAN_MISSING", f"原石 {stone_no} 尚无切向规划，不得开精琢。", "blocked")
    if plan.get("status") != "正式切向":
        return _deny(
            "PLAN_NOT_FIXED",
            f"切向规划 {plan.get('plan_no')} 仍为「{plan.get('status')}」；须正式切向后才开精琢。",
            "blocked",
        )
    if rough is None:
        return _deny("ROUGH_MISSING", REASON_TEXT["ROUGH_MISSING"], "blocked")
    if rough.get("status") != ROUGH_DONE:
        return _deny(
            "ROUGH_NOT_DONE",
            f"粗磨未完工：{rough.get('rough_no')} 当前状态「{rough.get('status')}」，完工灯未亮；"
            "本链只收粗磨完工，禁止开精琢。",
            "blocked",
        )
    active = [f for f in facets if f.get("status") == FACET_ACTIVE]
    if occupancy is not None or active:
        fno = (occupancy or {}).get("facet_no") or (active[-1].get("facet_no") if active else None)
        return _deny(
            "ACTIVE_TRACK_EXISTS",
            f"同颗琢面单轨：{stone_no} 已有在琢精琢轨 {fno}（精琢中），两端不得重复开琢。",
            "tracked",
        )
    if facets:
        latest = facets[-1]  # 调用方按 id 升序传入
        return _deny(
            "ACTIVE_TRACK_EXISTS",
            f"同颗琢面单轨：{stone_no} 已有精琢轨 {latest.get('facet_no')}"
            f"（{latest.get('status')}），轨道已立，不得重复开琢。",
            "tracked",
        )
    return {
        "allowed": True,
        "reason_code": "OK",
        "reason": REASON_TEXT["OK"],
        "chip": "openable",
    }


def _check_open_with_conn(conn: Any, stone_no: str) -> dict[str, Any]:
    stone = conn.execute(
        "SELECT * FROM stone_intake WHERE stone_no=? ORDER BY id DESC LIMIT 1", (stone_no,)
    ).fetchone()
    plan = conn.execute(
        "SELECT * FROM cut_plan WHERE stone_no=? ORDER BY id DESC LIMIT 1", (stone_no,)
    ).fetchone()
    rough = conn.execute(
        "SELECT * FROM rough_grind WHERE stone_no=? ORDER BY id DESC LIMIT 1", (stone_no,)
    ).fetchone()
    voucher = conn.execute(
        "SELECT * FROM gate_snapshot WHERE stone_no=? ORDER BY id DESC LIMIT 1", (stone_no,)
    ).fetchone()
    occupancy = conn.execute(
        "SELECT * FROM facet_occupancy WHERE stone_no=? AND state='占用' ORDER BY id DESC LIMIT 1",
        (stone_no,),
    ).fetchone()
    facet_rows = conn.execute(
        "SELECT * FROM facet_cut WHERE stone_no=? ORDER BY id", (stone_no,)
    ).fetchall()
    rough_d = dict(rough) if rough else None
    if rough_d is not None:
        rough_d["done"] = rough_d.get("status") == ROUGH_DONE
        rough_d["lamp"] = "粗磨完工灯亮" if rough_d["done"] else f"粗磨完工灯灭（{rough_d.get('status')}）"
    facets_d = [dict(f) for f in facet_rows]
    decision = _decision_for_parts(
        stone_no,
        stone=dict(stone) if stone else None,
        plan=dict(plan) if plan else None,
        rough=rough_d,
        occupancy=dict(occupancy) if occupancy else None,
        facets=facets_d,
    )
    decision["stone_no"] = stone_no
    decision["rough"] = rough_d
    decision["voucher"] = dict(voucher) if voucher else None
    decision["occupancy"] = dict(occupancy) if occupancy else None
    decision["active_facet"] = next(
        (dict(f) for f in reversed(facet_rows) if f["status"] == FACET_ACTIVE), None
    )
    return decision


def facet_open_check(stone_no: str) -> dict[str, Any]:
    """开琢闸联检（只读）：返回 allowed / reason_code / reason / chip 与联表上下文。"""
    with connect() as conn:
        return _check_open_with_conn(conn, stone_no)


def shadow_list(limit: int = 200) -> list[dict[str, Any]]:
    """琢台旁路凭证侧栏：未完工偷琢/拒因影子归档（旁层只读，无改写口）。"""
    with connect() as conn:
        rows = conn.execute(
            "SELECT * FROM facet_shadow ORDER BY id DESC LIMIT ?", (int(limit),)
        ).fetchall()
    return [dict(r) for r in rows]


def archive_denied_open(
    stone_no: str,
    decision: dict[str, Any],
    payload: dict[str, Any],
    actor: str = "system",
) -> dict[str, Any]:
    """把被闸拒绝的开琢尝试记入旁路影子归档，携带未完工指纹包与拒因。"""
    rough = decision.get("rough") or {}
    fingerprint = gate_fingerprint({
        "kind": "open_denied",
        "stone_no": stone_no,
        "rough_no": rough.get("rough_no"),
        "rough_status": rough.get("status"),
        "rough_updated_at": rough.get("updated_at"),
        "attempt_facet_no": (payload or {}).get("facet_no"),
        "reason_code": decision.get("reason_code"),
    })
    shadow_no = "SHD-" + uuid.uuid4().hex[:12].upper()
    ts = now_iso()
    with connect() as conn:
        cur = conn.execute(
            "INSERT INTO facet_shadow(shadow_no, stone_no, rough_no, rough_status, fingerprint,"
            " reason_code, reason, request_facet_no, track, kind, actor, created_at)"
            " VALUES (?,?,?,?,?,?,?,?, 'shadow','open_denied',?,?)",
            (
                shadow_no, stone_no, rough.get("rough_no"), rough.get("status"), fingerprint,
                decision.get("reason_code", "GATE_DENIED"), decision.get("reason", ""),
                (payload or {}).get("facet_no"), actor or "system", ts,
            ),
        )
        conn.commit()
        row = conn.execute("SELECT * FROM facet_shadow WHERE id=?", (int(cur.lastrowid),)).fetchone()
    return dict(row) if row else {"shadow_no": shadow_no, "fingerprint": fingerprint}


def cross_table_check() -> dict[str, Any]:
    """跨表联查：facet_cut 正式琢面 × rough_grind 最新完工灯 × 占用登记 × 影子归档。"""
    with connect() as conn:
        facet_rough = [
            dict(r) for r in conn.execute(
                """
                SELECT f.id AS facet_id, f.facet_no, f.stone_no, f.status AS facet_status,
                       f.face_count, f.actor AS facet_actor, f.created_at AS facet_created_at,
                       r.rough_no, r.status AS rough_status, r.id AS rough_id
                FROM facet_cut f
                LEFT JOIN rough_grind r ON r.id = (
                    SELECT MAX(id) FROM rough_grind WHERE stone_no = f.stone_no
                )
                ORDER BY f.id
                """
            ).fetchall()
        ]
        occupancies = [dict(r) for r in conn.execute("SELECT * FROM facet_occupancy ORDER BY id").fetchall()]
    split_brain: list[dict[str, Any]] = []
    legit_tracks: list[dict[str, Any]] = []
    for row in facet_rough:
        item = dict(row)
        item["rough_done"] = row.get("rough_status") == ROUGH_DONE
        (legit_tracks if item["rough_done"] else split_brain).append(item)
    board = reconcile_facet_board()
    return {
        "split_brain": split_brain,
        "legit_tracks": legit_tracks,
        "occupancy": occupancies,
        "duplicate_tracks": board["duplicate_tracks"],
        "shadow_archive": board["denied_archive"],
        "summary": {
            "facet_rows": len(facet_rough),
            "split_brain_rows": len(split_brain),
            "legit_tracks": len(legit_tracks),
            "occupancy_rows": len(occupancies),
            "shadow_rows": len(board["denied_archive"]),
            "duplicate_tracks": len(board["duplicate_tracks"]),
        },
    }


def reconcile_facet_board() -> dict[str, Any]:
    """精琢轨道对账板：读集合只认被选边，未完工与已开琢拆成不同芯片/名单。"""
    with connect() as conn:
        stones = [dict(r) for r in conn.execute("SELECT * FROM stone_intake").fetchall()]
        plans = [dict(r) for r in conn.execute("SELECT * FROM cut_plan ORDER BY id").fetchall()]
        roughs = [dict(r) for r in conn.execute("SELECT * FROM rough_grind ORDER BY id").fetchall()]
        facets = [dict(r) for r in conn.execute("SELECT * FROM facet_cut ORDER BY id").fetchall()]
        vouchers = [dict(r) for r in conn.execute("SELECT * FROM gate_snapshot").fetchall()]
        occupancies = [dict(r) for r in conn.execute("SELECT * FROM facet_occupancy ORDER BY id").fetchall()]
        shadows = [dict(r) for r in conn.execute("SELECT * FROM facet_shadow ORDER BY id DESC").fetchall()]

    latest_rough: dict[str, dict[str, Any]] = {}
    latest_plan: dict[str, dict[str, Any]] = {}
    for r in roughs:  # id 升序，后者覆盖即最新
        latest_rough[r["stone_no"]] = r
    for p in plans:
        latest_plan[p["stone_no"]] = p
    stone_by_no = {s["stone_no"]: s for s in stones}
    voucher_by_stone = {v["stone_no"]: v for v in vouchers}
    active_occ_by_stone = {o["stone_no"]: o for o in occupancies if o.get("state") == "占用"}

    stone_nos = set(stone_by_no)
    for coll in (latest_rough, latest_plan, voucher_by_stone, active_occ_by_stone):
        stone_nos.update(coll.keys())
    stone_nos.update(f["stone_no"] for f in facets)
    stone_nos.update(s["stone_no"] for s in shadows)

    chips: dict[str, dict[str, Any]] = {}
    openable: list[str] = []
    blocked: list[dict[str, Any]] = []
    started: list[dict[str, Any]] = []
    finished: list[dict[str, Any]] = []
    unfinished_shadows: list[dict[str, Any]] = []
    duplicate_tracks: list[dict[str, Any]] = []

    for stone_no in sorted(stone_nos):
        rough = latest_rough.get(stone_no)
        rough_done = bool(rough and rough.get("status") == ROUGH_DONE)
        stone_facets = [f for f in facets if f["stone_no"] == stone_no]
        active_facets = [f for f in stone_facets if f.get("status") == FACET_ACTIVE]
        done_facets = [f for f in stone_facets if f.get("status") == FACET_DONE]
        occupancy = active_occ_by_stone.get(stone_no)
        voucher = voucher_by_stone.get(stone_no)

        if len(active_facets) > 1:
            duplicate_tracks.append({
                "stone_no": stone_no,
                "active_count": len(active_facets),
                "facet_nos": [f["facet_no"] for f in active_facets],
            })

        base = {
            "stone_no": stone_no,
            "rough_no": rough.get("rough_no") if rough else None,
            "rough_status": rough.get("status") if rough else None,
            "rough_done": rough_done,
            "voucher_no": voucher.get("voucher_no") if voucher else None,
            "active_facet_no": (
                occupancy.get("facet_no") if occupancy else
                (active_facets[-1].get("facet_no") if active_facets else None)
            ),
        }

        # 红账优先：facet_cut 里有琢面行、但最新粗磨灯未亮 → 未完工影子，绝不可发绿。
        illegal = [f for f in stone_facets if not rough_done]
        if illegal:
            for f in illegal:
                unfinished_shadows.append({
                    **f,
                    "rough_no": rough.get("rough_no") if rough else None,
                    "rough_status": rough.get("status") if rough else None,
                    "rough_done": rough_done,
                })
            chip = {
                **base,
                "chip": "blocked",
                "openable": False,
                "reason_code": "ROUGH_NOT_DONE",
                "reason": (
                    f"粗磨未完工：{rough.get('rough_no') if rough else stone_no} 当前状态"
                    f"「{rough.get('status') if rough else '无粗磨记录'}」，却已有琢面行 "
                    f"{[f['facet_no'] for f in illegal]}；按未完工影子红账拦截，不得标可开琢。"
                ),
                "label": "未完工拦截·影子红账",
            }
            chips[stone_no] = chip
            blocked.append(chip)
            continue

        # 已立轨的石头按单轨归「已开琢」，不与可开琢绿名单重复。
        if occupancy is not None or active_facets:
            chip = {
                **base,
                "chip": "tracked",
                "openable": False,
                "reason_code": "ACTIVE_TRACK_EXISTS",
                "reason": (
                    f"同颗琢面单轨：{stone_no} 在琢轨 "
                    f"{base['active_facet_no'] or '（占用登记）'}（精琢中），不得重复开琢。"
                ),
                "label": "已开琢·单轨在琢",
            }
            chips[stone_no] = chip
            started.append(chip)
            continue
        if done_facets:
            done_nos = [f["facet_no"] for f in done_facets]
            chip = {
                **base,
                "chip": "done",
                "openable": False,
                "reason_code": "FACET_COMPLETE",
                "reason": f"{stone_no} 精琢轨已齐 {done_nos}，单轨闭环，不得重复开琢。",
                "label": "已开琢·精琢齐",
            }
            chips[stone_no] = chip
            finished.append(chip)
            continue

        # 尚无任何琢面轨：走点收/切向/粗磨完工前置联检，决定可开琢绿还是拦截红。
        decision = _decision_for_parts(
            stone_no,
            stone=stone_by_no.get(stone_no),
            plan=latest_plan.get(stone_no),
            rough=rough,
            occupancy=occupancy,
            facets=stone_facets,
        )
        label_map = {
            "openable": "可开琢·绿",
            "blocked": "未完工拦截·红",
            "tracked": "已开琢·单轨在琢",
        }
        chip = {**base, "chip": decision["chip"], "openable": bool(decision["allowed"]),
                "reason_code": decision["reason_code"], "reason": decision["reason"],
                "label": label_map.get(decision["chip"], decision["chip"])}
        chips[stone_no] = chip
        if decision["allowed"]:
            openable.append(stone_no)
        else:
            blocked.append(chip)

    return {
        "generated_at": now_iso(),
        "chips": chips,
        "openable": sorted(openable),
        "blocked": blocked,
        "started": started,
        "finished": finished,
        "unfinished_shadows": unfinished_shadows,
        "denied_archive": shadows,
        "duplicate_tracks": duplicate_tracks,
        "counts": {
            "stones": len(stone_by_no),
            "official_facet_rows": len(facets),
            "shadow_archive_rows": len(shadows),
            "blocked_stones": len(blocked),
            "openable_stones": len(openable),
            "started_stones": len(started),
            "duplicate_tracks": len(duplicate_tracks),
            "unfinished_shadow_rows": len(unfinished_shadows),
        },
        "note": "精琢读集合只认被选边：正式轨=粗磨完工凭证+占用登记的 facet_cut；"
                "未完工/偷琢归 facet_shadow 旁层只读归档；列表把未完工与已开琢拆开。",
    }

#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""patrol_gf_f04 · RG-RUB-04 五页巡页 + 跨表联检取证（f04）。

顺序按工单：精琢面 → 粗磨台 → 切向规划 → 净度鉴级 → 证书封存。
每页核验 HTML 可达、静态资源为新版、列表 API 可读，并对 RG-RUB-04 / ST-RUB-04
做 gem_gate 联读与对账板核对。仅用标准库；退出码 0=全部巡检项通过。
"""
from __future__ import annotations

import argparse
import json
import sys
import urllib.error
import urllib.request
import http.cookiejar

STONE_NO = "ST-RUB-04"

PAGES = [
    {"slug": "facets", "title": "精琢面", "api": "facets",
     "html_markers": ["精琢面", 'id="facet-board"', "pages/facets.js"],
     "asset": "/static/js/pages/facets.js", "asset_markers": ["boardHost", "facet-board"]},
    {"slug": "roughs", "title": "粗磨台", "api": "roughs",
     "html_markers": ["粗磨台", "pages/roughs.js"],
     "asset": "/static/js/pages/roughs.js", "asset_markers": ["roughs"]},
    {"slug": "plans", "title": "切向规划", "api": "plans",
     "html_markers": ["切向规划", "pages/plans.js"],
     "asset": "/static/js/pages/plans.js", "asset_markers": ["plans"]},
    {"slug": "clarities", "title": "净度鉴级", "api": "clarities",
     "html_markers": ["净度鉴级", "pages/clarities.js"],
     "asset": "/static/js/pages/clarities.js", "asset_markers": ["clarities"]},
    {"slug": "certificates", "title": "证书封存", "api": "certificates",
     "html_markers": ["证书封存", "pages/certificates.js"],
     "asset": "/static/js/pages/certificates.js", "asset_markers": ["certificates"]},
]


class Client:
    def __init__(self, base: str):
        self.base = base.rstrip("/")
        self.jar = http.cookiejar.CookieJar()
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.jar))

    def get(self, path: str):
        req = urllib.request.Request(self.base + path, headers={"Accept": "application/json,text/html"})
        try:
            with self.opener.open(req, timeout=30) as resp:
                raw = resp.read().decode("utf-8", "replace")
                ctype = resp.headers.get("Content-Type", "")
                return resp.status, raw, ctype
        except urllib.error.HTTPError as exc:
            return exc.code, exc.read().decode("utf-8", "replace"), exc.headers.get("Content-Type", "")

    def post_json(self, path: str, body: dict):
        data = json.dumps(body, ensure_ascii=False).encode("utf-8")
        req = urllib.request.Request(
            self.base + path, data=data,
            headers={"Content-Type": "application/json; charset=utf-8", "Accept": "application/json"},
            method="POST")
        try:
            with self.opener.open(req, timeout=30) as resp:
                raw = resp.read().decode("utf-8")
                return resp.status, json.loads(raw)
        except urllib.error.HTTPError as exc:
            raw = exc.read().decode("utf-8", "replace")
            try:
                return exc.code, json.loads(raw)
            except json.JSONDecodeError:
                return exc.code, {"detail": raw}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base-url", default="http://127.0.0.1:13703")
    ap.add_argument("--username", default="dispatcher")
    ap.add_argument("--password", default="gemfacet")
    args = ap.parse_args()

    c = Client(args.base_url)
    st, data = c.post_json("/api/login", {"username": args.username, "password": args.password})
    if st != 200 or not data.get("ok"):
        print(f"[FATAL] 登录失败 HTTP {st}: {data}")
        return 2
    print(f"登录成功：{data.get('user', {}).get('label')}（{data.get('user', {}).get('username')}）")

    failures: list[str] = []

    def check(name: str, ok: bool, detail: str = "") -> None:
        print(f"[{'PASS' if ok else 'FAIL'}] {name}" + (f" :: {detail}" if detail else ""))
        if not ok:
            failures.append(name)

    # 公共静态资源：新版对账渲染器与样式
    st, common_js, _ = c.get("/static/js/common.js")
    check("静态 common.js 含轨道板渲染器", st == 200 and "renderTrackBoard" in common_js, f"HTTP {st}")
    st, css, _ = c.get("/static/css/gemfacet.css")
    check("静态 gemfacet.css 含 gf-chip 芯片样式", st == 200 and "gf-chip-bad" in css, f"HTTP {st}")

    api_cache: dict[str, list[dict]] = {}
    for page in PAGES:
        slug, title, api = page["slug"], page["title"], page["api"]
        st, html, _ = c.get(f"/{slug}")
        markers_ok = st == 200 and all(m in html for m in page["html_markers"])
        check(f"巡页 {title}（/{slug}）HTML 与关键挂载", markers_ok, f"HTTP {st} markers={page['html_markers']}")
        st, asset, _ = c.get(page["asset"])
        asset_ok = st == 200 and all(m in asset for m in page["asset_markers"])
        check(f"巡页 {title} 脚本资源为新版", asset_ok, f"{page['asset']} HTTP {st}")
        st, raw, _ = c.get(f"/api/{api}")
        try:
            payload = json.loads(raw)
            items = payload.get("items", [])
            api_cache[api] = items
            check(f"巡页 {title} 列表 API 可读", st == 200 and isinstance(items, list), f"HTTP {st} rows={len(items)}")
        except json.JSONDecodeError:
            check(f"巡页 {title} 列表 API 可读", False, f"HTTP {st} 非 JSON")

    # RG-RUB-04 跨表联检（精琢席四下 + 五页账实）
    rough_rows = [r for r in api_cache.get("roughs", []) if r.get("rough_no") == "RG-RUB-04"]
    check("粗磨台对完工标记：RG-RUB-04 = 粗磨中（灯灭）",
          bool(rough_rows) and rough_rows[0].get("status") == "粗磨中",
          str([(r.get("rough_no"), r.get("status")) for r in rough_rows]))

    plan_rows = [r for r in api_cache.get("plans", []) if r.get("plan_no") == "PL-RUB-04"]
    check("切向规划页：PL-RUB-04 = 正式切向",
          bool(plan_rows) and plan_rows[0].get("status") == "正式切向",
          str([(r.get("plan_no"), r.get("status")) for r in plan_rows]))

    facet_rows = [r for r in api_cache.get("facets", []) if r.get("stone_no") == STONE_NO]
    check("精琢面册：ST-RUB-04 无正式琢面现行行（未完工不得落册）", facet_rows == [],
          f"rows={[(r.get('facet_no'), r.get('status')) for r in facet_rows]}")

    clarity_rows = [r for r in api_cache.get("clarities", []) if r.get("stone_no") == STONE_NO]
    cert_rows = [r for r in api_cache.get("certificates", []) if r.get("stone_no") == STONE_NO]
    check("净度鉴级页：ST-RUB-04 尚无鉴级（链未到）", clarity_rows == [], f"rows={len(clarity_rows)}")
    check("证书封存页：ST-RUB-04 尚无证书（链未到）", cert_rows == [], f"rows={len(cert_rows)}")

    st, raw, _ = c.get(f"/api/gem/{STONE_NO}/facet-check")
    check_json = json.loads(raw) if st == 200 else {}
    check("gem_gate 联检：facet-check 拒因 ROUGH_NOT_DONE / blocked",
          check_json.get("allowed") is False and check_json.get("reason_code") == "ROUGH_NOT_DONE"
          and check_json.get("chip") == "blocked",
          f"{check_json.get('reason_code')} {check_json.get('reason')}")

    st, raw, _ = c.get(f"/api/gem/{STONE_NO}/rough-lamp")
    lamp = json.loads(raw) if st == 200 else {}
    check("gem_gate 粗磨完工灯读口：done=false", lamp.get("done") is False, f"lamp={lamp.get('lamp')}")

    st, raw, _ = c.get("/api/gem/facet-board")
    board = json.loads(raw) if st == 200 else {}
    chip = (board.get("chips") or {}).get(STONE_NO, {})
    check("精琢对账板：RG-RUB-04 芯片 blocked 且不发绿",
          chip.get("chip") == "blocked" and chip.get("openable") is False
          and STONE_NO not in board.get("openable", []),
          f"chip={chip.get('chip')} openable={chip.get('openable')}")

    st, raw, _ = c.get(f"/api/stone/{STONE_NO}/report")
    report = json.loads(raw) if st == 200 else {}
    blockers = (report.get("blockers") or [])
    check("原石报告联读：阻断链含粗磨未完工", any("粗磨" in b for b in blockers), f"blockers={blockers[:4]}")

    st, raw, _ = c.get("/api/gem/shadow-reconcile")
    xc = json.loads(raw) if st == 200 else {}
    check("跨表影子联查口可用且返回分裂账/归档计数",
          "split_brain" in xc and "shadow_archive" in xc and "summary" in xc,
          f"summary={xc.get('summary')}")

    print(f"\n巡页结论：{len(failures)} 项失败" + (f" -> {failures}" if failures else "，五页 + 联检全部通过。"))
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())

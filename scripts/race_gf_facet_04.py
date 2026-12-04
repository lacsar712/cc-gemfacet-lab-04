#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""race_gf_facet_04 · RG-RUB-04 双请求两路并发开琢脚本（f04 争用取证）。

场景：RG-RUB-04（粗磨号）→ 原石 ST-RUB-04 粗磨「粗磨中」未完工。
两台琢机（两个独立登录会话）在同一屏障点同时 POST /api/facets 开琢：

  模式 unfinished（默认，本档主证）：粗磨保持未完工
      → 两路都必须被开琢闸拒绝（reason_code=ROUGH_NOT_DONE），
        facet_cut 不得出现本次两路的琢面行，对账板该石 chip=blocked、openable=false，
        旁路影子归档留下两条带指纹包的拒痕。

  模式 track：先把 RG-RUB-04 走粗磨完工写口（同事务落鉴证快照凭证），
      再两路并发开琢（琢面号带本次运行戳，互不相同）
      → 至多一路 200；同颗 ST-RUB-04 的「精琢中」现行行恒为 1（单轨），
        败路 reason_code=ACTIVE_TRACK_EXISTS；对账板 duplicate_tracks 为空。

用法：
  python3 scripts/race_gf_facet_04.py --base-url http://127.0.0.1:13703 --mode all
退出码：全部收口断言通过为 0，否则 1。仅用标准库。
"""
from __future__ import annotations

import argparse
import json
import sys
import threading
import time
import urllib.error
import urllib.request
import http.cookiejar
from pathlib import Path

STONE_NO = "ST-RUB-04"
ROUGH_NO = "RG-RUB-04"
PLAN_NO = "PL-RUB-04"
STONE_BODY = {
    "stone_no": STONE_NO,
    "origin": "缅甸抹谷·红宝石",
    "carat_raw": 4.18,
    "status": "已点收",
    "note": "RG-RUB-04 f04 双路争用夹具",
}
PLAN_BODY = {
    "plan_no": PLAN_NO,
    "stone_no": STONE_NO,
    "cut_style": "枕形明亮式",
    "status": "正式切向",
    "note": "RG-RUB-04 切向已定档",
}
ROUGH_BODY = {
    "rough_no": ROUGH_NO,
    "stone_no": STONE_NO,
    "plan_no": PLAN_NO,
    "grit": 280.0,
    "status": "粗磨中",
    "note": "RG-RUB-04 粗磨未完工",
}


class ApiClient:
    def __init__(self, base_url: str):
        self.base = base_url.rstrip("/")
        self.cookie_jar = http.cookiejar.CookieJar()
        self.opener = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(self.cookie_jar)
        )

    def request(self, method: str, path: str, body: dict | None = None, timeout: int = 30):
        url = self.base + path
        data = None
        headers = {"Accept": "application/json"}
        if body is not None:
            data = json.dumps(body, ensure_ascii=False).encode("utf-8")
            headers["Content-Type"] = "application/json; charset=utf-8"
        req = urllib.request.Request(url, data=data, headers=headers, method=method)
        try:
            with self.opener.open(req, timeout=timeout) as resp:
                raw = resp.read().decode("utf-8")
                return resp.status, (json.loads(raw) if raw else {})
        except urllib.error.HTTPError as exc:
            raw = exc.read().decode("utf-8", "replace")
            try:
                payload = json.loads(raw)
            except json.JSONDecodeError:
                payload = {"detail": raw}
            return exc.code, payload

    def login(self, username: str, password: str) -> None:
        status, data = self.request("POST", "/api/login", {"username": username, "password": password})
        if status != 200 or not data.get("ok"):
            raise RuntimeError(f"登录失败 {username}: HTTP {status} {data}")


def _find_item(client: ApiClient, resource: str, no_field: str, no_value: str) -> dict | None:
    status, data = client.request("GET", f"/api/{resource}")
    if status != 200:
        raise RuntimeError(f"GET /api/{resource} 失败: {status} {data}")
    for item in data.get("items", []):
        if item.get(no_field) == no_value:
            return item
    return None


def ensure_fixture(client: ApiClient) -> dict:
    """幂等立 RG-RUB-04 链：石 → 正式切向 → 粗磨记录。返回粗磨行。"""
    if _find_item(client, "stones", "stone_no", STONE_NO) is None:
        st, sd = client.request("POST", "/api/stones", STONE_BODY)
        if st not in (200, 400) or (st == 400 and "UNIQUE" not in json.dumps(sd, ensure_ascii=False)):
            raise RuntimeError(f"建原石失败: {st} {sd}")
    if _find_item(client, "plans", "plan_no", PLAN_NO) is None:
        st, sd = client.request("POST", "/api/plans", PLAN_BODY)
        if st not in (200, 400):
            raise RuntimeError(f"建切向规划失败: {st} {sd}")
    rough = _find_item(client, "roughs", "rough_no", ROUGH_NO)
    if rough is None:
        st, sd = client.request("POST", "/api/roughs", ROUGH_BODY)
        if st != 200:
            raise RuntimeError(f"建粗磨记录失败: {st} {sd}")
        rough = _find_item(client, "roughs", "rough_no", ROUGH_NO)
    if rough is None:
        raise RuntimeError("粗磨记录 RG-RUB-04 建立后读取失败")
    return rough


def set_rough_status(client: ApiClient, rough_id: int, status: str) -> dict:
    st, data = client.request("POST", f"/api/roughs/{rough_id}/status", {"status": status})
    if st != 200 or not data.get("ok"):
        raise RuntimeError(f"粗磨状态置为 {status} 失败: HTTP {st} {data}")
    return data["item"]


def fetch_board(client: ApiClient) -> dict:
    st, data = client.request("GET", "/api/gem/facet-board")
    if st != 200:
        raise RuntimeError(f"对账板读取失败: {st} {data}")
    return data


def fetch_facets_for_stone(client: ApiClient) -> list[dict]:
    st, data = client.request("GET", "/api/facets")
    if st != 200:
        raise RuntimeError(f"精琢列表读取失败: {st} {data}")
    return [r for r in data.get("items", []) if r.get("stone_no") == STONE_NO]


def concurrent_open_two_ends(base_url: str, username: str, password: str, facet_nos: list[str]):
    """两个独立会话 + 屏障同刻开琢，返回 [(end, status, payload, elapsed)]。"""
    results: list[dict] = [None, None]  # type: ignore[list-item]
    barrier = threading.Barrier(2)

    def worker(idx: int, facet_no: str) -> None:
        client = ApiClient(base_url)
        client.login(username, password)
        barrier.wait()
        started = time.perf_counter()
        status, payload = client.request("POST", "/api/facets", {
            "facet_no": facet_no,
            "stone_no": STONE_NO,
            "face_count": 57 + idx,
            "status": "精琢中",
            "note": f"race_gf_facet_04 两端并发开琢 {facet_no}",
        })
        elapsed = time.perf_counter() - started
        results[idx] = {"end": f"end-{idx + 1}", "facet_no": facet_no, "status": status,
                        "payload": payload, "elapsed_ms": round(elapsed * 1000, 1)}

    threads = [threading.Thread(target=worker, args=(i, no)) for i, no in enumerate(facet_nos)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=60)
    return results


class Report:
    def __init__(self) -> None:
        self.checks: list[dict] = []
        self.ok = True

    def check(self, name: str, passed: bool, detail: str) -> None:
        self.checks.append({"name": name, "passed": bool(passed), "detail": detail})
        flag = "PASS" if passed else "FAIL"
        print(f"[{flag}] {name} :: {detail}")
        if not passed:
            self.ok = False


def run_unfinished_phase(base_url: str, username: str, password: str, rep: Report, tag: str) -> None:
    print("\n=== 相位一：RG-RUB-04 粗磨未完工 · 两路偷琢并发（主证） ===")
    admin = ApiClient(base_url)
    admin.login(username, password)
    rough = ensure_fixture(admin)
    set_rough_status(admin, int(rough["id"]), "粗磨中")

    before_nos = {r["facet_no"] for r in fetch_facets_for_stone(admin)}
    facet_nos = [f"FC-RUB04-RACE-A-{tag}", f"FC-RUB04-RACE-B-{tag}"]
    results = concurrent_open_two_ends(base_url, username, password, facet_nos)
    for r in results:
        print(f"  {r['end']} {r['facet_no']} -> HTTP {r['status']} {r['elapsed_ms']}ms "
              f"reason={r['payload'].get('reason_code')} detail={r['payload'].get('detail')}")

    rep.check("未完工两路均被拒(HTTP 4xx)", all(r["status"] >= 400 for r in results),
              "; ".join(f"{r['end']}={r['status']}/{r['payload'].get('reason_code')}" for r in results))
    rep.check("两路拒因均为 ROUGH_NOT_DONE",
              all(r["payload"].get("reason_code") == "ROUGH_NOT_DONE" for r in results),
              "; ".join(str(r["payload"].get("reason_code")) for r in results))
    rep.check("拒因文案钉住 RG-RUB-04/粗磨",
              all(("粗磨" in str(r["payload"].get("detail", "")) and ROUGH_NO in str(r["payload"].get("detail", "")))
                  for r in results),
              str(results[0]["payload"].get("detail")))

    after = fetch_facets_for_stone(admin)
    after_nos = {r["facet_no"] for r in after}
    leaked = [no for no in facet_nos if no in after_nos]
    rep.check("琢面现行不涨（两路琢面号均未落 facet_cut）", not leaked,
              f"before={sorted(before_nos)} after={sorted(after_nos)} leaked={leaked}")
    rep.check("ST-RUB-04 正式琢面行中无本次偷琢号", all(no not in after_nos for no in facet_nos),
              f"stone rows={len(after)}")

    board = fetch_board(admin)
    chip = board["chips"].get(STONE_NO, {})
    rep.check("对账芯片 blocked 且 openable=false（不发假绿）",
              chip.get("chip") == "blocked" and chip.get("openable") is False
              and chip.get("reason_code") == "ROUGH_NOT_DONE",
              f"chip={chip.get('chip')} openable={chip.get('openable')} code={chip.get('reason_code')}")
    rep.check("ST-RUB-04 不在可开琢绿名单", STONE_NO not in board.get("openable", []),
              f"openable={board.get('openable')}")
    shadows = [s for s in board.get("denied_archive", [])
               if s.get("stone_no") == STONE_NO and s.get("request_facet_no") in facet_nos]
    rep.check("两路拒痕入旁路影子归档且带未完工指纹包",
              len(shadows) == 2 and all(s.get("fingerprint") for s in shadows),
              f"matched_shadows={len(shadows)} fp={[s.get('fingerprint') for s in shadows]}")

    lamp = admin.request("GET", f"/api/gem/{STONE_NO}/rough-lamp")[1]
    rep.check("粗磨页完工标记仍为未完工（灯灭）", lamp.get("done") is False and lamp.get("status") == "粗磨中",
              f"lamp={lamp.get('lamp')} status={lamp.get('status')}")


def run_track_phase(base_url: str, username: str, password: str, rep: Report, tag: str) -> None:
    print("\n=== 相位二：RG-RUB-04 粗磨完工后 · 两路并发抢开（单轨争用） ===")
    admin = ApiClient(base_url)
    admin.login(username, password)
    rough = ensure_fixture(admin)
    set_rough_status(admin, int(rough["id"]), "粗磨完工")
    lamp = admin.request("GET", f"/api/gem/{STONE_NO}/rough-lamp")[1]
    print(f"  完工灯: {lamp.get('lamp')} voucher={ (lamp.get('voucher') or {}).get('voucher_no') }")
    rep.check("粗磨完工灯亮且鉴证快照凭证在档",
              lamp.get("done") is True and bool((lamp.get("voucher") or {}).get("voucher_no")),
              f"done={lamp.get('done')} voucher={(lamp.get('voucher') or {}).get('voucher_no')}")

    facet_nos = [f"FC-RUB04-TRK-A-{tag}", f"FC-RUB04-TRK-B-{tag}"]
    results = concurrent_open_two_ends(base_url, username, password, facet_nos)
    for r in results:
        print(f"  {r['end']} {r['facet_no']} -> HTTP {r['status']} {r['elapsed_ms']}ms "
              f"reason={r['payload'].get('reason_code')} detail={r['payload'].get('detail')}")

    successes = [r for r in results if r["status"] == 200 and r["payload"].get("ok")]
    conflicts = [r for r in results if r["payload"].get("reason_code") == "ACTIVE_TRACK_EXISTS"]
    rep.check("两路并发恰一路开琢成功（或石已占轨则两路皆被单轨拒）",
              len(successes) <= 1 and (len(successes) == 1 or len(conflicts) >= 1),
              f"success={len(successes)} conflict={len(conflicts)}")

    rows = fetch_facets_for_stone(admin)
    active = [r for r in rows if r.get("status") == "精琢中"]
    rep.check("同颗琢面单轨：ST-RUB-04 精琢中现行行恒为 1", len(active) == 1,
              f"active={[(r['facet_no'], r['actor']) for r in active]}")

    board = fetch_board(admin)
    dup = [d for d in board.get("duplicate_tracks", []) if d["stone_no"] == STONE_NO]
    chip = board["chips"].get(STONE_NO, {})
    rep.check("对账板无 ST-RUB-04 重复轨且芯片 tracked",
              dup == [] and chip.get("chip") == "tracked",
              f"dup={dup} chip={chip.get('chip')}")
    occ_st, occ_data = admin.request("GET", "/api/gem/shadow-reconcile")
    occ_rows = [o for o in occ_data.get("occupancy", []) if o.get("stone_no") == STONE_NO and o.get("state") == "占用"]
    rep.check("占用登记恰一条在占", len(occ_rows) == 1, f"occupancy={occ_rows}")


def main() -> int:
    parser = argparse.ArgumentParser(description="race_gf_facet_04 双请求并发开琢取证")
    parser.add_argument("--base-url", default=__import__("os").environ.get("GEMFACET_BASE_URL", "http://127.0.0.1:13703"))
    parser.add_argument("--username", default="dispatcher")
    parser.add_argument("--password", default="gemfacet")
    parser.add_argument("--mode", choices=["unfinished", "track", "all"], default="unfinished")
    parser.add_argument("--report", default="", help="可选：把 JSON 结果写入该路径")
    args = parser.parse_args()

    tag = time.strftime("%H%M%S") + "-" + f"{threading.get_ident() % 10000:04d}"
    rep = Report()
    print(f"race_gf_facet_04 target={args.base_url} mode={args.mode} tag={tag}")
    try:
        if args.mode in ("unfinished", "all"):
            run_unfinished_phase(args.base_url, args.username, args.password, rep, tag)
        if args.mode in ("track", "all"):
            run_track_phase(args.base_url, args.username, args.password, rep, tag)
    except Exception as exc:  # 连接失败等
        print(f"[ERROR] 脚本执行异常: {type(exc).__name__}: {exc}")
        rep.check("脚本连通与执行", False, f"{type(exc).__name__}: {exc}")

    print("\n=== 收口汇总 ===")
    passed = sum(1 for c in rep.checks if c["passed"])
    print(f" checks {passed}/{len(rep.checks)} passed ; overall={'GREEN' if rep.ok else 'RED'}")
    if args.report:
        Path(args.report).write_text(json.dumps(
            {"label": "race_gf_facet_04", "base_url": args.base_url, "mode": args.mode,
             "tag": tag, "passed": rep.ok, "checks": rep.checks,
             "at": time.strftime("%Y-%m-%dT%H:%M:%S%z")}, ensure_ascii=False, indent=2),
            encoding="utf-8")
        print(f" report -> {args.report}")
    return 0 if rep.ok else 1


if __name__ == "__main__":
    sys.exit(main())

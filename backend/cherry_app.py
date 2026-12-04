# -*- coding: utf-8 -*-
"""CherryPy · 宝石切磨鉴证台。"""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, Callable

import cherrypy

from auth import can_write, verify
from db import health_snapshot, recent_audit
from services import (
    carat_svc, cert_svc, clarity_svc, facet_svc, mount_svc,
    plan_svc, rough_svc, stone_svc,
)
from services import gem_gate
from services.policy import policy_bundle
from session_util import clear_cookie, read_session, set_cookie

FRONTEND = Path(os.environ.get("GEMFACET_FRONTEND", str(Path(__file__).resolve().parents[1] / "frontend")))
RESOURCES: dict[str, Any] = {
    "stones": stone_svc,
    "plans": plan_svc,
    "roughs": rough_svc,
    "facets": facet_svc,
    "clarities": clarity_svc,
    "carats": carat_svc,
    "mounts": mount_svc,
    "certificates": cert_svc,
}


def _json(data: Any, status: int = 200) -> bytes:
    cherrypy.response.status = status
    cherrypy.response.headers["Content-Type"] = "application/json; charset=utf-8"
    return json.dumps(data, ensure_ascii=False).encode("utf-8")


def _body() -> dict[str, Any]:
    length = int(cherrypy.request.headers.get("Content-Length", 0) or 0)
    if not length:
        return {}
    raw = cherrypy.request.body.read(length)
    if not raw:
        return {}
    try:
        data = json.loads(raw.decode("utf-8"))
    except json.JSONDecodeError:
        return {}
    return data if isinstance(data, dict) else {}


def _user() -> dict[str, Any]:
    u = read_session().get("user")
    if not u:
        raise cherrypy.HTTPError(401, "未登录")
    return u


def _writer() -> dict[str, Any]:
    u = _user()
    if not can_write(u.get("role", "")):
        raise cherrypy.HTTPError(403, "观察员只读")
    return u


def _html(page: str) -> str:
    cherrypy.response.headers["Cache-Control"] = "no-store"
    return (FRONTEND / page).read_text(encoding="utf-8")


def _guard() -> None:
    if not read_session().get("user"):
        raise cherrypy.HTTPRedirect("/login")


class Root:
    @cherrypy.expose
    def index(self):
        if read_session().get("user"):
            raise cherrypy.HTTPRedirect("/stones")
        raise cherrypy.HTTPRedirect("/login")

    @cherrypy.expose
    def login(self):
        return _html("login.html")

    @cherrypy.expose
    def stones(self):
        _guard()
        return _html("stones.html")

    @cherrypy.expose
    def plans(self):
        _guard()
        return _html("plans.html")

    @cherrypy.expose
    def roughs(self):
        _guard()
        return _html("roughs.html")

    @cherrypy.expose
    def facets(self):
        _guard()
        return _html("facets.html")

    @cherrypy.expose
    def clarities(self):
        _guard()
        return _html("clarities.html")

    @cherrypy.expose
    def carats(self):
        _guard()
        return _html("carats.html")

    @cherrypy.expose
    def mounts(self):
        _guard()
        return _html("mounts.html")

    @cherrypy.expose
    def certificates(self):
        _guard()
        return _html("certificates.html")


class ApiRoot:
    @cherrypy.expose
    def default(self, *segments: str) -> bytes:
        path = "/".join(segments)
        method = cherrypy.request.method
        if path == "session" and method == "GET":
            u = read_session().get("user")
            if not u:
                return _json({"ok": False})
            return _json({"ok": True, "user": u, "can_write": can_write(u.get("role", ""))})
        if path == "login" and method == "POST":
            data = _body()
            u = verify(str(data.get("username") or ""), str(data.get("password") or ""))
            if not u:
                return _json({"detail": "账号或密码错误"}, 400)
            set_cookie({"user": u})
            return _json({"ok": True, "user": u, "can_write": can_write(u["role"])})
        if path == "logout" and method == "POST":
            clear_cookie()
            return _json({"ok": True})
        if path == "policy" and method == "GET":
            _user()
            return _json(policy_bundle())
        if path == "health" and method == "GET":
            _user()
            snap = health_snapshot()
            snap["recent_audit"] = recent_audit(12)
            return _json(snap)
        if path == "gem/overview" and method == "GET":
            _user()
            return _json(gem_gate.lab_overview())
        if path == "gem/triage" and method == "GET":
            _user()
            return _json({"items": gem_gate.triage_queue()})
        if path == "gem/self" and method == "GET":
            _user()
            return _json(gem_gate.self_check())
        if path == "gem/facet-board" and method == "GET":
            _user()
            return _json(gem_gate.reconcile_facet_board())
        if path == "gem/shadow-reconcile" and method == "GET":
            _user()
            return _json(gem_gate.cross_table_check())
        if len(segments) >= 3 and segments[0] == "gem" and segments[2] == "facet-check" and method == "GET":
            _user()
            return _json(gem_gate.facet_open_check(segments[1]))
        if len(segments) >= 3 and segments[0] == "gem" and segments[2] == "rough-lamp" and method == "GET":
            _user()
            return _json(gem_gate.rough_completion_lamp(segments[1]))
        if len(segments) >= 3 and segments[0] == "stone" and segments[2] == "cross" and method == "GET":
            stone_no = segments[1]
            _user()
            return _json({
                "notes": stone_svc.stone_snapshot(stone_no),
                "snapshot": gem_gate.snapshot(stone_no),
                "seal": gem_gate.can_seal_cert(stone_no),
            })
        if len(segments) >= 3 and segments[0] == "stone" and segments[2] == "report" and method == "GET":
            stone_no = segments[1]
            _user()
            return _json(gem_gate.gem_report(stone_no))
        if segments and segments[0] in RESOURCES:
            return _resource(segments[0], segments[1:])
        raise cherrypy.HTTPError(404)


def _resource(name: str, tail: list[str]) -> bytes:
    svc = RESOURCES[name]
    method = cherrypy.request.method
    if not tail and method == "GET":
        payload: dict[str, Any] = {
            "items": svc.list_items(),
            "summary": svc.summarize(),
            "page": svc.page_bundle(),
        }
        if name == "facets":
            # 精琢列表随附开琢闸轨道对账板：未完工 / 已开琢拆开，拒因卡在芯片上。
            payload["board"] = facet_svc.board()
        return _json(payload)
    if len(tail) == 1 and tail[0] == "search" and method == "GET":
        _user()
        kw = cherrypy.request.params.get("q") or ""
        return _json({"items": svc.search_keyword(kw), "resource": name})
    if not tail and method == "POST":
        u = _writer()
        try:
            item = svc.create_item(_body(), u["username"])
        except gem_gate.FacetGateError as exc:
            return _json(
                {
                    "detail": str(exc),
                    "reason_code": exc.reason_code,
                    "chip": exc.chip,
                    "stone_no": exc.stone_no,
                },
                409 if exc.reason_code == "ACTIVE_TRACK_EXISTS" else 400,
            )
        except ValueError as exc:
            return _json({"detail": str(exc)}, 400)
        return _json({"ok": True, "item": item})
    if len(tail) == 2 and tail[1] == "status" and method == "POST":
        u = _writer()
        try:
            item = svc.update_status(int(tail[0]), str(_body().get("status") or ""), u["username"])
        except ValueError as exc:
            return _json({"detail": str(exc)}, 400)
        return _json({"ok": True, "item": item})
    raise cherrypy.HTTPError(404)


def mount_app(port: int) -> None:
    cherrypy.config.update({
        "server.socket_host": "0.0.0.0",
        "server.socket_port": port,
        "engine.autoreload.on": False,
    })
    conf = {
        "/static": {
            "tools.staticdir.on": True,
            "tools.staticdir.dir": str(FRONTEND.resolve()),
            "tools.staticdir.content_types": {
                "css": "text/css",
                "js": "application/javascript",
            },
        }
    }
    # 配置须挂在应用根上：{"/static": ...}，不可再嵌一层 {"/": {"/static": ...}}
    cherrypy.tree.mount(Root(), "/", conf)
    cherrypy.tree.mount(ApiRoot(), "/api")

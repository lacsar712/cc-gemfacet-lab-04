# -*- coding: utf-8 -*-
from __future__ import annotations
import os
from typing import Any

import cherrypy
from itsdangerous import BadSignature, URLSafeSerializer

SECRET = os.environ.get("GEMFACET_SECRET", "gemfacet-dev-secret-key-32bytes!!")
COOKIE = "gemfacet_session"
_ser = URLSafeSerializer(SECRET, salt="cc-gemfacet-session")

def read_session() -> dict[str, Any]:
    raw = cherrypy.request.cookie.get(COOKIE)
    if not raw:
        return {}
    try:
        data = _ser.loads(raw.value)
        return data if isinstance(data, dict) else {}
    except BadSignature:
        return {}

def set_cookie(data: dict[str, Any]) -> None:
    cherrypy.response.cookie[COOKIE] = _ser.dumps(data)
    cherrypy.response.cookie[COOKIE]["path"] = "/"
    cherrypy.response.cookie[COOKIE]["httponly"] = True
    cherrypy.response.cookie[COOKIE]["max-age"] = 86400 * 7

def clear_cookie() -> None:
    cherrypy.response.cookie[COOKIE] = ""
    cherrypy.response.cookie[COOKIE]["path"] = "/"
    cherrypy.response.cookie[COOKIE]["max-age"] = 0

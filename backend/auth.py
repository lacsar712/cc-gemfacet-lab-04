# -*- coding: utf-8 -*-
from __future__ import annotations
from typing import Any

USERS = {
    "dispatcher": {"password": "gemfacet", "role": "dispatcher", "label": "琢台调度", "can_write": True, "note": "可写八页琢链"},
    "observer": {"password": "gemfacet", "role": "observer", "label": "观察员", "can_write": False, "note": "只读列表与联读"},
}

def verify(username: str, password: str) -> dict[str, Any] | None:
    u = USERS.get(username or "")
    if not u or u["password"] != password:
        return None
    return {"username": username, "role": u["role"], "label": u["label"], "note": u["note"]}

def can_write(role: str) -> bool:
    return role == "dispatcher"

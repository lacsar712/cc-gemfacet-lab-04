# -*- coding: utf-8 -*-
"""pytest 全局引导。

1) 在任何 backend.db 导入前给一个可写的进程级默认 GEMFACET_DATA；
2) autouse 夹具把 db.DATA_DIR / db.DB_PATH 钉到每个用例自己的 tmp_path，
   使旧主链测试（其 monkeypatch.setenv 晚于 db 模块导入、改不到已定型的 DB_PATH）
   与 f04 红档用例一样逐例隔离、可重复运行、互不污染。
"""
import os
import tempfile
from pathlib import Path

import pytest

os.environ.setdefault(
    "GEMFACET_DATA", str(Path(tempfile.gettempdir()) / "gemfacet-pytest-session")
)


@pytest.fixture(autouse=True)
def _isolate_gem_db(tmp_path, monkeypatch):
    import db

    monkeypatch.setattr(db, "DATA_DIR", tmp_path)
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "gemfacet.sqlite3")
    yield

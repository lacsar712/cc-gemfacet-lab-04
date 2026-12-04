
# -*- coding: utf-8 -*-
"""宝石切磨鉴证台 CherryPy entry."""
from __future__ import annotations

import os

import cherrypy

from cherry_app import mount_app
from seed import seed_data

PORT = int(os.environ.get("GEMFACET_PORT", "13700"))


def main() -> None:
    seed_data()
    mount_app(PORT)
    cherrypy.engine.start()
    cherrypy.engine.block()


if __name__ == "__main__":
    main()

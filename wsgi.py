# -*- coding: utf-8 -*-
# SPDX-FileCopyrightText: 2026 門王 (monou.jp)
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Hoicco — WSGI 入口（院内サーバ・mod_wsgi・waitress・gunicorn 用）

  waitress-serve --listen=0.0.0.0:8080 wsgi:application
  gunicorn -w 2 -b 0.0.0.0:8080 wsgi:application
  Apache mod_wsgi:  WSGIScriptAlias /hoicco /path/to/hoicco/wsgi.py
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from hoicco.app import create_app  # noqa: E402

application = create_app()

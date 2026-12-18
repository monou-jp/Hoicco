#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-FileCopyrightText: 2026 門王 (monou.jp)
# SPDX-License-Identifier: AGPL-3.0-or-later
"""デモデータを入れ直す（今のデータはすべて消えます）

  python3 scripts/seed_demo.py --yes
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

if "--yes" not in sys.argv:
    print("今のデータをすべて消してデモデータを入れます。実行するには --yes を付けてください。")
    sys.exit(1)

from bottle import request  # noqa: E402

from hoicco.app import create_app  # noqa: E402
from hoicco import demo  # noqa: E402
from hoicco.core import CFG  # noqa: E402

create_app()
request.bind({"REQUEST_METHOD": "GET", "PATH_INFO": "/", "SCRIPT_NAME": "", "wsgi.url_scheme": "http", "HTTP_HOST": "localhost"})
demo.reset()
with open(os.path.join(CFG.DATA_DIR, demo.MARKER), "w") as f:
    f.write("seeded")
print("デモデータを入れました。ログイン: admin / teacher / parent（パスワード %s）" % demo.PASSWORD)

#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-FileCopyrightText: 2026 門王 (monou.jp)
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Hoicco — CGI 入口（Apache / レンタルサーバ用）

1行目の python3 のパスはサーバに合わせて変更してください（例: #!/usr/bin/python3.9）。
このファイルには実行権限（755）が必要です。改行コードは LF で保存してください。
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

# .htaccess で URL から index.cgi を隠している場合、アプリの基点URLを index.cgi のあるフォルダにする
_sn = os.environ.get("SCRIPT_NAME", "")
_uri = os.environ.get("REQUEST_URI", "").split("?")[0]
if _sn.endswith("/index.cgi") and "/index.cgi" not in _uri:
    os.environ["SCRIPT_NAME"] = _sn[: -len("/index.cgi")]

try:
    from wsgiref.handlers import CGIHandler
    from hoicco.app import create_app
    app = create_app()
except Exception as e:  # 起動できないときは原因を表示（ライブラリ未インストールなど）
    import traceback
    # 詳しい内容（ファイルの場所を含む）はサーバのエラーログにだけ出し、画面には原因の要約だけを出す
    sys.stderr.write(traceback.format_exc())
    sys.stdout.write("Status: 500 Internal Server Error\r\nContent-Type: text/plain; charset=utf-8\r\n\r\n")
    sys.stdout.write("Hoicco を起動できませんでした。docs/install.md の「レンタルサーバ（CGI）」を確認してください。\n\n")
    sys.stdout.write("原因: %s: %s\n" % (type(e).__name__, str(e).replace(HERE, "<Hoicco>")))
    sys.stdout.write("詳しい内容はサーバのエラーログ（error_log）に記録しました。\n")
    sys.exit(0)

CGIHandler().run(app)

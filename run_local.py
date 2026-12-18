#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-FileCopyrightText: 2026 門王 (monou.jp)
# SPDX-License-Identifier: AGPL-3.0-or-later
"""手元のPCで動かす（開発・お試し・小規模な院内運用）

  python3 run_local.py                 # http://127.0.0.1:8080
  python3 run_local.py --host 0.0.0.0 --port 8080   # LAN内の他の端末からも開く
  python3 run_local.py --demo          # デモデータ入りで起動（config.py の DEMO_MODE と同じ）

waitress が入っていれば waitress（複数同時アクセスに強い）、なければ標準ライブラリで動きます。
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=8080)
    p.add_argument("--demo", action="store_true", help="デモモードで起動")
    a = p.parse_args()
    if a.demo:
        os.environ["HOICCO_DEMO"] = "1"
    from hoicco.app import create_app
    app = create_app()
    print("Hoicco を起動しました: http://%s:%d/  （止めるには Ctrl+C）" % ("127.0.0.1" if a.host == "0.0.0.0" else a.host, a.port))
    try:
        from waitress import serve
        serve(app, host=a.host, port=a.port, threads=8)
    except ImportError:
        from wsgiref.simple_server import WSGIRequestHandler, WSGIServer, make_server
        from socketserver import ThreadingMixIn

        class Server(ThreadingMixIn, WSGIServer):
            daemon_threads = True

        class Quiet(WSGIRequestHandler):
            def log_message(self, *args):
                pass
        make_server(a.host, a.port, app, server_class=Server, handler_class=Quiet).serve_forever()


if __name__ == "__main__":
    main()

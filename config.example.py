# -*- coding: utf-8 -*-
# SPDX-FileCopyrightText: 2026 門王 (monou.jp)
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Hoicco 設定ファイル（サンプル）

このファイルを config.py という名前でコピーして編集してください。
  cp config.example.py config.py

施設名・施設タイプ・使う機能などは、ログイン後の「設定」画面から変更できます。
ここにはサーバ側でしか決められない項目だけを書きます。
"""

# セッション署名・トークン生成に使う秘密鍵。必ず長いランダム文字列に変更してください。
#   python3 -c "import secrets; print(secrets.token_hex(32))"
SECRET_KEY = "change-me-to-a-long-random-string"

# データ（SQLite DB・アップロード写真・添付ファイル）の保存先。
# None のときはアプリ直下の data/ を使います。
# レンタルサーバでは公開ディレクトリの外（例: /home/USER/hoicco-data）を推奨します。
DATA_DIR = None

# このシステムの公開URL（例: "https://example.jp/hoicco"）。メール本文のリンクに使います。
# 空のときはメールにリンクを付けず、「パスワードを忘れた場合」のメール再設定も使えません。
BASE_URL = ""

# ---- デモモード ---------------------------------------------------------
# True にすると: 画面上部にデモ表示、ワンクリックログイン、メール実送信の停止、
# パスワード変更の禁止、DEMO_RESET_HOURS ごとのデータ自動初期化 が有効になります。
# ※誰でも管理者としてログインできる状態になります。本番データでは絶対に True にしないでください。
DEMO_MODE = False
DEMO_RESET_HOURS = 24
# デモの動作環境の説明（バナーに表示されます）
DEMO_ENVIRONMENT_NOTE = "このデモはレンタルサーバのCGIで動いています。"

# ---- メール送信（SMTP） -----------------------------------------------
# HOST を空にするとメールは送らず、送信待ちキュー（管理 > メール送信履歴）に残るだけになります。
SMTP_HOST = ""
SMTP_PORT = 587
SMTP_USER = ""
SMTP_PASSWORD = ""
SMTP_STARTTLS = True     # 465番ポート(SSL)を使う場合は False にして SMTP_SSL = True
SMTP_SSL = False
MAIL_FROM = ""           # 例: "ひまわり保育園 <noreply@example.jp>"
# リクエスト処理のついでに送信キューを何通まで送るか（cron を使わない場合の簡易送信）
# CGI では1リクエストが長くなるので少なめに。cron で scripts/cron.py を回すなら 0 でOK。
MAIL_FLUSH_PER_REQUEST = 5

# ---- その他 ------------------------------------------------------------
MAX_UPLOAD_MB = 10            # 1ファイルの上限
SESSION_DAYS = 14             # ログイン保持日数
DB_JOURNAL_MODE = "wal"       # NFS系のサーバで不具合が出る場合は "delete"
USE_WEBFONTS = True           # 院内などインターネットに出られない環境では False
# 時刻のタイムゾーン（サーバが日本時間でない場合も、これに合わせて記録します。Windows では効きません）
TIMEZONE = "Asia/Tokyo"
# リバースプロキシ（nginx 等）の後ろで動かす場合 True。X-Forwarded-For（IPの記録）と
# X-Forwarded-Proto（HTTPS 判定・Cookie の Secure 属性）を信頼します。直接公開しているときは False のまま。
TRUST_PROXY = False

# ---- セキュリティ・個人情報 ---------------------------------------------
# 「はじめての設定」画面の合言葉。インターネットに公開するサーバでは設定を推奨します
# （設置してから初期設定を済ませるまでの間に、他人に管理者を作られるのを防ぎます）。
SETUP_KEY = ""
# 古い記録の保存期間（日）。0 にすると削除しません。
AUDIT_LOG_RETENTION_DAYS = 730   # 操作ログ（IPアドレスを含む）
MAIL_LOG_RETENTION_DAYS = 90     # メール送信履歴（本文にお子さまの名前などを含む）

# ---- ソースコードの公開先（AGPL-3.0 第13条） -----------------------------
# ログイン画面・アカウント画面に「ソースコード」へのリンクを出します。
# Hoicco を改変して利用者に提供する場合は、改変後のソースを公開した場所に変更してください。
SOURCE_URL = "https://github.com/monou-jp/Hoicco"

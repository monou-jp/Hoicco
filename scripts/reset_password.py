#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-FileCopyrightText: 2026 門王 (monou.jp)
# SPDX-License-Identifier: AGPL-3.0-or-later
"""管理者のパスワードを忘れたとき（サーバにSSHやファイルマネージャで入れる人向け）

  python3 scripts/reset_password.py admin 新しいパスワード
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from hoicco.app import create_app, db_path  # noqa: E402
from hoicco.core import hash_password  # noqa: E402
from hoicco.models import User, db  # noqa: E402

if len(sys.argv) != 3 or len(sys.argv[2]) < 8:
    print("使い方: python3 scripts/reset_password.py ログインID 新しいパスワード(8文字以上)")
    sys.exit(1)
create_app()
db.connect(reuse_if_open=True)
u = User.get_or_none(User.login_id == sys.argv[1])
if not u:
    print("そのログインIDは見つかりません:", sys.argv[1])
    sys.exit(1)
u.password_hash = hash_password(sys.argv[2])
u.is_active = True
u.must_change_password = False
u.save()
print("変更しました:", u.login_id, u.name)

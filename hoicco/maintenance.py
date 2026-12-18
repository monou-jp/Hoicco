# -*- coding: utf-8 -*-
# SPDX-FileCopyrightText: 2026 門王 (monou.jp)
# SPDX-License-Identifier: AGPL-3.0-or-later
"""古い記録の掃除（個人情報を必要以上に持ち続けないため）

cron（scripts/cron.py）から毎回、cron がない環境では操作のついでに1日1回実行する。
"""
import datetime

from .core import CFG
from .models import AuditLog, LoginAttempt, MailQueue, PasswordReset, Session, Setting, now

MARK_KEY = "cleanup_on"


def cleanup():
    t = now()
    Session.delete().where(Session.expires_at < t).execute()
    LoginAttempt.delete().where(LoginAttempt.created_at < t - datetime.timedelta(days=1)).execute()
    PasswordReset.delete().where(PasswordReset.expires_at < t - datetime.timedelta(days=1)).execute()
    if CFG.MAIL_LOG_RETENTION_DAYS:
        # メール本文には子どもの名前などが入るので、送信後は一定期間で消す
        MailQueue.delete().where(MailQueue.created_at < t - datetime.timedelta(days=int(CFG.MAIL_LOG_RETENTION_DAYS))).execute()
    if CFG.AUDIT_LOG_RETENTION_DAYS:
        AuditLog.delete().where(AuditLog.created_at < t - datetime.timedelta(days=int(CFG.AUDIT_LOG_RETENTION_DAYS))).execute()
    Setting.insert(key=MARK_KEY, value=t.date().isoformat()).on_conflict_replace().execute()


def maybe_daily():
    row = Setting.get_or_none(Setting.key == MARK_KEY)
    if not row or row.value != now().date().isoformat():
        cleanup()
        return True
    return False

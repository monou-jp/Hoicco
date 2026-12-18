# -*- coding: utf-8 -*-
# SPDX-FileCopyrightText: 2026 門王 (monou.jp)
# SPDX-License-Identifier: AGPL-3.0-or-later
"""メール送信。送信は必ずキュー（MailQueue）を経由し、
  - リクエスト処理の最後に少しずつ（MAIL_FLUSH_PER_REQUEST）
  - または cron で scripts/cron.py
から送る。CGI でも一斉通知で画面が固まらないようにするため。
"""
import smtplib
import ssl
from email.header import Header
from email.mime.text import MIMEText
from email.utils import formataddr, formatdate, make_msgid, parseaddr

from .core import CFG, absolute_url, settings
from .models import MailQueue, now


def smtp_ready():
    return bool(CFG.SMTP_HOST and CFG.MAIL_FROM) and not CFG.DEMO_MODE


def queue(to_addr, subject, body, link_path=None):
    if not to_addr:
        return
    footer = "\n\n――\n%s\n" % settings()["facility_name"]
    if link_path:
        u = absolute_url(link_path)
        if u:
            footer = "\n\n確認はこちら: %s" % u + footer
    footer += "※このメールは送信専用です。返信はシステムのメッセージ機能をご利用ください。\n"
    MailQueue.create(to_addr=to_addr, subject=subject[:250], body=body + footer,
                     skipped=not smtp_ready())


def notify(users, subject, body, link_path=None, pref="notify_email"):
    n = 0
    for u in users:
        if u.email and u.is_active and getattr(u, pref, True):
            queue(u.email, subject, body, link_path)
            n += 1
    return n


def _from_header():
    name, addr = parseaddr(CFG.MAIL_FROM)
    return formataddr((str(Header(name, "utf-8")), addr)) if name else addr


def flush(limit=20):
    """送信待ちを送る。送った件数を返す。"""
    if not smtp_ready() or limit <= 0:
        return 0
    pending = list(MailQueue.select().where(MailQueue.sent_at.is_null(), MailQueue.skipped == False,  # noqa: E712
                                            MailQueue.tries < 3).order_by(MailQueue.id).limit(limit))
    if not pending:
        return 0
    sent = 0
    try:
        if CFG.SMTP_SSL:
            smtp = smtplib.SMTP_SSL(CFG.SMTP_HOST, CFG.SMTP_PORT, timeout=15, context=ssl.create_default_context())
        else:
            smtp = smtplib.SMTP(CFG.SMTP_HOST, CFG.SMTP_PORT, timeout=15)
            if CFG.SMTP_STARTTLS:
                smtp.starttls(context=ssl.create_default_context())
        if CFG.SMTP_USER:
            smtp.login(CFG.SMTP_USER, CFG.SMTP_PASSWORD)
    except Exception as e:  # 接続失敗は全件に記録して次回へ
        for m in pending:
            m.tries += 1
            m.error = str(e)[:250]
            m.save()
        return 0
    try:
        for m in pending:
            msg = MIMEText(m.body, "plain", "utf-8")
            msg["Subject"] = Header(m.subject, "utf-8")
            msg["From"] = _from_header()
            msg["To"] = m.to_addr
            msg["Date"] = formatdate(localtime=True)
            msg["Message-ID"] = make_msgid()
            try:
                smtp.sendmail(parseaddr(CFG.MAIL_FROM)[1], [m.to_addr], msg.as_string())
                m.sent_at = now()
                m.error = ""
                sent += 1
            except Exception as e:
                m.tries += 1
                m.error = str(e)[:250]
            m.save()
    finally:
        try:
            smtp.quit()
        except Exception:
            pass
    return sent

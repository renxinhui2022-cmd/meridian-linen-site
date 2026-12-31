# -*- coding: utf-8 -*-
"""
原生 SMTP 发信 + IMAP 收件（当前生产链路）。

mail_config.json 的 mailbox 块 transport="smtp" 且凭据齐全时，由 mailer 的
smtp_sender_loop / smtp_imap_loop 调用；transport="extension" 才走旧的
Chrome 扩展 Gmail 网页端链路。未配置时绝不触发，也不影响另一套链路。

标准库实现，无第三方依赖；配置字段：
  mailbox.transport        "extension"（默认）| "smtp"
  mailbox.smtp_host        例如 mail.oqumail.com
  mailbox.smtp_port        587（STARTTLS）或 465（SSL）
  mailbox.smtp_ssl        true=SSL 465；false=STARTTLS 587
  mailbox.imap_host        例如 mail.oqumail.com
  mailbox.imap_port        993
  mailbox.username         完整邮箱地址
  mailbox.password         邮箱 webmail 密码（或应用专用密码）
  mailbox.from_email       发信地址，留空取 username
  mailbox.from_name        发信人名，留空取 sender_name
"""
import email
import imaplib
import re
import smtplib
import ssl
from email.header import Header, decode_header
from email.message import EmailMessage
from email.utils import formataddr, formatdate, make_msgid, parseaddr


def _mb(config):
    return config.get("mailbox", {}) if isinstance(config, dict) else {}


def configured(config):
    """凭据是否齐全（只判断完整性，不联网）。"""
    mb = _mb(config)
    return bool(
        mb.get("smtp_host") and mb.get("imap_host")
        and mb.get("username") and mb.get("password")
    )


def _decode_header(value):
    if not value:
        return ""
    parts = []
    for txt, enc in decode_header(value):
        if isinstance(txt, bytes):
            parts.append(txt.decode(enc or "utf-8", errors="replace"))
        else:
            parts.append(str(txt))
    return " ".join(parts).strip()


def _plain_body(msg):
    if msg.is_multipart():
        for part in msg.walk():
            disp = str(part.get("Content-Disposition") or "")
            if part.get_content_type() == "text/plain" and "attachment" not in disp:
                payload = part.get_payload(decode=True)
                if payload:
                    return payload.decode(part.get_content_charset() or "utf-8", errors="replace")[:8000]
        for part in msg.walk():
            if part.get_content_type() == "text/html":
                payload = part.get_payload(decode=True)
                if payload:
                    raw = payload.decode(part.get_content_charset() or "utf-8", errors="replace")
                    return re.sub(r"<[^>]+>", " ", raw)[:8000]
    else:
        payload = msg.get_payload(decode=True)
        if payload:
            return payload.decode(msg.get_content_charset() or "utf-8", errors="replace")[:8000]
    return ""


def smtp_send(config, *, to, subject, body, reply_to=""):
    """通过原生 SMTP 发一封纯文本开发信。返回 (ok, error)。"""
    mb = _mb(config)
    host = str(mb.get("smtp_host", "")).strip()
    port = int(mb.get("smtp_port", 587) or 587)
    username = str(mb.get("username", "")).strip()
    password = str(mb.get("password", ""))
    from_email = str(mb.get("from_email") or username).strip()
    from_name = str(mb.get("from_name") or config.get("sender_name", "") or "").strip()
    use_ssl = bool(mb.get("smtp_ssl", False))
    if not (host and username and password and from_email):
        return False, "SMTP 配置不完整（smtp_host / username / password / from_email）"
    if not to or "@" not in to:
        return False, "收件人地址无效"

    msg = EmailMessage()
    msg["From"] = formataddr((from_name, from_email))
    msg["To"] = to
    msg["Subject"] = subject
    msg["Date"] = formatdate(localtime=True)
    msg["Message-ID"] = make_msgid(domain=from_email.split("@")[-1] if "@" in from_email else "")
    if reply_to:
        msg["Reply-To"] = reply_to
    msg.set_content(body)

    try:
        if use_ssl:
            ctx = ssl.create_default_context()
            with smtplib.SMTP_SSL(host, port, context=ctx, timeout=30) as s:
                s.login(username, password)
                s.send_message(msg)
        else:
            with smtplib.SMTP(host, port, timeout=30) as s:
                s.starttls(context=ssl.create_default_context())
                s.login(username, password)
                s.send_message(msg)
        return True, ""
    except Exception as exc:  # 连接/登录/被拒信都归为失败，由上层暂停重试
        return False, f"{type(exc).__name__}: {exc}"


def imap_fetch_recent(config, watchlist, limit=50):
    """
    读取 INBOX 未读邮件，只保留发件人在 watchlist（已开发客户）内的记录。
    返回归一化列表：[{email, subject, snippet, from, date, full_text}]。
    凭据缺失或网络异常时向上抛异常，调用方按 fail-open 兜底，不误杀现有流程。
    """
    mb = _mb(config)
    host = str(mb.get("imap_host", "")).strip()
    port = int(mb.get("imap_port", 993) or 993)
    username = str(mb.get("username", "")).strip()
    password = str(mb.get("password", ""))
    if not (host and username and password):
        return []
    watch = {str(e).lower() for e in (watchlist or []) if e and "@" in str(e)}

    records = []
    conn = imaplib.IMAP4_SSL(host, port, timeout=30)
    try:
        conn.login(username, password)
        conn.select("INBOX", readonly=True)
        typ, data = conn.search(None, "UNSEEN")
        ids = data[0].split() if typ == "OK" and data and data[0] else []
        for num in reversed(ids[-limit:]):
            typ, msg_data = conn.fetch(num, "(RFC822)")
            if typ != "OK" or not msg_data or not msg_data[0]:
                continue
            msg = email.message_from_bytes(msg_data[0][1])
            frm = parseaddr(msg.get("From", ""))[1].lower()
            if watch and frm not in watch:
                continue
            body = _plain_body(msg)
            records.append({
                "email": frm,
                "subject": _decode_header(msg.get("Subject", "")),
                "snippet": body[:4000],
                "from": msg.get("From", ""),
                "date": msg.get("Date", ""),
                "full_text": body,
            })
    finally:
        try:
            conn.logout()
        except Exception:
            pass
    return records


def test_connection(config):
    """联网自检：登录 IMAP 并只读 INBOX。返回 (ok, message)。"""
    mb = _mb(config)
    host = str(mb.get("imap_host", "")).strip()
    port = int(mb.get("imap_port", 993) or 993)
    username = str(mb.get("username", "")).strip()
    password = str(mb.get("password", ""))
    if not (host and username and password):
        return False, "IMAP 配置不完整"
    conn = imaplib.IMAP4_SSL(host, port, timeout=15)
    try:
        conn.login(username, password)
        conn.select("INBOX", readonly=True)
        return True, "IMAP 登录与收件箱读取正常"
    finally:
        try:
            conn.logout()
        except Exception:
            pass


if __name__ == "__main__":
    import json
    from pathlib import Path

    cfg = json.loads((Path(__file__).resolve().parent / "mail_config.json").read_text(encoding="utf-8"))
    print("transport =", _mb(cfg).get("transport", "extension"))
    print("configured =", configured(cfg))
    if configured(cfg):
        ok, msg = test_connection(cfg)
        print("imap_test =", "ok" if ok else "fail", msg)

# backend/services/mailer.py
from __future__ import annotations

import os
import smtplib
import ssl
from email.message import EmailMessage
from email.utils import formatdate

_KEYS = ("SMTP_HOST", "SMTP_PORT", "SMTP_USER", "SMTP_PASSWORD", "MAIL_FROM")
_TIMEOUT_S = 10


class MailError(Exception):
    """메일을 보내지 못했다 — 설정이 비었거나 발송이 실패했다."""


def send_mail(to: str, subject: str, body: str) -> None:
    """메일 한 통을 보낸다. 설정은 호출 시점에 읽고, 보내지 못하면 MailError를 던진다."""
    settings = {key: os.environ.get(key) for key in _KEYS}
    missing = [key for key, value in settings.items() if not value]
    if missing:
        raise MailError(f"메일 설정이 비었다: {', '.join(missing)}")
    try:
        msg = EmailMessage()
        msg["From"] = settings["MAIL_FROM"]
        msg["To"] = to
        msg["Subject"] = subject
        msg["Date"] = formatdate()
        msg.set_content(body)
        with smtplib.SMTP(settings["SMTP_HOST"], int(settings["SMTP_PORT"]), timeout=_TIMEOUT_S) as smtp:
            smtp.starttls(context=ssl.create_default_context())
            smtp.login(settings["SMTP_USER"], settings["SMTP_PASSWORD"])
            # 받는 주소를 머리글에서 다시 읽지 않고 그대로 준다.
            smtp.send_message(msg, to_addrs=[to])
    except (OSError, ValueError) as e:  # SMTPException은 OSError다. ValueError는 잘못 적은 설정값
        raise MailError("메일 발송에 실패했다") from e

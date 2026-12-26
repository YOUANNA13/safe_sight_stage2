"""Sends the "forgot password" e-mail through an SMTP account, normally a Gmail address with an app password.

Settings (environment):
  SAFESIGHT_SMTP_USER       the sending address, e.g. safesight.team@gmail.com
  SAFESIGHT_SMTP_PASSWORD   its app password (Google Account > Security > App passwords; needs 2-Step Verification)
  SAFESIGHT_SMTP_HOST       default smtp.gmail.com
  SAFESIGHT_SMTP_PORT       default 465 (SSL); 587 uses STARTTLS; other ports plain (for a local test server)
  SAFESIGHT_MAIL_FROM_NAME  sender name shown in the inbox, default SafeSight

Without SAFESIGHT_SMTP_USER nothing is sent and the reset link is printed in the server log, as before.
"""
from __future__ import annotations

import os
import smtplib
import ssl
from email.message import EmailMessage
from email.utils import formataddr
from html import escape

SMTP_USER = os.environ.get("SAFESIGHT_SMTP_USER", "").strip()
SMTP_PASSWORD = os.environ.get("SAFESIGHT_SMTP_PASSWORD", "").replace(" ", "")  # Google shows it in groups of 4
SMTP_HOST = os.environ.get("SAFESIGHT_SMTP_HOST", "smtp.gmail.com")
SMTP_PORT = int(os.environ.get("SAFESIGHT_SMTP_PORT", "465"))
FROM_NAME = os.environ.get("SAFESIGHT_MAIL_FROM_NAME", "SafeSight")


def enabled() -> bool:
    return bool(SMTP_USER)


def _send(message: EmailMessage) -> None:
    context = ssl.create_default_context()
    if SMTP_PORT == 465:
        server = smtplib.SMTP_SSL(SMTP_HOST, SMTP_PORT, context=context, timeout=20)
    else:
        server = smtplib.SMTP(SMTP_HOST, SMTP_PORT, timeout=20)
    with server:
        if SMTP_PORT != 465:
            server.ehlo()
            if server.has_extn("starttls"):
                server.starttls(context=context)
                server.ehlo()
        if SMTP_PASSWORD:
            server.login(SMTP_USER, SMTP_PASSWORD)
        server.send_message(message)


def send_password_reset(to: str, name: str, link: str, minutes: int) -> None:
    """Arabic first, then English, in one message. Runs in a background task: errors are logged, never raised."""
    message = EmailMessage()
    message["Subject"] = "SafeSight: تغيير كلمة السر | Reset your password"
    message["From"] = formataddr((FROM_NAME, SMTP_USER))
    message["To"] = to
    message.set_content(
        f"مرحبًا {name}،\n\n"
        f"طلبت تغيير كلمة السر لحسابك على SafeSight. افتح الرابط ده واختار كلمة سر جديدة:\n{link}\n\n"
        f"الرابط صالح لمدة {minutes} دقيقة ولمرة واحدة. لو ماطلبتش ده، تجاهل الرسالة وكلمة السر هتفضل زي ما هي.\n\n"
        "-----\n\n"
        f"Hello {name},\n\n"
        f"Someone asked to reset the password of your SafeSight account. Open this link to choose a new one:\n{link}\n\n"
        f"The link works once and for {minutes} minutes. If it was not you, ignore this e-mail; "
        "your password stays the same.\n"
    )
    safe_link, safe_name = escape(link, quote=True), escape(name)
    button = ("display:inline-block;padding:12px 22px;background:#facc15;color:#111;"
              "text-decoration:none;border-radius:10px;font-weight:700")
    message.add_alternative(f"""\
<div style="font-family:Tahoma,Arial,sans-serif;max-width:520px;margin:auto;color:#111">
  <h2 style="margin:0 0 4px">SafeSight</h2>
  <div dir="rtl" style="text-align:right">
    <p>مرحبًا {safe_name}،</p>
    <p>طلبت تغيير كلمة السر لحسابك. اضغط الزر واختر كلمة سر جديدة:</p>
    <p><a href="{safe_link}" style="{button}">تغيير كلمة السر</a></p>
    <p style="color:#555;font-size:13px">الرابط صالح لمدة {minutes} دقيقة ولمرة واحدة.
      لو لم تطلب ذلك تجاهل الرسالة، وكلمة السر ستبقى كما هي.</p>
  </div>
  <hr style="border:none;border-top:1px solid #ddd;margin:20px 0">
  <div dir="ltr" style="text-align:left">
    <p>Hello {safe_name},</p>
    <p>Someone asked to reset your password. Use the button to choose a new one:</p>
    <p><a href="{safe_link}" style="{button}">Reset password</a></p>
    <p style="color:#555;font-size:13px">The link works once and for {minutes} minutes.
      If it was not you, ignore this e-mail; your password stays the same.</p>
  </div>
</div>""", subtype="html")
    try:
        _send(message)
        print(f"[password reset] e-mail sent to {to}")
    except Exception as e:  # a wrong app password or a blocked port must not break the page
        print(f"[password reset] could not send the e-mail to {to}: {type(e).__name__}: {e}")

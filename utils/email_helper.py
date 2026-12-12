import os
import logging
import smtplib
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from bs4 import BeautifulSoup
from dataclasses import dataclass
from typing import Optional


@dataclass
class EmailMsg:
    to: str
    subject: str
    body: str
    from_: str = "noreply@example.com"
    reply_to: Optional[str] = None
    cc: Optional[str] = None


# @desc connect to an SMTP server. Defaults to the local Mailpit catcher.
# @vars
#   host, port = SMTP server
#   account, password = login, skipped when empty
#   starttls = upgrade the connection with STARTTLS
#
def email_connect(
    host="localhost", port=1025, account="", password="", starttls=False
):
    try:
        smtpObj = smtplib.SMTP(host, int(port), timeout=30)
        smtpObj.ehlo()
        if starttls:
            smtpObj.starttls()
            smtpObj.ehlo()
        if account:
            smtpObj.login(account, password)

        return smtpObj
    except Exception as e:
        logging.error(f"Error connecting to SMTP server: {e}")

    return None


def email_connect_env():
    return email_connect(
        host=os.getenv("SMTP_HOST", "localhost"),
        port=os.getenv("SMTP_PORT", "1025"),
        account=os.getenv("SMTP_USER", ""),
        password=os.getenv("SMTP_PWD", ""),
        starttls=os.getenv("SMTP_STARTTLS", "False") == "True",
    )


# @desc build the MIME message: HTML body plus a plain text version
def email_build(email: EmailMsg):
    emailMsg = MIMEMultipart("alternative")
    emailMsg["Subject"] = email.subject
    emailMsg["From"] = email.from_
    emailMsg["Reply-To"] = email.reply_to if email.reply_to else email.from_
    emailMsg["To"] = email.to
    if email.cc:
        emailMsg["CC"] = email.cc

    # convert html to plain text
    text = BeautifulSoup(email.body, "html.parser").get_text()
    emailMsg.attach(MIMEText(text, "plain"))
    emailMsg.attach(MIMEText(email.body, "html"))
    return emailMsg


# @desc send an e-mail, returns True on success
def email_send(smtpObj, email: EmailMsg) -> bool:
    try:
        smtpObj.send_message(email_build(email))
        return True
    except Exception as e:
        logging.error(f"Error sending e-mail: {e}")
    return False


def email_close(smtpObj):
    try:
        smtpObj.quit()
        return True
    except Exception as e:
        logging.error(f"Error closing SMTP connection: {e}")
    return False

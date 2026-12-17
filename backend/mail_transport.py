"""Send alert e-mail through the installation's SMTP relay, in a bounded helper process.

The relay is installation configuration (service environment), never a value a browser can set:

    MODU_SMTP_HOST            relay host name; e-mail alerts are unavailable without it
    MODU_SMTP_PORT            default 587 (starttls), 465 (tls) or 25 (none)
    MODU_SMTP_SECURITY        starttls (default) | tls | none
    MODU_SMTP_FROM            sender address shown to recipients
    MODU_SMTP_USERNAME        optional; requires starttls or tls
    MODU_SMTP_PASSWORD_FILE   file holding the relay password (read only when sending)
    MODU_SMTP_CA_FILE         optional company CA bundle for the relay certificate

Certificates are always verified, including the host name. A password is never sent over an
unencrypted connection, never returned by the API and never written to a log.
"""
import base64
import json
import os
import re
import smtplib
import socket
import ssl
import subprocess
import sys
import time

SECURITY_PORTS = {"starttls": 587, "tls": 465, "none": 25}
DELIVERY_SECONDS = 20
SOCKET_SECONDS = 8
MAX_RECIPIENTS = 20
_LOCAL = r"[A-Za-z0-9!#$%&'*+/=?^_`{|}~-]+(?:\.[A-Za-z0-9!#$%&'*+/=?^_`{|}~-]+)*"
_LABEL = r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?"
ADDRESS = re.compile(rf"{_LOCAL}@{_LABEL}(?:\.{_LABEL})+")
_DELIVERY_HELPER = [sys.executable, os.path.abspath(__file__), "--deliver"]


class MailError(Exception):
    def __init__(self, code, reply=None):
        super().__init__(code)
        self.code = code
        self.reply = reply


class MailConfigError(ValueError):
    pass


def valid_address(value):
    """Plain ASCII mailbox (no display name, no comments). Domains are compared in lower case."""
    if not isinstance(value, str) or len(value) > 254 or not ADDRESS.fullmatch(value):
        return None
    local, _, domain = value.rpartition("@")
    if len(local) > 64:
        return None
    return f"{local}@{domain.lower()}"


def settings(environ=None):
    """Relay settings, or None when the installation has not configured e-mail.

    Raises MailConfigError with a Korean sentence for the administrator when the values conflict.
    """
    environ = os.environ if environ is None else environ
    host = environ.get("MODU_SMTP_HOST", "").strip()
    if not host:
        return None
    security = environ.get("MODU_SMTP_SECURITY", "starttls").strip().lower() or "starttls"
    if security not in SECURITY_PORTS:
        raise MailConfigError("MODU_SMTP_SECURITY는 starttls, tls, none 중 하나여야 합니다.")
    if not re.fullmatch(r"[A-Za-z0-9.-]{1,253}|\[[0-9A-Fa-f:.]{2,45}\]", host):
        raise MailConfigError("MODU_SMTP_HOST에 메일 중계 서버의 호스트 이름을 입력하십시오.")
    try:
        port = int(environ.get("MODU_SMTP_PORT") or SECURITY_PORTS[security])
    except ValueError:
        port = 0
    if not 1 <= port <= 65535:
        raise MailConfigError("MODU_SMTP_PORT는 1~65535 사이의 숫자여야 합니다.")
    sender = valid_address(environ.get("MODU_SMTP_FROM", "").strip())
    if not sender:
        raise MailConfigError("MODU_SMTP_FROM에 보내는 사람 주소를 입력하십시오.")
    username = environ.get("MODU_SMTP_USERNAME", "").strip() or None
    password_file = environ.get("MODU_SMTP_PASSWORD_FILE", "").strip() or None
    if username and security == "none":
        raise MailConfigError("메일 중계 서버 인증은 암호화 연결(starttls 또는 tls)에서만 사용할 수 있습니다.")
    if username and not password_file:
        raise MailConfigError("MODU_SMTP_USERNAME을 쓰면 MODU_SMTP_PASSWORD_FILE도 지정해야 합니다.")
    ca_file = environ.get("MODU_SMTP_CA_FILE", "").strip() or None
    return dict(host=host.strip("[]"), port=port, security=security, sender=sender,
                username=username, password_file=password_file, ca_file=ca_file)


def summary(environ=None):
    """What an administrator may see: no user name, password or file paths."""
    try:
        config = settings(environ)
    except MailConfigError as exc:
        return dict(configured=False, problem=str(exc))
    if config is None:
        return dict(configured=False, problem=None)
    return dict(configured=True, problem=None, host=config["host"], port=config["port"],
                security=config["security"], sender=config["sender"],
                authenticated=bool(config["username"]))


def _tls_context(config):
    context = ssl.create_default_context(cafile=config["ca_file"])
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    return context


def _password(config):
    path = config["password_file"]
    try:
        with open(path, encoding="utf-8") as handle:
            return handle.read().rstrip("\r\n")
    except (OSError, UnicodeDecodeError):
        raise MailError("credentials_unavailable") from None


def _send(config, recipients, message):
    """Runs in the helper process. Returns the recipients the relay refused (a subset)."""
    try:
        if config["security"] == "tls":
            client = smtplib.SMTP_SSL(config["host"], config["port"], timeout=SOCKET_SECONDS,
                                      context=_tls_context(config))
        else:
            client = smtplib.SMTP(config["host"], config["port"], timeout=SOCKET_SECONDS)
    except ssl.SSLError:
        raise MailError("tls_failed") from None
    except (socket.timeout, TimeoutError):
        raise MailError("timeout") from None
    except (OSError, smtplib.SMTPException):
        raise MailError("connect_failed") from None
    with client:
        try:
            client.ehlo()
            if config["security"] == "starttls":
                if not client.has_extn("starttls"):
                    raise MailError("tls_unavailable")
                client.starttls(context=_tls_context(config))
                client.ehlo()
            if config["username"]:
                try:
                    client.login(config["username"], _password(config))
                except smtplib.SMTPAuthenticationError as exc:
                    raise MailError("auth_failed", exc.smtp_code) from None
                except smtplib.SMTPNotSupportedError:
                    raise MailError("auth_unavailable") from None
            refused = client.sendmail(config["sender"], recipients, message)
            return sorted(refused)
        except ssl.SSLError:
            raise MailError("tls_failed") from None
        except smtplib.SMTPRecipientsRefused:
            raise MailError("recipients_refused") from None
        except smtplib.SMTPSenderRefused as exc:
            raise MailError("sender_refused", exc.smtp_code) from None
        except smtplib.SMTPDataError as exc:
            raise MailError("rejected", exc.smtp_code) from None
        except (socket.timeout, TimeoutError):
            raise MailError("timeout") from None
        except smtplib.SMTPResponseException as exc:
            raise MailError("rejected", exc.smtp_code) from None
        except (OSError, smtplib.SMTPException):
            raise MailError("connect_failed") from None


def send(recipients, message):
    """Deliver one RFC 5322 message. Returns refused recipients; raises MailError on failure.

    A resolver, TLS peer or relay can stall beyond socket timeouts, so the whole conversation
    runs in a child process that is killed at the deadline.
    """
    from backend.engine.process_isolation import session_isolation

    try:
        config = settings()
    except MailConfigError:
        raise MailError("not_configured") from None
    if config is None:
        raise MailError("not_configured")
    deadline = time.monotonic() + DELIVERY_SECONDS
    payload = json.dumps([config, recipients, base64.b64encode(message).decode("ascii")]).encode()
    with subprocess.Popen(_DELIVERY_HELPER, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                          stderr=subprocess.DEVNULL, **session_isolation()) as child:
        try:
            output, _ = child.communicate(payload, timeout=max(0, deadline - time.monotonic()))
        except subprocess.TimeoutExpired:
            child.kill()
            child.communicate()
            raise MailError("timeout") from None
    if child.returncode:
        raise MailError("request_failed")
    result = json.loads(output)
    if "error" in result:
        raise MailError(result["error"], result.get("reply"))
    return result["refused"]


def _deliver_from_stdin():
    config, recipients, message = json.load(sys.stdin)
    try:
        result = {"refused": _send(config, recipients, base64.b64decode(message))}
    except MailError as exc:
        result = {"error": exc.code, "reply": exc.reply}
    print(json.dumps(result))


if __name__ == "__main__":
    if sys.argv[1:] == ["--deliver"]:
        _deliver_from_stdin()
        sys.exit(0)
    sys.exit("usage: mail_transport.py --deliver")

"""A local SMTP listener for tests: records what the product sends, never relays it.

    python -m backend.tests.mail_listener --out DIR [--port 0] [--cert C --key K] [--user U --password P]

Writes the bound port to DIR/port and each received message to DIR/<n>.eml with its envelope in
DIR/<n>.json. With --cert/--key it offers STARTTLS. With --user it requires AUTH PLAIN or LOGIN after
STARTTLS. Recipients whose local part starts with "refuse" are refused with 550.
"""
import argparse
import base64
import json
import socketserver
import ssl
import threading
from pathlib import Path


class Handler(socketserver.StreamRequestHandler):
    timeout = 30

    def reply(self, line):
        self.wfile.write((line + "\r\n").encode())
        self.wfile.flush()

    def handle(self):
        server = self.server
        self.reply("220 listener ready")
        sender, recipients, secure, authed = None, [], False, server.user is None
        while True:
            raw = self.rfile.readline(4096)
            if not raw:
                return
            line = raw.decode("utf-8", "replace").rstrip("\r\n")
            verb = line.split(" ", 1)[0].upper()
            argument = line[len(verb):].strip()
            if verb in ("EHLO", "HELO"):
                extensions = ["250-listener", "250-8BITMIME", "250-SMTPUTF8"]
                if server.tls and not secure:
                    extensions.append("250-STARTTLS")
                if server.user and secure:
                    extensions.append("250-AUTH PLAIN LOGIN")
                extensions.append("250 SIZE 10485760")
                for item in extensions:
                    self.reply(item)
            elif verb == "STARTTLS" and server.tls and not secure:
                self.reply("220 go ahead")
                self.connection = server.tls.wrap_socket(self.connection, server_side=True)
                self.rfile = self.connection.makefile("rb")
                self.wfile = self.connection.makefile("wb")
                secure = True
            elif verb == "AUTH" and server.user and secure:
                parts = argument.split(" ")
                if parts[0].upper() == "PLAIN":
                    token = parts[1] if len(parts) > 1 else None
                    if token is None:
                        self.reply("334 ")
                        token = self.rfile.readline().decode().strip()
                    _, user, password = base64.b64decode(token).decode().split("\0")
                else:
                    self.reply("334 " + base64.b64encode(b"Username:").decode())
                    user = base64.b64decode(self.rfile.readline().strip()).decode()
                    self.reply("334 " + base64.b64encode(b"Password:").decode())
                    password = base64.b64decode(self.rfile.readline().strip()).decode()
                authed = (user, password) == (server.user, server.password)
                self.reply("235 accepted" if authed else "535 authentication failed")
            elif verb == "MAIL":
                if not authed:
                    self.reply("530 authentication required")
                    continue
                sender, recipients = argument.partition(":")[2].strip().strip("<>").split(">")[0], []
                self.reply("250 ok")
            elif verb == "RCPT":
                address = argument.partition(":")[2].strip().strip("<>")
                if address.lower().startswith("refuse"):
                    self.reply("550 mailbox unavailable")
                else:
                    recipients.append(address)
                    self.reply("250 ok")
            elif verb == "DATA":
                if not recipients:
                    self.reply("554 no valid recipients")
                    continue
                self.reply("354 end with .")
                data = bytearray()
                while True:
                    chunk = self.rfile.readline()
                    if chunk in (b".\r\n", b".\n", b""):
                        break
                    data += chunk[1:] if chunk.startswith(b"..") else chunk
                server.record(sender, recipients, bytes(data), secure)
                self.reply("250 queued")
            elif verb == "RSET":
                sender, recipients = None, []
                self.reply("250 ok")
            elif verb == "NOOP":
                self.reply("250 ok")
            elif verb == "QUIT":
                self.reply("221 bye")
                return
            else:
                self.reply("502 not implemented")


class MailListener(socketserver.ThreadingTCPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, port=0, out=None, cert=None, key=None, user=None, password=None):
        super().__init__(("127.0.0.1", port), Handler)
        self.out = Path(out) if out else None
        self.messages = []
        self.lock = threading.Lock()
        self.user, self.password = user, password
        self.tls = None
        if cert:
            self.tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            self.tls.load_cert_chain(cert, key)

    @property
    def port(self):
        return self.server_address[1]

    def record(self, sender, recipients, data, secure):
        with self.lock:
            self.messages.append(dict(sender=sender, recipients=recipients, data=data, secure=secure))
            if self.out:
                number = len(self.messages)
                (self.out / f"{number}.eml").write_bytes(data)
                (self.out / f"{number}.json").write_text(json.dumps(
                    dict(sender=sender, recipients=recipients, secure=secure)))

    def __enter__(self):
        threading.Thread(target=self.serve_forever, daemon=True).start()
        return self

    def __exit__(self, *exc):
        self.shutdown()
        self.server_close()


def self_signed(directory, name="localhost"):
    """A one-day certificate for `name` and 127.0.0.1, written as cert.pem and key.pem."""
    from datetime import datetime, timedelta, timezone
    from ipaddress import ip_address
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import NameOID

    directory = Path(directory)
    key = ec.generate_private_key(ec.SECP256R1())
    subject = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, name)])
    now = datetime.now(timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(subject).issuer_name(subject).public_key(key.public_key())
            .serial_number(x509.random_serial_number()).not_valid_before(now - timedelta(minutes=5))
            .not_valid_after(now + timedelta(days=1))
            .add_extension(x509.SubjectAlternativeName([x509.DNSName(name), x509.IPAddress(ip_address("127.0.0.1"))]),
                           critical=False)
            .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
            .sign(key, hashes.SHA256()))
    (directory / "cert.pem").write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    (directory / "key.pem").write_bytes(key.private_bytes(serialization.Encoding.PEM,
                                                          serialization.PrivateFormat.PKCS8,
                                                          serialization.NoEncryption()))
    return directory / "cert.pem", directory / "key.pem"


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", required=True)
    parser.add_argument("--port", type=int, default=0)
    parser.add_argument("--cert")
    parser.add_argument("--key")
    parser.add_argument("--user")
    parser.add_argument("--password")
    args = parser.parse_args()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    with MailListener(args.port, out, args.cert, args.key, args.user, args.password) as listener:
        (out / "port").write_text(str(listener.port))
        threading.Event().wait()

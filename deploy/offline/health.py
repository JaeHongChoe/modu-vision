"""Check local Uvicorn TLS and the installed frontend."""
import ssl
from urllib.request import HTTPSHandler, ProxyHandler, build_opener

# The customer certificate validates the public name. This probe stays on loopback.
context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
context.check_hostname = False
context.verify_mode = ssl.CERT_NONE
opener = build_opener(ProxyHandler({}), HTTPSHandler(context=context))
with opener.open("https://127.0.0.1:8443/", timeout=3) as response:
    if response.status != 200 or response.headers.get_content_type() != "text/html":
        raise SystemExit("Frontend unavailable")

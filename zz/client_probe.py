"""How long one call takes at most. Real sockets, no stand-in for connect."""
import importlib.util, json, socket, sys, threading, time, ssl
sys.path.insert(0, "zz"); from guard import guard
guard()
def load(path, name):
    spec = importlib.util.spec_from_file_location(name, path); m = importlib.util.module_from_spec(spec); sys.modules[name] = m; spec.loader.exec_module(m); return m
mods = {"new": load("integrations/python/modu_line/__init__.py", "new"), "old": load("zz/old_client.py", "old")}
real = socket.getaddrinfo
def server(kind, port=0, host="127.0.0.1"):
    s = socket.socket(); s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1); s.bind((host, port)); s.listen(50)
    def one(c):
        try:
            if kind == "never": time.sleep(30); return
            if kind == "tls-trickle":
                c.recv(4096)
                c.sendall(b"\x16\x03\x03\x40\x00")
                while True: c.sendall(b"\x02"); time.sleep(.25)
            c.recv(65536)
            if kind == "head":   # one byte a second, already in the header
                for b in b"HTTP/1.1 200 OK\r\nContent-Length: 40\r\n\r\n" + b" " * 40: c.sendall(bytes([b])); time.sleep(1)
            if kind == "body":
                c.sendall(b"HTTP/1.1 200 OK\r\nContent-Length: 40\r\n\r\n")
                for _ in range(40): c.sendall(b" "); time.sleep(1)
            if kind == "body4":
                c.sendall(b"HTTP/1.1 200 OK\r\nContent-Length: 400\r\n\r\n")
                for _ in range(400): c.sendall(b" "); time.sleep(.25)
        except OSError: pass
    def loop():
        while True:
            try: c, _ = s.accept()
            except OSError: return
            threading.Thread(target=one, args=(c,), daemon=True).start()
    threading.Thread(target=loop, daemon=True).start()
    return s
silent = socket.socket(); silent.bind(("127.0.0.2", 0)); silent.listen(0)   # full queue: every further connection hangs
fill = []
for _ in range(4):
    c = socket.socket(); c.setblocking(False)
    try: c.connect(silent.getsockname())
    except BlockingIOError: pass
    fill.append(c)
time.sleep(.3)
t = time.monotonic(); p = socket.socket(); p.settimeout(1)
try: p.connect(silent.getsockname()); print("the silent address answers: the probe is wrong")
except TimeoutError: print("silent address: no answer in %.2f s" % (time.monotonic() - t))
def names(addresses, slow=0):
    def info(host, port, *a, **k):
        if slow: time.sleep(slow)
        return [(socket.AF_INET, socket.SOCK_STREAM, 0, "", x) for x in addresses]
    return info
def call(which, port, timeout, retries, https=False):
    m = mods[which]
    c = m.Client(("https" if https else "http") + f"://line.test:{port}/infer", "k", timeout=timeout, retries=retries)
    t = time.monotonic(); d = c.inspect_bytes(b"photo", request_id="one"); return time.monotonic() - t, d.verdict, d.reasons
rows = []
def case(name, addresses, timeout=2.0, retries=1, https=False, slow=0):
    out = []
    for which in ("new", "old"):
        def go(which=which):
            pass
        socket.getaddrinfo = names(addresses, slow)
        took, verdict, reasons = call(which, addresses[-1][1], timeout, retries, https)
        out.append(f"{which} {took:.2f} s {verdict} {reasons}")
    print(f"{name:62s} limit {timeout}: " + " | ".join(out), flush=True)
srv = {k: server(k).getsockname() for k in ("never", "head", "body", "body4", "tls-trickle")}
S = silent.getsockname()
case("accepts, never answers", [srv["never"]])
case("a byte a second in the header", [srv["head"]])
case("a byte a second in the body", [srv["body"]])
case("four bytes a second in the body", [srv["body4"]])
for k in ("never", "head", "body", "body4"):
    case(f"first address silent, second: {k}", [S, srv[k]])
case("two silent addresses, third: body4", [S, S, srv["body4"]])
case("only a silent address", [S])
case("TLS: accepts, no handshake", [srv["never"]], https=True)
case("TLS: handshake four bytes a second", [srv["tls-trickle"]], https=True)
case("TLS: first silent, handshake trickles", [S, srv["tls-trickle"]], https=True)
case("the name itself takes 3 s to resolve", [srv["never"]], slow=3)
case("as in the product: 6.7 s, first silent, trickle", [S, srv["body4"]], timeout=6.7)

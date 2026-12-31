"""Keep test listener sockets bound from allocation through asyncio startup."""
import asyncio
from contextlib import contextmanager
import socket
import time
from unittest.mock import patch


def bound_socket(host="127.0.0.1", kind=socket.SOCK_STREAM):
    sock = socket.socket(socket.AF_INET, kind)
    try:
        sock.bind((host, 0))
    except BaseException:
        sock.close()
        raise
    return sock


@contextmanager
def hand_over(sock):
    """These libraries take a port number, but all start the listener on this event loop.

    Hand that one request the bound socket. Other endpoints (including the proxies)
    follow the loop's normal path. The loop owns the socket once it has taken it.
    """
    loop = asyncio.get_running_loop()
    address = sock.getsockname()
    taken = False
    if sock.type == socket.SOCK_DGRAM:
        method = "create_datagram_endpoint"
        create = loop.create_datagram_endpoint

        async def start(protocol_factory, local_addr=None, **options):
            nonlocal taken
            if not taken and local_addr == address:
                result = await create(protocol_factory, sock=sock, **options)
                taken = True
                return result
            return await create(protocol_factory, local_addr=local_addr, **options)
    else:
        method = "create_server"
        create = loop.create_server

        async def start(protocol_factory, host=None, port=None, **options):
            nonlocal taken
            if not taken and (host, port) == address:
                result = await create(protocol_factory, sock=sock, **options)
                taken = True
                return result
            return await create(protocol_factory, host, port, **options)

    try:
        with patch.object(loop, method, start):
            yield address[1]
    finally:
        # A PLC can disconnect before the gateway shuts down its listener.
        if not taken:
            sock.close()


def listener(kind=socket.SOCK_STREAM):
    return hand_over(bound_socket(kind=kind))


def start_external(launch, log, *, fixed=None):
    """Start a single-listener test tool. Only its own pre-ready bind error allows a new port."""
    import psutil

    deadline = time.monotonic() + 10
    attempts = []
    ports = set()
    for index in range(1, 4):
        port = fixed
        while not port or port in ports:
            with bound_socket() as candidate:
                port = candidate.getsockname()[1]
        ports.add(port)
        with log.open("ab") as output:
            offset = output.tell()
            process = launch(port, output)
        ready = False
        try:
            while process.poll() is None and time.monotonic() < deadline:
                # A connection probe can succeed against the very competitor that won the race.
                try:
                    sockets = psutil.Process(process.pid).net_connections(kind="tcp")
                except psutil.NoSuchProcess:
                    break
                if any(s.status == psutil.CONN_LISTEN and s.laddr.port == port for s in sockets):
                    ready = True
                    return process, port
                time.sleep(.05)
            ended = process.poll() is not None
        finally:
            if not ready:
                if process.poll() is None:
                    process.kill()
                process.wait(5)
        lines = log.read_bytes()[offset:].decode(errors="replace").splitlines()
        collision = next((line for line in lines if "address already in use" in line.lower()
                          or "EADDRINUSE" in line or "WinError 10048" in line), None)
        detail = collision or (lines[-1] if lines else "(no output)")
        attempts.append(f"start {index} port {port} exit={process.returncode}: {detail}")
        if fixed or not ended or not collision or time.monotonic() >= deadline:
            break
    raise AssertionError("listener did not start\n" + "\n".join(attempts))

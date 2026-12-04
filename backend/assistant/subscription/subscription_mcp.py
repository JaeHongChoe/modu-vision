"""Stdio transport within the private namespace. The host owns the tool scope."""

import json
import os
import socket
import sys


def main():
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
        sock.connect("/bridge/tools")
        sock.sendall(os.environ["MV_RUN_CAPABILITY"].encode("ascii") + b"\n")
        with sock.makefile("rb") as incoming:
            for line in sys.stdin.buffer:
                request = json.loads(line)
                if "id" not in request:
                    continue
                sock.sendall(line)
                reply = incoming.readline(1024 * 1024)
                if not reply:
                    return
                sys.stdout.buffer.write(reply)
                sys.stdout.buffer.flush()


if __name__ == "__main__":
    main()

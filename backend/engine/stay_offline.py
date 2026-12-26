"""A training process opens no connection to another machine.

The libraries download a pretrained file they do not find, and some also one they find damaged. A look before the start
cannot prevent that: the file may go away until the library reads it. So the process itself refuses, whichever way the
library takes. To the library it is a machine without a network, so what works without one still works.

Every script that trains calls ``install`` when it is the process, never when it is imported: it cannot be undone.
"""
import ipaddress
import os
import socket
import sys

MARK = "MODU_PRETRAINED_UNREADABLE"
SENTENCE = "모델의 사전 학습 파일이 없거나 손상되었습니다. 파일을 설치한 뒤 다시 학습하십시오."


class Refused(ConnectionError):
    """The library tried to reach another machine."""


def _here(host):
    if isinstance(host, bytes):
        host = host.decode("ascii", "replace")
    if not isinstance(host, str) or host in ("", "localhost", socket.gethostname()):
        return True
    try:
        address = ipaddress.ip_address(host.partition("%")[0])
    except ValueError:
        return False
    return address.is_loopback or address.is_unspecified


def _refuse(event, args):
    if event == "socket.getaddrinfo":
        host = args[0]
    elif event in ("socket.connect", "socket.sendto") and isinstance(args[1], tuple):
        host = args[1][0]
    else:
        return
    if not _here(host):
        raise Refused(SENTENCE)


def _of_the_file(error, seen=()):
    """Did the training end because a pretrained file could not be read? Either the library wanted to fetch it, or it
    failed while it was loading it (``load_pretrained`` in getitune and in timm)."""
    if error is None or error in seen:
        return False
    trace = error.__traceback__
    while trace:
        if trace.tb_frame.f_code.co_name == "load_pretrained":
            return True
        trace = trace.tb_next
    seen = (*seen, error)
    return isinstance(error, Refused) or _of_the_file(error.__cause__, seen) or _of_the_file(error.__context__, seen)


def _tell(kind, error, trace):
    if _of_the_file(error):
        print(MARK, flush=True)
    sys.__excepthook__(kind, error, trace)


def install():
    for name in list(os.environ):
        if name.lower().endswith("_proxy"):
            del os.environ[name]   # a proxy on this machine would fetch for the library
    sys.addaudithook(_refuse)
    sys.excepthook = _tell

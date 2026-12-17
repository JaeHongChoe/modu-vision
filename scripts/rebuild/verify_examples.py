"""Build the C++ and C# line examples and check how they treat answers from a local listener.

Nothing is installed: the compiler, the headers and the .NET SDK are given as arguments. Every receiver is a
listener on 127.0.0.1 started by this script. Prints one JSON line per step and exits non-zero on any failure.

    python -m scripts.rebuild.verify_examples --work <new folder> --include <headers> --curl-lib <libcurl.so.N> \
        --dotnet <dotnet executable>
"""
import argparse
import hashlib
import http.server
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import threading

ROOT = Path(__file__).resolve().parents[2]
DECISION = "a" * 32


class Script:
    """Answers scripted (status, body) pairs in order and records the request headers."""

    def __init__(self, answers):
        self.answers, self.seen = list(answers), []
        owner = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_POST(self):
                self.rfile.read(int(self.headers.get("Content-Length", 0)))
                owner.seen.append(dict(self.headers))
                status, body = owner.answers.pop(0) if owner.answers else (500, b"{}")
                self.send_response(status)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args):
                pass

        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.server.server_port}/infer"

    def close(self):
        self.server.shutdown()
        self.server.server_close()


def decision(photo, verdict="합격", **change):
    body = dict(verdict=verdict, reasons=["OK"], regions=[], decisionId=DECISION,
                photoHash=hashlib.sha256(photo).hexdigest())
    body.update(change)
    return json.dumps(body, ensure_ascii=False).encode()


def cpp_cases(photo):
    """(name, answers, extra args or None, expected exit code, expected verdict, expected request count)."""
    good = decision(photo)
    return [
        ("valid decision", [(200, good)], None, 0, "합격", 1),
        ("reject is passed through", [(200, decision(photo, "불합격"))], None, 0, "불합격", 1),
        ("photo hash mismatch", [(200, decision(photo, photoHash="0" * 64))], None, 1, "재검", 1),
        ("malformed decision id", [(200, decision(photo, decisionId="x"))], None, 1, "재검", 1),
        ("unknown verdict", [(200, decision(photo, "OK"))], None, 1, "재검", 1),
        ("not json", [(200, b"<html>")], None, 1, "재검", 1),
        ("busy then decision", [(503, b"{}"), (200, good)], None, 0, "합격", 2),
        ("refused key", [(401, b"{}")], None, 1, "재검", 1),
        ("bad request id", [(200, good)], ["bad id!"], 1, "재검", 0),
    ]


def run_cpp(args, work):
    binary = work / "inspect"
    command = [args.cxx, "-std=c++17", "-Wall", "-Wextra", "-Werror", "-O2", f"-I{args.include}",
               str(ROOT / "integrations/cpp/inspect.cpp"), "-o", str(binary), "-lcrypto"]
    command += [str(args.curl_lib)] if args.curl_lib else ["-lcurl"]
    built = subprocess.run(command, capture_output=True, encoding="utf-8", errors="replace")
    yield dict(step="cpp build", ok=built.returncode == 0, compiler=args.cxx, detail=built.stderr[-2000:] or None)
    if built.returncode:
        return
    photo = bytes(range(256)) * 16
    photo_path = work / "part.png"
    photo_path.write_bytes(photo)
    env = dict(os.environ, MODU_LINE_KEY="line-key")
    for name, answers, extra, code, verdict, requests in cpp_cases(photo):
        listener = Script(answers)
        try:
            argv = [str(binary), listener.url, str(photo_path), *(extra or ["part-417"])]
            done = subprocess.run(argv, capture_output=True, encoding="utf-8", errors="replace", env=env, timeout=30)
        finally:
            listener.close()
        try:
            got = json.loads(done.stdout.strip().splitlines()[-1])["verdict"]
        except (IndexError, ValueError, KeyError):
            got = None
        keys = {seen.get("Idempotency-Key") for seen in listener.seen}
        ok = (done.returncode == code and got == verdict and len(listener.seen) == requests
              and keys <= {"part-417"} and all(s.get("Authorization") == "Bearer line-key" for s in listener.seen))
        yield dict(step="cpp " + name, ok=ok, exit=done.returncode, verdict=got, requests=len(listener.seen))
    done = subprocess.run([str(binary), "http://127.0.0.1:1/infer", str(photo_path), "part-417"],
                          capture_output=True, encoding="utf-8", errors="replace", env={k: v for k, v in env.items() if k != "MODU_LINE_KEY"})
    yield dict(step="cpp missing key", ok=done.returncode == 1 and '"재검"' in done.stdout, exit=done.returncode)


def run_dotnet(args, work):
    env = dict(os.environ, DOTNET_CLI_TELEMETRY_OPTOUT="1", DOTNET_NOLOGO="1",
               DOTNET_CLI_HOME=str(work / "dotnet-home"), NUGET_PACKAGES=str(work / "nuget"))
    source = work / "dotnet"
    shutil.copytree(ROOT / "integrations/dotnet", source, ignore=shutil.ignore_patterns("bin", "obj"))
    library = source / "Modu.Line/Modu.Line.csproj"
    built = subprocess.run([args.dotnet, "build", str(library), "-c", "Release", "-warnaserror"],
                           capture_output=True, encoding="utf-8", errors="replace", env=env, timeout=900)
    yield dict(step="dotnet build Modu.Line", ok=built.returncode == 0, sdk=subprocess.run(
        [args.dotnet, "--version"], capture_output=True, encoding="utf-8", errors="replace", env=env).stdout.strip(),
        detail=None if built.returncode == 0 else built.stdout[-2000:])
    checks = subprocess.run([args.dotnet, "run", "-c", "Release", "--project", str(source / "Checks")],
                            capture_output=True, encoding="utf-8", errors="replace", env=env, timeout=900)
    yield dict(step="dotnet Checks", ok=checks.returncode == 0,
               detail=None if checks.returncode == 0 else (checks.stdout + checks.stderr)[-2000:])


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--work", type=Path, required=True)
    parser.add_argument("--cxx", default="c++")
    parser.add_argument("--include", type=Path, help="folder holding curl/curl.h and nlohmann/json.hpp")
    parser.add_argument("--curl-lib", type=Path, help="libcurl shared library when no unversioned link exists")
    parser.add_argument("--dotnet", help=".NET 8 SDK executable; the C# step is skipped without it")
    args = parser.parse_args()
    args.work.mkdir(parents=True, exist_ok=False)
    failed = 0
    steps = list(run_cpp(args, args.work))
    steps += list(run_dotnet(args, args.work)) if args.dotnet else [dict(step="dotnet", ok=None, skipped=True)]
    for step in steps:
        failed += step["ok"] is False
        print(json.dumps(step, ensure_ascii=False), flush=True)
    print(json.dumps(dict(step="summary", passed=sum(s["ok"] is True for s in steps), failed=failed,
                          skipped=sum(s["ok"] is None for s in steps))), flush=True)
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()

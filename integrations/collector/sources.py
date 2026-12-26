"""Camera sources the collector opens without a vendor SDK.

GenicamSource: GigE Vision and USB3 Vision through Harvesters (Apache-2.0) and a GenTL
producer the operator installs separately, for example Aravis's ProducerAravis .cti
(LGPL-2.1-or-later). The producer is loaded at run time from its installed path and is
never part of this tree.

FfmpegSource: RTSP (also the URI an ONVIF camera reports) and UVC / V4L2 devices, decoded
by a separately installed `ffmpeg` program that writes JPEG frames to a pipe. FFmpeg is
executed, not linked; H.264 is decoded by FFmpeg's own h264 decoder.

Each frame carries the monotonic time it arrived and, for GenICam, the camera timestamp,
so the collector can tell when it was captured.
"""
from __future__ import annotations

import base64
from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import queue
import re
import secrets
import struct
import subprocess
import sys
import threading
import time
from urllib.parse import unquote, urlsplit, urlunsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener
import xml.etree.ElementTree as ElementTree


WINDOWS = os.name == "nt"


class CameraLost(ConnectionError):
    """The camera or stream is gone; the collector closes the source and reconnects."""


@dataclass
class Frame:
    arrived: float                   # time.monotonic() when the whole frame was in memory
    jpeg: bytes | None = None
    data: object = None              # pixel array or bytes when jpeg is None
    pixel_format: str | None = None
    width: int = 0
    height: int = 0
    device_seconds: float | None = None   # camera timestamp, seconds since the camera's own epoch
    frame_id: int | None = None


# --------------------------------------------------------------------------- GenICam

class GenicamSource:
    """A GenTL camera whose producer runs in a worker process, replaced on every (re)connect.

    The worker loads the producer, opens the camera, applies the configuration and streams
    frames back over a pipe. A fresh process per connection means a fresh device discovery and
    a producer that hangs or crashes never takes the collector with it. (Aravis's producer, for
    one, returns an empty device list on a second update in the same process and then hangs.)
    """

    kind = "genicam"
    LOST = object()

    def __init__(self, producer, *, serial=None, exposure_us=None, gain_db=None, pixel_format=None,
                 trigger="free", trigger_line="Line1", buffers=4, open_timeout=20.0):
        self.config = {"producer": producer, "serial": serial, "exposure_us": exposure_us, "gain_db": gain_db,
                       "pixel_format": pixel_format, "trigger": trigger, "trigger_line": trigger_line,
                       "buffers": buffers}
        self.open_timeout = open_timeout
        self.process = None
        self.frames = queue.Queue(maxsize=8)
        self.current_settings = {}
        self.errors = b""
        self.dropped = 0
        self.lock = threading.Lock()

    @property
    def is_open(self):
        return self.process is not None

    def _spawn(self, mode):
        if not self.config["producer"] or not Path(self.config["producer"]).is_file():
            raise FileNotFoundError("GenTL producer not installed at the configured path")
        process = subprocess.Popen([sys.executable, "-X", "utf8", str(Path(__file__).resolve()), mode], stdin=subprocess.PIPE,
                                   stdout=subprocess.PIPE, stderr=subprocess.PIPE, bufsize=0)
        process.stdin.write((json.dumps(self.config) + "\n").encode("utf-8"))
        process.stdin.flush()
        threading.Thread(target=self._errors, args=(process,), daemon=True).start()
        return process

    def _errors(self, process):
        for line in iter(process.stderr.readline, b""):
            self.errors = (self.errors + line)[-2000:]
        process.stderr.close()

    def discover(self):
        process = self._spawn("--genicam-discover")
        try:
            header, _ = _read_message(process.stdout)
        finally:
            process.kill()
            process.wait(5)
            process.stdin.close()
            process.stdout.close()
        if header is None or header.get("type") != "devices":
            raise CameraLost(f"discovery failed: {header and header.get('error')}")
        return header["devices"]

    def open(self):
        self.frames = queue.Queue(maxsize=self.frames.maxsize)
        process = self._spawn("--genicam-worker")
        ready = queue.Queue()
        threading.Thread(target=self._read, args=(process, self.frames, ready), daemon=True).start()
        try:
            header = ready.get(timeout=self.open_timeout)
        except queue.Empty:
            header = {"type": "error", "error": "camera did not open in time"}
        if header.get("type") != "ready":
            process.kill()
            process.wait(5)
            raise CameraLost(header.get("error") or "camera did not open")
        self.current_settings = header.get("settings", {})
        self.process = process

    def _read(self, process, frames, ready):
        announced = False
        while True:
            header, payload = _read_message(process.stdout)
            if header is None:
                break
            kind = header.get("type")
            if kind in ("ready", "error") and not announced:
                announced = True
                ready.put(header)
                if kind == "error":
                    return
            elif kind == "frame":
                frame = Frame(arrived=header["arrived"], data=payload, pixel_format=header["pixel_format"],
                              width=header["width"], height=header["height"], device_seconds=header.get("device"),
                              frame_id=header.get("frame_id"))
                _put_latest(frames, frame, self)
            elif kind == "lost":
                self.errors = (self.errors + header.get("error", "").encode("utf-8"))[-2000:]
                break
        if not announced:
            ready.put({"type": "error", "error": self.errors.decode('utf-8', errors="replace")[-300:] or "worker ended"})
        _put_latest(frames, self.LOST, self)

    def _command(self, word):
        process = self.process
        if process is None or process.poll() is not None:
            raise CameraLost(f"camera worker ended: {self.errors.decode('utf-8', errors='replace')[-300:]}")
        try:
            with self.lock:
                process.stdin.write(word.encode("utf-8") + b"\n")
                process.stdin.flush()
        except OSError as error:
            raise CameraLost(f"camera worker unreachable: {error}") from error

    def settings(self):
        return dict(self.current_settings)

    def trigger(self):
        self._command("trigger")

    def check(self):
        self._command("check")

    def drain(self):
        while True:
            try:
                item = self.frames.get_nowait()
            except queue.Empty:
                return
            if item is self.LOST:
                _put_latest(self.frames, self.LOST, self)
                return

    def next(self, timeout):
        try:
            item = self.frames.get(timeout=timeout) if timeout > 0 else self.frames.get_nowait()
        except queue.Empty:
            return None
        if item is self.LOST:
            _put_latest(self.frames, self.LOST, self)
            raise CameraLost(f"camera lost: {self.errors.decode('utf-8', errors='replace').strip()[-300:]}")
        return item

    def close(self):
        process, self.process = self.process, None
        if process is None:
            return
        try:
            process.stdin.write(b"stop\n")
            process.stdin.flush()
            process.wait(3)
        except Exception:
            pass
        if process.poll() is None:
            process.kill()
            process.wait(5)


def _put_latest(frames, item, owner):
    while True:
        try:
            frames.put_nowait(item)
            return
        except queue.Full:
            try:
                frames.get_nowait()
                owner.dropped += 1
            except queue.Empty:
                pass


def _read_message(stream):
    head = _read_exact(stream, 8)
    if head is None:
        return None, None
    header_size, payload_size = struct.unpack("<II", head)
    header = _read_exact(stream, header_size)
    payload = _read_exact(stream, payload_size) if payload_size else b""
    if header is None or payload is None:
        return None, None
    return json.loads(header.decode("utf-8")), payload


def _read_exact(stream, size):
    data = b""
    while len(data) < size:
        chunk = stream.read(size - len(data))
        if not chunk:
            return None
        data += chunk
    return data


def _write_message(stream, header, payload=b""):
    raw = json.dumps(header).encode("utf-8")
    stream.write(struct.pack("<II", len(raw), len(payload)) + raw + payload)
    stream.flush()


def _commands(fd, messages):
    """Windows select() accepts sockets only. Use raw reads so shutdown cannot lock stdin."""
    pending = b""
    try:
        while chunk := os.read(fd, 4096):
            *lines, pending = (pending + chunk).split(b"\n")
            for line in lines:
                messages.put(line.strip())
    finally:
        messages.put(b"stop")


def _genicam_worker(mode):
    """Runs in the worker process. stdin: one JSON config line, then commands. stdout: messages."""
    out = sys.stdout.buffer
    line = b""
    while not line.endswith(b"\n"):
        byte = os.read(sys.stdin.fileno(), 1)
        if not byte:
            return
        line += byte
    config = json.loads(line.decode("utf-8"))
    try:
        from harvesters.core import Harvester
        harvester = Harvester()
        harvester.add_file(config["producer"], check_existence=True)
        harvester.update()
        devices = [{"vendor": getattr(i, "vendor", ""), "model": getattr(i, "model", ""),
                    "serial": getattr(i, "serial_number", ""), "id": getattr(i, "id_", "")}
                   for i in harvester.device_info_list]
        if mode == "--genicam-discover":
            _write_message(out, {"type": "devices", "devices": devices})
            return
        serial = config.get("serial")
        if not devices or (serial and serial not in [d["serial"] for d in devices]):
            raise LookupError(f"camera {serial or ''} not found".replace("  ", " "))
        ia = harvester.create({"serial_number": serial} if serial else 0)
        node_map = ia.remote_device.node_map
        _configure(node_map, config)
        ia.num_buffers = config.get("buffers", 4)
        ia.start()
        _write_message(out, {"type": "ready", "settings": _settings(node_map)})
    except Exception as error:
        _write_message(out, {"type": "error", "error": f"{type(error).__name__}: {error}"})
        return
    commands = queue.SimpleQueue()
    threading.Thread(target=_commands, args=(sys.stdin.fileno(), commands), daemon=True).start()
    try:
        running = True
        while running:
            while not commands.empty():
                word = commands.get()
                if word == b"stop":
                    running = False
                    break
                if word == b"trigger":
                    node_map.TriggerSoftware.execute()
                elif word == b"check":
                    _ = node_map.PixelFormat.value
                    # Harvesters locks the transport parameters when it starts streaming. A
                    # camera that rebooted answers register reads but has them unlocked and
                    # no longer streams to us.
                    if hasattr(node_map, "TLParamsLocked") and node_map.TLParamsLocked.value == 0:
                        raise RuntimeError("camera restarted: transport parameters unlocked")
            if not running:
                break
            buffer = ia.try_fetch(timeout=.005)
            if buffer is None:
                continue
            arrived = time.monotonic()
            try:
                component = buffer.payload.components[0]
                header = {"type": "frame", "arrived": arrived, "pixel_format": component.data_format,
                          "width": component.width, "height": component.height, "device": _device_seconds(buffer),
                          "frame_id": getattr(buffer, "frame_id", None)}
                payload = component.data.tobytes()
            finally:
                buffer.queue()
            _write_message(out, header, payload)
    except Exception as error:
        try:
            _write_message(out, {"type": "lost", "error": f"{type(error).__name__}: {error}"})
        except Exception:
            pass
    finally:
        for action in (ia.stop, ia.destroy, harvester.reset):
            try:
                action()
            except Exception:
                pass


def _device_seconds(buffer):
    try:
        value = buffer.timestamp_ns
        if value:
            return value / 1e9
    except Exception:
        pass
    try:
        ticks, frequency = buffer.timestamp, buffer.timestamp_frequency
        return ticks / frequency if ticks and frequency else None
    except Exception:
        return None


def _set(node_map, names, value):
    for name in names:
        if hasattr(node_map, name):
            node = getattr(node_map, name)
            node.value = type(node.value)(value)
            return name
    raise ValueError(f"camera has none of {names}")


def _configure(node_map, config):
    if config.get("pixel_format"):
        node_map.PixelFormat.value = config["pixel_format"]
        if node_map.PixelFormat.value != config["pixel_format"]:
            raise ValueError("camera refused the pixel format")
    if config.get("exposure_us") is not None:
        if hasattr(node_map, "ExposureAuto"):
            node_map.ExposureAuto.value = "Off"
        _set(node_map, ("ExposureTime", "ExposureTimeAbs"), config["exposure_us"])
    if config.get("gain_db") is not None:
        if hasattr(node_map, "GainAuto"):
            node_map.GainAuto.value = "Off"
        _set(node_map, ("Gain", "GainRaw"), config["gain_db"])
    if hasattr(node_map, "AcquisitionMode"):
        node_map.AcquisitionMode.value = "Continuous"
    if hasattr(node_map, "TriggerSelector"):
        node_map.TriggerSelector.value = "FrameStart"
    if config.get("trigger", "free") == "free":
        node_map.TriggerMode.value = "Off"
    else:
        node_map.TriggerMode.value = "On"
        node_map.TriggerSource.value = "Software" if config["trigger"] == "software" else config.get("trigger_line", "Line1")


def _settings(node_map):
    out = {}
    for name in ("PixelFormat", "ExposureTime", "ExposureTimeAbs", "Gain", "GainRaw", "TriggerMode",
                 "TriggerSource", "Width", "Height"):
        if hasattr(node_map, name):
            out[name] = getattr(node_map, name).value
    return out


# --------------------------------------------------------------------------- ffmpeg pipe

class Stamps:
    """Reads ffmpeg's per-frame lines "<frame number> <pts> <num>/<den>" and hands out seconds by frame number."""

    def __init__(self, stream, diagnostic=None):
        self.stream = stream
        self.diagnostic = diagnostic
        self.seconds = {}
        self.ended = False
        self.ready = threading.Condition()

    def run(self):
        buffer = b""
        try:
            while True:
                chunk = self.stream.read(4096)
                if not chunk:
                    break
                buffer += chunk
                *lines, buffer = buffer.split(b"\n")
                for line in lines:
                    try:
                        number, pts, base = line.decode("utf-8").split()
                        number = int(number)
                        num, den = base.split("/")
                        value = int(pts) * int(num) / int(den)
                    except (ValueError, ZeroDivisionError, OverflowError):
                        if self.diagnostic:
                            self.diagnostic(line)
                        continue
                    with self.ready:
                        self.seconds[number] = value
                        self.ready.notify_all()
            if buffer and self.diagnostic:
                self.diagnostic(buffer)
        finally:
            self.stream.close()
            with self.ready:
                self.ended = True
                self.ready.notify_all()

    def get(self, number, wait):
        end = time.monotonic() + wait
        with self.ready:
            while number not in self.seconds:
                left = end - time.monotonic()
                if self.ended or left <= 0:
                    return None
                self.ready.wait(left)
            for old in [n for n in self.seconds if n < number]:
                del self.seconds[old]
            return self.seconds.pop(number)


class FfmpegSource:
    """RTSP or V4L2 through a separately installed ffmpeg program writing JPEG frames to a pipe.

    ffmpeg also writes one line per frame with the frame's stream timestamp (`-stats_enc_post`)
    to a second pipe, so each frame carries the time it was made in the stream's own clock (the
    RTP timestamp for RTSP, the driver's capture time for V4L2), not only when it arrived here.
    """

    kind = "ffmpeg"
    LOST = object()

    def __init__(self, url, *, ffmpeg="ffmpeg", input_format=None, input_options=(), stall_seconds=2.0,
                 quality=3, queue_size=16, stamp_wait=2.0):
        self.url, self.ffmpeg, self.input_format = url, ffmpeg, input_format
        self.rtsp = url.lower().startswith(("rtsp://", "rtsps://"))
        self.private_input = self.rtsp and ("@" in url or bool(urlsplit(url).query))
        if self.rtsp and any(c in url for c in "\r\n\x00"):
            raise ValueError("invalid camera URL")
        self.input_options = list(input_options)
        self.stall_seconds, self.quality = stall_seconds, quality
        self.stamp_wait = stamp_wait
        self.frames = queue.Queue(maxsize=queue_size)
        self.process = None
        self.reader = None
        self.dropped = 0
        self.errors = b""

    @property
    def is_open(self):
        return self.process is not None

    def command(self, stamps_fd=3):
        cmd = [self.ffmpeg, "-hide_banner", "-loglevel", "error", "-nostdin"]
        if self.private_input:
            cmd += ["-f", "concat", "-safe", "0", "-protocol_whitelist", "pipe,rtsp,rtp,tcp,udp,tls"]
        elif self.rtsp:
            cmd += ["-rtsp_transport", "tcp", "-timeout", str(int(self.stall_seconds * 1e6))]
        if self.input_format:
            cmd += ["-f", self.input_format]
        cmd += self.input_options
        cmd += ["-fflags", "nobuffer", "-flags", "low_delay", "-i", "pipe:0" if self.private_input else self.url, "-an",
                "-fps_mode", "passthrough", "-enc_time_base", "demux",
                "-stats_enc_post", f"pipe:{stamps_fd}", "-stats_enc_post_fmt", "{n} {pts} {tb}",
                "-f", "image2pipe", "-c:v", "mjpeg", "-q:v", str(self.quality), "pipe:1"]
        return cmd

    def _spawn_decoder(self, fd, **options):
        env = {k: v for k, v in os.environ.items() if k.upper() not in
               ("FFREPORT", "MODU_CAMERA_PASSWORD", "MODU_LINE_KEY", "MODU_LINE_PLC_PASSWORD")}
        process = subprocess.Popen(self.command(fd), stdin=subprocess.PIPE if self.private_input else subprocess.DEVNULL,
                                   stdout=subprocess.PIPE, stderr=subprocess.PIPE, bufsize=0, env=env, **options)
        if self.private_input:
            # A single ffconcat input supplies the URL via an anonymous pipe. No temporary
            # file, secret argument or credentials in a process-creation audit record.
            url = self.url.replace("'", "'\\''")
            text = (f"ffconcat version 1.0\nfile '{url}'\noption rtsp_transport tcp\n"
                    f"option timeout {int(self.stall_seconds * 1e6)}\n")
            try:
                with process.stdin:
                    process.stdin.write(text.encode("utf-8"))
            except OSError:
                process.kill()
                process.wait()
                raise
        return process

    def _diagnostic(self, line):
        message = line.decode("utf-8", errors="replace").strip()
        message = re.sub(r"(?i)rtsps?://\S+", "rtsp://***", message)
        if self.private_input:
            parts = urlsplit(self.url)
            for secret in (parts.password, parts.query):
                if secret:
                    message = message.replace(secret, "***").replace(unquote(secret), "***")
        if message:
            self.errors = (self.errors + (message + "\n").encode("utf-8"))[-2000:]

    def _start_decoder(self):
        self.errors = b""
        if WINDOWS:
            # Windows has no pass_fds. Stamps separates timestamp triples from diagnostics.
            self.process = self._spawn_decoder(2)
            return self.process.stderr
        read_end, write_end = os.pipe()
        try:
            self.process = self._spawn_decoder(write_end, pass_fds=(write_end,))
        except OSError:
            os.close(read_end)
            raise
        finally:
            os.close(write_end)
        self.error_reader = threading.Thread(target=self._errors, args=(self.process,), daemon=True)
        self.error_reader.start()
        return os.fdopen(read_end, "rb", buffering=0)

    def open(self):
        self.frames = queue.Queue(maxsize=self.frames.maxsize)
        stamps = Stamps(self._start_decoder(), self._diagnostic)
        thread = threading.Thread(target=stamps.run, daemon=True)
        if WINDOWS:
            self.error_reader = thread
        thread.start()
        self.reader = threading.Thread(target=self._read, args=(self.process, self.frames, stamps), daemon=True)
        self.reader.start()

    def _errors(self, process):
        for line in iter(process.stderr.readline, b""):
            self._diagnostic(line)
        process.stderr.close()

    def _put(self, frames, item):
        while True:
            try:
                frames.put_nowait(item)
                return
            except queue.Full:
                try:
                    frames.get_nowait()
                    self.dropped += 1
                except queue.Empty:
                    pass

    def _read(self, process, frames, stamps):
        pending = b""
        stream = process.stdout
        count = 0
        try:
            while True:
                chunk = stream.read(65536)
                if not chunk:
                    break
                pending += chunk
                while True:
                    start = pending.find(b"\xff\xd8")
                    if start < 0:
                        pending = b""
                        break
                    end = pending.find(b"\xff\xd9", start + 2)
                    if end < 0:
                        pending = pending[start:]
                        break
                    arrived = time.monotonic()
                    made = stamps.get(count, self.stamp_wait)
                    if made is None:
                        # Without its timestamp a frame cannot be dated; start the stream again.
                        self.errors += b"frame without a stream timestamp\n"
                        return
                    self._put(frames, Frame(arrived=arrived, jpeg=pending[start:end + 2], pixel_format="JPEG",
                                            device_seconds=made, frame_id=count))
                    count += 1
                    pending = pending[end + 2:]
        finally:
            self.error_reader.join(.2)
            self._put(frames, self.LOST)

    def trigger(self):
        raise ValueError("RTSP and UVC sources run free")

    def check(self):
        if self.process is None or self.process.poll() is not None:
            raise CameraLost(f"ffmpeg ended: {self.errors.decode('utf-8', errors='replace').strip()[-300:]}")

    def drain(self):
        while True:
            try:
                item = self.frames.get_nowait()
            except queue.Empty:
                return
            if item is self.LOST:
                self._put(self.frames, self.LOST)
                return

    def next(self, timeout):
        try:
            item = self.frames.get(timeout=timeout) if timeout > 0 else self.frames.get_nowait()
        except queue.Empty:
            return None
        if item is self.LOST:
            self._put(self.frames, self.LOST)
            detail = self.errors.decode("utf-8", errors="replace").strip()[-300:]
            raise CameraLost(f"stream ended: {detail or 'no frame from decoder'}")
        return item

    def close(self):
        process, self.process = self.process, None
        if process is not None and process.poll() is None:
            process.terminate()
            try:
                process.wait(3)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(3)


# --------------------------------------------------------------------------- ONVIF

SOAP = "http://www.w3.org/2003/05/soap-envelope"
WSSE = "http://docs.oasis-open.org/wss/2004/01/oasis-200401-wss-wssecurity-secext-1.0.xsd"
WSU = "http://docs.oasis-open.org/wss/2004/01/oasis-200401-wss-wssecurity-utility-1.0.xsd"
DIGEST = "http://docs.oasis-open.org/wss/2004/01/oasis-200401-wss-username-token-profile-1.0#PasswordDigest"


def username_token(user, password, nonce=None, created=None):
    """WS-Security UsernameToken with PasswordDigest = Base64(SHA1(nonce + created + password))."""
    nonce = nonce or secrets.token_bytes(16)
    created = created or time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    digest = base64.b64encode(hashlib.sha1(nonce + created.encode("utf-8") + password.encode("utf-8")).digest()).decode("utf-8")
    return (f'<Security xmlns="{WSSE}" s:mustUnderstand="1"><UsernameToken><Username>{user}</Username>'
            f'<Password Type="{DIGEST}">{digest}</Password>'
            f'<Nonce EncodingType="http://docs.oasis-open.org/wss/2004/01/oasis-200401-soap-message-security-1.0#Base64Binary">'
            f'{base64.b64encode(nonce).decode("utf-8")}</Nonce><Created xmlns="{WSU}">{created}</Created>'
            f'</UsernameToken></Security>')


class _NoRedirect(HTTPRedirectHandler):
    """ONVIF devices answer at their own address. A redirect is an error: nothing is asked of another host."""

    def redirect_request(self, *_):
        return None


_open = build_opener(_NoRedirect).open


def _soap(url, body, user, password, timeout):
    header = f"<s:Header>{username_token(user, password)}</s:Header>" if user else ""
    envelope = f'<?xml version="1.0" encoding="utf-8"?><s:Envelope xmlns:s="{SOAP}">{header}<s:Body>{body}</s:Body></s:Envelope>'
    request = Request(url, data=envelope.encode("utf-8"), headers={"Content-Type": "application/soap+xml; charset=utf-8"})
    with _open(request, timeout=timeout) as reply:
        return ElementTree.fromstring(reply.read())


def _first(root, local):
    for element in root.iter():
        if element.tag.rsplit("}", 1)[-1] == local:
            return element
    return None


def onvif_stream_uri(host, port=80, user="", password="", *, timeout=3.0, profile=None):
    """Ask an ONVIF camera for the RTSP URI of a media profile. Only the given host is contacted."""
    device = f"http://{host}:{port}/onvif/device_service"
    capabilities = _soap(device, '<GetCapabilities xmlns="http://www.onvif.org/ver10/device/wsdl">'
                                 '<Category>Media</Category></GetCapabilities>', user, password, timeout)
    media = _first(capabilities, "XAddr")
    media_url = media.text.strip() if media is not None and media.text else f"http://{host}:{port}/onvif/media_service"
    if urlsplit(media_url).hostname != host:
        # Cameras behind NAT report their internal address; keep talking to the configured host only.
        parts = urlsplit(media_url)
        media_url = urlunsplit((parts.scheme, f"{host}:{port}", parts.path, parts.query, ""))
    profiles = _soap(media_url, '<GetProfiles xmlns="http://www.onvif.org/ver10/media/wsdl"/>', user, password, timeout)
    tokens = [e.attrib.get("token") for e in profiles.iter() if e.tag.rsplit("}", 1)[-1] == "Profiles"]
    if not tokens:
        raise CameraLost("ONVIF camera reports no media profile")
    token = profile if profile in tokens else tokens[0]
    reply = _soap(media_url,
                  '<GetStreamUri xmlns="http://www.onvif.org/ver10/media/wsdl"><StreamSetup>'
                  '<Stream xmlns="http://www.onvif.org/ver10/schema">RTP-Unicast</Stream>'
                  '<Transport xmlns="http://www.onvif.org/ver10/schema"><Protocol>RTSP</Protocol></Transport>'
                  f'</StreamSetup><ProfileToken>{token}</ProfileToken></GetStreamUri>', user, password, timeout)
    uri = _first(reply, "Uri")
    if uri is None or not (uri.text or "").strip().startswith("rtsp"):
        raise CameraLost("ONVIF camera reports no RTSP URI")
    return uri.text.strip()


def with_credentials(url, user, password):
    """RTSP URL with user and password, as ffmpeg expects them."""
    if not url.lower().startswith(("rtsp://", "rtsps://")) or any(c in url for c in "\r\n\x00"):
        raise ValueError("invalid RTSP URL")
    if not user:
        return url
    from urllib.parse import quote
    parts = urlsplit(url)
    netloc = f"{quote(user, safe='')}:{quote(password, safe='')}@{parts.hostname}" + (f":{parts.port}" if parts.port else "")
    return urlunsplit((parts.scheme, netloc, parts.path, parts.query, parts.fragment))


def environment_password(name):
    """Camera passwords come from the environment (systemd EnvironmentFile), never from the config file."""
    return os.environ.get(name, "") if name else ""


if __name__ == "__main__" and len(sys.argv) == 2 and sys.argv[1] in ("--genicam-worker", "--genicam-discover"):
    _genicam_worker(sys.argv[1])

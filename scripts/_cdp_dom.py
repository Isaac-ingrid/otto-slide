#!/usr/bin/env python3
"""Zero-dependency Chrome DevTools Protocol (CDP) DOM measurer & screenshotter.

Pure Python 3.10+ standard library. Launches a local Chrome, Edge, or cached Chromium
binary headless over `127.0.0.1` when the `playwright` Python package is absent, measures
live `Range.getClientRects()` slide geometry (`EXTRACT_JS`), and optionally captures
slide PNG screenshots without external packages.
"""
from __future__ import annotations

import base64
import json
import os
import re
import shutil
import socket
import struct
import subprocess
import tempfile
import threading
import time
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

import _runtime_utils as ru

_WS_PORT_RE = re.compile(r"DevTools listening on ws://127\.0\.0\.1:(\d+)(/\S*)?")


def _no_proxy_opener() -> urllib.request.OpenerDirector:
    return urllib.request.build_opener(urllib.request.ProxyHandler({}))


class _MiniWebSocket:
    """Minimal RFC 6455 client WebSocket over a loopback TCP socket."""

    def __init__(self, ws_url: str, timeout: float = 15.0) -> None:
        parsed = urllib.parse.urlparse(ws_url)
        host = parsed.hostname or "127.0.0.1"
        port = int(parsed.port or 80)
        path = parsed.path or "/"
        if parsed.query:
            path = f"{path}?{parsed.query}"
        self._sock = socket.create_connection((host, port), timeout=timeout)
        self._sock.settimeout(timeout)
        self._buf = bytearray()
        key = base64.b64encode(os.urandom(16)).decode("ascii")
        req = (
            f"GET {path} HTTP/1.1\r\n"
            f"Host: {host}:{port}\r\n"
            "Upgrade: websocket\r\n"
            "Connection: Upgrade\r\n"
            f"Sec-WebSocket-Key: {key}\r\n"
            "Sec-WebSocket-Version: 13\r\n\r\n"
        )
        self._sock.sendall(req.encode("ascii"))
        while b"\r\n\r\n" not in self._buf:
            chunk = self._sock.recv(4096)
            if not chunk:
                raise RuntimeError("CDP WebSocket handshake closed prematurely")
            self._buf.extend(chunk)
        sep = self._buf.index(b"\r\n\r\n") + 4
        hdr = bytes(self._buf[:sep]).decode("latin1", errors="replace")
        del self._buf[:sep]
        if " 101 " not in hdr.splitlines()[0]:
            raise RuntimeError(f"CDP WebSocket handshake rejected: {hdr.splitlines()[0]}")
        self._next_id = 1

    def close(self) -> None:
        try:
            self._send_frame(0x8, b"")
        except OSError:
            pass
        try:
            self._sock.close()
        except OSError:
            pass

    def _read_exact(self, n: int) -> bytes:
        while len(self._buf) < n:
            chunk = self._sock.recv(max(65536, n - len(self._buf)))
            if not chunk:
                raise RuntimeError("CDP WebSocket EOF")
            self._buf.extend(chunk)
        out = bytes(self._buf[:n])
        del self._buf[:n]
        return out

    def _send_frame(self, opcode: int, payload: bytes) -> None:
        mask = os.urandom(4)
        n = len(payload)
        head = bytearray([0x80 | (opcode & 0x0F)])
        if n < 126:
            head.append(0x80 | n)
        elif n < 65536:
            head.append(0x80 | 126)
            head.extend(struct.pack(">H", n))
        else:
            head.append(0x80 | 127)
            head.extend(struct.pack(">Q", n))
        head.extend(mask)
        masked = bytes(b ^ mask[i & 3] for i, b in enumerate(payload))
        self._sock.sendall(bytes(head) + masked)

    def _recv_message(self) -> str:
        chunks: list[bytes] = []
        while True:
            b0, b1 = self._read_exact(2)
            fin = bool(b0 & 0x80)
            opcode = b0 & 0x0F
            masked = bool(b1 & 0x80)
            length = b1 & 0x7F
            if length == 126:
                length = struct.unpack(">H", self._read_exact(2))[0]
            elif length == 127:
                length = struct.unpack(">Q", self._read_exact(8))[0]
            mask_key = self._read_exact(4) if masked else b""
            data = self._read_exact(length)
            if masked:
                data = bytes(b ^ mask_key[i & 3] for i, b in enumerate(data))
            if opcode == 0x8:
                raise RuntimeError("CDP WebSocket closed by browser")
            if opcode == 0x9:
                self._send_frame(0xA, data)
                continue
            if opcode == 0xA:
                continue
            if opcode in (0x0, 0x1, 0x2):
                chunks.append(data)
                if fin:
                    return b"".join(chunks).decode("utf-8", errors="replace")

    def call(self, method: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        cid = self._next_id
        self._next_id += 1
        msg = json.dumps({"id": cid, "method": method, "params": params or {}}, ensure_ascii=False).encode("utf-8")
        self._send_frame(0x1, msg)
        while True:
            raw = self._recv_message()
            obj = json.loads(raw)
            if obj.get("id") == cid:
                if "error" in obj:
                    raise RuntimeError(f"CDP {method} error: {obj['error']}")
                return obj.get("result") or {}


def _candidate_browsers() -> list[str]:
    out: list[str] = []
    sys_b = ru.find_chrome_binary()
    if sys_b:
        out.append(sys_b)
    for c in ru.iter_playwright_cached_chromiums():
        if c not in out:
            out.append(c)
    return out


def _open_page_ws(port: int, opener: urllib.request.OpenerDirector) -> str:
    base = f"http://127.0.0.1:{port}"
    deadline = time.monotonic() + 5.0
    while time.monotonic() < deadline:
        try:
            with opener.open(f"{base}/json/list", timeout=2.0) as resp:
                targets = json.loads(resp.read().decode("utf-8", errors="replace"))
            for t in targets:
                if t.get("type") == "page" and t.get("webSocketDebuggerUrl"):
                    return str(t["webSocketDebuggerUrl"])
            req = urllib.request.Request(f"{base}/json/new?about:blank", method="PUT")
            with opener.open(req, timeout=2.0) as resp:
                created = json.loads(resp.read().decode("utf-8", errors="replace"))
            if created.get("webSocketDebuggerUrl"):
                return str(created["webSocketDebuggerUrl"])
        except Exception:
            time.sleep(0.08)
    raise RuntimeError("Timed out acquiring CDP page target")


class CdpBrowserSession:
    """Context manager launching a temporary headless browser and attaching a CDP page socket."""

    def __init__(self, canvas_w: int, canvas_h: int, *, executable_path: str | None = None) -> None:
        self.canvas_w = canvas_w
        self.canvas_h = canvas_h
        self.executable_path = executable_path
        self._profile_dir: str | None = None
        self._proc: subprocess.Popen[bytes] | None = None
        self.ws: _MiniWebSocket | None = None

    def __enter__(self) -> CdpBrowserSession:
        candidates = [self.executable_path] if self.executable_path else _candidate_browsers()
        if not candidates:
            raise RuntimeError("No local Chrome/Edge/Chromium binary found for CDP")
        last_err: Exception | None = None
        for exe in candidates:
            if not exe:
                continue
            for headless_flag in ("--headless=new", "--headless"):
                try:
                    self._start_once(exe, headless_flag)
                    return self
                except Exception as exc:
                    last_err = exc
                    self._cleanup()
        raise RuntimeError(f"Failed to launch CDP browser: {last_err}")

    def _start_once(self, exe: str, headless_flag: str) -> None:
        self._profile_dir = tempfile.mkdtemp(prefix="otto-slide-cdp-")
        cmd = [
            exe,
            headless_flag,
            "--disable-gpu",
            "--no-first-run",
            "--no-default-browser-check",
            "--disable-extensions",
            "--disable-background-networking",
            "--disable-sync",
            "--mute-audio",
            "--hide-scrollbars",
            "--allow-file-access-from-files",
            f"--window-size={self.canvas_w},{self.canvas_h}",
            "--force-device-scale-factor=1",
            "--remote-debugging-port=0",
            "--remote-debugging-address=127.0.0.1",
            f"--user-data-dir={self._profile_dir}",
            "about:blank",
        ]
        cflags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if ru.is_windows() else 0
        self._proc = subprocess.Popen(
            cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, creationflags=cflags
        )
        found_port: list[int] = []

        def _drain_stderr(pipe: Any) -> None:
            try:
                for raw_line in iter(pipe.readline, b""):
                    m = _WS_PORT_RE.search(raw_line.decode("utf-8", errors="replace"))
                    if m and not found_port:
                        found_port.append(int(m.group(1)))
            except Exception:
                pass

        if self._proc.stderr is not None:
            threading.Thread(target=_drain_stderr, args=(self._proc.stderr,), daemon=True).start()

        port_file = Path(self._profile_dir) / "DevToolsActivePort"
        deadline = time.monotonic() + 7.5
        port = 0
        while time.monotonic() < deadline:
            if found_port:
                port = found_port[0]
                break
            if port_file.is_file():
                lines = port_file.read_text(encoding="utf-8", errors="replace").splitlines()
                if lines and lines[0].strip().isdigit():
                    port = int(lines[0].strip())
                    break
            if self._proc.poll() is not None:
                raise RuntimeError(f"Browser exited early with code {self._proc.returncode}")
            time.sleep(0.05)
        if not port:
            raise RuntimeError("Timed out waiting for DevToolsActivePort")

        opener = _no_proxy_opener()
        page_ws_url = _open_page_ws(port, opener)
        self.ws = _MiniWebSocket(page_ws_url, timeout=15.0)
        self.ws.call("Page.enable")
        self.ws.call("Runtime.enable")
        self.ws.call(
            "Emulation.setDeviceMetricsOverride",
            {"width": self.canvas_w, "height": self.canvas_h, "deviceScaleFactor": 1, "mobile": False},
        )
        self.ws.call(
            "Emulation.setEmulatedMedia",
            {"media": "screen", "features": [{"name": "prefers-reduced-motion", "value": "reduce"}]},
        )

    def goto_slide(self, file_url: str, slide_idx: int) -> None:
        assert self.ws is not None
        target_url = f"{file_url}?slide={slide_idx}"
        self.ws.call("Page.navigate", {"url": target_url})
        ready_js = (
            f"(() => document.readyState === 'complete' "
            f"&& (!document.fonts || document.fonts.status === 'loaded') "
            f"&& Number(document.querySelector('.deck-stage .slide.is-active, #deck-stage .slide.is-active')?.dataset?.slide) === {int(slide_idx)})()"
        )
        deadline = time.monotonic() + 8.0
        while time.monotonic() < deadline:
            ev = self.ws.call("Runtime.evaluate", {"expression": ready_js, "returnByValue": True})
            if ev.get("result", {}).get("value") is True:
                break
            time.sleep(0.04)
        self.ws.call(
            "Runtime.evaluate",
            {"expression": "document.fonts ? document.fonts.ready.then(() => true) : Promise.resolve(true)", "awaitPromise": True},
        )

    def evaluate_json(self, expression: str) -> Any:
        assert self.ws is not None
        ev = self.ws.call(
            "Runtime.evaluate",
            {"expression": expression, "returnByValue": True, "awaitPromise": True},
        )
        if "exceptionDetails" in ev:
            raise RuntimeError(f"CDP JS exception: {ev['exceptionDetails']}")
        return ev.get("result", {}).get("value")

    def screenshot_png(self) -> bytes:
        assert self.ws is not None
        shot = self.ws.call("Page.captureScreenshot", {"format": "png", "fromSurface": True})
        b64 = shot.get("data") or ""
        if not b64:
            raise RuntimeError("Empty screenshot data from CDP")
        return base64.b64decode(b64)

    def _cleanup(self) -> None:
        if self.ws is not None:
            self.ws.close()
            self.ws = None
        if self._proc is not None:
            try:
                if self._proc.poll() is None:
                    self._proc.terminate()
                    try:
                        self._proc.wait(timeout=2.5)
                    except subprocess.TimeoutExpired:
                        self._proc.kill()
                        self._proc.wait(timeout=2.0)
            except OSError:
                pass
            if self._proc.stderr is not None:
                try:
                    self._proc.stderr.close()
                except OSError:
                    pass
            self._proc = None
        if self._profile_dir:
            shutil.rmtree(self._profile_dir, ignore_errors=True)
            self._profile_dir = None

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        self._cleanup()

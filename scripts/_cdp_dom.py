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
from pathlib import Path
import shutil
import signal
import socket
import struct
import subprocess
import tempfile
import time
from typing import Any
import urllib.parse
import urllib.request

import _runtime_utils as ru

MAX_CDP_MESSAGE_BYTES = 32 * 1024 * 1024
MAX_HANDSHAKE_BYTES = 65536


def _no_proxy_opener() -> urllib.request.OpenerDirector:
    return urllib.request.build_opener(urllib.request.ProxyHandler({}))


class _MiniWebSocket:
    """Minimal RFC 6455 client WebSocket over a loopback TCP socket with deadline and size caps."""

    def __init__(self, ws_url: str, timeout: float = 15.0, *, max_message_bytes: int = MAX_CDP_MESSAGE_BYTES) -> None:
        parsed = urllib.parse.urlparse(ws_url)
        host = parsed.hostname or "127.0.0.1"
        port = int(parsed.port or 80)
        path = parsed.path or "/"
        if parsed.query:
            path = f"{path}?{parsed.query}"
        self._timeout = max(0.5, float(timeout))
        self._max_message_bytes = max(4096, int(max_message_bytes))
        deadline = time.monotonic() + self._timeout
        self._sock = socket.create_connection((host, port), timeout=self._timeout)
        self._sock.settimeout(self._timeout)
        self._buf = bytearray()
        try:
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
                rem = deadline - time.monotonic()
                if rem <= 0:
                    raise TimeoutError("CDP WebSocket handshake timed out")
                if len(self._buf) > MAX_HANDSHAKE_BYTES:
                    raise RuntimeError("CDP WebSocket handshake header exceeded size budget")
                self._sock.settimeout(max(0.05, rem))
                chunk = self._sock.recv(4096)
                if not chunk:
                    raise RuntimeError("CDP WebSocket handshake closed prematurely")
                self._buf.extend(chunk)
            sep = self._buf.index(b"\r\n\r\n") + 4
            hdr = bytes(self._buf[:sep]).decode("latin1", errors="replace")
            del self._buf[:sep]
            if " 101 " not in hdr.splitlines()[0]:
                raise RuntimeError(f"CDP WebSocket handshake rejected: {hdr.splitlines()[0]}")
            self._sock.settimeout(self._timeout)
        except BaseException:
            try:
                self._sock.close()
            except OSError:
                pass
            raise
        self._next_id = 1

    def close(self) -> None:
        try:
            self._sock.settimeout(0.5)
            self._send_frame(0x8, b"")
        except OSError:
            pass
        try:
            self._sock.close()
        except OSError:
            pass

    def _read_exact(self, n: int, deadline: float | None = None) -> bytes:
        while len(self._buf) < n:
            if deadline is not None:
                rem = deadline - time.monotonic()
                if rem <= 0:
                    raise TimeoutError("CDP WebSocket read timed out")
                self._sock.settimeout(max(0.05, rem))
            chunk = self._sock.recv(min(262144, max(4096, n - len(self._buf))))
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

    def _recv_message(self, deadline: float | None = None) -> str:
        chunks: list[bytes] = []
        total_bytes = 0
        while True:
            b0, b1 = self._read_exact(2, deadline)
            fin = bool(b0 & 0x80)
            opcode = b0 & 0x0F
            masked = bool(b1 & 0x80)
            length = b1 & 0x7F
            if length == 126:
                length = struct.unpack(">H", self._read_exact(2, deadline))[0]
            elif length == 127:
                length = struct.unpack(">Q", self._read_exact(8, deadline))[0]
            if length > self._max_message_bytes or (total_bytes + length) > self._max_message_bytes:
                raise ValueError(f"CDP WebSocket message exceeded size limit ({self._max_message_bytes} bytes)")
            mask_key = self._read_exact(4, deadline) if masked else b""
            data = self._read_exact(length, deadline)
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
                total_bytes += len(data)
                if fin:
                    return b"".join(chunks).decode("utf-8", errors="replace")

    def call(self, method: str, params: dict[str, Any] | None = None, *, timeout: float | None = None) -> dict[str, Any]:
        cid = self._next_id
        self._next_id += 1
        eff_timeout = max(0.2, float(timeout if timeout is not None else self._timeout))
        deadline = time.monotonic() + eff_timeout
        msg = json.dumps({"id": cid, "method": method, "params": params or {}}, ensure_ascii=False).encode("utf-8")
        self._sock.settimeout(eff_timeout)
        self._send_frame(0x1, msg)
        while True:
            if time.monotonic() >= deadline:
                raise TimeoutError(f"CDP {method} timed out after {eff_timeout:.1f}s")
            raw = self._recv_message(deadline)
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


def switch_slide_js(slide_idx: int) -> str:
    """Reuse a loaded capture document. A non-stage page needs a real navigation."""
    return """(async () => {
      const api = window.deckApi;
      if (!api?.goTo || !api?.settle) return false;
      api.goTo(%d, {instant:true, revealAll:true});
      api.settle();
      const active = document.querySelector('#deck-stage .slide.is-active');
      if (Number(active?.dataset.slide) !== %d) return false;
      active.getBoundingClientRect();
      await document.fonts.ready;
      return true;
    })()""" % (slide_idx, slide_idx)


class CdpBrowserSession:
    """Context manager launching a temporary headless browser and attaching a CDP page socket."""

    def __init__(
        self,
        canvas_w: int,
        canvas_h: int,
        *,
        executable_path: str | None = None,
        offline: bool = True,
        enable_webgl: bool = False,
        command_timeout: float = 15.0,
        nav_timeout: float = 8.0,
    ) -> None:
        self.canvas_w = canvas_w
        self.canvas_h = canvas_h
        self.executable_path = executable_path
        self.offline = offline
        self.enable_webgl = bool(enable_webgl)
        self.command_timeout = max(0.5, float(command_timeout))
        self.nav_timeout = max(0.5, float(nav_timeout))
        self._profile_dir: str | None = None
        self._proc: subprocess.Popen[bytes] | None = None
        self.ws: _MiniWebSocket | None = None
        self.cleanup_warnings: list[str] = []
        self._loaded_url: str | None = None
        self.forced_exit = False
        self.exit_code: int | None = None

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
                    self.cleanup_warnings = []
                    self._start_once(exe, headless_flag)
                    return self
                except BaseException as exc:
                    self._cleanup()
                    if not isinstance(exc, Exception):
                        raise
                    last_err = exc
        raise RuntimeError(f"Failed to launch CDP browser: {last_err}")

    def _start_once(self, exe: str, headless_flag: str) -> None:
        self._profile_dir = tempfile.mkdtemp(prefix="otto-slide-cdp-")
        gpu_flags = (
            ["--enable-webgl", "--ignore-gpu-blocklist", "--enable-unsafe-swiftshader"]
            if self.enable_webgl
            else ["--disable-gpu"]
        )
        cmd = [
            exe,
            headless_flag,
            *gpu_flags,
            "--no-first-run",
            "--no-default-browser-check",
            "--disable-extensions",
            "--disable-background-networking",
            "--disable-sync",
            "--disable-crash-reporter",
            "--mute-audio",
            "--hide-scrollbars",
            "--allow-file-access-from-files",
            f"--window-size={self.canvas_w},{self.canvas_h}",
            "--force-device-scale-factor=1",
            "--remote-debugging-port=0",
            "--remote-debugging-address=127.0.0.1",
            f"--user-data-dir={self._profile_dir}",
        ]
        if self.offline:
            cmd.append("--host-resolver-rules=MAP * ~NOTFOUND , EXCLUDE 127.0.0.1 , EXCLUDE localhost")
        cmd.append("about:blank")
        cflags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if ru.is_windows() else 0
        popen_kw: dict[str, Any] = {
            "stdout": subprocess.DEVNULL,
            # DevToolsActivePort supplies the port. Never close a pipe held by a
            # blocked reader thread during shutdown (Windows BufferedReader lock).
            "stderr": subprocess.DEVNULL,
            "creationflags": cflags,
        }
        if not ru.is_windows():
            popen_kw["start_new_session"] = True
        self._proc = subprocess.Popen(cmd, **popen_kw)
        self.forced_exit = False
        self.exit_code = None
        port_file = Path(self._profile_dir) / "DevToolsActivePort"
        deadline = time.monotonic() + 7.5
        port = 0
        while time.monotonic() < deadline:
            if port_file.is_file():
                try:
                    lines = port_file.read_text(encoding="utf-8", errors="replace").splitlines()
                except OSError:  # the browser may still have the file open
                    lines = []
                if len(lines) >= 2 and lines[0].strip().isdigit() and int(lines[0].strip()) > 0:
                    port = int(lines[0].strip())
                    break
            if self._proc.poll() is not None:
                raise RuntimeError(f"Browser exited early with code {self._proc.returncode}")
            time.sleep(0.05)
        if not port:
            raise RuntimeError("Timed out waiting for DevToolsActivePort")

        opener = _no_proxy_opener()
        page_ws_url = _open_page_ws(port, opener)
        self.ws = _MiniWebSocket(page_ws_url, timeout=self.command_timeout)
        self.ws.call("Page.enable")
        self.ws.call("Runtime.enable")
        if self.offline:
            try:
                self.ws.call("Network.enable")
                self.ws.call(
                    "Network.emulateNetworkConditions",
                    {"offline": True, "latency": 0, "downloadThroughput": 0, "uploadThroughput": 0},
                )
            except Exception as exc:
                raise RuntimeError(f"CDP offline network isolation failed before navigation: {exc}") from exc
        self.ws.call(
            "Emulation.setDeviceMetricsOverride",
            {"width": self.canvas_w, "height": self.canvas_h, "deviceScaleFactor": 1, "mobile": False},
        )
        self.ws.call(
            "Emulation.setEmulatedMedia",
            {"media": "screen", "features": [{"name": "prefers-reduced-motion", "value": "reduce"}]},
        )

    def goto_slide(self, file_url: str, slide_idx: int, *, reload: bool = False) -> None:
        assert self.ws is not None
        if not reload and self._loaded_url == file_url:
            try:
                if self.evaluate_json(switch_slide_js(slide_idx)) is True:
                    return
            except (RuntimeError, OSError):
                pass
        self._loaded_url = None
        target_url = f"{file_url}?slide={slide_idx}"
        nav_token = f"nav-{time.monotonic_ns()}"
        try:
            self.ws.call(
                "Runtime.evaluate",
                {"expression": f"window.__ottoNavOld = {json.dumps(nav_token)}; true;", "returnByValue": True},
                timeout=min(2.0, self.command_timeout),
            )
        except (RuntimeError, OSError):
            pass
        nav_res = self.ws.call("Page.navigate", {"url": target_url}, timeout=self.nav_timeout)
        if nav_res.get("errorText"):
            raise RuntimeError(f"CDP navigation failed for {target_url}: {nav_res['errorText']}")
        ready_js = (
            f"(() => window.__ottoNavOld !== {json.dumps(nav_token)} "
            f"&& document.readyState === 'complete' "
            f"&& (!document.fonts || document.fonts.status === 'loaded') "
            f"&& Number(document.querySelector('.deck-stage .slide.is-active, #deck-stage .slide.is-active')?.dataset?.slide) === {int(slide_idx)})()"
        )
        deadline = time.monotonic() + self.nav_timeout
        ready = False
        while time.monotonic() < deadline:
            rem = max(0.15, deadline - time.monotonic())
            ev = self.ws.call("Runtime.evaluate", {"expression": ready_js, "returnByValue": True}, timeout=rem)
            if ev.get("result", {}).get("value") is True:
                ready = True
                break
            time.sleep(0.04)
        if not ready:
            raise TimeoutError(f"Timed out waiting for slide {slide_idx} readiness ({self.nav_timeout:.1f}s) at {target_url}")
        self.ws.call(
            "Runtime.evaluate",
            {"expression": "document.fonts ? document.fonts.ready.then(() => true) : Promise.resolve(true)", "awaitPromise": True},
            timeout=self.nav_timeout,
        )
        self._loaded_url = file_url

    def evaluate_json(self, expression: str) -> Any:
        assert self.ws is not None
        ev = self.ws.call(
            "Runtime.evaluate",
            {"expression": expression, "returnByValue": True, "awaitPromise": True},
            timeout=self.command_timeout,
        )
        if "exceptionDetails" in ev:
            raise RuntimeError(f"CDP JS exception: {ev['exceptionDetails']}")
        return ev.get("result", {}).get("value")

    def screenshot_png(self) -> bytes:
        assert self.ws is not None
        shot = self.ws.call("Page.captureScreenshot", {"format": "png", "fromSurface": True}, timeout=self.command_timeout)
        b64 = shot.get("data") or ""
        if not b64:
            raise RuntimeError("Empty screenshot data from CDP")
        return base64.b64decode(b64)

    def _cleanup(self) -> None:
        self._loaded_url = None
        if self.ws is not None:
            try:
                self.ws.call("Browser.close", timeout=1.0)
            except (OSError, RuntimeError, EOFError, ValueError):
                # Chromium may close the socket before acknowledging Browser.close.
                pass
            self.ws.close()
            self.ws = None
        proc, self._proc = self._proc, None
        if proc is not None:
            try:
                self.exit_code = proc.wait(timeout=1.5)
            except (OSError, subprocess.SubprocessError):
                self.forced_exit = True
                try:
                    if ru.is_windows():
                        cflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
                        tk = subprocess.run(
                            ["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                            timeout=2.0, check=False, creationflags=cflags,
                        )
                        if tk.returncode not in (0, 128):
                            raise subprocess.CalledProcessError(tk.returncode, tk.args)
                    else:
                        os.killpg(proc.pid, signal.SIGTERM)
                    self.exit_code = proc.wait(timeout=1.0)
                except (OSError, subprocess.SubprocessError) as exc:
                    self.cleanup_warnings.append(f"browser tree shutdown failed: {exc}")
                    if not ru.is_windows():
                        try:
                            os.killpg(proc.pid, signal.SIGKILL)
                        except OSError:
                            pass
                    try:
                        proc.kill()
                    except (OSError, subprocess.SubprocessError) as err:
                        self.cleanup_warnings.append(f"browser kill failed: {err}")
                    try:
                        self.exit_code = proc.wait(timeout=1.0)
                    except (OSError, subprocess.SubprocessError) as err:
                        self.cleanup_warnings.append(f"browser wait failed: {err}")
        prof_dir, self._profile_dir = self._profile_dir, None
        if prof_dir:
            last_rm_err: OSError | None = None
            for attempt in range(8):
                try:
                    if Path(prof_dir).exists():
                        shutil.rmtree(prof_dir)
                    last_rm_err = None
                    break
                except OSError as exc:
                    last_rm_err = exc
                    if attempt < 7:
                        time.sleep(0.08)
            if last_rm_err is not None and Path(prof_dir).exists():
                self.cleanup_warnings.append(f"temporary CDP profile cleanup incomplete ({prof_dir}): {last_rm_err}")

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        self._cleanup()

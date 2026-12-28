"""Unified backend server entry point for desktop sidecar & dynamic port launches.

Emits a single flushed stdout handshake line once bound and ready:
    LOOKBUSY_READY {"host":"127.0.0.1","port":<port>,"url":"http://127.0.0.1:<port>"}
"""

from __future__ import annotations

import argparse
import ctypes
import json
import os
import socket
import sys
import threading
import time
from typing import Sequence

import uvicorn


def _can_bind(host: str, port: int) -> int | None:
    """Return the bound port number if available, or None if already in use."""
    family = socket.AF_INET6 if ":" in host else socket.AF_INET
    with socket.socket(family, socket.SOCK_STREAM) as sock:
        try:
            sock.bind((host, port))
            return int(sock.getsockname()[1])
        except OSError:
            return None


def pick_available_port(
    host: str,
    preferred_port: int,
    allow_fallback: bool = True,
) -> int:
    """Choose a free TCP port on host.

    - preferred_port == 0 -> immediately ask OS for an ephemeral port.
    - Otherwise try preferred_port first; if busy and allow_fallback is True,
      probe preferred_port+1 .. preferred_port+20, then fall back to OS ephemeral port.
    """
    if preferred_port == 0:
        port = _can_bind(host, 0)
        if port is None:
            raise OSError(f"Unable to allocate ephemeral port on {host}")
        return port

    if _can_bind(host, preferred_port) is not None:
        return preferred_port

    if not allow_fallback:
        raise OSError(f"Port {preferred_port} on {host} is already in use")

    for candidate in range(preferred_port + 1, preferred_port + 21):
        if candidate > 65535:
            break
        if _can_bind(host, candidate) is not None:
            return candidate

    port = _can_bind(host, 0)
    if port is None:
        raise OSError(f"Unable to allocate fallback port on {host}")
    return port


def is_pid_alive(pid: int) -> bool:
    """Cross-platform check for whether a process ID is currently running."""
    if pid <= 0:
        return False
    if sys.platform == "win32":
        PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
        STILL_ACTIVE = 259
        kernel32 = ctypes.windll.kernel32
        handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, int(pid))
        if not handle:
            return False
        try:
            exit_code = ctypes.c_ulong(0)
            ok = kernel32.GetExitCodeProcess(handle, ctypes.byref(exit_code))
            return bool(ok and exit_code.value == STILL_ACTIVE)
        finally:
            kernel32.CloseHandle(handle)
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True


class ReadyServer(uvicorn.Server):
    """Uvicorn server emitting a LOOKBUSY_READY handshake line after startup."""

    def __init__(self, config: uvicorn.Config, host: str, port: int) -> None:
        super().__init__(config)
        self._ready_host = host
        self._ready_port = port

    async def startup(self, sockets=None) -> None:
        await super().startup(sockets=sockets)
        if not self.started:
            return
        url = f"http://{self._ready_host}:{self._ready_port}"
        payload = json.dumps(
            {"host": self._ready_host, "port": self._ready_port, "url": url},
            separators=(",", ":"),
        )
        print(f"LOOKBUSY_READY {payload}", flush=True)


def _start_parent_watchdog(server: uvicorn.Server, parent_pid: int) -> threading.Thread:
    def _watch() -> None:
        while not server.should_exit:
            time.sleep(1.0)
            if not is_pid_alive(parent_pid):
                server.should_exit = True
                break

    thread = threading.Thread(target=_watch, name="lookbusy-parent-watchdog", daemon=True)
    thread.start()
    return thread


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="LookBusy Reader server entry point")
    parser.add_argument("--host", default="127.0.0.1", help="Bind host (default: 127.0.0.1)")
    parser.add_argument(
        "--port",
        type=int,
        default=8765,
        help="Preferred port; pass 0 for OS-assigned ephemeral port (default: 8765)",
    )
    parser.add_argument(
        "--no-auto-port",
        action="store_true",
        help="Fail instead of falling back if preferred port is busy",
    )
    parser.add_argument(
        "--parent-pid",
        type=int,
        default=None,
        help="Optional parent PID to monitor; server exits when parent exits",
    )
    args = parser.parse_args(list(argv) if argv is not None else None)

    port = pick_available_port(
        host=args.host,
        preferred_port=args.port,
        allow_fallback=not args.no_auto_port,
    )

    from backend.main import app

    config = uvicorn.Config(
        app=app,
        host=args.host,
        port=port,
        log_level="warning",
        access_log=False,
    )
    server = ReadyServer(config, host=args.host, port=port)

    if args.parent_pid is not None:
        _start_parent_watchdog(server, args.parent_pid)

    server.run()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

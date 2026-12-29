"""Build the PyInstaller --onedir Python Sidecar for LookBusy Reader desktop releases.

Usage:
    uv run python scripts/build_sidecar.py
    uv run python scripts/build_sidecar.py --skip-smoke
    uv run python scripts/build_sidecar.py --output-dir src-tauri/binaries/sidecar
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import queue
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_OUTPUT_DIR = REPO_ROOT / "src-tauri" / "binaries" / "sidecar"
BUILD_ROOT = REPO_ROOT / "build" / "pyinstaller"

HIDDEN_IMPORTS = [
    "uvicorn.logging",
    "uvicorn.loops.auto",
    "uvicorn.loops.asyncio",
    "uvicorn.protocols.http.auto",
    "uvicorn.protocols.http.h11_impl",
    "uvicorn.protocols.http.httptools_impl",
    "uvicorn.protocols.websockets.auto",
    "uvicorn.lifespan.on",
    "uvicorn.lifespan.off",
    "socksio",
    "socks",
    "lxml._elementpath",
    "lxml.etree",
    "lxml.html",
    "PIL.Image",
    "qrcode.image.pil",
]

EXCLUDES = [
    "pytest",
    "_pytest",
    "tkinter",
    "matplotlib",
    "numpy",
    "scipy",
    "pandas",
    "IPython",
    "jupyter",
]


def _format_add_data(src: Path, dest: str) -> str:
    return f"{src}{os.pathsep}{dest}"


def _build_pyinstaller() -> Path:
    entry = REPO_ROOT / "backend" / "server_entry.py"
    example_sources = REPO_ROOT / "config" / "sources.example.json"
    icons_dir = REPO_ROOT / "assets" / "icons"
    plugins_dir = REPO_ROOT / "plugins"
    skins_catalog_dir = REPO_ROOT / "skins_catalog"
    if not entry.is_file():
        raise FileNotFoundError(f"Missing server entrypoint: {entry}")
    if not example_sources.is_file():
        raise FileNotFoundError(f"Missing example sources: {example_sources}")
    if not icons_dir.is_dir():
        raise FileNotFoundError(f"Missing icons directory: {icons_dir}")
    if not plugins_dir.is_dir():
        raise FileNotFoundError(f"Missing plugins directory: {plugins_dir}")
    if not skins_catalog_dir.is_dir():
        raise FileNotFoundError(f"Missing skins catalog directory: {skins_catalog_dir}")

    work_dir = BUILD_ROOT / "work"
    spec_dir = BUILD_ROOT / "spec"
    dist_dir = BUILD_ROOT / "dist"
    for d in (work_dir, spec_dir, dist_dir):
        d.mkdir(parents=True, exist_ok=True)

    cmd = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--onedir",
        "--noconsole",
        "--clean",
        "--noconfirm",
        "--name",
        "lookbusy-server",
        "--paths",
        str(REPO_ROOT),
        "--workpath",
        str(work_dir),
        "--specpath",
        str(spec_dir),
        "--distpath",
        str(dist_dir),
        "--add-data",
        _format_add_data(example_sources, "config"),
        "--add-data",
        _format_add_data(icons_dir, "assets/icons"),
        "--add-data",
        _format_add_data(plugins_dir, "plugins"),
        "--add-data",
        _format_add_data(skins_catalog_dir, "skins_catalog"),
        "--collect-data",
        "trafilatura",
        "--collect-data",
        "certifi",
        "--collect-submodules",
        "backend",
    ]
    for mod in HIDDEN_IMPORTS:
        cmd.extend(["--hidden-import", mod])
    for mod in EXCLUDES:
        cmd.extend(["--exclude-module", mod])
    cmd.append(str(entry))

    print(f"[build_sidecar] Running PyInstaller: {' '.join(cmd)}")
    result = subprocess.run(cmd, cwd=str(REPO_ROOT), check=False)
    if result.returncode != 0:
        raise RuntimeError(f"PyInstaller failed with exit code {result.returncode}")

    built_dir = dist_dir / "lookbusy-server"
    exe_name = "lookbusy-server.exe" if sys.platform == "win32" else "lookbusy-server"
    if not (built_dir / exe_name).is_file():
        raise FileNotFoundError(f"Expected sidecar executable not found: {built_dir / exe_name}")
    return built_dir


def _sync_output_dir(built_dir: Path, output_dir: Path) -> Path:
    if output_dir.exists():
        shutil.rmtree(output_dir)
    output_dir.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(built_dir, output_dir)
    exe_name = "lookbusy-server.exe" if sys.platform == "win32" else "lookbusy-server"
    return output_dir / exe_name


def _http_get(url: str, timeout: float = 10.0) -> tuple[int, str, bytes]:
    req = urllib.request.Request(url, method="GET")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.status, resp.headers.get("Content-Type", ""), resp.read()


def _smoke_test_sidecar(sidecar_exe: Path) -> None:
    print(f"[build_sidecar] Running isolated smoke probe: {sidecar_exe}")
    with tempfile.TemporaryDirectory(prefix="lookbusy-sidecar-smoke-") as tmp:
        tmp_path = Path(tmp)
        data_dir = tmp_path / "data"
        env = os.environ.copy()
        env["LOOKBUSY_DATA_DIR"] = str(data_dir)
        env["PYTHONUNBUFFERED"] = "1"

        creationflags = 0
        if sys.platform == "win32":
            creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)

        proc = subprocess.Popen(
            [
                str(sidecar_exe),
                "--host",
                "127.0.0.1",
                "--port",
                "0",
                "--parent-pid",
                str(os.getpid()),
            ],
            cwd=str(tmp_path),
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            creationflags=creationflags,
        )

        lines: queue.Queue[str | None] = queue.Queue()
        stderr_lines: list[str] = []

        def _read_stdout() -> None:
            assert proc.stdout is not None
            for line in proc.stdout:
                lines.put(line.rstrip("\r\n"))
            lines.put(None)

        def _read_stderr() -> None:
            assert proc.stderr is not None
            for line in proc.stderr:
                text = line.strip()
                if text:
                    stderr_lines.append(text)

        t_out = threading.Thread(target=_read_stdout, daemon=True)
        t_err = threading.Thread(target=_read_stderr, daemon=True)
        t_out.start()
        t_err.start()

        try:
            deadline = time.monotonic() + 20.0
            api_base = None
            while time.monotonic() < deadline:
                remaining = max(0.1, deadline - time.monotonic())
                try:
                    line = lines.get(timeout=remaining)
                except queue.Empty:
                    break
                if line is None:
                    break
                if line.startswith("LOOKBUSY_READY "):
                    payload = json.loads(line[len("LOOKBUSY_READY ") :])
                    api_base = str(payload.get("url") or "").strip()
                    break

            if not api_base:
                err_tail = "\n".join(stderr_lines[-20:])
                raise RuntimeError(
                    f"Sidecar did not emit LOOKBUSY_READY within 20s (rc={proc.poll()}).\n{err_tail}"
                )

            status, _, body = _http_get(f"{api_base}/api/health")
            health = json.loads(body.decode("utf-8"))
            if status != 200 or health.get("ok") is not True:
                raise RuntimeError(f"/api/health check failed: status={status} body={health}")

            status, _, body = _http_get(f"{api_base}/api/bootstrap")
            bootstrap = json.loads(body.decode("utf-8"))
            if status != 200 or not bootstrap.get("sources") or not bootstrap.get("settings"):
                raise RuntimeError(
                    f"/api/bootstrap check failed: status={status} "
                    f"sources={len(bootstrap.get('sources') or [])}"
                )

            status, content_type, icon_bytes = _http_get(f"{api_base}/api/appearance/icon/mail")
            if status != 200 or not content_type.startswith("image/png") or not icon_bytes:
                raise RuntimeError(
                    f"/api/appearance/icon/mail check failed: "
                    f"status={status} content_type={content_type} bytes={len(icon_bytes)}"
                )

            for mono_id in ("mono-dark", "mono-light"):
                st_m, ct_m, b_m = _http_get(f"{api_base}/api/appearance/icon/{mono_id}")
                if st_m != 200 or not ct_m.startswith("image/png") or not b_m:
                    raise RuntimeError(f"/api/appearance/icon/{mono_id} check failed: status={st_m}")

            st_p, _, body_p = _http_get(f"{api_base}/api/plugins")
            plugins_data = json.loads(body_p.decode("utf-8"))
            all_plugin_ids = {
                item["id"]
                for item in (plugins_data.get("installed") or []) + (plugins_data.get("catalog") or [])
            }
            expected_plugins = {"adhd-focus-reading", "reading-ruler", "word-meter"}
            if st_p != 200 or not expected_plugins.issubset(all_plugin_ids):
                raise RuntimeError(f"/api/plugins missing official plugins: got={sorted(all_plugin_ids)}")

            st_s, _, body_s = _http_get(f"{api_base}/api/skins/custom")
            skins_data = json.loads(body_s.decode("utf-8"))
            all_skin_ids = {
                item["id"]
                for item in (skins_data.get("installed") or []) + (skins_data.get("catalog") or [])
            }
            if st_s != 200 or not {"slate-night", "warm-paper"}.issubset(all_skin_ids):
                raise RuntimeError(f"/api/skins/custom missing catalog skins: got={sorted(all_skin_ids)}")

            db_path = data_dir / "workfeed.db"
            if not db_path.is_file():
                raise RuntimeError(f"Expected SQLite DB was not created: {db_path}")

            print(
                f"[build_sidecar] Smoke PASS: {api_base} | "
                f"sources={len(bootstrap['sources'])} | "
                f"plugins={len(all_plugin_ids)} | skins={len(all_skin_ids)} | "
                f"icon={len(icon_bytes)}B | db={db_path.name}"
            )
        finally:
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait(timeout=5)
            t_out.join(timeout=2)
            t_err.join(timeout=2)


def _dir_stats(directory: Path) -> tuple[int, int]:
    file_count = 0
    total_bytes = 0
    for p in directory.rglob("*"):
        if p.is_file():
            file_count += 1
            total_bytes += p.stat().st_size
    return file_count, total_bytes


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build LookBusy Reader Python Sidecar")
    parser.add_argument(
        "--skip-smoke",
        action="store_true",
        help="Skip the isolated sidecar cold-start smoke probe",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=DEFAULT_OUTPUT_DIR,
        help=f"Output directory for the packaged sidecar (default: {DEFAULT_OUTPUT_DIR})",
    )
    args = parser.parse_args(argv)

    built_dir = _build_pyinstaller()
    output_dir = args.output_dir.resolve()
    sidecar_exe = _sync_output_dir(built_dir, output_dir)

    file_count, total_bytes = _dir_stats(output_dir)
    print(
        f"[build_sidecar] Staged sidecar at {output_dir} "
        f"({file_count} files, {total_bytes / (1024 * 1024):.1f} MB)"
    )

    if not args.skip_smoke:
        _smoke_test_sidecar(sidecar_exe)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Literal

_DEFAULT_CONFIG_PATH = Path(__file__).resolve().parent / "config.json"
_USER_CONFIG_PATH = Path.home() / ".plt_ternary" / "config.json"


def _load_server_config(config_path: str | Path | None = None) -> dict[str, Any]:
    """Load server section from config.json without importing matplotlib."""
    srv: dict[str, Any] = {
        "host": "127.0.0.1",
        "port": 8765,
        "startup_timeout": 15.0,
        "request_timeout": 30.0,
        "preload_qt": True,
    }
    if _DEFAULT_CONFIG_PATH.exists():
        with _DEFAULT_CONFIG_PATH.open("r", encoding="utf-8") as f:
            data = json.load(f)
            if isinstance(data, dict) and isinstance(data.get("server"), dict):
                srv.update(data["server"])

    override_path: Path | None = None
    if config_path:
        override_path = Path(config_path)
    elif _USER_CONFIG_PATH.exists():
        override_path = _USER_CONFIG_PATH

    if override_path is not None:
        with override_path.open("r", encoding="utf-8") as f:
            data = json.load(f)
            if isinstance(data, dict) and isinstance(data.get("server"), dict):
                srv.update(data["server"])
    return srv


def _resolve_endpoint(
    host: str | None,
    port: int | None,
    config_path: str | Path | None,
) -> tuple[str, int, dict[str, Any]]:
    srv = _load_server_config(config_path)
    resolved_host = host if host is not None else str(srv["host"])
    resolved_port = port if port is not None else int(srv["port"])
    return resolved_host, resolved_port, srv


def is_server_running(
    host: str | None = None,
    port: int | None = None,
    *,
    timeout: float = 0.5,
    config_path: str | Path | None = None,
) -> bool:
    """Check whether the resident ternary_chart server responds to /health."""
    resolved_host, resolved_port, _ = _resolve_endpoint(host, port, config_path)
    url = f"http://{resolved_host}:{resolved_port}/health"
    try:
        with urllib.request.urlopen(url, timeout=timeout) as resp:
            return resp.status == 200
    except (urllib.error.URLError, TimeoutError, OSError):
        return False


def ensure_server_running(
    host: str | None = None,
    port: int | None = None,
    *,
    startup_timeout: float | None = None,
    preload_qt: bool | None = None,
    config_path: str | Path | None = None,
) -> tuple[str, int]:
    """Ensure the resident server is running; start it in background and wait if not."""
    resolved_host, resolved_port, srv = _resolve_endpoint(host, port, config_path)
    if is_server_running(resolved_host, resolved_port, config_path=config_path):
        return resolved_host, resolved_port

    wait_sec = (
        startup_timeout
        if startup_timeout is not None
        else float(srv["startup_timeout"])
    )
    use_preload_qt = (
        preload_qt if preload_qt is not None else bool(srv["preload_qt"])
    )

    cmd = [
        sys.executable,
        "-m",
        "ternary_chart.server",
        "--host",
        resolved_host,
        "--port",
        str(resolved_port),
    ]
    if config_path is not None:
        cmd.extend(["--config", str(Path(config_path).resolve())])
    if not use_preload_qt:
        cmd.append("--no-preload-qt")

    env = os.environ.copy()
    pkg_parent = str(Path(__file__).resolve().parent.parent)
    existing_pypath = env.get("PYTHONPATH", "")
    if pkg_parent not in existing_pypath.split(os.pathsep):
        env["PYTHONPATH"] = (
            f"{pkg_parent}{os.pathsep}{existing_pypath}"
            if existing_pypath
            else pkg_parent
        )

    popen_kwargs: dict[str, Any] = {
        "stdin": subprocess.DEVNULL,
        "stdout": subprocess.DEVNULL,
        "stderr": subprocess.DEVNULL,
        "env": env,
        "close_fds": True,
    }
    if sys.platform == "win32":
        popen_kwargs["creationflags"] = (
            subprocess.DETACHED_PROCESS
            | subprocess.CREATE_NEW_PROCESS_GROUP
            | subprocess.CREATE_NO_WINDOW
        )
    else:
        popen_kwargs["start_new_session"] = True

    proc = subprocess.Popen(cmd, **popen_kwargs)

    deadline = time.monotonic() + wait_sec
    while time.monotonic() < deadline:
        if is_server_running(resolved_host, resolved_port, timeout=0.3):
            return resolved_host, resolved_port
        if proc.poll() is not None:
            raise RuntimeError(
                f"ternary_chart server exited immediately (code={proc.returncode})."
            )
        time.sleep(0.1)

    raise TimeoutError(
        f"ternary_chart server did not become ready at "
        f"http://{resolved_host}:{resolved_port} within {wait_sec}s."
    )


def stop_server(
    host: str | None = None,
    port: int | None = None,
    *,
    timeout: float = 2.0,
    config_path: str | Path | None = None,
) -> bool:
    """Stop the resident ternary_chart server via POST /shutdown."""
    resolved_host, resolved_port, _ = _resolve_endpoint(host, port, config_path)
    url = f"http://{resolved_host}:{resolved_port}/shutdown"
    req = urllib.request.Request(url, data=b"", method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status == 200
    except (urllib.error.URLError, TimeoutError, OSError):
        return False


def _serialize_svg_images(
    svg_images: list[dict[str, Any]] | None,
) -> list[dict[str, Any]] | None:
    if svg_images is None:
        return None
    serialized: list[dict[str, Any]] = []
    for item in svg_images:
        entry = dict(item)
        if isinstance(entry.get("svg"), Path):
            entry["svg"] = str(entry["svg"].resolve())
        if isinstance(entry.get("position"), tuple):
            entry["position"] = list(entry["position"])
        if isinstance(entry.get("anchor"), tuple):
            entry["anchor"] = list(entry["anchor"])
        serialized.append(entry)
    return serialized


def _post_render_payload(
    payload: dict[str, Any],
    *,
    output_path: str | Path | None,
    config_path: str | Path | None,
    host: str | None,
    port: int | None,
    auto_start: bool,
    timeout: float | None,
) -> Path | bytes:
    resolved_host, resolved_port, srv = _resolve_endpoint(host, port, config_path)
    if auto_start:
        ensure_server_running(
            resolved_host,
            resolved_port,
            config_path=config_path,
        )

    if output_path is not None:
        payload["output_path"] = str(Path(output_path).resolve())

    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(
        f"http://{resolved_host}:{resolved_port}/render",
        data=body,
        headers={"Content-Type": "application/json; charset=utf-8"},
        method="POST",
    )
    req_timeout = timeout if timeout is not None else float(srv["request_timeout"])

    try:
        with urllib.request.urlopen(req, timeout=req_timeout) as resp:
            resp_bytes = resp.read()
    except urllib.error.HTTPError as exc:
        err_detail = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(
            f"ternary_chart server returned HTTP {exc.code}: {err_detail}"
        ) from exc

    if output_path is not None:
        result = json.loads(resp_bytes.decode("utf-8"))
        return Path(result["output_path"])
    return resp_bytes


def render_via_server(
    serieses: dict[str, dict[str, list[float]]] | None = None,
    info: dict[str, str | float] | None = None,
    *,
    serieses_cda: dict[str, dict[str, list[float]]] | None = None,
    chart_type: Literal["auto", "single", "double"] = "auto",
    output_path: str | Path | None = None,
    fmt: Literal["png", "svg"] = "png",
    vertices: tuple[str, str, str] | tuple[str, str, str, str] | None = None,
    vertex_descriptions: dict[str, str] | tuple[str, ...] | None = None,
    legend_groups: list[list[str]] | dict[str, list[str]] | None = None,
    gap_pct: float | None = None,
    svg_images: list[dict[str, Any]] | None = None,
    dpi: int | None = None,
    pad_inches: float | None = None,
    transparent: bool = False,
    config_path: str | Path | None = None,
    config: dict[str, Any] | None = None,
    host: str | None = None,
    port: int | None = None,
    auto_start: bool = True,
    timeout: float | None = None,
) -> Path | bytes:
    """Render a single or double ternary chart through the resident server.

    Pass serieses_cda (or chart_type="double") to render a double ternary chart
    (CDA on the left, ABC on the right). When auto_start=True (default), starts
    the server in background and waits until it is ready if not running.

    Returns:
        Resolved Path when output_path is given, otherwise raw image bytes.
    """
    is_double = chart_type == "double" or (
        chart_type == "auto" and serieses_cda is not None
    )
    resolved_vertices = (
        list(vertices)
        if vertices is not None
        else (["A", "B", "C", "D"] if is_double else ["A", "B", "C"])
    )

    payload: dict[str, Any] = {
        "chart_type": "double" if is_double else "single",
        "info": info,
        "vertices": resolved_vertices,
        "vertex_descriptions": (
            list(vertex_descriptions)
            if isinstance(vertex_descriptions, tuple)
            else vertex_descriptions
        ),
        "legend_groups": legend_groups,
        "svg_images": _serialize_svg_images(svg_images),
        "dpi": dpi,
        "pad_inches": pad_inches,
        "transparent": transparent,
        "format": fmt,
        "config_path": (
            str(Path(config_path).resolve()) if config_path else None
        ),
        "config": config,
    }
    if is_double:
        payload["serieses_abc"] = serieses or {}
        payload["serieses_cda"] = serieses_cda
        payload["gap_pct"] = gap_pct
    else:
        payload["serieses"] = serieses or {}

    return _post_render_payload(
        payload,
        output_path=output_path,
        config_path=config_path,
        host=host,
        port=port,
        auto_start=auto_start,
        timeout=timeout,
    )

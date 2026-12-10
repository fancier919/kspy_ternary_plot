from __future__ import annotations

import argparse
import json
import threading
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import Any, Literal

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt  # noqa: E402

from .ternary_plot import (  # noqa: E402
    _deep_merge,
    _get_installed_fonts,
    create_double_ternary_chart,
    create_ternary_chart,
    load_config,
    save_ternary_chart,
    save_ternary_chart_bytes,
)


def _warmup(*, preload_qt: bool = True) -> None:
    """Preload fonts and optionally QtSvg so the first request is fast."""
    _get_installed_fonts()
    if preload_qt:
        try:
            from PySide6.QtGui import QGuiApplication

            if QGuiApplication.instance() is None:
                QGuiApplication([])
        except ImportError:
            pass


def _parse_vertices(raw: Any) -> tuple[str, str, str]:
    if not raw:
        return ("A", "B", "C")
    if isinstance(raw, list) and len(raw) == 3:
        return (str(raw[0]), str(raw[1]), str(raw[2]))
    raise ValueError("'vertices' must be a list of 3 strings.")


def _parse_double_vertices(raw: Any) -> tuple[str, str, str, str]:
    if not raw:
        return ("A", "B", "C", "D")
    if isinstance(raw, list) and len(raw) == 4:
        return (str(raw[0]), str(raw[1]), str(raw[2]), str(raw[3]))
    raise ValueError("'vertices' must be a list of 4 strings.")


def _parse_vertex_descriptions(
    raw: Any,
) -> dict[str, str] | tuple[str, str, str] | None:
    if not raw:
        return None
    if isinstance(raw, dict):
        return {str(k): str(v) for k, v in raw.items()}
    if isinstance(raw, list) and len(raw) == 3:
        return (str(raw[0]), str(raw[1]), str(raw[2]))
    raise ValueError("'vertex_descriptions' must be a dict or a list of 3 strings.")


def _parse_double_vertex_descriptions(
    raw: Any,
) -> dict[str, str] | tuple[str, str, str, str] | None:
    if not raw:
        return None
    if isinstance(raw, dict):
        return {str(k): str(v) for k, v in raw.items()}
    if isinstance(raw, list) and len(raw) == 4:
        return (str(raw[0]), str(raw[1]), str(raw[2]), str(raw[3]))
    raise ValueError("'vertex_descriptions' must be a dict or a list of 4 strings.")


def _parse_svg_images(raw: Any) -> list[dict[str, Any]] | None:
    if raw is None:
        return None
    if not isinstance(raw, list):
        raise TypeError("'svg_images' must be a list of objects.")
    parsed: list[dict[str, Any]] = []
    for item in raw:
        if not isinstance(item, dict):
            raise TypeError("Each entry in 'svg_images' must be an object.")
        entry = dict(item)
        if "position" in entry and isinstance(entry["position"], list):
            pos = entry["position"]
            if len(pos) != 2:
                raise ValueError("svg_images[].position must have 2 elements.")
            entry["position"] = (float(pos[0]), float(pos[1]))
        if "anchor" in entry and isinstance(entry["anchor"], list):
            anc = entry["anchor"]
            if len(anc) != 2:
                raise ValueError("svg_images[].anchor must have 2 elements.")
            entry["anchor"] = (float(anc[0]), float(anc[1]))
        parsed.append(entry)
    return parsed


def _render_from_payload(payload: dict[str, Any]) -> tuple[bytes, str]:
    """Render single or double ternary chart from JSON payload.

    Returns:
        Tuple of (response_body_bytes, content_type).
    """
    info = payload.get("info")
    if info is not None and not isinstance(info, dict):
        raise TypeError("'info' must be an object or null.")

    svg_images = _parse_svg_images(payload.get("svg_images"))
    legend_groups = payload.get("legend_groups")
    config_path = payload.get("config_path") or None
    config = payload.get("config") or None

    is_double = (
        payload.get("chart_type") == "double"
        or "serieses_abc" in payload
        or payload.get("serieses_cda") is not None
    )
    if is_double:
        serieses_abc = payload.get("serieses_abc", payload.get("serieses")) or {}
        if not isinstance(serieses_abc, dict):
            raise TypeError("'serieses' / 'serieses_abc' must be an object or null.")
        serieses_cda = payload.get("serieses_cda")
        if serieses_cda is not None and not isinstance(serieses_cda, dict):
            raise TypeError("'serieses_cda' must be an object or null.")
        vertices_4 = _parse_double_vertices(payload.get("vertices"))
        vdesc_4 = _parse_double_vertex_descriptions(
            payload.get("vertex_descriptions")
        )
        gap_raw = payload.get("gap_pct")
        gap_pct = float(gap_raw) if gap_raw is not None else None
        fig, _ax = create_double_ternary_chart(
            serieses_abc=serieses_abc,
            serieses_cda=serieses_cda,
            info=info,
            vertices=vertices_4,
            vertex_descriptions=vdesc_4,
            legend_groups=legend_groups,
            gap_pct=gap_pct,
            svg_images=svg_images,
            config_path=config_path,
            config=config,
        )
    else:
        serieses = payload.get("serieses") or {}
        if not isinstance(serieses, dict):
            raise TypeError("'serieses' must be an object or null.")
        vertices_3 = _parse_vertices(payload.get("vertices"))
        vdesc_3 = _parse_vertex_descriptions(payload.get("vertex_descriptions"))
        fig, _ax = create_ternary_chart(
            serieses=serieses,
            info=info,
            vertices=vertices_3,
            vertex_descriptions=vdesc_3,
            legend_groups=legend_groups,
            svg_images=svg_images,
            config_path=config_path,
            config=config,
        )

    dpi_raw = payload.get("dpi")
    dpi = int(dpi_raw) if dpi_raw is not None else None
    pad_raw = payload.get("pad_inches")
    if pad_raw is not None:
        pad_inches = float(pad_raw)
    else:
        base_cfg = load_config(config_path)
        effective_cfg = (
            _deep_merge(base_cfg, config) if isinstance(config, dict) else base_cfg
        )
        pad_inches = float(effective_cfg.get("figure", {}).get("pad_inches", 0.02))
    transparent = bool(payload.get("transparent", False))
    output_path = payload.get("output_path")

    if output_path:
        saved = save_ternary_chart(
            fig,
            output_path,
            dpi=dpi,
            pad_inches=pad_inches,
            transparent=transparent,
            close=True,
        )
        body = json.dumps(
            {"status": "ok", "output_path": str(saved)},
            ensure_ascii=False,
        ).encode("utf-8")
        return body, "application/json; charset=utf-8"

    fmt_raw = str(payload.get("format", "png")).lower()
    fmt: Literal["png", "svg"]
    if fmt_raw == "png":
        fmt = "png"
        content_type = "image/png"
    elif fmt_raw == "svg":
        fmt = "svg"
        content_type = "image/svg+xml"
    else:
        plt.close(fig)
        raise ValueError("'format' must be 'png' or 'svg'.")

    raw_bytes = save_ternary_chart_bytes(
        fig,
        fmt=fmt,
        dpi=dpi,
        pad_inches=pad_inches,
        transparent=transparent,
        close=True,
    )
    return raw_bytes, content_type


class TernaryRequestHandler(BaseHTTPRequestHandler):
    """Single-threaded HTTP handler for ternary chart rendering."""

    def _send_bytes(
        self,
        status: HTTPStatus,
        body: bytes,
        content_type: str,
    ) -> None:
        self.send_response(int(status))
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _send_json(self, status: HTTPStatus, data: dict[str, Any]) -> None:
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self._send_bytes(status, body, "application/json; charset=utf-8")

    def do_GET(self) -> None:
        if self.path == "/health":
            self._send_json(HTTPStatus.OK, {"status": "ok"})
            return
        self._send_json(HTTPStatus.NOT_FOUND, {"error": "Not found"})

    def do_POST(self) -> None:
        if self.path == "/shutdown":
            self._send_json(HTTPStatus.OK, {"status": "shutting_down"})
            threading.Thread(target=self.server.shutdown, daemon=True).start()
            return

        if self.path != "/render":
            self._send_json(HTTPStatus.NOT_FOUND, {"error": "Not found"})
            return

        try:
            length = int(self.headers.get("Content-Length", "0"))
            raw_body = self.rfile.read(length)
            payload = json.loads(raw_body.decode("utf-8"))
            if not isinstance(payload, dict):
                raise TypeError("JSON body must be an object.")
            body, content_type = _render_from_payload(payload)
            self._send_bytes(HTTPStatus.OK, body, content_type)
        except (
            ValueError,
            TypeError,
            KeyError,
            json.JSONDecodeError,
            FileNotFoundError,
        ) as exc:
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
        except Exception as exc:  # noqa: BLE001
            self._send_json(HTTPStatus.INTERNAL_SERVER_ERROR, {"error": str(exc)})


def run_server(
    host: str | None = None,
    port: int | None = None,
    *,
    preload_qt: bool | None = None,
    config_path: str | None = None,
) -> None:
    """Start the local resident HTTP server for ternary chart rendering."""
    srv_cfg = load_config(config_path).get("server", {})
    bind_host = host if host is not None else str(srv_cfg.get("host", "127.0.0.1"))
    bind_port = port if port is not None else int(srv_cfg.get("port", 8765))
    should_preload_qt = (
        preload_qt
        if preload_qt is not None
        else bool(srv_cfg.get("preload_qt", True))
    )

    _warmup(preload_qt=should_preload_qt)
    server = HTTPServer((bind_host, bind_port), TernaryRequestHandler)
    actual_port = server.server_port
    print(f"ternary_chart server listening on http://{bind_host}:{actual_port}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Run a local resident HTTP server for ternary_chart."
    )
    parser.add_argument(
        "--host",
        default=None,
        help="Bind host (defaults to config.json server.host)",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=None,
        help="Bind port (defaults to config.json server.port)",
    )
    parser.add_argument(
        "--config",
        default=None,
        help="Optional path to custom config.json",
    )
    parser.add_argument(
        "--no-preload-qt",
        action="store_true",
        help="Skip preloading PySide6 at startup.",
    )
    args = parser.parse_args()
    run_server(
        host=args.host,
        port=args.port,
        preload_qt=False if args.no_preload_qt else None,
        config_path=args.config,
    )


if __name__ == "__main__":
    main()

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from .client import (
    ensure_server_running,
    is_server_running,
    render_via_server,
    stop_server,
)

if TYPE_CHECKING:
    from .ternary_plot import (
        DEFAULT_CONFIG_PATH,
        TRIANGLE_HEIGHT,
        USER_CONFIG_PATH,
        add_svg_image,
        create_double_ternary_chart,
        create_ternary_chart,
        init_user_config,
        load_config,
        save_ternary_chart,
        save_ternary_chart_bytes,
    )

_LAZY_PLOT_EXPORTS = {
    "DEFAULT_CONFIG_PATH",
    "TRIANGLE_HEIGHT",
    "USER_CONFIG_PATH",
    "add_svg_image",
    "create_double_ternary_chart",
    "create_ternary_chart",
    "init_user_config",
    "load_config",
    "save_ternary_chart",
    "save_ternary_chart_bytes",
}

__all__ = [
    "DEFAULT_CONFIG_PATH",
    "TRIANGLE_HEIGHT",
    "USER_CONFIG_PATH",
    "add_svg_image",
    "create_double_ternary_chart",
    "create_ternary_chart",
    "ensure_server_running",
    "init_user_config",
    "is_server_running",
    "load_config",
    "render_via_server",
    "save_ternary_chart",
    "save_ternary_chart_bytes",
    "stop_server",
]


def __getattr__(name: str) -> Any:
    if name in _LAZY_PLOT_EXPORTS:
        from . import ternary_plot

        return getattr(ternary_plot, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")

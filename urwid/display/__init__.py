"""Package with Display implementations for urwid."""

from __future__ import annotations

import importlib.util
import sys
import typing

from . import raw
from ._ansi import attr_spec_to_sgr, canvas_to_ansi, markup_to_ansi
from .common import (
    BLACK,
    BROWN,
    DARK_BLUE,
    DARK_CYAN,
    DARK_GRAY,
    DARK_GREEN,
    DARK_MAGENTA,
    DARK_RED,
    DEFAULT,
    INHERIT,
    LIGHT_BLUE,
    LIGHT_CYAN,
    LIGHT_GRAY,
    LIGHT_GREEN,
    LIGHT_MAGENTA,
    LIGHT_RED,
    NO_HYPERLINK,
    UPDATE_PALETTE_ENTRY,
    WHITE,
    YELLOW,
    AttrSpec,
    AttrSpecError,
    BaseScreen,
    Hyperlink,
    InputClosedError,
    PaletteEntrySpecs,
    PixelMouseEvent,
    RealTerminal,
    ScreenError,
    TerminalProperties,
)

if typing.TYPE_CHECKING:
    import types

    # the modules bound lazily below and in __getattr__, so a type checker sees their contents
    from . import curses, html_fragment, lcd, multi, web, websocket
    from ._html import canvas_to_html
    from ._svg import canvas_to_svg

__all__: tuple[str, ...] = (
    "BLACK",
    "BROWN",
    "DARK_BLUE",
    "DARK_CYAN",
    "DARK_GRAY",
    "DARK_GREEN",
    "DARK_MAGENTA",
    "DARK_RED",
    "DEFAULT",
    "INHERIT",
    "LIGHT_BLUE",
    "LIGHT_CYAN",
    "LIGHT_GRAY",
    "LIGHT_GREEN",
    "LIGHT_MAGENTA",
    "LIGHT_RED",
    "NO_HYPERLINK",
    "UPDATE_PALETTE_ENTRY",
    "WHITE",
    "YELLOW",
    "AttrSpec",
    "AttrSpecError",
    "BaseScreen",
    "Hyperlink",
    "InputClosedError",
    "PaletteEntrySpecs",
    "PixelMouseEvent",
    "RealTerminal",
    "ScreenError",
    "TerminalProperties",
    "attr_spec_to_sgr",
    "canvas_to_ansi",
    "canvas_to_html",
    "canvas_to_svg",
    # Lazy imported
    "curses",
    "html_fragment",
    "lcd",
    "markup_to_ansi",
    "multi",
    "raw",
    "web",
    "websocket",
)


def lazy_import(name: str, package: str | None = None) -> types.ModuleType:
    """Lazy import implementation from Python documentation.

    Useful for cases where no warnings expected for moved modules.

    :raises ImportError: *name* does not resolve to a loadable module.
    """
    spec = importlib.util.find_spec(name, package)
    if not spec:
        raise ImportError(f"No module named {name!r}")
    if not spec.loader:
        raise ImportError(f"Module named {name!r} is invalid")

    loader = importlib.util.LazyLoader(spec.loader)
    spec.loader = loader
    module = importlib.util.module_from_spec(spec)
    if not package:
        sys.modules[name] = module
    else:
        sys.modules[f"{package.rstrip('.')}.{name.lstrip('.')}"] = module
    loader.exec_module(module)
    return module


if not typing.TYPE_CHECKING:
    html_fragment = lazy_import(".html_fragment", "urwid.display")
    lcd = lazy_import(".lcd", "urwid.display")
    multi = lazy_import(".multi", "urwid.display")
    web = lazy_import(".web", "urwid.display")
    websocket = lazy_import(".websocket", "urwid.display")


def __getattr__(name: str) -> typing.Any:
    """Lazily import `curses`, the optional stdlib-backed display submodule, and the canvas writers to HTML and SVG.

    "curses" module may be present without "_curses" private part, so lazy_import will pass and real usage fail.

    :raises AttributeError: *name* is not ``"curses"``, ``"canvas_to_html"`` or ``"canvas_to_svg"``,
        or the stdlib `curses` module is unavailable.
    """
    if name == "canvas_to_html":
        from ._html import canvas_to_html  # pylint: disable=import-outside-toplevel  # lazy

        globals()[name] = canvas_to_html
        return canvas_to_html
    if name == "canvas_to_svg":
        from ._svg import canvas_to_svg  # pylint: disable=import-outside-toplevel  # lazy

        globals()[name] = canvas_to_svg
        return canvas_to_svg
    if name != "curses":
        raise AttributeError(name)
    try:
        module = importlib.import_module(".curses", __name__)
    except ImportError as exc:
        raise AttributeError(name) from exc
    globals()["curses"] = module
    return module

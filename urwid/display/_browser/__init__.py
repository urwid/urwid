"""Rendering, page script and style sheet shared by the displays that draw into a browser page."""

from __future__ import annotations

from ._render import ASSET_DIR, MAX_COLS, MAX_ROWS, BrowserScreen, code_span, is_key_name

__all__ = ("ASSET_DIR", "MAX_COLS", "MAX_ROWS", "BrowserScreen", "code_span", "is_key_name")

from __future__ import annotations

import typing

from urwid.display import escape


def decode_by_key(
    codes: list[int],
    *,
    more_available: bool = False,
    keyboard_protocol: typing.Literal["kitty", "modify other keys"] | None = None,
) -> tuple[list[typing.Any], list[int]]:
    """Call ``process_keyqueue`` once per input event, on the codes it left, until they run out or are incomplete.

    :returns: the decoded input and the codes left undecoded.
    """
    decoded = []
    try:
        while codes:
            run, codes = escape.process_keyqueue(codes, more_available, keyboard_protocol=keyboard_protocol)
            decoded.extend(run)
    except escape.MoreInputRequired:
        pass
    return decoded, codes

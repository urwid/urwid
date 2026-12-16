"""Constants and enumerations for widget sizing, alignment, wrapping and validation."""

from __future__ import annotations

import dataclasses
import enum
import math
import typing

if typing.TYPE_CHECKING:
    from typing import Literal


# define some names for these constants to avoid misspellings in the source
# and to document the constant strings we are using


class Sizing(enum.StrEnum):
    """Widget sizing methods."""

    FLOW = "flow"
    BOX = "box"
    FIXED = "fixed"


class Align(enum.StrEnum):
    """Text alignment modes."""

    LEFT = "left"
    RIGHT = "right"
    CENTER = "center"


class VAlign(enum.StrEnum):
    """Filler alignment."""

    TOP = "top"
    MIDDLE = "middle"
    BOTTOM = "bottom"


class WrapMode(enum.StrEnum):
    """Text wrapping modes."""

    SPACE = "space"
    ANY = "any"
    CLIP = "clip"
    ELLIPSIS = "ellipsis"


class WHSettings(enum.StrEnum):
    """Width and Height settings."""

    PACK = "pack"
    GIVEN = "given"
    RELATIVE = "relative"
    WEIGHT = "weight"
    CLIP = "clip"  # Used as "given" for widgets with fixed width (with clipping part of it)
    FLOW = "flow"  # Used as pack for flow widgets


class Severity(enum.IntEnum):
    """How serious a :class:`ValidationMessage` or a message of :class:`Notifications` is.

    The members are ordered, so :func:`max` gives the worst of several.
    There is one member per default :mod:`logging` level.
    :attr:`DEBUG` is 0, so test a severity that may be absent with ``is None``, not by its truth value.

    >>> max(Severity.DEBUG, Severity.WARNING)
    <Severity.WARNING: 2>
    """

    DEBUG = 0
    INFO = 1
    WARNING = 2
    ERROR = 3
    CRITICAL = 4


class MouseButton(enum.IntEnum):
    """The *button* of a mouse event, as :meth:`Widget.mouse_event` receives it.

    The values are the numbers the screens pass as plain :class:`int`, and a member compares equal to them.
    A number above :attr:`FORWARD` has no name.
    ``MouseButton(n)`` returns a member named ``BUTTON_<n>`` for it instead of raising,
    since a terminal may report buttons urwid does not name.
    :ref:`mouse-input` lists which buttons each screen delivers and when a release does not name its button.

    >>> MouseButton.LEFT == 1
    True
    >>> MouseButton(10).name
    'BUTTON_10'
    """

    UNKNOWN = 0  # an X10 release, which does not say which button was released
    LEFT = 1
    MIDDLE = 2
    RIGHT = 3
    WHEEL_UP = 4
    WHEEL_DOWN = 5
    WHEEL_LEFT = 6
    WHEEL_RIGHT = 7
    BACK = 8  # the first side button
    FORWARD = 9  # the second side button

    @classmethod
    def _missing_(cls, value: object) -> MouseButton | None:
        """Return a pseudo-member named ``BUTTON_<n>`` for a number above the named buttons.

        It is built per call and not stored, so a stream of distinct numbers cannot grow the member map.
        """
        if isinstance(value, int) and value > max(cls):
            member = int.__new__(cls, value)
            member._name_ = f"BUTTON_{value}"
            # pyrefly: ignore[bad-assignment]  # a pseudo-member's value is none of the named ones
            member._value_ = value
            return member
        return None


# Mouse wheel buttons, vertical and horizontal: they send no release, so they never start or follow a drag.
_WHEEL_BUTTONS: typing.Final = frozenset(
    (
        MouseButton.WHEEL_UP,
        MouseButton.WHEEL_DOWN,
        MouseButton.WHEEL_LEFT,
        MouseButton.WHEEL_RIGHT,
    )
)


class ValidationMessage(typing.NamedTuple):
    """One finding of a validator about a whole value, such as the text of an :class:`Edit`."""

    severity: Severity
    message: str


RELATIVE_100: tuple[Literal[WHSettings.RELATIVE], int] = (WHSettings.RELATIVE, 100)


@typing.overload
def normalize_align(
    align: Literal["left", "center", "right"] | Align,
    err: type[BaseException],
) -> tuple[Align, None]: ...


@typing.overload
def normalize_align(
    align: tuple[Literal["relative", WHSettings.RELATIVE], int],
    err: type[BaseException],
) -> tuple[Literal[WHSettings.RELATIVE], int]: ...


def normalize_align(
    align: Literal["left", "center", "right"] | Align | tuple[Literal["relative", WHSettings.RELATIVE], int],
    err: type[BaseException],
) -> tuple[Align, None] | tuple[Literal[WHSettings.RELATIVE], int]:
    """Split align into (align_type, align_amount).

    Raise exception err if align doesn't match a valid alignment.

    :raises err: *align* is not a valid alignment; the class to raise is supplied by the caller.
    """
    if align in {Align.LEFT, Align.CENTER, Align.RIGHT}:
        return (Align(align), None)

    if isinstance(align, tuple) and len(align) == 2 and align[0] == WHSettings.RELATIVE:
        _align_type, align_amount = align
        return (WHSettings.RELATIVE, align_amount)

    raise err(
        f"align value {align!r} is not one of 'left', 'center', 'right', ('relative', percentage 0=left 100=right)"
    )


@typing.overload
def simplify_align(
    align_type: Literal["relative", WHSettings.RELATIVE],
    align_amount: int,
) -> tuple[Literal[WHSettings.RELATIVE], int]: ...


@typing.overload
def simplify_align(
    align_type: Literal["relative", WHSettings.RELATIVE],
    align_amount: None,
) -> typing.NoReturn: ...


@typing.overload
def simplify_align(
    align_type: Literal["left", "center", "right"] | Align,
    align_amount: int | None,
) -> Align: ...


def simplify_align(
    align_type: Literal["left", "center", "right", "relative", WHSettings.RELATIVE] | Align,
    align_amount: int | None,
) -> Align | tuple[Literal[WHSettings.RELATIVE], int]:
    """Recombine (align_type, align_amount) into an align value.

    Inverse of normalize_align.

    :raises TypeError: *align_amount* is not an integer.
    """
    if align_type == WHSettings.RELATIVE:
        if not isinstance(align_amount, int):
            raise TypeError(align_amount)

        return (WHSettings.RELATIVE, align_amount)
    return Align(align_type)


@typing.overload
def normalize_valign(
    valign: Literal["top", "middle", "bottom"] | VAlign,
    err: type[BaseException],
) -> tuple[VAlign, None]: ...


@typing.overload
def normalize_valign(
    valign: tuple[Literal["relative", WHSettings.RELATIVE], int],
    err: type[BaseException],
) -> tuple[Literal[WHSettings.RELATIVE], int]: ...


def normalize_valign(
    valign: Literal["top", "middle", "bottom"] | VAlign | tuple[Literal["relative", WHSettings.RELATIVE], int],
    err: type[BaseException],
) -> tuple[VAlign, None] | tuple[Literal[WHSettings.RELATIVE], int]:
    """Split align into (valign_type, valign_amount).

    Raise exception err if align doesn't match a valid alignment.

    :raises err: *valign* is not a valid vertical alignment; the class to raise is supplied by the caller.
    """
    if valign in {VAlign.TOP, VAlign.MIDDLE, VAlign.BOTTOM}:
        return (VAlign(valign), None)

    if isinstance(valign, tuple) and len(valign) == 2 and valign[0] == WHSettings.RELATIVE:
        _valign_type, valign_amount = valign
        return (WHSettings.RELATIVE, valign_amount)

    raise err(
        f"valign value {valign!r} is not one of 'top', 'middle', 'bottom', ('relative', percentage 0=left 100=right)"
    )


@typing.overload
def simplify_valign(
    valign_type: Literal["top", "middle", "bottom"] | VAlign,
    valign_amount: int | None,
) -> VAlign: ...


@typing.overload
def simplify_valign(
    valign_type: Literal["relative", WHSettings.RELATIVE],
    valign_amount: int,
) -> tuple[Literal[WHSettings.RELATIVE], int]: ...


@typing.overload
def simplify_valign(
    valign_type: Literal["relative", WHSettings.RELATIVE],
    valign_amount: None,
) -> typing.NoReturn: ...


def simplify_valign(
    valign_type: Literal["top", "middle", "bottom", "relative", WHSettings.RELATIVE] | VAlign,
    valign_amount: int | None,
) -> VAlign | tuple[Literal[WHSettings.RELATIVE], int]:
    """Recombine (valign_type, valign_amount) into an valign value.

    Inverse of normalize_valign.

    :raises TypeError: *valign_amount* is not an integer.
    """
    if valign_type == WHSettings.RELATIVE:
        if not isinstance(valign_amount, int):
            raise TypeError(valign_amount)
        return (WHSettings.RELATIVE, valign_amount)
    return VAlign(valign_type)


def _is_valid_amount(amount: object) -> typing.TypeGuard[int | float]:
    """Return whether *amount* is a finite number of at least 0.

    That is a valid ``'weight'`` amount of a container option; a ``'given'`` amount must also be an int.
    """
    try:
        return isinstance(amount, (int, float)) and amount >= 0 and math.isfinite(amount)
    except OverflowError:  # math.isfinite() of an int too large for a float
        return False


@typing.overload
def normalize_width(
    width: Literal["clip", "pack", WHSettings.CLIP, WHSettings.PACK],
    err: type[BaseException],
) -> tuple[Literal[WHSettings.CLIP, WHSettings.PACK], None]: ...


@typing.overload
def normalize_width(
    width: int,
    err: type[BaseException],
) -> tuple[Literal[WHSettings.GIVEN], int]: ...


@typing.overload
def normalize_width(
    width: tuple[Literal["relative", WHSettings.RELATIVE], int],
    err: type[BaseException],
) -> tuple[Literal[WHSettings.RELATIVE], int]: ...


@typing.overload
def normalize_width(
    width: tuple[Literal["weight", WHSettings.WEIGHT], int | float],
    err: type[BaseException],
) -> tuple[Literal[WHSettings.WEIGHT], int | float]: ...


def normalize_width(
    width: (
        Literal["clip", "pack", WHSettings.CLIP, WHSettings.PACK]
        | int
        | tuple[Literal["relative", WHSettings.RELATIVE], int]
        | tuple[Literal["weight", WHSettings.WEIGHT], int | float]
    ),
    err: type[BaseException],
) -> (
    tuple[Literal[WHSettings.CLIP, WHSettings.PACK], None]
    | tuple[Literal[WHSettings.GIVEN, WHSettings.RELATIVE], int]
    | tuple[Literal[WHSettings.WEIGHT], int | float]
):
    """Split width into (width_type, width_amount).

    Raise exception err if width doesn't match a valid alignment.

    :raises err: *width* is not a valid width; the class to raise is supplied by the caller.
    """
    if width in {WHSettings.CLIP, WHSettings.PACK}:
        return (typing.cast("Literal[WHSettings.CLIP, WHSettings.PACK]", WHSettings(width)), None)

    if isinstance(width, int):
        return (WHSettings.GIVEN, width)

    if isinstance(width, tuple) and len(width) == 2 and width[0] in {WHSettings.RELATIVE, WHSettings.WEIGHT}:
        width_type, width_amount = width
        return typing.cast(
            "tuple[Literal[WHSettings.RELATIVE], int] | tuple[Literal[WHSettings.WEIGHT], int | float]",
            (WHSettings(width_type), width_amount),
        )

    raise err(
        f"width value {width!r} is not one of"
        f"fixed number of columns, 'pack', ('relative', percentage of total width), 'clip'"
    )


@typing.overload
def simplify_width(
    width_type: Literal["clip", "pack", WHSettings.CLIP, WHSettings.PACK],
    width_amount: int | None,
) -> Literal[WHSettings.CLIP, WHSettings.PACK]: ...


@typing.overload
def simplify_width(
    width_type: Literal["given", WHSettings.GIVEN],
    width_amount: int,
) -> int: ...


@typing.overload
def simplify_width(
    width_type: Literal["relative", WHSettings.RELATIVE],
    width_amount: int,
) -> tuple[Literal[WHSettings.RELATIVE], int]: ...


@typing.overload
def simplify_width(
    width_type: Literal["weight", WHSettings.WEIGHT],
    width_amount: int | float,  # noqa: PYI041  # provide explicit for IDEs
) -> tuple[Literal[WHSettings.WEIGHT], int | float]: ...


@typing.overload
def simplify_width(
    width_type: Literal["given", "relative", "weight", WHSettings.GIVEN, WHSettings.RELATIVE, WHSettings.WEIGHT],
    width_amount: None,
) -> typing.NoReturn: ...


def simplify_width(
    width_type: Literal["clip", "pack", "given", "relative", "weight"] | WHSettings,
    width_amount: int | float | None,  # noqa: PYI041  # provide explicit for IDEs
) -> (
    Literal[WHSettings.CLIP, WHSettings.PACK]
    | int
    | tuple[Literal[WHSettings.RELATIVE], int]
    | tuple[Literal[WHSettings.WEIGHT], int | float]
):
    """Recombine (width_type, width_amount) into an width value.

    Inverse of normalize_width.

    :raises TypeError: *width_amount* is not an integer.
    """
    if width_type in {WHSettings.CLIP, WHSettings.PACK}:
        return typing.cast("Literal[WHSettings.CLIP, WHSettings.PACK]", WHSettings(width_type))

    if not isinstance(width_amount, int):
        raise TypeError(width_amount)

    if width_type == WHSettings.GIVEN:
        return width_amount

    return typing.cast(
        "tuple[Literal[WHSettings.RELATIVE], int] | tuple[Literal[WHSettings.WEIGHT], int | float]",
        (WHSettings(width_type), width_amount),
    )


@typing.overload
def normalize_height(
    height: int,
    err: type[BaseException],
) -> tuple[Literal[WHSettings.GIVEN], int]: ...


@typing.overload
def normalize_height(
    height: Literal["flow", WHSettings.FLOW],
    err: type[BaseException],
) -> tuple[Literal[WHSettings.FLOW], None]: ...


@typing.overload
def normalize_height(
    height: Literal["pack", WHSettings.PACK],
    err: type[BaseException],
) -> tuple[Literal[WHSettings.PACK], None]: ...


@typing.overload
def normalize_height(
    height: tuple[Literal["relative", WHSettings.RELATIVE], int],
    err: type[BaseException],
) -> tuple[Literal[WHSettings.RELATIVE], int]: ...


@typing.overload
def normalize_height(
    height: tuple[Literal["weight", WHSettings.WEIGHT], int | float],
    err: type[BaseException],
) -> tuple[Literal[WHSettings.WEIGHT], int | float]: ...


def normalize_height(
    height: (
        int
        | Literal["flow", "pack", WHSettings.FLOW, WHSettings.PACK]
        | tuple[Literal["relative", WHSettings.RELATIVE], int]
        | tuple[Literal["weight", WHSettings.WEIGHT], int | float]
    ),
    err: type[BaseException],
) -> (
    tuple[Literal[WHSettings.FLOW, WHSettings.PACK], None]
    | tuple[Literal[WHSettings.RELATIVE, WHSettings.GIVEN], int]
    | tuple[Literal[WHSettings.WEIGHT], int | float]
):
    """Split height into (height_type, height_amount).

    Raise exception err if height isn't valid.

    :raises err: *height* is not a valid height; the class to raise is supplied by the caller.
    """
    if height == WHSettings.FLOW:
        return (WHSettings.FLOW, None)

    if height == WHSettings.PACK:
        return (WHSettings.PACK, None)

    if isinstance(height, tuple) and len(height) == 2 and height[0] in {WHSettings.RELATIVE, WHSettings.WEIGHT}:
        return typing.cast(
            "tuple[Literal[WHSettings.RELATIVE], int] | tuple[Literal[WHSettings.WEIGHT], int | float]",
            (WHSettings(height[0]), height[1]),
        )

    if isinstance(height, int):
        return (WHSettings.GIVEN, height)

    raise err(
        f"height value {height!r} is not one of "
        f"fixed number of columns, 'pack', ('relative', percentage of total height)"
    )


@typing.overload
def simplify_height(
    height_type: Literal["flow", "pack", WHSettings.FLOW, WHSettings.PACK],
    height_amount: int | None,
) -> Literal[WHSettings.FLOW, WHSettings.PACK]: ...


@typing.overload
def simplify_height(
    height_type: Literal["given", WHSettings.GIVEN],
    height_amount: int,
) -> int: ...


@typing.overload
def simplify_height(
    height_type: Literal["relative", WHSettings.RELATIVE],
    height_amount: int | None,
) -> tuple[Literal[WHSettings.RELATIVE], int]: ...


@typing.overload
def simplify_height(
    height_type: Literal["weight", WHSettings.WEIGHT],
    height_amount: int | float | None,  # noqa: PYI041  # provide explicit for IDEs
) -> tuple[Literal[WHSettings.WEIGHT], int | float]: ...


@typing.overload
def simplify_height(
    height_type: Literal["relative", "given", "weight", WHSettings.RELATIVE, WHSettings.GIVEN, WHSettings.WEIGHT],
    height_amount: None,
) -> typing.NoReturn: ...


def simplify_height(
    height_type: Literal[
        "flow",
        "pack",
        "relative",
        "given",
        "weight",
        WHSettings.FLOW,
        WHSettings.PACK,
        WHSettings.RELATIVE,
        WHSettings.GIVEN,
        WHSettings.WEIGHT,
    ],
    height_amount: int | float | None,  # noqa: PYI041  # provide explicit for IDEs
) -> (
    int
    | Literal[WHSettings.FLOW, WHSettings.PACK]
    | tuple[Literal[WHSettings.RELATIVE], int]
    | tuple[Literal[WHSettings.WEIGHT], int | float]
):
    """Recombine (height_type, height_amount) into a height value.

    Inverse of normalize_height.

    :raises TypeError: *height_amount* is not an integer.
    """
    if height_type in {WHSettings.FLOW, WHSettings.PACK}:
        return typing.cast("Literal[WHSettings.FLOW, WHSettings.PACK]", WHSettings(height_type))

    if not isinstance(height_amount, int):
        raise TypeError(height_amount)

    if height_type == WHSettings.GIVEN:
        return height_amount

    return typing.cast(
        "tuple[Literal[WHSettings.RELATIVE], int] | tuple[Literal[WHSettings.WEIGHT], int | float]",
        (WHSettings(height_type), height_amount),
    )


@dataclasses.dataclass(frozen=True, slots=True, weakref_slot=True)
class _BoxSymbols:
    """Box symbols for drawing."""

    HORIZONTAL: str
    VERTICAL: str
    TOP_LEFT: str
    TOP_RIGHT: str
    BOTTOM_LEFT: str
    BOTTOM_RIGHT: str
    # Joints for tables making
    LEFT_T: str
    RIGHT_T: str
    TOP_T: str
    BOTTOM_T: str
    CROSS: str


@dataclasses.dataclass(frozen=True, slots=True, weakref_slot=True)
class _BoxSymbolsWithDashes(_BoxSymbols):
    """Box symbols for drawing.

    Extra dashes symbols.
    """

    HORIZONTAL_4_DASHES: str
    HORIZONTAL_3_DASHES: str
    HORIZONTAL_2_DASHES: str
    VERTICAL_2_DASH: str
    VERTICAL_3_DASH: str
    VERTICAL_4_DASH: str


@dataclasses.dataclass(frozen=True, slots=True, weakref_slot=True)
class _LightBoxSymbols(_BoxSymbolsWithDashes):
    """Box symbols for drawing.

    The Thin version includes extra symbols.
    Symbols are ordered as in Unicode except dashes.
    """

    TOP_LEFT_ROUNDED: str
    TOP_RIGHT_ROUNDED: str
    BOTTOM_LEFT_ROUNDED: str
    BOTTOM_RIGHT_ROUNDED: str


class _BoxSymbolsCollection(typing.NamedTuple):
    """Standard Unicode box symbols for basic tables drawing.

    .. note::
        Transitions are not included: depends on line types, different kinds of transitions are available.
        Please check Unicode table for transitions symbols if required.

    .. note::
        The default terminal fonts of GNOME, KDE Plasma and Xfce on Ubuntu, Fedora and Arch,
        and of Windows Terminal, show every symbol.
        The default fonts of the Linux virtual console are:

        - Ubuntu: Fixed 8x16.
        - Fedora and openSUSE: eurlatgr.
        - Arch: the built-in 8x16 font of the kernel.

        The default fonts of the Linux virtual console and of the classic Windows console show these:

        ===================================  ======  ======  ======  ====  =======
        Symbols                              Sample  Ubuntu  Fedora  Arch  Windows
        ===================================  ======  ======  ======  ====  =======
        :attr:`LIGHT` lines and joints       ─│┌┼    yes     yes     yes   yes
        :attr:`LIGHT` dashes                 ┈╎      yes     no      no    no
        :attr:`LIGHT` rounded corners        ╭╯      yes     no      no    no
        :attr:`HEAVY` lines and joints       ━┃┏╋    yes     yes     no    no
        :attr:`HEAVY` dashes                 ┉╏      yes     no      no    no
        :attr:`DOUBLE`                       ═║╔╬    yes     yes     yes   yes
        ===================================  ======  ======  ======  ====  =======

        A symbol marked ``no`` needs a console font with wider coverage.
    """

    # fmt: off

    LIGHT: _LightBoxSymbols = _LightBoxSymbols(
        "─", "│", "┌", "┐", "└", "┘", "├", "┤", "┬", "┴", "┼", "┈", "┄", "╌", "╎", "┆", "┊", "╭", "╮", "╰", "╯"
    )
    HEAVY: _BoxSymbolsWithDashes = _BoxSymbolsWithDashes(
        "━", "┃", "┏", "┓", "┗", "┛", "┣", "┫", "┳", "┻", "╋", "┉", "┅", "╍", "╏", "┇", "┋"
    )
    DOUBLE: _BoxSymbols = _BoxSymbols(
        "═", "║", "╔", "╗", "╚", "╝", "╠", "╣", "╦", "╩", "╬"
    )


BOX_SYMBOLS = _BoxSymbolsCollection()


class BAR_SYMBOLS(enum.StrEnum):
    """Standard Unicode bar symbols excluding empty space.

    Start from space (0), then 1/8 till full block (1/1).
    Typically used only 8 from this symbol collection depends on use-case:
    * empty - 7/8 and styles for BG different on both sides (like standard `ProgressBar` and `BarGraph`)
    * 1/8 - full block and single style for BG on the right side

    .. note::
        The default terminal fonts of GNOME, KDE Plasma and Xfce on Ubuntu, Fedora and Arch,
        and of Windows Terminal, show every symbol.
        The default fonts of the Linux virtual console are:

        - Ubuntu: Fixed 8x16.
        - Fedora and openSUSE: eurlatgr.
        - Arch: the built-in 8x16 font of the kernel.

        The default fonts of the Linux virtual console and of the classic Windows console show only the full block,
        so the partial blocks need a console font with wider coverage there.
    """

    # fmt: off

    HORISONTAL = " ▏▎▍▌▋▊▉█"
    VERTICAL =   " ▁▂▃▄▅▆▇█"


class OverflowSymbols(enum.StrEnum):
    """Common symbols for :class:`Tabs` and :class:`Table`.

    The overflow markers come in left and right pairs.
    The ``ARROW_`` and ``GUILLEMET_`` members are overflow markers, the ``LINE_`` members the underline glyphs of
    :class:`Tabs`.
    Only the ``ASCII`` members are also drawn on terminals without UTF-8, where the others are drawn as ``?``.

    .. note::
        The default terminal fonts of GNOME, KDE Plasma and Xfce on Ubuntu, Fedora and Arch,
        and of Windows Terminal, show every member.
        The default fonts of the Linux virtual console are:

        - Ubuntu: Fixed 8x16.
        - Fedora and openSUSE: eurlatgr.
        - Arch: the built-in 8x16 font of the kernel.

        The default fonts of the Linux virtual console and of the classic Windows console
        show these non-ASCII members:

        ==============================  ======  ======  ======  ====  =======
        Member                          Symbol  Ubuntu  Fedora  Arch  Windows
        ==============================  ======  ======  ======  ====  =======
        ``ARROW_TRIANGLE_LEFT``         ◀       yes     no      yes   no
        ``ARROW_TRIANGLE_RIGHT``        ▶       yes     no      yes   no
        ``ARROW_SMALL_TRIANGLE_LEFT``   ◂       yes     no      no    no
        ``ARROW_SMALL_TRIANGLE_RIGHT``  ▸       yes     no      no    no
        ``ARROW_WHITE_TRIANGLE_LEFT``   ◁       no      no      no    no
        ``ARROW_WHITE_TRIANGLE_RIGHT``  ▷       no      no      no    no
        ``ARROW_LEFT``                  ←       yes     yes     yes   yes
        ``ARROW_RIGHT``                 →       yes     yes     yes   yes
        ``GUILLEMET_LEFT``              «       yes     yes     yes   yes
        ``GUILLEMET_RIGHT``             »       yes     yes     yes   yes
        ``LINE_LIGHT``                  ─       yes     yes     yes   yes
        ``LINE_HEAVY``                  ━       yes     yes     no    no
        ``LINE_DOUBLE``                 ═       yes     yes     yes   yes
        ==============================  ======  ======  ======  ====  =======

        A member marked ``no`` needs a console font with wider coverage.
    """

    ARROW_ASCII_LEFT = "<"
    ARROW_ASCII_RIGHT = ">"
    ARROW_TRIANGLE_LEFT = "◀"
    ARROW_TRIANGLE_RIGHT = "▶"
    ARROW_SMALL_TRIANGLE_LEFT = "◂"
    ARROW_SMALL_TRIANGLE_RIGHT = "▸"
    ARROW_WHITE_TRIANGLE_LEFT = "◁"
    ARROW_WHITE_TRIANGLE_RIGHT = "▷"
    ARROW_LEFT = "←"
    ARROW_RIGHT = "→"
    GUILLEMET_LEFT = "«"
    GUILLEMET_RIGHT = "»"
    LINE_ASCII = "-"
    LINE_ASCII_DOUBLE = "="
    LINE_LIGHT = "─"
    LINE_HEAVY = "━"
    LINE_DOUBLE = "═"


class _SHADE_SYMBOLS(typing.NamedTuple):
    """Standard shade symbols excluding empty space.

    .. note::
        The default terminal fonts of GNOME, KDE Plasma and Xfce on Ubuntu, Fedora and Arch,
        and of Windows Terminal, show every symbol.
        The default fonts of the Linux virtual console are:

        - Ubuntu: Fixed 8x16.
        - Fedora and openSUSE: eurlatgr.
        - Arch: the built-in 8x16 font of the kernel.

        The default fonts of the Linux virtual console and of the classic Windows console show these:

        ================  ======  ======  ======  ====  =======
        Member            Symbol  Ubuntu  Fedora  Arch  Windows
        ================  ======  ======  ======  ====  =======
        ``FULL_BLOCK``    █       yes     yes     yes   yes
        ``DARK_SHADE``    ▓       no      yes     yes   yes
        ``MEDIUM_SHADE``  ▒       yes     yes     yes   yes
        ``LITE_SHADE``    ░       yes     yes     yes   yes
        ================  ======  ======  ======  ====  =======

        A symbol marked ``no`` needs a console font with wider coverage.
    """

    # fmt: off

    FULL_BLOCK: str =   "█"
    DARK_SHADE: str =   "▓"
    MEDIUM_SHADE: str = "▒"
    LITE_SHADE: str =   "░"


SHADE_SYMBOLS = _SHADE_SYMBOLS()

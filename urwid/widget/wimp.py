# Urwid Window-Icon-Menu-Pointer-style widget classes
#    Copyright (C) 2004-2011  Ian Ward
#
#    This library is free software; you can redistribute it and/or
#    modify it under the terms of the GNU Lesser General Public
#    License as published by the Free Software Foundation; either
#    version 2.1 of the License, or (at your option) any later version.
#
#    This library is distributed in the hope that it will be useful,
#    but WITHOUT ANY WARRANTY; without even the implied warranty of
#    MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the GNU
#    Lesser General Public License for more details.
#
#    You should have received a copy of the GNU Lesser General Public
#    License along with this library; if not, write to the Free Software
#    Foundation, Inc., 59 Temple Place, Suite 330, Boston, MA  02111-1307  USA
#
# Urwid web site: https://urwid.org/


"""Simple interactive widgets: selectable icons, check boxes, radio buttons and buttons."""

from __future__ import annotations

import enum
import typing

from urwid.canvas import CompositeCanvas
from urwid.command_map import Command
from urwid.signals import connect_signal
from urwid.text_layout import calc_coords
from urwid.util import is_mouse_press

from .columns import Columns
from .constants import Align, MouseButton, WrapMode
from .text import Text
from .widget import WidgetError, WidgetWrap

if typing.TYPE_CHECKING:
    from collections.abc import Callable, MutableSequence
    from typing import Literal, Self

    from urwid.canvas import TextCanvas
    from urwid.text_layout import TextLayout
    from urwid.util import _TagMarkup

    _T = typing.TypeVar("_T")


class SelectableIcon(Text):
    """Selectable text widget that shows a fixed-position cursor when focused."""

    ignore_focus = False
    _selectable = True

    def __init__(
        self,
        text: _TagMarkup,
        cursor_position: int | None = 0,
        align: Literal["left", "center", "right"] | Align = Align.LEFT,
        wrap: Literal["space", "any", "clip", "ellipsis"] | WrapMode = WrapMode.SPACE,
        layout: TextLayout | None = None,
    ) -> None:
        """Create a text widget that is selectable.

        A cursor is displayed at a fixed location in the text when in focus, unless *cursor_position* is ``None``.
        This widget has no special handling of keyboard or mouse input.

        :param text: markup for this widget; see :class:`Text` for
                     description of text markup
        :param cursor_position: position the cursor will appear in the
                                text when this widget is in focus;
                                ``None`` shows no cursor
        :param align: typically ``'left'``, ``'center'`` or ``'right'``
        :param wrap: typically ``'space'``, ``'any'``, ``'clip'`` or ``'ellipsis'``
        :param layout: defaults to a shared :class:`StandardTextLayout` instance
        """
        super().__init__(text, align=align, wrap=wrap, layout=layout)
        self._cursor_position = cursor_position

    def render(  # type: ignore[override]
        self,
        size: tuple[int] | tuple[()],  # type: ignore[override]
        focus: bool = False,
    ) -> TextCanvas | CompositeCanvas:
        """Render the text content of this widget with a cursor when in focus.

        >>> si = SelectableIcon("[!]")
        >>> si
        <SelectableIcon selectable fixed/flow widget '[!]'>
        >>> si.render((4,), focus=True).cursor
        (0, 0)
        >>> si = SelectableIcon("((*))", 2)
        >>> si.render((8,), focus=True).cursor
        (2, 0)
        >>> si.render((2,), focus=True).cursor
        (0, 1)
        >>> si.render(()).cursor
        >>> si.render(()).text
        [b'((*))']
        >>> si.render((), focus=True).cursor
        (2, 0)
        >>> SelectableIcon("item", None).render((8,), focus=True).cursor
        """
        c: TextCanvas | CompositeCanvas = super().render(size, focus)
        if focus:
            # create a new canvas so we can add a cursor
            c = CompositeCanvas(c)
            c.cursor = self.get_cursor_coords(size)
        return c

    def get_cursor_coords(self, size: tuple[int] | tuple[()]) -> tuple[int, int] | None:
        """Return the position of the cursor if visible.

        This method is required for widgets that display a cursor.
        """
        if self._cursor_position is None or self._cursor_position > len(self.text):
            return None
        # find out where the cursor will be displayed based on
        # the text layout
        if size:
            (maxcol,) = size
        else:
            maxcol, _ = self.pack()
        trans = self.get_line_translation(maxcol)
        x, y = calc_coords(self.text, trans, self._cursor_position)
        if maxcol <= x:
            return None
        return x, y

    def keypress(
        self,
        size: tuple[int] | tuple[()],  # type: ignore[override]
        key: str,
    ) -> str:
        """No keys are handled by this widget.

        This method is required for selectable widgets.
        """
        return key


class CheckBoxError(WidgetError):
    """Error raised for invalid :class:`CheckBox` usage."""


class CheckBox(WidgetWrap[Columns]):
    """Selectable widget that toggles between checked, unchecked, and mixed states."""

    states: typing.ClassVar[dict[bool | Literal["mixed"], SelectableIcon]] = {
        True: SelectableIcon("[X]", 1),
        False: SelectableIcon("[ ]", 1),
        "mixed": SelectableIcon("[#]", 1),
    }
    reserve_columns = 4

    class Symbols(enum.StrEnum):
        """Common symbols suitable for the state marks of :class:`CheckBox` and :class:`RadioButton`.

        Only the ASCII members are drawn on terminals without UTF-8.

        .. note::
            The default terminal fonts of GNOME, KDE Plasma and Xfce on Ubuntu, Fedora and Arch,
            and of Windows Terminal, show every member.
            The default fonts of the Linux virtual console are:

            - Ubuntu: Fixed 8x16.
            - Fedora and openSUSE: eurlatgr.
            - Arch: the built-in 8x16 font of the kernel.

            The default fonts of the Linux virtual console and of the classic Windows console
            show these non-ASCII members:

            ======================  ======  ======  ======  ====  =======
            Member                  Symbol  Ubuntu  Fedora  Arch  Windows
            ======================  ======  ======  ======  ====  =======
            ``CHECK_MARK``          ✓       no      yes     no    no
            ``BALLOT_X``            ✗       yes     yes     no    no
            ``BULLET``              •       yes     yes     yes   yes
            ``MIDDLE_DOT``          ·       yes     yes     yes   yes
            ``BLACK_CIRCLE``        ●       yes     yes     no    yes
            ``WHITE_CIRCLE``        ○       no      no      yes   yes
            ``FISHEYE``             ◉       no      no      no    no
            ``CIRCLED_SLASH``       ⊘       yes     no      no    no
            ``FULL_BLOCK``          █       yes     yes     yes   yes
            ``MEDIUM_SHADE``        ▒       yes     yes     yes   yes
            ``MINUS_SIGN``          U+2212  yes     yes     no    yes
            ``EN_DASH``             U+2013  yes     yes     no    yes
            ``LIGHT_SHADE``         ░       yes     yes     yes   yes
            ``HALF_CIRCLE``         ◐       no      no      no    no
            ``BLACK_SQUARE``        ■       yes     yes     yes   yes
            ``WHITE_SQUARE``        □       no      no      no    yes
            ``BLACK_SQUARE_SMALL``  ▪       no      no      no    yes
            ======================  ======  ======  ======  ====  =======

            A member marked ``no`` needs a console font with wider coverage.
        """

        X = "X"
        ASTERISK = "*"
        HASH = "#"
        PLUS = "+"
        MINUS = "-"
        SPACE = " "
        CHECK_MARK = "✓"
        BALLOT_X = "✗"
        BULLET = "•"
        MIDDLE_DOT = "·"
        BLACK_CIRCLE = "●"
        WHITE_CIRCLE = "○"
        FISHEYE = "◉"
        CIRCLED_SLASH = "⊘"
        FULL_BLOCK = "█"
        MEDIUM_SHADE = "▒"
        # Marks that pair with the checked/unchecked ones above for the "mixed" state
        MINUS_SIGN = "−"  # noqa: RUF001
        EN_DASH = "–"  # noqa: RUF001
        LIGHT_SHADE = "░"
        HALF_CIRCLE = "◐"
        BLACK_SQUARE = "■"
        WHITE_SQUARE = "□"
        BLACK_SQUARE_SMALL = "▪"

    # allow users of this class to listen for change events
    # sent when the state of this widget is modified
    # (this variable is picked up by the MetaSignals metaclass)
    signals: typing.ClassVar[list[str]] = ["change", "postchange"]

    @typing.overload
    def __init__(
        self,
        label: _TagMarkup,
        state: bool = False,
        has_mixed: typing.Literal[False] = False,
        on_state_change: Callable[[Self, bool, _T], typing.Any] | None = None,
        user_data: _T = ...,
        *,
        checked_symbol: str | None = ...,
        unchecked_symbol: str | None = ...,
        mixed_symbol: str | None = ...,
    ) -> None: ...

    @typing.overload
    def __init__(
        self,
        label: _TagMarkup,
        state: typing.Literal["mixed"] | bool = False,
        has_mixed: typing.Literal[True] = True,
        on_state_change: Callable[[Self, bool | typing.Literal["mixed"], _T], typing.Any] | None = None,
        user_data: _T = ...,
        *,
        checked_symbol: str | None = ...,
        unchecked_symbol: str | None = ...,
        mixed_symbol: str | None = ...,
    ) -> None: ...

    @typing.overload
    def __init__(
        self,
        label: _TagMarkup,
        state: bool = False,
        has_mixed: typing.Literal[False] = False,
        on_state_change: Callable[[Self, bool], typing.Any] | None = None,
        user_data: None = None,
        *,
        checked_symbol: str | None = ...,
        unchecked_symbol: str | None = ...,
        mixed_symbol: str | None = ...,
    ) -> None: ...

    @typing.overload
    def __init__(
        self,
        label: _TagMarkup,
        state: typing.Literal["mixed"] | bool = False,
        has_mixed: typing.Literal[True] = True,
        on_state_change: Callable[[Self, bool | typing.Literal["mixed"]], typing.Any] | None = None,
        user_data: None = None,
        *,
        checked_symbol: str | None = ...,
        unchecked_symbol: str | None = ...,
        mixed_symbol: str | None = ...,
    ) -> None: ...

    def __init__(
        self,
        label: _TagMarkup,
        state: bool | Literal["mixed"] = False,
        has_mixed: typing.Literal[False, True] = False,  # MyPy issue: Literal[True, False] is not equal `bool`
        on_state_change: (
            Callable[[Self, bool, _T], typing.Any]
            | Callable[[Self, bool | typing.Literal["mixed"], _T], typing.Any]
            | Callable[[Self, bool], typing.Any]
            | Callable[[Self, bool | typing.Literal["mixed"]], typing.Any]
            | None
        ) = None,
        user_data: _T | None = None,
        *,
        checked_symbol: str | None = None,
        unchecked_symbol: str | None = None,
        mixed_symbol: str | None = None,
    ) -> None:
        """Create the CheckBox widget.

        :param label: markup for check box label
        :param state: False, True or "mixed"
        :param has_mixed: True if "mixed" is a state to cycle through
        :param on_state_change: shorthand for connect_signal()
                                function call for a single callback
        :param user_data: user_data for on_state_change
        :param checked_symbol: the symbol drawn inside the brackets for the checked state,
            ``None`` for the default one (keyword only, see :class:`CheckBox.Symbols`)
        :param unchecked_symbol: the same for the unchecked state
        :param mixed_symbol: the same for the "mixed" state
        :raises ValueError: *state* is not one of the states of this check box.

        ..note:: `pack` method expect, that `Columns` backend widget is not modified from outside

        Signals supported: ``'change'``, ``"postchange"``

        - ``"change"`` is sent before the state changes.
          The callback gets the new state.
          :attr:`state` still holds the old one.
        - ``"postchange"`` is sent after the state changes.
          The callback gets the old state.
          :attr:`state` holds the new one.

        Register signal handler with::

          urwid.connect_signal(check_box, "change", callback, user_data)

        where callback is callback(check_box, new_state [,user_data])
        Unregister signal handlers with::

          urwid.disconnect_signal(check_box, "change", callback, user_data)

        >>> CheckBox("Confirm")
        <CheckBox selectable fixed/flow widget 'Confirm' state=False>
        >>> CheckBox("Yogourt", "mixed", True)
        <CheckBox selectable fixed/flow widget 'Yogourt' state='mixed'>
        >>> cb = CheckBox("Extra onions", True)
        >>> cb
        <CheckBox selectable fixed/flow widget 'Extra onions' state=True>
        >>> cb.render((20,), focus=True).text
        [b'[X] Extra onions    ']
        >>> CheckBox("Test", None)
        Traceback (most recent call last):
        ...
        ValueError: None not in (True, False, 'mixed')
        """
        if state not in self.states:
            raise ValueError(f"{state!r} not in {tuple(self.states.keys())}")

        self._label = Text(label)
        self.has_mixed = has_mixed

        self._state: bool | Literal["mixed"] = state
        overrides: dict[bool | Literal["mixed"], str | None] = {
            True: checked_symbol,
            False: unchecked_symbol,
            "mixed": mixed_symbol,
        }
        custom: dict[bool | Literal["mixed"], SelectableIcon] = {}
        for key, symbol in overrides.items():
            if not symbol:
                continue
            icon_text = self.states[key].text
            if isinstance(icon_text, bytes):
                icon_text = icon_text.decode("utf-8")
            custom[key] = SelectableIcon(f"{icon_text[:1]}{symbol}{icon_text[-1:]}", 1)
        if custom:
            # Brackets are taken from the (possibly downstream-overridden) ``states`` class variable.
            # Copy the class-level table so a custom mark does not leak into other CheckBox instances.
            self.states = {**self.states, **custom}  # type: ignore[misc]
        # The old way of listening for a change was to pass the callback
        # in to the constructor.  Just convert it to the new way:
        if on_state_change is not None:
            connect_signal(self, "change", on_state_change, user_data)

        # Initial create expect no callbacks call, create explicit
        super().__init__(
            Columns(
                [(self.reserve_columns, self.states[state]), self._label],
                focus_column=0,
            ),
        )

    def pack(  # type: ignore[override]
        self,
        size: tuple[()] | tuple[int] | None = (),
        focus: bool = False,
    ) -> tuple[int, int]:
        r"""Pack for widget.

        :param size: size data. Special case: () - get minimal widget size to fit
        :param focus: widget is focused
        :returns: the (columns, rows) the widget needs.

        >>> cb = CheckBox("test")
        >>> cb.pack((10,))
        (10, 1)
        >>> cb.pack()
        (8, 1)
        >>> ml_cb = CheckBox("Multi\nline\ncheckbox")
        >>> ml_cb.pack()
        (12, 3)
        >>> ml_cb.pack((), True)
        (12, 3)
        """
        return super().pack(size or (), focus)

    def _repr_words(self) -> list[str]:
        return [*super()._repr_words(), repr(self.label)]

    def _repr_attrs(self) -> dict[str, typing.Any]:
        return {**super()._repr_attrs(), "state": self.state}

    def set_label(self, label: _TagMarkup) -> None:
        """
        Change the check box label.

        :param label: markup for label.  See Text widget for description
            of text markup.

        >>> cb = CheckBox("foo")
        >>> cb
        <CheckBox selectable fixed/flow widget 'foo' state=False>
        >>> cb.set_label(("bright_attr", "bar"))
        >>> cb
        <CheckBox selectable fixed/flow widget 'bar' state=False>
        """
        self._label.set_text(label)
        # no need to call self._invalidate(). WidgetWrap takes care of
        # that when self.w changes

    def get_label(self) -> str | bytes:
        """
        Return label text.

        >>> cb = CheckBox("Seriously")
        >>> print(cb.get_label())
        Seriously
        >>> print(cb.label)
        Seriously
        >>> cb.set_label([("bright_attr", "flashy"), " normal"])
        >>> print(cb.label)  #  only text is returned
        flashy normal
        """
        return self._label.text

    label = property(get_label)

    def set_state(
        self,
        state: bool | Literal["mixed"],
        do_callback: bool = True,
    ) -> None:
        """
        Set the CheckBox state.

        :param state: True, False or "mixed"
        :param do_callback: False to suppress signal from this change
        :raises CheckBoxError: *state* is not one of the states of this check box.

        >>> from urwid import disconnect_signal
        >>> changes = []
        >>> def callback_a(user_data, cb, state):
        ...     changes.append("A %r %r" % (state, user_data))
        >>> def callback_b(cb, state):
        ...     changes.append("B %r" % state)
        >>> cb = CheckBox("test", False, False)
        >>> key1 = connect_signal(cb, "change", callback_a, user_args=("user_a",))
        >>> key2 = connect_signal(cb, "change", callback_b)
        >>> cb.set_state(True)  # both callbacks will be triggered
        >>> cb.state
        True
        >>> disconnect_signal(cb, "change", callback_a, user_args=("user_a",))
        >>> cb.state = False
        >>> cb.state
        False
        >>> cb.set_state(True)
        >>> cb.state
        True
        >>> cb.set_state(False, False)  # don't send signal
        >>> changes
        ["A True 'user_a'", 'B True', 'B False', 'B True']
        """
        if self._state == state:
            return

        if state not in self.states:
            raise CheckBoxError(f"{self!r} Invalid state: {state!r}")

        # self._state is None is a special case when the CheckBox
        # has just been created
        old_state = self._state
        if do_callback:
            self._emit("change", state)
        self._state = state
        # rebuild the display widget with the new state
        self._w = Columns([(self.reserve_columns, self.states[state]), self._label], focus_column=0)
        if do_callback:
            self._emit("postchange", old_state)

    def get_state(self) -> bool | Literal["mixed"]:
        """Return the state of the checkbox."""
        return self._state

    state = property(get_state, set_state)

    def keypress(self, size: tuple[int], key: str) -> str | None:  # type: ignore[override]
        """
        Toggle state on 'activate' command.

        >>> assert CheckBox._command_map[" "] == "activate"
        >>> assert CheckBox._command_map["enter"] == "activate"
        >>> size = (10,)
        >>> cb = CheckBox("press me")
        >>> cb.state
        False
        >>> cb.keypress(size, " ")
        >>> cb.state
        True
        >>> cb.keypress(size, " ")
        >>> cb.state
        False
        """
        if self._command_map[key] != Command.ACTIVATE:
            return key

        self.toggle_state()
        return None

    def toggle_state(self) -> None:
        """
        Cycle to the next valid state.

        >>> cb = CheckBox("3-state", has_mixed=True)
        >>> cb.state
        False
        >>> cb.toggle_state()
        >>> cb.state
        True
        >>> cb.toggle_state()
        >>> cb.state
        'mixed'
        >>> cb.toggle_state()
        >>> cb.state
        False
        """
        if self.state is False:
            self.set_state(True)
        elif self.state is True:
            if self.has_mixed:
                self.set_state("mixed")
            else:
                self.set_state(False)
        elif self.state == "mixed":
            self.set_state(False)

    def mouse_event(
        self,
        size: tuple[int],  # type: ignore[override]
        event: str,
        button: int,
        col: int,
        row: int,
        focus: bool,
    ) -> bool:
        """
        Toggle state on button 1 press.

        >>> size = (20,)
        >>> cb = CheckBox("clickme")
        >>> cb.state
        False
        >>> cb.mouse_event(size, "mouse press", 1, 2, 0, True)
        True
        >>> cb.state
        True
        """
        if button != MouseButton.LEFT or not is_mouse_press(event):
            return False
        self.toggle_state()
        return True


class RadioButton(CheckBox):
    """Checkbox-like widget that exclusively selects itself within a shared group list."""

    states: typing.ClassVar[dict[bool | Literal["mixed"], SelectableIcon]] = {
        True: SelectableIcon("(X)", 1),
        False: SelectableIcon("( )", 1),
        "mixed": SelectableIcon("(#)", 1),
    }
    reserve_columns = 4

    @typing.overload
    def __init__(
        self,
        group: MutableSequence[RadioButton],
        label: _TagMarkup,
        state: bool | Literal["first True"] = ...,
        on_state_change: Callable[[Self, bool, _T], typing.Any] | None = None,
        user_data: _T = ...,
        *,
        checked_symbol: str | None = ...,
        unchecked_symbol: str | None = ...,
        mixed_symbol: str | None = ...,
    ) -> None: ...

    @typing.overload
    def __init__(
        self,
        group: MutableSequence[RadioButton],
        label: _TagMarkup,
        state: bool | Literal["first True"] = ...,
        on_state_change: Callable[[Self, bool], typing.Any] | None = None,
        user_data: None = None,
        *,
        checked_symbol: str | None = ...,
        unchecked_symbol: str | None = ...,
        mixed_symbol: str | None = ...,
    ) -> None: ...

    def __init__(
        self,
        group: MutableSequence[RadioButton],
        label: _TagMarkup,
        state: bool | Literal["first True"] = "first True",
        on_state_change: Callable[[Self, bool, _T], typing.Any] | Callable[[Self, bool], typing.Any] | None = None,
        user_data: _T | None = None,
        *,
        checked_symbol: str | None = None,
        unchecked_symbol: str | None = None,
        mixed_symbol: str | None = None,
    ) -> None:
        """Create the RadioButton widget.

        :param group: list for radio buttons in same group
        :param label: markup for radio button label
        :param state: False, True, "mixed" or "first True"
        :param on_state_change: shorthand for connect_signal()
                                function call for a single 'change' callback
        :param user_data: user_data for on_state_change
        :param checked_symbol: symbol inside the parentheses for the True state (keyword only)
        :param unchecked_symbol: the same for the False state
        :param mixed_symbol: the same for the "mixed" state

        ..note:: `pack` method expect, that `Columns` backend widget is not modified from outside

        This function will append the new radio button to group.
        "first True" will set to True if group is empty.
        A button created with state True clears the other buttons of the group, as :meth:`set_state` does.

        Signals supported: ``'change'``, ``"postchange"``, sent as described for :class:`CheckBox`.

        Selecting a button with :meth:`set_state` sends its own signals first.
        Then the previously selected button of the group is cleared and sends its signals.
        So in the handlers of the newly selected button the previously selected button is still True.
        In the ``"postchange"`` handler of the cleared button, :attr:`selected_button` is the new selection.

        Register signal handler with::

          urwid.connect_signal(radio_button, "change", callback, user_data)

        where callback is callback(radio_button, new_state [,user_data])
        Unregister signal handlers with::

          urwid.disconnect_signal(radio_button, "change", callback, user_data)

        >>> bgroup = []  # button group
        >>> b1 = RadioButton(bgroup, "Agree")
        >>> b2 = RadioButton(bgroup, "Disagree")
        >>> len(bgroup)
        2
        >>> b1
        <RadioButton selectable fixed/flow widget 'Agree' state=True>
        >>> b2
        <RadioButton selectable fixed/flow widget 'Disagree' state=False>
        >>> b2.render((15,), focus=True).text  # ... = b in Python 3
        [...'( ) Disagree   ']

        Signal order when the selection moves from b1 to b2,
        printed as the button, the signal argument and then the states of b1 and b2:

        >>> def report(button, state):
        ...     print(button.label, state, b1.state, b2.state)
        >>> keys = [connect_signal(b, name, report) for b in bgroup for name in ("change", "postchange")]
        >>> b2.set_state(True)
        Disagree True True False
        Disagree False True True
        Agree False True True
        Agree True False True
        """
        if state == "first True":
            state = not group

        self.group = group
        super().__init__(  # type: ignore[call-overload]
            label,
            state,
            has_mixed=False,
            on_state_change=on_state_change,
            user_data=user_data,
            checked_symbol=checked_symbol,
            unchecked_symbol=unchecked_symbol,
            mixed_symbol=mixed_symbol,
        )
        group.append(self)
        if state is True:
            self._clear_others()

    def set_state(self, state: bool | Literal["mixed"], do_callback: bool = True) -> None:
        """
        Set the RadioButton state.

        :param state: True, False or "mixed"

        :param do_callback: False to suppress signal from this change

        If state is True all other radio buttons in the same button
        group will be set to False.

        >>> bgroup = []  # button group
        >>> b1 = RadioButton(bgroup, "Agree")
        >>> b2 = RadioButton(bgroup, "Disagree")
        >>> b3 = RadioButton(bgroup, "Unsure")
        >>> b1.state, b2.state, b3.state
        (True, False, False)
        >>> b2.set_state(True)
        >>> b1.state, b2.state, b3.state
        (False, True, False)
        >>> def relabel_button(radio_button, new_state):
        ...     radio_button.set_label("Think Harder!")
        >>> key = connect_signal(b3, "change", relabel_button)
        >>> b3
        <RadioButton selectable fixed/flow widget 'Unsure' state=False>
        >>> b3.set_state(True)  # this will trigger the callback
        >>> b3
        <RadioButton selectable fixed/flow widget 'Think Harder!' state=True>
        """
        if self._state == state:
            return

        super().set_state(state, do_callback)

        # if we're clearing the state we don't have to worry about
        # other buttons in the button group
        if state is not True:
            return

        self._clear_others()

    def _clear_others(self) -> None:
        """Clear the state of each other radio button of the group.

        It stops once a signal handler clears this button.
        The selection then belongs to whoever did that.
        """
        for cb in self.group:
            if self._state is not True:
                break
            if cb is not self and cb.state:
                cb.state = False

    def toggle_state(self) -> None:
        """
        Set state to True.

        >>> bgroup = []  # button group
        >>> b1 = RadioButton(bgroup, "Agree")
        >>> b2 = RadioButton(bgroup, "Disagree")
        >>> b1.state, b2.state
        (True, False)
        >>> b2.toggle_state()
        >>> b1.state, b2.state
        (False, True)
        >>> b2.toggle_state()
        >>> b1.state, b2.state
        (False, True)
        """
        self.set_state(True)

    @property
    def selected_button(self) -> RadioButton | None:
        """Get the button of the group that is selected.

        :returns: the first button of ``group`` whose state is True,
            or ``None`` when no button of the group is selected, for example when every button was created
            with ``state=False``.

        >>> bgroup = []  # button group
        >>> b1 = RadioButton(bgroup, "Agree")
        >>> b2 = RadioButton(bgroup, "Disagree")
        >>> b2.selected_button is b1
        True
        >>> b2.set_state(True)
        >>> b1.selected_button.label
        'Disagree'
        """
        return next((button for button in self.group if button.state is True), None)

    # Re-bind so ``radio.state = True`` uses this class's exclusive setter, not CheckBox.state.
    state = property(CheckBox.get_state, set_state)


def _button_bracket(default: Text, markup: _TagMarkup | None) -> list[tuple[int, Text]]:
    """Return the :class:`Button` column for one bracket: none when *markup* has no text."""
    if markup is None:
        return [(1, default)]
    bracket = Text(markup)
    if not bracket.text:
        return []
    return [(bracket.pack()[0], bracket)]


class Button(WidgetWrap[Columns]):
    """Selectable widget that emits a ``click`` signal when activated."""

    button_left = Text("<")
    button_right = Text(">")

    signals: typing.ClassVar[list[str]] = ["click"]

    @typing.overload
    def __init__(
        self,
        label: _TagMarkup,
        on_press: Callable[[Self, _T], typing.Any] | None = None,
        user_data: _T = ...,
        *,
        align: Literal["left", "center", "right"] | Align = ...,
        wrap: Literal["space", "any", "clip", "ellipsis"] | WrapMode = ...,
        layout: TextLayout | None = ...,
        cursor_position: int | None = ...,
        left: _TagMarkup | None = ...,
        right: _TagMarkup | None = ...,
    ) -> None: ...

    @typing.overload
    def __init__(
        self,
        label: _TagMarkup,
        on_press: Callable[[Self], typing.Any] | None = None,
        user_data: None = None,
        *,
        align: Literal["left", "center", "right"] | Align = ...,
        wrap: Literal["space", "any", "clip", "ellipsis"] | WrapMode = ...,
        layout: TextLayout | None = ...,
        cursor_position: int | None = ...,
        left: _TagMarkup | None = ...,
        right: _TagMarkup | None = ...,
    ) -> None: ...

    def __init__(
        self,
        label: _TagMarkup,
        on_press: Callable[[Self, _T], typing.Any] | Callable[[Self], typing.Any] | None = None,
        user_data: _T | None = None,
        *,
        align: Literal["left", "center", "right"] | Align = Align.LEFT,
        wrap: Literal["space", "any", "clip", "ellipsis"] | WrapMode = WrapMode.SPACE,
        layout: TextLayout | None = None,
        cursor_position: int | None = 0,
        left: _TagMarkup | None = None,
        right: _TagMarkup | None = None,
    ) -> None:
        """Create the Button widget.

        :param label: markup for button label
        :param on_press: shorthand for connect_signal()
                         function call for a single callback
        :param user_data: user_data for on_press
        :param align: typically ``'left'``, ``'center'`` or ``'right'``
        :param wrap: typically ``'space'``, ``'any'``, ``'clip'`` or ``'ellipsis'``
        :param layout: defaults to a shared :class:`StandardTextLayout` instance
        :param cursor_position: position of the cursor in the label when the button is in focus;
            ``None`` shows no cursor, see :class:`SelectableIcon`
        :param left: markup for the left bracket, in a column as wide as its text;
            ``None`` uses :attr:`button_left` in a column of width 1, and markup with no text
            leaves out the bracket together with the space after it
        :param right: markup for the right bracket, the same way as *left* with :attr:`button_right`

        ..note:: `pack` method expect, that `Columns` backend widget is not modified from outside

        Signals supported: ``'click'``

        Register signal handler with::

          urwid.connect_signal(button, "click", callback, user_data)

        where callback is callback(button [,user_data])
        Unregister signal handlers with::

          urwid.disconnect_signal(button, "click", callback, user_data)

        >>> from urwid.util import set_temporary_encoding
        >>> Button("Ok")
        <Button selectable fixed/flow widget 'Ok'>
        >>> b = Button("Cancel")
        >>> b.render((15,), focus=True).text  # ... = b in Python 3
        [b'< Cancel      >']
        >>> aligned_button = Button("Test", align=Align.CENTER)
        >>> aligned_button.render((10,), focus=True).text
        [b'<  Test  >']
        >>> wrapped_button = Button("Long label", wrap=WrapMode.ELLIPSIS)
        >>> with set_temporary_encoding("utf-8"):
        ...     wrapped_button.render((7,), focus=False).text[0].decode("utf-8")
        '< Lo… >'
        >>> Button("Ok", left="[[", right="]]").render((8,)).text
        [b'[[ Ok ]]']
        >>> Button("Link", left="", right="").render((4,)).text
        [b'Link']
        >>> Button("Ok", cursor_position=None).render((6,), focus=True).cursor
        """
        self._label = SelectableIcon(label, cursor_position, align=align, wrap=wrap, layout=layout)
        cols = Columns(
            [*_button_bracket(self.button_left, left), self._label, *_button_bracket(self.button_right, right)],
            dividechars=1,
        )
        super().__init__(cols)

        # The old way of listening for a change was to pass the callback
        # in to the constructor.  Just convert it to the new way:
        if on_press is not None:
            connect_signal(self, "click", on_press, user_data)

    def pack(  # type: ignore[override]
        self,
        size: tuple[()] | tuple[int] | None = (),
        focus: bool = False,
    ) -> tuple[int, int]:
        """Pack for widget.

        :param size: size data. Special case: () - get minimal widget size to fit
        :param focus: widget is focused
        :returns: the (columns, rows) the widget needs.

        >>> btn = Button("Some button")
        >>> btn.pack((10,))
        (10, 2)
        >>> btn.pack()
        (15, 1)
        >>> btn.pack((), True)
        (15, 1)
        """
        return super().pack(size or (), focus)

    def _repr_words(self) -> list[str]:
        # include button.label in repr(button)
        return [*super()._repr_words(), repr(self.label)]

    def set_label(self, label: _TagMarkup) -> None:
        """
        Change the button label.

        :param label: markup for button label

        >>> b = Button("Ok")
        >>> b.set_label("Yup yup")
        >>> b
        <Button selectable fixed/flow widget 'Yup yup'>
        """
        self._label.set_text(label)

    def get_label(self) -> str | bytes:
        """
        Return label text.

        >>> b = Button("Ok")
        >>> print(b.get_label())
        Ok
        >>> print(b.label)
        Ok
        """
        return self._label.text

    label = property(get_label)

    def press(self) -> None:
        """Send the ``click`` signal.

        A subclass overrides this method to change what pressing the button does.

        >>> b = Button("Ok")
        >>> clicked_buttons = []
        >>> key = connect_signal(b, "click", lambda button: clicked_buttons.append(button.label))
        >>> b.press()
        >>> clicked_buttons
        ['Ok']
        """
        self._emit("click")

    def keypress(self, size: tuple[int], key: str) -> str | None:  # type: ignore[override]
        """
        Call :meth:`press` on 'activate' command.

        >>> assert Button._command_map[" "] == "activate"
        >>> assert Button._command_map["enter"] == "activate"
        >>> size = (15,)
        >>> b = Button("Cancel")
        >>> clicked_buttons = []
        >>> def handle_click(button):
        ...     clicked_buttons.append(button.label)
        >>> key = connect_signal(b, "click", handle_click)
        >>> b.keypress(size, "enter")
        >>> b.keypress(size, " ")
        >>> clicked_buttons
        ['Cancel', 'Cancel']
        """
        if self._command_map[key] != Command.ACTIVATE:
            return key

        self.press()
        return None

    def mouse_event(
        self,
        size: tuple[int],  # type: ignore[override]
        event: str,
        button: int,
        col: int,
        row: int,
        focus: bool,
    ) -> bool:
        """
        Call :meth:`press` on button 1 press.

        >>> size = (15,)
        >>> b = Button("Ok")
        >>> clicked_buttons = []
        >>> def handle_click(button):
        ...     clicked_buttons.append(button.label)
        >>> key = connect_signal(b, "click", handle_click)
        >>> b.mouse_event(size, "mouse press", 1, 4, 0, True)
        True
        >>> b.mouse_event(size, "mouse press", 2, 4, 0, True)  # ignored
        False
        >>> clicked_buttons
        ['Ok']
        """
        if button != MouseButton.LEFT or not is_mouse_press(event):
            return False

        self.press()
        return True


def _test() -> None:
    import doctest

    doctest.testmod()


if __name__ == "__main__":
    _test()

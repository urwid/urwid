#!/usr/bin/env python3
#
# Urwid BigText example program
#    Copyright (C) 2004-2009  Ian Ward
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
#
# /// script
# requires-python = ">=3.11"
# dependencies = [
#     "urwid>=5.3",
# ]
# ///
"""Show a text in a BigText font chosen from a list, to compare the fonts and check how a terminal draws them.

The window shows the text in the chosen font, the characters the font has, and the list of fonts.
Fonts that need UTF-8 are listed as unavailable when the terminal's encoding is not UTF-8.
The text is edited in place, and the font is chosen from the list;
:kbd:`Tab` and :kbd:`Shift+Tab` move the focus.
:kbd:`F8` asks whether to quit, :kbd:`Y` confirms, and :kbd:`N` goes back.

``--font`` and ``--text`` choose what is shown first,
so a font or a text can be checked without moving through the list.

The script reads and writes no files.
It exits with status 0, and with status 2 when an option is invalid.
"""

from __future__ import annotations

import argparse
import sys
import typing

import urwid
from urwid.display.themes import monokai_dark

if typing.TYPE_CHECKING:
    from collections.abc import Callable, Sequence

# the font and the text shown when no option chooses them
DEFAULT_FONT: typing.Final = "Thin 6x6"
DEFAULT_TEXT: typing.Final = "Urwid BigText example"


class SwitchingPadding(urwid.Padding[urwid.BigText]):
    """Padding that switches its alignment based on the available width."""

    def padding_values(
        self,
        size: tuple[int],  # type: ignore[override]
        focus: bool,
    ) -> tuple[int, int]:
        """Return the left and right padding, aligning left or right depending on the available width.

        :param size: render size passed by the parent widget
        :param focus: whether the wrapped widget is in focus
        :returns: left and right padding widths
        """
        maxcol = size[0]
        width, _height = self.original_widget.pack((), focus=focus)  # urwid.BigText is FIXED size widget
        if maxcol > width:
            self.align = urwid.LEFT
        else:
            self.align = urwid.RIGHT
        return super().padding_values(size, focus)


class BigTextDisplay:
    """Interactive demo application for the :class:`urwid.BigText` widget."""

    # The dark Monokai theme: (name, 16-color fg, 16-color bg, monochrome settings, foreground role, background role).
    palette: typing.ClassVar = monokai_dark.THEME.palette(
        [
            ("body", "light gray", "black", "standout", "@text", "@background"),
            ("header", "black", "dark green", "bold", "@background", "@green"),
            ("button normal", "light gray", "black", "standout", "@panel_text", "@panel"),
            ("button select", "black", "dark cyan", None, "@background", "@cyan"),
            ("button disabled", "dark gray", "black", None, "@comment", "@panel"),
            ("edit", "yellow", "black", None, "@yellow", "@panel"),
            ("bigtext", "light red", "black", None, "@red", "@background"),
            ("chars", "light gray", "black", None, "@text", "@background"),
            ("exit", "black", "brown", None, "@background", "@orange"),
        ]
    )

    def __init__(self, *, font: str = DEFAULT_FONT, text: str = DEFAULT_TEXT) -> None:
        """Build the application, showing *text* in the font named *font* when it starts.

        :raises ValueError: no available font is named *font*.
        """
        self.font_name = font
        self.text = text
        self.font_buttons: list[urwid.AttrMap[urwid.RadioButton] | urwid.AttrMap[urwid.Text]] = []
        self.bigtext = urwid.BigText("", None)  # type: ignore[arg-type]  # font assigned before render
        self.chars_avail = urwid.Text("", wrap=urwid.ANY)
        self.view, self.exit_view = self.setup_view()
        self.loop = urwid.MainLoop(self.view, self.palette, unhandled_input=self.unhandled_input)

    def create_radio_button(
        self,
        g: list[urwid.RadioButton],
        name: str,
        font: urwid.Font,
        fn: Callable[[urwid.RadioButton, bool, urwid.Font], typing.Any],
    ) -> urwid.AttrMap[urwid.RadioButton]:
        """Create a radio button for selecting a font.

        :param g: radio button group to add the new button to
        :param name: label for the radio button
        :param font: font this button selects
        :param fn: callback connected to the button's ``change`` signal, with *font* as its user data
        :returns: the radio button wrapped in an :class:`urwid.AttrMap`
        """
        w = urwid.RadioButton(g, name, False, on_state_change=fn, user_data=font)
        return urwid.AttrMap(w, "button normal", "button select")

    def create_disabled_radio_button(self, name: str) -> urwid.AttrMap[urwid.Text]:
        """Create a disabled placeholder shown for fonts unavailable in the current encoding mode.

        :param name: name of the unavailable font
        :returns: the placeholder text wrapped in an :class:`urwid.AttrMap`
        """
        return urwid.AttrMap(urwid.Text(f"    {name} (UTF-8 mode required)"), "button disabled")

    def create_edit(
        self,
        label: str,
        text: str,
        fn: Callable[[urwid.Edit, str], typing.Any],
    ) -> urwid.AttrMap[urwid.Edit]:
        """Create an edit widget and connect it to a change callback.

        :param label: caption shown before the editable text
        :param text: initial contents of the edit widget
        :param fn: callback connected to the widget's ``change`` signal, also invoked immediately
        :returns: the edit widget wrapped in an :class:`urwid.AttrMap`
        """
        w = urwid.Edit(label, text)
        urwid.connect_signal(w, "change", fn)
        fn(w, text)
        return urwid.AttrMap(w, "edit")

    def set_font_event(self, w: urwid.RadioButton, state: bool, font: urwid.Font) -> None:
        """Switch the displayed :class:`urwid.BigText` to the selected font.

        :param w: radio button whose state changed
        :param state: new state of the radio button
        :param font: font the radio button selects
        """
        if state:
            self.bigtext.set_font(font)
            self.chars_avail.set_text(font.characters())

    def edit_change_event(self, widget: urwid.Edit, text: str) -> None:
        """Update the :class:`urwid.BigText` display with the edited text.

        :param widget: edit widget that changed
        :param text: new contents of the edit widget
        """
        self.bigtext.set_text(text)

    def setup_view(
        self,
    ) -> tuple[
        urwid.Frame[urwid.AttrMap[urwid.ListBox[int]], urwid.AttrMap[urwid.Text], None],
        urwid.Overlay[urwid.BigText, urwid.Frame[urwid.AttrMap[urwid.ListBox[int]], urwid.AttrMap[urwid.Text], None]],
    ]:
        """Build the main view and the exit-confirmation overlay.

        :returns: the main frame, and an overlay of the exit prompt on top of that frame
        :raises ValueError: no available font has the name the application was built with.
        """
        fonts = urwid.get_all_fonts()
        # setup mode radio buttons
        group: list[urwid.RadioButton] = []
        chosen_font_rb: urwid.AttrMap[urwid.RadioButton] | None = None
        utf8 = urwid.get_encoding_mode() == "utf8"
        for name, fontcls in fonts:
            font = fontcls()
            rb: urwid.AttrMap[urwid.RadioButton] | urwid.AttrMap[urwid.Text]
            if font.utf8_required and not utf8:
                rb = self.create_disabled_radio_button(name)
            else:
                radio = self.create_radio_button(group, name, font, self.set_font_event)
                rb = radio
                if name == self.font_name:
                    chosen_font_rb = radio
            self.font_buttons.append(rb)
        if chosen_font_rb is None:
            raise ValueError(f"No available font is named {self.font_name!r}")

        bt = urwid.BoxAdapter(
            urwid.Filler(
                urwid.AttrMap(
                    SwitchingPadding(self.bigtext, urwid.LEFT, None),
                    "bigtext",
                ),
                urwid.BOTTOM,
                None,
                7,
            ),
            7,
        )

        # Create chars_avail
        cah = urwid.Text("Characters Available:")
        ca = urwid.AttrMap(self.chars_avail, "chars")

        chosen_font_rb.original_widget.set_state(True)  # causes set_font_event call

        # Create Edit widget
        edit = self.create_edit("", self.text, self.edit_change_event)

        # ListBox
        chars = urwid.Pile([cah, ca])
        # select_navigation lets TAB / SHIFT TAB move between the edit and the font buttons
        fonts_pile = urwid.Pile([urwid.Text("Fonts:"), *self.font_buttons], focus_item=1, select_navigation=True)
        col = urwid.Columns([(16, chars), fonts_pile], 3, focus_column=1, select_navigation=True)
        bt_pile = urwid.Pile([bt, edit], focus_item=1, select_navigation=True)
        lines: list[urwid.widget.AbstractFlowWidget] = [bt_pile, urwid.Divider(), col]
        listbox = urwid.ListBox(urwid.SimpleListWalker(lines), select_navigation=True)

        # Frame
        w: urwid.Frame[
            urwid.AttrMap[urwid.ListBox[int]],
            urwid.AttrMap[urwid.Text],
            None,
        ] = urwid.Frame(
            body=urwid.AttrMap(listbox, "body"),
            header=urwid.AttrMap(
                urwid.Text("Urwid BigText example program - TAB / SHIFT TAB move focus, F8 exits."), "header"
            ),
        )

        # Exit message
        exit_w = urwid.Overlay(
            # the one font that needs no UTF-8, so it is there on every terminal
            urwid.BigText(("exit", " Quit? "), urwid.Thin6x6Font()),
            w,
            urwid.CENTER,
            None,
            urwid.MIDDLE,
            None,
        )
        return w, exit_w

    def main(self) -> None:
        """Run the main loop until the user exits."""
        self.loop.run()

    def unhandled_input(self, key: str | tuple[str, int, int, int]) -> bool | None:
        """Handle keys not consumed by the widgets: :kbd:`f8` to confirm exit, :kbd:`y`/:kbd:`n` to answer it.

        :param key: unhandled key or mouse event
        :returns: ``True`` if the key was handled, ``None`` otherwise
        :raises urwid.ExitMainLoop: when the user confirms the exit prompt with :kbd:`y`
        """
        if key == "f8":
            self.loop.widget = self.exit_view
            return True
        if self.loop.widget != self.exit_view:
            return None
        if key in {"y", "Y"}:
            raise urwid.ExitMainLoop
        if key in {"n", "N"}:
            self.loop.widget = self.view  # pylint: disable=redefined-variable-type  # MainLoop.widget takes any widget
            return True
        return None


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    """Parse the command line, exiting with status 2 when it is invalid."""
    parser = argparse.ArgumentParser(description=__doc__.partition("\n")[0])
    parser.add_argument(
        "--font",
        choices=[name for name, _font in urwid.get_all_fonts()],
        default=DEFAULT_FONT,
        help="font shown first (default: %(default)s)",
    )
    parser.add_argument(
        "--text",
        default=DEFAULT_TEXT,
        help="text shown first (default: %(default)s)",
    )
    args = parser.parse_args(argv)
    font = dict(urwid.get_all_fonts())[args.font]()
    if font.utf8_required and urwid.get_encoding_mode() != "utf8":
        parser.error(f"the font {args.font!r} needs a UTF-8 terminal")
    return args


def main(argv: Sequence[str] | None = None) -> int:
    """Run the BigText example program and return the process exit status."""
    args = parse_args(argv)
    BigTextDisplay(font=args.font, text=args.text).main()
    return 0


if __name__ == "__main__":
    sys.exit(main())

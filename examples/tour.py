#!/usr/bin/env python
#
# Urwid tour.  It slices, it dices..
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

"""Urwid tour.

Shows many of the standard widget types and features.
"""

from __future__ import annotations

import typing

import urwid
from urwid.command_map import Command

if typing.TYPE_CHECKING:
    from collections.abc import Sequence

PORTS = range(1, 65536)
PRIVILEGED_PORTS = range(1, 1024)
COLOURS = ("black", "brown", "dark blue", "dark cyan", "dark green", "dark red", "light blue", "light gray")


class ReadlineEdit(urwid.Edit):
    """Edit that takes the readline editing keys, from its own copy of the shared command map."""

    _command_map = urwid.command_map.copy()
    _command_map.bind_readline()


class ContextMenuArea(urwid.WidgetWrap[urwid.ActionMenu]):
    """Area whose right click opens its context menu below the pointer, through :meth:`ActionMenu.open_at`."""

    def mouse_event(
        self,
        size: tuple[()] | tuple[int] | tuple[int, int],
        event: str,
        button: int,
        col: int,
        row: int,
        focus: bool,
    ) -> bool | None:
        """Open the menu below the pressed cell on a right click; pass every other event on."""
        if button == urwid.MouseButton.RIGHT and urwid.util.is_mouse_press(event):
            self._w.open_at(col, row)
            return True
        return super().mouse_event(size, event, button, col, row, focus)


def main() -> None:
    """Build and run the tour of standard widget types and features."""
    text_header = (
        "Welcome to the urwid tour!  UP / DOWN / PAGE UP / PAGE DOWN scroll.  "
        "TAB / SHIFT TAB move between fields.  F8 exits."
    )
    text_intro: list[str | tuple[str, str]] = [
        ("important", "Text"),
        (
            " widgets are the most common in "
            "any urwid program.  This Text widget was created "
            "without setting the wrap or align mode, so it "
            "defaults to left alignment with wrapping on space "
            "characters.  "
        ),
        ("important", "Change the window width"),
        " to see how the widgets on this page react.  This Text widget is wrapped with a ",
        ("important", "Padding"),
        " widget to keep it indented on the left and right.",
    ]
    text_right = "This Text widget is right aligned.  Wrapped words stay to the right as well. "
    text_center = "This one is center aligned."
    text_clip = (
        "Text widgets may be clipped instead of wrapped.\n"
        "Extra text is discarded instead of wrapped to the next line. "
        "65-> 70-> 75-> 80-> 85-> 90-> 95-> 100>\n"
        "Newlines embedded in the string are still respected."
    )
    text_right_clip = (
        "This is a right aligned and clipped Text widget.\n"
        "<100 <-95 <-90 <-85 <-80 <-75 <-70 <-65             "
        "Text will be cut off at the left of this widget."
    )
    text_center_clip = "Center aligned and clipped widgets will have text cut off both sides."
    text_ellipsis = (
        "Text can be clipped using the ellipsis character (…)\n"
        "Extra text is discarded and a … mark is shown."
        "50-> 55-> 60-> 65-> 70-> 75-> 80-> 85-> 90-> 95-> 100>\n"
    )
    text_any = (
        "The 'any' wrap mode will wrap on any character.  This "
        "mode will not collapse space characters at the end of the "
        "line but it still honors embedded newline characters.\n"
        "Like this one."
    )
    text_padding = (
        "Padding widgets have many options.  This "
        "is a standard Text widget wrapped with a Padding widget "
        "with the alignment set to relative 20% and with its width "
        "fixed at 40."
    )
    text_divider: list[str | tuple[str, str]] = [
        "The ",
        ("important", "Divider"),
        " widget repeats the same character across the whole line.  It can also add blank lines above and below.",
    ]
    text_edit: list[str | tuple[str, str]] = [
        "The ",
        ("important", "Edit"),
        (
            " widget is a simple text editing widget.  It supports cursor "
            "movement and tries to maintain the current column when focus "
            "moves to another edit widget.  It wraps and aligns the same "
            "way as Text widgets."
        ),
    ]
    text_edit_cap1 = ("editcp", "This is a caption.  Edit here: ")
    text_edit_text1 = "editable stuff"
    text_edit_cap2 = ("editcp", "This one supports newlines: ")
    text_edit_text2 = (
        "line one starts them all\n"
        "== line 2 == with some more text to edit.. words.. whee..\n"
        "LINE III, the line to end lines one and two, unless you "
        "change something."
    )
    text_edit_cap3 = ("editcp", "This one is clipped, try editing past the edge: ")
    text_edit_text3 = "add some text here -> -> -> ...."
    text_edit_cap4 = ("editcp", "This one takes at most 8 characters: ")
    text_edit_text4 = "12345"
    text_edit_cap5 = ("editcp", "This one shows a hint while empty and checks the port: ")
    text_edit_cap6 = ("editcp", "This one completes a colour with TAB: ")
    text_edit_cap7 = ("editcp", "This one takes readline keys, such as ctrl a, ctrl w, meta b and ctrl _ to undo: ")
    text_edit_text7 = "ls /usr/local/share"
    text_edit_alignments = "Different Alignments:"
    text_edit_left = "left aligned (default)"
    text_edit_center = "center aligned"
    text_edit_right = "right aligned"
    text_intedit: tuple[str, list[str | tuple[str, str]]] = (
        "editcp",
        [("important", "IntEdit"), " allows only numbers: "],
    )
    text_edit_padding = ("editcp", "Edit widget within a Padding widget ")
    text_columns1: list[str | tuple[str, str]] = [
        ("important", "Columns"),
        (
            " are used to share horizontal screen space.  "
            "This one splits the space into two parts with "
            "three characters between each column.  The "
            "contents of each column is a single widget."
        ),
    ]
    text_columns2: list[str | tuple[str, str]] = [
        "When you need to put more than one widget into a column you can use a ",
        ("important", "Pile"),
        " to combine two or more widgets.",
    ]
    text_col_columns = "Columns may be placed inside other columns."
    text_col_21 = "Col 2.1"
    text_col_22 = "Col 2.2"
    text_col_23 = "Col 2.3"
    text_column_widths = (
        "Columns may also have uneven relative "
        "weights or fixed widths.  Use a minimum width so that "
        "columns don't become too small."
    )
    text_weight = "Weight %d"
    text_fixed_9 = "<Fixed 9>"  # should be 9 columns wide
    text_fixed_14 = "<--Fixed 14-->"  # should be 14 columns wide
    text_edit_col_cap1 = ("editcp", "Edit widget within Columns")
    text_edit_col_text1 = "here's\nsome\ninfo"
    text_edit_col_cap2 = ("editcp", "and within Pile ")
    text_edit_col_text2 = "more"
    text_edit_col_cap3 = ("editcp", "another ")
    text_edit_col_text3 = "still more"
    text_gridflow: list[str | tuple[str, str]] = [
        "A ",
        ("important", "GridFlow"),
        (
            " widget "
            "may be used to display a list of flow widgets with equal "
            "widths.  Widgets that don't fit on the first line will "
            "flow to the next.  This is useful for small widgets that "
            "you want to keep together such as "
        ),
        ("important", "Button"),
        ", ",
        ("important", "CheckBox"),
        " and ",
        ("important", "RadioButton"),
        " widgets.  The ",
        ("important", "GridFlow"),
        " of buttons below sets ",
        ("important", "unfocused_focus_attr"),
        ", so its focus button stays marked while the focus is elsewhere.  The check boxes use ",
        ("important", "'pack'"),
        " cells instead, each as wide as its label.",
    ]
    text_button_list = ["Yes", "No", "Perhaps", "Certainly", "Partially", "Tuesdays Only", "Help"]
    text_cb_list = ["Wax", "Wash", "Buff", "Clear Coat", "Dry", "Racing Stripe"]
    text_rb_list = ["Morning", "Afternoon", "Evening", "Weekend"]
    text_table: list[str | tuple[str, str]] = [
        "A ",
        ("important", "Table"),
        (
            " widget lines up rows of cells between a fixed header and footer: every column is as wide as its "
            "widest cell, a number, or a share of the rest.  This one shows at most four rows at a time, with a "
            "scrollbar while they do not all fit, a footer row of totals, and keeps the focused row marked while the "
            "focus is elsewhere.  A narrow window hides the Size column first, since its priority is the lowest.  "
            "Click a column label, or press UP at the first row and ENTER on a label, to sort by that column; again "
            "to reverse the order.  The check box below it shows or hides the Size column."
        ),
    ]
    text_wide_table: list[str | tuple[str, str]] = [
        "Columns that carry data the user needs can scroll sideways instead: this ",
        ("important", "Table"),
        " is built with ",
        ("important", 'overflow="scroll"'),
        " and ",
        ("important", "overflow_scrollbar=None"),
        ", so while its columns do not fit, a ",
        ("important", "HorizontalScrollBar"),
        (
            " is drawn under them.  Drag its thumb, click its trough or its end markers, or scroll with LEFT / RIGHT "
            "on a row, the horizontal mouse wheel, or SHIFT and the wheel."
        ),
    ]
    # (host, state, rack, partition, CPUs, GPUs, memory, load, kernel, image, uptime, last job, note)
    wide_table_rows = [
        ("node01", "up", "r01-u07", "batch", "64", "0", "512G", "0.42", "6.12.0-55", "default", "12 days", "4182", "-"),
        ("node02", "up", "r01-u09", "batch", "64", "0", "512G", "3.10", "6.12.0-55", "default", "12 days", "4190", "-"),
        (
            "node03",
            "drain",
            "r02-u03",
            "gpu",
            "128",
            "8",
            "1T",
            "0.00",
            "6.12.0-55",
            "gpu-tuned",
            "3 hours",
            "4177",
            "waiting for the firmware update of its network card",
        ),
        (
            "node04",
            "down",
            "r02-u05",
            "gpu",
            "128",
            "8",
            "1T",
            "-",
            "6.8.0-41",
            "gpu-tuned",
            "-",
            "4101",
            "no response since Monday, power cycle requested",
        ),
    ]
    # (name, size, size in bytes for sorting, note)
    table_rows = [
        ("urwid", "1.2M", 1_258_291, "console user interface library"),
        ("table.py", "34K", 34_816, "the widget shown here"),
        ("tour.py", "18K", 18_432, "this program"),
        ("palette", "1", 1, "a single entry"),
        ("canvas.py", "52K", 53_248, "what widgets render to"),
        ("\u4e2d\u6587", "2", 2, "wide characters line up too"),
    ]
    text_drop_down: list[str | tuple[str, str]] = [
        "A ",
        ("important", "DropDown"),
        (
            " widget shows the selected option.  ENTER, SPACE or a mouse click "
            "opens a list of all the options below it, or above it when there is no room "
            "below; ESC or a click outside closes the list without a change.  A long list scrolls.  "
            "A line separates groups of options, and a disabled option is shown but cannot be chosen.  "
            "The list is a pop-up, so the MainLoop is created with pop_ups=True."
        ),
    ]
    text_drop_down_cap1 = "Color:"
    # The separator splits the primary colours from the secondary ones; "Yellow" is disabled.
    text_drop_down_list1 = ["Red", "Green", "Blue", None, "Cyan", "Magenta", "Yellow"]
    text_drop_down_cap2 = "Month:"
    text_drop_down_list2 = [
        "January",
        "February",
        "March",
        "April",
        "May",
        "June",
        "July",
        "August",
        "September",
        "October",
        "November",
        "December",
    ]
    text_action_menu: list[str | tuple[str, str]] = [
        "An ",
        ("important", "ActionMenu"),
        (
            " opens a list of actions with ENTER, SPACE or a click.  The key in brackets chooses an item, "
            "a disabled item cannot be focused, and Send to opens a submenu with RIGHT; LEFT or ESC closes it.  "
            "Near the right edge the submenu opens to the left of the list.  View opens its list in the middle "
            "of the screen.  Each menu sets its own field.  The two launchers form a menu bar: on an item without "
            "a submenu, LEFT and RIGHT close the list and move to the other launcher."
        ),
    ]
    text_context_menu = (
        "Right-click anywhere in this paragraph.  Its menu has no launcher of its own: the paragraph's mouse "
        "handler calls open_at(), so the menu opens below the pointer, while a click on a launcher such as "
        "Actions opens the list at the launcher's edge, as ENTER does."
    )
    text_tabs: list[str | tuple[str, str]] = [
        "A ",
        ("important", "Tabs"),
        (
            " widget shows one row of tab labels over the body of the selected tab.  "
            "META RIGHT / META LEFT or a mouse click switch tabs.  UP from the body moves to the label row, "
            "where LEFT / RIGHT and ENTER pick a tab and DOWN goes back.  "
            "Make the window narrow to see the label row scroll."
        ),
    ]
    text_listbox: list[str | tuple[str, str]] = [
        "All these widgets have been displayed with the help of a ",
        ("important", "ListBox"),
        " widget.  ListBox widgets handle scrolling and changing focus.  A ",
        ("important", "Frame"),
        " widget is used to keep the instructions at the top of the screen.",
    ]

    def button_press(button: urwid.Button) -> None:
        frame.footer = urwid.AttrMap(urwid.Text(["Pressed: ", button.get_label()]), "header")

    radio_button_group: list[urwid.RadioButton] = []

    drop_down_options: tuple[Sequence[str | None], ...] = (text_drop_down_list1, text_drop_down_list2)
    drop_down_selected = urwid.Text("")

    def show_drop_down_selection(changed: urwid.DropDown | None = None, new_index: int = 0) -> None:
        # 'change' is sent before changed.selected moves, so its new option is read from new_index.
        markup: list[str | tuple[str, str]] = ["Selected: "]
        for number, (drop_down, options) in enumerate(zip(drop_downs, drop_down_options, strict=True)):
            index = new_index if drop_down is changed else drop_down.selected
            if number:
                markup.append(", ")
            # The selected option is never a separator.
            markup.append(("important", typing.cast("str", options[index])))
        drop_down_selected.set_text(markup)

    drop_downs = [
        urwid.DropDown(drop_down_options[0], disabled={6}, attr_map="buttn", focus_map="buttnf", disabled_map="tab"),
        urwid.DropDown(drop_down_options[1], selected=5, max_visible_items=5, attr_map="buttn", focus_map="buttnf"),
    ]
    for drop_down in drop_downs:
        urwid.connect_signal(drop_down, "change", show_drop_down_selection)
    show_drop_down_selection()
    # One width for both, so the two drop-downs line up.
    drop_down_width = max(drop_down.pack()[0] for drop_down in drop_downs)

    table = urwid.Table(
        [
            urwid.TableColumn("Name"),
            urwid.TableColumn("Size", align=urwid.RIGHT, attr="bright", priority=-1),
            urwid.TableColumn("Note", width=(urwid.WEIGHT, 1), wrap=urwid.ELLIPSIS),
        ],
        header_attr="important",
        footer=["6 entries", "1.3M"],
        footer_attr="important",
        focus_attr={None: "buttnf", "bright": "buttnf"},
        unfocused_focus_attr={None: "buttnl", "bright": "buttnl"},
        max_rows=4,
        scrollbar=None,
        scrollbar_thumb_char=urwid.ScrollBar.Symbols.DARK_SHADE,
        scrollbar_trough_char=urwid.ScrollBar.Symbols.LITE_SHADE,
        sortable=True,
        header_focus_attr="buttnf",
    )
    table.body.extend(
        table.layout.row([name, size, note], data=size_bytes) for name, size, size_bytes, note in table_rows
    )

    def sort_table(sorted_table: urwid.Table, column: int) -> bool:
        # the same column again reverses the order; the Size column sorts by the number of bytes, not by its text
        reverse = sorted_table.sort_column == column and not sorted_table.sort_reverse
        if column == 1:
            sorted_table.sort(column, key=lambda row: row.data, reverse=reverse)
        else:
            sorted_table.sort(column, reverse=reverse)
        return True

    urwid.connect_signal(table, "header activated", sort_table)

    def show_sizes(_check_box: urwid.CheckBox, state: bool) -> None:
        # the columns are named by the keys generated from their labels
        table.layout.column_order = ("name", "size", "note") if state else ("name", "note")

    show_sizes_box = urwid.CheckBox("Show sizes", state=True)
    urwid.connect_signal(show_sizes_box, "change", show_sizes)

    wide_table = urwid.Table(
        [
            urwid.TableColumn("Host"),
            urwid.TableColumn("State"),
            urwid.TableColumn("Rack"),
            urwid.TableColumn("Partition"),
            urwid.TableColumn("CPUs", align=urwid.RIGHT),
            urwid.TableColumn("GPUs", align=urwid.RIGHT),
            urwid.TableColumn("Memory", align=urwid.RIGHT),
            urwid.TableColumn("Load", align=urwid.RIGHT),
            urwid.TableColumn("Kernel"),
            urwid.TableColumn("Image"),
            urwid.TableColumn("Uptime"),
            urwid.TableColumn("Last job", align=urwid.RIGHT),
            urwid.TableColumn("Note"),
        ],
        [list(row) for row in wide_table_rows],
        header_attr="important",
        focus_attr="buttnf",
        overflow="scroll",
        overflow_scrollbar=None,
        overflow_scrollbar_thumb_char=urwid.HorizontalScrollBar.Symbols.DARK_SHADE,
        overflow_scrollbar_trough_char=urwid.HorizontalScrollBar.Symbols.LITE_SHADE,
        overflow_scrollbar_end_markers=(
            urwid.HorizontalScrollBar.Symbols.ARROW_TRIANGLE_LEFT,
            urwid.HorizontalScrollBar.Symbols.ARROW_TRIANGLE_RIGHT,
        ),
    )

    check_box_grid = urwid.GridFlow([], 10, 3, 1, urwid.LEFT, select_navigation=True)
    check_box_grid.contents.extend(
        (urwid.AttrMap(urwid.CheckBox(txt), "buttn", "buttnf"), check_box_grid.options("pack")) for txt in text_cb_list
    )

    action_chosen = urwid.Text(["Action: ", ("important", "none yet")])
    view_chosen = urwid.Text(["View: ", ("important", "list")])
    edit_chosen = urwid.Text(["Edit: ", ("important", "none yet")])

    def show_choice(_menu: urwid.ActionMenu, item: urwid.MenuItem, field: tuple[urwid.Text, str]) -> None:
        text, caption = field
        text.set_text([caption, ("important", str(item.value))])

    action_menu = urwid.ActionMenu(
        "Actions",
        [
            urwid.MenuItem("(O)pen", "open", key="o"),
            urwid.MenuItem("Re(n)ame", "rename", enabled=False, key="n"),
            None,
            urwid.MenuItem(
                "(S)end to",
                submenu=[
                    urwid.MenuItem("(M)ail", "send by mail", key="m"),
                    urwid.MenuItem("(P)rinter", "print", key="p"),
                ],
                key="s",
            ),
            urwid.MenuItem("(D)elete", "delete", key="d"),
        ],
        on_action=show_choice,
        user_data=(action_chosen, "Action: "),
        pass_arrows_below=True,
        attr_map="buttn",
        focus_map="buttnf",
        disabled_map="tab",
    )
    view_menu = urwid.ActionMenu(
        "View",
        [
            urwid.MenuItem("(L)ist", "list", key="l"),
            urwid.MenuItem("(I)cons", "icons", key="i"),
            urwid.MenuItem("(D)etails", "details", key="d"),
        ],
        on_action=show_choice,
        user_data=(view_chosen, "View: "),
        placement="center",
        pass_arrows_below=True,
        attr_map="buttn",
        focus_map="buttnf",
        disabled_map="tab",
    )
    context_menu = urwid.ActionMenu(
        None,
        [
            urwid.MenuItem("(C)opy", "copy", key="c"),
            urwid.MenuItem("Select (a)ll", "select all", key="a"),
        ],
        launcher=urwid.Text(text_context_menu),
        # The paragraph opens the menu itself, so the menu takes no button of its own.
        open_buttons=(),
        on_action=show_choice,
        user_data=(edit_chosen, "Edit: "),
        attr_map="buttn",
        focus_map="buttnf",
    )

    blank = urwid.Divider()
    listbox_content: list[urwid.widget.AbstractFlowWidget] = [
        blank,
        urwid.Padding(urwid.Text(text_intro), left=2, right=2, min_width=20),
        blank,
        urwid.Text(text_right, align=urwid.RIGHT),
        blank,
        urwid.Text(text_center, align=urwid.CENTER),
        blank,
        urwid.Text(text_clip, wrap=urwid.CLIP),
        blank,
        urwid.Text(text_right_clip, align=urwid.RIGHT, wrap=urwid.CLIP),
        blank,
        urwid.Text(text_center_clip, align=urwid.CENTER, wrap=urwid.CLIP),
        blank,
        urwid.Text(text_ellipsis, wrap=urwid.ELLIPSIS),
        blank,
        urwid.Text(text_any, wrap=urwid.ANY),
        blank,
        urwid.Padding(urwid.Text(text_padding), (urwid.RELATIVE, 20), 40),
        blank,
        urwid.AttrMap(urwid.Divider("=", 1), "bright"),
        urwid.Padding(urwid.Text(text_divider), left=2, right=2, min_width=20),
        urwid.AttrMap(urwid.Divider("-", 0, 1), "bright"),
        blank,
        urwid.Padding(urwid.Text(text_edit), left=2, right=2, min_width=20),
        blank,
        urwid.AttrMap(urwid.Edit(text_edit_cap1, text_edit_text1), "editbx", "editfc"),
        blank,
        urwid.AttrMap(urwid.Edit(text_edit_cap2, text_edit_text2, multiline=True), "editbx", "editfc"),
        blank,
        urwid.AttrMap(urwid.Edit(text_edit_cap3, text_edit_text3, wrap=urwid.CLIP), "editbx", "editfc"),
        blank,
        urwid.AttrMap(urwid.Edit(text_edit_cap4, text_edit_text4, max_length=8), "editbx", "editfc"),
        blank,
        urwid.AttrMap(
            urwid.Edit(
                text_edit_cap5,
                placeholder=("edithint", "e.g. 8080"),
                validator=check_port,
                validation_attr={urwid.Severity.WARNING: "editwarn", urwid.Severity.ERROR: "editerr"},
                validation_focus_attr={urwid.Severity.WARNING: "editwarnf", urwid.Severity.ERROR: "editerrf"},
            ),
            "editbx",
            "editfc",
        ),
        blank,
        urwid.AttrMap(
            urwid.Edit(text_edit_cap6, text_completer=complete_colour),
            "editbx",
            "editfc",
        ),
        blank,
        urwid.AttrMap(ReadlineEdit(text_edit_cap7, text_edit_text7, undo_limit=50, kill_buffer=[]), "editbx", "editfc"),
        blank,
        urwid.Text(text_edit_alignments),
        urwid.AttrMap(urwid.Edit("", text_edit_left, align=urwid.LEFT), "editbx", "editfc"),
        urwid.AttrMap(urwid.Edit("", text_edit_center, align=urwid.CENTER), "editbx", "editfc"),
        urwid.AttrMap(urwid.Edit("", text_edit_right, align=urwid.RIGHT), "editbx", "editfc"),
        blank,
        urwid.AttrMap(urwid.IntEdit(text_intedit, 123), "editbx", "editfc"),
        blank,
        urwid.Padding(urwid.AttrMap(urwid.Edit(text_edit_padding, ""), "editbx", "editfc"), left=10, width=50),
        blank,
        blank,
        urwid.AttrMap(
            urwid.Columns(
                [
                    urwid.Divider("."),
                    urwid.Divider(","),
                    urwid.Divider("."),
                ]
            ),
            "bright",
        ),
        blank,
        urwid.Columns(
            [
                urwid.Padding(urwid.Text(text_columns1), left=2, right=0, min_width=20),
                urwid.Pile([urwid.Divider("~"), urwid.Text(text_columns2), urwid.Divider("_")]),
            ],
            3,
        ),
        blank,
        blank,
        urwid.Columns(
            [
                urwid.Text(text_col_columns),
                urwid.Columns(
                    [
                        urwid.Text(text_col_21),
                        urwid.Text(text_col_22),
                        urwid.Text(text_col_23),
                    ],
                    1,
                ),
            ],
            2,
        ),
        blank,
        urwid.Padding(urwid.Text(text_column_widths), left=2, right=2, min_width=20),
        blank,
        urwid.Columns(
            [
                urwid.AttrMap(urwid.Text(text_weight % 1), "reverse"),
                (urwid.WEIGHT, 2, urwid.Text(text_weight % 2)),
                (urwid.WEIGHT, 3, urwid.AttrMap(urwid.Text(text_weight % 3), "reverse")),
                (urwid.WEIGHT, 4, urwid.Text(text_weight % 4)),
                (urwid.WEIGHT, 5, urwid.AttrMap(urwid.Text(text_weight % 5), "reverse")),
                (urwid.WEIGHT, 6, urwid.Text(text_weight % 6)),
            ],
            0,
            min_width=8,
        ),
        blank,
        urwid.Columns(
            [
                (urwid.WEIGHT, 2, urwid.AttrMap(urwid.Text(text_weight % 2), "reverse")),
                (9, urwid.Text(text_fixed_9)),
                (urwid.WEIGHT, 3, urwid.AttrMap(urwid.Text(text_weight % 3), "reverse")),
                (14, urwid.Text(text_fixed_14)),
            ],
            0,
            min_width=8,
        ),
        blank,
        urwid.Columns(
            [
                urwid.AttrMap(urwid.Edit(text_edit_col_cap1, text_edit_col_text1, multiline=True), "editbx", "editfc"),
                urwid.Pile(
                    [
                        urwid.AttrMap(urwid.Edit(text_edit_col_cap2, text_edit_col_text2), "editbx", "editfc"),
                        blank,
                        urwid.AttrMap(urwid.Edit(text_edit_col_cap3, text_edit_col_text3), "editbx", "editfc"),
                    ],
                    select_navigation=True,
                ),
            ],
            1,
            select_navigation=True,
        ),
        blank,
        urwid.AttrMap(
            urwid.Columns(
                [
                    urwid.Divider("'"),
                    urwid.Divider('"'),
                    urwid.Divider("~"),
                    urwid.Divider('"'),
                    urwid.Divider("'"),
                ]
            ),
            "bright",
        ),
        blank,
        blank,
        urwid.Padding(urwid.Text(text_gridflow), left=2, right=2, min_width=20),
        blank,
        urwid.Padding(
            urwid.GridFlow(
                [urwid.AttrMap(urwid.Button(txt, button_press), "buttn", "buttnf") for txt in text_button_list],
                13,
                3,
                1,
                urwid.LEFT,
                select_navigation=True,
                unfocused_focus_attr={"buttn": "buttnl"},
            ),
            left=4,
            right=3,
            min_width=13,
        ),
        blank,
        urwid.Padding(
            check_box_grid,
            left=4,
            right=3,
            min_width=10,
        ),
        blank,
        urwid.Padding(
            urwid.GridFlow(
                [urwid.AttrMap(urwid.RadioButton(radio_button_group, txt), "buttn", "buttnf") for txt in text_rb_list],
                13,
                3,
                1,
                urwid.LEFT,
                select_navigation=True,
            ),
            left=4,
            right=3,
            min_width=13,
        ),
        blank,
        blank,
        urwid.Padding(urwid.Text(text_table), left=2, right=2, min_width=20),
        blank,
        urwid.Padding(
            urwid.Pile([table, urwid.AttrMap(show_sizes_box, "buttn", "buttnf")]),
            left=4,
            right=3,
            min_width=20,
        ),
        blank,
        urwid.Padding(urwid.Text(text_wide_table), left=2, right=2, min_width=20),
        blank,
        urwid.Padding(wide_table, left=4, right=3, min_width=20),
        blank,
        blank,
        urwid.Padding(urwid.Text(text_drop_down), left=2, right=2, min_width=20),
        blank,
        urwid.Padding(
            urwid.Columns(
                [
                    (7, urwid.Text(text_drop_down_cap1)),
                    (drop_down_width, urwid.AttrMap(drop_downs[0], "buttn", "buttnf")),
                ]
            ),
            left=4,
            right=3,
            min_width=20,
        ),
        urwid.Padding(
            urwid.Columns(
                [
                    (7, urwid.Text(text_drop_down_cap2)),
                    (drop_down_width, urwid.AttrMap(drop_downs[1], "buttn", "buttnf")),
                ]
            ),
            left=4,
            right=3,
            min_width=20,
        ),
        blank,
        urwid.Padding(drop_down_selected, left=4, right=3, min_width=20),
        blank,
        blank,
        urwid.Padding(urwid.Text(text_action_menu), left=2, right=2, min_width=20),
        blank,
        urwid.Padding(
            urwid.Columns(
                [
                    (action_menu.pack()[0], urwid.AttrMap(action_menu, "buttn", "buttnf")),
                    (view_menu.pack()[0], urwid.AttrMap(view_menu, "buttn", "buttnf")),
                ],
                dividechars=2,
            ),
            left=4,
            right=3,
            min_width=20,
        ),
        urwid.Padding(urwid.Columns([action_chosen, view_chosen], dividechars=2), left=4, right=3, min_width=20),
        blank,
        urwid.Padding(ContextMenuArea(context_menu), left=4, right=3, min_width=20),
        urwid.Padding(edit_chosen, left=4, right=3, min_width=20),
        blank,
        blank,
        urwid.Padding(urwid.Text(text_tabs), left=2, right=2, min_width=20),
        blank,
        urwid.Padding(
            urwid.Tabs(
                [
                    ("Overview", urwid.Text("Each tab has its own body; only the selected one is drawn.")),
                    ("Name", urwid.AttrMap(urwid.Edit("Name: "), "editbx", "editfc")),
                    ("Options", urwid.Pile([urwid.CheckBox("Verbose"), urwid.CheckBox("Dry run")])),
                ],
                bar_selectable=True,
                underline=(urwid.Tabs.Symbols.LINE_LIGHT, urwid.Tabs.Symbols.LINE_HEAVY),
                attr_map="tab",
                selected_map="tab selected",
                focus_map="buttnf",
            ),
            left=4,
            right=3,
            min_width=20,
        ),
        blank,
        blank,
        urwid.Padding(urwid.Text(text_listbox), left=2, right=2, min_width=20),
        blank,
        blank,
    ]

    header = urwid.AttrMap(urwid.Text(text_header), "header")
    # select_navigation lets TAB / SHIFT TAB visit every edit, button and check box in order
    listbox = urwid.ListBox(urwid.SimpleListWalker(listbox_content), select_navigation=True)
    scrollable = urwid.ScrollBar(
        listbox,
        trough_char=urwid.ScrollBar.Symbols.LITE_SHADE,
        end_markers=(urwid.ScrollBar.Symbols.ARROW_TRIANGLE_UP, urwid.ScrollBar.Symbols.ARROW_TRIANGLE_DOWN),
        scroll_by_focus=True,
    )
    frame: urwid.Frame[
        urwid.AttrMap[urwid.ScrollBar[urwid.ListBox[int]]],
        urwid.AttrMap[urwid.Text] | None,
        urwid.AttrMap[urwid.Text] | None,
    ] = urwid.Frame(
        urwid.AttrMap(scrollable, "body"),
        header=header,
    )

    palette: list[tuple[str, str, str] | tuple[str, str, str, str]] = [
        ("body", "black", "light gray", "standout"),
        ("reverse", "light gray", "black"),
        ("header", "white", "dark red", "bold"),
        ("important", "dark blue", "light gray", "standout,underline"),
        ("editfc", "white", "dark blue", "bold"),
        ("editbx", "light gray", "dark blue"),
        ("editcp", "black", "light gray", "standout"),
        ("edithint", "light cyan", "dark blue"),
        ("editwarn", "yellow", "dark blue"),
        ("editwarnf", "yellow", "dark blue", "bold"),
        ("editerr", "light red", "dark blue"),
        ("editerrf", "light red", "dark blue", "bold"),
        ("bright", "dark gray", "light gray", "bold,standout"),
        ("buttn", "black", "dark cyan"),
        ("buttnf", "white", "dark blue", "bold"),
        ("buttnl", "white", "dark cyan", "bold"),
        ("tab", "dark gray", "light gray"),
        ("tab selected", "dark blue", "light gray", "bold"),
    ]

    # use appropriate Screen class
    if urwid.display.web.is_web_request():
        screen = urwid.display.web.Screen()
    else:
        screen = urwid.display.raw.Screen()

    def unhandled(key: str | tuple[str, int, int, int]) -> None:
        if key == "f8":
            raise urwid.ExitMainLoop

    urwid.command_map.bind(Command.NEXT_TAB, "meta right")
    urwid.command_map.bind(Command.PREVIOUS_TAB, "meta left")
    # pop_ups=True adds the PopUpTarget that shows the open DropDown and ActionMenu lists.
    urwid.MainLoop(frame, palette, screen, unhandled_input=unhandled, pop_ups=True).run()


def check_port(text: str) -> urwid.ValidationMessage | str | None:
    """Return what is wrong with *text* as a TCP port number, or ``None`` for an empty or usable one."""
    if not text:
        return None
    if not text.isdecimal() or int(text) not in PORTS:
        return "not a port number"
    if int(text) in PRIVILEGED_PORTS:
        return urwid.ValidationMessage(urwid.Severity.WARNING, "a privileged port")
    return None


def complete_colour(text: str, pos: int) -> list[tuple[str, int]]:
    """Return the colours that start with the text before the cursor, none for an empty field."""
    prefix = text[:pos]
    return [(name, len(name)) for name in COLOURS if name.startswith(prefix)] if prefix else []


def setup() -> None:
    """Run the tour as a web request when applicable, otherwise as a standalone program."""
    urwid.display.web.set_preferences("Urwid Tour")
    # try to handle short web requests quickly
    if urwid.display.web.handle_short_request():
        return

    main()


if __name__ == "__main__" or urwid.display.web.is_web_request():
    setup()

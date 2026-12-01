from __future__ import annotations

import typing
import unittest
import unittest.mock

import urwid
from tests.widgets.tree.util import SelfRegisteringChild, SelfRegisteringParent

if typing.TYPE_CHECKING:
    from collections.abc import Hashable


class CollapsedBelowRootWidget(urwid.TreeWidget[typing.Any]):
    """Widget that starts collapsed on every node except the root."""

    def is_initially_expanded(self) -> bool:
        """Expand only the root."""
        depth: int = self.get_node().get_depth()
        return depth == 0


class CollapsedBelowRootParent(SelfRegisteringParent):
    """Parent rendered with a :class:`CollapsedBelowRootWidget`."""

    def load_widget(self) -> CollapsedBelowRootWidget:
        """Create the overriding widget."""
        return CollapsedBelowRootWidget(self)


class StyledParent(SelfRegisteringParent):
    """Parent rendered with the widget class given to :func:`build_styled_tree`."""

    widget_class: type[urwid.TreeWidget[typing.Any]] = urwid.TreeWidget

    def load_widget(self) -> urwid.TreeWidget[typing.Any]:
        """Create the widget of the tree's class."""
        return self.widget_class(self)


class StyledChild(SelfRegisteringChild):
    """Leaf rendered with the widget class given to :func:`build_styled_tree`."""

    widget_class: type[urwid.TreeWidget[typing.Any]] = urwid.TreeWidget

    def load_widget(self) -> urwid.TreeWidget[typing.Any]:
        """Create the widget of the tree's class."""
        return self.widget_class(self)


def build_styled_tree(widget_class: type[urwid.TreeWidget[typing.Any]]) -> StyledParent:
    """Build ``/`` holding ``1/`` (leaves ``1`` and ``2``) and ``2/`` (leaf ``1``), all drawn by *widget_class*."""
    nodes: list[StyledParent | StyledChild] = []

    def styled(node: StyledParent | StyledChild) -> StyledParent | StyledChild:
        nodes.append(node)
        return node

    root = styled(
        StyledParent(
            "root",
            key="/",
            children=(
                styled(
                    StyledParent(
                        "nested_1",
                        key="1/",
                        children=(styled(StyledChild(f"child_1{idx}", key=str(idx))) for idx in (1, 2)),
                    )
                ),
                styled(StyledParent("nested_2", key="2/", children=(styled(StyledChild("child_21", key="1")),))),
            ),
        )
    )
    for node in nodes:
        node.widget_class = widget_class
    return typing.cast("StyledParent", root)


class WideIconWidget(urwid.TreeWidget[typing.Any]):
    """Widget with three-column icons."""

    unexpanded_icon = urwid.SelectableIcon("[+]", 1)
    expanded_icon = urwid.SelectableIcon("[-]", 1)


class LeafIconWidget(urwid.TreeWidget[typing.Any]):
    """Widget giving leaves a blank icon."""

    leaf_icon = urwid.SelectableIcon(urwid.TreeWidget.Symbols.SPACE, 0)


class WideLeafIconWidget(urwid.TreeWidget[typing.Any]):
    """Widget whose leaf icon is wider than the expand and collapse icons."""

    leaf_icon = urwid.Text("( )")


class FlowIconWidget(urwid.TreeWidget[typing.Any]):
    """Widget whose icons have no fixed size."""

    unexpanded_icon = urwid.Divider("+")
    expanded_icon = urwid.Divider("-")


class TextIconEditWidget(urwid.TreeWidget[typing.Any]):
    """Widget with icons that are not selectable beside an editable text, which then has the focus."""

    unexpanded_icon = urwid.Text("+")
    expanded_icon = urwid.Text("-")

    def load_inner_widget(self) -> urwid.Edit:
        """Return an editable text."""
        return urwid.Edit("", "ab")


class OwnLayoutWidget(urwid.TreeWidget[typing.Any]):
    """Widget building its own layout, with the icon first in a plain :class:`urwid.Columns`."""

    def get_indented_widget(self) -> urwid.Padding[urwid.Text | urwid.Columns]:
        """Build the layout without the stock method."""
        widget: urwid.Text | urwid.Columns = self.get_inner_widget()
        if not self.is_leaf:
            icon = [self.unexpanded_icon, self.expanded_icon][self.expanded]
            widget = urwid.Columns([(1, icon), widget], dividechars=1)
        return urwid.Padding(widget, left=self.get_indent_cols())


class SkippedInitWidget(urwid.TreeWidget[typing.Any]):
    """Widget whose ``__init__`` sets the state itself instead of calling :meth:`urwid.TreeWidget.__init__`."""

    def __init__(self, node: urwid.TreeNode[typing.Any]) -> None:  # pylint: disable=super-init-not-called
        """Set the node, the leaf flag and the expanded flag, then build the stock layout."""
        self._node = node
        self._innerwidget = None
        self.is_leaf = not isinstance(node, urwid.ParentNode)
        self.expanded = True
        urwid.WidgetWrap.__init__(self, self.get_indented_widget())  # pylint: disable=non-parent-init-called


class LinesWidget(urwid.TreeWidget[typing.Any]):
    """Widget with connector lines."""

    connector_lines = True


class LinesTipWidget(LinesWidget):
    """Widget with connector lines that end in a tip, with display attributes for both."""

    line_tip = urwid.TreeWidget.Symbols.ARROW_TIP
    line_attr = "line"
    line_tip_attr = "tip"


class LinesLeafIconWidget(LinesWidget):
    """Widget with connector lines and a blank leaf icon."""

    leaf_icon = urwid.SelectableIcon(urwid.TreeWidget.Symbols.SPACE, 0)


class LinesWideIconWidget(WideIconWidget):
    """Widget with connector lines and three-column icons."""

    connector_lines = True


class LinesSkippedInitWidget(SkippedInitWidget):
    """Widget with connector lines whose ``__init__`` does not call :meth:`urwid.TreeWidget.__init__`."""

    connector_lines = True


class LinesOwnLayoutWidget(LinesWidget):
    """Widget placing the lines widget in a layout of its own, with a bracketed text."""

    def get_indented_widget(self) -> urwid.Padding[urwid.Text | urwid.Columns]:
        """Build the layout without the stock method, with the icon of a parent in columns after the lines."""
        widget: urwid.Text | urwid.Columns = urwid.Text(f"[{self.get_display_text()}]")
        if not self.is_leaf:
            icon = [self.unexpanded_icon, self.expanded_icon][self.expanded]
            widget = urwid.Columns([(1, icon), widget], dividechars=1)
        if (lines := self.get_lines_widget()) is not None:
            widget = urwid.Columns([(self.get_indent_cols(), lines), widget], box_columns=(0,))
        return urwid.Padding(widget)


class SpecParent(urwid.ParentNode):
    """Parent whose children are described by *spec*, loaded through :meth:`urwid.ParentNode.get_child_keys`.

    *spec* maps a child key to the spec of a parent child, or to None for a leaf.
    Its key list is one list object, returned by every load, so a test can change it in place.
    """

    widget_class: type[urwid.TreeWidget[typing.Any]] = LinesWidget

    def __init__(
        self,
        value: str,
        spec: dict[str, typing.Any],
        parent: SpecParent | None = None,
        key: Hashable = None,
    ) -> None:
        """Store *spec* and the key list taken from it."""
        super().__init__(value, parent=parent, key=key)
        self.spec = spec
        self.keys = list(spec)

    def load_child_keys(self) -> list[Hashable]:
        """Return the key list itself."""
        return self.keys

    def load_child_node(self, key: Hashable) -> urwid.TreeNode[typing.Any]:
        """Create the child that *spec* describes, with the parent's widget class."""
        if (child_spec := self.spec[key]) is not None:
            child: urwid.TreeNode[typing.Any] = SpecParent(f"node_{key}", child_spec, parent=self, key=key)
        else:
            child = SpecChild(f"leaf_{key}", parent=self, key=key)
        child.widget_class = self.widget_class  # type: ignore[attr-defined]
        return child

    def load_widget(self) -> urwid.TreeWidget[typing.Any]:
        """Create the widget of the tree's class."""
        return self.widget_class(self)


class SpecChild(urwid.TreeNode[typing.Any]):
    """Leaf of a :class:`SpecParent` tree."""

    widget_class: type[urwid.TreeWidget[typing.Any]] = LinesWidget

    def load_widget(self) -> urwid.TreeWidget[typing.Any]:
        """Create the widget of the tree's class."""
        return self.widget_class(self)


class TestTreeWidget(unittest.TestCase):
    def setUp(self) -> None:
        self.root = SelfRegisteringParent(
            "root",
            key="/",
            children=(
                SelfRegisteringParent(
                    f"nested_{idx}",
                    key=f"{idx}/",
                    children=(SelfRegisteringChild(f"child_{idx}{cidx}", key=str(cidx)) for cidx in range(1, 3)),
                )
                for idx in range(1, 3)
            ),
        )

    def test_leaf_widget(self):
        widget = self.root.get_child_node("1/").get_child_node("1").get_widget()

        self.assertTrue(widget.is_leaf)
        self.assertFalse(widget.selectable())
        self.assertIsNone(widget.first_child())
        self.assertIsNone(widget.last_child())
        self.assertEqual(6, widget.get_indent_cols())
        self.assertIsNone(widget.leaf_icon)
        self.assertEqual(("      1: child_11   ",), widget.render((20,)).decoded_text)

    def test_leaf_ignores_input(self):
        """A leaf, with or without a leaf icon, passes keys on and ignores clicks."""
        for widget_class in (urwid.TreeWidget, LeafIconWidget):
            with self.subTest(widget_class=widget_class.__name__):
                widget = build_styled_tree(widget_class).get_child_node("1/").get_child_node("1").get_widget()

                self.assertEqual("+", widget.keypress((20,), "+"))
                self.assertEqual("-", widget.keypress((20,), "-"))
                self.assertFalse(widget.mouse_event((20,), "mouse press", 1, 6, 0, True))

    def test_parent_widget(self):
        widget = self.root.get_widget()

        self.assertFalse(widget.is_leaf)
        self.assertTrue(widget.selectable())
        self.assertTrue(widget.expanded)
        self.assertEqual(0, widget.get_indent_cols())
        self.assertEqual("/: root", widget.get_display_text())

    def test_inner_widget_is_cached(self):
        widget = self.root.get_widget()
        inner = widget.get_inner_widget()

        self.assertIs(inner, widget.get_inner_widget())
        self.assertEqual("/: root", inner.text)

    def test_parent_without_children(self):
        widget = SelfRegisteringParent("empty", key="empty").get_widget()

        self.assertFalse(widget.is_leaf)
        self.assertTrue(widget.expanded)
        self.assertIsNone(widget.first_child())
        self.assertIsNone(widget.last_child())

    def test_children_of_collapsed_widget(self):
        widget = self.root.get_widget()
        widget.expanded = False
        widget.update_expanded_icon()

        self.assertIsNone(widget.first_child())
        self.assertIsNone(widget.last_child())
        self.assertEqual(("+ /: root           ",), widget.render((20,)).decoded_text)

    def test_first_and_last_child(self):
        widget = self.root.get_widget()
        nested_1 = self.root.get_child_node("1/")
        deepest = self.root.get_child_node("2/").get_child_node("2")

        self.assertIs(nested_1.get_widget(), widget.first_child())
        self.assertIs(deepest.get_widget(), widget.last_child())

    def test_mouse_event_toggles_expanded(self):
        widget = self.root.get_child_node("1/").get_widget()

        self.assertTrue(widget.mouse_event((20,), "mouse press", 1, 3, 0, True))
        self.assertFalse(widget.expanded)
        self.assertEqual(("   + 1/: nested_1   ",), widget.render((20,)).decoded_text)

        self.assertTrue(widget.mouse_event((20,), "mouse press", 1, 3, 0, True))
        self.assertTrue(widget.expanded)
        self.assertEqual(("   - 1/: nested_1   ",), widget.render((20,)).decoded_text)

    def test_expand_collapse_and_toggle(self) -> None:
        """Each state change updates both the flag and the icon."""
        widget = self.root.get_child_node("1/").get_widget()
        cases = (
            (widget.collapse, False, "+"),
            (widget.expand, True, "-"),
            (widget.toggle_expanded, False, "+"),
            (widget.toggle_expanded, True, "-"),
        )
        for change, expanded, icon in cases:
            with self.subTest(change=change.__name__, expanded=expanded):
                change()

                self.assertEqual(expanded, widget.expanded)
                self.assertEqual((f"   {icon} 1/: nested_1   ",), widget.render((20,)).decoded_text)

    def test_expand_collapse_and_toggle_ignore_leaf(self) -> None:
        """A leaf keeps its state and its text, as it does for the expand and collapse keys."""
        for widget_class, text in (
            (urwid.TreeWidget, "      1: child_11   "),
            (LeafIconWidget, "        1: child_11 "),
        ):
            widget = build_styled_tree(widget_class).get_child_node("1/").get_child_node("1").get_widget()
            for change in (widget.collapse, widget.expand, widget.toggle_expanded):
                with self.subTest(widget_class=widget_class.__name__, change=change.__name__):
                    change()

                    self.assertTrue(widget.expanded)
                    self.assertEqual((text,), widget.render((20,)).decoded_text)

    def test_is_initially_expanded_override(self) -> None:
        """A subclass decides the starting state of each node."""
        root = CollapsedBelowRootParent(
            "root",
            key="/",
            children=(
                CollapsedBelowRootParent("nested", key="1/", children=(SelfRegisteringChild("child", key="1"),)),
            ),
        )
        size = (20, 3)

        self.assertTrue(root.get_widget().expanded)
        self.assertFalse(root.get_child_node("1/").get_widget().expanded)
        self.assertEqual(
            (
                "- /: root           ",
                "   + 1/: nested     ",
                "                    ",
            ),
            urwid.TreeListBox(urwid.TreeWalker(root)).render(size).decoded_text,
        )

    def test_mouse_event_ignored(self):
        widget = self.root.get_child_node("1/").get_widget()

        self.assertFalse(widget.mouse_event((20,), "mouse release", 1, 3, 0, True))
        self.assertFalse(widget.mouse_event((20,), "mouse press", 3, 3, 0, True))
        self.assertFalse(widget.mouse_event((20,), "mouse press", 1, 10, 0, True))
        self.assertTrue(widget.expanded)

    def test_inorder_traversal(self):
        keys = []
        widget = self.root.get_widget()
        while widget is not None:
            keys.append(widget.get_node().get_key())
            widget = widget.next_inorder()

        self.assertEqual(["/", "1/", "1", "2", "2/", "1", "2"], keys)

        backwards = []
        widget = self.root.get_child_node("2/").get_child_node("2").get_widget()
        while widget is not None:
            backwards.append(widget.get_node().get_key())
            widget = widget.prev_inorder()

        self.assertEqual(["2", "1", "2/", "2", "1", "1/", "/"], backwards)

    def test_next_inorder_skips_collapsed_children(self):
        widget = self.root.get_child_node("1/").get_widget()
        widget.expanded = False

        next_widget = widget.next_inorder()
        self.assertIsNotNone(next_widget)
        self.assertEqual("2/", next_widget.get_node().get_key())

    def test_next_inorder_inconsistent_depth(self):
        broken = SelfRegisteringChild("broken", parent=self.root, key="broken", depth=5)

        with self.assertRaises(ValueError):
            broken.get_widget().next_inorder()


class TestTreeWidgetIcons(unittest.TestCase):
    """Icon symbols, icons wider than one column, and where a click on the icon lands."""

    def test_symbols(self) -> None:
        """The symbols are reachable from the widget class, and the default icons use them."""
        self.assertIs(urwid.widget.treetools.TreeSymbols, urwid.TreeWidget.Symbols)
        self.assertEqual("+", urwid.TreeWidget.unexpanded_icon.text)
        self.assertEqual("-", urwid.TreeWidget.expanded_icon.text)

    def test_default_layout_renders_as_plain_columns(self) -> None:
        """The stock icon columns draw a one-column icon exactly as :class:`urwid.Columns` does, at every width."""
        widget = build_styled_tree(urwid.TreeWidget).get_child_node("1/").get_widget()
        plain = urwid.Padding(
            urwid.Columns([(1, urwid.TreeWidget.expanded_icon), urwid.Text("1/: nested_1")], dividechars=1),
            left=3,
        )
        for maxcol in range(1, 10):
            with self.subTest(maxcol=maxcol):
                self.assertEqual(
                    plain.render((maxcol,), focus=True).decoded_text,
                    widget.render((maxcol,), focus=True).decoded_text,
                )
                self.assertEqual(plain.rows((maxcol,), True), widget.rows((maxcol,), True))
                self.assertEqual(plain.get_cursor_coords((maxcol,)), widget.get_cursor_coords((maxcol,)))

    def test_icon_columns_width_policy(self) -> None:
        """The text is dropped before the icon, and the icon only when it does not fit on its own."""
        columns = urwid.widget.treetools._IconColumns(  # pylint: disable=protected-access
            [(3, urwid.SelectableIcon("[+]", 1)), urwid.Text("text")],
            dividechars=1,
        )
        cases = ((1, [0, 1]), (2, [0, 2]), (3, [3, 0]), (4, [3, 0]), (5, [3, 1]), (8, [3, 4]))
        for maxcol, widths in cases:
            with self.subTest(maxcol=maxcol):
                self.assertEqual(widths, columns.column_widths((maxcol,)))

    def test_wide_icon(self) -> None:
        """A three-column icon shifts the text, and a click on any of its columns toggles."""
        widget = build_styled_tree(WideIconWidget).get_child_node("1/").get_widget()

        self.assertEqual(("   [-] 1/: nested_1 ",), widget.render((20,)).decoded_text)
        widget.collapse()
        self.assertEqual(("   [+] 1/: nested_1 ",), widget.render((20,)).decoded_text)
        for col in (3, 4, 5):
            with self.subTest(col=col):
                self.assertTrue(widget.mouse_event((20,), "mouse press", 1, col, 0, True))
        self.assertFalse(widget.mouse_event((20,), "mouse press", 1, 6, 0, True))
        self.assertFalse(widget.mouse_event((20,), "mouse press", 1, 2, 0, True))
        self.assertTrue(widget.expanded)

    def test_wide_icon_on_narrow_row(self) -> None:
        """A row narrower than the icon shows the text, and a click there is not on the icon."""
        widget = build_styled_tree(WideIconWidget).get_child_node("1/").get_widget()

        self.assertEqual(("   [-]",), widget.render((6,)).decoded_text)
        self.assertEqual(("   [-] ",), widget.render((7,)).decoded_text)
        self.assertEqual(tuple(f"   {char}" for char in "1/:nested_1"), widget.render((4,)).decoded_text)
        self.assertFalse(widget.mouse_event((4,), "mouse press", 1, 3, 0, True))
        self.assertTrue(widget.mouse_event((6,), "mouse press", 1, 5, 0, True))
        self.assertFalse(widget.expanded)

    def test_icons_without_fixed_size(self) -> None:
        """Icons that cannot be packed to a fixed size get a one-column icon column."""
        widget = build_styled_tree(FlowIconWidget).get_child_node("1/").get_widget()

        self.assertEqual(("   - 1/: nested_1   ",), widget.render((20,)).decoded_text)
        widget.collapse()
        self.assertEqual(("   + 1/: nested_1   ",), widget.render((20,)).decoded_text)

    def test_text_in_focus_on_narrow_row(self) -> None:
        """A focused text beside icons that are not selectable keeps the row, the cursor and the keys."""
        widget = build_styled_tree(TextIconEditWidget).get_child_node("1/").get_widget()

        self.assertEqual(("   ab",), widget.render((5,), focus=True).decoded_text)
        self.assertEqual((4, 0), widget.get_cursor_coords((5,)))
        self.assertIsNone(widget.keypress((5,), "z"))

    def test_mouse_on_decorated_layout(self) -> None:
        """A click toggles after the layout is wrapped in an :class:`urwid.AttrMap`, as ``examples/browse.py`` does."""
        widget = build_styled_tree(urwid.TreeWidget).get_child_node("1/").get_widget()
        widget._w = urwid.AttrMap(widget._w, None, "focus")  # pylint: disable=protected-access

        self.assertTrue(widget.mouse_event((20,), "mouse press", 1, 3, 0, True))
        self.assertFalse(widget.expanded)
        self.assertEqual(("   + 1/: nested_1   ",), widget.render((20,)).decoded_text)

    def test_own_layout(self) -> None:
        """A layout built without the stock method keeps the one-column icon right after the indent."""
        widget = build_styled_tree(OwnLayoutWidget).get_child_node("1/").get_widget()

        self.assertFalse(widget.mouse_event((20,), "mouse press", 1, 4, 0, True))
        self.assertTrue(widget.mouse_event((20,), "mouse press", 1, 3, 0, True))
        self.assertFalse(widget.expanded)
        self.assertEqual(("   + 1/: nested_1   ",), widget.render((20,)).decoded_text)

    def test_skipped_init(self) -> None:
        """A widget that sets its state itself and calls the stock layout method renders and toggles."""
        widget = build_styled_tree(SkippedInitWidget).get_child_node("1/").get_widget()

        self.assertEqual(("   - 1/: nested_1   ",), widget.render((20,)).decoded_text)
        self.assertTrue(widget.mouse_event((20,), "mouse press", 1, 3, 0, True))
        self.assertEqual(("   + 1/: nested_1   ",), widget.render((20,)).decoded_text)


class TestTreeWidgetLeafIcon(unittest.TestCase):
    """An icon column for leaves, so their text lines up with the text of a parent."""

    def test_leaf_text_lines_up_with_parent_text(self) -> None:
        """A leaf and a parent at the same depth start their text in the same column."""
        root = StyledParent(
            "root",
            key="/",
            children=(
                StyledParent("nested", key="1/", children=(StyledChild("child", key="1"),)),
                StyledChild("leaf", key="2"),
            ),
        )
        for node in (root, root.get_child_node("1/"), root.get_child_node("1/").get_child_node("1")):
            node.widget_class = LeafIconWidget
        root.get_child_node("2").widget_class = LeafIconWidget

        self.assertEqual(
            (
                "- /: root        ",
                "   - 1/: nested  ",
                "        1: child ",
                "     2: leaf     ",
            ),
            urwid.TreeListBox(urwid.TreeWalker(root)).render((17, 4)).decoded_text,
        )

    def test_leaf_layout_renders_as_plain_columns(self) -> None:
        """A one-column leaf icon draws as :class:`urwid.Columns` would draw it, at every width."""
        widget = build_styled_tree(LeafIconWidget).get_child_node("1/").get_child_node("1").get_widget()
        plain = urwid.Padding(
            urwid.Columns([(1, LeafIconWidget.leaf_icon), urwid.Text("1: child_11")], dividechars=1),
            left=6,
        )
        for maxcol in range(1, 12):
            with self.subTest(maxcol=maxcol):
                self.assertEqual(
                    plain.render((maxcol,), focus=True).decoded_text,
                    widget.render((maxcol,), focus=True).decoded_text,
                )
                self.assertEqual(plain.rows((maxcol,), True), widget.rows((maxcol,), True))
                self.assertEqual(plain.get_cursor_coords((maxcol,)), widget.get_cursor_coords((maxcol,)))

    def test_leaf_icon_widens_icon_column(self) -> None:
        """A leaf icon wider than the other icons widens the icon column of every node."""
        root = build_styled_tree(WideLeafIconWidget)

        self.assertEqual(("   -   1/: nested_1  ",), root.get_child_node("1/").get_widget().render((21,)).decoded_text)
        self.assertEqual(
            ("      ( ) 1: child_11",),
            root.get_child_node("1/").get_child_node("1").get_widget().render((21,)).decoded_text,
        )

    def test_leaf_icon_is_decoration(self) -> None:
        """A leaf with an icon is not selectable, and updating the icon keeps the leaf icon."""
        widget = build_styled_tree(LeafIconWidget).get_child_node("1/").get_child_node("1").get_widget()
        widget.update_expanded_icon()

        self.assertFalse(widget.selectable())
        self.assertEqual(("        1: child_11 ",), widget.render((20,)).decoded_text)

    def test_wide_leaf_icon_on_narrow_row(self) -> None:
        """A row with room for the leaf icon alone shows the icon, and a row with less room shows the text."""
        widget = build_styled_tree(WideLeafIconWidget).get_child_node("1/").get_child_node("1").get_widget()

        self.assertEqual(("      ( )",), widget.render((9,)).decoded_text)
        self.assertEqual(("      1:", "      ch", "      il", "      d_", "      11"), widget.render((8,)).decoded_text)


class TestTreeWidgetLines(unittest.TestCase):
    """Connector lines in the indentation, drawn with the glyphs and attributes of the widget class."""

    def test_lines(self) -> None:
        """A tee joins a node with a next sibling, a corner the last child, and a bar passes a sibling below."""
        listbox = urwid.TreeListBox(urwid.TreeWalker(build_styled_tree(LinesWidget)))

        self.assertEqual(
            (
                "- /: root           ",
                "├──- 1/: nested_1   ",
                "│  ├──1: child_11   ",
                "│  └──2: child_12   ",
                "└──- 2/: nested_2   ",
                "   └──1: child_21   ",
            ),
            listbox.render((20, 6)).decoded_text,
        )

    def test_indent_cols(self) -> None:
        """The connector fills its level of the indentation, and an indentation of 0 has no lines."""
        cases = (
            (1, ("- /: root   ", "├- 1/: neste", "│├1: child_1", "│└2: child_1", "└- 2/: neste", " └1: child_2")),
            (2, ("- /: root   ", "├─- 1/: nest", "│ ├─1: child", "│ └─2: child", "└─- 2/: nest", "  └─1: child")),
            (0, ("- /: root   ", "- 1/: nested", "1: child_11 ", "2: child_12 ", "- 2/: nested", "1: child_21 ")),
        )
        for indent_cols, rows in cases:
            with self.subTest(indent_cols=indent_cols):
                widget_class = type("IndentWidget", (LinesWidget,), {"indent_cols": indent_cols})
                listbox = urwid.TreeListBox(urwid.TreeWalker(build_styled_tree(widget_class)))
                self.assertEqual(
                    rows,
                    tuple(row[:12] for row in listbox.render((20, 6)).decoded_text),
                )

    def test_leaf_icon(self) -> None:
        """The connector of a leaf ends at its icon."""
        listbox = urwid.TreeListBox(urwid.TreeWalker(build_styled_tree(LinesLeafIconWidget)))

        self.assertEqual(
            ("│  ├──  1: child_11 ", "│  └──  2: child_12 "),
            listbox.render((20, 6)).decoded_text[2:4],
        )

    def test_tip_and_attributes(self) -> None:
        """The tip ends the connector, with its own display attribute."""
        widget = build_styled_tree(LinesTipWidget).get_child_node("1/").get_widget()
        canvas = widget.render((20,))

        self.assertEqual(("├─➤- 1/: nested_1   ",), canvas.decoded_text)
        self.assertEqual(
            [("line", "├─"), ("tip", "➤")],
            [(attr, text.decode()) for attr, _cs, text in next(iter(canvas.content()))[:2]],
        )

    def test_rows_below_the_first(self) -> None:
        """A node drawn on several rows continues the bars of its level, and of the levels above it."""
        root = build_styled_tree(LinesWidget)

        self.assertEqual(
            ("├──- 1/:", "│    nes", "│    ted", "│    _1 "),
            root.get_child_node("1/").get_widget().render((8,)).decoded_text,
        )
        self.assertEqual(
            ("   └──1:", "      ch"),
            root.get_child_node("2/").get_child_node("1").get_widget().render((8,)).decoded_text[:2],
        )

    def test_wide_glyph_raises(self) -> None:
        """A glyph wider than one column raises, naming the attribute."""
        for name in ("line_vertical", "line_tee", "line_corner", "line_horizontal", "line_tip"):
            with self.subTest(name=name):
                widget_class = type("WideGlyphWidget", (LinesWidget,), {name: "\N{CJK UNIFIED IDEOGRAPH-4E00}"})
                with self.assertRaisesRegex(urwid.widget.treetools.TreeWidgetError, name):
                    build_styled_tree(widget_class).get_child_node("1/").get_widget()

    def test_toggle_keeps_lines(self) -> None:
        """Keys and a click on every cell of a wide icon switch the icon and leave the lines as they are."""
        widget = build_styled_tree(LinesWideIconWidget).get_child_node("1/").get_widget()

        self.assertIsNone(widget.keypress((20,), "-"))
        self.assertEqual(("├──[+] 1/: nested_1 ",), widget.render((20,)).decoded_text)
        self.assertIsNone(widget.keypress((20,), "+"))
        self.assertEqual(("├──[-] 1/: nested_1 ",), widget.render((20,)).decoded_text)
        for col, icon in ((3, "+"), (4, "-"), (5, "+")):
            with self.subTest(col=col):
                self.assertTrue(widget.mouse_event((20,), "mouse press", 1, col, 0, True))
                self.assertEqual((f"├──[{icon}] 1/: nested_1 ",), widget.render((20,)).decoded_text)
        self.assertFalse(widget.mouse_event((20,), "mouse press", 1, 0, 0, True))

    def test_narrow_row(self) -> None:
        """A row without room for the indentation and one more column drops the lines, and the icon moves left."""
        widget = build_styled_tree(LinesWideIconWidget).get_child_node("1/").get_widget()

        self.assertEqual(("├──[-]",), widget.render((6,)).decoded_text)
        self.assertEqual(("├──1/", "│  : ", "│  ne"), widget.render((5,)).decoded_text[:3])
        self.assertEqual(("[-]",), widget.render((3,)).decoded_text)
        self.assertFalse(widget.mouse_event((5,), "mouse press", 1, 3, 0, True))
        self.assertTrue(widget.mouse_event((3,), "mouse press", 1, 0, 0, True))
        self.assertEqual(("[+]",), widget.render((3,)).decoded_text)

        leaf = build_styled_tree(LinesLeafIconWidget).get_child_node("1/").get_child_node("1").get_widget()
        self.assertEqual(("  1: c", "  hild", "  _11 "), leaf.render((6,)).decoded_text)

    def test_non_utf8_terminal(self) -> None:
        """The light glyphs are drawn with DEC special graphics, the others with the ASCII fallbacks or ``?``."""
        heavy = type("HeavyWidget", (LinesWidget,), {"line_tee": urwid.TreeWidget.Symbols.HEAVY_TEE})
        old_fallbacks = urwid.get_ascii_fallbacks()
        self.addCleanup(urwid.set_ascii_fallbacks, old_fallbacks)
        rows = {}
        with urwid.util.set_temporary_encoding("ascii"):
            for label, widget_class in (("light", LinesWidget), ("heavy", heavy), ("fallback", heavy)):
                if label == "fallback":
                    urwid.set_ascii_fallbacks({urwid.TreeWidget.Symbols.HEAVY_TEE: "+"})
                canvas = build_styled_tree(widget_class).get_child_node("1/").get_widget().render((20,))
                rows[label] = [(cs, text) for _attr, cs, text in next(iter(canvas.content()))[:2]]

        self.assertEqual([("0", b"tqq"), (None, b"-")], rows["light"])
        self.assertEqual([(None, b"?"), ("0", b"qq")], rows["heavy"])
        self.assertEqual([(None, b"+"), ("0", b"qq")], rows["fallback"])

    def test_reload_redraws_lines(self) -> None:
        """A change of the last child redraws the lines of the old and the new last child, under a kept canvas."""

        def append_in_place(root: SpecParent) -> None:
            root.spec["c"] = None
            root.keys.append("c")
            root.get_child_keys(reload=True)

        def pop_in_place(root: SpecParent) -> None:
            root.keys.pop()
            root.get_child_keys(reload=True)

        def append_and_clear(root: SpecParent) -> None:
            root.spec["c"] = None
            root.keys.append("c")
            root._child_keys = None  # pylint: disable=protected-access
            root.get_child_keys()

        cases = (
            (append_in_place, ("├──- a: node_a  ", "│  ├──x: leaf_x ", "│  └──y: leaf_y ", "├──b: leaf_b    ")),
            (pop_in_place, ("└──- a: node_a  ", "   ├──x: leaf_x ", "   └──y: leaf_y ", "                ")),
            (append_and_clear, ("├──- a: node_a  ", "│  ├──x: leaf_x ", "│  └──y: leaf_y ", "├──b: leaf_b    ")),
        )
        for change, rows in cases:
            with self.subTest(change=change.__name__):
                root = SpecParent("root", {"a": {"x": None, "y": None}, "b": None}, key="/")
                listbox = urwid.TreeListBox(urwid.TreeWalker(root))
                kept = listbox.render((16, 5))
                change(root)

                self.assertEqual("└──b: leaf_b    ", kept.decoded_text[4])
                self.assertEqual(rows, listbox.render((16, 5)).decoded_text[1:])

    def test_default_does_no_walk(self) -> None:
        """Without connector lines, a reload looks at no child for lines to redraw."""
        root = SpecParent("root", {"a": {"x": None}, "b": None}, key="/")
        root.widget_class = urwid.TreeWidget
        urwid.TreeListBox(urwid.TreeWalker(root)).render((16, 4))
        with unittest.mock.patch.object(urwid.ParentNode, "_invalidate_lines") as invalidate:
            root.spec["c"] = None
            root.keys.append("c")
            root.get_child_keys(reload=True)

        invalidate.assert_not_called()

    def test_get_lines_widget(self) -> None:
        """The lines widget is created once, and a layout of a subclass's own places it and sees it redrawn."""
        root = SpecParent("root", {"a": None, "b": None}, key="/")
        root.widget_class = LinesOwnLayoutWidget
        listbox = urwid.TreeListBox(urwid.TreeWalker(root))
        widget = root.get_child_node("a").get_widget()
        kept = listbox.render((16, 3))

        self.assertIs(widget.get_lines_widget(), widget.get_lines_widget())
        self.assertIsNone(root.get_widget().get_lines_widget())
        self.assertIsNone(build_styled_tree(urwid.TreeWidget).get_child_node("1/").get_widget().get_lines_widget())
        self.assertEqual(("- [/: root]     ", "├──[a: leaf_a]  ", "└──[b: leaf_b]  "), kept.decoded_text)
        root.keys.pop()
        root.get_child_keys(reload=True)
        self.assertEqual("└──[a: leaf_a]  ", listbox.render((16, 3)).decoded_text[1])

        parent = build_styled_tree(LinesOwnLayoutWidget).get_child_node("1/").get_widget()
        parent.collapse()
        self.assertEqual(("├──+ [1/: nested_1]   ",), parent.render((22,)).decoded_text)

    def test_skipped_init(self) -> None:
        """A widget that sets its state itself and calls the stock layout method draws lines and toggles."""
        root = build_styled_tree(LinesSkippedInitWidget)
        widget = root.get_child_node("1/").get_widget()

        self.assertEqual(("├──- 1/: nested_1   ",), widget.render((20,)).decoded_text)
        self.assertTrue(widget.mouse_event((20,), "mouse press", 1, 3, 0, True))
        self.assertEqual(("├──+ 1/: nested_1   ",), widget.render((20,)).decoded_text)
        self.assertEqual(
            ("│  └──2: child_12   ",),
            root.get_child_node("1/").get_child_node("2").get_widget().render((20,)).decoded_text,
        )

    def test_decorated_layout_mouse(self) -> None:
        """A click toggles after the layout is wrapped in an :class:`urwid.AttrMap`, as ``examples/browse.py`` does."""
        widget = build_styled_tree(LinesWidget).get_child_node("1/").get_widget()
        widget._w = urwid.AttrMap(widget._w, None, "focus")

        self.assertTrue(widget.mouse_event((20,), "mouse press", 1, 3, 0, True))
        self.assertEqual(("├──+ 1/: nested_1   ",), widget.render((20,)).decoded_text)

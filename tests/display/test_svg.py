from __future__ import annotations

import re
import typing
import unittest
import xml.etree.ElementTree as ET

import urwid
from urwid.canvas import CompositeCanvas, TextCanvas
from urwid.display import _svg_shapes, escape
from urwid.display._svg import canvas_to_svg
from urwid.display.common import AttrSpec

if typing.TYPE_CHECKING:
    from urwid.canvas import Canvas

SVG = "{http://www.w3.org/2000/svg}"


def render(canvas: Canvas, **kwargs: typing.Any) -> ET.Element:
    """Return the root element of the SVG of *canvas*, with cells of 10 by 20."""
    return ET.fromstring(canvas_to_svg(canvas, cell_width=10, cell_height=20, **kwargs))


def text_canvas(markup: typing.Any, width: int) -> Canvas:
    """Return the canvas of a Text widget of *markup*, *width* columns wide."""
    return urwid.Text(markup).render((width,))


def texts(root: ET.Element) -> list[tuple[str, str, str | None]]:
    """Return the text, the x and the textLength of every text element."""
    return [
        (element.text or "", element.get("x", ""), element.get("textLength")) for element in root.iter(f"{SVG}text")
    ]


def rects(data: str) -> list[tuple[float, float, float, float]]:
    """Return the rectangles of path commands written as ``M x y h w v h h -w z``, as (left, top, right, bottom)."""
    found = []
    for x, y, w, h in re.findall(r"M(-?[\d.]+) (-?[\d.]+)h(-?[\d.]+)v(-?[\d.]+)h-?[\d.]+z", data):
        left, top = float(x), float(y)
        found.append((left, top, left + float(w), top + float(h)))
    return found


class CanvasToSvgTest(unittest.TestCase):
    def test_document(self) -> None:
        """The document is as large as the canvas, in cells, and is filled with the default background."""
        root = render(text_canvas("hi", 3))

        self.assertEqual(("30", "20", "0 0 30 20"), (root.get("width"), root.get("height"), root.get("viewBox")))
        background = root.find(f"{SVG}rect")
        assert background is not None
        self.assertEqual("#e5e5e5", background.get("fill"))

    def test_ascii_shares_a_text_fixed_to_its_cells(self) -> None:
        """Printable ASCII next to each other is one text whose length is its cells; the spaces at its ends go."""
        root = render(text_canvas("  ab c  ", 8))

        self.assertEqual([("ab c", "20", "40")], texts(root))

    def test_other_characters_take_their_own_cells(self) -> None:
        """A wide character takes two cells; a cluster of several code points is placed without a length."""
        root = render(text_canvas("a世é̃b", 6))

        self.assertEqual(
            [("a", "0", "10"), ("世", "10", "20"), ("é̃", "30", None), ("b", "40", "10")],
            texts(root),
        )

    def test_text_is_escaped_and_controls_replaced(self) -> None:
        """XML's special characters are escaped, and the controls are drawn as ``?``."""
        canvas = TextCanvas([b"<&\x01\x7f"], maxcol=4)

        svg = canvas_to_svg(canvas)

        self.assertIn(">&lt;&amp;??</text>", svg)
        ET.fromstring(svg)

    def test_every_line_reaches_the_edges_of_its_arms(self) -> None:
        """Every arm of a straight line character fills its cell up to the edge, so lines of next cells join."""
        for char, arms in _svg_shapes._ARMS.items():
            with self.subTest(char=f"U+{ord(char):04X}"):
                commands = _svg_shapes.filled(char, 0, 0, 10, 20)
                assert commands is not None
                boxes = rects(commands)
                up, right, down, left = arms
                self.assertEqual(bool(up), any(top == 0 for _, top, _, _ in boxes))
                self.assertEqual(bool(right), any(r == 10 for _, _, r, _ in boxes))
                self.assertEqual(bool(down), any(bottom == 20 for _, _, _, bottom in boxes))
                self.assertEqual(bool(left), any(x == 0 for x, _, _, _ in boxes))
                # the arms meet: the union of the rectangles is one piece
                self.assertTrue(_connected(boxes))

    def test_double_lines(self) -> None:
        """A double line is two strokes across the cell, and a crossing of two double lines leaves them apart."""
        # the strokes sit either side of row 9, where a single horizontal line of the same cell runs
        self.assertEqual([(0, 8, 10, 9), (0, 10, 10, 11)], rects(_svg_shapes.filled("═", 0, 0, 10, 20) or ""))
        # the double crossing is four corners that do not touch, as the strokes of two double lines turn away
        self.assertEqual(4, _pieces(rects(_svg_shapes.filled("╬", 0, 0, 10, 20) or "")))

    def test_blocks_and_shades(self) -> None:
        """A block fills its part of the cell, and a shade fills it all with a part of its opacity."""
        self.assertEqual([(0, 10, 10, 20)], rects(_svg_shapes.filled("▄", 0, 0, 10, 20) or ""))
        self.assertEqual([(0, 0, 5, 20)], rects(_svg_shapes.filled("▌", 0, 0, 10, 20) or ""))
        shade = ET.fromstring(_svg_shapes.shape("▒", 0, 0, 10, 20, "#123456"))
        self.assertEqual(("#123456", "0.5"), (shade.get("fill"), shade.get("fill-opacity")))

    def test_quadrants(self) -> None:
        """Each quadrant character fills the quarters of the cell its name gives."""
        # the quarters by their middle points in a 10 by 20 cell: upper left, upper right, lower left, lower right
        middles = {"UL": (2.5, 5), "UR": (7.5, 5), "LL": (2.5, 15), "LR": (7.5, 15)}
        quadrants = {
            "\u2596": {"LL"},
            "\u2597": {"LR"},
            "\u2598": {"UL"},
            "\u2599": {"UL", "LL", "LR"},
            "\u259a": {"UL", "LR"},
            "\u259b": {"UL", "UR", "LL"},
            "\u259c": {"UL", "UR", "LR"},
            "\u259d": {"UR"},
            "\u259e": {"UR", "LL"},
            "\u259f": {"UR", "LL", "LR"},
        }
        for char, expected in quadrants.items():
            with self.subTest(char=f"U+{ord(char):04X}"):
                boxes = rects(_svg_shapes.filled(char, 0, 0, 10, 20) or "")
                filled = {
                    name
                    for name, (x, y) in middles.items()
                    if any(x1 <= x <= x2 and y1 <= y <= y2 for x1, y1, x2, y2 in boxes)
                }
                self.assertEqual(expected, filled)

    def test_rounded_corner_and_diagonal(self) -> None:
        """A rounded corner runs from the middle of one edge to the middle of the other; a diagonal joins corners.

        The corner is centred on the straight light lines it meets, which fill column 4 and row 9.
        """
        corner = ET.fromstring(_svg_shapes.shape("╭", 0, 0, 10, 20, "#000000"))
        self.assertEqual("M4.5 20V14.5A5 5 0 0 1 9.5 9.5H10", corner.get("d"))
        diagonal = ET.fromstring(_svg_shapes.shape("╱", 0, 0, 10, 20, "#000000"))
        self.assertEqual("M0 20L10 0", diagonal.get("d"))

    def test_box_characters_are_shapes_not_text(self) -> None:
        """Box-drawing characters, DEC special graphics included, are drawn as shapes in one path per run."""
        canvas = CompositeCanvas(urwid.LineBox(urwid.Text("x")).render((3,)))
        dec = TextCanvas([b"lqk"], cs=[[(escape.DEC_TAG, 3)]], maxcol=3)

        for name, case in (("LineBox", canvas), ("DEC", dec)):
            with self.subTest(name):
                root = render(case)
                self.assertTrue(all(text in {"x"} for text, _, _ in texts(root)))
                self.assertTrue(list(root.iter(f"{SVG}path")))
        # DEC "lqk" is "┌─┐": one path whose horizontal strokes run from the middle of the first cell to the middle
        # of the last, the cell between drawn as two arms that meet in its middle
        path = render(dec).find(f".//{SVG}path")
        assert path is not None
        horizontal = sorted((x1, x2) for x1, y1, x2, y2 in rects(path.get("d", "")) if y2 - y1 == 1)
        self.assertEqual([(4, 10), (10, 15), (15, 20), (20, 25)], horizontal)

    def test_colors(self) -> None:
        """Colors are written exactly; a background other than the default is a rectangle over its cells."""
        root = render(text_canvas([(AttrSpec("#ff0000", "#0000ff", colors=2**24), "ab"), "c"], 3))

        self.assertIn(
            ("0", "0", "20", "#0000ff"),
            [(rect.get("x"), rect.get("y"), rect.get("width"), rect.get("fill")) for rect in root.iter(f"{SVG}rect")],
        )
        groups = root.findall(f"{SVG}g")
        self.assertEqual(["#ff0000", "#000000"], [group.get("fill") for group in groups])

    def test_default_colors(self) -> None:
        """The default colors are parameters, and are checked."""
        root = render(text_canvas("a", 1), foreground="#ffffff", background="#101010")

        self.assertEqual("#ffffff", root.findall(f"{SVG}g")[0].get("fill"))
        for kwargs in ({"foreground": "white"}, {"background": "#12345"}, {"cell_width": 0}, {"colors": 3}):
            with self.subTest(**kwargs), self.assertRaises(ValueError):
                canvas_to_svg(text_canvas("a", 1), **kwargs)

    def test_attributes(self) -> None:
        """Bold, italics, standout, faint and blink are drawn as a terminal draws them."""
        cases = (
            ("bold", "default,bold", {"font-weight": "bold"}),
            ("italics", "default,italics", {"font-style": "italic"}),
            ("standout", "default,standout", {"fill": "#e5e5e5"}),
            ("faint", "default,faint", {"fill": "#737373"}),
            ("blink", "default,blink", {"style": "animation:urwid-blink 1s step-start infinite"}),
        )
        for name, foreground, expected in cases:
            with self.subTest(name):
                root = render(text_canvas((AttrSpec(foreground, "default"), "a"), 1))
                group = root.find(f"{SVG}g")
                assert group is not None
                self.assertEqual(expected, {key: group.get(key) for key in expected})
        # SVG text is painted with fill, so blinking fades it out rather than changing the color property
        self.assertIn(
            "@keyframes urwid-blink { 50% { opacity: 0; } }",
            canvas_to_svg(text_canvas((AttrSpec("default,blink", "default"), "a"), 1)),
        )

    def test_lines(self) -> None:
        """Underlines in each style, overline and strikethrough cover every cell of the run, spaces included."""
        for name, foreground, count in (
            ("single", "default,underline", 1),
            ("double", "default,double underline", 2),
            ("strikethrough", "default,strikethrough", 1),
            ("overline", "default,overline", 1),
        ):
            with self.subTest(name):
                group = render(text_canvas((AttrSpec(foreground, "default"), "a b"), 3)).find(f"{SVG}g")
                assert group is not None
                lines = group.findall(f"{SVG}rect")
                self.assertEqual([("0", "30")] * count, [(line.get("x"), line.get("width")) for line in lines])
        for name, foreground, marker in (
            ("curly", "default,curly underline", "q"),
            ("dotted", "default,dotted underline", "stroke-dasharray"),
            ("dashed", "default,dashed underline", "stroke-dasharray"),
        ):
            with self.subTest(name):
                svg = canvas_to_svg(text_canvas((AttrSpec(foreground, "default"), "ab"), 2))
                self.assertIn(marker, svg)
        colored = AttrSpec("default,underline", "default", underline_color="dark red")
        line = render(text_canvas((colored, "a"), 1)).find(f".//{SVG}rect[@height='1']")
        assert line is not None
        self.assertEqual("#cd0000", line.get("fill"))

    def test_cursor(self) -> None:
        """The cell under the cursor is drawn with the colors swapped."""
        canvas = CompositeCanvas(text_canvas("ab", 2))
        canvas.cursor = (1, 0)

        root = render(canvas)

        self.assertIn(("10", "#000000"), [(rect.get("x"), rect.get("fill")) for rect in root.iter(f"{SVG}rect")])
        self.assertEqual(["#000000", "#e5e5e5"], [group.get("fill") for group in root.findall(f"{SVG}g")])

    def test_cursor_shapes(self) -> None:
        """A bar or an underline cursor is a line in the color of the cell's text; a block swaps the colors."""
        for shape, expected in (
            ("bar", ("10", "0", "1", "20")),
            ("blinking bar", ("10", "0", "1", "20")),
            ("underline", ("10", "18", "10", "2")),
            ("blinking underline", ("10", "18", "10", "2")),
        ):
            with self.subTest(shape):
                canvas = CompositeCanvas(text_canvas("ab", 2))
                canvas.cursor = (1, 0)
                canvas.cursor_shape = shape  # type: ignore[assignment]

                root = render(canvas)

                lines = [
                    (rect.get("x"), rect.get("y"), rect.get("width"), rect.get("height"))
                    for rect in root.iter(f"{SVG}rect")
                    if rect.get("fill") == "#000000"
                ]
                self.assertEqual([expected], lines)
                self.assertEqual(["#000000"], [group.get("fill") for group in root.findall(f"{SVG}g")])
        canvas = CompositeCanvas(text_canvas("ab", 2))
        canvas.cursor = (1, 0)
        canvas.cursor_shape = "block"
        self.assertEqual(["#000000", "#e5e5e5"], [group.get("fill") for group in render(canvas).findall(f"{SVG}g")])

    def test_cursor_on_a_wide_character(self) -> None:
        """A block cursor on the second half of a wide character marks the whole character."""
        canvas = CompositeCanvas(text_canvas("\u4e16a", 3))
        canvas.cursor = (1, 0)

        root = render(canvas)

        self.assertIn(
            ("0", "20", "#000000"), [(r.get("x"), r.get("width"), r.get("fill")) for r in root.iter(f"{SVG}rect")]
        )

    def test_line_cursor_after_a_cluster_without_a_cell(self) -> None:
        """An underline cursor on a wide character after a mark that takes no cell covers both of its cells."""
        canvas = CompositeCanvas(text_canvas([(AttrSpec("dark red", "default"), "\u0301"), "\u6f22x"], 3))
        canvas.cursor = (0, 0)
        canvas.cursor_shape = "underline"

        root = render(canvas)

        lines = [(r.get("x"), r.get("width"), r.get("fill")) for r in root.iter(f"{SVG}rect") if r.get("height") == "2"]
        self.assertEqual([("0", "20", "#000000")], lines)

    def test_a_cluster_without_a_cell(self) -> None:
        """A combining mark that starts a run paints no background and no line over the next character."""
        mark = (AttrSpec("default,underline", "dark blue"), "\u0301")

        root = render(text_canvas([mark, "ab"], 3))

        self.assertEqual([None], [rect.get("x") for rect in root.iter(f"{SVG}rect")])

    def test_noncharacters_are_replaced(self) -> None:
        """U+FFFE and U+FFFF, which XML does not allow, are drawn as ``?``."""
        # the canvas is built from bytes, as a terminal's output reaches it, since Text replaces them itself
        canvas = TextCanvas(["\ufffe\uffff".encode()], maxcol=2)

        self.assertEqual([("??", "0", "20")], texts(render(canvas)))

    def test_curly_underline_covers_the_run(self) -> None:
        """The waves of a curly underline end exactly at the end of the run, whatever its width."""
        for width in (1, 3, 7):
            with self.subTest(width=width):
                svg = canvas_to_svg(
                    text_canvas((AttrSpec("default,curly underline", "default"), "a" * width), width),
                    cell_width=10,
                    cell_height=20,
                )
                data = re.search(r'd="(M0 [^"]*q[^"]*)"', svg)
                assert data is not None
                advances = re.findall(r"[qt]-?[\d.]+ -?[\d.]+ (-?[\d.]+) 0|t(-?[\d.]+) 0", data.group(1))
                # numbers are written with three decimals
                self.assertAlmostEqual(10 * width, sum(float(a or b) for a, b in advances), delta=0.01)

    def test_hyperlinks(self) -> None:
        """A hyperlink a browser may follow becomes a link; another one is drawn as plain text."""
        followed = AttrSpec("default", "default", hyperlink="https://urwid.org/?a=1&b=2")
        script = AttrSpec("default", "default", hyperlink="javascript:alert(1)")

        svg = canvas_to_svg(text_canvas([(followed, "a"), (script, "b")], 2))

        self.assertIn('<a href="https://urwid.org/?a=1&amp;b=2">', svg)
        self.assertNotIn("javascript", svg)

    def test_palette_of_a_screen(self) -> None:
        """A palette name is drawn as the screen's palette resolves it."""
        screen = urwid.display.raw.Screen()
        screen.register_palette_entry("warning", "light red", "black")

        root = render(text_canvas(("warning", "a"), 1), screen=screen)

        group = root.find(f"{SVG}g")
        assert group is not None
        red, green, blue = AttrSpec("light red", "black").get_rgb_values()[:3]
        self.assertEqual(f"#{red:02x}{green:02x}{blue:02x}", group.get("fill"))

    def test_font_family(self) -> None:
        """The font family is written as given, its quotes kept and XML escaped."""
        svg = canvas_to_svg(text_canvas("a", 1), font_family="'A & B', \"C\", monospace")

        self.assertEqual("'A & B', \"C\", monospace", ET.fromstring(svg).get("font-family"))

    def test_exported_from_display(self) -> None:
        self.assertIs(canvas_to_svg, urwid.display.canvas_to_svg)


def _connected(boxes: list[tuple[float, float, float, float]]) -> bool:
    """Return whether the rectangles touch or overlap one another as one piece."""
    return _pieces(boxes) == 1


def _pieces(boxes: list[tuple[float, float, float, float]]) -> int:
    """Return the number of separate pieces the rectangles form, counting those that touch or overlap as one."""
    left = list(boxes)
    count = 0
    while left:
        count += 1
        reached = [left.pop(0)]
        while joined := [box for box in left if any(_touch(box, other) for other in reached)]:
            reached.extend(joined)
            left = [box for box in left if box not in joined]
    return count


def _touch(first: tuple[float, float, float, float], second: tuple[float, float, float, float]) -> bool:
    """Return whether two rectangles overlap or share an edge."""
    return first[0] <= second[2] and second[0] <= first[2] and first[1] <= second[3] and second[1] <= first[3]

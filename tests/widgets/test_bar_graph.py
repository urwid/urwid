from __future__ import annotations

import math
import typing
import unittest

import urwid
import urwid.testing
from urwid.util import get_encoding
from urwid.widget import bar_graph


class SegmentAttributesTest(unittest.TestCase):
    def test_segment_changes_are_visible_at_the_same_render_size(self) -> None:
        for attlist in (
            [("new-background", "."), ("new-foreground", "#")],
            [("background", "-"), ("foreground", "+")],
        ):
            with self.subTest(attlist=attlist):
                graph = urwid.BarGraph([("background", "."), ("foreground", "#")])
                graph.set_data([[1]], 2)
                before = graph.render((4, 2))
                graph.set_segment_attributes(attlist)
                after = graph.render((4, 2))
                expected = urwid.BarGraph(attlist)
                expected.set_data([[1]], 2)
                expected_canvas = expected.render((4, 2))
                self.assertNotEqual(list(before.content()), list(expected_canvas.content()))
                self.assertEqual(list(after.content()), list(expected_canvas.content()))

    def test_segment_changes_refresh_an_already_rendered_parent(self) -> None:
        graph = urwid.BarGraph([("background", "."), ("foreground", "#")])
        graph.set_data([[1]], 2)
        parent = urwid.Padding(graph, left=1, right=1)
        before = parent.render((6, 2))
        self.assertEqual(before.text, [b" .... ", b" #### "])
        graph.set_segment_attributes([("background", "-"), ("foreground", "+")])
        self.assertEqual(parent.render((6, 2)).text, [b" ---- ", b" ++++ "])
        # A second update must invalidate the parent dependency again.
        graph.set_segment_attributes([("background", "."), ("foreground", "#")])
        self.assertEqual(parent.render((6, 2)).text, before.text)

    def test_requires_at_least_two_entries(self) -> None:
        with self.assertRaises(bar_graph.BarGraphError):
            urwid.BarGraph(["only-bg"])

    def test_plain_attributes_default_to_space_char(self) -> None:
        g = urwid.BarGraph(["bg", "fg"])
        self.assertEqual(g.attr, ["bg", "fg"])
        self.assertEqual(g.char, [" ", " "])

    def test_tuple_attributes_use_given_char(self) -> None:
        g = urwid.BarGraph(["bg", ("fg", "#")])
        self.assertEqual(g.attr, ["bg", "fg"])
        self.assertEqual(g.char, [" ", "#"])

    def test_hatt_defaults_to_background_attribute(self) -> None:
        g = urwid.BarGraph(["bg", "fg"])
        self.assertEqual(g.hatt, ["bg"])

    def test_hatt_accepts_a_list(self) -> None:
        g = urwid.BarGraph(["bg", "fg"], hatt=["hbg", "hfg"])
        self.assertEqual(g.hatt, ["hbg", "hfg"])

    def test_hatt_accepts_a_single_value(self) -> None:
        g = urwid.BarGraph(["bg", "fg"], hatt="honly")  # type: ignore[arg-type]
        self.assertEqual(g.hatt, ["honly"])

    def test_satt_invalid_key_shape_raises(self) -> None:
        with self.assertRaises(bar_graph.BarGraphError):
            urwid.BarGraph(["bg", "fg", "fg2"], satt={(1, 2, 3): "attr"})  # type: ignore[dict-item]

    def test_satt_fg_not_int_raises(self) -> None:
        with self.assertRaises(bar_graph.BarGraphError):
            urwid.BarGraph(["bg", "fg"], satt={("x", 0): "attr"})  # type: ignore[dict-item]

    def test_satt_bg_not_int_raises(self) -> None:
        with self.assertRaises(bar_graph.BarGraphError):
            urwid.BarGraph(["bg", "fg"], satt={(1, "x"): "attr"})  # type: ignore[dict-item]

    def test_satt_fg_not_greater_than_bg_raises(self) -> None:
        with self.assertRaises(bar_graph.BarGraphError):
            urwid.BarGraph(["bg", "fg"], satt={(0, 1): "attr"})

    def test_satt_valid(self) -> None:
        g = urwid.BarGraph(["bg", "fg"], satt={(1, 0): "attr"})
        self.assertEqual(g.satt, {(1, 0): "attr"})


class SetDataTest(unittest.TestCase):
    def test_hlines_are_sorted_descending(self) -> None:
        g = urwid.BarGraph(["bg", "fg"])
        g.set_data([[1]], 10, [2, 8, 5])
        _bardata, _top, hlines = g.data
        self.assertEqual(hlines, [8, 5, 2])

    def test_hlines_none_kept_as_none(self) -> None:
        g = urwid.BarGraph(["bg", "fg"])
        g.set_data([[1]], 10)
        _bardata, _top, hlines = g.data
        self.assertIsNone(hlines)


class BarWidthTest(unittest.TestCase):
    def test_set_bar_width_rejects_non_positive(self) -> None:
        g = urwid.BarGraph(["bg", "fg"])
        with self.assertRaises(ValueError):
            g.set_bar_width(0)

    def test_set_bar_width_accepts_positive(self) -> None:
        g = urwid.BarGraph(["bg", "fg"])
        g.set_bar_width(3)
        self.assertEqual(g.bar_width, 3)

    def test_calculate_bar_widths_fixed_width(self) -> None:
        g = urwid.BarGraph(["bg", "fg"])
        g.set_bar_width(3)
        self.assertEqual(g.calculate_bar_widths((10, 5), [[1], [2], [3]]), [3, 3, 3])

    def test_calculate_bar_widths_more_bars_than_columns(self) -> None:
        g = urwid.BarGraph(["bg", "fg"])
        self.assertEqual(g.calculate_bar_widths((2, 5), [[1], [2], [3]]), [1, 1])

    def test_get_data_truncates_bars_that_do_not_fit(self) -> None:
        g = urwid.BarGraph(["bg", "fg"])
        g.set_bar_width(5)
        g.set_data([[1], [2], [3]], 5)
        # Only floor(10 / 5) == 2 bars fit into 10 columns.
        bardata, _top, _hlines = g._get_data((10, 3))
        self.assertEqual(bardata, [[1], [2]])


class KeepTest(unittest.TestCase):
    """BarGraph(keep=) picks the bars shown when not all of them fit."""

    def test_bars_kept_when_not_all_fit(self) -> None:
        """The first or the last bars are kept, with automatic and fixed bar widths."""
        bars = [[n] for n in range(10)]
        for keep, bar_width, maxcol, expected in (
            ("first", None, 4, bars[:4]),
            ("last", None, 4, bars[6:]),
            ("last", 3, 10, bars[7:]),
            ("last", 3, 2, []),
        ):
            with self.subTest(keep=keep, bar_width=bar_width, maxcol=maxcol):
                g = urwid.BarGraph(["bg", "fg"], keep=keep)
                g.set_bar_width(bar_width)
                g.set_data(bars, 10)
                bardata, _top, _hlines = g._get_data((maxcol, 3))
                self.assertEqual(bardata, expected)

    def test_invalid_keep_raises(self) -> None:
        """A value other than "first" or "last" is refused and the old value stays."""
        for keep in ("middle", ["last"]):
            with self.subTest(keep=keep), self.assertRaises(ValueError):
                urwid.BarGraph(["bg", "fg"], keep=keep)  # type: ignore[arg-type]
        g = urwid.BarGraph(["bg", "fg"])
        with self.assertRaises(ValueError):
            g.keep = "middle"  # type: ignore[assignment]
        self.assertEqual(g.keep, "first")

    def test_last_draws_the_spare_columns_on_the_left(self) -> None:
        """With keep="last" the bars end at the right edge and the spare columns are background."""

        def render(
            keep: typing.Literal["first", "last"],
            hlines: list[float | int] | None = None,
        ) -> list[bytes]:
            g = urwid.BarGraph([("bg", "."), ("fg", "#")], keep=keep)
            g.set_bar_width(2)
            g.set_data([[1], [2], [1], [2]], 2, hlines)
            return g.render((7, 2)).text

        self.assertEqual(render("first"), [b"..##.. ", b"###### "])
        self.assertEqual(render("last"), [b".##..##", b".######"])
        # A horizontal line runs over the spare columns as well, since they are background.
        self.assertEqual(render("last", [1]), [b"_##__##", b".######"])

    def test_assignment_invalidates_the_rendered_canvas(self) -> None:
        """Assigning keep redraws the graph instead of reusing the cached canvas."""
        g = urwid.BarGraph([("bg", "."), ("fg", "#")])
        g.set_data([[1], [2], [3]], 3)
        self.assertEqual(g.render((2, 1)).text, [b".#"])
        g.keep = "last"
        self.assertEqual(g.render((2, 1)).text, [b"##"])


class SelectableTest(unittest.TestCase):
    def test_bar_graph_not_selectable(self) -> None:
        self.assertFalse(urwid.BarGraph(["bg", "fg"]).selectable())

    def test_graph_vscale_not_selectable(self) -> None:
        self.assertFalse(urwid.GraphVScale([(1, "1")], 2).selectable())


class HLinesDisplayTest(unittest.TestCase):
    def test_inserts_hline_row_at_correct_position(self) -> None:
        g = urwid.BarGraph(["bg", "fg"], hatt=["hbg", "hfg"])
        disp = [(5, [(1, 3)])]
        # top=5, hline=2, maxrow=5 -> row index 2 (of 5), non-smoothed underscore (chnum 0).
        result = g.hlines_display(disp, top=5, hlines=[2], maxrow=5)
        self.assertEqual(
            result,
            [(2, [(1, 3)]), (1, [((1, 0), 3)]), (2, [(1, 3)])],
        )

    def test_out_of_range_hline_is_dropped(self) -> None:
        g = urwid.BarGraph(["bg", "fg"], hatt=["hbg", "hfg"])
        disp = [(5, [(1, 3)])]
        # hline above top: rh comes out negative and is filtered.
        result = g.hlines_display(disp, top=5, hlines=[6], maxrow=5)
        self.assertEqual(result, disp)

    def test_infinite_hline_is_dropped(self) -> None:
        """Drop an infinite hline instead of overflowing."""
        g = urwid.BarGraph(["bg", "fg"], hatt=["hbg", "hfg"])
        disp = [(5, [(1, 3)])]
        result = g.hlines_display(disp, top=5, hlines=[-math.inf], maxrow=5)
        self.assertEqual(result, disp)

    def test_hline_overflowing_the_scale_is_dropped(self) -> None:
        """Drop an hline whose scaled row overflows."""
        g = urwid.BarGraph(["bg", "fg"], hatt=["hbg", "hfg"])
        disp = [(5, [(1, 3)])]
        # (top - h) * maxrow overflows to infinity.
        result = g.hlines_display(disp, top=5, hlines=[-1e308], maxrow=5)
        self.assertEqual(result, disp)

    def test_hline_too_large_for_float_is_dropped(self) -> None:
        """Drop an hline that does not fit in a float."""
        g = urwid.BarGraph(["bg", "fg"], hatt=["hbg", "hfg"])
        disp = [(5, [(1, 3)])]
        result = g.hlines_display(disp, top=5, hlines=[-(10**400)], maxrow=5)
        self.assertEqual(result, disp)

    def test_zero_top_drops_hlines(self) -> None:
        """Drop every hline when top is zero."""
        g = urwid.BarGraph(["bg", "fg"], hatt=["hbg", "hfg"])
        disp = [(5, [(1, 3)])]
        result = g.hlines_display(disp, top=0, hlines=[1], maxrow=5)
        self.assertEqual(result, disp)

    def test_nan_hline_does_not_disturb_the_other_hlines(self) -> None:
        """Keep the other hlines in place next to a NaN one."""
        g = urwid.BarGraph(["bg", "fg"], hatt=["hbg", "hfg"])
        g.set_data([[0]], 10, [3, math.nan, 7, 1])
        result = g.calculate_display((3, 5))
        self.assertEqual(
            result,
            [(1, [(0, 3)]), (1, [((0, 0), 3)]), (1, [(0, 3)]), (1, [((0, 0), 3)]), (1, [((0, 0), 3)])],
        )

    def test_hline_on_segment_without_hatt_entry_is_left_unstyled(self) -> None:
        # hatt has only one entry (index 0), so bar_type 1 has no matching hatt: fill_row leaves it as-is.
        g = urwid.BarGraph(["bg", "fg"])
        disp = [(5, [(1, 3)])]
        result = g.hlines_display(disp, top=5, hlines=[2], maxrow=5)
        self.assertEqual(result, [(2, [(1, 3)]), (1, [(1, 3)]), (2, [(1, 3)])])

    def test_smoothed_hline_uses_fractional_character(self) -> None:
        old_encoding = get_encoding()
        urwid.set_encoding("utf-8")
        try:
            g = urwid.BarGraph(["bg", "fg"], hatt=["hbg", "hfg"], satt={(1, 0): "smooth"})
            disp = [(5, [(1, 3)])]
            # top=10, hline=6.9, maxrow=5: rh = (10-6.9)*5/10 - 0.0 = 1.55 -> row 1, f=0.55 -> chnum 3.
            result = g.hlines_display(disp, top=10, hlines=[6.9], maxrow=5)
            self.assertEqual(
                result,
                [(1, [(1, 3)]), (1, [((1, 3), 3)]), (3, [(1, 3)])],
            )
        finally:
            urwid.set_encoding(old_encoding)

    def test_calculate_display_applies_hlines(self) -> None:
        g = urwid.BarGraph(["bg", "fg"], hatt=["hbg", "hfg"])
        g.set_data([[3]], 5, [2])
        result = g.calculate_display((1, 5))
        self.assertTrue(any(isinstance(bar_type, tuple) for _y, row in result for bar_type, _w in row))

    def test_two_hlines_landing_on_the_same_row_are_deduplicated(self) -> None:
        g = urwid.BarGraph(["bg", "fg"], hatt=["hbg", "hfg"])
        disp = [(5, [(1, 3)])]
        result = g.hlines_display(disp, top=10, hlines=[5, 5.05], maxrow=10)
        self.assertEqual(result, [(4, [(1, 3)]), (1, [((1, 0), 3)])])

    def test_hline_on_the_last_row_of_a_block_needs_no_trailing_row(self) -> None:
        g = urwid.BarGraph(["bg", "fg"], hatt=["hbg", "hfg"])
        disp = [(5, [(1, 3)])]
        result = g.hlines_display(disp, top=5, hlines=[0.5], maxrow=5)
        self.assertEqual(result, [(4, [(1, 3)]), (1, [((1, 0), 3)])])


class CalculateBargraphDisplayTest(unittest.TestCase):
    def test_mismatched_lengths_raise(self) -> None:
        with self.assertRaises(bar_graph.BarGraphError):
            bar_graph.calculate_bargraph_display([[1], [2]], 5, [1], 5)

    def test_zero_maxrow_returns_no_rows(self) -> None:
        self.assertEqual(bar_graph.calculate_bargraph_display([[1]], 5, [1], 0), [])

    def test_zero_width_bar_does_not_desync_following_bars(self) -> None:
        # Regression test: a zero-width bar must not shift which bar_widths entry later,
        # non-zero-width bars read.
        result = bar_graph.calculate_bargraph_display([[1], [2], [3]], 5, [0, 1, 1], 5)
        self.assertEqual(
            result,
            [(2, [(0, 2)]), (1, [(0, 1), (1, 1)]), (2, [(1, 2)])],
        )

    def test_row_realignment_across_several_bars(self) -> None:
        # A row whose segment boundaries do not line up with the previous row's run
        # boundaries: the rowsets builder has to skip over several old runs to catch up.
        result = bar_graph.calculate_bargraph_display(
            [[7, 1, 2], [7, 8, 8], [8, 8, 0], [4, 2, 3]],
            6,
            [3, 2, 0, 3],
            3,
        )
        self.assertEqual(
            result,
            [(1, [(1, 3), (3, 2), (0, 3)]), (1, [(1, 3), (3, 5)]), (1, [(3, 8)])],
        )

    def test_row_realignment_reaching_the_last_run(self) -> None:
        # Same as above, but the skip lands exactly on the final run of "last".
        result = bar_graph.calculate_bargraph_display(
            [[3, 7, 1], [6, 4, 8], [7, 0, 5], [6, 4, 0]],
            3,
            [1, 2, 1, 2],
            4,
        )
        self.assertEqual(
            result,
            [(3, [(2, 1), (3, 3), (2, 2)]), (1, [(3, 4), (2, 2)])],
        )

    def test_adjacent_bar_segment_replaces_previous_row_run(self) -> None:
        # Regression test: when a segment starting on this row ends directly above a
        # same-type run of the previous row, and a *different* segment of the same row
        # replaces the columns of that run, the rowsets builder used to merge the
        # replaced columns into the emitted run, producing overlapping runs whose
        # total width exceeded the graph (BarGraphError from render) or silently
        # wrong bar colors.
        result = bar_graph.calculate_bargraph_display(
            [[393, 285], [579, 478], [152, 13]],
            1000,
            [3, 3, 3],
            9,
        )
        self.assertEqual(
            result,
            [
                (4, [(0, 9)]),
                (1, [(0, 3), (1, 3), (0, 3)]),
                (1, [(1, 3), (2, 3), (0, 3)]),
                (2, [(2, 6), (0, 3)]),
                (1, [(2, 6), (1, 3)]),
            ],
        )

    def test_overlapping_same_type_run_is_not_extended(self) -> None:
        # Regression test: the rowsets builder used to extend a same-type run of the
        # previous row across columns that belong to a different segment starting on
        # the current row, painting wrong bar colors (bottom row of the graph).
        result = bar_graph.calculate_bargraph_display(
            [[35, 2], [75, 9], [95, 48]],
            100,
            [2, 2, 2],
            3,
        )
        self.assertEqual(
            result,
            [(1, [(0, 4), (1, 2)]), (1, [(0, 2), (1, 4)]), (1, [(1, 4), (2, 2)])],
        )

    def test_render_with_interleaved_segment_rows(self) -> None:
        # Regression test: rendering a bar graph whose segment rows interleave across
        # adjacent bars raised BarGraphError("Invalid characters in BarGraph!")
        # because the corrupted rowsets produced rows wider than the graph.
        g = urwid.BarGraph(["bg", "c1", "c2"])
        g.set_data([[393, 285], [579, 478], [152, 13]], 1000)
        canvas = g.render((9, 9))
        self.assertEqual(len(canvas.text), 9)
        self.assertEqual([len(line) for line in canvas.text], [9] * 9)


class BarGraphTest(unittest.TestCase):
    def bgtest(self, desc, data, top, widths, maxrow, exp):
        with self.subTest(desc):
            rval = bar_graph.calculate_bargraph_display(data, top, widths, maxrow)
            assert rval == exp, f"{desc} expected {exp!r}, got {rval!r}"

    def test1(self):
        self.bgtest("simplest", [[0]], 5, [1], 1, [(1, [(0, 1)])])
        self.bgtest(
            "simpler",
            [[0], [0]],
            5,
            [1, 2],
            5,
            [(5, [(0, 3)])],
        )
        self.bgtest(
            "simple",
            [[5]],
            5,
            [1],
            1,
            [(1, [(1, 1)])],
        )
        self.bgtest(
            "2col-1",
            [[2], [0]],
            5,
            [1, 2],
            5,
            [(3, [(0, 3)]), (2, [(1, 1), (0, 2)])],
        )
        self.bgtest(
            "2col-2",
            [[0], [2]],
            5,
            [1, 2],
            5,
            [(3, [(0, 3)]), (2, [(0, 1), (1, 2)])],
        )
        self.bgtest(
            "2col-3",
            [[2], [3]],
            5,
            [1, 2],
            5,
            [(2, [(0, 3)]), (1, [(0, 1), (1, 2)]), (2, [(1, 3)])],
        )
        self.bgtest(
            "3col-1",
            [[5], [3], [0]],
            5,
            [2, 1, 1],
            5,
            [(2, [(1, 2), (0, 2)]), (3, [(1, 3), (0, 1)])],
        )
        self.bgtest(
            "3col-2",
            [[4], [4], [4]],
            5,
            [2, 1, 1],
            5,
            [(1, [(0, 4)]), (4, [(1, 4)])],
        )
        self.bgtest(
            "3col-3",
            [[1], [2], [3]],
            5,
            [2, 1, 1],
            5,
            [(2, [(0, 4)]), (1, [(0, 3), (1, 1)]), (1, [(0, 2), (1, 2)]), (1, [(1, 4)])],
        )
        self.bgtest(
            "3col-4",
            [[4], [2], [4]],
            5,
            [1, 2, 1],
            5,
            [(1, [(0, 4)]), (2, [(1, 1), (0, 2), (1, 1)]), (2, [(1, 4)])],
        )

    def test2(self):
        self.bgtest(
            "simple1a",
            [[2, 0], [2, 1]],
            2,
            [1, 1],
            2,
            [(1, [(1, 2)]), (1, [(1, 1), (2, 1)])],
        )
        self.bgtest(
            "simple1b",
            [[2, 1], [2, 0]],
            2,
            [1, 1],
            2,
            [(1, [(1, 2)]), (1, [(2, 1), (1, 1)])],
        )
        self.bgtest("cross1a", [[2, 2], [1, 2]], 2, [1, 1], 2, [(2, [(2, 2)])])
        self.bgtest("cross1b", [[1, 2], [2, 2]], 2, [1, 1], 2, [(2, [(2, 2)])])
        self.bgtest(
            "mix1a",
            [[3, 2, 1], [2, 2, 2], [1, 2, 3]],
            3,
            [1, 1, 1],
            3,
            [(1, [(1, 1), (0, 1), (3, 1)]), (1, [(2, 1), (3, 2)]), (1, [(3, 3)])],
        )
        self.bgtest(
            "mix1b",
            [[1, 2, 3], [2, 2, 2], [3, 2, 1]],
            3,
            [1, 1, 1],
            3,
            [(1, [(3, 1), (0, 1), (1, 1)]), (1, [(3, 2), (2, 1)]), (1, [(3, 3)])],
        )


class SmoothDisplayTest(unittest.TestCase):
    def setUp(self) -> None:
        self.old_encoding = get_encoding()
        urwid.set_encoding("utf-8")

    def tearDown(self) -> None:
        urwid.set_encoding(self.old_encoding)

    def test_row_shorter_than_merge_target_raises(self) -> None:
        g = urwid.BarGraph(["bg", "fg"], satt={(1, 0): "smooth"})
        with self.assertRaises(bar_graph.BarGraphError):
            # 2 columns merged into a row describing only 1: the merge cannot consume it all.
            g.smooth_display([(4, [(0, 2)]), (4, [(0, 1)])])

    def test_large_block_is_grouped_without_remainder(self) -> None:
        g = urwid.BarGraph(["bg", "fg"], satt={(1, 0): "smooth"})
        # 16 disp-rows (2 actual rows) with no partial remainder exercises the "copy whole blocks" path.
        result = g.smooth_display([(16, [(0, 2)])])
        self.assertEqual(result, [(2, [(0, 2)])])

    def test_merging_two_already_smoothed_segments(self) -> None:
        # Three adjacent bars whose eighth-row boundaries fall close enough together that the
        # merge combines two segments that are themselves already a smoothed (fg, bg, k) tuple.
        g = urwid.BarGraph(["a", "b", "c"], satt={(1, 0): "x", (2, 1): "y"})
        g.set_data([[3], [6], [4]], 10)
        result = g.calculate_display((6, 1))
        self.assertEqual(
            result,
            [(1, [((1, 0, 2), 2), ((1, 0, 5), 2), ((1, 0, 3), 2)])],
        )

    def test_merge_falls_back_to_plain_attribute_when_pair_has_no_satt_entry(self) -> None:
        # The transition landed on by this bar's boundary has no (fg, bg) entry in satt, so the
        # merge falls back to whichever plain attribute dominates instead of a smoothed character.
        g = urwid.BarGraph(["a", "b", "c"], satt={(2, 0): "z"})
        g.set_data([[8, 2, 5]], 10)
        result = g.calculate_display((2, 1))
        self.assertEqual(result, [(1, [(1, 2)])])

    def test_merge_combines_consecutive_runs_of_the_same_type(self) -> None:
        g = urwid.BarGraph(["a", "b", "c"], satt={(2, 0): "z"})
        g.set_data([[9, 4], [5, 4], [3, 5]], 7)
        result = g.calculate_display((5, 1))
        self.assertEqual(result, [(1, [(2, 4), ((2, 0, 6), 1)])])


class SmoothBarGraphTest(unittest.TestCase):
    def setUp(self) -> None:
        self.old_encoding = get_encoding()
        urwid.set_encoding("utf-8")

    def tearDown(self) -> None:
        urwid.set_encoding(self.old_encoding)

    def sbgtest(self, desc, data, top, exp):
        with self.subTest(desc):
            g = urwid.BarGraph(["black", "red", "blue"], None, {(1, 0): "red/black", (2, 1): "blue/red"})
            g.set_data(data, top)
            rval = g.calculate_display((5, 3))
            assert rval == exp, f"{desc} expected {exp!r}, got {rval!r}"

    def test1(self):
        self.sbgtest(
            "simple",
            [[3]],
            5,
            [(1, [(0, 5)]), (1, [((1, 0, 6), 5)]), (1, [(1, 5)])],
        )
        self.sbgtest(
            "boring",
            [[4, 2]],
            6,
            [(1, [(0, 5)]), (1, [(1, 5)]), (1, [(2, 5)])],
        )
        self.sbgtest(
            "two",
            [[4], [2]],
            6,
            [(1, [(0, 5)]), (1, [(1, 3), (0, 2)]), (1, [(1, 5)])],
        )
        self.sbgtest(
            "twos",
            [[3], [4]],
            6,
            [(1, [(0, 5)]), (1, [((1, 0, 4), 3), (1, 2)]), (1, [(1, 5)])],
        )
        self.sbgtest(
            "twof",
            [[4], [3]],
            6,
            [(1, [(0, 5)]), (1, [(1, 3), ((1, 0, 4), 2)]), (1, [(1, 5)])],
        )


class RenderTest(unittest.TestCase):
    def test_render_plain_bars(self) -> None:
        g = urwid.BarGraph(["bg", ("fg", "#")])
        g.set_data([[3]], 5)
        canv = g.render((1, 5))
        self.assertEqual(list(canv.text), [b" ", b" ", b"#", b"#", b"#"])

    def test_render_raises_on_multirow_character(self) -> None:
        g = urwid.BarGraph(["bg", ("fg", "\n")])
        g.set_data([[1]], 1)
        with self.assertRaises(bar_graph.BarGraphError):
            g.render((1, 1))

    def test_render_horizontal_line_segment(self) -> None:
        g = urwid.BarGraph(["bg", ("fg", "#")], hatt=["hbg", "hfg"])
        g.set_data([[3]], 5, [2])
        canv = g.render((1, 5))
        # Row 2 (0-indexed) carries the hline character instead of the plain fill.
        self.assertEqual(canv.text[2], g.hlines[0].encode())

    def test_render_nan_value_draws_no_bar(self) -> None:
        """Render a NaN value as an empty bar."""
        g = urwid.BarGraph(["bg", ("fg", "#")])
        g.set_data([[math.nan]], 5)
        canv = g.render((1, 3))
        self.assertEqual(list(canv.text), [b" ", b" ", b" "])

    def test_render_infinite_value_draws_full_bar(self) -> None:
        """Render an infinite value as a full bar."""
        g = urwid.BarGraph(["bg", ("fg", "#")])
        g.set_data([[math.inf]], 5)
        canv = g.render((1, 3))
        self.assertEqual(list(canv.text), [b"#", b"#", b"#"])

    def test_render_negative_infinite_value_draws_no_bar(self) -> None:
        """Render a negative infinite value as an empty bar."""
        g = urwid.BarGraph(["bg", ("fg", "#")])
        g.set_data([[-math.inf]], 5)
        canv = g.render((1, 3))
        self.assertEqual(list(canv.text), [b" ", b" ", b" "])

    def test_render_negative_value_draws_no_bar(self) -> None:
        """Render a negative value as an empty bar."""
        g = urwid.BarGraph(["bg", ("fg", "#")])
        g.set_data([[-3]], 5)
        canv = g.render((1, 3))
        self.assertEqual(list(canv.text), [b" ", b" ", b" "])

    def test_render_value_overflowing_the_scale_draws_full_bar(self) -> None:
        """Render a value whose scaled row overflows as a full bar."""
        g = urwid.BarGraph(["bg", ("fg", "#")])
        # value * maxrow overflows to infinity.
        g.set_data([[1e308]], 5)
        canv = g.render((1, 3))
        self.assertEqual(list(canv.text), [b"#", b"#", b"#"])

    def test_render_value_too_large_for_float_draws_full_bar(self) -> None:
        """Render a value that does not fit in a float as a full bar."""
        g = urwid.BarGraph(["bg", ("fg", "#")])
        g.set_data([[10**400]], 5)
        canv = g.render((1, 3))
        self.assertEqual(list(canv.text), [b"#", b"#", b"#"])

    def test_render_negative_value_too_large_for_float_draws_no_bar(self) -> None:
        """Render a negative value that does not fit in a float as an empty bar."""
        g = urwid.BarGraph(["bg", ("fg", "#")])
        g.set_data([[-(10**400)]], 5)
        canv = g.render((1, 3))
        self.assertEqual(list(canv.text), [b" ", b" ", b" "])

    def test_render_zero_top_draws_nothing(self) -> None:
        """Render no bars and no hlines when top is zero."""
        g = urwid.BarGraph(["bg", ("fg", "#")], hatt=["hbg", "hfg"])
        g.set_data([[1]], 0, [1])
        canv = g.render((1, 3))
        self.assertEqual(list(canv.text), [b" ", b" ", b" "])

    def test_render_nan_top_draws_nothing(self) -> None:
        """Render no bars and no hlines when top is NaN."""
        g = urwid.BarGraph(["bg", ("fg", "#")], hatt=["hbg", "hfg"])
        g.set_data([[1]], math.nan, [1])
        canv = g.render((1, 3))
        self.assertEqual(list(canv.text), [b" ", b" ", b" "])

    def test_render_infinite_top_draws_nothing(self) -> None:
        """Render no bars and no hlines when top is infinite."""
        g = urwid.BarGraph(["bg", ("fg", "#")], hatt=["hbg", "hfg"])
        g.set_data([[1]], math.inf, [1])
        canv = g.render((1, 3))
        self.assertEqual(list(canv.text), [b" ", b" ", b" "])

    def test_render_top_too_large_for_float_draws_nothing(self) -> None:
        """Render no bars and no hlines when top does not fit in a float."""
        g = urwid.BarGraph(["bg", ("fg", "#")], hatt=["hbg", "hfg"])
        g.set_data([[1]], 10**400, [1])
        canv = g.render((1, 3))
        self.assertEqual(list(canv.text), [b" ", b" ", b" "])

    def test_render_negative_top_draws_inverted_bar(self) -> None:
        """Render a negative top as a graph growing from the other end."""
        g = urwid.BarGraph(["bg", ("fg", "#")])
        g.set_data([[-3]], -5)
        canv = g.render((1, 3))
        self.assertEqual(list(canv.text), [b" ", b"#", b"#"])

    def test_render_smoothed_vertical_eighth(self) -> None:
        old_encoding = get_encoding()
        urwid.set_encoding("utf-8")
        try:
            g = urwid.BarGraph(["black", "red"], satt={(1, 0): "red/black"})
            # A value that does not land on an eighth-row boundary forces a smoothed character.
            g.set_data([[1]], 3)
            canv = g.render((1, 5))
            rendered = b"".join(canv.text).decode()
            self.assertTrue(any(ch in g.eighths for ch in rendered))
        finally:
            urwid.set_encoding(old_encoding)

    def test_squish(self):
        urwid.testing.check_box_sizing(urwid.BarGraph(["foo", "bar"]))


class GraphVScaleTest(unittest.TestCase):
    def test_label_changes_are_visible_at_the_same_render_size(self) -> None:
        scale = urwid.GraphVScale([(2, "OLD")], 4)
        # Retain the old Text canvas so weak-cache collection cannot hide the stale scale.
        old_label_canvas = scale.txt[0].render((3,))
        before = scale.render((3, 4))
        self.assertEqual(before.text, [b"   ", b"OLD", b"   ", b"   "])
        scale.set_scale([(2, "NEW")], 4)
        after = scale.render((3, 4))
        expected = urwid.GraphVScale([(2, "NEW")], 4)
        self.assertEqual(after.text, [b"   ", b"NEW", b"   ", b"   "])
        self.assertEqual(list(after.content()), list(expected.render((3, 4)).content()))
        self.assertEqual(old_label_canvas.text, [b"OLD"])

    def test_scale_changes_refresh_an_already_rendered_parent(self) -> None:
        for label, top, expected_text in (
            ("NEW", 4, [b"     ", b" NEW ", b"     ", b"     "]),
            ("OLD", 8, [b"     ", b"     ", b" OLD ", b"     "]),
        ):
            with self.subTest(label=label, top=top):
                scale = urwid.GraphVScale([(2, "OLD")], 4)
                old_label_canvas = scale.txt[0].render((3,))
                parent = urwid.Padding(scale, left=1, right=1)
                before = parent.render((5, 4))
                self.assertEqual(before.text, [b"     ", b" OLD ", b"     ", b"     "])
                scale.set_scale([(2, label)], top)
                after = parent.render((5, 4))
                expected = urwid.Padding(urwid.GraphVScale([(2, label)], top), left=1, right=1)
                self.assertEqual(after.text, expected_text)
                self.assertEqual(list(after.content()), list(expected.render((5, 4)).content()))
                self.assertEqual(old_label_canvas.text, [b"OLD"])

    def test_set_scale_sorts_labels_descending(self) -> None:
        scale = urwid.GraphVScale([(1, "one"), (5, "five"), (3, "three")], 10)
        self.assertEqual(scale.pos, [5, 3, 1])

    def test_render_empty_scale_returns_solid_canvas(self) -> None:
        scale = urwid.GraphVScale([], 10)
        canv = scale.render((5, 3))
        self.assertIsInstance(canv, urwid.SolidCanvas)

    def test_render_places_labels_by_position(self) -> None:
        scale = urwid.GraphVScale([(8, "top"), (2, "bot")], 10)
        canv = scale.render((5, 10))
        text = b"\n".join(canv.text).decode()
        self.assertIn("top", text)
        self.assertIn("bot", text)

    def test_render_skips_overlapping_labels(self) -> None:
        # Two labels landing on the same row: sorted descending puts "zzz" first (p < rows branch
        # then skips "aaa").
        scale = urwid.GraphVScale([(5, "aaa"), (5, "zzz")], 10)
        canv = scale.render((5, 10))
        text = b"\n".join(canv.text).decode()
        self.assertIn("zzz", text)
        self.assertNotIn("aaa", text)

    def test_render_stops_at_labels_beyond_maxrow(self) -> None:
        # A position far below the scale's own range (outside the documented 0 < position < top)
        # maps to a row past maxrow, so rendering stops before placing it.
        scale = urwid.GraphVScale([(1, "b"), (-5, "a")], 10)
        canv = scale.render((5, 3))
        text = b"\n".join(canv.text).decode()
        self.assertNotIn("a", text)
        self.assertIn("b", text)

    def test_render_zero_top_draws_no_labels(self) -> None:
        """Render no labels when top is zero."""
        scale = urwid.GraphVScale([(1, "x")], 0)
        canv = scale.render((3, 3))
        self.assertEqual(list(canv.text), [b"   ", b"   ", b"   "])

    def test_render_nan_top_draws_no_labels(self) -> None:
        """Render no labels when top is NaN."""
        scale = urwid.GraphVScale([(1, "x")], math.nan)
        canv = scale.render((3, 3))
        self.assertEqual(list(canv.text), [b"   ", b"   ", b"   "])

    def test_render_nan_label_is_dropped(self) -> None:
        """Drop a label at a NaN position."""
        scale = urwid.GraphVScale([(math.nan, "x")], 10)
        canv = scale.render((3, 3))
        self.assertEqual(list(canv.text), [b"   ", b"   ", b"   "])

    def test_render_nan_label_does_not_disturb_the_other_labels(self) -> None:
        """Keep the other labels in place next to a NaN one."""
        scale = urwid.GraphVScale([(8, "a"), (math.nan, "x"), (5, "b"), (2, "c")], 10)
        canv = scale.render((1, 10))
        self.assertEqual(b"".join(canv.text), b" a  b  c  ")

    def test_render_label_too_large_for_float_is_skipped(self) -> None:
        """Skip a label at a position that does not fit in a float."""
        scale = urwid.GraphVScale([(10**400, "a"), (5, "b")], 10)
        canv = scale.render((3, 4))
        self.assertEqual(list(canv.text), [b"   ", b"b  ", b"   ", b"   "])

    def test_render_infinite_label_is_skipped(self) -> None:
        """Skip a label at infinity."""
        scale = urwid.GraphVScale([(math.inf, "a"), (5, "b")], 10)
        canv = scale.render((3, 4))
        self.assertEqual(list(canv.text), [b"   ", b"b  ", b"   ", b"   "])

    def test_render_negative_infinite_label_is_skipped(self) -> None:
        """Skip a label at negative infinity."""
        scale = urwid.GraphVScale([(5, "b"), (-math.inf, "a")], 10)
        canv = scale.render((3, 4))
        self.assertEqual(list(canv.text), [b"   ", b"b  ", b"   ", b"   "])

    def test_render_exact_fit_needs_no_trailing_padding(self) -> None:
        scale = urwid.GraphVScale([(1, "x")], 10)
        canv = scale.render((5, 1))
        self.assertEqual(list(canv.text), [b"x    "])

    def test_squish(self):
        urwid.testing.check_box_sizing(urwid.GraphVScale([(0, "hello")], 1))
        urwid.testing.check_box_sizing(urwid.GraphVScale([(5, "hello")], 1))


class ScaleBarValuesTest(unittest.TestCase):
    """Scaling bar values to rows."""

    def test_finite_values(self) -> None:
        """Scale finite values in range."""
        self.assertEqual(bar_graph.scale_bar_values([0, 5, 10], 10, 4), [4, 2, 0])

    def test_out_of_range_values_stay_out_of_range(self) -> None:
        """Keep out-of-range values just outside the rows."""
        rows = bar_graph.scale_bar_values([-1e308, -math.inf, 1e308, math.inf], 10, 4)
        self.assertEqual(rows, [8, 8, -1, -1])

    def test_values_too_large_for_float_stay_out_of_range(self) -> None:
        """Place values that do not fit in a float outside the rows."""
        self.assertEqual(bar_graph.scale_bar_values([10**400, -(10**400)], 10, 4), [-1, 8])

    def test_unusable_top_puts_every_value_below_the_rows(self) -> None:
        """Place every value past maxrow when top is zero, NaN, infinite or too large for a float."""
        for top in (0, math.nan, math.inf, 10**400):
            with self.subTest(top=top):
                self.assertEqual(bar_graph.scale_bar_values([1, 2], top, 4), [5, 5])

    def test_non_number_top_is_rejected(self) -> None:
        """Raise TypeError for a top that is not a number, even one float() would parse."""
        for top in ("nan", "inf", b"nan"):
            with self.subTest(top=top), self.assertRaises(TypeError):
                bar_graph.scale_bar_values([1, 2], top, 4)  # type: ignore[arg-type]

    def test_nan_counts_as_zero(self) -> None:
        """Scale NaN as zero."""
        self.assertEqual(bar_graph.scale_bar_values([math.nan], 10, 4), [4])


class DeprecatedGetDataTest(unittest.TestCase):
    def test_overriding_get_data_warns(self) -> None:
        with self.assertWarns(DeprecationWarning) as ctx:

            class Graph(urwid.BarGraph):
                def get_data(self, size: tuple[int, int]) -> tuple[list[list[int]], int, None]:
                    return [[1]], 1, None

        self.assertEqual(__file__, ctx.filename)
        self.assertIn("will be removed in version 7.0", str(ctx.warning))
        self.assertEqual(([[1]], 1, None), Graph(["bg", "fg"]).get_data((1, 1)))

    def test_assigning_get_data_warns(self) -> None:
        g = urwid.BarGraph(["bg", "fg"])
        with self.assertWarns(DeprecationWarning) as ctx:
            g.get_data = lambda size: ([[1]], 1, None)
        self.assertEqual(__file__, ctx.filename)
        self.assertEqual(([[1]], 1, None), g.get_data((1, 1)))


if __name__ == "__main__":
    unittest.main()

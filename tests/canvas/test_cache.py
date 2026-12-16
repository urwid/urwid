from __future__ import annotations

import gc
import sys
import unittest
import weakref
from unittest import mock

import urwid
from tests.util import GetHook, interleave
from urwid.testing import collect_and_count_alive


class CanvasCacheTest(unittest.TestCase):
    def setUp(self):
        # purge the cache
        urwid.CanvasCache._widgets.clear()

    def cct(self, widget, size, focus, expected):
        with self.subTest(widget=widget, size=size, focus=focus, expected=expected):
            got = urwid.CanvasCache.fetch(widget, urwid.Widget, size, focus)
            self.assertEqual(expected, got, f"got: {got} expected: {expected}")

    def test1(self):
        a = urwid.Text("")
        b = urwid.Text("")
        blah = urwid.TextCanvas()
        blah.finalize(a, (10, 1), False)
        blah2 = urwid.TextCanvas()
        blah2.finalize(a, (15, 1), False)
        bloo = urwid.TextCanvas()
        bloo.finalize(b, (20, 2), True)

        urwid.CanvasCache.store(urwid.Widget, blah)
        urwid.CanvasCache.store(urwid.Widget, blah2)
        urwid.CanvasCache.store(urwid.Widget, bloo)

        self.cct(a, (10, 1), False, blah)
        self.cct(a, (15, 1), False, blah2)
        self.cct(a, (15, 1), True, None)
        self.cct(a, (10, 2), False, None)
        self.cct(b, (20, 2), True, bloo)
        self.cct(b, (21, 2), True, None)
        urwid.CanvasCache.invalidate(a)
        self.cct(a, (10, 1), False, None)
        self.cct(a, (15, 1), False, None)
        self.cct(b, (20, 2), True, bloo)

    def test_deps_does_not_grow_unbounded_on_repeated_store(self):
        # A widget that is re-rendered many times (e.g. one screen refresh
        # per store() call) used to add itself to CanvasCache._deps[w] every
        # single time, so the list kept growing for as long as the program
        # ran, even though it only ever depends on `w` once.
        dependency = urwid.Text("")
        dependent = urwid.Text("")

        dependency_canv = urwid.TextCanvas()
        dependency_canv.finalize(dependency, (10, 1), False)
        urwid.CanvasCache.store(urwid.Widget, dependency_canv)

        for _ in range(50):
            canv = urwid.TextCanvas()
            canv.finalize(dependent, (10, 1), False)
            canv.depends_on = [dependency]
            urwid.CanvasCache.store(urwid.Widget, canv)

        self.assertEqual({dependent}, urwid.CanvasCache._deps[dependency])

    def test_store_without_widget_info_raises(self):
        """A canvas has to be finalized (carry widget_info) before it can be cached."""
        unfinalized = urwid.TextCanvas()
        with self.assertRaises(TypeError):
            urwid.CanvasCache.store(urwid.Widget, unfinalized)

    @unittest.skipUnless(
        sys.implementation.name == "cpython",
        "relies on reference counting freeing the canvas as soon as its last reference is dropped",
    )
    def test_fetch_of_a_dead_weakref_returns_none_without_counting_a_hit(self):
        """A cache entry whose canvas is already gone is a miss, not a hit."""
        widget = urwid.Text("")
        key = (urwid.Widget, (10, 1), False)
        # A weakref with no callback: unlike store()'s, it will not clean up
        # after itself, so the dead entry stays in place for fetch() to find.
        placeholder = urwid.TextCanvas()
        urwid.CanvasCache._widgets[widget] = {key: weakref.ref(placeholder)}
        del placeholder

        hits_before = urwid.CanvasCache.hits
        fetches_before = urwid.CanvasCache.fetches
        result = urwid.CanvasCache.fetch(widget, urwid.Widget, (10, 1), False)

        self.assertIsNone(result)
        self.assertEqual(hits_before, urwid.CanvasCache.hits)
        self.assertEqual(fetches_before + 1, urwid.CanvasCache.fetches)

    def test_cleanup_ignores_a_ref_already_removed_by_invalidate(self):
        """invalidate() can drop a ref before its canvas is actually collected; cleanup() must not raise."""
        widget = urwid.Text("")
        canv = urwid.TextCanvas()
        canv.finalize(widget, (10, 1), False)
        urwid.CanvasCache.store(urwid.Widget, canv)
        ref = urwid.CanvasCache._widgets[widget][(urwid.Widget, (10, 1), False)]

        urwid.CanvasCache.invalidate(widget)
        self.assertNotIn(ref, urwid.CanvasCache._refs)

        cleanups_before = urwid.CanvasCache.cleanups
        urwid.CanvasCache.cleanup(ref)  # must be a no-op, not a KeyError

        self.assertEqual(cleanups_before + 1, urwid.CanvasCache.cleanups)

    def test_cleanup_ignores_a_ref_whose_widget_is_already_gone(self):
        """A ref can outlive its widget's entry in _widgets; cleanup() must tolerate that too."""
        widget = urwid.Text("")
        canv = urwid.TextCanvas()
        canv.finalize(widget, (10, 1), False)
        ref = weakref.ref(canv, urwid.CanvasCache.cleanup)
        urwid.CanvasCache._refs[ref] = (widget, urwid.Widget, (10, 1), False)
        # deliberately not registering `widget` in _widgets

        cleanups_before = urwid.CanvasCache.cleanups
        urwid.CanvasCache.cleanup(ref)

        self.assertEqual(cleanups_before + 1, urwid.CanvasCache.cleanups)
        self.assertNotIn(ref, urwid.CanvasCache._refs)

    def test_clear_empties_all_bookkeeping(self):
        widget = urwid.Text("")
        canv = urwid.TextCanvas()
        canv.finalize(widget, (10, 1), False)
        urwid.CanvasCache.store(urwid.Widget, canv)
        self.assertTrue(urwid.CanvasCache._widgets)
        self.assertTrue(urwid.CanvasCache._refs)

        urwid.CanvasCache.clear()

        self.assertEqual({}, urwid.CanvasCache._widgets)
        self.assertEqual({}, urwid.CanvasCache._refs)
        self.assertEqual({}, urwid.CanvasCache._deps)
        self.assertEqual({}, urwid.CanvasCache._children)


class CanvasCacheFocusAreaTest(unittest.TestCase):
    """The focus area of canvases the cache serves."""

    def setUp(self) -> None:
        """Start with an empty cache."""
        urwid.CanvasCache.clear()

    def tearDown(self) -> None:
        """Leave no cached canvas to the next test."""
        urwid.CanvasCache.clear()

    def test_the_focus_area_is_cached_with_its_focus_flag(self) -> None:
        """A canvas rendered in focus keeps its area when the cache serves it again.

        A canvas rendered out of focus has none.
        """
        button = urwid.Button("ok")
        pile = urwid.Pile([urwid.Text("title"), button])

        first = pile.render((10,), focus=True)
        unfocused = pile.render((10,), focus=False)
        again = pile.render((10,), focus=True)

        self.assertIs(first, again)
        self.assertEqual((2, 1, 6, 1), again.focus_area)
        self.assertIsNone(unfocused.focus_area)

    def test_a_cached_child_gives_its_area_to_a_new_parent_canvas(self) -> None:
        """A parent rendered after its child was cached gets the child's area."""
        button = urwid.Button("ok")
        child = button.render((10,), focus=True)
        pile = urwid.Pile([urwid.Text("title"), button])

        canv = pile.render((10,), focus=True)

        self.assertIs(child, button.render((10,), focus=True))
        self.assertEqual((2, 1, 6, 1), canv.focus_area)
        self.assertEqual((2, 0, 6, 1), child.focus_area)

    def test_a_widget_that_ignores_the_focus_keeps_one_cached_canvas(self) -> None:
        """A selectable widget that ignores the focus gets an uncached canvas in focus around its cached one."""
        for description, widget, wraps in (
            ("selectable", urwid.Text("row", selectable=True), True),
            ("unselectable", urwid.Text("row"), False),
        ):
            with self.subTest(description):
                unfocused = widget.render((5,), focus=False)
                focused = widget.render((5,), focus=True)

                self.assertIs(unfocused, widget.render((5,), focus=False))
                self.assertIsNone(urwid.CanvasCache.fetch(widget, urwid.Text, (5,), True))
                if wraps:
                    self.assertEqual((0, 0, 5, 1), focused.focus_area)
                    self.assertIs(unfocused, focused.children[0][2])
                else:
                    self.assertIs(unfocused, focused)
                    self.assertIsNone(focused.focus_area)


class CachedSizeTest(unittest.TestCase):
    """Widget.cached_size reads the size of the newest cached canvas of a widget."""

    def setUp(self) -> None:
        """Start and end with an empty cache, so canvases of other tests do not count."""
        urwid.CanvasCache.clear()
        self.addCleanup(urwid.CanvasCache.clear)

    def test_size_of_each_sizing(self) -> None:
        """The size is the canvas's own (cols, rows), for flow, box and fixed sizes alike."""
        for label, widget, size, expected in (
            ("flow", urwid.Text("hello world"), (5,), (5, 2)),
            ("box", urwid.Filler(urwid.Text("x")), (10, 3), (10, 3)),
            ("fixed", urwid.Text("abc"), (), (3, 1)),
        ):
            with self.subTest(label):
                self.assertIsNone(widget.cached_size)
                canvas = widget.render(size)
                self.assertEqual(expected, widget.cached_size)
                del canvas

    def test_change_inside_clears_the_size(self) -> None:
        """Holding the container's canvas keeps the size of a widget inside it, until a change clears both."""
        text = urwid.Text("a")
        pile = urwid.Pile([text])
        canvas = pile.render((4,))
        self.assertEqual((4, 1), text.cached_size)
        text.set_text("b")
        self.assertIsNone(text.cached_size)
        self.assertIsNone(pile.cached_size)
        canvas = pile.render((4,))
        self.assertEqual((4, 1), pile.cached_size)
        del canvas

    def test_several_live_canvases(self) -> None:
        """Of several live canvases, the one stored last gives the size, and measuring the rows changes nothing."""
        text = urwid.Text("hello world")
        canvases = [text.render((5,)), text.render((20,))]
        self.assertEqual((20, 1), text.cached_size)
        text.rows((5,))
        self.assertIs(canvases[0], text.render((5,)))
        self.assertEqual((20, 1), text.cached_size)
        del canvases

    @unittest.skipUnless(sys.implementation.name == "cpython", "relies on reference counting to free the canvas")
    def test_released_canvas_gives_no_size(self) -> None:
        """Once nothing holds the canvas, as with a display that keeps none between frames, there is no size."""
        text = urwid.Text("a")
        text.render((3,))
        self.assertIsNone(text.cached_size)


class CanvasCacheDependencyLeakTest(unittest.TestCase):
    """CanvasCache must not keep a dependent widget alive once none of its canvases is cached."""

    def setUp(self):
        """Start from an empty cache and leave one behind."""
        urwid.CanvasCache.clear()
        self.addCleanup(urwid.CanvasCache.clear)
        self.alive = []  # canvases a screen would still hold; the cache only keeps weak references

    def store(self, widget, size=(10, 1), depends_on=None):
        """Cache a canvas for *widget* and keep it alive for the rest of the test."""
        canv = urwid.TextCanvas()
        self.alive.append(canv)
        canv.finalize(widget, size, False)
        if depends_on is not None:
            canv.depends_on = depends_on
        urwid.CanvasCache.store(urwid.Widget, canv)
        return canv

    def test_rebuilt_wrappers_around_a_persistent_child_are_released(self):
        """Wrappers rebuilt on every refresh around one cached child must not pile up in its dependants."""
        child = urwid.Text("static")
        paddings = []
        last_canvas = None  # the screen keeps only the last canvas it drew
        for _ in range(200):
            padding = urwid.Padding(child)
            last_canvas = urwid.AttrMap(padding, None).render((20,))
            paddings.append(weakref.ref(padding))
        del padding

        self.assertEqual(1, collect_and_count_alive(paddings))
        self.assertEqual({paddings[-1]()}, urwid.CanvasCache._deps[child])
        self.assertLessEqual(len(urwid.CanvasCache._children), 2)  # the last Padding and AttrMap
        self.assertIsNotNone(last_canvas)

    def test_gridflow_focus_changes_release_old_display_widgets(self):
        """GridFlow rebuilds its display widgets on a focus change: the old ones must be released."""
        grid = urwid.GridFlow([urwid.Button(str(i)) for i in range(9)], 8, 1, 0, "left")
        size = (30,)
        canv = grid.render(size, focus=True)
        gc.collect()
        links_after_first_render = sum(map(len, urwid.CanvasCache._deps.values()))
        displays = []
        for i in range(100):
            grid.keypress(size, "right" if i % 2 == 0 else "left")
            canv = grid.render(size, focus=True)
            displays.append(weakref.ref(grid._w))

        self.assertEqual(1, collect_and_count_alive(displays))
        self.assertEqual(links_after_first_render, sum(map(len, urwid.CanvasCache._deps.values())))
        self.assertIsNotNone(canv)

    def test_invalidate_removes_the_widget_from_its_children_deps(self):
        """An invalidated widget must not stay among the dependants of the widgets it depended on."""
        child = urwid.Text("")
        parent = urwid.Text("")
        child_canv = self.store(child)
        self.store(parent, depends_on=[child])
        self.assertEqual({parent}, urwid.CanvasCache._deps[child])

        urwid.CanvasCache.invalidate(parent)

        self.assertNotIn(child, urwid.CanvasCache._deps)
        self.assertEqual({}, urwid.CanvasCache._children)
        self.assertIs(child_canv, urwid.CanvasCache.fetch(child, urwid.Widget, (10, 1), False))

    def test_cleanup_of_a_replaced_ref_keeps_the_live_entry(self):
        """A canvas stored again under the same key must stay cached when the canvas it replaced dies."""
        child = urwid.Text("")
        parent = urwid.Text("")
        self.store(child)
        self.store(parent, depends_on=[child])
        old_ref = urwid.CanvasCache._widgets[parent][urwid.Widget, (10, 1), False]
        new_canv = self.store(parent, depends_on=[child])

        urwid.CanvasCache.cleanup(old_ref)

        self.assertIs(new_canv, urwid.CanvasCache.fetch(parent, urwid.Widget, (10, 1), False))
        self.assertEqual({parent}, urwid.CanvasCache._deps[child])

    def test_cleanup_on_another_thread_keeps_a_canvas_stored_meanwhile(self):
        """A canvas stored under the same key while another thread cleans up the old one stays cached."""
        widget = urwid.Text("")
        self.store(widget)
        old_ref = urwid.CanvasCache._widgets[widget][urwid.Widget, (10, 1), False]
        # cleanup() pauses right after it looked the ref up, and before it removes the entry
        sizes = urwid.CanvasCache._widgets[widget] = GetHook(urwid.CanvasCache._widgets[widget])
        stored = []
        interleave(
            lambda: urwid.CanvasCache.cleanup(old_ref),
            lambda: stored.append(self.store(widget)),
            lambda pause: setattr(sizes, "hook", pause),
        )

        self.assertIs(stored[0], urwid.CanvasCache.fetch(widget, urwid.Widget, (10, 1), False))

    def test_cleanup_between_dependency_lookup_and_add_in_store(self):
        """A cleanup that drops a now-empty dependants set while store() holds it must not lose the new link."""
        child = urwid.Text("")
        old_parent = urwid.Text("")
        parent = urwid.Text("")
        self.store(child)
        self.store(old_parent, depends_on=[child])
        old_ref = urwid.CanvasCache._widgets[old_parent][urwid.Widget, (10, 1), False]

        class CleanupAfterSetdefault(dict):
            """Run a cleanup right after every setdefault() lookup."""

            def setdefault(self, key, default=None):
                found = super().setdefault(key, default)
                urwid.CanvasCache.cleanup(old_ref)  # as if the old parent's canvas died right here
                return found

        urwid.CanvasCache._deps = CleanupAfterSetdefault(urwid.CanvasCache._deps)
        self.store(parent, depends_on=[child])

        self.assertEqual({parent}, urwid.CanvasCache._deps[child])
        urwid.CanvasCache.invalidate(child)
        self.assertIsNone(urwid.CanvasCache.fetch(parent, urwid.Widget, (10, 1), False))

    def test_cleanup_emptying_the_sizes_store_is_adding_to(self):
        """A canvas that store() could not register must not leave its widget in the dependency indexes."""
        child = urwid.Text("")
        parent = urwid.Text("")
        self.store(child)
        self.store(parent, size=(5, 1), depends_on=[child])
        old_ref = urwid.CanvasCache._widgets[parent][urwid.Widget, (5, 1), False]
        lookups = []

        class CleanupAfterFirstGet(dict):
            """Run a cleanup right after the first get() lookup of the parent."""

            def get(self, key, default=None):
                found = super().get(key, default)
                if key is parent and not lookups:
                    lookups.append(key)
                    urwid.CanvasCache.cleanup(old_ref)  # empties and drops the sizes just returned
                return found

        urwid.CanvasCache._widgets = CleanupAfterFirstGet(urwid.CanvasCache._widgets)
        canv = self.store(parent, depends_on=[child])

        self.assertNotIn(parent, urwid.CanvasCache._widgets)
        self.assertNotIn(parent, urwid.CanvasCache._children)
        self.assertNotIn(child, urwid.CanvasCache._deps)
        self.assertIsNotNone(canv)

    def test_collected_child_is_released_by_a_dependant_cached_under_another_size(self):
        """A child whose last canvas is gone must not stay linked from a dependant that is still cached."""
        parent = urwid.Text("")
        kept_child = urwid.Text("")
        self.store(kept_child)
        self.store(parent, depends_on=[kept_child])  # the canvas the screen keeps
        children = []
        for _ in range(100):
            child = urwid.Text("")
            children.append(weakref.ref(child))
            child_canv = urwid.TextCanvas()
            child_canv.finalize(child, (20, 1), False)
            urwid.CanvasCache.store(urwid.Widget, child_canv)
            parent_canv = urwid.TextCanvas()
            parent_canv.finalize(parent, (20, 1), False)
            parent_canv.depends_on = [child]
            urwid.CanvasCache.store(urwid.Widget, parent_canv)  # a measuring render, discarded right away
            del child, child_canv, parent_canv

        self.assertEqual(0, collect_and_count_alive(children))
        self.assertEqual({kept_child}, urwid.CanvasCache._children[parent])

    def test_cleanup_during_invalidate_recursion(self):
        """A cleanup running while invalidate() walks the dependants must not change a set being iterated."""
        child = urwid.Text("")
        parents = [urwid.Text(str(i)) for i in range(5)]
        self.store(child)
        for parent in parents:
            self.store(parent, depends_on=[child])
        bystander = urwid.Text("")
        self.store(bystander, depends_on=[child, parents[0]])
        bystander_ref = urwid.CanvasCache._widgets[bystander][urwid.Widget, (10, 1), False]
        invalidate = urwid.CanvasCache.invalidate.__func__
        calls = []

        def invalidate_with_cleanup(cls, widget):
            calls.append(widget)
            if len(calls) == 2:
                cls.cleanup(bystander_ref)  # as if the bystander's canvas died mid-walk
            invalidate(cls, widget)

        with mock.patch.object(urwid.CanvasCache, "invalidate", classmethod(invalidate_with_cleanup)):
            urwid.CanvasCache.invalidate(child)

        self.assertEqual({}, urwid.CanvasCache._widgets)
        self.assertEqual({}, urwid.CanvasCache._deps)
        self.assertEqual({}, urwid.CanvasCache._children)

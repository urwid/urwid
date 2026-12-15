"""Independent widget trees driven on several threads at once render as they do on one thread.

Every tree shares the state urwid keeps for all trees: class-level widgets such as ``Button.button_left``,
the canvas cache, the signal registry and the text layout.
The CI runs them only on the free-threaded jobs, where these threads run truly in parallel.
"""

from __future__ import annotations

import threading
import unittest

import urwid

THREADS = 8
ROUNDS = 60
SIZES = ((20, 10), (33, 14), (47, 20), (26, 30))
KEYS = ("down", "up", "tab", "right", "left", "enter", " ", "x", "page down", "home", "end")
# A widget every tree shows, at a width that differs per tree and per round, like the class-level widgets.
SHARED = urwid.Text("shared text that wraps at every width it is given")


def build(seed: int) -> urwid.Widget:
    """Return a tree of its own for *seed*, sharing only what urwid itself shares between trees."""
    group: list[urwid.RadioButton] = []
    graph = urwid.BarGraph(["bg", "a", "b"])
    graph.set_data([[(seed + i) % 11] for i in range(1 + seed % 8)], 10)
    items: list[urwid.Widget] = [
        urwid.Text(f"title {seed} " + "word " * (1 + seed * 3 % 20), align=("left", "center", "right")[seed % 3]),
        urwid.Button(f"button {seed}"),
        urwid.CheckBox(f"check {seed}", state=(True, False, "mixed")[seed % 3], has_mixed=True),
        urwid.RadioButton(group, "one"),
        urwid.RadioButton(group, "two"),
        urwid.Edit("edit: ", "text " * (seed % 10), multiline=bool(seed % 2)),
        urwid.Columns([(1 + seed % 12, SHARED), urwid.Text("a" * (1 + seed * 5 % 20)), (8, urwid.Button("ok"))]),
        urwid.GridFlow([urwid.Button(str(i)) for i in range(1 + seed % 6)], 7, 1, 0, "left"),
        urwid.LineBox(urwid.Text("boxed " * (1 + seed % 6)), title=f"t{seed}"),
        urwid.ProgressBar("normal", "complete", current=seed * 13 % 101),
        urwid.BoxAdapter(graph, 3),
        urwid.Padding(urwid.BigText(str(seed % 100), urwid.HalfBlock5x4Font()), width="clip"),
    ]
    # The side column takes a third of every size, so the shared text is drawn at a width that changes per round.
    body = urwid.Columns(
        [(urwid.WEIGHT, 2, urwid.ListBox(urwid.SimpleFocusListWalker(items))), urwid.Filler(SHARED, "top")]
    )
    return urwid.Frame(body, header=urwid.Text(f"header {seed}"), footer=urwid.Edit("> "))


def drive(seed: int) -> list[tuple[bytes, ...]]:
    """Build the tree of *seed*, press keys and render at changing sizes; return the text of every frame."""
    widget = build(seed)
    frames = []
    for n in range(ROUNDS):
        size = SIZES[(seed + n) % len(SIZES)]
        widget.keypress(size, KEYS[(seed * 3 + n * 7) % len(KEYS)])
        frames.append(tuple(widget.render(size, focus=True).text))
    return frames


class IndependentTreesTest(unittest.TestCase):
    def setUp(self) -> None:
        """Start from an empty canvas cache, so no frame comes from a canvas an earlier test left."""
        urwid.CanvasCache.clear()
        self.addCleanup(urwid.CanvasCache.clear)

    def test_trees_on_threads_render_as_on_one_thread(self) -> None:
        """Every frame drawn by trees driven at once on separate threads equals the frame of a run on one thread.

        A broad check of the state all trees share, for races not known yet; a known race has a narrower test.
        """
        expected = {seed: drive(seed) for seed in range(THREADS)}
        barrier = threading.Barrier(THREADS)
        got: dict[int, list[tuple[bytes, ...]]] = {}
        raised: list[BaseException] = []

        def worker(seed: int) -> None:
            try:
                barrier.wait(5)
                got[seed] = drive(seed)
            except BaseException as exc:  # noqa: BLE001  # re-raised on the test's thread below
                raised.append(exc)

        threads = [threading.Thread(target=worker, args=(seed,), daemon=True) for seed in range(THREADS)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(60)
        self.assertFalse([thread for thread in threads if thread.is_alive()], "a thread did not end")
        if raised:
            raise raised[0]
        for seed in range(THREADS):
            with self.subTest(seed=seed):
                self.assertEqual(expected[seed], got[seed])

    def test_shared_text_on_threads_renders_as_a_fresh_one(self) -> None:
        """A text every thread draws at widths that change per call draws as a fresh text of that width each time.

        This is the work of the class-level widgets every tree shares, such as ``Button.button_left``.
        A layout cache filled in more than one step fails here within a few hundred calls per thread
        on a free-threaded build.
        """
        text = "shared text that wraps at every width it is given"
        widths = range(3, 40)
        expected = {width: urwid.Text(text).render((width,)).text for width in widths}
        shared = urwid.Text(text)
        barrier = threading.Barrier(THREADS)
        wrong: list[int] = []
        raised: list[BaseException] = []

        def worker(seed: int) -> None:
            try:
                barrier.wait(5)
                for n in range(500):
                    width = widths[(seed * 7 + n) % len(widths)]
                    if shared.render((width,)).text != expected[width]:
                        wrong.append(width)
            except BaseException as exc:  # noqa: BLE001  # re-raised on the test's thread below
                raised.append(exc)

        threads = [threading.Thread(target=worker, args=(seed,), daemon=True) for seed in range(THREADS)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(60)
        self.assertFalse([thread for thread in threads if thread.is_alive()], "a thread did not end")
        if raised:
            raise raised[0]
        self.assertEqual([], wrong)

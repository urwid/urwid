from __future__ import annotations

import time
import typing
import unittest
from unittest import mock

import urwid
from urwid.display import _raw_display_base, escape


class CopyCountingList(list[int]):
    """A list that counts the items copied by slicing it and by ``copy()``, and keeps counting in the copies."""

    def __init__(self, items: typing.Iterable[int], *, counter: list[int] | None = None) -> None:
        """Hold *items*, adding the copies to *counter*, a one-item list shared with the copies."""
        super().__init__(items)
        self.counter = [0] if counter is None else counter

    @typing.overload
    def __getitem__(self, index: typing.SupportsIndex) -> int: ...

    @typing.overload
    def __getitem__(self, index: slice) -> CopyCountingList: ...

    def __getitem__(self, index: typing.SupportsIndex | slice) -> int | CopyCountingList:
        """Return the item at *index*, or a counted copy of the slice *index*."""
        if isinstance(index, slice):
            copied = CopyCountingList(super().__getitem__(index), counter=self.counter)
            self.counter[0] += len(copied)
            return copied
        return super().__getitem__(index)

    def copy(self) -> CopyCountingList:
        """Return a counted copy."""
        self.counter[0] += len(self)
        return CopyCountingList(self, counter=self.counter)


class TestParseInput(unittest.TestCase):
    """Tests for ``parse_input``, which decodes the codes read from the terminal."""

    def test_burst_is_decoded_with_a_linear_number_of_copied_codes(self) -> None:
        """Decode a burst of input without copying the codes left after each key, which takes quadratic time."""
        s = urwid.display.raw.Screen()
        codes = CopyCountingList(b"a\x1b[B\xc3\xa9\x1b[<0;10;10M" * 300)

        keys, raw = s.parse_input(None, None, codes, wait_for_more=False)

        self.assertEqual(["a", "down", "é", ("mouse press", 1, 9, 9)] * 300, keys)
        self.assertEqual(codes, raw)
        self.assertLess(codes.counter[0], 10 * len(codes))

    def test_incomplete_sequence_waits_for_more_input(self) -> None:
        """Keep a sequence the codes end in the middle of for the next read, decoding it alone if none comes."""
        # an event loop or a callback that is false in a boolean context is used all the same: only None is "not given"
        for label, truthy in (("truthy", True), ("false in a boolean context", False)):
            with self.subTest(label):
                s = urwid.display.raw.Screen()
                event_loop = mock.MagicMock(**{"__bool__.return_value": truthy})
                callback = mock.MagicMock(**{"__bool__.return_value": truthy})

                self.assertIsNone(s.parse_input(event_loop, callback, [ord("a"), *b"\x1b[B", 27, ord("[")]))

                callback.assert_called_once_with(["a", "down"], [ord("a"), *b"\x1b[B"])
                self.assertEqual([27, ord("[")], s._partial_codes)
                event_loop.alarm.assert_called_once()
                delay, parse_incomplete_input = event_loop.alarm.call_args.args
                self.assertEqual(s.complete_wait, delay)

                # the next read starts with the codes still waiting
                with mock.patch.object(s, "_get_input_codes", return_value=[ord("A")]):
                    self.assertEqual([27, ord("["), ord("A")], s.get_available_raw_input())

                # with no more input before the alarm, the codes waiting are decoded as they are
                callback.reset_mock()
                s._partial_codes = [27, ord("[")]
                parse_incomplete_input()

                callback.assert_called_once_with(["meta ["], [27, ord("[")])
                self.assertEqual([], s._partial_codes)
                self.assertIsNone(s._input_timeout)

                # new input before the alarm removes it
                s.parse_input(event_loop, callback, [27, ord("[")])
                pending = s._input_timeout
                s.parse_input(event_loop, callback, [ord("A")])
                event_loop.remove_alarm.assert_called_once_with(pending)

    def test_alarm_handle_false_in_a_boolean_context(self) -> None:
        """Remove a pending escape-completion alarm whose handle is false in a boolean context, such as 0."""
        s = urwid.display.raw.Screen()
        event_loop = mock.Mock()
        event_loop.alarm.return_value = 0
        callback = mock.Mock()

        # new input before the alarm removes it
        s.parse_input(event_loop, callback, [27, ord("[")])
        s.parse_input(event_loop, callback, [ord("A")])
        event_loop.remove_alarm.assert_called_once_with(0)

        # so does unhooking the event loop
        s.parse_input(event_loop, callback, [27, ord("[")])
        event_loop.remove_alarm.reset_mock()
        s.unhook_event_loop(event_loop)
        event_loop.remove_alarm.assert_called_once_with(0)
        self.assertIsNone(s._input_timeout)

    def test_resize_throttle_waits_no_longer_than_the_caller_allows(self) -> None:
        """Wait for more input after repeated resizes only within max_wait, so an alarm due sooner is not held up."""
        # clock: time.monotonic() at the start and before each of the two waits for more input
        for label, max_wait, clock, expected in (
            ("waiting forever", None, [100.0], [0.125, 0.125]),
            ("no wait", 0, [100.0, 100.0, 100.0], [0, 0]),
            ("part of max_wait left", 0.3, [100.0, 100.25, 100.28], [0.05, 0.02]),
        ):
            with self.subTest(label):
                s = urwid.display.raw.Screen()
                s._started = True
                s.prev_input_resize = 2
                s.set_input_timeouts(max_wait)
                with (
                    mock.patch.object(s, "_wait_for_input_ready", return_value=[]) as wait,
                    mock.patch.object(s, "get_available_raw_input", return_value=[]),
                    mock.patch.object(s, "parse_input", return_value=(["window resize"], [])),
                    mock.patch.object(time, "monotonic", side_effect=clock),
                ):
                    self.assertEqual(["window resize"], s.get_input())
                waits = [call.args[0] for call in wait.call_args_list]
                self.assertEqual(max_wait, waits[0])
                for wanted, waited in zip(expected, waits[1:], strict=True):
                    self.assertAlmostEqual(wanted, waited)

    def test_max_wait_set_last_is_the_one_used(self) -> None:
        """Wait as long as the max_wait set last, also after a shorter one was set before it."""
        s = urwid.display.raw.Screen()
        s._started = True
        s.set_input_timeouts(0.05)
        s.set_input_timeouts(None)
        with (
            mock.patch.object(s, "_wait_for_input_ready", return_value=[]) as wait,
            mock.patch.object(s, "get_available_raw_input", return_value=[]),
        ):
            self.assertEqual([], s.get_input())
        wait.assert_called_once_with(None)

    def test_sequence_cut_short_is_decoded_alone_once_complete_wait_is_over(self) -> None:
        """Keep a sequence cut short for the next call, and decode it alone once none of it came by complete_wait.

        The next call waits only for the time left until then, so a caller waiting for input forever still gets it.
        """
        # clock: time.monotonic() at the start of each call and when the first call keeps the sequence;
        # one more read in the second call checks whether its deadline passed
        for label, later, clock, expected in (
            ("completed by the keys that follow", [ord("["), ord("A")], [100.0, 100.0, 100.0], ["up"]),
            ("decoded as it is when none follow", [], [100.0, 100.0, 100.0, 100.2], ["esc"]),
        ):
            with self.subTest(label):
                s = urwid.display.raw.Screen()
                s._started = True
                with (
                    mock.patch.object(s, "_wait_for_input_ready", return_value=[]) as wait,
                    mock.patch.object(s, "_get_input_codes", side_effect=[[27], later]),
                    mock.patch.object(time, "monotonic", side_effect=clock),
                ):
                    self.assertEqual([], s.get_input())
                    self.assertEqual(expected, s.get_input())

                # no max_wait: the first call waits forever, the second until complete_wait is over
                self.assertEqual([None, 0.125], [call.args[0] for call in wait.call_args_list])
                self.assertEqual([], s._partial_codes)

    def test_kept_sequence_waits_by_the_complete_wait_set_after_it_was_read(self) -> None:
        """A complete_wait set while a sequence is kept counts from the read that kept it."""
        s = urwid.display.raw.Screen()
        s._started = True
        # clock: the first call's start and its keeping of the Esc; the second call's start and its deadline check
        with (
            mock.patch.object(s, "_wait_for_input_ready", return_value=[]) as wait,
            mock.patch.object(s, "_get_input_codes", side_effect=[[27], []]),
            mock.patch.object(time, "monotonic", side_effect=[100.0, 100.0, 100.2, 100.2]),
        ):
            self.assertEqual([], s.get_input())
            s.set_input_timeouts(complete_wait=0.5)
            self.assertEqual([], s.get_input())

        self.assertAlmostEqual(0.3, wait.call_args_list[1].args[0])
        self.assertEqual([27], s._partial_codes)

    def test_sequence_cut_short_after_new_input_gets_its_own_complete_wait(self) -> None:
        """Give an Esc read after a decoded key the whole complete_wait, also when an Esc was kept before."""
        s = urwid.display.raw.Screen()
        s._started = True
        # clock: each call's start, and the reset of the deadline after the first two;
        # the third call checks the deadline once more
        clock = [100.0, 100.0, 100.1, 100.1, 100.15, 100.15]
        with (
            mock.patch.object(s, "_wait_for_input_ready", return_value=[]),
            mock.patch.object(s, "_get_input_codes", side_effect=[[27], [ord("a"), 27], []]),
            mock.patch.object(time, "monotonic", side_effect=clock),
        ):
            self.assertEqual([], s.get_input())
            self.assertEqual(["meta a"], s.get_input())
            self.assertEqual([], s.get_input())
        self.assertEqual([27], s._partial_codes)

    def test_sequence_cut_short_is_kept_past_a_shorter_max_wait(self) -> None:
        """Return nothing after max_wait and keep the sequence, when its complete_wait is not over yet."""
        s = urwid.display.raw.Screen()
        s._started = True
        s.set_input_timeouts(0.05)
        with (
            mock.patch.object(s, "_wait_for_input_ready", return_value=[]) as wait,
            mock.patch.object(s, "_get_input_codes", side_effect=[[27], []]),
            mock.patch.object(time, "monotonic", side_effect=[100.0, 100.0, 100.0, 100.05]),
        ):
            self.assertEqual([], s.get_input())
            self.assertEqual([], s.get_input())
        self.assertEqual([0.05, 0.05], [call.args[0] for call in wait.call_args_list])
        self.assertEqual([27], s._partial_codes)

    def test_resize_throttle_is_skipped_while_a_sequence_waits_for_its_rest(self) -> None:
        """Return a resize at once while a sequence cut short is kept, instead of waiting for more resizes."""
        s = urwid.display.raw.Screen()
        s._started = True
        s.prev_input_resize = 2
        s._partial_codes = [27]
        s._partial_read_time = time.monotonic() + 60
        with (
            mock.patch.object(s, "_wait_for_input_ready", return_value=[]) as wait,
            mock.patch.object(s, "get_available_raw_input", return_value=[27]),
            mock.patch.object(s, "parse_input", return_value=(["window resize"], [])),
        ):
            self.assertEqual(["window resize"], s.get_input())
        wait.assert_called_once()

    def test_sequence_kept_past_its_deadline_comes_before_later_keys(self) -> None:
        """Decode a sequence whose deadline passed before the call alone, ahead of the keys typed after it."""
        s = urwid.display.raw.Screen()
        s._started = True
        # clock: each call's start, and the deadline set by the first call
        with (
            mock.patch.object(s, "_wait_for_input_ready", return_value=[]) as wait,
            mock.patch.object(s, "_get_input_codes", side_effect=[[ord("x"), 27], [ord("a")]]),
            mock.patch.object(time, "monotonic", side_effect=[100.0, 100.0, 100.5]),
        ):
            self.assertEqual(["x"], s.get_input())
            self.assertEqual(["esc", "a"], s.get_input())
        self.assertEqual([None, 0.0], [call.args[0] for call in wait.call_args_list])

    def test_expired_sequence_leaves_the_resize_to_the_read_after_it(self) -> None:
        """Report a pending resize after the keys read in the same call, also when a kept sequence expired first.

        Whether input came before the resize is known only after this call's read, not from the previous one.
        """
        s = urwid.display.raw.Screen()
        s._started = True
        s._partial_codes = [27]
        s._partial_read_time = 0.0
        s._resized = True
        s._hold_resize = False  # left by the previous call's read
        with (
            mock.patch.object(s, "_wait_for_input_ready", return_value=[]),
            mock.patch.object(s, "_get_input_codes", return_value=[ord("a")]),
        ):
            self.assertEqual(["esc", "a", "window resize"], s.get_input())

    def test_resize_waits_for_the_input_typed_before_it(self) -> None:
        """Hold a resize back while input typed before it can still wait, and wake the input loop to read it."""
        s = urwid.display.raw.Screen()
        s._resized = True
        s._hold_resize = True

        keys, _raw = s.parse_input(None, None, [ord("a")])

        self.assertEqual(["a"], keys)
        self.assertTrue(s._resized)
        self.assertEqual(b"R", s._resize_pipe_rd.recv(16))

        s._hold_resize = False
        keys, _raw = s.parse_input(None, None, [ord("b")])

        self.assertEqual(["b", "window resize"], keys)
        self.assertFalse(s._resized)

    def test_resize_made_while_stopped_comes_before_the_keys(self) -> None:
        """Report a resize made while the screen was stopped before the keys read with it.

        It is not held back. A report of the same resize from a terminal with mode 2048 is already first and is not doubled.
        """
        report = [*escape.window_size_report(100, 30).encode()]
        for label, in_band_resize, codes in (
            ("key only", False, [ord("a")]),
            ("terminal report first", True, [*report, ord("a")]),
        ):
            with self.subTest(label):
                s = urwid.display.raw.Screen()
                s._in_band_resize = in_band_resize
                s._resized = s._resize_before_input = True
                s._hold_resize = True

                with mock.patch.object(s, "_cols_rows_before_report", return_value=(80, 24)):
                    keys, _raw = s.parse_input(None, None, codes)

                self.assertEqual(["window resize", "a"], keys)
                self.assertFalse(s._resized)
                self.assertFalse(s._resize_before_input)

    def test_window_size_report_is_a_resize_where_the_screen_sends_it(self) -> None:
        """Report a window size report as a resize in its place among the keys, on a screen that sends it.

        On any other screen it is dropped, so input that only looks like one cannot cause a redraw.
        """
        # Adjacent reports are one resize, as the resize flag merges them, also with a dropped query reply between.
        codes = [
            ord("a"),
            *escape.window_size_report(100, 30).encode(),
            *b"\x1b[?2004;1$y",
            *escape.window_size_report(120, 40).encode(),
            ord("b"),
        ]
        for in_band_resize, expected in ((True, ["a", "window resize", "b"]), (False, ["a", "b"])):
            with self.subTest(in_band_resize=in_band_resize):
                s = urwid.display.raw.Screen()
                s._in_band_resize = in_band_resize
                s.screen_buf = []

                with mock.patch.object(s, "_cols_rows_before_report", return_value=(80, 24)):
                    keys, _raw = s.parse_input(None, None, codes)

                self.assertEqual(expected, keys)
                self.assertEqual(None if in_band_resize else [], s.screen_buf)

    def test_window_size_report_of_the_current_size_is_not_a_resize(self) -> None:
        """Drop a report of the size the screen already has, such as the one sent when the mode is turned on."""
        s = urwid.display.raw.Screen()
        s._in_band_resize = True
        s.screen_buf = []

        with mock.patch.object(s, "_cols_rows_before_report", return_value=(80, 24)):
            keys, _raw = s.parse_input(None, None, [ord("a"), *escape.window_size_report(80, 24).encode()])

        self.assertEqual(["a"], keys)
        self.assertEqual([], s.screen_buf)

    def test_window_size_report_leaves_a_pending_sigwinch_alone(self) -> None:
        """Report a resize at the place of a report that changes the size, and leave a pending SIGWINCH pending.

        The SIGWINCH can come from a later change that sends no report.
        """
        for size, expected in (((100, 30), ["a", "window resize", "b"]), ((80, 24), ["a", "b"])):
            with self.subTest(size=size):
                s = urwid.display.raw.Screen()
                s._in_band_resize = True
                s._resized = True
                s._hold_resize = True

                with mock.patch.object(s, "_cols_rows_before_report", return_value=(80, 24)):
                    keys, _raw = s.parse_input(
                        None,
                        None,
                        [ord("a"), *escape.window_size_report(*size).encode(), ord("b")],
                    )

                self.assertEqual(expected, keys)
                self.assertTrue(s._resized)

    def test_resize_is_held_for_a_limited_number_of_passes(self) -> None:
        """Report a resize after a bounded number of passes, however long input keeps arriving."""
        s = urwid.display.raw.Screen()
        s._resized = True
        s._hold_resize = True

        passes = [s.parse_input(None, None, [ord("a")])[0] for _ in range(_raw_display_base._RESIZE_HOLD_PASSES + 1)]

        self.assertEqual([["a"]] * _raw_display_base._RESIZE_HOLD_PASSES + [["a", "window resize"]], passes)
        self.assertEqual(0, s._resize_held_passes)

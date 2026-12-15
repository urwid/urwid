from __future__ import annotations

import contextlib
import functools
import itertools
import sys
import threading
import time
import typing
import unittest
from unittest import mock

import urwid
from tests.display.raw_display.util import draw
from urwid.display import _raw_display_base, escape

if typing.TYPE_CHECKING:
    import types
    from collections.abc import Callable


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
                    mock.patch.object(s, "_parse_input", return_value=(["window resize"], [])),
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
            mock.patch.object(s, "_parse_input", return_value=(["window resize"], [])),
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
        The expired sequence's keys count as input after a resize the application has not handled yet,
        so the pending resize is not merged into that earlier one.
        """
        for label, codes, expected in (
            ("a key read after it", [ord("a")], ["esc", "a", "window resize"]),
            ("nothing read after it", [], ["esc", "window resize"]),
        ):
            with self.subTest(label):
                s = urwid.display.raw.Screen()
                s._started = True
                s._partial_codes = [27]
                s._partial_read_time = 0.0
                s._resized = True
                s._hold_resize = False  # left by the previous call's read
                s._resize_unhandled = True  # the previous call returned a resize last
                with (
                    mock.patch.object(s, "_wait_for_input_ready", return_value=[]),
                    mock.patch.object(s, "_get_input_codes", return_value=codes),
                ):
                    self.assertEqual(expected, s.get_input())

    def test_resize_after_a_kept_esc_goes_after_it_on_an_event_loop(self) -> None:
        """Report a resize after an Esc typed before it, in the pass the alarm at the Esc's deadline starts."""
        s = urwid.display.raw.Screen()
        s._resized = True
        event_loop = mock.Mock()
        self.addCleanup(event_loop.reset_mock)  # it keeps the alarm's pass, which keeps the screen
        callback = mock.Mock()

        s.parse_input(event_loop, callback, [ord("a"), 27])
        self.assertTrue(s._resized)
        _delay, decode_kept = event_loop.alarm.call_args.args
        decode_kept()

        self.assertEqual([["a"], ["esc", "window resize"]], [call.args[0] for call in callback.call_args_list])
        self.assertFalse(s._resized)

    def test_pass_without_new_input_keeps_the_deadline_of_the_kept_codes(self) -> None:
        """Decode a kept Esc complete_wait after the read that brought it.

        Wake-ups that give it back without new input do not move that time.
        A pass that reads more input gives the codes it keeps a full complete_wait again.
        """
        s = urwid.display.raw.Screen()
        event_loop = mock.Mock()
        self.addCleanup(event_loop.reset_mock)  # it keeps the alarm's pass, which keeps the screen
        now = [100.0]
        with mock.patch.object(time, "monotonic", side_effect=lambda: now[0]):
            s.parse_input(event_loop, mock.Mock(), [27])
            for _ in range(2):
                now[0] += s.complete_wait / 4
                # a wake-up, such as from a resize, reads no input: the pass gets back only the kept Esc
                s.parse_input(event_loop, mock.Mock(), [*s._partial_codes])
            waits_without_input = [call.args[0] for call in event_loop.alarm.call_args_list]
            s.parse_input(event_loop, mock.Mock(), [*s._partial_codes, ord("[")])

        complete_wait = s.complete_wait
        self.assertEqual(3, len(waits_without_input))
        for wanted, waited in zip(
            (complete_wait, complete_wait * 3 / 4, complete_wait / 2), waits_without_input, strict=True
        ):
            self.assertAlmostEqual(wanted, waited)
        self.assertAlmostEqual(complete_wait, event_loop.alarm.call_args.args[0])

    def test_resize_behind_a_kept_esc_waits_no_longer_than_complete_wait(self) -> None:
        """Report a resize held behind a kept Esc after the Esc, once the Esc's wait is over.

        Wake-ups that read no input do not move that time.
        """
        s = urwid.display.raw.Screen()
        s._resized = True
        event_loop = mock.Mock()
        self.addCleanup(event_loop.reset_mock)  # it keeps the alarm's pass, which keeps the screen
        callback = mock.Mock()
        now = [100.0]
        with mock.patch.object(time, "monotonic", side_effect=lambda: now[0]):
            for _ in range(3):
                # the Esc, then the same Esc kept by the pass before: a wake-up from a notification reads no input
                s.parse_input(event_loop, callback, [27])
                now[0] += s.complete_wait * 0.6

        self.assertEqual([[], [], ["esc", "window resize"]], [call.args[0] for call in callback.call_args_list])
        self.assertEqual([], s._partial_codes)

    def test_resize_after_a_kept_esc_is_not_held_without_a_callback(self) -> None:
        """Return the resize at once without a callback, as the alarm's pass then gives its keys to nothing."""
        s = urwid.display.raw.Screen()
        s._resized = True
        event_loop = mock.Mock()
        self.addCleanup(event_loop.reset_mock)  # it keeps the alarm's pass, which keeps the screen

        keys, _raw = s.parse_input(event_loop, None, [27])

        self.assertEqual(["window resize"], keys)

    def test_resize_after_a_kept_esc_goes_after_it_in_get_input(self) -> None:
        """Report a resize after an Esc typed before it, in the get_input() call that decodes the Esc."""
        s = urwid.display.raw.Screen()
        s._started = True
        s._resized = True
        with (
            mock.patch.object(s, "_wait_for_input_ready", return_value=[]),
            mock.patch.object(s, "_get_input_codes", side_effect=[[ord("a"), 27], []]),
        ):
            first = s.get_input()
            s._partial_read_time = 0.0  # the Esc's deadline is over by the next call
            second = s.get_input()

        self.assertEqual((["a"], ["esc", "window resize"]), (first, second))

    def test_resize_after_a_kept_esc_is_not_held_without_a_later_pass(self) -> None:
        """Report the resize at once when no event loop decodes the kept Esc later, as it may never be decoded."""
        s = urwid.display.raw.Screen()
        s._resized = True

        keys, _raw = s.parse_input(None, None, [ord("a"), 27])

        self.assertEqual(["a", "window resize"], keys)
        self.assertEqual([27], s._partial_codes)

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
                s._resize_before_input = True
                s._hold_resize = True

                with mock.patch.object(s, "_cols_rows_before_report", return_value=(80, 24)):
                    keys, _raw = s.parse_input(None, None, codes)

                self.assertEqual(["window resize", "a"], keys)
                self.assertFalse(s._resized)
                self.assertFalse(s._resize_before_input)

    def test_resize_made_while_stopped_goes_where_the_status_reply_is(self) -> None:
        """Report a resize made while the screen was stopped where the reply to the start's status request is.

        Input before the reply was sent by the terminal before the start, such as a click still on its way at the stop.
        The reply itself is not passed on, and a window size report before it already stands for the resize.
        """
        click = [*b"\x1b[<0;3;2M"]
        reply = [*b"\x1b[0n"]
        report = [*escape.window_size_report(100, 30).encode()]
        for label, codes, expected in (
            ("click before the reply", [*click, *reply, ord("a")], [("mouse press", 1, 2, 1), "window resize", "a"]),
            ("reply first", [*reply, *click], ["window resize", ("mouse press", 1, 2, 1)]),
            ("window size report first", [*report, *reply, ord("a")], ["window resize", "a"]),
        ):
            with self.subTest(label):
                s = urwid.display.raw.Screen()
                s._in_band_resize = True
                s._resize_at_status_reply = True
                s._status_requests = [time.monotonic()]

                with mock.patch.object(s, "_cols_rows_before_report", return_value=(80, 24)):
                    keys, _raw = s.parse_input(None, None, codes)

                self.assertEqual(expected, keys)
                self.assertFalse(s._resized)
                self.assertFalse(s._resize_at_status_reply)
                self.assertEqual([], s._status_requests)

    def test_resize_made_while_stopped_waits_for_the_status_reply(self) -> None:
        """Hold the resize while the reply has not come, with a wake-up at the end of its wait on an event loop."""
        s = urwid.display.raw.Screen()
        s._resize_at_status_reply = True
        s._status_requests = [time.monotonic()]
        event_loop = mock.Mock()

        keys, _raw = s.parse_input(event_loop, None, [ord("a")])
        keys2, _raw = s.parse_input(event_loop, None, [ord("b")])

        self.assertEqual((["a"], ["b"]), (keys, keys2))
        self.assertTrue(s._resize_at_status_reply)
        event_loop.alarm.assert_called_once()
        delay, callback = event_loop.alarm.call_args.args
        self.assertLessEqual(delay, _raw_display_base._STATUS_REPLY_TIMEOUT)
        callback()
        self.assertEqual(b"R", s._resize_pipe_rd.recv(16))
        event_loop.alarm.reset_mock()

        keys, _raw = s.parse_input(event_loop, None, [ord("c")])
        keys2, _raw = s.parse_input(event_loop, None, [*b"\x1b[0n"])

        # a pass after the alarm went off sets the next one
        self.assertEqual((["c"], ["window resize"]), (keys, keys2))
        event_loop.remove_alarm.assert_called_once_with(event_loop.alarm.return_value)

    def test_resize_made_while_stopped_without_a_status_reply(self) -> None:
        """Report the resize before the keys once the reply is overdue; a late reply is still not passed on.

        A status report after the reply was given up on for good is the application's own, and is passed on.
        """
        s = urwid.display.raw.Screen()
        s._resize_at_status_reply = True
        now = [100.0]
        s._status_requests = [now[0]]
        with mock.patch("time.monotonic", side_effect=lambda: now[0]):
            now[0] += _raw_display_base._STATUS_REPLY_TIMEOUT + 0.5
            self.assertEqual(["window resize", "a"], s.parse_input(None, None, [ord("a")])[0])
            self.assertEqual(["b"], s.parse_input(None, None, [*b"\x1b[0nb"])[0])
            s._status_requests = [now[0]]
            now[0] += _raw_display_base._STATUS_REPLY_KEPT + 0.5
            self.assertEqual(["status ok"], s.parse_input(None, None, [*b"\x1b[0n"])[0])

    def test_resize_made_while_stopped_after_a_lost_status_reply(self) -> None:
        """Take the first reply after a start as its answer when an earlier request lost its reply to a stop.

        The reply a second request still has coming is taken off the input as well.
        """
        s = urwid.display.raw.Screen()
        s._resize_at_status_reply = True
        now = time.monotonic()
        s._status_requests = [now - 1.0, now - 0.2]

        keys, _raw = s.parse_input(None, None, [ord("a"), *b"\x1b[0nb"])
        keys2, _raw = s.parse_input(None, None, [*b"\x1b[0nc"])

        self.assertEqual((["a", "window resize", "b"], ["c"]), (keys, keys2))
        self.assertEqual([], s._status_requests)

    def test_resize_told_of_while_the_waiting_one_is_reported_is_not_lost(self) -> None:
        """A resize the screen is told of after the pass read the flag goes to the next pass."""
        s = urwid.display.raw.Screen()
        s._resize_at_status_reply = True
        s._status_requests = [time.monotonic()]
        take_replies = s._take_status_replies

        def take_replies_then_resize(codes: list[typing.Any]) -> int | None:
            """Take the replies, then let a SIGWINCH handler run, as it can at any bytecode boundary."""
            reply_at = take_replies(codes)
            s.notify_resize()
            return reply_at

        with mock.patch.object(s, "_take_status_replies", side_effect=take_replies_then_resize):
            keys, _raw = s.parse_input(None, None, [ord("a"), *b"\x1b[0nb"])
        keys2, _raw = s.parse_input(None, None, [])

        self.assertEqual((["a", "window resize", "b"], ["window resize"]), (keys, keys2))

    def test_notification_interleaved_with_a_pass_is_reported_as_in_one_of_the_sequential_orders(self) -> None:
        """Report a notification that runs between two lines of a pass as if it ran before the pass or after it.

        A thread that notifies is paused before each line of notify_resize() in turn, and resumed before each line
        of the pass. Resuming it before its first line also stands for a signal handler that runs at that line.
        """
        codes_with_reply = [ord("a"), *b"\x1b[0n", ord("b")]
        states = (
            ("plain", {}, codes_with_reply),
            ("plain, input may wait", {"_hold_resize": True}, codes_with_reply),
            ("made while stopped, first", {"_resize_before_input": True}, codes_with_reply),
            ("made while stopped, at the reply", {"_resize_at_status_reply": True}, codes_with_reply),
            ("made while stopped, reply not come", {"_resize_at_status_reply": True}, [ord("a")]),
        )
        screen_class = urwid.display.raw.Screen

        def make_screen(flags: dict[str, bool], sockets: contextlib.ExitStack) -> urwid.display.raw.Screen:
            """Make a screen with a resize pending in the state *flags* set, whose sockets *sockets* closes."""
            s = screen_class()
            sockets.callback(s._resize_pipe_rd.close)
            sockets.callback(s._resize_pipe_wr.close)
            for name, value in flags.items():
                setattr(s, name, value)
            if flags.get("_resize_at_status_reply"):
                s._status_requests = [time.monotonic()]
            return s

        def traced(code: types.CodeType, on_line: Callable[[int], None]) -> Callable[..., typing.Any]:
            """Return a trace function that calls *on_line* with the count of lines of *code* run before the line."""
            lines = [0]

            def tracer(frame: types.FrameType, event: str, _arg: object) -> Callable[..., typing.Any] | None:
                if frame.f_code is not code:
                    return None
                if event == "line":
                    on_line(lines[0])
                    lines[0] += 1
                return tracer

            return tracer

        def run_passes(
            s: urwid.display.raw.Screen,
            codes: list[int],
            *,
            tracer: Callable[..., typing.Any] | None = None,
            after_first: Callable[[], None] | None = None,
        ) -> tuple[typing.Any, ...]:
            """Run a pass over *codes* and two empty passes, and return their keys and the resize flags left."""
            previous = sys.gettrace()
            sys.settrace(tracer)
            try:
                first = s.parse_input(None, None, codes)[0]
            finally:
                sys.settrace(previous)
            if after_first is not None:
                after_first()
            s._hold_resize = False  # a read that starts with a resize pending sets no hold
            later = []
            for _ in range(2):
                s._resize_unhandled = False  # a main loop draws after each batch of input
                later.append(s.parse_input(None, None, [])[0])
            second, third = later
            return (first, second, third, s._resized, s._resize_before_input, s._resize_at_status_reply)

        def count_lines(code: types.CodeType, call: Callable[[], object]) -> int:
            """Return the number of lines of *code* that run while *call* runs."""
            counted: list[int] = []
            previous = sys.gettrace()
            sys.settrace(traced(code, counted.append))
            try:
                call()
            finally:
                sys.settrace(previous)
            return len(counted)

        notify_code = screen_class.notify_resize.__code__
        # the pass itself: parse_input() only hands its arguments to it
        parse_code = screen_class._parse_input.__code__
        # each subtest closes its own screen's sockets: the subtests make hundreds of screens
        sockets = contextlib.ExitStack()
        self.addCleanup(sockets.close)
        notify_lines = count_lines(notify_code, make_screen({}, sockets).notify_resize)
        for label, flags, codes in states:
            before = make_screen(flags, sockets)
            before.notify_resize()
            after = make_screen(flags, sockets)
            sequential = [run_passes(before, codes), run_passes(after, codes, after_first=after.notify_resize)]
            counted = make_screen(flags, sockets)
            pass_lines = count_lines(parse_code, functools.partial(counted.parse_input, None, None, codes))
            for paused_at, resumed_at in itertools.product(range(notify_lines), range(pass_lines + 1)):
                with self.subTest(label, paused_at=paused_at, resumed_at=resumed_at), contextlib.ExitStack() as own:
                    s = make_screen(flags, own)
                    paused, resume = threading.Event(), threading.Event()
                    self.addCleanup(resume.set)

                    def pause(line: int, paused: threading.Event = paused, resume: threading.Event = resume) -> None:
                        if line == paused_at:
                            paused.set()
                            resume.wait(5)

                    def notify(s: urwid.display.raw.Screen = s, pause: Callable[[int], None] = pause) -> None:
                        sys.settrace(traced(notify_code, pause))
                        s.notify_resize()

                    notifier = threading.Thread(target=notify, daemon=True)
                    notifier.start()
                    self.assertTrue(paused.wait(5))

                    def finish_notifier(
                        resume: threading.Event = resume, notifier: threading.Thread = notifier
                    ) -> None:
                        resume.set()
                        notifier.join(5)

                    def resume_at(line: int, finish: Callable[[], None] = finish_notifier) -> None:
                        if line == resumed_at:
                            finish()

                    result = run_passes(
                        s,
                        codes,
                        tracer=traced(parse_code, resume_at),
                        # also when this pass runs fewer lines than the one counted
                        after_first=finish_notifier,
                    )

                    self.assertFalse(notifier.is_alive())
                    self.assertIn(result, sequential)

    def test_unhook_removes_the_status_reply_alarm(self) -> None:
        """An event loop that ends takes the alarm of the wait with it, and the next loop gets its own."""
        s = urwid.display.raw.Screen()
        s._resize_at_status_reply = True
        s._status_requests = [time.monotonic()]
        first, second = mock.Mock(), mock.Mock()
        s.parse_input(first, None, [ord("a")])

        s.unhook_event_loop(first)
        s.parse_input(second, None, [ord("b")])

        first.remove_alarm.assert_called_once_with(first.alarm.return_value)
        second.alarm.assert_called_once()

    def test_get_input_waits_no_longer_than_the_status_reply(self) -> None:
        """Wait for input no longer than the wait for the status reply, so an unanswered request ends the wait."""
        s = urwid.display.raw.Screen()
        s._started = True
        s.max_wait = None
        s._resize_at_status_reply = True
        # a fixed clock keeps the expected wait exact: with real clock values, sent + 2.0 - now can round above 2.0
        s._status_requests = [99.5]
        with (
            mock.patch.object(time, "monotonic", return_value=100.0),
            mock.patch.object(s, "_wait_for_input_ready", return_value=[]) as wait,
            mock.patch.object(s, "_get_input_codes", return_value=[]),
        ):
            s.get_input()

        (timeout,) = wait.call_args.args
        self.assertEqual(_raw_display_base._STATUS_REPLY_TIMEOUT - 0.5, timeout)

    def test_second_resize_while_the_first_waits_goes_after_the_keys(self) -> None:
        """A resize the screen is told of while one made while stopped waits is reported again, after the keys.

        The application then lays the keys out at the size between the two.
        """
        for label, at_reply, codes, expected in (
            ("before the keys", False, [ord("a")], ["window resize", "a", "window resize"]),
            ("at the status reply", True, [ord("a"), *b"\x1b[0nb"], ["a", "window resize", "b", "window resize"]),
        ):
            with self.subTest(label):
                s = urwid.display.raw.Screen()
                s._resize_before_input = not at_reply
                s._resize_at_status_reply = at_reply
                s._status_requests = [time.monotonic()] if at_reply else []

                s.notify_resize()
                keys, _raw = s.parse_input(None, None, codes)

                self.assertEqual(expected, keys)
                self.assertFalse(s._resized)
                self.assertFalse(s._resize_before_input or s._resize_at_status_reply)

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

    def test_resize_after_one_the_application_has_not_handled_is_dropped(self) -> None:
        """Drop a resize that follows a reported one with no input, no size read and no draw between them.

        A SIGWINCH held for the next pass, after a window size report the held pass gave, is such a second resize.
        A screen whose get_cols_rows() is replaced, by a subclass or on the screen, gets both,
        since its reads of the size are not seen.
        """

        class OwnSize(urwid.display.raw.Screen):
            """A screen that reads its size its own way, without the platform screen's get_cols_rows()."""

            def get_cols_rows(self) -> tuple[int, int]:
                """Return the size of the last window size report."""
                return self._reported_cols_rows or (80, 24)

        for label, screen_class, codes, handle, expected in (
            ("nothing between", urwid.display.raw.Screen, [], None, []),
            ("a key between", urwid.display.raw.Screen, [ord("a")], None, ["a", "window resize"]),
            ("the size read between", urwid.display.raw.Screen, [], "read", ["window resize"]),
            ("a frame drawn between", urwid.display.raw.Screen, [], "draw", ["window resize"]),
            ("its own size read between", OwnSize, [], "read", ["window resize"]),
            ("a replaced size read between", urwid.display.raw.Screen, [], "replaced read", ["window resize"]),
        ):
            with self.subTest(label):
                s = screen_class()
                s._in_band_resize = True
                s._resized = True
                s._hold_resize = True

                with mock.patch.object(s, "_cols_rows_before_report", return_value=(80, 24)):
                    first, _raw = s.parse_input(None, None, list(escape.window_size_report(100, 30).encode()))
                if handle == "read":
                    s.get_cols_rows()
                elif handle == "draw":
                    draw(s, urwid.SolidCanvas(" ", 100, 30))
                s._hold_resize = False
                if handle == "replaced read":
                    with mock.patch.object(s, "get_cols_rows", return_value=(100, 30)) as replaced:
                        replaced()
                        second, _raw = s.parse_input(None, None, codes)
                else:
                    second, _raw = s.parse_input(None, None, codes)

                self.assertEqual(["window resize"], first)
                self.assertEqual(expected, second)
                self.assertFalse(s._resized)

    def test_resize_is_held_for_a_limited_number_of_passes(self) -> None:
        """Report a resize after a bounded number of passes, however long input keeps arriving."""
        s = urwid.display.raw.Screen()
        s._resized = True
        s._hold_resize = True

        passes = [s.parse_input(None, None, [ord("a")])[0] for _ in range(_raw_display_base._RESIZE_HOLD_PASSES + 1)]

        self.assertEqual([["a"]] * _raw_display_base._RESIZE_HOLD_PASSES + [["a", "window resize"]], passes)
        self.assertEqual(0, s._resize_held_passes)

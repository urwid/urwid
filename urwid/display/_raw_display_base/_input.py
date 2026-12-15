# Urwid raw display module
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


"""Input reading and decoding of the raw display :class:`Screen`."""

from __future__ import annotations

import abc
import functools
import logging
import selectors
import time
import typing

from urwid import _deprecation
from urwid._selectors import read_selector
from urwid.display import escape
from urwid.display._raw_display_base._modes import _ModesScreen

if typing.TYPE_CHECKING:
    from collections.abc import Callable, Iterable, Sequence
    from typing import Literal

    from urwid import EventLoop
    from urwid.display._raw_display_base._base import SupportsFileno
    from urwid.display._raw_display_base._modes import _DecodedInput


# most input passes a resize waits for the input typed before it, so input that keeps coming cannot hold it forever
_RESIZE_HOLD_PASSES = 64
# seconds a resize made while the screen was stopped waits for the reply to the status request of the start
_STATUS_REPLY_TIMEOUT = 2.0
# seconds a reply to a status request is still taken off the input, also once the resize stopped waiting for it
_STATUS_REPLY_KEPT = 5.0


class _InputScreen(_ModesScreen):
    """Read the input of a raw display :class:`Screen` and decode it into keys, mouse events and reports."""

    __slots__ = ()

    # the platform screen's get_cols_rows(), whose reads clear _resize_unhandled
    _own_get_cols_rows: typing.ClassVar[Callable[..., tuple[int, int]] | None] = None

    @typing.overload
    def get_input(self, raw_keys: Literal[False]) -> _DecodedInput: ...

    @typing.overload
    def get_input(self, raw_keys: Literal[True]) -> tuple[_DecodedInput, list[int]]: ...

    def get_input(self, raw_keys: bool = False) -> _DecodedInput | tuple[_DecodedInput, list[int]]:
        r"""Return pending input as a list.

        :param raw_keys: return raw keycodes as well as translated versions
        :raises RuntimeError: the screen has not been started.
        :raises InputClosedError: the input reached end of file.

        This function will immediately return all the input since the
        last time it was called.  If there is no input pending it will
        wait before returning an empty list.  The wait time may be
        configured with the set_input_timeouts function.

        A key that can begin a longer sequence, such as Esc, is kept until the rest of the sequence arrives
        or *complete_wait* is over, so the list can be empty before *max_wait* is over.

        If raw_keys is False (default) this function will return a list
        of keys pressed.  If raw_keys is True this function will return
        a ( keys pressed, raw keycodes ) tuple instead.

        Examples of keys returned:

        * ASCII printable characters:  :kbd:`space`, :kbd:`a`, :kbd:`0`, :kbd:`A`, :kbd:`-`, :kbd:`/`
        * ASCII control characters:  :kbd:`tab`, :kbd:`enter`
        * Escape sequences:  :kbd:`up`, :kbd:`page up`, :kbd:`home`, :kbd:`insert`, :kbd:`f1`
        * Key combinations:  :kbd:`shift f1`, :kbd:`meta a`, :kbd:`ctrl b`
        * Window events:  ``"window resize"``

        Other characters, decoded from the terminal encoding (UTF-8, or a single- or double-byte encoding):

        * Unicode characters: "\u00a5", "\u253c", "\u4e2d"

        Examples of mouse events returned:

        * Mouse button press: ('mouse press', 1, 15, 13),
                              ('meta mouse press', 2, 17, 23)
        * Mouse drag: ('mouse drag', 1, 16, 13),
                      ('mouse drag', 1, 17, 13),
                      ('ctrl mouse drag', 1, 18, 13)
        * Mouse button release: ('mouse release', 0, 18, 13),
                                ('ctrl mouse release', 0, 17, 23)

        The button number is a :class:`~urwid.MouseButton` value.
        """
        logger = self.logger.getChild("get_input")
        if not self._started:
            raise RuntimeError

        now = time.monotonic()
        # counted with the complete_wait in effect now, which set_input_timeouts() may have changed since the read
        partial_deadline = self._partial_read_time + self.complete_wait
        # The waits for more input after a resize end by the time max_wait would have ended.
        deadline = None if self.max_wait is None else now + self.max_wait
        partial: list[int] = self._partial_codes
        keys: _DecodedInput = []
        raw: list[int] = []
        wait = self.max_wait
        if partial and now >= partial_deadline:
            # Its deadline passed before this call: it is decoded alone, ahead of the input that came since.
            # A pending resize is left to the parse after the read, which knows whether input came before it.
            self._partial_codes = []
            keys, _consumed = self._decode_codes(partial, wait_for_more=False)
            if keys:
                # these keys come before the input parse_input() returns now
                self._resize_unhandled = keys[-1] == "window resize"
            raw = partial
            partial = []
            wait = 0.0
        elif partial:
            # the rest of a sequence cut short is waited for only until its deadline
            left = max(0.0, partial_deadline - now)
            wait = left if wait is None else min(wait, left)
        if self._resize_at_status_reply and self._status_requests:
            # a resize that waits for the status reply is reported once the wait ends, with or without input
            left = max(0.0, self._status_requests[-1] + _STATUS_REPLY_TIMEOUT - now)
            wait = left if wait is None else min(wait, left)
        self._wait_for_input_ready(wait)
        codes = self.get_available_raw_input()
        read_new = len(codes) > len(partial)
        # a sequence cut short, with no more of it by its deadline, is decoded as it is
        expired = bool(partial) and not read_new and time.monotonic() >= partial_deadline
        new_keys, new_raw = self._parse_input(
            None,
            None,
            codes,
            wait_for_more=not expired,
            kept_codes_decoded_later=True,
        )
        keys = [*keys, *new_keys]
        raw = [*raw, *new_raw]

        # Avoid pegging CPU at 100% when slowly resizing; not while a sequence cut short waits for its rest
        if keys == ["window resize"] and self.prev_input_resize and not self._partial_codes:
            logger.debug('get_input: got "window resize" > 1 times. Enable throttling for resize.')
            for _ in range(2):
                wait = self.resize_wait
                if deadline is not None:
                    wait = min(wait, max(0.0, deadline - time.monotonic()))
                self._wait_for_input_ready(wait)
                new_codes = self.get_available_raw_input()
                read_new = read_new or bool(new_codes)
                new_keys, new_raw = self._parse_input(
                    None,
                    None,
                    new_codes,
                    wait_for_more=True,
                    kept_codes_decoded_later=True,
                )
                raw += new_raw
                if new_keys and new_keys != ["window resize"]:
                    if "window resize" in new_keys:
                        keys = new_keys
                    else:
                        keys.extend(new_keys)
                    break

        if keys == ["window resize"]:
            self.prev_input_resize = 2
        elif self.prev_input_resize == 2 and not keys:
            self.prev_input_resize = 1
        else:
            self.prev_input_resize = 0

        # each read that leaves a sequence cut short gives it complete_wait to arrive whole
        if self._partial_codes and read_new:
            self._partial_read_time = time.monotonic()

        if raw_keys:
            return keys, raw
        return keys

    def get_input_descriptors(self) -> list[SupportsFileno | int]:
        """Return a list of integer file descriptors that should be polled in external event loops.

        Used to check for user input. Use this method if you are implementing your own event loop.

        This method is only called by `hook_event_loop`, so if you override
        that, you can safely ignore this.
        """
        if not self._started:
            return []

        fd_list: list[SupportsFileno | int] = [self._resize_pipe_rd]

        if (input_io := self._term_input_io) is not None:
            fd_list.append(input_io)
        return fd_list

    _current_event_loop_handles: Sequence[typing.Any] = ()

    @abc.abstractmethod
    def unhook_event_loop(self, event_loop: EventLoop) -> None:
        """Remove any hooks added by hook_event_loop."""

    @abc.abstractmethod
    def hook_event_loop(
        self,
        event_loop: EventLoop,
        callback: Callable[[_DecodedInput, list[int]], typing.Any],
    ) -> None:
        """Register the given callback with the event loop, to be called with new input whenever it's available.

        The callback should be passed a list of processed keys and a list of unprocessed keycodes.

        Subclasses may wish to use parse_input to wrap the callback.

        .. deprecated:: 5.0
            A subclass that defines ``get_input_nonblocking()`` is still polled through it.
            Override :meth:`get_available_raw_input` instead. This API will be removed in version 7.0.
        """

    _input_timeout: typing.Any = None

    def _make_legacy_input_wrapper(
        self,
        event_loop: EventLoop,
        callback: Callable[[_DecodedInput, list[int]], typing.Any],
    ) -> Callable[[], None]:
        """Support old Screen classes that still have a get_input_nonblocking and expect it to work.

        :warns DeprecationWarning: always, since overriding ``get_input_nonblocking()`` is deprecated.
        """
        _deprecation.warn(
            f"{self.__class__.__module__}.{self.__class__.__qualname__} defines get_input_nonblocking(). "
            "Override get_available_raw_input() instead.",
            since="5.0",
            removed_in="7.0",
        )

        @functools.wraps(callback)
        def wrapper() -> None:
            if self._input_timeout is not None:
                event_loop.remove_alarm(self._input_timeout)
                self._input_timeout = None

            timeout, keys, raw = self.get_input_nonblocking()  # type: ignore[attr-defined]  # pylint: disable=no-member
            if timeout is not None:
                self._input_timeout = event_loop.alarm(timeout, wrapper)

            callback(keys, raw)

        return wrapper

    def _get_input_codes(self) -> list[int]:
        return list(self._get_keyboard_codes())

    def get_available_raw_input(self) -> list[int]:
        """
        Return any currently available input. Does not block.

        This method is only used by the default `hook_event_loop`
        implementation; you can safely ignore it if you implement your own.

        :raises InputClosedError: the input reached end of file.
        """
        logger = self.logger.getChild("get_available_raw_input")
        codes = [*self._partial_codes, *self._get_input_codes()]
        self._partial_codes = []

        # clean out the pipe used to signal external event loops
        # that a resize has occurred
        with selectors.DefaultSelector() as selector:
            selector.register(self._resize_pipe_rd, selectors.EVENT_READ)
            present_resize_flag = selector.select(0)  # nonblocking
            while present_resize_flag:
                logger.debug("Resize signal received. Cleaning socket.")
                # Argument "size" is maximum buffer size to read. Since we're emptying, set it reasonably big.
                self._resize_pipe_rd.recv(128)
                present_resize_flag = selector.select(0)

        return codes

    @typing.overload
    def parse_input(
        self,
        event_loop: EventLoop | None,
        callback: None,
        codes: list[int],
        wait_for_more: bool = ...,
    ) -> tuple[_DecodedInput, list[int]]: ...

    @typing.overload
    def parse_input(
        self,
        event_loop: EventLoop | None,
        callback: Callable[[_DecodedInput, list[int]], typing.Any],
        codes: list[int],
        wait_for_more: bool = ...,
    ) -> None: ...

    def parse_input(
        self,
        event_loop: EventLoop | None,
        callback: Callable[[_DecodedInput, list[int]], typing.Any] | None,
        codes: list[int],
        wait_for_more: bool = True,
    ) -> tuple[_DecodedInput, list[int]] | None:
        """
        Read any available input from get_available_raw_input, parses it into keys, and calls the given callback.

        The current implementation tries to avoid any assumptions about what
        the screen or event loop look like; it only deals with parsing keycodes
        and setting a timeout when an incomplete one is detected.

        A terminal resize is reported as ``"window resize"`` after the input typed before it.
        When the last read of this screen's own input can have left such input waiting,
        the resize is held for a later call and the input loop is woken to read it.
        When a sequence cut short, such as an Esc, is kept and *event_loop* is given,
        the resize is held for the call that decodes it, on more input or on the alarm at its deadline.

        A resize made while the screen was stopped has its own place:

        - where the reply to the status request of the start is, when the start sent one;
          it is held until the reply is read, and goes before the input once the reply is overdue;
        - otherwise before all the input read with it, unless input from before the stop was still waiting.

        A resize the screen is told of while such a resize waits is reported again, after the input read with it.

        A resize first in the codes is dropped when the input returned last ended with one,
        and the application has neither read the size nor drawn a frame since:
        it reads the size for its next frame either way.
        A screen whose ``get_cols_rows()`` is replaced, as by a subclass, gets every resize.

        Where a pending resize goes::

            no resize pending ............................................ the keys as decoded
            waits for the status reply, none read yet, not overdue ........ held; an alarm ends the wait
            input typed before it can still wait, passes left ............. held; the input loop is woken
            a sequence kept for a later call, passes left ................. held until it is decoded
            made while stopped, the start sent a status request ........... at the reply, or first when overdue
            made while stopped, no request ................................ first
            otherwise ..................................................... last
            and a second resize told of while it waited ................... again, last
            first, after a resize the application has not read or drawn ... dropped

        `codes` is a list of keycodes: the integer values of the input bytes, or curses key codes.
        """
        output_codes, raw_codes = self._parse_input(
            event_loop,
            callback,
            codes,
            wait_for_more=wait_for_more,
            # the alarm's pass gives its keys only to a callback
            kept_codes_decoded_later=event_loop is not None and callback is not None,
        )
        if callback is not None:
            callback(output_codes, raw_codes)
            return None
        return output_codes, raw_codes

    def _parse_input(
        self,
        event_loop: EventLoop | None,
        callback: Callable[[_DecodedInput, list[int]], typing.Any] | None,
        codes: list[int],
        *,
        wait_for_more: bool,
        kept_codes_decoded_later: bool,
    ) -> tuple[_DecodedInput, list[int]]:
        """Decode *codes* and place a pending resize among them, as :meth:`parse_input` describes.

        :param event_loop: the loop that gets the alarm of the codes kept, or None.
        :param callback: what that alarm's pass gives its keys to.
        :param codes: the keycodes to decode.
        :param wait_for_more: keep a sequence cut short for more input instead of decoding it as it is.
        :param kept_codes_decoded_later: a later pass decodes the codes kept, on more input or at their deadline,
            so a plain resize waits for that pass and goes after them.
        :returns: the decoded keys with the resize placed, and the raw codes they were decoded from.
        """
        logger = self.logger.getChild("parse_input")

        # Note: event_loop may be None for 100% synchronous support, only used
        # by get_input.  Not documented because you shouldn't be doing it.
        if self._input_timeout is not None and event_loop is not None:
            event_loop.remove_alarm(self._input_timeout)
            self._input_timeout = None
        kept_before, self._partial_alarm = self._partial_alarm, None
        # A pass that read no new input, such as one a resize woke, gets back only the codes the alarm was for:
        # their wait counts from the read that brought them.
        read_time = kept_before[1] if kept_before is not None and kept_before[0] == tuple(codes) else None
        if read_time is not None and time.monotonic() - read_time >= self.complete_wait:
            # their wait is over: they are decoded as they are, ahead of any input read after them
            wait_for_more = False

        output_codes, consumed = self._decode_codes(codes, wait_for_more=wait_for_more)
        raw_codes = codes[:consumed]
        partial_codes = self._partial_codes = codes[consumed:]
        if partial_codes:
            # Set a timer to wait for the rest of the input; if it goes off
            # without any new input having come in, use the partial input
            def _parse_incomplete_input() -> None:
                self._input_timeout = None
                self._partial_codes = []
                self.parse_input(event_loop, callback, partial_codes, wait_for_more=False)

            if event_loop is not None:
                now = time.monotonic()
                if read_time is None:
                    read_time = now
                self._partial_alarm = (tuple(partial_codes), read_time)
                left = read_time + self.complete_wait - now
                self._input_timeout = event_loop.alarm(max(0.0, left), _parse_incomplete_input)

        # formats the whole input burst, so it is skipped unless the record is emitted
        if logger.isEnabledFor(logging.DEBUG):
            logger.debug(f"Decoded codes: {output_codes!r}, raw codes: {raw_codes!r}")

        # read once: a notification after this read stays set for the next pass
        notified = self._resized
        # written only in this thread: a resize made while the screen was stopped, with its own place in the input
        before_input = self._resize_before_input
        at_reply = self._resize_at_status_reply
        reply_at = self._take_status_replies(output_codes)
        waiting = bool(self._status_requests) and (
            time.monotonic() - self._status_requests[-1] <= _STATUS_REPLY_TIMEOUT
        )
        held_since = self._resize_held_since
        can_wait_for_kept_codes = (
            bool(partial_codes)
            and kept_codes_decoded_later
            and self._resize_held_passes < _RESIZE_HOLD_PASSES
            # new input that leaves a sequence kept gives it a full complete_wait again, so the hold has its own
            and (held_since is None or time.monotonic() - held_since < self.complete_wait)
        )
        if at_reply and reply_at is None and waiting:
            # Input the terminal sent before the start can still come: report the resize where the reply is.
            if event_loop is not None and self._status_reply_alarm is None:
                left = _STATUS_REPLY_TIMEOUT - (time.monotonic() - self._status_requests[-1])
                self._status_reply_alarm = (event_loop, event_loop.alarm(max(0.0, left), self._on_status_reply_alarm))
        elif (
            notified
            and self._hold_resize
            and not (before_input or at_reply)
            and self._resize_held_passes < _RESIZE_HOLD_PASSES
        ):
            # Input typed before the resize can still wait: report the resize after it, in a pass this wake-up starts.
            self._resize_held_passes += 1
            self._wake_input_loop()
        elif notified and can_wait_for_kept_codes and not (before_input or at_reply):
            # The kept codes were typed before the resize: the pass that decodes them reports the resize after them.
            self._resize_held_passes += 1
            if self._resize_held_since is None:
                self._resize_held_since = time.monotonic()
            logger.debug('Holding "window resize" until the codes kept are decoded')
        elif notified or before_input or at_reply:
            self._resize_held_passes = 0
            self._resize_held_since = None
            if notified:
                self._resized = False
            self._resize_before_input = self._resize_at_status_reply = False
            self._cancel_status_reply_alarm()
            # The system's size is the newer one now: a terminal without mode 2048, such as one a multiplexer session
            # was attached to, reports its size this way only.
            self._reported_cols_rows = None
            self.screen_buf = None
            self._text_area_check = True
            self._send_text_area_query()
            if at_reply:
                # A window size report up to the reply's place stands for this resize. A reply overdue puts it first.
                position = reply_at or 0
                if "window resize" not in output_codes[: position + 1]:
                    output_codes.insert(position, "window resize")
            elif before_input and output_codes[:1] != ["window resize"]:
                # A report from the terminal can already be first. A report after the keys gives a second resize.
                output_codes.insert(0, "window resize")
            # a resize told of while one made while stopped waited goes after the input, as a plain one does
            if notified and output_codes[-1:] != ["window resize"]:
                output_codes.append("window resize")
            logger.debug('Added "window resize" to the codes')

        size_read = self.get_cols_rows
        if (
            self._resize_unhandled
            and output_codes[:1] == ["window resize"]
            # only the reads of this screen's own get_cols_rows() are known to clear the flag
            and type(self)._own_get_cols_rows is not None
            and getattr(size_read, "__func__", None) is type(self)._own_get_cols_rows
            and getattr(size_read, "__self__", None) is self
        ):
            del output_codes[0]
            logger.debug('Dropped a "window resize" that follows one the application has not handled')
        if output_codes:
            self._resize_unhandled = output_codes[-1] == "window resize"
        return output_codes, raw_codes

    def _take_status_replies(self, codes: _DecodedInput) -> int | None:
        """Remove the replies to this screen's own status requests from *codes*, one per request.

        A stop and a start discard a reply that has arrived, so an earlier request can stay unanswered.
        The first reply after a start is therefore taken as the answer to it, and a late reply to an earlier request
        puts the resize only earlier.
        A request is given up on once it waited longer than :data:`_STATUS_REPLY_KEPT`,
        so a status report after that is the application's own and stays.

        :returns: the place in *codes* where the first reply was, or None when none is among them.
        """
        if not self._status_requests:
            return None
        now = time.monotonic()
        self._status_requests = [sent for sent in self._status_requests if now - sent <= _STATUS_REPLY_KEPT]
        first_reply_at = None
        index = 0
        while self._status_requests and index < len(codes):
            if codes[index] == "status ok":
                del codes[index]
                self._status_requests.pop(0)
                if first_reply_at is None:
                    first_reply_at = index
            else:
                index += 1
        return first_reply_at

    def _cancel_status_reply_alarm(self) -> None:
        """Remove the alarm that ends the wait for the status reply, from the event loop it was set on."""
        if self._status_reply_alarm is not None:
            alarm_loop, alarm = self._status_reply_alarm
            self._status_reply_alarm = None
            alarm_loop.remove_alarm(alarm)

    def _on_status_reply_alarm(self) -> None:
        """Wake the input loop once the wait for the status reply ended, so the resize is reported without input."""
        self._status_reply_alarm = None
        self._wake_input_loop()

    def _decode_codes(self, codes: list[int], *, wait_for_more: bool) -> tuple[_DecodedInput, int]:
        """Decode *codes* into keys with the terminal reports applied.

        A pending resize is left to the caller.

        :returns: the keys, and the number of codes they were decoded from.
        """
        decoded, consumed = escape.decode_input(codes, wait_for_more, keyboard_protocol=self._keyboard_protocol_enabled)
        reported = self._apply_window_size_reports(self._apply_terminal_reports(decoded))
        return self._apply_frame_origin(self._drop_past_end_mouse_events(reported)), consumed

    def _wait_for_input_ready(self, timeout: float | None) -> list[int]:
        logger = self.logger.getChild("wait_for_input_ready")
        fd_list = self.get_input_descriptors()

        logger.debug(f"Waiting for input: descriptors={fd_list!r}, timeout={timeout!r}")
        with read_selector((fd, None) for fd in fd_list) as selector:
            ready = selector.select(timeout)

        logger.debug(f"Input ready: {ready}")

        return [event.fd for event, _ in ready]

    @abc.abstractmethod
    def _read_raw_input(self, timeout: float) -> Iterable[int]: ...

    def _get_keyboard_codes(self) -> Iterable[int]:
        return self._read_raw_input(0)

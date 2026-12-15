# Urwid signal dispatching
#    Copyright (C) 2004-2012  Ian Ward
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


"""Signal registration and delivery between widgets and other objects."""

from __future__ import annotations

import abc
import itertools
import typing
import weakref

from urwid import _callback_lock

if typing.TYPE_CHECKING:
    from collections.abc import Callable, Collection, Container, Hashable, Iterable

    _T = typing.TypeVar("_T")


class MetaSignals(abc.ABCMeta):
    """Register the list of signals in the class variable signals, including signals in superclasses."""

    def __init__(
        cls,
        name: str,
        bases: tuple[type, ...],
        d: dict[str, typing.Any],
    ) -> None:
        """Collect `signals` from the new class and its superclasses into the new class's own list."""
        signals = d.get("signals", [])
        for superclass in cls.__bases__:
            signals.extend(getattr(superclass, "signals", []))
        signals = list(dict.fromkeys(signals).keys())
        d["signals"] = signals
        register_signal(cls, signals)
        super().__init__(name, bases, d)


def setdefaultattr(obj: typing.Any, name: str, value: _T) -> _T:
    """Return the existing attribute ``name`` on ``obj``, setting it to ``value`` first if missing."""
    # like dict.setdefault() for object attributes
    if hasattr(obj, name):
        return typing.cast("_T", getattr(obj, name))
    setattr(obj, name, value)
    return value


class Key:
    """Minimal class, whose only purpose is to produce objects with a unique hash."""

    __slots__ = ()


if typing.TYPE_CHECKING:
    # ``weak_args`` (converted to weakrefs) and ``user_args`` as prepared by ``_prepare_user_args``.
    _UserArgs = tuple[Collection[weakref.ReferenceType[typing.Any]], Collection[typing.Any]]
    # A single connected handler: (key, callback, legacy user_arg, prepared args).
    _SignalHandler = tuple[Key, Callable[..., typing.Any], typing.Any, _UserArgs]
    # Per-sender storage attached to ``obj`` under ``Signals._signal_attr``.
    # Each signal's handlers are stored as a tuple rather than a list, and replaced
    # (rather than mutated in place) on connect/disconnect, so that ``emit`` can iterate
    # its snapshot directly without copying, even if a handler connects or disconnects
    # from within a callback while that iteration is in progress.
    _SignalStore = dict[Hashable, tuple[_SignalHandler, ...]]


class Signals:
    """Registry of signal-emitting classes and the handlers connected to their signals."""

    _signal_attr = "_urwid_signals"  # attribute to attach to signal senders

    def __init__(self) -> None:
        """Initialize with no signal-emitting classes registered yet."""
        # Weak keys, so that a class created at run time is not kept alive by having signals.
        self._supported: weakref.WeakKeyDictionary[MetaSignals, Container[Hashable]] = weakref.WeakKeyDictionary()
        # Guards each read-modify-write of a sender's handlers.
        # A weak argument's callback disconnects on whichever thread collects the argument, also inside connect().
        self._lock = _callback_lock.LOCK

    def register(self, sig_cls: MetaSignals, signals: Container[Hashable]) -> None:
        """Register the signals `sig_cls` objects may send.

        This function must be called for a class before connecting any
        signal callbacks or emitting any signals from that class' objects.

        :param sig_cls: the class of an object that will be sending signals
        :param signals: a list of signals that may be sent, typically each signal is represented by a string
        """
        self._supported[sig_cls] = signals

    def connect(
        self,
        obj: typing.Any,
        name: Hashable,
        callback: Callable[..., typing.Any],
        user_arg: typing.Any = None,
        *,
        weak_args: Iterable[typing.Any] = (),
        user_args: Iterable[typing.Any] = (),
    ) -> Key:
        """Connect `callback` to `obj`'s `name` signal.

        :param obj: the object sending a signal
        :param name: the signal to listen for, typically a string
        :param callback: the function to call when that signal is sent
        :param user_arg: additional argument to callback
                         (appended after the arguments passed when the signal is emitted).
                         If None no arguments will be added.
                         This is the legacy form of passing user data, and new code should use user_args.
                         It is not deprecated: it is too widely used to be removed,
                         and the widgets' own ``user_data`` arguments (``Button(on_press=..., user_data=...)``)
                         rely on its order.
        :param weak_args: additional arguments passed to the callback
                          (before any arguments passed when the signal
                          is emitted and before any user_args).

                          These arguments are stored as weak references
                          (but converted back into their original value
                          before passing them to callback) to prevent
                          any objects referenced (indirectly) from
                          weak_args from being kept alive just because
                          they are referenced by this signal handler.
        :param user_args: additional arguments to pass to the callback,
                          (before any arguments passed when the signal
                          is emitted but after any weak_args).
        :returns: a key associated with this signal handler,
            which can be used to disconnect the signal later on using urwid.disconnect_signal_by_key.
            Alternatively, the signal handler can also be disconnected by calling urwid.disconnect_signal,
            which doesn't need this key.
        :raises NameError: *obj* does not support a signal called *name*.

        When a matching signal is sent, callback will be called. The
        arguments it receives will be the weak_args and user_args passed at connect
        time (as individual arguments) followed by all the positional
        parameters sent with the signal, and then by user_arg when it is not None.

        As an example of using weak_args, consider the following snippet:

        >>> import urwid
        >>> debug = urwid.Text("")
        >>> def handler(widget, newtext):
        ...     debug.set_text("Edit widget changed to %s" % newtext)
        >>> edit = urwid.Edit("")
        >>> key = urwid.connect_signal(edit, "change", handler)

        If you now build some interface using "edit" and "debug", the
        "debug" widget will show whatever you type in the "edit" widget.
        However, if you remove all references to the "debug" widget, it
        will still be kept alive by the signal handler. This because the
        signal handler is a closure that (implicitly) references the
        "edit" widget. If you want to allow the "debug" widget to be
        garbage collected, you can create a "fake" or "weak" closure
        (it's not really a closure, since it doesn't reference any
        outside variables, so it's just a dynamic function):

        >>> debug = urwid.Text("")
        >>> def handler(weak_debug, widget, newtext):
        ...     weak_debug.set_text("Edit widget changed to %s" % newtext)
        >>> edit = urwid.Edit("")
        >>> key = urwid.connect_signal(edit, "change", handler, weak_args=[debug])

        Here the weak_debug parameter in print_debug is the value passed
        in the weak_args list to connect_signal. Note that the
        weak_debug value passed is not a weak reference anymore, the
        signals code transparently dereferences the weakref parameter
        before passing it to print_debug.
        """
        sig_cls = obj.__class__
        if name not in self._supported.get(sig_cls, ()):
            raise NameError(f"No such signal {name!r} for object {obj!r}")

        # Just generate an arbitrary (but unique) key
        key = Key()

        # Remove the signal handler when any of the weakref'd arguments
        # are garbage collected. Note that this can happen _at any time_,
        # including while ``emit`` is iterating another handler's tuple for
        # this same signal; that tuple is replaced rather than mutated in
        # place (see ``_SignalStore`` above), so such an in-progress
        # iteration is unaffected.
        # We let the callback keep a weakref to the object as well, to
        # prevent a circular reference between the handler and the
        # object (via the weakrefs, which keep strong references to
        # their callbacks) from existing.
        obj_weak = weakref.ref(obj)

        def weakref_callback(_ref: weakref.ReferenceType[typing.Any]) -> None:
            if (o := obj_weak()) is not None:
                self.disconnect_by_key(o, name, key)

        user_args = self._prepare_user_args(weak_args, user_args, weakref_callback)
        with self._lock:
            signals: _SignalStore = setdefaultattr(obj, self._signal_attr, {})
            signals[name] = (*signals.get(name, ()), (key, callback, user_arg, user_args))
            self._drop_dead_handlers(signals, name)

        return key

    def _prepare_user_args(
        self,
        weak_args: Iterable[_T] = (),
        user_args: Iterable[typing.Any] = (),
        callback: Callable[[weakref.ReferenceType[_T]], typing.Any] | None = None,
    ) -> tuple[Collection[weakref.ReferenceType[_T]], Collection[typing.Any]]:
        # Turn weak_args into weakrefs and prepend them to user_args
        w_args = tuple(weakref.ref(w_arg, callback) for w_arg in weak_args)
        args = tuple(user_args)
        return (w_args, args)

    def disconnect(
        self,
        obj: typing.Any,
        name: Hashable,
        callback: Callable[..., typing.Any],
        user_arg: typing.Any = None,
        *,
        weak_args: Iterable[typing.Any] = (),
        user_args: Iterable[typing.Any] = (),
    ) -> None:
        """Remove a callback from the list connected to a signal with connect_signal().

        The arguments passed should be exactly the same as those passed to connect_signal().

        If the callback is not connected or already disconnected, this function will simply do nothing.

        :param obj: the object to disconnect the signal from
        :param name: the signal to disconnect, typically a string
        :param callback: the callback function passed to connect_signal
        :param user_arg: the user_arg parameter passed to connect_signal
        :param weak_args: the weak_args parameter passed to connect_signal
        :param user_args: the user_args parameter passed to connect_signal
        """
        with self._lock:
            signals: _SignalStore = setdefaultattr(obj, self._signal_attr, {})
        if name not in signals:
            return None

        handlers = signals[name]

        # Do the same processing as in connect, so we can compare the
        # resulting tuple.
        user_args = self._prepare_user_args(weak_args, user_args)

        # Remove the given handler
        for h in handlers:
            if h[1:] == (callback, user_arg, user_args):
                return self.disconnect_by_key(obj, name, h[0])
        return None

    def disconnect_by_key(self, obj: typing.Any, name: Hashable, key: Key) -> None:
        """Remove a callback from the list connected to a signal with connect_signal().

        The key passed should be the value returned by connect_signal().

        If the callback is not connected or already disconnected, this function will simply do nothing.

        :param obj: the object to disconnect the signal from
        :param name: the signal to disconnect, typically a string
        :param key: the key for this signal handler, as returned by
                    connect_signal().
        """
        with self._lock:
            signals: _SignalStore = setdefaultattr(obj, self._signal_attr, {})
            handlers = signals.get(name, ())
            signals[name] = tuple(h for h in handlers if h[0] is not key)
            self._drop_dead_handlers(signals, name)

    def _drop_dead_handlers(self, signals: _SignalStore, name: Hashable) -> None:
        """Remove the handlers of `name` that have a garbage-collected weak argument.

        A weak argument's callback can run between another update's read and write of these handlers.
        That write then restores the handler the callback removed.
        A weak argument never comes back to life, so the loop stops once no handler has a dead one.
        """
        while any(w() is None for h in signals[name] for w in h[3][0]):
            signals[name] = tuple(h for h in signals[name] if all(w() is not None for w in h[3][0]))

    def emit(self, obj: typing.Any, name: Hashable, *args: typing.Any) -> bool:
        """Call each of the callbacks connected to this signal with the args arguments as positional parameters.

        :param obj: the object sending a signal
        :param name: the signal to send, typically a string
        :param args: zero or more positional arguments to pass to the signal callback functions
        :returns: True if any of the callbacks returned True.
        """
        result = False
        handlers = getattr(obj, self._signal_attr, {}).get(name, ())
        for _key, callback, user_arg, (weak_args, user_args) in handlers:
            result |= self._call_callback(callback, user_arg, weak_args, user_args, args)
        return result

    def _call_callback(
        self,
        callback: Callable[..., typing.Any],  # we cannot use type signature here due to args decomposition
        user_arg: typing.Any,
        weak_args: Iterable[weakref.ReferenceType[typing.Any]],
        user_args: Iterable[typing.Any],
        emit_args: Iterable[typing.Any],
    ) -> bool:
        args_to_pass = []
        for w_arg in weak_args:
            if (real_arg := w_arg()) is not None:
                args_to_pass.append(real_arg)
            else:
                # de-referenced
                return False

        # The legacy user_arg argument is added to the end instead of the beginning.
        args = itertools.chain(args_to_pass, user_args, emit_args, (user_arg,) if user_arg is not None else ())

        return bool(callback(*args))


_signals = Signals()
emit_signal = _signals.emit
register_signal = _signals.register
connect_signal = _signals.connect
disconnect_signal = _signals.disconnect
disconnect_signal_by_key = _signals.disconnect_by_key

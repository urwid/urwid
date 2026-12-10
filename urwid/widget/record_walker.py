# Urwid RecordListWalker class
#    Copyright (C) 2026  urwid contributors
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

"""A list walker over records, which builds the widget of a record only when its position is asked for."""

from __future__ import annotations

import collections
import contextlib
import typing

from .container import _WeakCallback
from .list_walker import ListWalker, ListWalkerError, _set_focus
from .monitored_list import MonitoredFocusList, _trim_ends, _trim_to_maxlen

if typing.TYPE_CHECKING:
    from collections.abc import Callable, Collection, Hashable, Iterable, Iterator, Sequence

    from _typeshed import SupportsRichComparison

    # the records a change removes, the keys of the records it adds, and the records it adds
    _Pending = tuple[list[typing.Any], list[Hashable], Collection[typing.Any]]

_T = typing.TypeVar("_T")
_W = typing.TypeVar("_W")

if typing.TYPE_CHECKING:

    class _Load(typing.Protocol[_T]):
        """Reads a lazy source: the records after *anchor*, or before it."""

        def __call__(self, anchor: _T | None, count: int, /, *, before: bool) -> Iterable[_T]: ...


__all__ = ("RecordListWalker",)

# How many get_focus() passes the view estimate remembers.
# A render makes 2 of them, or 7 under a ScrollBar, and a key with its render up to 17.
_PASSES: typing.Final = 32


class _Records(MonitoredFocusList[_T]):
    """The records of a :class:`RecordListWalker`.

    The walker checks every change before it applies and sets the focus after it.
    The walker is notified once per change, after the trim to the most records it keeps.
    """

    def __init__(
        self,
        items: list[_T],
        *,
        focus: int,
        follow_end: bool,
        maxlen: int | None,
        check: Callable[[tuple[int, int, int], Collection[_T]], tuple[int | None, _Pending] | None],
        apply: Callable[[_Pending, int, int], None],
        notify: Callable[[], None],
        keep: Callable[[], int | None],
    ) -> None:
        """Hold *items*; *check*, *apply*, *notify* and *keep* are the walker's, held weakly.

        *apply* runs right after a change, before its focus callbacks.
        It gets what *check* returned, and the number of records the change removes at the top and at the bottom
        as the trim to *maxlen*.
        *notify* runs once per change, after its trim.
        *keep* returns how many records the trim keeps at least, past *maxlen*.
        """
        super().__init__(items, focus=focus, follow_end=follow_end)
        self._maxlen = maxlen
        self._check = check
        self._apply = apply
        self._notify = notify
        self._keep = keep
        # what check returned for the change being applied, with its first position and the number of records added
        self._pending: tuple[_Pending | None, tuple[int, int]] | None = None
        # a change is being applied, and whether it was
        self._applying = False
        self._applied = False
        # the records the trim being made removes at the top and at the bottom
        self._trim = (0, 0)

    def set_modified_callback(self, callback: Callable[[], typing.Any]) -> typing.NoReturn:
        """Raise :exc:`NotImplementedError`: the walker sends ``"modified"`` for its records.

        :raises NotImplementedError: always
        """
        raise NotImplementedError('Use connect_signal(walker, "modified", ...) instead.')

    def set_validate_contents_modified(
        self,
        callback: Callable[[tuple[int, int, int], Collection[_T]], int | None],
    ) -> typing.NoReturn:
        """Raise :exc:`NotImplementedError`: the walker validates its records itself.

        :raises NotImplementedError: always
        """
        raise NotImplementedError("The records of a RecordListWalker are validated by the walker.")

    def _validate_contents_modified(self, indices: tuple[int, int, int], new_items: Collection[_T]) -> int | None:
        """Check the change with the walker and return the focus it sets.

        :raises ListWalkerError: two records would have one key.
        """
        result = self._check(indices, new_items)
        changed = range(*indices)
        change = (min(changed) if changed else indices[0], len(new_items))
        if result is None:  # the walker is gone, and the trim to maxlen still needs the change
            self._pending = (None, change)
            return None
        focus, pending = result
        self._pending = (pending, change)
        return focus

    def _modified(self) -> None:
        # MonitoredFocusList calls it only from _modify, which notifies the walker once at its end
        self._applied = True

    def _modify(self, focus: typing.Any, change: typing.Any, /, *args: typing.Any, **kwargs: typing.Any) -> typing.Any:
        """Apply a change and the trim to maxlen it causes, then notify the walker once."""
        pending, self._pending = self._pending, None
        trim, self._trim = self._trim, (0, 0)

        def apply() -> typing.Any:
            result = change(*args, **kwargs)
            if pending is not None and pending[0] is not None:
                self._apply(pending[0], *trim)
            return result

        if self._applying:  # the trim below, notified together with the change that caused it
            return super()._modify(focus, apply)
        self._applying = True
        self._applied = False
        try:
            return super()._modify(focus, apply)
        finally:
            try:
                # also when a callback raised: the change is applied by then, and must not stay past maxlen
                # a reordering changes no number of records, so it is never trimmed
                if self._applied and self._maxlen is not None and pending is not None:
                    limit = max(self._maxlen, self._keep() or 0)
                    self._trim = _trim_ends(len(self), limit, pending[1])
                    _trim_to_maxlen(self, limit, pending[1])
            finally:
                self._trim = (0, 0)
                self._applying = False
                if self._applied:
                    self._notify()


class RecordListWalker(ListWalker[int, _W], typing.Generic[_T, _W]):
    """A list walker over records, which builds the widget of a record when a list box asks for its position.

    The walker owns the list of records, :attr:`records`.
    The application adds, removes, replaces, sorts and filters records by changing that list,
    and the walker keeps the focus on the same record through each change.

    A position is an index of :attr:`records`, except with a lazy source, see below.
    A record is identified by its key, the result of *key*, or by the record object itself without *key*.

    Widgets are views of the records:

    - The widget of a record is built by *widget* the first time its position is asked for.
    - Built widgets are kept in a cache by key, and the least recently used one is dropped first.
    - A cached widget is used again only while the record at its key is the same object.
      Replacing a record builds its widget again when it is next shown; :meth:`refresh` does it for a record changed
      in place.
    - A container widget built again for the same key takes the focus position of the widget it replaces.

    A widget can be dropped at any time while it is off screen, so what the user changes in a widget is written to its
    record, or to application state by key, by the widget itself, for example in a ``"postchange"`` handler.
    The widget in focus is never dropped.

    With *load*, the records come from a lazy source, such as a log file too large to read at once:

    - :attr:`records` holds the records loaded so far, a window of the source that *maxlen* bounds.
    - Moving past either end of the window loads *chunk* records there, and drops records at the other end.
      A load keeps the record in focus and the records on screen, so the window can pass *maxlen* by two views.
      The view is learned from recent renders, so after the list box grows taller,
      the focus can move during the next renders until the walker has seen the new height.
    - :kbd:`Home` and :kbd:`End` load the first or the last records of the source in place of the window,
      and :meth:`load_at` loads the records around one record of the source.
    - A position counts from the first record of the first window loaded, so loading never changes the position of
      a record still loaded, and positions before that first record are negative.

    >>> import urwid
    >>> fruit = [{"name": "apple", "price": 3}, {"name": "pear", "price": 4}]
    >>> walker = urwid.RecordListWalker(fruit, lambda item: urwid.Text(item["name"]), key=lambda item: item["name"])
    >>> walker.focus_key = "pear"
    >>> walker.records[:] = [{"name": "apricot", "price": 5}, *({**item} for item in fruit)]
    >>> walker.get_focus()[1], walker.focus_key
    (2, 'pear')
    >>> walker[2].text
    'pear'
    """

    __slots__ = (
        "_by_key",
        "_cache",
        "_cache_size",
        "_chunk",
        "_estimate",
        "_first",
        "_head",
        "_kept",
        "_key",
        "_load",
        "_loaded",
        "_loading",
        "_locate",
        "_maxlen",
        "_passes",
        "_records",
        "_seen",
        "_tail",
        "_widget",
        "wrap_around",
    )

    def __init__(
        self,
        records: Iterable[_T],
        widget: Callable[[_T], _W],
        *,
        key: Callable[[_T], Hashable] | None = None,
        cache: int = 1024,
        maxlen: int | None = None,
        follow_end: bool = False,
        wrap_around: bool = False,
        load: _Load[_T] | None = None,
        chunk: int = 256,
        estimate: Callable[[_T], tuple[int, int]] | None = None,
        locate: Callable[[int], _T | None] | None = None,
    ) -> None:
        """Hold a copy of *records* and build their widgets with *widget*.

        :param records: the initial records; with *maxlen*, only the last *maxlen* of them are kept.
            With *load*, they are the first window of the source, and none means the source is read when first shown.
        :param widget: returns the widget of one record: any widget for a :class:`ListBox`.
        :param key: returns the key of a record, a hashable value that is unique among the records and does not
            change while the record is in them. ``None`` identifies a record by the object itself.
        :param cache: the most widgets kept.
            The walker keeps at least four times the widgets a recent render asked for,
            so a render that measures every record raises the limit until a few renders have not done it.
        :param maxlen: the most records kept, see :attr:`records`; ``None`` keeps every record.
        :param follow_end: if true, records added after a focused last record take the focus,
            see :attr:`MonitoredFocusList.follow_end`; the initial focus is then on the last record,
            and a lazy source is first read from its end.
        :param wrap_around: if true, moving past one end of the records continues at the other end.
        :param load: reads a lazy source: ``load(anchor, count, before=False)`` returns up to *count* records that
            follow the record *anchor* in the source, and with ``before=True`` the records that precede it.
            *anchor* is ``None`` for the first records of the source, or its last records with ``before=True``.
            Fewer than *count* records mean that end of the source is reached.
            It is called on the loop thread while a list box renders, so it reads a local file, not the network.
        :param chunk: how many records *load* is asked for at a time.
        :param estimate: for a scroll bar over a lazy source: returns the estimated index of a record in the source
            and the estimated number of records in the source.
        :param locate: the reverse of *estimate*: returns the record at an estimated index,
            and ``None`` for an empty source.
            A click on a scroll bar with ``scroll_by_focus=True`` then shows that record at once,
            instead of reading the source up to it.
        :raises ValueError: *cache* or *maxlen* is not an int of at least 0, or *chunk* not one of at least 1.
            With *load*, *maxlen* is below twice *chunk*, or *wrap_around* is true.
            *estimate* comes without *load*, or *locate* without *estimate*.
        :raises ListWalkerError: two records have one key, or one record object is given twice without *key*.
        """
        for name, value, least in (
            ("cache", cache, 0),
            ("maxlen", 0 if maxlen is None else maxlen, 0),
            ("chunk", chunk, 1),
        ):
            if not isinstance(value, int) or isinstance(value, bool) or value < least:
                raise ValueError(f"{name} must be an int >= {least}, not {value!r}")
        if load is None and estimate is not None:
            raise ValueError("estimate is for a lazy source, given by load")
        if estimate is None and locate is not None:
            raise ValueError("locate is the reverse of estimate, which is not given")
        if load is not None and maxlen is not None and maxlen < 2 * chunk:
            # a smaller window could drop the records a load was made for
            raise ValueError(f"maxlen must be at least twice chunk with load, not {maxlen} for {chunk}")
        if load is not None and wrap_around:
            raise ValueError("A lazy source cannot wrap around")
        self._widget = widget
        self._key = key
        self._cache_size = cache
        self.wrap_around = wrap_around
        self._load = load
        self._chunk = chunk
        self._estimate = estimate
        self._locate = locate
        self._maxlen = maxlen
        # the position of the first record; changed only by loading a lazy source
        self._first = 0
        # the records reach the first and the last record of the source; unknown for a lazy source until loaded
        self._head = self._tail = load is None
        # records are being loaded, which changes nothing a list box shows, so no "modified" is sent
        self._loading = False
        # the first position and the ends the records being loaded give, applied by _apply() once they are changed
        self._loaded: tuple[int, bool, bool] | None = None
        # how many records the trim of the load being made keeps at least, so the focus and the view stay loaded
        self._kept = 0
        # key -> (record, widget, stale); a stale widget is built again at the next request
        self._cache: collections.OrderedDict[Hashable, tuple[typing.Any, _W, bool]] = collections.OrderedDict()
        # the positions asked for since the last get_focus(), and how many there were in each of the passes before
        self._seen: set[int] = set()
        self._passes: collections.deque[int] = collections.deque(maxlen=_PASSES)
        items = list(records if maxlen is None else collections.deque(records, maxlen))
        # key -> record, for every record; empty while the initial keys are checked against each other
        self._by_key: dict[Hashable, _T] = {}
        self._by_key = dict(zip(self._new_keys(items, None), items, strict=True))
        self._records: MonitoredFocusList[_T] = _Records(
            items,
            focus=len(items) - 1 if follow_end and items else 0,
            follow_end=follow_end,
            maxlen=maxlen,
            # weakly, so the records do not keep the walker alive
            check=_WeakCallback(self, type(self)._check),
            apply=_WeakCallback(self, type(self)._apply),
            notify=_WeakCallback(self, type(self)._changed),
            keep=_WeakCallback(self, type(self)._keep_at_least),
        )

    @property
    def records(self) -> MonitoredFocusList[_T]:
        """The records, a list the walker owns.

        Change it with the usual list operations: ``append``, ``insert``, ``del``, slice assignment, ``sort``.
        A filter is ``walker.records[:] = [record for record in every_record if ...]``.

        - Each change is checked before it applies; a change that would give two records one key raises
          :exc:`ListWalkerError` and leaves the records as they were.
        - With *maxlen*, the records past it go at the end farther from the change,
          the top when both are as far: an append drops the first records, and an insert at position 0 the last ones.
        - The walker sends one ``"modified"`` per change, after the focus is settled.

        The focus stays on the same record object, and on the same key when a change replaces the record in focus
        by a new one with that key.
        When the key in focus is gone, the last position keeps the focus when it had it.
        Otherwise a removal of some records gives the focus to the record after them, or the last record,
        and a replacement of every record keeps the focus at its position, limited to the new length.
        Records added to an empty list take the focus at the first one, or at the last one with *follow_end*.

        With a lazy source, the records are the window the walker loaded, and the source decides what is in it:
        the application changes records in place and calls :meth:`refresh`, and calls :meth:`load_more` when the
        source grew.
        """
        return self._records

    @property
    def focus_key(self) -> Hashable:
        """The key of the record in focus, the record itself without *key*.

        Setting it moves the focus to the record with that key.

        :raises IndexError: there are no records, when read.
        :raises KeyError: no record has the key, when set.
        """
        focus = self._records.focus
        if focus is None:
            raise IndexError("No records, so no key in focus")
        record = self._records[focus]
        return record if self._key is None else self._key(record)

    @focus_key.setter
    def focus_key(self, key: Hashable) -> None:
        self.set_focus(self.position(key))

    def position(self, key: Hashable) -> int:
        """Return the position of the record with *key*, which is the record itself without *key*.

        It searches the records, so it is linear in their number.
        A lazy source is not read: only the records loaded are searched.

        :raises KeyError: no record has the key.
        """
        try:
            record = self._by_key[id(key) if self._key is None else key]
        except KeyError:
            raise KeyError(key) from None
        return self._first + next(index for index, item in enumerate(self._records) if item is record)

    def refresh(self, *keys: Hashable) -> None:
        """Build the widgets of the records with *keys* again when they are next shown, then send ``"modified"``.

        It is for a record changed in place.
        A record replaced by a new object needs no refresh.

        :param keys: the keys of the records, the records themselves without *key*; none means every record,
            for a widget that depends on something outside its record.
        :raises KeyError: no record has one of the keys; nothing is refreshed then.
        """
        if not keys:
            self._cache = collections.OrderedDict(
                (key, (record, widget, True)) for key, (record, widget, _stale) in self._cache.items()
            )
        else:
            internal = [id(key) if self._key is None else key for key in keys]
            for key, own in zip(keys, internal, strict=True):
                if own not in self._by_key:
                    raise KeyError(key)
            for own in internal:
                if (entry := self._cache.get(own)) is not None:
                    self._cache[own] = (entry[0], entry[1], True)
        self._modified()

    def sort(self, *, key: Callable[[_T], SupportsRichComparison], reverse: bool = False) -> None:
        """Sort the records in place, keeping the focus on the same record.

        No widget is built again.

        :param key: returns the value a record is sorted by.
        :param reverse: sort in descending order.
        """
        self._records.sort(key=key, reverse=reverse)

    def load_more(self) -> bool:
        """Load the records a lazy source added after its last record, when the records loaded reach it.

        With *follow_end* and the focus on the last record, the focus moves to the new last record.
        Records loaded past *maxlen* drop the first ones.

        :returns: whether records were added.
        :raises ListWalkerError: the walker has no lazy source.
        """
        if self._load is None:
            raise ListWalkerError("load_more() needs a lazy source, given by load")
        if not self._tail:
            return False  # the source gives the new records when the list reaches them
        self._tail = False
        # the position after the last record, which only added records move
        end = self._first + len(self._records)
        try:
            while not self._tail and self._load_after(follow=True):
                pass
        finally:
            added = self._first + len(self._records) != end
            if added:
                self._modified()
        return added

    def load_at(self, record: _T) -> None:
        """Replace the records of a lazy source with *record*, which takes the focus, then send ``"modified"``.

        It shows a place in the middle of the source, such as a line found by its number.
        The records around it are loaded as they are shown.

        :param record: a record of the source, as *load* returns it, so that *load* reads on from it.
        :raises ListWalkerError: the walker has no lazy source.
        """
        if self._load is None:
            raise ListWalkerError("load_at() needs a lazy source, given by load")
        self._replace([record], head=False, tail=False)

    def _changed(self) -> None:
        """Send ``"modified"`` for a change of the records, unless they are being loaded."""
        if not self._loading:
            self._modified()

    def _keep_at_least(self) -> int:
        """Return how many records the trim of the load being made keeps at least."""
        return self._kept

    def _protected(self, added: int, *, before: bool) -> int:
        """Return how many records a load of *added* records keeps, so the focus and the current render stay loaded.

        The records kept reach from the end the load adds at to the farthest such record.
        They are at most *maxlen* and two typical renders, so a walk far from the focus drops it.
        A typical render is the lower median of the recent passes that asked for more than the focus,
        so a rare pass over every record does not raise it.
        Before any such pass, the current pass counts.
        After the list box grows taller, the median lags behind the new height for a few renders.
        """
        loaded = self._records
        maxlen = self._maxlen
        last = self._first + len(loaded) - 1
        protected = [position for position in self._seen if self._first <= position <= last]
        if loaded.focus is not None:
            protected.append(self._first + loaded.focus)
        if maxlen is None or not protected:
            return 0
        span = max(protected) - self._first + 1 if before else last - min(protected) + 1
        renders = sorted(count for count in self._passes if count > 1)
        view = 2 * renders[(len(renders) - 1) // 2] if renders else len(self._seen)
        return min(span + added, maxlen + view)

    def _add(self, records: Sequence[_T], *, before: bool, follow: bool, head: bool, tail: bool) -> None:
        """Add records loaded from the source at the end of the records, or at their start, without "modified".

        :param follow: records added at the end take the focus with *follow_end*, as for :meth:`load_more`.
            Records a list box reaches by scrolling leave the focus where it is.
        :param head: the records start at the first record of the source once *records* are added.
        :param tail: the records end at the last record of the source once *records* are added.
        """
        loaded = self._records
        follow_end = loaded.follow_end
        # a load made by a focus callback of an outer load gives the outer one back what it set
        kept, loading = self._kept, self._loading
        # the first records loaded take the positions from 0
        shift = len(records) if before and loaded else 0
        self._kept = self._protected(len(records), before=before)
        self._loading = True
        self._loaded = (self._first - shift, head, tail)
        try:
            if before:
                loaded[0:0] = records
            else:
                loaded.follow_end = follow_end and follow
                loaded.extend(records)
        finally:
            loaded.follow_end = follow_end
            self._loading, self._kept = loading, kept
            self._loaded = None

    def _load_after(self, *, follow: bool = False) -> bool:
        """Load the records after the last one, or the first records of the source when there are none.

        :param follow: the focus follows the new records with *follow_end*, see :meth:`_add`.
        :returns: whether records were added.
        """
        if self._tail or self._load is None:
            return False
        anchor = self._records[-1] if self._records else None
        new = list(self._load(anchor, self._chunk, before=False))
        self._add(new, before=False, follow=follow, head=self._head or anchor is None, tail=len(new) < self._chunk)
        return bool(new)

    def _load_before(self) -> bool:
        """Load the records before the first one, or the last records of the source when there are none.

        :returns: whether records were added.
        """
        if self._head or self._load is None:
            return False
        anchor = self._records[0] if self._records else None
        new = list(self._load(anchor, self._chunk, before=True))
        self._add(new, before=True, follow=False, head=len(new) < self._chunk, tail=self._tail or anchor is None)
        return bool(new)

    def _start(self) -> None:
        """Load the first records of a lazy source that has none loaded, the last ones with *follow_end*."""
        if not self._records and not (self._head and self._tail):
            if self._records.follow_end:
                self._load_before()
            else:
                self._load_after()

    def _jump(self, *, end: bool) -> None:
        """Replace the records with the first records of the lazy source, or its last records, unless loaded."""
        if self._load is None or (self._tail if end else self._head):
            return
        new = list(self._load(None, self._chunk, before=end))
        self._replace(new, head=not end or len(new) < self._chunk, tail=end or len(new) < self._chunk)

    def _replace(self, records: list[_T], *, head: bool, tail: bool) -> None:
        """Replace the records of a lazy source, whose positions then count from the first of them again.

        :param head: the records start at the first record of the source.
        :param tail: the records end at the last record of the source.
        """
        self._loaded = (0, head, tail)
        loading, self._loading = self._loading, True
        try:
            self._records[:] = records
        finally:
            self._loading = loading
            # _apply() took the state once the records were replaced, also when a focus callback raised
            replaced, self._loaded = self._loaded is None, None
            if replaced:
                self._modified()

    def _index(self, position: int) -> int | None:
        """Return the index in the records of *position*, loading a lazy source up to it.

        :returns: ``None`` for a position past either end of the source.
        """
        self._start()
        while position - self._first >= len(self._records):
            if not self._load_after():
                return None
        while position < self._first:
            if not self._load_before():
                return None
        return position - self._first

    def _key_of(self, record: _T) -> Hashable:
        """Return the key of *record*, its ``id()`` without *key*."""
        return id(record) if self._key is None else self._key(record)

    def _new_keys(self, new_items: Collection[_T], removed: set[int] | None) -> list[Hashable]:
        """Return the keys of records to add, while the records whose ``id()`` is in *removed* go.

        :param removed: ``None`` when every record goes.
        :raises ListWalkerError: two records would have one key.
        """
        keys: list[Hashable] = (
            [id(item) for item in new_items] if self._key is None else [self._key(item) for item in new_items]
        )
        if removed is None and len(set(keys)) == len(keys):
            return keys
        by_key = self._by_key
        seen: set[Hashable] = set()
        for item, key in zip(new_items, keys, strict=True):
            if key in seen or (removed is not None and key in by_key and id(by_key[key]) not in removed):
                if self._key is None:
                    raise ListWalkerError(f"{item!r} would be in the records twice")
                raise ListWalkerError(f"Two records would have the key {key!r}")
            seen.add(key)
        return keys

    def _check(
        self,
        indices: tuple[int, int, int],
        new_items: Collection[_T],
    ) -> tuple[int | None, _Pending]:
        """Check a change of the records and return the focus after it, ``None`` for the rule of the records list.

        :returns: the focus, and what :meth:`_apply` updates once the change has applied.
        :raises ListWalkerError: two records would have one key.
        """
        records = self._records
        removed = range(*indices)
        start, stop, step = indices
        # slice.indices() gives a stop of -1 for a negative step that reaches index 0, which is not a slice stop
        removed_records = records[start:stop] if step == 1 else [records[index] for index in removed]
        every = len(removed_records) == len(records)
        keys = self._new_keys(new_items, None if every else {id(record) for record in removed_records})
        pending = (removed_records, keys, new_items)
        new_len = len(records) - len(removed) + len(new_items)
        focus = records.focus
        if focus is None:
            return (new_len - 1 if records.follow_end and new_len else 0), pending
        if focus not in removed:
            return None, pending
        try:
            index = keys.index(self._key_of(records[focus]))
        except ValueError:
            pass
        else:
            return (removed.start + index if removed.step == 1 else removed[index]), pending
        if focus == len(records) - 1:
            return max(new_len - 1, 0), pending
        # the record after the removed ones, or the last record, as MonitoredFocusList moves the focus
        return None, pending

    def _apply(self, pending: _Pending, top: int, bottom: int) -> None:
        """Update the keys, the positions and the ends after a change checked by :meth:`_check`.

        It runs before the focus callbacks of the change, so a load they make starts from the state the change gives.

        :param pending: what :meth:`_check` returned for the change.
        :param top: the records the change removes at the top as the trim to maxlen.
        :param bottom: the records the change removes at the bottom as the trim to maxlen.
        """
        if self._loaded is not None:
            (self._first, self._head, self._tail), self._loaded = self._loaded, None
        if self._load is not None:
            if top:
                self._first += top
                self._head = False
            if bottom:
                self._tail = False
        removed, keys, new_items = pending
        if len(removed) == len(self._by_key):
            self._by_key = dict(zip(keys, new_items, strict=True))
            return
        for record in removed:
            del self._by_key[self._key_of(record)]
        self._by_key.update(zip(keys, new_items, strict=True))

    def _widget_at(self, index: int, *, render: bool) -> _W:
        """Return the widget of the record at *index* in the records, building it unless the cache has it.

        :param render: the position is asked for through the list walker interface, so it counts towards the view.
        """
        if render:
            self._seen.add(self._first + index)
        record = self._records[index]
        key = self._key_of(record)
        entry = self._cache.get(key)
        if entry is not None and entry[0] is record and not entry[2]:
            self._cache.move_to_end(key)
            return entry[1]
        widget = self._widget(record)
        if entry is not None:
            old: typing.Any = entry[1]
            new: typing.Any = widget
            with contextlib.suppress(IndexError, KeyError):
                new.focus_position = old.focus_position
        self._cache[key] = (record, widget, False)
        self._cache.move_to_end(key)
        limit = max(self._cache_size, 4 * max(self._passes, default=0), 4 * len(self._seen), 1)
        if len(self._cache) > limit:
            focus = self._records.focus
            keep = None if focus is None else self._key_of(self._records[focus])
            while len(self._cache) > limit:
                dropped, dropped_entry = self._cache.popitem(last=False)
                if dropped == keep:
                    self._cache[dropped] = dropped_entry
        return widget

    def __len__(self) -> int:
        """Return the number of records.

        For a lazy source it is the estimated number of records in the source, given by *estimate*,
        or the number of records loaded without it.
        """
        self._start()
        if self._estimate is not None and self._records:
            return self._estimate(self._records[0])[1]
        return len(self._records)

    def __bool__(self) -> bool:
        """Return whether there are records, reading the first records of a lazy source that has none loaded."""
        self._start()
        return bool(self._records)

    def __getitem__(self, position: int) -> _W:
        """Return the widget of the record at *position*.

        :raises IndexError: no record has *position*.
        """
        index = self._index(position)
        if index is None:
            raise IndexError(f"No record at position {position}")
        return self._widget_at(index, render=False)

    def get_focus(self) -> tuple[_W, int] | tuple[None, None]:
        """Return the ``(widget, position)`` in focus, or ``(None, None)`` when there are no records."""
        self._passes.append(len(self._seen))
        self._seen.clear()
        self._start()
        focus = self._records.focus
        if focus is None:
            return None, None
        return self._widget_at(focus, render=True), self._first + focus

    def set_focus(self, position: int) -> None:
        """Move the focus to *position* and send ``"modified"``.

        :raises IndexError: no record has *position*.
        :raises BaseException: whatever a focus callback of :attr:`records` raises.
            ``"modified"`` is still sent when the focus moved before the callback raised.
        """
        index = self._index(position)
        if index is None:
            raise IndexError(f"No record at position {position}")
        _set_focus(self._records, index, self._modified)

    def get_next(self, position: int) -> tuple[_W, int] | tuple[None, None]:
        """Return the ``(widget, position)`` after *position*, or ``(None, None)`` when there is none."""
        try:
            position = self.next_position(position)
        except IndexError:
            return None, None
        return self._widget_at(position - self._first, render=True), position

    def get_prev(self, position: int) -> tuple[_W, int] | tuple[None, None]:
        """Return the ``(widget, position)`` before *position*, or ``(None, None)`` when there is none."""
        try:
            position = self.prev_position(position)
        except IndexError:
            return None, None
        return self._widget_at(position - self._first, render=True), position

    def next_position(self, position: int) -> int:
        """Return the position after *position*, loading it from a lazy source.

        :raises IndexError: there is none and :attr:`wrap_around` is false.
        """
        if self._index(position + 1) is not None:
            return position + 1
        if self.wrap_around and self._records:
            return self._first
        raise IndexError(f"No record after position {position}")

    def prev_position(self, position: int) -> int:
        """Return the position before *position*, loading it from a lazy source.

        :raises IndexError: there is none and :attr:`wrap_around` is false.
        """
        if self._index(position - 1) is not None:
            return position - 1
        if self.wrap_around and self._records:
            return self._first + len(self._records) - 1
        raise IndexError(f"No record before position {position}")

    def positions(self, *, reverse: bool = False) -> Iterator[int]:
        """Return the positions in order.

        A lazy source first loads its first records, or its last ones with *reverse*, in place of the records,
        then reads the rest as the positions are taken.

        :param reverse: return them from the last to the first.
        """
        if self._load is None:
            return iter(range(len(self._records) - 1, -1, -1) if reverse else range(len(self._records)))
        return self._lazy_positions(reverse=reverse)

    def _lazy_positions(self, *, reverse: bool) -> Iterator[int]:
        """Yield the positions of a lazy source from one end, loading the records as they are reached."""
        self._start()
        self._jump(end=reverse)
        position = self._first + len(self._records) - 1 if reverse else self._first
        step = -1 if reverse else 1
        while self._index(position) is not None:
            yield position
            position += step

    def position_index(self, position: int) -> int:
        """Return the number of positions before *position*.

        It is the index of the record in :attr:`records`, and for a lazy source the index *estimate* gives.
        See :ref:`list-walker-interface`.
        """
        index = self._index(position)
        if index is None:
            raise IndexError(f"No record at position {position}")
        if self._estimate is not None:
            return self._estimate(self._records[index])[0]
        return index

    def position_at_index(self, index: int) -> int | None:
        """Return the position that has *index* positions before it, the reverse of :meth:`position_index`.

        A lazy source with *locate* loads the record at *index* in place of the records, as :meth:`load_at` does.
        See :ref:`list-walker-interface`.

        :returns: the position, the nearest one for an index past either end,
            or ``None`` when a lazy source with *estimate* has no *locate*, so the caller walks to it.
        """
        if self._estimate is None:
            if not self:
                return None
            last = self._first + len(self._records) - 1
            position = self._first + max(index, 0)
            while position > last and self._load_after():
                last = self._first + len(self._records) - 1
            return min(position, last)
        if self._locate is None:
            return None
        record = self._locate(index)
        if record is None:
            return None
        self.load_at(record)
        return self._first

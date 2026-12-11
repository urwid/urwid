from __future__ import annotations

import threading
import time
import typing

import urwid
from urwid.display.themes import monokai_dark


def tick(main_loop: urwid.MainLoop, _data: object = None) -> None:
    clock.set_text(time.strftime("%H:%M:%S"))
    main_loop.set_alarm_in(1, tick)


class Job:
    def __init__(self) -> None:
        self.stop = threading.Event()
        self.thread: threading.Thread | None = None
        self.running = False  # changed on the loop thread only

    def start(self, _button: urwid.Button) -> None:
        if self.running:
            return
        self.running = True
        bar.set_completion(0)
        spinner.start()
        self.thread = threading.Thread(target=self.work)
        self.thread.start()

    def work(self) -> None:
        # runs in its own thread: every widget change goes through call_from_thread
        try:
            for percent in range(101):
                if self.stop.wait(0.05):
                    return
                loop.call_from_thread(bar.set_completion, percent)
            loop.call_from_thread(self.done)
        except RuntimeError:  # the loop stopped while the thread was still working
            return

    def done(self) -> None:
        self.running = False
        spinner.stop()
        start.set_label("Start again")

    def cancel(self) -> None:
        self.stop.set()
        if self.thread is not None:
            self.thread.join()


def on_quit(_button: urwid.Button) -> typing.NoReturn:
    raise urwid.ExitMainLoop


# The dark Monokai theme: (name, 16-color fg, 16-color bg, monochrome settings, foreground role, background role).
PALETTE = monokai_dark.THEME.palette(
    [
        (None, "light gray", "black", "", "@text", "@background"),
        ("clock", "light magenta", "black", "bold", "@purple,bold", "@background"),
        ("spinner", "light cyan", "black", "", "@cyan", "@background"),
        ("bar", "black", "light gray", "", "@panel_text", "@panel"),
        ("bar done", "black", "dark green", "standout", "@background", "@green"),
        ("button", "black", "light gray", "", "@selection_text", "@selection"),
        ("button focus", "black", "brown", "standout", "@background", "@orange"),
    ]
)

clock = urwid.Text("", align=urwid.RIGHT)
spinner = urwid.Spinner(urwid.Spinner.Frames.BRAILLE, idle=" ")
bar = urwid.ProgressBar("bar", "bar done")
job = Job()
start = urwid.Button("Start", on_press=job.start)
buttons = urwid.Columns(
    [
        (urwid.PACK, urwid.AttrMap(start, "button", "button focus")),
        (urwid.PACK, urwid.AttrMap(urwid.Button("Quit", on_press=on_quit), "button", "button focus")),
    ],
    dividechars=2,
)
pile = urwid.Pile(
    [
        urwid.AttrMap(clock, "clock"),
        urwid.Divider(),
        urwid.Columns([(2, urwid.AttrMap(spinner, "spinner")), bar]),
        urwid.Divider(),
        buttons,
    ]
)
loop = urwid.MainLoop(urwid.Filler(urwid.Padding(pile, left=2, right=2)), PALETTE)
loop.set_alarm_in(0, tick)
try:
    loop.run()
finally:
    job.cancel()

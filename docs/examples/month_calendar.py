#!/usr/bin/env python

"""Run the month_calendar.py example on a fixed day and time to take its documentation screenshots.

August 2026 has six weeks from Monday, so the table scrolls both ways in the screenshot window.
"""

from __future__ import annotations

import datetime as dt

import real_month_calendar

import urwid

NOW = dt.datetime(2026, 8, 12, 10, 30, tzinfo=dt.UTC)

names = real_month_calendar.babel_names("en_GB") or real_month_calendar.system_names()
app = real_month_calendar.CalendarApp(NOW.date(), names, clock=lambda: NOW)
loop = urwid.MainLoop(app.top, real_month_calendar.PALETTE, unhandled_input=app.unhandled_input)
app.tick(loop)
loop.run()

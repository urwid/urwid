#!/usr/bin/env python3
#
# Urwid example: the subprocess run by subproc.py
#    Copyright (C) 2011 Ian Ward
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
#
# /// script
# requires-python = ">=3.7"
# dependencies = []
# ///
"""Print the factors of the number given as the argument.

The subprocess run by the subproc.py example.
Each factor below ten million is printed on its own line, as it is found.
"""

from __future__ import annotations

import argparse
import typing

if typing.TYPE_CHECKING:
    from collections.abc import Sequence


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    """Parse the command line and return the raw parsed arguments."""
    parser = argparse.ArgumentParser(description="Print the factors of a number.")
    parser.add_argument("number", type=int, help="the number to factor")
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> None:
    """Print the factors of the number on the command line."""
    num = parse_args(argv).number
    for c in range(1, 10000000):
        if num % c == 0:
            print("factor:", c)


if __name__ == "__main__":
    main()

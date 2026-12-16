#!/usr/bin/env python3
#
# Urwid documentation screenshots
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
#
# /// script
# requires-python = ">=3.11"
# dependencies = [
#     "typing-extensions>=4.5; python_version<'3.13'",
#     "wcwidth>=0.4,!=0.9,!=0.9.1",
# ]
# ///
"""Take the screenshots of the documentation's example programs.

Each example runs on a pseudo-terminal behind urwid's own terminal emulator, :class:`urwid.Terminal`,
with ``TERM=xterm-256color`` and the urwid of this checkout.
Its key script, ``<example>.py.keys`` next to it, gives the keys, one screenshot per line:

- ``size COLUMNS ROWS`` sets the size of the terminal, before the example starts; it is allowed on the first line only.
- ``wait SECONDS`` pauses.
- Any other word is a key in urwid's names: one character is that character, ``space`` is the space,
  and ``+`` stands for the space inside a name, as in ``shift+tab`` or ``meta+right``.

After a line, the tool waits until the screen has changed, when the line sent keys, and then stops changing.
It writes the screen as SVG with
:func:`urwid.display.canvas_to_svg` and turns it into ``<example><n>.png`` with resvg.
resvg loads only the font files given, so the PNGs do not depend on the fonts of the machine,
and ImageMagick stores each PNG with a palette.
A character none of them has would be drawn as an empty box; the tool fails instead, naming the character.

The urwid shown is this checkout's, put first on the path, and the interpreter needs urwid's own requirements:
run the tool with the checkout's virtual environment, or with ``uv run --script``, which installs those listed above.
The tool writes only the PNGs, and the SVGs with ``--svg``.

It exits with 1 when:

- an example or its key script is missing, or a key script has a mistake, such as a key urwid has no name for;
- a font file, resvg or ImageMagick's ``magick`` is missing;
- an example exits before its screenshots are taken;
- resvg or ImageMagick fails, or no font has a character of a screenshot.
"""

from __future__ import annotations

import argparse
import dataclasses
import math
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile
import time
import typing

if typing.TYPE_CHECKING:
    from collections.abc import Sequence

    import urwid

REPOSITORY = pathlib.Path(__file__).resolve().parents[2]
# the fonts of the documentation container (.devcontainer/dev.dockerfile), as docs/conf.py names them for the PDF:
# DejaVu Sans Mono, then fonts with the characters it lacks
FONT_FILES = (
    "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Oblique.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-BoldOblique.ttf",
    "/usr/share/fonts/truetype/noto/NotoSansMono-Regular.ttf",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/truetype/noto/NotoColorEmoji.ttf",
    "/usr/share/fonts/truetype/noto/NotoSansSymbols2-Regular.ttf",
)
# the directory of the container's other Noto fonts, for the scripts the fonts above lack, as Thai and Devanagari
FONT_DIRECTORY = "/usr/share/fonts/truetype/noto"
# the screenshots are drawn at twice the size of a cell of 8 by 16, for high-density screens;
# the documentation shows them at half their size
CELL_WIDTH, CELL_HEIGHT, ZOOM = 8, 16, 2
# black on xterm's gray90, the default colors of the terminal the examples draw on
FOREGROUND, BACKGROUND = "#000000", "#e5e5e5"
# the variables that change the colors urwid draws with; a screenshot does not depend on the caller's
COLOR_VARIABLES = ("NO_COLOR", "FORCE_COLOR", "CLICOLOR_FORCE", "CLICOLOR")
# the screen is taken as settled once it has not changed for this many seconds, or after the longest wait
QUIET, LONGEST = 0.5, 5.0
# resvg's warning for a character no loaded font has, as resvg 0.46 writes it on standard error:
#   Warning (in usvg::text::layout:1355): No fonts with a 🧬/U+1F9EC character were found.
#   Warning (in usvg::text::layout:1355): No fonts with a ก/U+E01 character were found.
# the code point has no leading zeros
MISSING_GLYPH = re.compile(r"No fonts with a .*/(U\+[0-9A-F]{1,6}) character were found")


@dataclasses.dataclass(frozen=True, slots=True)
class Config:
    """What to take: the examples, the fonts the PNGs are drawn with, and whether the SVGs are kept."""

    examples: tuple[pathlib.Path, ...]
    font_files: tuple[pathlib.Path, ...]
    font_directory: pathlib.Path | None
    keep_svg: bool
    resvg: str
    magick: str


@dataclasses.dataclass(frozen=True, slots=True)
class Script:
    """The key script of an example: the terminal's size, and the line number and the steps of each screenshot."""

    size: tuple[int, int]
    shots: tuple[tuple[int, tuple[tuple[str, str], ...]], ...]


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    """Parse the command line and return the raw parsed arguments."""
    parser = argparse.ArgumentParser(description=__doc__.partition("\n")[0])
    parser.add_argument("examples", nargs="+", type=pathlib.Path, help="example programs to take screenshots of")
    parser.add_argument(
        "--font-file",
        action="append",
        type=pathlib.Path,
        help="font file resvg draws with, in the order of preference; repeat for each font "
        "(default: the fonts of the documentation container)",
    )
    parser.add_argument(
        "--font-directory",
        type=pathlib.Path,
        help="directory of more fonts for the characters the font files lack "
        f"(default: {FONT_DIRECTORY} with the default font files, none with --font-file)",
    )
    parser.add_argument("--svg", action="store_true", help="also keep the SVG of each screenshot next to its PNG")
    return parser.parse_args(argv)


def build_config(args: argparse.Namespace) -> Config:
    """Return the configuration of *args*.

    :raises ValueError: an example or its key script does not exist.
        A font file or the font directory does not exist.
        resvg or ImageMagick's ``magick`` is not on the path.
    """
    programs = {name: shutil.which(name) for name in ("resvg", "magick")}
    if absent := [name for name, path in programs.items() if path is None]:
        raise ValueError(f"not found on the path: {', '.join(absent)}")
    font_files = tuple(args.font_file or map(pathlib.Path, FONT_FILES))
    font_directory = args.font_directory
    if font_directory is None and args.font_file is None:
        font_directory = pathlib.Path(FONT_DIRECTORY)
    missing = [str(path) for path in font_files if not path.is_file()]
    if font_directory is not None and not font_directory.is_dir():
        missing.append(str(font_directory))
    if missing:
        raise ValueError(f"fonts not found: {', '.join(missing)}")
    for example in args.examples:
        if not example.is_file():
            raise ValueError(f"{example} does not exist")
        if not keys_path(example).is_file():
            raise ValueError(f"{example} has no key script {keys_path(example)}")
    return Config(
        tuple(args.examples),
        font_files,
        font_directory,
        args.svg,
        typing.cast("str", programs["resvg"]),
        typing.cast("str", programs["magick"]),
    )


def keys_path(example: pathlib.Path) -> pathlib.Path:
    """Return the path of the key script of *example*."""
    return example.with_name(example.name + ".keys")


def read_script(path: pathlib.Path) -> Script:
    """Return the key script in *path*.

    :raises ValueError: a ``size`` is not first on the first line.
        A ``size`` lacks its numbers, or one is not above 0.
        A ``wait`` lacks its seconds.
        The seconds of a ``wait`` are not a finite number of zero or more.
    """
    size = (80, 24)
    shots = []
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        words = line.split()
        steps: list[tuple[str, str]] = []
        while words:
            word = words.pop(0)
            if word == "size":
                numbers = words[:2]
                if number != 1 or steps or len(numbers) < 2 or not all(n.isdecimal() and int(n) > 0 for n in numbers):
                    raise ValueError(
                        f"{path}:{number}: 'size COLUMNS ROWS', both above 0, goes first on the first line"
                    )
                size = (int(words.pop(0)), int(words.pop(0)))
            elif word == "wait":
                try:
                    seconds = float(words.pop(0))
                except (IndexError, ValueError):
                    seconds = math.nan
                if not (math.isfinite(seconds) and seconds >= 0):
                    raise ValueError(f"{path}:{number}: 'wait' needs a finite number of seconds, zero or more")
                steps.append(("wait", str(seconds)))
            else:
                steps.append(("key", " " if word == "space" else word.replace("+", " ") if len(word) > 1 else word))
        shots.append((number, tuple(steps)))
    return Script(size, tuple(shots))


def screen(terminal: urwid.Terminal, size: tuple[int, int]) -> tuple[urwid.Canvas, tuple[object, ...]]:
    """Return the terminal's canvas, and what of it tells one screen from another: its cells and its cursor."""
    canvas = terminal.render(size, focus=True)
    return canvas, (list(canvas.content()), canvas.cursor, canvas.cursor_shape)


def settle(
    terminal: urwid.Terminal,
    size: tuple[int, int],
    example: pathlib.Path,
    *,
    since: tuple[object, ...] | None,
) -> urwid.Canvas:
    """Read the example's output until its screen has not changed for ``QUIET`` seconds, and return the screen.

    With *since*, a screen taken before the keys were sent or before the example started,
    the screen has to differ from it first, since the example may not have drawn yet.
    A screen that keeps changing, such as an animation, is taken as it is after ``LONGEST`` seconds.

    :raises RuntimeError: the example exited.
    """
    start = changed = time.monotonic()
    canvas, last = screen(terminal, size)
    change = since is not None and last == since
    while (change or time.monotonic() - changed < QUIET) and time.monotonic() - start < LONGEST:
        running(terminal, example, canvas)
        terminal.wait_and_feed(0.05)
        canvas, now = screen(terminal, size)
        if now != last:
            last, changed, change = now, time.monotonic(), False
    running(terminal, example, canvas)
    return canvas


def running(terminal: urwid.Terminal, example: pathlib.Path, canvas: urwid.Canvas) -> None:
    """Check that *example* still runs, so that its output can still be read.

    :raises RuntimeError: the example exited; the message has its exit status and the last screen, *canvas*.
    """
    if not terminal.terminated:
        return
    text = "\n".join(
        b"".join(run for _, _, run in row).decode("utf-8", "replace").rstrip() for row in canvas.content()
    )
    raise RuntimeError(f"{example} exited with status {terminal.exit_status}; its last screen:\n{text.rstrip()}")


def draw(svg: str, png: pathlib.Path, config: Config) -> None:
    """Draw *svg* into *png* with resvg, with only the fonts of *config* loaded, then store it with a palette.

    The text is antialiased, and the shapes are drawn on whole pixels, so lines and blocks stay sharp.
    ImageMagick stores the PNG with a palette of at most 256 colors, which keeps the files small.

    :raises RuntimeError: resvg or ImageMagick failed.
        No font has a character of the screenshot.
    """
    with tempfile.TemporaryDirectory() as directory:
        source = pathlib.Path(directory, "screen.svg")
        source.write_text(svg, encoding="utf-8")
        fonts = [argument for path in config.font_files for argument in ("--use-font-file", str(path))]
        if config.font_directory is not None:
            fonts += ["--use-fonts-dir", str(config.font_directory)]
        result = subprocess.run(  # noqa: S603  # resvg found at start, with arguments of this tool
            [
                config.resvg,
                "--skip-system-fonts",
                *fonts,
                "--shape-rendering",
                "crispEdges",
                "--zoom",
                str(ZOOM),
                str(source),
                str(png),
            ],
            capture_output=True,
            text=True,
            check=False,
        )
    if result.returncode:
        raise RuntimeError(f"resvg failed for {png}: {result.stderr.strip()}")
    if missing := MISSING_GLYPH.findall(result.stderr):
        png.unlink()
        raise RuntimeError(f"{png}: no font has {', '.join(sorted(set(missing)))}; add a font file that has them")
    # without the date chunks, the same screen gives the same bytes on every run
    palette = subprocess.run(  # noqa: S603  # ImageMagick found at start, with arguments of this tool
        [
            config.magick,
            str(png),
            "+dither",
            "-strip",
            "-define",
            "png:exclude-chunk=date,time",
            f"PNG8:{png}",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    if palette.returncode:
        raise RuntimeError(f"ImageMagick failed for {png}: {palette.stderr.strip()}")


def take(example: pathlib.Path, config: Config) -> list[pathlib.Path]:
    """Run *example* through its key script and return the PNGs written.

    :raises ValueError: the key script has a mistake, such as a key urwid has no name for.
    :raises RuntimeError: the example exited before its screenshots were taken.
        resvg or ImageMagick failed.
        No font has a character of a screenshot.
    """
    import urwid  # pylint: disable=import-outside-toplevel  # the checkout's, put on the path by main()

    script = read_script(keys_path(example))
    # the checkout goes first, before the paths the caller set for urwid's own dependencies
    path = os.pathsep.join(filter(None, (str(REPOSITORY), os.environ.get("PYTHONPATH"))))
    env = {name: value for name, value in os.environ.items() if name not in COLOR_VARIABLES}
    env.update(PYTHONPATH=path, LANG="C.UTF-8", LC_ALL="C.UTF-8")
    terminal = urwid.Terminal(
        [sys.executable, str(example)],
        env=env,
        term="xterm-256color",
        grab_keys=True,
        escape_sequence=None,
        # a cursor shape the example sets, such as the editor's bar, reaches the SVG as the canvas's cursor shape
        cursor_shapes="report",
    )
    written = []
    try:
        # the first render starts the example, on a terminal of the script's size; its keys wait until it has drawn
        canvas = settle(terminal, script.size, example, since=([], None, None))
        for number, (line, steps) in enumerate(script.shots, start=1):
            # the screen before the keys, which the screen after them has to differ from
            before = screen(terminal, script.size)[1]
            for kind, value in steps:
                running(terminal, example, canvas)
                if kind == "wait":
                    end = time.monotonic() + float(value)
                    while time.monotonic() < end:
                        running(terminal, example, canvas)
                        terminal.wait_and_feed(0.05)
                elif terminal.keypress(script.size, value) is not None:
                    # the terminal hands back a key it has no bytes for
                    raise ValueError(f"{keys_path(example)}:{line}: urwid has no key named {value!r}")
                else:
                    terminal.wait_and_feed(0.02)
            sent_keys = any(kind == "key" for kind, _ in steps)
            canvas = settle(terminal, script.size, example, since=before if sent_keys else None)
            svg = urwid.display.canvas_to_svg(
                canvas,
                colors=256,
                cell_width=CELL_WIDTH,
                cell_height=CELL_HEIGHT,
                foreground=FOREGROUND,
                background=BACKGROUND,
            )
            png = example.with_name(f"{example.stem}{number}.png")
            if config.keep_svg:
                png.with_suffix(".svg").write_text(svg, encoding="utf-8")
            draw(svg, png, config)
            written.append(png)
    finally:
        terminal.terminate()
    return written


def main(argv: Sequence[str] | None = None) -> int:
    """Take the screenshots and return the exit status."""
    # the examples are shown with the urwid of this checkout, not an installed release
    sys.path.insert(0, str(REPOSITORY))
    try:
        config = build_config(parse_args(argv))
        for example in config.examples:
            for png in take(example, config):
                print(png)
    except (ValueError, RuntimeError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())

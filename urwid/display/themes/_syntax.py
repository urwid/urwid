# Copyright (C) 2026 Urwid developers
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
"""Syntax token styles by role, one table per color scheme, shared by the themes of that scheme."""

from __future__ import annotations

import typing

from urwid.display.theming import SyntaxStyle

#: Style of each pygments token type in the Monokai color scheme, also used by the 16-color theme.
#: A token type that is not listed takes the style of its nearest parent; one with no listed parent is plain text.
MONOKAI: typing.Final[dict[tuple[str, ...], SyntaxStyle]] = {
    ("Comment",): SyntaxStyle("comment"),
    ("Comment", "Preproc"): SyntaxStyle("red"),
    ("Comment", "PreprocFile"): SyntaxStyle("yellow"),
    ("Keyword",): SyntaxStyle("red", mono="bold"),
    ("Keyword", "Constant"): SyntaxStyle("purple"),
    ("Keyword", "Declaration"): SyntaxStyle("cyan", mono="bold"),
    ("Keyword", "Type"): SyntaxStyle("cyan"),
    ("Name", "Attribute"): SyntaxStyle("green"),
    ("Name", "Builtin"): SyntaxStyle("cyan"),
    ("Name", "Builtin", "Pseudo"): SyntaxStyle("orange"),
    ("Name", "Class"): SyntaxStyle("green", mono="underline"),
    ("Name", "Constant"): SyntaxStyle("purple"),
    ("Name", "Decorator"): SyntaxStyle("green"),
    ("Name", "Entity"): SyntaxStyle("purple"),
    ("Name", "Exception"): SyntaxStyle("green"),
    ("Name", "Function"): SyntaxStyle("green"),
    ("Name", "Label"): SyntaxStyle("orange"),
    ("Name", "Tag"): SyntaxStyle("red"),
    ("Name", "Variable", "Magic"): SyntaxStyle("cyan"),
    ("Literal",): SyntaxStyle("purple"),
    ("Literal", "Date"): SyntaxStyle("yellow"),
    ("Literal", "String"): SyntaxStyle("yellow"),
    ("Literal", "String", "Escape"): SyntaxStyle("purple"),
    ("Literal", "String", "Interpol"): SyntaxStyle("purple"),
    ("Literal", "String", "Regex"): SyntaxStyle("orange"),
    ("Operator",): SyntaxStyle("red"),
    ("Generic", "Deleted"): SyntaxStyle("red"),
    ("Generic", "Emph"): SyntaxStyle("text,italics", mono="italics"),
    ("Generic", "EmphStrong"): SyntaxStyle("text,bold,italics", mono="bold,italics"),
    ("Generic", "Error"): SyntaxStyle("red", mono="bold"),
    ("Generic", "Heading"): SyntaxStyle("text,bold", mono="bold"),
    ("Generic", "Inserted"): SyntaxStyle("green"),
    ("Generic", "Output"): SyntaxStyle("comment"),
    ("Generic", "Prompt"): SyntaxStyle("comment", mono="bold"),
    ("Generic", "Strong"): SyntaxStyle("text,bold", mono="bold"),
    ("Generic", "Subheading"): SyntaxStyle("comment,bold", mono="bold"),
    ("Generic", "Traceback"): SyntaxStyle("red"),
    ("Error",): SyntaxStyle("text", "red", mono="standout"),
}

#: Style of each pygments token type after the code editor colors of the Catppuccin style guide:
#: mauve keywords, green strings, peach constants, blue functions, sky operators, overlay 2 comments and delimiters.
CATPPUCCIN: typing.Final[dict[tuple[str, ...], SyntaxStyle]] = {
    ("Comment",): SyntaxStyle("comment"),
    ("Comment", "Preproc"): SyntaxStyle("pink"),
    ("Keyword",): SyntaxStyle("purple", mono="bold"),
    ("Keyword", "Constant"): SyntaxStyle("orange"),
    ("Keyword", "Type"): SyntaxStyle("yellow"),
    ("Name", "Attribute"): SyntaxStyle("yellow"),
    ("Name", "Builtin"): SyntaxStyle("red"),
    ("Name", "Class"): SyntaxStyle("yellow", mono="underline"),
    ("Name", "Constant"): SyntaxStyle("orange"),
    ("Name", "Decorator"): SyntaxStyle("yellow"),
    ("Name", "Entity"): SyntaxStyle("red"),
    ("Name", "Exception"): SyntaxStyle("yellow"),
    ("Name", "Function"): SyntaxStyle("blue"),
    ("Name", "Property"): SyntaxStyle("blue"),
    ("Name", "Tag"): SyntaxStyle("blue"),
    ("Name", "Variable", "Magic"): SyntaxStyle("red"),
    ("Literal",): SyntaxStyle("orange"),
    ("Literal", "Date"): SyntaxStyle("green"),
    ("Literal", "String"): SyntaxStyle("green"),
    ("Literal", "String", "Escape"): SyntaxStyle("pink"),
    ("Literal", "String", "Interpol"): SyntaxStyle("pink"),
    ("Literal", "String", "Regex"): SyntaxStyle("pink"),
    ("Literal", "String", "Symbol"): SyntaxStyle("red"),
    ("Operator",): SyntaxStyle("cyan"),
    ("Operator", "Word"): SyntaxStyle("purple", mono="bold"),
    ("Punctuation",): SyntaxStyle("comment"),
    **{token: style for token, style in MONOKAI.items() if token[0] in {"Generic", "Error"}},
}

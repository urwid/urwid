"""
Example application for integrating serving a Urwid application remotely.

Run this application with::

    twistd -ny twisted_serve_ssh.tac

Then in another terminal run::

    ssh -p 6022 user@localhost

(The password is 'pw' without the quotes.)

Note: To use this in real life, you must use some real checker.
"""

from __future__ import annotations

import typing

from twisted.cred.checkers import InMemoryUsernamePasswordDatabaseDontUse
from twisted_serve_ssh import UrwidMind, UrwidUi, create_application

import urwid

if typing.TYPE_CHECKING:
    from twisted.cred.checkers import ICredentialsChecker


class HelloUi(UrwidUi):
    """Two edit boxes, one above the other."""

    def create_urwid_toplevel(self) -> urwid.Widget:
        """Return the edit boxes at the top of the screen."""
        txt = urwid.Edit("Hello World?\n ")
        txt2 = urwid.Edit("Hello World?\n ")
        fill = urwid.Filler(urwid.Pile([txt, txt2]), "top")
        return fill


class HelloMind(UrwidMind):
    """Serve :class:`HelloUi` to a user who logs in with the password ``pw``."""

    ui_factory = HelloUi
    cred_checkers: typing.ClassVar[list[ICredentialsChecker]] = [InMemoryUsernamePasswordDatabaseDontUse(user="pw")]


application = create_application("TXUrwid Demo", HelloMind, 6022)

# vim: ft=python

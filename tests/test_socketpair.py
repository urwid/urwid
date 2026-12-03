from __future__ import annotations

import socket
import unittest
from unittest import mock

from urwid import _socketpair


def fake_pair(family: socket.AddressFamily) -> tuple[mock.Mock, mock.Mock]:
    """Return two mock sockets of *family*."""
    return mock.Mock(spec=socket.socket, family=family), mock.Mock(spec=socket.socket, family=family)


class SocketPairTest(unittest.TestCase):
    def test_tcp_pair_sends_small_writes_at_once(self) -> None:
        """Turn Nagle's algorithm off on both ends of a TCP pair."""
        for family in (socket.AF_INET, socket.AF_INET6):
            with self.subTest(family=family.name):
                pair = fake_pair(family)
                with mock.patch.object(socket, "socketpair", return_value=pair):
                    self.assertEqual(pair, _socketpair.socketpair())
                for end in pair:
                    end.setsockopt.assert_called_once_with(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
                    end.close.assert_not_called()

    @unittest.skipUnless(hasattr(socket, "AF_UNIX"), "needs Unix domain sockets")
    def test_unix_pair_is_left_as_it_is(self) -> None:
        """Set no TCP option on a Unix domain pair."""
        pair = fake_pair(socket.AF_UNIX)
        with mock.patch.object(socket, "socketpair", return_value=pair):
            self.assertEqual(pair, _socketpair.socketpair())
        for end in pair:
            end.setsockopt.assert_not_called()

    def test_failed_setup_closes_both_ends(self) -> None:
        """Close both ends and raise when an end refuses the option."""
        pair = fake_pair(socket.AF_INET)
        pair[1].setsockopt.side_effect = OSError("refused")
        with mock.patch.object(socket, "socketpair", return_value=pair), self.assertRaises(OSError):
            _socketpair.socketpair()
        for end in pair:
            end.close.assert_called_once_with()

    def test_real_pair(self) -> None:
        """Make a working pair here, with no delay for a small write where it is TCP, as on Windows."""
        reader, writer = _socketpair.socketpair()
        with reader, writer:
            if reader.family in {socket.AF_INET, socket.AF_INET6}:
                for end in (reader, writer):
                    self.assertTrue(end.getsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY))
            writer.sendall(b"x")
            self.assertEqual(b"x", reader.recv(1))

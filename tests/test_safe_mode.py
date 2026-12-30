import socket
import sqlite3

import pytest

from devvault.safe_mode import BlockedSideEffect, safe_mode


def test_safe_mode_blocks_socket_creation_and_restores():
    original_socket = socket.socket

    with safe_mode(), pytest.raises(BlockedSideEffect, match="network"):
        socket.socket()

    assert socket.socket is original_socket


def test_safe_mode_blocks_create_connection():
    with safe_mode(), pytest.raises(BlockedSideEffect, match="network"):
        socket.create_connection(("127.0.0.1", 1))


def test_safe_mode_blocks_sqlite_and_restores_after_exit():
    original_connect = sqlite3.connect

    with safe_mode(), pytest.raises(BlockedSideEffect, match="database"):
        sqlite3.connect(":memory:")

    assert sqlite3.connect is original_connect
    connection = sqlite3.connect(":memory:")
    connection.close()


def test_safe_mode_restores_after_exception():
    original_socket = socket.socket
    original_connect = sqlite3.connect

    with pytest.raises(RuntimeError, match="boom"), safe_mode():
        assert socket.socket is not original_socket
        assert sqlite3.connect is not original_connect
        raise RuntimeError("boom")

    assert socket.socket is original_socket
    assert sqlite3.connect is original_connect

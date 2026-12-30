from collections.abc import Iterator
from contextlib import ExitStack, contextmanager
from unittest.mock import patch


class BlockedSideEffect(RuntimeError):
    """Raised when safe mode stops a network or database side effect."""


# Author: Le Hai Quy Bui
# Parameter:
# *args: object - placeholder for whatever the blocked call passed
# **kwargs: object - placeholder for whatever the blocked call passed
# Output:
# None - always raises BlockedSideEffect
# Description: _block_network is the side_effect used instead of socket
# creation and socket.create_connection while safe mode is active.
def _block_network(*args: object, **kwargs: object) -> None:
    raise BlockedSideEffect("safe mode blocked network access")


# Author: Le Hai Quy Bui
# Parameter:
# *args: object - placeholder for whatever the blocked call passed
# **kwargs: object - placeholder for whatever the blocked call passed
# Output:
# None - always raises BlockedSideEffect
# Description: _block_database is the side_effect used instead of
# sqlite3.connect while safe mode is active.
def _block_database(*args: object, **kwargs: object) -> None:
    raise BlockedSideEffect("safe mode blocked database access")


# Author: Le Hai Quy Bui
# Parameter:
# None - safe mode has no options yet
# Output:
# Iterator[None] - yields once for the duration of the with block
# Description: safe_mode temporarily replaces Python-level network and sqlite3
# entry points with functions that raise BlockedSideEffect. ExitStack restores
# the real functions on normal exit and on error. This is a guard for notebook
# experiments, not a security sandbox: it only covers calls through the
# socket and sqlite3 modules made while the block is active.
@contextmanager
def safe_mode() -> Iterator[None]:
    """Temporarily block network sockets and sqlite3 connections."""
    patches = [
        patch("socket.socket", side_effect=_block_network),
        patch("socket.create_connection", side_effect=_block_network),
        patch("sqlite3.connect", side_effect=_block_database),
    ]
    with ExitStack() as stack:
        for active_patch in patches:
            stack.enter_context(active_patch)
        yield

import socket

import pytest


def test_network_is_blocked() -> None:
    with socket.socket() as sock, pytest.raises(RuntimeError, match="Network access blocked"):
        sock.connect(("127.0.0.1", 9))

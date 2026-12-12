"""Local-only tests. No Tailscale account, real proxy or RDP server required."""
import socket
import socketserver
import threading
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import rdp

PEER = "100.90.80.70"
SELF = "100.90.80.71"


class SocksStub(socketserver.BaseRequestHandler):
    def handle(self):
        s = self.request
        s.settimeout(3)
        if rdp.read_exact(s, 3) != b"\x05\x01\x00":
            return
        s.sendall(b"\x05\x00")
        expected = b"\x05\x01\x00\x01" + socket.inet_aton(PEER) + b"\x0d\x3d"
        if rdp.read_exact(s, 10) != expected:
            return
        s.sendall(b"\x05\x00\x00\x01" + socket.inet_aton(self.server.bound) + b"\x80\x00")
        payload = s.recv(64)
        self.server.seen.append(payload)
        if payload:
            s.sendall(payload)
            s.recv(1)


class LocalTest(unittest.TestCase):
    def test_invisible_peer(self):
        state = {"BackendState": "Running", "TailscaleIPs": [SELF], "Peer": {}}
        with patch.object(rdp, "status", return_value=state):
            with self.assertRaises(RuntimeError):
                rdp.identity([], PEER)

    def test_reconnect_and_fallback(self):
        addr = (rdp.LOCAL, 0)
        with socketserver.TCPServer(addr, SocksStub) as proxy, rdp.Bridge(addr, rdp.Handler) as gate:
            proxy.seen = []
            proxy.bound = SELF
            gate.ip = SELF
            gate.daemon = SimpleNamespace(poll=lambda: None)
            gate.cli = []
            gate.args = SimpleNamespace(peer=PEER, socks=proxy.server_address[1])
            state = {"BackendState": "Running", "TailscaleIPs": [SELF],
                     "Peer": {"p": {"TailscaleIPs": [PEER], "Online": True}}}
            for server in (proxy, gate):
                threading.Thread(target=server.serve_forever, daemon=True).start()
            try:
                with patch.object(rdp, "status", return_value=state):
                    for word in (b"one", b"two"):
                        with socket.create_connection(gate.server_address, timeout=3) as c:
                            c.sendall(word)
                            self.assertEqual(rdp.read_exact(c, len(word)), word)
                    proxy.bound = "100.90.80.72"
                    with socket.create_connection(gate.server_address, timeout=3) as c:
                        c.sendall(b"must not pass")
                        try:
                            self.assertEqual(c.recv(1), b"")
                        except ConnectionResetError:
                            pass
            finally:
                gate.shutdown()
                proxy.shutdown()
            self.assertEqual(proxy.seen, [b"one", b"two", b""])


if __name__ == "__main__":
    unittest.main()

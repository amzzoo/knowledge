#!/usr/bin/env python3
"""Temporary, loopback-only TCP bridge for a single Tailscale IPv4 peer."""
import argparse
import ipaddress
import json
import os
from pathlib import Path
import signal
import socket
import socketserver
import struct
import subprocess
import tempfile
import threading
import time

BIN = Path(__file__).resolve().parent / "bin"
LOCAL = "127.0.0.1"


def read_exact(sock, size):
    data = bytearray()
    while len(data) < size:
        chunk = sock.recv(size - len(data))
        if not chunk:
            raise ConnectionError("SOCKS closed early")
        data.extend(chunk)
    return bytes(data)


def connect(peer, port, expected_ip):
    """Reject a system-route fallback before passing any RDP payload."""
    sock = socket.create_connection((LOCAL, port), timeout=10)
    try:
        sock.sendall(b"\x05\x01\x00")
        if read_exact(sock, 2) != b"\x05\x00":
            raise ConnectionError("Unexpected SOCKS greeting")
        addr = socket.inet_aton(peer) + struct.pack("!H", 3389)
        sock.sendall(b"\x05\x01\x00\x01" + addr)
        reply = read_exact(sock, 4)
        if reply != b"\x05\x00\x00\x01":
            raise ConnectionError("SOCKS CONNECT failed or non-IPv4 reply")
        bound = socket.inet_ntoa(read_exact(sock, 4))
        read_exact(sock, 2)
        if bound != expected_ip:
            raise ConnectionError("Unexpected SOCKS source IP, refusing to forward")
        sock.settimeout(None)
        return sock
    except BaseException:
        sock.close()
        raise


def pump(src, dst):
    try:
        while True:
            data = src.recv(65536)
            if not data:
                break
            dst.sendall(data)
    except OSError:
        pass
    finally:
        for s in (src, dst):
            try:
                s.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass


class Handler(socketserver.BaseRequestHandler):
    def handle(self):
        app = self.request
        server = self.server
        try:
            app.settimeout(10)
            if not app.recv(1, socket.MSG_PEEK):
                return
            app.settimeout(None)
            if server.daemon.poll() is not None:
                raise ConnectionError("Temporary daemon stopped")
            ip = identity(server.cli, server.args.peer)
            if ip != server.ip:
                raise ConnectionError("Temporary node identity changed")
            with connect(server.args.peer, server.args.socks, ip) as remote:
                print("RDP TCP connected through temporary node", flush=True)
                worker = threading.Thread(target=pump, args=(app, remote), daemon=True)
                worker.start()
                pump(remote, app)
                worker.join(timeout=2)
        except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as err:
            print("RDP connection failed:", err, flush=True)


class Bridge(socketserver.ThreadingTCPServer):
    daemon_threads = True
    allow_reuse_address = True


def status(cli):
    return json.loads(subprocess.check_output(cli + ["status", "--json"], timeout=8))


def identity(cli, peer):
    state = status(cli)
    own = state.get("TailscaleIPs") or []
    peers = (state.get("Peer") or {}).values()
    if state.get("BackendState") != "Running" or not own:
        raise RuntimeError("Temporary node is not running")
    if not any(peer in (p.get("TailscaleIPs") or []) and p.get("Online") for p in peers):
        raise RuntimeError("Peer not visible or offline. Check tailnet, approval and policy.")
    return next((s for s in own if ":" not in s), "")


def run(args, root):
    sock = root / "ts.sock"
    cli = [str(BIN / "tailscale"), "--socket=" + str(sock)]
    cmd = [str(BIN / "tailscaled"), "--tun=userspace-networking",
           "--state=mem:", "--statedir=" + str(root), "--socket=" + str(sock),
           "--port=0", "--no-logs-no-support", "--socks5-server=%s:%s" % (LOCAL, args.socks)]
    # No active TCP listener for RDP until the temporary node is verified.
    with Bridge((LOCAL, args.listen), Handler, bind_and_activate=False) as bridge:
        bridge.server_bind()
        with socket.socket() as check:
            check.bind((LOCAL, args.socks))
        daemon = subprocess.Popen(cmd, stdin=subprocess.DEVNULL)
        try:
            for _ in range(100):
                if daemon.poll() is not None:
                    raise RuntimeError("Temporary daemon failed to start")
                if sock.is_socket():
                    break
                time.sleep(0.15)
            if not sock.is_socket() or status(cli).get("TailscaleIPs"):
                raise RuntimeError("Expected a fresh local socket and a new identity")
            print("Authorize mac-mesl-test in the original tailnet. Keep the URL private.", flush=True)
            subprocess.run(cli + ["up", "--hostname=mac-mesl-test", "--accept-dns=false",
                                  "--accept-routes=false", "--shields-up", "--timeout=12m"], check=True)
            for attempt in range(15):
                try:
                    ip = identity(cli, args.peer)
                    break
                except RuntimeError:
                    if attempt == 14:
                        raise
                    time.sleep(1)
            if not ip or ip == args.peer:
                raise RuntimeError("Invalid temporary address")
            bridge.daemon, bridge.args, bridge.cli, bridge.ip = daemon, args, cli, ip
            bridge.timeout = 1
            bridge.server_activate()
            print(f"PID={daemon.pid} NODE={ip} SOCKET={sock}", flush=True)
            print(f"Windows App: {LOCAL}:{args.listen} -> {args.peer}:3389 (TCP)", flush=True)
            print("Keep this terminal open. Ctrl+C disconnects this test only.", flush=True)
            while daemon.poll() is None:
                bridge.handle_request()
            raise RuntimeError("Temporary daemon exited")
        finally:
            if daemon.poll() is None:
                daemon.terminate()
                try:
                    daemon.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    daemon.kill()
                    daemon.wait()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("peer", help="Remote Tailscale IPv4 address")
    parser.add_argument("--listen", type=int, default=23389)
    parser.add_argument("--socks", type=int, default=17896)
    args = parser.parse_args()
    try:
        peer = ipaddress.IPv4Address(args.peer)
    except ValueError:
        parser.error("Supply the peer's Tailscale IPv4 address")
    if peer not in ipaddress.IPv4Network("100.64.0.0/10"):
        parser.error("Only tailnet IPv4 addresses are accepted")
    if args.listen == args.socks or not all(1024 <= p <= 65535 for p in (args.listen, args.socks)):
        parser.error("Use distinct local ports between 1024 and 65535")
    for name in ("tailscale", "tailscaled"):
        if not os.access(BIN / name, os.X_OK):
            parser.error("Build the two standalone binaries first")
    if os.geteuid() == 0:
        parser.error("Run as your normal user")
    os.umask(0o077)
    signal.signal(signal.SIGTERM, signal.default_int_handler)
    with tempfile.TemporaryDirectory(prefix="rdp-ts-", dir="/private/tmp") as d:
        os.environ["HOME"] = os.environ["TMPDIR"] = d
        run(args, Path(d))


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("Stopped")
    except (OSError, RuntimeError, subprocess.SubprocessError, ValueError) as e:
        raise SystemExit(str(e))

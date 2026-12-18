#!/usr/bin/env python3
"""Open real terminal screens in a temporary desk without connecting to providers."""
import fcntl
import json
import os
from pathlib import Path
import pty
import select
import struct
import subprocess
import sys
import tempfile
import termios
import time

PROGRAM = Path(sys.argv[1]).expanduser().resolve() if len(sys.argv) > 1 else Path(__file__).resolve().parents[1] / "qpick"

def smoke(machines, width):
    with tempfile.TemporaryDirectory(prefix="qpick-ui-") as folder:
        folder = Path(folder)
        checkout = folder / "checkout"
        subprocess.run(["git", "init", "-q", str(checkout)], check=True)
        tickets = folder / "tickets.csv"
        tickets.write_text("ticket,priority,title,requirements,status\nPT-1000,P0,Example ticket,Draw a prototype,open\nPT-1001,P2,Documentation update,Update guide,open\n")
        config = folder / "test.qpick"
        config.write_text(json.dumps({"minimize_app": "off", "desk": str(folder / "desk"), "active": "ui", "projects": {"ui": {
            "root": str(checkout), "name": "UI fixture", "base": "HEAD", "tickets": str(tickets), "machines": machines}}}))
        master, slave = pty.openpty()
        fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", 27, width, 0, 0))
        env = dict(os.environ, TERM="xterm-256color", QPICK_CONFIG=str(config), QPICK_OFFLINE="1")
        for key in ("OUT", "TICKETS", "MERGE_DIR"):
            env.pop(key, None)
        child = subprocess.Popen([str(PROGRAM), "--project", "ui"], stdin=slave, stdout=slave, stderr=slave, env=env)
        os.close(slave)
        transcript = bytearray()

        def collect(seconds):
            end = time.monotonic() + seconds
            while time.monotonic() < end:
                if select.select([master], [], [], 0.04)[0]:
                    try:
                        transcript.extend(os.read(master, 65536))
                    except OSError:
                        break

        try:
            collect(0.5)
            for key in (b"\x1b[15~", b"M", b"\x1b", b"\x1b[17~", b"\r", b"\x1b",
                        b"\x1b[18~", b"\x1b[19~", b"\x1b[20~", b"\x1b[21~", b"\x1b[23~",
                        b"\x1b[24~", b"\x0e", b"#", b"\x1b", b"\x1bOP", b"T", b"\x1b",
                        b"|", b"\x1b", b"*", b"\x1b", b"+", b"\x1b", b"!", b"\x1b"):
                if child.poll() is not None:
                    break
                os.write(master, key)
                collect(0.16)
            if child.poll() is None:
                os.write(master, b"\x11")
                collect(0.16)
                os.write(master, b"k\r")
            collect(0.3)
            code = child.wait(timeout=3)
            if code or b"Traceback" in transcript:
                raise AssertionError(transcript.decode(errors="replace")[-3500:])
            for expected in (b"UI fixture", b"Configuration", b"Local model machines", b"Settings", b"Desk status report", b"Global dispatch", b"Accounts and permissions"):
                if expected not in transcript:
                    raise AssertionError("Missing terminal label " + repr(expected))
            print("Terminal navigation passed:", width, "columns,", len(machines), "machine(s)")
        finally:
            if child.poll() is None:
                child.kill()
                child.wait()
            os.close(master)

smoke({}, 80)
smoke({
    "lab": {"name": "Lab SSH", "ssh": "user@lab", "port": 8098, "remote_port": 8091, "model": "qwen3", "qwen4": ""},
    "local-api": {"name": "API only", "ssh": "", "port": 8099, "remote_port": 8091,
                  "model": "qwen3", "endpoint": "http://127.0.0.1:11434/v1"},
}, 120)

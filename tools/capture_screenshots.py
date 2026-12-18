#!/usr/bin/env python3
"""Capture genuine terminal screenshots of QPick using synthetic demo data."""
import csv
import fcntl
import html
import json
import os
from pathlib import Path
import pty
import re
import select
import shutil
import struct
import subprocess
import tempfile
import termios
import time

ROOT = Path(__file__).resolve().parent.parent
OUT_DIR = ROOT / "docs" / "screenshots"

# Standard xterm 256-color base palette
def _default_palette():
    pal = [
        "#000000", "#cd0000", "#00cd00", "#cdcd00", "#0000ee", "#cd00cd", "#00cdcd", "#e5e5e5",
        "#7f7f7f", "#ff0000", "#00ff00", "#ffff00", "#5c5cff", "#ff00ff", "#00ffff", "#ffffff",
    ]
    steps = [0, 95, 135, 175, 215, 255]
    for r in steps:
        for g in steps:
            for b in steps:
                pal.append(f"#{r:02x}{g:02x}{b:02x}")
    for i in range(24):
        v = 8 + i * 10
        pal.append(f"#{v:02x}{v:02x}{v:02x}")
    return pal


class TermBuffer:
    def __init__(self, rows=32, cols=110, default_bg="#181b22", default_fg="#e6edf3"):
        self.rows = rows
        self.cols = cols
        self.default_bg = default_bg
        self.default_fg = default_fg
        self.palette = _default_palette()
        self.r = 0
        self.c = 0
        self.fg = None
        self.bg = None
        self.bold = False
        self.dim = False
        self.underline = False
        self.reverse = False
        self.last_ch = " "
        self.buf = ""
        self.grid = [[(" ", None, None, False, False, False, False) for _ in range(cols)] for _ in range(rows)]

    def _cell(self, ch=" "):
        return (ch, self.fg, self.bg, self.bold, self.dim, self.underline, self.reverse)

    def _blank(self, bg=None):
        return (" ", None, bg, False, False, False, False)

    def feed(self, data: str):
        s = self.buf + data
        self.buf = ""
        i = 0
        n = len(s)
        while i < n:
            ch = s[i]
            if ch == "\x1b":
                if i + 1 >= n:
                    self.buf = s[i:]
                    break
                nxt = s[i + 1]
                if nxt == "[":
                    m = re.match(r"\x1b\[([0-9;?]*[@-~])", s[i:])
                    if not m:
                        if len(s) - i < 64:
                            self.buf = s[i:]
                            break
                        i += 2
                        continue
                    seq = m.group(1)
                    i += len(m.group(0))
                    self._csi(seq[:-1], seq[-1])
                elif nxt == "]":
                    end_bel = s.find("\x07", i + 2)
                    end_st = s.find("\x1b\\", i + 2)
                    candidates = [x for x in (end_bel, end_st) if x != -1]
                    if not candidates:
                        if len(s) - i < 256:
                            self.buf = s[i:]
                            break
                        i += 2
                        continue
                    end = min(candidates)
                    osc = s[i + 2:end]
                    self._osc(osc)
                    i = end + (2 if end == end_st else 1)
                elif nxt in ("(", ")", "*", "+"):
                    if i + 2 >= n:
                        self.buf = s[i:]
                        break
                    i += 3
                else:
                    i += 2
            elif ch == "\r":
                self.c = 0
                i += 1
            elif ch == "\n":
                self.r = min(self.rows - 1, self.r + 1)
                i += 1
            elif ch == "\b":
                self.c = max(0, self.c - 1)
                i += 1
            elif ch == "\t":
                self.c = min(self.cols - 1, (self.c // 8 + 1) * 8)
                i += 1
            elif ord(ch) < 32:
                i += 1
            else:
                if self.r < self.rows and self.c < self.cols:
                    self.grid[self.r][self.c] = self._cell(ch)
                    self.last_ch = ch
                    self.c += 1
                    if self.c >= self.cols:
                        self.c = self.cols - 1
                i += 1

    def _osc(self, osc: str):
        # Parse OSC 4;idx;rgb:RRRR/GGGG/BBBB or #RRGGBB
        parts = osc.split(";")
        if parts[0] == "4":
            for j in range(1, len(parts) - 1, 2):
                try:
                    idx = int(parts[j])
                    val = parts[j + 1]
                    if val.startswith("rgb:"):
                        r_, g_, b_ = val[4:].split("/")
                        ri = int(r_[:2], 16)
                        gi = int(g_[:2], 16)
                        bi = int(b_[:2], 16)
                        self.palette[idx] = f"#{ri:02x}{gi:02x}{bi:02x}"
                    elif val.startswith("#") and len(val) == 7:
                        self.palette[idx] = val
                except Exception:
                    pass

    def _csi(self, params: str, cmd: str):
        priv = params.startswith("?")
        clean = params.lstrip("?")
        nums = [int(x) if x else 0 for x in clean.split(";")] if clean else []

        def p(idx=0, default=1):
            v = nums[idx] if idx < len(nums) else 0
            return default if v == 0 else v

        if priv:
            if cmd == "h" and 1049 in nums:
                self.grid = [[self._blank(self.bg) for _ in range(self.cols)] for _ in range(self.rows)]
                self.r = self.c = 0
            return
        if cmd in ("H", "f"):
            self.r = max(0, min(self.rows - 1, p(0, 1) - 1))
            self.c = max(0, min(self.cols - 1, p(1, 1) - 1))
        elif cmd == "A":
            self.r = max(0, self.r - p(0, 1))
        elif cmd == "B":
            self.r = min(self.rows - 1, self.r + p(0, 1))
        elif cmd == "C":
            self.c = min(self.cols - 1, self.c + p(0, 1))
        elif cmd == "D":
            self.c = max(0, self.c - p(0, 1))
        elif cmd == "G":
            self.c = max(0, min(self.cols - 1, p(0, 1) - 1))
        elif cmd == "d":
            self.r = max(0, min(self.rows - 1, p(0, 1) - 1))
        elif cmd == "J":
            mode = nums[0] if nums else 0
            if mode in (2, 3):
                self.grid = [[self._blank(self.bg) for _ in range(self.cols)] for _ in range(self.rows)]
            elif mode == 0:
                for cc in range(self.c, self.cols):
                    self.grid[self.r][cc] = self._blank(self.bg)
                for rr in range(self.r + 1, self.rows):
                    self.grid[rr] = [self._blank(self.bg) for _ in range(self.cols)]
        elif cmd == "K":
            mode = nums[0] if nums else 0
            if mode == 0:
                for cc in range(self.c, self.cols):
                    self.grid[self.r][cc] = self._blank(self.bg)
            elif mode == 1:
                for cc in range(0, self.c + 1):
                    self.grid[self.r][cc] = self._blank(self.bg)
            elif mode == 2:
                self.grid[self.r] = [self._blank(self.bg) for _ in range(self.cols)]
        elif cmd == "X":
            cnt = p(0, 1)
            for cc in range(self.c, min(self.cols, self.c + cnt)):
                self.grid[self.r][cc] = self._blank(self.bg)
        elif cmd == "b":
            cnt = p(0, 1)
            for _ in range(cnt):
                if self.c < self.cols:
                    self.grid[self.r][self.c] = self._cell(self.last_ch)
                    self.c = min(self.cols - 1, self.c + 1)
        elif cmd == "m":
            if not nums:
                nums = [0]
            k = 0
            while k < len(nums):
                v = nums[k]
                if v == 0:
                    self.fg = self.bg = None
                    self.bold = self.dim = self.underline = self.reverse = False
                elif v == 1:
                    self.bold = True
                elif v == 2:
                    self.dim = True
                elif v == 4:
                    self.underline = True
                elif v == 7:
                    self.reverse = True
                elif v == 22:
                    self.bold = self.dim = False
                elif v == 24:
                    self.underline = False
                elif v == 27:
                    self.reverse = False
                elif 30 <= v <= 37:
                    self.fg = v - 30
                elif v == 39:
                    self.fg = None
                elif 40 <= v <= 47:
                    self.bg = v - 40
                elif v == 49:
                    self.bg = None
                elif 90 <= v <= 97:
                    self.fg = v - 90 + 8
                elif 100 <= v <= 107:
                    self.bg = v - 100 + 8
                elif v == 38 and k + 1 < len(nums):
                    if nums[k + 1] == 5 and k + 2 < len(nums):
                        self.fg = nums[k + 2]
                        k += 2
                    elif nums[k + 1] == 2 and k + 4 < len(nums):
                        self.fg = f"#{nums[k+2]:02x}{nums[k+3]:02x}{nums[k+4]:02x}"
                        k += 4
                elif v == 48 and k + 1 < len(nums):
                    if nums[k + 1] == 5 and k + 2 < len(nums):
                        self.bg = nums[k + 2]
                        k += 2
                    elif nums[k + 1] == 2 and k + 4 < len(nums):
                        self.bg = f"#{nums[k+2]:02x}{nums[k+3]:02x}{nums[k+4]:02x}"
                        k += 4
                k += 1

    def resolve_color(self, c, default):
        if c is None:
            return default
        if isinstance(c, str):
            return c
        if 0 <= c < len(self.palette):
            return self.palette[c]
        return default

    def to_svg(self, window_title: str) -> str:
        cw = 8.43
        ch = 18.0
        pad_x = 16
        title_h = 34
        pad_y = 12
        width = round(self.cols * cw + pad_x * 2)
        height = round(self.rows * ch + title_h + pad_y * 2)

        # Estimate dominant canvas bg from palette/grid
        bg_counts = {}
        for row in self.grid:
            for cell in row:
                b = self.resolve_color(cell[2], self.default_bg)
                bg_counts[b] = bg_counts.get(b, 0) + 1
        canvas_bg = max(bg_counts, key=bg_counts.get) if bg_counts else self.default_bg

        out = [
            f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">',
            f'<defs><style>.t {{ font-family: "SFMono-Regular", Menlo, Monaco, Consolas, "DejaVu Sans Mono", monospace; font-size: 14px; white-space: pre; }}</style></defs>',
            f'<rect width="{width}" height="{height}" rx="11" fill="{canvas_bg}" stroke="#30363d" stroke-width="1.5"/>',
            f'<path d="M 1 11 A 10 10 0 0 1 11 1 L {width-11} 1 A 10 10 0 0 1 {width-1} 11 L {width-1} {title_h} L 1 {title_h} Z" fill="#1e222a" opacity="0.92"/>',
            '<circle cx="20" cy="17" r="6" fill="#ff5f56"/>',
            '<circle cx="40" cy="17" r="6" fill="#ffbd2e"/>',
            '<circle cx="60" cy="17" r="6" fill="#27c93f"/>',
            f'<text x="{width // 2}" y="22" text-anchor="middle" fill="#9da5b4" font-family="-apple-system, BlinkMacSystemFont, Segoe UI, sans-serif" font-size="12" font-weight="600">{html.escape(window_title)}</text>',
        ]

        y0 = title_h + pad_y
        bg_rects = []
        text_lines = []
        for ri, row in enumerate(self.grid):
            ry = y0 + ri * ch
            runs = []
            for ci, (glyph, fg_i, bg_i, bold, dim, ul, rev) in enumerate(row):
                fg_c = self.resolve_color(fg_i, self.default_fg)
                bg_c = self.resolve_color(bg_i, canvas_bg)
                if rev:
                    fg_c, bg_c = bg_c, fg_c
                style = (fg_c, bg_c, bold, dim, ul)
                if runs and runs[-1][0] == style:
                    runs[-1][2].append(glyph)
                else:
                    runs.append([style, ci, [glyph]])

            last_non_space = -1
            for ci, cell in enumerate(row):
                if cell[0] != " ":
                    last_non_space = ci

            for (fg_c, bg_c, bold, dim, ul), ci, chars in runs:
                if bg_c != canvas_bg:
                    rx = pad_x + ci * cw
                    rw = len(chars) * cw + 0.3
                    bg_rects.append(f'<rect x="{rx:.1f}" y="{ry:.1f}" width="{rw:.1f}" height="{ch + 0.4:.1f}" fill="{bg_c}"/>')

            if last_non_space >= 0:
                tspans = []
                for (fg_c, bg_c, bold, dim, ul), ci, chars in runs:
                    if ci > last_non_space:
                        break
                    end_ci = min(last_non_space + 1, ci + len(chars))
                    txt = "".join(chars[:end_ci - ci])
                    if not txt:
                        continue
                    attrs = [f'fill="{fg_c}"']
                    if bold:
                        attrs.append('font-weight="bold"')
                    if dim:
                        attrs.append('opacity="0.65"')
                    if ul:
                        attrs.append('text-decoration="underline"')
                    tspans.append(f'<tspan {" ".join(attrs)}>{html.escape(txt)}</tspan>')
                if tspans:
                    text_lines.append(
                        f'<text x="{pad_x}" y="{ry + 14.0:.1f}" class="t" xml:space="preserve">{"".join(tspans)}</text>'
                    )

        out.extend(bg_rects)
        out.extend(text_lines)
        out.append("</svg>\n")
        return "\n".join(out)


def setup_demo_env(tmp_dir: Path, theme: str = "obsidian"):
    repo = tmp_dir / "demo-app"
    repo.mkdir(parents=True)
    subprocess.run(["git", "-C", str(repo), "init", "-b", "main"], capture_output=True, check=True)
    (repo / "README.md").write_text("# Demo App\n")
    (repo / "docs" / "programme" / "tickets").mkdir(parents=True)
    (repo / "docs" / "adr").mkdir(parents=True)
    (repo / "docs" / "adr" / "0001-use-oauth2-pkce.md").write_text("# ADR 0001: Use OAuth2 PKCE\n\nStatus: Accepted\n")

    tickets = [
        ("PT-0001", "P1", "Add OAuth2 PKCE sign-in flow and token refresh", "open", "EXECUTE"),
        ("PT-0002", "P1", "Add Redis rate limiting on public webhook endpoints", "open", "EXECUTE"),
        ("PT-0003", "P2", "Build responsive checkout summary & invoice preview", "open", "EXECUTE"),
        ("PT-0004", "P2", "Export billing invoices to PDF with tax breakdown", "open", "EXECUTE"),
        ("PT-0005", "P2", "Research GraphQL cursor pagination vs keyset cursors", "open", "RESEARCH"),
        ("PT-0006", "P3", "Design WCAG AA dark-mode colour tokens across cards", "open", "PLAN"),
        ("PT-0007", "P3", "Add property-based pricing & VAT rounding unit tests", "open", "EXECUTE"),
        ("PT-0008", "P3", "Write Ollama local/remote quickstart guide for contributors", "done", "EXECUTE"),
        ("PT-0009", "P4", "Structured audit log correlation IDs across workers", "done", "EXECUTE"),
        ("PT-0010", "P4", "Add retry backoff jitter for transient webhook 503s", "open", "EXECUTE"),
    ]
    csv_path = repo / "docs" / "programme" / "tickets" / "phase-1.csv"
    with csv_path.open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["ticket", "priority", "title", "done_when", "requirements", "status", "work_mode"])
        for tid, pri, title, st, mode in tickets:
            w.writerow([tid, pri, title, f"{title} verified with unit tests", title, st, mode])

    subprocess.run(["git", "-C", str(repo), "add", "."], capture_output=True, check=True)
    subprocess.run(
        ["git", "-C", str(repo), "-c", "user.name=Demo", "-c", "user.email=demo@example.invalid",
         "-c", "commit.gpgsign=false", "commit", "-m", "Initial demo project"],
        capture_output=True, check=True,
    )

    desk = tmp_dir / "desk"
    desk.mkdir()
    (desk / "quota-snapshot.json").write_text(json.dumps({
        "gemini": {"5h": {"used": 12, "reset": time.time() + 14400}, "weekly": {"used": 34, "reset": time.time() + 345600}},
        "agyclaude": {"5h": {"used": 8, "reset": time.time() + 14400}, "weekly": {"used": 41, "reset": time.time() + 345600}},
        "codex": {"5h": {"used": 18, "reset": time.time() + 10800}, "weekly": {"used": 29, "reset": time.time() + 432000}},
        "claude": {"5h": {"used": 0, "reset": time.time() + 14400}, "weekly": {"used": 22, "reset": time.time() + 259200}},
    }))
    (desk / "summary.tsv").write_text(
        "PT-0008\t4\tDONE\t1\tcodex\tPASS\n"
        "PT-0009\t6\tDONE\t2\tgemini\tPASS\n"
        "PT-0003\t3\tBLOCKED\t0\tclaude\tunchecked\n"
    )
    (desk / "PT-0008.log").write_text("Implemented Ollama quickstart guide.\nRESULT: DONE\n")
    (desk / "PT-0009.log").write_text("Added request_id correlation across worker logs.\nRESULT: DONE\n")
    (desk / "PT-0003.log").write_text("QUESTION: Should VAT be shown per line item or on total?\nRESULT: QUESTION\n")

    cfg_path = tmp_dir / "qpick.json"
    cfg_path.write_text(json.dumps({
        "active": "demo-app",
        "projects": {
            "demo-app": {
                "root": str(repo),
                "name": "Demo App",
                "base": "main",
                "desk": str(desk),
                "tickets": str(csv_path),
                "auto_workers": ["claude", "codex", "gemini", "copilot", "starcoder2"],
                "appearance": {"theme": theme, "splash": False},
                "machines": {
                    "starcoder2": {
                        "name": "Ollama StarCoder2",
                        "ssh": "",
                        "port": 11434,
                        "remote_port": 11434,
                        "model": "starcoder2",
                        "qwen4": "",
                        "gpu": False,
                        "endpoint": "http://127.0.0.1:11434/v1",
                    }
                },
            }
        },
    }))
    return cfg_path


def run_pty_capture(cfg_path: Path, keys: list[tuple[float, bytes]], wait_after=0.9,
                    rows=34, cols=118, offline=True) -> TermBuffer:
    term = TermBuffer(rows=rows, cols=cols)
    pid, fd = pty.fork()
    if pid == 0:
        os.environ["TERM"] = "xterm-256color"
        os.environ["COLORTERM"] = "truecolor"
        if offline:
            os.environ["QPICK_OFFLINE"] = "1"
        else:
            os.environ.pop("QPICK_OFFLINE", None)
        os.environ["QPICK_BG_APP"] = "1"
        os.environ["QPICK_CONFIG"] = str(cfg_path)
        os.execvp("python3", ["python3", str(ROOT / "qpick"), "--project", "demo-app"])
    fcntl.ioctl(fd, termios.TIOCSWINSZ, struct.pack("HHHH", rows, cols, 0, 0))

    def drain(dur):
        end = time.time() + dur
        while time.time() < end:
            r, _, _ = select.select([fd], [], [], 0.05)
            if r:
                try:
                    chunk = os.read(fd, 8192)
                    if not chunk:
                        break
                    term.feed(chunk.decode("utf-8", "replace"))
                except OSError:
                    break

    drain(1.1)
    for pause, seq in keys:
        os.write(fd, seq)
        drain(pause)
    drain(wait_after)
    try:
        os.kill(pid, 9)
    except OSError:
        pass
    try:
        os.waitpid(pid, 0)
    except OSError:
        pass
    return term


def main():
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as td:
        base = Path(td)
        cfg_obs = setup_demo_env(base / "obs", theme="obsidian")
        cfg_blh = setup_demo_env(base / "blh", theme="blahaj")

        shots = [
            ("tickets-obsidian.svg", cfg_obs, [], "QPick Agentic Ticketing - F1 Tickets (Obsidian)"),
            ("tickets-blahaj.svg", cfg_blh, [], "QPick Agentic Ticketing - F1 Tickets (Transgender Blahaj)"),
            ("progress-blahaj.svg", cfg_blh, [(0.9, b"\x0e")], "QPick Agentic Ticketing - F2 Progress (Transgender Blahaj)"),
            ("ticket-menu-obsidian.svg", cfg_obs, [(0.7, b"\r")], "QPick Agentic Ticketing - Ticket Actions"),
        ]
        for filename, cfg, keys, title in shots:
            buf = run_pty_capture(cfg, keys)
            svg = buf.to_svg(title)
            out_path = OUT_DIR / filename
            out_path.write_text(svg)
            print(f"Captured {out_path} ({len(svg)} bytes)")


if __name__ == "__main__":
    main()

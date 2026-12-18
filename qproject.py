"""Project registration and isolated desk paths for qpick."""
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from tempfile import mkdtemp

from qartifacts import atomic

def config_path():
    explicit = os.environ.get("QPICK_CONFIG")
    if explicit:
        return Path(explicit).expanduser()
    bundled = Path(__file__).resolve().with_name("qpick.json")
    return bundled if bundled.exists() else Path.home() / ".config/qpick/config.json"

def read():
    try:
        return json.loads(config_path().read_text())
    except FileNotFoundError:
        return {}

def save(config):
    path = config_path()
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    atomic(path, json.dumps(config, indent=2) + "\n")

def root_folder(path):
    path = Path(path).expanduser().resolve()
    try:
        result = subprocess.run(["git", "-C", str(path), "rev-parse", "--show-toplevel"],
                                capture_output=True, text=True, check=True)
        return Path(result.stdout.strip()).resolve()
    except (OSError, subprocess.CalledProcessError):
        raise ValueError(str(path) + " is not a Git checkout") from None

def ensure_git_checkout(path, name=None):
    target = Path(path).expanduser().resolve()
    try:
        return root_folder(target)
    except ValueError:
        target.mkdir(parents=True, exist_ok=True)
        init = subprocess.run(["git", "-C", str(target), "init", "-b", "main"], capture_output=True, text=True)
        if init.returncode != 0:
            subprocess.run(["git", "-C", str(target), "init"], capture_output=True, text=True, check=True)
        has_head = subprocess.run(["git", "-C", str(target), "rev-parse", "--verify", "HEAD"],
                                  capture_output=True, text=True).returncode == 0
        if not has_head:
            entries = [p for p in target.iterdir() if p.name != ".git"]
            if not entries:
                readme = target / "README.md"
                readme.write_text("# %s\n" % ((name or target.name).strip() or "New Project"))
                subprocess.run(["git", "-C", str(target), "add", "README.md"], capture_output=True, text=True, check=True)
                subprocess.run(["git", "-C", str(target), "-c", "user.name=QPick", "-c", "user.email=qpick@local",
                                "-c", "commit.gpgsign=false", "commit", "-m", "Initial commit"],
                               capture_output=True, text=True, check=True)
            else:
                subprocess.run(["git", "-C", str(target), "-c", "user.name=QPick", "-c", "user.email=qpick@local",
                                "-c", "commit.gpgsign=false", "commit", "--allow-empty", "-m", "Initial commit"],
                               capture_output=True, text=True, check=True)
        return root_folder(target)

KEY_CONFIG_CATEGORIES = [
    "Machines & SSH · SSH hosts, tunnels, startup & model machines",
    "Helpers & Agent setups · enabled agents, models, profiles & autocompact",
    "Configuration · base branch, startup and Auto settings",
    "Theme · appearance and language",
    "Plugins · trusted extension folder",
    "Custom machine commands · this project",
]

def copy_key_configs(config, src_key, dst_key, kept_indices):
    import copy, shutil
    kept = set(kept_indices)
    src_proj = config["projects"][src_key]
    dst_proj = config["projects"][dst_key]
    src_desk = desk_path(config, src_key)
    dst_desk = desk_path(config, dst_key)
    dst_desk.mkdir(mode=0o700, parents=True, exist_ok=True)
    if 0 in kept:
        for field in ("machines", "sophie_host", "gpu_host", "connect_qwen", "startup_sessions", "startup_ssh_profiles"):
            if field in src_proj:
                dst_proj[field] = copy.deepcopy(src_proj[field])
        for m_key in src_proj.get("machines", {}):
            for prefix in ("use.", "autocompact."):
                sf = src_desk / (prefix + m_key)
                if sf.is_file():
                    shutil.copy2(sf, dst_desk / sf.name)
    if 1 in kept:
        for field in ("auto_workers", "worker_models", "helper_profiles", "startup_provider_checks"):
            if field in src_proj:
                dst_proj[field] = copy.deepcopy(src_proj[field])
        for worker in HELPERS:
            for prefix in ("use.", "autocompact."):
                sf = src_desk / (prefix + worker)
                if sf.is_file():
                    shutil.copy2(sf, dst_desk / sf.name)
    if 2 in kept:
        for field, val in src_proj.items():
            if field not in {"root", "name", "desk", "tickets", "base", "machines", "sophie_host", "gpu_host",
                             "connect_qwen", "startup_sessions", "startup_ssh_profiles", "auto_workers",
                             "worker_models", "helper_profiles", "startup_provider_checks", "worktrees",
                             "appearance", "extension_dir", "machine_commands", "legacy", "keep_legacy_desk", "merge"}:
                dst_proj[field] = copy.deepcopy(val)
        for fn in ("auto.json", "limits"):
            sf = src_desk / fn
            if sf.is_file():
                shutil.copy2(sf, dst_desk / fn)
    if 3 in kept and "appearance" in src_proj:
        dst_proj["appearance"] = copy.deepcopy(src_proj["appearance"])
    if 4 in kept and "extension_dir" in src_proj:
        dst_proj["extension_dir"] = src_proj["extension_dir"]
    if 5 in kept and "machine_commands" in src_proj:
        dst_proj["machine_commands"] = copy.deepcopy(src_proj["machine_commands"])

def register(config, path, legacy=False, name=None):
    root = root_folder(path)
    key = next((k for k, item in config.get("projects", {}).items()
                if Path(item["root"]).expanduser().resolve() == root), None)
    if key is not None:
        return key
    refs = subprocess.run(["git", "-C", str(root), "symbolic-ref", "--short", "HEAD"], capture_output=True, text=True)
    base = refs.stdout.strip() or "HEAD"
    label = re.sub(r"[^A-Za-z0-9_-]+", "-", root.name) or "project"
    key = label + "-" + hashlib.sha256(str(root).encode()).hexdigest()[:8]
    project = {"root": str(root), "name": name or root.name, "base": base}
    if legacy:
        project.update(base="m2-m3-local", legacy=True)
    config.setdefault("projects", {})[key] = project
    return key

def machine_entry(name, host, local_port, remote_port, model, controller=""):
    slug = re.sub(r"[^a-z0-9_-]+", "-", name.lower()).strip("-")
    if not slug or slug in ("claude", "codex", "copilot", "gemini", "both"):
        raise ValueError("Choose a distinct machine name")
    if host and (not re.fullmatch(r"[A-Za-z0-9_.@:-]+", host) or host.startswith("-")):
        raise ValueError("Enter an SSH host or user@host")
    if not (1 <= int(local_port) <= 65535 and 1 <= int(remote_port) <= 65535):
        raise ValueError("Ports must be between 1 and 65535")
    if controller and not re.fullmatch(r"[A-Za-z0-9_./-]+", controller):
        raise ValueError("Enter the remote model controller path without arguments")
    return slug, {"name": name, "ssh": host, "port": int(local_port), "remote_port": int(remote_port),
                  "model": model or "qwen4-35b-a3b", "qwen4": controller, "gpu": False}

def machines(project, out):
    entries = project.get("machines")
    if entries is None and project.get("legacy"):
        entries = {
            "sophie": {"name": "Sophie", "ssh": project.get("sophie_host", "qwen-sophie"),
                       "port": 8091, "remote_port": 8091, "qwen4": "/SSD/llm/bin/qwen4", "fan_controller": "/SSD/llm/bin/fan", "hardware": "dell-1u"},
            "3060": {"name": "3060", "ssh": project.get("gpu_host", "qwen-3060"),
                     "port": 8093, "remote_port": 8091, "qwen4": "/home/ecm/ai/llm/bin/qwen4", "gpu": True},
        }
    return {key: dict({"model": "qwen4-35b-a3b", "gpu": False, "qwen4": "", "remote_port": 8091}, **item)
                 | {"tree": str(worker_tree(project, out, key)), "branch": "qpick/" + key}
            for key, item in (entries or {}).items()}

HELPERS = ("codex", "claude", "gemini", "copilot")

def github_worktree(root, path):
    """Return a path that is empty or attached to the same Git repository."""
    target = Path(path).expanduser().resolve()
    source = Path(root).expanduser().resolve()
    if target == source:
        raise ValueError("Use a separate worker worktree, not the main checkout")
    if not target.exists():
        return str(target)
    def common(tree):
        value = subprocess.check_output(["git", "-C", str(tree), "rev-parse", "--git-common-dir"],
                                        text=True, stderr=subprocess.DEVNULL).strip()
        return (tree / value).resolve()
    if not (target / ".git").exists() or root_folder(target) != target or common(target) != common(source):
        raise ValueError("That folder is not a worktree of the project's Git repository")
    return str(target)

def wizard_project(config, initial=None):
    name = input("Project name: ").strip()
    if not name:
        return None
    root = input("Main Git checkout" + (" [" + initial + "]" if initial else "") + ": ").strip() or initial
    if not root:
        raise ValueError("Choose a main Git checkout")
    root = str(ensure_git_checkout(root))
    key = register(config, root, name=name)
    project = config["projects"][key]
    print("Worker worktrees are created inside this project's desk unless you specify another path.")
    enabled = input("Helpers for Auto, comma-separated [codex,gemini,copilot]: ").strip() or "codex,gemini,copilot"
    workers = list(dict.fromkeys(part.strip().lower() for part in enabled.split(",") if part.strip()))
    if any(worker not in HELPERS for worker in workers):
        raise ValueError("Choose from: " + ", ".join(HELPERS))
    project["auto_workers"] = workers
    project["worker_models"] = {}
    project["worktrees"] = {}
    for worker in workers:
        model = input(worker + " model [default]: ").strip()
        tree = input(worker + " worktree [managed]: ").strip()
        if model:
            project["worker_models"][worker] = " ".join(model.split()[:2])
        if tree:
            project["worktrees"][worker] = github_worktree(project["root"], tree)
    csv = input("Ticket CSV path or glob [detect or create one]: ").strip()
    if csv: project["tickets"] = csv
    mode = input("Appearance [terminal / dark / light / contrast]: ").strip().lower()
    if mode in ("terminal", "dark", "light", "contrast"):
        project["appearance"] = {"theme": mode}
    print("You can add SSH or API-only machines now, or later in Configuration.")
    while True:
        label = input("Local model machine name (Enter to finish): ").strip()
        if not label:
            break
        try:
            host = input("SSH hostname or user@hostname (blank for API only): ").strip()
            alias, item = machine_entry(label, host, input("Local port [8091]: ").strip() or "8091",
                                        input("Remote port [8091]: ").strip() or "8091",
                                        input("Model ID: ").strip(),
                                        input("Remote controller path (optional): ").strip() if host else "")
            if not host:
                from urllib.parse import urlsplit
                endpoint = input("OpenAI-compatible API URL: ").strip()
                parts = urlsplit(endpoint)
                if parts.scheme not in ("http", "https") or not parts.hostname or parts.username or parts.password or parts.query or parts.fragment:
                    raise ValueError("Use an HTTP(S) API URL without credentials")
                item["endpoint"] = endpoint.rstrip("/")
            project.setdefault("machines", {})[alias] = item
            project["connect_qwen"] = True
        except ValueError as error:
            print(error)
    return key

def setup(initial=None):
    if not sys.stdin.isatty():
        raise ValueError("No qpick configuration. Run qpick in a terminal to set up the desk.")
    print("Set up QPick 1.01")
    desk = input("Ticket desk folder [~/.local/share/qpick]: ").strip() or "~/.local/share/qpick"
    config = {"desk": desk, "projects": {}}
    while not config.get("active"):
        staged = {"desk": desk, "projects": {}}
        try:
            key = wizard_project(staged, initial)
        except (ValueError, OSError, subprocess.CalledProcessError) as error:
            print(error)
            continue
        if key is None:
            raise ValueError("Project setup cancelled")
        config.update(staged, active=key)
    save(config)
    return config

def _curses_select_project(config):
    import curses, textwrap

    def _safe_add(scr, y, x, s, attr=0):
        h, w = scr.getmaxyx()
        if y < 0 or y >= h or x >= w:
            return
        try:
            scr.addnstr(y, max(0, x), s, max(0, w - max(0, x) - (1 if y == h - 1 else 0)), attr)
        except curses.error:
            pass

    def _init_colors():
        try:
            curses.start_color()
            curses.use_default_colors()
            bg = 235 if curses.COLORS >= 256 else curses.COLOR_BLACK
            fg = 255 if curses.COLORS >= 256 else curses.COLOR_WHITE
            sel_bg = 81 if curses.COLORS >= 256 else curses.COLOR_CYAN
            sel_fg = 16 if curses.COLORS >= 256 else curses.COLOR_BLACK
            curses.init_pair(30, fg, bg)
            curses.init_pair(31, sel_fg, sel_bg)
            return curses.color_pair(30), curses.color_pair(31) | curses.A_BOLD
        except curses.error:
            return curses.A_REVERSE, curses.A_BOLD

    def _ask(scr, DA, prompt, default=""):
        try:
            curses.curs_set(1)
        except curses.error:
            pass
        buf = list(default)
        scr.timeout(-1)
        while True:
            h, w = scr.getmaxyx()
            bw = min(w - 4, max(len(prompt) + 10, 56))
            y0 = max(1, (h - 5) // 2)
            x0 = max(0, (w - bw) // 2)
            _safe_add(scr, y0, x0, ("┌ " + prompt + " ").ljust(bw - 1, "─") + "┐", DA | curses.A_BOLD)
            val = "".join(buf)[-(bw - 6):]
            _safe_add(scr, y0 + 1, x0, ("│ " + val + "_").ljust(bw - 1) + "│", DA)
            _safe_add(scr, y0 + 2, x0, ("└─ Enter save · Esc cancel ").ljust(bw - 1, "─") + "┘", DA)
            scr.refresh()
            c = scr.getch()
            if c in (10, 13, curses.KEY_ENTER):
                try: curses.curs_set(0)
                except curses.error: pass
                return "".join(buf).strip()
            if c == 27:
                try: curses.curs_set(0)
                except curses.error: pass
                return None
            if c in (curses.KEY_BACKSPACE, 127, 8):
                if buf: buf.pop()
            elif 32 <= c < 127:
                buf.append(chr(c))

    def _dlg(scr, title, opts, msg=""):
        try:
            curses.curs_set(0)
        except curses.error:
            pass
        DA, DS = _init_colors()
        i = 0
        q = None
        scr.timeout(100)
        while True:
            h, w = scr.getmaxyx()
            if h < 6 or w < 24:
                scr.erase()
                _safe_add(scr, 0, 0, "Terminal too small", DA)
                scr.refresh()
                if scr.getch() == 27:
                    return None
                continue
            vis = [k for k, o in enumerate(opts) if not q or all(x in o.lower() for x in q.lower().split())]
            i = max(0, min(i, len(vis) - 1))
            bw = min(w - 4, max(len(title), max((len(o) for o in opts), default=0), 54) + 6)
            t_lines = textwrap.wrap(title, max(20, bw - 4)) or [""]
            t_extra = len(t_lines) if len(t_lines) > 1 else 0
            n = max(1, min(len(vis), h - 8 - t_extra))
            top = max(0, i - n + 1)
            y0 = max(1, (h - n - 5 - t_extra) // 2)
            x0 = max(0, (w - bw) // 2)
            scr.erase()
            if t_extra:
                _safe_add(scr, y0, x0, "┌" + "─" * (bw - 2) + "┐", DA | curses.A_BOLD)
                for ti, tl in enumerate(t_lines):
                    _safe_add(scr, y0 + 1 + ti, x0, ("│ " + tl).ljust(bw - 1) + "│", DA | curses.A_BOLD)
            else:
                _safe_add(scr, y0, x0, ("┌ " + t_lines[0] + " ").ljust(bw - 1, "─") + "┐", DA | curses.A_BOLD)
            sl = (" search: %s_" % q) if q is not None else (msg or (" / or type a letter to search (%d items)" % len(opts)))
            _safe_add(scr, y0 + 1 + t_extra, x0, ("│ " + sl[:bw - 4]).ljust(bw - 1) + "│", DA)
            for jj in range(n):
                row_y = y0 + 2 + t_extra + jj
                if top + jj < len(vis):
                    o = opts[vis[top + jj]]
                    on = top + jj == i
                    _safe_add(scr, row_y, x0, ("│ " + ("▸" if on else " ") + " " + o[:bw - 6]).ljust(bw - 1) + "│", DS if on else DA)
                else:
                    _safe_add(scr, row_y, x0, ("│" + ("  (nothing matches)" if not vis and jj == 0 else "")).ljust(bw - 1) + "│", DA)
            fy = y0 + 2 + t_extra + n
            hl = " ↑↓/jk choose · Enter pick · Esc cancel · q quit "
            _safe_add(scr, fy, x0, "└" + hl[:bw - 2].rjust(bw - 2, "─") + "┘", DA)
            scr.refresh()
            c = scr.getch()
            if c == -1:
                continue
            if c in (curses.KEY_UP,) or (q is None and c in (ord("k"),)):
                i = (i - 1) % max(1, len(vis))
            elif c in (curses.KEY_DOWN,) or (q is None and c in (ord("j"),)):
                i = (i + 1) % max(1, len(vis))
            elif c in (10, 13, curses.KEY_ENTER):
                if vis:
                    return vis[i]
            elif c == 27:
                if q is not None:
                    q = None
                else:
                    return None
            elif q is None and c == ord("q"):
                return None
            elif c == ord("/") and q is None:
                q = ""
            elif c in (curses.KEY_BACKSPACE, 127, 8) and q is not None:
                q = q[:-1] if q else None
            elif 32 <= c < 127:
                q = (q or "") + chr(c)

    def _dlg_multi(scr, title, opts, default_on=None):
        try:
            curses.curs_set(0)
        except curses.error:
            pass
        DA, DS = _init_colors()
        picked = set(default_on or ())
        i = 0
        scr.timeout(100)
        while True:
            h, w = scr.getmaxyx()
            rows = ["✓ Done · continue with selected", "Toggle all"] + [
                ("[%s] %s" % ("x" if idx in picked else " ", o)) for idx, o in enumerate(opts)
            ]
            i = max(0, min(i, len(rows) - 1))
            bw = min(w - 4, max(len(title), max((len(r) for r in rows), default=0), 56) + 6)
            n = max(1, min(len(rows), h - 7))
            top = max(0, i - n + 1)
            y0 = max(1, (h - n - 4) // 2)
            x0 = max(0, (w - bw) // 2)
            scr.erase()
            _safe_add(scr, y0, x0, ("┌ " + title + " ").ljust(bw - 1, "─") + "┐", DA | curses.A_BOLD)
            _safe_add(scr, y0 + 1, x0, ("│ Space toggles · Enter confirms · Esc cancels").ljust(bw - 1) + "│", DA)
            for jj in range(n):
                row_y = y0 + 2 + jj
                idx = top + jj
                on = idx == i
                _safe_add(scr, row_y, x0, ("│ " + ("▸" if on else " ") + " " + rows[idx][:bw - 6]).ljust(bw - 1) + "│", DS if on else DA)
            hl = " ↑↓/jk move · Space toggle · Enter confirm · Esc cancel "
            _safe_add(scr, y0 + 2 + n, x0, "└" + hl[:bw - 2].rjust(bw - 2, "─") + "┘", DA)
            scr.refresh()
            c = scr.getch()
            if c == -1:
                continue
            if c in (curses.KEY_UP, ord("k")):
                i = (i - 1) % len(rows)
            elif c in (curses.KEY_DOWN, ord("j")):
                i = (i + 1) % len(rows)
            elif c == ord(" "):
                if i == 0:
                    return sorted(picked)
                elif i == 1:
                    picked = set() if len(picked) == len(opts) else set(range(len(opts)))
                else:
                    idx = i - 2
                    if idx in picked:
                        picked.remove(idx)
                    else:
                        picked.add(idx)
            elif c in (10, 13, curses.KEY_ENTER):
                if i == 1:
                    picked = set() if len(picked) == len(opts) else set(range(len(opts)))
                else:
                    return sorted(picked)
            elif c in (27, ord("q")):
                return None

    def _run(scr):
        DA, _ = _init_colors()
        notice = ""
        while True:
            projects = config["projects"]
            keys = list(projects)
            active = config.get("active")
            opts = [
                ("%s%s · %s%s" % ("★ " if k == active else "  ", projects[k]["name"], projects[k]["root"], " [active]" if k == active else ""))
                for k in keys
            ] + ["+ Set up a new project", "⎘ Clone a project...", "✎ Rename a project", "✕ Delete a project"]
            choice = _dlg(scr, "QPick 1.01 · Choose a project", opts, notice)
            notice = ""
            if choice is None:
                return None
            if choice < len(keys):
                return keys[choice]
            if choice == len(keys):
                name = _ask(scr, DA, "New project name")
                if not name:
                    continue
                slug = re.sub(r"[^A-Za-z0-9_-]+", "-", name.strip().lower()).strip("-")
                default_root = str(Path.home() / slug) if slug else os.getcwd()
                root = _ask(scr, DA, "Git checkout path (creates new repo if missing)", default_root)
                if not root:
                    continue
                src_key = None
                kept_cfg = []
                if keys:
                    copy_opts = ["Start fresh (no copied settings)"] + [projects[k]["name"] + " · " + projects[k]["root"] for k in keys]
                    c_idx = _dlg(scr, "Copy key configs from another project?", copy_opts)
                    if c_idx is None:
                        continue
                    if c_idx > 0:
                        src_key = keys[c_idx - 1]
                        sel = _dlg_multi(scr, "Choose key configs to copy · Space toggles, Enter confirms", KEY_CONFIG_CATEGORIES, range(len(KEY_CONFIG_CATEGORIES)))
                        if sel is None:
                            continue
                        kept_cfg = sel
                try:
                    root = str(ensure_git_checkout(root, name=name))
                    key = register(config, root, name=name)
                    if src_key and kept_cfg:
                        copy_key_configs(config, src_key, key, kept_cfg)
                    config["active"] = key
                    save(config)
                    return key
                except Exception as err:
                    notice = str(err)
            elif choice == len(keys) + 1 and keys:
                import copy, csv, glob, shutil
                s_idx = _dlg(scr, "Clone settings from which project?", [projects[k]["name"] + " · " + projects[k]["root"] for k in keys])
                if s_idx is None:
                    continue
                src_key = keys[s_idx]
                src = projects[src_key]
                new_name = _ask(scr, DA, "New project name", src["name"] + " copy")
                if not new_name:
                    continue
                new_root_txt = _ask(scr, DA, "New project's Git checkout")
                if not new_root_txt:
                    continue
                try:
                    new_root = ensure_git_checkout(new_root_txt, name=new_name)
                    if any(Path(item["root"]).expanduser().resolve() == new_root for item in projects.values()):
                        notice = "That checkout is already registered as a project"
                        continue
                except (OSError, ValueError) as err:
                    notice = "Could not use that checkout: " + str(err)
                    continue
                categories = [
                    "Tickets · copy ticket files and desk edits",
                    *KEY_CONFIG_CATEGORIES,
                ]
                sel = _dlg_multi(scr, "Choose what to keep · Space toggles, Enter confirms", categories, range(len(categories)))
                if sel is None:
                    continue
                kept = set(sel)
                staged = copy.deepcopy(config)
                new_key = register(staged, str(new_root), name=new_name)
                if new_key in projects:
                    notice = "That checkout is already registered as a project"
                    continue
                proj = staged["projects"][new_key]
                src_proj = config["projects"][src_key]
                src_desk = desk_path(config, src_key)
                default_desk = str(Path.home() / ".local" / "share" / "qpick" / new_key)
                desk_txt = _ask(scr, DA, "New project's ticket desk path", default_desk)
                if desk_txt is None:
                    continue
                new_desk = Path(desk_txt).expanduser().resolve()
                if new_desk in [desk_path(config, item).resolve() for item in projects] or new_desk.exists():
                    notice = "Choose a new, unused ticket desk path"
                    continue
                proj["desk"] = str(new_desk)
                base_ref = _ask(scr, DA, "Base branch or ref", proj.get("base", "HEAD"))
                if base_ref is None:
                    continue
                proj["base"] = base_ref.strip() or proj.get("base", "HEAD")
                try:
                    new_desk.mkdir(mode=0o700, parents=True)
                    if 0 in kept:
                        src_root = Path(src_proj["root"]).expanduser()
                        pattern = src_proj.get("tickets")
                        if pattern and not os.path.isabs(os.path.expanduser(pattern)):
                            pattern = str(src_root / pattern)
                        if not pattern:
                            pattern = str(src_root / "docs" / "programme" / "tickets" / "*.csv")
                        files = sorted(glob.glob(os.path.expanduser(pattern)))
                        if not files:
                            fb = src_desk / "tickets.csv"
                            files = [str(fb)] if fb.is_file() else []
                        if files:
                            records = []
                            fields = ["ticket", "priority", "title", "done_when", "requirements", "status", "work_mode"]
                            for fp in files:
                                with open(fp, newline="") as f:
                                    rd = csv.DictReader(f)
                                    for fld in rd.fieldnames or []:
                                        if fld not in fields:
                                            fields.append(fld)
                                    records.extend(r for r in rd if r.get("ticket"))
                            tf = new_desk / "tickets.csv"
                            with tf.open("w", newline="") as f:
                                wr = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
                                wr.writeheader()
                                wr.writerows(records)
                            proj["tickets"] = str(tf)
                        for fn in ("desk.json", "ticked.txt", "urgent"):
                            sf = src_desk / fn
                            if sf.is_file():
                                shutil.copy2(sf, new_desk / fn)
                    copy_key_configs(staged, src_key, new_key, [idx - 1 for idx in kept if idx > 0])
                    staged["active"] = new_key
                    save(staged)
                    return new_key
                except (OSError, ValueError, csv.Error) as err:
                    notice = "Could not clone project: " + str(err)
            elif choice == len(keys) + 2 and keys:
                r_idx = _dlg(scr, "Rename which project?", [projects[k]["name"] + " · " + projects[k]["root"] for k in keys])
                if r_idx is not None:
                    k = keys[r_idx]
                    new_name = _ask(scr, DA, "New name for " + projects[k]["name"], projects[k]["name"])
                    if new_name:
                        projects[k]["name"] = new_name
                        save(config)
                        notice = "Renamed to " + new_name
            elif choice == len(keys) + 3 and keys:
                d_idx = _dlg(scr, "Delete which project from QPick?", [projects[k]["name"] + " · " + projects[k]["root"] for k in keys])
                if d_idx is None:
                    continue
                k = keys[d_idx]
                proj = projects[k]
                mode = _dlg(scr, "Remove " + proj["name"], [
                    "Cancel",
                    "Remove from QPick only",
                    "Move desk files to Trash",
                    "Move desk and Git checkout/worktrees to Trash",
                ])
                if mode is None or mode == 0:
                    continue
                try:
                    if mode == 1:
                        desk = desk_path(config, k)
                        if list(desk.glob("runner.*.pid")) or any(p.stat().st_size for p in desk.glob("queue.*")):
                            notice = "Finish or clear the project's queues before removing it"
                            continue
                        conf = _dlg(scr, f"Remove '{proj['name']}' from QPick and keep its files?", ["Cancel", "Remove"])
                        if conf != 1:
                            continue
                    else:
                        paths, warnings = removal_plan(config, k, include_checkout=(mode == 3))
                        review = ["Cancel", "Continue to second warning"] + warnings + [str(p) for p in paths]
                        if _dlg(scr, "Warning 1 of 2 · these files will move to Trash", review) != 1:
                            continue
                        perm = _ask(scr, DA, "Warning 2 of 2 · type the project name to move these files to Trash")
                        if perm != proj["name"]:
                            notice = "Project kept"
                            continue
                        if removal_plan(config, k, include_checkout=(mode == 3)) != (paths, warnings):
                            notice = "Project files changed during review. Review again."
                            continue
                        move_to_trash(paths)
                    projects.pop(k, None)
                    config["active"] = next(iter(projects), None)
                    save(config)
                    notice = "Removed " + proj["name"]
                    if not projects:
                        return None
                except (OSError, ValueError, subprocess.CalledProcessError) as err:
                    notice = str(err)

    selected = curses.wrapper(_run)
    if selected is None:
        if not config.get("projects"):
            config = setup()
            return config["active"]
        raise SystemExit(0)
    return selected

def select_project(config):
    projects = config["projects"]
    keys = list(projects)
    active = config.get("active")
    default = keys.index(active) + 1 if active in keys else 1
    if not sys.stdin.isatty():
        return keys[default - 1]
    if sys.stdout.isatty():
        return _curses_select_project(config)
    print("QPick 1.01 · Choose a project")
    for index, key in enumerate(keys, 1):
        item = projects[key]
        print(f"  {index}. {item['name']}  {item['root']}")
    print("  N. Set up a new project")
    while True:
        answer = input(f"Project [{default}]: ").strip()
        if not answer:
            return keys[default - 1]
        if answer.lower() == "n":
            import copy
            staged = copy.deepcopy(config)
            try:
                key = wizard_project(staged)
                if key:
                    config.update(staged)
                    return key
            except (ValueError, OSError, subprocess.CalledProcessError) as error:
                print(error)
        elif answer.isdecimal() and 1 <= int(answer) <= len(keys):
            return keys[int(answer) - 1]
        elif answer in projects:
            return answer
        else:
            print("Choose a project number, or N to add one.")

def desk_path(config, key):
    item = config["projects"][key]
    if item.get("keep_legacy_desk") and item.get("legacy"):
        return Path.home() / "qwork-out"
    if item.get("desk"):
        return Path(item["desk"]).expanduser().resolve()
    if not re.fullmatch(r"[A-Za-z0-9_-]+", key):
        raise ValueError("Invalid project ID")
    return Path(config["desk"]).expanduser().resolve() / key

def worker_tree(project, out, worker):
    if project.get("worktrees", {}).get(worker):
        return Path(project["worktrees"][worker]).expanduser()
    if project.get("legacy"):
        return Path.home() / ({"sophie": "liz-dev-qwen", "3060": "liz-dev-qwen-3060"}.get(worker, "liz-dev-helper-" + worker))
    return Path(out) / "worktrees" / worker

def activate(args):
    config = read()
    args = list(args)
    key = None
    force_select = False
    if args[:1] == ["--project"] and len(args) == 2:
        key, args = args[1], []
    if args == ["--select"]:
        force_select, args = True, []
    if args == ["--setup"]:
        config, args = setup(), []
        key = config["active"]
    if len(args) > 1 or (args and args[0].startswith("-")):
        raise ValueError("Usage: qpick [GIT-CHECKOUT] or qpick --project NAME")
    requested = args[0] if args else None
    if not config.get("projects"):
        config = setup(requested)
        key = config["active"]
    if requested:
        key = register(config, requested)
        config["active"] = key
        save(config)
    if force_select:
        key = select_project(config)
    else:
        key = key or select_project(config)
    if key not in config["projects"]:
        raise ValueError("Unknown project: " + key)
    project = config["projects"][key]
    if not Path(project["root"]).expanduser().is_dir():
        raise ValueError("The checkout for %s is missing. Choose another project or add its new path." % project["name"])
    root = root_folder(project["root"])
    prev_key = os.environ.get("QPICK_PROJECT_KEY")
    inherit_env = not prev_key or prev_key == key
    original_out = os.environ.get("OUT") if inherit_env else None
    out = Path(original_out).expanduser().resolve() if original_out else desk_path(config, key)
    out.mkdir(mode=0o700, parents=True, exist_ok=True)
    for worker, preference in project.get("worker_models", {}).items():
        if worker in HELPERS and not (out / ("use." + worker)).exists():
            atomic(out / ("use." + worker), preference + "\n")
    default_glob = str(root / "docs/programme/tickets/*.csv")
    ticket_path = project.get("tickets")
    if not ticket_path and not list((root / "docs/programme/tickets").glob("*.csv")):
        csv = out / "tickets.csv"
        if not csv.exists():
            atomic(csv, "ticket,priority,title,done_when,requirements,status,work_mode\n")
        ticket_path = str(csv)
    base_ref = project.get("base", "HEAD")
    if base_ref != "HEAD" and subprocess.run(["git", "-C", str(root), "rev-parse", "--verify", base_ref], capture_output=True).returncode != 0:
        cur_br = subprocess.run(["git", "-C", str(root), "symbolic-ref", "--short", "HEAD"], capture_output=True, text=True).stdout.strip()
        base_ref = cur_br or "HEAD"
        project["base"] = base_ref
    merge = project.get("merge") or (str(Path.home() / "liz-dev-qwen-merge") if project.get("legacy") else str(out / "worktrees" / "merge"))
    env_tickets = os.environ.get("TICKETS") if inherit_env else None
    os.environ.update(OUT=str(out), SRC=str(root), QPICK_PROJECT_ROOT=str(root), QPICK_BASE_REF=base_ref,
                      QPICK_PROJECT_KEY=key, QPICK_LEGACY="1" if project.get("legacy") else "0",
                      MERGE_DIR=os.path.expanduser(merge), TICKETS=env_tickets or os.path.expanduser(ticket_path or default_glob))
    os.environ["QPICK_SOPHIE_HOST"] = project.get("sophie_host", "qwen-sophie")
    os.environ["QPICK_3060_HOST"] = project.get("gpu_host", "qwen-3060")
    os.environ["QPICK_MACHINES"] = json.dumps(machines(project, out))
    os.environ["QPICK_WORKTREES"] = json.dumps(project.get("worktrees", {}))
    config["active"] = key
    save(config)
    return config, key, project, str(root), str(out)

def restart(program, key):
    environment = os.environ.copy()
    for key_name in ("OUT", "TICKETS", "SRC", "MERGE_DIR", "QPICK_PROJECT_ROOT", "QPICK_BASE_REF",
                     "QPICK_PROJECT_KEY", "QPICK_LEGACY", "QPICK_SOPHIE_HOST", "QPICK_3060_HOST", "QPICK_MACHINES", "QPICK_WORKTREES"):
        environment.pop(key_name, None)
    args = ["--setup"] if key == "--setup" else ["--select"] if key == "--select" else ["--project", key]
    os.execve(sys.executable, [sys.executable, program, *args], environment)

def removal_plan(config, key, include_checkout=False):
    project = config["projects"][key]
    desk = desk_path(config, key).resolve()
    root = Path(project["root"]).expanduser().resolve()
    if any(path.read_text(errors="replace").strip() for path in desk.glob("queue.*")):
        raise ValueError("Clear or finish this project's queues first")
    for marker in desk.glob("runner.*.pid"):
        try:
            pid = int(marker.read_text())
            if pid <= 0:
                continue
            os.kill(pid, 0)
        except (ProcessLookupError, ValueError, FileNotFoundError):
            continue
        raise ValueError("A worker is running for this project")
    paths = [desk] if desk.is_dir() else []
    warnings = []
    if root.exists():
        def git(path, *args):
            return subprocess.check_output(["git", "-c", "core.fsmonitor=false", "-C", str(path), *args],
                                           stderr=subprocess.DEVNULL)
        attached = []
        for field in git(root, "worktree", "list", "--porcelain", "-z").split(bytes(1)):
            if field.startswith(b"worktree "):
                tree = Path(os.fsdecode(field[9:])).resolve()
                if tree.is_dir():
                    attached.append(tree)
        examined = attached if include_checkout else [tree for tree in attached if tree == desk or tree.is_relative_to(desk)]
        for tree in examined:
            if git(tree, "status", "--porcelain", "--untracked-files=normal").strip():
                raise ValueError("Uncommitted or untracked work in " + str(tree) + ". Commit or move it first.")
            # A detached commit must be anchored by a branch or tag before removal.
            if git(tree, "rev-parse", "--verify", "HEAD").strip() and git(tree, "rev-list", "--count", "HEAD", "--not", "--branches", "--tags").strip() != b"0":
                raise ValueError("A commit in " + str(tree) + " is not on a branch or tag.")
        if include_checkout:
            paths.extend(attached)
            if root not in attached:
                paths.append(root)
            local = int(git(root, "rev-list", "--count", "--all", "--not", "--remotes").strip() or 0)
            warnings.append("Git attached · %d commit(s) absent from local remote-tracking refs" % local)
            if local:
                warnings.append("Push or back up local-only commits before emptying Trash.")
            if git(root, "stash", "list").strip():
                warnings.append("This Git repository also has stashed work.")
        elif examined:
            warnings.append("Managed Git worktrees checked · no uncommitted work")
    elif include_checkout:
        warnings.append("No Git checkout found at " + str(root))
    patch_count = len(list(desk.glob("*.patch")))
    if patch_count:
        warnings.append("%d ticket patch file(s) will move with the desk." % patch_count)
    protected = [Path.home().resolve(), Path("/"), Path(__file__).resolve().parent, config_path().resolve()]
    others = [path for k, item in config["projects"].items() if k != key
              for path in (desk_path(config, k).resolve(), Path(item["root"]).expanduser().resolve())]
    for path in paths:
        if any(path == other or other.is_relative_to(path) for other in protected):
            raise ValueError("Refusing to remove a protected location: " + str(path))
        if any(path == other or other.is_relative_to(path) or path.is_relative_to(other) for other in others):
            raise ValueError("A target overlaps another project's files: " + str(path))
        if not include_checkout and (path == root or root.is_relative_to(path)):
            raise ValueError("The desk contains the source checkout; choose the checkout removal option to review it")
    unique = sorted(set(paths), key=lambda path: (len(path.parts), str(path)))
    return [path for path in unique if not any(path != parent and path.is_relative_to(parent) for parent in unique)], warnings

def move_to_trash(paths):
    if not paths:
        return None
    if sys.platform == "win32":
        for path in paths:
            p = Path(path)
            if not p.exists():
                continue
            ps = (
                "Add-Type -AssemblyName Microsoft.VisualBasic; "
                f"$p = '{str(p).replace(chr(39), chr(39)*2)}'; "
                "if (Test-Path -LiteralPath $p -PathType Container) { "
                "[Microsoft.VisualBasic.FileIO.FileSystem]::DeleteDirectory($p, 'OnlyErrorDialogs', 'SendToRecycleBin') "
                "} else { "
                "[Microsoft.VisualBasic.FileIO.FileSystem]::DeleteFile($p, 'OnlyErrorDialogs', 'SendToRecycleBin') }"
            )
            subprocess.run(["powershell", "-NoProfile", "-Command", ps], check=True)
        return None
    trash = (Path.home() / ".Trash") if sys.platform == "darwin" else (Path.home() / ".local/share/Trash/files")
    trash.mkdir(mode=0o700, parents=True, exist_ok=True)
    if any(path.stat().st_dev != trash.stat().st_dev for path in paths):
        raise ValueError("One folder is on a different volume. Move it to Trash separately, then remove its project registration.")
    destination = Path(mkdtemp(prefix="QPick-project-", dir=trash))
    moves = [(path, destination / ("%02d-%s" % (index, path.name))) for index, path in enumerate(paths, 1)]
    completed = []
    try:
        for source, target in moves:
            source.rename(target)
            completed.append((source, target))
        atomic(destination / "restore.json", json.dumps({str(target): str(source) for source, target in completed}, indent=2))
    except OSError:
        for source, target in reversed(completed):
            target.rename(source)
        destination.rmdir()
        raise
    return destination

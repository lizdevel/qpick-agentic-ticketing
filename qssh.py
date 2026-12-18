"""OpenSSH arguments and separately managed terminal sessions (macOS, Linux, Windows)."""
import json
import os
from pathlib import Path
import shlex
import shutil
import signal
import subprocess
import sys
import uuid

LINUX_TERMINALS = ("x-terminal-emulator", "gnome-terminal", "konsole", "xfce4-terminal", "alacritty", "kitty", "xterm")


def arguments(machine, binary="ssh"):
    host = machine.get("ssh")
    if not host or host.startswith("-") or any(ch.isspace() for ch in host):
        raise ValueError("No valid SSH destination is configured")
    argv = [binary]
    if machine.get("ssh_port"):
        argv += ["-P" if binary in ("sftp", "scp") else "-p", str(int(machine["ssh_port"]))]
    if machine.get("identity"):
        argv += ["-i", os.path.expanduser(machine["identity"])]
    if machine.get("cipher"):
        argv += ["-c", machine["cipher"]]
    return argv + [host]


def _linux_terminal_cmd(invocation):
    pref = "auto"
    try:
        import qproject
        pref = qproject.read().get("linux_terminal", "auto")
    except Exception:
        pass
    candidates = []
    if pref and pref != "auto":
        candidates.append(pref)
    env_term = os.environ.get("TERMINAL")
    if env_term:
        candidates.append(env_term)
    candidates.extend(LINUX_TERMINALS)
    for term in candidates:
        exe = shutil.which(term)
        if not exe:
            continue
        base = Path(exe).name
        if base in ("gnome-terminal",):
            return [exe, "--", *invocation]
        if base in ("xfce4-terminal",):
            return [exe, "-e", shlex.join(invocation)]
        return [exe, "-e", *invocation]
    return None


def launch(out, name, argv):
    folder = Path(out) / "ssh-sessions"
    folder.mkdir(mode=0o700, exist_ok=True)
    token = uuid.uuid4().hex
    meta = folder / (token + ".json")
    meta.write_text(json.dumps(dict(name=name, token=token, argv=argv)))
    try:
        meta.chmod(0o600)
    except OSError:
        pass
    invocation = [sys.executable, str(Path(__file__).resolve()), token, str(meta)]
    if sys.platform == "darwin":
        script = meta.with_suffix(".command")
        script.write_text("#!/bin/sh\nexec " + shlex.join(invocation) + "\n")
        script.chmod(0o700)
        subprocess.run(["open", "-a", "Terminal", str(script)], check=True)
    elif sys.platform == "win32":
        wt = shutil.which("wt")
        if wt:
            subprocess.Popen([wt, "new-tab", *invocation])
        else:
            subprocess.Popen(["cmd", "/c", "start", f"QPick SSH - {name}", *invocation])
    else:
        cmd = _linux_terminal_cmd(invocation)
        if not cmd:
            raise OSError("No Linux terminal emulator found. Set one in Configuration -> Platform & OS.")
        subprocess.Popen(cmd, start_new_session=True)


def _pid_alive_qssh(pid, token):
    if sys.platform == "win32":
        res = subprocess.run(["tasklist", "/FI", f"PID eq {pid}", "/NH"], capture_output=True, text=True)
        return str(pid) in res.stdout
    command = subprocess.run(["ps", "-p", str(pid), "-o", "command="], capture_output=True, text=True).stdout
    return token in command and "qssh.py" in command


def sessions(out):
    results = []
    for meta in (Path(out) / "ssh-sessions").glob("*.json"):
        try:
            item = json.loads(meta.read_text())
            pid = int(meta.with_suffix(".pid").read_text())
            if _pid_alive_qssh(pid, item["token"]):
                results.append((item["name"], pid, item["token"]))
        except (OSError, ValueError, KeyError):
            continue
    return results


def stop(out, token):
    found = next((pid for _, pid, value in sessions(out) if value == token), None)
    if found is not None:
        os.kill(found, signal.SIGTERM)


def run(token, filename):
    path = Path(filename)
    data = json.loads(path.read_text())
    if path.stem != token or data["token"] != token:
        sys.exit("Invalid session ID")
    pid = path.with_suffix(".pid")
    transcript = path.with_suffix(".log")
    transcript.touch(mode=0o600, exist_ok=True)
    pid.write_text(str(os.getpid()))
    try:
        if sys.platform == "win32" or not shutil.which("script"):
            process = subprocess.Popen(data["argv"])
        elif sys.platform.startswith("linux"):
            process = subprocess.Popen(["script", "-q", "-c", shlex.join(data["argv"]), str(transcript)])
        else:
            process = subprocess.Popen(["script", "-q", str(transcript), *data["argv"]])

        def terminate(_sig, _frame):
            process.terminate()

        signal.signal(signal.SIGTERM, terminate)
        return process.wait()
    finally:
        pid.unlink(missing_ok=True)
        path.with_suffix(".command").unlink(missing_ok=True)


if __name__ == "__main__":
    sys.exit(run(*sys.argv[1:]))

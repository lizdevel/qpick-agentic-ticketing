#!/usr/bin/env python3
"""Exercise desk state and Git collection without provider calls."""
import ast
import curses
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import textwrap
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import qartifacts
import qledger
import qlimits
import qssh

def git(repo, *args):
    return subprocess.check_output(["git", "-c", "commit.gpgsign=false", "-c", "core.hooksPath=/dev/null", "-C", str(repo), *args], stderr=subprocess.PIPE)

with tempfile.TemporaryDirectory(prefix="qpick-check-") as directory:
    base = Path(directory)
    out = base / "desk"
    out.mkdir()
    config = {"usage_limits": {"codex": {"cap": 90, "override_until": time.time() + 3600}}}
    usage = {"codex": {"weekly": {"used": 96, "reset": time.time() + 3600}}}
    assert qlimits.check(out, "codex", "default", config, usage) == ("", False)
    usage["codex"]["weekly"]["used"] = 100
    assert qlimits.check(out, "codex", "default", config, usage)[1]
    usage["codex"]["weekly"]["reset"] = time.time() - 1
    assert not qlimits.check(out, "codex", "default", config, usage)[0]

    handover = qartifacts.save(out, "HANDOVER", "model", "PT-1000", "Work so far")
    qartifacts.atomic(out / "PT-1000.log", "PLAN_BEGIN\n# Plan\nDo the work.\nPLAN_END\nRESULT: DONE\n")
    assert qartifacts.finish(out, "model", "PT-1000", "PLAN", "NOCHANGE", time.time() + 1)
    assert handover["path"].read_text().startswith("NO LONGER APPLICABLE")
    assert any(item["kind"] == "PLAN" and item["status"] == "open" for item in qartifacts.list_files(out))
    run = qledger.start(out, "fixture", "model", "PT-1000", 2, .1)
    qledger.finish(out, run, "finished", {"total_cost_usd": .12, "usage": {"input_tokens": 200, "output_tokens": 50}})
    assert qledger.read(out)[0]["spend_usd"] == .12
    machine = {"ssh": "example-host", "ssh_port": 2222}
    assert qssh.arguments(machine, "scp") == ["scp", "-P", "2222", "example-host"]
    assert qssh.arguments(machine, "ssh") == ["ssh", "-p", "2222", "example-host"]
    source_tree = ast.parse((ROOT / "qpick").read_text())
    health = next(ast.literal_eval(node.value) for node in source_tree.body
                  if isinstance(node, ast.Assign)
                  and any(isinstance(target, ast.Name) and target.id == "HEALTH" for target in node.targets))
    subprocess.run(["sh", "-n"], input=health, text=True, check=True)
    subprocess.run(["bash", "-n", str(ROOT / "qwork")], check=True)
    ask_node = next(node for node in source_tree.body if isinstance(node, ast.FunctionDef) and node.name == "ask_line")
    ask_scope = {"curses": curses, "sys": sys, "textwrap": textwrap, "C": {"dlg": 0, "dlg_hdr": 0, "key": 0},
                 "UTF": False, "SYM": {"pick": ">"}, "tick": lambda: 100,
                 "_read_esc_or_paste": lambda screen: None, "paste_from_clipboard": lambda: "pasted text"}
    exec(compile(ast.Module(body=[ask_node], type_ignores=[]), "qpick-ask-line", "exec"), ask_scope)

    class AskScreen:
        def __init__(self, keys):
            self.keys = iter(keys)
        def timeout(self, _value): pass
        def getmaxyx(self): return 24, 80
        def addnstr(self, *_args): pass
        def refresh(self): pass
        def get_wch(self): return next(self.keys)
        def clear(self): pass

    ask = ask_scope["ask_line"]
    assert ask(AskScreen(["answer", "\n"]), "Question") == "answer"
    assert ask(AskScreen(["\x1b"]), "Question") is None
    assert ask(AskScreen(["\x16", "\n"]), "Question") == "pasted text"

    source, merge = base / "source", base / "merge"
    source.mkdir()
    git(source, "init", "-q")
    git(source, "config", "user.email", "qpick-fixture@example.invalid")
    git(source, "config", "user.name", "qpick fixture")
    (source / "conflict.txt").write_text("original\n")
    (source / "clean.txt").write_text("original\n")
    git(source, "add", ".")
    git(source, "commit", "-qm", "Fixture")
    git(source, "worktree", "add", "-qb", "merge-fixture", str(merge))
    (merge / "conflict.txt").write_text("different current line\n")
    git(merge, "commit", "-qam", "Conflicting local line")
    (source / "conflict.txt").write_text("ticket changes line\n")
    (out / "PT-1100.patch").write_bytes(git(source, "diff", "--binary"))
    git(source, "restore", "conflict.txt")
    (source / "clean.txt").write_text("clean ticket edit\n")
    (out / "PT-1101.patch").write_bytes(git(source, "diff", "--binary"))
    (out / "summary.tsv").write_text("PT-1100\t1\tDONE\t1\tcodex\tPASS\nPT-1101\t1\tDONE\t1\tcodex\tPASS\n")
    env = dict(os.environ, OUT=str(out), MERGE_DIR=str(merge), SRC=str(source), QPICK_LEGACY="0",
               QPICK_PROJECT_ROOT=str(source), QPICK_PROJECT_KEY="fixture", QPICK_MACHINES="{}")
    subprocess.run([str(ROOT / "qmerge"), "--attended"], check=True, env=env, capture_output=True)
    assert (out / "conflict-PT-1100.json").exists()
    assert "PT-1101" in (out / "merged.txt").read_text()
    assert (merge / "conflict.txt").read_text() == "different current line\n"
    assert (merge / "clean.txt").read_text() == "clean ticket edit\n"
    assert not git(merge, "ls-files", "-u")

    (out / "tree.codex").write_text(str(merge))
    (out / "global-hold").touch()
    subprocess.run([str(ROOT / "qsend"), "codex", "PT-1003"], check=True, env=env, capture_output=True)
    subprocess.run([str(ROOT / "qsend"), "codex", "PT-1002"], check=True,
                   env=dict(env, QPICK_PRIORITY="1"), capture_output=True)
    assert (out / "queue.codex").read_text().split() == ["PT-1002", "PT-1003"]
    subprocess.run([str(ROOT / "qsend"), "copilot", "PT-1001"], check=True, env=env, capture_output=True)
    assert (out / "queue.copilot").read_text().split() == ["PT-1001"]

print("Quota, queue, Copilot, and ask-dialog input checks passed")

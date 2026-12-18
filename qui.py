"""Small, explicit QPick extension protocol and terminal preferences."""
import json
from pathlib import Path
import shlex
import shutil
import subprocess

AUTHOR = "Elizabeth Cholmondeley Mullen"
EMAIL = "liz@liz.dev"
VERSION = "1.01"
LOGO = r"""
   ____  ____  _      __
  / __ \/ __ \(_)____/ /__
 / /_/ / /_/ / / ___/ //_/
/ ____/ ____/ / /__/ ,<
\___/_/   /_/\___/_/|_|
"""
GUIDE = [
    "Tickets: / searches, Space marks, Enter opens actions. b previews a bulk send.",
    "Auto: turns on dispatch. Configure workers, quotas and reassignment under Configuration.",
    "Progress: shows running and queued work. Check: questions and conflicts. ADRs: decisions.",
    "Files: J opens plans, research and handovers. API Spend shows metered runs.",
    "Machines: choose an SSH host or a model endpoint. Configuration: projects, logins, keys.",
    "Desk Ask: ~. Report: |. Pause and stop: *. Ctrl-Q exits. Shortcuts are configurable.",
]
TUTORIALS = [
    ("1. Getting Started & Navigation", [
        "Welcome to QPick - the ticket & worker control desk.",
        "",
        "Switching Screens:",
        "  • F1–F12 or Left/Right arrows (Ctrl-N / Ctrl-P) move between tabs.",
        "  • Quick-jump keys: # Configuration, ~ Desk Ask, | Status report,",
        "    * Global dispatch, J Files, ? Help, q / Ctrl-Q Quit.",
        "",
        "Projects:",
        "  • Open Configuration (#) -> Projects and desk paths to switch,",
        "    add, rename, or configure projects and worker worktrees.",
    ]),
    ("2. Working with Tickets", [
        "Browsing & Filtering:",
        "  • Up/Down, PgUp/PgDn, Home/End navigate the ticket list.",
        "  • / starts live title search (Enter keeps filter, Esc clears).",
        "  • 1–5 filter by priority (P1–P5); 0 clears priority filter.",
        "  • 6 = P1 only, 7 = P2 only, 8 = P3–P5, 9 = Claude-only toggle.",
        "  • a toggles closed tickets; R toggles Recommended; U toggles Urgent (P0).",
        "  • H toggles hidden tickets; P toggles Progress tickets.",
        "  • o opens Sort & Category filters; r reverses sort order.",
        "",
        "Selecting & Dispatching:",
        "  • Space marks/unmarks tickets; Tab shows full ticket details.",
        "  • Enter opens the action menu for marked (or highlighted) tickets.",
        "  • m marks a ticket done (merges first); Ctrl-V views patch/log.",
    ]),
    ("3. Auto Dispatch & Workers", [
        "Auto Mode (A):",
        "  • Press A on Tickets, Progress, Check, ADRs, or Helpers to open",
        "    the Auto Dispatch menu.",
        "  • Configure which workers are active, concurrency limits,",
        "    quota guards, and automatic reassignment.",
        "",
        "Global Dispatch (*):",
        "  • Press * from anywhere to pause, resume, or stop all workers.",
    ]),
    ("4. Progress, Check & ADRs", [
        "Progress:",
        "  • Shows currently running and queued tickets per worker.",
        "  • Press Enter on a run to inspect its live log or patch.",
        "",
        "Check (F11) & ADRs (F12):",
        "  • Check lists worker questions and unresolved merge conflicts.",
        "  • ADRs lists architectural decisions waiting for your review.",
    ]),
    ("5. Files, Desk Ask & Reports", [
        "Files (J):",
        "  • Opens HANDOVER, PLAN, and RESEARCH artifacts.",
        "  • Press R in Files to configure artifact retention.",
        "",
        "Desk Ask (~) & Status Report (|):",
        "  • ~ opens Desk Ask to query ticket state, routing, or limits.",
        "  • | generates a full Status Report of the desk.",
    ]),
    ("6. Machines, Keys & Extensions", [
        "Machines:",
        "  • Manage local model machines (SSH hosts, tunnels, endpoints).",
        "",
        "Configuration (#):",
        "  • Appearance & language (themes, reduced motion, splash screen).",
        "  • Global shortcuts (customize any tab or action keybind).",
        "  • API keys & Keychain storage, default editor, and extensions.",
    ]),
]
LANG = {
    "es": dict(Tickets="Tickets", Configuration="Configuración", Machines="Máquinas", Output="Salida",
               Progress="Progreso", Files="Archivos", About="Acerca de", Done="Terminados", Control="Control",
               Check="Revisión", Helpers="Asistentes", Extensions="Extensiones", Projects="Proyectos"),
    "fr": dict(Tickets="Tickets", Configuration="Configuration", Machines="Machines", Output="Sortie",
               Progress="Progression", Files="Fichiers", About="À propos", Done="Terminés", Control="Commande",
               Check="Vérification", Helpers="Assistants", Extensions="Extensions", Projects="Projets"),
}
ACTIONS = {"Configuration":"#", "Desk Ask":"~", "Status report":"|", "Global dispatch":"*",
           "Accounts":"!", "Context":"Y", "Files":"J", "Providers":"@", "Sharing":"+", "Help":"?",
           "Projects":"%", "Extensions":"^", "About":"$"}
# These actions are mapped to the existing screen handlers where possible.
ACTIONS.pop("Projects")
ACTIONS.pop("About")

def editor(app, path):
    command = shlex.split(app or "vi")
    if not command or not shutil.which(command[0]):
        raise ValueError("Configured editor is not installed")
    if Path(command[0]).name == "code":
        command.append("--wait")
    return command + [str(path)]

def extensions(directory):
    if not directory:
        return []
    root = Path(directory).expanduser().resolve()
    items = []
    for manifest in sorted(root.glob("*/qpick-extension.json")):
        try:
            data = json.loads(manifest.read_text())
            command = data["command"]
            executable = (manifest.parent / command).resolve()
            if data["api"] == 1 and executable.is_file() and executable.is_relative_to(manifest.parent.resolve()):
                items.append((str(data["name"]), executable))
        except (OSError, TypeError, ValueError, KeyError):
            continue
    return items

def run_extension(executable, snapshot):
    completed = subprocess.run([str(executable)], input=json.dumps({"api": 1, "desk": snapshot}),
                               text=True, capture_output=True, timeout=15, cwd=executable.parent,
                               env={"PATH": "/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin"})
    if completed.returncode:
        raise ValueError("Extension exited with status %d" % completed.returncode)
    reply = json.loads(completed.stdout)
    return str(reply["text"])[:16000]

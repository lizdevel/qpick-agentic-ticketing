# QPick Agentic Ticketing

By **Elizabeth Cholmondeley Mullen** ([liz@liz.dev](mailto:liz@liz.dev))

A local terminal control desk for Git projects and agentic coding workflows. Manage tickets, dispatch work across cloud agents (`claude`, `codex`, `gemini`, `copilot`), Perplexity, Proton Lumo, and any local or remote Ollama / OpenAI-compatible coding model (`starcoder2`, `deepseek-coder-v2`, `codellama`, `qwen`, etc.) or SSH host, isolate every worker in its own Git worktree, watch quotas and API spend, and review results before anything lands on your main branch.

Runs on **macOS**, **Linux**, and **Windows**.

---

## Screenshots

All screenshots below were captured using synthetic demo data.

### Ticket Desk (Obsidian theme)
![Ticket Desk - Obsidian Theme](docs/screenshots/tickets-obsidian.svg)

### Ticket Desk (Transgender Blahaj theme)
![Ticket Desk - Transgender Blahaj Theme](docs/screenshots/tickets-blahaj.svg)

### Progress & Queues (Transgender Blahaj theme)
![Progress & Queues - Transgender Blahaj Theme](docs/screenshots/progress-blahaj.svg)

### Ticket Action Dialog
![Ticket Action Dialog](docs/screenshots/ticket-menu-obsidian.svg)

---

## Quick Start & Basic Guide

1. **Launch `qpick`**
   - Run `qpick` in a terminal.
   - If you have no projects yet, QPick walks you through setting one up.
   - On the **Select Project** screen you can:
     - Pick an existing project and press `Enter` (goes through the splash screen straight to the desk).
     - **`+ Set up a new project`**: point to an existing Git checkout or a brand-new folder (QPick creates the folder, runs `git init`, and makes an initial commit for you). You can also copy key configs (machines, SSH, helpers, theme, Auto settings) from another project.
     - **`⎘ Clone a project...`**: duplicate an existing project and choose exactly what to keep (tickets, machines & SSH, helpers & agent setups, Auto config, theme, plugins, custom commands).
     - **`✎ Rename`** or **`✕ Delete`** a project.
   - Press **`Esc`** from the top level of any tab to jump back to the **Select Project** screen.

2. **Pick and send tickets (`F1 Tickets`)**
   - Move with **Up/Down**, **PgUp/PgDn**, or `g`/`h` (quarter-page jumps).
   - Search with `/` and type keywords; `Esc` clears search or filters.
   - Filter by priority (`1`–`5`, `6` = P1, `7` = P2, `8` = P3–P5, `0` = all), Pro tier (`9`), recommended (`R`), or urgent (`U`).
   - Press `Space` to mark one ticket, `T` for a multi-select checklist, or `N` to create a new ticket or ADR.
   - Press **`Enter`** on a ticket (or marked set) to send it to an agent, plan/research, edit, attach an ADR, or inspect its details.
   - Press **`A`** to toggle **Auto mode** (unattended wave dispatch) or **`b`** for **Bulk preview**.

3. **Watch progress & queues (`F2 Progress`)**
   - See priority completion, agent quotas (`$` refreshes), and what each agent is running or queuing.
   - Press **`Enter`** on a worker to inspect and reorder its queue (`+`/`-`, `T`/`B` top/bottom, `d` return to desk, `a` send a note to the worker's inbox).
   - Press **`v`** to switch runner log layouts (merged by time, side-by-side columns, or single worker).

4. **Review & merge (`F3 Check`, `F4 ADRs`, `F5 Done`, `F6 Git`)**
   - **`F3 Check`**: failures, blocked tickets, questions, and merge conflicts (`M` for merge conflicts).
   - **`F4 ADRs`**: Architecture Decision Records waiting for a decision (`N` creates a new ADR).
   - **`F5 Done`**: completed runs and saved patches (`Enter` to inspect/test/commit, `A` to clear all).
   - **`F6 Git`**: check branches, worktrees, diffs, signed commits, and merge work back to your main branch.

5. **Configure everything (`#` or `Configuration`)**
   - Press **`#`** from anywhere to open Settings: projects, machines, SSH/SFTP, helper profiles, usage limits, Auto dispatch, minimize/background app, **Platform & OS options** (Linux terminal, clipboard, credential store; Windows terminal), themes (including Pride themes), and `.qpick` settings export/import.
   - Press **`q`** or **`Ctrl-Q`** to minimize to the background (via `tmux`/`screen`/`dtach`/`zellij` on macOS/Linux) or quit cleanly.

---

## Installation & Dependencies

### Requirements

- **Python 3.10+**
- **Git**
- **Optional agent CLIs & API providers** (install or add whichever workers you want to use): `claude`, `codex`, `gemini` / `agy`, `copilot`, Perplexity API, Proton Lumo (`lumo` / API), or any local or remote Ollama / OpenAI-compatible model server.

### macOS

Everything uses Python's standard library, macOS Keychain (`security`), `pbcopy`, and Terminal.app. Optional: `brew install tmux` for background minimize.

```bash
./install.sh
qpick
```

### Linux

Optional system tools (install with `apt`, `dnf`, `pacman`, etc.):
- **Clipboard**: `wl-clipboard` (Wayland) or `xclip` / `xsel` (X11)
- **Credential store**: `libsecret-tools` (`secret-tool`), or QPick falls back to a `0600` local store in `~/.local/share/qpick/credentials.json`
- **Terminal emulator** (for separate SSH/SFTP windows): `gnome-terminal`, `konsole`, `xfce4-terminal`, `alacritty`, `kitty`, or `xterm`
- **Background minimize**: `tmux`, `screen`, `dtach`, or `zellij`

You can pick your preferred Linux terminal, clipboard tool, and credential store in **Configuration (`#`) → Platform & OS options (Linux / Windows)**.

```bash
./install.sh
qpick
```

### Windows

Requires **Python 3.10+**, **Git for Windows** (Git Bash provides POSIX shell helpers when running shell-based workers), and **`windows-curses`** for the terminal UI.

```powershell
.\install.ps1
qpick
```

Or install manually:

```powershell
pip install -r requirements.txt
python qpick
```

---

## Navigation Reference

| Screen | Purpose |
| --- | --- |
| `F1 Tickets` | Search, prioritize, plan, select, and send tickets. `Space` marks one, `T` opens a checklist, `N` creates a ticket/ADR. |
| `F2 Progress` | Watch running tickets, agent quotas (`$`), and reorder worker queues (`Enter`). `v` switches log layout. |
| `F3 Check` | Review failures, questions, and merge conflicts (`M`). |
| `F4 ADRs` | Review architecture decisions (`N` new ADR, `v` browse) and return instructions to workers. |
| `F5 Done` | Review completed runs and saved patches; `A` archives and clears displayed runs. |
| `F6 Git` | Review worktrees, branches, diffs, and merge work back to main. |
| `F7 Files` | Browse handovers, plans, research, and resolved files (`J` from Tickets or Helpers). |
| `F8 Helpers` | Manage enabled agents, models, efforts, usage limits (`%`), and profiles (`K`). |
| `F9 Machines` | Manage local/SSH model machines (`m` chooser, `$` SSH/SFTP sessions). |
| `F10 Server` | Maintenance actions for configured hosts and the desk. |
| `F11 Control` | Run desk commands and inspect live logs (`1-9`/`0` filter). |
| `F12 API Spend` | Review metered runs or start an API task/plan/research request (`a`). |
| `Configuration` | Projects, machines, settings transfer, providers, credentials, quotas, Auto, and Platform & OS options. |

Global shortcuts: `Left`/`Right` (or `Ctrl-N`/`Ctrl-P`) switch tabs, `Esc` returns to the project selector, `#` opens Settings, `~` opens Desk Ask, `|` opens Status Report, `*` opens global dispatch controls, and `?` lists all actions.

---

## Local Checks

```bash
python3 tools/check.py
python3 tools/smoke.py
```

Both use temporary desks, simulated usage, and offline terminal sessions.

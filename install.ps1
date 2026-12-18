$ErrorActionPreference = "Stop"

$Dest = if ($env:QPICK_INSTALL_DIR) { $env:QPICK_INSTALL_DIR } else { Join-Path $env:LOCALAPPDATA "qpick\bin" }
$Src = Split-Path -Parent $MyInvocation.MyCommand.Path

Write-Host "Installing QPick Agentic Ticketing (Windows) to $Dest"

if (-not (Get-Command python -ErrorAction SilentlyContinue)) {
    if (Get-Command winget -ErrorAction SilentlyContinue) {
        Write-Host "Installing Python 3.12 via winget..."
        winget install -e --id Python.Python.3.12 --accept-package-agreements --accept-source-agreements
    } else {
        Write-Error "Python 3.10+ is required. Install from https://www.python.org/downloads/ and re-run."
    }
}
if (-not (Get-Command git -ErrorAction SilentlyContinue)) {
    if (Get-Command winget -ErrorAction SilentlyContinue) {
        Write-Host "Installing Git for Windows via winget..."
        winget install -e --id Git.Git --accept-package-agreements --accept-source-agreements
    } else {
        Write-Error "Git for Windows is required. Install from https://git-scm.com/download/win and re-run."
    }
}

Write-Host "Installing Windows terminal UI dependency (windows-curses)..."
python -m pip install --user -r (Join-Path $Src "requirements.txt")

New-Item -ItemType Directory -Force -Path $Dest | Out-Null
Get-ChildItem -Path $Src -File | Where-Object {
    $_.Extension -in @(".py", ".bat", ".ps1") -or $_.Name -in @("qpick", "qcode", "qdeadline", "qdemo", "qexec", "qfan3060", "qkill", "qmerge", "qsend", "qstream", "qtick", "qtrace", "qtunnel", "qwork")
} | ForEach-Object {
    Copy-Item $_.FullName -Destination (Join-Path $Dest $_.Name) -Force
}

$UserPath = [Environment]::GetEnvironmentVariable("Path", "User")
if ($UserPath -notlike "*$Dest*") {
    [Environment]::SetEnvironmentVariable("Path", "$UserPath;$Dest", "User")
    Write-Host "Added $Dest to your user PATH. Restart your terminal to use 'qpick'."
}

Write-Host "Done. Run 'qpick' (or 'qpick --setup') in a new terminal."
Write-Host "You can set custom paths to agy, claude, codex, or copilot under Configuration (#) -> Agent CLI paths."

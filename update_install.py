"""Обновление после закрытия виджета. PowerShell работает с правами пользователя."""
import os
import stat
import subprocess
import time
from pathlib import Path

EXE = "DesktopWidget.exe"
FOLDER = ("_internal", "licenses", "LICENSE.txt")

# Имена пакета фиксированы. Пользовательские пути передаются только через окружение.
# Move без перезаписи: даже при неполном откате обе версии остаются на диске.
_INSTALL = r"""
$ErrorActionPreference = 'Stop'
$root = $env:DW_ROOT
$stage = $env:DW_STAGE
$new = [IO.Path]::Combine($stage, 'new')
$old = [IO.Path]::Combine($stage, 'old')
$exe = [IO.Path]::Combine($root, 'DesktopWidget.exe')
$parent = [Diagnostics.Process]::GetProcessById([int]$env:DW_PID)
$names = @('DesktopWidget.exe')
if ($env:DW_SINGLE -eq '0') { $names += '_internal', 'licenses', 'LICENSE.txt' }
$env:DW_ROOT = $env:DW_STAGE = $env:DW_PID = $env:DW_SINGLE = $null
$env:PYINSTALLER_RESET_ENVIRONMENT = '1'

function Mark-Update($name, $value) {
    [IO.File]::WriteAllText([IO.Path]::Combine($stage, $name), $value)
}

function Move-WidgetPart($from, $to, $name) {
    $src = [IO.Path]::Combine($from, $name)
    $dst = [IO.Path]::Combine($to, $name)
    $timer = [Diagnostics.Stopwatch]::StartNew()
    while ($true) {
        try {
            # A one-file bootloader can outlive the GUI process.
            if ($name -eq 'DesktopWidget.exe') {
                [IO.File]::Open($src, 'Open', 'Read', 'None').Dispose()
            }
            if ($name -in '_internal', 'licenses') { [IO.Directory]::Move($src, $dst) }
            else { [IO.File]::Move($src, $dst) }
            return
        } catch {
            if ($timer.Elapsed.TotalSeconds -ge 10 -or ($_.Exception.InnerException -is [IO.FileNotFoundException]) -or
                [IO.File]::Exists($dst) -or [IO.Directory]::Exists($dst)) { throw }
            Start-Sleep -Milliseconds 200
        }
    }
}

function Start-Widget {
    $info = [Diagnostics.ProcessStartInfo]::new($exe)
    $info.WorkingDirectory = $root
    $info.UseShellExecute = $false
    $info.CreateNoWindow = $true
    return [Diagnostics.Process]::Start($info)
}

Mark-Update 'waiting' ''
$timer = [Diagnostics.Stopwatch]::StartNew()
while (-not [IO.File]::Exists([IO.Path]::Combine($stage, 'proceed'))) {
    if ($timer.Elapsed.TotalSeconds -ge 30 -or -not [IO.Directory]::Exists($stage)) { exit }
    Start-Sleep -Milliseconds 100
}
if (-not $parent.WaitForExit(60000)) {
    Mark-Update 'failed' 'The original widget did not exit.'
    exit 1
}

$saved = @()
$placed = @()
$child = $null
try {
    [IO.Directory]::CreateDirectory($old) | Out-Null
    foreach ($name in $names) {
        $path = [IO.Path]::Combine($root, $name)
        if ([IO.File]::Exists($path) -or [IO.Directory]::Exists($path)) {
            Move-WidgetPart $root $old $name
            $saved = @($name) + $saved
        }
    }
    foreach ($name in $names) {
        Move-WidgetPart $new $root $name
        $placed = @($name) + $placed
    }
    $env:DESKTOPWIDGET_READY_DIR = $stage
    $child = Start-Widget
    $timer.Restart()
    while (-not [IO.File]::Exists([IO.Path]::Combine($stage, 'ready'))) {
        if ($child.HasExited) { throw 'New widget exited before startup completed.' }
        if ($timer.Elapsed.TotalSeconds -ge 60) { throw 'Startup timed out.' }
        Start-Sleep -Milliseconds 200
    }
} catch {
    $reason = $_.Exception.Message
    try {
        if ($child -and -not $child.HasExited) {
            # One-file PyInstaller runs a bootloader and its own child.
            & ([IO.Path]::Combine($env:SystemRoot, 'System32\taskkill.exe')) /PID $child.Id /T /F | Out-Null
            if (-not $child.WaitForExit(10000)) { throw 'New widget is still running.' }
        }
        foreach ($name in $placed) { Move-WidgetPart $root $new $name }
        foreach ($name in $saved) { Move-WidgetPart $old $root $name }
        $env:DESKTOPWIDGET_READY_DIR = $null
        Start-Widget | Out-Null
    } catch {
        $reason += ' Rollback incomplete: ' + $_.Exception.Message
    }
    Mark-Update 'failed' $reason
    exit 1
}
Mark-Update 'installed' ''
"""


def launch(exe: Path, stage: Path, single: bool) -> None:
    """Дождаться помощника. Для подтверждения GUI создаёт stage/proceed и выходит."""
    if (exe.name != EXE or not stage.name.startswith(".dw-update-")
            or exe.parent.resolve() != stage.parent.resolve()):
        raise ValueError("Invalid update location")
    root, stage = exe.parent.resolve(), stage.absolute()
    new = stage / "new"
    names = (EXE,) if single else (EXE, *FOLDER)
    for path in (exe, stage, new, *(new / name for name in names)):
        folder = path in (stage, new) or path.name in ("_internal", "licenses")
        if (path.lstat().st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT
                or not (path.is_dir() if folder else path.is_file())):
            raise ValueError(f"Invalid update entry: {path.name}")
    if {p.name for p in stage.iterdir()} != {"new"} or {p.name for p in new.iterdir()} != set(names):
        raise ValueError("Unexpected update contents")
    shell = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    env = dict(os.environ, DW_ROOT=str(root), DW_STAGE=str(stage),
               DW_SINGLE=str(int(single)), DW_PID=str(os.getpid()))
    process = subprocess.Popen(
        [str(shell), "-NoProfile", "-NonInteractive", "-Command", _INSTALL],
        env=env, cwd=shell.parent, creationflags=subprocess.CREATE_NO_WINDOW,
        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    deadline = time.monotonic() + 8
    while not (stage / "waiting").is_file():
        if process.poll() is not None or time.monotonic() >= deadline:
            raise OSError("PowerShell did not start the update helper")
        time.sleep(.05)

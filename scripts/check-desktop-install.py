"""Real per-user Setup, rollback and uninstall in an otherwise empty Windows Sandbox."""

import ctypes
import hashlib
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

if (
    sys.platform != "win32"
    or os.environ.get("USERNAME", "").lower() != "wdagutilityaccount"
    or sys.flags.optimize
):
    raise SystemExit("Disposable Windows Sandbox required.")
if not Path(r"C:\TrialIn\alpha.zip").is_file() or not Path(r"C:\TrialOut").is_dir():
    raise SystemExit("Missing trial mappings.")
import winreg  # noqa: E402
from ctypes import wintypes  # noqa: E402

base = Path(r"C:\Trial")
root = Path(os.environ["LOCALAPPDATA"]) / "Programs/TestOS"
user_data = Path(os.environ["LOCALAPPDATA"]) / "TestOS"
menu = Path(os.environ["APPDATA"]) / "Microsoft/Windows/Start Menu/Programs"
uninstall = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\TestOS"
info = subprocess.STARTUPINFO()
info.dwFlags |= subprocess.STARTF_USESHOWWINDOW
info.wShowWindow = 0
win = ctypes.WinDLL("user32")
win.FindWindowW.restype = wintypes.HWND
win.GetDlgItem.restype = wintypes.HWND


def digest(file: Path) -> str:
    with file.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def shell(script: str) -> str:
    return (
        subprocess.check_output(
            [
                "powershell.exe",
                "-NoProfile",
                "-NonInteractive",
                "-WindowStyle",
                "Hidden",
                "-Command",
                script,
            ],
            startupinfo=info,
            timeout=100,
        )
        .decode(errors="replace")
        .strip()
    )


def click(pid: int, expected: str, button: int = 1) -> None:
    last = ""
    deadline = time.monotonic() + 840
    while time.monotonic() < deadline:
        hwnd = win.FindWindowW("#32770", "TestOS")
        if hwnd:
            dlg = wintypes.HWND(hwnd)
            owner = wintypes.DWORD()
            win.GetWindowThreadProcessId(dlg, ctypes.byref(owner))
            if pid and owner.value != pid:
                raise RuntimeError("Unexpected dialog owner")
            # The installed manager relaunches a small disposable copy for removal.
            if not pid:
                exe = Path(shell(f"(Get-Process -Id {owner.value}).Path"))
                assert exe.parent == Path(os.environ["TEMP"]) and exe.name.startswith(
                    "TestOS-Remove-"
                )
                assert digest(exe) == manager_hash
            message = ctypes.create_unicode_buffer(2000)
            win.GetDlgItemTextW(dlg, 65535, message, len(message))
            if not message.value:
                win.GetDlgItemTextW(dlg, -1, message, len(message))
            if message.value and message.value != last:
                print("Dialog", message.value[:28])
                last = message.value
            if expected in message.value:
                control = win.GetDlgItem(dlg, button)
                if not control:
                    time.sleep(0.3)
                    if expected in {"安装完成", "已切换默认版本", "已卸载 TestOS"}:
                        control = win.GetDlgItem(dlg, 2)
                    if not control:
                        continue
                assert win.PostMessageW(wintypes.HWND(control), 0xF5, 0, 0)
                print("Confirmed" if button == 1 else "Cancelled", expected)
                for _ in range(100):
                    if not win.IsWindow(dlg):
                        break
                    time.sleep(0.04)
                return
        if win.FindWindowW("#32770", "TestOS · 操作未完成"):
            raise RuntimeError("Setup error during " + expected)
        time.sleep(0.25)
    raise TimeoutError(expected)


def wizard(exe: Path, action: str = "", cancel: bool = False) -> None:
    begin, end = {
        "": ("为当前用户安装", "安装完成"),
        "--rollback": ("将上一版本设为默认版本", "已切换默认版本"),
        "--uninstall": ("卸载 TestOS 的已管理版本", "已卸载 TestOS"),
    }[action]
    p = subprocess.Popen([exe] + ([action] if action else []), startupinfo=info)
    pid = p.pid if action != "--uninstall" else 0
    click(pid, begin, 2 if cancel else 1)
    if not cancel:
        click(pid, end)
    if p.wait(timeout=40) != 0:
        raise RuntimeError("Maintenance command failed")
    time.sleep(1)


def target(name: str = "TestOS") -> Path:
    link = menu / (name + ".lnk")
    assert link.is_file()
    return Path(shell(f"(New-Object -ComObject WScript.Shell).CreateShortcut('{link}').TargetPath"))


def boot(exe: Path, previous: bool = False) -> None:
    env = dict(os.environ)
    assert not env.get("WEBVIEW2_BROWSER_EXECUTABLE_FOLDER")
    if previous:
        # The control binary needs an explicit runtime in the mismatched guest.
        folders = Path(r"C:\Program Files (x86)\Microsoft\EdgeWebView\Application")
        [runtime] = list(folders.glob("*/msedgewebview2.exe"))
        env["WEBVIEW2_BROWSER_EXECUTABLE_FOLDER"] = str(runtime.parent)
    start = time.monotonic()
    p = subprocess.Popen([exe], env=env, startupinfo=info)
    try:
        output = shell(
            "Add-Type -AssemblyName UIAutomationClient;"
            "$u=[Windows.Automation.AutomationElement];"
            "for($i=0;$i -lt 120;$i++){"
            f"$h=(Get-Process -Id {p.pid}).MainWindowHandle;"
            "if($h -ne 0){ $w=$u::FromHandle($h);"
            "if($w.FindFirst([Windows.Automation.TreeScope]::Descendants,"
            "(New-Object Windows.Automation.PropertyCondition($u::NameProperty,'一键测试项目')))){"
            "'HOME';break}};Start-Sleep -Milliseconds 500}"
        )
        assert output == "HOME", output
        print(
            "Home",
            exe.parent.name,
            "old override" if previous else "default",
            round(time.monotonic() - start, 2),
        )
    finally:
        if p.poll() is None:
            p.terminate()
            p.wait(timeout=15)


def registration() -> str:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, uninstall) as key:
            return str(winreg.QueryValueEx(key, "UninstallString")[0])
    except FileNotFoundError:
        return ""


assert not root.exists() and not registration()
assert not any(
    (menu / (n + ".lnk")).exists() for n in ("TestOS", "TestOS Previous", "TestOS Rollback")
)
assert (base / "prior.exe").is_file() and (base / "TestOS/TestOS.exe").is_file()
prior, current = base / "Setup-A.exe", base / "Setup-B.exe"
for source, dest in [("prior", prior), ("next", current)]:
    origin = Path(r"C:\TrialIn") / (source + ".exe")
    if not dest.exists():
        shutil.copyfile(origin, dest)
    assert digest(dest) == digest(origin)
    print(source, digest(dest))
user_data.mkdir(exist_ok=True)
marker = user_data / f"trial-note-{time.time_ns()}.txt"
with marker.open("x") as stream:
    stream.write("keep my data")
wizard(prior, cancel=True)
assert not root.exists() and not registration()
wizard(prior)
a = target()
assert digest(a) == digest(base / "prior.exe")
print("Installed original", a.parent.name)
wizard(current)
b = target()
assert digest(b) == digest(base / "TestOS/TestOS.exe") and a != b and a == target("TestOS Previous")
print("Upgraded", b.parent.name)
manager = root / "TestOS-Manage.exe"
manager_hash = digest(manager)
assert registration() == f'"{manager}" --uninstall' and target("TestOS Rollback") == manager
boot(b)
wizard(manager, "--rollback")
assert target() == a and target("TestOS Previous") == b
boot(a, previous=True)
wizard(manager, "--rollback")
assert target() == b and target("TestOS Previous") == a
wizard(manager, "--uninstall", cancel=True)
assert target() == b and registration()
wizard(manager, "--uninstall")
assert not registration() and not a.exists() and not b.exists() and not manager.exists()
assert not any(
    (menu / (n + ".lnk")).exists() for n in ("TestOS", "TestOS Previous", "TestOS Rollback")
)
assert marker.read_text() == "keep my data"
print("OK: shortcuts and registration removed, user data preserved")

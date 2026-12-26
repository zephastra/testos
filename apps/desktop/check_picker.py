"""Offline Windows Sandbox check for the packaged app, including the real folder dialog."""

import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any
from zipfile import ZipFile

here = Path(r"C:\Trial\TestOS")
out = Path(sys.argv[1]).resolve()


def isolated_picker() -> None:
    # A host picker can remember an unrelated folder. Fail before starting the app.
    if (
        sys.platform != "win32"
        or os.environ.get("USERNAME", "").lower() != "wdagutilityaccount"
        or out.parent != here.parent
        or sys.flags.optimize
        or not Path(r"C:\TrialIn\alpha.zip").is_file()
        or here.resolve() != here
    ):
        raise SystemExit("Run picker only inside the dedicated offline Windows Sandbox.")


def dialog(pid: int, folder: Path | None) -> None:
    """Control only this TestOS process's Windows picker, with no global input."""
    isolated_picker()
    if sys.platform != "win32":
        raise RuntimeError("Windows required")
    import ctypes
    from ctypes import wintypes

    win = ctypes.WinDLL("user32", use_last_error=True)
    win.FindWindowW.restype = wintypes.HWND
    win.GetDlgItem.restype = wintypes.HWND
    win.SendMessageW.restype = ctypes.c_ssize_t
    for _ in range(150):
        hwnd = win.FindWindowW("#32770", "TestOS · 打开项目")
        if hwnd:
            break
        time.sleep(0.1)
    else:
        raise RuntimeError("Windows picker did not open")
    dlg = wintypes.HWND(hwnd)
    owner = wintypes.DWORD()
    win.GetWindowThreadProcessId(dlg, ctypes.byref(owner))
    if pid != owner.value:
        raise RuntimeError("Unexpected dialog owner")

    def control(control_id: int) -> wintypes.HWND:
        for _ in range(50):
            handle = win.GetDlgItem(dlg, control_id)
            if handle:
                return wintypes.HWND(handle)
            time.sleep(0.1)
        raise RuntimeError(f"Missing native control {control_id}")

    if folder is not None:
        field = control(1152)
        time.sleep(1.0)  # Let the shell initialize the last visited folder.
        win.SendMessageW(dlg, 0x28, field, 1)  # WM_NEXTDLGCTL, direct focus
        win.SendMessageW(field, 12, 0, "")
        for char in str(folder):
            win.SendMessageW(field, 0x102, ord(char), 1)  # WM_CHAR
        value = ctypes.create_unicode_buffer(1024)
        win.SendMessageW(field, 13, len(value), value)
        if value.value != str(folder):
            raise RuntimeError(f"Folder entry mismatch: {value.value!r}")
    if not win.PostMessageW(control(1 if folder else 2), 0xF5, 0, 0):  # BM_CLICK
        raise RuntimeError("Picker button unavailable")
    for _ in range(120):
        if not win.IsWindow(dlg):
            break
        time.sleep(0.1)
    else:
        raise RuntimeError("Picker stayed open")


# Ask Windows for the named controls of this process only. No DevTools or desktop input.
UI = r"""
$ErrorActionPreference='Stop'
[Console]::OutputEncoding = [Text.Encoding]::UTF8
Add-Type -AssemblyName UIAutomationClient
Add-Type -AssemblyName UIAutomationTypes
$proc = Get-Process -Id ([int]$env:TESTOS_PID)
$base = [Windows.Automation.AutomationElement]::FromHandle($proc.MainWindowHandle)
$controls = $base.FindAll([Windows.Automation.TreeScope]::Descendants,
    [Windows.Automation.Condition]::TrueCondition)
if ($env:TESTOS_BUTTON) {
    $buttons = @($controls | Where-Object {
        $_.Current.ControlType -eq [Windows.Automation.ControlType]::Button -and
        $_.Current.Name -eq $env:TESTOS_BUTTON -and $_.Current.IsEnabled
    })
    if ($buttons.Count -ne 1) { throw ('Expected one button, found ' + $buttons.Count) }
    $buttons[0].GetCurrentPattern([Windows.Automation.InvokePattern]::Pattern).Invoke()
} else {
    $controls | ForEach-Object { $_.Current.Name } | Where-Object { $_ }
}
"""


def controls(pid: int, action: str = "") -> list[str]:
    result = subprocess.run(
        [
            "powershell.exe",
            "-NoProfile",
            "-NonInteractive",
            "-WindowStyle",
            "Hidden",
            "-Command",
            UI,
        ],
        env=dict(os.environ, TESTOS_PID=str(pid), TESTOS_BUTTON=action),
        capture_output=True,
        encoding="utf8",
        errors="replace",
        timeout=30,
    )
    if result.returncode:
        raise RuntimeError(f"UI Automation {action}: {result.stderr[:500]}")
    return result.stdout.splitlines()


def wait(pid: int, name: str) -> list[str]:
    names: list[str] = []
    deadline = time.monotonic() + 65
    while time.monotonic() < deadline:
        names = controls(pid)
        if name in names:
            return names
        time.sleep(0.5)
    raise RuntimeError(f"Missing {name}: {names[-45:]}")


@contextmanager
def client(env: dict[str, str]) -> Iterator[int]:
    if sys.platform != "win32":
        raise SystemExit("Windows required")
    info = subprocess.STARTUPINFO()
    info.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    info.wShowWindow = 0
    proc = subprocess.Popen([here / "TestOS.exe"], env=env, startupinfo=info)
    try:
        deadline = time.monotonic() + 65
        while time.monotonic() < deadline:
            if proc.poll() is not None:
                raise RuntimeError(f"Premature exit {proc.returncode}")
            try:
                if "选择目录" in controls(proc.pid):
                    break
            except RuntimeError:
                pass
            time.sleep(0.5)
        else:
            raise RuntimeError("No usable TestOS home screen")
        yield proc.pid
    finally:
        if proc.poll() is None:
            proc.terminate()
            proc.wait(timeout=12)


def workflow(pid: int, source: Path, project: Path) -> None:
    controls(pid, "新建测试")
    choices = wait(pid, "手动选择步骤")
    [suite] = [v for v in choices if v.startswith("Project suite 代码测试")]
    controls(pid, suite)
    wait(pid, "选择项目并审查")
    for action, folder, expected in [
        ("选择项目并审查", None, None),
        ("选择项目并审查", source, source),
        ("更换项目", None, source),
        ("更换项目", project, project),
    ]:
        controls(pid, action)
        dialog(pid, folder)
        time.sleep(0.5)
        if expected is None:
            names = wait(pid, "选择项目并审查")
            assert "审查并运行固定测试" not in names
        else:
            wait(pid, str(expected))
            names = wait(pid, "审查并运行固定测试")
            assert str(expected) in names
            for test in ("test_normal.py", "test_retry.py"):
                assert any(v.startswith(test) for v in names)
        print("Workflow", action, folder, "->", expected)


def run() -> None:
    isolated_picker()
    if sys.platform != "win32":
        raise SystemExit("Only supported in Windows Sandbox")
    out.mkdir()
    import runpy
    runpy.run_path(str(Path(__file__).with_name("desk_samples.py")))["create"](out / "samples")
    source = out / "samples" / "project-example"
    project = shutil.copytree(source, out / "订单 回归")
    with ZipFile(r"C:\TrialIn\alpha.zip") as package:
        prefix = "TestOS/" if "TestOS/TestOS.exe" in package.namelist() else ""
        if package.read(prefix + "TestOS.exe") != (here / "TestOS.exe").read_bytes():
            raise RuntimeError("Extracted EXE does not match the supplied archive")
        if any(
            name.removeprefix(prefix).split("/")[0]
            in {"example", "mutation-example", "project-example"}
            for name in package.namelist()
        ):
            raise RuntimeError("Unexpected developer fixture")
    env = dict(
        os.environ,
        WEBVIEW2_USER_DATA_FOLDER=str(out / "profile"),
        TESTOS_PROJECT_HOME=str(out / "projects"),
        LOCALAPPDATA=str(out / "local"),
        APPDATA=str(out / "roaming"),
    )
    start = time.monotonic()
    with client(env) as pid:
        names = wait(pid, "选择目录")
        interactive = round(time.monotonic() - start, 2)
        print("Home", interactive)
        assert "附件仅供本机使用" not in names
        for folder, expected in [
            (None, None),
            (source, source),
            (None, source),
            (project, project),
            (source, source),  # The next dialog must override this remembered folder.
        ]:
            controls(pid, "选择目录")
            dialog(pid, folder)
            time.sleep(0.5)
            names = wait(pid, f"{expected} ×" if expected else "选择目录")
            actual = [v for v in names if v.endswith(" ×")]
            assert actual == ([f"{expected} ×"] if expected else []), actual
            print("Selection", folder, "->", actual)
        controls(pid, "一键测试项目")
        dialog(pid, project)
        review = wait(pid, "确认执行")
        print("Preview", review[-28:])
        assert str(project) in review
        assert all(any(t in name for name in review) for t in ("test_normal.py", "test_retry.py"))
        assert not list((out / "projects").rglob("run-*.json"))
        controls(pid, "确认执行")
        result = wait(pid, "BLOCK")
        elapsed = round(time.monotonic() - start, 2)
        assert "完整报告" in result
        print("Result", elapsed, "BLOCK")

    # A new process must be able to open the exact, originally approved plan again.
    def read(op: str, **kw: str) -> dict[str, Any]:
        response = subprocess.run(
            [here / "runtime/python.exe", "-I", "-B", "-X", "utf8", "-S", "resources/bridge.py"],
            env=env,
            cwd=here,
            input=json.dumps(dict(op=op, **kw)).encode(),
            capture_output=True,
            check=True,
            timeout=45,
        )
        obj = json.loads(response.stdout)
        if op == "history":
            [entry] = obj["data"]
            return dict(entry["result"])
        return dict(obj["data"])

    row = read("history")
    assert row["root"] == str(project) and row["gate"] == "BLOCK"
    path = Path(str(row["path"])).resolve(strict=True)
    assert path.is_relative_to(out) and path.name.startswith("run-")
    data = read("report", root=str(project), path=str(path))
    assert data["gate"] == "BLOCK" and data["projectName"] == project.name
    assert data["counts"] == {"PASS": 1, "BLOCK": 1, "INCONCLUSIVE": 0}
    assert data.get("pinned") and data["changed"] is False
    assert {c["test"]: (c["status"], len(c["runs"])) for c in data["cases"]} == {
        "test_normal.py": ("PASS", 2),
        "test_retry.py": ("BLOCK", 2),
    }
    print("Reopened", path.name, data["counts"], "plan", data["plan"])
    editor = out / "editor"
    with client(
        dict(
            env,
            WEBVIEW2_USER_DATA_FOLDER=str(editor / "profile"),
            TESTOS_PROJECT_HOME=str(editor / "projects"),
            LOCALAPPDATA=str(editor / "local"),
            APPDATA=str(editor / "roaming"),
        ),
    ) as pid:
        workflow(pid, source, project)
    assert not list(editor.rglob("run-*.json"))
    evidence = dict(
        editor_selection="verified_without_execution",
        scope="sandbox_ui_automation",
        interactive_seconds=interactive,
        result_seconds=elapsed,
        selected=str(project),
        exe=hashlib.sha256((here / "TestOS.exe").read_bytes()).hexdigest(),
        explicit_webview=env.get("WEBVIEW2_BROWSER_EXECUTABLE_FOLDER"),
        report_sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
        plan=data["plan"],
        report=path.name,
        counts=data["counts"],
        gate=data["gate"],
    )
    (out / "summary.json").write_text(json.dumps(evidence, indent=2), encoding="utf8")
    shutil.copyfile(path, out / "report.json")
    shutil.copyfile(path.with_name("plan.json"), out / "plan.json")


if __name__ == "__main__":
    run()

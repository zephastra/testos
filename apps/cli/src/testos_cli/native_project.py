"""Reviewed interpreter and isolated Django test adapter."""

import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

from .project_scan import fingerprint

Row = dict[str, Any]


def environment(root: Path, override: str | None = None) -> Row:
    if override:
        path = Path(override)
        if not path.is_absolute():
            raise ValueError("请填写 Python 解释器绝对路径")
    else:
        path = Path(sys.executable)
        for name in (".venv", "venv"):
            folder = root / name
            candidate = folder / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
            if (folder / "pyvenv.cfg").is_file() and candidate.is_file():
                path = candidate
                break
    if not path.is_file() or not re.fullmatch(
        r"python(?:\d+(?:\.\d+)?)?(?:\.exe)?", path.name, re.I
    ):
        raise ValueError("请选择项目环境的 Python 解释器")
    prefix = path.parent.parent
    libs = (
        [prefix / "Lib/site-packages"]
        if os.name == "nt"
        else list(prefix.glob("lib/python*/site-packages"))
    )
    versions = sorted(p.name for lib in libs for p in lib.glob("*.dist-info"))
    cfg = prefix / "pyvenv.cfg"
    return dict(
        config=hashlib.sha256(cfg.read_bytes()).hexdigest() if cfg.is_file() else None,
        python=str(path),
        override=override,
        binary=hashlib.sha256(path.read_bytes()).hexdigest(),
        packages=fingerprint(versions),
    )


def diagnostic(log: bytes) -> str:
    text = log.decode("utf8", errors="replace")
    missing = re.search(r"No module named ['\"]([a-zA-Z_][\w.]{0,70})['\"]", text)
    if missing:
        return f"ModuleNotFoundError · {missing[1]} · 请核对项目解释器及依赖"
    if "unsupported operand type" in text and "NoneType" in text:
        return "TypeError · 运算遇到 None，请核对输入及空值处理"
    if "No module named pytest" in text:
        return "缺少 pytest，请检查项目环境的测试依赖"
    if re.search(r"\bPackageNotFoundError:\s*No package metadata was found for ", text):
        return "PackageNotFoundError · 缺少包的安装信息，请核对项目解释器和安装方式"
    if re.search(r"can't open file [^\r\n]+\[Errno 2\]", text):
        return "缺少辅助脚本，请核对测试计划中的脚本路径和资源清单"
    if "FileNotFoundError" in text:
        return "FileNotFoundError · 缺少文件，请检查测试数据及隔离目录中的项目资源"
    if re.search(r"\bCalledProcessError:", text):
        return "CalledProcessError · 子进程运行失败，请核对命令依赖和执行环境"
    if " skipped" in text:
        return "有测试被跳过，请核对运行条件"
    if "settings are not configured" in text:
        return "Django 配置缺失，请检查测试设置模块"
    match = re.search(
        r"\b(TypeError|ValueError|ImportError|SyntaxError|RuntimeError|AttributeError|KeyError|OperationalError|ImproperlyConfigured|AssertionError|ZeroDivisionError)\b",
        text,
    )
    if match:
        return f"{match[1]} · 请在项目环境复核该测试"
    if "no tests ran" in text:
        return "未收集到测试，请检查文件与框架"
    return "未取得完整执行证据，请核对环境、测试配置及依赖"


def django_plan(files: dict[str, bytes], selected: set[str]) -> Row | None:
    tests = sorted(t for t in selected if t.endswith(".py"))
    if not tests or len(tests) != len(selected):
        return None
    settings = next((n for n in ("tests/settings.py", "test_settings.py") if n in files), None)
    if not any(b"from django.test" in files[t] or b"import django" in files[t] for t in tests):
        return None
    if not settings and not all(b"from django.test import TestCase" in files[t] for t in tests):
        return None
    if any(not all(part.isidentifier() for part in t[:-3].split("/")) for t in tests):
        return None
    scope = sorted(
        p
        for p in files
        if p.endswith((".py", ".html")) or ("/fixtures/" in p and p.endswith((".json", ".txt")))
    )
    return dict(
        test=tests[0],
        driver="django",
        files=scope,
        tests=tests,
        settings=settings[:-3].replace("/", ".") if settings else "",
        database="SQLite :memory:",
    )


DJANGO = r"""
import os,sys,json,unittest,hashlib
from pathlib import Path
sys.path.insert(0,str(Path.cwd()))
from django.conf import settings
import django
if sys.argv[1]:
    os.environ['DJANGO_SETTINGS_MODULE']=sys.argv[1]
else:
    settings.configure(SECRET_KEY=os.urandom(32))
settings.DATABASES={'default':{'ENGINE':'django.db.backends.sqlite3','NAME':':memory:'}}
settings.CACHES={'default':{'BACKEND':'django.core.cache.backends.locmem.LocMemCache'}}
django.setup()
from django.test.runner import DiscoverRunner
ids=[]
class Result(unittest.TextTestResult):
    def startTest(self,test):
        ids.append(test.id())
        super().startTest(test)
class Runner(DiscoverRunner):
    def get_resultclass(self):
        return Result
    def run_suite(self,*args,**kwargs):
        self.result=super().run_suite(*args,**kwargs)
        return self.result
runner=Runner(interactive=False,verbosity=1,parallel=1)
rc=runner.run_tests(sys.argv[2:])
r=runner.result
failed=[hashlib.sha256(t.id().encode()).hexdigest()[:12] for t,_ in r.failures]
Path('.proof').write_text(json.dumps([ids,failed,len(r.errors),len(r.skipped)+len(r.expectedFailures)+len(r.unexpectedSuccesses)]))
sys.exit(int(bool(rc)))
"""


def django_trial(case: Row, files: dict[str, bytes], python: str) -> Row:
    with tempfile.TemporaryDirectory() as folder:
        work = Path(folder)
        for name, raw in files.items():
            path = work / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(raw)
        env = {
            k: v
            for k, v in os.environ.items()
            if k.upper() in {"SYSTEMROOT", "WINDIR", "TMP", "TEMP", "LANG", "PATH"}
        }
        labels = [p[:-3].replace("/", ".") for p in case["tests"]]
        with (work / ".log").open("w+b") as log:
            try:
                proc = subprocess.run(
                    [python, "-I", "-B", "-c", DJANGO, case["settings"], *labels],
                    cwd=work,
                    env=env,
                    stdin=subprocess.DEVNULL,
                    stdout=log,
                    stderr=subprocess.STDOUT,
                    timeout=90,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
            except subprocess.TimeoutExpired:
                return dict(status="TIMEOUT", reason="Django 超过 90 秒")
            log.seek(0)
            reason = diagnostic(log.read(500000))
        if not (work / ".proof").exists():
            return dict(status="UNVERIFIED", reason=reason)
        ids, failed, errors, skipped = json.loads((work / ".proof").read_text())
        missing = [n for n in labels if not any(i.startswith(n + ".") for i in ids)]
        result = dict(
            tests=len(ids),
            suite=fingerprint(sorted(ids)),
            failed=failed,
            skipped=skipped,
            missing=missing,
        )
        if errors or missing or skipped or not ids or proc.returncode != int(bool(failed)):
            return dict(
                result, status="UNVERIFIED", reason=reason if errors else "缺少测试结果或存在跳过项"
            )
        return dict(result, status="ASSERTION" if failed else "PASS")

"""Observations for trusted disposable tests. No request bodies, SQL or user data."""

from typing import Any

# Loaded before the temporary project is added to sys.path.
BOOTSTRAP = r"""
import json,sys,sqlite3,os,hashlib,_thread
from pathlib import Path
from functools import lru_cache
_root=Path.cwd()
_files={os.path.normcase(str(p)):p.relative_to(_root).as_posix() for p in _root.rglob("*.py")}
_nodes={}
_truncated=False
def _add(source,target):
    global _truncated
    if not source or not target or source==target:
        return
    pair=(source,target)
    if len(_nodes)>=200 and pair not in _nodes:
        _truncated=True
        return
    _nodes[pair]=_nodes.get(pair,0)+1
@lru_cache(maxsize=4096)
def _local(filename):
    return _files.get(os.path.normcase(filename))
def _caller(frame):
    for _ in range(24):
        if frame is None:
            break
        name=_local(frame.f_code.co_filename)
        if name:
            return name
        frame=frame.f_back
def _profile(frame,event,arg):
    if event=="call":
        target=_local(frame.f_code.co_filename)
        if target and frame.f_back:
            _add(_local(frame.f_back.f_code.co_filename),target)
# Match setprofile's thread scope. Avoid repeat callbacks for library code
# on Python 3.12+. PY_THROW is global and cannot return DISABLE.
_mon=getattr(sys,"monitoring",None)
_owner=_thread.get_ident()
_tool=None
def _monitor(code,offset,*exception):
    target=_local(code.co_filename)
    if not target:
        return None if exception else _mon.DISABLE
    if _thread.get_ident()==_owner:
        parent=sys._getframe(1).f_back
        if parent:
            _add(_local(parent.f_code.co_filename),target)
def _alias(value):
    return hashlib.sha256(str(value).encode()).hexdigest()[:10]
def _audit(event,args):
    if event=="http.client.connect":
        _add(_caller(sys._getframe(1)),"HTTP?/"+_alias((args[1],args[2])))
    elif event=="sqlite3.connect":
        _add(_caller(sys._getframe(1)),"SQLite/open")
_connect=sqlite3.connect
_actions={sqlite3.SQLITE_READ:"read",sqlite3.SQLITE_INSERT:"insert",sqlite3.SQLITE_DELETE:"delete",sqlite3.SQLITE_UPDATE:"update"}
def _authorize(action,table,*_):
    if action in _actions and table and not table.startswith("sqlite_"):
        _add(_caller(sys._getframe(1)),"SQLite/"+_actions[action]+"/"+_alias(table))
    return sqlite3.SQLITE_OK
def _traced_connect(*args,**kw):
    connection=_connect(*args,**kw)
    if type(connection) is sqlite3.Connection:
        connection.set_authorizer(_authorize)
    return connection
def _begin():
    global _tool
    sqlite3.connect=_traced_connect
    sys.addaudithook(_audit)
    if _mon is None or _mon.get_tool(_mon.PROFILER_ID) is not None:
        sys.setprofile(_profile)
        return
    _tool=_mon.PROFILER_ID
    _mon.use_tool_id(_tool,"TestOS")
    events=_mon.events
    for event in (events.PY_START,events.PY_RESUME,events.PY_THROW):
        _mon.register_callback(_tool,event,_monitor)
    _mon.set_events(_tool,events.PY_START | events.PY_RESUME | events.PY_THROW)
def _finish():
    if _tool is None:
        sys.setprofile(None)
    else:
        _mon.set_events(_tool,0)
        for event in (_mon.events.PY_START,_mon.events.PY_RESUME,_mon.events.PY_THROW):
            _mon.register_callback(_tool,event,None)
        _mon.free_tool_id(_tool)
    sqlite3.connect=_connect
    trace={"edges":[[a,b,n] for (a,b),n in _nodes.items()],"limited":_truncated}
    (_root/".observed").write_text(json.dumps(trace))
"""


def describe(report: dict[str, Any]) -> str:
    lines = []
    for case in report["cases"]:
        lines.append(f"\n{case['test']}  ·  {case['status']}")
        for index, run in enumerate(case["runs"], 1):
            trace = run.get("observed", {})
            lines.append(f"第 {index} 次  ·  {run['status']}")
            for source, target, count in trace.get("edges", []):
                lines.append(f"  {source}  →  {target}   × {count}")
            if trace.get("loaded"):
                lines.append("  已加载    " + " · ".join(trace["loaded"]))
            if not trace.get("edges") and not trace.get("loaded"):
                lines.append("  未采集到跨模块证据")
            if trace.get("limited"):
                lines.append("  已达到记录上限")
    return "\n".join(lines)

"""Reject silent overwrites and never send blank markers or the simulated edit."""

import hashlib
import json
import os
from http.server import BaseHTTPRequestHandler
from urllib.parse import parse_qs, urlsplit

import pytest
import typer
from testos_cli import web_boundaries as cli
from testos_contracts.web_boundaries import Boundaries
from testos_kernel.web_boundaries import result, verdict

HTML = """<!DOCTYPE html><meta charset=utf-8><link rel=icon href=data:,>
<button onclick="edit('','')">Add</button>
<input id=q><button id=find onclick="list('?q='+q.value)">Find</button>
<div id=grid>Catalog</div>
<section hidden id=editor><input id=code><input id=memo>
<button onclick="save()">Save</button></section>
<section hidden id=confirmBox><span id=target></span>
<button id=yes onclick="removeOne()">Yes</button></section>
<div id=msg></div>
<script>
async function list(s=''){
 const {items}=await (await fetch('/data'+s)).json()
 grid.innerHTML='Catalog'
 for (const {code,memo} of items){
  const r=document.createElement('article')
  r.innerHTML='<span></span> <b></b> <button class=edit>Edit</button>'+
   '<button class=del>Delete</button>'
  r.querySelector('span').textContent=code
  r.querySelector('b').textContent=memo
  r.querySelector('.edit').onclick=()=>edit(code,memo)
  r.querySelector('.del').onclick=()=>{target.textContent=code;confirmBox.hidden=false}
  grid.append(r)
 }
}
function edit(c,m){editor.hidden=false;code.value=c;code.disabled=!!c;memo.value=m}
async function save(){
 if(!code.value.trim()){msg.textContent='Missing code';return}
 const resp=await fetch('/data'+(code.disabled?'/'+code.value:''),{
 method:code.disabled?'PUT':'POST',headers:{'Content-Type':'application/json'},
 body:JSON.stringify({code:code.value,memo:memo.value})})
 msg.textContent=resp.ok?'Stored':'Unable to store'
}
function removeOne(){fetch('/data/'+target.textContent,{method:'DELETE'})}
list()
</script>"""


def spec():
    return dict(
        format="web-boundaries/1",
        new_button="Add",
        save_button="Save",
        defaults=dict(memo="Initial"),
        change="memo",
        alternate="Alternate",
        roundtrip="Sample + & 中文 " * 16 + "done",
        required_messages=["Missing code"],
        duplicate_messages=["Already used"],
        duplicate_policy="reject",
        failed_update="simulate_503",
        flow=dict(
            format="web-flow/2",
            origin="https://fixture.example",
            isolated_recoverable=True,
            listing="/view",
            create="/view",
            update="/view",
            delete="/view",
            ready="#grid",
            rows="article",
            settle_ms=120,
            fields=["code", "memo"],
            reads=["/data"],
            cleanup_if_interrupted=True,
            captions=["Add", "Save"],
            samples=["Initial", "Alternate"],
            api=dict(
                collection="/data",
                item="/data/{id}",
                marker="code",
                method="PUT",
                editor="#editor",
                search_read="/data?q={sample}",
                query_form=dict(field="#q", submit="#find"),
                controls=dict(code="#code", memo="#memo"),
                response_key="code",
                dialog=dict(edit=".edit", remove=".del", confirm="#confirmBox", commit="#yes"),
                client_key=dict(
                    cell="span",
                    acknowledgement="ok",
                    collection_check=dict(
                        rows="items", count="total", columns=dict(code="span", memo="b")
                    ),
                ),
            ),
        ),
    )


def test_separate_authority():
    for change in (dict(change="code"), dict(new_button="Unknown"), dict(alternate="Initial")):
        with pytest.raises(ValueError):
            Boundaries.model_validate({**spec(), **change})
    for item in (
        dict(
            kind="duplicate", status=500, forwarded=1, attempts=1, ack=False, reason_confirmed=True
        ),
        dict(kind="empty", attempts=0, forwarded=0, feedback=False),
        dict(kind="failed_update", attempts=1, forwarded=1, simulated=True, status=503),
    ):
        assert result(dict(**item, complete=True, unchanged=True)) == "INCONCLUSIVE"


@pytest.mark.skipif(os.getenv("TESTOS_RUN_GUI_INTEGRATION") != "1", reason="Opt-in Chromium")
@pytest.mark.parametrize(
    "mode", ["refresh", "truncated", "reject", "overwrite", "silent", "wrong-prefix"]
)
def test_boundary_browser(local_tls, tmp_path, monkeypatch, mode):
    prior = dict(code="Existing", memo="Private")
    rows = [prior.copy()]
    writes = []

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def send(self, obj, status=200):
            html = isinstance(obj, str)
            body = (obj if html else json.dumps(obj)).encode()
            self.send_response(status)
            self.send_header("Content-Type", "text/html" if html else "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            path = urlsplit(self.path)
            if path.path == "/view":
                if mode == "refresh":
                    return self.send(
                        HTML.replace(
                            "{method:'DELETE'})}",
                            "{method:'DELETE'}).then(()=>{throw Error('refresh')})}",
                        )
                    )
                return self.send(
                    HTML.replace("msg.textContent='Missing code';", "")
                    if mode == "silent"
                    else HTML
                )
            items = [r for r in rows if parse_qs(path.query).get("q", [""])[0] in r["code"]]
            self.send(dict(items=items, total=len(items), ok=True))

        def mutate(self):
            writes.append(self.command)
            if self.command == "DELETE":
                rows[:] = [r for r in rows if r["code"] != self.path.split("/")[-1]]
            else:
                obj = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                if self.command == "POST" and len(rows) > 1 and mode != "overwrite":
                    return self.send(dict(ok=False, reason="Already used"), 409)
                if self.command == "PUT" and mode in ("truncated", "wrong-prefix", "refresh"):
                    obj["memo"] = obj["memo"][:17]
                rows[1:] = [obj]
            self.send(dict(ok=True))

        do_POST = do_PUT = do_DELETE = mutate

    output = []
    monkeypatch.setattr(cli, "echo", output.append)
    path = tmp_path / "plan.json"
    path.write_text(
        json.dumps(
            dict(
                **spec(),
                cleanup_prefix=16 if mode == "wrong-prefix" else 17,
                success_messages=["Stored"],
                failure_messages=["Unable to store"],
            )
        )
    )
    folder = tmp_path / "out"
    with local_tls(Handler):
        cli.boundaries(path, folder)
        try:
            cli.boundaries(path, folder, output[-1]["approval"])
        except typer.Exit:
            pass
    raw = (folder / "receipt.json").read_bytes()
    row = json.loads(raw)
    assert b"Private" not in raw and b"TestOS" not in raw
    assert hashlib.sha256(raw).hexdigest() == output[-1]["receipt"]
    expected = {
        "refresh": "BLOCK",
        "reject": "PASS",
        "overwrite": "BLOCK",
        "silent": "INCONCLUSIVE",
        "truncated": "BLOCK",
        "wrong-prefix": "BLOCK",
    }[mode]
    assert row["gate"] == verdict(row) == expected, output[-1]
    if mode == "wrong-prefix":
        assert row["cleanup"] == "REQUIRED" and "confirmed_prefix" not in row
        assert writes == ["POST", "POST", "PUT"] and rows[0] == prior
        with pytest.raises(typer.BadParameter):
            cli.boundary_asset(
                path, folder / "receipt.json", output[-1]["receipt"], tmp_path / "asset"
            )
        return
    if mode == "truncated":
        dest = tmp_path / "asset"
        sha = output[-1]["receipt"]
        cli.boundary_asset(path, folder / "receipt.json", sha, dest)
        pin = output[-1]["asset_sha"]
        cli.boundaries(dest, tmp_path / "new", asset_sha=pin)
        assert output[-1]["history"]["parent"] == sha
        assert output[-1]["history"]["same_engine"]
        dest.write_bytes(dest.read_bytes() + b" ")
        with pytest.raises(typer.BadParameter):
            cli.boundaries(dest, tmp_path / "new", asset_sha=pin)
        with pytest.raises(typer.BadParameter):
            cli.boundary_asset(path, folder / "receipt.json", "0" * 64, tmp_path / "forged")
    if mode == "refresh":
        assert row["errors"]["page_error"] == 1 and row["cleanup_readback"]["query_verified"]
    if mode in ("truncated", "refresh"):
        assert row["confirmed_prefix"]["length"] == 17
        assert row["checks"][1]["matched"] is False and row["cleanup_attempted"]
        assert row["update_notices"]["success"] and row["cases"][-1]["feedback"]
    assert row["cleanup"] == "ABSENCE_VERIFIED" and rows == [prior], output[-1]
    assert writes == ["POST", "POST"] + ([] if mode == "overwrite" else ["PUT"]) + ["DELETE"]
    if mode == "reject":
        row["cases"][2]["reason_confirmed"] = False
        assert verdict(row) == "INCONCLUSIVE"

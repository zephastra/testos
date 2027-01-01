"""Run the two approvals with a real browser and a disposable authenticated service."""

import json
import os
from http.server import BaseHTTPRequestHandler
from urllib.parse import parse_qs, urlsplit

import pytest
import typer
from testos_cli import web_draft as cli
from testos_kernel.web_draft import bind, differences, verdict
from testos_kernel.web_exercise import Stop


def test_binding():
    assert bind(b'{"b":"2","a":"1"}', [("text", "1"), ("text", "2")]) == ["a", "b"]
    for data in (b'{"a":"1","b":"1"}', b'{"a":"1","b":"2","extra":"3"}'):
        with pytest.raises(Stop):
            bind(data, [("text", "1"), ("text", "2")])
    assert differences([("text", "3.0")], [("number", "3")], [1]) == []
    assert differences([("text", "3.0")], [("number", "3")], []) == [1]


HTML = """<!DOCTYPE html><link rel=icon href=data:,>
<input id=q><button onclick="search()">Search</button><button onclick="openForm()">New</button>
<main></main><section hidden><input id=tag><input id=ref>
<select id=opt><option>A</option><option>B</option></select>
<input type=date id=due><input type=number id=num><textarea id=note></textarea>
<button onclick="commit()">Save</button></section>
<aside hidden><b></b><button onclick="removeOne()">Confirm</button></aside>
<script>
let id
function openForm(r){
 document.querySelector('section').hidden=false
 if(r){id=r.id;tag.value=r.code;ref.value=r.ref;due.value=r.day
 opt.value=r.level;note.value=r.note;num.value=r.size}
}
async function search(){
 const {items}=await (await fetch('/rows?key='+q.value)).json()
 if(items.length){
 const r=items[0]
 const root=document.querySelector('main')
 root.innerHTML='<article><i></i><button>Edit</button><button>Remove</button></article>'
 root.querySelector('i').textContent=r.code
 root.querySelector('button').onclick=()=>openForm(r)
 root.querySelector('button:last-child').onclick=()=>{
 document.querySelector('aside').hidden=false
 document.querySelector('b').textContent=r.code;id=r.id}
 }
}
function commit(){
 fetch(id?'/rows/'+id:'/rows',{method:id?'PUT':'POST',headers:{'Content-Type':'application/json'},
 body:JSON.stringify({size:+num.value,level:opt.value,code:tag.value,
 note:note.value,day:due.value,ref:ref.value})})
}
function removeOne(){fetch('/rows/'+id,{method:'DELETE'})}
</script>"""


@pytest.mark.skipif(os.getenv("TESTOS_RUN_GUI_INTEGRATION") != "1", reason="Requires Chromium")
@pytest.mark.parametrize("fault", ["none", "truncate", "unowned"])
def test_mixed(local_tls, tmp_path, monkeypatch, fault):
    log = []
    data = []

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def send(self, obj):
            html = isinstance(obj, str)
            body = (obj if html else json.dumps(obj)).encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/html" if html else "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            if self.path == "/login":
                return self.send(
                    '<form method=post action="/auth"><input name=u>'
                    "<input name=p type=password><button>Go</button></form>"
                )
            if self.headers.get("Cookie") != "v=t":
                return self.send_error(403)
            if self.path == "/home":
                return self.send("<nav>Ready</nav>")
            if self.path == "/list":
                return self.send(HTML)
            key = parse_qs(urlsplit(self.path).query)["key"][0]
            rows = [r for r in data if r["code"] == key]
            self.send(dict(ok=True, total=len(rows), items=rows))

        def mutate(self):
            if self.path == "/auth":
                self.send_response(303)
                self.send_header("Location", "/home")
                self.send_header("Set-Cookie", "v=t; Secure; Path=/")
                self.end_headers()
                return
            log.append(self.command)
            if self.command == "DELETE":
                assert self.path == "/rows/7"
                data.clear()
            else:
                obj = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                if self.command == "PUT" and fault == "truncate":
                    obj["note"] = obj["note"][:-1]
                if fault == "unowned":
                    obj["ref"] = "foreign"
                data[:] = [dict(id=7, **obj)]
            self.send(dict(ok=True))

        do_POST = do_PUT = do_DELETE = mutate

    intent = tmp_path / "intent.json"
    login = tmp_path / "login.json"
    origin = "https://fixture.example"
    intent.write_text(
        json.dumps(
            dict(
                format="form-intent/1",
                origin=origin,
                isolated_recoverable=True,
                listing="/list",
                reads=[],
                query="#q",
                find="Search",
                results="/rows?key={marker}",
                rows="items",
                total="total",
                acknowledgement="ok",
                identity="id",
                row="article",
                editor="section",
                add="New",
                edit="Edit",
                save="Save",
                remove="Remove",
                confirm="aside",
                commit="Confirm",
                collection="/rows",
                item="/rows/{id}",
                settle_ms=150,
                samples=["@marker", "@reference", 2, "2027-01-01", "6", "start"],
                change=6,
                replacement="finish",
            )
        )
    )
    login.write_text(
        json.dumps(
            dict(
                site=dict(
                    origin=origin,
                    views=[dict(path="/home")],
                    login=dict(mode="form", page="/login", post="/auth", ready="nav"),
                ),
                compare=dict(
                    page=1,
                    table="table",
                    key="Ref",
                    field="Stage",
                    opener="button",
                    detail="aside",
                    detail_key="b",
                    detail_field="span",
                ),
            )
        )
    )
    monkeypatch.setattr(cli, "secrets_for", lambda *_: ("tester", "sample-pass"))
    output = []
    monkeypatch.setattr(cli, "echo", output.append)

    def run(folder, **options):
        cli.form_draft(intent, login, folder, **options)
        try:
            cli.form_draft(intent, login, folder, approve=output[-1]["approval"], **options)
        except typer.Exit:
            pass
        receipt = (folder / "receipt.json").read_bytes()
        assert b"TestOS" not in receipt and b"sample-pass" not in receipt
        return json.loads(receipt)

    with local_tls(Handler):
        draft = run(tmp_path / "draft")
        assert not log and draft["gate"] == "NOT_RUN" and draft.get("draft_sha"), output[-1]
        path = tmp_path / "draft" / "draft.json"
        with pytest.raises(typer.BadParameter):
            cli.form_draft(intent, login, tmp_path / "test", draft=path, sha="0" * 64)
        row = run(tmp_path / "test", draft=path, sha=draft["draft_sha"])
        assert (
            row["gate"]
            == verdict(row)
            == {"none": "PASS", "truncate": "BLOCK", "unowned": "INCONCLUSIVE"}[fault]
        ), output[-1]
        if fault == "unowned":
            assert log == ["POST"] and row["cleanup"] == "REQUIRED"
        else:
            assert log == ["POST", "PUT", "DELETE"] and not data
            assert row["cleanup"] == "ABSENCE_VERIFIED"
            if fault == "truncate":
                assert row["checks"][-2]["api_differences"] == [6]
            if fault == "none":
                row["checks"][0].pop("query")
                assert verdict(row) == "INCONCLUSIVE"

"""Isolated transport and reviewed scope for the public django-crud-sqlite example."""

import hashlib
import secrets
import sqlite3
import sys
import tarfile
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from uuid import uuid4

from playwright.sync_api import sync_playwright
from testos_cli.browser_binding import bind_controls
from testos_cli.browser_case import Visit, baseline, projection
from testos_cli.form_check import digest, image
from testos_cli.local_fixture import Fixture, create
from testos_cli.local_verification import browser_pin
from testos_cli.project_scan import fingerprint as sha
from testos_contracts.browser_case import TextForm
from testos_gui.browser_case import OfflinePage
from testos_gui.tour import AXE_SHA, DEFAULT_AXE
from testos_kernel.browser_case import evaluate

COMMIT = "f610a77511b98965cbf483aad8697917703fad5a"
ARCHIVE = "d896b065a236e6920e365aa27e06abcf788f2ca7f513f332b0138fec43d8b67b"
DJANGO = "5.2.20"
SCOPE = dict(
    source="reviewed",
    role="editor",
    entry="/student/",
    create="/student/new",
    edit="/student/edit/{id}",
    sample=1,
    table="app_student",
    key="id",
)
DETAIL = "/student/view/{id}"
PUBLIC_LABELS = {"Name", "Identity Number", "Department", "Address"}
CSRF = "csrfmiddlewaretoken"
OPS = ["create", "update"]


def dispatch(handler, *args, **kwargs):
    # Playwright owns an event loop on this thread. Keep Django's synchronous ORM separate.
    with ThreadPoolExecutor(max_workers=1) as worker:
        return worker.submit(handler, *args, **kwargs).result()


def repository(root):
    """Only the public module and HTML. Never extract settings, .env, data or images."""
    archive = root.parent / "upstream.tar.gz"
    prefix = f"django-crud-sqlite-{COMMIT}/"
    assert digest(archive) == ARCHIVE
    with tarfile.open(archive) as tar:
        return {
            p.name[len(prefix) :]: tar.extractfile(p).read().decode()
            for p in tar
            if p.isfile()
            and p.name.startswith(prefix + "app/")
            and p.name.endswith((".py", ".html"))
        }


def revision(files):
    return {k: hashlib.sha256(v.encode()).hexdigest() for k, v in files.items()}


def tree(root):
    return {
        p.relative_to(root).as_posix(): digest(p) for p in (root / "app").rglob("*") if p.is_file()
    }


def prepare(root):
    root.mkdir()
    files = repository(root)
    for path, text in files.items():
        dest = root / path
        assert dest.resolve().is_relative_to(root / "app")
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(text.encode())
    assert tree(root) == revision(files)
    seed = root / "seed.sqlite"
    with closing(sqlite3.connect(seed)) as db:
        db.execute(
            "CREATE TABLE app_student (id INTEGER PRIMARY KEY AUTOINCREMENT, "
            "name varchar(200) NOT NULL, identityNumber varchar(200) NOT NULL, "
            "address varchar(200), department varchar(200))"
        )
        db.executemany(
            "INSERT INTO app_student VALUES(?,?,?,?,?)",
            [
                (1, "Example", "Ref101", "North", "Physics"),
                (7, "Control", "Ref207", "West", "Arts"),
            ],
        )
        db.commit()
    return create(root, seed, create(root, seed, "")["digest"])["fixture"]


def sample(root):
    with closing(sqlite3.connect((root / "seed.sqlite").as_uri() + "?mode=ro", uri=True)) as db:
        db.row_factory = sqlite3.Row
        return dict(
            db.execute(
                "SELECT address,department,identityNumber,name FROM app_student WHERE id=1"
            ).fetchone()
        )


def client(root, copy):
    global urlpatterns
    sys.path.append(str(root.parent.parent / "w69/env/Lib/site-packages"))
    sys.path.insert(0, str(root))
    import django
    from django.conf import settings
    from django.test import Client
    from django.urls import include, path

    assert django.__version__ == DJANGO
    if not settings.configured:
        settings.configure(
            SECRET_KEY=secrets.token_hex(32),
            ALLOWED_HOSTS=["testserver"],
            INSTALLED_APPS=["app"],
            ROOT_URLCONF=__name__,
            DATABASES={"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": copy.work}},
            MIDDLEWARE=["django.middleware.csrf.CsrfViewMiddleware"],
            TEMPLATES=[
                dict(
                    BACKEND="django.template.backends.django.DjangoTemplates",
                    OPTIONS={"loaders": ["django.template.loaders.app_directories.Loader"]},
                )
            ],
        )
        django.setup()
        urlpatterns = [path("student/", include("app.urls"))]
    assert settings.DATABASES["default"]["NAME"] == copy.work
    assert Path(sys.modules["app"].__file__).resolve() == root / "app/__init__.py"
    return Client(enforce_csrf_checks=True)


def get(app, copy, path):
    before = image(copy)
    res = dispatch(app.get, path)
    assert res.status_code == 200 and res["Content-Type"].startswith("text/html")
    assert image(copy) == before
    return res.content.decode()


def caption(el):
    # This dataset has short public captions in adjacent table cells, even without labels.
    text = el.evaluate("""e=>e.closest('tr')?.cells[0].innerText.trim()""")
    assert text in PUBLIC_LABELS
    return text


class StudentPage(OfflinePage):
    def __init__(self, browser, app, copy):
        super().__init__(browser)
        self.app, self.copy, self.audits, self.details = app, copy, [], []
        self.axe = (Path(__file__).resolve().parents[2] / DEFAULT_AXE).read_bytes()
        assert hashlib.sha256(self.axe).hexdigest() == AXE_SHA

    def hidden(self):
        token = self.page.locator(f'form input[type=hidden][name="{CSRF}"]')
        assert token.count() == 1 and token.input_value()
        return token

    def inspect(self, path, action, prior):
        # Omit only the transport token from the public shape. Restore the same node
        # immediately. The real form submits its token with its original cookie.
        token = self.hidden().element_handle()
        token.evaluate("e=>{window.slot=document.createComment('');e.replaceWith(window.slot)}")
        try:
            shape = super().inspect(path, action, prior)
        finally:
            token.evaluate("e=>window.slot.replaceWith(e)")
        assert self.hidden().count() == 1
        return shape

    def audit(self, shape):
        # axe needs timers. Audit an offline, value-free DOM copy with scripts blocked
        # by CSP. Also check each accessible name on the original, script-disabled tab.
        markup = self.page.evaluate("""()=>{
            const doc=document.documentElement.cloneNode(true);
            for(const field of doc.querySelectorAll('input'))field.removeAttribute('value');
            return doc.outerHTML;
        }""")
        context = self.context.browser.new_context(offline=True, service_workers="block")
        try:
            context.route("**/*", lambda r: r.abort())
            page = context.new_page()
            page.set_content(
                "<!DOCTYPE html><meta http-equiv='Content-Security-Policy' "
                "content=\"default-src 'none'\">" + markup,
                timeout=3000,
            )
            page.evaluate(self.axe.decode() + "\n;void 0")
            report = page.evaluate("""async()=>{
                const r=await Promise.race([
                    axe.run(document,{runOnly:{type:'rule',values:['label']}}),
                    new Promise((_,reject)=>setTimeout(()=>reject(Error('axe timeout')),5000))]);
                const count=items=>items.reduce((n,i)=>n+i.nodes.length,0);
                return {violations:count(r.violations),incomplete:count(r.incomplete),
                        passed:count(r.passes)};
            }""")
        finally:
            context.close()
        matches = 0
        for c in shape.controls:
            el = self.page.locator(f'form {c.tag}[name="{c.name}"]')
            matches += el.and_(
                self.page.get_by_role("textbox", name=caption(el), exact=True)
            ).count()
        report.update(matched=matches, count=len(shape.controls))
        return report

    def capture(self, action, form, values, perform):
        self.audits.append(self.audit(form))
        return super().capture(
            action, form, dict(values, **{CSRF: self.hidden().input_value()}), perform
        )

    def verify(self, path, values, removed):
        # Listing intentionally shows two columns. Follow the same row's detail link
        # for the full record, without rendering any expected value into the page.
        if not self.can_follow(path):
            return False
        record = int(path.rsplit("/", 1)[1])
        detail = DETAIL.format(id=record)
        row = self.link(path).locator("xpath=ancestor::tr[1]")
        cells = row.locator("td").all_inner_texts()
        if (
            len(cells) != 3
            or cells[:2] != [values["name"], values["identityNumber"]]
            or row.locator(f'a[href="{detail}"]').count() != 1
            or not self.can_follow(detail)
        ):
            return False
        view = OfflinePage(self.context.browser)
        try:
            view.load(detail, get(self.app, self.copy, detail))
            lines = view.page.locator("h3:visible").all_inner_texts()
            pairs = [v.split(" : ", 1) for v in lines]
            expected = {k.lower(): v for k, v in values.items()}
            valid = (
                len(pairs) == len(expected)
                and all(len(p) == 2 for p in pairs)
                and {k.replace(" ", "").lower(): v for k, v in pairs} == expected
                and not any(v in line for v in removed for line in lines)
            )
            self.details.append(dict(route=sha(detail), verified=valid))
            return valid
        finally:
            view.context.close()


class StudentVisit(Visit):
    """Keep Visit.run's form checks, request sequence, independent projection and stop rules."""

    def __init__(self, scope, copy, events, browser, app):
        super().__init__(scope, None, copy, None, events, browser)
        self.tab.context.close()
        self.tab = StudentPage(browser, app, copy)
        self.app = app

    def request(self, path, body=None):
        trail = self.events["requests"]
        assert len(trail) < 7
        if body is None:
            result = dict(status=200, media="text/html", body=get(self.app, self.copy, path))
        else:
            if len(trail) == 2:
                assert path == self.rule.create
            else:
                key = self.events["steps"][0]["id"]
                assert (
                    len(trail) == 5
                    and key not in self.rows
                    and path == self.rule.path("update", key)
                )
            reply = dispatch(
                self.app.post, path, body, content_type="application/x-www-form-urlencoded"
            )
            result = dict(status=reply.status_code)
        trail.append(
            dict(method="GET" if body is None else "POST", route=sha(path), status=result["status"])
        )
        return result


def discover(root, key):
    copy = Fixture(root, key)
    app = client(root, copy)
    engine, exe = browser_pin()
    obs = dict(browser=engine, forms={}, controls={}, prior={}, public={}, audits={})
    with copy.exclusive(), sync_playwright() as pw:
        copy.begin(uuid4().hex)
        try:
            browser = pw.chromium.launch(executable_path=exe)
            tab = StudentPage(browser, app, copy)
            for op, path in zip(OPS, [SCOPE["create"], SCOPE["edit"].format(id=1)], strict=True):
                tab.load(SCOPE["entry"], get(app, copy, SCOPE["entry"]))
                tab.load(path, get(app, copy, path), follow=True)
                prior = {}
                if op == "update":
                    prior = tab.page.evaluate("""()=>Object.fromEntries(
                        [...document.querySelectorAll('input[type=text]')].map(e=>[e.name,e.value]))
                    """)
                shape = tab.inspect(path, path, prior)
                obs["forms"][op] = shape.model_dump()
                obs["audits"][op] = tab.audit(shape)
                names, public = {}, []
                for c in shape.controls:
                    code = secrets.token_hex(5)
                    el = tab.page.locator(f'form {c.tag}[name="{c.name}"]')
                    names[code] = c.name
                    public.append(
                        dict(id=code, caption=caption(el), tag=c.tag, required=c.shape.required)
                    )
                secrets.SystemRandom().shuffle(public)
                obs["controls"][op], obs["public"][op] = names, public
                if prior:
                    obs["prior"] = {name: sha(v) for name, v in prior.items()}
            browser.close()
        finally:
            recovery = copy.restore()
        assert recovery == "UNCHANGED"
    return obs


def plan(root, cfg, assignments):
    obs = cfg["observed"]
    rule = bind_controls(
        SCOPE,
        {k: TextForm.model_validate(v) for k, v in obs["forms"].items()},
        obs["controls"],
        assignments,
        obs["prior"],
        sample(root),
    )
    copy = Fixture(root, cfg["key"])
    assert (
        copy.matches() and not copy.pending.exists() and digest(root / "seed.sqlite") == cfg["seed"]
    )
    return dict(
        rule=rule.model_dump(),
        forms=obs["forms"],
        fixture=copy.binding,
        browser=obs["browser"],
        baseline=baseline(projection(copy, rule)),
        session=sha(cfg),
        assignments=assignments,
        mode="run",
        detail=DETAIL,
        axe=AXE_SHA,
        script=digest(Path(__file__)),
        django=DJANGO,
    )


def execute(root, scope, current):
    assert tree(root) == current
    copy = Fixture(root, scope["fixture"]["id"])
    assert copy.binding == scope["fixture"]
    engine, exe = browser_pin()
    assert engine == scope["browser"]
    app = client(root, copy)
    events = dict(steps=[], requests=[], gaps=[], recovery="NOT_RUN")
    with copy.exclusive(), sync_playwright() as pw:
        copy.begin(uuid4().hex)
        try:
            browser = pw.chromium.launch(executable_path=exe)
            visit = StudentVisit(scope, copy, events, browser, app)
            visit.run()
            events.update(audits=visit.tab.audits, details=visit.tab.details)
            browser.close()
        finally:
            events["recovery"] = copy.restore()
        assert copy.matches() and events["recovery"] == "RESTORED"
    assert tree(root) == current
    return events


def verdict(scope, events):
    result = evaluate(scope, events)
    checks = result["checks"]
    audits = events["audits"]
    assert len(audits) == len(events["steps"]) and len(audits) <= 2
    for op, a in zip(OPS, audits, strict=False):
        assert a["count"] == len(scope["forms"][op]["controls"])
        checks[op + ".label"] = (
            "BLOCK"
            if a["violations"] or a["matched"] != a["count"]
            else "INCONCLUSIVE"
            if a["incomplete"] or a["passed"] != a["count"]
            else "PASS"
        )
    if result["gate"] == "PASS":
        ids = [1, 1, events["steps"][0]["id"], 1, events["steps"][1]["id"]]
        assert events["details"] == [
            dict(route=sha(DETAIL.format(id=i)), verified=True) for i in ids
        ]
    gate = (
        "BLOCK"
        if "BLOCK" in checks.values()
        else "PASS"
        if result["gate"] == "PASS" and all(s == "PASS" for s in checks.values())
        else "INCONCLUSIVE"
    )
    return dict(
        gate=gate,
        business=result["gate"],
        checks=checks,
        audits=audits,
        recovery=events["recovery"],
        release=result["release"],
    )

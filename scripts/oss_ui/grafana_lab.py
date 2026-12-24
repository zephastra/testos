"""Disposable, local Grafana installation. Uses the frozen Podman lifecycle helpers."""

import sys
import time
from contextlib import contextmanager
from functools import cache
from pathlib import Path

import httpx
from testos_cli.local_retest import read
from testos_cli.spa import sha
from testos_cli.spa_setup import LearnedSite
from testos_contracts.spa import SpaSetup

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from directus_lab import PG, Lab, pod  # noqa: E402

IMAGE = (
    "docker.io/grafana/grafana@sha256:"
    "b739cda4b61ba3b90707578b643a22cd851fecf4498e6c6ec2d8f9d622a5d0b2"
)
ACCOUNT = "operator"
BEFORE = {"name": "Main Org."}
SOURCE = "5c42a1c2e40bdbf0d7c55cbef9f51ba8a8c928678ac16421e321f4ca246e2ac3"
SEED = """INSERT INTO team(org_id,name,created,updated,uid)
VALUES (1,'Primary team',CURRENT_TIMESTAMP,CURRENT_TIMESTAMP,'sampleteam');"""
SIDE_EFFECT = """BEGIN
UPDATE team SET name='Unexpected change' WHERE org_id=NEW.id;
RETURN NEW;
END;"""
FAULT = SOURCE + SIDE_EFFECT


@cache
def legacy_setup():
    return SpaSetup.model_validate(read(HERE / "grafana_setup.json"))


class Grafana(Lab):
    seed_sql = ""
    authorization = None

    def start(self):
        env = dict(
            GF_DATABASE_TYPE="postgres",
            GF_DATABASE_HOST="127.0.0.1:5432",
            GF_DATABASE_NAME="testos",
            GF_DATABASE_USER="postgres",
            GF_DATABASE_PASSWORD=self.password,
            GF_DATABASE_SSL_MODE="disable",
            GF_SECURITY_ADMIN_USER=ACCOUNT,
            GF_SECURITY_ADMIN_PASSWORD=self.password,
            GF_SECURITY_SECRET_KEY=self.secret,
            GF_SERVER_ROOT_URL=self.origin + "/",
            GF_ANALYTICS_REPORTING_ENABLED="false",
            GF_ANALYTICS_CHECK_FOR_UPDATES="false",
            GF_ANALYTICS_CHECK_FOR_PLUGIN_UPDATES="false",
            GF_LIVE_MAX_CONNECTIONS="0",
            GF_NEWS_NEWS_FEED_ENABLED="false",
            GF_PLUGINS_PREINSTALL_DISABLED="true",
            GF_LOG_LEVEL="error",
            GF_UNIFIED_ALERTING_ENABLED="false",
        )
        self.start_container(self.app, IMAGE, env)
        self.running = True
        with httpx.Client(base_url=self.origin, trust_env=False, timeout=2) as client:
            for i in range(90):
                try:
                    response = client.get("/api/health")
                    if response.status_code == 200 and response.json()["database"] == "ok":
                        assert response.json()["version"] == "11.6.0"
                        return
                except httpx.HTTPError:
                    pass
                if (
                    i in (5, 20, 40)
                    and pod("inspect", "--format", "{{.State.Running}}", self.app) != "true"
                ):
                    raise RuntimeError("Startup failed")
                time.sleep(0.5)
        raise RuntimeError("Unreachable instance")

    def revision(self):
        return pod("inspect", "--format", "{{.Image}}", self.app).removeprefix("sha256:")

    @contextmanager
    def deployed(self):
        pod("pod", "create", "--name", self.name, "--network=slirp4netns", "-p", "127.0.0.1::3000")
        try:
            infra = pod("pod", "inspect", "--format", "{{.InfraContainerID}}", self.name)
            self.start_container(
                self.db, PG, dict(POSTGRES_PASSWORD=self.password, POSTGRES_DB="testos")
            )
            port = int(pod("port", infra, "3000/tcp").split(":")[-1])
            self.origin = f"http://127.0.0.1:{port}"
            pod(
                "exec",
                self.db,
                "sh",
                "-c",
                "until pg_isready -h 127.0.0.1 -U postgres; do sleep 0.5; done",
            )
            self.start()
            self.source = self.revision()
            self.stop()
            if self.seed_sql:
                self.sql(self.seed_sql)
            self.sql("CREATE DATABASE pristine TEMPLATE testos", "postgres")
            self.seed = self.snapshot()
            if self.seed != self.snapshot("pristine"):
                raise ValueError("Initial clone mismatch")
            self.binding = sha(
                [
                    IMAGE,
                    PG,
                    self.source,
                    self.authorization
                    if self.authorization is not None
                    else read(HERE / "grafana_setup.json"),
                ]
            )
            print("Deployed and snapshot verified", flush=True)
            yield self
        finally:
            pod("pod", "rm", "-f", self.name)

    def login(self, ctx):
        LearnedSite(self, legacy_setup(), ACCOUNT, self.password, "").login(ctx)

    def api_record(self):
        with httpx.Client(
            base_url=self.origin, auth=(ACCOUNT, self.password), trust_env=False, timeout=8
        ) as c:
            r = c.get(legacy_setup().endpoint)
            if r.status_code != 200 or r.json()["id"] != legacy_setup().sample:
                raise ValueError("Unconfirmed organization")
            return r.json()

    def api(self):
        return dict(name=self.api_record()["name"])


class FaultLab(Grafana):
    original = SOURCE
    seed_sql = SEED

    def start(self, source=None):
        if source is not None:
            if source != FAULT:
                raise ValueError("Unknown control")
            self.sql(f"""
            CREATE FUNCTION trial_effect() RETURNS trigger LANGUAGE plpgsql
              AS $body$ {SIDE_EFFECT} $body$;
            CREATE TRIGGER trial_change AFTER UPDATE OF name ON org
              FOR EACH ROW EXECUTE FUNCTION trial_effect();
            """)
        super().start()

    def revision(self):
        image = super().revision()
        extra = self.sql("""BEGIN READ ONLY;
          SELECT p.prosrc FROM pg_trigger t JOIN pg_proc p ON p.oid=t.tgfoid
          WHERE t.tgname='trial_change' AND t.tgrelid='org'::regclass AND t.tgenabled='O';
          COMMIT;""")
        return sha(image + extra)


def survey(folder):
    from urllib.parse import urlsplit

    from playwright.sync_api import sync_playwright
    from testos_cli.local_retest import write
    from testos_gui.spa import BUTTON, TEXT

    folder.mkdir(parents=True)
    report = {"events": [], "writes": 0}
    with Grafana().deployed() as lab, sync_playwright() as pw:
        try:
            lab.start()
            report["source"] = lab.source
            report["api"] = lab.api()
            report["columns"] = lab.sql("""BEGIN READ ONLY;
            SELECT table_name,column_name,data_type FROM information_schema.columns
              WHERE table_schema='public' AND table_name IN ('org','org_user')
              ORDER BY table_name,ordinal_position;COMMIT;""").splitlines()
            try:
                LearnedSite(lab, legacy_setup(), ACCOUNT, lab.password, "").learn({})
                report["automatic"] = "supported"
            except ValueError as e:
                report["automatic"] = str(e)
            print({k: v for k, v in report.items() if k != "events"}, flush=True)
            browser = pw.chromium.launch()
            ctx = browser.new_context(
                service_workers="block", accept_downloads=False, locale="en-US"
            )
            lab.login(ctx)

            def intercept(route):
                req = route.request
                dest = urlsplit(req.url)
                if not req.url.startswith(lab.origin + "/") or req.redirected_from:
                    report["events"].append("blocked non-local or redirected")
                    return route.abort()
                if not dest.path.startswith("/public/"):
                    report["events"].append(req.method + " " + dest.path)
                if req.method == "GET" and dest.path.startswith(
                    ("/public/", "/api/", "/org", "/avatar/")
                ):
                    return route.fulfill(response=route.fetch(max_redirects=0, timeout=12000))
                route.abort()

            ctx.route("**/*", intercept)

            def socket(ws):
                report["events"].append("blocked socket")
                ws.close()

            ctx.route_web_socket("**/*", socket)
            page = ctx.new_page()
            page.goto(lab.origin + legacy_setup().page, timeout=45000)
            page.wait_for_timeout(32000)
            report["buttons"] = page.locator(BUTTON).evaluate_all(
                "ns=>ns.map(n=>n.getAttribute('aria-label')||n.title||n.innerText.trim())"
            )
            report["fields"] = page.locator(TEXT).evaluate_all(
                "ns=>ns.map(n=>[n.labels?.[0]?.innerText,n.getAttribute('aria-label'),n.parentElement.innerText.slice(0,45)])"
            )
            browser.close()
        finally:
            report["recovery"] = lab.restore()
            write(folder / "survey.json", report)
            print(
                report["events"],
                report.get("fields"),
                report.get("buttons"),
                report["recovery"],
                flush=True,
            )


if __name__ == "__main__":
    survey(Path(sys.argv[1]).resolve())

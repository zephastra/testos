"""One ephemeral, rootless Directus/PostgreSQL test installation. Windows + WSL."""

import hashlib
import json
import re
import secrets
import subprocess
import time
from contextlib import contextmanager
from uuid import uuid4

import httpx
from testos_cli.project_scan import fingerprint as sha
from testos_contracts.spa import SpaEdit

BEFORE = dict(title="First task", stage="Draft", memo="Keep this")
CHANGES = dict(title="Review task", stage="Ready")
STABLE = [[1, 1, "North"], [2, 2, "South"]]
OTHER = [[2, "Second task", "Queued", "Unrelated", 2]]


def boundary():
    checks = {
        "parents": (STABLE, STABLE),
        "other_cards": (OTHER, OTHER),
        "projects": ([[1, "North"], [2, "South"]], [[1, "North"], [2, "South"]]),
        "activity": ([], [["update", "1"]]),
        "revisions": ([], [["1", BEFORE | CHANGES, CHANGES]]),
    }
    return SpaEdit(
        role="fixture_owner",
        page="/admin/content/cards/1",
        endpoint="/items/cards/1",
        status=200,
        before=BEFORE,
        changes=CHANGES,
        labels=["Title", "Stage", "Memo", "Save", "Delete", "Back"],
        submit="Save",
        assets="/admin/assets",
        refresh="/auth/refresh",
        suppress=["/users/me/track/page"],
        reads=[
            "/extensions/sources/index.js",
            "/server/info",
            "/auth",
            "/users/me",
            "/permissions",
            "/fields",
            "/collections",
            "/presets",
            "/settings",
            "/relations",
            "/dashboards",
            "/panels",
            "/flows",
            "/notifications",
            "/items/cards/1",
            "/revisions",
            "/activity",
            "/shares",
            "/items/cards",
            "/items/projects",
            "/items/projects/1",
            "/items/projects/2",
        ],
        projections={k: (sha(a), sha(b)) for k, (a, b) in checks.items()},
    )


APP = (
    "docker.io/directus/directus@sha256:"
    "91fa79bc7f801299b9a35831d83ebdc11bdaf381669156057d113c511f81f0ff"
)
PG = (
    "docker.io/library/postgres@sha256:"
    "5431b29c59f807043386076eca4cada025b77cf0a4210578a98ec39f833ad9d9"
)
MODULE = "/directus/node_modules/@directus/api/dist/services/items.js"
SEED = """
CREATE TABLE projects(id integer PRIMARY KEY, name varchar(64) NOT NULL);
CREATE TABLE cards(id integer PRIMARY KEY, title varchar(64) NOT NULL,
 stage varchar(64) NOT NULL, memo varchar(64) NOT NULL,
 project_id integer NOT NULL REFERENCES projects(id));
INSERT INTO projects VALUES (1,'North'),(2,'South');
INSERT INTO cards VALUES
(1,'First task','Draft','Keep this',1),(2,'Second task','Queued','Unrelated',2);
INSERT INTO directus_collections(collection, accountability)
VALUES ('cards','all'),('projects','all');
INSERT INTO directus_fields(collection,field,interface,special,hidden,readonly)
VALUES ('cards','id','input',null,true,true),
('cards','project_id','select-dropdown-m2o','m2o',true,true);
"""


def pod(*args, data="", timeout=100, env_input=False):
    cmd = ["podman", "--remote=false", *args]
    if env_input:
        cmd = [
            "bash",
            "-c",
            'while IFS= read -r pair; do export "$pair"; done; exec "$@"',
            "env",
            *cmd,
        ]
    p = subprocess.run(
        ["wsl.exe", "-d", "Ubuntu", "--exec", *cmd],
        input=data.encode(),
        capture_output=True,
        timeout=timeout,
    )
    if p.returncode:
        # Errors can contain process parameters. Do not persist the command or stdout.
        hint = (
            re.sub("[a-fA-F0-9]{16,}", "<id>", p.stderr.decode(errors="replace")[-360:])
            if args[0] in ("run", "pod", "port", "inspect")
            else ""
        )
        raise RuntimeError(f"Podman {args[0]} failed ({p.returncode}) {hint}")
    return p.stdout.decode().strip()


class Lab:
    # Only used by the external owner in the local attachment check.
    expose_pg = False

    def publish(self, web_port):
        ports = ["-p", f"127.0.0.1::{web_port}"]
        if self.expose_pg:
            ports.extend(["-p", "127.0.0.1::5432"])
        pod("pod", "create", "--name", self.name, "--network=slirp4netns", *ports)

    seed_sql = SEED
    binding = sha([APP, PG, SEED])
    clean_sha = "ff5efe695d0277d99dcab8d558e5349c010efa7a2a8d1524b253f43ef3a1b9bd"
    fault_sha = "406441a38d32f8d4c18ef50933df14fab979709515027fd65f27a72f14b9e8dd"
    excerpt_sha = "cd93d256c4790f06e7dc3e4ec3789b101f9001bb1ec8f3dbdd46f343f1b2ce52"

    good = "delta: await payloadService.prepareDelta(payloadWithTypeCasting),"
    bad = "delta: await payloadService.prepareDelta({}),"

    def fault(self):
        if self.original.count(self.good) != 1:
            raise ValueError("Unexpected service source")
        broken = self.original.replace(self.good, self.bad)
        fragment = "\n".join(broken.splitlines()[458:523])
        assert (
            sha(broken) == self.fault_sha
            and hashlib.sha256(fragment.encode()).hexdigest() == self.excerpt_sha
        )
        assert fragment.count(self.bad) == 1
        return broken, fragment, dict(old=self.bad, new=self.good)

    @classmethod
    def review_excerpt(cls, fragment, proposal):
        assert hashlib.sha256(fragment.encode()).hexdigest() == cls.excerpt_sha
        old, new = proposal["old"], proposal["new"]
        if (
            not old
            or fragment.count(old) != 1
            or fragment.count(cls.bad) != 1
            or fragment.replace(old, new) != fragment.replace(cls.bad, cls.good)
        ):
            raise ValueError("Keep unreviewed edits as data")

    def review(self, broken, proposal):
        self.review_excerpt(self.fault()[1], proposal)
        fixed = broken.replace(proposal["old"], proposal["new"])
        if fixed != self.original:
            raise ValueError("The candidate must reproduce the pinned upstream module")
        return fixed

    def revision(self):
        return sha(pod("exec", self.app, "cat", MODULE) + "\n")

    def login(self, ctx):
        res = ctx.request.post(
            self.origin + "/auth/login",
            data=dict(email="owner@example.com", password=self.password, mode="cookie"),
            max_redirects=0,
            timeout=8000,
        )
        if res.status != 200:
            raise ValueError("Fixture login failed")
        res.dispose()

    def api(self):
        with httpx.Client(base_url=self.origin, trust_env=False, timeout=6) as client:
            res = client.get("/items/cards/1", headers={"Authorization": "Bearer " + self.token})
            if res.status_code != 200:
                raise ValueError("Missing API response")
            obj = res.json()["data"]
            if obj["id"] != 1 or obj["project_id"] != 1:
                raise ValueError("Unidentified record")
            return {k: obj[k] for k in BEFORE}

    def database(self):
        row = json.loads(
            self.sql("""
            BEGIN READ ONLY;
            SELECT json_build_object(
              'target',(SELECT json_build_object('title',title,'stage',stage,'memo',memo)
                        FROM cards WHERE id=1),
              'parents',(SELECT json_agg(json_build_array(c.id,p.id,p.name) ORDER BY c.id)
                         FROM cards c LEFT JOIN projects p ON p.id=c.project_id),
              'other_cards',(SELECT json_agg(json_build_array(id,title,stage,memo,project_id)
                             ORDER BY id)
                             FROM cards WHERE id<>1),
              'projects',(SELECT json_agg(json_build_array(id,name) ORDER BY id) FROM projects),
              'activity',COALESCE((SELECT json_agg(json_build_array(action,item) ORDER BY id)
                                   FROM directus_activity WHERE collection='cards'),'[]'),
              'revisions',COALESCE((SELECT json_agg(json_build_array(r.item,
                    r.data::jsonb - 'id' - 'project_id',r.delta::jsonb) ORDER BY r.id)
                    FROM directus_revisions r JOIN directus_activity a ON r.activity=a.id
                    WHERE r.collection='cards' AND a.collection=r.collection
                      AND a.item=r.item),'[]')
            );
            COMMIT;
        """)
        )
        return row.pop("target"), row

    def __init__(self):
        self.name = "testos-" + uuid4().hex[:16]
        self.db = self.name + "-pg"
        self.app = self.name + "-app"
        self.password = secrets.token_hex(24)
        self.token = secrets.token_hex(32)
        self.secret = secrets.token_hex(32)
        self.key = secrets.token_hex(32)
        self.running = False

    def start_container(self, name, image, env, *cmd):
        pod(
            "run",
            "-d",
            "--pull=never",
            "--pod",
            self.name,
            "--name",
            name,
            *(f"--env={k}" for k in env),
            image,
            *cmd,
            env_input=True,
            data="".join(f"{k}={v}\n" for k, v in env.items()),
        )

    def sql(self, statement, db="testos"):
        return pod(
            "exec",
            "-i",
            self.db,
            "psql",
            "-X",
            "-qAt",
            "-v",
            "ON_ERROR_STOP=1",
            "-U",
            "postgres",
            db,
            data=statement,
        )

    def start(self, bootstrap=False, source=None):
        env = dict(
            DB_CLIENT="pg",
            DB_HOST="127.0.0.1",
            DB_PORT="5432",
            DB_DATABASE="testos",
            DB_USER="postgres",
            DB_PASSWORD=self.password,
            SECRET=self.secret,
            KEY=self.key,
            TELEMETRY="false",
            ADMIN_EMAIL="owner@example.com",
            ADMIN_PASSWORD=self.password,
            ADMIN_TOKEN=self.token,
            LOG_LEVEL="error",
            PUBLIC_URL=self.origin,
        )
        cmd = "node /directus/cli.js bootstrap && " if bootstrap else ""
        if source:
            # Keep the copy private to this container. Never execute an unreviewed proposal.
            cmd += "while [ ! -f /tmp/loaded ]; do sleep 0.2; done; "
        self.start_container(
            self.app, APP, env, "sh", "-c", cmd + "exec node /directus/cli.js start"
        )
        self.running = True
        if source:
            pod(
                "exec",
                "-i",
                self.app,
                "sh",
                "-c",
                f"cat > {MODULE} && touch /tmp/loaded",
                data=source,
            )
        with httpx.Client(base_url=self.origin, trust_env=False, timeout=2) as client:
            for i in range(90):
                try:
                    if client.get("/server/ping").text == "pong":
                        return
                except httpx.HTTPError:
                    pass
                if (
                    i in (6, 20, 40)
                    and pod("inspect", "--format", "{{.State.Running}}", self.app) != "true"
                ):
                    raise RuntimeError("Application did not start")
                time.sleep(0.5)
        raise RuntimeError("Local application unreachable")

    def stop(self):
        if self.running:
            pod("rm", "-f", "-t", "2", self.app)
            self.running = False

    def snapshot(self, db="testos"):
        dump = pod(
            "exec", self.db, "pg_dump", "-U", "postgres", "--no-owner", "--no-privileges", db
        )
        return hashlib.sha256(
            "\n".join(
                x for x in dump.splitlines() if not x.startswith(("\\restrict ", "\\unrestrict "))
            ).encode()
        ).hexdigest()

    def restore(self):
        self.stop()
        self.sql(
            "DROP DATABASE testos WITH (FORCE); CREATE DATABASE testos TEMPLATE pristine;",
            "postgres",
        )
        if self.snapshot() != self.seed:
            raise RuntimeError("Snapshot mismatch")
        return "RESTORED"

    @contextmanager
    def deployed(self):
        # Database access stays internal unless the owner opts into local CLI verification.
        self.publish(8055)
        try:
            infra = pod("pod", "inspect", "--format", "{{.InfraContainerID}}", self.name)
            self.start_container(
                self.db, PG, dict(POSTGRES_PASSWORD=self.password, POSTGRES_DB="testos")
            )
            port = int(pod("port", infra, "8055/tcp").split(":")[-1])
            self.origin = f"http://127.0.0.1:{port}"
            pod(
                "exec",
                self.db,
                "sh",
                "-c",
                "until pg_isready -h 127.0.0.1 -U postgres; do sleep 0.5; done",
            )
            print("Database ready", flush=True)
            self.start(bootstrap=True)
            print("Bootstrap ready", flush=True)
            self.original = pod("exec", self.app, "cat", MODULE) + "\n"
            assert sha(self.original) == self.clean_sha
            self.stop()
            self.sql(self.seed_sql)
            assert (
                self.sql("SELECT count(*) FROM directus_users WHERE email='owner@example.com'")
                == "1"
            )
            self.sql(
                f"UPDATE directus_users SET token='{self.token}' WHERE email='owner@example.com'"
            )
            self.sql("CREATE DATABASE pristine TEMPLATE testos", "postgres")
            self.seed = self.snapshot()
            if self.snapshot("pristine") != self.seed:
                raise RuntimeError("Cannot reproduce baseline")
            yield self
        finally:
            pod("pod", "rm", "-f", self.name)

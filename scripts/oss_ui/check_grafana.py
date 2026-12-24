"""Frozen TestOS run against an unmodified Grafana image. Only synthetic records."""

import argparse
import json
import sys
from pathlib import Path
from time import monotonic

from playwright.sync_api import sync_playwright
from testos_cli.local_retest import read, write
from testos_cli.spa import events, inspect_site, preview, sha, verified_record
from testos_cli.spa_setup import compile_review, locate, offer, project, review
from testos_contracts.spa import Selection, SpaEdit

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from check_spa import client, launch, suggest  # noqa: E402
from grafana_lab import BEFORE, IMAGE, PG, SETUP, Grafana  # noqa: E402

SOURCE = "5c42a1c2e40bdbf0d7c55cbef9f51ba8a8c928678ac16421e321f4ca246e2ac3"
SEED = """INSERT INTO team(org_id,name,created,updated,uid)
VALUES (1,'Primary team',CURRENT_TIMESTAMP,CURRENT_TIMESTAMP,'sampleteam');"""
SIDE_EFFECT = """BEGIN
UPDATE team SET name='Unexpected change' WHERE org_id=NEW.id;
RETURN NEW;
END;"""
FAULT = SOURCE + SIDE_EFFECT
# Explicit read-only projections. Do not imitate or rewrite the original database schema.
COLUMNS = {
    "org": ["id", "name"],
    "org_user": ["id", "org_id", "user_id", "role"],
    "team": ["id", "org_id", "name"],
}
EXPECTED = {
    "org": [{"id": 1}],
    "org_user": [{"id": 1, "org_id": 1, "user_id": 1, "role": "Admin"}],
    "team": [{"id": 1, "org_id": 1, "name": "Primary team"}],
}
READBACK = """
BEGIN READ ONLY;
SELECT json_build_object(
 'org',(SELECT json_agg(row_to_json(o)) FROM (SELECT id,name FROM org ORDER BY id) o),
 'org_user',(SELECT json_agg(row_to_json(m)) FROM
 (SELECT id,org_id,user_id,role FROM org_user ORDER BY id) m),
 'team',(SELECT json_agg(row_to_json(t)) FROM (SELECT id,org_id,name FROM team ORDER BY id) t)
);
COMMIT;
"""
BINDING = sha([IMAGE, PG, SEED, SIDE_EFFECT, COLUMNS, EXPECTED, READBACK, SETUP.model_dump()])


class Trial(Grafana):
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

    def sample(self):
        raw = json.loads(
            self.sql("""BEGIN READ ONLY;
          SELECT json_agg(json_build_array(c.table_name,c.column_name,c.data_type,
          EXISTS (SELECT 1 FROM information_schema.key_column_usage k
          JOIN information_schema.table_constraints t USING(constraint_schema,constraint_name)
          WHERE k.table_schema=c.table_schema AND k.table_name=c.table_name
          AND k.column_name=c.column_name AND t.constraint_type='PRIMARY KEY')))
          FROM information_schema.columns c WHERE c.table_schema='public'
          AND c.table_name IN ('org','team','org_user');
          COMMIT;""")
        )
        schema = {}
        for table, fields in COLUMNS.items():
            columns = {c: t for n, c, t, _ in raw if n == table and c in fields}
            keys = [c for n, c, _, pk in raw if n == table and pk]
            if set(fields) != set(columns) or keys != ["id"]:
                raise ValueError("Changed schema")
            # No implicit database FK claim. Check business associations independently.
            schema[table] = dict(primary=keys[0], columns=columns, references=[])
        return schema, json.loads(self.sql(READBACK))

    def database(self):
        values, stable = project(SETUP, self.learned, *self.sample())
        return values, dict(preserved=stable)

    def learn(self):
        schema, rows = self.sample()
        self.learned, values = locate(SETUP, self.api_record(), schema, rows)
        before, stable = project(SETUP, self.learned, schema, rows)
        if stable != EXPECTED or values != BEFORE or before != BEFORE:
            raise ValueError("Unexpected fixture seed or membership")
        self.binding = sha([BINDING, self.learned])
        return SpaEdit(
            **SETUP.model_dump(exclude={"login", "sample", "unchanged", "tables"}),
            before=BEFORE,
            projections={"preserved": (sha(EXPECTED), sha(EXPECTED))},
        )


def observe(folder, lab, browser):
    ev = events()
    try:
        lab.start()
        assert lab.revision() == sha(SOURCE)
        plan = lab.learn()
        obs = inspect_site(browser, lab, plan, ev)
        return dict(
            profile=SETUP.model_dump(mode="json"),
            source=SOURCE,
            plan=plan.model_dump(mode="json"),
            binding=lab.binding,
            learned=lab.learned,
            observation=obs,
        )
    finally:
        try:
            ev["recovery"] = lab.restore()
        finally:
            write(folder / "discovery.json", ev)
            print("Discovery", ev["denied"], ev["gaps"], ev.get("recovery"), flush=True)


def prepare(folder, live):
    start = monotonic()
    folder.mkdir(parents=True)
    write(folder / "intent.json", dict(live=live, profile=SETUP.model_dump(mode="json")))
    with Trial().deployed() as lab, sync_playwright() as pw:
        browser = pw.chromium.launch()
        study = observe(folder, lab, browser)
        write(folder / "study.json", study)
        browser.close()
    obs = study["observation"]
    fallback = dict(
        fields={k: obs["proof"][k] for k in SETUP.changes},
        submit=next(k for k, v in obs["offer"]["buttons"].items() if v == SETUP.submit),
        table=study["learned"]["table"],
        columns=study["learned"]["columns"],
    )
    proposal = suggest(folder, "setup", offer(obs, study["learned"]), live, fallback)
    draft = compile_review(study, proposal)
    write(folder / "draft.json", draft)
    result = dict(digest=sha(draft), seconds=round(monotonic() - start, 2), writes=0)
    write(folder / "prepared.json", result)
    print(json.dumps(result))


def check_discovery(folder):
    ev = read(folder / "discovery.json")
    assert ev["recovery"] == "RESTORED"
    assert not ev["gaps"] and not ev["denied"] and not ev["writes"]
    assert {"method": "GET", "route": sha(SETUP.endpoint)} in ev["requests"]


def checked(folder):
    check_discovery(folder)
    draft = review(folder)
    assert draft["source"] == SOURCE and draft["profile"] == SETUP.model_dump(mode="json")
    assert draft["binding"] == sha([BINDING, draft["learned"]])
    assert draft["plan"]["before"] == BEFORE
    assert draft["plan"]["projections"] == {"preserved": [sha(EXPECTED)] * 2}
    assert sha(draft) == read(folder / "prepared.json")["digest"]
    intent = read(folder / "intent.json")
    assert intent["profile"] == draft["profile"]
    path = folder / "setup"
    packet = offer(read(folder / "study.json")["observation"], draft["learned"])
    assert packet == read(path / "packet.json")
    if intent["live"]:
        assert client(path, packet, read(path / "proposal.json")) == read(path / "receipt.json")
    else:
        assert not (path / "receipt.json").exists()
    return draft


def recheck(folder):
    draft = checked(folder)
    run = folder / "run"
    check_discovery(run)
    assert read(run / "approval.json") == dict(digest=sha(draft), trial=BINDING)
    scope = read(run / "scope.json")
    assert all(scope[k] == draft[k] for k in ("binding", "plan", "choice", "order"))
    actual = read(folder / "study.json") | dict(observation=scope["observation"])
    assert compile_review(actual, read(folder / "setup/proposal.json")) == draft
    refs = {}
    ids = set()
    gates = []
    for stage in ("original", "fault", "retest"):
        path = run / (stage + ".json")
        parent = run / "fault.json" if stage == "retest" else None
        refs[stage] = sha(read(path))
        record = verified_record(path, refs[stage], parent)
        ticket = record["ticket"]
        assert ticket["id"] not in ids
        ids.add(ticket["id"])
        assert ticket["source"] == sha(FAULT if stage == "fault" else SOURCE)
        assert ticket["parent"] == (refs["fault"] if parent else "")
        result = record["result"]
        assert result["release"] == "UNDECIDED"
        failures = {k: v for k, v in result["checks"].items() if v != "PASS"}
        assert failures == ({"after.db.preserved": "BLOCK"} if stage == "fault" else {})
        if stage == "fault":
            wrong = EXPECTED | {"team": [dict(id=1, org_id=1, name="Unexpected change")]}
            assert record["evidence"]["after"]["db.preserved"] == sha(wrong)
        gates.append(result["gate"])
    assert gates == ["PASS", "BLOCK", "PASS"]
    return dict(
        scope=sha(scope),
        refs=refs,
        states=gates,
        injected=True,
        live=read(folder / "intent.json")["live"],
        release="UNDECIDED",
    )


def apply(folder, pin):
    start = monotonic()
    draft = checked(folder)
    if sha(draft) != pin:
        raise ValueError("Wrong reviewed digest")
    run = folder / "run"
    run.mkdir()
    write(run / "approval.json", dict(digest=pin, trial=BINDING))
    with Trial().deployed() as lab, sync_playwright() as pw:
        browser = pw.chromium.launch()
        study = observe(run, lab, browser)
        if compile_review(study, read(folder / "setup/proposal.json")) != draft:
            raise ValueError("Observed scope changed")
        plan = SpaEdit.model_validate_json(json.dumps(draft["plan"]))
        scope = preview(lab, plan, study["observation"], Selection.model_validate(draft["choice"]))
        write(run / "scope.json", scope)
        clean = launch(run, lab, browser, scope, "original")
        assert clean["result"]["gate"] == "PASS"
        fault = launch(run, lab, browser, scope, "fault", FAULT)
        assert fault["result"]["gate"] == "BLOCK"
        assert fault["result"]["checks"]["after.db.preserved"] == "BLOCK"
        assert all(
            v == "PASS" for k, v in fault["result"]["checks"].items() if k != "after.db.preserved"
        )
        retest = launch(run, lab, browser, scope, "retest", parent=sha(fault))
        assert retest["result"]["gate"] == "PASS"
        browser.close()
    report = recheck(folder)
    report["seconds"] = round(monotonic() - start, 2)
    write(run / "summary.json", report)
    print(json.dumps(report))


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Enable assertions")
    parser = argparse.ArgumentParser()
    group = parser.add_mutually_exclusive_group(required=True)
    for flag in ("offline", "approved-codex", "recheck"):
        group.add_argument("--" + flag, action="store_true")
    group.add_argument("--apply", metavar="DIGEST")
    parser.add_argument("folder", type=Path)
    args = parser.parse_args()
    folder = args.folder.resolve()
    if args.recheck:
        summary = read(folder / "run/summary.json")
        summary.pop("seconds")
        assert recheck(folder) == summary
        print(json.dumps(summary))
    elif args.apply is not None:
        apply(folder, args.apply)
    else:
        prepare(folder, args.approved_codex)

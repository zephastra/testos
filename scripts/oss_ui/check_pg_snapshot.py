"""Smoke-test generic storage comparison on a fresh disposable PostgreSQL pod."""

import json
import sys
from pathlib import Path

from testos_cli.spa import sha
from testos_cli.spa_storage import snapshot
from testos_contracts.spa import SpaSetup

sys.path.insert(0, str(Path(__file__).resolve().parent))
from directus_lab import PG, Lab, pod  # noqa: E402


def main():
    setup = SpaSetup.model_validate(
        dict(
            role="operator",
            login=dict(path="/signin", identity="user", password_key="code"),
            page="/record",
            endpoint="/data",
            assets="/static",
            status=200,
            labels=["Title", "Save"],
            reads=["/data"],
            submit="Save",
            tables=["documents"],
            sample=1,
            changes=dict(title="new"),
        )
    )
    lab = Lab()
    pod("pod", "create", "--name", lab.name, "--network=none")
    try:
        lab.start_container(lab.db, PG, dict(POSTGRES_PASSWORD=lab.password, POSTGRES_DB="testos"))
        pod(
            "exec",
            lab.db,
            "sh",
            "-c",
            "until pg_isready -h 127.0.0.1 -U postgres; do sleep 0.5; done",
        )
        lab.sql("""
            CREATE TABLE documents (
                id integer PRIMARY KEY, title text, uid uuid, labels integer[], price numeric,
                payload jsonb, stamp timestamptz, optional text, flag boolean, private_token text
            );
            INSERT INTO documents VALUES (1,'one',gen_random_uuid(),ARRAY[0,1],
                1.000000000000000000001,'null','2021-02-03T04:05:06+02:00',NULL,true,NULL);
        """)
        allowed = dict(documents="id title uid labels price payload stamp optional flag".split())
        try:
            snapshot(lab.sql, setup)
        except ValueError as exc:
            assert "sensitive" in str(exc)
        else:
            raise ValueError("Sensitive column accepted")

        def sample():
            return snapshot(lab.sql, setup, allowed)[1]["documents"][0]

        start = sample()
        assert start == sample() and start["optional"] is None
        assert start["payload"] == {"pg": "null"} and start["price"] == {
            "pg": "1.000000000000000000001"
        }
        changed = []
        for key, expression in dict(
            uid="gen_random_uuid()",
            labels="'[0:1]={0,1}'::int[]",
            price="1.000000000000000000002",
            payload="NULL",
            stamp="stamp + interval '1 ms'",
            optional="'null'",
            flag="false",
        ).items():
            lab.sql(f'UPDATE documents SET "{key}"={expression};')
            end = sample()
            assert [k for k, v in start.items() if end[k] != v] == [key] and sha(start) != sha(end)
            changed.append(key)
            start = end
        print(json.dumps(dict(detected=changed, sensitive_rejected=True)))
    finally:
        pod("pod", "rm", "-f", lab.name)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Enable assertions")
    main()

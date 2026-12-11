"""Initialize isolated PostgreSQL and a real owner; never overwrite existing accounts."""

import json
import os
import secrets
import subprocess
from pathlib import Path

import psycopg
from cryptography.fernet import Fernet

ROOT = Path(__file__).resolve().parents[1]
os.chdir(ROOT)
work = ROOT / "work"
work.mkdir(exist_ok=True)
config_file = work / "local-runtime.json"
if not config_file.exists():
    config_file.write_text(
        json.dumps(
            {
                "database_password": secrets.token_urlsafe(24),
                "owner_password": secrets.token_urlsafe(18),
            }
        ),
        encoding="utf-8",
    )
config = json.loads(config_file.read_text(encoding="utf-8"))
binaries = Path(os.getenv("TESTOS_POSTGRES_BIN", "C:/Programs/PostgreSQL/18/bin"))
if not (binaries / "initdb.exe").is_file():
    raise SystemExit("Set TESTOS_POSTGRES_BIN to your PostgreSQL bin directory.")
password_file = work / "postgres-password.txt"
password_file.write_text(config["database_password"], encoding="utf-8")
data = work / "postgres-data"
if not (data / "PG_VERSION").exists():
    subprocess.run(
        [
            str(binaries / "initdb.exe"),
            "-D",
            str(data),
            "-U",
            "testos",
            "--pwfile=" + str(password_file),
            "--auth=scram-sha-256",
            "--encoding=UTF8",
            "--locale=C",
        ],
        check=True,
        stdout=subprocess.DEVNULL,
    )
if subprocess.call(
    [str(binaries / "pg_ctl.exe"), "status", "-D", str(data)], stdout=subprocess.DEVNULL
):
    subprocess.run(
        [
            str(binaries / "pg_ctl.exe"),
            "start",
            "-D",
            str(data),
            "-l",
            str(work / "postgres.log"),
            "-o",
            "-h 127.0.0.1 -p 54329",
        ],
        check=True,
    )
with psycopg.connect(
    host="127.0.0.1",
    port=54329,
    user="testos",
    password=config["database_password"],
    dbname="postgres",
    autocommit=True,
) as conn:
    if not conn.execute("SELECT 1 FROM pg_database WHERE datname='testos'").fetchone():
        conn.execute("CREATE DATABASE testos")
os.environ["DATABASE_URL"] = (
    "postgresql+psycopg://testos:" + config["database_password"] + "@127.0.0.1:54329/testos"
)
subprocess.run([str(ROOT / ".venv/Scripts/alembic.exe"), "upgrade", "head"], check=True)
from testos_storage import bootstrap_owner  # noqa: E402 (DATABASE_URL is initialized above)

try:
    bootstrap_owner("owner@testos.local", "TestOS Owner", config["owner_password"])
except ValueError as error:
    if "already exists" not in str(error):
        raise
(work / "local-access.txt").write_text(
    "URL: http://127.0.0.1:3001\nEmail: owner@testos.local\n"
    "Tenant: default\nPassword: " + config["owner_password"] + "\n",
    encoding="utf-8",
)
print("Database ready. Local login details: work/local-access.txt")

# Shared secrets are generated once before services are launched in parallel.

runtime_path = Path("work/local-runtime.json")
local_configuration = json.loads(runtime_path.read_text(encoding="utf-8"))
if not local_configuration.get("secret_key"):
    local_configuration["secret_key"] = Fernet.generate_key().decode()
if not local_configuration.get("fixture_key"):
    local_configuration["fixture_key"] = secrets.token_urlsafe(32)
runtime_path.write_text(json.dumps(local_configuration), encoding="utf-8")

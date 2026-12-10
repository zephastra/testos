"""Launch real local services using credentials stored only in ignored work/."""

import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
os.chdir(ROOT)
config = json.loads((ROOT / "work/local-runtime.json").read_text(encoding="utf-8"))
os.environ["DATABASE_URL"] = (
    "postgresql+psycopg://testos:" + config["database_password"] + "@127.0.0.1:54329/testos"
)
os.environ["TESTOS_AUTH_MODE"] = "local"
os.environ["NO_PROXY"] = "127.0.0.1,localhost,reference-target"
os.environ.setdefault("PLAYWRIGHT_BROWSERS_PATH", str(ROOT / "work/browsers"))
os.environ.setdefault("TESTOS_NODE_ID", "local-worker")
os.environ["TESTOS_EVIDENCE_DIR"] = str(ROOT / "artifacts")
os.environ["TESTOS_CORS_ORIGINS"] = (
    "http://127.0.0.1:3001,http://localhost:3001,http://127.0.0.1:3000,http://localhost:3000"
)
if not config.get("secret_key"):
    from cryptography.fernet import Fernet

    config["secret_key"] = Fernet.generate_key().decode()
    (ROOT / "work/local-runtime.json").write_text(json.dumps(config), encoding="utf-8")
os.environ["TESTOS_SECRET_KEY"] = config["secret_key"]
os.environ["TESTOS_FIXTURE_KEY"] = config.get("fixture_key", "")
command = sys.argv[1]
if command == "api":
    import uvicorn

    uvicorn.run("testos_api.main:app", host="127.0.0.1", port=8000)
elif command == "target":
    import uvicorn

    uvicorn.run("testos_reference_target.main:app", host="127.0.0.1", port=9001)
elif command == "worker":
    binary = next((ROOT / "work/tools/k6").rglob("k6.exe"))
    os.environ["K6_BIN"] = str(binary)
    from testos_worker.main import main

    main()
elif command == "web":
    import subprocess

    os.chdir(ROOT / "apps/web")
    os.environ["NEXT_TELEMETRY_DISABLED"] = "1"
    raise SystemExit(
        subprocess.call(
            ["npm.cmd", "run", "dev", "--", "--hostname", "127.0.0.1", "--port", "3001"]
        )
    )
else:
    raise SystemExit("Expected api, target or worker")

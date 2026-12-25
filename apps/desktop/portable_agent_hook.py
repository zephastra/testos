"""Portable entry point. The project directory is never added to sys.path."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "modules"))
from testos_cli.agent_hook import main  # noqa: E402

main()

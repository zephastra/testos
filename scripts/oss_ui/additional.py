import sys
from pathlib import Path

from compare import trial

if __name__ == "__main__" and __debug__:
    directory = Path(sys.argv[1]).resolve()
    directory.mkdir()
    previous = Path(sys.argv[2]).resolve() if len(sys.argv) > 2 else None
    for name in ("dashboard", "catalog"):
        trial(
            directory.parent,
            directory,
            name,
            previous,
            host=Path(__file__).with_name("additional_host.py"),
        )

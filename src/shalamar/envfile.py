"""Read the project's .env file into the environment, on any operating system.

Values already set in the environment win, and a blank value (WHATSAPP_TOKEN=) is treated as
not set, so the code's defaults apply. Imported first by the programs that run the service and
by the staff tools; the tests and the clinical report do not read it, so they never touch the
real database.
"""

import os
import sys
from pathlib import Path

ENV_FILE = Path(__file__).resolve().parents[2] / ".env"  # the project folder (paths.ROOT)


def _testing() -> bool:
    """Never under the tests: .env holds the real WhatsApp token and database, and a test must
    not send real messages or touch real records."""
    main = Path(sys.argv[0]).resolve() if sys.argv and sys.argv[0] else None
    return "pytest" in sys.modules or bool(main and "tests" in main.parts)


def load(path: Path = ENV_FILE) -> None:
    if _testing() or not path.is_file():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key, value = key.strip().removeprefix("export ").strip(), value.strip().strip('"').strip("'")
        if key and value and key not in os.environ:
            os.environ[key] = value


load()

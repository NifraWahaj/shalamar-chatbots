"""
Write the staff API's contract to frontend/, from which the front end generates its TypeScript types
(npm run api:types):

    frontend/openapi.json          the staff API (src/shalamar/api_v2.py, src/shalamar/api_models.py),
                                   with each chatbot's own routes and shapes as the staff pages' server
                                   mounts them (the paediatric chatbot's: bots/paediatrics/src/shalamar_paediatrics/staff/api.py)

    python3 tools/export_openapi.py           write them
    python3 tools/export_openapi.py --check   fail if it is out of date (make check runs this)

The servers do not publish the schemas themselves: they would only tell a stranger what to try.
Run this after changing an endpoint or a model, then `npm run api:types` in frontend/.
"""

import argparse
import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

from fastapi.openapi.utils import get_openapi

from shalamar import api_v2, web
from shalamar.store import PlatformStore

# file -> (title, version, the module whose address and description it holds)
CONTRACTS = {
    ROOT / "frontend" / "openapi.json": ("Shalamar paediatric triage: staff API", "0.1.1", api_v2),
}


def schema(title: str, version: str, module) -> str:
    """Every route the staff pages' server has under the module's address, the chatbots' included,
    and the shapes they use: the server is built on an empty database, with the chatbots CHATBOTS
    lists (the app's: shalamar_paediatrics.bot), to read them."""
    with tempfile.TemporaryDirectory() as tmp:
        app = web.create_app(PlatformStore(Path(tmp) / "contract.db"))
        whole = get_openapi(title=title, version=version, routes=app.routes)
    paths = {k: v for k, v in whole["paths"].items() if k.startswith(module.PREFIX + "/")}
    shapes = whole.get("components", {}).get("schemas", {})
    used: set[str] = set()
    waiting: list[object] = [paths]
    while waiting:
        node = waiting.pop()
        if isinstance(node, dict):
            ref = node.get("$ref", "")
            if isinstance(ref, str) and ref.startswith("#/components/schemas/"):
                name = ref.rsplit("/", 1)[1]
                if name not in used:
                    used.add(name)
                    waiting.append(shapes[name])
            waiting.extend(node.values())
        elif isinstance(node, list):
            waiting.extend(node)
    spec = {
        **whole,
        "info": {"title": title, "version": version, "description": (module.__doc__ or "").strip()},
        "paths": paths,
        "components": {"schemas": {k: v for k, v in shapes.items() if k in used}},
    }
    return json.dumps(spec, indent=2, sort_keys=True, ensure_ascii=False) + "\n"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.strip().splitlines()[0])
    ap.add_argument("--check", action="store_true", help="fail if a contract in frontend/ is out of date")
    args = ap.parse_args()
    stale = 0
    for out, (title, version, module) in CONTRACTS.items():
        text = schema(title, version, module)
        name = out.relative_to(ROOT)
        if args.check:
            if not out.exists() or out.read_text(encoding="utf-8") != text:
                print(f"{name} is out of date: run python3 tools/export_openapi.py")
                stale += 1
            else:
                print(f"{name} is up to date")
            continue
        out.parent.mkdir(exist_ok=True)
        out.write_text(text, encoding="utf-8")
        print(f"wrote {name}")
    return 1 if stale else 0


if __name__ == "__main__":
    sys.exit(main())

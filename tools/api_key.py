"""
The key Shalamar's own system uses to fetch a child's code (bots/paediatrics/src/shalamar_paediatrics/staff/integration_api.py).

    uv run python tools/api_key.py new "Shalamar IT"   make one; it is shown once, here, only
    uv run python tools/api_key.py list                what exists, and what has been switched off
    uv run python tools/api_key.py off <id>            switch one off, at once

Only a hash of the key is stored, so a key that is lost cannot be read back - make a new one
and switch the old one off. Replacing a key is two commands and takes effect immediately:

    uv run python tools/api_key.py new "Shalamar IT (Nov)"
    uv run python tools/api_key.py off <the old id>

A key can be made and tested here without involving Shalamar. Their IT only receives one when
they are ready to connect, and it should be sent the way they send credentials, not by email.
"""

from __future__ import annotations

import argparse
import sys

from shalamar import api_key, settings
from shalamar.store import PlatformStore


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="command", required=True)
    made = sub.add_parser("new", help="make a key, shown once")
    made.add_argument("name", help='whose key it is, for the Audit Log (for example "Shalamar IT")')
    sub.add_parser("list", help="every key ever made; never the keys themselves")
    off = sub.add_parser("off", help="switch a key off")
    off.add_argument("id", help="the key's id, from `list`")
    args = ap.parse_args(argv)

    store = PlatformStore(settings.get().triage_db)

    if args.command == "new":
        key, key_id = api_key.make(store, args.name, by="a command")
        print(f"\nKey for {args.name}:\n\n    {key}\n")
        print("This is the only time it is shown. Store it where Shalamar's IT will read it,")
        print("and send it the way they send credentials.")
        print(f"\nIts id, for switching it off later: {key_id}")
        print(f"\nThey send it as the {api_key.HEADER} header:")
        print(
            f'\n    curl -X POST -H "{api_key.HEADER}: {key}" https://<address>/api/integration/v1/children/<MR>/code\n'
        )
        return 0

    if args.command == "off":
        if api_key.revoke(store, args.id, by="a command"):
            print(f"{args.id} is switched off. Any request using it now gets 401.")
            return 0
        sys.exit(f"no live key with id {args.id} (see `list`)")

    keys = store.api_keys()
    if not keys:
        print('No keys yet. Make one with: uv run python tools/api_key.py new "Shalamar IT"')
        return 0
    print(f"{'id':34}  {'name':24}  {'made':20}  {'last used':20}  state")
    for k in keys:
        state = "off" if k["revoked_at"] else "live"
        print(f"{k['id']:34}  {k['name'][:24]:24}  {k['created_at']:20}  {(k['last_used_at'] or '-'):20}  {state}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""
Manage staff accounts from the terminal. The first admin is created here -
the system never ships with a default password - and everything after can
be done on the Staff page.

    python3 tools/staff.py add <username> "<Full name>" system_admin --programmes paediatrics
    python3 tools/staff.py list
    python3 tools/staff.py password <username>
    python3 tools/staff.py disable <username>

Roles (config/access.yaml): system_admin (manages staff accounts), programme_lead, doctor,
registration_officer, viewer. Several can be given, comma-separated.
"""

import argparse
import getpass

from shalamar import envfile  # noqa: F401 - reads .env on any OS, before anything below

# isort: split
from shalamar import accounts, auth, permissions, programmes, roles
from shalamar.store import PlatformStore

TERMINAL = {"id": "", "username": "terminal", "name": "terminal"}


def ask_password() -> str:
    while True:
        first = getpass.getpass("  Password: ")
        problem = auth.password_problem(first)
        if problem:
            print(f"  {problem}")
            continue
        if getpass.getpass("  Again: ") != first:
            print("  Those did not match.")
            continue
        return first


def _live():
    """The set in use: as saved on Roles and permissions, or the agreed file."""
    with PlatformStore() as store:
        permissions.bind(store)
        try:
            return permissions.policy()
        finally:
            permissions.unbind()


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("add", help="create an account")
    a.add_argument("username")
    a.add_argument("name")
    live = _live()
    a.add_argument("roles", help="one or more of " + ", ".join(live.roles) + ", comma-separated")
    a.add_argument(
        "--job-title", default="", choices=[""] + [j.id for j in live.job_titles], help="who they are; gives no access"
    )
    a.add_argument(
        "--programmes",
        required=True,
        help="the programmes they work in, comma-separated: " + ", ".join(programmes.known()),
    )
    sub.add_parser("list", help="show accounts")
    for name in ("password", "disable", "enable"):
        p = sub.add_parser(name)
        p.add_argument("username")
    args = ap.parse_args()
    store = PlatformStore()

    if args.cmd == "list":
        rows = store.staff_list()
        if not rows:
            print("  No accounts yet.")
        for s in rows:
            print(
                f"  {s['username']:16} {s['name']:24} {s['role']:24} {roles.describe(s.get('job_title', ''))['job_title_short']:13} "
                f"{'active' if s['active'] else 'disabled':9} last sign-in {s['last_login'] or '-'}"
            )
        return

    if args.cmd == "add":
        chosen = args.roles.split(",")
        out = accounts.create(
            store,
            TERMINAL,
            args.username,
            args.name,
            chosen,
            ask_password(),
            job_title=args.job_title,
            works_in=args.programmes.split(","),
        )
        print(f"  {out['error']}" if "error" in out else f"  Created {args.username} ({args.roles}).")
        return

    staff = store.staff_by_username(args.username)
    if staff is None:
        print(f"  No account called {args.username}.")
        return
    admin_self = {**TERMINAL, "id": "terminal"}
    if args.cmd == "password":
        out = accounts.change(store, admin_self, staff["id"], password=ask_password())
    else:
        out = accounts.change(store, admin_self, staff["id"], active=(args.cmd == "enable"))
    print(f"  {out['error']}" if "error" in out else "  Done.")


if __name__ == "__main__":
    main()

"""Command line: python -m flood_logistics <command>"""

import argparse
import getpass
import json
import os
import secrets
import sys

from flood_logistics.application.service import Service, utc_now
from flood_logistics.domain.errors import DomainError
from flood_logistics.domain.roles import Role
from flood_logistics.infrastructure import audit, backup, users
from flood_logistics.infrastructure.database import Database


def main() -> int:
    parser = argparse.ArgumentParser(prog="flood_logistics")
    parser.add_argument("--database", default=os.environ.get("FLOOD_DATABASE", "flood.sqlite3"),
                        help="SQLite path or postgresql:// address")
    commands = parser.add_subparsers(dest="command", required=True)
    serve = commands.add_parser("serve", help="Start the server")
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", type=int, default=8080)
    serve.add_argument("--local-demo", action="store_true", help="Allow login over plain HTTP, on this computer only")
    commands.add_parser("seed-demo", help="Fill an empty database with synthetic data")
    user = commands.add_parser("user-save", help="Create a user or replace their roles and password")
    user.add_argument("username")
    user.add_argument("roles", nargs="+", choices=[r.value for r in Role])
    off = commands.add_parser("user-deactivate")
    off.add_argument("username")
    save = commands.add_parser("backup")
    save.add_argument("folder")
    load = commands.add_parser("restore", help="Stop the server first")
    load.add_argument("file")
    commands.add_parser("verify-audit")
    args = parser.parse_args()
    who = f"cli:{getpass.getuser()}"
    try:
        if args.command == "serve":
            import uvicorn
            from flood_logistics.api.app import from_environment
            if args.local_demo:
                if args.host not in ("127.0.0.1", "localhost"):
                    parser.error("--local-demo only works on 127.0.0.1")
                os.environ["FLOOD_INSECURE_COOKIE"] = "yes"
            os.environ["FLOOD_DATABASE"] = args.database
            uvicorn.run(from_environment(), host=args.host, port=args.port)
            return 0
        if args.command == "restore":
            print(json.dumps(backup.restore(args.file, args.database, utc_now()), indent=2))
            return 0
        # A mistyped path must not pass for an empty but healthy database.
        db = Database(args.database, must_exist=args.command in ("backup", "verify-audit", "user-deactivate"))
        if args.command == "seed-demo":
            from flood_logistics.synthetic import USERS, seed_demo
            password = secrets.token_urlsafe(9)
            seed_demo(Service(db), password)
            print(f"Synthetic data loaded. Password for every demo user: {password}")
            print("Users:", ", ".join(f"{u} ({'/'.join(r.value for r in rs)})" for u, rs in USERS.items()))
        elif args.command == "user-save":
            users.save_user(db, utc_now(), who, args.username, [Role(r) for r in args.roles], getpass.getpass("Password: "))
            print("Saved.")
        elif args.command == "user-deactivate":
            users.deactivate_user(db, utc_now(), who, args.username)
            print("Deactivated.")
        elif args.command == "backup":
            print(json.dumps(backup.back_up(db, args.folder, utc_now()), indent=2))
        elif args.command == "verify-audit":
            with db.reading() as tx:
                result = audit.verify(tx)
            print(json.dumps(result, indent=2, ensure_ascii=False))
            return 0 if result["valid"] else 1
        return 0
    except DomainError as error:
        print(f"{error.code}: {error.message}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())

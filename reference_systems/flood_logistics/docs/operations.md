# Installation and operation

This is for the person who looks after the server in a small organization. It assumes one Linux server and basic use of a terminal. Run commands from the application folder, `reference_systems/flood_logistics`, unless a step says otherwise.

This version accepts invented data only, and no setting changes that. Usernames must start with `demo-`. Allowing real data takes a code change, after every [gate](05-threat-model.md#gates-before-real-data) is met.

The application, backup, encryption and PostgreSQL commands below were run on Linux, with SQLite and PostgreSQL 16, on 25 December 2026, using test paths and ports. The `sudo`, `systemctl` and `git` commands were not run, nor was anything marked **not tested**.

## Installing

You need Python 3.11 or newer. In this example the code is in `/srv/flood/app`, the data in `/srv/flood/data`, and both belong to a system account called `flood`. **Not tested** as a whole; the individual Python steps were.

```sh
sudo useradd --system --create-home --home-dir /srv/flood flood
sudo -u flood git clone https://github.com/Kaisen2350/FDE-Workbench.git /srv/flood/app
sudo -u flood python3 -m venv /srv/flood/venv
sudo -u flood /srv/flood/venv/bin/pip install -r /srv/flood/app/reference_systems/flood_logistics/requirements.txt
sudo -u flood mkdir -m 700 /srv/flood/data
```

Put the settings in `/srv/flood/settings`, readable only by `flood`:

```sh
FLOOD_DATABASE=/srv/flood/data/flood.sqlite3
```

**Always give the full path of the database.** If the path is wrong, `serve`, `user-save` and `seed-demo` create a new empty database there without a warning. `backup`, `verify-audit` and `user-deactivate` stop with an error instead.

To start the server with the computer, create `/etc/systemd/system/flood.service`. The file's syntax was checked, but the service was **not tested**.

```ini
[Unit]
Description=Flood logistics
After=network.target

[Service]
User=flood
WorkingDirectory=/srv/flood/app/reference_systems/flood_logistics
EnvironmentFile=/srv/flood/settings
ExecStart=/srv/flood/venv/bin/python -m flood_logistics serve
Restart=on-failure
UMask=0077

[Install]
WantedBy=multi-user.target
```

The program creates the database readable only by its own account. `UMask=0077` does the same for every other file. Then run `sudo systemctl enable --now flood`.

For the other commands in this document, open a session as that account:

```sh
sudo -u flood -s
cd /srv/flood/app/reference_systems/flood_logistics
. /srv/flood/venv/bin/activate
export FLOOD_DATABASE=/srv/flood/data/flood.sqlite3
umask 077
```

## HTTPS

Phones need HTTPS. Without it the browser turns off offline mode, and login does not hold because the session cookie is sent only over HTTPS. `--local-demo` is an exception for a demonstration on one computer.

The application listens on `127.0.0.1:8080`, so only the server itself can reach it. A reverse proxy receives the HTTPS connections. With [Caddy](https://caddyserver.com/), a domain that points to the server, and ports 80 and 443 open, this `Caddyfile` is enough. Caddy obtains the certificate itself. On 26 December 2026 login, offline saving and later sending worked behind Caddy 2.8.4 on one computer, with a local certificate. A public domain and its certificate are **not tested**.

```
flood.example.org {
    reverse_proxy 127.0.0.1:8080
}
```

The application locks an account after five wrong passwords, but does not limit attempts per address. Before opening it to the internet, limit requests to `/api/login` at the proxy or the firewall.

`GET /api/health` answers `{"ok": true}` when the server can read its database.

## Settings

| Variable | Default | Meaning |
|---|---|---|
| `FLOOD_DATABASE` | `flood.sqlite3` in the current folder | SQLite path, or a `postgresql://` address. The `--database` option, written before the command, replaces it |
| `FLOOD_SITE_CHECK_HOURS` | `12` | How long a site check is valid for dispatch |
| `FLOOD_ROUTE_REPORT_HOURS` | `6` | How long a route report counts as recent |
| `FLOOD_REQUIRE_TWO_PEOPLE` | `yes` | `no` lets one person do both halves of any step that needs two. Leave it at `yes` |
| `FLOOD_INSECURE_COOKIE` | `no` | `yes` sends the session cookie without HTTPS. `--local-demo` sets it. Never use it on a real server |

`serve` also accepts `--host` and `--port`. The hours are assumptions that an operator should decide. Restart the server after a change.

## Users and roles

```sh
python -m flood_logistics user-save demo-deposito2 WAREHOUSE
python -m flood_logistics user-deactivate demo-deposito2
```

`user-save` asks for the password once, without showing it, so type carefully. It needs at least 10 characters. Running it again for the same username **replaces both the roles and the password**, ends the person's sessions and reactivates a deactivated account. Users cannot change their own password. Usernames appear in the permanent audit log, so agree with the staff on what to use.

| Role | Main tasks |
|---|---|
| `INTAKE` | Registers requests |
| `VERIFIER` | Verifies requests and deliveries, records municipal authorization |
| `WAREHOUSE` | Receives and counts stock, accounts for returned or lost goods |
| `COORDINATOR` | Proposes allocations, plans dispatches, follows up exceptions |
| `APPROVER` | Authorizes allocations and dispatches |
| `FIELD` | Reports departures, site checks, routes and deliveries |
| `AUDITOR` | Reads everything except route reports, exports the report and the audit log |
| `ADMIN` | Creates organizations, items, sites and vehicles. Accounts are managed only with the commands above |

The program refuses to combine `ADMIN` with another role. It allows every other combination, so avoid these yourself:

- `COORDINATOR` with `APPROVER`. The program stops people from approving their own proposal, but two such people can approve each other's by habit.
- `FIELD` with `VERIFIER`, for the same reason with deliveries.
- `WAREHOUSE` with `FIELD`, `VERIFIER` or `APPROVER`. One person would handle the goods and also confirm where they went.
- `INTAKE` with `VERIFIER`. Nobody can verify a request they registered, but two such people can verify each other's.
- `AUDITOR` with any other role.

Give each person one account. One person with two accounts defeats every two-person rule. Whoever can run commands on the server can create any account, so the auditor should be someone else.

## Backups with SQLite

```sh
python -m flood_logistics backup /srv/flood/data/backups
```

This works while the server runs. It checks the copy and writes two files, `flood-<date>.sqlite3` and `flood-<date>.json`. **Keep them together**, because a restore needs both. Do not copy the live database file by hand: recent changes may be in a second file beside it.

To run it every night at 02:15, add this line with `crontab -e` as `flood` (the schedule itself was **not tested**):

```
15 2 * * * cd /srv/flood/app/reference_systems/flood_logistics && FLOOD_DATABASE=/srv/flood/data/flood.sqlite3 /srv/flood/venv/bin/python -m flood_logistics backup /srv/flood/data/backups
```

Old backups are never deleted automatically, so watch the free space.

Backups are not encrypted, and they contain site locations, routes and password hashes. Encrypt them before they leave the server. This command asks for a passphrase:

```sh
tar -C /srv/flood/data -cz backups | gpg --symmetric --cipher-algo AES256 --output backups.tar.gz.gpg
```

Copy the encrypted file every day to a computer or disk in another building. Keep the passphrase somewhere else, where two people can find it. To open the file:

```sh
gpg --decrypt backups.tar.gz.gpg | tar -xz
```

## Restoring

Rehearse this before the system is used and after each update, on another computer or a new path. A rehearsal does not touch the live database:

```sh
python -m flood_logistics --database /tmp/rehearsal.sqlite3 restore /srv/flood/data/backups/flood-<date>.sqlite3
python -m flood_logistics --database /tmp/rehearsal.sqlite3 verify-audit
```

Check that `valid` is `true` and that `entries` and `head_hash` match those in the backup's `.json` file. Start a server on the copy with `--local-demo --port 8090`, look for a recent request, write down how long everything took, and delete the copy.

For a real restore:

1. Stop the server: `sudo systemctl stop flood`.
2. Run the same `restore` command without `--database`. The replaced database is kept beside the new one, with `.before-` and the date in its name.
3. The restore ends all sessions, so everyone has to log in again.
4. Run `verify-audit`. Then repeat every account change made since the backup. Deactivated people are active again, and old passwords work again.
5. Start the server. Ask everyone what they entered after the time of the backup, and compare it with their phones. Phones do not send again what they already show as sent.

## PostgreSQL

SQLite is enough for one server and one organization, and is simpler. To use PostgreSQL, install the driver with `pip install "psycopg[binary]"`, create an empty database, and set:

```sh
FLOOD_DATABASE=postgresql://flood:password@127.0.0.1:5432/flood
```

The application's `backup` and `restore` commands do not work with PostgreSQL. Use its own tools, of the same version as the server or newer:

```sh
pg_dump --format=custom --file=flood.dump "$FLOOD_DATABASE"
createdb --host=127.0.0.1 --username=postgres flood_rehearsal
pg_restore --exit-on-error --no-owner --dbname=postgresql://postgres@127.0.0.1:5432/flood_rehearsal flood.dump
python -m flood_logistics --database postgresql://postgres@127.0.0.1:5432/flood_rehearsal verify-audit
```

`pg_dump` does not check the audit log, so always run `verify-audit` on the restored copy. For a real restore, stop the server, restore into a new empty database, change `FLOOD_DATABASE` to it, and follow steps 4 and 5 above. End old sessions with `DELETE FROM sessions` in `psql`. Encrypt and copy the dump as you would a SQLite backup.

## Checking the audit log

```sh
python -m flood_logistics verify-audit
```

It answers with `valid`, the number of `entries` and the `head_hash`, which is the hash of the latest entry. If something was altered, `valid` is `false`, `problem` says what, and the command ends with an error code.

This check alone is not enough. Someone who controls the database can rewrite the whole log or put back an old copy, and the result is still valid. The defence is to keep earlier hashes where that person cannot change them.

1. Every week the auditor downloads the report. `report.json` contains `head_hash` and `entries`. The auditor keeps it outside the server, for example on paper.
2. At the next check, `verify-audit` must be valid, and the earlier hash must still be in the log at the same position:

   ```sh
   python -c "import sqlite3, sys; print(sqlite3.connect(sys.argv[1]).execute('SELECT seq, at FROM audit_log WHERE entry_hash = ?', (sys.argv[2],)).fetchone())" "$FLOOD_DATABASE" EARLIER_HASH
   ```

   With PostgreSQL: `psql "$FLOOD_DATABASE" -c "SELECT seq, at FROM audit_log WHERE entry_hash = 'EARLIER_HASH'"`.

The first number must equal the earlier `entries`. `None`, or no rows, means that the history before that date was replaced. The auditor can do the same without access to the server by searching for the hash in `audit_log.jsonl` inside a newly downloaded report.

If a check fails, stop the server, keep a copy of the database as it is, and compare it with the backups before changing anything. The check also fails when an account or role was changed directly in the database.

## When a phone is lost

1. Run `user-save` for that person with the **same username**, the same roles and a new password. This ends their sessions at once. Use `user-deactivate` instead if the person will not continue.
2. Ask what they had entered but not sent. Those entries exist only on the lost phone. Enter them again from paper or memory.
3. Assume that whoever has the phone can read the last data it received: the location of sites, and the requests, dispatches and routes that person could see. Warn the coordinator, who decides whether to change routes or times.
4. Write down what happened and when. If personal data may be involved, ask the lawyer.

If the phone is found, the same username can log in with the new password and send what was waiting. The server refuses entries sent under a different username.

Before handing out phones, set a screen lock on each one and confirm that its storage is encrypted.

## Updating

1. Ask everyone to send what is waiting on their phones.
2. Stop the server and make a backup. Note the current version with `git rev-parse HEAD`.
3. Run `git pull` and `pip install -r requirements.txt`.
4. Restore the backup to a rehearsal path with the new version, run `verify-audit`, and open it with `serve --local-demo --port 8090`.
5. Start the server and check `/api/health`.

The application has no tool for converting an old database to a new format, so step 4 matters. To go back, return to the noted version with `git checkout` and restore the backup. The update steps were **not tested**, because there is only one version so far.

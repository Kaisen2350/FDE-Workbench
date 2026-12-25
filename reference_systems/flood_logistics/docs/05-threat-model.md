# 5. Threat model

This describes the server code as of 25 December 2026. The phone interface was still being built, so statements about the phone come from the [offline contract](architecture/OFFLINE_SYNC_CONTRACT.md) and must be checked again when it is finished. Who might attack, and how, is an assumption. No operator has reviewed it.

## What needs protecting

The goods, and a true account of where they went. Shelter locations, routes and departure times, which could help someone rob a truck or find displaced people. Requests and delivery reports, which must not be lost or silently changed. Any personal data written by mistake.

## Who could cause harm

- **Insiders** with a valid account, alone or in agreement.
- **Whoever holds a lost or shared phone.**
- **Whoever has the database file or a backup**, including the person who runs the server. They can read everything and change it outside the application.
- **Outsiders** who reach the login page or a user's browser.
- **Honest people** working tired, with old information or a wrong phone clock.

## Threats

Tests are in `tests/`. "None" means the code gives no protection.

| Threat | What the code does today | What remains open |
|---|---|---|
| One person diverts goods | Proposer and authorizer, planner and authorizer, and reporter and verifier of a delivery must be different users (`test_two_people_are_required`). Goods not delivered must be accounted for, and stock corrections open an exception (`test_stock_count_difference_is_recorded`) | One verifier can create a request and verify it. One warehouse user can enter stock, correct it, or declare goods lost. One person with two accounts passes every check. `FLOOD_REQUIRE_TWO_PEOPLE=no` turns the rule off |
| Several people agree to divert goods | None beyond a record of who did what | Physical counts and calls to sites by someone outside the operation |
| False delivery report | A delivery counts only after another user verifies it with evidence (`test_09_missing_delivery_evidence`) | Evidence is a written reference. The system never sees the receipt. The verifier can add that reference personally |
| Altered records | Each audit entry includes the hash of the one before. `verify-audit` detects edited records, stock movements and log entries (`test_audit_detects_changes_made_outside_the_application`) | See "Limit of the hash chain" below |
| Shelter locations and routes exposed | Login is required (`test_nothing_is_readable_without_logging_in`). Field operators receive only their own dispatches and routes. Exports have no route or location columns (`report.py`) | Every logged-in user, of any role, receives all site locations. Free-text reasons in exports may mention a place. Nobody can tell later who read what |
| Personal data in free text | Refuses mobile numbers, e-mail addresses and the usual ID formats, and does not log the text (`test_personal_data_is_refused_and_not_logged`). Unknown fields are refused | **Names cannot be detected.** Landlines, six-digit or eight-digit numbers and IDs written with spaces are accepted. Identifiers such as a site code are not checked |
| Data on a lost or shared phone | Changing the password or deactivating the user ends their sessions on the server (`users.py`) | The last copy of the data and the unsent entries are on the phone without encryption by the application. Unsent entries stay after logout. There is no remote erase. The phone's own lock and encryption are the only protection |
| Session theft | Random token. The server stores only its hash. The cookie is closed to scripts and sent only over HTTPS. Sessions last 12 hours (`test_login_session_and_lockout`). A content policy limits foreign scripts | A stolen cookie works from any device until it expires. There is no second factor |
| Password guessing | At least 10 characters, stored with scrypt. Five failures lock the account for 15 minutes | No limit per address, no check for common passwords. Users cannot change their own password |
| Lockout used to block someone | A session already open keeps working | Anyone who knows a username can keep that person from logging in. Many login attempts can also slow the server, because each holds the database's only write turn. Limit login attempts at the proxy |
| Requests from another website | Every change needs a header that other sites cannot add, and the cookie is `SameSite=Strict` (`test_login_session_and_lockout`) | An outdated browser may not enforce this |
| CSV formulas and unclear numbers | Exported cells that could run as formulas are neutralized. `1.500` and `1,500` are refused (`test_csv_requests_and_formula_cells`, `test_examples.py`) | A clear but wrong number is accepted. `audit_log.jsonl` is exported unmodified, so do not open it in a spreadsheet |
| Old or false site and route reports | Dispatch needs a site check from the last 12 hours. Uncertain routes need a named person's acceptance, and reported closures block (`test_relocated_site_needs_a_fresh_check_and_new_authorization`, `test_10_conflicting_route_reports`) | One person can make a false site check or municipal record. The source is free text, so anyone who types the same source name replaces that source's earlier report, including a closure |
| Sync conflicts | Both versions are kept and a person decides (`tests/test_sync.py`) | An entry on a phone that is lost before sending is gone |
| Wrong device clock | A future time is cut to the server's time and flagged in the audit log (`test_device_clock_ahead_cannot_make_a_check_look_fresh`) | A clock that runs behind is not detected. A clock that runs ahead can make an old check look new |
| Loss of the server or backups | `backup` checks each copy, and `restore` keeps the replaced database (`test_backup_and_restore`) | Nothing runs or copies backups automatically. Work since the last backup is lost, and phones do not resend what they show as sent |
| Backups read by others | The SQLite copy is readable only by the account that made it | **Backups and the live database are not encrypted.** They hold all the data and the password hashes. The live file gets the system's default permissions, which often let other accounts on the server read it. A restore also brings back old accounts, passwords and unexpired sessions |
| Real data in the public repository | `.gitignore` covers `*.sqlite3` files. The prototype labels new records synthetic | The label does not stop anyone from typing real data. Report files, database dumps, backup manifests and `flood.sqlite3.before-*` files are not ignored by Git |

## Limit of the hash chain

The chain shows some changes. It prevents none. `verify-audit` still answers "valid" when someone with the database:

- rewrites the whole chain with new hashes;
- puts an older copy of the database in place;
- removes the newest entries, if they are refusals, logins or account changes;
- changes accounts, roles or passwords, or the state and version columns stored beside each record.

Looking up a hash that was kept somewhere else reveals the first three, but only for entries up to the moment that hash was taken. Nothing reveals the last. [Operations](operations.md#checking-the-audit-log) explains how. An auditor outside the server's administration should keep those hashes.

## Data protection

**This section requires review by a Paraguayan lawyer before any real personal data is collected.** It gives no legal conclusion.

The prototype records requests per site, and the receiver's role with an optional anonymous reference, not recipients' names. It does hold staff usernames with the time of each action. The audit log has no function for deleting data. Questions for the lawyer include which data may be kept, on what basis, for how long, where it may be hosted, how requests to correct or erase data fit with a permanent log, and what to do after a leak.

## Gates before real data

None of these has been met.

1. A named organization agrees to use the system and names who approves, dispatches and audits.
2. A Paraguayan lawyer has reviewed data protection, including hosting. `FLOOD_REAL_DATA_LEGALLY_REVIEWED` stays `no` until then.
3. The server uses HTTPS and limits login attempts. The finished phone interface has been checked against this document.
4. Every phone has a screen lock and encrypted storage, and people know what to do when one is lost.
5. Encrypted backups are kept in a second place, and a restore from there has been rehearsed.
6. The operator accepts the open points in the table in writing, or they are fixed.
7. Real data stays in the operator's private environment. It is never put in this repository.

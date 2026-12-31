# Backups

## What is backed up

Your places, trips, vehicles, train boards, bus tracker settings and the bus history. Fuel prices, road
events, signs, raw captures and job history are left out: the pollers refill them by themselves. A table
added in future is included automatically.

A backup is one `wa-<date>-<time>-v<version>.tar.gz` file in `WA_DATA_DIR/backups` (inside the container,
`/backups`). The latest `WA_BACKUP_KEEP` (default 14) are kept; older ones are deleted. Backups contain
your places, so treat them as private, and copy them somewhere other than this server (see Off-site, below).

## Taking one

- **In Settings (Backups tab):** press **Back up now**. Each backup has a **Download** button.
- **When you deploy:** `bash scripts/deploy.sh` backs up first, then builds or pulls, starts and checks. If
  the backup fails it stops without changing anything. Use `--skip-backup` only for a first install.
- **By hand:** `docker compose exec api python -m app.backup create` (and `list`).

If Settings says the backup folder is not writable, run `bash scripts/deploy.sh` once (it creates the
folder with the right owner), or: `mkdir -p /mnt/user/appdata/world-assistant/backups && chown 10001:10001 /mnt/user/appdata/world-assistant/backups`.

The first time you run the deploy script on a version that predates this feature, it takes a full
`pg_dump` of the database instead, once.

## Restoring

**From the Settings page** (Backups tab): press **Restore** beside a backup and type RESTORE. The updater
container does it within a minute: it saves a copy of the data as it is now, stops the worker, puts the backup back
(one transaction, all or nothing), starts the api and worker again and checks the api answers, ticking a checklist on
the page as it goes. Only a backup with this database's schema version can be restored this way; the button says
why when one cannot. If the restore fails nothing is changed and the worker is started again. **Delete** removes a
backup from the server. The same restore, by hand: `bash scripts/auto-deploy.sh --restore <file>`.

By command line:

Restoring replaces the contents of the backed-up tables with the backup, in one transaction: if anything
goes wrong nothing is changed. Use the same release the backup came from, so the database schema matches
(the restore refuses otherwise; `--force` overrides it if you know the tables are compatible).

    docker compose stop worker api
    docker compose run --rm api python -m app.backup list
    docker compose run --rm api python -m app.backup restore wa-20261021-071500-v0.2.0.tar.gz
    docker compose up -d

To restore a downloaded file, copy it into the `backups` folder first. For a brand-new server: start the
stack once so the migrations create the tables, then restore.

Rolling back a release that added a database migration: install the previous release, run the migrations
to its version by starting it on an empty database, then restore. The runbook has the steps.

## Off-site

The backups above sit on the same server as the data. The off-site overlay (`docker-compose.offsite.yml`, offered by
`scripts/setup.sh`) copies them, and the archive (Paperless-ngx's export, if you run it), to OneDrive every night and
to a PC's shared folder whenever that PC is switched on. Both copies are encrypted [restic](https://restic.net)
repositories, sent through [rclone](https://rclone.org); Microsoft and the PC only ever hold encrypted data.

- **When:** OneDrive at `WA_OFFSITE_AT` (default 02:30). The PC: the updater looks for it every 15 minutes and copies
  once it answers and the last copy is `WA_OFFSITE_PC_HOURS` (default 20) hours old, so an hour switched on is enough.
- **Kept:** 7 daily, 5 weekly, 24 monthly and 7 yearly snapshots, pruned on Sundays. On the 1st of each month 5% of
  the data is read back and checked.
- **Watching:** Admin → Modules → System → Backups shows each: its last copy, copying now, and the next run. Its list of backups has a
  **Held on** column (🖥️ this server, ☁️ OneDrive, 💻 the PC), and lists backups kept only off-site too. If OneDrive fails or has not run for two days, or the
  PC has had nothing for two weeks, admins get a notification.
- **A fresh one first:** World Assistant takes a backup before each off-site run when its newest is more than 20 hours old
  (otherwise it only takes one before an update).
- **World Assistant's backups:** only the newest goes, unpacked, as `world-assistant.tar`. restic keeps the history,
  and unpacked it can tell what is the same as the night before, so each night sends only what changed.
- **Paperless:** its exporter writes the documents and their details to `paperless/export` at most every six hours;
  that folder is what is copied.

### Setting it up

Run `scripts/setup.sh` and answer yes to **Add the off-site backup?**

1. **OneDrive.** On any computer with a browser, install rclone and run `rclone authorize "onedrive"`. Sign in with
   the Microsoft account whose OneDrive should hold the copy (on a Microsoft 365 Family plan, each person has their own
   1 TB). It prints a token in braces: paste all of it when setup asks. Setup checks it and finds the drive.
2. **The PC (optional).** Share a folder on the disk (Windows: the folder's Properties, Sharing), and give setup the
   PC's address, the share name, and an account that can write to it. Setup asks for that account's password with
   the other keys. A fixed address for the PC on your router helps.
3. **The restic password.** Setup makes `secrets/offsite_restic_password.txt`. **Copy it into your password
   manager now.** Without it neither copy can be read, and if the server is lost, so is the copy on it.

The OneDrive login can delete as well as write, so something on the server that is compromised could remove the
OneDrive copy. The PC copy, switched off most of the time, is the defence against that.

### Restoring from off-site

On any computer with restic and rclone (the same `rclone authorize` login for OneDrive):

    restic -r rclone:onedrive:WorldAssistantBackup snapshots
    restic -r rclone:onedrive:WorldAssistantBackup restore latest --target ./restored

For the PC, use the shared folder directly: `restic -r '\\PC\Backups\WorldAssistantBackup' restore latest --target ./restored`.
restic asks for the password. `restored/world-assistant.tar` is World Assistant's backup unpacked: `gzip` it,
copy it into the `backups` folder with a name like `wa-20261216-020000-v0.141.1.tar.gz` (the snapshot's `file=` tag
gives the original), and restore it as above. `restored/src/archive` is a Paperless export: put it in
`paperless/export` and run `docker compose exec paperless document_importer ../export` on a fresh Paperless.

## OpenBao is not in these backups

If you run the bundled OpenBao (docs/openbao.md), its data lives in `${WA_DATA_DIR}/openbao/raft` (`openbao/file` for a vault not yet upgraded) and is
encrypted with the unseal key. App backups do not include it, and secrets are deliberately never written into
them. Keep your secret files, or a copy of that folder together with the unseal key, somewhere safe.

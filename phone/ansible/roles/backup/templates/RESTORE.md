# Restoring Kit on your phone

Installed by ansible (phone/ansible roles/backup). The same steps are in
Sttark/sttark-claude-kit at `phone/ansible/roles/backup/templates/RESTORE.md`.

## What a backup is

One file per night, `kit-<UTC time>.db.age`: a consistent snapshot of
`{{ kit_database_path }}` (`sqlite3 .backup`, checked with
`PRAGMA integrity_check`), encrypted as it is to the age recipient, with no
tar around it. It holds the linked Macs and their keys, sign-ins, push
subscriptions and the records; each Mac's snapshot refills within seconds
of its next connection.

- On this box: `{{ backup_dir }}`, last {{ backup_keep_days }} days.
- Off the box: bucket `{{ backup_bucket }}` at `{{ backup_s3_endpoint }}`,
  last {{ backup_remote_keep_days }} days.

Made by `{{ kit_app_name }}-backup.timer` (`systemctl list-timers` shows the
next run; `journalctl -u {{ kit_app_name }}-backup` shows past ones).

## 1. Put the key on the box

The age identity is `VAULT_AGE_IDENTITY` in the Kit repo's GitHub
`production` environment, which nobody can read back, so it reaches the box
only through the `phone-backup-key` workflow:

```sh
gh workflow run phone-backup-key.yml -R Sttark/sttark-claude-kit -f action=install
```

It lands at `{{ backup_identity_path }}` (root only). If GitHub cannot run
it, the copy for emergencies is the secret `sttark-kit-age-identity` in
Google Secret Manager (project `frontier-account`).

## 2. Pick a backup

```sh
ls -lt {{ backup_dir }}/kit-*.db.age
```

Older than {{ backup_keep_days }} days, or the copies on the box are gone: fetch it from the bucket.

```sh
rclone --config {{ config_dir }}/rclone.conf lsf offsite:{{ backup_bucket }}
rclone --config {{ config_dir }}/rclone.conf copy offsite:{{ backup_bucket }}/FILE {{ backup_dir }}/
```

## 3. Decrypt it and swap it in

The plain copy goes beside the database, never in `/tmp`.

```sh
install -d -m 700 -o {{ kit_user }} -g {{ kit_user }} {{ kit_data_dir }}/restore
age -d -i {{ backup_identity_path }} {{ backup_dir }}/FILE > {{ kit_data_dir }}/restore/kit.db
chown {{ kit_user }}:{{ kit_user }} {{ kit_data_dir }}/restore/kit.db
systemctl stop {{ kit_app_name }}
mkdir {{ kit_data_dir }}/before-restore
mv {{ kit_database_path }} {{ kit_database_path }}-wal {{ kit_database_path }}-shm {{ kit_data_dir }}/before-restore/ 2>/dev/null
mv {{ kit_data_dir }}/restore/kit.db {{ kit_database_path }}
systemctl start {{ kit_app_name }}
curl -s http://127.0.0.1:{{ kit_port }}/healthz
```

Check the pages at {{ kit_origin }}, then remove the old copy:
`rm -rf {{ kit_data_dir }}/before-restore {{ kit_data_dir }}/restore`.

## 4. Take the key off again

```sh
gh workflow run phone-backup-key.yml -R Sttark/sttark-claude-kit -f action=remove
```

The key never stays on the box.

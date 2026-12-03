#!/bin/bash
# Installed by ansible (Sttark/sttark-claude-kit, phone/ansible roles/backup).
# Run nightly by {{ kit_app_name }}-backup.timer.
#
#   1. a consistent copy of {{ kit_database_path }} (sqlite3 .backup), checked
#   2. encrypted as it is to the age RECIPIENT (a public key; the matching
#      identity is never on this box): kit-<UTC time>.db.age
#   3. keep {{ backup_keep_days }} days of those files in {{ backup_dir }}
#   4. copy them OFF the box to the {{ backup_bucket }} bucket and keep
#      {{ backup_remote_keep_days }} days there; fail if tonight's did not land
#
# Restore: {{ backup_dir }}/RESTORE.md
set -euo pipefail
umask 077

db='{{ kit_database_path }}'
dir='{{ backup_dir }}'
remote='offsite:{{ backup_bucket }}'
rclone=(rclone --config '{{ config_dir }}/rclone.conf')
stamp=$(date -u +%Y%m%dT%H%M%SZ)
name="kit-$stamp.db.age"
pattern='kit-[0-9]*.db.age'

# Before the Kit's first start there is no database. Not an error, and not a
# success either: .last-offsite-ok is left alone.
if [ ! -f "$db" ]; then
  echo "no database at $db yet; nothing to back up"
  exit 0
fi

# Staged as the kit user, beside the database, never in /tmp: opening a WAL
# database can create its -wal and -shm files, and made by root those would
# lock the Kit out of its own database. .backup uses SQLite's online backup
# API: a consistent snapshot while the Kit writes, which a plain copy of a
# WAL database is not.
stage=$(runuser -u '{{ kit_user }}' -- mktemp -d '{{ kit_data_dir }}/.backup-XXXXXX')
partial="$dir/.partial-$name"
trap 'rm -rf "$stage" "$partial"' EXIT

runuser -u '{{ kit_user }}' -- sqlite3 "$db" ".backup '$stage/kit.db'"
check=$(runuser -u '{{ kit_user }}' -- sqlite3 "$stage/kit.db" 'PRAGMA integrity_check;')
if [ "$check" != ok ]; then
  echo "$db snapshot failed integrity_check: $check" >&2
  exit 1
fi

# Written under a dot-name first, so a run that dies half way never leaves
# something that looks like a finished backup.
age -r '{{ vault_age_recipient }}' < "$stage/kit.db" > "$partial"
mv "$partial" "$dir/$name"

# copy, not sync: it uploads every local backup the bucket lacks, so a night
# whose upload failed is caught up the next night, and pruning the local
# copies never deletes a remote one.
"${rclone[@]}" copy "$dir" "$remote" --include "$pattern"

# Prove tonight's file is in the bucket, not only that rclone exited 0.
if ! "${rclone[@]}" lsf "$remote" --include "$name" | grep -qxF "$name"; then
  echo "$name is not in $remote after the upload" >&2
  exit 1
fi

# Retention, only now that the upload is proven: while uploads keep failing,
# nothing that never reached the bucket is deleted here. The key on this box
# can also delete in its bucket (Linode keys are read-only or read-write,
# nothing between), so the bucket protects against losing the box, not
# against someone holding root on it.
find "$dir" -maxdepth 1 -name "$pattern" -mtime +{{ backup_keep_days }} -delete
"${rclone[@]}" delete "$remote" --include "$pattern" --min-age {{ backup_remote_keep_days }}d

date -u +%Y-%m-%dT%H:%M:%SZ > "$dir/.last-offsite-ok"
echo "backed up $name ($(stat -c %s "$dir/$name") bytes) to $remote"

#!/bin/bash
# Installed by ansible (Sttark/sttark-claude-kit, phone/ansible roles/kit).
# Owned by root: the {{ kit_user }} user runs it and cannot change it.
#
# The forced command of every key in the {{ kit_user }} user's authorized_keys
# (kit_deploy_keys): whatever such a key asks for, this runs, as
# {{ kit_user }}. Sttark/sttark-claude-kit's .github/workflows/phone-deploy.yml
# calls it:
#
#   tar -czf - app env | ssh {{ kit_user }}@<this box> "deploy <commit sha>"
#
#   app/  the deploy pack: server.mjs, dist/, package.json and the
#         production node_modules; it starts with `node server.mjs`
#   env   VAULT_<NAME>=<value> lines, from that repo's production secrets
#
# 1. unpack app/ to releases/<sha>, refused unless it was built for the
#    root (an empty BASE_PATH in dist/kit-build.json): its nginx site,
#    {{ kit_domain }}, passes every path to it as it came
# 2. write the env file (mode 600): this box's NODE_ENV, HOST, PORT, KIT_DB
#    and APP_ORIGIN ({{ kit_origin }}) first, then the VAULT_* lines. Any
#    other line is refused, so the server always listens where nginx sends
#    it, knows the address people reach it at, and keeps its database where
#    the nightly backup reads it.
# 3. move the current link and restart {{ kit_app_name }} (the one sudo rule
#    the {{ kit_user }} user has)
# 4. wait for GET /healthz to answer 200
# 5. when it does not: the last release and its env file back, restart,
#    check it under the path it was built for, fail
# 6. keep the last {{ kit_keep_releases }} releases
#
# It never prints a secret: line numbers and names only.
set -euo pipefail
umask 077

base='{{ kit_dir }}'
releases="$base/releases"
unit='{{ kit_app_name }}'
keep={{ kit_keep_releases }}
max_bytes=$((512 * 1024 * 1024))

say() { printf '%s\n' "$*"; }
fail() { printf 'kit-deploy: %s\n' "$*" >&2; exit 1; }

[ "$(id -un)" = '{{ kit_user }}' ] || fail 'run as {{ kit_user }}: the releases and the env file are its own'

# ---- what was asked ----------------------------------------------------------
verb='' sha='' extra=''
read -r verb sha extra <<<"${SSH_ORIGINAL_COMMAND:-}" || true
if [ "$verb" != deploy ] || [ -n "$extra" ] || ! [[ $sha =~ ^[0-9a-f]{40}$ ]]; then
  fail 'this key only deploys: ssh {{ kit_user }}@<box> "deploy <40-character commit sha>", the pack on stdin'
fi

# One deploy at a time. The workflow queues its runs too; this covers two
# people running it by hand.
exec 9>"$base/.deploy.lock"
flock -w 600 9 || fail 'another deploy did not finish within 10 minutes'

# ---- 1. unpack ---------------------------------------------------------------
incoming=$(mktemp -d "$releases/.incoming-XXXXXX")
trap 'rm -rf "$incoming"' EXIT
if ! head -c "$max_bytes" | tar -xzf - -C "$incoming" --no-same-owner --no-same-permissions; then
  fail 'the pack did not unpack: not a .tar.gz, cut short, or over 512 MB'
fi
[ -f "$incoming/app/server.mjs" ] || fail 'the pack has no app/server.mjs'
[ -f "$incoming/app/package.json" ] || fail 'the pack has no app/package.json'
[ -f "$incoming/env" ] || fail 'the pack has no env file'
# Every link, file, cookie and socket of the Kit starts with the path it was
# built for (BASE_PATH, which the build keeps in dist/kit-build.json). Its
# site passes every path to it as it came, so a pack built for a path is
# refused here, before anything changes.
base_of() {
  /usr/bin/node -e 'try { process.stdout.write(String(JSON.parse(require("fs").readFileSync(process.argv[1], "utf8")).base ?? "")) } catch { process.exit(1) }' "$1/dist/kit-build.json"
}
built=$(base_of "$incoming/app") || fail 'the pack has no readable app/dist/kit-build.json, which the build writes'
[ -z "$built" ] || fail "the pack was built for BASE_PATH \"$built\"; {{ kit_domain }} serves the Kit at its root, so build it with an empty BASE_PATH"

# ---- 2. check the env lines --------------------------------------------------
declare -A seen=()
n=0
while IFS= read -r line || [ -n "$line" ]; do
  n=$((n + 1))
  [ -n "$line" ] || continue
  name=${line%%=*}
  if [[ $line != *=* ]] || ! [[ $name =~ ^VAULT_[A-Z0-9_]+$ ]]; then
    fail "env line $n is not VAULT_<NAME>=<value>; this box sets everything else"
  fi
  [ -z "${seen[$name]:-}" ] || fail "env has $name twice"
  seen[$name]=1
  printf '%s\n' "$line" >>"$incoming/vault"
done <"$incoming/env"
touch "$incoming/vault"

{
  printf '# Written by kit-deploy (phone/ansible roles/kit) for %s.\n' "$sha"
  printf '# The next deploy replaces it; secrets come from the Kit repo.\n'
  printf 'NODE_ENV=production\n'
  printf 'HOST=127.0.0.1\n'
  printf 'PORT=%s\n' '{{ kit_port }}'
  printf 'KIT_DB=%s\n' '{{ kit_database_path }}'
  printf 'APP_ORIGIN=%s\n' '{{ kit_origin }}'
  cat "$incoming/vault"
} >"$base/.env.next"
chmod 600 "$base/.env.next"

# ---- 3. switch ---------------------------------------------------------------
target="releases/$sha"
previous=$(readlink "$base/current" 2>/dev/null || true)
if [ "$previous" != "$target" ]; then
  # An earlier try of the same commit that is not live: replace it.
  rm -rf "${releases:?}/$sha"
  mv "$incoming/app" "$releases/$sha"
fi
# The deploy time orders the releases for step 6.
touch "$releases/$sha"

rm -f "$base/.env.previous"
[ ! -f "$base/env" ] || cp -p "$base/env" "$base/.env.previous"
mv -f "$base/.env.next" "$base/env"

switch_to() {
  ln -sfn "$1" "$base/.current.next"
  mv -Tf "$base/.current.next" "$base/current"
}
restart() { sudo -n /usr/bin/systemctl restart "$unit"; }
# /healthz of the live release, under the path it was built for: the root
# for every release this script takes, maybe another for an older one that
# it goes back to.
health() { printf 'http://127.0.0.1:%s%s/healthz' '{{ kit_port }}' "$(base_of "$base/current" 2>/dev/null || true)"; }
healthy() {
  local _ url
  url=$(health)
  for _ in $(seq 30); do
    curl -fsS -o /dev/null --max-time 2 "$url" 2>/dev/null && return 0
    sleep 1
  done
  return 1
}

switch_to "$target"
say "Restarting $unit on $sha..."

# ---- 4. check, 5. or go back -------------------------------------------------
if restart && healthy; then
  say "Deployed $sha: $(health) answers."
else
  say "$sha did not answer $(health) within 30 s."
  systemctl show "$unit" -p ActiveState -p SubState -p ExecMainStatus -p NRestarts --no-pager || true
  say "Its log is on the box: journalctl -u $unit"
  if [ -n "$previous" ] && [ -d "$base/$previous" ]; then
    switch_to "$previous"
    [ ! -f "$base/.env.previous" ] || mv -f "$base/.env.previous" "$base/env"
    if restart && healthy; then
      fail "the deploy failed; ${previous#releases/} and its env file are back and answer"
    fi
    fail "the deploy failed, and ${previous#releases/} does not answer either"
  fi
  fail 'the deploy failed, and there is no earlier release to go back to'
fi

# ---- 6. keep the last releases -----------------------------------------------
live=$(readlink "$base/current")
# Release names are commit shas, so ls is safe here.
# shellcheck disable=SC2012
ls -1t "$releases" | tail -n +$((keep + 1)) | while IFS= read -r old; do
  [[ $old =~ ^[0-9a-f]{40}$ ]] || continue
  [ "releases/$old" != "$live" ] || continue
  rm -rf "${releases:?}/$old"
done
rm -f "$base/.env.previous"

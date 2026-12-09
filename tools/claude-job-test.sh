#!/bin/bash
# Tests claude-job (Resources/hooks/job.py) on copies: a temp Kit folder and log (STTARK_KIT_DIR, STTARK_KIT_LOG) and
# a stand-in for the free memory (STTARK_JOB_FREE), with small jobs (sleep, sh). On Linux it also starts a job that
# goes over its memory limit, in a real systemd user scope, and checks that only that job is killed; that part needs
# a systemd user manager (the Linux Kit workflow has one) and is skipped on the Mac.
# It checks: --help; the sum rule refuses a second job whose limit does not fit, and --force starts it; the default
# limit is the free memory minus the reserve, and no room is a refusal; one GPU job at a time; one running job per
# name; wait gives the job's exit and the end of its log; ended for claude-wait check-script; list; stop.
# Prints each case; exits 1 if any fails.
set -u
HERE=$(cd "$(dirname "$0")" && pwd)
JOBPY="$HERE/../Resources/hooks/job.py"
T=$(mktemp -d)
export STTARK_KIT_DIR="$T/kit" STTARK_KIT_LOG="$T/log" STTARK_JOB_FREE=100G
unset STTARK_JOB_RESERVE CLAUDE_CODE_SESSION_ID
cd "$T"
failed=0
check() { if [ "$2" = 0 ]; then echo "ok    $1"; else echo "FAIL  $1  -- ${3:-}"; failed=$((failed + 1)); fi; }
has() { case $1 in *"$2"*) echo 0 ;; *) echo 1 ;; esac; }
job() { python3 "$JOBPY" "$@"; }
finish() { for n in a b c g1 g2 dup s w hog; do job stop $n >/dev/null 2>&1; done; rm -rf "$T"; }
trap finish EXIT

out=$(job --help); rc=$?
check '--help: exit 0, names the commands' "$( [ $rc = 0 ] && [ "$(has "$out" 'claude-job start')" = 0 ] && [ "$(has "$out" 'claude-job wait')" = 0 ]; echo $?)"
if [ "$(uname)" = Linux ]; then
  check '--help on Linux: says the limit is enforced' "$(has "$out" 'MemoryMax')"
else
  check '--help on macOS: says the limit is not enforced' "$(has "$out" 'no memory limit for one job')"
fi
job >/dev/null 2>&1; check 'no arguments: usage, exit 2' "$( [ $? = 2 ]; echo $?)"
out=$(env -u STTARK_JOB_FREE python3 "$JOBPY" list)
check "the real free memory is read ($(echo "$out" | tail -1))" "$(echo "$out" | tail -1 | grep -Eq 'Free memory now: [0-9.]+ (GB|MB)$' && ! echo "$out" | grep -q 'now: 0 MB'; echo $?)" "$out"

# --- the sum rule ---
export STTARK_JOB_FREE=4G
out=$(job start --name a --mem 3G -- sleep 60 2>&1); rc=$?
check 'first job starts' "$( [ $rc = 0 ] && [ "$(has "$out" 'Started job a')" = 0 ]; echo $?)" "$rc $out"
out=$(job start --name b --mem 2G -- sleep 60 2>&1); rc=$?
check 'sum rule: 3G running + 2G > 4G free, refused' "$( [ $rc = 1 ] && [ "$(has "$out" 'Not started')" = 0 ]; echo $?)" "$rc $out"
check 'sum rule: the refusal is logged' "$(has "$(cat "$STTARK_KIT_LOG")" 'job refused b')"
out=$(job start --name c --mem 1G -- sleep 60 2>&1); rc=$?
check 'sum rule: 3G + 1G fits in 4G, started' "$( [ $rc = 0 ]; echo $?)" "$rc $out"
out=$(job start --name b --mem 2G --force -- sleep 60 2>&1); rc=$?
check 'sum rule: --force starts it' "$( [ $rc = 0 ]; echo $?)" "$rc $out"
out=$(job list)
check 'list: the running jobs' "$( [ "$(has "$out" 'a ')" = 0 ] && [ "$(has "$out" 'running')" = 0 ]; echo $?)" "$out"
for n in a b c; do job stop $n >/dev/null; done
out=$(job start --name b --mem 2G -- sleep 1 2>&1); rc=$?
check 'sum rule: after stop, the jobs no longer count' "$( [ $rc = 0 ]; echo $?)" "$rc $out"

# --- the default limit ---
export STTARK_JOB_FREE=10G
out=$(job start --name d -- sleep 1 2>&1); rc=$?
check 'default limit: 10G free minus the 24G reserve leaves no room, refused' "$( [ $rc = 1 ] && [ "$(has "$out" 'reserve')" = 0 ]; echo $?)" "$rc $out"
out=$(STTARK_JOB_RESERVE=2G job start --name d -- sleep 1 2>&1); rc=$?
check 'default limit: free minus the reserve (8 GB)' "$( [ $rc = 0 ] && [ "$(has "$out" 'memory limit 8.0 GB')" = 0 ]; echo $?)" "$rc $out"
export STTARK_JOB_FREE=100G

# --- one GPU job, one job per name ---
job start --name g1 --gpu --mem 1G -- sleep 60 >/dev/null 2>&1
out=$(job start --name g2 --gpu --mem 1G -- sleep 60 2>&1); rc=$?
check 'GPU: a second GPU job is refused' "$( [ $rc = 1 ] && [ "$(has "$out" 'GPU job g1 runs')" = 0 ]; echo $?)" "$rc $out"
out=$(job start --name g2 --mem 1G -- sleep 1 2>&1); rc=$?
check 'GPU: a job with no GPU still starts' "$( [ $rc = 0 ]; echo $?)" "$rc $out"
out=$(job start --name g1 --mem 1G -- sleep 1 2>&1); rc=$?
check 'a second job with a running name is refused' "$( [ $rc = 1 ] && [ "$(has "$out" 'runs already')" = 0 ]; echo $?)" "$rc $out"
out=$(job start --name 'x;y' --mem 1G -- true 2>&1); rc=$?
check 'a name that is not safe: exit 2' "$( [ $rc = 2 ]; echo $?)" "$rc $out"
job stop g1 >/dev/null

# --- wait, ended, stop ---
job start --name w --mem 1G -- sh -c 'echo hello from w; sleep 2; exit 3' >/dev/null
job ended w >/dev/null; check 'ended: running, exit 1' "$( [ $? = 1 ]; echo $?)"
out=$(job wait w); rc=$?
check 'wait: the exit of the job' "$( [ $rc = 3 ] && [ "$(has "$out" 'exit 3')" = 0 ]; echo $?)" "$rc $out"
check 'wait: the end of its log' "$(has "$out" 'hello from w')" "$out"
out=$(job ended w); rc=$?
check 'ended: exit 0, says how' "$( [ $rc = 0 ] && [ "$(has "$out" 'Job w ended: exit 3')" = 0 ]; echo $?)" "$rc $out"
out=$(sh "$STTARK_KIT_DIR/claude-jobs/w.check"); rc=$?
check 'the check script for claude-wait says the same' "$( [ $rc = 0 ] && [ "$(has "$out" 'Job w ended')" = 0 ]; echo $?)" "$rc $out"
job start --name s --mem 1G -- sleep 60 >/dev/null
out=$(job stop s); check 'stop: says so' "$(has "$out" 'Stopped job s')" "$out"
out=$(job ended s); check 'stop: the job ended, stopped' "$(has "$out" 'stopped by claude-job stop')" "$out"
check 'start and end are logged' "$( [ "$(has "$(cat "$STTARK_KIT_LOG")" 'job start  w')" = 0 ] && [ "$(has "$(cat "$STTARK_KIT_LOG")" 'job end    w: exit 3')" = 0 ]; echo $?)"

# --- Linux: a job over its MemoryMax is killed, and only that job ---
if [ "$(uname)" = Linux ]; then
  sleep 300 & CANARY=$!
  out=$(job start --name hog --mem 200M -- python3 -c '
b = bytearray(1024 * 1024 * 1024)
for i in range(0, len(b), 4096):
    b[i] = 1
print("survived")' 2>&1); rc=$?
  check 'hog: started in its own scope' "$( [ $rc = 0 ]; echo $?)" "$rc $out"
  out=$(job wait hog); rc=$?
  check 'hog: killed (exit 137)' "$( [ $rc = 137 ]; echo $?)" "$rc $out"
  check 'hog: wait says it went over its limit' "$(has "$out" 'went over its memory limit of 200 MB')" "$out"
  check 'hog: it never printed survived' "$(grep -qx survived "$STTARK_KIT_DIR/claude-jobs/hog.log"; [ $? = 1 ]; echo $?)"
  check 'hog: the machine and other processes survive' "$(kill -0 $CANARY 2>/dev/null; echo $?)"
  check 'hog: its scope is gone' "$(systemctl --user is-active --quiet claude-job-hog.scope; [ $? != 0 ]; echo $?)"
  kill $CANARY
  out=$(job start --name w2 --mem 1G -- sleep 1 2>&1); rc=$?
  check 'after the hog, the next job starts' "$( [ $rc = 0 ]; echo $?)" "$rc $out"
  job wait w2 >/dev/null
fi

echo
[ $failed = 0 ] && echo "all passed (0 failed)" || echo "FAILED ($failed failed)"
[ $failed = 0 ]

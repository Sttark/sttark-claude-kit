#!/usr/bin/python3
"""Claude Code hook: the production guard. Installed by the Sttark Claude Kit app only while the Orchestrator
switch is on ("orchestrator": true in the app's state.json), and it does nothing when that switch is off. The
Production guard switch ("prod_guard" in the same file; a missing key means on, and only a literal false turns it
off) covers the git actions alone: a push to main and a merge. With it off, those two pass with no approval, no request
file and no change summary. A deploy, a production migration and the pass 1 hold follow the Orchestrator switch alone, so
they are held with the Production guard on or off. A session keeps the hooks it started with, so the hook reads both
switches on every call. It applies to the main thread and to every subagent. It makes no model calls.

PreToolUse denies these actions (never "ask": the kit's Bypass hook approves ask prompts), each with a name:
  push-main  `git push` that targets main or master (a refspec such as main, HEAD:main, +main, refs/heads/main,
             :main; a push with no refspec while the current branch is main or master; --all; --mirror)
  merge      `gh pr merge`, a `gh api` call that PUTs a pull's merge endpoint (or runs mergePullRequest), and an
             MCP tool whose name ends in merge_pull_request, mergePullRequest, pull_request_merge or enable_auto_merge
  deploy     DEPLOY below (gh workflow run, a gh api workflow dispatches call, vercel --prod, fly deploy, npm publish, terraform apply, ...)
  migrate    MIGRATE below (prisma migrate deploy, rails db:migrate, alembic upgrade, ...)
A command with --dry-run is let through when the last of --dry-run and --no-dry-run says so. Commands are split with shell_commands.py (quote-aware, same prefixes),
so a commit message that names `git push origin main` is not a push. The body of a heredoc is data, except when a
shell reads it (`bash <<EOF`); the commands on the line that opens it are checked. `eval` and shell keywords (if, then, do)
are looked through. So are `npx`, `bundle exec`, `pnpm dlx` and the like, and `xargs [options] <command>`: the input of
xargs can name any branch, so `xargs git push` is read as `git push --all`.
A git alias for push is followed: `git -c alias.p=push p ...`, an alias in git's config (looked up with `git config
--get alias.<name>` for a name that is no git command, in the folder of the command), an alias that the same command line
sets (`git config alias.p push && git p ...`) and a shell alias that runs git (`!git push ...`).

Forms that hide a command in its text (I29), and what the guard does with each:
  cd, pushd, popd   followed (with a stack). A folder that the line does not tell (cd "$X", cd -) cannot be read: a push that
                    takes its branch from it is denied in plain words (no request file, no approve word).
  --git-dir, GIT_DIR  the repo the push is read in is the one git-dir names (--work-tree alone does not change it).
  $x push, $(echo git) push, `echo git` push, eval "$x"   variables the line sets are put in (`x=git; $x push`); a command name
                    that is still a variable or a substitution is denied in plain words. `$(which python3)` and `$(command -v
                    node)` name the program; `eval "$(pyenv init -)"` (rbenv, ssh-agent -s, brew shellenv, direnv hook) is let through.
  eval and bash -c nested 5 or more levels   shell_commands.py reads 4; deeper is denied in plain words.
  source f, . f, bash f, ./f.sh   the file (up to 200 KB, comment lines left out, 3 deep; a chain deeper than that is denied) is read
                    as commands. A file that cannot
                    be opened is denied in plain words (not ./f.sh, which fails by itself when it is missing). A name that
                    the guard cannot read inside such a file is not held against the command (source nvm.sh works).
  python -c, node -e, ruby -e, perl -e, php -r, osascript -e, lua -e, and the same by heredoc or `<<<`: when the code can run
                    a command (os.system, subprocess, execSync, system, ...), each string in it, each list of strings joined
                    and strings in a row are read as a command. Code that builds the command out of pieces ('g' + 'it', chr,
                    base64, f-strings) in the arguments of such a call cannot be read: it is denied in plain words. So is code that
                    calls a runner (s.run, run after `from subprocess import run`, check_call, check_output, Popen, call, os.exec*,
                    perl system/exec/qx) with arguments that are not all plain strings when a string in the code is a guarded word
                    or a piece of one (git, push, merge, deploy, migrate, publish, security, fly, prisma, npm, gh, 'secu', 'pu' + 'sh').
  xargs ... sh -c "<cmd>", find ... -exec|-execdir|-ok|-okdir <cmd> {} \\;   the command is read (a push that takes the xargs input by
                    {} or $1 is read as --all).
  awk system("<cmd>"), "<cmd>" | getline, print | "<cmd>"   a literal string is read as a command (a string piped into a shell: all
                    the strings of the program); a command built from pieces is denied in plain words.
  --dry-run --no-dry-run   the last one wins.
A script in another language (`python3 x.py`), code piped in with `|`, a path built at run time in a way the text does not show, and a
branch that is a variable it cannot resolve are not read: the guard stops mistakes and the usual ways round it, not an agent that hides a command in a language it cannot read.

The approvals cannot be forged (I30). Three layers:
  1. Signed approvals. When the person types `approve <action>`, this hook signs the approval with HMAC-SHA256 over the session,
     the action, the time and what it was given for. The key is 32 random bytes in the login Keychain, service
     `SttarkClaudeKit prod-guard` (made the first time a person approves). It is read only when an approval is recorded or checked,
     so an ordinary command never waits for it. An approval with no signature, a wrong one (another key, another session, a
     changed time) is dropped and logged (`has no valid signature`), so a file that got into prod-approvals.json by any route is no
     approval. An approval is used once: its signature is written to prod-used.json (signed with the same key, mode 600, kept for the 10
     minutes the approval lasts) before the approval is taken out, so a copy of an old approvals file that is written back is dropped
     and logged (`replay`). When the Keychain cannot be read (locked, no access), a call that needs an approval is denied in plain words and
     an `approve` is not recorded: the guard fails closed. `security` is always run on one explicit keychain file (the login
     Keychain, or STTARK_PROD_KEYCHAIN in tests), never the default or the search list, and not at all when that file is missing,
     so it never opens a dialog to ask for one. A tool call that names the service is denied in plain words, and so is a `security`
     call that can read or export a password unless its service is a plain text that is not the Kit's: find-generic-password,
     find-internet-password and the other item commands with no `-s`, with a `-s` built at run time ($( ), backticks, ${ }, a variable,
     base64) or the Kit's, dump-keychain, export, `security -i`, and `security` that reads a heredoc or a here-string (options before
     the command are looked through).
  2. The switch fails closed. A state.json that is missing, not JSON, not an object, nested deeper than 64 levels, over 1 MB or not
     a regular file (a FIFO or a device is never opened for reading: O_NONBLOCK, then fstat) counts as the Orchestrator being on, and
     the guard never writes a state.json back after a failed read (it used to turn a broken file into `{}`, which is off). Every
     type in prod-approvals.json and in the `sessions` of state.json is checked when it is read: a part of the wrong shape counts as
     no approvals, and the file is written clean at the next write.
  3. The Kit's folder is read-only to the tools of a session. A Bash or MCP command that names the Kit's folder (or
     prod-approvals.json, in any form) passes only when its program is a reader that cannot write: cat, head, tail, less (no -o),
     grep, jq, ls, wc, sed -n, stat, file (echo and printf too, with no redirect into the folder). Code that the guard cannot read
     (python, node, awk and the like) is denied when its text names the folder, the approvals or the Keychain item, or when it
     runs in the folder. Scripts of the Kit's own hooks folder may run. A redirect into the folder is denied. A path or redirect target
     that has a glob, a brace, $PWD, ~+, $(pwd), $(echo ..), a backtick or a variable counts when it can match the Kit's folder (each
     part is fnmatch-ed against the Kit's real path and the glob is expanded in the folder), after the cd of the line is applied; so do
     xargs and find -exec with a writer. A variable set from a command substitution, a for or select list, or `read` (here-string, file,
     pipe, `< <(...)`) counts as the Kit's folder when its source has a piece of the Kit's path, or a word with a glob or a brace that
     can match the Kit's path (or a folder that holds it) in the folder the line has changed to by then, or a find whose search root is
     the Kit or holds it (kit_taint; `for f in $(ls tools/*.py)` and `d=$(find . -name state.json)` in a repo are not the Kit); a for
     list of plain words is expanded like a path. cp -R, cp -r, cp -a, tar -x -C, unzip -d, rsync, ditto, install -D and mv into the Kit's
     folder or a folder that holds it (Application Support, ~/Library, ~, /) are Kit writes, and so are they when the line has changed
     into such a folder and the target is `.` (into_holder). A numbered redirect (2>/dev/null, 2>&1) is no word of the command, an option after the
     target does not hide it, and find -exec runs the same rules. A Write, Edit,
     MultiEdit, NotebookEdit or MCP write call on state.json, prod-approvals.json (and their .lock and .tmp files), a request file or
     the Kit's hooks is denied. So is `install-hooks.py --prod|--orchestrator|--remove`: the switches are the person's.
Deny texts of these say how to read the file; no `approve` word clears them.

UserPromptSubmit: a prompt that is exactly `approve <action>` (push-main, merge, deploy, migrate, pass2) records
the approval for the session. It covers one denied action within 10 minutes (APPROVAL_SECONDS); using it removes
it. Subagents share the session id, so the person's approval in the main thread covers an agent's action.
With the Production guard off, `approve push-main` and `approve merge` record nothing and say nothing (there is
nothing to approve); `approve deploy`, `approve migrate` and `approve pass2` work as usual.
`approve push` belongs to secret-scan.py: this hook says nothing about it.

Change summary (push-main and merge only, and only with the Production guard on; deploy, migrate and pass2 keep the
typed approval alone): when the guard denies a push to main or a merge, it writes a request file,
orchestrator/state/prod/<id>.json in the app's folder
(id: 12 hex characters from the action, the session, the repo, and the head and base of a push, or the head of a pull
request). The deny message
tells the orchestrator to start the agent `change-summary` with only that file path, so the summary does not come from
the orchestrator's own description. The agent reads the request (repo, base and head commits, or the pull request) and
returns at most 6 bullets with a last line `SUMMARY-FOR: <id> <head or PR number>`. The SubagentStop hook (agent type
change-summary, and only with the Production guard on) records the bullets in the request file. `approve push-main`
and `approve merge` are accepted only when
the session's newest request for that action has a summary and its head has not changed since (a push: each pushed ref
still has the commit of the request, and its remote-tracking ref still has the base; a merge: gh reports the same head).
Otherwise the prompt gets a note that says what is missing, and nothing is recorded. A new commit, or a remote that
moved, makes a new request: the approval holds for one head and base only, and using it checks them again (a push). An
approved `gh pr merge` must carry `--match-head-commit <the head of the summary>`: without it, or with another commit, the
guard denies it again, names the exact flag, and keeps the approval. A merge by `gh api` or an MCP tool has no such
flag, so it is checked when it is approved only. If the request file cannot be written, the guard falls back to the typed
approval alone and logs the error. push_plan() reads what a `git push` sends; secret-scan.py uses it too.

Pass 1 of the two-pass specialists (TWO_PASS agent types) may not write: an MCP tool is denied until `approve pass2` unless its
name has a READS word and no STRONG word (fail closed). The first allowed-by-approval write of an agent after that takes the approval and
records pass2_agent; that agent may write until it stops (SubagentStop frees it). This hold is about writes outside git (Asana
and the like), so it stays on whenever the Orchestrator is on, with the Production guard on or off.

A denial also saves `prod_wait` on the session in state.json; effort-hook.py --track shows it under "Waiting on
you" as "Approval needed: <action>" while the session is not being watched. Approving clears it.
Everything is kept per session in prod-approvals.json under "approvals", "approval_for", "sigs", "classic" and "pass2_agent"
(its record carries a signature too), under its own lock (the prod_wait mark for the Waiting on you list stays in state.json).
The old keys of these in state.json are removed once.
Bad input (not JSON, not an object) is logged and let through. Every other failure goes to one error path: main() is wrapped as a
whole (a RecursionError too), and JSON nested deeper than 64 levels is not parsed (a call: failed_raw; state.json and the other files:
unreadable). The error is logged (lines start `prod error`): the call is denied in plain words (no approve word) when the raw text of its
input, or its tool name, has a word of a guarded action (text_guarded: a linear scan, built from the DEPLOY, SCRIPTS, DEPLOY_ANY and MIGRATE tables:
a program's name and its action word in the 600 characters after it; and the words push, merge, deploy, migrate, publish, security, prod-approvals, prod-used, install-hooks, state.json, dispatches,
Application Support), a `git` command that git has not built in (an alias may be a push), or the Kit folder's name, and is let through
otherwise. The analysis of a command has a time budget of 5 seconds (STTARK_PROD_BUDGET; the hook has 10): past it the call is denied in
plain words when its text has such a word and let through when it has none. The whole hook has a deadline of 7 seconds (STTARK_PROD_DEADLINE),
kept by a timer thread: a PreToolUse call whose raw text has a guarded word (deadline_guarded) is denied in plain words, any other is let
through, and the hook ends. Logs and files are written with errors=replace (a lone surrogate must not stop a deny). STTARK_KIT_DIR and STTARK_KIT_LOG point it
at a test folder; STTARK_PROD_NOW sets the clock, STTARK_PROD_KEYCHAIN a scratch keychain file and STTARK_PROD_SECURITY a
stand-in for `security`, STTARK_PROD_RAISE=1 makes the check raise (tests use them).

What the guard is (round 4 design decision). It stops mistakes and simple tricks by a session, and it fails closed on anything it cannot
finish (an error, a time-out, data it cannot read). It is not a wall against a session that sets out on purpose to beat it as the same
user, who owns the Kit's folder, the Keychain, the shell and these hook files. Those forms are residuals (README item 40, I29b):
CDPATH; `cd -` before a write; a symlink made in the same call and written through; a file that the same call fills with a path and
then reads (`ls -d ... > f; read d < f`, `d=$(head -1 f)`), and a `cd` into a substitution; a link to the Kit's folder in a folder with more
than 20000 entries (glob expansion on disk stops at 20000 entries or 1 s); `${d%/*}` and the other ${d...} forms; arrays
(a=(...), "${a[@]}"); `printf -v`; path pieces put together in python, node, ruby or perl; deleting prod-used.json or putting an older
copy back; a copy of the `security` program under another name; git's pager and other config that runs a program; `make -f /dev/stdin`;
`vim -es -c "!..."`; scp -r, tar --cd, unzip -od, pax -r and cpio -p into a folder that holds the Kit; `security < file`, `cat f | security`,
`printf ... | xargs security`, `sandbox-exec ... security`, `find /usr/bin -name securit? -exec {}`; `npm run-script release` on the error path.
False denies that stay: `cp <Kit>/state.json /tmp/`, a single-quoted backtick, text that names the Keychain service. A read of the key through a wrapper (xcrun, caffeinate, arch, env -S, script) or a program name with a glob
(`securit?`) is closed after the merge with adj-inline-gaps (the shared splitter).
"""
import bisect, collections, copy, fcntl, functools, fnmatch, importlib.util, json, os, re, shlex as _shlex, signal, stat, sys, threading, time
from contextlib import contextmanager


class _Lazy:
    """A module that is imported the first time it is used: most calls need none of these, and this hook runs before every
    Bash command, so what it does not import is time saved."""

    def __init__(self, name):
        self._name = name

    def __getattr__(self, attr):
        import importlib
        return getattr(importlib.import_module(self._name), attr)


hashlib, hmac, subprocess = _Lazy('hashlib'), _Lazy('hmac'), _Lazy('subprocess')

DIR = os.environ.get('STTARK_KIT_DIR') or os.path.expanduser('~/Library/Application Support/SttarkClaudeKit')
STATE = os.path.join(DIR, 'state.json')
LOG = os.environ.get('STTARK_KIT_LOG') or os.path.expanduser('~/Library/Logs/sttark-claude-kit.log')

PRODDIR = os.path.join(DIR, 'orchestrator', 'state', 'prod')   # the request files (and their summaries)
APPROVALS = os.path.join(DIR, 'prod-approvals.json')   # the approvals, pass 2 and the classic marks: only this hook writes it
USED = os.path.join(DIR, 'prod-used.json')   # the signatures of the approvals that were used (signed): a copy of an old approvals file is no approval
HOOKSDIR = os.path.join(DIR, 'hooks')   # the Kit's hooks: a session may not change them
SERVICE = 'SttarkClaudeKit prod-guard'   # the Keychain item that holds the key that signs the approvals
KEYCHAIN = os.environ.get('STTARK_PROD_KEYCHAIN')   # tests: a scratch keychain file; unset means the login Keychain
SECURITY = os.environ.get('STTARK_PROD_SECURITY') or '/usr/bin/security'   # tests: a stand-in that fails, as a locked Keychain does
LEGACY_KEYS = ('approvals', 'approval_for', 'classic', 'pass2_agent')   # kept in state.json before approvals had their own file

APPROVAL_SECONDS = 600
KEEP = 86400
REQUEST_KEEP = 2 * 86400   # a request file that no denial has touched for this long is deleted
ACTIONS = ['push-main', 'merge', 'deploy', 'migrate', 'pass2']
NEEDS_SUMMARY = ('push-main', 'merge')   # the actions that need a change summary before the typed approval counts
GIT_ACTIONS = NEEDS_SUMMARY              # the actions the Production guard switch covers (the others follow the Orchestrator switch)
PROTECTED = ('main', 'master')
EMPTY_TREE = '4b825dc642cb6eb9a060e54bf8d69288fbee4904'   # the base of a push to a remote with nothing in it
SUMMARY_MAX = 4000   # characters of a summary that the deny message carries
SUMMARY_RE = re.compile(r'^SUMMARY-FOR:\s*([0-9a-f]{6,64})\s+(\S+)$')

# Deploys: (program, words that must come first among the positional words, flags of which one must be present).
# Add a line here. A program that wraps another (npx, bundle exec, pnpm dlx) is looked through.
DEPLOY = [
    ('gh', ('workflow', 'run'), ()), ('gh', ('workflow', 'dispatch'), ()),
    ('vercel', (), ('--prod', '--production')),
    ('netlify', ('deploy',), ('--prod', '-p')),
    ('fly', ('deploy',), ()), ('flyctl', ('deploy',), ()),
    ('firebase', ('deploy',), ()),
    ('railway', ('up',), ()),
    ('heroku', ('deploy',), ()), ('heroku', ('container:release',), ()),
    ('heroku', ('pipelines:promote',), ()), ('heroku', ('releases:rollback',), ()),
    ('npm', ('publish',), ()), ('pnpm', ('publish',), ()), ('yarn', ('publish',), ()), ('bun', ('publish',), ()),
    ('terraform', ('apply',), ()), ('tofu', ('apply',), ()),
    ('kubectl', ('apply',), ()), ('kubectl', ('rollout',), ()),
]
# Script deploys: (programs, name starts, needs `run`; None: `run` or not). `npm run deploy:prod`, `make release`, `just deploy`.
SCRIPTS = [(('npm',), ('deploy', 'release', 'publish'), True),
           (('pnpm', 'yarn', 'bun'), ('deploy', 'release', 'publish'), None),
           (('make',), ('deploy', 'release', 'publish'), False),
           (('just', 'task'), ('deploy', 'release'), False)]
DEPLOY_ANY = ('gcloud', 'aws')   # any positional word `deploy` (gcloud run deploy, aws cloudformation deploy)

MIGRATE = [
    ('prisma', ('migrate', 'deploy')), ('prisma', ('db', 'push')),
    ('rails', ('db:migrate',)), ('rake', ('db:migrate',)),
    ('knex', ('migrate:latest',)), ('sequelize', ('db:migrate',)), ('sequelize-cli', ('db:migrate',)),
    ('alembic', ('upgrade',)), ('drizzle-kit', ('push',)),
    ('supabase', ('db', 'push')), ('flyway', ('migrate',)),
]

# Pass 1 of these agent types never writes, and the guard fails closed. An MCP tool is allowed in pass 1 only when
# the words of the last part of its name (split at `_`, `-` and capitals, lowercase) have a READS word and no STRONG
# word, or its name is in READ_OK. Everything else is denied until `approve pass2`: asana_get_task passes,
# asana_duplicate_task, comment and get_project_set (`set` is a write word) do not. A name that is unknown is
# a write. READ_OK is compared after the name is made lowercase with `_` between words (RunQuery, run-query).
TWO_PASS = {'asana-update-specialist', 'strategy-specialist', 'onshape-cleanup-specialist', 'supplier-specialist'}
STRONG = {'create', 'update', 'delete', 'remove', 'send', 'post', 'reply', 'forward', 'upload', 'trash', 'untrash',
          'edit', 'write', 'set', 'add', 'insert', 'replace', 'archive', 'assign', 'unassign', 'rename', 'patch',
          'import', 'complete', 'batch', 'execute', 'submit', 'cancel', 'void', 'refund', 'charge', 'pay', 'merge',
          'publish', 'deploy', 'apply', 'approve', 'reject', 'close', 'reopen', 'move', 'log', 'take', 'return',
          'save', 'restore', 'purge', 'wipe', 'reset', 'sync', 'trigger', 'start', 'stop', 'notify', 'grant',
          'revoke', 'transfer', 'toggle', 'enable', 'disable', 'increment', 'decrement', 'adjust', 'restock',
          'append', 'upsert', 'copy', 'duplicate', 'modify', 'clear', 'fork', 'mark', 'label', 'unlabel', 'attach',
          'detach', 'lock', 'unlock', 'subscribe', 'unsubscribe', 'invite', 'share', 'accept', 'decline',
          'resolve', 'schedule', 'book', 'reserve', 'propose', 'run', 'ship', 'checkin', 'checkout'}
# Write words that are nouns too (purchase_orders, place_details, launch_status): they count only as the verb, that is the
# first word of the name or a word right after and/then/or (get_and_buy, find_and_purchase).
VERB_ONLY = {'buy', 'purchase', 'place', 'confirm', 'finalize', 'fulfill', 'launch', 'dispatch', 'invoke'}
# Words that are often nouns (get_order_status, get_pull_request). They never deny a name that has a READS word, unless
# one follows and/then/or (JOIN_WORDS): get_and_push does. A name with no READS word is denied anyway. Listed so the
# choice is visible.
AMBIGUOUS = {'order', 'pull', 'push', 'comment', 'link', 'unlink', 'pin', 'unpin', 'star', 'follow', 'unfollow',
             'release', 'commit'}
# A noun word after one of these is a verb: get_and_push, show_and_order, fetch_then_comment.
JOIN_WORDS = {'and', 'then', 'or', 'plus', 'also'}
READS = {'get', 'list', 'search', 'read', 'query', 'fetch', 'find', 'show', 'view', 'status', 'whoami', 'schema',
         'report', 'history', 'preview', 'estimate', 'count', 'check', 'describe', 'lookup', 'ask', 'browse', 'info',
         'diff', 'quote', 'download', 'validate', 'calculate', 'summarize', 'compare', 'analyze'}
# Read-only tools whose names have no read word, by the servers' own descriptions (lookups, reports, previews).
READ_OK = {'run_query', 'org_structure', 'business_days', 'meetings_today', 'circle_meetings_checklist',
           'order_reprint_quote', 'order_design_files', 'die_template',
           'order_due_date_preview', 'order_roll_estimate'}   # these two have the write word `order`
WORD_RE = re.compile(r'[A-Z]+(?=[A-Z][a-z])|[A-Z]?[a-z]+|[A-Z]+|\d+')

# git options that take a value in the next word, before the subcommand and after `push`
GIT_VALUE = {'-C', '-c', '--git-dir', '--work-tree', '--namespace', '--exec-path'}
PUSH_VALUE = {'-o', '--push-option', '--receive-pack', '--exec', '--repo'}
WRAPPERS = {'npx', 'bunx', 'pnpx'}
XARGS_VALUE = {'-E', '-I', '-J', '-L', '-n', '-P', '-R', '-S', '-s', '-a', '-d',   # xargs options that take a value in the next word
               '--arg-file', '--delimiter', '--max-args', '--max-chars', '--max-procs', '--process-slot-var'}
GIT_BUILTINS = frozenset((   # git ignores an alias that has the name of one of its commands, so these are never looked up
    'add am annotate apply archive bisect blame branch bundle cat-file check-attr check-ignore checkout cherry cherry-pick clean '
    'clone commit commit-tree config count-objects describe diff diff-files diff-index diff-tree difftool fetch filter-branch '
    'for-each-ref format-patch fsck gc gitk grep hash-object help init log ls-files ls-remote ls-tree maintenance merge '
    'merge-base mergetool mv name-rev notes pack-objects prune pull push range-diff read-tree rebase reflog remote repack '
    'replace request-pull reset restore rev-list rev-parse revert rm send-email shortlog show show-branch show-ref '
    'sparse-checkout stash status submodule switch symbolic-ref tag update-index update-ref var verify-commit verify-tag '
    'version whatchanged worktree write-tree').split())


def now():
    try:
        return float(os.environ.get('STTARK_PROD_NOW') or time.time())
    except ValueError:
        return time.time()


_PIECE = re.compile(r"""[^ \t\r\n'"\\]+|'[^']*'|"[^"\\]*(?:\\.[^"\\]*)*"|\\.""", re.S)
_SPACE = re.compile(r'[ \t\r\n]*')
_DQ_ESC = re.compile(r'\\(["\\])')


_PIECE_P = re.compile(r"""[^ \t\r\n'"\\<>|&;()#]+|'[^']*'|"[^"\\]*(?:\\.[^"\\]*)*"|\\.""", re.S)
_PUNCT_RUN = re.compile(r'[<>|&;()]+')
_PUNCT = '<>|&;()'
_PUNCT_END = '<>|&;()#'


def fast_split(text, punct=False):
    """shlex.split(text) (POSIX, no comments) with the same words and the same ValueError, in a few steps per word instead of
    a Python step per character: shlex needs seconds for a 150 KB command, and this hook has 10 seconds in all. With `punct`
    it is list(shlex.shlex(text, posix=True, punctuation_chars='<>|&;()')) with whitespace_split: a run of those characters is a
    word of its own, and a `#` that no quote or backslash covers starts a comment to the end of the line."""
    if not punct and "'" not in text and '"' not in text and '\\' not in text:
        return [w for w in re.split(r'[ \t\r\n]+', text) if w]
    piece_re = _PIECE_P if punct else _PIECE
    words, i, n = [], 0, len(text)
    while True:
        i = _SPACE.match(text, i).end()
        if i >= n:
            return words
        if punct and text[i] == '#':
            j = text.find('\n', i)
            i = n if j < 0 else j + 1
            continue
        if punct and text[i] in _PUNCT:
            m = _PUNCT_RUN.match(text, i)
            words.append(m.group())
            i = m.end()
            continue
        out = []
        while i < n and text[i] not in ' \t\r\n' and not (punct and text[i] in _PUNCT_END):
            m = piece_re.match(text, i)
            if not m:
                if text[i] == '\\':
                    raise ValueError('No escaped character')
                raise ValueError('No closing quotation')
            piece = m.group()
            c = piece[0]
            if c == "'":
                piece = piece[1:-1]
            elif c == '"':
                piece = _DQ_ESC.sub(r'\1', piece[1:-1])
            elif c == '\\':
                piece = piece[1]
            out.append(piece)
            i = m.end()
        words.append(''.join(out))


class _Shlex:
    """The `shlex` of this hook: split() is fast_split; everything else is the real module."""

    def split(self, s, comments=False, posix=True):
        if comments or not posix or not isinstance(s, str):
            return _shlex.split(s, comments=comments, posix=posix)
        return fast_split(s)

    def __getattr__(self, name):
        return getattr(_shlex, name)


shlex = _Shlex()

_rp = functools.lru_cache(maxsize=8192)(os.path.realpath)   # symlinks are looked up once per path in one run of the hook


EMITTED = []   # set when the hook has printed its answer
START = time.time()
_EMIT_LOCK = threading.Lock()
_DEAD = []   # set when the deadline has printed the answer: nothing else may print


def emit(obj):
    with _EMIT_LOCK:
        if _DEAD:
            return
        EMITTED.append(1)
        print(json.dumps(obj))
        sys.stdout.flush()


def log(line):
    try:
        with open(LOG, 'a', encoding='utf-8', errors='replace') as f:   # a lone surrogate in a session id must not make the log raise
            f.write(time.strftime('%F %T ') + 'prod ' + line + '\n')
    except (OSError, ValueError):
        pass


try:   # the shared command splitter, next to this file; if it cannot be loaded, the hook logs and allows
    import importlib.util
    _spec = importlib.util.spec_from_file_location('shell_commands', os.path.join(os.path.dirname(os.path.abspath(__file__)), 'shell_commands.py'))
    SC = importlib.util.module_from_spec(_spec)
    _spec.loader.exec_module(SC)
    SC.shlex = shlex   # the same words as the real shlex, much faster on a long command
    _spaced = SC.spaced
    SC.spaced = lambda text: text if '<<' not in text else _spaced(text)   # it changes nothing when the text has no `<<`
    SC_ERR = None
except Exception as _e:
    SC, SC_ERR = None, _e


MAX_JSON = 1000000   # bytes of a JSON file that the guard reads (state.json, the approvals and the used list are a few KB)
MAX_DEPTH = 64   # levels of arrays and objects: a deeper file is not read (it would raise RecursionError in the parser)
_JSON_TOKENS = re.compile(r'"[^"\\]*(?:\\.[^"\\]*)*"|[\[\]{}]', re.S)


def too_deep(text, limit=MAX_DEPTH):
    """True when the JSON text opens more than `limit` levels of [ or {. It counts with a regex, not by recursion."""
    depth = 0
    for m in _JSON_TOKENS.finditer(text):
        c = m.group()
        if c in '[{':
            depth += 1
            if depth > limit:
                return True
        elif c in ']}':
            depth -= 1
    return False


class Unreadable(ValueError):
    """JSON that the guard will not parse: nested too deep, or a file that is too big or is no regular file."""


def parse_json(text):
    if too_deep(text):
        raise Unreadable('nested deeper than %d levels' % MAX_DEPTH)
    try:
        return json.loads(text)
    except RecursionError:
        raise Unreadable('nested too deep')


def read_text(path, limit=MAX_JSON):
    """(the text of a regular file of at most `limit` bytes, None) or (None, why). It never blocks: a FIFO or a device is
    not opened for reading (the file is opened with O_NONBLOCK and looked at before it is read)."""
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK)
    except FileNotFoundError:
        return None, 'missing'
    except OSError as e:
        return None, 'cannot be opened (%s)' % type(e).__name__
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode):
            return None, 'not a regular file'
        if st.st_size > limit:
            return None, 'larger than %d bytes' % limit
        raw = b''
        while len(raw) <= limit:
            chunk = os.read(fd, 65536)
            if not chunk:
                break
            raw += chunk
        if len(raw) > limit:
            return None, 'larger than %d bytes' % limit
        return raw.decode('utf-8', 'replace'), None
    except OSError as e:
        return None, 'cannot be read (%s)' % type(e).__name__
    finally:
        os.close(fd)


def read_json(path):
    """(what a JSON file holds, None) or (None, why it is not read: missing, not a regular file, too big, nested too deep,
    not JSON). It never raises and never blocks."""
    text, why = read_text(path)
    if why:
        return None, why
    try:
        return parse_json(text), None
    except Unreadable as e:
        return None, str(e)
    except ValueError:
        return None, 'not JSON'


def open_out(path, mode=0o644):
    """A file open for writing that never waits: a FIFO at that name is an error (ENXIO), not a wait for a reader."""
    return os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NONBLOCK, mode), 'w', encoding='utf-8', errors='replace')


def open_lock(path):
    """The lock file, open for writing. A lock file that is a FIFO or a device is an error, not a wait."""
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_NONBLOCK, 0o644)
    if not stat.S_ISREG(os.fstat(fd).st_mode):
        os.close(fd)
        raise OSError('the lock file is not a regular file: ' + path)
    return os.fdopen(fd, 'w')


@contextmanager
def state():
    """The app's shared state file, under the same lock the app and the other hooks use."""
    os.makedirs(DIR, exist_ok=True)
    with open_lock(STATE + '.lock') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        s, why = read_json(STATE)
        loaded = why is None and isinstance(s, dict)
        if not loaded:
            s = {}
        yield s
        if not loaded:   # a missing or broken state file stays as it is: writing {} here would switch the guard off
            return
        tmp = STATE + '.tmp'
        with open_out(tmp) as f:
            json.dump(s, f, indent=1)
        os.replace(tmp, STATE)


@contextmanager
def store():
    """The approvals file (approvals, approval_for, classic and pass2_agent), under its own lock. It is not state.json: a
    session's tools may not write it (tool_scan denies them), so an approval comes only from the person's typed message.
    The file is private to the user."""
    os.makedirs(DIR, exist_ok=True)
    with open_lock(APPROVALS + '.lock') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        s = clean_approvals(load_json(APPROVALS))
        yield s
        tmp = APPROVALS + '.tmp'
        with open_out(tmp, 0o600) as f:
            json.dump(s, f, indent=1)
        os.replace(tmp, APPROVALS)


class KeychainError(Exception):
    pass


def security(*args):
    """Runs `security` on one explicit keychain file: the test file when STTARK_PROD_KEYCHAIN is set, else the login Keychain.
    Never the default or search-list keychain, and never when the file is missing (security would open a dialog on the person's
    screen to ask for one): that raises KeychainError, so the caller fails closed. Returns (exit code, output)."""
    kc = KEYCHAIN or os.path.expanduser('~/Library/Keychains/login.keychain-db')
    if not os.path.isfile(kc):
        raise KeychainError('no keychain file')
    cmd = [SECURITY] + list(args) + [kc]
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=8, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError) as e:
        raise KeychainError(type(e).__name__)
    return r.returncode, r.stdout.strip()


KEY_CACHE = []


def signing_key(create=False):
    """The key that signs the approvals, 32 random bytes as hex, from the Keychain item SERVICE. None when there is no such
    item and create is off. With create, a missing key is made. Raises KeychainError when the Keychain cannot be read: the
    caller fails closed. A key is read only when an approval is checked or recorded, so ordinary commands never wait for it."""
    if KEY_CACHE:
        return KEY_CACHE[0]
    code, out = security('find-generic-password', '-s', SERVICE, '-a', 'key', '-w')
    if code == 0 and re.fullmatch(r'[0-9a-f]{64}', out):
        KEY_CACHE.append(out)
        return out
    if code == 0:
        raise KeychainError('the item is not a key')
    if code != 44:   # 44: item not found; anything else is a Keychain that cannot be read (locked, no access, no such file)
        raise KeychainError('security exit %d' % code)
    if not create:
        return None
    key = os.urandom(32).hex()
    code, _ = security('add-generic-password', '-s', SERVICE, '-a', 'key', '-w', key)
    if code == 45:   # another hook made it first
        return signing_key(False)
    if code != 0:
        raise KeychainError('security add exit %d' % code)
    KEY_CACHE.append(key)
    return key


def sign(key, *parts):
    """HMAC-SHA256 over the parts (session, action, time, what the approval was given for)."""
    return hmac.new(bytes.fromhex(key), json.dumps(list(parts), sort_keys=True, default=str).encode(), 'sha256').hexdigest()


def read_used(key):
    """(used, ok): {signature: time it stops mattering} of the approvals that were used, from prod-used.json, and whether the
    file can be trusted. A file that is not there is empty and fine. A file that is there but unreadable, of the wrong shape or
    with a wrong signature (its MAC is made with the Keychain key over the list) is not fine: the caller drops the approvals."""
    if not os.path.exists(USED):
        return {}, True
    raw = load_json(USED)
    used = raw.get('used') if isinstance(raw, dict) else None
    mac = raw.get('mac') if isinstance(raw, dict) else None
    if not isinstance(used, dict) or not isinstance(mac, str) or not all(isinstance(k, str) and isinstance(v, (int, float)) for k, v in used.items()):
        return {}, False
    if not hmac.compare_digest(mac, sign(key, 'used', sorted(used.items()))):
        return {}, False
    return used, True


def write_used(key, used):
    """Writes the used list (mode 600) with its MAC; entries that no longer matter are left out. The caller holds the store lock."""
    t = now()
    used = {k: v for k, v in used.items() if v >= t}
    tmp = USED + '.tmp'
    with open_out(tmp, 0o600) as f:
        json.dump({'used': used, 'mac': sign(key, 'used', sorted(used.items()))}, f, indent=1)
    os.replace(tmp, USED)


def load_json(path):
    """What a JSON file holds, None when it is missing, unreadable, too big, nested too deep or not JSON."""
    return read_json(path)[0]


def clean_approvals(raw):
    """The approvals file as data of the right shape, whatever it held: approvals {sid: {action: time}}, sigs {sid: {action:
    signature}}, approval_for {sid: {action: record}}, classic {sid: {action: time}} and pass2_agent {sid: record}. A part of the
    wrong type, or an entry of the wrong type, counts as no approval (it is dropped, and the file is written clean at the next
    write): the file may be damaged or written by hand, and a hook that raises on it would let the call through."""
    raw = raw if isinstance(raw, dict) else {}
    out = {}
    for key, leaf in (('approvals', lambda v: isinstance(v, (int, float)) and not isinstance(v, bool)),
                      ('sigs', lambda v: isinstance(v, str)), ('approval_for', lambda v: isinstance(v, dict)),
                      ('classic', lambda v: isinstance(v, (int, float)) and not isinstance(v, bool))):
        part = raw.get(key)
        if not isinstance(part, dict):
            continue
        kept = {}
        for sid, acts in part.items():
            if isinstance(sid, str) and isinstance(acts, dict):
                good = {a: v for a, v in acts.items() if isinstance(a, str) and leaf(v)}
                if good:
                    kept[sid] = good
        if kept or key in raw:
            out[key] = kept
    p2 = raw.get('pass2_agent')
    if isinstance(p2, dict):
        out['pass2_agent'] = {sid: v for sid, v in p2.items() if isinstance(sid, str) and isinstance(v, dict)}
    return out


def read_approvals():
    """The approvals file without the lock (read only), {} when there is none; always of the right shape (clean_approvals)."""
    return clean_approvals(load_json(APPROVALS))


def sessions_of(s):
    """The sessions of a state dict, {} when they are not a dict (a damaged state.json must not raise)."""
    x = s.get('sessions') if isinstance(s, dict) else None
    return x if isinstance(x, dict) else {}


def read_state():
    """The state file as a dict, or None when it is missing, not JSON, not an object, too big or nested too deep, or not a
    regular file."""
    s, why = read_json(STATE)
    if why and why != 'missing':
        log(f'error  state.json is unreadable ({why}); the guard counts it as on')
    return s if isinstance(s, dict) else None


def switch_on():
    """The Orchestrator switch. The hook does nothing while it is off. A state file that is missing, broken or not an object
    counts as on: deleting, moving or damaging the Kit's folder must never turn the guard off. Only a state file that reads
    and says the Orchestrator is not on (the person's switch in Settings, or `install-hooks.py --orchestrator off`) does."""
    s = read_state()
    return True if s is None else s.get('orchestrator') is True


def drop_legacy_keys():
    """Approvals used to live in state.json. Those keys are dead (and could be forged), so they are removed once."""
    s = read_state()
    if s is not None and any(k in s for k in LEGACY_KEYS):
        with state() as st:
            for k in LEGACY_KEYS:
                st.pop(k, None)


def git_guard_on():
    """The Production guard switch, for the git actions (GIT_ACTIONS). A missing prod_guard means on, and only a literal
    false turns it off (anything else fails toward guarding). It is read on every call, so a change in the app counts
    at once in a session that is already running."""
    s = load_json(STATE)
    return not (isinstance(s, dict) and s.get('prod_guard') is False)


# ---- finding the actions in a Bash command ----

def words_of(part):
    try:
        return SC.shsplit(SC.strip_prefix(part))
    except ValueError:
        return SC.strip_prefix(part).split()


UNKNOWN = '<unknown folder>'   # a folder that the command line does not tell: cd "$X", cd -, git -C "$X"
GLOB = '*?['


def dir_unknown(p):
    """True for a folder name that the command line does not tell: a variable or a substitution that the line did not set,
    a glob, `-` (the last folder) or `~user`."""
    return (p == UNKNOWN or p == '-' or any(c in p for c in '$`' + GLOB)
            or (p.startswith('~') and p != '~' and not p.startswith('~/')))


def join_dir(base, rel):
    """The folder (or file) that `rel` names for a command that runs in `base`. UNKNOWN when either one cannot be told. A
    base of None says `rel` is meant to be joined later, so a relative `rel` stays as it is."""
    if dir_unknown(rel):
        return UNKNOWN
    rel = os.path.expanduser(rel)
    if os.path.isabs(rel) or base is None:
        return rel
    return UNKNOWN if dir_unknown(base) else os.path.join(base, rel)


VAR_RE = re.compile(r'\$\{(\w+)\}|\$(\w+)')


def subst(word, env):
    """The word with the variables that the command line set (`x=git; $x push`) and $HOME put in. A variable that is
    not known stays as it is."""
    def one(m):
        name = m.group(1) or m.group(2)
        value = env.get(name)
        return m.group(0) if value is None else value
    if word.startswith('~+') and env.get('PWD'):   # ~+ is the folder the command runs in
        word = env['PWD'] + word[2:]
    return VAR_RE.sub(one, word) if '$' in word else word


def unwrap(words):
    """(the words of the command a wrapper runs, True when xargs hands that command more words from its input). The
    wrappers: npx x, bunx x, bundle exec x, pnpm dlx|exec x, yarn dlx|exec x, xargs [options] x."""
    fed = False
    for _ in range(3):
        if not words:
            break
        w0 = os.path.basename(words[0])
        rest = words[1:]
        if w0 == 'xargs':
            while rest and rest[0].startswith('-') and rest[0] != '--':
                rest = rest[2:] if rest[0] in XARGS_VALUE else rest[1:]
            words, fed = (rest[1:] if rest[:1] == ['--'] else rest), True
            continue
        if w0 in WRAPPERS or (w0 in ('pnpm', 'yarn') and rest[:1] in (['dlx'], ['exec'])) or (w0 == 'bundle' and rest[:1] == ['exec']):
            if w0 not in WRAPPERS:
                rest = rest[1:]
            while rest and rest[0].startswith('-'):
                rest = rest[1:]
            words = rest
            continue
        break
    return words, fed


def positionals(words):
    return [w for w in words[1:] if not w.startswith('-')]


def has_flag(words, flags):
    return any(w == f or w.startswith(f + '=') for w in words for f in flags)


def sub_ok(pos, sub):
    return pos == sub or (':' in sub and pos.startswith(sub + ':'))


def starts_with_subs(pos, subs):
    head = pos[:len(subs) + 2]
    return all(any(sub_ok(p, s) for p in head) for s in subs)


def current_branch(cwd):
    try:
        r = subprocess.run(['git', '-C', cwd or os.getcwd(), 'symbolic-ref', '--short', '-q', 'HEAD'],
                           capture_output=True, text=True, timeout=5)
        return r.stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return ''


def branch_of(cwd):
    """The branch checked out in cwd, '' when there is none, None when the folder is not known."""
    return None if dir_unknown(cwd or '') else current_branch(cwd)


def git_split(words, folder=None, aliases=None, depth=0, gitdir=None):
    """(folder given with -C or None, subcommand, the words after it) for a git command line. A subcommand that is an
    alias gives the command it stands for. The aliases come from `-c alias.x=...` in the line, from `aliases` (set earlier
    in the same Bash command line, see line_aliases) and, for a name that is no git command, from git's config in `folder`
    (with no folder, git's config is not read). A shell alias that runs git (`!git push ...`) gives that git command. The
    folder is the one git works in: `-C` folders added up, and when `--git-dir` (or GIT_DIR, the `gitdir` argument) names the
    repo, that repo's folder. `--work-tree` does not change the repo, so it is skipped."""
    i, cwd, known, gd = 1, None, dict(aliases or {}), gitdir
    while i < len(words):
        w = words[i]
        if w in GIT_VALUE and i + 1 < len(words):
            if w == '-C':
                cwd = join_dir(cwd, words[i + 1])
            elif w == '--git-dir':
                gd = words[i + 1]
            elif w == '-c':
                name, eq, value = words[i + 1].partition('=')
                if eq and name.lower().startswith('alias.'):
                    known[name[6:].lower()] = value
            i += 2
        elif w.startswith('--git-dir='):
            gd, i = w[len('--git-dir='):], i + 1
        elif w.startswith('-'):
            i += 1
        else:
            if gd:   # the repo is the one git-dir names: its work tree's folder, or the folder of a bare repo
                base = join_dir(cwd, gd)
                cwd = base if base == UNKNOWN else (os.path.dirname(base) or '.') if os.path.basename(base.rstrip('/')) == '.git' else base
            return follow_alias(cwd, w, words[i + 1:], known, folder, depth)
    return cwd, '', []


def follow_alias(cwd, sub, args, known, folder, depth):
    """git_split's last step: (cwd, subcommand, args) after the aliases that `sub` stands for, up to 5 in a row."""
    for _ in range(5):
        if not sub or sub.lower() in GIT_BUILTINS:
            break
        value = known.get(sub.lower())
        if value is None and folder is not None and not dir_unknown(folder) and not dir_unknown(cwd or ''):
            value = git_out(join_dir(folder, cwd) if cwd else folder, 'config', '--get', 'alias.' + sub)
        if not value:
            break
        if value.startswith('!'):   # a shell alias: its command, with the words after it
            nested = words_of(value[1:]) + args
            if depth < 3 and nested and os.path.basename(nested[0]) == 'git':
                ncwd, sub, args = git_split(nested, folder, known, depth + 1)
                return (join_dir(cwd, ncwd) if cwd and ncwd else ncwd or cwd), sub, args
            return cwd, '', []
        try:
            words = shlex.split(value)
        except ValueError:
            words = value.split()
        if not words:
            break
        sub, args = words[0], words[1:] + args
    return cwd, sub, args


def fed_args(args):
    """The words after `git push` when xargs hands it more words from its input: they can name any branch, so the guard
    reads the push as `git push --all`."""
    return args + ['--all']


def dry_run(words, short=False, values=()):
    """True when the last of --dry-run and --no-dry-run in the words says a dry run (`--dry-run=false`, `=0`, `=no`, `=off`
    and `=none` say it is not one). With short, `-n` is --dry-run too, alone or in a group such as `-fn` (a group stops at
    `o`, which takes a value). The value of an option in `values` is not an option."""
    dry, skip = False, False
    for w in words:
        if skip:
            skip = False
        elif w in values:
            skip = True
        elif w == '--dry-run':
            dry = True
        elif w == '--no-dry-run':
            dry = False
        elif w.startswith('--dry-run='):
            dry = w.split('=', 1)[1].lower() not in ('false', '0', 'no', 'off', 'none')
        elif short and re.match(r'^-[A-Za-z]+$', w):
            for ch in w[1:]:
                if ch == 'o':
                    break
                if ch == 'n':
                    dry = True
    return dry


def push_args(args):
    """(remote or None, the refspec words) of the words after `git push`."""
    pos, i, repo = [], 0, None
    while i < len(args):
        w = args[i]
        if w in PUSH_VALUE and i + 1 < len(args):
            if w == '--repo':
                repo = args[i + 1]
            i += 2
        elif w.startswith('--repo='):
            repo = w[7:]
            i += 1
        elif w.startswith('-') and w != '-':
            i += 1
        else:
            pos.append(w)
            i += 1
    if repo is None and pos:
        repo, pos = pos[0], pos[1:]
    return repo, pos


def push_actions(args, cwd, scan=None):
    """The actions of one `git push`: {'push-main'} and/or {'deploy'}. A push that depends on the branch checked out in a
    folder that the command line does not tell (`cd "$X" && git push`) cannot be read: scan, when given, is told."""
    if dry_run(args, True, PUSH_VALUE):
        return set()
    if has_flag(args, ('--all', '--mirror')):
        return {'push-main'}
    repo, pos = push_args(args)
    if repo and repo.lower() == 'heroku':
        return {'deploy'}

    def branch():
        b = branch_of(cwd)
        if b is None and scan is not None:
            scan.cannot('a `git push` that takes its branch from a folder that the command does not tell',
                        'name the folder and the branch: `git -C <path> push origin <branch>`, with the path written out')
        return b or ''
    if not pos:
        return {'push-main'} if branch() in PROTECTED else set()
    for ref in pos:
        ref = ref.lstrip('+')
        dst = ref.split(':', 1)[1] if ':' in ref else ref
        if ':' in ref and not dst:
            dst = ref.split(':', 1)[0]   # `main:` has no target of its own
        dst = dst[len('refs/heads/'):] if dst.startswith('refs/heads/') else dst
        if dst == 'HEAD' or (':' not in ref and ref == 'HEAD'):
            dst = branch()
        if dst in PROTECTED:
            return {'push-main'}
    return set()


def git_out(cwd, *args):
    """Standard output of `git -C cwd <args>` with the end trimmed, or None when git fails."""
    try:
        r = subprocess.run(['git', '-C', cwd or os.getcwd()] + list(args), capture_output=True, text=True, timeout=5)
    except (OSError, subprocess.SubprocessError):
        return None
    return r.stdout.strip() if r.returncode == 0 else None


def commit_of(folder, name):
    """The commit that a ref or rev name points at in the repo of folder, or ''."""
    return git_out(folder, 'rev-parse', '--verify', '-q', name + '^{commit}') or ''


def push_plan(args, cwd, protected=False):
    """What the `git push` with these words after `push` sends, read from the repo in cwd:
    {'repo': the repo's folder (or cwd when it is no repo), 'remote': the remote's name, 'refs': [ref, ...]}.
    A ref: {'local': the name as typed, 'dst': its name on the remote, 'head': the commit it sends or '', 'base': the
    commit the remote has (the empty tree when it has nothing), 'tracking': the remote-tracking ref or '', 'delete': bool}.
    Without a tracking ref, base is the parent of the oldest commit that no remote-tracking ref has. A --dry-run sends
    nothing. protected: only the refs that go to main or master (every branch for --all and --mirror).
    secret-scan.py reads the same plan, with protected off."""
    folder = cwd or os.getcwd()
    top = git_out(folder, 'rev-parse', '--show-toplevel')
    plan = {'repo': os.path.realpath(top) if top else folder, 'remote': '', 'refs': []}
    if dry_run(args, True, PUSH_VALUE):
        return plan
    remote, pos = push_args(args)
    branch = current_branch(folder)
    plan['remote'] = remote or (git_out(folder, 'config', 'branch.%s.remote' % branch) if branch else None) or 'origin'
    every, tags, delete = has_flag(args, ('--all', '--mirror')), has_flag(args, ('--tags', '--mirror')), has_flag(args, ('--delete', '-d'))
    want = []   # (local name, name on the remote, is a delete)
    if every:
        want += [(b, b, False) for b in (git_out(folder, 'for-each-ref', '--format=%(refname:short)', 'refs/heads') or '').splitlines()]
    if tags:
        want += [('refs/tags/' + t, t, False) for t in (git_out(folder, 'for-each-ref', '--format=%(refname:short)', 'refs/tags') or '').splitlines()]
    for ref in pos:
        src, colon, dst = ref.lstrip('+').partition(':')
        if delete or (colon and not src):
            want.append(('', dst or src, True))
            continue
        dst = dst or src
        dst = dst[len('refs/heads/'):] if dst.startswith('refs/heads/') else dst
        want.append((src, branch if dst == 'HEAD' else dst, False))
    if not pos and not every and not has_flag(args, ('--tags',)) and branch:
        want.append((branch, branch, False))
    seen = set()
    for local, dst, is_delete in want:
        if not dst or (local, dst) in seen:
            continue
        seen.add((local, dst))
        head = '' if is_delete else commit_of(folder, local)
        tracking = 'refs/remotes/%s/%s' % (plan['remote'], dst)
        base = commit_of(folder, tracking)
        if not base:
            tracking = ''
            if head:
                new = (git_out(folder, 'rev-list', head, '--not', '--remotes') or '').split()
                base = (git_out(folder, 'rev-parse', '--verify', '-q', new[-1] + '^') or EMPTY_TREE) if new else head
        plan['refs'].append({'local': local, 'dst': dst, 'head': head, 'base': base, 'tracking': tracking, 'delete': is_delete})
    if protected and not every:
        plan['refs'] = [r for r in plan['refs'] if r['dst'] in PROTECTED]
    return plan


def gh_actions(words):
    pos = []
    i = 1
    while i < len(words):
        w = words[i]
        if w in ('-R', '--repo') and i + 1 < len(words):
            i += 2
            continue
        if not w.startswith('-'):
            pos.append(w)
        i += 1
    if pos[:2] == ['pr', 'merge']:
        return {'merge'}
    if pos[:2] in (['workflow', 'run'], ['workflow', 'dispatch']):
        return {'deploy'}
    if pos[:1] == ['api']:
        text = ' '.join(words)
        if 'mergePullRequest' in text:
            return {'merge'}
        if re.search(r'actions/workflows/[^/\s]+/dispatches\b', text):
            return {'deploy'}
        put = bool(re.search(r'(?:^|\s)(?:-X\s*|--method[= ]\s*)put\b', text, re.I))
        if put and re.search(r'pulls/[^/\s]+/merge\b', text):
            return {'merge'}
    return set()


GH_VALUE = {'-b', '--body', '-F', '--body-file', '-t', '--subject', '--match-head-commit', '--author-email'}
PULL_URL = re.compile(r'https?://[^/\s]+/([^/\s]+)/([^/\s]+)/pull/(\d+)')
API_MERGE = re.compile(r'(?:repos/([^/\s{]+)/([^/\s{]+)/)?pulls/(\d+)/merge\b')
NUMBER_KEYS = ('pullNumber', 'pull_number', 'pull_request_number', 'pullRequestNumber', 'number', 'prNumber', 'pr_number', 'pr')


def pull_target(sel, slug, folder):
    """A pull request to merge: {'pr': number or None, 'slug': 'owner/repo' or None, 'sel': what to give `gh pr view`
    (a number, a URL, a branch, or None for the current branch's pull request), 'repo': the repo's folder}."""
    pr = None
    m = PULL_URL.search(sel or '')
    if m:
        slug, pr = '%s/%s' % (m.group(1), m.group(2)), int(m.group(3))
    elif sel and sel.isdigit():
        pr = int(sel)
    folder = folder or os.getcwd()
    top = git_out(folder, 'rev-parse', '--show-toplevel')
    return {'pr': pr, 'slug': slug, 'sel': sel, 'repo': os.path.realpath(top or folder)}


def merge_target(words, folder):
    """What one `gh` merge command (gh pr merge, gh api ... pulls/N/merge, a GraphQL mergePullRequest) is about. The
    target also says whether it is a `gh pr merge` (pr_merge) and which commit its --match-head-commit names (match)."""
    slug, pos, i, match = None, [], 1, None
    while i < len(words):
        w = words[i]
        if w in ('-R', '--repo') and i + 1 < len(words):
            slug, i = words[i + 1], i + 2
        elif w.startswith('--repo='):
            slug, i = w[7:], i + 1
        elif w == '--match-head-commit' and i + 1 < len(words):
            match, i = words[i + 1], i + 2
        elif w.startswith('--match-head-commit='):
            match, i = w[len('--match-head-commit='):], i + 1
        elif w in GH_VALUE and i + 1 < len(words):
            i += 2
        elif w.startswith('-'):
            i += 1
        else:
            pos.append(w)
            i += 1
    sel = None
    if pos[:2] == ['pr', 'merge'] and len(pos) > 2:
        sel = pos[2]
    elif pos[:1] == ['api']:
        m = API_MERGE.search(' '.join(words))
        if m:
            sel = m.group(3)
            slug = slug or ('%s/%s' % (m.group(1), m.group(2)) if m.group(1) else None)
    target = pull_target(sel, slug, folder)
    target.update(pr_merge=pos[:2] == ['pr', 'merge'], match=match)
    return target


def mcp_merge_target(tool_input, folder):
    """The same, from the input of an MCP merge tool (owner, repo and a pull request number)."""
    ti = tool_input if isinstance(tool_input, dict) else {}
    sel = next((str(ti[k]).strip() for k in NUMBER_KEYS if isinstance(ti.get(k), (int, str)) and str(ti[k]).strip()), None)
    owner, repo = ti.get('owner'), ti.get('repo')
    slug = '%s/%s' % (owner, repo) if isinstance(owner, str) and isinstance(repo, str) and owner and repo else None
    return pull_target(sel, slug, folder)


def gh_view(t):
    """{'number', 'headRefOid', 'baseRefName'} of a pull request target, read with gh, or None when gh cannot."""
    cmd = ['gh', 'pr', 'view'] + ([t['sel']] if t.get('sel') else [])
    if t.get('slug') and not PULL_URL.search(t.get('sel') or ''):
        cmd += ['-R', t['slug']]
    cmd += ['--json', 'number,headRefOid,baseRefName']
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=6, cwd=t.get('repo') or None)
        v = json.loads(r.stdout) if r.returncode == 0 else None
    except (OSError, ValueError, subprocess.SubprocessError):
        return None
    return v if isinstance(v, dict) else None


class Scan:
    """What the guard finds in a Bash command line: the actions it takes, the pushes and merges (for the request files and
    the secret scan), the forms it cannot read (`unclear`) and the writes to a file that no session tool may write."""

    def __init__(self):
        self.actions, self.pushes, self.merges, self.unclear, self.writes = set(), [], [], [], []
        self.keys, self.cut = [], []   # the Keychain item named; script files deeper than the guard reads
        self.line_kit = False   # the command line names the Kit's folder somewhere (xargs may hand it to a writer)
        self.hook_ok = []   # a script of the Kit's own hooks folder that a command runs (python3 <kit>/hooks/x.py): its path is no mark

    def cannot(self, what, how):
        if (what, how) not in self.unclear:
            self.unclear.append((what, how))

    def absorb(self, other):
        """What a text inside this one (a script file, the code of python -c) adds. What that text does not make clear is
        not held against the command: an unreadable name in a file such as nvm.sh is not a reason to deny `source nvm.sh`."""
        self.actions |= other.actions
        self.pushes += other.pushes
        self.merges += other.merges
        self.writes += other.writes
        self.keys += other.keys
        self.cut += other.cut
        self.hook_ok += other.hook_ok


Step = collections.namedtuple('Step', 'part words here gitdir env')
ASSIGN_RE = re.compile(r'^([A-Za-z_]\w*)\+?=(.*)$', re.S)
DECLARE = ('export', 'declare', 'local', 'readonly', 'typeset')
CD_PROGS = ('cd', 'pushd', 'popd')


def raw_words(part):
    try:
        return shlex.split(part)
    except ValueError:
        return part.split()


def assignments(raw):
    """[(name, value)] when the command is only assignments (`x=git`, `export A=1 B=2`), else None."""
    toks = raw
    if toks and toks[0] in DECLARE:
        toks = [t for t in toks[1:] if not t.startswith('-')]
    found = [ASSIGN_RE.match(t) for t in toks]
    return [m.groups() for m in found] if toks and all(found) else None


def prefix_env(raw):
    """The NAME=value words in front of the command (`GIT_DIR=x git push`, `env GIT_DIR=x git push`) as a dict."""
    out = {}
    for t in raw:
        m = ASSIGN_RE.match(t)
        if m:
            out[m.group(1)] = m.group(2)
        elif t not in ('env', 'command', 'nohup', 'time', 'exec', 'sudo') and not t.startswith('-'):
            break
    return out


def change_dir(prog, words, here, stack):
    """The folder after `cd`, `pushd` or `popd`. pushd and popd keep a stack."""
    args = [w for w in words[1:] if not re.match(r'^\d*[<>&]', w)]
    if prog == 'popd':
        return stack.pop() if stack else here
    if prog == 'pushd':
        if '-n' in args:
            return here   # only the stack changes
        arg = next((a for a in args if a == '-' or not a.startswith('-')), None)
        if arg is None or re.match(r'^[+-]\d+$', arg):
            return UNKNOWN   # a swap or a rotation of the stack
        stack.append(here)
        return join_dir(here, arg)
    arg = next((a for a in args if a == '-' or not a.startswith('-')), None)
    return os.path.expanduser('~') if arg is None else join_dir(here, arg)


def walk(cmd, cwd, note=None, taint=None):
    """A Step (part, words, here, gitdir, env) for each command in a Bash command line. words are the words of the command
    with its prefixes taken off and the variables that the line set put in; here is the folder the command runs in (a `cd`,
    `pushd` or `popd` before it is followed; UNKNOWN when it does not tell the folder); gitdir is the GIT_DIR that the
    command or the line sets; env is the variables the line set (None for one it set from something it cannot read). With
    taint (a set of variable names, see kit_taint), those variables, and a for or select variable whose word list names the
    Kit's folder, are set to the Kit's folder: a write to `$d/...` is then a write into the Kit."""
    here = cwd or os.getcwd()
    stack, env = [], {'HOME': os.path.expanduser('~')}
    for part in SC.commands(cmd, note or log):
        if here == UNKNOWN or dir_unknown(here):   # $PWD and ~+ are the folder the command runs in, when the line tells it
            env.pop('PWD', None)
        else:
            env['PWD'] = here
        raw = raw_words(part)
        if taint is not None and raw[:1] in (['for'], ['select']) and len(raw) >= 3 and raw[2] == 'in':
            vals = [subst(w, env) for w in raw[3:]]
            kit = raw[1] in taint or any(SUBST not in v and names_kit(v, here) for v in vals)
            env[raw[1]] = kit_real() if kit else None
            continue
        rw = raw_words(SC.strip_prefix(part)) if taint is not None and 'read' in raw[:2] else raw
        if taint is not None and rw[:1] == ['read']:
            for name in read_names(rw[1:]):
                env[name] = kit_real() if name in taint else None
            continue
        found = assignments(raw)
        if found:
            for name, value in found:
                value = subst(value, env)
                env[name] = None if any(c in value for c in '$`' + GLOB) or SUBST in value else value
                if taint is not None and name in taint:
                    env[name] = kit_real()
            continue
        own = prefix_env(raw)
        words = [subst(w, env) for w in raw_words(SC.strip_prefix(part))]
        if not words:
            continue
        prog = os.path.basename(words[0])
        if prog in CD_PROGS:
            here = change_dir(prog, words, here, stack)
            continue
        yield Step(part, words, here, subst(own['GIT_DIR'], env) if own.get('GIT_DIR') else env.get('GIT_DIR'), env)


KIT_MARKS = ('sttark', 'claudekit', 'application support', 'prod-approvals', 'prod-used')


def read_names(words):
    """The variable names that `read` sets: its words that are no option (and no value of -p, -d, -n, -N, -t, -u, -i, -a)."""
    out, skip = [], False
    for w in words:
        if skip:
            skip = False
        elif w in ('-p', '-d', '-n', '-N', '-t', '-u', '-i', '-a'):
            skip = True
        elif not w.startswith('-') and re.fullmatch(r'\w+', w):
            out.append(w)
    return out or ['REPLY']


def root_may_hold_kit(root, cwd):
    """True when a search root of `find` is, or is in, the Kit's folder, or holds it, or is a folder that the line does not tell."""
    return names_kit(root, cwd, True) or join_dir(cwd, root) == UNKNOWN


def kitish(text, cwd, globs=True):
    """True when the text of a substitution (or a here-string, or a file that a loop reads) may give the Kit's folder: it has a piece
    of the Kit's path (Sttark, ClaudeKit, Application Support, the folder's name, prod-approvals) in any letter case, or a word
    with a glob or a brace that may match the Kit's path or a folder that holds it (in the folder `cwd` the command runs in), or a
    `find` whose search root is the Kit or holds it (its tests, `-name state.json`, are no paths); or it is `cat <file>` of a file that
    has such a piece."""
    kit = os.path.basename(kit_real().rstrip('/')).lower()
    for seg in (SC.commands(text) or [text]) if globs and re.search(r'[;&|\n()`\'"\\]', text) else [text]:
        words = words_of(seg)
        if globs and words and os.path.basename(words[0]) == 'find':
            roots = []
            for w in words[1:]:
                if w.startswith('-') or w in ('(', ')', '!'):
                    break
                roots.append(w)
            if any(root_may_hold_kit(r, cwd) for r in roots or ['.']):
                return True
            continue
        plain = re.sub(r"[\\'\"]", '', seg)
        low = plain.lower()
        if any(m in low for m in KIT_MARKS) or (len(kit) >= 3 and kit in low) or kit_real().lower() in low:
            return True
        if globs and any(any(c in w for c in '*?[{') and names_kit(w, cwd, True) for w in words[1:]):
            return True
        m = re.match(r'^\s*cat\s+(.*)$', plain, re.S)
        if m:
            for w in m.group(1).split()[:4]:
                if not w.startswith('-') and file_kitish(w, cwd):
                    return True
    return False


def file_kitish(path, cwd):
    """True when the file (up to 64 KB) has a piece of the Kit's path in it."""
    try:
        full = os.path.join(cwd or os.getcwd(), os.path.expanduser(path))
    except (OSError, ValueError):
        return False
    return _file_kitish(full, cwd)


@functools.lru_cache(maxsize=512)
def _file_kitish(full, cwd):
    try:
        st = os.stat(full)
        if not stat.S_ISREG(st.st_mode):   # a FIFO or a device would block the read
            return False
        with open(full, 'rb') as f:
            return kitish(f.read(65536).decode('utf-8', 'replace'), cwd, globs=False)
    except (OSError, ValueError):
        return False


def subst_inner(text, i):
    """(the text inside the substitution that starts at text[i] (`$(` or a backtick), where it ends)."""
    if text[i] == '`':
        j = text.find('`', i + 1)
        return (text[i + 1:j], j + 1) if j > i else (text[i + 1:], len(text))
    depth, j, q = 1, i + 2, None
    while j < len(text) and depth:
        c = text[j]
        if q:
            q = None if c == q else q
        elif c in '\'"':
            q = c
        elif c == '(':
            depth += 1
        elif c == ')':
            depth -= 1
        j += 1
    return (text[i + 2:j - 1], j) if depth == 0 else (text[i + 2:], len(text))


def substs_in(text):
    """The texts of the $( ) and backtick substitutions in text."""
    out, i = [], 0
    while i < len(text):
        if text.startswith('$(', i) or text[i] == '`':
            inner, i = subst_inner(text, i)
            out.append(inner)
        else:
            i += 1
    return out


def cwd_tracker(cmd, cwd):
    """A function from a place in the line to the folder the commands there run in: each `cd`, `pushd` and `popd` before it is followed."""
    starts, heres, here, stack = [], [], cwd or os.getcwd(), []
    for m in re.finditer(r'(?:^|[;&|\n(])\s*(cd|pushd|popd)\b([^;&|\n)]*)', cmd):
        try:
            here = change_dir(m.group(1), [m.group(1)] + shlex.split(m.group(2)), here, stack)
        except ValueError:
            here = UNKNOWN
        starts.append(m.end())
        heres.append(here)
    first = cwd or os.getcwd()

    def at(pos):
        k = bisect.bisect_right(starts, pos)
        return heres[k - 1] if k else first
    return at


def kit_taint(cmd, cwd):
    """The names of the variables that a command line sets from a command substitution (`d=$(ls -d k*)`, or with backticks), from a for or
    select list with one, or with `read` (a here-string, `< <(...)`, a file, a pipe, `done < file`), when the source may give the
    Kit's folder (see kitish; a glob counts only when it may match the Kit's path in the folder that the line has changed to by then).
    A substitution with no such mark (`d=$(mktemp -d)`, `d=$(git rev-parse --show-toplevel)`, `d=$(ls tools/*.py)`) is not one."""
    out = set()
    at = cwd_tracker(cmd, cwd)
    for m in re.finditer(r'(?<![\w$])([A-Za-z_]\w*)\+?=("?)(?=\$\(|`)', cmd):
        inner, _ = subst_inner(cmd, m.end())
        if kitish(inner, at(m.start())):
            out.add(m.group(1))
    for m in re.finditer(r'\b(?:for|select)\s+(\w+)\s+in\s+([^;\n]*)', cmd):
        if any(kitish(t, at(m.start())) for t in substs_in(m.group(2))):
            out.add(m.group(1))
    dones = list(re.finditer(r'\bdone\b\s*(<<<\s*("[^"]*"|\'[^\']*\'|\S+)|<\s*<\(([^\n]*)|<\s*([^\s;&|<]+))', cmd))
    done_at = [d.start() for d in dones]
    for m in re.finditer(r'\bread\b([^;&|<\n]*)', cmd):
        names = read_names(m.group(1).split())
        rest, before = cmd[m.end():m.end() + 20000], cmd[max(0, m.start() - 4000):m.start()]   # a window: a long line must not cost a scan per `read`
        here = at(m.start())
        srcs = []
        for src in re.finditer(r'(<<<\s*("[^"]*"|\'[^\']*\'|\S+)|<\s*<\(|<\s*([^\s;&|<]+))', rest[:300]):
            if src.group(2):
                srcs.append(src.group(2))
            elif src.group(3):
                srcs.append(src.group(3))
            else:
                srcs.append(substs_in('$(' + rest[src.end():] + ')')[0] if rest[src.end():] else '')
            break
        k = bisect.bisect_left(done_at, m.end())
        done = dones[k] if k < len(dones) else None
        if done:
            srcs.append(next(g for g in done.groups()[1:] if g))
        seg = re.split(r'[;\n]|&&|\|\|', before)[-1] if re.search(r'\|\s*(?:while|until)?\s*$', before) else ''
        if seg:
            srcs.append(seg)
        for src in srcs:
            if kitish(src, here) or file_kitish(src.strip('"\''), here):
                out.update(names)
    return out


def inner_texts(seg):
    """The texts that a command runs as commands of their own: `eval <text>`, `bash -c <text>`, `bash <<< <text>`, and $( ) or
    backticks inside double quotes. The same ones shell_commands.py reads."""
    out = [m.group(1) or m.group(2) for m in SC.NESTED_RE.finditer(seg)]
    try:
        words = shlex.split(SC.spaced(SC.strip_prefix(seg)))
    except ValueError:
        return out
    if words and os.path.basename(words[0]) == 'eval' and len(words) > 1:
        out.append(' '.join(words[1:]))
    if words and os.path.basename(words[0]) in SC.SHELLS:
        if '<<<' in words[1:-1]:
            out.append(words[words.index('<<<') + 1])
        for k, w in enumerate(words[1:-1], 1):
            if re.match(r'^-\w*c$', w):
                out.append(words[k + 1])
                break
    return out


def nested_texts(text, depth=0):
    """(text, depth) for the text and each text nested in it. shell_commands.py reads 4 levels down; a text at level 5 and
    below is not read, so it is returned with its depth for the caller to hold."""
    yield text, depth
    if depth > 4:
        return
    for seg in SC.commands(text, None, 4):   # the segments of this text alone: from depth 4 on it reads no nested text
        for inner in inner_texts(seg):
            if inner.strip():
                yield from nested_texts(inner, depth + 1)


def backtick_name(text):
    """True when a backtick substitution is the first word of a command: `` `echo git` push ``. shell_commands.py cuts the line
    at the backticks, so what follows the substitution would be read as the command."""
    if '`' not in text:
        return False
    quote, start, i = None, True, 0
    while i < len(text):
        c = text[i]
        if quote:
            if c == '\\' and quote == '"':
                i += 1
            elif c == quote:
                quote = None
        elif c == '\\':
            i += 1
        elif c in '\'"':
            quote, start = c, False
        elif c in ';|&\n(':
            start = True
        elif c == '`' and start:
            return True
        elif not c.isspace():
            start = False
        i += 1
    return False


INTERP_FLAGS = {'python': r'^-\w*c$', 'node': r'^(-\w*[ep]|--eval|--print)$', 'ruby': r'^-\w*e$', 'perl': r'^-\w*[eE]$',
                'php': r'^-r$', 'osascript': r'^-e$', 'lua': r'^-e$'}
OPAQUE = set(INTERP_FLAGS) | {'awk', 'gawk', 'mawk', 'nawk', 'deno', 'bun', 'sqlite3', 'psql', 'expect', 'tclsh', 'swift'}
PIECES_RE = re.compile(r'''['"]\s*\+|\+\s*['"]|\bchr\s*\(|fromCharCode|b64|base64|atob|btoa|Buffer\.from|unhexlify|codecs|'''
                       r'''getattr|__import__|\beval\s*\(|\bexec\s*\(|\bcompile\s*\(|\\x[0-9a-fA-F]{2}|\\u[0-9a-fA-F]{4}|'''
                       r'''\\[0-7]{3}|\bf['"]|\.format\s*\(|\$\{|['"]\s*%\s*[\w(\[]''')
LITERAL_RE = re.compile(r"'((?:[^'\\]|\\.)*)'" + r'|"((?:[^"\\]|\\.)*)"')
LIST_RE = re.compile(r'\[([^\[\]]*)\]')
MAX_SCRIPT = 200000   # bytes of a script file that the guard reads
SCRIPT_DEPTH = 3
PLAIN_CODE = 'write the git, gh or deploy command out in the Bash command itself, not inside python, node or another language'


def interp(prog):
    base = re.sub(r'[\d.]+$', '', prog)
    return base if base in INTERP_FLAGS else None


def inline_codes(prog, words):
    """The program texts that an interpreter is given on the command line (python -c, node -e, ruby -e, perl -e, ...)."""
    kind, out = interp(prog), []
    for k, w in enumerate(words[1:-1], 1):
        if re.match(INTERP_FLAGS[kind], w):
            out.append(words[k + 1])
    if kind == 'python':   # `-c"code"` has no space
        out += [w[2:] for w in words[1:] if w.startswith('-c') and len(w) > 2 and not w.startswith('--')]
    return out


RUNNER_CALL_RE = re.compile(
    r'(?<![\w.])(?:exec|system|shell_exec|passthru|proc_open)\s*\('
    r'|(?<!\w)(?:check_output|check_call|Popen|getoutput|getstatusoutput)\s*\('   # s.check_call(, subprocess.Popen(, or the name alone
    r'|\bos\.(?:system|popen|exec\w*|spawn\w*|posix_spawn\w*)\s*\(|\bsubprocess\.\w+\s*\(|\bchild_process\.\w+\s*\('
    r'|\bOpen3\.\w+\s*\(|\bIO\.popen\s*\(|\bpty\.spawn\s*\(|\basyncio\.create_subprocess_\w+\s*\('
    r'|\bDeno\.(?:Command|run)\s*\(|\bBun\.spawn\s*\(|\.?\b(?:execSync|spawnSync|execFileSync|execFile|spawn|popen)\s*\('
    r'|\bgetoutput\s*\(')
# A call that may run a command by a name that other code uses too: s.run(...), run(...) after `from subprocess import run`, call(...).
# Only the rule of runner_pieces() applies to these (not the PIECES_RE one), so `app.run(host=...)` is not held against a script.
RUNNER_WEAK_RE = re.compile(r'(?<![\w])(?:\w+\.)*(?:run|call)\s*\(')
RUNNER_BARE_RE = re.compile(r'(?<![\w.$@%&>])(?:system|exec)\s+(?=["\'$@\w])')   # perl and ruby: system "git", "push" (no parentheses)
RUNNER_TEXT_RE = re.compile(r'do shell script|\bqx\b|%x[{(\[]')   # the rest of the line is the command


def runner_args(code, kind):
    """[(text, strong)]: the text inside the parentheses of each call that runs a command (os.system(...), subprocess.run(...),
    execSync(...), system(...); strong says that its name is only ever a runner, so a call built of pieces is denied outright),
    the rest of the statement of a call with no parentheses (perl `system "git", "push"`), and the text of backticks in ruby and
    perl. A call that is no runner (`con.execute(...)`, `platform.system()`) is not one of them."""
    out = []
    for rx, strong in ((RUNNER_CALL_RE, True), (RUNNER_WEAK_RE, False)):
        if not strong and not (kind == 'python' and 'subprocess' in code):   # run( and call( are runners only after an import of subprocess
            continue
        for m in rx.finditer(code):
            depth_p, j, quote = 1, m.end(), None
            while j < len(code) and depth_p and j - m.end() < 4000:
                c = code[j]
                if quote:
                    if c == '\\':
                        j += 1
                    elif c == quote:
                        quote = None
                elif c in '\'"`':
                    quote = c
                elif c == '(':
                    depth_p += 1
                elif c == ')':
                    depth_p -= 1
                j += 1
            out.append((code[m.end():j - 1 if depth_p == 0 else j], strong))
    for m in RUNNER_BARE_RE.finditer(code):
        out.append((re.split(r'[;\n]', code[m.end():], 1)[0], True))
    for m in RUNNER_TEXT_RE.finditer(code):
        out.append((code[m.end():].split('\n', 1)[0], True))
    if kind in ('ruby', 'perl'):
        out += [(t, True) for t in re.findall(r'`([^`]*)`', code)]
    return out


LIT_ALL_RE = re.compile(r"(?<![\w])[rRbBuU]{0,2}(?:'(?:[^'\\]|\\.)*'|\"(?:[^\"\\]|\\.)*\"|`[^`$]*`)")
GUARDED_WORDS = ('git', 'push', 'merge', 'deploy', 'migrate', 'publish', 'security', 'fly', 'flyctl', 'prisma', 'npm', 'gh')
OBFUSC_RE = re.compile(r'\bchr\s*\(|fromCharCode|b64|base64|atob|btoa|Buffer\.from|unhexlify|codecs|getattr|__import__|\beval\s*\(|'
                       r'\bexec\s*\(|\bcompile\s*\(|\\x[0-9a-fA-F]{2}|\\u[0-9a-fA-F]{4}|\\[0-7]{3}')


def split_args(text):
    """The top-level comma parts of a call's argument text (brackets and quotes are kept whole)."""
    parts, depth, quote, cur, i = [], 0, None, [], 0
    while i < len(text):
        c = text[i]
        if quote:
            cur.append(c)
            if c == '\\' and i + 1 < len(text):
                i += 1
                cur.append(text[i])
            elif c == quote:
                quote = None
        elif c in '\'"`':
            quote = c
            cur.append(c)
        elif c in '([{':
            depth += 1
            cur.append(c)
        elif c in ')]}':
            depth -= 1
            cur.append(c)
        elif c == ',' and depth == 0:
            parts.append(''.join(cur))
            cur = []
        else:
            cur.append(c)
        i += 1
    parts.append(''.join(cur))
    return [p.strip() for p in parts if p.strip()]


def plain_call(text):
    """True when the arguments of a runner call are plain: strings, lists and tuples of strings, and options (`cwd=d`, `shell=True`,
    `{stdio: 'inherit'}`). A variable, a name, an expression or a concatenation as the command is not plain."""
    for seg in split_args(text):
        m = re.match(r'^([A-Za-z_]\w*)\s*=(?!=)', seg)
        if (m and m.group(1) not in ('args', 'cmd', 'command', 'executable', 'file')) or seg.startswith('{'):
            continue
        flat = LIT_ALL_RE.sub('S', seg)
        if re.search(r'S\s+S', flat) or re.sub(r'[S\s\[\](),]', '', flat):
            return False
    return True


def guard_piece(code):
    """True when a string in the code is a guarded word (git, push, deploy, migrate, publish, security, fly, prisma, npm, ...) or a
    piece of one (`'g' + 'it'`, `'secu'`, `'pu' + 'sh'`), or the code decodes or rebuilds strings (chr, base64, ...)."""
    if OBFUSC_RE.search(code):
        return True
    for m in LIT_ALL_RE.finditer(code):
        body = m.group(0).lstrip('rRbBuU')[1:-1].lower()
        if any(t in GUARDED_WORDS for t in re.split(r'[^a-z0-9]+', body)):
            return True
        word = body.strip()
        if len(word) >= 2 and any(word in g for g in GUARDED_WORDS):
            return True
    return bool(re.search(r"""['"][a-z]['"]\s*\+|\+\s*['"][a-z]['"]""", code))


def code_scan(code, kind, here, scan, depth, seen):
    """The commands in the text of a program that an interpreter runs. When the code has a call that runs a command (os.system,
    subprocess.run, execSync, system, ...), each string in the code, each list of strings joined and the strings in a row are
    read as a command. A call whose arguments build the command out of pieces (a + b, chr, base64, f-strings, .format) cannot
    be read: it is denied. Only the arguments of such a call are looked at for pieces, so `print(f'{n} commits')` after a
    `subprocess.check_output(['git', 'log'])` is fine. Code that runs no command is not read."""
    runners = runner_args(code, kind)
    if not runners:
        return
    calls = [t for t, _ in runners]
    if PIECES_RE.search(' '.join(t for t, strong in runners if strong)):
        scan.cannot('code that builds a command out of pieces and runs it', PLAIN_CODE)
    elif not all(plain_call(t) for t in calls) and guard_piece(code):   # a command from variables, with a piece of a guarded word in the code
        scan.cannot('code that runs a command it builds from parts, and has a part of a guarded word in it', PLAIN_CODE)
    lits = [(m.group(1) if m.group(1) is not None else m.group(2)) for m in LITERAL_RE.finditer(code)]
    cands = list(lits)
    for m in LIST_RE.finditer(code):
        cands.append(' '.join((a if a is not None else b) for a, b in LITERAL_RE.findall(m.group(1))))
    cands += [' '.join(lits[i:i + 12]) for i in range(min(len(lits), 30))]   # strings in a row: spawnSync('git', ['push', ...])
    sub = Scan()
    for c in cands[:80]:
        if c.strip():
            analyze(c, here, sub, None, depth + 1, seen)
    scan.absorb(sub)


def read_script(path):
    """The text of a script file (comment lines taken out), or None when it cannot be read: not a file, too big, no access."""
    try:
        if not os.path.isfile(path):
            return None
        with open(path, 'rb') as f:
            raw = f.read(MAX_SCRIPT + 1)
    except OSError:
        return None
    if len(raw) > MAX_SCRIPT:
        return None
    return '\n'.join(l for l in raw.decode('utf-8', 'replace').splitlines() if not l.lstrip().startswith('#'))


def script_arg(prog, words):
    """The file that a shell is told to run: `source f`, `. f`, `bash [options] f`. None when there is none. '<' says that the
    script comes from somewhere else (`bash <(...)`, `source <(...)`)."""
    rest = words[1:]
    if prog in ('source', '.'):
        return next((w for w in rest if not w.startswith('-')), None)
    if prog in SC.SHELLS:
        i = 0
        while i < len(rest):
            w = rest[i]
            if w in ('-o', '+o', '-O', '+O') or w == '--rcfile' or w == '--init-file':
                i += 2
            elif re.match(r'^[-+]\w*c\w*$', w) or w == '-s':
                return None   # -c is read by shell_commands.py; -s reads the commands from the input
            elif w.startswith(('-', '+')):
                i += 1
            elif w.startswith('<<'):
                return None   # a heredoc or a here-string: shell_commands.py reads it
            elif w == '<':
                return rest[i + 1] if i + 1 < len(rest) else '<'   # bash < file; `bash <(...)` is cut at the (, and has no file
            elif w.startswith('<'):
                return '<'
            else:
                return w
    return None


def script_scan(prog, name, words, here, scan, depth, seen, strict):
    path = join_dir(here, name) if name != '<' else UNKNOWN
    text = None if path == UNKNOWN else read_script(path)
    if text is None:
        if strict:
            scan.cannot('a script file that the guard cannot open (%s)' % name[:50],
                        'run what the script does as commands in the Bash call, written out in plain form, one by one')
        return
    if path in seen:
        return
    if depth >= SCRIPT_DEPTH:   # a chain of script files deeper than the guard reads is not allowed: fail closed
        scan.cut.append(path)
        return
    sub = Scan()
    analyze(text, here, sub, None, depth + 1, seen + (path,))
    scan.absorb(sub)


# Setup lines that put a tool's shell functions in place: eval "$(pyenv init -)". The command inside is known, so they are
# let through; any other eval of a substitution cannot be read.
SETUP_EVAL_RE = re.compile(r'''\beval\s+"?\$\(\s*(?:(?:pyenv|rbenv|nodenv|goenv|jenv)\s+(?:init|virtualenv-init)\b[^()`$"';|&]*|'''
                           r'''ssh-agent(?:\s+-s)?|brew\s+shellenv|direnv\s+(?:hook|export)\s+\w+|fnm\s+env[^()`$"';|&]*|'''
                           r'''zoxide\s+init\s+\w+|starship\s+init\s+\w+|mise\s+activate\s+\w+)\s*\)"?''')
WHICH_RE = re.compile(r'"?\$\(\s*(?:which|command\s+-v|type\s+-p)\s+([\w.+-]+)\s*\)"?')   # $(which python3) names the program
AWKS = ('awk', 'gawk', 'mawk', 'nawk')
FIND_EXEC = ('-exec', '-execdir', '-ok', '-okdir')
STRING_RE = re.compile(r'"((?:[^"\\]|\\.)*)"')
AWK_REGEX_RE = re.compile(r'(^|[~!(,{;&|=]\s*|\n\s*)/(?:[^/\\\n]|\\.)*/')
AWK_PLAIN = 'write the git, gh or deploy command out in the Bash command itself, or give awk the whole command as one string'


def absorb_all(scan, sub):
    """What a command that a wrapper runs adds to scan, including what the guard cannot read in it."""
    scan.absorb(sub)
    for what, how in sub.unclear:
        scan.cannot(what, how)


def nested_command(text, here, scan, depth, seen, fed=False):
    """Reads text as a Bash command line that a wrapper runs (`xargs sh -c <text>`, `find -exec sh -c <text>`). With fed, and
    when the text takes the input of xargs (`{}`, `$1`, `$@`), a push in it is read as `--all`, as `xargs git push` is."""
    sub = Scan()
    analyze(text, here, sub, None, depth + 1, seen)
    if fed and re.search(r'\{\}|\$[@*0-9]|\$\{', text):   # the input of xargs reaches the text only by {} or $1, $@
        sub.pushes = [(f, fed_args(a)) for f, a in sub.pushes]
        for f, a in sub.pushes:
            sub.actions |= push_actions(a, f)
    absorb_all(scan, sub)


def shell_c_text(words):
    for k, w in enumerate(words[1:-1], 1):
        if re.match(r'^-\w*c$', w):
            return words[k + 1]
    return None


def find_commands(words):
    """The commands that `find` runs: the words after -exec, -execdir, -ok or -okdir up to `;` or `+` (or the end)."""
    out, i = [], 0
    while i < len(words):
        if words[i] in FIND_EXEC:
            j = i + 1
            while j < len(words) and words[j] not in (';', '+'):
                j += 1
            if j > i + 1:
                out.append(words[i + 1:j])
            i = j
        i += 1
    return out


def awk_programs(words):
    """The awk program texts on the command line: the first word that is no option, or the files of -f, or the value of -e."""
    progs, i, rest = [], 1, words
    skip_value = ('-F', '-v', '-f', '-e', '--field-separator', '--assign', '--file', '--source', '-i', '-l', '-W')
    got = False
    while i < len(rest):
        w = rest[i]
        if w == '--':
            i += 1
            break
        if w in ('-f', '--file') and i + 1 < len(rest):
            text = read_script(rest[i + 1])
            progs.append(text or '')
            got = True
            i += 2
        elif w in ('-e', '--source') and i + 1 < len(rest):
            progs.append(rest[i + 1])
            got = True
            i += 2
        elif w in skip_value:
            i += 2
        elif w.startswith('-') and w != '-':
            i += 1
        else:
            break
    if not got and i < len(rest):
        progs.append(rest[i])
    return progs


def awk_scan(code, here, scan, depth, seen):
    """The commands in an awk program: system("<cmd>"), `"<cmd>" | getline` and `print | "<cmd>"` when the command is one
    string. When it is built from pieces (`system("git push " $1)`, `cmd | getline`), the guard cannot read it and denies it.
    A string piped into `sh`, `bash` or `zsh` is read as commands together with all the strings of the program."""
    masked = STRING_RE.sub(lambda m: '"' + '_' * len(m.group(1)) + '"', code)
    masked = AWK_REGEX_RE.sub(lambda m: m.group(1) + '/' + '_' * (len(m.group(0)) - len(m.group(1)) - 2) + '/', masked)
    cands, bad, shell = [], False, False

    def literal(a, b):
        """The text of masked[a:b] when it is exactly one string, else None."""
        seg = masked[a:b]
        return code[a:b].strip()[1:-1] if re.fullmatch(r'\s*"_*"\s*', seg) else None
    for m in re.finditer(r'\bsystem\s*\(', masked):   # system(<one string>)
        depth_p, j = 1, m.end()
        while j < len(masked) and depth_p:
            depth_p += {'(': 1, ')': -1}.get(masked[j], 0)
            j += 1
        text = literal(m.end(), j - 1) if not depth_p else None
        if text is None:
            bad = True
        else:
            cands.append(text.strip().replace('\\"', '"'))
    for m in re.finditer(r'(?<!\|)\|&?(?!\|)', masked):
        g = re.match(r'\s*getline\b', masked[m.end():])
        if g:   # "<cmd>" | getline
            before = masked[:m.start()].rstrip()
            lit = re.search(r'"_*"$', before)
            lead = before[:lit.start()].rstrip() if lit else ''
            if lit and (not lead or lead[-1] in '{;(}'):
                cands.append(code[lit.start() + 1:lit.end() - 1].replace('\\"', '"'))
            else:
                bad = True
        else:   # print | "<cmd>"
            t = re.match(r'\s*("_*")\s*(?=[;}\n)]|$)', masked[m.end():])
            if t:
                start = m.end() + t.start(1)
                text = code[start + 1:start + len(t.group(1)) - 1].replace('\\"', '"')
                cands.append(text)
                shell = shell or (bool(text.split()) and os.path.basename(text.split()[0]) in SC.SHELLS)
            else:
                bad = True
    if shell:   # the shell reads what awk prints: every string of the program may be a command
        cands += [mm.group(1).replace('\\"', '"') for mm in STRING_RE.finditer(code)]
    if bad:
        scan.cannot('awk code that builds a command out of pieces and runs it', AWK_PLAIN)
    sub = Scan()
    for c in cands[:80]:
        if c.strip():
            analyze(c, here, sub, None, depth + 1, seen)
    absorb_all(scan, sub)


def deploy_migrate(prog, words, scan):
    pos = positionals(words)
    for p, subs, flags in DEPLOY:
        if prog == p and starts_with_subs(pos, subs) and (not flags or has_flag(words, flags)):
            scan.actions.add('deploy')
    if prog in DEPLOY_ANY and 'deploy' in pos:
        scan.actions.add('deploy')
    for progs, starts, needs_run in SCRIPTS:
        if prog in progs:
            if needs_run is None:
                names = pos[1:] if pos[:1] == ['run'] else pos[:1]
            else:
                names = pos[1:] if needs_run and pos[:1] == ['run'] else ([] if needs_run else pos)
            if any(n.lower().startswith(starts) for n in names):
                scan.actions.add('deploy')
    for p, subs in MIGRATE:
        if prog == p and starts_with_subs(pos, subs):
            scan.actions.add('migrate')


def scan_step(step, aliases, scan, depth, seen, deep=False):
    """Adds what one command of a Bash command line does to scan."""
    words, fed = unwrap(step.words)
    if not words:
        return
    prog = os.path.basename(words[0])
    if words != step.words:   # a wrapper was looked through: its command may start with a prefix again (xargs sudo bash -c)
        words = raw_words(SC.strip_prefix(shlex.join(words))) or words
        prog = os.path.basename(words[0])
    deep = deep or words != step.words   # a command that a wrapper (xargs, find -exec) runs: shell_commands.py did not read inside it
    if prog == 'eval' and any('$(' in w or '`' in w for w in words[1:]):   # eval runs the output of a substitution (a known setup line was cut out first)
        scan.cannot('a $( ) or backtick substitution where the name of the command should be',
                    'write the program name out (for example `python3 -m pytest`), or set the variable to its value in the same '
                    'command line (`PYTHON=python3; $PYTHON -m pytest`)')
        return
    if ('$' in prog or '`' in prog) and (deep or SC.guard_piece([prog] + [w for w in words[1:] if re.fullmatch(r'[A-Za-z][\w-]*', w)])):
        # a variable the line did not set, or a substitution, is the name of the command. SC.unreadable() has already denied that
        # on a line with a guarded word; a run-time name that stands alone at the top (`"$PYTHON" tools/x.py`, `$EDITOR file`)
        # is let through. What a wrapper runs (xargs $x, find -exec) is not: that text is unknown.
        what = ('a $( ) or backtick substitution where the name of the command should be' if words[0] in ('$', '`')
                or words[0].startswith(('$(', '`')) else 'a command name that is a variable (%s)' % words[0][:30])
        scan.cannot(what, 'write the program name out (for example `python3 -m pytest`), or set the variable to its value in the same '
                          'command line (`PYTHON=python3; $PYTHON -m pytest`)')
        return
    step_kit(step, scan)
    if prog == 'git':
        gcwd, sub, args = git_split(words, step.here, aliases, 0, step.gitdir)
        folder = join_dir(step.here, gcwd) if gcwd else step.here
        if sub == 'push':
            args = fed_args(args) if fed else args
            scan.pushes.append((folder, args))
            scan.actions |= push_actions(args, folder, scan)
        return
    if deep and prog in SC.SHELLS and shell_c_text(words):   # xargs sh -c "<cmd>", find -exec sh -c "<cmd>"
        nested_command(shell_c_text(words), step.here, scan, depth, seen, fed)
    if prog == 'find':   # find ... -exec <cmd> {} \;
        for cmd in find_commands(words):
            scan_step(Step(shlex.join(cmd), cmd, step.here, step.gitdir, step.env), aliases, scan, depth, seen, True)
    if prog in AWKS:
        for code in awk_programs(words):
            awk_scan(code, step.here, scan, depth, seen)
    if prog in ('source', '.') or prog in SC.SHELLS:
        name = script_arg(prog, words)
        if name:
            script_scan(prog, name, words, step.here, scan, depth, seen, True)
    elif prog.endswith(('.sh', '.bash', '.zsh')) and '/' in words[0]:   # ./push.sh: read when it can be, no deny when it cannot
        script_scan(prog, words[0], words, step.here, scan, depth, seen, False)
    if interp(prog):
        for code in inline_codes(prog, words):
            code_scan(code, interp(prog), step.here, scan, depth, seen)
    if dry_run(words):
        return
    if prog == 'gh':
        acts = gh_actions(words)
        if 'merge' in acts:
            scan.merges.append((words, step.here))
        scan.actions |= acts
        return
    deploy_migrate(prog, words, scan)


def interpreter_inputs(cmd, cwd, scan, depth, seen):
    """The text that a heredoc or a here-string gives to python, node and the like (`python3 <<EOF`, `node <<< "..."`)."""
    if '<<' not in cmd:
        return
    _, bodies = SC.heredocs(cmd) if '<<' in cmd else (cmd, [])
    for head, body in bodies:
        for part in SC.commands(head, None, 4):
            words = raw_words(SC.strip_prefix(part))
            if words and interp(os.path.basename(words[0])):
                code_scan(body, interp(os.path.basename(words[0])), cwd or os.getcwd(), scan, depth, seen)
    for part in SC.commands(cmd, None, 4):
        words = raw_words(SC.spaced(SC.strip_prefix(part)))
        if words and interp(os.path.basename(words[0])) and '<<<' in words[1:-1]:
            code_scan(words[words.index('<<<') + 1], interp(os.path.basename(words[0])), cwd or os.getcwd(), scan, depth, seen)


def analyze(cmd, cwd, scan, note=None, depth=0, seen=()):
    """Adds what a Bash command line (or a text read from inside it) does to scan. At the top (depth 0) it also holds the forms
    that cannot be read: eval and shell -c nested 5 levels deep, a backtick substitution as the name of a command."""
    if not isinstance(cmd, str) or not cmd.strip():
        return
    if depth == 0:
        cmd = cmd.replace('>|', '>')   # shell_commands.py cuts the line at |, so `> file` and `>| file` must read the same
        cmd = SETUP_EVAL_RE.sub('true', WHICH_RE.sub(r'\1', cmd))   # eval "$(pyenv init -)", $(which python3) x.py
        for text, d in nested_texts(cmd):
            if d > 4:
                scan.cannot('commands nested more than 4 levels deep (eval or bash -c inside eval or bash -c)',
                            'write the command out in plain form, with no nesting')
                break
            if backtick_name(text):
                scan.cannot('a backtick substitution as the name of a command', 'write the command name out, with no backticks')
                break
    aliases = line_aliases(cmd, cwd, note)
    opaque, homes = False, set()
    if 'xargs' in cmd:   # xargs hands words to a command: any word of the line that names the Kit's folder may be one of them
        scan.line_kit = any(names_kit(w, st.here) for st in walk(cmd, cwd, note) for w in st.words[1:])
    for step in walk(cmd, cwd, note):
        scan_step(step, aliases, scan, depth, seen)
        inner = unwrap(step.words)[0]
        w0 = os.path.basename(inner[0]) if inner else ''
        opaque = opaque or w0 in OPAQUE or bool(interp(w0))
        homes.add(step.here)
    interpreter_inputs(cmd, cwd, scan, depth, seen)
    flat = flatten_subst(cmd) if '$(' in cmd or '`' in cmd or '${' in cmd or "$'" in cmd else cmd
    if flat != cmd:   # a path with a substitution in it: read again with the substitution put out (see flatten_subst)
        for step in walk(flat, cwd, note):
            step_kit(step, scan)
    if re.search(r'\b(?:for|select|read)\b|=\s*"?(?:\$\(|`)', cmd):   # a variable that a loop, read or substitution sets: see kit_taint
        for step in walk(flat, cwd, note, kit_taint(cmd, cwd)):
            step_kit(step, scan)
    if SERVICE in cmd:
        scan.keys.append("the Kit's Keychain item")
    text = cmd
    for ok in scan.hook_ok:
        text = text.replace(ok, ' ')
    if opaque and code_names_kit(text):
        scan.writes.append("the Kit's folder by a program that can write a file (python, node, awk and the like)")


# ---- the Kit's folder, its Keychain item and its hooks: no session tool may touch them ----
# A list of the commands that write a file is never complete (mv into a folder, tar -C, rsync, a hard link, sort -o,
# git --output, ...). So the rule is the other way round: a command that names the Kit's folder passes only when its program
# is on a short list of readers that cannot write (STRICT_READ). Behind it, the approvals are signed with a key that is in the
# Keychain (see signing_key), so a file that got there some other way is no approval.

APPROVAL_NAMES = {n + suf for n in ('prod-approvals.json', 'prod-used.json') for suf in ('', '.lock', '.tmp')}
STATE_NAMES = {'state.json' + suf for suf in ('', '.lock', '.tmp')}
STRICT_READ = {'cat', 'head', 'tail', 'less', 'grep', 'jq', 'ls', 'wc', 'stat', 'file', 'sed', 'echo', 'printf'}
SWITCH_FLAGS = ('--prod', '--orchestrator', '--remove')
KEYCHAIN_SUBS = ('find-generic-password', 'find-internet-password', 'delete-generic-password', 'add-generic-password',
                 'set-generic-password-partition-list', 'delete-internet-password', 'add-internet-password')
KIT_TEXT_RE = re.compile(r'^[~/$.][^\n]*(?:^|/)SttarkClaudeKit(?:/|$)')


def kit_real():
    return _rp(DIR)


def in_kit(full):
    """True when the path is the Kit's folder or in it (after symlinks)."""
    try:
        rp, kit = _rp(full).lower(), kit_real().lower()   # the Mac's volume does not tell letter case apart
    except (OSError, ValueError):
        return False
    return rp == kit or rp.startswith(kit + os.sep)


def is_protected(full):
    """For the file tools: the Kit's state.json, the approvals file (and their .lock and .tmp), the request files and the
    Kit's hooks. The rest of the Kit's folder (the day log, the orchestrator's notes) stays open to Write and Edit."""
    try:
        rp, kit = _rp(full), kit_real()
    except (OSError, ValueError):
        return False
    prod, hooks = _rp(PRODDIR), _rp(HOOKSDIR)
    return ((os.path.dirname(rp) == kit and os.path.basename(rp) in STATE_NAMES | APPROVAL_NAMES)
            or any(rp == d or rp.startswith(d + os.sep) for d in (prod, hooks)))


SUBST = '__KITSUBST__'   # in the second reading of a line (flatten_subst), what a $( ) or backtick substitution that cannot be told stands for
DYN_RE = re.compile(r'[*?\[{`$]|~[+-]|' + SUBST)
SIMPLE_WORD_RE = re.compile(r'^[A-Za-z0-9_./~+@:%-]+$')


def sub_value(inner):
    """What a substitution `$(inner)` is, when it can be told without running anything: `pwd` is the folder, `echo kit` and
    `printf kit` are their words. None when it cannot be told."""
    inner = inner.strip()
    if re.fullmatch(r'pwd(?:\s+-[LP])?', inner):
        return '$PWD'
    m = re.match(r'^(echo|printf)\s+(.*)$', inner, re.S)
    if not m:
        return None
    try:
        words = shlex.split(m.group(2))
    except ValueError:
        return None
    if m.group(1) == 'echo':
        words = [w for w in words if not re.fullmatch(r'-[neE]+', w)] if words[:1] and re.fullmatch(r'-[neE]+', words[0]) else words
    elif words[:1] in (['%s'], ['%s\\n'], ['%s\n']):
        words = words[1:]
    return ' '.join(words) if words and all(SIMPLE_WORD_RE.match(w) and '%' not in w for w in words) else None


def flatten_subst(cmd):
    """The command line with each $( ) and backtick substitution (and each ${...} that is no plain name) put out of it: the splitter
    cuts a substitution out of the word it is in (`cp x $(echo kit)/` reads as `cp x $`), so a path with one cannot be read from
    its parts. `$(pwd)` becomes $PWD, `$(echo kit)` becomes kit, any other one becomes SUBST. Text in single quotes is kept."""
    out, i, n, quote = [], 0, len(cmd), None
    while i < n:
        c = cmd[i]
        if quote == "'":
            out.append(c)
            quote = None if c == "'" else quote
            i += 1
            continue
        if c == '\\' and i + 1 < n:
            out.append(cmd[i:i + 2])
            i += 2
            continue
        if c == "'" and quote is None:
            quote = "'"
        elif c == '"':
            quote = None if quote == '"' else '"'
        elif c == '$' and cmd.startswith('$(', i):
            depth, j, q = 1, i + 2, None
            while j < n and depth:
                d = cmd[j]
                if q:
                    q = None if d == q else q
                    j += 2 if d == '\\' and q == '"' else 1
                    continue
                if d in '\'"':
                    q = d
                elif d == '(':
                    depth += 1
                elif d == ')':
                    depth -= 1
                j += 1
            inner = cmd[i + 2:j - 1] if depth == 0 else cmd[i + 2:]
            value = None if inner.startswith('(') else sub_value(inner)
            out.append(value if value is not None else SUBST)
            i = j if depth == 0 else n
            continue
        elif c == '`':
            j = cmd.find('`', i + 1)
            inner = cmd[i + 1:j] if j > i else cmd[i + 1:]
            value = sub_value(inner)
            out.append(value if value is not None else SUBST)
            i = j + 1 if j > i else n
            continue
        elif c == '$' and cmd.startswith("$'", i) and quote is None:   # $'k'it is kit: the splitter reads it as $kit
            i += 1
            continue
        elif c == '$' and cmd.startswith('${', i):
            j = cmd.find('}', i)
            if j > i and not re.fullmatch(r'\w+', cmd[i + 2:j]):
                out.append(SUBST)
                i = j + 1
                continue
        out.append(c)
        i += 1
    return ''.join(out)


def brace_expand(word, budget=None):
    """The words that Bash makes of a word with braces: {a,b}, {1..3}, {a..c}, nested. A word with no brace expansion is itself.
    At most 64 words (a bigger one is left as it is)."""
    budget = [64] if budget is None else budget
    start, depth = None, 0
    for i, c in enumerate(word):
        if c == '{':
            if depth == 0:
                start = i
            depth += 1
        elif c == '}' and depth:
            depth -= 1
            if depth == 0:
                inner = word[start + 1:i]
                parts, d, cur = [], 0, ''
                for ch in inner:
                    if ch == '{':
                        d += 1
                    elif ch == '}':
                        d -= 1
                    if ch == ',' and d == 0:
                        parts.append(cur)
                        cur = ''
                    else:
                        cur += ch
                parts.append(cur)
                m = re.fullmatch(r'(-?\d+)\.\.(-?\d+)', inner) or re.fullmatch(r'([a-zA-Z])\.\.([a-zA-Z])', inner)
                if m and len(parts) == 1:
                    a, b = m.groups()
                    if a.lstrip('-').isdigit():
                        a, b = int(a), int(b)
                        parts = [str(x) for x in (range(a, b + 1) if a <= b else range(a, b - 1, -1))][:64]
                    else:
                        a, b = ord(a), ord(b)
                        parts = [chr(x) for x in (range(a, b + 1) if a <= b else range(a, b - 1, -1))]
                if len(parts) > 1:
                    budget[0] -= len(parts)
                    if budget[0] < 0:
                        return [word]
                    out = []
                    for p in parts:
                        out += brace_expand(word[:start] + p + word[i + 1:], budget)
                    return out
    return [word]


def kit_parts():
    return [x.lower() for x in kit_real().split(os.sep) if x]


def is_anc(full):
    """True when the path is a folder that holds the Kit's folder (the Application Support folder, ~/Library, the home folder, /)."""
    try:
        rp, kit = _rp(full).lower().rstrip('/'), kit_real().lower()
    except (OSError, ValueError):
        return False
    return kit.startswith(rp + os.sep)


GLOB_SEEN = [0, None]   # the directory entries that glob expansion has looked at in this run, and the time it has to end
GLOB_ENTRIES, GLOB_SECONDS = 20000, 1.0


def glob_left():
    """False once the expansion of globs on disk has used its budget in this run (20000 directory entries or one second)."""
    GLOB_SEEN[0] += 1
    if GLOB_SEEN[1] is None:
        GLOB_SEEN[1] = time.time() + GLOB_SECONDS
    return GLOB_SEEN[0] <= GLOB_ENTRIES and (GLOB_SEEN[0] % 256 or time.time() <= GLOB_SEEN[1])


def expand_glob(pattern):
    """The paths that an absolute glob pattern matches, by a walk that looks at no more directory entries than glob_left() allows
    (glob.iglob lists a whole folder first: /tmp can have a million names). When the budget is used up the expansion stops: the
    paths found so far are the answer. It is only a way to find a link to the Kit's folder; the pattern was matched against the
    Kit's real path before."""
    level = ['/']
    for part in pattern.strip('/').split('/'):
        nxt = []
        for base in level:
            if not any(c in part for c in '*?['):
                nxt.append(os.path.join(base, part))
                continue
            try:
                with os.scandir(base) as entries:
                    for e in entries:
                        if not glob_left():
                            return
                        if fnmatch.fnmatchcase(e.name, part) and (part.startswith('.') or not e.name.startswith('.')):
                            nxt.append(e.path)
            except OSError:
                pass
        level = nxt[:400]
    yield from level


@functools.lru_cache(maxsize=4096)
def alt_names_kit(alt, here, anc=False):
    """True when this word (braces already expanded) may be, or be in, the Kit's folder (with `anc`: or a folder that holds it). A glob is matched part by part against
    the Kit's real path and expanded in the folder (so a link to the Kit is found); an unknown start (a substitution, `~user`,
    an unknown folder) has to match the end of the Kit's path; $PWD and ~+ are the folder the command runs in; any other variable
    is read from the hook's own environment (an unset one is empty, as in the shell)."""
    known = here != UNKNOWN and not dir_unknown(here)
    anyprefix = False

    def var(m):
        nonlocal anyprefix
        name = m.group(1) or m.group(2)
        if name == 'PWD':
            if known:
                return here
            anyprefix = True
            return SUBST
        if name == 'OLDPWD':
            anyprefix = True
            return SUBST
        return os.environ.get(name, '')
    word = VAR_RE.sub(var, alt)
    if word.startswith('~+'):
        word = (here if known else SUBST) + word[2:]
        anyprefix = anyprefix or not known
    elif word.startswith('~-') or (word.startswith('~') and not word.startswith('~/') and word != '~'):
        word, anyprefix = SUBST + (word[word.find('/'):] if '/' in word else ''), True   # ~user, ~-: not known
    else:
        word = os.path.expanduser(word)
    word = word.replace('$', '')
    lead = word.startswith(SUBST)   # the first part is a substitution: it can be any start of a path
    if not word.startswith('/') and not lead:
        if known:
            word = os.path.join(here, word)
        else:
            anyprefix = True   # a relative word in a folder that is not known: it may be in any folder
    parts = []
    for x in word.split('/'):
        if x in ('', '.'):
            continue
        if x == '..':
            if parts and parts[-1] != SUBST:
                parts.pop()
            continue
        parts.append(x)
    if len(parts) > 12:
        return False
    isglob = [any(c in x for c in '*?[') or SUBST in x for x in parts]
    if not any(isglob) and not lead and not anyprefix:
        path = '/' + '/'.join(parts)
        return (bool(parts) and in_kit(path)) or (anc and is_anc(path))
    pats = [x.replace(SUBST, '*') for x in parts]
    kp = kit_parts()
    if not lead and not anyprefix:
        k = 0   # the real path of the static start (/var is /private/var), then the pattern parts
        while k < len(pats) and not isglob[k]:
            k += 1
        head = [x for x in _rp('/' + '/'.join(pats[:k])).split('/') if x] if k else []
        low = [x.lower() for x in head + pats[k:]]
        if len(low) >= len(kp) and all(fnmatch.fnmatchcase(kp[i], low[i]) for i in range(len(kp))):
            return True
        if anc and len(low) < len(kp) and all(fnmatch.fnmatchcase(kp[i], low[i]) for i in range(len(low))):
            return True   # the pattern may be a folder that holds the Kit's folder
        for i in range(k, len(pats)):   # expand the glob in the folder: a link to the Kit has another name
            if isglob[i]:
                pre = '/' + '/'.join(pats[:i + 1])
                for n, m in enumerate(expand_glob(pre)):
                    if n > 200:
                        break
                    if in_kit(m) or (anc and is_anc(m)):
                        return True
        return False
    seq = [x.lower() for x in (pats[1:] if lead else pats)]
    if sum(len(re.sub(r'[*?\[\]]', '', x)) for x in seq) < 3:   # `*` or `*"$w"*` after cd "$X" says nothing about the Kit: it needs 3 letters of a name
        return False
    for j in range(len(kp)):   # the unknown start takes the first j parts of the Kit's path; the rest must match the end of it
        tail = kp[j:]
        if seq and len(seq) >= len(tail) and all(fnmatch.fnmatchcase(tail[i], seq[i]) for i in range(len(tail))):
            return True
        if anc and seq and len(seq) < len(tail) and all(fnmatch.fnmatchcase(tail[i], seq[i]) for i in range(len(seq))):
            return True
    return False


def dyn_names_kit(tok, here, anc=False):
    """names_kit for a word with a glob, a brace, a variable, ~+ or a substitution."""
    if re.search(r'\s', tok) and '/' not in tok:   # a commit message or an argument of text, not a path
        return False
    return any(alt_names_kit(alt, here, anc) for alt in brace_expand(tok)[:64])


def names_kit(tok, here, anc=False):
    """True when a word of a command (a path, a redirect target, `--output=path`, `of=path`) is, or may be, in the Kit's
    folder (with `anc`: or a folder that holds it). A name that is not known (a variable that the line did not set, a glob) counts only when its last part is the
    approvals file. A word with spaces that does not start like a path (a commit message) is text, not a path."""
    tok = tok.strip()
    if tok.startswith('-') and '=' in tok:
        tok = tok.split('=', 1)[1]
    elif tok.startswith('of='):
        tok = tok[3:]
    if not tok or tok.startswith('-'):
        return False
    if tok.rstrip('/').rsplit('/', 1)[-1] in APPROVAL_NAMES:
        return True
    if DYN_RE.search(tok):
        return dyn_names_kit(tok, here, anc)
    full = join_dir(here, tok)
    if full == UNKNOWN:
        return False
    return in_kit(full) or (anc and is_anc(full)) or bool(KIT_TEXT_RE.match(tok))


def code_names_kit(text):
    """For code the guard cannot read (python, node, awk and the like): True when its text names the Kit's folder, the
    approvals file, the Keychain item, or reads Keychain items. Code that only SETS STTARK_KIT_DIR=<scratch folder> (every
    test of the Kit does) is no mark; code that reads it is."""
    marks = (DIR, kit_real(), 'prod-approvals', 'prod-used', 'Application Support/SttarkClaudeKit', '/SttarkClaudeKit/',
             SERVICE, 'find-generic-password', 'find-internet-password', 'dump-keychain')
    return any(m in text for m in marks) or bool(re.search(r'''STTARK_KIT_DIR(?!=|['"]?\]?\s*=[^=])''', text))


def punct_words(part):
    try:
        return fast_split(part, punct=True)
    except ValueError:
        return part.split()


def split_redirects(toks, part=''):
    """(the words, the files that `>`, `>>`, `>|`, `&>` write) of a command's words from punct_words. A number glued to the front of a
    redirect (`2>/dev/null`, `1>&2`, `2>&1`) is the file descriptor, not a word: it is left out of the words (`part`, the text of the
    command, tells a glued `2>` from a word `2` that has a space before the `>`)."""
    args, targets, i = [], [], 0
    ops = set('<>|&;()')
    while i < len(toks):
        t = toks[i]
        if t and set(t) <= ops:
            if '>' in t and i + 1 < len(toks):
                targets.append(toks[i + 1])
            i += 2 if i + 1 < len(toks) and not (set(toks[i + 1]) <= ops) else 1
            continue
        if (t.isdigit() and i + 1 < len(toks) and toks[i + 1] and set(toks[i + 1]) <= ops and set(toks[i + 1]) & set('<>')
                and re.search(r'(?<![^\s;&|(])' + t + r'[<>]', part)):
            i += 1
            continue
        args.append(t)
        i += 1
    return args, targets


def strict_ok(prog, rest):
    """True when this reader, with these options, cannot write a file: sed without -i or a w/e command, less without -o/-O."""
    if prog == 'sed':
        script = next((a for a in rest if not a.startswith('-')), '')
        return not (any(re.match(r'^-[A-Za-z]*i', a) or a.startswith('--in-place') for a in rest)
                    or re.search(r'(?:^|[;{}/\s])[we]\s+\S', script))
    if prog == 'less':
        return not any(re.match(r'^-[A-Za-z]*[oO]', a) or a.startswith(('--log-file', '--LOG-FILE')) for a in rest)
    return True


SEC_VALUE = 'aCcDGjlst'   # the options of `security find-generic-password` and its kin that take a value
SEC_NO_FILTER = ('dump-keychain', 'export')   # these read or export items, whatever their options


def security_risk(args, part):
    """True for a `security` call (words after the program name) that can read or export a generic password or another Keychain
    item without a service that the guard can read in the text and that is not the Kit's: the interactive mode (`-i`, `-p`),
    commands that come from a heredoc or a here-string, `dump-keychain`, `export`, and the find, add, delete and
    partition-list commands with no `-s`, or with a `-s` that is built at run time ($( ), backticks, ${ }, a variable, base64) or
    that is the Kit's service. Options before the command (`security -q find-generic-password ...`) are looked through."""
    i = 0
    while i < len(args) and args[i].startswith('-') and args[i] != '--':
        if re.match(r'^-[a-zA-Z]*[ip]', args[i]):
            return True   # interactive: it reads its commands from its input, which the guard cannot read
        i += 1
    if '<<' in part:
        return True   # a heredoc or a here-string is what security reads
    sub = args[i] if i < len(args) else ''
    if sub in SEC_NO_FILTER:
        return True
    if sub not in KEYCHAIN_SUBS:
        return False
    services, k = [], i + 1
    while k < len(args):
        a = args[k]
        k += 1
        if a == '--':
            break
        if a.startswith('-') and not a.startswith('--') and len(a) > 1:
            for n, ch in enumerate(a[1:], 1):
                if ch in SEC_VALUE:
                    value = a[n + 1:]
                    if not value and k < len(args):
                        value, k = args[k], k + 1
                    if ch == 's':
                        services.append(value or SUBST)   # no value in the text: a substitution took it
                    break
    if not services:
        return True
    return any(re.search(r'[$`{}\\]|' + SUBST, v) or SERVICE.lower() in v.lower() for v in services)


FOLDER_WRITERS = {'cp', 'mv', 'rsync', 'ditto', 'install', 'tar', 'gtar', 'bsdtar', 'unzip'}
UNZIP_READ = {'-l', '-t', '-p', '-v', '-Z', '-z', '-c'}   # unzip options that list, test or print: nothing is written


def option_value(rest, short, long):
    """The value of the last option `short` (-C dir, -Cdir) or `long` (--directory dir, --directory=dir) in a command's words, or None."""
    val = None
    for i, a in enumerate(rest):
        if a == short or a == long:
            val = rest[i + 1] if i + 1 < len(rest) else val
        elif a.startswith(long + '='):
            val = a[len(long) + 1:]
        elif short and len(short) == 2 and a.startswith(short) and len(a) > 2 and not a.startswith('--'):
            val = a[2:]
    return val


def into_holder(prog, rest, here):
    """True when a command that copies, extracts or moves a whole folder puts it in the Kit's folder or in a folder that holds it
    (Application Support, ~/Library, ~, /): `cp -R x/. ~/Library/Application\\ Support/`, `tar -xf a.tar -C ~/Library`, `unzip a.zip -d ~/Library`,
    `rsync -a x/ ~/Library/`, `ditto x ~/Library/Application\\ Support`, `mv x ~/Library/`. Where the files go is the last word, or the
    value of -t, -C or -d; tar and unzip with no such value extract here (the folder the command runs in), and `.` is here."""
    opts = [a for a in rest if a.startswith('-') and a != '-']
    pos = [a for a in rest if not a.startswith('-') or a == '-']
    shorts = ''.join(a[1:] for a in opts if not a.startswith('--'))
    if prog == 'cp':
        if not ('r' in shorts or 'R' in shorts or 'a' in shorts or '--recursive' in opts or '--archive' in opts):
            return False
        t = option_value(rest, '-t', '--target-directory')
        dests = [t] if t else pos[-1:]
    elif prog == 'mv':
        t = option_value(rest, '-t', '--target-directory')
        dests, srcs = ([t], pos) if t else (pos[-1:], pos[:-1])
        if not any(names_kit(d, here, True) for d in dests):
            return False
        # a file moved into a folder is no folder: only a source that is not an existing plain file (a folder, a glob, a name not yet made) counts
        return any(any(c in x for c in '*?[{$`') or not os.path.isfile(join_dir(here, x)) for x in srcs) if here != UNKNOWN else True
    elif prog in ('rsync', 'ditto'):
        dests = pos[1:]   # an option with a value after the target (`--exclude .git`) must not hide it
    elif prog == 'install':
        if not ('D' in shorts or 'd' in shorts or '-t' in opts or 't' in shorts):
            return False
        t = option_value(rest, '-t', '--target-directory')
        dests = [t] if t else pos[-1:]
    elif prog in ('tar', 'gtar', 'bsdtar'):
        first = rest[0] if rest and not rest[0].startswith('-') else ''
        if not ('--extract' in opts or '--get' in opts or 'x' in first or any(('x' in a[1:]) for a in opts if not a.startswith('--'))):
            return False
        dests = [option_value(rest, '-C', '--directory') or '.']
    else:   # unzip
        if any(a in UNZIP_READ for a in opts):
            return False
        dests = [option_value(rest, '-d', '--none') or '.']
    return any(names_kit(d, here, True) for d in dests)


def step_kit(step, scan):
    """Notes in scan.writes when this command names the Kit's folder and its program is not a plain reader, or redirects into
    it; in scan.keys when it names the Kit's Keychain item or reads Keychain items. The program that reads code (python, node,
    awk) is checked by its text in analyze()."""
    toks = [subst(t, step.env) for t in punct_words(SC.strip_prefix(step.part))]
    args, targets = split_redirects(toks, step.part)
    args, fed = unwrap(args)
    prog = os.path.basename(args[0]) if args else ''
    if SERVICE in step.part or SERVICE in ' '.join(args + targets) or (prog == 'security' and security_risk(args[1:], step.part)):
        scan.keys.append("the Kit's Keychain item")
    if any(os.path.basename(a) == 'install-hooks.py' for a in args) and any(a in SWITCH_FLAGS for a in args):
        scan.writes.append("the guard's switches (install-hooks.py --prod, --orchestrator or --remove)")
    if any(names_kit(t, step.here) for t in targets):
        return scan.writes.append('a file in the Kit\'s folder by a redirect (> or >>)')
    if not args:
        return
    rest = args[1:]
    here_in_kit = step.here != UNKNOWN and in_kit(step.here)
    naming = [a for a in rest if names_kit(a, step.here)]
    first = next((a for a in rest if not a.startswith('-')), '')   # a script of the Kit's own hooks: python3 <kit>/hooks/x.py
    if (prog in SC.SHELLS or interp(prog)) and naming == [first] and first and not any(a in ('-c', '-e') for a in rest):
        full = join_dir(step.here, first)
        if full != UNKNOWN and _rp(full).startswith(_rp(HOOKSDIR) + os.sep):
            scan.hook_ok.append(first)
            return
    if prog in FOLDER_WRITERS and into_holder(prog, rest, step.here):
        return scan.writes.append("the Kit's folder, or a folder that holds it, by `%s`" % prog[:20])
    if prog in OPAQUE or interp(prog):   # code: analyze() reads its text; run in the Kit's folder it can reach any file there
        if here_in_kit or naming:
            scan.writes.append("the Kit's folder by `%s`" % prog[:20])
        return
    if fed and prog not in STRICT_READ and scan.line_kit:   # xargs hands words to a writer, and the line names the Kit's folder
        return scan.writes.append("the Kit's folder by `xargs %s`" % prog[:20])
    if not naming and not here_in_kit:
        return
    if prog in STRICT_READ and strict_ok(prog, rest):
        return
    scan.writes.append("the Kit's folder by `%s`" % (prog[:20] or 'a command'))


def tool_writes(data):
    """The writes of a Write, Edit, MultiEdit or NotebookEdit call to a protected file, and of an MCP tool that writes with a
    path in the Kit's folder in its input."""
    tool, ti, cwd = data.get('tool_name') or '', data.get('tool_input') or {}, data.get('cwd') or os.getcwd()
    if not isinstance(ti, dict):
        return []
    if tool in ('Write', 'Edit', 'MultiEdit', 'NotebookEdit'):
        for k in ('file_path', 'notebook_path', 'path'):
            p = ti.get(k)
            if isinstance(p, str) and p and (is_protected(os.path.join(cwd, os.path.expanduser(p)))
                                              or os.path.basename(p) in APPROVAL_NAMES):
                return ['a file by %s' % tool]
        return []
    if tool.startswith('mcp__') and is_write(tool):
        leaves, stack = [], [ti]
        while stack and len(leaves) < 300:
            x = stack.pop()
            if isinstance(x, str):
                leaves.append(x)
            elif isinstance(x, dict):
                stack += list(x.values())
            elif isinstance(x, list):
                stack += x
        if any(SERVICE in v for v in leaves):
            return ['the Kit\'s Keychain item by an MCP tool']
        return ["a file in the Kit's folder by an MCP tool"] if any(len(v) < 400 and '\n' not in v and names_kit(v, cwd) for v in leaves) else []
    return []


# ---- what each tool call does ----

def line_aliases(cmd, cwd, note=None):
    """{name: value} for each `git config [options] alias.<name> <value>` in a Bash command line. The line runs it before
    the commands after it, so a later `git <name>` is that alias, though git's config does not hold it yet."""
    out = {}
    if not isinstance(cmd, str) or 'alias.' not in cmd.lower():
        return out
    for step in walk(cmd, cwd, note):
        words, _ = unwrap(step.words)
        if not words or os.path.basename(words[0]) != 'git':
            continue
        _, sub, args = git_split(words)
        if sub != 'config':
            continue
        pos, i = [], 0
        while i < len(args):
            if args[i] in ('-f', '--file', '--blob') and i + 1 < len(args):
                i += 2
            elif args[i].startswith('-'):
                i += 1
            else:
                pos.append(args[i])
                i += 1
        if pos[:1] == ['set']:   # `git config set alias.x push`
            pos = pos[1:]
        if len(pos) >= 2 and pos[0].lower().startswith('alias.'):
            out[pos[0][6:].lower()] = pos[1]
    return out


_SCANS = {}   # the Scans of this run by (command, folder): the guard reads a command twice when it is a push to main (the check, then the request)


def command_scan(cmd, cwd, note=None):
    """The Scan of a Bash command line."""
    key = (cmd, cwd) if note is None and isinstance(cmd, str) and (cwd is None or isinstance(cwd, str)) else None
    if key in _SCANS:
        return copy.deepcopy(_SCANS[key])
    scan = Scan()
    if isinstance(cmd, str):
        analyze(cmd, cwd, scan, note)
    if key:
        _SCANS[key] = copy.deepcopy(scan)
    return scan


def command_pushes(cmd, cwd, note=None):
    """(folder, the words after `push`) for each `git push` in a Bash command line, as the guard reads it (an alias for
    push is followed; a push that xargs hands words to is read as `--all`). secret-scan.py uses it."""
    return [(cwd or os.getcwd() if folder == UNKNOWN else folder, args) for folder, args in command_scan(cmd, cwd, note).pushes]


def command_items(cmd, cwd):
    """What the push-main and merge actions of a Bash command line are about:
    {'push-main': [push plan, ...], 'merge': [merge target, ...]}."""
    out = {'push-main': [], 'merge': []}
    scan = command_scan(cmd, cwd)
    for folder, args in scan.pushes:
        if folder != UNKNOWN and 'push-main' in push_actions(args, folder):
            out['push-main'].append(push_plan(args, folder, protected=True))
    for words, here in scan.merges:
        out['merge'].append(merge_target(words, here))
    return out


def tool_scan(data):
    """The Scan of a tool call: a Bash command line, an MCP merge tool, or a write by a file tool or an MCP tool."""
    tool = data.get('tool_name') or ''
    if tool == 'Bash':
        scan = command_scan((data.get('tool_input') or {}).get('command'), data.get('cwd'))
    else:
        scan = Scan()
        if tool.startswith('mcp__') and ''.join(name_words(tool)).endswith(('mergepullrequest', 'pullrequestmerge', 'enableautomerge')):
            scan.actions.add('merge')
    scan.writes += tool_writes(data) if tool != 'Bash' else []
    if scan.cut:
        scan.cannot('a chain of script files deeper than the guard reads (%d levels)' % SCRIPT_DEPTH,
                    'run the commands of the last script in the Bash call, written out in plain form')
    return scan


def name_words(tool):
    return [w.lower() for w in WORD_RE.findall(tool.split('__')[-1])]


def is_write(tool):
    """True for an MCP tool that pass 1 may not use (see READS and STRONG)."""
    if not tool.startswith('mcp__'):
        return False
    words = name_words(tool)
    if '_'.join(words) in READ_OK:
        return False
    # check+in and check+out (check_in, CheckIn) are writes; `checkout` alone is too (get_checkout_status is denied)
    pair = any(a == 'check' and b in ('in', 'out') for a, b in zip(words, words[1:]))
    # an ambiguous word right after and/then/or is a verb that hides behind a read word (get_and_push, show_and_order)
    verb = any(a in JOIN_WORDS and (b in AMBIGUOUS or b in VERB_ONLY) for a, b in zip(words, words[1:])) or (bool(words) and words[0] in VERB_ONLY)
    return pair or verb or not (any(w in READS for w in words) and not any(w in STRONG for w in words))


# ---- approvals ----

def fresh(approvals, sid):
    """The session's approvals that are still valid: {action: time}."""
    t = now()
    return {a: at for a, at in (approvals.get(sid) or {}).items()
            if isinstance(at, (int, float)) and 0 <= t - at <= APPROVAL_SECONDS}


def prune(s):
    t = now()
    ap = s.get('approvals') or {}
    for sid in list(ap):
        ap[sid] = {a: at for a, at in (ap[sid] or {}).items() if isinstance(at, (int, float)) and t - at <= APPROVAL_SECONDS}
        if not ap[sid]:
            del ap[sid]
    s['approvals'] = ap
    sg = s.get('sigs') if isinstance(s.get('sigs'), dict) else {}
    for sid in list(sg):   # a signature lives as long as its approval
        sg[sid] = {a: v for a, v in (sg[sid] or {}).items() if a in ap.get(sid, {})}
        if not sg[sid]:
            del sg[sid]
    s['sigs'] = sg
    for key in ('approval_for', 'classic'):   # what an approval was given for; a push or merge denied with no request file
        m = s.get(key)
        if not isinstance(m, dict):
            s.pop(key, None)
            continue
        for sid in list(m):
            m[sid] = {a: v for a, v in (m[sid] or {}).items()
                      if a in ap.get(sid, {}) or (key == 'classic' and isinstance(v, (int, float)) and t - v <= KEEP)}
            if not m[sid]:
                del m[sid]
        if not m:
            del s[key]
    p2 = s.get('pass2_agent') if isinstance(s.get('pass2_agent'), dict) else {}
    for sid in list(p2):
        at = p2[sid].get('at') if isinstance(p2[sid], dict) else None
        if not isinstance(at, (int, float)) or t - at > KEEP:
            del p2[sid]
    s['pass2_agent'] = p2


def wait_for(s, sid, action):
    x = sessions_of(s).get(sid)
    if isinstance(x, dict):
        x['prod_wait'] = {'action': action, 'at': now()}


# ---- the change summary: request files ----

def digest(*parts):
    return hashlib.sha1(json.dumps(parts, sort_keys=True, default=str).encode()).hexdigest()[:12]


def read_request(path):
    r = load_json(path)
    return r if isinstance(r, dict) else {}


def request_path(req):
    return os.path.join(PRODDIR, str(req.get('id')) + '.json')


def push_request(sid, plans):
    """The request for the pushes to main of one command: every ref they send, and the first one with new commits as
    its head. The id comes from the action, the session and each ref's repo, name on the remote, commit and base (the
    remote ref's old value), so a new commit, or a remote that moved, is a new request."""
    refs = [dict(r, repo=plan['repo']) for plan in plans for r in plan['refs']]
    first = next((r for r in refs if r['head'] and r['head'] != r['base']), refs[0] if refs else None)
    ident = digest('push-main', sid, sorted((r['repo'], r['dst'], r['head'], r['base'], r['delete']) for r in refs))
    return {'id': ident, 'key': ident, 'action': 'push-main', 'session': sid,
            'repo': first['repo'] if first else (plans[0]['repo'] if plans else ''),
            'head': first['head'] if first else '', 'base': first['base'] if first else '',
            'token': first['head'] if first and first['head'] else ident, 'refs': refs, 'pr': None, 'slug': None}


def build_requests(data, actions):
    """{action: request} for the push-main and merge actions of this tool call, with no network and nothing written.
    A push request is complete. A merge request has its key (the session, the repo and the pull request) and its
    targets: finish_request() asks gh for the head, which the id and the token need."""
    sid, tool = data.get('session_id', ''), data.get('tool_name') or ''
    ti = data.get('tool_input') or {}
    if tool == 'Bash':
        items = command_items(ti.get('command'), data.get('cwd'))
    else:
        items = {'push-main': [], 'merge': [mcp_merge_target(ti, data.get('cwd'))]}
    out = {}
    if 'push-main' in actions and items['push-main']:
        out['push-main'] = push_request(sid, items['push-main'])
    if 'merge' in actions and items['merge']:
        out['merge'] = {'action': 'merge', 'session': sid, 'targets': items['merge'],
                        'key': digest('merge', sid, [(t['repo'], t['slug'], t['pr']) for t in items['merge']])}
    return out


def finish_request(req):
    """A merge request gets its head from gh (None of it when gh cannot read the pull request)."""
    if req['action'] != 'merge' or 'items' in req:
        return
    items = []
    for t in req.pop('targets'):
        v = gh_view(t) or {}
        pr = t['pr'] if t['pr'] is not None else (v['number'] if isinstance(v.get('number'), int) else None)
        items.append({'pr': pr, 'slug': t['slug'], 'sel': t['sel'], 'repo': t['repo'],
                      'head': v.get('headRefOid') or '', 'base': v.get('baseRefName') or ''})
    first = items[0]
    ident = digest('merge', req['session'], [(i['repo'], i['slug'], i['pr'], i['head']) for i in items])
    req.update(id=ident, items=items, repo=first['repo'], head=first['head'], base=first['base'], pr=first['pr'],
               slug=first['slug'], refs=[], token=str(first['pr']) if first['pr'] is not None else ident)


def save_request(req):
    """Writes the request file (a summary that is already in it stays) and deletes the old ones. Returns its path."""
    os.makedirs(PRODDIR, exist_ok=True)
    path = request_path(req)
    old = read_request(path)
    if old.get('action') == req['action'] and old.get('session') == req['session']:
        req.update({k: old[k] for k in ('summary', 'approved_at', 'created_at') if k in old})
    req.setdefault('created_at', now())
    req['denied_at'] = time.time()   # the real clock: it orders the denials, and STTARK_PROD_NOW moves only the approvals
    tmp = path + '.tmp'
    with open_out(tmp) as f:
        json.dump(req, f, indent=1)
    os.replace(tmp, path)
    for name in os.listdir(PRODDIR):
        old_path = os.path.join(PRODDIR, name)
        try:
            if name.endswith(('.json', '.tmp')) and time.time() - os.path.getmtime(old_path) > REQUEST_KEEP:
                os.remove(old_path)
        except OSError:
            pass
    return path


def short(req):
    """What the approval holds for, in words: the head's first 7 characters, or the pull request."""
    if req.get('head'):
        return 'head ' + req['head'][:7]
    return 'PR %s' % req['pr'] if req.get('pr') is not None else 'this request'


def request_reason(action, req, path):
    """The deny message for a push to main or a merge that has a request file."""
    what = short(req)
    if req.get('summary'):
        text = ("Production guard: %s needs the person's approval. The change summary for %s is ready (request file %s):\n%s\n"
                'Show the person these bullets. Then ask them to type `approve %s` in this session, and try again within '
                '10 minutes. The approval holds for %s only.' % (action, what, path, req['summary'].get('text', ''), action, what))
    else:
        text = ("Production guard: %s needs the person's approval, and a change summary comes first. Start the agent "
                '`change-summary` with only this request file in its brief, and no description of the change: %s\n'
                'When it returns, show the person its bullets. Then ask them to type `approve %s` in this session, and try '
                'again within 10 minutes. The approval holds for %s only: a new commit needs a new summary.'
                % (action, path, action, what))
    if action == 'merge' and req.get('head'):
        text += (' A `gh pr merge` must carry --match-head-commit %s, so GitHub refuses if the pull request moves: after the '
                 'approval the guard denies it without that flag.' % req['head'])
    return text


def deny(data, action, why, req=None):
    """Denies the tool call. A push to main or a merge has a request file to write first; when that fails, the typed
    approval alone is enough (the old behavior), and the session is marked so that `approve` can say so."""
    sid = data.get('session_id', '')
    path = None
    if req is not None:
        try:
            finish_request(req)
            path = save_request(req)
        except Exception as e:
            log(f'error  request {type(e).__name__}: {e}')
            req = None
    if action == 'pass2':
        reason = ('Pass 1 never writes. Return the PROPOSAL; after the person types `approve pass2`, '
                  'a new pass 2 agent does the approved changes.')
    elif req is not None:
        reason = request_reason(action, req, path)
    else:
        reason = (f"Production guard: {action} needs the person's approval. Ask them to type `approve {action}` "
                  'in this session, then try again within 10 minutes.')
    with state() as s:
        wait_for(s, sid, action)
    if action in NEEDS_SUMMARY and req is None:
        with store() as a:
            a.setdefault('classic', {}).setdefault(sid, {})[action] = now()
    who = data.get('agent_type') or ('agent' if data.get('agent_id') else 'main')
    log(f'deny   {sid[:8]} {who} {action}{" " + req["id"] if req else ""}: {why[:80]}')
    emit({'hookSpecificOutput': {'hookEventName': 'PreToolUse', 'permissionDecision': 'deny',
                                 'permissionDecisionReason': reason}})


WRITE_REASON = ("Production guard: a tool call may not write %s. It is the Kit's own: the approvals, the guard's switches, the "
                "change summaries and the hooks are written by the Kit itself, never by a session. To read a file in the Kit's "
                'folder, use `cat`, `head`, `tail`, `grep`, `jq`, `ls`, `wc`, `stat`, `file` or `sed -n`.')
KEY_REASON = ("Production guard: a tool call may not read or write the guard's signing key in the Keychain. The key signs the "
              "person's typed approvals, so only the person's own message can make one.")
KEYCHAIN_REASON = ("Production guard: the guard cannot read its signing key in the macOS Keychain (%s), so it cannot check the "
                   "person's approval, and it denies this call. Ask the person to unlock the login Keychain (in Terminal: "
                   "`security unlock-keychain ~/Library/Keychains/login.keychain-db`), then to type `approve <action>` again in this "
                   "session, and try again.")
KEYCHAIN_NOTE = ('No approval recorded: the guard cannot read or make its signing key in the macOS Keychain (%s). Unlock the login '
                 'Keychain (in Terminal: `security unlock-keychain ~/Library/Keychains/login.keychain-db`) and type the approval again.')
UNCLEAR_REASON = ('Production guard: the guard cannot read this command (%s), so it cannot tell whether it pushes to main, merges, '
                  'deploys or migrates. Run it in plain form: %s.')


ERROR_REASON = ("Production guard: the guard hit an error (%s) while it read this call. The call names something that a guarded action "
                "uses (a push, a merge, a deploy, a migration, the Keychain or the guard's own files), and the guard cannot tell what "
                "it does, so it denies the call. Run it again. If it stays denied, tell the person that the guard's log has a `prod error` line.")
BUDGET_REASON = ("Production guard: the guard could not finish reading this command in %s seconds, and the command has a word of a "
                 "guarded action (a push, a merge, a deploy, a migration, the Keychain or the guard's own files), so it denies the call. "
                 "Run the guarded part in a command of its own, with less text around it.")


GUARD_WORDS_RE = re.compile(r'push|merge|deploy|migrate|publish|security|prod-approvals|prod-used|install-hooks|state\.json|dispatches|'
                            r'application\W*support', re.I)
PROG_WINDOW = 600   # characters after a program's name in which its action word must come


def _error_rules():
    """The programs of the tables (DEPLOY, SCRIPTS, DEPLOY_ANY, MIGRATE) with, for each, the regexes of what must follow the name within
    PROG_WINDOW characters: the action words in order (`terraform ... apply`), or a flag (`vercel ... --prod`). The scan looks for a
    program's name and then at a bounded window, so its time grows with the text and not with its square."""
    def seq(subs, tail=''):
        return re.compile(r'(?s)' + '.*?'.join(r'\b' + re.escape(w) for w in subs) + tail, re.I)
    rules = collections.defaultdict(list)
    for prog, subs, flags in DEPLOY:
        rules[prog].append(seq(subs, ('.*?(?:%s)' % '|'.join(map(re.escape, flags))) if flags else ''))
    for progs, starts, _ in SCRIPTS:
        for prog in progs:
            rules[prog].append(re.compile(r'(?s)\b(?:%s)' % '|'.join(map(re.escape, starts)), re.I))
    for prog in DEPLOY_ANY:
        rules[prog].append(seq(('deploy',)))
    for prog, subs in MIGRATE:
        rules[prog].append(seq(subs))
    names = '|'.join(re.escape(x) for x in sorted(rules, key=len, reverse=True))
    return re.compile(r'\b(?:%s)\b' % names, re.I), dict(rules)


PROG_RE, PROG_RULES = _error_rules()
ESCAPES_RE = re.compile(r'\\[tnr]')   # in the JSON text a tab or a new line is the two characters \t or \n
DEADLINE_RE = re.compile(GUARD_WORDS_RE.pattern + r'|release|rollout|\b(?:terraform|tofu|kubectl|vercel|netlify|flyctl|firebase|railway|heroku|'
                         r'supabase|prisma|alembic|flyway|knex|sequelize|rake|drizzle-kit|gcloud|aws)\b', re.I)


def deadline_guarded(text):
    """The cheap check that the deadline runs on the raw text of the call: any guarded word (the guard's own words, a program of the
    tables, release, rollout). It makes no parse."""
    return bool(DEADLINE_RE.search(text))


def text_guarded(text):
    """True when the text of a call names a guarded action: a word of the guard (push, merge, deploy, ...), or a program of the tables
    with its action word in the window after it (`terraform` ... `apply`, `make` ... `release`)."""
    if GUARD_WORDS_RE.search(text):
        return True
    text = ESCAPES_RE.sub(' ', text)
    for m in PROG_RE.finditer(text):
        window = text[m.end():m.end() + PROG_WINDOW]
        if any(r.search(window) for r in PROG_RULES[m.group().lower()]):
            return True
    return False


def unknown_git(text):
    """True when the text has `git` with a command that git does not have built in (after its options): it may be an alias for
    a push (`git p origin main`), and the alias is in a config that a failed hook cannot read."""
    for m in re.finditer(r'\bgit\b', text):
        words = re.findall(r'[^\s"\'\\]+', text[m.end():m.end() + 400])
        i = 0
        while i < len(words):
            if words[i] in GIT_VALUE:
                i += 2
            elif words[i].startswith('-'):
                i += 1
            else:
                break
        if i < len(words) and re.fullmatch(r'[A-Za-z][\w-]*', words[i]) and words[i] not in GIT_BUILTINS:
            return True
    return False


def could_be_guarded(data):
    """True when the raw text of a tool call has a word that a guarded action (or a read of the key, or a write of the guard's
    files) uses, or the Kit folder's name. Used when the hook fails or runs out of time: the call is denied only then."""
    try:
        text = json.dumps(data.get('tool_input'), default=str) + ' ' + str(data.get('tool_name') or '')
    except Exception:
        text = str(data)
    kit = os.path.basename(_rp(DIR).rstrip('/')).lower()
    return text_guarded(text) or unknown_git(text) or bool(kit and kit in text.lower())


def failed(data, e):
    """The hook raised while it checked a tool call. Logs it. A call that could be a guarded action is denied in plain words
    (no approve word); any other call is let through, so a fault in the hook never stops an ordinary command."""
    log(f'error  {type(e).__name__}: {e}')
    if data.get('hook_event_name') != 'PreToolUse' or EMITTED:
        return
    try:
        if could_be_guarded(data):
            deny_plain(data, 'error', ERROR_REASON % type(e).__name__, '%s: %s' % (type(e).__name__, str(data.get('tool_input'))[:60]))
        else:
            log('error  the call has no word of a guarded action, so it is let through')
    except Exception as e2:
        log(f'error  {type(e2).__name__}: {e2}')


class Budget(BaseException):
    """The analysis of a call ran out of its time. It is not an Exception, so no `except Exception` in the analysis swallows it."""


def _out_of_time(signum, frame):
    raise Budget()


def budget_seconds():
    try:
        return float(os.environ.get('STTARK_PROD_BUDGET') or 5)
    except ValueError:
        return 5.0


def scan_in_time(data):
    """tool_scan(data), which raises Budget after budget_seconds() (5 s; the hook has 10 s in all)."""
    old = signal.signal(signal.SIGALRM, _out_of_time)
    signal.setitimer(signal.ITIMER_REAL, budget_seconds())
    try:
        return tool_scan(data)
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, old)


def deny_plain(data, kind, reason, why):
    """A deny that no typed approval clears: a write to a file that a session may not write, or a command that cannot be read.
    It has no request file and does not mark the session as waiting."""
    sid = str(data.get('session_id', ''))
    who = data.get('agent_type') or ('agent' if data.get('agent_id') else 'main')
    log(f'deny   {sid[:8]} {who} {kind}: {why[:80]}')
    emit({'hookSpecificOutput': {'hookEventName': 'PreToolUse', 'permissionDecision': 'deny',
                                 'permissionDecisionReason': reason}})


def bound_to(s, sid, action, req):
    """False when the session's approval of this action was given for another request than the one this call makes."""
    rec = ((s.get('approval_for') or {}).get(sid) or {}).get(action)
    return not rec or req is None or rec.get('key') == req.get('key')


def verified(s, sid, action, key):
    """True when the approval of this action has the signature that only the hook (with the key in the Keychain) could make,
    over the session, the action, the time and what it was given for. A file that was copied or written by hand has none."""
    at = ((s.get('approvals') or {}).get(sid) or {}).get(action)
    sig = ((s.get('sigs') or {}).get(sid) or {}).get(action)
    rec = ((s.get('approval_for') or {}).get(sid) or {}).get(action)
    return bool(key) and isinstance(sig, str) and isinstance(at, (int, float)) and hmac.compare_digest(sig, sign(key, sid, action, at, rec))


def sig_of(s, sid, action):
    return ((s.get('sigs') or {}).get(sid) or {}).get(action)


def needs_key(sid, actions):
    """True when the approvals file holds a fresh approval for one of these actions: only then is the key read to check it."""
    return any(a in fresh(read_approvals().get('approvals') or {}, sid) for a in actions)


def drop_approval(s, sid, action):
    s.get('approvals', {}).get(sid, {}).pop(action, None)
    s.get('approval_for', {}).get(sid, {}).pop(action, None)
    s.get('sigs', {}).get(sid, {}).pop(action, None)
    if not s.get('approvals', {}).get(sid):
        s.get('approvals', {}).pop(sid, None)


def flag_problems(s, sid, req):
    """The `gh pr merge` commands of an approved call that do not carry the head their summary was made for. The key of a
    merge has no head, so the approval alone would merge a pull request that moved after the summary. The command must
    have --match-head-commit <that head>, which makes GitHub refuse the merge when the pull request moved. Returns
    [(target, head)] for each command that lacks it or names another commit. A merge by `gh api` or an MCP tool has no such
    flag, so it is checked when it is approved only. Nothing to compare (no heads were saved) gives []."""
    rec = ((s.get('approval_for') or {}).get(sid) or {}).get('merge')
    heads = rec.get('heads') if isinstance(rec, dict) else None
    targets = (req or {}).get('targets') or []
    if not isinstance(heads, list) or len(heads) != len(targets):
        return []
    return [(t, h) for t, h in zip(targets, heads)
            if h and t.get('pr_merge') and str(t.get('match') or '').lower() != str(h).lower()]


def deny_head_flag(data, problems):
    """Denies an approved merge that lacks --match-head-commit <head>. The approval is kept, so the same merge with the flag
    goes through."""
    sid = data.get('session_id', '')
    parts = []
    for t, head in problems:
        who = 'PR %s' % t['pr'] if t.get('pr') is not None else 'this pull request'
        found = ' (the command has %s)' % str(t['match'])[:64] if t.get('match') else ''
        parts.append('%s: --match-head-commit %s%s' % (who, head, found))
    reason = ('Production guard: the merge is approved, but it must carry the head that its summary was made for, so GitHub '
              'refuses it if the pull request moved after the summary. Run it again with the flag, exact as written: %s. '
              'The approval is still good for 10 minutes.' % '; '.join(parts))
    who = data.get('agent_type') or ('agent' if data.get('agent_id') else 'main')
    log(f'deny   {sid[:8]} {who} merge: approved, but --match-head-commit is missing or not the head of the summary')
    emit({'hookSpecificOutput': {'hookEventName': 'PreToolUse', 'permissionDecision': 'deny',
                                 'permissionDecisionReason': reason}})


def on_tool(data):
    sid, tool = data.get('session_id', ''), data.get('tool_name') or ''
    cmd = (data.get('tool_input') or {}).get('command')
    why = SC.unreadable(cmd) if tool == 'Bash' and isinstance(cmd, str) else None
    if why:   # fail closed, before any other check: what the guard cannot read it cannot judge
        log(f'deny   {sid[:8]} Bash cannot read: {why}')
        return print(json.dumps({'hookSpecificOutput': {'hookEventName': 'PreToolUse', 'permissionDecision': 'deny',
            'permissionDecisionReason': 'Production guard: the guard cannot read this command (%s). Write it in plain, simple steps.' % why}}))
    agent, atype = data.get('agent_id'), data.get('agent_type') or ''
    why = (data.get('tool_input') or {}).get('command') if tool == 'Bash' else tool
    why = why if isinstance(why, str) else tool
    try:
        scan = scan_in_time(data)
    except Budget:
        log(f'budget the analysis took more than {budget_seconds():g} s')
        if could_be_guarded(data):
            return deny_plain(data, 'budget', BUDGET_REASON % ('%g' % budget_seconds()), 'out of time: ' + why)
        return log('budget the call has no word of a guarded action, so it is let through')
    if scan.keys:   # the Keychain item that signs the approvals: a tool call may not read it, and no approval clears this
        return deny_plain(data, 'key', KEY_REASON, scan.keys[0] + ': ' + why)
    if scan.writes:   # the approvals and the switches are the person's: no tool call writes them, and no approval clears this
        return deny_plain(data, 'write', WRITE_REASON % scan.writes[0], scan.writes[0] + ': ' + why)
    if scan.unclear:
        what, how = scan.unclear[0]
        return deny_plain(data, 'unclear', UNCLEAR_REASON % (what, how), what + ': ' + why)
    actions = scan.actions
    if not git_guard_on():
        actions -= set(GIT_ACTIONS)   # the Production guard is off: a push to main and a merge pass, and no request file is written
    if actions:
        reqs = {}
        if actions & set(NEEDS_SUMMARY):
            try:
                reqs = build_requests(data, actions)
            except Exception as e:   # no request: the typed approval alone decides, as before
                log(f'error  request {type(e).__name__}: {e}')
        problems, key = [], None
        if needs_key(sid, actions):   # an approval is there: check its signature (fail closed when the Keychain cannot be read)
            try:
                key = signing_key(False)
            except KeychainError as e:
                return deny_plain(data, 'keychain', KEYCHAIN_REASON % e, 'the key cannot be read: ' + why)
        with store() as s:
            prune(s)
            used, used_ok = read_used(key) if key else ({}, True)
            if not used_ok:   # the list of used approvals was changed: no approval in the file counts (the list is made again below)
                log(f'drop   {sid[:8]} the used list has no valid signature')
            for a in list(fresh(s.get('approvals') or {}, sid)):
                if a in actions and not verified(s, sid, a, key):
                    drop_approval(s, sid, a)
                    log(f'drop   {sid[:8]} {a} approval has no valid signature')
                elif a in actions and (not used_ok or sig_of(s, sid, a) in used):
                    drop_approval(s, sid, a)
                    log(f'drop   {sid[:8]} {a} approval was used before: a copy of an old approvals file is a replay')
                elif a in reqs and not bound_to(s, sid, a, reqs[a]):
                    drop_approval(s, sid, a)
                    log(f'drop   {sid[:8]} {a} approval was given for another request: the head changed')
            if key and not used_ok:
                write_used(key, {})
            have = fresh(s.get('approvals') or {}, sid)
            missing = [a for a in ACTIONS if a in actions and a not in have]
            if not missing:
                problems = flag_problems(s, sid, reqs.get('merge')) if 'merge' in actions else []
                if not problems:
                    spent = {sig_of(s, sid, a): have[a] + APPROVAL_SECONDS + 5 for a in actions if isinstance(sig_of(s, sid, a), str)}
                    if spent:   # the signature is written down as used before the approval is removed
                        write_used(key, dict(used, **spent))
                    for a in actions:
                        drop_approval(s, sid, a)
                    log(f'use    {sid[:8]} {"+".join(sorted(actions))} (one approval used)')
                    return
        if problems:   # outside the lock: deny_head_flag writes the log only, and the approval stays
            return deny_head_flag(data, problems)
        return deny(data, missing[0], why, reqs.get(missing[0]))
    if atype in TWO_PASS and agent and is_write(tool):
        key, peek = None, read_approvals()
        if 'pass2' in fresh(peek.get('approvals') or {}, sid) or (peek.get('pass2_agent') or {}).get(sid):
            try:
                key = signing_key(False)
            except KeychainError as e:
                return deny_plain(data, 'keychain', KEYCHAIN_REASON % e, 'the key cannot be read: ' + why)
        with store() as s:
            prune(s)
            cur = (s.get('pass2_agent') or {}).get(sid)
            if (isinstance(cur, dict) and cur.get('agent_id') == agent and key and isinstance(cur.get('sig'), str)
                    and hmac.compare_digest(cur['sig'], sign(key, sid, 'pass2_agent', cur.get('agent_id'), cur.get('agent_type'), cur.get('at')))):
                return
            used, used_ok = read_used(key) if key else ({}, True)
            if key and not used_ok:
                write_used(key, {})
                log(f'drop   {sid[:8]} the used list has no valid signature')
            if ('pass2' in fresh(s.get('approvals') or {}, sid) and verified(s, sid, 'pass2', key) and used_ok
                    and sig_of(s, sid, 'pass2') not in used):
                write_used(key, dict(used, **{sig_of(s, sid, 'pass2'): s['approvals'][sid]['pass2'] + APPROVAL_SECONDS + 5}))
                drop_approval(s, sid, 'pass2')
                if not s['approvals'].get(sid):
                    s['approvals'].pop(sid, None)
                at = now()
                s['pass2_agent'][sid] = {'agent_id': agent, 'agent_type': atype, 'at': at,
                                         'sig': sign(key, sid, 'pass2_agent', agent, atype, at)}
                log(f'use    {sid[:8]} pass2 for {atype} {agent[:8]}')
                return
        return deny(data, 'pass2', why)


def update_request(req, **fields):
    """Sets fields in the request's file (nothing when the file is gone)."""
    path = request_path(req)
    cur = read_request(path)
    if not cur:
        return
    cur.update(fields)
    tmp = path + '.tmp'
    with open_out(tmp) as f:
        json.dump(cur, f, indent=1)
    os.replace(tmp, path)


def pending_request(sid, action):
    """The session's newest request for this action (the order is the real time of the denial), if a denial touched it
    in the last day; else None."""
    best = {}
    try:
        names = os.listdir(PRODDIR)
    except OSError:
        return None
    for name in names:
        if not name.endswith('.json'):
            continue
        r = read_request(os.path.join(PRODDIR, name))
        at = r.get('denied_at')
        if r.get('session') == sid and r.get('action') == action and isinstance(at, (int, float)) \
                and time.time() - at <= KEEP and at > best.get('denied_at', 0):
            best = r
    return best or None


def classic(sid, action):
    """True when a denial of this action in this session could not write a request file: the typed approval alone counts."""
    at = ((read_approvals().get('classic') or {}).get(sid) or {}).get(action)
    return isinstance(at, (int, float)) and 0 <= now() - at <= KEEP


def head_problem(req):
    """None when the request's head is still the head; 'changed' when it moved; 'read' when gh cannot tell (a merge)."""
    if req.get('action') == 'merge':
        for it in req.get('items') or []:
            if not it.get('head'):
                continue   # no head was known when the request was written: nothing to compare
            v = gh_view(it)
            if v is None:
                return 'read'
            if v.get('headRefOid') != it['head']:
                return 'changed'
        return None
    for r in req.get('refs') or []:
        if r.get('delete'):
            continue
        repo = r.get('repo') or req.get('repo')
        if commit_of(repo, r.get('local') or '') != (r.get('head') or ''):
            return 'changed'
        if r.get('tracking') and commit_of(repo, r['tracking']) != (r.get('base') or ''):
            return 'changed'   # the remote ref moved (and was fetched) after the summary was made
    return None


def gate(sid, action):
    """What `approve push-main` and `approve merge` need first: (a note that refuses it, or None; the request or None).
    The session's newest request for the action needs a summary, and its head must not have moved since."""
    nice = 'push to main' if action == 'push-main' else 'merge'
    req = pending_request(sid, action)
    if req is None:
        if classic(sid, action):
            return None, None
        return ('No approval recorded: no %s was stopped in this session, so there is nothing to approve. Run the %s '
                'first: the guard then writes a request file for the `change-summary` agent.' % (nice, nice)), None
    if not req.get('summary'):
        return ('No approval recorded: the change summary is missing for this %s. Start the agent `change-summary` with '
                'only this request file in its brief, then ask for the approval again: %s' % (nice, request_path(req))), req
    problem = head_problem(req)
    if problem == 'read':
        return ('No approval recorded: gh could not read the pull request, so its head cannot be checked against the '
                'summary. Try again in a moment.'), req
    if problem == 'changed':
        return ('No approval recorded: the %s changed since the summary was written. Run the %s again for a new request '
                'and a new summary.' % ('pull request head' if action == 'merge' else 'branch', nice)), req
    return None, req


def on_prompt(data):
    text = data.get('prompt')
    if not isinstance(text, str):
        return
    words = text.strip().lower().split()
    if len(words) != 2 or words[0] != 'approve' or words[1] == 'push':   # `approve push` is secret-scan.py's
        return
    sid, action = data.get('session_id', ''), words[1]
    if action not in ACTIONS:
        note = 'No approval recorded: "%s" is not an action. The valid ones are %s.' % (action, ', '.join(ACTIONS))
        log(f'note   {sid[:8]} unknown approve word {action[:20]!r}')
    elif action in GIT_ACTIONS and not git_guard_on():   # nothing to approve: the Production guard is off
        return log(f'note   {sid[:8]} approve {action} ignored: the production guard is off')
    else:
        refusal, req = gate(sid, action) if action in NEEDS_SUMMARY else (None, None)
        if refusal:
            note = refusal
            log(f'note   {sid[:8]} approve {action} refused: {refusal[len("No approval recorded: "):][:70]}')
        else:
            try:
                key = signing_key(True)   # the key is made here, the first time a person approves
            except KeychainError as e:
                key, note = None, KEYCHAIN_NOTE % e
                log(f'note   {sid[:8]} approve {action} refused: the Keychain cannot be read ({e})')
            if key:
                at = now()
                with store() as s:
                    prune(s)
                    s.setdefault('approvals', {}).setdefault(sid, {})[action] = at
                    rec = None
                    if req:
                        rec = {'id': req['id'], 'key': req['key']}
                        if action == 'merge':   # the heads the summary covers: the merge must carry them (flag_problems)
                            rec['heads'] = [str(i.get('head') or '') for i in req.get('items') or []]
                        s.setdefault('approval_for', {}).setdefault(sid, {})[action] = rec
                    else:
                        s.get('approval_for', {}).get(sid, {}).pop(action, None)
                    s.setdefault('sigs', {}).setdefault(sid, {})[action] = sign(key, sid, action, at, rec)
                    s.get('classic', {}).get(sid, {}).pop(action, None)
                with state() as s:
                    x = sessions_of(s).get(sid)
                    if isinstance(x, dict) and isinstance(x.get('prod_wait'), dict) and x['prod_wait'].get('action') == action:
                        del x['prod_wait']
                if req:
                    update_request(req, approved_at=now())
                note = f'Approved {action} for one use in the next 10 minutes.'
                log(f'approve {sid[:8]} {action}')
    print(json.dumps({'hookSpecificOutput': {'hookEventName': 'UserPromptSubmit', 'additionalContext': note}}))


def record_summary(data):
    """SubagentStop of the change-summary agent: the report's last line, `SUMMARY-FOR: <id> <token>`, names the request;
    the bullets above it go in the request file. It counts only for a request of this session, for a push to main or a
    merge, and when the token is the request's (a head's first 7 characters will do)."""
    sid = data.get('session_id', '')
    try:
        spec = importlib.util.spec_from_file_location('daylog', os.path.join(os.path.dirname(os.path.abspath(__file__)), 'daylog.py'))
        dl = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(dl)
        texts = dl.report_texts(data)
    except Exception as e:   # the last message alone, when daylog.py cannot be loaded
        log(f'error  summary: report_texts not loaded: {type(e).__name__}: {e}')
        texts = [data['last_assistant_message']] if isinstance(data.get('last_assistant_message'), str) else []
    for t in texts:
        lines = [l for l in t.splitlines() if l.strip()]
        m = SUMMARY_RE.match(lines[-1].strip().strip('`*').strip()) if lines else None
        if not m:
            continue
        ident, token = m.groups()
        req = read_request(os.path.join(PRODDIR, ident + '.json'))
        want = str(req.get('token') or '')
        token_ok = token == want or (len(token) >= 7 and len(want) >= 40 and want.startswith(token))
        body = t.rstrip()
        bullets = body[:body.rfind('\n')].strip()[:SUMMARY_MAX] if '\n' in body else ''
        if req.get('id') == ident and req.get('session') == sid and req.get('action') in NEEDS_SUMMARY and token_ok and bullets:
            update_request(req, summary={'text': bullets, 'at': now(), 'agent': str(data.get('agent_id'))[:8]})
            log(f'summary {sid[:8]} {ident} recorded ({len(bullets)} characters)')
            return
    log(f'note   {sid[:8]} change-summary agent stopped with no summary that matches a request')


def on_stop(data):
    sid, agent = data.get('session_id', ''), data.get('agent_id')
    if data.get('agent_type') == 'change-summary' and git_guard_on():
        record_summary(data)
    with store() as s:
        cur = (s.get('pass2_agent') or {}).get(sid)
        if isinstance(cur, dict) and cur.get('agent_id') == agent:
            del s['pass2_agent'][sid]
            log(f'free   {sid[:8]} pass2 {data.get("agent_type") or ""} {str(agent)[:8]} agent stopped')


DEADLINE_REASON = ("Production guard: the guard did not finish reading this call in %s seconds (the hook has 10), and the call has a word of "
                   "a guarded action (a push, a merge, a deploy, a migration, the Keychain or the guard's own files), so it denies the call. "
                   "Run the guarded part in a command of its own, with less text around it.")
RAW = ['']   # the text of the call, for the deadline


def deadline_seconds():
    try:
        return float(os.environ.get('STTARK_PROD_DEADLINE') or 7)
    except ValueError:
        return 7.0


def _deadline_hit():
    """Runs in a timer thread when the hook has run for deadline_seconds() (7 s; Claude Code stops the hook at 10 s and then lets the call
    through). A PreToolUse call whose raw text has a guarded word (deadline_guarded) is denied in plain words; any other call is let
    through. Then the hook ends at once."""
    with _EMIT_LOCK:
        if EMITTED or _DEAD:
            return
        _DEAD.append(1)
        try:
            text = RAW[0]
            hit = 'PreToolUse' in text and deadline_guarded(text)
            if hit:
                print(json.dumps({'hookSpecificOutput': {'hookEventName': 'PreToolUse', 'permissionDecision': 'deny',
                                                         'permissionDecisionReason': DEADLINE_REASON % ('%g' % deadline_seconds())}}))
                sys.stdout.flush()
            log(f'deadline the hook ran past {deadline_seconds():g} s: the call is {"denied" if hit else "let through"}')
        finally:
            os._exit(0)


def failed_raw(text, e):
    """The input was JSON that the guard will not parse (nested too deep). The Orchestrator switch is read as always; with it on, a call whose
    raw text has a word of a guarded action is denied in plain words."""
    if switch_on():
        failed({'hook_event_name': 'PreToolUse' if 'PreToolUse' in text else '', 'tool_input': text, 'tool_name': ''}, e)


def main():
    data = {}
    timer = threading.Timer(max(0.0, deadline_seconds() - (time.time() - START)), _deadline_hit)
    timer.daemon = True
    timer.start()
    try:
        text = sys.stdin.buffer.read().decode('utf-8', 'replace')
        RAW[0] = text
        try:
            data = parse_json(text)
        except Unreadable as e:
            log(f'error  the input is {e}')
            return failed_raw(text, e)
        except ValueError:
            return log('error  input is not JSON, let through')
        if not isinstance(data, dict):
            return log('error  input is not an object, let through')
        if not switch_on():
            return
        if SC is None:
            return failed(data, RuntimeError(f'shell_commands.py not loaded: {SC_ERR}'))
        if data.get('session_id') is not None and not isinstance(data['session_id'], str):
            data['session_id'] = str(data['session_id'])   # a session id of another type is the same session, written as text
        elif 'session_id' in data and data['session_id'] is None:
            data['session_id'] = ''
        if os.environ.get('STTARK_PROD_RAISE'):   # tests: a fault in the check
            raise RuntimeError('a fault that a test asked for')
        drop_legacy_keys()
        event = data.get('hook_event_name')
        if event == 'PreToolUse':
            on_tool(data)
        elif event == 'UserPromptSubmit':
            on_prompt(data)
        elif event == 'SubagentStop' and data.get('agent_id'):
            on_stop(data)
    except (Exception, Budget) as e:   # never stop a session because of this hook, unless the call could be a guarded action
        failed(data if isinstance(data, dict) else {}, e)
    finally:
        timer.cancel()


if __name__ == '__main__':
    main()

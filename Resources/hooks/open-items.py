#!/usr/bin/python3
"""claude-open: the open items of a repo, in OPEN.md. A session keeps each open question, each action for the person
and each piece of work here, and the person reads the file in the side panel of the Claude app. The app links
this file as `claude-open` in ~/.local/bin (install-hooks.py LINKS); daylog.py (the day log hooks) calls its hook
functions. No model calls. Python 3.9, no third-party imports.

KIT is STTARK_KIT_DIR or ~/Library/Application Support/SttarkClaudeKit.

Data: KIT/orchestrator/state/<repo>-<8 hex digits>.open.json. <repo> is the main repo's folder name (also in a worktree:
its common git folder is <main>/.git; for a git folder somewhere else, foo.git is the repo foo), or the working folder's
own name outside a repo. The digits are a hash of the real path of the common git folder (of the working folder outside
a repo): two clones with one name keep their own items, and a repo shares its items with all its worktrees. A file of
the first version, <repo>.open.json, is moved to the new name once, when the repo has no file yet; of its top folders
only those of this repo stay, so two clones with one name do not write each other's OPEN.md. IDs count up for each
repo and each kind (Q for a question, A for an action for the person, W for work, F for a file made for the person) and are never used again, also after
a close. Every write takes a lock (<file>.lock) and goes through a temp file, so two sessions never lose a change. A data
file that cannot be read is never overwritten: the command says so (exit 1) and a hook logs an error and goes on.

The repo is found without git (find_git): the nearest folder, the working folder included, with a `.git` folder or a
`.git` file. For a worktree, the `gitdir:` line of the file names its git folder, and the `commondir` file there names the
common git folder. So the key never depends on how fast git is. Git is asked (`git rev-parse --show-toplevel
--git-common-dir`, at most GIT_WAIT seconds) only when no `.git` is found, and only when it says "not a git repository" is
the folder a plain folder. When git is slow, cannot run or fails in another way, nothing is written: a command prints why
and exits 1, a hook logs `open error ...` and goes on. (A guess would start a second data file for the same repo.)

Each item holds: id, kind (ask, todo, work), text, why (background of a question; why only the person can do an action),
rec (the recommendation), steps (of an action for the person: the exact commands and steps, a list), status (of work), session (the claude.ai id cse_..., found as claude-wait finds it, else the Claude Code id, else blank),
session_name, added, changed (when it was made or last edited), cc (of work: the Claude Code id of the session that made or last edited it), closed, closed_by (you or agent) and answer. The data also holds the counters, `tops` (the top
folders OPEN.md was written in) and `urls` (kept from older versions, no longer used). The last KEEP_CLOSED closed
items are kept.

OPEN.md is written again from the data after every change, in the top folder of the repo (the folder with the `.git`;
the working folder outside a repo), and in every top folder the data lists that still exists (the worktrees of the
repo). It is markdown only, no tables:

    # Open items: <repo>
    Updated <HH:MM>
    ## Questions for you (<n>)        each: ### Q14. <question>, the background, **Rec:** <rec>, *<session>, <time>*
    ## For you to do (<n>)            - **A3.** <text>, then indented under it: the why as plain text, a command as
                                      a fenced bash block (one block for each command), other steps as a numbered list
    ## Work in progress (<n>)         - **W7.** <text>: <status>
    ## Closed (last 10)               - **Q13.** <question>: <answer> (you, 13:41)
    ## Made for you (<n>)             - **F3.** [<file name>](<full path or address>): <one line> (<date>), newest first
    An empty section says None.

A file named OPEN.md that this command did not make (its first line is not `# Open items: `) is never overwritten:
the command exits 1 and saves nothing. The line `/OPEN.md` is added once to `info/exclude` of the repo's common git
folder, so git does not list the file.

Commands (exit 0; an error goes to stderr with exit 1):
  claude-open ask "<question>" --why "<1 or 2 sentences of background>" --rec "<recommendation>"   prints the ID, Q14
  claude-open todo "<text>" --why "<1 short sentence>" --steps "<steps>"   an action only the person can do; prints A3.
        --why and --steps are needed. Give --steps once for each step, in the order to do them, each on one line. A step
        that starts with "$ " is a command (the person runs it), for example --steps '$ gh auth login', in single quotes:
        in double quotes the shell would change $VAR, $(...) and backticks before this command sees them. Any other step
        is a thing to do. A number in front of a step is dropped (OPEN.md numbers the steps that are not commands).
  claude-open work "<text>" --status "<status>"              a piece of work; prints W7
        A status that says the work is parked is refused (also for edit --status): the whole word backlog (or one that
        starts with it, like backlogged) or parked, in any letter case, unless a word before it denies it (not parked,
        out of the backlog). Parked work goes in the plan's backlog section, not in OPEN.md.
  claude-open edit <ID> [--text ...] [--why ...] [--rec ...] [--status ...] [--steps ... [--steps ...]]
        --why is for a question or an action, --rec for a question, --status for work, --steps (all the steps again)
        for an action. An action made before --why and --steps had them has none and stays valid.
  claude-open close <ID> [--answer "..."]                    by the agent
  claude-open file <path-or-url> "<what it is, one line>"    a file, page or artifact made for the person; prints F3.
        It goes in the section Made for you, with a link (the full path of a local file, the address of a page), the line
        and the date. The same path or address again updates its entry (same ID, no second one). `close F3` removes an
        entry (it is not kept in Closed). F items are no open questions or work: the link line does not count them. The
        section keeps at most FILE_MAX entries (the oldest go) and drops an entry older than FILE_DAYS days. The hook
        hook_made adds most of them by itself.
  claude-open reopen <ID>                                    an item that was closed is open again (a wrong close)
  claude-open show                                           the open items as plain text
  claude-open link                                           the line to end a message with, for example
        [Open items: 2 questions, 1 for you, 3 in progress](/Users/ann/Desktop/GitHub/plant/OPEN.md)
      The link is the full path of the OPEN.md in the session's own top folder, because the Claude app's side panel opens
      only a file inside the session's folders, and this line is how OPEN.md shows on the Mac. In the main checkout it is
      the main file. In a worktree it is a real copy at the top of the worktree (not a symbolic link) that every write of
      OPEN.md keeps up to date; the data stays the one source, so an item changes in the data and the copy is output only. `link` makes the copy again when it is gone or its text
      is old, makes the main OPEN.md first, and adds /OPEN.md to the common info/exclude once. A worktree that tracks its
      own OPEN.md keeps it (no copy, logged "skip ... tracked") and the link then names the main file. Outside a repo, or
      when the git folder is somewhere else (foo.git), it is the OPEN.md in the working folder's top folder. It prints only
      this link, never a web address of the Mac: the "Links to files" switch does not change the line. It is the same line
      in every session. On a phone (the Claude app connected by Remote Control) a tap on the link opens only a file that
      is on the phone, and a file card (the SendUserFile tool, which a session has only while such a client is connected)
      puts it there. A reply gives OPEN.md in one way: a session with SendUserFile sends the file that the link names as a
      card at the end of the turn and prints no link line; a session without it ends with the link line and sends no card.
      stderr holds one hint that says so, the same in every session. stdout stays the line alone.

Hooks (functions daylog.py calls with the hook input; each logs its own error and returns, never raises out):
  hook_prompt    UserPromptSubmit: a line of the prompt that starts with the ID of an open Q or A item (after a list
                 number), then `:`, `)`, `.` or ` -` and an answer, closes the item with that answer (by you). Only
                 the first ID of a line counts, and the answer is the rest of that line (a later ID in it closes
                 nothing), at most ANSWER_MAX characters. A bare `Q14 yes`, a line that ends in `?`, a line in a
                 fenced code block and a quoted line (`>`) close nothing. It returns one context line for each item
                 closed, with the way to undo it: claude-open reopen <ID>.
  hook_stop      Stop (main agent, never when stop_hook_active): the reason to block once when the last reply asks a
                 question and names no open Q ID, or when data exists and the reply does not end with a link to
                 OPEN.md and this turn sent no SendUserFile of this repo's OPEN.md in its place, or it has both (card_sent), or when this session has open W items whose status did not change in this turn (the
                 change time is `changed`, the session `cc`, the Claude Code id of the session that made or last
                 edited it; an older item counts from `added` and `session`) and no agent or background command
                 of the session runs (checkin-timer.py running(); an agent that went quiet for 15 minutes counts as
                 running, a stale one does not). The block names the items and says: close each with `claude-open
                 close <ID> --answer`, or edit the status; parked work goes in the plan's backlog. The turn starts at
                 the last typed message in the transcript; with no transcript there is no stale block. Also when
                 this session has a stale agent: a background agent with no write to its record for 30 minutes
                 (STTARK_STALE_AGENT_MIN changes it), not finished, with no notice that it ended and no background
                 task of its own that runs. The block names each one (its description, the ID for TaskStop, the
                 minutes) and says: stop it with TaskStop, write in a line what it did, then start the work again or
                 close its W item. Each agent is named once (stale-named.json in the Kit's folder), and only the
                 agents of the session's own transcript count. All reasons come in one block, the stale agents
                 before the stale work.
  hook_ask       AskUserQuestion (PostToolUse, PostToolUseFailure): each question is a Q item; one that was answered
                 is closed at once with the answer (history). Outside a git repo the item is kept in the data and no
                 OPEN.md is made in that folder (a hook only keeps up one that a command made there).
  hook_made      PostToolUse: a file, page or artifact the session made for the person goes in as an F entry: each file of
                 SendUserFile (the caption is the line), the address in the result of an mcp__claude-artifacts__publish_*
                 tool (also create_from_type and copy_file; only when the result has an address), `claude-link <paths>` in
                 Bash (each path with its printed link), and a Write by the main session (never a subagent's) of a .md,
                 .html, .pdf, .png, .svg, .csv, .xlsx, .docx or .pptx file: outside a git repo when it is not in a tests,
                 fixtures or tmp folder (a scratchpad is allowed), in a repo when the Write created it (or git does not
                 track it) and it is not README*, CHANGELOG*, AGENTS.md, CLAUDE.md, NEXT.md or in whats-new/, tests/,
                 fixtures/ and the like (made_here); never OPEN.md, node_modules, .git, the Kit folder or ~/.claude.
                 Not caught: a file a Bash command writes (a script that makes a PDF). Outside a git repo no OPEN.md is made.
  hook_restore   SessionStart: the open items as text, at most the characters given. A W item whose status is
                 older than 24 hours ends in "(no change for N days)" there (not in OPEN.md or `show`).

Logged to ~/Library/Logs/sttark-claude-kit.log with lines starting `open`. STTARK_KIT_DIR and STTARK_KIT_LOG point it
at a test folder and a test log; STTARK_OPEN_NOW (YYYY-MM-DD HH:MM:SS) sets the clock and STTARK_OPEN_GIT_TIMEOUT (seconds)
sets how long git may take when it is asked (tests use them).
"""
import argparse, calendar, fcntl, hashlib, importlib.util, json, os, re, shlex, subprocess, sys, time
import urllib.parse
from contextlib import contextmanager

HERE = os.path.dirname(os.path.realpath(__file__))
KIT = os.environ.get('STTARK_KIT_DIR') or os.path.expanduser('~/Library/Application Support/SttarkClaudeKit')
STATE = os.path.join(KIT, 'state.json')
STATES = os.path.join(KIT, 'orchestrator', 'state')
LOG = os.environ.get('STTARK_KIT_LOG') or os.path.expanduser('~/Library/Logs/sttark-claude-kit.log')

# ---- The rules. Change them here. ----
MD = 'OPEN.md'
EXCLUDE_LINE = '/OPEN.md'
TITLE = '# Open items: '   # the first line of an OPEN.md made here; a file with another first line is never overwritten
PREFIX = {'ask': 'Q', 'todo': 'A', 'work': 'W', 'file': 'F'}
FILE_MAX = 20              # entries in Made for you; the oldest go
FILE_DAYS = 14             # an entry older than this many days goes
FILE_TEXT_MAX = 160        # characters of the one line of an entry
MADE_EXT = ('.md', '.html', '.pdf', '.png', '.svg', '.csv', '.xlsx', '.docx', '.pptx')   # what a Write makes for the person
MADE_SKIP_DIRS = ('tests', 'test', '__tests__', 'spec', 'fixtures', 'tmp', 'temp', '.tmp', '.git', 'node_modules')   # not for the person
REPO_SKIP_DIRS = ('whats-new', 'tests', 'test', 'fixtures', 'spec', '__snapshots__', '.github', 'node_modules', '.git', '.claude')
REPO_SKIP_NAMES = ('AGENTS.md', 'CLAUDE.md', 'NEXT.md', MD)   # MD is OPEN.md; README* and CHANGELOG* are skipped by prefix too
ARTIFACT_TOOLS = ('mcp__claude-artifacts__publish_', 'mcp__claude-artifacts__create_from_type', 'mcp__claude-artifacts__copy_file')
URL_RE = re.compile(r'https?://[^\s<>"\'`\])]+')
LINK_CMD_RE = re.compile(r'(?:^|[;&|(]|\$\()\s*(?:\S*/)?claude-link\s+([^;&|)\n]+)')   # the arguments of claude-link
KEEP_CLOSED = 200          # closed items kept in the data; the counters stay, so an ID is not used again
SHOW_CLOSED = 10           # closed items that OPEN.md lists
WHY_MAX = 2                # sentences of background in --why of a question
TODO_WHY_MAX = 1           # sentences in --why of an action for the person: a very brief why
STEP_NUM_RE = re.compile(r'^\d{1,3}[.)]\s+')   # a number an agent wrote in front of a step: dropped, OPEN.md numbers the steps
COMMAND_MARK = '$ '        # a step that starts with this is a command, the others are things to do
ANSWER_MAX = 300           # characters of an answer found in a prompt
CLOSED_ANSWER_MAX = 160    # characters of an answer in the Closed list of OPEN.md
TRACKED_WAIT = 2           # seconds git may take to say whether it tracks an OPEN.md (tracked()); no answer means not tracked
GIT_WAIT = 5               # seconds git may take to say which repo a folder is in (only when no .git is found above it)
CUT_TEXT, CUT_WHY, CUT_REC = 300, 400, 200   # characters of an item in the restore at session start
CARD_OR_LINK = ('End the message with the line from claude-open link. If this session has SendUserFile, send OPEN.md with it '
                'instead and print no link line. Never give both.')
ASK_REASON = 'Put each question in OPEN.md with claude-open ask (question, --why, --rec). Then ' + CARD_OR_LINK[0].lower() + CARD_OR_LINK[1:]
LINK_REASON = CARD_OR_LINK
BOTH_REASON = 'Give OPEN.md one way only: the card or the link, never both.'
UNDO = 'If this was not an answer, run claude-open reopen %s.'
# An answer in a prompt: a line that starts (after a list number or a bullet) with the ID of a Q or A item, then `:`, `)`,
# `.` (not before a digit: Q1.5) or ` -`, then the answer, the rest of the line. A later ID in the line is part of it.
LEAD_RE = re.compile(r'^(?:\d{1,3}[.)]\s*|[-*•]\s+)?')
ANSWER_RE = re.compile(r'^([QqAa]\d+)(?![A-Za-z0-9_])(?::|\)|\.(?!\d)|\s+-)\s*(.*)$', re.S)
FENCE_RE = re.compile(r'^\s{0,3}(`{3,}|~{3,})')
STALE_REASON = ('Work items of this session did not change this turn, and no agent or background command of this session '
                'runs: %s. Close each one with `claude-open close <ID> --answer "<evidence>"`, or, when the work goes on, update '
                'its status with `claude-open edit <ID> --status "..."`. Parked work goes in the plan\'s backlog, not in OPEN.md.')
STALE_AGENTS = os.path.join(KIT, 'stale-named.json')   # {session id: {agent id, or 'item W3': when the Stop hook named it}}: named once
CLAUDE_DIR = os.environ.get('STTARK_CLAUDE_DIR') or os.path.expanduser('~/.claude')
ORPHAN_MAX = 8                  # items of other sessions one block names at most
ORPHAN_TEXT = ('Work items of a session that wrote nothing for 24 hours, with no change for 24 hours: %s. If the work of an item '
               'ended, close it with `claude-open close <ID> --answer "<evidence>"`. If the work goes on, take the item over '
               'with `claude-open edit <ID> --status "..."`.')
STALE_AGENTS_KEEP = 8 * 86400   # seconds the Stop hook remembers that it named an agent
STALE_AGENTS_MAX = 10           # agents one block names at most (the rest come at the next stop)
STALE_AGENT_TEXT = ('Each agent below wrote nothing for %g minutes, and no notice says that it ended:\n%s\n'
                    'Stop each one with TaskStop and its ID. Write in one line what it did before it stopped. '
                    'Then start the work again, or close its W item with `claude-open close <ID> --answer "<evidence>"`.')
PARKED_RE = re.compile(r'\b(?:backlog\w*|parked)\b', re.I)   # a work status that says the work is parked: it belongs in the plan's backlog
NEGATED_RE = re.compile(r"\b(?:not|no|never|without|off|out of|from)\b|n't\b", re.I)   # in the 4 words before it: the status denies it
PARKED_TEXT = "that status says the work is parked. Put parked work in the plan's backlog section, not in OPEN.md."
STALE_SECONDS = 24 * 3600   # the restore marks work whose status is older than this
LINK_END_RE = re.compile(r'\]\([^)\s]*OPEN\.md\)\s*$')
ABBREV_RE = re.compile(r'(?:^|\s)(?:e\.g|i\.e|etc|vs|mr|mrs|ms|dr|approx|cf|[A-Za-z])\.$', re.I)


class Fail(Exception):
    pass


def log(line):
    try:
        with open(LOG, 'a') as f:
            f.write(time.strftime('%F %T ') + 'open ' + line + '\n')
    except OSError:
        pass


def now():
    return os.environ.get('STTARK_OPEN_NOW') or time.strftime('%Y-%m-%d %H:%M:%S')


def hm(stamp):
    return str(stamp or '')[11:16]


def clean(s):
    """One line: runs of white space (new lines too) become one space."""
    return ' '.join(str(s if s is not None else '').split())


def load_module(name):
    spec = importlib.util.spec_from_file_location(name.replace('-', '_'), os.path.join(HERE, name + '.py'))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def kit_state():
    try:
        s = json.load(open(STATE))
        return s if isinstance(s, dict) else {}
    except (OSError, ValueError):
        return {}


# ---- the repo, the data ----

def safe(name):
    return re.sub(r'[/\\:\x00]', '_', name).strip('.') or 'General'


class Where:
    """Where the open items of a working folder live: the repo's name (what people read), its top folder, its common git
    folder ('' outside a repo) and the data file. The file is named <name>-<8 hex digits>.open.json: the digits are a hash
    of the common git folder (of the folder itself outside a repo), so two clones with one name keep their own items,
    and a repo shares its items with all its worktrees, also when its git folder is somewhere else."""
    def __init__(self, name, top, common, legacy):
        self.name, self.top, self.common, self.legacy = name, top, common, legacy
        digits = hashlib.sha1((common or top).encode('utf-8', 'replace')).hexdigest()[:8]
        self.key = '%s-%s' % (safe(name), digits)
        self.path = os.path.join(STATES, self.key + '.open.json')


def git_dir_of(folder):
    """The common git folder of the repo whose `.git` is in `folder`, found without running git, or '' when `folder` has no
    usable `.git`. A `.git` folder is the common git folder. A `.git` file says `gitdir: <path>`: for a linked worktree
    that folder's `commondir` file names the common git folder; for a repo with a separate git folder, or a submodule,
    the folder is the common git folder."""
    g = os.path.join(folder, '.git')
    try:
        if os.path.isdir(g):
            return os.path.realpath(g) if os.path.isfile(os.path.join(g, 'HEAD')) else ''
        if not os.path.isfile(g):
            return ''
        with open(g, encoding='utf-8', errors='replace') as f:
            first = f.readline().strip()
        if not first.startswith('gitdir:'):
            return ''
        gitdir = os.path.realpath(os.path.join(folder, first[len('gitdir:'):].strip()))
        if not os.path.isfile(os.path.join(gitdir, 'HEAD')):
            return ''
        try:
            with open(os.path.join(gitdir, 'commondir'), encoding='utf-8', errors='replace') as f:
                rel = f.readline().strip()
        except FileNotFoundError:
            return gitdir
        common = os.path.realpath(os.path.join(gitdir, rel)) if rel else gitdir
        return common if os.path.isdir(common) else ''
    except OSError:
        return ''


def find_git(start):
    """(top folder, common git folder) of the repo above `start`, found without running git: the nearest folder, `start`
    included, that holds a usable `.git`. None when there is none. So the key of a repo never depends on how fast git is."""
    d = os.path.realpath(start)
    while True:
        common = git_dir_of(d)
        if common:
            return d, common
        parent = os.path.dirname(d)
        if parent == d:
            return None
        d = parent


def ask_git(cwd, who='claude-open'):
    """(top folder, common git folder) as git says, for a folder with no .git above it; None when git says the folder is not
    in a repo. A git that is slow, cannot run or fails in another way is Fail, so nothing is written: the answer is not
    known, and a guess would make a second data file for the repo."""
    try:   # STTARK_OPEN_GIT_TIMEOUT (seconds) is for tests
        wait = min(60.0, max(0.1, float(os.environ.get('STTARK_OPEN_GIT_TIMEOUT') or GIT_WAIT)))
    except ValueError:
        wait = float(GIT_WAIT)
    try:
        r = subprocess.run(['git', '-C', cwd, 'rev-parse', '--show-toplevel', '--git-common-dir'], capture_output=True,
                           text=True, errors='replace', timeout=wait, env=dict(os.environ, LC_ALL='C'))
    except subprocess.TimeoutExpired:
        raise Fail('git did not answer in %g s, so %s cannot tell which repo %s is in. Nothing was changed. '
                   'Run the command again.' % (wait, who, cwd))
    except OSError as e:
        raise Fail('git cannot run (%s), so %s cannot tell which repo %s is in. Nothing was changed.' % (e, who, cwd))
    out = r.stdout.split('\n')
    if r.returncode == 0 and len(out) >= 2 and out[0].strip():
        return os.path.realpath(out[0].strip()), (os.path.realpath(os.path.join(cwd, out[1].strip())) if out[1].strip() else '')
    if 'not a git repository' in r.stderr:
        return None
    said = (r.stderr.strip().splitlines() or ['no answer'])[0][:100]
    raise Fail('git could not tell which repo %s is in (%s). Nothing was changed.' % (cwd, said))


def where_of(top, common):
    """The Where of a repo: its name is the main folder's name (also in a worktree: its common git folder is <main>/.git),
    for a git folder somewhere else foo.git the name foo."""
    base = os.path.basename(common)
    if base == '.git':   # the usual repo, and its worktrees: the common git folder is <main>/.git
        name = os.path.basename(os.path.dirname(common))
    elif common:         # a git folder somewhere else (foo.git): the repo is foo, in every worktree
        name = base[:-4] if base.endswith('.git') and len(base) > 4 else base
    else:
        name = os.path.basename(top)
    # what the first version called the repo (the main folder's name, else the top folder's)
    legacy = os.path.basename(os.path.dirname(common)) if base == '.git' else os.path.basename(top)
    return Where(name or 'General', top, common, legacy or 'General')


def locate(cwd):
    """The Where of a working folder. The repo is found by looking up from the folder for a `.git` (find_git); git is asked
    only when none is found (ask_git): when it says the folder is in no repo, the folder is a plain folder."""
    if not isinstance(cwd, str) or not cwd or not os.path.isdir(cwd):
        raise Fail('no such folder: %s' % (cwd if isinstance(cwd, str) else '(none)'))
    cwd = os.path.realpath(cwd)
    found = find_git(cwd) or ask_git(cwd)
    if found is None:
        name = os.path.basename(cwd) or 'General'
        return Where(name, cwd, '', name)
    return where_of(*found)


def own_tops(where, tops):
    """The top folders in `tops` that belong to this repo: the same common git folder (for a plain folder, the same
    folder). Found by looking up for .git, so no git runs."""
    mine = where.common or where.top
    out = []
    for t in tops if isinstance(tops, list) else []:
        if not isinstance(t, str) or not os.path.isdir(t):
            continue
        found = find_git(t)
        if ((found[1] if found else '') or os.path.realpath(t)) == mine:
            out.append(t)
    return out


def migrate(where):
    """A data file of the first version, <name>.open.json (one file for every repo with that name), becomes this repo's
    file, once: it is moved to the new name when the repo has no file yet. Its top folders are those of every repo that had
    the name, so only this repo's stay (two clones with one name must not write each other's OPEN.md)."""
    old = os.path.join(STATES, safe(where.legacy) + '.open.json')
    if old == where.path or os.path.exists(where.path) or not os.path.isfile(old):
        return
    try:
        os.makedirs(STATES, exist_ok=True)
        with open(where.path + '.lock', 'w') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            if os.path.exists(where.path) or not os.path.isfile(old):   # another process did it
                return
            os.replace(old, where.path)
            try:
                d = load(where)
                d['tops'] = own_tops(where, d.get('tops'))
                save(where, d)
            except (Fail, OSError):
                pass   # a file that cannot be read stays as it is
        log('migrated %s to %s' % (os.path.basename(old), os.path.basename(where.path)))
    except OSError as e:
        log('error migrate %s: %s' % (os.path.basename(old), e))


def place(cwd):
    """locate(), and the data file of the first version moved to its new name when it is there."""
    where = locate(cwd)
    migrate(where)
    return where


def fresh(name):
    return {'version': 1, 'repo': name, 'counters': {}, 'items': [], 'tops': [], 'urls': {}, 'updated': ''}


def load(where):
    """The repo's data; a new one when there is no file. A file that cannot be read is Fail: it is never overwritten."""
    try:
        with open(where.path, encoding='utf-8') as f:
            d = json.load(f)
    except FileNotFoundError:
        return fresh(where.name)
    except (OSError, ValueError):
        d = None
    if not isinstance(d, dict) or not isinstance(d.get('items', []), list) \
            or not all(isinstance(i, dict) for i in d.get('items', [])):
        raise Fail('the data of %s cannot be read: %s (it is left as it is)' % (where.name, where.path))
    d.setdefault('items', [])
    for k, t in (('counters', dict), ('urls', dict), ('tops', list)):
        if not isinstance(d.get(k), t):
            d[k] = t()
    d.setdefault('version', 1)
    d.setdefault('updated', '')
    return d


def save(where, d):
    tmp = '%s.tmp%d' % (where.path, os.getpid())
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(d, f, indent=1, ensure_ascii=False)
    os.replace(tmp, where.path)


def foreign(top):
    """True when `top` holds an OPEN.md that this command did not make."""
    p = os.path.join(top, MD)
    if not os.path.lexists(p):
        return False
    try:
        with open(p, encoding='utf-8', errors='replace') as f:
            return not f.readline().startswith(TITLE)
    except OSError:
        return True


def tracked(top):
    """True when the repo tracks an OPEN.md in `top`: it is the project's own file, and is never overwritten. False when the
    answer is no or is not known (not a repo, slow, cannot run): such an OPEN.md is judged by foreign() only. Git is not asked
    when the folder has no OPEN.md yet (the first write), and waits at most TRACKED_WAIT seconds."""
    if not os.path.lexists(os.path.join(top, MD)):
        return False
    try:
        r = subprocess.run(['git', '-C', top, 'ls-files', '--', MD], capture_output=True, text=True, errors='replace',
                           timeout=TRACKED_WAIT, env=dict(os.environ, LC_ALL='C'))
        return r.returncode == 0 and r.stdout.strip() == MD
    except (OSError, subprocess.SubprocessError):
        return False


def own_file(top):
    """True when `top` holds an OPEN.md that this command made (a real file, not a link) and the repo does not track it."""
    p = os.path.join(top, MD)
    return os.path.isfile(p) and not os.path.islink(p) and not foreign(top) and not tracked(top)


def same_text(top, text):
    """True when the OPEN.md in `top` is a real file that holds exactly `text`."""
    p = os.path.join(top, MD)
    try:
        with open(p, encoding='utf-8', errors='replace') as f:
            return not os.path.islink(p) and f.read() == text
    except OSError:
        return False


class Tx:
    """One change of a repo's data, under its lock. Set `dirty` to save the data and write OPEN.md again."""
    def __init__(self, cwd, make_md=True):
        self.where = place(cwd)
        self.name, self.top, self.common = self.where.name, self.where.top, self.where.common
        self.d = None
        self.dirty = False
        self.touch = True   # the change moves the Updated time of OPEN.md
        self.make_md = make_md


@contextmanager
def transaction(cwd, strict=True, only_existing=False, make_md=True):
    """The data of the working folder's repo under its lock. strict: an OPEN.md that this command did not make in the
    working folder's top folder is Fail before anything changes (hooks are not strict: they keep the data and skip
    the file). only_existing: no data file means `tx.d` is None, and nothing is locked or made. make_md False (the
    hooks): outside a git repo, no OPEN.md is made, and one that a command made is kept up to date."""
    tx = Tx(cwd, make_md)
    if only_existing and not os.path.exists(tx.where.path):
        yield tx
        return
    os.makedirs(STATES, exist_ok=True)
    with open(tx.where.path + '.lock', 'w') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        tx.d = load(tx.where)
        if strict and foreign(tx.top):
            raise Fail('%s in %s was not made by claude-open, so it is not overwritten. Move or rename it, then run the '
                       'command again.' % (MD, tx.top))
        yield tx
        if tx.dirty:
            finish(tx)


def finish(tx):
    d = tx.d
    d['repo'] = tx.name
    closed = [i for i in d['items'] if i.get('closed')]
    for i in closed[:max(0, len(closed) - KEEP_CLOSED)]:
        d['items'].remove(i)
    prune_files(d)
    tops = [t for t in d['tops'] if isinstance(t, str)]
    if tx.top not in tops:
        tops.append(tx.top)
    d['tops'] = [t for t in dict.fromkeys(tops) if os.path.isdir(t)]   # a folder that is gone is dropped, never made again
    if tx.touch or not d.get('updated'):
        d['updated'] = now()
    save(tx.where, d)
    text = render(d)
    for t in d['tops']:
        if tx.make_md or tx.common or os.path.lexists(os.path.join(t, MD)):
            write_md(t, text)
    if tx.common:
        ensure_exclude(tx.common, tx.name)


def write_md(top, text):
    if foreign(top):
        return log('skip %s: it holds an %s that claude-open did not make' % (top, MD))
    if tracked(top):
        return log('skip %s: its %s is tracked, so it is not overwritten' % (top, MD))
    path = os.path.join(top, MD)
    tmp = os.path.join(top, '.%s.tmp%d' % (MD, os.getpid()))
    try:
        with open(tmp, 'w', encoding='utf-8') as f:
            f.write(text)
        os.replace(tmp, path)
    except OSError as e:
        log('error write %s: %s' % (path, e))
        try:
            os.remove(tmp)
        except OSError:
            pass


def ensure_exclude(common, name):
    """The line /OPEN.md in info/exclude of the common git folder, once."""
    path = os.path.join(common, 'info', 'exclude')
    try:
        try:
            with open(path, encoding='utf-8', errors='replace') as f:
                text = f.read()
        except FileNotFoundError:
            text = ''
        if any(l.strip() in (EXCLUDE_LINE, MD) for l in text.splitlines()):
            return
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, 'a', encoding='utf-8') as f:
            f.write(('' if not text or text.endswith('\n') else '\n') + EXCLUDE_LINE + '\n')
        log('exclude line added for %s: %s' % (name, path))
    except OSError as e:
        log('error exclude line for %s: %s' % (name, e))


# ---- the session of an item ----

def session_of_command():
    """(session, name) as claude-wait finds its session (notify.cse_id); else the Claude Code id; else blank."""
    cse = ''
    try:
        cse = load_module('notify').cse_id()
    except Exception:
        pass
    if cse:
        return cse, title_of(cse)
    return os.environ.get('CLAUDE_CODE_SESSION_ID', ''), ''


def session_of_hook(sid):
    """(session, name) for the session id a hook is given: the claude.ai id when the Kit knows the session by its
    transcript, else the id as it is."""
    if not isinstance(sid, str) or not sid:
        return '', ''
    for cse, x in (kit_state().get('sessions') or {}).items():
        if isinstance(x, dict) and os.path.basename(x.get('transcript') or '').startswith(sid):
            return cse, clean(x.get('title'))
    return sid, ''


def title_of(cse):
    x = (kit_state().get('sessions') or {}).get(cse)
    return clean(x.get('title')) if isinstance(x, dict) else ''


# ---- items ----

def sentences(text):
    """The number of sentences in a text: a . ! or ? followed by a space and a capital letter ends one, unless it follows
    an abbreviation (e.g. i.e. etc. vs.) or one letter. A digit after a period (Fig. 3, 2.5) does not start a sentence."""
    parts = re.split(r'(?<=[.!?])["\')\]]*\s+(?=["\'(\[]?[A-Z])', clean(text))
    out = []
    for p in parts:
        if out and ABBREV_RE.search(out[-1]):
            out[-1] += ' ' + p
        else:
            out.append(p)
    return len([p for p in out if p.strip()])


def new_item(d, kind, text, why='', rec='', status='', session=('', ''), steps=None):
    p = PREFIX[kind]
    nums = [int(i['id'][1:]) for i in d['items'] if str(i.get('id', '')).startswith(p) and str(i['id'][1:]).isdigit()]
    counted = d['counters'].get(p, 0)
    n = max([counted if isinstance(counted, int) else 0] + nums) + 1
    d['counters'][p] = n
    item = {'id': '%s%d' % (p, n), 'kind': kind, 'text': text, 'why': why, 'rec': rec, 'status': status,
            'session': session[0], 'session_name': session[1], 'added': now(), 'closed': '', 'closed_by': '', 'answer': '',
            'changed': now()}
    if kind == 'todo':   # an action for the person: the exact command or steps (an older action has none)
        item['steps'] = list(steps or [])
    d['items'].append(item)
    return item


def find(d, iid):
    iid = str(iid).strip().upper()
    return next((i for i in d['items'] if i.get('id') == iid), None)


def close_item(d, item, answer, by):
    item.update(closed=now(), closed_by=by, answer=clean(answer))
    d['items'].remove(item)
    d['items'].append(item)   # the closed items stay in the order they were closed


def number(i):
    n = str(i.get('id', ''))[1:]
    return int(n) if n.isdigit() else 0


def reopen_item(d, item):
    """A closed item is open again, as if it had not been closed: no answer, no closer, and its place among the open
    items of its kind is the place of its ID. Its ID is the same."""
    item.update(closed='', closed_by='', answer='', changed=now())
    d['items'].remove(item)
    kind = str(item.get('id', ''))[:1]
    at = next((k for k, i in enumerate(d['items'])
               if is_open(i) and str(i.get('id', ''))[:1] == kind and number(i) > number(item)), len(d['items']))
    d['items'].insert(at, item)


def is_open(i, kind=None):
    return not i.get('closed') and (kind is None or i.get('kind') == kind)


def session_label(i):
    """The name of the session in OPEN.md; a session the Kit has no name for shows only the time (its id is in the data)."""
    return clean(i.get('session_name'))


# ---- files made for the person (F items) ----

def is_url(t):
    return bool(re.match(r'https?://\S', str(t)))


def file_items(d):
    """The F entries, newest first."""
    out = [i for i in d['items'] if i.get('kind') == 'file' and not i.get('closed')]
    return sorted(out, key=lambda i: (str(i.get('added', '')), number(i)), reverse=True)


def day_number(stamp):
    """The calendar day of 'YYYY-MM-DD ...' as a number, or None."""
    try:
        return int(time.mktime(time.strptime(str(stamp)[:10], '%Y-%m-%d')) // 86400)
    except (ValueError, OverflowError):
        return None


def prune_files(d):
    """Entries older than FILE_DAYS (by calendar day) go, then only the newest FILE_MAX stay."""
    today = day_number(now())
    keep = file_items(d)
    if today is not None:
        keep = [i for i in keep if day_number(i.get('added')) is None or today - day_number(i.get('added')) <= FILE_DAYS]
    keep = keep[:FILE_MAX]
    d['items'] = [i for i in d['items'] if i.get('kind') != 'file' or i in keep]


def put_file(d, target, text, path=''):
    """An F entry for `target` (a full path or an address): the entry that has this target or this path is updated (same
    ID, new line and date), else a new one is made. A local file that has an address now (claude-link) keeps the address."""
    text = clean(text)
    text = text if len(text) <= FILE_TEXT_MAX else text[:FILE_TEXT_MAX - 4].rstrip() + ' ...'
    keys = {k for k in (target, path) if k}
    item = next((i for i in d['items'] if i.get('kind') == 'file' and keys & ({i.get('target'), i.get('path')} - {'', None})), None)
    if item is None:
        item = new_item(d, 'file', text)
        item['target'] = target
    elif path or not (item.get('path') and item.get('path') == target):
        item['target'] = target
    if path:
        item['path'] = path
    item.update(text=text, added=now())
    return item


def md_link(target, label):
    """A Markdown link that holds a path or an address with a space or a bracket."""
    t = target.replace(' ', '%20').replace('(', '%28').replace(')', '%29').replace('<', '%3C').replace('>', '%3E') \
        if is_url(target) else urllib.parse.quote(target, safe='/.')
    return '[%s](%s)' % (label.replace('[', '\\[').replace(']', '\\]'), t)


def file_label(i):
    t, path = str(i.get('target', '')), str(i.get('path', ''))
    if path or not is_url(t):
        return os.path.basename(path or t) or t
    bare = re.sub(r'^https?://', '', t)
    return bare if len(bare) <= 60 else bare[:57] + '...'


def file_line(i):
    line = '- **%s.** %s: %s (%s)' % (i['id'], md_link(str(i.get('target', '')), file_label(i)), i.get('text', ''),
                                      str(i.get('added', ''))[:10])
    return line + (' File: %s' % i['path'] if i.get('path') and is_url(str(i.get('target', ''))) else '')


def file_target(value, cwd):
    """What `claude-open file` is given: an address stays as it is; a path becomes the full path of a file that is there."""
    v = str(value).strip()
    if is_url(v):
        return v
    p = os.path.realpath(os.path.join(cwd, os.path.expanduser(v))) if v else ''
    if not p or not os.path.isfile(p):
        raise Fail('no such file: %s (give the path of a file that is there, or an address that starts with http)' % v)
    return p


# ---- OPEN.md and the plain text ----

def one_line_step(value):
    """A step on one line. A text step: runs of white space become one space. A command (starts with `$`) keeps the spaces
    inside it, because they can matter in quotes."""
    v = str(value if value is not None else '').strip()
    return re.sub(r'\s*\n\s*', ' ', v) if v.startswith('$') else clean(v)


def steps_of(i):
    """The steps of an action for the person: a list of one-line strings ([] for an older action, or data that is no list)."""
    steps = i.get('steps')
    return [x for x in map(one_line_step, steps) if x] if isinstance(steps, list) else []


def command_of(step):
    """The command in a step that starts with `$ `; None for a step that is a thing to do."""
    cmd = step[len(COMMAND_MARK):].strip() if step.startswith(COMMAND_MARK) else ''
    return cmd or None


def todo_lines(i):
    """An action for the person in OPEN.md. An older action, with no why and no steps, is one line. A new one is the title
    line, then under it, indented by the width of the list mark so a renderer keeps it in the item: the why as plain text
    (no label), then the steps in order. Each command is its own fenced bash block (so each can be copied on its own), the
    fence longer than any run of backticks in the command; the other steps are a numbered list, counted as read (a block
    between two of them does not stop the count). As plain text on a phone the lines read as they are."""
    out = ['- **%s.** %s' % (i['id'], i.get('text', ''))]
    blocks = [('why', [clean(i['why'])])] if clean(i.get('why')) else []
    n = 0
    for step in steps_of(i):
        cmd = command_of(step)
        if cmd is None:
            n += 1
            if blocks and blocks[-1][0] == 'list':
                blocks[-1][1].append('%d. %s' % (n, step))
            else:
                blocks.append(('list', ['%d. %s' % (n, step)]))
        else:
            fence = '`' * max(3, max([len(r) for r in re.findall(r'`+', cmd)] or [0]) + 1)
            blocks.append(('code', [fence + 'bash', cmd, fence]))
    if not blocks:
        return out
    for _, lines in blocks:
        out += [''] + ['  ' + l for l in lines]
    return out + ['']


def render(d):
    items = d['items']
    qs, acts, works = ([i for i in items if is_open(i, k)] for k in ('ask', 'todo', 'work'))
    closed = [i for i in items if i.get('closed')][::-1][:SHOW_CLOSED]
    lines = [TITLE + str(d.get('repo') or ''), '', 'Updated ' + hm(d.get('updated') or now()), '']
    lines += ['## Questions for you (%d)' % len(qs), '']
    for i in qs:
        lines += ['### %s. %s' % (i['id'], i.get('text', '')), '']
        if i.get('why'):
            lines += [i['why'], '']
        if i.get('rec'):
            lines += ['**Rec:** ' + i['rec'], '']
        lines += ['*%s*' % ', '.join(x for x in (session_label(i), hm(i.get('added'))) if x), '']
    if not qs:
        lines += ['None.', '']
    lines += ['## For you to do (%d)' % len(acts), '']
    for i in acts:
        lines += todo_lines(i)
    lines += ([''] if lines[-1] != '' else []) if acts else ['None.', '']
    lines += ['## Work in progress (%d)' % len(works), '']
    lines += ['- **%s.** %s%s' % (i['id'], i.get('text', ''), ': ' + i['status'] if i.get('status') else '') for i in works] \
        + ([''] if works else ['None.', ''])
    lines += ['## Closed (last %d)' % SHOW_CLOSED, '']
    for i in closed:
        a = clean(i.get('answer'))
        a = a if len(a) <= CLOSED_ANSWER_MAX else a[:CLOSED_ANSWER_MAX].rstrip() + ' ...'
        lines.append('- **%s.** %s%s (%s, %s)' % (i['id'], i.get('text', ''), ': ' + a if a else '',
                                                  i.get('closed_by') or 'agent', hm(i.get('closed'))))
    lines += [''] if closed else ['None.', '']
    files = file_items(d)
    lines += ['## Made for you (%d)' % len(files), '']
    lines += [file_line(i) for i in files] + ([''] if files else ['None.', ''])
    return '\n'.join(lines)


def item_lines(i, cut=False):
    """The lines of one open item for `show` and for the restore (cut: the long fields are shortened)."""
    def f(s, n):
        s = clean(s)
        return s if not cut or len(s) <= n else s[:n].rstrip() + ' ...'
    if i.get('kind') == 'ask':
        out = ['%s. %s' % (i['id'], f(i.get('text'), CUT_TEXT))]
        if i.get('why'):
            out.append('  Why: ' + f(i['why'], CUT_WHY))
        if i.get('rec'):
            out.append('  Rec: ' + f(i['rec'], CUT_REC))
        return out
    if i.get('kind') == 'work':
        return ['%s. %s%s' % (i['id'], f(i.get('text'), CUT_TEXT), ': ' + f(i['status'], CUT_REC) if i.get('status') else '')]
    out = ['%s. %s' % (i['id'], f(i.get('text'), CUT_TEXT))]
    if i.get('kind') == 'todo':
        if clean(i.get('why')):
            out.append('  Why: ' + f(i['why'], CUT_WHY))
        out += ['  Step %d: %s' % (n, step if not cut or len(step) <= CUT_REC else step[:CUT_REC].rstrip() + ' ...')
                for n, step in enumerate(steps_of(i), 1)]
    return out


def sections(d):
    """[(heading, [open items])] in the order of OPEN.md."""
    return [(h, [i for i in d['items'] if is_open(i, k)]) for h, k in
            (('Questions for you', 'ask'), ('For you to do', 'todo'), ('Work in progress', 'work'))]


def show_text(d):
    out = []
    for head, its in sections(d):
        out.append('%s (%d):' % (head, len(its)))
        for i in its:
            out += item_lines(i)
        if not its:
            out.append('None.')
    files = file_items(d)
    if files:
        out.append('Made for you (%d):' % len(files))
        out += ['%s. %s: %s (%s)' % (i['id'], file_label(i), i.get('text', ''), str(i.get('added', ''))[:10]) for i in files]
    return '\n'.join(out)


def counts(d):
    return tuple(len(its) for _, its in sections(d))


def main_top(where):
    """The top folder whose OPEN.md the link names: the repo's main checkout, the parent of the common git folder (found without
    git), whichever folder or worktree the command runs in. So a session whose folder moved into an agent's worktree
    still links the repo's own OPEN.md. When there is no main checkout to find (a plain folder, a git folder somewhere else
    such as foo.git, a main folder that is gone), it is the working folder's own top folder."""
    common = where.common
    if common and os.path.basename(common) == '.git' and os.path.isdir(os.path.dirname(common)):
        return os.path.dirname(common)
    return where.top


def link_line(d, top):
    """The line that ends a message: the counts, and the full path of the OPEN.md in `top` (never a relative one: a session's
    folder can move, and a relative link would then open another file or none)."""
    q, a, w = counts(d)
    parts = (['%d question%s' % (q, '' if q == 1 else 's')] if q else []) + (['%d for you' % a] if a else []) \
        + (['%d in progress' % w] if w else [])
    return '[Open items: %s](%s)' % (', '.join(parts) or 'none', urllib.parse.quote(os.path.join(top, MD), safe='/.'))


# ---- the commands ----

def required(value, flag, what):
    v = clean(value)
    if not v:
        raise Fail('%s is needed: %s' % (flag, what))
    return v


def check_why(value, most=WHY_MAX):
    """--why of a question (1 or 2 sentences of background) or, with most=TODO_WHY_MAX, of an action (1 short sentence)."""
    what = '1 or 2 sentences of background' if most > 1 else '1 short sentence that says why it is needed'
    v = required(value, '--why', what)
    n = sentences(v)
    if n > most:
        raise Fail('--why has %d sentences. Use %s.' % (n, what))
    return v


def check_steps(values):
    """The --steps of an action: one entry for each, on one line, a number in front dropped. A command starts with `$ `."""
    if not values:
        raise Fail("--steps is needed: the exact command, written as '$ <command>' in single quotes, or the steps the "
                   "person must do. Give --steps once for each step.")
    out = []
    for v in values:
        raw = STEP_NUM_RE.sub('', str(v).strip())
        if not raw:
            raise Fail('--steps must not be empty: give the exact command (start it with "$ ") or the step to do')
        if raw.startswith('$'):   # a command: its own line, and the spaces inside it stay
            if '\n' in raw:
                raise Fail('--steps: a command must be on one line. Give each command in its own --steps.')
            if not raw[1:].strip():
                raise Fail('--steps: a step that starts with "$ " needs the command after it')
        out.append(one_line_step(raw))
    return out


def cmd_ask(a):
    text = required(a.text, 'the question', 'the text of the question')
    why, rec = check_why(a.why), required(a.rec, '--rec', 'your recommendation')
    sess = session_of_command()
    with transaction(os.getcwd()) as tx:
        item = new_item(tx.d, 'ask', text, why=why, rec=rec, session=sess)
        tx.dirty = True
    log('ask %s' % item['id'])
    print(item['id'])


def cmd_todo(a):
    text = required(a.text, 'the text', 'what only the person can do')
    problems = []   # both --why and --steps are needed: one message says everything to add
    try:
        why = check_why(a.why, TODO_WHY_MAX)
    except Fail as e:
        why = ''
        problems.append(str(e))
    try:
        steps = check_steps(a.steps)
    except Fail as e:
        steps = []
        problems.append(str(e))
    if problems:   # each part is a sentence: a period between them
        raise Fail(' '.join(x if x.endswith(('.', '!', '?')) else x + '.' for x in problems))
    sess = session_of_command()
    with transaction(os.getcwd()) as tx:
        item = new_item(tx.d, 'todo', text, why=why, steps=steps, session=sess)
        tx.dirty = True
    log('todo %s' % item['id'])
    print(item['id'])


def says_parked(status):
    """True when a work status says the work is parked or in the backlog. A status that denies it (`not parked, running`,
    `taken out of the backlog`) does not: a word in the 4 words before `parked` or `backlog`, in the same clause, that
    denies it (not, no, never, without, off, out of, from, n't)."""
    for m in PARKED_RE.finditer(str(status)):
        clause = re.split(r'[,;.:()\n]', str(status)[:m.start()])[-1]
        if not NEGATED_RE.search(' '.join(clause.split()[-4:])):
            return True
    return False


def cmd_work(a):
    text = required(a.text, 'the text', 'the piece of work')
    status = required(a.status, '--status', 'where the work stands')
    if says_parked(status):
        raise Fail(PARKED_TEXT)
    sess = session_of_command()
    with transaction(os.getcwd()) as tx:
        item = new_item(tx.d, 'work', text, status=status, session=sess)
        item['cc'] = os.environ.get('CLAUDE_CODE_SESSION_ID', '')   # the Claude Code session that made it (an edit changes it)
        tx.dirty = True
    log('work %s' % item['id'])
    print(item['id'])


def cmd_file(a):
    text = required(a.text, 'the one line', 'what the file, page or artifact is')
    target = file_target(a.target, os.getcwd())
    with transaction(os.getcwd()) as tx:
        item = put_file(tx.d, target, text)
        tx.dirty = True
    log('file %s' % item['id'])
    print(item['id'])


def item_id(text):
    iid = str(text).strip().upper()
    if not re.fullmatch(r'[QAWF]\d+', iid):
        raise Fail('%s is not an item ID (for example Q14, A3, W7, F2)' % text)
    return iid


def cmd_edit(a):
    iid = item_id(a.id)
    given = {k: getattr(a, k) for k in ('text', 'why', 'rec', 'status', 'steps') if getattr(a, k) is not None}
    if not given:
        raise Fail('nothing to change: give --text, --why, --rec, --status or --steps')
    with transaction(os.getcwd()) as tx:
        item = find(tx.d, iid)
        if not item:
            raise Fail('no item %s' % iid)
        if item.get('closed'):
            raise Fail('%s is closed' % iid)
        if item.get('kind') == 'file':
            raise Fail('%s is a file made for you. Run claude-open file <path-or-url> "<line>" again to change its line, or '
                       'claude-open close %s to remove it.' % (iid, iid))
        for field, value in given.items():
            if field == 'why' and item['kind'] == 'work':
                raise Fail('--why is only for a question or an action for you (%s is work)' % iid)
            if field == 'rec' and item['kind'] != 'ask':
                raise Fail('--rec is only for a question (%s is not one)' % iid)
            if field == 'status' and item['kind'] != 'work':
                raise Fail('--status is only for work (%s is not work)' % iid)
            if field == 'steps' and item['kind'] != 'todo':
                raise Fail('--steps is only for an action for you (%s is not one)' % iid)
            if field == 'why':
                item[field] = check_why(value, TODO_WHY_MAX if item['kind'] == 'todo' else WHY_MAX)
            elif field == 'steps':
                item[field] = check_steps(value)
            else:
                item[field] = required(value, '--' + field, 'it must not be empty')
            if field == 'status' and says_parked(item[field]):
                raise Fail(PARKED_TEXT)
        item['changed'] = now()
        if item['kind'] == 'work' and os.environ.get('CLAUDE_CODE_SESSION_ID'):
            item['cc'] = os.environ['CLAUDE_CODE_SESSION_ID']
        tx.dirty = True
    log('edit %s' % iid)
    print('%s changed' % iid)


def cmd_close(a):
    iid = item_id(a.id)
    with transaction(os.getcwd()) as tx:
        item = find(tx.d, iid)
        if not item:
            raise Fail('no item %s' % iid)
        if item.get('kind') == 'file':   # an entry of Made for you is removed, not kept in Closed
            tx.d['items'].remove(item)
            tx.dirty = True
            log('file %s removed' % iid)
            print('%s removed' % iid)
            return
        if item.get('closed'):
            print('%s is closed already' % iid)
            return
        close_item(tx.d, item, a.answer or '', 'agent')
        tx.dirty = True
    log('close %s by agent' % iid)
    print('%s closed' % iid)


def cmd_reopen(a):
    iid = item_id(a.id)
    with transaction(os.getcwd()) as tx:
        item = find(tx.d, iid)
        if not item:
            raise Fail('no item %s' % iid)
        if item.get('kind') == 'file':
            raise Fail('%s is a file made for you, not a question, action or work. Run claude-open file again to add it.' % iid)
        if not item.get('closed'):
            print('%s is open already' % iid)
            return
        reopen_item(tx.d, item)
        tx.dirty = True
    log('reopen %s' % iid)
    print('%s reopened' % iid)


def cmd_show(a):
    where = place(os.getcwd())
    print(show_text(load(where)))


def cmd_link(a):
    with transaction(os.getcwd()) as tx:
        top = main_top(tx.where)   # the repo's main checkout, from any worktree
        if top != tx.top and foreign(top):
            raise Fail('%s in %s was not made by claude-open, so it is not overwritten. Move or rename it, then run the '
                       'command again.' % (MD, top))
        known = [os.path.realpath(t) for t in tx.d['tops'] if isinstance(t, str)]
        copy = tx.top != top   # a worktree: the Claude app opens only a file in the session's folders, so the link names the copy there
        if not os.path.exists(tx.where.path) or not os.path.exists(os.path.join(top, MD)) or top not in known \
                or (copy and not same_text(tx.top, render(tx.d))):
            if top not in known:
                tx.d['tops'].append(top)   # kept up to date from now on, like every top folder
            tx.touch = False   # making the file is not a change of the items
            finish(tx)         # a link must open something: the files are made first
        if copy and tx.common:
            ensure_exclude(tx.common, tx.name)
        named = tx.top if copy and own_file(tx.top) else top   # no copy (a tracked OPEN.md): the main file
        line = link_line(tx.d, named)
    print(line)
    # on stderr, so stdout stays the line alone: the phone opens the link only for a file that is on the phone, and a file card
    # (SendUserFile) puts it there. Claude Code has that tool only while a Remote Control client is connected, and the session
    # knows whether it has it, so the Kit does not look at the kind of session: with the tool the card is the pointer to OPEN.md
    # (no link line), without it the link line is (no card). The same hint in every session.
    print('claude-open: if this session has SendUserFile, send OPEN.md with it at the end of the turn. Print no link line then. '
          'The file: %s. Without SendUserFile, end the message with the link line and send no card.' % os.path.join(named, MD),
          file=sys.stderr)


class Parser(argparse.ArgumentParser):
    def error(self, message):
        raise Fail(message)


def parser():
    p = Parser(prog='claude-open', description=(
        'The open items of this repo, in OPEN.md at the top of the repo. Keep each open question, each action only the '
        'person can do and each piece of work here. The person reads OPEN.md in the side panel of the Claude app, and answers '
        'a question with a line that starts with its ID, for example "Q14: 30 days".'))
    sub = p.add_subparsers(dest='cmd', metavar='command', parser_class=Parser)
    s = sub.add_parser('ask', help='add a question; prints its ID, for example Q14')
    s.add_argument('text', help='the question')
    s.add_argument('--why', help='1 or 2 sentences of background (needed)')
    s.add_argument('--rec', help='your recommendation (needed)')
    s = sub.add_parser('todo', help='add an action only the person can do; prints its ID, for example A3')
    s.add_argument('text')
    s.add_argument('--why', help='1 short sentence: why it is needed (needed)')
    s.add_argument('--steps', action='append', help="the exact command, written as '$ <command>' in single quotes (the "
                   "shell then keeps it as it is), or a step to do (needed); give --steps once for each step, in order")
    s = sub.add_parser('work', help='add a piece of work; prints its ID, for example W7')
    s.add_argument('text')
    s.add_argument('--status', help='where the work stands (needed)')
    s = sub.add_parser('edit', help='change an open item')
    s.add_argument('id')
    for flag in ('text', 'why', 'rec', 'status'):
        s.add_argument('--' + flag)
    s.add_argument('--steps', action='append', help='all the steps of an action again, once for each step (replaces them)')
    s = sub.add_parser('close', help='close an item, with the answer when there is one')
    s.add_argument('id')
    s.add_argument('--answer')
    s = sub.add_parser('reopen', help='open a closed item again, to undo a close that was wrong')
    s.add_argument('id')
    s = sub.add_parser('file', help='add a file, page or artifact made for the person; prints its ID, for example F3')
    s.add_argument('target', help='the path of a file, or the address of a page or artifact')
    s.add_argument('text', help='what it is, one line')
    sub.add_parser('show', help='print the open items as plain text')
    sub.add_parser('link', help='print the line to end a message with: the link to OPEN.md')
    return p


COMMANDS = {'ask': cmd_ask, 'todo': cmd_todo, 'work': cmd_work, 'file': cmd_file, 'edit': cmd_edit, 'close': cmd_close, 'reopen': cmd_reopen,
            'show': cmd_show, 'link': cmd_link}


def cli(argv):
    try:
        a = parser().parse_args(argv)
        if not a.cmd:
            raise Fail('give a command: ask, todo, work, file, edit, close, reopen, show or link (claude-open --help)')
        COMMANDS[a.cmd](a)
        return 0
    except Fail as e:
        print('claude-open: %s' % e, file=sys.stderr)
        return 1
    except SystemExit as e:   # --help
        return e.code if isinstance(e.code, int) else 0
    except OSError as e:
        print('claude-open: %s' % e, file=sys.stderr)
        return 1


# ---- hooks ----

def answers_in(prompt):
    """[(ID, answer)] from the lines of a prompt that start with the ID of a Q or A item. Only the ID at the start of a
    line counts (after a list number or a bullet), and only the first one: the answer is the rest of the line, and an ID
    in it closes nothing. The ID is followed by `:`, `)`, `.` or ` -` (a bare `Q14 yes` is no answer). Lines in fenced
    code blocks and lines that end in `?` are skipped. A quoted line (`>`) never starts with an ID, so it closes
    nothing. An ID in lower case counts."""
    out, fence = [], ''
    for line in str(prompt).splitlines():
        f = FENCE_RE.match(line)
        if f:   # ``` or ~~~ opens a code block, the same mark closes it
            fence = '' if fence == f.group(1)[0] else (fence or f.group(1)[0])
            continue
        s = line.strip()
        if fence or not s or s.endswith('?'):
            continue
        m = ANSWER_RE.match(s[LEAD_RE.match(s).end():])
        if not m:
            continue
        answer = m.group(2).strip().rstrip(' ,;')[:ANSWER_MAX].rstrip()
        if answer:
            out.append((m.group(1).upper(), answer))
    return out


def hook_prompt(data):
    """The context for a typed prompt: one line for each open Q or A item that its lines answered ('' for none)."""
    try:
        prompt, cwd = data.get('prompt'), data.get('cwd')
        found = answers_in(prompt) if isinstance(prompt, str) else []
        if not found or not isinstance(cwd, str):
            return ''
        lines = []
        with transaction(cwd, strict=False, only_existing=True, make_md=False) as tx:
            if tx.d is None:
                return ''
            for iid, answer in found:
                item = find(tx.d, iid)
                if item and item.get('kind') in ('ask', 'todo') and not item.get('closed'):
                    close_item(tx.d, item, answer, 'you')
                    lines.append('The person answered %s: %s%s It is closed in OPEN.md. %s' % (
                        iid, item['answer'], '' if item['answer'].endswith(('.', '!', '?')) else '.', UNDO % iid))
                    log('close %s by you' % iid)
            tx.dirty = bool(lines)
        return '\n'.join(lines)
    except Exception as e:
        log('error prompt: %s %s' % (type(e).__name__, str(e)[:160]))
        return ''


MACHINE_STARTS = ('[Sttark Claude Kit]', 'Stop hook feedback', 'This session is being continued from a previous conversation',
                  'Caveat: The messages below were generated by the user while running local commands', '<local-command-',
                  '[Request interrupted by user')   # a user message that starts so did not come from the person typing
USER_ROLE_RE = re.compile(rb'"role":\s*"user"')


def typed_entry(e, daylog):
    """True when a transcript entry is a message the person typed: a user message of the main thread, with text that the
    day log counts as typed (no tool result, no task notice, no slash command), and that is no machine message that
    Claude Code or the Kit writes as a user message (a Kit check-in, a Stop hook's feedback, the summary after a
    compaction, a caveat for a local command, an interrupt)."""
    msg = e.get('message') if isinstance(e, dict) else None
    if not isinstance(msg, dict) or e.get('isSidechain') or e.get('isMeta') or e.get('isCompactSummary') or msg.get('role') != 'user' \
            or e.get('type') == 'api-request-blob':   # a copy of a request to the API (it can start with a hook's system-reminder), no prompt
        return False
    text = daylog.user_text(msg)
    return text is not None and not text.lstrip().startswith(MACHINE_STARTS)


def turn_start(tp):
    """The start of this turn, as the local time stamp of an item ('YYYY-MM-DD HH:MM:SS'): the time of the last message
    that the person typed in the transcript (typed_entry()). Read from the end of the file, in growing pieces, so a long
    transcript costs only its last turn. '' when it cannot be found."""
    try:
        daylog = load_module('daylog')
        path = os.path.expanduser(tp)
        size, chunk = os.path.getsize(path), 1 << 20
        while True:
            with open(path, 'rb') as f:
                f.seek(max(0, size - chunk))
                data = f.read()
            if chunk < size:
                data = data[data.find(b'\n') + 1:]   # the piece starts inside a line: leave that line out
            for raw in reversed(data.split(b'\n')):
                if not USER_ROLE_RE.search(raw):
                    continue
                try:
                    e = json.loads(raw.decode('utf-8', 'replace'))
                except ValueError:
                    continue
                if typed_entry(e, daylog):
                    at = str(e.get('timestamp') or '')
                    return time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(
                        calendar.timegm(time.strptime(at[:19], '%Y-%m-%dT%H:%M:%S')))) if at else ''
            if chunk >= size:
                return ''
            chunk *= 4
    except Exception:
        return ''


def stale_work(d, data):
    """The open W items of this session whose status did not change in this turn, when this session has no agent and no
    background command at work (the Kit's own count, checkin-timer.py running(): an agent that went quiet counts as not
    sure, so nothing is blocked then). [] for none, and when the turn's start or the work cannot be read."""
    sid = data.get('session_id')
    if not isinstance(sid, str) or not sid:
        return []
    mine = (sid, session_of_hook(sid)[0])
    owned = [i for i in d['items'] if is_open(i, 'work') and (i.get('cc') or i.get('session')) in mine]
    tp = data.get('transcript_path')
    if not owned or not isinstance(tp, str) or not tp:
        return []
    start = turn_start(tp)
    stale = [i for i in owned if start and str(i.get('changed') or i.get('added') or '') and
             str(i.get('changed') or i.get('added')) < start]
    if not stale:
        return []
    try:
        w = load_module('checkin-timer').running(os.path.expanduser(tp), time.time())
    except Exception as e:
        log('error stop running work: %s %s' % (type(e).__name__, str(e)[:160]))
        return []
    return [] if w.get('agents') or w.get('commands') or w.get('quiet') else stale


def named_by(sid):
    """{agent id, or 'item W3': when} that the Stop hook named in the session `sid` (stale-named.json)."""
    try:
        told = json.load(open(STALE_AGENTS)).get(sid)
        return told if isinstance(told, dict) else {}
    except (OSError, ValueError, AttributeError):
        return {}


def transcript_time(owner):
    """When the transcript of the session `owner` was last written (seconds, 0 when there is none): a Claude Code id is
    a <id>.jsonl in a folder of ~/.claude/projects, and a claude.ai id (cse_...) is the transcript that the Kit's state
    names."""
    if owner.startswith('cse_'):
        x = (kit_state().get('sessions') or {}).get(owner)
        paths = [os.path.expanduser(x.get('transcript') or '')] if isinstance(x, dict) and x.get('transcript') else []
    else:
        root = os.path.join(CLAUDE_DIR, 'projects')
        try:
            paths = [os.path.join(root, n, owner + '.jsonl') for n in os.listdir(root)]
        except OSError:
            paths = []
    times = []
    for p in paths:
        try:
            times.append(os.stat(p).st_mtime)
        except OSError:
            pass
    return max(times, default=0)


def orphan_work(d, data, repo_key):
    """The open W items of this repo that no session looks after: made or last edited by another session whose
    transcript has had no write for 24 hours (it ended, or the person ran /clear and got a new session id), and
    with no change in the item for 24 hours; not yet named in this session. A session with no known owner (blank `cc`
    and `session`) is left out. [] for none."""
    sid = data.get('session_id')
    if not isinstance(sid, str) or not sid:
        return []
    mine = (sid, session_of_hook(sid)[0])
    try:
        clock = time.mktime(time.strptime(now()[:19], '%Y-%m-%d %H:%M:%S'))
    except (ValueError, OverflowError):
        return []
    told, times, out = named_by(sid), {}, []
    for i in d['items']:
        owner = str(i.get('cc') or i.get('session') or '')
        if not is_open(i, 'work') or not owner or owner in mine or 'item %s %s' % (repo_key, i['id']) in told:
            continue
        try:
            changed = time.mktime(time.strptime(str(i.get('changed') or i.get('added'))[:19], '%Y-%m-%d %H:%M:%S'))
        except (ValueError, OverflowError):
            continue
        if clock - changed < STALE_SECONDS:
            continue
        if owner not in times:
            times[owner] = transcript_time(owner)
        if time.time() - times[owner] >= STALE_SECONDS:
            out.append(i)
    return out[:ORPHAN_MAX]


def stale_agent_text(data):
    """(the text, the IDs it names) for the stale background agents of this session that the Stop hook has not named
    yet; ('', []) for none. A stale agent is one with no write to its record for STALE_AGENT_MIN minutes (checkin-timer.py
    stale_agents(), the cheap check) and no notice that it ended. Only the agents of this session's own transcript count."""
    sid, tp = data.get('session_id'), data.get('transcript_path')
    if not isinstance(sid, str) or not sid or not isinstance(tp, str) or not tp:
        return '', []
    timer = load_module('checkin-timer')
    told = named_by(sid)
    stale = timer.stale_agents(os.path.expanduser(tp), time.time(), skip=told)
    if not stale:
        return '', []
    new = [a for a in stale if a['id'] not in told][:STALE_AGENTS_MAX]
    if not new:
        return '', []
    lines = '\n'.join('- "%s" (ID %s), quiet for %d minutes' % (clean(a['what'] or 'unnamed')[:80], a['id'], round(a['quiet'] / 60))
                      for a in new)
    return STALE_AGENT_TEXT % (timer.STALE_AGENT_MIN, lines), [a['id'] for a in new]


def remember_named(sid, ids):
    """Keep that the Stop hook named these agents of the session, so it names each one once."""
    try:
        os.makedirs(KIT, exist_ok=True)
        with open(STALE_AGENTS + '.lock', 'w') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            try:
                data = json.load(open(STALE_AGENTS))
                data = data if isinstance(data, dict) else {}
            except (OSError, ValueError):
                data = {}
            t = time.time()
            data = {s: {a: w for a, w in v.items() if t - w < STALE_AGENTS_KEEP} for s, v in data.items() if isinstance(v, dict)}
            data = {s: v for s, v in data.items() if v}
            data.setdefault(sid, {}).update({a: t for a in ids})
            with open(STALE_AGENTS + '.tmp', 'w') as f:
                json.dump(data, f)
            os.replace(STALE_AGENTS + '.tmp', STALE_AGENTS)
    except Exception as e:
        log('error stale agents memory: %s %s' % (type(e).__name__, str(e)[:160]))


def stale_note(i):
    """' (no change for N days)' for work whose status is older than 24 hours (by its changed time, else the time it was
    added), else ''."""
    try:
        then = time.mktime(time.strptime(str(i.get('changed') or i.get('added'))[:19], '%Y-%m-%d %H:%M:%S'))
        age = time.mktime(time.strptime(now()[:19], '%Y-%m-%d %H:%M:%S')) - then
    except (ValueError, OverflowError):
        return ''
    n = int(age // 86400)
    return ' (no change for %d day%s)' % (n, '' if n == 1 else 's') if age > STALE_SECONDS and n >= 1 else ''


def card_sent(tp, files_, cwd):
    """True when this turn holds a SendUserFile of this repo's OPEN.md (`files_`: its real paths, the ones claude-open link names): a
    session that has that tool (Remote Control connected) gives OPEN.md as a file card, in place of the link line. This turn is what follows the last message the person typed
    (typed_entry()). Read from the end of the file, in growing pieces. False when it cannot be read: the link is then asked for."""
    try:
        daylog = load_module('daylog')
        path = os.path.expanduser(tp)
        size, chunk = os.path.getsize(path), 1 << 20
        while True:
            with open(path, 'rb') as f:
                f.seek(max(0, size - chunk))
                raw = f.read()
            if chunk < size:
                raw = raw[raw.find(b'\n') + 1:]   # the piece starts inside a line: leave that line out
            for line in reversed(raw.split(b'\n')):
                if USER_ROLE_RE.search(line):
                    try:
                        if typed_entry(json.loads(line.decode('utf-8', 'replace')), daylog):
                            return False   # the start of this turn, and no card since
                    except ValueError:
                        pass
                elif b'SendUserFile' in line and MD.encode() in line:
                    try:
                        e = json.loads(line.decode('utf-8', 'replace'))
                    except ValueError:
                        continue
                    msg = e.get('message') if isinstance(e, dict) else None
                    blocks = msg.get('content') if isinstance(msg, dict) else None
                    for b in blocks if isinstance(blocks, list) else []:
                        fs = (b.get('input') or {}).get('files') if isinstance(b, dict) and b.get('name') == 'SendUserFile' else None
                        if any(isinstance(x, str) and x.strip() and full_path(x.strip(), cwd) in files_ for x in (fs if isinstance(fs, list) else [])):
                            return True
            if chunk >= size:
                return False
            chunk *= 4
    except Exception:
        return False


def hook_stop(data, reply, question):
    """The reason to block this Stop once ('' for none): `question` (the question text of the reply, '' for none) has no
    ID of an open Q item in the reply, or the repo has open items data and the reply gives OPEN.md in no way (it does not
    end with the OPEN.md link and this turn sent no SendUserFile of this repo's OPEN.md) or in both ways (the link and the
    card), or this session has open work that did not change in this turn and no agent or background command at work
    (stale_work). The reasons come in one block, and stop_hook_active ends it: one block for each turn."""
    try:
        if data.get('stop_hook_active') or data.get('agent_id') or not isinstance(reply, str) or not reply.strip():
            return ''
        where = place(data.get('cwd'))
        exists = os.path.exists(where.path)
        d = load(where) if exists else None
        reason = ''
        if question:
            named = set(re.findall(r'(?<![A-Za-z0-9_])(Q\d+)(?![A-Za-z0-9_])', reply))
            if not any(i['id'] in named for i in (d or {'items': []})['items'] if is_open(i, 'ask')):
                reason = ASK_REASON
        if not reason and exists:
            last = next((l for l in reversed(reply.splitlines()) if l.strip()), '')
            tp = data.get('transcript_path')
            card = isinstance(tp, str) and bool(tp) and card_sent(
                tp, {os.path.realpath(os.path.join(t, MD)) for t in (main_top(where), where.top)}, data.get('cwd'))
            if LINK_END_RE.search(last):
                if card:
                    reason = BOTH_REASON   # one pointer to OPEN.md, not two
            elif not card:
                reason = LINK_REASON   # the link line, or a card of OPEN.md in this turn: either one is the pointer
        why = ['a question with no open Q ID' if reason == ASK_REASON else ('a card and the link line' if reason == BOTH_REASON else 'no OPEN.md link at the end and no card')] if reason else []
        try:   # first of the stale parts: the agent is stopped, then the work is judged
            agents_text, agent_ids = stale_agent_text(data)
        except Exception as e:
            log('error stop stale agents: %s %s' % (type(e).__name__, str(e)[:160]))
            agents_text, agent_ids = '', []
        if agents_text:
            reason = reason + '\n' + agents_text if reason else agents_text
            why.append('stale agents ' + ' '.join(agent_ids))
        stale = stale_work(d, data) if d else []
        if stale:
            text = STALE_REASON % ', '.join('%s (%s)' % (i['id'], clean(i.get('text'))[:80]) for i in stale)
            reason = reason + '\n' + text if reason else text
            why.append('stale work ' + ' '.join(i['id'] for i in stale))
        repo_key = os.path.basename(where.path)
        try:
            orphans = orphan_work(d, data, repo_key) if d else []
        except Exception as e:
            log('error stop orphan work: %s %s' % (type(e).__name__, str(e)[:160]))
            orphans = []
        if orphans:
            text = ORPHAN_TEXT % ', '.join('%s (%s)' % (i['id'], clean(i.get('text'))[:80]) for i in orphans)
            reason = reason + '\n' + text if reason else text
            why.append('work of ended sessions ' + ' '.join(i['id'] for i in orphans))
        if reason:
            if agent_ids or orphans:
                remember_named(data['session_id'], agent_ids + ['item %s %s' % (repo_key, i['id']) for i in orphans])
            log('stop block %s: %s' % (where.name, ', '.join(why)))
        return reason
    except Exception as e:
        log('error stop: %s %s' % (type(e).__name__, str(e)[:160]))
        return ''


def option_text(q):
    opts = q.get('options')
    parts = []
    for o in opts if isinstance(opts, list) else []:
        if isinstance(o, dict):
            label = clean(re.sub(r'\s*\(Recommended\)\s*$', '', str(o.get('label', ''))))
            desc = clean(o.get('description'))
            if label:
                parts.append(label + (' (%s)' % desc if desc else ''))
        elif isinstance(o, str) and clean(o):
            parts.append(clean(re.sub(r'\s*\(Recommended\)\s*$', '', o)))
    return ('Options: ' + '; '.join(parts) + '.')[:600] if parts else ''


def recommended(q):
    opts = q.get('options')
    for o in opts if isinstance(opts, list) else []:
        label = str(o.get('label', '')) if isinstance(o, dict) else str(o)
        if re.search(r'\(Recommended\)\s*$', label):
            return clean(re.sub(r'\s*\(Recommended\)\s*$', '', label))
    return ''


def hook_ask(data, questions, answers):
    """AskUserQuestion questions (the tool input's dicts) into the data as Q items; `answers` is {question: answer}.
    An answered question is closed at once (history). Returns the number made."""
    try:
        made = 0
        with transaction(data.get('cwd'), strict=False, make_md=False) as tx:
            sess = session_of_hook(data.get('session_id'))
            for q in questions:
                text = clean(q.get('question'))
                if not text:
                    continue
                item = new_item(tx.d, 'ask', text, why=option_text(q), rec=recommended(q), session=sess)
                answer = clean(answers.get(str(q.get('question', ''))))
                if answer:
                    close_item(tx.d, item, answer, 'you')
                made += 1
            tx.dirty = made > 0
        if made:
            log('ask tool: %d questions, %d answered' % (made, sum(1 for q in questions if clean(answers.get(str(q.get('question', '')))))))
        return made
    except Exception as e:
        log('error ask: %s %s' % (type(e).__name__, str(e)[:160]))
        return 0


def strings_in(x, depth=0):
    """Every string in a tool result of any shape (text, a dict, a list of content parts)."""
    if isinstance(x, str):
        yield x
    elif depth < 6 and isinstance(x, dict):
        for v in x.values():
            yield from strings_in(v, depth + 1)
    elif depth < 6 and isinstance(x, list):
        for v in x:
            yield from strings_in(v, depth + 1)


def first_url(resp, prefer=()):
    """The first web address in a tool result; a value under one of the `prefer` keys of a dict comes first."""
    if isinstance(resp, dict):
        for k in prefer:
            for s in strings_in(resp.get(k)):
                m = URL_RE.search(s)
                if m:
                    return m.group(0).rstrip('.,;:!?')
    for s in strings_in(resp):
        m = URL_RE.search(s)
        if m:
            return m.group(0).rstrip('.,;:!?')
    return ''


def describe_file(path):
    """One line for a file: the first heading of a .md file, the title of an .html file, else the file name."""
    name = os.path.basename(path)
    try:
        with open(path, encoding='utf-8', errors='replace') as f:
            head = f.read(8192)
        if path.lower().endswith('.md'):
            for line in head.splitlines()[:30]:
                if line.startswith('#') and clean(line.lstrip('#')):
                    return clean(line.lstrip('#'))
        elif path.lower().endswith('.html'):
            m = re.search(r'<title[^>]*>(.*?)</title>', head, re.I | re.S)
            if m and clean(m.group(1)):
                return clean(re.sub(r'<[^>]+>', '', m.group(1)))
    except OSError:
        pass
    return name


def in_own_folder(real):
    for own in (KIT, os.path.expanduser('~/.claude')):
        own = os.path.realpath(own)
        if real == own or real.startswith(own + os.sep):
            return True
    return False


def untracked(top, real):
    """True when git says the repo does not track the file (`git ls-files --error-unmatch` exits 1). A git that cannot
    answer is not a yes."""
    try:
        r = subprocess.run(['git', '-C', top, 'ls-files', '--error-unmatch', '--', real], capture_output=True, text=True,
                           errors='replace', timeout=TRACKED_WAIT, env=dict(os.environ, LC_ALL='C'))
        return r.returncode == 1
    except (OSError, subprocess.SubprocessError):
        return False


def made_here(path, resp=None):
    """True when a file a Write made is for the person: a document or picture type, not OPEN.md, not in node_modules or .git,
    not in the Kit's own folder or ~/.claude. Outside a git repo: not in a tests, fixtures or tmp folder either (a scratchpad
    is allowed). In a git repo (the file is source unless it is a report for the person): only a file the Write created (the
    result says `create`, or git does not track it), and not README*, CHANGELOG*, AGENTS.md, CLAUDE.md, NEXT.md, nor in
    whats-new/, tests/, test/, fixtures/, spec/, __snapshots__/, .github/, node_modules/, .git/ or .claude/."""
    real = os.path.realpath(path)
    name = os.path.basename(real)
    if not real.lower().endswith(MADE_EXT) or name == MD or in_own_folder(real):
        return False
    parts = real.split(os.sep)
    if '.git' in parts or 'node_modules' in parts:
        return False
    found = find_git(os.path.dirname(real))
    if found is None:
        return 'scratchpad' in parts or not any(p in MADE_SKIP_DIRS for p in parts)
    top = found[0]
    rel = os.path.relpath(real, top).split(os.sep)
    if name.upper().startswith(('README', 'CHANGELOG')) or name in REPO_SKIP_NAMES or any(p in REPO_SKIP_DIRS for p in rel[:-1]):
        return False
    created = isinstance(resp, dict) and resp.get('type') == 'create'
    return created or untracked(top, real)


def full_path(p, cwd):
    """The real path of a file the tool named, so one file is one entry however it was named (a symbolic link, ..)."""
    p = os.path.expanduser(p)
    return os.path.realpath(p if os.path.isabs(p) else os.path.join(cwd if isinstance(cwd, str) else '', p))


def link_paths(cmd):
    """The paths after `claude-link` in a Bash command ([] when it does not run claude-link)."""
    m = LINK_CMD_RE.search(cmd)
    if not m:
        return []
    try:
        return [a for a in shlex.split(m.group(1)) if not a.startswith('-')]
    except ValueError:
        return []


def made_by(data):
    """[(target, line, path)] for what a PostToolUse input says a session made for the person ([] for anything else)."""
    tool, ti, resp, cwd = data.get('tool_name'), data.get('tool_input'), data.get('tool_response'), data.get('cwd')
    if not isinstance(tool, str) or not isinstance(ti, dict):
        return []
    out = []
    if tool == 'SendUserFile':
        files = ti.get('files')
        for f in files if isinstance(files, list) else []:
            if isinstance(f, str) and f.strip():
                p = full_path(f.strip(), cwd)
                if os.path.isfile(p) and os.path.basename(p) != MD:   # OPEN.md goes as a card so the phone can open its link: not a made file
                    out.append((p, clean(ti.get('caption')) or describe_file(p), ''))
    elif tool.startswith(ARTIFACT_TOOLS):
        url = first_url(resp, ('url', 'view_url', 'artifact_url', 'link', 'share_url'))
        if url:
            out.append((url, next((clean(ti.get(k)) for k in ('title', 'name', 'description') if clean(ti.get(k))), 'Artifact'), ''))
    elif tool == 'Bash':
        cmd = ti.get('command')
        paths = link_paths(cmd) if isinstance(cmd, str) and 'claude-link' in cmd else []
        urls = []
        for s_ in strings_in(resp.get('stdout') if isinstance(resp, dict) else resp):
            urls += [u.rstrip('.,;:!?') for u in URL_RE.findall(s_)]
        for n, f in enumerate(paths):
            p = full_path(f, cwd)
            url = urls[n] if n < len(urls) else (urls[0] if len(paths) == 1 and urls else '')
            if url and os.path.isfile(p):
                out.append((url, describe_file(p), p))
    elif tool == 'Write' and not data.get('agent_id'):   # a subagent's files are its own work, not made for the person
        f = ti.get('file_path')
        if isinstance(f, str) and f.strip():
            p = full_path(f.strip(), cwd)
            if os.path.isfile(p) and made_here(p, resp):
                out.append((p, describe_file(p), ''))
    return out


def hook_made(data):
    """PostToolUse: what the session made for the person goes in OPEN.md under Made for you (F entries; see made_by).
    Returns the number of entries added or updated. Never raises: an error is logged and the session goes on."""
    try:
        found = made_by(data)
        if not found:
            return 0
        with transaction(data.get('cwd'), strict=False, make_md=False) as tx:
            for target, text, path in found:
                put_file(tx.d, target, text, path)
            tx.dirty = True
        log('made for you: %d %s (%s)' % (len(found), 'entry' if len(found) == 1 else 'entries', data.get('tool_name')))
        return len(found)
    except Exception as e:
        log('error made: %s %s' % (type(e).__name__, str(e)[:160]))
        return 0


def hook_restore(cwd, cap):
    """The open items of the working folder's repo as text for the start of a session, at most `cap` characters ('' when
    nothing is open). What does not fit is left out, and the last line says where the rest is."""
    try:
        where = place(cwd)
        if not os.path.exists(where.path):
            return ''
        d = load(where)
        # the file is named only when it is there: the main checkout's OPEN.md (the link's target), else the working
        # folder's own (items made only from a worktree); with no file, none is named
        path = next((p for p in (os.path.join(main_top(where), MD), os.path.join(where.top, MD)) if os.path.exists(p)), '')
        head = 'Open items (saved automatically%s). Raise open questions before new work.' % ('; the file is ' + path if path else '')
        units = []   # one for each open item; the first of a section brings its heading
        for heading, its in sections(d):
            for n, i in enumerate(its):
                lines = item_lines(i, cut=True)
                if i.get('kind') == 'work':
                    lines[0] += stale_note(i)
                units.append('\n'.join(([] if n else ['%s (%d):' % (heading, len(its))]) + lines))
        if not units:
            return ''
        out, used = [head], len(head)
        for n, u in enumerate(units):
            tail = '(%d more open items: claude-open show%s)' % (len(units) - n, ', or ' + path if path else '')
            if used + len(u) + 1 + (0 if n + 1 == len(units) else len(tail) + 1) > cap:
                out.append(tail)
                break
            out.append(u)
            used += len(u) + 1
        return '\n'.join(out)[:cap]
    except Exception as e:
        log('error restore: %s %s' % (type(e).__name__, str(e)[:160]))
        return ''


if __name__ == '__main__':
    sys.exit(cli(sys.argv[1:]))

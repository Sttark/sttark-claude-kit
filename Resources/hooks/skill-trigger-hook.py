#!/usr/bin/python3
"""Claude Code hook, part of "Sttark working rules": loads a Sttark skill at the tool call that starts its kind of
work, and stops a heavy start when the Mac is near its memory limit (the memory guard). Installed by install-hooks.py
with the working rules switch. Standard library only; no model call.

PreToolUse (matcher TRIGGER_MATCHER): the first time a trigger fires, the hook denies the call once, with the body of
the skill's SKILL.md as the reason and a line that says to send the call again. A skill given as additionalContext comes
next to the tool result, after the step it governs has run; a deny puts the rule in front of the model before the step,
and the model sends the same call again, changed if the rule changes it. The skill stays marked as given, so that next
call goes through. When the skills' text and that line are more than MAX_CONTEXT characters, the deny holds the skills
that fit and the rest are not marked: the call that comes again triggers them and is denied once more with them. Only
when not one skill fits with that line does the hook let the call through and give the skills that fit as
hookSpecificOutput.additionalContext (the rest load at their next trigger). Each skill goes in once per session, or once per agent: an agent's call comes with the session's session_id
and its own agent_id, and an agent has its own context, so it gets its own copy. A skill that the session or agent has
by another way (the Skill tool, a read of the whole SKILL.md) is not given again: before a deny, in_context() looks for
the skill's text in its record, after the last compact there.
- Agent or Task: sttark-agents and sttark-lead-and-builder.
- Bash that commits, pushes, or opens or merges a pull request (git commit, git push, gh pr create, gh pr merge):
  sttark-repo-work.
- Edit, Write or NotebookEdit of a file inside a git work tree (a folder above it holds .git), Bash that writes such a
  file (bash_writes.py: a redirect, tee, sed -i, perl -i, python, git apply, patch; not a log, a file that git ignores
  or one in .git), or Bash that starts a branch (git worktree add, git checkout -b, git switch -c): sttark-repo-work
  and sttark-lead-and-builder.
- Bash that starts a background or heavy job (run_in_background, nohup, a command that ends in &, or a known build,
  solver, simulation or training command): sttark-heavy-jobs.
- Bash that runs claude-wait, or a tool that sends or drafts a message (a mail, a draft, a Chat message, an Asana
  comment): sttark-waits. A turn that ends with an open message and no wait is the working rules' reply wait check
  (working-rules-hook.py --check), not this hook.
SessionStart (matcher compact): a compact drops the skills from the context, so the session's marks are cleared and
each skill goes in again at its next trigger. The compact of an agent comes with the session's session_id and no agent_id,
so it clears the marks of the session and of its other agents too: in_context() finds that they still have the skills.

The memory guard: before an Agent start, or a Bash call that starts a background or heavy job or a builder
(claude-builder <folder> <spec>, which loads no skill), the hook reads the Mac's memory (one sysctl call, kept CACHE
seconds in memory-reading.json) and denies the call when the machine is near its limit (near_limit() has the
thresholds). The reason tells the session to wait for running jobs to end or to run fewer at the same time; for a
builder (DENY_BUILDER), that its part waits, as a lead does not do the part itself. A guard reading cannot see jobs that
start in the same few seconds: the sttark-heavy-jobs skill is the rule, and the guard is the last stop. The guard reads
memory_guard in the state file on each call (the "Memory guard" choice in Settings), as a running session keeps the
hooks it started with: false lets everything through, "critical" stops a start only at critical pressure
(near_limit(critical_only=True)), anything else is on.

The working-rules.off marker (the working rules switch off) turns off both parts in a session that started before.
Any error lets the call through. Logged to ~/Library/Logs/sttark-claude-kit.log with the tags "skills" and "memory".
STTARK_KIT_DIR and STTARK_KIT_LOG point it at a test folder and log; STTARK_MEMORY_READING (a JSON reading, or a file
that holds one) stands in for the sysctl reading in a test (tools/skill-trigger-test.py).
"""
import fcntl, json, mmap, os, re, shlex, subprocess, sys, time

HERE = os.path.dirname(os.path.realpath(__file__))
KIT = os.environ.get('STTARK_KIT_DIR') or os.path.expanduser('~/Library/Application Support/SttarkClaudeKit')
LOG = os.environ.get('STTARK_KIT_LOG') or os.path.expanduser('~/Library/Logs/sttark-claude-kit.log')
STATE = os.path.join(KIT, 'state.json')
LOADED = os.path.join(KIT, 'skill-triggers.json')   # {"<session id>/<agent id>": {"<skill>": time}}
READING = os.path.join(KIT, 'memory-reading.json')  # the last memory reading, for CACHE seconds
RULES_OFF = os.path.join(KIT, 'working-rules.off')  # the working rules switch is off (install-hooks.py)
SKILL_DIRS = (os.path.join(os.path.dirname(HERE), 'skills'), os.path.expanduser('~/.claude/skills'))
KEEP_DAYS = 7        # a session's record older than this is dropped
CACHE = 5            # seconds a memory reading is used again
MAX_FILES = 8        # files of one command that git is asked about
MAX_CONTEXT = 7500   # characters of skill text in one answer (Claude Code cuts hook text past 8,000 in some sessions)

BOUNDARY = b'"subtype":"compact_boundary"'   # in the line that a compact writes in a session's record
MAX_HITS = 40        # places in a record where a skill's text is looked for
LINE_NUMBER = re.compile(r'^ *\d+(?:\t|\u2192)', re.M)   # what the Read tool puts in front of each line
MARK = '<!-- sttark-claude-kit-skill'

TRIGGER_MATCHER = ('Bash|Agent|Task|Edit|Write|NotebookEdit'
                   '|mcp__.*__(gmail_create_draft|create_draft|send_message|reply|forward'
                   '|gchat_send_message|asana_add_comment)')
MESSAGE_TOOL = re.compile(r'^mcp__(?!ccd_).*__(gmail_create_draft|create_draft|send_message|reply|forward'
                          r'|gchat_send_message|asana_add_comment)$')
REPO = re.compile(r'\bgit(\s+-[cC]\s+\S+|\s+--[a-z-]+(=\S+)?)*\s+(commit|push)\b|\bgh\s+pr\s+(create|merge)\b')
BRANCH = re.compile(r'\bgit(\s+-[cC]\s+\S+|\s+--[a-z-]+(=\S+)?)*\s+(worktree\s+add|checkout(\s+-\S+)*?\s+-[bB]'
                    r'|switch(\s+-\S+)*?\s+(-[cC]|--create|--force-create))(?=\s|$)')
FILE_TOOLS = {'Edit': 'file_path', 'Write': 'file_path', 'NotebookEdit': 'notebook_path'}
CHANGE = ('sttark-repo-work', 'sttark-lead-and-builder')   # the skills of a change in a git work tree
WAIT = re.compile(r'(^|[\s;&|(/])claude-wait\b')
HEREDOC = re.compile(r"<<-?\s*(['\"]?)([A-Za-z_][A-Za-z0-9_]*)\1[^\n]*\n.*?\n\s*\2\s*(\n|$)", re.S)

# Command words that start a heavy job: builds, solvers, simulations, model training.
HEAVY = {'make', 'gmake', 'ninja', 'xcodebuild', 'bazel', 'bazelisk', 'gradle', 'gradlew', 'mvn', 'mpirun', 'mpiexec',
         'srun', 'torchrun', 'deepspeed', 'accelerate', 'ccx', 'ElmerSolver', 'ElmerSolver_mpi', 'gmsh', 'openscad',
         'ngspice', 'snappyHexMesh', 'SU2_CFD', 'as_run', 'lmp', 'gmx', 'nohup'}
HEAVY_SUB = {'cargo': ('build', 'test', 'bench'), 'swift': ('build', 'test'), 'docker': ('build',),
             'cmake': ('--build',), 'npm': ('build',), 'pnpm': ('build',), 'yarn': ('build',), 'go': ('build', 'test'),
             'blender': ('-b', '--background')}
FOAM = re.compile(r'^[a-z][A-Za-z]*Foam$')   # OpenFOAM solvers: simpleFoam, pimpleFoam, ...
PY_JOB = re.compile(r'(train|finetune|fine_tune|simulat|solve|sweep|optimi[sz]e)', re.I)
PREFIX = {'sudo', 'env', 'exec', 'command', 'time', 'nice', 'caffeinate', 'then', 'do', 'else', '!', '{'}
# claude-builder calls that start no builder
NO_START = {'--list', '--status', '--done', '--times', '--live', '--drop', '-h', '--help', 'help'}
SEPARATORS = {';', '&&', '||', '|', '&', '(', ')', '\n', '|&', ';;'}

AGAIN = ("\n\nSttark Claude Kit loaded this rule for this step. Read it, then send the same call again, changed if "
         "the rule changes it.")
DENY = ("Sttark Claude Kit stopped this start: this Mac is near its memory limit (%s). A new heavy job or agent now "
        "can fill the swap, and then macOS restarts the Mac and every session on it stops. Wait for the running jobs "
        "to end, or run fewer at the same time, then try again. Do not start it another way. The sttark-heavy-jobs "
        "skill has the rules.")
DENY_BUILDER = ("Sttark Claude Kit did not start this builder: this Mac is near its memory limit (%s). A new builder "
                "now can fill the swap, and then macOS restarts the Mac and every session on it stops. This part "
                "waits: tell the person in one line, and send the same call again when a builder or a job ends. Do not "
                "do the part in this session, and do not start it another way.")


def log(line, tag):
    try:
        with open(LOG, 'a') as f:
            f.write(time.strftime('%F %T ') + tag + line + '\n')
    except OSError:
        pass


def peek():
    try:
        with open(STATE) as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


# ---- which skills a call starts ----

def strip_heredocs(cmd):
    """The command without heredoc bodies: their text goes to a file or a program, it is not a command."""
    return HEREDOC.sub('\n', cmd)


def segments(cmd):
    """The simple commands of a shell line, as word lists, and whether a command runs in the background (a lone &)."""
    lex = shlex.shlex(strip_heredocs(cmd).replace('\\\n', ' '), posix=True, punctuation_chars=';&|()<>')
    lex.whitespace = ' \t\r'
    lex.wordchars += '~-./=*+:@%,[]{}$'
    segs, cur, bg = [], [], False
    for tok in lex:
        if tok in SEPARATORS or tok == '\n':
            bg = bg or tok == '&'
            if cur:
                segs.append(cur)
            cur = []
        else:
            cur.append(tok)
    if cur:
        segs.append(cur)
    return segs, bg


def command_word(words):
    """The command word and its arguments, after sudo, env, VAR=value and the like."""
    i = 0
    while i < len(words) and (words[i] in PREFIX or re.match(r'^[A-Za-z_][A-Za-z0-9_]*=', words[i])
                              or (i and words[i - 1] in ('env', 'nice', 'sudo') and words[i].startswith('-'))):
        i += 1
    return (os.path.basename(words[i]), words[i + 1:]) if i < len(words) else ('', [])


def commands(data):
    """The commands of a Bash call, as [(command word, arguments), ...], and why it runs in the background, or ''."""
    ti = data.get('tool_input') or {}
    cmd = ti.get('command') or ''
    segs, bg = [], False
    if isinstance(cmd, str):
        try:
            segs, bg = segments(cmd)
        except ValueError:   # an open quote: not a command this hook can read
            pass
    return ([command_word(words) for words in segs],
            'background command' if ti.get('run_in_background') is True else 'command ends in &' if bg else '')


def heavy_command(cmds):
    """The first command that starts a heavy job, or ''."""
    for w, args in cmds:
        if w in HEAVY or FOAM.match(w):
            return w
        if w in HEAVY_SUB and any(a in HEAVY_SUB[w] for a in args[:3]):
            return w + ' ' + next(a for a in args[:3] if a in HEAVY_SUB[w])
        if re.match(r'^python(3(\.\d+)?)?$', w):
            script = next((a for a in args if not a.startswith('-')), '')
            if PY_JOB.search(os.path.basename(script)) or ('-m' in args and PY_JOB.search(' '.join(args))):
                return w + ' ' + os.path.basename(script or ' '.join(args))[:40]
    return ''


def builder_start(cmds):
    """True when a command starts a builder: claude-builder with a folder and a spec, not a list, a status or an end.
    `claude-builder "<name>" --live` ends a small change too."""
    return any(w == 'claude-builder' and len(args) > 1 and args[0] not in NO_START
               and args[1:] not in (['--live'], ['--drop']) for w, args in cmds)


def in_git_tree(path, cwd=''):
    """True when a folder above the file holds a .git entry (a folder, or a file in a linked worktree). No git call."""
    if not isinstance(path, str) or not path:
        return False
    d = os.path.dirname(os.path.abspath(os.path.join(cwd if isinstance(cwd, str) else '', os.path.expanduser(path))))
    while True:
        if os.path.exists(os.path.join(d, '.git')):
            return True
        up = os.path.dirname(d)
        if up == d:
            return False
        d = up


def bash_change(cmd, data):
    """How a Bash command changes a file in a git work tree ('sed -i', 'python write', ...), or ''. A log, a file in .git
    and a file that git ignores are no change of the repo's files. Not looked at when the session has the skills."""
    if all(s in given(data) for s in CHANGE):
        return ''
    try:
        sys.path.insert(0, HERE)
        import bash_writes   # here, as most calls come after the session has the skills
        found = [(how, p) for how, p in dict.fromkeys(bash_writes.writes(cmd, data.get('cwd') or ''))
                 if not p.endswith('.log') and '/.git/' not in p and in_git_tree(p)]
    except (ValueError, RecursionError):   # an open quote: not a command this hook can read
        return ''
    except Exception as e:   # the other triggers and the memory guard still look at the call
        log('error in bash_writes, %s: %s' % (type(e).__name__, str(e)[:160]), 'skills ')
        return ''
    return next((how for how, p in found[:MAX_FILES] if not ignored(p)), '')


def ignored(path):
    """True when git ignores the file (a build folder, a scratch folder)."""
    d = os.path.dirname(path)
    while not os.path.isdir(d):
        d = os.path.dirname(d)
    try:
        return subprocess.run(['git', '-C', d, 'check-ignore', '-q', '--', path], stdout=subprocess.DEVNULL,
                              stderr=subprocess.DEVNULL, timeout=2).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def triggers(data):
    """([(skill, why), ...] for this call, deny): deny is the memory guard's text for this call, or '' when the guard
    does not check it."""
    tool = data.get('tool_name') or ''
    if tool in ('Agent', 'Task'):
        return [('sttark-agents', tool), ('sttark-lead-and-builder', tool)], DENY
    if MESSAGE_TOOL.match(tool):
        return [('sttark-waits', tool.split('__')[-1])], ''
    if tool in FILE_TOOLS:
        path = (data.get('tool_input') or {}).get(FILE_TOOLS[tool])
        if in_git_tree(path, data.get('cwd') or ''):
            return [(s, tool + ' in a git work tree') for s in CHANGE], ''
        return [], ''
    if tool != 'Bash':
        return [], ''
    cmd = (data.get('tool_input') or {}).get('command') or ''
    out = []
    if isinstance(cmd, str):
        body = strip_heredocs(cmd)
        m = REPO.search(body)
        if m:
            out.append(('sttark-repo-work', 'git ' + m.group(3) if m.group(3) else 'gh pr ' + m.group(4)))
        m = BRANCH.search(body)
        if m:
            out += [(s, 'git ' + ' '.join(m.group(3).split()[:1] + [m.group(3).split()[-1]])) for s in CHANGE]
        else:
            how = bash_change(cmd, data)
            out += [(s, how + ' in a git work tree') for s in CHANGE if how]
        if WAIT.search(body):
            out.append(('sttark-waits', 'claude-wait'))
    cmds, background = commands(data)
    heavy, builder = heavy_command(cmds), builder_start(cmds)
    if heavy or (background and not builder):   # a builder start in the background is still only a builder start
        out.append(('sttark-heavy-jobs', background or heavy))
        return out, DENY
    return out, DENY_BUILDER if builder else ''


# ---- the skills' text and the once-per-session record ----

def skill_text(name):
    """A skill's SKILL.md without its front matter and the Kit's mark: the Kit's own copy first."""
    for d in SKILL_DIRS:
        try:
            with open(os.path.join(d, name, 'SKILL.md'), encoding='utf-8') as f:
                text = f.read()
        except OSError:
            continue
        if text.startswith('---\n') and '\n---\n' in text[4:]:
            text = text[4:].split('\n---\n', 1)[1]
        return '\n'.join(l for l in text.splitlines() if not l.startswith(MARK)).strip()
    return ''


def record(change):
    """Read and change skill-triggers.json under a lock. Returns what change returns."""
    os.makedirs(KIT, exist_ok=True)
    with open(LOADED, 'a+') as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        f.seek(0)
        try:
            all_ = json.loads(f.read() or '{}')
        except ValueError:
            all_ = {}
        out = change(all_)
        old = time.time() - KEEP_DAYS * 86400
        for k in [k for k, v in all_.items() if not isinstance(v, dict) or max(v.values() or [0]) < old]:
            all_.pop(k)
        f.seek(0)
        f.truncate()
        f.write(json.dumps(all_))
        return out


def key_of(data):
    return '%s/%s' % (data.get('session_id') or '', data.get('agent_id') or '')


def take_new(data, wanted):
    """The skills in wanted that this session (or agent) did not get yet, now marked as given."""
    key = key_of(data)

    def change(all_):
        got = all_.setdefault(key, {})
        new = [s for s in wanted if s not in got]
        for s in new:
            got[s] = time.time()
        return new
    return record(change)


def given(data):
    """The skills that this session (or agent) has, read with no lock: a wrong read costs only the look at a command."""
    try:
        with open(LOADED) as f:
            return json.load(f).get(key_of(data)) or {}
    except (OSError, ValueError, AttributeError):
        return {}


def own_record(data):
    """The file with the messages of this session, or of this agent: <session>/subagents/agent-<id>.jsonl."""
    path, agent = data.get('transcript_path') or '', data.get('agent_id')
    if not agent or not path.endswith('.jsonl'):
        return '' if agent else path
    return os.path.join(path[:-len('.jsonl')], 'subagents', 'agent-%s.jsonl' % agent)


def message_text(line, agent):
    """The text that one line of a record gave to the model: a user message or tool results. '' for any other line."""
    d = json.loads(line)
    if d.get('type') != 'user' or d.get('isCompactSummary') or (d.get('isSidechain') and not agent):
        return ''
    out, todo = [], [(d.get('message') or {}).get('content')]
    while todo:
        c = todo.pop()
        if isinstance(c, str):
            out.append(c)
        elif isinstance(c, list):
            todo += c
        elif isinstance(c, dict):
            todo += [c.get('text'), c.get('content')]
    return '\n'.join(out)


def in_context(data, names):
    """The skills in names whose whole text is in a message that this session (or agent) got after its last compact. A load
    that failed, a part of a file or an old version of a skill is not the whole text. It runs only before a deny. The
    record can be hundreds of MB, so only the lines with the longest line of a skill are read as JSON, the newest first."""
    had = set()
    try:
        with open(own_record(data), 'rb') as f, mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as m:
            start = max(m.rfind(BOUNDARY), 0)
            for name in names:
                text = skill_text(name)
                if not text:
                    continue
                key = json.dumps(max(text.splitlines(), key=len), ensure_ascii=False)[1:-1].encode()
                at = len(m)
                for _ in range(MAX_HITS):
                    at = m.rfind(key, start, at)
                    if at < 0:
                        break
                    at = m.rfind(b'\n', 0, at) + 1
                    end = m.find(b'\n', at)
                    got = LINE_NUMBER.sub('', message_text(m[at:end if end >= 0 else len(m)], data.get('agent_id')))
                    if text in '\n'.join(l for l in got.splitlines() if not l.startswith(MARK)):
                        had.add(name)
                        break
    except Exception as e:   # what is not found is given again, as if there were no record
        if not isinstance(e, FileNotFoundError):
            log('error in a session record, %s: %s' % (type(e).__name__, str(e)[:120]), 'skills ')
    return had


def forget(data, names):
    """Takes back the mark of skills that did not go in after all."""
    key = key_of(data)
    record(lambda all_: [all_.get(key, {}).pop(n, None) for n in names])


def on_compact(data):
    sid = data.get('session_id') or ''
    if sid:
        record(lambda all_: [all_.pop(k) for k in list(all_) if k.startswith(sid + '/')])


# ---- the memory guard ----

def read_memory():
    """{'os': 'mac', 'level': 1|2|4, 'free_pct': n, 'swap_used_mb': n, 'swap_total_mb': n} or
    {'os': 'linux', 'avail_pct': n, 'full_avg10': n, 'swap_used_mb': n, 'swap_total_mb': n}; None when unknown."""
    stub = os.environ.get('STTARK_MEMORY_READING')
    if stub:
        try:
            return json.loads(open(stub).read() if os.path.isfile(stub) else stub)
        except (OSError, ValueError):
            return None
    try:
        with open(READING) as f:
            c = json.load(f)
        if time.time() - c.get('at', 0) < CACHE:
            return c.get('r')
    except (OSError, ValueError):
        pass
    r = read_mac() if sys.platform == 'darwin' else read_linux()
    try:
        os.makedirs(KIT, exist_ok=True)
        tmp = READING + '.%d' % os.getpid()
        with open(tmp, 'w') as f:
            json.dump({'at': time.time(), 'r': r}, f)
        os.replace(tmp, READING)
    except OSError:
        pass
    return r


def mb(text):
    m = re.match(r'([\d.]+)([KMGT])', text)
    if not m:
        return 0.0
    return float(m.group(1)) * {'K': 1 / 1024.0, 'M': 1, 'G': 1024, 'T': 1024 * 1024}[m.group(2)]


def read_mac():
    """One sysctl call: the kernel's pressure level (1 normal, 2 warning, 4 critical, as memory_pressure reports it),
    the free percentage that memory_pressure -Q shows, and the swap in use."""
    out = subprocess.run(['/usr/sbin/sysctl', '-n', 'kern.memorystatus_vm_pressure_level', 'kern.memorystatus_level',
                          'vm.swapusage'], capture_output=True, text=True, timeout=2).stdout.splitlines()
    if len(out) < 3:
        return None
    swap = dict(re.findall(r'(total|used) = ([\d.]+[KMGT])', out[2]))
    return {'os': 'mac', 'level': int(out[0]), 'free_pct': int(out[1]),
            'swap_used_mb': round(mb(swap.get('used', '0M'))), 'swap_total_mb': round(mb(swap.get('total', '0M')))}


def read_linux():
    """/proc/meminfo (MemAvailable of MemTotal, the swap in use) and /proc/pressure/memory (full avg10)."""
    info = {}
    with open('/proc/meminfo') as f:
        for line in f:
            k, v = line.split(':', 1)
            info[k] = int(v.split()[0]) / 1024.0
    full = 0.0
    try:
        with open('/proc/pressure/memory') as f:
            for line in f:
                if line.startswith('full'):
                    full = float(re.search(r'avg10=([\d.]+)', line).group(1))
    except (OSError, AttributeError):
        pass
    total = info.get('MemTotal') or 1
    return {'os': 'linux', 'avail_pct': round(100 * info.get('MemAvailable', total) / total), 'full_avg10': full,
            'swap_used_mb': round(info.get('SwapTotal', 0) - info.get('SwapFree', 0)),
            'swap_total_mb': round(info.get('SwapTotal', 0))}


# Thresholds. On a Mac, swap that a past job left in use stays used after the pressure drops (a Mac with 79% free
# memory can show 2 GB of swap in use), so swap counts only together with the pressure level. At normal pressure
# nothing is stopped: the free percentage alone differs too much between Macs of different sizes.
MAC_WARN_FREE_MIN = 20   # %: at or below while the pressure level is warning
MAC_WARN_SWAP_MB = 8192  # swap in use at or above this while the pressure level is warning
LINUX_AVAIL_MIN = 10     # %: MemAvailable of MemTotal at or below
LINUX_FULL_MAX = 10.0    # /proc/pressure/memory full avg10 at or above: all tasks stalled on memory 10% of the time
LINUX_SWAP_PCT = 80      # %: swap in use of the swap total at or above, while MemAvailable is at or below 20%
# "Critical only": the last readings before the system starts to kill or restart. On a Mac, pressure level 4.
LINUX_CRITICAL_AVAIL = 5        # %: MemAvailable of MemTotal at or below
LINUX_CRITICAL_FULL = 25.0      # full avg10 at or above


def near_limit(r, critical_only=False):
    """Why the machine is near its memory limit, or '' when a start is fine. critical_only: only at critical pressure."""
    if not isinstance(r, dict):
        return ''
    swap = '%.1f GB swap in use' % (r.get('swap_used_mb', 0) / 1024.0)
    if r.get('os') == 'mac':
        level, free = r.get('level', 1), r.get('free_pct', 100)
        if level >= 4:
            return 'memory pressure critical, %d%% free, %s' % (free, swap)
        if critical_only:
            return ''
        if level >= 2 and (free <= MAC_WARN_FREE_MIN or r.get('swap_used_mb', 0) >= MAC_WARN_SWAP_MB):
            return 'memory pressure warning, %d%% free, %s' % (free, swap)
        return ''
    if r.get('os') == 'linux':
        avail = r.get('avail_pct', 100)
        if critical_only:
            if avail <= LINUX_CRITICAL_AVAIL:
                return '%d%% memory available, %s' % (avail, swap)
            if r.get('full_avg10', 0) >= LINUX_CRITICAL_FULL:
                return 'memory stalls at %.0f%% (pressure full avg10), %d%% available' % (r['full_avg10'], avail)
            return ''
        if avail <= LINUX_AVAIL_MIN:
            return '%d%% memory available, %s' % (avail, swap)
        if r.get('full_avg10', 0) >= LINUX_FULL_MAX:
            return 'memory stalls at %.0f%% (pressure full avg10), %d%% available' % (r['full_avg10'], avail)
        total = r.get('swap_total_mb', 0)
        if total and 100 * r.get('swap_used_mb', 0) / total >= LINUX_SWAP_PCT and avail <= 2 * LINUX_AVAIL_MIN:
            return '%d%% memory available, %s of %.1f GB' % (avail, swap, total / 1024.0)
    return ''


# ---- the hook ----

def on_tool(data):
    wanted, deny_text = triggers(data)
    if not wanted and not deny_text:
        return
    sid = (data.get('session_id') or '')[:8]
    who = sid + ('.' + str(data.get('agent_id'))[:8] if data.get('agent_id') else '')
    mode = peek().get('memory_guard')
    if deny_text and mode is not False:
        why = near_limit(read_memory(), critical_only=mode == 'critical')
        if why:
            log('%s stopped %s: %s' % (who, data.get('tool_name'), why), 'memory ')
            print(json.dumps({'hookSpecificOutput': {'hookEventName': 'PreToolUse', 'permissionDecision': 'deny',
                                                     'permissionDecisionReason': deny_text % why}}))
            return
    names = list(dict.fromkeys(s for s, _ in wanted))
    if not names or not data.get('session_id'):
        return
    got = given(data)
    left = [n for n in names if n not in got]
    if not left:
        return
    had = in_context(data, left)
    new = [n for n in take_new(data, names) if n not in had]
    if had:
        log('%s has %s already, not given again' % (who, ', '.join(n for n in names if n in had)), 'skills ')
    texts = [(n, skill_text(n)) for n in new]
    skipped = [n for n, t in texts if not t]
    blocks = [(n, 'Sttark skill %s, loaded by Sttark Claude Kit for this step (follow it from now on in this '
                  'session):\n\n%s' % (n, t)) for n, t in texts if t]
    # The skills that fit in one deny go in now; the rest are not marked, so the call that comes again triggers them and
    # is denied once more with those. Only when not one skill fits with the AGAIN line do the skills that fit go in as
    # context, next to the tool result.
    parts = []
    for n, b in blocks:
        if len('\n\n'.join(parts + [b]) + AGAIN) > MAX_CONTEXT:
            skipped.append(n)
        else:
            parts.append(b)
    deny = bool(parts)
    if not deny:
        skipped = [n for n, t in texts if not t]
        for n, b in blocks:
            if sum(len(p) for p in parts) + len(b) > MAX_CONTEXT:
                skipped.append(n)
            else:
                parts.append(b)
    reason = '\n\n'.join(parts) + AGAIN
    if skipped:
        forget(data, skipped)
    if not deny and not parts:
        return
    why = dict(wanted)
    log('%s loaded %s%s' % (who, ', '.join('%s (%s)' % (n, why.get(n, '')) for n in new if n not in skipped),
                            '; call denied once' if deny else ''), 'skills ')
    if deny:
        out = {'permissionDecision': 'deny', 'permissionDecisionReason': reason}
    else:
        out = {'additionalContext': '\n\n'.join(parts)}
    print(json.dumps({'hookSpecificOutput': dict({'hookEventName': 'PreToolUse'}, **out)}))


def main():
    try:
        data = json.load(sys.stdin)
        if os.path.exists(RULES_OFF):
            return
        event = data.get('hook_event_name')
        if event == 'PreToolUse':
            on_tool(data)
        elif event == 'SessionStart':
            on_compact(data)
    except Exception as e:   # never stop a tool call because of this hook
        log('error %s: %s' % (type(e).__name__, str(e)[:160]), 'skills ')


if __name__ == '__main__':
    main()

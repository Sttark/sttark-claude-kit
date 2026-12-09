#!/usr/bin/python3
"""Claude Code hook: keep sessions out of the person's own Chrome while "Claude window in Chrome" is on.
Installed and kept up to date by the Sttark Claude Kit app.

The effort hook puts a browser rule in front of every prompt, but subagents never see it, and a main session
does not always follow it. This hook stops the steps that open Chrome, or bring it to the front, while the
person types:

PreToolUse (matcher Bash|mcp__claude-in-chrome__.*|mcp__Control_Chrome__.*): it denies
- every Claude in Chrome tool (mcp__claude-in-chrome__*) and every Control Chrome tool (mcp__Control_Chrome__*);
- a Bash command whose command word is `open` with `-a Chrome`, `-a "Google Chrome"`, `-b com.google.Chrome`,
  or an http(s) address;
- `osascript` (AppleScript or JavaScript) that tells "Google Chrome" (or com.google.Chrome) to do something;
- the Chrome program itself (Google Chrome.app/Contents/MacOS/Google Chrome) run without --headless and
  without --user-data-dir, which is the person's own Chrome.
The reason tells Claude to use claude-window (go, url, text, js, done) for signed-in pages in the person's
Chrome, or the built-in browser pane (mcp__Claude_Browser__*) for localhost and public pages.
It lets through claude-window itself, `open <file>`, `open -a Preview`, ps, grep and pkill lines that name
Chrome, and test browsers (Playwright, Puppeteer, Chromium, a headless Chrome or one with its own
--user-data-dir). Text that only mentions such a command (an echo, a heredoc into a file) is let through too.

UserPromptSubmit: when the person asks for Claude in Chrome by name ("use Claude in Chrome", "control chrome",
"in my Chrome", "my own Chrome tab"), the session goes in chrome_ok in the state file, and the hook then lets
every call of that session through, its agents' calls too (they come with the session's id). Claude can't do
this for itself: only a message typed to the session counts.

A window for each agent: an agent's commands run in the session's own process, so claude-window cannot tell one
agent from the next. For each Bash or Monitor command of an agent (the input has agent_id), the hook answers with
updatedInput: the same command with "export CLAUDE_WINDOW_AGENT=<agent id>; " in front. claude-window then gives
that agent a Chrome window of its own, also when a script of the agent calls it. The added export needs approval
where a session asks before commands, and auto mode can deny a command a hook changed, so the hook adds it only
where no prompt can reach the person: in Bypass permissions, or in Manual on a Remote Control server whose prompts
the Kit's bypass hook answers (bypass-hook.sh; that session moves to Bypass at its first prompt). In every other
session the agents share the session's window and tab, as before.
SubagentStop: the agent's window goes back to the spare ones (claude-window agent-done), when it has one.

On Linux, claude-window drives the Kit's own Chrome (claude-window-chrome, its profile in the Kit folder) through the
DevTools Protocol on 127.0.0.1 (claude-window-cdp.py). That runs inside claude-window, never as a Bash command, so
it never meets this hook. Every other way to reach that Chrome or the person's own is stopped, besides the rules
above: a Chrome or Chromium program run without --headless and without its own --user-data-dir; any command (but
claude-window, echo, printf, grep, rg and git) that names the Kit's profile or its DevToolsActivePort file, also in
a script fed to python, node or a shell (so a --user-data-dir in the Kit's profile too); curl, wget, websocat,
wscat, nc or socat to a DevTools address on this machine (/json/..., /devtools/...); xdg-open, gio open,
sensible-browser or x-www-browser of a web address; and wmctrl or xdotool lines that name Chrome or Claude.
STTARK_GUARD_OS=linux turns these rules on in a test on the Mac.

The hook reads claude_window from the state file on each call and lets everything through when that switch
is off. On any error it lets the call through. Each deny and each opt-in is logged to
the Kit log (kitplatform.kit_log()) with the tag browser.
"""
import glob, json, os, re, shlex, shutil, subprocess, sys, time

import importlib.util as _ilu
_spec = _ilu.spec_from_file_location('kitplatform', os.path.join(os.path.dirname(os.path.realpath(__file__)),
                                                                 'kitplatform.py'))
kp = _ilu.module_from_spec(_spec)
_spec.loader.exec_module(kp)  # macOS or Linux: the Kit's folders and programs

DIR = kp.kit_dir()
STATE = os.path.join(DIR, 'state.json')
LOG = kp.kit_log()
KEEP_DAYS = 7      # a chrome_ok entry older than this is dropped
LOCK_WAIT = 5      # seconds to wait for the state file's lock

HERE = os.path.dirname(os.path.abspath(__file__))
SETTINGS = os.path.expanduser('~/.claude/settings.json')
AGENT_ID = re.compile(r'[A-Za-z0-9_-]{1,64}')
RC = re.compile(r'([^ ]*/)?claude ((rc|remote-control)( |$)|(.* )?--remote-control([ =]|$))')   # as bypass-hook.sh
RC_BYPASS = re.compile(r' --permission-mode[= ]bypassPermissions( |$)')

MCP = ('mcp__claude-in-chrome__', 'mcp__Control_Chrome__')

REASON = ("Sttark Claude Kit stopped this step: it opens or brings forward the person's own Chrome while they type. "
          "For signed-in pages in their Chrome, use the claude-window command: claude-window go <url>, then "
          "claude-window url, text, js '<code>', and claude-window done when you have finished. For localhost and "
          "public pages, use the built-in browser pane (the mcp__Claude_Browser__* tools) if this session has it. "
          "Never open or activate Chrome another way (Claude in Chrome, Control Chrome, open -a Chrome, open <url>, "
          "osascript to Chrome). Only the person can allow Claude in Chrome for this session, by asking for it by "
          "name in a message.")

OPT_IN = re.compile(r"claude[ -]in[ -]chrome|control[ _]chrome|my (own )?chrome (tab|window|session|profile)"
                    r"|\b(in|use|using|with|on|through|via) my (own )?chrome\b", re.I)
NOT_BEFORE = re.compile(r"\b(don'?t|do not|never|not|no|stop|without|instead of|avoid)\b[^.!?\n]{0,25}$", re.I)

CHROME_APP = re.compile(r"^((/[^/]*)*/)?(google )?chrome(\.app)?/?$", re.I)
OSA_CHROME = re.compile(r"""tell\s+application\s+(id\s+)?["'](google chrome|com\.google\.chrome)["']"""
                        r"""|application\s*\(\s*["'](google chrome|com\.google\.chrome)["']\s*\)""", re.I)
CHROME_BIN = 'Google Chrome.app/Contents/MacOS/Google Chrome'
PREFIX = {'sudo', 'env', 'nohup', 'exec', 'command', 'time', 'then', 'do', 'else', 'elif', 'if', 'while', 'until',
          '!', '{', '(', 'caffeinate', 'arch'}
SHELLS = {'sh', 'bash', 'zsh', 'dash'}
HEREDOC = re.compile(r"<<-?\s*(['\"]?)([A-Za-z_][A-Za-z0-9_]*)\1")

# Linux: the rules for the Kit's own Chrome (claude-window-cdp.py) and the person's Chrome there
LINUX = (os.environ.get('STTARK_GUARD_OS') or sys.platform).startswith('linux')
LINUX_LOOK = ('chrom', 'devtools', '/json', 'remote-debugging', 'wmctrl', 'xdotool', 'browser', 'websocat', 'wscat')
LINUX_CHROME = {'google-chrome', 'google-chrome-stable', 'google-chrome-beta', 'google-chrome-unstable', 'chrome',
                'chromium', 'chromium-browser'}
KIT_CHROME = re.compile(r'claude-window-chrome|DevToolsActivePort', re.I)   # the Kit's profile, and its port file
KIT_CHROME_OK = {'claude-window', 'echo', 'printf', 'grep', 'rg', 'git'}
INTERPRETERS = re.compile(r'^(python[0-9.]*|node|nodejs|deno|bun|perl|ruby|sh|bash|zsh|dash)$')
DEVTOOLS_URL = re.compile(r'(127\.0\.0\.1|localhost|\[::1\]|0\.0\.0\.0):[0-9]+/(json|devtools)\b', re.I)
NET_TOOLS = {'curl', 'wget', 'websocat', 'wscat', 'nc', 'ncat', 'socat', 'http', 'xh'}
LINUX_OPENERS = {'xdg-open', 'sensible-browser', 'x-www-browser', 'www-browser', 'gnome-www-browser'}


def log(line):
    try:
        with open(LOG, 'a') as f:
            f.write(time.strftime('%F %T ') + 'browser ' + line + '\n')
    except OSError:
        pass


def peek():
    try:
        with open(STATE) as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def who(data):
    w = (data.get('session_id') or '')[:8] or '?'
    a = data.get('agent_id') or ''
    return w + ('/' + a[:8] if a else '')


# ---- Bash: find the command words, outside quotes and heredoc bodies ----

def logical_lines(cmd):
    """The command's lines, each with the text of the heredocs it starts (kept apart, so text written into a file
    is never read as a command, but osascript still sees the script it is fed)."""
    out, lines, i = [], cmd.split('\n'), 0
    while i < len(lines):
        line, body = lines[i], []
        i += 1
        for m in HEREDOC.finditer(line.replace('<<<', '   ')):
            end = m.group(2)
            while i < len(lines) and lines[i].strip() != end:
                body.append(lines[i])
                i += 1
            i += 1
        out.append((line, '\n'.join(body)))
    return out


def segments(line):
    """Split one line into simple commands at ; & | ( ) ` and $( outside quotes."""
    segs, cur, q, i = [], [], '', 0
    while i < len(line):
        ch = line[i]
        if q == "'":
            cur.append(ch)
            if ch == "'":
                q = ''
        elif ch == '\\' and i + 1 < len(line):
            cur.append(line[i:i + 2])
            i += 1
        elif ch == '$' and line[i + 1:i + 2] == '(':
            segs.append(''.join(cur))
            cur = []
            i += 1
        elif ch == '`' or (not q and ch in ';&|()'):
            segs.append(''.join(cur))
            cur = []
        elif q == '"':
            cur.append(ch)
            if ch == '"':
                q = ''
        else:
            if ch in '"\'':
                q = ch
            elif ch == '#' and (not cur or cur[-1] in ' \t'):
                break   # a comment
            cur.append(ch)
        i += 1
    segs.append(''.join(cur))
    return [s.strip() for s in segs if s.strip()]


def words(seg):
    try:
        return shlex.split(seg, posix=True)
    except ValueError:
        return seg.split()


def command_of(ws):
    """The command word and its arguments, past assignments and words like sudo, env, nohup."""
    i = 0
    while i < len(ws):
        w = ws[i]
        if re.match(r'^[A-Za-z_][A-Za-z0-9_]*=', w):
            i += 1
        elif w in PREFIX:
            i += 1
            while w in ('sudo', 'env', 'nohup', 'time', 'caffeinate', 'arch') and i < len(ws) and ws[i].startswith('-'):
                i += 2 if ws[i] in ('-u', '-g', '-C', '-D', '-h', '-p', '-r', '-t', '-U', '-w', '-P') else 1
        else:
            break
    return ws[i:]


def bash_reason(cmd, depth=0):
    """What in the command would open or bring forward the person's Chrome, or ''."""
    for line, body in logical_lines(cmd):
        for seg in segments(line):
            ws = command_of(words(seg))
            if not ws:
                continue
            name = os.path.basename(ws[0])
            args = ws[1:]
            if name == 'open':
                r = open_reason(args)
                if r:
                    return r
            elif name == 'osascript':
                if OSA_CHROME.search(line) or OSA_CHROME.search(body) or OSA_CHROME.search(' '.join(args)):
                    return 'osascript tells Google Chrome'
            elif ws[0].endswith(CHROME_BIN) or ws[0].endswith('Google Chrome.app/Contents/MacOS/Google\\ Chrome'):
                if not any(a.startswith(('--headless', '--user-data-dir', '--version')) for a in args):
                    return "runs the person's Chrome"
            elif name in SHELLS and depth < 2:
                for j, a in enumerate(args[:-1]):
                    if a.startswith('-') and 'c' in a[1:] and not a.startswith('--'):
                        r = bash_reason(args[j + 1], depth + 1)
                        if r:
                            return r
                        break
            if LINUX:
                r = linux_reason(ws, name, args, body)
                if r:
                    return r
    return ''


def linux_reason(ws, name, args, body):
    """On Linux: what in one simple command would drive the Kit's Chrome or the person's own, or ''."""
    if name not in KIT_CHROME_OK and (KIT_CHROME.search(' '.join(ws)) or (INTERPRETERS.match(name) and KIT_CHROME.search(body))):
        return "reaches the Kit's Chrome profile or DevTools port"
    if name in NET_TOOLS and DEVTOOLS_URL.search(' '.join(args)):
        return 'a DevTools address on this machine'
    if name in LINUX_CHROME or ws[0].endswith('/opt/google/chrome/chrome'):
        if any(a.startswith('--version') for a in args):
            return ''
        if not any(a.startswith(('--headless', '--user-data-dir')) for a in args):
            return "runs the person's Chrome"
    if name in LINUX_OPENERS and (name != 'xdg-open' or any(re.match(r'^https?://', a, re.I) for a in args)):
        return 'opens the browser'
    if name == 'gio' and args[:1] == ['open'] and any(re.match(r'^https?://', a, re.I) for a in args):
        return 'gio open of a web address'
    if name in ('wmctrl', 'xdotool') and re.search(r'chrom|claude', ' '.join(args), re.I):
        return 'brings Chrome to the front'
    return ''


def open_reason(args):
    i = 0
    while i < len(args):
        a = args[i]
        if a.startswith('-') and not a.startswith('--') and len(a) > 1:
            flags = a[1:]
            if ('a' in flags or 'b' in flags) and i + 1 < len(args):
                app = args[i + 1]
                if 'a' in flags and CHROME_APP.match(app):
                    return 'open -a Chrome'
                if 'b' in flags and app.lower() == 'com.google.chrome':
                    return 'open -b com.google.Chrome'
                i += 2
                continue
        elif a.startswith('--'):
            pass
        elif re.match(r'^https?://', a, re.I):
            return 'open of a web address'
        i += 1
    return ''


# ---- the hook ----

def allowed(s, data):
    """The person asked for Claude in Chrome in this session (or the session this agent works for)."""
    sid = data.get('session_id') or ''
    e = (s.get('chrome_ok') or {}).get(sid)
    return bool(sid and isinstance(e, dict) and (e.get('at') or 0) > time.time() - KEEP_DAYS * 86400)


def parents():
    """The command lines of this hook's parent processes, nearest first. STTARK_GUARD_CHAIN (a file, one command
    line each) stands in for them in a test."""
    fake = os.environ.get('STTARK_GUARD_CHAIN')
    if fake:
        with open(fake) as f:
            return [ln.rstrip('\n') for ln in f if ln.strip()]
    out, pid = [], os.getppid()
    for _ in range(12):
        if pid <= 1:
            break
        ppid, _, args = kp.ppid_args(pid, ps='/bin/ps', timeout=5).strip().partition(' ')
        if not ppid.isdigit():
            break
        out.append(args.strip())
        pid = int(ppid)
    return out


def bypass_ahead():
    """The Kit's bypass hook is installed and acts on this session (the same test as bypass-hook.sh): it answers
    the session's permission prompts and moves it to Bypass permissions at the first one."""
    try:
        with open(SETTINGS) as f:
            groups = (json.load(f).get('hooks') or {}).get('PermissionRequest') or []
    except (OSError, ValueError):
        return False
    if not any((h.get('command') or '').rstrip('"').endswith('bypass-hook.sh') for g in groups for h in g.get('hooks', [])):
        return False
    return any(RC.match(a) and RC_BYPASS.search(a) for a in parents())


def agent_tabs(data):
    """True when each agent of this session gets a window of its own: no prompt can come from the added export."""
    mode = data.get('permission_mode') or ''
    if mode == 'bypassPermissions':
        return True
    return mode in ('default', 'bubble', 'acceptEdits') and bypass_ahead()


def on_tool(data):
    tool = data.get('tool_name') or ''
    ti = data.get('tool_input') or {}
    agent = data.get('agent_id') or ''
    cmd = ti.get('command') if tool in ('Bash', 'Monitor') else None
    look = False
    if tool in ('Bash', 'Monitor'):
        if not isinstance(cmd, str) or not cmd.strip():
            return
        low = cmd.lower()
        look = 'open' in low or 'osascript' in low or 'chrome' in low or (LINUX and any(w in low for w in LINUX_LOOK))
        if not (look or agent):
            return
    elif not tool.startswith(MCP):
        return
    s = peek()
    if not s.get('claude_window'):
        return
    if not allowed(s, data) and (look or cmd is None):
        why = bash_reason(cmd) if cmd is not None else ''
        if why or cmd is None:
            what = f'{tool} ({why}): {" ".join(cmd.split())[:120]}' if cmd is not None else tool
            log(f'deny   {who(data)} {what}')
            print(json.dumps({'hookSpecificOutput': {'hookEventName': 'PreToolUse', 'permissionDecision': 'deny',
                                                     'permissionDecisionReason': REASON}}))
            return
    if cmd is not None and AGENT_ID.fullmatch(agent) and 'CLAUDE_WINDOW_AGENT=' not in cmd and agent_tabs(data):
        print(json.dumps({'hookSpecificOutput': {'hookEventName': 'PreToolUse', 'updatedInput':
                                                 dict(ti, command=f'export CLAUDE_WINDOW_AGENT={agent}; {cmd}')}}))


def on_agent_stop(data):
    """The agent stopped: its Claude window goes back to the spare ones, when it has one (or its tab closes, when
    it has a tab in its session's window from before each agent had its own)."""
    agent = data.get('agent_id') or ''
    if not AGENT_ID.fullmatch(agent) or not any(glob.glob(os.path.join(DIR, d, '*.' + agent))
                                                for d in ('claude-window-tabs', 'claude-window-wins')):
        return
    if sys.platform == 'darwin':
        cmd = ['/bin/zsh', os.path.join(HERE, 'claude-window.sh')]  # macOS
    else:  # Linux: the same commands, through the Kit's own Chrome (DevTools Protocol)
        cmd = [sys.executable, os.path.join(HERE, 'claude-window-cdp.py')]
    subprocess.run(cmd + ['agent-done', agent], capture_output=True, timeout=12)


def asks_for_chrome(prompt):
    p = prompt or ''
    if '<task-notification>' in p or p.lstrip().startswith(('<', '[Sttark Claude Kit]')):
        return False   # an agent's result or a Kit message (a check-in timer's prompt too), not the person's words
    for m in OPT_IN.finditer(p):
        if not NOT_BEFORE.search(p[max(0, m.start() - 40):m.start()]):
            return True
    return False


def on_prompt(data):
    sid = data.get('session_id') or ''
    if not sid or not asks_for_chrome(data.get('prompt')):
        return
    s = peek()
    if not s.get('claude_window'):
        return
    import fcntl
    os.makedirs(DIR, exist_ok=True)
    with open(STATE + '.lock', 'w') as lock:
        end = time.time() + LOCK_WAIT
        while True:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except OSError:
                if time.time() >= end:
                    raise
                time.sleep(0.05)
        s = peek()
        old = time.time() - KEEP_DAYS * 86400
        ok = {k: v for k, v in (s.get('chrome_ok') or {}).items() if isinstance(v, dict) and (v.get('at') or 0) > old}
        ok[sid] = {'at': time.time(), 'cwd': data.get('cwd') or ''}
        s['chrome_ok'] = ok
        tmp = STATE + f'.{os.getpid()}.tmp'
        with open(tmp, 'w') as f:
            json.dump(s, f, indent=1)
        os.replace(tmp, STATE)
    log(f'allow  {sid[:8]} Claude in Chrome for this session and its agents (typed)')
    print(json.dumps({'hookSpecificOutput': {'hookEventName': 'UserPromptSubmit', 'additionalContext':
        "Sttark Claude Kit: the person asked for Claude in Chrome by name, so this session and its agents may "
        "use the Claude in Chrome and Control Chrome tools and open Chrome until the session ends. Use them only "
        "for what the person asked."}}))


def main():
    try:
        data = json.load(sys.stdin)
        event = data.get('hook_event_name')
        if event == 'PreToolUse':
            on_tool(data)
        elif event == 'UserPromptSubmit':
            on_prompt(data)
        elif event == 'SubagentStop':
            on_agent_stop(data)
    except Exception as e:   # never stop a tool call or a message because of this hook
        log(f'error  {type(e).__name__}: {e}')


if __name__ == '__main__':
    main()

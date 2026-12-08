#!/usr/bin/python3
"""Add the effort hook to Claude Code's settings (~/.claude/settings.json), or
take it out with --remove: on each prompt, after each step (in the background), before the Agent tool starts
a subagent (PreToolUse, matcher Agent|Task), to pick that agent's level, and when a subagent starts and ends
(SubagentStart, SubagentStop, in the background), for the session's list of its agents. Run by the Sttark Claude Kit
app on every launch, so a hook that went missing comes back.

--names on|off adds or removes the session naming hook ("Name sessions
automatically"), --profile on|off the profile instructions hook (the "Sync Claude
profile instructions" switch), and --bypass on|off the bypass hook (the "Bypass permissions for
server sessions" switch) and leaves the effort hook alone. The app rules hook
(app-rules-hook.py, no switch) goes in with the effort hook, and so do the working rules
hooks (working-rules-hook.py, the "Sttark working rules" switch, on by default) unless
--working off was run, which leaves a marker in the app's folder; --working on removes it. The same switch puts the
Sttark skills (skills/<name>/SKILL.md beside this folder, Resources/skills in the app) in ~/.claude/skills, and takes
out only the ones with the Kit's mark (set_skills).
The usage limit hook (limit-hook.py) also goes in with the effort hook, with a second PreToolUse and
UserPromptSubmit entry (--hold, 8-day limit) for sessions that hold at their own percentage, and the claude-limit-wait and
claude-limit-mode links in ~/.local/bin; the menu's "Use credits at the usage limit" switch and each
session's own setting are settings it reads, not hook changes.
The browser guard (browser-guard.py) also goes in with the effort hook, always: a PreToolUse entry for Bash and the
Claude in Chrome and Control Chrome tools, and a UserPromptSubmit entry for the person's opt-in. It reads the
"Claude window in Chrome" switch itself on each call, since a session keeps the hooks it started with.
--orchestrator on|off sets the "Orchestrator" switch (off by default, kept as "orchestrator" in the
app's state.json) and copies the orchestrator skills (the folders in skills/ without the Kit's mark: the Sttark
skills above belong to the working rules switch) and agents into ~/.claude/skills and ~/.claude/agents,
or takes them out. Every run without a switch brings the copies in line with the switch; --remove takes
them out. Only copies this script made are replaced or removed (listed in orchestrator-installed.json);
a skill or agent of the same name that someone put there by hand is left alone.
The inline guard hooks (inline-guard.py: PreToolUse, PostToolUse and UserPromptSubmit) go in only while the
Orchestrator switch is on, and come out when it is off and with --remove (--status calls them "inline"). So does the subagent rules hook
(subagent-rules-hook.py: SubagentStart), which gives subagents the worker rules, and the page-check guard
(ui-check-guard.py: SubagentStop, matcher implementer), which blocks an implementer once when it changed
UI files and reports no page-check output. So does the day log (daylog.py --hook: SubagentStop, Stop, SessionStart, PostToolUse with matcher AskUserQuestion, PostToolUse for the files made for the person, and UserPromptSubmit), which
records the validator's verdict, blocks a turn until the day log has the entry, saves questions and agent findings, and at every start (startup, clear, compact, resume: one SessionStart entry) gives back the repo's state file, the day log's open items and the saved questions and findings. It also moves old day logs and findings to the Trash, once a day. An old entry of the retired rotation hook (rotation-hook.py), or of an old clear-only restore, is taken out or replaced on each run.
So does the production guard (prod-guard.py: PreToolUse with a matcher for Bash, Write, Edit, MultiEdit, NotebookEdit and MCP tools, UserPromptSubmit and
SubagentStop), which denies pushes to main, merges, deploys and production migrations until the person types
`approve <action>`. --prod on|off sets the "Production guard" switch ("prod_guard" in the app's state.json, on when the
key is missing). The switch covers the push to main and the merge alone, and --prod only saves it: the hook reads it on
every call. The guard's hooks stay in while the Orchestrator is on, so a deploy, a production migration and the pass 1
hold stay held with the switch off. --status calls the hooks "prod" and the switch itself "prod_guard".
The secret scan (secret-scan.py: PreToolUse with the same matcher, and UserPromptSubmit) goes in with the effort hook,
always: it needs no switch, and it stops a push that sends a key, a token or a secret file (--status calls it "secret_scan").
Every run without a switch, and --orchestrator on|off, takes out the hook entries of the Orchestrator's old browser
lock (browser-lock.py, at any path), so a settings.json from an older build loses them. The browser guard took its
place: it gives each agent a Claude window of its own.
The parallel reminder (parallel-hook.py: SubagentStart, SubagentStop and Stop; --status calls it "parallel") also goes in
only while the Orchestrator switch is on, and comes out when it is off and with --remove. It reminds the orchestrator to
start more agents when its turn ends while only 1 or 2 run.
The same work check (same-work.py) also goes in with the effort hook, always: a UserPromptSubmit entry (it looks only
at a session's first prompt) and a PostToolUse entry for AskUserQuestion (the answer to its question). It reads the
"One session for the same work" switch itself on each call, for the same reason.
The check-in timer hook (checkin-timer.py) also goes in with the effort hook, always: a PostToolUse entry for Agent,
Bash, CronCreate and CronDelete (it asks the session to set its own check-in timer when its work goes to the
background, and records the timer), and a UserPromptSubmit entry (what runs, when the timer's check-in comes). It reads
the "Check-ins in the session" switch itself on each call, for the same reason.
The What's new STE hook (ste-hook.py) also goes in with the effort hook, always: a PostToolUse entry for Write, Edit and
MultiEdit (40-second limit, not `async`, as its answer goes to the session). It checks the words of a note written to
whats-new/<slug>.md in a repo with tools/whats-new.py, and says nothing for any other file. It has no switch
(--status calls it "ste_note").
--defaults turns on Claude Code's phone notices (inputNeededNotifEnabled: a notice when Claude waits on you;
agentPushNotifEnabled: Claude may send one, which claude-notify's "Claude app" way needs) when the key is missing;
a value the person set, true or false, is never changed.
On install it also sets remoteControlAtStartup to true when the key is missing, so sessions started in the
Claude desktop app on "This computer", or in a terminal, connect to Remote Control and show on the phone and in
the Kit; an explicit false is never changed. A marker in the app's folder records that the Kit set it, so a key
the person removes later stays removed, and --remove takes out only a true the Kit set.
--bypass-defaults on sets permissions.defaultMode to bypassPermissions and skipDangerousModePermissionPrompt to
true, each only when missing, and records what it set in kit-settings.json in the Kit's folder; --bypass-defaults off
takes out only what it recorded, when the value is still the one it set.
On install it also puts the tools a session could archive a session with in permissions.deny (set_no_archive):
only the person archives a session, by hand in the Claude app.
--status prints which are on. Other settings and hooks are left as they are, and a backup is saved
before any change.
"""
import fcntl, json, os, shutil, sys, time

SETTINGS = os.path.expanduser('~/.claude/settings.json')
HOOK = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'effort-hook.py')
COMMAND = f'"{HOOK}"'
AGENT_MATCHER = 'Agent|Task'
AGENT_EVENTS = ('SubagentStart', 'SubagentStop')  # in the background: the agent's id and end in the session's list
BYPASS = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'bypass-hook.sh')


def is_bypass(cmd):
    c = cmd.rstrip('"')
    return c.endswith('bypass-hook.sh')  # this app's copy, or one set up by hand as rc-bypass-hook.sh


NAMES = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'name-hook.py')


def is_names(cmd):
    return cmd.rstrip('"').endswith('name-hook.py')


PROFILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'profile-hook.sh')


def is_profile(cmd):
    c = cmd.rstrip('"')
    return c.endswith('profile-hook.sh') or c.endswith('profile-instructions-hook.sh')  # this app's, or one set up by hand


RULES = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'app-rules-hook.py')
RULES_PARTS = 8  # app-rules-hook.py's PARTS: one UserPromptSubmit entry per part


def is_rules(cmd):
    return 'app-rules-hook.py' in cmd


def set_rules(hooks, on):
    for event in ('UserPromptSubmit', 'SessionStart'):
        groups = hooks.get(event, [])
        for g in groups:
            g['hooks'] = [h for h in g.get('hooks', []) if not is_rules(h.get('command', ''))]
        groups = [g for g in groups if g.get('hooks')]
        if on and event == 'UserPromptSubmit':
            groups.append({'hooks': [{'type': 'command', 'command': f'"{RULES}" {i}', 'timeout': 10}
                                     for i in range(1, RULES_PARTS + 1)]})
        if on and event == 'SessionStart':
            groups.append({'matcher': 'compact',
                           'hooks': [{'type': 'command', 'command': f'"{RULES}" --compacted', 'timeout': 10}]})
        if groups:
            hooks[event] = groups
        else:
            hooks.pop(event, None)


WORKING = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'working-rules-hook.py')
WORKING_OFF = os.path.expanduser('~/Library/Application Support/SttarkClaudeKit/working-rules.off')
WORKING_PARTS = 3  # working-rules-hook.py's PARTS: one UserPromptSubmit entry per part


def is_working(cmd):
    return 'working-rules-hook.py' in cmd


SKILLS_SRC = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'skills')  # beside hooks/
SKILLS_DIR = os.path.expanduser('~/.claude/skills')
SKILL_MARK = '<!-- sttark-claude-kit-skill'  # in every SKILL.md the Kit installs: how it knows its own


def is_kit_skill(folder):
    try:
        with open(os.path.join(folder, 'SKILL.md')) as f:
            return SKILL_MARK in f.read()
    except (OSError, UnicodeDecodeError):
        return False


def tree(folder):
    """{relative path: bytes} of every file in a folder."""
    out = {}
    for root, _, files in os.walk(folder):
        for n in files:
            p = os.path.join(root, n)
            with open(p, 'rb') as f:
                out[os.path.relpath(p, folder)] = f.read()
    return out


def sttark_skill_names():
    """The Sttark skills in the Kit's folder: those with the Kit's mark. The orchestrator's skills in the same
    folder have none; sync_orchestrator copies those, and only while the Orchestrator switch is on."""
    try:
        return [n for n in sorted(os.listdir(SKILLS_SRC))
                if os.path.isfile(os.path.join(SKILLS_SRC, n, 'SKILL.md')) and is_kit_skill(os.path.join(SKILLS_SRC, n))]
    except OSError:
        return []


def set_skills(on):
    """The Sttark skills, part of the "Sttark working rules" switch: rules for one kind of work (purchases, drafts,
    docs pages, drawings, UI reviews, suppliers) that Claude Code loads only when that work starts, so the rules in
    front of every prompt stay short. On: each skills/<name>/ folder in the Kit's folder (Resources/skills in the app),
    whole with its subfolders (references/, scripts/), goes to ~/.claude/skills/<name>/ when it differs, so each Kit update brings the new text; a folder there with the Kit's
    mark that the Kit no longer has is removed. Off: every folder with the Kit's mark is removed. A folder without
    the mark (the person's own skills, the profile sync's) is never touched, also when its name is the same.
    Returns the changes, such as ['sttark-purchases', '-sttark-old']."""
    want = {}
    if on and os.path.isdir(SKILLS_SRC):
        for name in sorted(os.listdir(SKILLS_SRC)):
            src = os.path.join(SKILLS_SRC, name)
            if os.path.isfile(os.path.join(src, 'SKILL.md')) and is_kit_skill(src):   # the orchestrator's skills have no mark
                want[name] = tree(src)
    changed = []
    try:
        there = sorted(os.listdir(SKILLS_DIR))
    except OSError:
        there = []
    for name in there:
        p = os.path.join(SKILLS_DIR, name)
        if name not in want and not os.path.islink(p) and os.path.isdir(p) and is_kit_skill(p):
            shutil.rmtree(p, ignore_errors=True)
            changed.append('-' + name)
    for name, files in want.items():
        p = os.path.join(SKILLS_DIR, name)
        if os.path.islink(p) or os.path.isfile(p) or (os.path.isdir(p) and os.listdir(p) and not is_kit_skill(p)):
            continue  # not the Kit's: left as it is
        try:
            if os.path.isdir(p) and tree(p) == files:
                continue
            tmp = os.path.join(SKILLS_DIR, '.' + name + '.kit-new')  # a dot folder: Claude Code lists no skill there
            shutil.rmtree(tmp, ignore_errors=True)
            for rel, data in files.items():
                os.makedirs(os.path.dirname(os.path.join(tmp, rel)), exist_ok=True)
                with open(os.path.join(tmp, rel), 'wb') as f:
                    f.write(data)
            shutil.rmtree(p, ignore_errors=True)
            os.replace(tmp, p)
            changed.append(name)
        except OSError:
            pass
    return changed


def set_working(hooks, on):
    """The rules in front of every prompt, right after the person's own instructions when the profile hook
    is on, and the STE check when a reply ends."""
    for event in ('UserPromptSubmit', 'Stop'):
        groups = hooks.get(event, [])
        for g in groups:
            g['hooks'] = [h for h in g.get('hooks', []) if not is_working(h.get('command', ''))]
        groups = [g for g in groups if g.get('hooks')]
        if on and event == 'UserPromptSubmit':
            after = [i for i, g in enumerate(groups) if any(is_profile(h.get('command', '')) for h in g['hooks'])]
            groups.insert(after[0] + 1 if after else 0,
                          {'hooks': [{'type': 'command', 'command': f'"{WORKING}" {i}', 'timeout': 10}
                                     for i in range(1, WORKING_PARTS + 1)]})
        if on and event == 'Stop':
            groups.append({'hooks': [{'type': 'command', 'command': f'"{WORKING}" --check', 'timeout': 60,
                                      'async': True}]})
        if groups:
            hooks[event] = groups
        else:
            hooks.pop(event, None)


LIMIT = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'limit-hook.py')
LIMIT_WAIT = 60  # the hooks only check and answer; the wait runs as a visible command (claude-limit-wait)
LIMIT_HOLD = 8 * 24 * 3600  # --hold: a session that holds at its own N% waits in this hook, past a weekly reset
NOTIFY = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'notify.py')
WAIT = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'wait.py')
MIGRATE = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'migrate.py')
MAIL = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'mail.py')
OPEN = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'open-items.py')
SHOW = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'show-file.py')
# commands in ~/.local/bin, next to claude, and the script each points at
LINKS = {'claude-limit-wait': LIMIT, 'claude-limit-mode': LIMIT, 'claude-notify': NOTIFY, 'claude-wait': WAIT,
         'claude-migrate': MIGRATE, 'claude-mail': MAIL, 'claude-open': OPEN,
         'claude-show': SHOW, 'claude-effort-range': HOOK}


def is_limit(cmd):
    return 'limit-hook.py' in cmd


def set_limit(hooks, on):
    """Before every tool call, and on every message: wait at the usage limit instead of spending credits.
    A second entry for each (--hold, with a long limit) holds a session that holds at its own percentage
    inside the hook, so that hold makes no model calls: its wait command, its agents' tool calls, and, while a
    reply would use usage credits, its own tool calls and messages. It exits at once for everything else."""
    for event in ('PreToolUse', 'UserPromptSubmit'):
        groups = hooks.get(event, [])
        for g in groups:
            g['hooks'] = [h for h in g.get('hooks', []) if not is_limit(h.get('command', ''))]
        groups = [g for g in groups if g.get('hooks')]
        if on:
            groups.append({'hooks': [{'type': 'command', 'command': f'"{LIMIT}"',
                                      'timeout': LIMIT_WAIT}]})
            groups.append({'hooks': [{'type': 'command', 'command': f'"{LIMIT}" --hold', 'timeout': LIMIT_HOLD}]})
        if groups:
            hooks[event] = groups
        else:
            hooks.pop(event, None)


KIT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))  # the app's folder: hooks/ sits in it
KIT_STATE = os.path.join(KIT, 'state.json')
ORCH_SRC = {'skills': os.path.join(KIT, 'skills'), 'agents': os.path.join(KIT, 'agents')}
ORCH_DEST = {k: os.path.expanduser(f'~/.claude/{k}') for k in ORCH_SRC}
ORCH_MANIFEST = os.path.join(KIT, 'orchestrator-installed.json')
ORCH_SKIPPED = os.path.join(KIT, 'orchestrator-skipped.json')   # the last list of "left alone, not ours" paths


def orchestrator_on():
    try:
        return json.load(open(KIT_STATE)).get('orchestrator') is True
    except (OSError, ValueError):
        return False


def set_orchestrator_state(on):
    """The switch, in state.json, under the lock the app and the hooks share."""
    os.makedirs(KIT, exist_ok=True)
    with open(KIT_STATE + '.lock', 'w') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        try:
            s = json.load(open(KIT_STATE))
        except (OSError, ValueError):
            s = {}
        s['orchestrator'] = on
        tmp = KIT_STATE + '.tmp'
        with open(tmp, 'w') as f:
            json.dump(s, f, indent=1)
        os.replace(tmp, KIT_STATE)


def sync_orchestrator(on):
    """Copies each skill folder and agent file in, or takes out the ones this script put in.
    Returns a short word for the log, or None when nothing changed."""
    try:
        made = json.load(open(ORCH_MANIFEST))
    except (OSError, ValueError):
        made = []
    want, skipped = [], []
    if on:
        for kind, src in ORCH_SRC.items():
            for name in sorted(os.listdir(src)) if os.path.isdir(src) else []:
                if name.startswith('.') or (kind == 'skills' and not os.path.isdir(os.path.join(src, name))):
                    continue
                if kind == 'agents' and not name.endswith('.md'):
                    continue
                if kind == 'skills' and is_kit_skill(os.path.join(src, name)):
                    continue   # a Sttark skill: set_skills owns it, with the working rules switch
                dest = os.path.join(ORCH_DEST[kind], name)
                if os.path.lexists(dest) and dest not in made:
                    skipped.append(dest)
                    continue
                want.append((os.path.join(src, name), dest))
    changed = False
    for dest in made:
        if dest not in [d for _, d in want] and os.path.lexists(dest):
            shutil.rmtree(dest) if os.path.isdir(dest) and not os.path.islink(dest) else os.remove(dest)
            changed = True
    for src, dest in want:
        if os.path.isdir(src):
            if os.path.isdir(dest) and same_tree(src, dest):
                continue
            if os.path.lexists(dest):
                shutil.rmtree(dest)
            os.makedirs(os.path.dirname(dest), exist_ok=True)
            shutil.copytree(src, dest)
        else:
            if os.path.isfile(dest) and open(src, 'rb').read() == open(dest, 'rb').read():
                continue
            os.makedirs(os.path.dirname(dest), exist_ok=True)
            shutil.copy2(src, dest)
        changed = True
    now = [d for _, d in want]
    if now != made:
        if now:
            with open(ORCH_MANIFEST, 'w') as f:
                json.dump(now, f, indent=1)
        elif os.path.exists(ORCH_MANIFEST):
            os.remove(ORCH_MANIFEST)
    word = None
    if changed:
        word = f'orchestrator {"on" if on else "off"}: {len(now)} skills and agents in ~/.claude'
    try:
        last = json.load(open(ORCH_SKIPPED))
    except (OSError, ValueError):
        last = []
    if skipped != last:   # say it only when the list changes
        if skipped:
            with open(ORCH_SKIPPED, 'w') as f:
                json.dump(skipped, f, indent=1)
            word = (word or 'orchestrator') + '; left alone, not ours: ' + ', '.join(skipped)
        elif os.path.exists(ORCH_SKIPPED):
            os.remove(ORCH_SKIPPED)
    return word


INLINE = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'inline-guard.py')
# Matchers (regex, anchored): Python starts only for the tools the guard acts on. UserPromptSubmit has none.
INLINE_LOOKUPS = 'Read|Grep|Glob|Bash|WebFetch|WebSearch'
INLINE_MATCH = {
    'PreToolUse': f'^({INLINE_LOOKUPS}|Edit|Write|MultiEdit|NotebookEdit|Agent|Task|mcp__.*)$',
    'PostToolUse': f'^({INLINE_LOOKUPS}|mcp__.*)$',
}


def is_inline(cmd):
    return 'inline-guard.py' in cmd


def set_inline(hooks, on):
    """The inline guard: with the Orchestrator switch on, the main agent gives worker jobs to subagents."""
    for event in ('PreToolUse', 'PostToolUse', 'UserPromptSubmit'):
        groups = hooks.get(event, [])
        for g in groups:
            g['hooks'] = [h for h in g.get('hooks', []) if not is_inline(h.get('command', ''))]
        groups = [g for g in groups if g.get('hooks')]
        if on:
            group = {'hooks': [{'type': 'command', 'command': f'"{INLINE}"', 'timeout': 10}]}
            if event in INLINE_MATCH:
                group = {'matcher': INLINE_MATCH[event], **group}
            groups.append(group)
        if groups:
            hooks[event] = groups
        else:
            hooks.pop(event, None)


SUBRULES = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'subagent-rules-hook.py')


def is_subrules(cmd):
    return 'subagent-rules-hook.py' in cmd


def set_subrules(hooks, on):
    """The worker rules for subagents, added at SubagentStart, with the Orchestrator switch on."""
    groups = hooks.get('SubagentStart', [])
    for g in groups:
        g['hooks'] = [h for h in g.get('hooks', []) if not is_subrules(h.get('command', ''))]
    groups = [g for g in groups if g.get('hooks')]
    if on:
        groups.append({'hooks': [{'type': 'command', 'command': f'"{SUBRULES}"', 'timeout': 10}]})
    if groups:
        hooks['SubagentStart'] = groups
    else:
        hooks.pop('SubagentStart', None)


UICHECK = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'ui-check-guard.py')


def is_uicheck(cmd):
    return 'ui-check-guard.py' in cmd


def set_uicheck(hooks, on):
    """The page-check guard for implementers, added at SubagentStop, with the Orchestrator switch on."""
    groups = hooks.get('SubagentStop', [])
    for g in groups:
        g['hooks'] = [h for h in g.get('hooks', []) if not is_uicheck(h.get('command', ''))]
    groups = [g for g in groups if g.get('hooks')]
    if on:
        groups.append({'matcher': 'implementer',
                       'hooks': [{'type': 'command', 'command': f'"{UICHECK}"', 'timeout': 10}]})
    if groups:
        hooks['SubagentStop'] = groups
    else:
        hooks.pop('SubagentStop', None)


PARALLEL = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'parallel-hook.py')
PARALLEL_EVENTS = ('SubagentStart', 'SubagentStop', 'Stop')


def is_parallel(cmd):
    return 'parallel-hook.py' in cmd


def set_parallel(hooks, on):
    """The parallel reminder: SubagentStart and SubagentStop keep the session's count of running agents, and Stop
    (main agent) reminds the orchestrator to start more, with the Orchestrator switch on."""
    for event in PARALLEL_EVENTS:
        groups = hooks.get(event, [])
        for g in groups:
            g['hooks'] = [h for h in g.get('hooks', []) if not is_parallel(h.get('command', ''))]
        groups = [g for g in groups if g.get('hooks')]
        if on:
            groups.append({'hooks': [{'type': 'command', 'command': f'"{PARALLEL}"', 'timeout': 10}]})
        if groups:
            hooks[event] = groups
        else:
            hooks.pop(event, None)


def is_old_lock(cmd):
    return 'browser-lock.py' in cmd


def drop_old_lock(hooks):
    """Takes out the Orchestrator's old browser lock (browser-lock.py, at any path), from every event. The file
    is gone; the browser guard gives each agent a Claude window of its own."""
    for event in list(hooks):
        groups = hooks.get(event)
        if not isinstance(groups, list) or not any(
                is_old_lock(h.get('command', '')) for g in groups for h in g.get('hooks', [])):
            continue
        for g in groups:
            g['hooks'] = [h for h in g.get('hooks', []) if not is_old_lock(h.get('command', ''))]
        groups = [g for g in groups if g.get('hooks')]
        if groups:
            hooks[event] = groups
        else:
            hooks.pop(event, None)


PROD = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'prod-guard.py')
PROD_MATCH = '^(Bash|Write|Edit|MultiEdit|NotebookEdit|mcp__.*)$'   # the file tools too: no tool call may write the approvals


def is_prod(cmd):
    return 'prod-guard.py' in cmd


def set_prod(hooks, on):
    """The production guard: PreToolUse (Bash and MCP tools), UserPromptSubmit (approve <action>) and
    SubagentStop (frees a pass 2 agent), with the Orchestrator switch on."""
    for event in ('PreToolUse', 'UserPromptSubmit', 'SubagentStop'):
        groups = hooks.get(event, [])
        for g in groups:
            g['hooks'] = [h for h in g.get('hooks', []) if not is_prod(h.get('command', ''))]
        groups = [g for g in groups if g.get('hooks')]
        if on:
            group = {'hooks': [{'type': 'command', 'command': f'"{PROD}"', 'timeout': 10}]}
            if event == 'PreToolUse':
                group = {'matcher': PROD_MATCH, **group}
            groups.append(group)
        if groups:
            hooks[event] = groups
        else:
            hooks.pop(event, None)


def prod_guard_on():
    """The Production guard switch ("prod_guard" in state.json): on when the key is missing, off only for a literal false."""
    try:
        return json.load(open(KIT_STATE)).get('prod_guard') is not False
    except (OSError, ValueError, AttributeError):
        return True


def set_prod_guard_state(on):
    """The Production guard switch, in state.json, under the lock the app and the hooks share."""
    os.makedirs(KIT, exist_ok=True)
    with open(KIT_STATE + '.lock', 'w') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        try:
            s = json.load(open(KIT_STATE))
        except (OSError, ValueError):
            s = {}
        if not isinstance(s, dict):
            s = {}
        s['prod_guard'] = on
        tmp = KIT_STATE + '.tmp'
        with open(tmp, 'w') as f:
            json.dump(s, f, indent=1)
        os.replace(tmp, KIT_STATE)


SECRET = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'secret-scan.py')
SECRET_MATCH = '^(Bash|mcp__.*)$'   # the secret scan reads pushes: Bash and MCP tools only


def is_secret(cmd):
    return 'secret-scan.py' in cmd


def set_secret_scan(hooks, on):
    """The secret scan: PreToolUse (Bash and MCP tools) and UserPromptSubmit (`approve push`). No switch of its own:
    it is in whenever the Kit's hooks are, with the Orchestrator and the Production guard on or off."""
    for event in ('PreToolUse', 'UserPromptSubmit'):
        groups = hooks.get(event, [])
        for g in groups:
            g['hooks'] = [h for h in g.get('hooks', []) if not is_secret(h.get('command', ''))]
        groups = [g for g in groups if g.get('hooks')]
        if on:
            group = {'hooks': [{'type': 'command', 'command': f'"{SECRET}"', 'timeout': 10}]}
            if event == 'PreToolUse':
                group = {'matcher': SECRET_MATCH, **group}
            groups.append(group)
        if groups:
            hooks[event] = groups
        else:
            hooks.pop(event, None)


DAYLOG = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'daylog.py')


def is_daylog(cmd):
    return 'daylog.py' in cmd


MADE_MATCHER = ('^(SendUserFile|mcp__claude-artifacts__publish_.*|mcp__claude-artifacts__create_from_type|'
                'mcp__claude-artifacts__copy_file|Bash|Write)$')   # the files made for the person (open-items.py hook_made)


def set_daylog(hooks, on):
    """The day log hooks, with the Orchestrator switch on: the verdict recorder and findings saver (SubagentStop,
    all agents), the day log check and plain-text question saver when a turn ends (Stop), the restore at
    SessionStart (startup, clear, compact, resume), the question saver (PostToolUse, AskUserQuestion), the saver of
    the files, pages and artifacts made for the person (PostToolUse, MADE_MATCHER: they go in OPEN.md under Made for
    you) and the resolver of saved questions (UserPromptSubmit)."""
    entries = [('SubagentStop', None), ('Stop', None), ('SessionStart', 'startup|clear|compact|resume'),
               ('PostToolUse', 'AskUserQuestion'), ('PostToolUse', MADE_MATCHER), ('PostToolUseFailure', 'AskUserQuestion'),
               ('UserPromptSubmit', None)]
    for event in dict.fromkeys(e for e, _ in entries):
        groups = hooks.get(event, [])
        for g in groups:
            g['hooks'] = [h for h in g.get('hooks', []) if not is_daylog(h.get('command', ''))]
        groups = [g for g in groups if g.get('hooks')]
        if on:
            for ev, matcher in entries:
                if ev != event:
                    continue
                group = {'hooks': [{'type': 'command', 'command': f'"{DAYLOG}" --hook', 'timeout': 10}]}
                if matcher:
                    group = {'matcher': matcher, **group}
                groups.append(group)
        if groups:
            hooks[event] = groups
        else:
            hooks.pop(event, None)


ALLOW_RULE = 'Bash(claude-daylog:*)'   # Claude Code's documented prefix form (same as 'Bash(claude-daylog *)')
OPEN_ALLOW_RULE = 'Bash(claude-open:*)'   # the open items command (open-items.py, README item 44): every message uses it
SHOW_ALLOW_RULE = 'Bash(claude-show:*)'   # the file command (show-file.py, README "A file in another folder"): it only copies a file into the session's folder
# each rule with the key under which the kit records that it added the rule
ALLOW_RULES = ((ALLOW_RULE, 'rule_added'), (OPEN_ALLOW_RULE, 'open_rule_added'), (SHOW_ALLOW_RULE, 'show_rule_added'))
ALLOW_MADE = os.path.join(KIT, 'daylog-allow-created.json')   # what the kit added: the rule_added keys, permissions_created, allow_created


def set_allow_rules(s, on):
    """With the switch on, the day log command, the open items command and the file command are in permissions.allow; the kit adds each
    one only when it is missing and records that. Off (and with --remove, which uninstall.sh runs), a rule leaves only if
    the kit added it (a rule the person had stays). A permissions object or allow list the kit created is dropped again
    when empty; the person's own stay."""
    try:
        made = json.load(open(ALLOW_MADE))
        if not isinstance(made, dict):
            made = {}
    except (OSError, ValueError):
        made = {}
    perms = s.get('permissions')
    if on:
        if 'permissions' in s and not isinstance(perms, dict):
            return   # not an object: leave it alone
        if perms is None:
            perms = s['permissions'] = {}
            made['permissions_created'] = True
        allow = perms.get('allow')
        if allow is None:
            allow = perms['allow'] = []
            made['allow_created'] = True
        if not isinstance(allow, list):
            return
        for rule, key in ALLOW_RULES:
            if rule not in allow:
                allow.append(rule)
                made[key] = True
            else:
                made.setdefault(key, False)
    else:
        if isinstance(perms, dict) and isinstance(perms.get('allow'), list) and any(made.get(key) for _, key in ALLOW_RULES):
            for rule, key in ALLOW_RULES:
                if made.get(key):
                    perms['allow'] = [r for r in perms['allow'] if r != rule]
            if not perms['allow'] and made.get('allow_created'):
                del perms['allow']
            if not perms and made.get('permissions_created'):
                del s['permissions']
        made = None
    try:
        if made:
            json.dump(made, open(ALLOW_MADE, 'w'))
        elif os.path.exists(ALLOW_MADE):
            os.remove(ALLOW_MADE)
    except OSError:
        pass


def is_old_rotation(cmd):
    """rotation-hook.py as a whole file name, at any path (not `my-rotation-hook.py.sh`)."""
    i = cmd.find('rotation-hook.py')
    while i >= 0:
        before, after = cmd[i - 1:i], cmd[i + 16:i + 17]
        if (not before or before in '/"\' \t') and (not after or after in '"\' \t'):
            return True
        i = cmd.find('rotation-hook.py', i + 1)
    return False


def drop_old_rotation(hooks):
    """Takes out the Orchestrator's old rotation hook (rotation-hook.py, at any path), from every event. The file
    is gone: auto-compact does the job, as Claude Code sets it."""
    for event in list(hooks):
        groups = hooks.get(event)
        if not isinstance(groups, list) or not any(
                is_old_rotation(h.get('command', '')) for g in groups for h in g.get('hooks', [])):
            continue
        for g in groups:
            g['hooks'] = [h for h in g.get('hooks', []) if not is_old_rotation(h.get('command', ''))]
        groups = [g for g in groups if g.get('hooks')]
        if groups:
            hooks[event] = groups
        else:
            hooks.pop(event, None)


def same_tree(a, b):
    def files(root):
        out = {}
        for d, _, fs in os.walk(root):
            for f in fs:
                p = os.path.join(d, f)
                out[os.path.relpath(p, root)] = open(p, 'rb').read()
        return out
    return files(a) == files(b)


GUARD = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'browser-guard.py')
GUARD_MATCHER = 'Bash|Monitor|mcp__claude-in-chrome__.*|mcp__Control_Chrome__.*'


def is_guard(cmd):
    return 'browser-guard.py' in cmd


def set_guard(hooks, on):
    """Before Bash and the Claude in Chrome and Control Chrome tools: stop steps that open or bring forward the
    person's own Chrome while "Claude window in Chrome" is on, and give each agent's commands the agent's id, so
    claude-window gives each agent its own window. On every message: the person's opt-in. When an agent stops:
    its window goes back to the spare ones."""
    for event in ('PreToolUse', 'UserPromptSubmit', 'SubagentStop'):
        groups = hooks.get(event, [])
        for g in groups:
            g['hooks'] = [h for h in g.get('hooks', []) if not is_guard(h.get('command', ''))]
        groups = [g for g in groups if g.get('hooks')]
        if on:
            g = {'hooks': [{'type': 'command', 'command': f'"{GUARD}"', 'timeout': 15 if event == 'SubagentStop' else 10}]}
            if event == 'PreToolUse':
                g = dict(matcher=GUARD_MATCHER, **g)
            groups.append(g)
        if groups:
            hooks[event] = groups
        else:
            hooks.pop(event, None)


SAME = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'same-work.py')
SAME_ASK = 30      # seconds: a first prompt's check, one short Haiku call beside the effort check
SAME_ANSWER = 90   # seconds: the answer "Send to", which starts the other session with the prompt (wait.py bring_back())


def is_same(cmd):
    return 'same-work.py' in cmd


def set_same(hooks, on):
    """One session for the same work: on every message (it looks only at a session's first, and asks Claude to ask
    the person when an open session does that work), and after AskUserQuestion (the person's answer: the prompt goes
    to that session, or stays)."""
    for event in ('UserPromptSubmit', 'PostToolUse'):
        groups = hooks.get(event, [])
        for g in groups:
            g['hooks'] = [h for h in g.get('hooks', []) if not is_same(h.get('command', ''))]
        groups = [g for g in groups if g.get('hooks')]
        if on:
            h = {'type': 'command', 'command': f'"{SAME}"', 'timeout': SAME_ASK if event == 'UserPromptSubmit' else SAME_ANSWER}
            groups.append({'hooks': [h]} if event == 'UserPromptSubmit' else {'matcher': 'AskUserQuestion', 'hooks': [h]})
        if groups:
            hooks[event] = groups
        else:
            hooks.pop(event, None)


TIMER = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'checkin-timer.py')
TIMER_MATCHER = 'Agent|Task|Bash|CronCreate|CronDelete'


def is_timer(cmd):
    return 'checkin-timer.py' in cmd


def set_timer(hooks, on):
    """Check-ins in the session: after the session sends work to the background (an agent, a Bash command), and after
    CronCreate and CronDelete (its timer set or deleted); and on every message (the timer's check-in, and a timer
    left set with no work). Not in the background: its answer goes to the session."""
    for event in ('PostToolUse', 'UserPromptSubmit'):
        groups = hooks.get(event, [])
        for g in groups:
            g['hooks'] = [h for h in g.get('hooks', []) if not is_timer(h.get('command', ''))]
        groups = [g for g in groups if g.get('hooks')]
        if on:
            h = {'type': 'command', 'command': f'"{TIMER}"', 'timeout': 10 if event == 'PostToolUse' else 20}
            groups.append({'matcher': TIMER_MATCHER, 'hooks': [h]} if event == 'PostToolUse' else {'hooks': [h]})
        if groups:
            hooks[event] = groups
        else:
            hooks.pop(event, None)


STE = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'ste-hook.py')
STE_MATCHER = 'Write|Edit|MultiEdit'
STE_TIMEOUT = 40   # seconds: the check itself is limited to 30 in ste-hook.py


def is_ste(cmd):
    return '/ste-hook.py' in cmd


def set_ste(hooks, on):
    """The What's new STE hook: after a session writes a file (Write, Edit, MultiEdit), in the foreground, as its answer
    goes to the session. It acts only on whats-new/<slug>.md in a repo with tools/whats-new.py. No switch."""
    groups = hooks.get('PostToolUse', [])
    for g in groups:
        g['hooks'] = [h for h in g.get('hooks', []) if not is_ste(h.get('command', ''))]
    groups = [g for g in groups if g.get('hooks')]
    if on:
        groups.append({'matcher': STE_MATCHER, 'hooks': [{'type': 'command', 'command': f'"{STE}"', 'timeout': STE_TIMEOUT}]})
    if groups:
        hooks['PostToolUse'] = groups
    else:
        hooks.pop('PostToolUse', None)


def set_links(on):
    """claude-limit-wait and claude-limit-mode (links to limit-hook.py), claude-notify (notify.py), claude-wait (wait.py),
    claude-migrate (migrate.py), claude-mail (mail.py), claude-open (open-items.py), claude-show (show-file.py) and
    claude-effort-range (effort-hook.py) in ~/.local/bin, next to claude. Removed on --remove, only when they point at
    this kit's copy."""
    home_bin = os.path.expanduser('~/.local/bin')
    for name, script in LINKS.items():
        target = os.path.realpath(script)
        p = os.path.join(home_bin, name)
        try:
            if on:
                if os.path.realpath(p) != target:
                    if os.path.lexists(p):
                        os.remove(p)
                    os.makedirs(home_bin, exist_ok=True)
                    os.symlink(target, p)
            elif os.path.islink(p) and os.readlink(p).endswith(os.path.basename(script)):
                os.remove(p)
        except OSError:
            pass


KIT_DIR = os.environ.get('STTARK_KIT_DIR') or os.path.expanduser('~/Library/Application Support/SttarkClaudeKit')
PUSH_KEYS = ('inputNeededNotifEnabled', 'agentPushNotifEnabled')


RC_SET = os.path.expanduser('~/Library/Application Support/SttarkClaudeKit/remote-control-at-startup.kit')


def set_rc_startup(s, on):
    """Remote Control for every session, the setting Claude Code's /config calls "Enable Remote Control for all
    sessions". The Claude desktop app reads it while its own "Connect new sessions to Remote Control" switch was
    never changed."""
    if on:
        if 'remoteControlAtStartup' in s or os.path.exists(RC_SET):
            return
        s['remoteControlAtStartup'] = True
        os.makedirs(os.path.dirname(RC_SET), exist_ok=True)
        open(RC_SET, 'w').close()
    elif os.path.exists(RC_SET):
        if s.get('remoteControlAtStartup') is True:
            s.pop('remoteControlAtStartup')
        os.remove(RC_SET)


NO_ARCHIVE = ('mcp__claude-code-remote__archive_session', 'mcp__ccd_session_mgmt__archive_session')


def set_no_archive(s, on):
    """Only the person archives a session, by hand in the Claude app: the tools a session could archive another
    session with (or itself) go in permissions.deny, which holds even in bypass mode. Added when missing, on every
    launch; --remove takes out only the ones the Kit added (recorded in kit-settings.json)."""
    rec_path = os.path.join(KIT_DIR, 'kit-settings.json')
    try:
        with open(rec_path) as f:
            rec = json.load(f)
    except (OSError, ValueError):
        rec = {}
    perms = s.get('permissions') if isinstance(s.get('permissions'), dict) else {}
    deny = perms.get('deny') if isinstance(perms.get('deny'), list) else []
    added = list(rec.get('permissions.deny') or [])
    if on:
        missing = [t for t in NO_ARCHIVE if t not in deny]
        if not missing:
            return
        s['permissions'] = dict(perms, deny=deny + missing)
        rec['permissions.deny'] = added + [t for t in missing if t not in added]
    else:
        if not added:
            return
        left = [t for t in deny if t not in added]
        perms = dict(perms, deny=left) if left else {k: v for k, v in perms.items() if k != 'deny'}
        if perms:
            s['permissions'] = perms
        else:
            s.pop('permissions', None)
        rec.pop('permissions.deny', None)
    os.makedirs(KIT_DIR, exist_ok=True)
    with open(rec_path, 'w') as f:
        json.dump(rec, f)


def ours(cmd):
    return cmd.rstrip('"').endswith('effort-hook.py')


def load():
    try:
        with open(SETTINGS) as f:
            return json.load(f)
    except FileNotFoundError:
        return {}


def has(s, event, test):
    return any(test(h.get('command', '')) for g in s.get('hooks', {}).get(event, []) for h in g.get('hooks', []))


def set_bypass(hooks, on):
    groups = hooks.get('PermissionRequest', [])
    for g in groups:
        g['hooks'] = [h for h in g.get('hooks', []) if not is_bypass(h.get('command', ''))]
    groups = [g for g in groups if g.get('hooks')]
    if on:
        groups.append({'hooks': [{'type': 'command', 'command': f'"{BYPASS}"', 'timeout': 10}]})
    if groups:
        hooks['PermissionRequest'] = groups
    else:
        hooks.pop('PermissionRequest', None)


def set_profile(hooks, on):
    groups = hooks.get('UserPromptSubmit', [])
    for g in groups:
        g['hooks'] = [h for h in g.get('hooks', []) if not is_profile(h.get('command', ''))]
    groups = [g for g in groups if g.get('hooks')]
    if on:
        groups.insert(0, {'hooks': [{'type': 'command', 'command': f'"{PROFILE}"', 'timeout': 10}]})
    if groups:
        hooks['UserPromptSubmit'] = groups
    else:
        hooks.pop('UserPromptSubmit', None)


def set_names(hooks, on):
    groups = hooks.get('UserPromptSubmit', [])
    for g in groups:
        g['hooks'] = [h for h in g.get('hooks', []) if not is_names(h.get('command', ''))]
    groups = [g for g in groups if g.get('hooks')]
    if on:
        groups.append({'hooks': [{'type': 'command', 'command': f'"{NAMES}"', 'timeout': 40}]})
    if groups:
        hooks['UserPromptSubmit'] = groups
    else:
        hooks.pop('UserPromptSubmit', None)


def main():
    s = load()
    if '--status' in sys.argv:
        print(json.dumps({'effort': has(s, 'UserPromptSubmit', ours),
                          'agent_effort': has(s, 'PreToolUse', ours),
                          'agent_list': has(s, 'SubagentStart', ours) and has(s, 'SubagentStop', ours),
                          'bypass': has(s, 'PermissionRequest', is_bypass),
                          'profile': has(s, 'UserPromptSubmit', is_profile),
                          'names': has(s, 'UserPromptSubmit', is_names),
                          'rules': has(s, 'UserPromptSubmit', is_rules),
                          'working': has(s, 'UserPromptSubmit', is_working) and has(s, 'Stop', is_working),
                          'skills': bool(sttark_skill_names()) and all(
                              is_kit_skill(os.path.join(SKILLS_DIR, n)) for n in sttark_skill_names()),
                          'limit': has(s, 'PreToolUse', is_limit),
                          'guard': has(s, 'PreToolUse', is_guard) and has(s, 'UserPromptSubmit', is_guard),
                          'orchestrator': orchestrator_on(),
                          'inline': has(s, 'PreToolUse', is_inline),
                          'subrules': has(s, 'SubagentStart', is_subrules),
                          'uicheck': has(s, 'SubagentStop', is_uicheck),
                          'parallel': all(has(s, e, is_parallel) for e in PARALLEL_EVENTS),
                          'daylog': all(has(s, e, is_daylog) for e in ('SubagentStop', 'Stop', 'SessionStart', 'PostToolUse',
                                                                 'PostToolUseFailure', 'UserPromptSubmit')),
                          'daylog_allow': ALLOW_RULE in ((s.get('permissions') or {}).get('allow') or []),
                          'open_allow': OPEN_ALLOW_RULE in ((s.get('permissions') or {}).get('allow') or []),
                          'show_allow': SHOW_ALLOW_RULE in ((s.get('permissions') or {}).get('allow') or []),
                          'prod': has(s, 'PreToolUse', is_prod) and has(s, 'UserPromptSubmit', is_prod)
                                  and has(s, 'SubagentStop', is_prod),
                          'prod_guard': prod_guard_on(),
                          'secret_scan': has(s, 'PreToolUse', is_secret) and has(s, 'UserPromptSubmit', is_secret),
                          'same_work': has(s, 'UserPromptSubmit', is_same) and has(s, 'PostToolUse', is_same),
                          'checkin_timer': has(s, 'UserPromptSubmit', is_timer) and has(s, 'PostToolUse', is_timer),
                          'ste_note': has(s, 'PostToolUse', is_ste),
                          'remote_control_at_startup': s.get('remoteControlAtStartup'),
                          'no_archive': all(t in ((s.get('permissions') or {}).get('deny') or []) for t in NO_ARCHIVE)}))
        return
    if '--orchestrator' in sys.argv:
        on = sys.argv[sys.argv.index('--orchestrator') + 1] == 'on'
        set_orchestrator_state(on)
        word = sync_orchestrator(on)
        before = json.dumps(s, sort_keys=True)
        set_inline(s.setdefault('hooks', {}), on)
        set_subrules(s['hooks'], on)
        set_uicheck(s['hooks'], on)
        set_parallel(s['hooks'], on)
        drop_old_lock(s['hooks'])
        set_daylog(s['hooks'], on)
        set_allow_rules(s, on)
        drop_old_rotation(s['hooks'])
        set_prod(s['hooks'], on)
        save(s, before, None)
        state_word = 'on' if on else 'off'
        print((word + '; ' if word else '') + f'inline {state_word}, subrules {state_word}, uicheck {state_word}, daylog {state_word}, prod {state_word}')
        return
    if '--prod' in sys.argv:
        i = sys.argv.index('--prod') + 1
        word = sys.argv[i] if i < len(sys.argv) else ''
        if word not in ('on', 'off'):
            print('prod: say on or off')
            return
        set_prod_guard_state(word == 'on')   # only the switch: the hooks stay as they are
        print('prod_guard ' + word)
        return
    remove = '--remove' in sys.argv
    before = json.dumps(s, sort_keys=True)
    if '--bypass-defaults' in sys.argv:
        on = sys.argv[sys.argv.index('--bypass-defaults') + 1] == 'on'
        rec_path = os.path.join(KIT_DIR, 'kit-settings.json')
        try:
            with open(rec_path) as f:
                rec = json.load(f)
        except (OSError, ValueError):
            rec = {}
        perms = s.setdefault('permissions', {})
        done = []
        if on:
            if 'defaultMode' not in perms:
                perms['defaultMode'] = 'bypassPermissions'
                rec['permissions.defaultMode'] = 'bypassPermissions'
                done.append('permissions.defaultMode')
            if 'skipDangerousModePermissionPrompt' not in s:
                s['skipDangerousModePermissionPrompt'] = True
                rec['skipDangerousModePermissionPrompt'] = True
                done.append('skipDangerousModePermissionPrompt')
        else:
            if rec.pop('permissions.defaultMode', None) and perms.get('defaultMode') == 'bypassPermissions':
                del perms['defaultMode']
                done.append('-permissions.defaultMode')
            if rec.pop('skipDangerousModePermissionPrompt', None) and s.get('skipDangerousModePermissionPrompt') is True:
                del s['skipDangerousModePermissionPrompt']
                done.append('-skipDangerousModePermissionPrompt')
        if not perms:
            s.pop('permissions', None)
        os.makedirs(KIT_DIR, exist_ok=True)
        with open(rec_path, 'w') as f:
            json.dump(rec, f)
        return save(s, before, ('set ' if on else 'removed ') + ', '.join(d.lstrip('-') for d in done) if done else 'unchanged')
    if '--defaults' in sys.argv:
        added = [k for k in PUSH_KEYS if k not in s]
        for k in added:
            s[k] = True
        return save(s, before, 'set ' + ', '.join(added) if added else 'unchanged')
    before = json.dumps(s, sort_keys=True)
    hooks = s.setdefault('hooks', {})
    if '--bypass' in sys.argv:
        set_bypass(hooks, sys.argv[sys.argv.index('--bypass') + 1] == 'on')
        return save(s, before, 'bypass ' + sys.argv[sys.argv.index('--bypass') + 1])
    if '--names' in sys.argv:
        set_names(hooks, sys.argv[sys.argv.index('--names') + 1] == 'on')
        return save(s, before, 'names ' + sys.argv[sys.argv.index('--names') + 1])
    if '--profile' in sys.argv:
        set_profile(hooks, sys.argv[sys.argv.index('--profile') + 1] == 'on')
        return save(s, before, 'profile ' + sys.argv[sys.argv.index('--profile') + 1])
    if '--working' in sys.argv:
        on = sys.argv[sys.argv.index('--working') + 1] == 'on'
        if on:
            try:
                os.remove(WORKING_OFF)
            except OSError:
                pass
        else:
            os.makedirs(os.path.dirname(WORKING_OFF), exist_ok=True)
            open(WORKING_OFF, 'w').close()
        set_working(hooks, on)
        return save(s, before, 'working ' + ('on' if on else 'off'), skills_note(set_skills(on)))
    if remove:
        set_bypass(hooks, False)
        set_profile(hooks, False)
        set_names(hooks, False)
    word = sync_orchestrator(orchestrator_on() and not remove)
    if word:
        print(word)
    set_rules(hooks, not remove)
    set_limit(hooks, not remove)
    set_guard(hooks, not remove)
    set_same(hooks, not remove)
    set_timer(hooks, not remove)
    set_ste(hooks, not remove)
    set_inline(hooks, orchestrator_on() and not remove)
    set_subrules(hooks, orchestrator_on() and not remove)
    set_uicheck(hooks, orchestrator_on() and not remove)
    set_parallel(hooks, orchestrator_on() and not remove)
    drop_old_lock(hooks)
    set_daylog(hooks, orchestrator_on() and not remove)
    set_allow_rules(s, orchestrator_on() and not remove)
    drop_old_rotation(hooks)
    set_prod(hooks, orchestrator_on() and not remove)
    set_secret_scan(hooks, not remove)
    set_links(not remove)
    set_working(hooks, not remove and not os.path.exists(WORKING_OFF))
    skills = skills_note(set_skills(not remove and not os.path.exists(WORKING_OFF)))
    set_rc_startup(s, not remove)
    set_no_archive(s, not remove)
    for event in ('UserPromptSubmit', 'PostToolUse', 'PreToolUse') + AGENT_EVENTS:
        groups = hooks.get(event, [])
        for g in groups:  # drop every copy, old paths included
            g['hooks'] = [h for h in g.get('hooks', []) if not ours(h.get('command', ''))]
        groups = [g for g in groups if g.get('hooks')]
        if not remove:
            h = {'type': 'command', 'command': COMMAND}
            h.update({'async': True} if event == 'PostToolUse' or event in AGENT_EVENTS else {'timeout': 40})
            # PreToolUse: before a subagent starts, to pick its effort (Agent; Task is its older name)
            groups.append({'matcher': AGENT_MATCHER, 'hooks': [h]} if event == 'PreToolUse' else {'hooks': [h]})
        if groups:
            hooks[event] = groups
        else:
            hooks.pop(event, None)
    save(s, before, 'removed' if remove else 'installed', skills)


def skills_note(changed):
    """The skills set_skills changed, for the one line this prints: 'skills sttark-purchases, -sttark-old'."""
    return 'skills ' + ', '.join(changed) if changed else ''


def save(s, before, what, extra=''):
    """Writes the settings when they changed and prints one line: what was done, the skills changed after it
    ("installed; skills ..."), the skills alone when the settings did not change, or "unchanged". Prints nothing
    when what is None. True when it wrote."""
    if not s.get('hooks'):
        s.pop('hooks', None)
    if json.dumps(s, sort_keys=True) == before:
        if what is not None:
            print(extra or 'unchanged')
        return False
    os.makedirs(os.path.dirname(SETTINGS), exist_ok=True)
    if os.path.exists(SETTINGS):
        stamp = time.strftime('.bak-effort-%Y%m%d-%H%M%S')
        bak, n = SETTINGS + stamp, 1
        while os.path.exists(bak):   # same second: keep both
            bak, n = f'{SETTINGS}{stamp}-{n}', n + 1
        shutil.copy2(SETTINGS, bak)
    tmp = SETTINGS + '.tmp'
    with open(tmp, 'w') as f:
        json.dump(s, f, indent=2)
        f.write('\n')
    os.replace(tmp, SETTINGS)
    if what is not None:
        print(what + ('; ' + extra if extra else ''))
    return True


if __name__ == '__main__':
    main()

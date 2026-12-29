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
out only the ones with the Kit's mark (set_skills), and adds the skill trigger hook (skill-trigger-hook.py: a
PreToolUse entry that loads a skill at the call that starts its work and runs the memory guard, and a SessionStart
entry for a compact).
The usage limit hook (limit-hook.py) also goes in with the effort hook, with a second PreToolUse and
UserPromptSubmit entry (--hold, 8-day limit) for sessions that hold at their own percentage, and the claude-limit-wait and
claude-limit-mode links in ~/.local/bin; the menu's "Use credits at the usage limit" switch and each
session's own setting are settings it reads, not hook changes.
The browser guard (browser-guard.py) also goes in with the effort hook, always: a PreToolUse entry for Bash and the
Claude in Chrome and Control Chrome tools, and a UserPromptSubmit entry for the person's opt-in. It reads the
"Claude window in Chrome" switch itself on each call, since a session keeps the hooks it started with.
The secret scan is a git pre-push hook (git-pre-push.py), always on, with no switch (set_git_hooks): it sets git's
global core.hooksPath to the git-hooks folder beside this one when no global hooksPath is set, and --remove unsets it
only when it is ours (--status calls it "secret_scan"). Its old Claude hook entries are taken out.
The same work check (same-work.py) also goes in with the effort hook, always: a UserPromptSubmit entry (it looks only
at a session's first prompt) and a PostToolUse entry for AskUserQuestion (the answer to its question). It reads the
"One session for the same work" switch itself on each call, for the same reason.
The lead's builder status (builder.py --prompt-hook) goes in with the Sttark working rules, under their switch, as the
sttark-lead-and-builder skill does: a UserPromptSubmit entry that adds the real state of each builder a session leads
(claude-builder --status) to its prompts, and nothing in any other session.
The question card hook (cards.py --before) also goes in with the effort hook, always: a PreToolUse entry for
AskUserQuestion and ExitPlanMode, so no card opens while the Kit gives the session news.
The check-in timer hook (checkin-timer.py) also goes in with the effort hook, always: a PostToolUse entry for Agent,
Bash, CronCreate and CronDelete (it asks the session to set its own check-in timer when its work goes to the
background, and records the timer), and a UserPromptSubmit entry (what runs, when the timer's check-in comes). It reads
the "Check-ins in the session" switch itself on each call, for the same reason.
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
--cross-session on sets crossSessionInbound to accept (the "Messages from other sessions" switch), so Claude Code
delivers a message that another session or the sessions API sends to a session in Bypass permissions, instead of
holding it. It sets the key only when it is missing and the Kit did not set it before (a key the person takes out
stays out), and records it in kit-settings.json; --cross-session off takes it out only when the Kit set it and it
still says accept. A "hold" the person set is never changed.
--model <id>|off sets or takes out "model", the model of new Claude Code sessions (session-model.py decides which and
calls set_model(); the "Model for new sessions" setting). It records the value in kit-settings.json, so a value that the
Kit did not write is the person's own and stays, and --remove takes out only the Kit's.
On install it also puts the tools a session could archive a session with in permissions.deny (set_no_archive):
only the person archives a session, by hand in the Claude app.
--status prints which are on. Other settings and hooks are left as they are, and a backup is saved
before any change.
"""
import json, os, shutil, subprocess, sys, time

SETTINGS = os.path.expanduser('~/.claude/settings.json')
KIT_DIR = os.environ.get('STTARK_KIT_DIR') or os.path.expanduser('~/Library/Application Support/SttarkClaudeKit')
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


TRIGGER = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'skill-trigger-hook.py')
TRIGGER_MATCHER = ('Bash|Agent|Task|Edit|Write|NotebookEdit'
                   '|mcp__.*__(gmail_create_draft|create_draft|send_message|reply|forward'
                   '|gchat_send_message|asana_add_comment)')  # skill-trigger-hook.py's TRIGGER_MATCHER


def is_trigger(cmd):
    return 'skill-trigger-hook.py' in cmd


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
            if os.path.isfile(os.path.join(src, 'SKILL.md')):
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
    is on, and the STE check when a reply ends. And the skill trigger hook (skill-trigger-hook.py): before an Agent
    start, a file edit in a git work tree, some Bash calls and the tools that send or draft a message, it loads the
    Sttark skill for that work (a deny the first time, with the skill as the reason) and runs the memory guard; after a compact (SessionStart, matcher compact) it clears the session's record."""
    for event in ('UserPromptSubmit', 'Stop', 'PreToolUse', 'SessionStart'):
        groups = hooks.get(event, [])
        for g in groups:
            g['hooks'] = [h for h in g.get('hooks', []) if not is_working(h.get('command', ''))
                          and not is_trigger(h.get('command', ''))]
        groups = [g for g in groups if g.get('hooks')]
        if on and event == 'PreToolUse':
            groups.append({'matcher': TRIGGER_MATCHER,
                           'hooks': [{'type': 'command', 'command': f'"{TRIGGER}"', 'timeout': 10}]})
        if on and event == 'SessionStart':
            groups.append({'matcher': 'compact',
                           'hooks': [{'type': 'command', 'command': f'"{TRIGGER}"', 'timeout': 10}]})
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
BUILDER = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'builder.py')
KIT_UPDATE = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'kit-update.py')
# commands in ~/.local/bin, next to claude, and the script each points at
LINKS = {'claude-limit-wait': LIMIT, 'claude-limit-mode': LIMIT, 'claude-notify': NOTIFY, 'claude-wait': WAIT,
         'claude-migrate': MIGRATE, 'claude-mail': MAIL, 'claude-effort-range': HOOK,
         'claude-builder': BUILDER, 'claude-send': BUILDER, 'claude-kit-update': KIT_UPDATE}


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


GIT_HOOKS = os.path.join(KIT_DIR, 'git-hooks')
# Each hook git runs from core.hooksPath gets git-forward.sh, which runs the repo's own hook, but reference-transaction
# and post-index-change (they run on each change) and push-to-checkout and proc-receive (one there changes what git does).
GIT_FORWARD = ('applypatch-msg pre-applypatch post-applypatch pre-commit pre-merge-commit prepare-commit-msg commit-msg '
               'post-commit pre-rebase post-checkout post-merge post-rewrite pre-auto-gc sendemail-validate pre-receive '
               'update post-receive post-update p4-changelist p4-prepare-changelist p4-post-changelist p4-pre-submit').split()


def git_hooks_path():
    """(git's global core.hooksPath, True when it is ours), or None when git cannot be asked."""
    try:
        r = subprocess.run(['git', 'config', '--global', '--get', 'core.hooksPath'], capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return None
    now = r.stdout.strip()
    return now, bool(now) and os.path.realpath(os.path.expanduser(now)) == os.path.realpath(GIT_HOOKS)


def set_git_hooks(on):
    """The secret scan: git-pre-push.py as every repo's pre-push hook, through git's global core.hooksPath. Set only when
    no global hooksPath is set; another one is left as it is. Off unsets it only when it is ours. Returns a note. A
    failure here never stops the Claude hooks from going in."""
    here = os.path.dirname(os.path.abspath(__file__))
    git = ['git', 'config', '--global']
    try:
        for old in ('secret-scan.py', 'shell_commands.py'):   # the Claude hook it replaced
            if os.path.exists(os.path.join(here, old)):
                os.remove(os.path.join(here, old))
        got = git_hooks_path()
        if got is None:
            return ''
        now, ours = got
        if not on:
            if ours:
                subprocess.run(git + ['--unset', 'core.hooksPath'], capture_output=True, timeout=10)
            return 'git hooksPath unset' if ours else ''
        os.makedirs(GIT_HOOKS, exist_ok=True)
        links = {n: os.path.join(here, 'git-forward.sh') for n in GIT_FORWARD}
        links['pre-push'] = os.path.join(here, 'git-pre-push.py')
        for name, target in links.items():
            p = os.path.join(GIT_HOOKS, name)
            if not (os.path.islink(p) and os.readlink(p) == target):
                if os.path.lexists(p):
                    os.remove(p)
                os.symlink(target, p)
        if not now:
            subprocess.run(git + ['core.hooksPath', GIT_HOOKS], capture_output=True, timeout=10)
            return 'git hooksPath set'
        return '' if ours else 'git hooksPath is %s, not the Kit\'s: left as it is, so pushes are not scanned' % now
    except (OSError, subprocess.SubprocessError) as e:
        return 'git hooks: %s' % type(e).__name__


def drop_secret_hook(hooks):
    """Takes out the secret scan's old Claude hook entries: PreToolUse (matcher ^(Bash|mcp__.*)$) and UserPromptSubmit."""
    for event in ('PreToolUse', 'UserPromptSubmit'):
        groups = hooks.get(event, [])
        for g in groups:
            g['hooks'] = [h for h in g.get('hooks', []) if 'secret-scan.py' not in h.get('command', '')]
        groups = [g for g in groups if g.get('hooks')]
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


CARDS = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'cards.py')


def is_cards(cmd):
    return 'cards.py' in cmd


def set_cards(hooks, on):
    """One live question card: before a card shows, it waits while the Kit gives the session news, and the session reads
    news that it has not read yet first (cards.py before())."""
    groups = hooks.get('PreToolUse', [])
    for g in groups:
        g['hooks'] = [h for h in g.get('hooks', []) if not is_cards(h.get('command', ''))]
    groups = [g for g in groups if g.get('hooks')]
    if on:
        groups.append({'matcher': 'AskUserQuestion|ExitPlanMode',
                       'hooks': [{'type': 'command', 'command': f'"{CARDS}" --before', 'timeout': 60}]})
    if groups:
        hooks['PreToolUse'] = groups
    else:
        hooks.pop('PreToolUse', None)


LEAD = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'builder.py')


def is_lead(cmd):
    return 'builder.py' in cmd and '--prompt-hook' in cmd


def set_lead(hooks, on):
    """The lead's builder status: on every message, the real state of each builder that the session leads (builder.py
    --prompt-hook; it adds nothing in a session that leads no builder)."""
    groups = hooks.get('UserPromptSubmit', [])
    for g in groups:
        g['hooks'] = [h for h in g.get('hooks', []) if not is_lead(h.get('command', ''))]
    groups = [g for g in groups if g.get('hooks')]
    if on:
        groups.append({'hooks': [{'type': 'command', 'command': f'"{LEAD}" --prompt-hook', 'timeout': 10}]})
    if groups:
        hooks['UserPromptSubmit'] = groups
    else:
        hooks.pop('UserPromptSubmit', None)


def set_links(on):
    """claude-limit-wait and claude-limit-mode (links to limit-hook.py), claude-notify (notify.py), claude-wait (wait.py),
    claude-migrate (migrate.py), claude-mail (mail.py), claude-effort-range (effort-hook.py), claude-builder and
    claude-send (builder.py), and claude-kit-update (kit-update.py) in ~/.local/bin, next to claude. Removed on --remove, only when they point at this kit's copy."""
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


def kit_record():
    """kit-settings.json: the values that the Kit set in Claude Code's settings."""
    try:
        with open(os.path.join(KIT_DIR, 'kit-settings.json')) as f:
            rec = json.load(f)
        return rec if isinstance(rec, dict) else {}
    except (OSError, ValueError):
        return {}


def keep_record(rec):
    os.makedirs(KIT_DIR, exist_ok=True)
    path = os.path.join(KIT_DIR, 'kit-settings.json')
    with open(path + '.tmp', 'w') as f:
        json.dump(rec, f)
    os.replace(path + '.tmp', path)


def read_model(raw, rec):
    """(settings, value, whose) of the settings file's text `raw`. whose: 'kit' (the value the Kit wrote), 'person'
    (another value), 'none' (no value, and the Kit set none), 'gone' (the Kit's value was taken out) or 'damaged' (not
    a JSON object, so nobody writes to it)."""
    try:
        s = json.loads(raw) if raw is not None else {}
    except ValueError:
        s = None
    if not isinstance(s, dict):
        return None, None, 'damaged'
    kits = [rec[k] for k in ('model', 'model_was') if rec.get(k)]
    if 'model' in s:
        return s, s['model'], 'kit' if s['model'] in kits else 'person'
    return s, None, 'gone' if kits else 'none'


def raw_settings():
    try:
        with open(SETTINGS, 'rb') as f:
            return f.read()
    except FileNotFoundError:
        return None


def model_now():
    """(value, whose) of "model" in Claude Code's settings now (read_model())."""
    return read_model(raw_settings(), kit_record())[1:]


def set_model(value, force=False):
    """Writes `value` as "model" in Claude Code's settings, or takes the Kit's value out (None). A value that the Kit
    did not write stays, and a key that the person took out stays out, unless `force` (the person picked a model in the
    Kit's window; None never takes out the person's value). Every other key stays, in its order. When Claude Code
    writes the file at the same time, it reads it again. Returns 'set', 'removed', 'unchanged', 'person', 'gone',
    'damaged' or 'busy'."""
    for _ in range(5):
        raw, rec = raw_settings(), kit_record()
        s, now, whose = read_model(raw, rec)
        if whose == 'damaged' or (whose in ('person', 'gone') and not (force and value)):
            if whose == 'gone' and not value:
                keep_record({k: v for k, v in rec.items() if k not in ('model', 'model_was')})
            return whose
        if not value and whose == 'none':
            return 'unchanged'
        done = {k: v for k, v in rec.items() if k not in ('model', 'model_was')}
        if value:
            done['model'] = value
        if now == value:
            keep_record(done)
            return 'unchanged'
        if value:
            s['model'] = value
        else:
            s.pop('model')
        if raw_settings() != raw:
            continue
        # both values are the Kit's until the write is done, so a stop between the two writes leaves no value that
        # looks like the person's
        if value:
            keep_record(dict(done, **({'model_was': now} if whose == 'kit' else {})))
        put(s)
        keep_record(done)
        return 'set' if value else 'removed'
    return 'busy'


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
                          'skill_trigger': has(s, 'PreToolUse', is_trigger) and has(s, 'SessionStart', is_trigger),
                          'skills': bool(os.path.isdir(SKILLS_SRC) and os.listdir(SKILLS_SRC)) and all(
                              is_kit_skill(os.path.join(SKILLS_DIR, n)) for n in os.listdir(SKILLS_SRC)
                              if os.path.isfile(os.path.join(SKILLS_SRC, n, 'SKILL.md'))),
                          'limit': has(s, 'PreToolUse', is_limit),
                          'guard': has(s, 'PreToolUse', is_guard) and has(s, 'UserPromptSubmit', is_guard),
                          'secret_scan': (git_hooks_path() or ('', False))[1],
                          'same_work': has(s, 'UserPromptSubmit', is_same) and has(s, 'PostToolUse', is_same),
                          'checkin_timer': has(s, 'UserPromptSubmit', is_timer) and has(s, 'PostToolUse', is_timer),
                          'cards': has(s, 'PreToolUse', is_cards),
                          'lead_status': has(s, 'UserPromptSubmit', is_lead),
                          'remote_control_at_startup': s.get('remoteControlAtStartup'),
                          'no_archive': all(t in ((s.get('permissions') or {}).get('deny') or []) for t in NO_ARCHIVE)}))
        return
    remove = '--remove' in sys.argv
    if '--model' in sys.argv:
        value = sys.argv[sys.argv.index('--model') + 1]
        print(set_model(None if value == 'off' else value))
        return
    if remove and set_model(None) == 'removed':
        s = load()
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
    if '--cross-session' in sys.argv:
        on = sys.argv[sys.argv.index('--cross-session') + 1] == 'on'
        rec_path = os.path.join(KIT_DIR, 'kit-settings.json')
        try:
            with open(rec_path) as f:
                rec = json.load(f)
        except (OSError, ValueError):
            rec = {}
        what = 'unchanged'
        if on:
            if 'crossSessionInbound' not in s and 'crossSessionInbound' not in rec:
                s['crossSessionInbound'] = rec['crossSessionInbound'] = 'accept'
                what = 'set crossSessionInbound'
        elif rec.pop('crossSessionInbound', None) and s.get('crossSessionInbound') == 'accept':
            del s['crossSessionInbound']
            what = 'removed crossSessionInbound'
        os.makedirs(KIT_DIR, exist_ok=True)
        with open(rec_path, 'w') as f:
            json.dump(rec, f)
        return save(s, before, what)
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
        set_lead(hooks, on)
        return save(s, before, 'working ' + ('on' if on else 'off'), skills_note(set_skills(on)))
    if remove:
        set_bypass(hooks, False)
        set_profile(hooks, False)
        set_names(hooks, False)
    set_rules(hooks, not remove)
    set_limit(hooks, not remove)
    set_guard(hooks, not remove)
    drop_secret_hook(hooks)
    git_note = set_git_hooks(not remove)
    set_same(hooks, not remove)
    set_timer(hooks, not remove)
    set_cards(hooks, not remove)
    set_lead(hooks, not remove and not os.path.exists(WORKING_OFF))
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
    save(s, before, 'removed' if remove else 'installed', '; '.join(x for x in (skills, git_note) if x))


def skills_note(changed):
    """The skills set_skills changed, for the one line this prints: 'skills sttark-purchases, -sttark-old'."""
    return 'skills ' + ', '.join(changed) if changed else ''


def save(s, before, what, extra=''):
    """Writes the settings when they changed and prints one line: what was done, the skills changed after it
    ("installed; skills ..."), the skills alone when the settings did not change, or "unchanged"."""
    if not s.get('hooks'):
        s.pop('hooks', None)
    if json.dumps(s, sort_keys=True) == before:
        print(extra or 'unchanged')
        return
    put(s)
    print(what + ('; ' + extra if extra else ''))


def put(s):
    """Writes the settings in one step, after a backup: a whole new file with the old one's permissions, moved into its
    place. A settings.json that is a link stays a link."""
    os.makedirs(os.path.dirname(SETTINGS), exist_ok=True)
    path = os.path.realpath(SETTINGS)
    tmp = path + '.tmp'
    with open(tmp, 'w') as f:
        json.dump(s, f, indent=2)
        f.write('\n')
    if os.path.exists(path):
        shutil.copy2(path, SETTINGS + time.strftime('.bak-effort-%Y%m%d-%H%M%S'))
        shutil.copymode(path, tmp)
    os.replace(tmp, path)


if __name__ == '__main__':
    main()

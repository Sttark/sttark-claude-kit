"""Test install-hooks.py on copies only: a temp HOME with its own ~/.claude/settings.json, and a temp kit folder
(the parent of a copy of Resources/hooks). No model calls, no Chrome.

The Orchestrator's browser lock (browser-lock.py) is gone: the browser guard gives each agent its own Claude
window. A settings.json that still has a lock entry, at any path, loses it on a plain install, with
--orchestrator on and off, and with --remove. The browser guard (browser-guard.py) stays installed, and other
hooks are left alone.
Run: /usr/bin/python3 tools/install-hooks-test.py"""
import json, os, shutil, subprocess, sys, tempfile

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HOOKS = os.path.join(REPO, 'Resources', 'hooks')
passed, failed = [], []


def check(name, ok, detail=''):
    (passed if ok else failed).append(name)
    print(('PASS  ' if ok else 'FAIL  ') + name + ('' if ok or detail == '' else '\n        ' + str(detail)[:700]))


tmp = tempfile.mkdtemp(prefix='install-hooks-test-')
home = os.path.join(tmp, 'home')
ikit = os.path.join(tmp, 'ikit')
os.makedirs(os.path.join(home, '.claude'))
shutil.copytree(HOOKS, os.path.join(ikit, 'hooks'), ignore=shutil.ignore_patterns('__pycache__'))
SET = os.path.join(home, '.claude', 'settings.json')
IENV = dict(os.environ, HOME=home)
for k in ('STTARK_KIT_DIR', 'STTARK_KIT_LOG'):
    IENV.pop(k, None)

LIVE = '"/Users/someone/Library/Application Support/SttarkClaudeKit/hooks/browser-lock.py"'
OTHER_PATH = '/opt/old-kit/hooks/browser-lock.py'


def old_lock(settings):
    """Puts the old lock entries in, as the orchestrator build wrote them, plus one at another path that shares a
    group with someone's own hook."""
    hooks = settings.setdefault('hooks', {})
    hooks.setdefault('PreToolUse', []).append(
        {'matcher': '^(Bash|Agent|Task|mcp__claude-in-chrome__.*)$',
         'hooks': [{'type': 'command', 'command': LIVE, 'timeout': 60}]})
    hooks.setdefault('SubagentStop', []).append({'hooks': [{'type': 'command', 'command': LIVE, 'timeout': 10}]})
    hooks['SubagentStop'].append({'hooks': [{'type': 'command', 'command': 'own-stop.sh'},
                                            {'type': 'command', 'command': OTHER_PATH, 'timeout': 10}]})
    return settings


def seed():
    try:
        s = json.load(open(SET))
    except (OSError, ValueError):
        s = {}
    json.dump(old_lock(s), open(SET, 'w'), indent=2)


def install(*args):
    return subprocess.run([sys.executable, os.path.join(ikit, 'hooks', 'install-hooks.py')] + list(args),
                          capture_output=True, text=True, env=IENV).stdout.strip()


def text():
    return open(SET).read()


def lock_gone():
    return 'browser-lock.py' not in text()


def guard_in():
    s = json.load(open(SET))
    return any('browser-guard.py' in h.get('command', '')
               for g in s.get('hooks', {}).get('PreToolUse', []) for h in g.get('hooks', []))


def own_kept():
    s = json.load(open(SET))
    return (any(h.get('command') == 'own-hook.sh' for g in s['hooks'].get('PreToolUse', []) for h in g['hooks'])
            and any(h.get('command') == 'own-stop.sh' for g in s['hooks'].get('SubagentStop', []) for h in g['hooks']))


check('the lock hook file is gone from Resources/hooks', not os.path.exists(os.path.join(HOOKS, 'browser-lock.py')))

# a plain install (the app's launch run), switch off
json.dump({'model': 'x', 'hooks': {'PreToolUse': [{'matcher': 'Edit', 'hooks': [{'type': 'command',
                                                                                 'command': 'own-hook.sh'}]}]}},
          open(SET, 'w'))
seed()
check('seeded: settings have the old lock entries', text().count('browser-lock.py') == 3)
install()
check('plain install, switch off: old lock entries removed (any path)', lock_gone())
check('plain install, switch off: browser guard installed', guard_in())
check('plain install, switch off: own hooks and settings kept',
      own_kept() and json.load(open(SET)).get('model') == 'x')
check('plain install: no empty hook groups left',
      all(g.get('hooks') for gs in json.load(open(SET))['hooks'].values() for g in gs))

# --orchestrator on
seed()
out = install('--orchestrator', 'on')
check('--orchestrator on: old lock entries removed (any path)', lock_gone())
check('--orchestrator on: browser guard still installed', guard_in())
check('--orchestrator on: own hooks kept', own_kept())
check('--orchestrator on: output has no browser word',
      'browser' not in out and out.endswith('inline on, subrules on, uicheck on, daylog on, prod on'))
status = json.loads(install('--status'))
check('--status: no browser key', 'browser' not in status)
check('--status: browser guard on', status.get('guard') is True)

# a plain install with the switch on (the launch run brings the hooks in line with it)
seed()
install()
check('plain install, switch on: old lock entries removed', lock_gone())
check('plain install, switch on: browser guard installed', guard_in())
check('plain install, switch on: launch run again is unchanged', install() == 'unchanged')

# --orchestrator off
seed()
out = install('--orchestrator', 'off')
check('--orchestrator off: old lock entries removed', lock_gone())
check('--orchestrator off: output has no browser word', 'browser' not in out)
check('--orchestrator off: browser guard still installed', guard_in())

# the saver of the files made for the person: a second daylog PostToolUse entry
def made_entries():
    return [g for g in json.load(open(SET)).get('hooks', {}).get('PostToolUse', [])
            if any('daylog.py' in h.get('command', '') for h in g.get('hooks', [])) and 'SendUserFile' in g.get('matcher', '')]


install('--orchestrator', 'on')
me = made_entries()
check('--orchestrator on: one daylog PostToolUse entry for SendUserFile, the artifact publish tools, Bash and Write',
      len(me) == 1 and all(w in me[0]['matcher'] for w in ('SendUserFile', 'mcp__claude-artifacts__publish_', 'mcp__claude-artifacts__create_from_type', 'mcp__claude-artifacts__copy_file', 'Bash', 'Write'))
      and me[0]['hooks'][0]['command'].endswith('daylog.py" --hook'), me)
install()
check('a plain install keeps one such entry, and the run is unchanged', len(made_entries()) == 1 and install() == 'unchanged')
install('--orchestrator', 'off')
check('--orchestrator off: that entry is gone', made_entries() == [])
install('--orchestrator', 'on')
install('--remove')
check('--remove: that entry is gone', made_entries() == [])

# --remove
seed()
install('--remove')
check('--remove: old lock entries removed', lock_gone())
check('--remove: own hooks kept', own_kept())

# The permission rules for the three commands, claude-daylog, claude-open and claude-show: added with the switch
# on, only when missing; taken out with the switch off and with --remove (uninstall.sh runs it), only if the kit added
# them, so a rule the person had stays.
DAYLOG_RULE, OPEN_RULE, SHOW_RULE = 'Bash(claude-daylog:*)', 'Bash(claude-open:*)', 'Bash(claude-show:*)'


def raw():
    return json.load(open(SET))


def put(settings):
    json.dump(settings, open(SET, 'w'), indent=2)


def rules():
    """permissions.allow, or None when there is none."""
    return (raw().get('permissions') or {}).get('allow')


s = raw()
s.pop('permissions', None)
put(s)
install('--remove')
check('allow rules: none before the switch is on', not rules())
install('--orchestrator', 'on')
check('--orchestrator on: the kit adds Bash(claude-open:*) and Bash(claude-show:*) next to the rule for claude-daylog', rules() == [DAYLOG_RULE, OPEN_RULE, SHOW_RULE], rules())
install()
install('--orchestrator', 'on')
check('...once: not again on a launch run or a second on', rules() == [DAYLOG_RULE, OPEN_RULE, SHOW_RULE], rules())
check('--status: open_allow and show_allow are true', json.loads(install('--status')).get('open_allow') is True and json.loads(install('--status')).get('show_allow') is True)
install('--orchestrator', 'off')
check('--orchestrator off: all the rules go, and the allow list the kit made goes too',
      rules() is None and json.loads(install('--status')).get('open_allow') is False and json.loads(install('--status')).get('show_allow') is False, rules())
s = raw()
s['permissions'] = {'allow': ['Bash(git status:*)'], 'deny': ['Bash(rm:*)']}
put(s)
install('--orchestrator', 'on')
check('own rules are kept, the three kit rules come after them', rules() == ['Bash(git status:*)', DAYLOG_RULE, OPEN_RULE, SHOW_RULE], rules())
install('--orchestrator', 'off')
check('off takes out only the kit rules', rules() == ['Bash(git status:*)'], rules())
install('--orchestrator', 'on')
install('--remove')
check('--remove takes out only the kit rules too (uninstall.sh runs it)', rules() == ['Bash(git status:*)'], rules())
check('...and the person\'s deny rule is untouched', 'Bash(rm:*)' in raw()['permissions']['deny'])
s = raw()
s['permissions'] = {'allow': [OPEN_RULE, SHOW_RULE, 'Bash(git status:*)']}
put(s)
for args in (('--orchestrator', 'on'), (), ('--orchestrator', 'off'), (), ('--remove',), ()):
    install(*args)
check('the person\'s own copy of the open and show rules stays through on, a launch, off and --remove', rules() == [OPEN_RULE, SHOW_RULE, 'Bash(git status:*)'], rules())
s = raw()
s['permissions'] = {'allow': [DAYLOG_RULE]}
put(s)
json.dump({'rule_added': True, 'permissions_created': True, 'allow_created': True}, open(os.path.join(ikit, 'daylog-allow-created.json'), 'w'))
install('--orchestrator', 'on')
check('a record made before the open and show rules: the next run adds them', rules() == [DAYLOG_RULE, OPEN_RULE, SHOW_RULE], rules())
install('--orchestrator', 'off')
check('...and off takes out all the rules, and the allow list the old record says the kit made', rules() is None, rules())

# The What's new STE hook (ste-hook.py): in with the Kit's other hooks, always (no switch), as a PostToolUse entry for Write, Edit
# and MultiEdit, in the foreground (its answer goes to the session). Only --remove takes it out.
STE_HOOK = os.path.join(ikit, 'hooks', 'ste-hook.py')


def ste_hooks():
    """[(group, hook)] of the entries that run ste-hook.py, at any path."""
    return [(g, h) for g in raw().get('hooks', {}).get('PostToolUse', []) for h in g.get('hooks', [])
            if 'ste-hook.py' in h.get('command', '')]


def own_post_kept():
    return any(h.get('command') == 'own-post.sh' and g.get('matcher') == 'Bash'
               for g in raw().get('hooks', {}).get('PostToolUse', []) for h in g.get('hooks', []))


put({'hooks': {'PostToolUse': [{'matcher': 'Bash', 'hooks': [{'type': 'command', 'command': 'own-post.sh'}]}]}})
check('STE hook: the file is in Resources/hooks and can run', os.access(STE_HOOK, os.X_OK))
install()
found = ste_hooks()
check('STE hook: a plain install adds one PostToolUse entry', len(found) == 1, found)
g, hk = found[0] if found else ({}, {})
check('STE hook: the matcher is Write|Edit|MultiEdit', g.get('matcher') == 'Write|Edit|MultiEdit', g)
check('STE hook: the command is the installed file, with a 40-second limit, in the foreground',
      hk.get('type') == 'command' and hk.get('command') == '"%s"' % STE_HOOK and hk.get('timeout') == 40 and 'async' not in hk, hk)
check('STE hook: the person\'s own PostToolUse hook is kept', own_post_kept())
check('STE hook: --status says ste_note is on', json.loads(install('--status')).get('ste_note') is True)
check('STE hook: a launch run again is unchanged', install() == 'unchanged')
install('--orchestrator', 'on')
check('STE hook: --orchestrator on leaves it as it is (one entry)', len(ste_hooks()) == 1)
install('--orchestrator', 'off')
check('STE hook: --orchestrator off leaves it as it is (one entry)', len(ste_hooks()) == 1)
s = raw()
s['hooks']['PostToolUse'].append({'matcher': 'Write', 'hooks': [{'type': 'command', 'command': '"/opt/old-kit/hooks/ste-hook.py"'}]})
put(s)
install()
found = ste_hooks()
check('STE hook: an entry at another path is replaced, not added to',
      len(found) == 1 and found[0][1]['command'] == '"%s"' % STE_HOOK and found[0][0]['matcher'] == 'Write|Edit|MultiEdit', found)
install('--remove')
check('STE hook: --remove takes it out', not ste_hooks() and 'ste-hook.py' not in text())
check('STE hook: --remove leaves the person\'s own hook', own_post_kept())
check('STE hook: --status says ste_note is off after --remove', json.loads(install('--status')).get('ste_note') is False)
check('STE hook: no empty hook groups left', all(g.get('hooks') for gs in raw()['hooks'].values() for g in gs))

# The Orchestrator switch is off until the person turns it on, and an update keeps the person's own value.
# A Mac that never had the switch has no "orchestrator" key in state.json (or no state.json at all); the install that
# every launch and update runs must not turn it on, and must put in none of the orchestrator's hooks or agents.
STATE = os.path.join(ikit, 'state.json')
ORCH_HOOKS = ('inline', 'subrules', 'uicheck', 'parallel', 'daylog', 'prod')
AGENTS_DIR = os.path.join(home, '.claude', 'agents')
for kind in ('agents', 'skills'):   # the app copies these beside hooks/ at launch
    shutil.copytree(os.path.join(REPO, 'Resources', kind), os.path.join(ikit, kind), dirs_exist_ok=True)


def status():
    return json.loads(install('--status'))


def orch_hooks_on():
    st = status()
    return [k for k in ORCH_HOOKS if st.get(k)]


def state_value():
    try:
        return json.load(open(STATE)).get('orchestrator')
    except (OSError, ValueError):
        return 'unreadable'


def agents_made():
    return sorted(os.listdir(AGENTS_DIR)) if os.path.isdir(AGENTS_DIR) else []


install('--remove')
for label, content in (('no state.json', None), ('a state.json with no orchestrator key', {'checkins': True})):
    try:
        os.remove(STATE)
    except OSError:
        pass
    if content is not None:
        json.dump(content, open(STATE, 'w'))
    install()
    check('default off (%s): --status says orchestrator is off' % label, status().get('orchestrator') is False, status())
    check('default off (%s): none of the orchestrator hooks is installed' % label, orch_hooks_on() == [], orch_hooks_on())
    check('default off (%s): the install does not write the switch on' % label, state_value() is not True, state_value())
    check('default off (%s): no orchestrator agent in ~/.claude/agents' % label, agents_made() == [], agents_made())
    check('default off (%s): a second install is unchanged' % label, install() == 'unchanged')

# The person turns it on: an update (a plain install), a reinstall (--remove, then a plain install) and a Kit that
# starts again all keep that value, and the orchestrator's hooks come back with it.
install('--orchestrator', 'on')
check('stored on: the switch is true in state.json', state_value() is True)
json.dump(dict(json.load(open(STATE)), checkins=True), open(STATE, 'w'))   # the app writes other keys into the same file
install()
check('stored on: stays on after an update (a plain install)', state_value() is True and status().get('orchestrator') is True, state_value())
check('stored on: its hooks and agents are installed after the update', orch_hooks_on() == list(ORCH_HOOKS) and agents_made() != [], (orch_hooks_on(), agents_made()))
install('--remove')
check('stored on: --remove takes the hooks out but keeps the switch value', state_value() is True and orch_hooks_on() == [], (state_value(), orch_hooks_on()))
install()
check('stored on: stays on after a reinstall, and the hooks come back',
      state_value() is True and status().get('orchestrator') is True and orch_hooks_on() == list(ORCH_HOOKS), (state_value(), orch_hooks_on()))
install('--orchestrator', 'off')
install()
check('stored off: stays off after an update', state_value() is False and orch_hooks_on() == [], (state_value(), orch_hooks_on()))

shutil.rmtree(tmp, ignore_errors=True)
print(f'\n{len(passed)} passed, {len(failed)} failed')
sys.exit(1 if failed else 0)

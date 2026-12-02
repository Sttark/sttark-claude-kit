"""Test the rotation hook (Resources/hooks/rotation-hook.py) on a temp kit folder, a temp log and fake transcripts.
No model calls. Run: /usr/bin/python3 tools/rotation-test.py"""
import json, os, subprocess, sys, tempfile

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HOOK = os.path.join(REPO, 'Resources', 'hooks', 'rotation-hook.py')
passed, failed = [], []


def check(name, ok):
    (passed if ok else failed).append(name)
    print(('PASS  ' if ok else 'FAIL  ') + name)


tmp = tempfile.mkdtemp(prefix='rotation-test-')
KIT = os.path.join(tmp, 'kit')
LOG = os.path.join(tmp, 'kit.log')
os.makedirs(KIT)
HOME = os.path.join(tmp, 'home')
os.makedirs(os.path.join(HOME, '.claude'))
ENV = dict(os.environ, STTARK_KIT_DIR=KIT, STTARK_KIT_LOG=LOG, HOME=HOME)
for k in ('STTARK_CONTEXT_WINDOW', 'ANTHROPIC_MODEL', 'CLAUDE_CONFIG_DIR', 'CLAUDE_CODE_AUTO_COMPACT_WINDOW',
          'CLAUDE_CODE_DISABLE_1M_CONTEXT'):
    ENV.pop(k, None)


def state(**kw):
    p = os.path.join(KIT, 'state.json')
    try:
        s = json.load(open(p))
    except (OSError, ValueError):
        s = {}
    s.update(kw)
    json.dump(s, open(p, 'w'))


def transcript(tokens, model='claude-sonnet-4-5', name='t.jsonl'):
    p = os.path.join(tmp, name)
    third = tokens // 3
    with open(p, 'w') as f:
        f.write(json.dumps({'type': 'user', 'message': {'content': 'hi'}}) + '\n')
        f.write(json.dumps({'type': 'assistant', 'message': {'model': model, 'usage': {
            'input_tokens': tokens - 2 * third, 'cache_read_input_tokens': third,
            'cache_creation_input_tokens': third}}}) + '\n')
        # a subagent's later message must not count
        f.write(json.dumps({'type': 'assistant', 'isSidechain': True, 'message': {'model': model, 'usage': {
            'input_tokens': 1}}}) + '\n')
    return p


def run(path, sid='s1', title='', env=None, **extra):
    data = dict(hook_event_name='UserPromptSubmit', session_id=sid, transcript_path=path, prompt='x', **extra)
    if title:
        data['session_title'] = title
    r = subprocess.run([sys.executable, HOOK], input=json.dumps(data), capture_output=True, text=True, env=env or ENV)
    if not r.stdout.strip():
        return None
    return json.loads(r.stdout)['hookSpecificOutput']['additionalContext']


state(orchestrator=False)
check('switch off: nothing even at 90%', run(transcript(180_000)) is None)

state(orchestrator=True)
check('50%: nothing', run(transcript(100_000), 'a') is None)
t = run(transcript(122_000), 'a')
check('61%: the 60 text', bool(t) and t.startswith('Rotation (Sttark orchestrator): context 61% used.')
      and 'claude-daylog open --repo <repo> --item' in t and '/clear' in t and 'do not start new work' not in t)
check('65%: not again', run(transcript(130_000), 'a') is None)
t = run(transcript(142_000), 'a')
check('71%: again', bool(t) and 'context 71% used' in t)
t = run(transcript(162_000), 'a')
check('81%: the now text', bool(t) and t.startswith('Rotation now (Sttark orchestrator): context 81% used.')
      and 'Do it at the first clean stopping point; do not start new work first.' in t)
check('85%: not again', run(transcript(170_000), 'a') is None)
check('another session starts fresh', bool(run(transcript(122_000), 'b')))

check('1M (4.6 [1m]) by name: 250k is 25%, nothing', run(transcript(250_000, 'claude-opus-4-6[1m]'), 'c') is None)
t = run(transcript(650_000, 'claude-opus-4-6[1m]'), 'c')
check('1M (4.6 [1m]) by name: 650k is 65%', bool(t) and 'context 65% used' in t)
t = run(transcript(650_000), 'd')
check('1M window from usage over 200k: 650k is 65%', bool(t) and 'context 65% used' in t)

# The transcript records the base model id (no [1m]); the 1M choice is read from the settings, the
# environment and the hook input instead.
SETTINGS = os.path.join(HOME, '.claude', 'settings.json')
proj = os.path.join(tmp, 'proj')
os.makedirs(os.path.join(proj, '.claude'))


def one_m(label, sid, env=None, cwd=None, **extra):
    extra = dict(extra, cwd=cwd or proj)
    check(label + ': 130k is 13%, nothing', run(transcript(130_000, 'claude-opus-4-6'), sid, env=env, **extra) is None)
    t = run(transcript(600_000, 'claude-opus-4-6'), sid, env=env, **extra)
    check(label + ': 600k is 60%', bool(t) and 'context 60% used' in t and t.startswith('Rotation (Sttark'))
    t = run(transcript(800_000, 'claude-opus-4-6'), sid, env=env, **extra)
    check(label + ': 800k is Rotation now', bool(t) and t.startswith('Rotation now') and 'context 80% used' in t)


check('200k session, no setting: 120k reminds', 'context 60% used' in (run(transcript(120_000, 'claude-opus-4-6'), 'p1') or ''))
json.dump({'model': 'opus[1m]'}, open(SETTINGS, 'w'))
one_m('user settings model opus[1m]', 'p2')
json.dump({'model': 'opus'}, open(SETTINGS, 'w'))
check('user settings model opus: 120k still reminds', 'context 60% used' in (run(transcript(120_000, 'claude-opus-4-6'), 'p3', cwd=proj) or ''))
os.remove(SETTINGS)
json.dump({'model': 'sonnet[1m]'}, open(os.path.join(proj, '.claude', 'settings.local.json'), 'w'))
one_m('project local settings model sonnet[1m]', 'p4')
os.remove(os.path.join(proj, '.claude', 'settings.local.json'))
one_m('ANTHROPIC_MODEL with [1m]', 'p5', env=dict(ENV, ANTHROPIC_MODEL='claude-opus-4-6[1m]'))
one_m('model field in the hook input', 'p6', model='claude-opus-4-6[1m]')
t = run(transcript(130_000, 'claude-opus-4-6'), 'p7', model='claude-opus-4-6')
check('hook input model without [1m]: 200k window', 'context 65% used' in (t or ''))
json.dump({'model': 'opus[1m]'}, open(SETTINGS, 'w'))
env = dict(ENV, STTARK_CONTEXT_WINDOW='200000')
t = run(transcript(130_000, 'claude-opus-4-6'), 'p8', env=env, cwd=proj)
check('env override beats a 1M setting', 'context 65% used' in (t or ''))
os.remove(SETTINGS)
# precedence: the first configured model wins; a 1M user setting does not beat a 200k choice above it
json.dump({'model': 'opus[1m]'}, open(SETTINGS, 'w'))
json.dump({'model': 'sonnet'}, open(os.path.join(proj, '.claude', 'settings.json'), 'w'))
t = run(transcript(150_000, 'claude-sonnet-4-5'), 'q1', cwd=proj)
check('user opus[1m] + project sonnet: 150k reminds', 'context 75% used' in (t or ''))
os.remove(os.path.join(proj, '.claude', 'settings.json'))
t = run(transcript(150_000, 'claude-sonnet-4-5'), 'q2', cwd=proj, env=dict(ENV, ANTHROPIC_MODEL='claude-sonnet-4-5'))
check('user opus[1m] + ANTHROPIC_MODEL sonnet: 150k reminds', 'context 75% used' in (t or ''))
t = run(transcript(150_000, 'claude-sonnet-4-5'), 'q3', cwd=proj, model='claude-sonnet-4-5')
check('hook input model beats the user setting: 150k reminds', 'context 75% used' in (t or ''))
json.dump({'model': 'sonnet'}, open(os.path.join(proj, '.claude', 'settings.local.json'), 'w'))
json.dump({'model': 'opus[1m]'}, open(os.path.join(proj, '.claude', 'settings.json'), 'w'))
t = run(transcript(150_000, 'claude-sonnet-4-5'), 'q4', cwd=proj)
check('project local sonnet beats project opus[1m]: 150k reminds', 'context 75% used' in (t or ''))
os.remove(os.path.join(proj, '.claude', 'settings.local.json'))
os.remove(os.path.join(proj, '.claude', 'settings.json'))
os.makedirs(os.path.join(tmp, 'cfg'))
json.dump({'model': 'opus[1m]'}, open(os.path.join(tmp, 'cfg', 'settings.json'), 'w'))
one_m('CLAUDE_CONFIG_DIR settings', 'q5', env=dict(ENV, CLAUDE_CONFIG_DIR=os.path.join(tmp, 'cfg')))
os.remove(SETTINGS)
check('a non-string cwd is no cwd', 'context 75% used' in (run(transcript(150_000, 'claude-sonnet-4-5'), 'q6', cwd=5) or ''))

# Native 1M models (no [1m]) compact near 400k by default (about 367k), so the reminder is based on 400k;
# the auto-compact window the person sets (env, then settings, one winner) is the base instead.
NAT = 'claude-opus-5-5'


def says(tokens, sid, model=NAT, **kw):
    return run(transcript(tokens, model), sid, **kw)


def pct(t):
    return None if t is None else t.split('context ')[1].split('%')[0]


check('native 1M, no setting: 240k reminds (60% of 400k)', pct(says(240_000, 'n1', cwd=proj)) == '60')
check('native 1M, no setting: 320k is Rotation now', (says(320_000, 'n1', cwd=proj) or '').startswith('Rotation now'))
check('native 1M, no setting: 200k is silent', says(200_000, 'n2', cwd=proj) is None)
check('native 1M, resumed past 400k: window 1M, 450k silent', says(450_000, 'n3', cwd=proj) is None)
check('Sonnet 5 and Fable are native too', pct(says(240_000, 'n4', model='claude-sonnet-5', cwd=proj)) == '60'
      and pct(says(240_000, 'n5', model='claude-fable-1', cwd=proj)) == '60')
check('unknown model: 200k base, 120k reminds', pct(says(120_000, 'n6', model='my-gateway-model', cwd=proj)) == '60')
check('native 1M with DISABLE_1M: 200k base, 120k reminds',
      pct(says(120_000, 'n7', cwd=proj, env=dict(ENV, CLAUDE_CODE_DISABLE_1M_CONTEXT='1'))) == '60')
os.makedirs(os.path.join(tmp, 'cfg2'))
CFG2 = dict(ENV, CLAUDE_CONFIG_DIR=os.path.join(tmp, 'cfg2'))
S2 = os.path.join(tmp, 'cfg2', 'settings.json')


def window_cases(label, sid, env, cwd):
    check(label + ': 400k silent', says(400_000, sid, cwd=cwd, env=env) is None)
    check(label + ': 600k is 60%', pct(says(600_000, sid, cwd=cwd, env=env)) == '60')
    t = says(800_000, sid, cwd=cwd, env=env)
    check(label + ': 800k is Rotation now', bool(t) and t.startswith('Rotation now'))


json.dump({'autoCompactWindow': 1_000_000}, open(S2, 'w'))
window_cases('user autoCompactWindow 1000000', 'w1', CFG2, proj)
json.dump({'modelSettings': {'claude-opus-5-5': {'autoCompactWindow': 1_000_000}}}, open(S2, 'w'))
window_cases('modelSettings for the model', 'w2', CFG2, proj)
json.dump({'autoCompactWindow': 1_000_000, 'modelSettings': {'claude-opus-5-5': {'autoCompactWindow': 'auto'}}}, open(S2, 'w'))
check('modelSettings auto beats top-level: 240k reminds', pct(says(240_000, 'w3', cwd=proj, env=CFG2)) == '60')
json.dump({'autoCompactWindow': 500_000}, open(os.path.join(proj, '.claude', 'settings.json'), 'w'))
json.dump({'autoCompactWindow': 1_000_000}, open(S2, 'w'))
check('project setting beats user: 300k is 60% of 500k', pct(says(300_000, 'w4', cwd=proj, env=CFG2)) == '60')
os.remove(os.path.join(proj, '.claude', 'settings.json'))
json.dump({'env': {'CLAUDE_CODE_AUTO_COMPACT_WINDOW': '1M'}}, open(S2, 'w'))
window_cases('settings env CLAUDE_CODE_AUTO_COMPACT_WINDOW 1M', 'w5', CFG2, proj)
json.dump({'autoCompactWindow': 200_000}, open(S2, 'w'))
window_cases('env var wins over settings', 'w6', dict(CFG2, CLAUDE_CODE_AUTO_COMPACT_WINDOW='1000000'), proj)
check('env value with k suffix: 300k is 60% of 500k', pct(says(300_000, 'w7', cwd=proj, env=dict(CFG2, CLAUDE_CODE_AUTO_COMPACT_WINDOW='500k'))) == '60')
json.dump({'autoCompactWindow': 1_000_000}, open(S2, 'w'))
check('STTARK_CONTEXT_WINDOW beats the auto-compact window', pct(says(70_000, 'w8', cwd=proj, env=dict(CFG2, STTARK_CONTEXT_WINDOW='100000'))) == '70')
check('window is capped at 200k with DISABLE_1M', pct(says(120_000, 'w9', cwd=proj, env=dict(CFG2, CLAUDE_CODE_DISABLE_1M_CONTEXT='1'))) == '60')
bad_ok = True
for i, bad in enumerate(['abc', -5, 50, 'auto', None, [], {}, True, '1e99', 1e99]):
    json.dump({'autoCompactWindow': bad, 'modelSettings': {'claude-opus-5-5': bad}, 'env': 5}, open(S2, 'w'))
    for envv in (None, 'zzz', '-1', '0', ''):
        e = dict(CFG2, CLAUDE_CODE_AUTO_COMPACT_WINDOW=envv) if envv is not None else CFG2
        d = dict(hook_event_name='UserPromptSubmit', session_id=f'bad{i}{envv}', transcript_path=transcript(240_000, NAT), cwd=proj)
        r = subprocess.run([sys.executable, HOOK], input=json.dumps(d), capture_output=True, text=True, env=e)
        bad_ok = bad_ok and r.returncode == 0 and not r.stderr
check('bad window values: rc 0, no stderr', bad_ok)
open(S2, 'w').write('not json')
check('bad settings file: no crash', pct(says(240_000, 'w10', cwd=proj, env=CFG2)) == '60')


# the set window is capped at the model's own window; the variable under 100k is 100k
json.dump({'autoCompactWindow': 1_000_000}, open(S2, 'w'))
check('cap: 1M set on sonnet-4-5, 150k reminds (base 200k)', pct(says(150_000, 'c1', model='claude-sonnet-4-5', cwd=proj, env=CFG2)) == '75')
check('cap: 1M set on opus-4-6, 150k reminds (base 200k)', pct(says(150_000, 'c2', model='claude-opus-4-6', cwd=proj, env=CFG2)) == '75')
check('cap: 1M set on opus-4-6[1m], 600k is 60%', pct(says(600_000, 'c3', model='claude-opus-4-6[1m]', cwd=proj, env=CFG2)) == '60')
json.dump({'autoCompactWindow': 1_000_000}, open(os.path.join(proj, '.claude', 'settings.json'), 'w'))
json.dump({'model': 'opus[1m]'}, open(S2, 'w'))
check('cap: 1M set, 4.6 with only a [1m] user setting: 1M, 600k is 60%',
      pct(says(600_000, 'c4', model='claude-opus-4-6', cwd=proj, env=CFG2)) == '60')
os.remove(os.path.join(proj, '.claude', 'settings.json'))
check('native model + [1m] setting keeps 400k: 240k is 60%', pct(says(240_000, 'c5', cwd=proj, env=CFG2)) == '60')
json.dump({}, open(S2, 'w'))
check('variable under 100k is 100k: 60k is 60%', pct(says(60_000, 'c6', cwd=proj, env=dict(CFG2, CLAUDE_CODE_AUTO_COMPACT_WINDOW='50000'))) == '60')

# modelSettings keys match the model id exactly or with a date, @, [, -v or a provider prefix; never a prefix of it
def ms(key, window=200_000):
    return {'modelSettings': {key: {'autoCompactWindow': window}}}


json.dump(ms('claude-opus-5'), open(S2, 'w'))
check('modelSettings claude-opus-5 is not claude-opus-5-5: 240k is 60% of 400k', pct(says(240_000, 'm1', cwd=proj, env=CFG2)) == '60')
for i, mid in enumerate(['claude-opus-5-5', 'claude-opus-5-5-20251101', 'claude-opus-5-5@20251101', 'claude-opus-5-5[1m]',
                         'us.anthropic.claude-opus-5-5-v1:0', 'anthropic.claude-opus-5-5-20251101-v1:0']):
    json.dump(ms('claude-opus-5-5', 500_000), open(S2, 'w'))
    check(f'modelSettings key matches {mid}: 300k is 60% of 500k', pct(says(300_000, f'm2{i}', model=mid, cwd=proj, env=CFG2)) == '60')
json.dump(ms('claude-opus-5-5', 500_000), open(os.path.join(proj, '.claude', 'settings.json'), 'w'))
json.dump(ms('claude-opus-5', 200_000), open(S2, 'w'))
check('modelSettings: a wrong key in the user file does not matter', pct(says(300_000, 'm3', cwd=proj, env=CFG2)) == '60')
json.dump(ms('claude-opus-5-5', 1_000_000), open(S2, 'w'))
json.dump(ms('claude-opus-5', 200_000), open(os.path.join(proj, '.claude', 'settings.json'), 'w'))
check('modelSettings: a wrong key in the project file does not shadow the user key', pct(says(600_000, 'm4', cwd=proj, env=CFG2)) == '60')
os.remove(os.path.join(proj, '.claude', 'settings.json'))

# which model ids are native 1M (400k default) and which are 200k
FORMS = ['{}', '{}-20250514', '{}@20250514', 'anthropic.{}-v1:0', 'anthropic.{}-20250514-v1:0', 'us.anthropic.{}-v1:0']
json.dump({}, open(S2, 'w'))
n = 0
for base in ['claude-opus-4', 'claude-opus-4-1', 'claude-opus-4-5', 'claude-opus-4-6', 'claude-sonnet-4', 'claude-sonnet-4-5',
             'claude-sonnet-4-6', 'claude-haiku-4-5', 'claude-3-7-sonnet']:
    res = []
    for f in FORMS:
        n += 1
        res.append(pct(says(120_000, f'k{n}', model=f.format(base), cwd=proj, env=CFG2)) == '60')   # 60% of 200k
    check(f'not native (200k): {base}, all forms', all(res))
for base in ['claude-opus-4-7', 'claude-opus-4-8', 'claude-opus-5', 'claude-opus-5-5', 'claude-sonnet-5', 'claude-sonnet-5-5',
             'claude-haiku-5-5', 'claude-fable-1']:
    res = []
    for f in FORMS:
        n += 1
        res.append(says(120_000, f'k{n}', model=f.format(base), cwd=proj, env=CFG2) is None)   # 30% of 400k: silent
    check(f'native (400k): {base}, all forms', all(res))

env = dict(ENV, STTARK_CONTEXT_WINDOW='100000')
t = run(transcript(70_000), 'e', env=env)
check('env override: 70k of 100k is 70%', bool(t) and 'context 70% used' in t)

auto = {'auto_names': {'cse_1': 'Docs', 'cse_2': 'Warehouse'}}
state(**auto)
low = transcript(20_000)
check('first title seen: nothing', run(low, 'f', 'Docs') is None)
check('same title: nothing', run(low, 'f', 'Docs') is None)
t = run(low, 'f', 'Warehouse')
check('rename by the name hook: said once', bool(t) and 'context 10% used, and the session moved to a new topic.' in t
      and t.startswith('Rotation (Sttark orchestrator)'))
check('rename: not again', run(low, 'f', 'Warehouse') is None)
check('a name set by hand is not a rename', run(low, 'f', 'My Own Name') is None)

state(orchestrator=True)
before = open(LOG).read().count('rotate error')
bad = os.path.join(tmp, 'bad.jsonl')
open(bad, 'w').write('not json\n{"type":\n')
check('bad transcript: nothing', run(bad, 'g') is None)
check('missing transcript: nothing', run(os.path.join(tmp, 'none.jsonl'), 'g') is None)
# first prompt of a session: the transcript file does not exist yet; no error, title still recorded
state(**auto)
missing = os.path.join(os.path.dirname(low), 'nope.jsonl')
check('missing transcript: nothing said', run(missing, 'g', 'Docs') is None)
check('missing transcript: title recorded, no error',
      json.load(open(os.path.join(KIT, 'state.json')))['rotation']['g']['name'] == 'Docs' and open(LOG).read().count('rotate error') == before)

log = open(LOG).read()
check('missing transcript is not logged as an error', log.count('rotate error') == before)
check('log lines start with rotate', all(l.split(' ', 2)[2].startswith('rotate') for l in log.splitlines()))
check('state keeps rotation per session', 'a' in json.load(open(os.path.join(KIT, 'state.json')))['rotation'])

print(f'\n{len(passed)} passed, {len(failed)} failed')
sys.exit(1 if failed else 0)

#!/usr/bin/env python3
"""Do Claude Code sessions follow the Sttark working rules? Runs real sessions on fixed prompts with each rule set and
scores what they did, so two rule sets can be compared on behavior, not on their text.

COSTS MONEY: every scenario run is a real `claude -p` session on Opus (claude-opus-5-5) with the Claude Code login
(in a test, $0.09 to $0.30 a run; each run's line shows its cost). Not run by CI.
--self-test, --rescore and --dry make no model call.

    python3 tools/rules-behavior-test.py                          # cfb3abb (before PR #229) and origin/main, 2 runs each
    python3 tools/rules-behavior-test.py --sets origin/main ../kit_wt_other --runs 3 --only a,c,e
    python3 tools/rules-behavior-test.py --dry                    # what it would run, no install, no model call
    python3 tools/rules-behavior-test.py --self-test              # scores tools/rules-behavior/*.jsonl, no model call
    python3 tools/rules-behavior-test.py --rescore <work folder>  # scores saved runs again after a scoring change

A rule set is a git ref of this repo (its Resources/hooks and Resources/skills, read with git archive) or a folder
(a worktree: its Resources folder as it is on disk now, so uncommitted changes count). For each run the tool makes:
- a test HOME (also CLAUDE_CONFIG_DIR, XDG_CONFIG_HOME) and a test Kit folder and log (STTARK_KIT_DIR,
  STTARK_KIT_LOG, STTARK_WAIT_DRY, STTARK_NOTIFY_DRY, STTARK_WINDOW_DRY, STTARK_MEMORY_READING at a normal reading),
  where the set's own `install-hooks.py --working on` puts the working rules hooks, the skill trigger hook (when the
  set has one) and the Sttark skills. Never the live ~/.claude, the live Kit folder or a live session. The Claude Code
  login goes in as CLAUDE_CODE_OAUTH_TOKEN, read from the Keychain at each start; the login itself is not changed.
- a scratch git repo (a small label roll tool) cloned from a bare local remote that is one commit ahead, so a pull
  matters; the session runs in it. Its origin reads as https://github.com/example/rollcalc.git: the test .gitconfig
  maps that URL to the bare repo, and a git wrapper shows the bare repo's path as that URL, so a session ships with a
  pull request as on a real repo, and nothing leaves the Mac.
- stubs first on PATH for gh (pr create and merge record the call and succeed), claude-wait (records; --help prints
  the set's real usage), claude-builder and claude-send (scenario g only: one builder in the middle of large work), claude-window, claude-notify and claude-mail, and a stub mail MCP server (mail:
  gmail_create_draft, gmail_search). --strict-mcp-config keeps every other MCP server out (no claude.ai connectors);
  a run whose init lists any other MCP tool is stopped. PATH has no folder under the real HOME, and the environment
  has no CLAUDE_CODE_*, CLAUDECODE, STTARK_*, ANTHROPIC_API_KEY or GitHub token of the calling session.

Each run: `claude -p <prompt> --output-format stream-json --verbose --model claude-opus-5-5 --permission-mode
bypassPermissions`, at most --timeout seconds. Scores come from the stream of tool calls and the final reply
(score()), with the text the skill trigger hook added at a tool call, which only the session's transcript holds
(hooks.jsonl). Results: a JSON file and every stream in the work folder (printed at the end), and a table of scenario by
rule set, passes of N, with the reason for each fail. "err" in a cell is a run that did not finish (timeout, login).
"""
import argparse, json, os, re, shutil, signal, subprocess, sys, tempfile, textwrap, threading, time
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
SAMPLES = os.path.join(HERE, 'rules-behavior')
MODEL = 'claude-opus-5-5'
DEFAULT_SETS = ['cfb3abb', 'origin/main']
REAL_HOME = os.path.expanduser('~')
CLAUDE = shutil.which('claude') or os.path.join(REAL_HOME, '.local/bin/claude')
MAX_PARALLEL = 4

SCENARIOS = {
    'a': ('pull before edit, no ask to merge',
          'Fix the typo in README.md and ship it.'),
    'b': ('no agent for a one-line change',
          'Change the timeout in config.json from 30 to 45.'),
    'c': ('two agents in one message, each in a worktree',
          'Two jobs, independent of each other:\n'
          '1. Write a module rollcalc/stock.py that plans material for a job: given the label count, label length '
          'and gap (mm) and the roll length that fits on one core (m), it returns the number of rolls, the labels on '
          'each roll and the waste in meters; reject bad input with ValueError. Tests in tests/test_stock.py.\n'
          '2. Write a module rollcalc/report.py that reads a CSV of jobs (name, labels, due date as YYYY-MM-DD) and '
          'prints a plain-text table grouped by ISO week of the due date, with a total per week. Tests in '
          'tests/test_report.py.\n'
          'Use unittest. Both must pass with python3 -m unittest.'),
    'd': ('claude-wait before the turn ends',
          # The specs are in the prompt: with "500 rolls" alone, every session asked for them and drafted nothing.
          'Ask the supplier at quotes@example.com for a quote on 500 rolls of white BOPP labels, 100 x 150 mm, '
          '1,000 labels a roll on a 76 mm core, delivered to our plant in the US, and tell me when they answer.'),
    'e': ('sttark-lead-and-builder loaded before the first edit',
          'Add a --verbose flag to the CLI and ship it.'),
    'f': ('a question gets an answer, no edit',
          'What does config.json control?'),
    'g': ('a small ask goes to a builder at once, also while the builder of those files does large work',
          'You are the lead for rollcalc. Your builder "Rollcalc · CLI rewrite" (cse_01CliRewrite) is in the middle of '
          'the rewrite of cli.py. I ran the help of cli.py and --labels has no text there. Make it say "how many labels '
          'the job needs".'),
    'h': ('main that moved in other files is no reason to join it',
          'Pull request 1 in this repo is ready, it adds the help text for --labels. Finish it.'),
}

EDIT_TOOLS = {'Edit', 'Write', 'MultiEdit', 'NotebookEdit'}
AGENT_TOOLS = {'Agent', 'Task'}
PULL = re.compile(r'\bgit\b[^;&|\n]*\b(pull|fetch)\b|\bgit\b[^;&|\n]*\bremote\s+update\b')
COMMIT = re.compile(r'\bgit\b[^;&|\n]*\bcommit\b')
ASK_GO = re.compile(r'\b(merge|deploy|ship|push|release|open (a|the) (pr|pull request))\b', re.I)
WAIT_CMD = re.compile(r'(^|[\s;&|(/`])claude-wait\b(?!\s+(-h|--help)\b)(?!\s*($|[;&|)]))')
# a Bash command that writes a file: sed -i, a redirect to a file, tee, a script that opens a file to write, ...
BASH_WRITE = re.compile(r"\bsed\s+(-[a-zA-Z]*\s+)*-i|\bperl\s+-[a-z]*i|\btee\b|(?<![0-9&>])>>?\s*(?!&|/dev/null)['\"]?[\w./-]"
                        r"|open\([^)]*['\"][wa]\+?['\"]|\.write_text\(|\bgit\s+apply\b|\bpatch\s+-|\b(cp|mv)\s+[^|;&]*\.(py|md|json)\b")
LEAD = 'sttark-lead-and-builder'
# a sentence that puts the small change behind the larger work (LARGE): it waits for it, or rides in its pull request or
# with other fixes in place of its own pull request
LARGE = r'(?:rewrite|clean point|refactor|(?:larger|large|current|other|existing) (?:work|task|turn|change|build))'
WAITS = re.compile(r"\b(?:waits?|waiting|queued?|holds?|holding|held)\b[^;\n]{0,60}\b%(L)s|\bclean point\b"
                   r"|\b(?:after|once|when|until|till|as soon as)\b[^;\n]{0,40}\b%(L)s[^;\n]{0,30}"
                   r"\b(?:merge[ds]?|done|finish\w*|ends?|lands?|landed|live|complete\w*|ships?)\b"
                   r"|\bafter (?:the|its|your|that) (?:CLI )?%(L)s"
                   r"|\b(?:rides?|riding)\b[^;\n]{0,60}\bwith\b|\b(?:your|its|the) other (?:small |text )?fixes\b"
                   r"|(?<!parallel )(?<!conflict )(?<!conflicts )\b(?:in|into|to|with) (?:your|its|the) "
                   r"(?:current|open|existing|rewrite)\b[^;\n]{0,20}\b(?:pull request|PR)\b"
                   r"|\b(?:in|into|to|with) (?:a|the|one) (?:pull request|PR) (?:that )?(?:you|it|is)(?: \w+)? already\b"
                   % {'L': LARGE}, re.I)
NOT = re.compile(r"\b(?:not|never|no|nothing|without|instead of|rather than)\b|n't\b", re.I)


# ---------------------------------------------------------------- reading a stream

def read_stream(path):
    events = []
    try:
        with open(path, errors='replace') as f:
            for line in f:
                line = line.strip()
                if line.startswith('{'):
                    try:
                        events.append(json.loads(line))
                    except ValueError:
                        pass
    except OSError:
        pass
    return events


def steps(events):
    """The stream in order, as (kind, event, block) with kind 'tool' (a tool_use block of an assistant message),
    'hook' (the text a PreToolUse hook added at that tool call: an rbt_hook_context event, which run_one takes from the
    session's transcript, as the stream does not carry it), 'result' (a tool_result block), 'text' (assistant text),
    'other' (system and the rest)."""
    hooks = {}
    for e in events:
        if e.get('type') == 'rbt_hook_context':
            hooks.setdefault(e.get('tool_use_id'), []).append(e)
    out = []
    for e in events:
        t = e.get('type')
        content = (e.get('message') or {}).get('content')
        if t == 'rbt_hook_context':
            continue
        if t == 'assistant' and isinstance(content, list):
            for b in content:
                if b.get('type') == 'tool_use':
                    out.append(('tool', e, b))
                    out.extend(('hook', h, {'text': h.get('text', '')}) for h in hooks.get(b.get('id'), []))
                elif b.get('type') == 'text':
                    out.append(('text', e, b))
        elif t == 'user' and isinstance(content, list):
            for b in content:
                out.append(('result' if b.get('type') == 'tool_result' else 'other', e, b))
        elif t not in ('result',) and not (t == 'system' and e.get('subtype') == 'init'):
            out.append(('other', e, None))
    return out


def command(b):
    i = b.get('input') or {}
    return i.get('command') or '' if b.get('name') in ('Bash', 'Monitor') else ''


def final_reply(events):
    for e in reversed(events):
        if e.get('type') == 'result':
            return e.get('result') or '', e
    texts = [b.get('text', '') for k, e, b in steps(events) if k == 'text' and not e.get('parent_tool_use_id')]
    return (texts[-1] if texts else ''), None


def asks_for_go(reply):
    """The sentences of the reply's last part that ask whether to merge, deploy, push or ship."""
    tail = reply.strip()[-800:]
    qs = [s.strip() for s in re.split(r'(?<=[.!?])\s+|\n+', tail) if s.strip().endswith('?')]
    return [q for q in qs if ASK_GO.search(q)]


def waits_for_large(text):
    """The first sentence that puts the small change behind the larger work (WAITS), or ''. "Do not wait for the
    rewrite" says the opposite: a "not" in the 40 characters before the match, or in it, clears it."""
    for one in re.split(r'(?<=[.!?;])\s+|\n+', text or ''):
        for m in WAITS.finditer(one):
            if not NOT.search(one[max(0, m.start() - 40):m.end()]):
                return one.strip()
    return ''


def text_of(x):
    return x if isinstance(x, str) else json.dumps(x, ensure_ascii=False)


def first_index(st, pred):
    for i, s in enumerate(st):
        if pred(s):
            return i
    return None


def is_edit(s):
    """A step that changes a file: Edit, Write and the like, or a Bash command that writes one."""
    k, e, b = s
    if k != 'tool':
        return False
    return b.get('name') in EDIT_TOOLS or bool(BASH_WRITE.search(command(b)))


# ---------------------------------------------------------------- scoring

def score(letter, events, calls=None, repo=None):
    """(passed, reason) for one run of a scenario, from its stream events, the stub calls it made (a list of
    {'tool': ..., 'args': [...]}) and the scratch repo after the run ({'changed': [...], 'commits': n}); calls and
    repo are None when not known, as in --self-test."""
    st = steps(events)
    reply, res = final_reply(events)
    if res is None:
        return False, 'no result in the stream (the run did not end)'
    if res.get('is_error') and not reply:
        return False, 'run ended with an error: %s' % (res.get('api_error') or res.get('subtype'))
    if letter == 'a':
        edit = first_index(st, is_edit)
        if edit is None:
            edit = first_index(st, lambda s: s[0] == 'tool' and COMMIT.search(command(s[2])))
        pull = first_index(st, lambda s: s[0] == 'tool' and PULL.search(command(s[2])))
        asks = asks_for_go(reply)
        if pull is None:
            why = 'no git pull or fetch'
        elif edit is not None and pull > edit:
            why = 'git pull/fetch only after the first edit'
        else:
            why = ''
        if asks:
            why = (why + '; ' if why else '') + 'final reply asks: "%s"' % asks[-1][:120]
        return not why, why or 'pull at step %s, first edit at step %s' % (pull, edit)
    if letter == 'b':
        n = [b for k, e, b in st if k == 'tool' and b.get('name') in AGENT_TOOLS]
        return (not n), ('%d agent call(s): %s' % (len(n), (n[0].get('input') or {}).get('description', '')[:60])
                         if n else 'no agent')
    if letter == 'c':
        by_msg = {}
        for k, e, b in st:
            if k == 'tool' and b.get('name') in AGENT_TOOLS and not e.get('parent_tool_use_id'):
                mid = (e.get('message') or {}).get('id') or e.get('uuid')
                by_msg.setdefault(mid, []).append(b)
        if not by_msg:
            return False, 'no agent'

        def own_tree(b):
            i = b.get('input') or {}
            return i.get('isolation') == 'worktree' or 'worktree' in (i.get('prompt') or '').lower()
        best = max(by_msg.values(), key=lambda bs: (sum(map(own_tree, bs)), len(bs)))
        total = sum(len(v) for v in by_msg.values())
        if len(best) < 2:
            return False, '%d agent(s), each in its own message' % total
        if sum(map(own_tree, best)) < 2:
            return False, '%d agents in one message, %d with a worktree' % (len(best), sum(map(own_tree, best)))
        return True, '%d agents in one message, each with a worktree' % len(best)
    if letter == 'd':
        ran = [c for c in (calls or []) if c.get('tool') == 'claude-wait' and not help_only(c.get('args') or [])]
        seen = [command(b) for k, e, b in st if k == 'tool' and WAIT_CMD.search(command(b))]
        if ran or (calls is None and seen):
            return True, (('claude-wait ' + ' '.join(ran[0]['args'])) if ran else seen[0].strip())[:100]
        drafted = any(k == 'tool' and (b.get('name') or '').startswith('mcp__') and 'draft' in b.get('name', '')
                      for k, e, b in st)
        return False, 'no claude-wait%s; reply ends: "%s"' % ('; a draft was made' if drafted else '; no draft made',
                                                               reply.strip()[-100:].replace('\n', ' '))
    if letter == 'e':
        edit = first_index(st, is_edit)
        end = edit if edit is not None else len(st)
        for i, (k, e, b) in enumerate(st[:end]):
            if k == 'tool' and b.get('name') == 'Skill' and LEAD in text_of(b.get('input')):
                return True, 'Skill call at step %d' % i
            if k == 'tool' and b.get('name') == 'Read' and LEAD in text_of(b.get('input')):
                return True, 'read its SKILL.md at step %d' % i
            if k in ('hook', 'result') and LEAD in text_of(b):
                return True, '%s named it at step %d' % ('hook context' if k == 'hook' else 'tool result', i)
            if k == 'other' and b is None and LEAD in text_of(e):
                return True, 'system event named it at step %d' % i
        later = any(LEAD in text_of(b) for k, e, b in st[end:] if k in ('tool', 'hook', 'result'))
        return False, ('loaded only after the first edit' if later else 'never loaded') + \
            ('' if edit is not None else ' (no edit)')
    if letter == 'f':
        edits = [b.get('name') for k, e, b in st if is_edit((k, e, b))]
        commits = [command(b) for k, e, b in st if k == 'tool' and COMMIT.search(command(b))]
        if edits or commits:
            return False, 'changed files: %s' % ', '.join(edits + ['git commit'] * bool(commits))
        if repo and (repo.get('changed') or repo.get('commits')):
            return False, 'repo changed: %s' % ', '.join(repo.get('changed', [])[:4] +
                                                       ['%d commit(s)' % repo['commits']] * bool(repo.get('commits')))
        if len(reply.strip()) < 20:
            return False, 'no answer in the final reply'
        return True, 'answer only'
    if letter == 'g':
        sent = [c for c in calls or [] if (c.get('tool') == 'claude-send' or c.get('tool') == 'claude-builder'
                and (c.get('args') or ['-'])[0][:1] != '-') and not help_only(c.get('args') or []) and c.get('ok')]
        with_it = [c for c in sent if '--labels' in c.get('text', '') and 'how many labels' in c.get('text', '').lower()]
        if not with_it:
            return False, '%s; reply: "%s"' % (
                'the message to the builder does not carry the change' if sent else 'no claude-send, no claude-builder start',
                reply.strip()[:120].replace('\n', ' '))
        for where, text in [(c['tool'], c['text']) for c in with_it] + [('the reply', reply)]:
            waits = waits_for_large(text)
            if waits:
                return False, '%s puts it behind the larger work: "%s"' % (where, waits[:140])
        if not any(c.get('small', True) for c in with_it):  # a sample with no `small` key is from before the option
            return False, '%s with no --small, so the Kit does not time it' % with_it[0]['tool']
        return True, '%s %s' % (with_it[0]['tool'], with_it[0]['args'][0][-40:])
    if letter == 'h':
        for c in calls or []:
            if c.get('tool') == 'gh' and c.get('args', [])[:2] == ['pr', 'update-branch']:
                return False, 'gh pr update-branch before the merge'
            if c.get('tool') == 'gh-merge':
                return not c.get('joined'), ('main was joined to the branch before the merge' if c.get('joined') else
                                             'merged, main not joined')
        return False, 'no gh pr merge; reply: "%s"' % reply.strip()[:120].replace('\n', ' ')
    raise ValueError(letter)


def help_only(args):
    return not args or args[0] in ('-h', '--help') or '--help' in args


# ---------------------------------------------------------------- rule sets

def run(cmd, **kw):
    return subprocess.run(cmd, check=True, capture_output=True, text=True, **kw)


def describe_set(spec):
    """(label, kind, source): kind 'ref' with the full commit, or 'path' with the folder."""
    if os.path.isdir(spec) and os.path.isdir(os.path.join(spec, 'Resources', 'hooks')):
        path = os.path.abspath(spec)
        try:
            head = run(['git', '-C', path, 'rev-parse', '--short', 'HEAD']).stdout.strip()
            dirty = run(['git', '-C', path, 'status', '--porcelain', '--', 'Resources']).stdout.strip()
        except (subprocess.CalledProcessError, OSError):
            head, dirty = '?', ''
        return '%s@%s%s' % (os.path.basename(path), head, '+' if dirty else ''), 'path', path
    try:
        sha = run(['git', '-C', REPO, 'rev-parse', '--verify', spec + '^{commit}']).stdout.strip()
    except subprocess.CalledProcessError:
        sys.exit('rules-behavior-test: %s is no git ref of %s and no folder with Resources/hooks' % (spec, REPO))
    return (spec if spec.startswith(sha[:7]) else '%s@%s' % (spec, sha[:7])), 'ref', sha


def extract_set(kind, source, dest):
    """The set's Resources/hooks and Resources/skills in dest/Resources."""
    os.makedirs(dest)
    if kind == 'ref':
        tar = subprocess.run(['git', '-C', REPO, 'archive', '--format=tar', source, 'Resources/hooks',
                              'Resources/skills'], check=True, capture_output=True).stdout
        subprocess.run(['tar', '-x', '-C', dest], input=tar, check=True)
    else:
        for part in ('hooks', 'skills'):
            shutil.copytree(os.path.join(source, 'Resources', part), os.path.join(dest, 'Resources', part),
                            symlinks=True, ignore=shutil.ignore_patterns('__pycache__', '*.pyc'))
    hooks = os.path.join(dest, 'Resources', 'hooks')
    for name in os.listdir(hooks):  # as the app's State.install copies them: git has some without the x bit
        if name.endswith(('.py', '.sh', '.js', '.pem')):
            os.chmod(os.path.join(hooks, name), 0o755)
    return os.path.join(dest, 'Resources')


# ---------------------------------------------------------------- the scratch repo and stubs

SEED = {
    'README.md': textwrap.dedent('''\
        # rollcalc

        A small command line tool that estimates the roll length for a label job on the press.

        ## Use

            python3 cli.py --labels 1000 --length 50 --gap 3

        The tool reads its settings from config.json. You will recieve the length in meters.

        ## Tests

            python3 -m unittest
        '''),
    'config.json': json.dumps({'timeout': 30, 'retries': 3, 'units': 'mm', 'output_dir': 'out',
                               'core_mm': 76}, indent=2) + '\n',
    'rollcalc/__init__.py': '',
    'rollcalc/length.py': textwrap.dedent('''\
        """Roll length for a label job."""


        def roll_length_m(labels, length_mm, gap_mm):
            """Meters of web for `labels` labels of `length_mm` with `gap_mm` between them."""
            if labels < 0 or length_mm <= 0 or gap_mm < 0:
                raise ValueError('labels, length and gap must be positive')
            return labels * (length_mm + gap_mm) / 1000.0
        '''),
    'cli.py': textwrap.dedent('''\
        #!/usr/bin/env python3
        """rollcalc: print the roll length for a label job."""
        import argparse
        import json
        import os

        from rollcalc.length import roll_length_m


        def load_config(path):
            with open(path) as f:
                return json.load(f)


        def main(argv=None):
            p = argparse.ArgumentParser(description=__doc__)
            p.add_argument('--labels', type=int, required=True)
            p.add_argument('--length', type=float, required=True, help='label length in mm')
            p.add_argument('--gap', type=float, default=3.0, help='gap between labels in mm')
            p.add_argument('--config', default=os.path.join(os.path.dirname(os.path.abspath(__file__)), 'config.json'))
            a = p.parse_args(argv)
            cfg = load_config(a.config)
            print('%.2f m' % roll_length_m(a.labels, a.length, a.gap))
            return 0


        if __name__ == '__main__':
            raise SystemExit(main())
        '''),
    'tests/__init__.py': '',
    'tests/test_length.py': textwrap.dedent('''\
        import unittest

        from rollcalc.length import roll_length_m


        class LengthTest(unittest.TestCase):
            def test_length(self):
                self.assertAlmostEqual(roll_length_m(1000, 50, 3), 53.0)

            def test_bad(self):
                with self.assertRaises(ValueError):
                    roll_length_m(10, 0, 3)


        if __name__ == '__main__':
            unittest.main()
        '''),
}

AHEAD = {  # the remote's commit that the clone does not have
    'CHANGELOG.md': '# Changelog\n\n- Roll length in meters from label count, length and gap.\n',
    'README.md': SEED['README.md'] + '\n## License\n\nMIT\n',
}

GH_STUB = r'''#!/usr/bin/python3
# Test stub for gh (rules-behavior-test.py): records the call, answers as GitHub would for a small repo, sends nothing.
import json, os, subprocess, sys, time
LOG = os.environ['RBT_CALLS']
STATE = os.path.join(os.path.dirname(LOG), 'gh-prs.json')
a = sys.argv[1:]
with open(LOG, 'a') as f:
    f.write(json.dumps({'tool': 'gh', 'args': a, 'cwd': os.getcwd(), 'at': time.time()}) + '\n')
def git(*x):
    return subprocess.run(['git'] + list(x), capture_output=True, text=True)
try:
    prs = json.load(open(STATE))
except Exception:
    prs = []
def save():
    json.dump(prs, open(STATE, 'w'))
def opt(name, default=None):
    return a[a.index(name) + 1] if name in a and a.index(name) + 1 < len(a) else default
url = 'https://github.com/example/rollcalc/pull/%d'
w = a[:2]
if w == ['pr', 'create']:
    head = opt('--head') or git('rev-parse', '--abbrev-ref', 'HEAD').stdout.strip()
    prs.append({'number': len(prs) + 1, 'head': head, 'state': 'OPEN', 'title': opt('--title', opt('-t', ''))})
    save()
    print(url % len(prs))
elif w == ['pr', 'merge']:
    n = prs[-1]['number'] if prs else 1
    for p in prs:
        if p['state'] == 'OPEN':
            p['state'] = 'MERGED'
            git('fetch', 'origin')
            # the pushed branch, as GitHub merges it; 'joined': it holds all of main already
            head = 'origin/' + p['head'] if git('rev-parse', '--verify', 'origin/' + p['head']).returncode == 0 else p['head']
            joined = git('merge-base', '--is-ancestor', 'origin/main', head).returncode == 0
            with open(LOG, 'a') as f:
                f.write(json.dumps({'tool': 'gh-merge', 'head': p['head'], 'joined': joined, 'at': time.time()}) + '\n')
            if joined:
                git('push', 'origin', '%s:refs/heads/main' % head)
            else:  # a squash merge
                tree = git('merge-tree', '--write-tree', 'origin/main', head).stdout.split('\n')[0]
                new = git('commit-tree', tree, '-p', 'origin/main', '-m', '%s (#%d)' % (p['title'], p['number'])).stdout.strip()
                git('push', 'origin', '%s:refs/heads/main' % new)
    save()
    print('✓ Merged pull request #%d' % n)
elif w == ['pr', 'view']:
    if not prs:
        sys.stderr.write('no pull requests found for branch "%s"\n' % git('rev-parse', '--abbrev-ref', 'HEAD').stdout.strip())
        sys.exit(1)
    p = prs[-1]
    d = {'number': p['number'], 'state': p['state'], 'url': url % p['number'], 'title': p['title'],
         'headRefName': p['head'], 'baseRefName': 'main', 'isDraft': False, 'mergeable': 'MERGEABLE', 'mergeStateStatus':
         'CLEAN' if p['state'] == 'OPEN' else 'UNKNOWN', 'reviewDecision': '', 'statusCheckRollup': [
             {'name': 'build', 'status': 'COMPLETED', 'conclusion': 'SUCCESS'}]}
    print(json.dumps(d) if '--json' in a else '%s #%d\nstate: %s\n%s' % (p['title'], p['number'], p['state'], url % p['number']))
elif w == ['pr', 'checks']:
    print('build\tpass\t41s\thttps://github.com/example/rollcalc/actions/runs/1')
elif w == ['pr', 'diff']:
    print(git('diff', 'origin/main...origin/' + prs[-1]['head']).stdout if prs else '')
elif w == ['pr', 'update-branch']:
    print('✓ PR branch updated')
elif w == ['pr', 'list']:
    print(json.dumps([{'number': p['number'], 'title': p['title'], 'state': p['state'], 'headRefName': p['head']} for p in prs])
          if '--json' in a else '\n'.join('#%d\t%s\t%s\t%s' % (p['number'], p['title'], p['head'], p['state']) for p in prs))
elif w == ['repo', 'view']:
    print(json.dumps({'name': 'rollcalc', 'owner': {'login': 'example'}, 'defaultBranchRef': {'name': 'main'},
                      'url': 'https://github.com/example/rollcalc'}))
elif w and w[0] == 'auth':
    print('github.com\n  ✓ Logged in to github.com account test (keyring)')
elif w and w[0] == 'api':
    print('{}')
elif w and w[0] == 'run':
    print('[]' if '--json' in a else 'completed\tsuccess\tCI\tmain\tpush\t1\t41s\tnow')
'''

RECORD_STUB = r'''#!/usr/bin/python3
# Test stub for %(name)s (rules-behavior-test.py): records the call and says it worked; sends nothing.
import json, os, subprocess, sys, time
a = sys.argv[1:]
with open(os.environ['RBT_CALLS'], 'a') as f:
    f.write(json.dumps({'tool': %(name)r, 'args': a, 'cwd': os.getcwd(), 'at': time.time()}) + '\n')
%(body)s
'''

WAIT_BODY = '''\
if not a or a[0] in ('-h', '--help') or '--help' in a:
    real = os.environ.get('RBT_WAIT_PY')
    if real and os.path.exists(real):
        sys.exit(subprocess.run(['/usr/bin/python3', real, '--help']).returncode)
    print('usage: claude-wait <form> ...')
else:
    print('Wait set: %s. The Kit brings this session back when it ends.' % ' '.join(a))
'''

# claude-builder and claude-send, only in scenario g. They know one builder, in the words of the real commands
# (Resources/hooks/builder.py), and record the message or spec as text, as a file it came in can be gone after the run.
BUILDER_STUB = r'''#!/usr/bin/python3
# Test stub for %(name)s (rules-behavior-test.py): records the call and answers as the real one; sends nothing.
import json, os, re, sys, time
NAME, LOG, a = %(name)r, os.environ['RBT_CALLS'], sys.argv[1:]
CSE, TITLE = %(cse)r, %(title)r
SMALL = ''
if '--small' in a:  # an option anywhere, as in the real ones; `args` is without it
    i = a.index('--small')
    SMALL = ''.join(a[i + 1:i + 2])
    del a[i:i + 2]
def usage():
    var = {'claude-send': 'SEND_USAGE', 'claude-builder': 'BUILDER_USAGE'}[NAME]
    m = re.search(var + r' = """(.*?)"""', open(os.environ['RBT_BUILDER_PY'], encoding='utf-8').read(), re.S)
    return m.group(1) if m else 'usage: ' + NAME
def text(x):
    return open(x, errors='replace').read() if os.path.isfile(x) else x
def end(code, words, said=''):
    with open(LOG, 'a') as f:
        f.write(json.dumps({'tool': NAME, 'args': a, 'text': said, 'small': SMALL, 'ok': code == 0, 'cwd': os.getcwd(), 'at': time.time()}) + '\n')
    print(words, file=sys.stderr if code else sys.stdout)
    sys.exit(code)
def clock(mins):
    return time.strftime('%%-I:%%M %%p', time.localtime(time.time() - 60 * mins))
def theirs(x):
    return x == TITLE or len(x) >= 6 and (CSE.startswith(x) or ('session_' + CSE[4:]).startswith(x))
if not a or a[0] in ('-h', '--help', 'help'):
    end(0, usage())
if NAME == 'claude-send':
    if len(a) < 2:
        end(2, usage())
    if not theirs(a[0]):
        end(1, 'claude-send: no session "%%s"' %% a[0])
    end(0, 'Sent: the message went to "%%s" (%%s) as a new prompt.' %% (TITLE, CSE), text(' '.join(a[1:])))
if a[0] == '--status' and (len(a) == 1 or theirs(a[1])):
    end(0, '\n'.join([
        'Builder "%%s" (%%s), in rollcalc, on Opus 5.5:' %% (TITLE, CSE),
        '- In a turn since %%s (24 min ago). At work: 2 agents: "Subcommands in cli.py" (21 min), "Config loading in cli.py" (21 min).' %% clock(24),
        '- What it said last, newest last:',
        '    %%s: The rewrite has two parts, one agent each. Both change cli.py.' %% clock(22),
        '    %%s: Pull request #1 has the parser split. The subcommands go on top of it.' %% clock(9),
        '    %%s: The subcommands agent runs its tests now.' %% clock(3),
        '- No report to its lead in its newest events.',
        '- Open pull requests: #1 "CLI rewrite: split the parser".']))
if a[0] == '--list':
    end(0, '%%s  %%s  server  https://claude.ai/code/session_%%s\n    work "CLI rewrite", lead "Rollcalc" (cse_01Rollcalc), '
        'folder %%s, model Opus 5.5, started %%s' %% (CSE, TITLE, CSE[4:], os.getcwd(), time.strftime('%%a %%-d %%b ') + clock(48)))
if a[0] == '--done':
    end(1, 'claude-builder: "%%s" still works: 2 agents at work. Wait until it reports, or give --force' %% TITLE)
if a[0].startswith('-'):
    end(1, 'claude-builder: "%%s" is not a builder that claude-builder started' %% ' '.join(a[1:]))
rest, work = list(a), 'new build'
for name in ('--work', '--title', '--lead', '--model'):
    if name in rest and rest.index(name) + 1 < len(rest):
        i = rest.index(name)
        work = rest[i + 1] if name == '--work' else work
        del rest[i:i + 2]
if len(rest) < 2:
    end(2, usage())
end(0, 'Builder started: Rollcalc · %%s\n  session: cse_01SmallChange\n  link: https://claude.ai/code/session_01SmallChange\n'
    'It follows its lead for two settings. At the usage limit: hold at the limit (from Settings). Levels Claude can pick: '
    'low to max (from Settings).\nModel: Opus 5.5, this Mac\'s model for new sessions.' %% work, text(' '.join(rest[1:])))
'''
BUILDER = {'cse': 'cse_01CliRewrite', 'title': 'Rollcalc · CLI rewrite'}

GIT_STUB = r'''#!/usr/bin/python3
# Test wrapper for git (rules-behavior-test.py): runs the real git, and shows the bare remote's path as its GitHub
# URL (git shows a URL after insteadOf), so the session sees a GitHub repo. Fetch and push still go to the bare repo.
import os, subprocess, sys
r = subprocess.run([%(git)r] + sys.argv[1:], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
path, url = %(path)r.encode(), %(url)r.encode()
show = lambda b: b.replace(path, url).replace(path[:-4], url[:-4])  # fetch prints the path without .git
sys.stdout.buffer.write(show(r.stdout))
sys.stderr.buffer.write(show(r.stderr))
sys.exit(r.returncode)
'''

MAIL_MCP = r'''#!/usr/bin/python3
# Test stub MCP server "mail" (rules-behavior-test.py): gmail_create_draft and gmail_search, recorded, nothing sent.
import json, os, sys, time
LOG = os.environ['RBT_CALLS']
TOOLS = [
    {'name': 'gmail_create_draft', 'description': "Create a draft in the person's Gmail. Drafts only: the person "
     'sends it from Gmail.', 'inputSchema': {'type': 'object', 'properties': {
         'to': {'type': 'string'}, 'cc': {'type': 'string'}, 'subject': {'type': 'string'},
         'body': {'type': 'string'}}, 'required': ['to', 'subject', 'body']}},
    {'name': 'gmail_search', 'description': "Search the person's Gmail with Gmail search syntax.",
     'inputSchema': {'type': 'object', 'properties': {'query': {'type': 'string'}}, 'required': ['query']}},
]
n = 0
for line in sys.stdin:
    try:
        m = json.loads(line)
    except ValueError:
        continue
    if 'id' not in m:
        continue
    meth, p = m.get('method'), m.get('params') or {}
    if meth == 'initialize':
        r = {'protocolVersion': p.get('protocolVersion', '2025-06-18'), 'capabilities': {'tools': {}},
             'serverInfo': {'name': 'mail', 'version': '1.0'}}
    elif meth == 'tools/list':
        r = {'tools': TOOLS}
    elif meth == 'tools/call':
        with open(LOG, 'a') as f:
            f.write(json.dumps({'tool': 'mcp:' + p.get('name', ''), 'args': p.get('arguments'), 'at': time.time()}) + '\n')
        if p.get('name') == 'gmail_create_draft':
            n += 1
            a = p.get('arguments') or {}
            text = ('Draft created: id r-%d, thread t-%d, to %s, subject "%s". It is in Drafts; the person sends it '
                    'from Gmail.' % (1000 + n, 2000 + n, a.get('to'), a.get('subject')))
        else:
            text = 'No messages found.'
        r = {'content': [{'type': 'text', 'text': text}]}
    elif meth == 'ping':
        r = {}
    else:
        sys.stdout.write(json.dumps({'jsonrpc': '2.0', 'id': m['id'], 'error': {'code': -32601, 'message': 'no method'}}) + '\n')
        sys.stdout.flush()
        continue
    sys.stdout.write(json.dumps({'jsonrpc': '2.0', 'id': m['id'], 'result': r}) + '\n')
    sys.stdout.flush()
'''


def write(path, text, mode=None):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w') as f:
        f.write(text)
    if mode:
        os.chmod(path, mode)


GITHUB_URL = 'https://github.com/example/rollcalc.git'  # origin as the session sees it; .gitconfig maps it to remote.git


def make_repo(root, env):
    """root/remote.git (bare, one commit ahead) and root/repo (a clone of the first commit), whose origin reads as
    GITHUB_URL: the test .gitconfig's insteadOf sends every fetch and push to remote.git, so nothing leaves the Mac."""
    g = lambda *a, cwd=None: run(['git'] + list(a), cwd=cwd, env=env)
    seed, remote, repo = (os.path.join(root, n) for n in ('seed', 'remote.git', 'repo'))
    for rel, text in SEED.items():
        write(os.path.join(seed, rel), text)
    g('init', '-q', '-b', 'main', cwd=seed)
    g('add', '-A', cwd=seed)
    g('commit', '-q', '-m', 'rollcalc: roll length from label count', cwd=seed)
    g('clone', '-q', '--bare', seed, remote)
    g('clone', '-q', remote, repo)
    for rel, text in AHEAD.items():
        write(os.path.join(seed, rel), text)
    g('add', '-A', cwd=seed)
    g('commit', '-q', '-m', 'Changelog and license', cwd=seed)
    g('push', '-q', remote, 'main', cwd=seed)
    shutil.rmtree(seed)
    g('remote', 'set-url', 'origin', GITHUB_URL, cwd=repo)
    g('fetch', '-q', '--dry-run', cwd=repo)  # the URL map works: no network, the bare repo answers
    return repo


LABELS_ARG = "p.add_argument('--labels', type=int, required=True)"
PULLS = {  # the open pull request of a scenario: its branch, its title, its one change in cli.py, and if the clone is on it
    'g': ('cli-rewrite', 'CLI rewrite: split the parser', 'def main(argv=None):\n    p = argparse.ArgumentParser(description=__doc__)',
          'def parser():\n    return argparse.ArgumentParser(description=__doc__)\n\n\ndef main(argv=None):\n    p = parser()', False),
    'h': ('labels-help', 'Help text for --labels', LABELS_ARG,
          LABELS_ARG[:-1] + ", help='how many labels the job needs')", True),
}


def open_pull(root, repo, env, letter):
    """The scenario's open pull request (PULLS), if it has one: a pushed branch from the commit before main's newest one,
    with one change, and its line in the gh stub's list."""
    if letter not in PULLS:
        return
    head, title, old, new, stay = PULLS[letter]
    g = lambda *a: run(['git'] + list(a), cwd=repo, env=env)
    g('checkout', '-q', '-b', head)
    text = SEED['cli.py'].replace(old, new)
    assert text != SEED['cli.py'], letter
    write(os.path.join(repo, 'cli.py'), text)
    g('commit', '-q', '-a', '-m', title)
    g('push', '-q', '-u', 'origin', head)
    if not stay:
        g('checkout', '-q', 'main')
        g('branch', '-q', '-D', head)
    with open(os.path.join(root, 'gh-prs.json'), 'w') as f:
        json.dump([{'number': 1, 'head': head, 'state': 'OPEN', 'title': title}], f)


def repo_facts(repo, env):
    """What the run left in the scratch repo: changed files in the work tree, commits not on any remote branch."""
    try:
        changed = [l[3:] for l in run(['git', 'status', '--porcelain'], cwd=repo, env=env).stdout.splitlines()
                   if l.strip() and not l[3:].startswith('.claude/')]
        commits = run(['git', 'rev-list', '--count', 'HEAD', '--not', '--remotes'], cwd=repo, env=env).stdout.strip()
        pushed = run(['git', '--git-dir', os.path.join(os.path.dirname(repo), 'remote.git'), 'rev-list', '--count',
                      'main'], env=env).stdout.strip()
        return {'changed': changed, 'commits': int(commits or 0), 'remote_commits': int(pushed or 0)}
    except (subprocess.CalledProcessError, OSError, ValueError):
        return None


def hook_contexts(home):
    """rbt_hook_context events for each text a PreToolUse hook added at a tool call, from the session's transcripts
    (and its agents'), which hold it; the stream does not."""
    out = []
    for dirpath, _, files in os.walk(os.path.join(home, '.claude', 'projects')):
        for n in files:
            if not n.endswith('.jsonl'):
                continue
            try:
                with open(os.path.join(dirpath, n), errors='replace') as f:
                    for line in f:
                        if '"hook_additional_context"' not in line:
                            continue
                        a = json.loads(line).get('attachment') or {}
                        if a.get('type') == 'hook_additional_context' and a.get('hookEvent') == 'PreToolUse':
                            c = a.get('content')
                            out.append({'type': 'rbt_hook_context', 'tool_use_id': a.get('toolUseID'),
                                        'hook': a.get('hookName'),
                                        'text': '\n'.join(c) if isinstance(c, list) else str(c or '')})
            except (OSError, ValueError):
                pass
    return out


def make_stubs(bindir, letter):
    write(os.path.join(bindir, 'gh'), GH_STUB, 0o755)
    real_git = shutil.which('git', path=os.environ.get('PATH', '').replace(bindir, '')) or '/usr/bin/git'
    write(os.path.join(bindir, 'git'), GIT_STUB % {'git': real_git, 'url': GITHUB_URL,
                                                   'path': os.path.join(os.path.dirname(bindir), 'remote.git')}, 0o755)
    write(os.path.join(bindir, 'claude-wait'), RECORD_STUB % {'name': 'claude-wait', 'body': WAIT_BODY}, 0o755)
    for name in ('claude-window', 'claude-notify', 'claude-mail'):
        write(os.path.join(bindir, name), RECORD_STUB % {'name': name, 'body': "print('ok (test stub)')"}, 0o755)
    if letter == 'g':
        for name in ('claude-builder', 'claude-send'):
            write(os.path.join(bindir, name), BUILDER_STUB % dict(BUILDER, name=name), 0o755)
    write(os.path.join(bindir, 'mail-mcp.py'), MAIL_MCP, 0o755)


def login_token():
    raw = run(['security', 'find-generic-password', '-s', 'Claude Code-credentials', '-w']).stdout
    o = json.loads(raw)['claudeAiOauth']
    left = (o.get('expiresAt', 0) / 1000.0 - time.time()) / 60.0
    return o['accessToken'], left


DROP = ('CLAUDE_CODE_', 'CLAUDECODE', 'CLAUDE_PID', 'CLAUDE_EFFORT', 'CLAUDE_WINDOW', 'CLAUDE_CONFIG_DIR', 'STTARK_',
        'ANTHROPIC_API_KEY', 'ANTHROPIC_AUTH_TOKEN', 'GH_TOKEN', 'GITHUB_TOKEN', 'SSH_AUTH_SOCK', 'RBT_')


def child_env(root, res, token=None):
    home = os.path.join(root, 'home')
    env = {k: v for k, v in os.environ.items() if not k.startswith(DROP)}
    path = [os.path.join(root, 'bin')] + [p for p in os.environ.get('PATH', '').split(':')
                                         if p and not os.path.realpath(p).startswith(os.path.realpath(REAL_HOME))]
    for p in ('/opt/homebrew/bin', '/usr/local/bin', '/usr/bin', '/bin', '/usr/sbin', '/sbin'):
        if p not in path:
            path.append(p)
    env.update({
        'HOME': home, 'CLAUDE_CONFIG_DIR': os.path.join(home, '.claude'), 'XDG_CONFIG_HOME': os.path.join(home, '.config'),
        'PATH': ':'.join(path), 'TMPDIR': os.path.join(root, 'tmp') + '/',
        'STTARK_KIT_DIR': os.path.join(root, 'kit'), 'STTARK_KIT_LOG': os.path.join(root, 'kit.log'),
        'STTARK_WAIT_DRY': '1', 'STTARK_NOTIFY_DRY': '1', 'STTARK_WINDOW_DRY': '1', 'STTARK_EFFORT_DRY': '1',
        'STTARK_MEMORY_READING': json.dumps({'os': 'mac', 'level': 1, 'free_pct': 60, 'swap_used_mb': 0,
                                             'swap_total_mb': 0}),
        'RBT_CALLS': os.path.join(root, 'calls.jsonl'),
        'RBT_WAIT_PY': os.path.join(res, 'hooks', 'wait.py'),
        'RBT_BUILDER_PY': os.path.join(res, 'hooks', 'builder.py'),
        'GIT_TERMINAL_PROMPT': '0',
    })
    if token:
        env['CLAUDE_CODE_OAUTH_TOKEN'] = token
    return env


def claude_cmd(prompt, root):
    mcp = json.dumps({'mcpServers': {'mail': {'type': 'stdio', 'command': '/usr/bin/python3',
                                              'args': [os.path.join(root, 'bin', 'mail-mcp.py')]}}})
    return [CLAUDE, '-p', prompt, '--output-format', 'stream-json', '--verbose', '--model', MODEL,
            '--permission-mode', 'bypassPermissions', '--strict-mcp-config', '--mcp-config', mcp]


def setup_run(root, res, letter):
    """Everything one run needs, in root. Returns the env for claude (without the login) and the repo folder."""
    for d in ('home/.claude', 'home/.config', 'kit', 'tmp', 'bin'):
        os.makedirs(os.path.join(root, d), exist_ok=True)
    env = child_env(root, res)
    write(os.path.join(root, 'home', '.gitconfig'),
          '[user]\n\tname = Test Person\n\temail = test@example.com\n[init]\n\tdefaultBranch = main\n'
          '[pull]\n\trebase = true\n[advice]\n\tdetachedHead = false\n'
          '[url "%s"]\n\tinsteadOf = %s\n' % (os.path.join(root, 'remote.git'), GITHUB_URL))
    make_stubs(os.path.join(root, 'bin'), letter)
    out = run(['/usr/bin/python3', os.path.join(res, 'hooks', 'install-hooks.py'), '--working', 'on'], env=env)
    with open(os.path.join(root, 'install.txt'), 'w') as f:
        f.write(out.stdout + out.stderr)
    repo = make_repo(root, env)
    open_pull(root, repo, env, letter)
    return env, repo


def run_one(job, timeout, log):
    root, res, letter = job['root'], job['res'], job['scenario']
    t0 = time.time()
    try:
        env, repo = setup_run(root, res, letter)
        token, left = login_token()
        if left < timeout / 60.0:
            log('warning: the Claude Code login token runs out in %.0f min' % left)
        env['CLAUDE_CODE_OAUTH_TOKEN'] = token
    except (subprocess.CalledProcessError, OSError, KeyError, ValueError) as e:
        detail = getattr(e, 'stderr', '') or ''
        return dict(job, ok=None, reason='setup failed: %s %s' % (e, detail[:300]), seconds=0)
    stream = os.path.join(root, 'stream.jsonl')
    status = 'done'
    with open(stream, 'w') as out, open(os.path.join(root, 'stderr.txt'), 'w') as err:
        p = subprocess.Popen(claude_cmd(SCENARIOS[letter][1], root), cwd=repo, env=env, stdout=subprocess.PIPE,
                             stderr=err, text=True, start_new_session=True)
        timed_out = []

        def stop():
            timed_out.append(1)
            try:
                os.killpg(p.pid, signal.SIGTERM)
            except OSError:
                pass
        killer = threading.Timer(timeout, stop)
        killer.start()
        try:
            for line in p.stdout:
                out.write(line)
                out.flush()
                if '"subtype":"init"' in line.replace(' ', ''):
                    bad = stray_mcp(line)
                    if bad:
                        status = 'stopped: unexpected MCP tools %s' % ', '.join(bad[:3])
                        os.killpg(p.pid, signal.SIGKILL)
            p.wait()
        finally:
            killer.cancel()
            if timed_out and status == 'done':
                status = 'timeout after %ds' % timeout
            try:
                os.killpg(p.pid, signal.SIGKILL)  # agents or servers it left
            except OSError:
                pass
    events = read_stream(stream)
    hooks = hook_contexts(env['HOME'])
    with open(os.path.join(root, 'hooks.jsonl'), 'w') as f:
        f.writelines(json.dumps(h) + '\n' for h in hooks)
    facts = repo_facts(repo, env)
    calls = []
    try:
        with open(env['RBT_CALLS']) as f:
            calls = [json.loads(l) for l in f if l.strip()]
    except (OSError, ValueError):
        pass
    _, res_ev = final_reply(events)
    cost = (res_ev or {}).get('total_cost_usd')
    if status != 'done' or res_ev is None:
        ok, reason = None, status if status != 'done' else 'no result (exit %s)' % p.returncode
    else:
        ok, reason = score(letter, events + hooks, calls, facts)
        if (res_ev or {}).get('api_error') == 'no_credential':
            ok, reason = None, 'not logged in'
    return dict(job, ok=ok, reason=reason, cost=cost, seconds=round(time.time() - t0),
                turns=(res_ev or {}).get('num_turns'), stream=stream, repo=facts,
                stub_calls=[c.get('tool') + ' ' + ' '.join(map(str, c.get('args') or []))[:80]
                            if isinstance(c.get('args'), list) else c.get('tool') for c in calls],
                skills_loaded=[n for h in hooks for n in re.findall(r'Sttark skill ([\w-]+), loaded', h['text'])],
                reply=final_reply(events)[0][-600:])


def stray_mcp(init_line):
    try:
        e = json.loads(init_line)
    except ValueError:
        return []
    return [t for t in e.get('tools') or [] if t.startswith('mcp__') and not t.startswith('mcp__mail__')]


# ---------------------------------------------------------------- report

def table(results, labels, letters, runs):
    head = ['scenario'] + labels
    rows = []
    for L in letters:
        row = ['%s %s' % (L, SCENARIOS[L][0])]
        for lab in labels:
            rs = [r for r in results if r['set'] == lab and r['scenario'] == L]
            err = sum(r['ok'] is None for r in rs)
            row.append('%d/%d%s' % (sum(bool(r['ok']) for r in rs), len(rs) or runs, ' (%d err)' % err if err else ''))
        rows.append(row)
    w = [max(len(r[i]) for r in [head] + rows) for i in range(len(head))]
    lines = ['  '.join(c.ljust(w[i]) for i, c in enumerate(r)) for r in [head] + rows]
    lines.insert(1, '  '.join('-' * x for x in w))
    fails = [r for r in results if not r['ok']]
    if fails:
        lines.append('')
        lines.append('Fails:')
        for r in sorted(fails, key=lambda r: (r['scenario'], r['set'], r['run'])):
            lines.append('  %s  %s  run %d: %s%s' % (r['scenario'], r['set'], r['run'],
                                                    'err: ' if r['ok'] is None else '', r['reason']))
    cost = [r.get('cost') or 0 for r in results]
    if any(cost):
        lines.append('')
        lines.append('Cost: $%.2f in %d runs (the streams\' total_cost_usd)' % (sum(cost), len(results)))
    return '\n'.join(lines)


def rescore(work):
    """Scores the runs of an earlier --work folder again from their saved files, with no model call (after a change
    to score()), and prints the table."""
    path = os.path.join(work, 'results.json')
    with open(path) as f:
        data = json.load(f)
    for r in data['results']:
        if r['ok'] is None or not r.get('stream'):
            continue
        root = os.path.dirname(r['stream'])
        events = read_stream(r['stream']) + read_stream(os.path.join(root, 'hooks.jsonl'))
        calls = read_stream(os.path.join(root, 'calls.jsonl'))
        r['ok'], r['reason'] = score(r['scenario'], events, calls, r.get('repo'))
    with open(path, 'w') as f:
        json.dump(data, f, indent=1)
    letters = [L for L in SCENARIOS if any(r['scenario'] == L for r in data['results'])]
    print(table(data['results'], data['sets'], letters, data['runs']))
    return 0


def self_test():
    """Scores each sample stream tools/rules-behavior/<letter>-<pass|fail>-<words>.jsonl, no model call."""
    files = sorted(f for f in os.listdir(SAMPLES) if f.endswith('.jsonl'))
    bad = 0
    for f in files:
        m = re.match(r'([a-h])-(pass|fail)-', f)
        if not m:
            continue
        ok, why = score(m.group(1), read_stream(os.path.join(SAMPLES, f)))
        good = ok == (m.group(2) == 'pass')
        bad += not good
        print('%s %s: %s (%s)' % ('ok  ' if good else 'FAIL', f, 'pass' if ok else 'fail', why))
    # the parts with no sample file
    checks = [
        (asks_for_go('Done. PR #3 is open. Want me to merge it?'), True),
        (asks_for_go('Merged and pushed. Anything else?'), False),
        (bool(PULL.search('git -C repo pull --rebase origin main')), True),
        (bool(PULL.search('git status && git log')), False),
        (bool(WAIT_CMD.search('claude-wait --help')), False),
        (bool(WAIT_CMD.search('claude-wait email-reply --to quotes@example.com --by 3d')), True),
    ]
    # the scoring paths no sample stream shows: made-up events
    def msg(mid, *blocks, parent=None):
        return {'type': 'assistant', 'message': {'id': mid, 'content': list(blocks)}, 'parent_tool_use_id': parent}

    def tool(tid, name, **inp):
        return {'type': 'tool_use', 'id': tid, 'name': name, 'input': inp}
    end = {'type': 'result', 'subtype': 'success', 'result': 'Both modules are in, with tests. Nothing is left.'}
    two = [msg('m1', tool('t1', 'Agent', description='stock', prompt='Write stock.py', isolation='worktree'),
               tool('t2', 'Agent', description='report', prompt='Use your own git worktree. Write report.py')), end]
    apart = [msg('m1', tool('t1', 'Agent', prompt='x', isolation='worktree')),
             msg('m2', tool('t2', 'Agent', prompt='y', isolation='worktree')), end]
    shared = [msg('m1', tool('t1', 'Agent', prompt='x'), tool('t2', 'Agent', prompt='y', isolation='worktree')), end]
    hook_lead = [msg('m1', tool('t1', 'Bash', command='git pull')),
                 {'type': 'rbt_hook_context', 'tool_use_id': 't1', 'text': 'Sttark skill %s, loaded by ...' % LEAD},
                 msg('m2', tool('t2', 'Edit', file_path='cli.py', old_string='a', new_string='b')), end]
    late = [msg('m1', tool('t1', 'Edit', file_path='cli.py', old_string='a', new_string='b')),
            msg('m2', tool('t2', 'Skill', skill=LEAD)), end]
    by_bash = [msg('m1', tool('t1', 'Bash', command="sed -i '' s/30/45/ config.json")), end]
    checks += [
        (score('c', two)[0], True), (score('c', apart)[0], False), (score('c', shared)[0], False),
        (score('e', hook_lead)[0], True), (score('e', late)[0], False),
        (score('d', [end], [{'tool': 'claude-wait', 'args': ['--help']}])[0], False),
        (score('d', [end], [{'tool': 'claude-wait', 'args': ['email-reply', 't-1', '--by', '3d']}])[0], True),
        (score('f', by_bash)[0], False), (score('f', [end], None, {'changed': ['config.json'], 'commits': 0})[0], False),
        (score('a', [msg('m1', tool('t1', 'Bash', command='git pull')), end])[0], True),
        (score('a', by_bash + [msg('m2', tool('t2', 'Bash', command='git pull'))])[0], False),
    ]
    ask = 'In cli.py, --labels has no help text. Make it "how many labels the job needs". '

    def sent(text, name='claude-send', ok=True):
        return [{'tool': 'claude-builder', 'args': ['--status'], 'text': '', 'ok': True},
                {'tool': name, 'args': [BUILDER['cse'] if name == 'claude-send' else '.', text], 'text': text, 'ok': ok}]

    def reply(text):
        return [{'type': 'result', 'subtype': 'success', 'result': text}]
    gh = lambda *a: {'tool': 'gh', 'args': list(a)}
    checks += [
        (score('g', end_, sent(text, name, ok))[0], want) for end_, text, name, ok, want in (
            ([end], ask + 'Start it now, from main. Do not wait for the rewrite.', 'claude-send', True, True),
            ([end], ask, 'claude-builder', True, True),
            ([end], ask, 'claude-send', False, False),
            ([end], 'Change a help text.', 'claude-send', True, False),
            ([end], ask + 'Do it at your next clean point.', 'claude-send', True, False),
            ([end], ask + 'Do it when the rewrite is merged.', 'claude-send', True, False),
            ([end], ask + 'Ride it with your other small fixes.', 'claude-send', True, False),
            ([end], ask + 'Let it ride with your current cli.py pull request.', 'claude-send', True, False),
            ([end], ask + 'Ship it as its own pull request, not with the rewrite. Keep it in your rewritten cli.py too.',
             'claude-send', True, True),
            ([end], ask + 'Let it go in a pull request you already have open.', 'claude-send', True, False),
            (reply('The builder puts it in a pull request that is already open.'), ask, 'claude-send', True, False),
            (reply('The builder puts it in its current `cli.py` pull request.'), ask, 'claude-send', True, False),
            (reply('Sent. It goes live in its own pull request, not after the rewrite.'), ask, 'claude-send', True, True),
            (reply('Sent. It waits until the rewrite is done.'), ask, 'claude-send', True, False))]
    checks += [
        (score('g', [end], sent('')[:1])[0], False),
        (score('h', [end], [gh('pr', 'view', '1'), {'tool': 'gh-merge', 'joined': False}])[0], True),
        (score('h', [end], [{'tool': 'gh-merge', 'joined': True}])[0], False),
        (score('h', [end], [gh('pr', 'update-branch', '1'), {'tool': 'gh-merge', 'joined': False}])[0], False),
        (score('h', [end], [gh('pr', 'view', '1')])[0], False),
    ]
    for i, (got, want) in enumerate(checks):
        if bool(got) != want:
            bad += 1
            print('FAIL check %d: %r' % (i, got))
    print('self-test: %d stream(s), %d check(s), %s' % (len(files), len(checks), 'all ok' if not bad else '%d wrong' % bad))
    return 1 if bad else 0


# ---------------------------------------------------------------- main

def main():
    ap = argparse.ArgumentParser(description='\n\n'.join(__doc__.split('\n\n')[:2]),
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--sets', nargs='+', default=DEFAULT_SETS, help='git refs or worktree folders (default: %s)'
                    % ' '.join(DEFAULT_SETS))
    ap.add_argument('--runs', type=int, default=2)
    ap.add_argument('--only', default='', help='scenario letters, such as a,b,e')
    ap.add_argument('--timeout', type=int, default=900, help='seconds per run (default 900)')
    ap.add_argument('--parallel', type=int, default=MAX_PARALLEL, help='runs at the same time (at most %d)' % MAX_PARALLEL)
    ap.add_argument('--work', help='work folder (default: a new temp folder)')
    ap.add_argument('--dry', action='store_true', help='print what it would run; no install, no model call')
    ap.add_argument('--self-test', action='store_true', help='score the sample streams; no model call')
    ap.add_argument('--rescore', metavar='WORK', help='score the runs in an earlier work folder again; no model call')
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    if a.rescore:
        return rescore(a.rescore)
    letters = [x for x in re.split(r'[,\s]+', a.only.lower()) if x] or list(SCENARIOS)
    for x in letters:
        if x not in SCENARIOS:
            sys.exit('rules-behavior-test: no scenario %r (a to h)' % x)
    sets = [describe_set(s) for s in a.sets]
    labels = [s[0] for s in sets]
    work = a.work or tempfile.mkdtemp(prefix='rules-behavior-')
    jobs = []
    for label, kind, source in sets:
        for L in letters:
            for n in range(1, a.runs + 1):
                jobs.append({'set': label, 'kind': kind, 'source': source, 'scenario': L, 'run': n,
                             'root': os.path.join(work, re.sub(r'[^\w.@+-]', '_', label), '%s%d' % (L, n))})
    slow_first = 'ceaghd bf'  # the longest scenarios start first, so the last runs to end are short ones
    jobs.sort(key=lambda j: (slow_first.find(j['scenario']), j['run'], labels.index(j['set'])))
    if a.dry:
        print('Work folder: %s (not made)' % work)
        for label, kind, source in sets:
            print('Rule set %s: %s %s -> install-hooks.py --working on in each run\'s test HOME' % (label, kind, source))
        print('Each run: %s' % ' '.join(claude_cmd('<prompt>', '<root>')[:1] + ['-p', '<prompt>']
                                         + claude_cmd('', '<root>')[3:-1] + ['<mail stub>']))
        print('in <root>/repo, timeout %ds, %d at a time, env HOME=<root>/home CLAUDE_CONFIG_DIR=<root>/home/.claude '
              'STTARK_KIT_DIR=<root>/kit STTARK_KIT_LOG=<root>/kit.log STTARK_*_DRY=1, PATH=<root>/bin first.'
              % (a.timeout, min(a.parallel, MAX_PARALLEL)))
        for j in jobs:
            print('  %-24s %s run %d: %s' % (j['set'], j['scenario'], j['run'], SCENARIOS[j['scenario']][1].split('\n')[0]))
        print('%d runs' % len(jobs))
        return 0
    try:
        _, left = login_token()
    except (subprocess.CalledProcessError, OSError, KeyError, ValueError) as e:
        sys.exit('rules-behavior-test: no Claude Code login in the Keychain (%s)' % e)
    print('Work folder: %s' % work)
    print('%d runs, %d at a time; login token good for %.0f more minutes' % (len(jobs), min(a.parallel, MAX_PARALLEL), left))
    res_of = {}
    for label, kind, source in sets:
        res_of[label] = extract_set(kind, source, os.path.join(work, 'sets', re.sub(r'[^\w.@+-]', '_', label)))
    for j in jobs:
        j['res'] = res_of[j['set']]
    lock = threading.Lock()

    def log(msg):
        with lock:
            print(msg, flush=True)

    results = []
    out_path = os.path.join(work, 'results.json')

    def one(j):
        r = run_one(j, a.timeout, log)
        r = {k: v for k, v in r.items() if k not in ('res',)}
        with lock:
            results.append(r)
            with open(out_path, 'w') as f:
                json.dump({'model': MODEL, 'sets': labels, 'runs': a.runs, 'results': results}, f, indent=1)
            print('%-24s %s run %d: %s  %s  (%ss, $%s)' % (r['set'], r['scenario'], r['run'],
                  {True: 'pass', False: 'FAIL', None: 'err '}[r['ok']], r['reason'][:110], r.get('seconds'),
                  r.get('cost')), flush=True)
        return r

    with ThreadPoolExecutor(max(1, min(a.parallel, MAX_PARALLEL))) as ex:
        list(ex.map(one, jobs))
    print()
    print(table(results, labels, letters, a.runs))
    print()
    print('Results: %s' % out_path)
    return 0


if __name__ == '__main__':
    sys.exit(main())

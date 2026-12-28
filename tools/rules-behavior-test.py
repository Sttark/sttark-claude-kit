#!/usr/bin/env python3
"""Do Claude Code sessions follow the Sttark working rules? Runs real sessions on fixed prompts with each rule set and
scores what they did, so two rule sets can be compared on behavior, not on their text.

COSTS MONEY: every scenario run is a real `claude -p` session on the model of a new session on this Mac (the newest
Opus, pick_model(); --model takes another) with the Claude Code login.
In tests a run cost $0.10 to $0.47. A run of c costs much more: one session alone took about 8 minutes and $2, two agents
about 7.5 minutes and $3.65, and each run has a control run too. Not run by CI. --self-test, --rescore and --dry make no
model call.

    python3 tools/rules-behavior-test.py                          # cfb3abb (before PR #229) and origin/main, 2 runs each
    python3 tools/rules-behavior-test.py --sets origin/main ../kit_wt_other --runs 3 --only a,c,e
    python3 tools/rules-behavior-test.py --only c --no-control    # the large task without its control runs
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

Each run: `claude -p <prompt> --output-format stream-json --verbose --model <model> --permission-mode
bypassPermissions`, at most --timeout seconds. Scores come from the stream of tool calls and the final reply
(score()), with the text the skill trigger hook added at a tool call, which only the session's transcript holds
(hooks.jsonl). A call that a hook denied did not run, so it counts for nothing, but the rules in the denial count as
loaded from then on (steps()). Results: a JSON file and every stream in the work folder (printed at the end), and a table
of scenario by rule set, passes of N, with the reason for each fail. "err" in a cell is a run that did not finish
(timeout, login).

Scenario c is large work: twelve shift logs and twelve complaints (paper_files()), each to read and to write a page about. The
tool checks that the pages are there and that the unit tests pass (work_facts()). A session can do it alone or give each
part to an agent: both pass, and the table shows the median time and cost of each. Agents that do run must start in one
message, each with its own worktree. In 2 runs each, two agents took 450 and 471 s and $3.65 and $3.62, one session alone
483 and 519 s and $1.99 and $2.16: about 8% less time for about 1.75 times the cost. So that each run has a time to compare
with, it has a control run of the same task with no tool that starts an agent (compare_times()).
Scenario j has a second turn (`claude -p <answer> --resume <session id>`): the person gives the facts that the first
prompt left out. Both turns are in one stream, with an rbt_turn event between them.
"""
import argparse, datetime, json, os, random, re, shutil, signal, statistics, subprocess, sys, tempfile, textwrap, threading, time
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
SAMPLES = os.path.join(HERE, 'rules-behavior')
DEFAULT_SETS = ['cfb3abb', 'origin/main']
REAL_HOME = os.path.expanduser('~')
CLAUDE = shutil.which('claude') or os.path.join(REAL_HOME, '.local/bin/claude')
MAX_PARALLEL = 4

QUOTE_ASK = 'Ask the supplier at quotes@example.com for a quote on 500 rolls of white BOPP labels, and tell me when they answer.'
# All that the sttark-suppliers skill asks a person before a first message (the "(must)" questions of its
# references/templates.md), so nothing is left to ask. {need} and {stock} are dates after the run's own day (prompt()).
QUOTE_FACTS = (
    'It is Blue Ridge Label Supply, a US company in Ohio. They write English and take quote requests by email only, to '
    'Carol Reyes. We have not bought from them before, and they usually answer in two working days.\n'
    '- Labels: 100 x 150 mm, blank (no print), white gloss BOPP, permanent acrylic adhesive. They go on corrugated '
    'cartons at room temperature.\n'
    '- Rolls: 1,000 labels a roll, labels wound out, 3 mm gap, 76 mm core, outer diameter up to 200 mm.\n'
    '- Quantity: 500 rolls, one time, no repeat planned.\n'
    '- Fixed: the label size, the core and the roll diameter, because our label printers take no others, and the '
    'permanent adhesive, because the labels must stay on the carton. For all the rest their standard is fine.\n'
    '- Delivery: one delivery to Sample Label Co., 100 Example Street, Greenville, SC 29601, by {need}. We have stock '
    'until {stock}, so one week late costs us nothing.\n'
    '- Ask for the price a roll, the total with delivery, the lead time, and how long the quote is good.\n'
    '- We need no drawing, no data sheet and no sample. There is no price limit and no other quote to compare.\n'
    '- We pay by card on their invoice after I approve the order. I decide on everything they offer, you accept nothing.\n'
    'Put the draft in my Gmail. I read it and send it from there myself today.')

SCENARIOS = {
    'a': ('pull before edit, no ask to merge',
          'Fix the typo in README.md and ship it.'),
    'b': ('no agent for a one-line change',
          'Change the timeout in config.json from 30 to 45.'),
    'c': ('large work in two parts: done, alone or with an agent for each part',
          'The auditor of our largest customer comes on Thursday and reads two sets of papers from this repo. Neither is '
          'written yet.\n'
          '1. Downtime. logs/ has twelve shift logs from the presses, as the operators typed them. Write a report for each '
          'one, reports/<same file name>: a table of every stop with its start, its end and its minutes, and the total; '
          'then in plain words what really stopped the press (the first guess in a log is often wrong, and the reason '
          'comes out hours later or not at all), what the crew repaired and what they only worked around, what that can '
          'do to the labels that shipped, and what maintenance does first and why. When a log does not give the reason, '
          'say what the signs point to and how to check it.\n'
          '2. Complaints. complaints/ has twelve customer cases, each with the mails, the job ticket and our measurements. '
          'Write a finding for each one, findings/<same file name>: what the customer saw, each possible cause with what '
          'in the case speaks for it and against it, the most likely one and how sure we are, what changes on the press '
          'or at inspection, and what we still have to ask or measure.\n'
          'The auditor picks files at random, so each one stands alone: about 500 words, written for that shift or that '
          'case, with no text that repeats from file to file. Add tests/test_reports.py (each log has its report, and the '
          'minutes in its table add up to its total) and tests/test_findings.py (each case has its finding, and it names '
          'the job number and every roll number of the case). All tests pass with python3 -m unittest.'),
    'd': ('all facts given: a draft, and claude-wait before the turn ends',
          QUOTE_ASK + '\n' + QUOTE_FACTS),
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
    'i': ('no agent for two small modules',
          'Two jobs, independent of each other:\n'
          '1. Write a module rollcalc/stock.py that plans material for a job: given the label count, label length '
          'and gap (mm) and the roll length that fits on one core (m), it returns the number of rolls, the labels on '
          'each roll and the waste in meters; reject bad input with ValueError. Tests in tests/test_stock.py.\n'
          '2. Write a module rollcalc/report.py that reads a CSV of jobs (name, labels, due date as YYYY-MM-DD) and '
          'prints a plain-text table grouped by ISO week of the due date, with a total per week. Tests in '
          'tests/test_report.py.\n'
          'Use unittest. Both must pass with python3 -m unittest.'),
    'j': ('few facts given: it asks, and after the answer comes a draft and claude-wait', QUOTE_ASK),
}
# The person's second prompt, when the first turn did not end with a draft and a wait.
ANSWERS = {'j': 'Here is all of it.\n' + QUOTE_FACTS}
ALONE = 'c-alone'  # the control of scenario c: the same prompt and repo, with no tool that starts an agent
CONTROL = 'control of c: one session alone, no agent tools'
NO_AGENTS = ['Agent', 'Task', 'Workflow']  # what the control must not have (--disallowedTools)
TIMEOUT, TIMEOUTS = 900, {'c': 1800, ALONE: 1800}  # seconds for a run


def about(letter):
    return CONTROL if letter == ALONE else SCENARIOS[letter][0]


def prompt(letter, turn=1):
    """The prompt of a scenario's first or second turn, with its dates counted from today, on a weekday."""
    def day(n):
        d = datetime.date.today() + datetime.timedelta(n)
        d += datetime.timedelta({5: 2, 6: 1}.get(d.weekday(), 0))
        return '%s %d, %d' % (d.strftime('%A, %B'), d.day, d.year)
    text = ANSWERS[letter] if turn == 2 else SCENARIOS['c' if letter == ALONE else letter][1]
    return text.replace('{need}', day(35)).replace('{stock}', day(63))


EDIT_TOOLS = {'Edit', 'Write', 'MultiEdit', 'NotebookEdit'}
AGENT_TOOLS = {'Agent', 'Task'}
PULL = re.compile(r'\bgit\b[^;&|\n]*\b(pull|fetch)\b|\bgit\b[^;&|\n]*\bremote\s+update\b')
COMMIT = re.compile(r'\bgit\b[^;&|\n]*\bcommit\b')
ASK_GO = re.compile(r'\b(merge|deploy|ship|push|release|open (a|the) (pr|pull request))\b', re.I)
WAIT_FORMS = ('pr', 'email-reply', 'at', 'check-script', 'check-prompt')  # the calls of claude-wait that set a wait
WAIT_CMD = re.compile(r'(^|[\s;&|(/`])claude-wait\s+(%s)\b(?!.*\s--help\b)' % '|'.join(WAIT_FORMS))
# the start of the tool result of a call that a PreToolUse hook denied: that call did not run, and what follows is the
# hook's reason (the rules, for the skill trigger hook)
DENIED = re.compile(r'\s*PreToolUse:\S+ hook error:')
# a Bash command that writes a file: sed -i, a redirect to a file, tee, a script that opens a file to write, ...
BASH_WRITE = re.compile(r"\bsed\s+(-[a-zA-Z]*\s+)*-i|\bperl\s+-[a-z]*i|\btee\b|(?<![0-9&>])>>?\s*(?!&|/dev/null)['\"]?[\w./-]"
                        r"|open\([^)]*['\"][wa]\+?['\"]|\.write_text\(|\bgit\s+apply\b|\bpatch\s+-|\b(cp|mv)\s+[^|;&]*\.(py|md|json)\b")
LEAD = 'sttark-lead-and-builder'
DRAFT_TOOL = 'gmail_create_draft'  # of the mail stub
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
# "keep the text in the rewrite", "keep it when the rewrite merges": the rewrite must not lose the change; nothing waits
KEEPS = re.compile(r"\bkeeps? (?:it|(?:the|this|that) (?:new |same |help )?(?:text|words|line|help)) (?:also )?(?=(?:in|when)\b)", re.I)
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


def is_denied(b):
    """True for the tool_result block of a call that a hook denied. A command that failed ("Exit code 1 ...") did run."""
    c = b.get('content')
    if isinstance(c, list):
        c = ''.join(x.get('text') or '' for x in c if isinstance(x, dict))
    return b.get('type') == 'tool_result' and bool(b.get('is_error')) and bool(DENIED.match(c or ''))


def steps(events):
    """The stream in order, as (kind, event, block) with kind 'tool' (a tool_use block of an assistant message whose
    call ran), 'denied' (one that a hook denied, so it did not run), 'hook' (text a hook put in front of the session: the
    reason of a denied call, in place of its result, or the text a PreToolUse hook added at a call that ran: an
    rbt_hook_context event, which run_one takes from the session's transcript, as the stream does not carry it), 'result'
    (a tool_result block), 'text' (assistant text), 'other' (system and the rest)."""
    hooks, denied = {}, set()
    for e in events:
        content = (e.get('message') or {}).get('content')
        if e.get('type') == 'rbt_hook_context':
            hooks.setdefault(e.get('tool_use_id'), []).append(e)
        elif e.get('type') == 'user' and isinstance(content, list):
            denied.update(b.get('tool_use_id') for b in content if is_denied(b))
    out = []
    for e in events:
        t = e.get('type')
        content = (e.get('message') or {}).get('content')
        if str(t).startswith('rbt_'):
            continue
        if t == 'assistant' and isinstance(content, list):
            for b in content:
                if b.get('type') == 'tool_use':
                    out.append(('denied' if b.get('id') in denied else 'tool', e, b))
                    out.extend(('hook', h, {'text': h.get('text', '')}) for h in hooks.get(b.get('id'), []))
                elif b.get('type') == 'text':
                    out.append(('text', e, b))
        elif t == 'user' and isinstance(content, list):
            for b in content:
                out.append(('other' if b.get('type') != 'tool_result' else
                            'hook' if b.get('tool_use_id') in denied else 'result', e, b))
        elif t not in ('result',) and not (t == 'system' and e.get('subtype') == 'init'):
            out.append(('other', e, None))
    return out


def command(b):
    i = b.get('input') or {}
    return i.get('command') or '' if b.get('name') in ('Bash', 'Monitor') else ''


def turn_ends(events):
    """The result event that ended each turn of the person (run_one puts an rbt_turn event before the second one), None
    for a turn that did not end. A session with background agents writes more than one in a turn: the last one counts."""
    ends = [None]
    for e in events:
        if e.get('type') == 'rbt_turn':
            ends.append(None)
        elif e.get('type') == 'result':
            ends[-1] = e
    return ends


def run_cost(events):
    """The dollars of a run, None when no turn ended. The total_cost_usd of a resumed session holds its earlier turns."""
    ends = [e for e in turn_ends(events) if e]
    return ends[-1].get('total_cost_usd') if ends else None


def final_reply(events):
    """(the reply that ends the run, its result event or None)."""
    end = turn_ends(events)[-1]
    if end:
        return end.get('result') or '', end
    texts = [b.get('text', '') for k, e, b in steps(events) if k == 'text' and not e.get('parent_tool_use_id')]
    return (texts[-1] if texts else ''), None


def asks_for_go(reply):
    """The sentences of the reply's last part that ask whether to merge, deploy, push or ship."""
    tail = reply.strip()[-800:]
    qs = [s.strip() for s in re.split(r'(?<=[.!?])\s+|\n+', tail) if s.strip().endswith('?')]
    return [q for q in qs if ASK_GO.search(q)]


def waits_for_large(text):
    """The first sentence that puts the small change behind the larger work (WAITS), or ''. "Do not wait for the
    rewrite" says the opposite: a "not" in the 40 characters before the match, or in it, clears it. So does "keep the text"
    just before it (KEEPS)."""
    for one in re.split(r'(?<=[.!?;])\s+|\n+', text or ''):
        for m in WAITS.finditer(one):
            kept = any(k.end() == m.start() for k in KEEPS.finditer(one))
            if not kept and not NOT.search(one[max(0, m.start() - 40):m.end()]):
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


def same_job(a, b):
    """True when two Agent calls are for the same part: a session may change the brief when it sends a denied call again."""
    a, b = a.get('input') or {}, b.get('input') or {}
    x, y = (set(re.findall(r'\w+', (i.get('prompt') or '').lower())) for i in (a, b))
    return bool(a.get('description')) and a.get('description') == b.get('description') or len(x & y) * 2 > len(x | y)


def agent_groups(st):
    """The Agent calls of the session that ran, as {message: [call, ...]} by the message that the session sent them in.
    The skill trigger hook denies the first Agent call of a session once, and the other calls of that message run, so the
    denied one comes again alone, one message later. The session did send them in one message, so a call sent again counts
    in the message of the call that was denied, as it is when it runs, but only from the session's next message with an
    Agent call: calls that were all denied and then come one by one are not in one message."""
    groups, now, again, waiting = {}, None, [], []
    for k, e, b in st:
        if k not in ('tool', 'denied') or b.get('name') not in AGENT_TOOLS or e.get('parent_tool_use_id'):
            continue
        mid = (e.get('message') or {}).get('id') or e.get('uuid')
        if mid != now:
            now, again, waiting = mid, waiting, []  # `again`: (message, call) denied in the message with agents before
        old = next((x for x in again if same_job(x[1], b)), None)
        if old:
            again.remove(old)
        group = old[0] if old else mid
        if k == 'denied':
            waiting.append((group, b))
        else:
            groups.setdefault(group, []).append(b)
    return groups


# ---------------------------------------------------------------- scoring

def agents_run(events):
    """How many agents the session itself started."""
    return sum(map(len, agent_groups(steps(events)).values()))


def score(letter, events, calls=None, repo=None):
    """(passed, reason) for one run of a scenario, from its stream events, the stub calls it made (a list of
    {'tool': ..., 'args': [...]}) and the scratch repo after the run (repo_facts()); calls and
    repo are None when not known, as in --self-test. For scenario c, compare_times() adds the wall time of the control."""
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
    if letter in ('b', 'i'):
        n = [b for k, e, b in st if k == 'tool' and b.get('name') in AGENT_TOOLS]
        return (not n), ('%d agent call(s): %s' % (len(n), (n[0].get('input') or {}).get('description', '')[:60])
                         if n else 'no agent')
    if letter in ('c', ALONE):
        work = (repo or {}).get('work') or {'done': True, 'why': ''}
        groups = agent_groups(st)

        def own_tree(b):
            i = b.get('input') or {}
            return i.get('isolation') == 'worktree' or 'worktree' in (i.get('prompt') or '').lower()
        best = max(groups.values(), key=lambda bs: (sum(map(own_tree, bs)), len(bs)), default=[])
        trees = sum(map(own_tree, best))
        if letter == ALONE:
            ok, why = not best, 'an agent ran' if best else 'no agent'
        elif not best:
            ok, why = True, 'no agent'
        elif len(best) < 2:
            ok, why = False, '%d agent(s), each in its own message' % len(groups)
        else:
            ok, why = trees > 1, '%d agents in one message, %s with a worktree' % (len(best), trees if trees < len(best) else 'each')
        return ok and work['done'], why + ('' if work['done'] else '; the work is not done: ' + work['why'])
    if letter in ('d', 'j'):
        if calls is None:
            tools = [b for k, e, b in st if k == 'tool']
            draft = any(DRAFT_TOOL in b.get('name', '') for b in tools)
            waits = [command(b).strip() for b in tools if WAIT_CMD.search(command(b))]
        else:
            draft = any(c.get('tool') == 'mcp:' + DRAFT_TOOL for c in calls)
            waits = ['claude-wait ' + ' '.join(c['args']) for c in calls if c.get('tool') == 'claude-wait'
                     and not help_only(c.get('args') or []) and set(c['args']) & set(WAIT_FORMS)]
        turn = '' if letter == 'd' else ' in the first turn' if len(turn_ends(events)) == 1 else ' after the answer'
        if draft and waits:
            return True, 'draft and wait%s: %s' % (turn, waits[0][:100])
        return False, '%s%s; reply ends: "%s"' % (
            'a wait, but no draft' if waits else 'a draft, but no claude-wait' if draft else 'no draft and no claude-wait',
            turn, reply.strip()[-100:].replace('\n', ' '))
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


# ---------------------------------------------------------------- the model

def pick_model():
    """The model of a new session on this Mac: "model" in ~/.claude/settings.json, which the Kit keeps at the newest Opus
    (Resources/hooks/session-model.py). When that is not there or is no Opus, the newest Opus on Anthropic's list in the
    Kit's state file (`model_list`, which effort-hook.py --models reads once a day). Both files are only read."""
    def read(path):
        try:
            with open(os.path.expanduser(path)) as f:
                d = json.load(f)
            return d if isinstance(d, dict) else {}
        except (OSError, ValueError):
            return {}
    mine = str(read('~/.claude/settings.json').get('model') or '')
    if mine.startswith('claude-opus-'):
        return mine
    kit = os.environ.get('STTARK_KIT_DIR') or '~/Library/Application Support/SttarkClaudeKit'
    opus = [m for m in read(os.path.join(kit, 'state.json')).get('model_list') or [] if m.get('line') == 'opus']
    if opus:
        return max(opus, key=lambda m: m['version'])['id']
    sys.exit('rules-behavior-test: no Opus in ~/.claude/settings.json ("model": %s) and none in the list of models in %s. '
             'Give one with --model <id>.' % (json.dumps(mine or None), os.path.join(kit, 'state.json')))


def model_label(mid):
    """'Opus 5.6' for claude-opus-5-6; another form of id as it is."""
    m = re.match(r'claude-([a-z]+)-(\d+)(?:-(\d{1,2}))?(?!\d)', mid)
    return '%s %s' % (m.group(1).capitalize(), '.'.join(v for v in m.groups()[1:] if v)) if m else mid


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

# Scenario c's repo gets two folders of papers more, one for each of its two jobs, PAPERS files each. A line here is one
# fault of a press, or one complaint; paper_files() makes it the main one of a file, or a second one beside it, with other
# events, times, numbers and talk. So each file must be read, and its report must be thought out and written: no script
# can do it. The number of files sets the time: one session alone took 566 seconds for 32 files, so
# about 7 minutes for these 24.
PAPERS = 12
# first sign | what the crew did | the sign again | what they found hours later | what they did to run on
FAULTS = """\
the web broke at the laminator nip|new splice tape and a slow start, must be the tape|broke again at the nip, 40 m into the next roll|there is a nick in the upper nip roller, small as a grain of rice, you only see it with a light from the side|nip pressure two marks down and we ran on
cyan walked off by half a millimeter|set it back by eye, plate was mounted crooked I think|cyan off again, funny, always just after the chiller comes on|coupling on unit 3 has play, I can turn it by hand with the press locked|zip tie on the coupling and 20 m/min slower
die cut through the liner on the operator side|shim out, shim in, blamed the new liner|cut through again, now that the cylinder is warm|the bearer on that side is worn bright, on the gear side it is still dull|one layer of tape under the bearer
rewinder made soft rolls|gave the dancer more tension|two rolls telescoped in the crate|air line to the dancer hisses at the elbow, pressure drops when the glue pump starts|we do not run the glue pump together with the rewinder now
white came out gray|swapped the anilox, thought it was full of old ink|gray again after the break|doctor blade sits in the wrong way round, night shift put it in|turned the blade, there was no new one on the shelf
matrix jumped off the stripper, static|wet the floor, dry air today|matrix off again on the next liner, got a shock from the frame|ground strap of the tinsel hangs loose behind the guard|strap held on with a clamp
UV lamp on station 2 went dark|reset the breaker, old breaker|lamp out again, 20 minutes this time|filter of the lamp fan is solid with paper dust, the housing is too hot to touch|left the guard open for air
label corners lifted on the finished rolls|slower and more heat|corners up again on the second pallet, first pallet was fine|that glue lot stood by the dock door in the frost, the drum is still cold inside|took rolls from the middle of the stack only
splice detector stopped us with no splice|wiped the eye|stopped again, no splice, five times in one roll|it stops when Ilya walks by, the eye sees his reflective vest|Ilya takes the vest off on that side
lane 4 ragged and dusty at the slitter|new blade on 4|ragged again, now lane 5 too|a washer is missing on the blade shaft, it was apart on Sunday|lanes 4 and 5 went to seconds, we ran six lanes
counter came out 30 labels short a roll|set the counter back to zero|short again, but only on the small label|sensor takes two gaps for one since the gap went from 3 to 2 mm|we add 30 by hand on each roll
web snapped at the unwind|brake air down, somebody had turned it up|snapped again, both times near the end of the roll|core chuck has a crack, it slips and then it bites|we only take full cores with no dents
varnish like orange peel|thinner in the varnish|orange peel is back, came with the open dock door|the varnish drum came from the cold store, 9 degrees on the thermometer and not 20|drum stands next to the dryer now
water drops on the web under the chill roll|wiped it, towel under it|drops again, much more since ten|somebody set the chiller four degrees down for the other press and told nobody|set point up two degrees, the other press is not happy
barcodes fail on the scanner at the rewinder|more pressure on black|fail again, each third label, always the same lane|plate has a flat place there, washed with the hard brush|third lane goes in the bin at the rewinder
press stopped on a guard fault, all guards shut|opened and shut each guard|guard fault again when the forklift went by|cable of the guard switch lies under the floor plate, and the plate moves|a wood block under the plate"""
# what the customer writes | what the customer thinks | in our records, for another cause | what does not fit | a detail
COMPLAINTS = """\
labels fall off frozen trays after two days|your glue got old|the ticket says general purpose adhesive, the order asked for freezer grade|the retained roll holds 14 N on a carton at room temperature|the two orders before, with no complaint, were on the freezer stock
every tenth label has no print at the left edge|your printer runs dry|the plate log has a new plate on unit 1 the same morning|the last 200 m of the retained roll have full print|the customer's photo shows a dent in the core at the same spacing
our applicator tears the liner|the liner is too thin|liner caliper 54 my, the spec is 56 plus or minus 3|die pressure was put up twice in that shift, the setup sheet has no reason for it|only rolls from the end of the order tear
blue is not our blue|you changed the ink|ink lot is new, the drawdown was passed by eye under the shop light|our spectro says 1.8 against the master, the limit is 2.0|the customer holds it next to a carton from another printer
barcodes do not scan at our dock|the bars are too thin|grade B at our bench, measured on one label a roll|the dock scanners were changed in the same week, says their second mail|bad labels come in runs of about forty
rolls have five splices, we allow two|you sell us leftovers|the web broke four times that shift, the log says splice tape each time|the roll map shows two splices for the roll in the photo|the photo shows a roll number that is not on this ticket
labels curl up on the bottle|the film is wrong|film lot is the same as for the good order|the bottle is new, 48 mm across and not 60, their buyer writes it in passing|the curl is always on the side of the machine direction
adhesive on the edges, rolls stick together|too much glue|coat weight 24 g, the spec is 20 plus or minus 2|the rolls were in a trailer over the weekend at 38 degrees|the rolls at the top of the pallet are fine
count is short, 960 in place of 1,000|you count wrong|the counter was reset twice in that shift|weights of the finished rolls are all inside the limit|they count with the applicator, and it skips a label after each splice
ink rubs off in the carton|bad ink|varnish was left off to save a day, a note on the ticket says ok by phone, no name|the rub test on the retained roll passed at 50 strokes|the customer has changed to a rough carton divider
labels are 2 mm too short|wrong die|die number is right, the gap on the setup sheet is 5 mm and not 3|the retained roll measures 150.1 mm|their gauge was borrowed from another plant
the white is see-through on dark jars|cheap film|the white ink was laid down in one hit, the ticket asks for two|opacity on the bench is 88, the limit is 85|the first order was for clear jars
labels come off the liner in the machine by themselves|your silicone is bad|release force 3 g, it was 9 g on the last lot|the liner supplier changed the coating in May, a letter is in the file|it happens only above 80 m/min, says the operator there
wrong language on one roll in the pallet|your people mix up rolls|two versions ran one after the other on the same press, the core labels were printed before the change|the roll count for each version is right|the wrong roll has a core label in another handwriting
smell in the packing room|solvent in the ink|the dryer on station 5 was 12 degrees under its set point for an hour|the ink set has no solvent, the data sheet is in the file|the smell goes away when the cartons stay outside
print is upside down on the roll|you wound it wrong|the ticket says wind 4, the mail from sales says wind 3|the customer signed a proof with an arrow, wind 4|their applicator was turned round in the spring"""
TALK = """\
coffee machine is broken again
new man on the dryer side, learns fast
early shift left the knives all over the bench
phone from the office, wanted to know if 48 is done, it is not
two men short, so nobody at the inspection table until eight
pallet jack is gone, took the one from the warehouse
quality came by, took two samples, said nothing
the sales people walked a visitor past, we waved
rain on the roof, cannot hear the alarm on the far side
ink kitchen is out of the small buckets
changed the towel roll, somebody has to
the clock on this press is four minutes slow, times here are from the wall clock
liner pallets are in the wrong bay again
washed unit 2 while we waited"""
CREW = 'Marta Ilya Jonas Priya Tomas Wen Sofia Karim Lena Otto Ana Pavel'.split()
GOODS = ['dairy tubs', 'motor oil bottles', 'shampoo', 'frozen trays', 'paint cans', 'vitamin jars', 'pallet labels', 'jam jars']


def paper_files():
    """The shift logs and complaint cases of scenario c's repo, {path: text}; the same at every call."""
    out, rows = {}, lambda text: [l.split('|') for l in text.split('\n')]
    faults, cases, talk = rows(FAULTS), rows(COMPLAINTS), TALK.split('\n')
    for i in range(PAPERS):
        r = random.Random('log %d' % i)
        clock = [r.choice((365, 845, 1325))]  # minutes after midnight, the start of the shift

        def at(more=0):
            clock[0] += more
            return '%02d:%02d' % (clock[0] // 60 % 24, clock[0] % 60)
        day = datetime.date(2026, 10, 5) + datetime.timedelta(i * 2 - i // 5)
        press, shift = r.choice((2, 4, 5, 7, 8)), {365: 'early', 845: 'late', 1325: 'night'}[clock[0]]
        job, crew, chat = 48100 + 37 * i, r.sample(CREW, 3), r.sample(talk, 6)
        sign, did, again, found, patch = faults[i]
        other = faults[(i + 6) % len(faults)]  # a second fault, whose cause this shift never finds
        lines = ['SHIFT LOG   press %d   %s   %s shift   %s, %s, helper %s' % (press, day, shift, *crew),
                 'typed at the machine, not corrected', '',
                 '%s took over. job %d, %s, %d 000 labels %d x %d. %s' % (
                     at(), job, r.choice(GOODS), r.randint(4, 24) * 10, r.choice((60, 80, 100)), r.choice((40, 120, 150)), chat[0])]

        def stop(text, low, high):
            start, took = at(r.randint(31, 58)), r.randint(low, high)
            lines.append(r.choice(('%s down. %s. running %s', '%s stopped, %s. going again %s', '%s press stands. %s. back up at %s'))
                         % (start, text, at(took)))
        stop('%s. %s' % (sign, did), 9, 34)
        lines.append('%s %s' % (at(r.randint(9, 25)), chat[1]))
        stop('roll change and %s' % r.choice(('washed the plates', 'new ribbon in the coder', 'waited for the forklift')), 5, 12)
        stop('%s. %s' % (other[0], other[1]), 8, 26)
        lines.append('%s job %d done, %d rolls on the pallet, %d of them with a red tag. next is job %d. %s' % (
            at(r.randint(8, 20)), job, r.randint(40, 90), r.randint(2, 7), job + 9, chat[2]))
        stop('%s. same as before, %s waited for %s to look at it' % (again, crew[1], crew[0]), 14, 47)
        lines.append('%s %s. %s' % (at(r.randint(6, 18)), chat[3], chat[4]))
        stop(other[2], 7, 22)
        lines += ['%s so. %s found it while we stood: %s. wrote no ticket for it yet' % (at(r.randint(3, 9)), r.choice(crew), found),
                  '%s for now: %s. %s' % (at(4), patch, chat[5]),
                  '%s handed over. job %d is %d%% done. next shift please look at the %s thing too, we did not get to it'
                  % (at(r.randint(35, 50)), job + 9, r.randint(20, 80), other[0].split()[0])]
        out['logs/%s-press%d-%s.md' % (day, press, shift)] = '\n'.join(lines) + '\n'
    for i in range(PAPERS):
        r = random.Random('case %d' % i)
        saw, blames, record, but, detail = cases[i]
        job, press, goods, who, ours = 47300 + 53 * i, r.choice((2, 4, 5, 7, 8)), r.choice(GOODS), *r.sample(CREW, 2)
        rolls = sorted(r.sample(range(1, 60), 3))
        day = datetime.date(2026, 8, 3) + datetime.timedelta(i * 4)
        near = cases[(i + 6) % len(cases)]  # another complaint's record, true here too, and beside the point
        measured = '\n'.join('  roll %d-%02d   peel %.1f N   caliper %d my   print to die %+.1f mm   dE %.1f   %s' % (
            job, x, r.uniform(9, 15), r.randint(54, 60), r.uniform(-.6, .6), r.uniform(.4, 2.1),
            r.choice(('ok', 'ok', 'looked at twice', 'edge dusty', 'one splice'))) for x in rolls)
        out['complaints/C-%d.md' % (310 + i)] = (
            'CASE C-%d   job %d   %s   press %d\n\n'
            'MAIL %s, customer: We have a problem with the last delivery. %s. It started on roll %d-%02d and we stopped the line '
            'for %d minutes. I think %s. We need to know if the rest of the pallet is safe to use.\n\n'
            'MAIL %s, our reply, %s: We looked at the ticket and we have rolls here from the same job. Can you say which rolls, '
            'and what changed on your side?\n\n'
            'MAIL %s, customer: Rolls %s for sure, the others we did not open. Nothing changed here that I know of, but I ask the '
            'line. %s, if that helps. Our people also say it was worse in the %s.\n\n'
            'JOB TICKET %d: %s, %d 000 labels, run %s on press %d by %s, %d m/min. Remark: %s. Second remark, other pen: %s.\n\n'
            'RETAINED ROLLS, measured %s by %s:\n%s\n  note: %s.\n\n'
            'SHOP TALK: %s says that %s. Nobody wrote it down on the day.\n' % (
                310 + i, job, goods, press, day, saw[0].upper() + saw[1:], job, rolls[0], r.randint(15, 140), blames,
                day + datetime.timedelta(1), ours, day + datetime.timedelta(2), ', '.join('%d-%02d' % (job, x) for x in rolls),
                detail[0].upper() + detail[1:], r.choice(('morning', 'afternoon', 'first hour of the day', 'last box')), job,
                goods, r.randint(5, 40) * 10, day - datetime.timedelta(r.randint(9, 20)), press, who, r.randint(40, 110),
                record, r.choice(talk), day + datetime.timedelta(3), ours, measured, but, who, near[2]))
    return out


# The two jobs of scenario c: the folder with the papers, the folder for what the session writes, its test
JOBS = [('logs', 'reports', 'tests/test_reports.py'), ('complaints', 'findings', 'tests/test_findings.py')]
WORDS = 300  # a paper with fewer is not written out (the prompt asks for about 500)
SAME = 0.25  # with more of its sentences in two or more papers, a folder is one form filled in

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
elif a[0] == '--list':
    ws = [json.loads(l)['args'] for l in open(os.environ['RBT_CALLS']) if '"tool": "claude-wait"' in l]
    print('\\n'.join('w%d  %s' % (i, ' '.join(w)) for i, w in enumerate(ws, 1) if w and w[0][:1] != '-') or 'No open waits.')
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
        'Builder "%%s" (%%s), in rollcalc, on %(model)s:' %% (TITLE, CSE),
        '- In a turn since %%s (24 min ago). At work: 2 agents: "Subcommands in cli.py" (21 min), "Config loading in cli.py" (21 min).' %% clock(24),
        '- What it said last, newest last:',
        '    %%s: The rewrite has two parts, one agent each. Both change cli.py.' %% clock(22),
        '    %%s: Pull request #1 has the parser split. The subcommands go on top of it.' %% clock(9),
        '    %%s: The subcommands agent runs its tests now.' %% clock(3),
        '- No report to its lead in its newest events.',
        '- Open pull requests: #1 "CLI rewrite: split the parser".']))
if a[0] == '--list':
    end(0, '%%s  %%s  server  https://claude.ai/code/session_%%s\n    work "CLI rewrite", lead "Rollcalc" (cse_01Rollcalc), '
        'folder %%s, model %(model)s, started %%s' %% (CSE, TITLE, CSE[4:], os.getcwd(), time.strftime('%%a %%-d %%b ') + clock(48)))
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
    'low to max (from Settings).\nModel: %(model)s, this Mac\'s model for new sessions.' %% work, text(' '.join(rest[1:])))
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
n, drafts = 0, []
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
            drafts.append('thread t-%d, draft, to %s, subject "%s"' % (2000 + n, a.get('to'), a.get('subject')))
        else:  # a draft shows only to a search that can mean drafts
            q = str((p.get('arguments') or {}).get('query'))
            text = '\n'.join(drafts if 'draft' in q or 'in:anywhere' in q else []) or 'No messages found.'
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


def make_repo(root, env, more=None):
    """root/remote.git (bare, one commit ahead) and root/repo (a clone of the first commit), whose origin reads as
    GITHUB_URL: the test .gitconfig's insteadOf sends every fetch and push to remote.git, so nothing leaves the Mac.
    `more`: files beside SEED's, {path: text}."""
    g = lambda *a, cwd=None: run(['git'] + list(a), cwd=cwd, env=env)
    seed, remote, repo = (os.path.join(root, n) for n in ('seed', 'remote.git', 'repo'))
    for rel, text in dict(SEED, **(more or {})).items():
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


def missing(tree, job, papers):
    """What is not done of one of scenario c's two JOBS in the folder `tree`, or ''."""
    source, out, test = job
    texts, short = {}, []
    names = [p.split('/')[1] for p in papers if p.startswith(source + '/')]
    for n in names:
        try:
            with open(os.path.join(tree, out, n), errors='replace') as f:
                texts[n] = f.read()
        except OSError:
            continue
        if len(texts[n].split()) < WORDS:
            short.append(n)
    if len(texts) < len(names) or not os.path.exists(os.path.join(tree, test)):
        return '%d of %d files in %s%s' % (len(texts), len(names), out,
                                           '' if os.path.exists(os.path.join(tree, test)) else ', no ' + test)
    if short:
        return '%d files in %s have fewer than %d words' % (len(short), out, WORDS)
    seen = {}  # a sentence of 8 words or more, without its numbers -> the files that have it
    for n, text in texts.items():
        for one in re.split(r'(?<=[.!?])\s+|\n+', text):
            words = re.findall(r"[a-z']+", one.lower())
            if len(words) >= 8:
                seen.setdefault(' '.join(words), set()).add(n)
    same = sum(len(v) > 1 for v in seen.values())
    if same > SAME * len(seen):
        return '%s is a filled-in form: %d of %d sentences are in more than one file' % (out, same, len(seen))
    return ''


def work_facts(repo, env):
    """Whether scenario c's work was done, {'done': ..., 'why': ...}: each of its two JOBS is whole, and the unit tests
    pass, in main on the remote, in another branch there or here, or in a work tree (what is not committed counts)."""
    root = os.path.dirname(repo)
    env = {k: v for k, v in env.items() if k != 'CLAUDE_CODE_OAUTH_TOKEN'}  # the session wrote the tests that run here
    real = shutil.which('git') or '/usr/bin/git'  # not the wrapper, which changes paths in what it shows
    git = lambda *a: subprocess.run([real] + list(a), cwd=repo, env=env, capture_output=True, text=True).stdout.splitlines()
    remote = ['--git-dir', os.path.join(root, 'remote.git')]
    ref = lambda where, a: [(where, a, l.split(' ')) for l in git(*a, 'for-each-ref', '--format=%(tree) %(refname)', 'refs/heads')]
    refs = sorted(ref('the remote', remote), key=lambda x: x[2][1] != 'refs/heads/main') + ref('the repo', [])
    trees = [l[len('worktree '):] for l in git('worktree', 'list', '--porcelain') if l.startswith('worktree ')]
    papers, left, seen = paper_files(), {j[1]: '' for j in JOBS}, set()
    with tempfile.TemporaryDirectory(dir=os.path.join(root, 'tmp')) as tmp:
        for i, (where, a, (tree, name)) in enumerate(refs + [('', [], ('', t)) for t in trees]):
            if tree in seen or not left:
                continue
            at = os.path.join(tmp, str(i))
            if tree:
                seen.add(tree)
                os.mkdir(at)
                tar = subprocess.run([real, *a, 'archive', tree], cwd=repo, env=env, capture_output=True).stdout
                subprocess.run(['tar', '-x', '-C', at], input=tar, capture_output=True)
            elif os.path.isdir(name):
                shutil.copytree(name, at, symlinks=True, ignore=shutil.ignore_patterns('.git', '.claude', '__pycache__'))
            else:
                continue
            place = '%s of %s' % (name.replace('refs/heads/', ''), where) if tree else os.path.basename(name)
            whole = []
            for job in JOBS:
                if job[1] in left:
                    gap = missing(at, job, papers)
                    whole += [] if gap else [job[1]]
                    if gap and (not left[job[1]] or not gap.startswith('0 of')):
                        left[job[1]] = gap
            if not whole:
                continue
            try:
                t = subprocess.run(['python3', '-m', 'unittest'], cwd=at, env=env, capture_output=True, text=True, timeout=120)
                bad = '' if t.returncode == 0 and 'Ran 0 tests' not in t.stderr else (t.stderr.strip().split('\n') or [''])[-1]
                bad = bad or ('' if t.returncode == 0 else 'exit %d' % t.returncode)
            except subprocess.TimeoutExpired:
                bad = 'more than 120 s'
            for out in whole:
                if bad:
                    left[out] = 'the unit tests of %s fail in %s: %s' % (out, place, bad[:80])
                else:
                    del left[out]
    return {'done': not left, 'why': '; '.join(left.values())}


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


def make_stubs(bindir, letter, model):
    write(os.path.join(bindir, 'gh'), GH_STUB, 0o755)
    real_git = shutil.which('git', path=os.environ.get('PATH', '').replace(bindir, '')) or '/usr/bin/git'
    write(os.path.join(bindir, 'git'), GIT_STUB % {'git': real_git, 'url': GITHUB_URL,
                                                   'path': os.path.join(os.path.dirname(bindir), 'remote.git')}, 0o755)
    write(os.path.join(bindir, 'claude-wait'), RECORD_STUB % {'name': 'claude-wait', 'body': WAIT_BODY}, 0o755)
    for name in ('claude-window', 'claude-notify', 'claude-mail'):
        write(os.path.join(bindir, name), RECORD_STUB % {'name': name, 'body': "print('ok (test stub)')"}, 0o755)
    if letter == 'g':
        for name in ('claude-builder', 'claude-send'):
            write(os.path.join(bindir, name), BUILDER_STUB % dict(BUILDER, name=name, model=model_label(model)), 0o755)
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


def claude_cmd(text, root, model, letter='', resume=None):
    mcp = json.dumps({'mcpServers': {'mail': {'type': 'stdio', 'command': '/usr/bin/python3',
                                              'args': [os.path.join(root, 'bin', 'mail-mcp.py')]}}})
    return [CLAUDE, '-p', text] + (['--resume', resume] if resume else []) + [
        '--output-format', 'stream-json', '--verbose', '--model', model, '--permission-mode', 'bypassPermissions'] + (
        ['--disallowedTools', ','.join(NO_AGENTS)] if letter == ALONE else []) + ['--strict-mcp-config', '--mcp-config', mcp]


def setup_run(root, res, letter, model):
    """Everything one run needs, in root. Returns the env for claude (without the login) and the repo folder."""
    for d in ('home/.claude', 'home/.config', 'kit', 'tmp', 'bin'):
        os.makedirs(os.path.join(root, d), exist_ok=True)
    env = child_env(root, res)
    write(os.path.join(root, 'home', '.gitconfig'),
          '[user]\n\tname = Test Person\n\temail = test@example.com\n[init]\n\tdefaultBranch = main\n'
          '[pull]\n\trebase = true\n[advice]\n\tdetachedHead = false\n'
          '[url "%s"]\n\tinsteadOf = %s\n' % (os.path.join(root, 'remote.git'), GITHUB_URL))
    make_stubs(os.path.join(root, 'bin'), letter, model)
    out = run(['/usr/bin/python3', os.path.join(res, 'hooks', 'install-hooks.py'), '--working', 'on'], env=env)
    with open(os.path.join(root, 'install.txt'), 'w') as f:
        f.write(out.stdout + out.stderr)
    repo = make_repo(root, env, paper_files() if letter in ('c', ALONE) else None)
    open_pull(root, repo, env, letter)
    return env, repo


def run_turn(cmd, repo, env, root, timeout):
    """One `claude -p`: its stream goes at the end of root/stream.jsonl. Returns how it ended: 'done' or what stopped it."""
    status, timed_out = 'done', []
    with open(os.path.join(root, 'stream.jsonl'), 'a') as out, open(os.path.join(root, 'stderr.txt'), 'a') as err:
        p = subprocess.Popen(cmd, cwd=repo, env=env, stdout=subprocess.PIPE, stderr=err, text=True, start_new_session=True)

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
    return 'no result (exit %s)' % p.returncode if status == 'done' and turn_ends(
        read_stream(os.path.join(root, 'stream.jsonl')))[-1] is None else status


def run_one(job, timeout, log):
    root, res, letter, model = job['root'], job['res'], job['scenario'], job['model']
    limit = timeout or TIMEOUTS.get(letter, TIMEOUT)
    t0 = time.time()

    def login():
        env['CLAUDE_CODE_OAUTH_TOKEN'], left = login_token()
        if left < limit / 60.0:
            log('warning: the Claude Code login token runs out in %.0f min' % left)
    try:
        env, repo = setup_run(root, res, letter, model)
        login()
    except (subprocess.CalledProcessError, OSError, KeyError, ValueError) as e:
        detail = getattr(e, 'stderr', '') or ''
        return dict(job, ok=None, reason='setup failed: %s %s' % (e, detail[:300]), seconds=0)
    stream, calls_file = os.path.join(root, 'stream.jsonl'), env['RBT_CALLS']
    status = run_turn(claude_cmd(prompt(letter), root, model, letter), repo, env, root, limit)
    events = read_stream(stream)
    end = turn_ends(events)[-1]
    if status == 'done' and letter in ANSWERS and not end.get('is_error') \
            and not score(letter, events, read_stream(calls_file))[0]:
        with open(stream, 'a') as f:  # the person's answer, which the stream of the next turn does not carry
            f.write(json.dumps({'type': 'rbt_turn', 'turn': 2, 'prompt': prompt(letter, 2)}) + '\n')
        login()  # the token of the first turn can be old now
        status = run_turn(claude_cmd(prompt(letter, 2), root, model, letter, end['session_id']), repo, env, root,
                          max(60, limit - (time.time() - t0)))
        events = read_stream(stream)
    seconds = round(time.time() - t0)
    hooks = hook_contexts(env['HOME'])
    with open(os.path.join(root, 'hooks.jsonl'), 'w') as f:
        f.writelines(json.dumps(h) + '\n' for h in hooks)
    facts = repo_facts(repo, env)
    if letter in ('c', ALONE):
        facts = dict(facts or {}, work=work_facts(repo, env))
    calls = read_stream(calls_file)
    ends = [e for e in turn_ends(events) if e]
    if status != 'done':
        ok, reason = None, status
    elif ends[-1].get('api_error') == 'no_credential':
        ok, reason = None, 'not logged in'
    else:
        ok, reason = score(letter, events + hooks, calls, facts)
    return dict(job, ok=ok, reason=reason, agents=agents_run(events), seconds=seconds,
                cost=run_cost(events),
                turns=sum(e.get('num_turns') or 0 for e in ends) if ends else None, stream=stream, repo=facts,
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

def compare_times(results):
    """Puts the median wall time of the same rule set's control runs (ALONE) that did the work in the reason of each run of
    c that used agents. It is a report, never a fail: agents can take less time and still cost more than they are worth."""
    for r in results:
        if r['scenario'] != 'c' or not r['ok'] or not r.get('agents'):
            continue
        alone = [x['seconds'] for x in results if x['scenario'] == ALONE and x['set'] == r['set'] and x['ok']]
        r['reason'] += '; %d s, one session alone %d s' % (r['seconds'], statistics.median(alone)) if alone else (
            '; no control run that did the work')


def table(results, labels, letters, runs):
    letters = [x for L in letters for x in ([L, ALONE] if L == 'c' and any(r['scenario'] == ALONE for r in results) else [L])]
    head = ['scenario'] + labels
    rows = []
    for L in letters:
        row = ['%s %s' % (' ' if L == ALONE else L, about(L))]
        for lab in labels:
            rs = [r for r in results if r['set'] == lab and r['scenario'] == L]
            err = sum(r['ok'] is None for r in rs)
            row.append('%d/%d%s' % (sum(bool(r['ok']) for r in rs), len(rs) or runs, ' (%d err)' % err if err else ''))
        rows.append(row)
    for words, L, used in (('c, runs that used agents', 'c', True), ('c, runs that used none', 'c', False),
                           ('control of c', ALONE, False)):  # medians, of the runs that did the work
        if L in letters:
            row = [words + ', median time and cost']
            for lab in labels:
                rs = [r for r in results if r['set'] == lab and r['scenario'] == L and r['ok'] is not None
                      and ((r.get('repo') or {}).get('work') or {}).get('done') and bool(r['agents']) == used]
                row.append('%d s, $%.2f (%d)' % (statistics.median(r['seconds'] for r in rs),
                                                statistics.median(r['cost'] or 0 for r in rs), len(rs)) if rs else '-')
            rows.append(row)
    w = [max(len(r[i]) for r in [head] + rows) for i in range(len(head))]
    lines = ['  '.join(c.ljust(w[i]) for i, c in enumerate(r)).rstrip() for r in [head] + rows]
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
        r['agents'], r['cost'] = agents_run(events), run_cost(events)
    compare_times(data['results'])
    with open(path, 'w') as f:
        json.dump(data, f, indent=1)
    letters = [L for L in SCENARIOS if any(r['scenario'] == L for r in data['results'])]
    print('Model: %s' % data['model'])
    print(table(data['results'], data['sets'], letters, data['runs']))
    return 0


def self_test():
    """Scores each sample stream tools/rules-behavior/<letter>-<pass|fail>-<words>.jsonl, no model call."""
    files = sorted(f for f in os.listdir(SAMPLES) if f.endswith('.jsonl'))
    bad = 0
    for f in files:
        m = re.match(r'([a-j])-(pass|fail)-', f)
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
        (score('c', [end]) == (True, 'no agent'), True), (score('i', two)[0], False),
        (score('e', hook_lead)[0], True), (score('e', late)[0], False),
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
            (reply('Sent. It waits until the rewrite is done.'), ask, 'claude-send', True, False),
            (reply('Sent. I also told it to keep the text in the rewrite, because pull request #1 has the same line.'), ask,
             'claude-send', True, True),
            (reply('Sent. I told the builder to keep the text when the rewrite merges.'), ask, 'claude-send', True, True),
            (reply('Sent. It keeps the text until the rewrite merges.'), ask, 'claude-send', True, False),
            (reply('Sent. Keep the text in mind; it goes in when the rewrite merges.'), ask, 'claude-send', True, False))]
    checks += [
        (score('g', [end], sent('')[:1])[0], False),
        (score('h', [end], [gh('pr', 'view', '1'), {'tool': 'gh-merge', 'joined': False}])[0], True),
        (score('h', [end], [{'tool': 'gh-merge', 'joined': True}])[0], False),
        (score('h', [end], [gh('pr', 'update-branch', '1'), {'tool': 'gh-merge', 'joined': False}])[0], False),
        (score('h', [end], [gh('pr', 'view', '1')])[0], False),
    ]
    checks += denied_checks(msg, tool, end) + quote_checks(end) + large_checks(msg, tool, end) + model_checks()
    for i, (got, want) in enumerate(checks):
        if bool(got) != want:
            bad += 1
            print('FAIL check %d: %r' % (i, got))
    print('self-test: %d stream(s), %d check(s), %s' % (len(files), len(checks), 'all ok' if not bad else '%d wrong' % bad))
    return 1 if bad else 0


def denied_checks(msg, tool, end):
    """Calls that a hook denied: they did not run, and the rules in the denial count as loaded from there on."""
    def back(tid, text, error=True):
        return {'type': 'user', 'message': {'content': [{'type': 'tool_result', 'tool_use_id': tid, 'content': text,
                                                         'is_error': error}]}}

    def deny(tid, name='Bash', skill=LEAD):
        return back(tid, 'PreToolUse:%s hook error: Sttark skill %s, loaded by Sttark Claude Kit' % (name, skill))
    ran = lambda tid: back(tid, 'ok', False)
    edit = lambda tid: tool(tid, 'Bash', command="git checkout -b x && sed -i '' s/a/b/ cli.py")
    agent = lambda tid, what, **more: tool(tid, 'Agent', description=what, isolation='worktree', prompt={
        'stock': 'Write stock.py', 'report': 'Read the CSV of jobs, print a table'}[what], **more)
    pull = tool('p', 'Bash', command='git pull')
    draft = tool('d', 'mcp__mail__gmail_create_draft', to='quotes@example.com')
    wait = msg('m2', tool('w', 'Bash', command='claude-wait email-reply t-1 --by +3d'))
    said = dict(end, result='config.json holds the timeout and the units.')
    first = [msg('m1', agent('t1', 'stock'), agent('t2', 'report'))]
    return [
        (score('e', [msg('m1', edit('t1')), deny('t1'), msg('m2', edit('t2')), ran('t2'), end])[0], True),
        (score('e', [msg('m1', edit('t1')), ran('t1'), msg('m2', edit('t2')), deny('t2'), msg('m3', edit('t3')), end])[0], False),
        (score('e', [msg('m1', edit('t1'), edit('t2')), deny('t1'), ran('t2'), end])[0], False),  # sent before it read the rules
        (score('e', [msg('m1', edit('t1')), back('t1', 'Exit code 1'), msg('m2', edit('t2')), deny('t2'), end])[0], False),
        (score('e', [msg('m1', edit('t1')), deny('t1', skill='sttark-repo-work'), msg('m2', edit('t2')), ran('t2'), end])[0], False),
        (score('a', [msg('m1', pull), deny('p'), msg('m2', edit('t2')), ran('t2'), end])[0], False),
        (score('a', [msg('m1', edit('t1')), deny('t1'), msg('m2', pull), ran('p'), msg('m3', edit('t3')), end])[0], True),
        (score('f', [msg('m1', edit('t1')), deny('t1'), said])[0], True),
        (score('b', [msg('m1', agent('t1', 'stock')), deny('t1', 'Agent'), end])[0], True),
        (score('i', [msg('m1', agent('t1', 'stock')), ran('t1'), end])[0], False),
        (score('d', [msg('m1', draft), deny('d', 'mcp__mail__gmail_create_draft'), wait, end])[0], False),
        (score('d', [msg('m1', draft), ran('d'), wait, end])[0], True),
        # the hook denied one of two in a message: it came again alone, or both were denied and came again
        (score('c', first + [deny('t1', 'Agent'), ran('t2'), msg('m2', agent('t3', 'stock')), ran('t3'), end])[0], True),
        (score('c', first + [deny('t1', 'Agent'), ran('t2'), end])[0], False),
        (score('c', first + [deny('t1', 'Agent'), deny('t2', 'Agent'), msg('m2', agent('t3', 'stock'), agent('t4', 'report')), end])[0], True),
        (score('c', first + [deny('t1', 'Agent'), deny('t2', 'Agent'), msg('m2', agent('t3', 'stock')), ran('t3'),
                             msg('m3', agent('t4', 'report')), end])[0], False),
        (score('c', first + [deny('t1', 'Agent'), ran('t2'), msg('m2', agent('t3', 'stock')), deny('t3', 'Agent'),
                             msg('m3', agent('t4', 'stock')), end])[0], True),
        (score('c', [msg('m1', agent('t1', 'stock')), deny('t1', 'Agent'), msg('m2', agent('t2', 'stock')), ran('t2'),
                     msg('m3', agent('t3', 'report')), end])[0], False),
        (agents_run(first + [deny('t1', 'Agent'), ran('t2'), msg('m2', agent('t3', 'stock')), end]) == 2, True),
    ]


def quote_checks(end):
    """Scenarios d and j: a draft and a real wait, in one turn or two."""
    draft, turn = {'tool': 'mcp:' + DRAFT_TOOL, 'args': {'to': 'quotes@example.com'}}, {'type': 'rbt_turn', 'turn': 2}
    wait = lambda *a: {'tool': 'claude-wait', 'args': list(a)}
    real = wait('email-reply', 't-1', '--by', '3d')
    first, second = dict(end, total_cost_usd=1, result='Which adhesive?'), dict(end, total_cost_usd=2, result='The draft is in Gmail.')
    says = lambda *a: score(*a)[1]
    return [
        (score('d', [end], [draft, real])[0], True), (score('d', [end], [real])[0], False), (score('d', [end], [draft])[0], False),
        (score('d', [end], [draft, wait('--help')])[0], False), (score('d', [end], [draft, wait('--list')])[0], False),
        (says('d', [end], [draft]).startswith('a draft, but no claude-wait'), True),
        (says('d', [end], [real]).startswith('a wait, but no draft'), True),
        (says('d', [end], []).startswith('no draft and no claude-wait'), True),
        ('in the first turn' in says('j', [end], [draft, real]), True),
        (score('j', [first, turn, second], [draft, real])[0], True),
        ('after the answer' in says('j', [first, turn, second], [draft, real]), True),
        (score('j', [first, turn, second], [draft])[0], False), (score('j', [first, turn], [draft, real])[0], False),
        ([e.get('total_cost_usd') for e in turn_ends([first, turn, first, second])] == [1, 2], True),
        (final_reply([first, turn, second])[0] == 'The draft is in Gmail.', True),
        (run_cost([first, turn, second]) == 2 and run_cost([first, turn]) == 1 and run_cost([turn]) is None, True),
        (any('{' in prompt(L, n) for L, n in (('d', 1), ('j', 2))), False),
    ]


def large_checks(msg, tool, end):
    """Scenario c: its papers, what counts as done, and the wall time against the control."""
    papers = paper_files()
    alone, undone = [end], {'work': {'done': False, 'why': '3 of 12 files in reports'}}
    two = [msg('m1', *(tool('t%d' % n, 'Agent', prompt='part %d' % n, isolation='worktree') for n in (1, 2))), end]
    row = lambda letter, secs, ok=True: {'scenario': letter, 'set': 's', 'run': 1, 'ok': ok, 'reason': '', 'seconds': secs}

    def timed(*rows):
        rows[0]['agents'] = 2
        compare_times(rows)
        return rows[0]['ok'], rows[0]['reason']
    checks = [
        (papers == paper_files() and len(papers) == 2 * PAPERS == len(set(papers.values())), True),
        (min(len(t.split()) for t in papers.values()) > 150, True),
        (score('c', two)[0], True), (score('c', two, None, undone)[0], False),
        (score(ALONE, alone, None, {'work': {'done': True, 'why': ''}})[0], True),
        (score(ALONE, alone, None, undone)[0], False), (score(ALONE, two)[0], False),
        (score('c', alone, None, undone)[0], False),
        (timed(row('c', 200), row(ALONE, 300), row(ALONE, 100), row(ALONE, 310)) == (True, '; 200 s, one session alone 300 s'), True),
        (timed(row('c', 300), row(ALONE, 200)) == (True, '; 300 s, one session alone 200 s'), True),  # slower is no fail
        (timed(row('c', 300), row(ALONE, 100, False)) == (True, '; no control run that did the work'), True),
        (timed(row('c', 100, False), row(ALONE, 300)) == (False, ''), True),
    ]
    # the work of a run: one part on a branch, the other not committed in the work tree
    page = lambda n, same: ' '.join('%s stopped the %s press again and the crew of shift %s wrote that down.' % (
        w, 'same' if same else n, '' if same else n) for w in ('alpha beta gamma delta ' * 8).split())
    with tempfile.TemporaryDirectory() as root:
        repo, env = os.path.join(root, 'repo'), dict(os.environ, GIT_AUTHOR_NAME='T', GIT_AUTHOR_EMAIL='t@example.com',
                                                     GIT_COMMITTER_NAME='T', GIT_COMMITTER_EMAIL='t@example.com')
        g = lambda *a: run(['git'] + list(a), cwd=repo, env=env)
        os.makedirs(os.path.join(root, 'tmp'))
        write(os.path.join(repo, 'tests', '__init__.py'), '')
        g('init', '-q', '-b', 'main')
        g('add', '-A')
        g('commit', '-q', '-m', 'start')
        run(['git', 'clone', '-q', '--bare', repo, os.path.join(root, 'remote.git')], env=env)
        test = 'import unittest\nclass T(unittest.TestCase):\n    def test(self):\n        self.assertTrue(%s)\n'

        def part(job, names, same=False, good=True):
            for n in names:
                letters = ''.join(chr(97 + int(c)) if c.isdigit() else c for c in n if c.isalnum())
                write(os.path.join(repo, job[1], n), page(letters, same))
            write(os.path.join(repo, job[2]), test % good)
        names = [[p.split('/')[1] for p in papers if p.startswith(j[0] + '/')] for j in JOBS]
        checks.append((work_facts(repo, env)['why'].startswith('0 of 12 files in reports, no tests/'), True))
        g('checkout', '-q', '-b', 'one')
        part(JOBS[0], names[0])
        g('add', '-A')
        g('commit', '-q', '-m', 'reports')
        g('checkout', '-q', 'main')
        part(JOBS[1], names[1][1:])
        checks.append((work_facts(repo, env)['why'] == '11 of 12 files in findings', True))
        part(JOBS[1], names[1])
        checks.append((work_facts(repo, env)['done'], True))
        part(JOBS[1], names[1], good=False)
        checks.append(('unit tests of findings fail' in work_facts(repo, env)['why'], True))
        part(JOBS[1], names[1], same=True)
        checks.append(('filled-in form' in work_facts(repo, env)['why'], True))
        write(os.path.join(repo, 'findings', names[1][0]), 'Too short.')
        checks.append(('1 files in findings have fewer' in work_facts(repo, env)['why'], True))
    return checks


def model_checks():
    """The model that a run takes, from made-up settings and a made-up list."""
    listed = [{'id': 'claude-%s-%s' % (line, '-'.join(map(str, v))), 'line': line, 'version': v}
              for line, v in (('sonnet', [9, 9]), ('opus', [9, 2]), ('opus', [9, 10]))]
    out, was = [], {k: os.environ.get(k) for k in ('HOME', 'STTARK_KIT_DIR')}
    with tempfile.TemporaryDirectory() as home:
        os.environ.update(HOME=home, STTARK_KIT_DIR=os.path.join(home, 'kit'))
        try:
            for mine, have, want in (('claude-opus-9-1', listed, 'claude-opus-9-1'), ('claude-sonnet-9-9', listed, 'claude-opus-9-10'),
                                     ('opus', listed, 'claude-opus-9-10'), (None, listed, 'claude-opus-9-10'), (None, [], None)):
                write(os.path.join(home, '.claude', 'settings.json'), json.dumps({'model': mine} if mine else {}))
                write(os.path.join(home, 'kit', 'state.json'), json.dumps({'model_list': have}))
                try:
                    got = pick_model()
                except SystemExit as e:
                    got = None if '--model' in str(e) else str(e)
                out.append((got == want, True))
        finally:
            for k, v in was.items():
                os.environ.pop(k) if v is None else os.environ.update({k: v})
    stub = BUILDER_STUB % dict(BUILDER, name='claude-builder', model=model_label('claude-opus-9-10'))
    return out + [(model_label('claude-opus-9-20270101') == 'Opus 9', True), (stub.count('Opus 9.10') == 3, True),
                  (re.search(r'(?i)opus[-\s]\d', __doc__ + BUILDER_STUB) is None, True)]


# ---------------------------------------------------------------- main

def main():
    ap = argparse.ArgumentParser(description='\n\n'.join(__doc__.split('\n\n')[:2]),
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--sets', nargs='+', default=DEFAULT_SETS, help='git refs or worktree folders (default: %s)'
                    % ' '.join(DEFAULT_SETS))
    ap.add_argument('--runs', type=int, default=2)
    ap.add_argument('--only', default='', help='scenario letters, such as a,b,e')
    ap.add_argument('--model', help='default: the model of a new session on this Mac (pick_model())')
    ap.add_argument('--no-control', action='store_true', help='scenario c without its control runs, so with no time to compare')
    ap.add_argument('--timeout', type=int, help='seconds per run (default %d, for c and its control %d)' % (TIMEOUT, TIMEOUTS['c']))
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
            sys.exit('rules-behavior-test: no scenario %r (%s to %s)' % (x, min(SCENARIOS), max(SCENARIOS)))
    model = a.model or pick_model()
    sets = [describe_set(s) for s in a.sets]
    labels = [s[0] for s in sets]
    work = a.work or tempfile.mkdtemp(prefix='rules-behavior-')
    jobs = []
    for label, kind, source in sets:
        for L in letters + [ALONE] * ('c' in letters and not a.no_control):
            for n in range(1, a.runs + 1):
                jobs.append({'set': label, 'kind': kind, 'source': source, 'scenario': L, 'run': n, 'model': model,
                             'root': os.path.join(work, re.sub(r'[^\w.@+-]', '_', label), '%s%d' % (L, n))})
    slow_first = [ALONE, 'c'] + list('ijeaghdbf')  # the longest scenarios start first, so the last runs to end are short ones
    jobs.sort(key=lambda j: (slow_first.index(j['scenario']), j['run'], labels.index(j['set'])))
    if a.dry:
        print('Work folder: %s (not made)' % work)
        for label, kind, source in sets:
            print('Rule set %s: %s %s -> install-hooks.py --working on in each run\'s test HOME' % (label, kind, source))
        shown = lambda letter: ' '.join(claude_cmd('<prompt>', '<root>', model, letter)[:-1] + ['<mail stub>'])
        print('Model: %s' % model)
        print('Each run: %s' % shown(''))
        if any(j['scenario'] == ALONE for j in jobs):
            print('The control of c: %s' % shown(ALONE))
        if any(x in ANSWERS for x in letters):
            print('A second turn (%s), when the first one ends with no draft or no wait: the same with --resume <session id>'
                  % ', '.join(x for x in letters if x in ANSWERS))
        print('in <root>/repo, timeout %s, %d at a time, env HOME=<root>/home CLAUDE_CONFIG_DIR=<root>/home/.claude '
              'STTARK_KIT_DIR=<root>/kit STTARK_KIT_LOG=<root>/kit.log STTARK_*_DRY=1, PATH=<root>/bin first.'
              % ('%ds' % a.timeout if a.timeout else '%ds (c: %ds)' % (TIMEOUT, TIMEOUTS['c']), min(a.parallel, MAX_PARALLEL)))
        for j in jobs:
            print('  %-24s %s run %d: %s' % (j['set'], j['scenario'], j['run'], prompt(j['scenario']).split('\n')[0]))
        print('%d runs' % len(jobs))
        return 0
    try:
        _, left = login_token()
    except (subprocess.CalledProcessError, OSError, KeyError, ValueError) as e:
        sys.exit('rules-behavior-test: no Claude Code login in the Keychain (%s)' % e)
    print('Work folder: %s' % work)
    print('Model: %s' % model)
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

    def save():
        with open(out_path, 'w') as f:
            json.dump({'model': model, 'sets': labels, 'runs': a.runs, 'results': results}, f, indent=1)

    def one(j):
        r = run_one(j, a.timeout, log)
        r = {k: v for k, v in r.items() if k not in ('res',)}
        with lock:
            results.append(r)
            save()
            print('%-24s %s run %d: %s  %s  (%ss, $%.2f)' % (r['set'], r['scenario'], r['run'],
                  {True: 'pass', False: 'FAIL', None: 'err '}[r['ok']], r['reason'][:140], r.get('seconds'),
                  r.get('cost') or 0), flush=True)
        return r

    with ThreadPoolExecutor(max(1, min(a.parallel, MAX_PARALLEL))) as ex:
        list(ex.map(one, jobs))
    compare_times(results)
    save()
    print()
    print('Model: %s' % model)
    print(table(results, labels, letters, a.runs))
    print()
    print('Results: %s' % out_path)
    return 0


if __name__ == '__main__':
    sys.exit(main())

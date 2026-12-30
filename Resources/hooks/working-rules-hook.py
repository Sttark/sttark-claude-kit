#!/usr/bin/python3
"""Claude Code hooks for "Sttark working rules" in the Sttark Claude Kit menu: how Claude works for
people at Sttark, in every session, on unless the switch is turned off.

UserPromptSubmit (a part number, 1 to PARTS; none is 1): puts the rules below in front of every prompt, as the
profile hook does with a person's own instructions. Claude Code shows a session at most 10,000 characters of one
hook's text: past that it saves the text to a file and shows only its first 2,000. So the rules go in parts of
at most SIZE characters, cut between rules, one hook entry per part (install-hooks.py adds PARTS entries); a part
with nothing to say prints nothing. No model call; it costs nothing per prompt. The rules are the text in RULES
here: to change them, change this file and open a pull request. tools/working-rules-test.py fails when the
rules need more than PARTS parts. Keep them short, as each prompt carries them: a rule that matters only when the
Kit sends a session a certain prompt goes in that prompt (wait.py NOTIFY, watch.py, checkin-timer.py), command
syntax goes in the command's --help (claude-wait --help), and a rule for one kind of work (agents, repo work, waits,
heavy jobs, purchases, drafts, docs pages, drawings, UI reviews) goes in a Sttark skill (Resources/skills/<name>/SKILL.md,
which install-hooks.py puts in ~/.claude/skills under the same switch), not here. For a skill whose work starts with a
tool call that a hook can see (an agent, a file edit in a repo, a new branch, a commit, a background job,
claude-wait), skill-trigger-hook.py puts the skill in front of the session before that call runs; the rules keep only
a one-line pointer for the rest.

The "Multiple choice questions" switch (under Sttark working rules; on unless multiple-choice.off is in the Kit's folder,
which the app writes): while it is on, the last part also carries MC_ON, only in a session a person talks to (not a
`claude -p` run, not a builder; an agent never runs this hook): when a turn has more than one question for the person,
the reply and the table come first, then all the questions at once with AskUserQuestion as the last step, each with a
last option "Not now". A question put off stays as its 🔴 row, marked "not now", and comes back on a card only when the
person asks for the open questions or the work cannot go on without it. While such questions are open and no card shows,
the turn ends with "Type `q` to answer the N open questions.", and a prompt that is only `q` gets Q_ASK: each "not now"
question again on a card, one at a time. Off adds nothing: the questions stay in the 🔴
rows. No model call.

The "Simplified Technical English" switch (under Sttark working rules; on unless simplified-english.off is in the Kit's
folder, which the app writes) is for a person who wants their own writing style. Off, the last rule (STE_RULE) becomes
OWN_RULE: the person's own instructions (CLAUDE.md, their Claude profile) set the style. The reply check then notes only
a reply that asks for a go: it drops what it finds on words, and a note on words saved before. The switch is read at each prompt
and each check, so a running session follows it from its next prompt. The Kit's own texts (the check-in notes, the What's new notes)
stay in STE.

Stop (--check, runs in the background): the last rule says replies are written in ASD-STE100 Simplified
Technical English. A rule in the context is a request; this is the check. When Claude finishes a reply, the
reply's prose goes to a quick side call (Haiku, with hooks off) that names the words and sentences that
clearly break STE, or answers OK. The check never sends a reply back: a reply the person has already seen
can't be changed, so a send-back only shows a second copy of it. A miss is saved for the session instead
and goes in front of the session's next prompt, so the next reply uses the approved words. Replies with no
prose (code only, or under a few words) are not checked. Any failure (no Claude Code, a slow answer, an
unreadable one) is logged and nothing is saved.

The same Stop hook also checks the manager rule, with no model call: when the work since the person's last
message made more than 25 tool calls in the chat and started no agent, a note goes in front of the next prompt.
And the agent queue check, with no model call: when the person's last message got a long SendMessage to an agent
that runs (new work queued on it) and no new agent, a note goes in front of the next prompt.
And the status icon check, with no model call: a status table cell in the reply with more than one of
✅ 🔄 🔴 ⚪ gets a note in front of the next prompt. And the reply wait check, with no model call: work that
contacted someone whose answer comes as a message (a mail or a draft, a web form, a supplier's messenger, read from
the session's records and its agents' by watch.py) and set no wait for it but a time gets a note in front of the
next prompt, with the claude-wait command to set. And the multiple choice check, with no model call, while the switch
is on, in a session a person talks to: a reply with 2 or more open 🔴 rows (not marked "not now") that asked no question
with AskUserQuestion since the person's last message, or with a "not now" row, no card in the turn and no `q` line, gets
a note in front of the next prompt.

Logged to ~/Library/Logs/sttark-claude-kit.log, lines starting "ste" (the reply check), "agents" (the
manager check and the agent queue check), "icons" (the status icon check), "watch" (the reply wait check) and "mc"
(the multiple choice check). STTARK_CLAUDE_ARGS stands in for the session's Claude Code command line in tests.
"""
import fcntl, json, os, re, subprocess, sys, time
sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
import kit_env  # no API key or auth token reaches a claude call (kit_env.py)

# STTARK_KIT_DIR and STTARK_KIT_LOG are for tests: a copy of the state folder and of the log.
LOG = os.environ.get('STTARK_KIT_LOG') or os.path.expanduser('~/Library/Logs/sttark-claude-kit.log')
KIT_DIR = os.environ.get('STTARK_KIT_DIR') or os.path.expanduser('~/Library/Application Support/SttarkClaudeKit')
NOTES = os.path.join(KIT_DIR, 'working-notes.json')  # misses per session
MC_OFF_FILE = os.path.join(KIT_DIR, 'multiple-choice.off')  # the "Multiple choice questions" switch is off
STE_OFF_FILE = os.path.join(KIT_DIR, 'simplified-english.off')  # the "Simplified Technical English" switch is off
MANAGER_MAX = 25    # tool calls a turn may make in the chat with no agent before the manager check notes it
AGENT_TOOLS = ('Agent', 'Task', 'SendMessage', 'Workflow')  # starting or steering an agent
NEW_AGENT_TOOLS = ('Agent', 'Task', 'Workflow')  # starting an agent
QUEUE_MIN = 400     # characters of a SendMessage to an agent above which it reads as new work, not a short steer
STABLE = os.path.expanduser('~/.local/share/claude/stable/claude')  # the kit's fixed copy, when the server is on
CLAUDE = STABLE if os.access(STABLE, os.X_OK) else os.path.expanduser('~/.local/bin/claude')
MODEL = 'haiku'     # Claude Code's alias for the newest Haiku: fast and cheap, enough for a word check
TIMEOUT = 45        # seconds the check may take; the hook entry allows 60
MIN_PROSE = 40      # characters of prose below which a reply is not checked
CHECKIN = '[Sttark Claude Kit] Check-in:'  # the start of the check-in timer's prompt in a session (checkin-timer.py)

LEAD = 'Sttark working rules (from Sttark Claude Kit): how Claude works for people at Sttark.'
MORE = 'Sttark working rules (from Sttark Claude Kit), part %d of %d, continued:'
PARTS = 3     # hook entries install-hooks.py adds: room for the rules to grow
SIZE = 9000   # characters per part, under Claude Code's 10,000 (the note from the last reply's check comes too)

RULES = """\
- Effort follows weight: name what decides if the work does the person's job, and spend most effort there. \
Polish and style come last, never in its place. Report big things first.
- Visuals are better than text. A diagram is a real image, never text art.
- Answer questions first, then go on with the work under way unless they say otherwise. A \
question is not an instruction: do not start new work from it.
- Before building, give the plan in two lines plus a step count. If the work grows past that step count, stop \
and check in. The plan is not a question: start in the same turn.
- When the person asks for options, give them and wait for the choice; build only when they ask for \
the work.
- Do not ask for a go when the next step is clear and can be undone. Do it, then tell the person. Ask only \
before a step that deletes, sends, publishes or spends money, or when two ways lead to different work and the \
choice is the person's. Never end a turn with an offer such as "say the word" for work you already recommend. \
A deploy of your own repo work after its checks pass is not publishing: merge, deploy and check it live. Ask first \
only for a migration or downtime.
- Do the step yourself; do not hand it back. When an API falls short, or an automatic step does not occur at its \
first chance, do the step at once, in the browser if needed, within the approval. Never open, bring forward or \
type into an app on the person's screen unless they ask; then do it at once.
- Shortest reply that fully answers. One sentence is fine. Cut preamble, pleasantries, restating, recaps, closing offers, \
"let me know if". Never end with comments on the work.
- Give a warning only when it changes what the person does, and put it first. No warning or offer to change a key \
that shows in a log or the chat; never send a key outside.
- An example is one instance of a pattern: fix every instance. After a removal or rename, search everything \
and show zero hits.
- Look at the real thing before a claim: the page, image or log, what a number refers to. Open each link before \
you give it; a search or fetch is not enough. Before anything leaves Sttark, open each attachment to check that it is what its label says, and check \
each number and claim against the source.
- Search; don't guess. After 2 or 3 searches that find nothing usable, stop: give a marked \
estimate and name the source that would confirm it.
- Run the tool, show the result, then comment. No narration mid-task.
- End of turn: where we stand, what is left, what you need from the person; one line when nothing is left or \
needed. When a prompt holds more than one ask, number them and end each turn with a table of each ask and one \
status icon: ✅ Done, 🔄 In progress, 🔴 Needs you (say what; for a decision, its options or "on the card", and a link \
to a picture), ⚪ Dropped (say why). Keep each ask until it is done or dropped. The row is the reminder: after the \
second time, do not ask its question again in prose.
- Before repo work, pull and read the project docs. Before you comment on a task or a plan, read it, all its \
comments and the related work.
- Load sttark-agents before you start an agent (parts that run at the same time, long reads), \
sttark-repo-work before repo work, sttark-lead-and-builder before \
work that needs a pull request, and sttark-waits before a turn that waits on someone outside the session.
- Write what others read so that it stands without this chat: no status, names or lists that \
go out of date, no name of the person you work for, made-up data in public examples.
- Asana tasks: the full URL, https://app.asana.com/0/0/[task_gid].
- No em-dashes or double hyphens in prose. Code, CLI flags and file syntax are exempt.
- Memory holds only facts and pointers with no other home. For a rule on how Claude works, propose a Kit \
change, not a memory.
- Write replies in ASD-STE100 Simplified Technical English. Replace each word that is not in the STE \
dictionary. A draft in a person's voice keeps their words, not STE."""

# The last rule, and what takes its place while the "Simplified Technical English" switch is off (STE_OFF_FILE).
STE_RULE = '- Write replies in ' + RULES.rsplit('\n- Write replies in ', 1)[1]
OWN_RULE = ('- Write replies in the style that the person\'s own instructions ask for. When they give none, use plain, '
            'natural, conversational English. A draft in a person\'s voice keeps their words.')

CHECK = """You check a reply for ASD-STE100 Simplified Technical English. The rules that matter:
- Only approved words, each with its one approved meaning. Common words that are not approved: caveat, utilize, \
leverage, ensure, in order to, prior to, robust, seamless, facilitate, implement (as "do"), perform (use "do"), \
commence, terminate (use "stop"), subsequently, approximately (use "about" with care), obtain (use "get"), \
require (use "need"), additional (use "more"), currently (use "now").
- Sentences of 20 words or fewer in instructions and 25 or fewer in descriptions.
- Active voice, present tense. No -ing nouns (use "the test" not "the testing"). No slang.
- Allowed as they are: technical names, product and place names, people's names, quoted terms, code, commands, \
file names, URLs and anything in backticks or a code block. Skip those.
- Skip a draft in a person's voice for them to send or paste (a mail, a chat message, a comment), often after a \
label line such as "Draft for the Asana comment:", and text in a language other than English.

Lean toward OK: name only clear breaks, the kind an STE editor marks on first read. A borderline word is fine.

Also look at how the reply ends. A second rule: Claude does not ask for a go before a step that is clear and \
can be undone. A reply that ends by asking permission for such a step ("say the word and I will build it", \
"give me the go", "want me to...?", "shall I...?") breaks it. It is fine to ask before a step that deletes, \
sends, publishes or spends money, when two ways lead to different work and the choice is the person's, or when \
the work grew past the step count of the plan that Claude gave. \
A deploy of the session's own repo work after its checks pass is not publishing: asking before it breaks the rule, \
unless the deploy needs a database migration or downtime. Lean toward OK here too.

Answer with the single word OK, or a list of at most 8 items, one per line, each "word or phrase: the approved \
word to use" or "sentence too long: its first five words...". When the ending asks for a go, add one line \
that is exactly: ASKS FOR A GO. Nothing else."""
STE_NOTE = 'Your last reply had words that are not STE: %s. Use the approved words from now on.'
STE_NOTED = re.compile(re.escape(STE_NOTE).replace('%s', '.*?') + r'\s*', re.S)  # finds it in a saved note
GO = 'Your last reply asked for a go it did not need. Do not ask for a go: do the work, then report.'

# "Multiple choice questions" (the switch under Sttark working rules; on unless MC_OFF_FILE is in the Kit's folder): the
# session asks the person its open questions on cards (AskUserQuestion). Only in a session a person talks to (person()),
# after the rules. Off adds nothing: the questions stay in the 🔴 rows of the end table.
NOT_NOW = 'not now'  # the mark of a 🔴 row that the person put off; the check does not count it
MC_ON = ('- Questions: when a turn has more than one question for the person, write the reply and the end '
         'table first. Then, as the last step of the turn, ask them all at once with AskUserQuestion (up to 4 in one '
         'call; one whose options depend on an earlier answer goes in a later call). Each question stands alone, '
         'with the facts the person needs, as they often see only the card. Give 2 or 3 real options, your pick '
         'first with "(Recommended)", and last "Not now", always with the description "Keep it open and ask later" and no '
         'other meaning. Questions that someone else asks the person, such as in a reply you draft for them, are the '
         'person\'s decisions too: ask them on cards before you write the draft, not after. A question '
         'answered "Not now" or skipped stays as its 🔴 row, marked "not now". Do not put it on a card again unless the '
         'person says "interview me" or asks for the open questions, or the work cannot go on without it: then say in '
         'the question that it blocks the work. While such questions are open and no card shows in this turn, end the '
         'turn with one line after the table: "Type `q` to answer the N open questions." Not for a go on clear work that can be undone, a fact you can find, or '
         'open design (ask that in prose). Exactly one open question: in the table '
         'only, no card. When news closes a card, do the news, then ask what is still open on one new card, also a '
         'single question.')
CLOSED_BY_NEWS = ('so the Kit closed this card ', 'The Kit closed your question card itself')  # cards.py
Q_LINE = re.compile(r'Type `?q`? to answer the \d+ open questions?', re.I)
Q_ASK = ('The person typed `q`: show each open question marked "not now" again on a card with AskUserQuestion, one at a '
         'time. Each question stands alone, with the facts the person needs in it, your pick first with '
         '"(Recommended)", and still "Not now" last. When none is open, say so in one line.')
MC_NOTE_Q = ('Your last reply had %d 🔴 rows marked "not now" and no `q` line. While such questions are open and no card '
             'shows in the turn, end it with one line after the table: "Type `q` to answer the N open questions."')
MC_NOTE = ('Your last reply had %d open 🔴 rows and asked no question with AskUserQuestion. When a turn has more than '
           'one question for the person, write the reply and the table, then ask them all at once with AskUserQuestion '
           'as the last step of the turn. Mark a row the person put off "not now".')
MC_NOTE_NEWS = ('News closed your question card, and your last reply had %d open 🔴 rows and no new card. After the news, '
                'ask what is still open on one new card with AskUserQuestion, also a single question. Mark a row the '
                'person put off "not now".')

NOTE = re.compile(r'<(system-reminder|command-[a-z-]+|local-command-[a-z-]+)>.*?</\1>', re.S)
FENCE = re.compile(r'```.*?```', re.S)


def log(line, tag='ste    '):
    with open(LOG, 'a') as f:
        f.write(time.strftime('%F %T ') + tag + line + '\n')


def notes(change):
    """Read and change the saved misses under a lock: {session id: [note, ...]}. Returns what change returns."""
    os.makedirs(os.path.dirname(NOTES), exist_ok=True)
    with open(NOTES, 'a+') as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        f.seek(0)
        try:
            all_ = json.loads(f.read() or '{}')
        except ValueError:
            all_ = {}
        out = change(all_)
        f.seek(0)
        f.truncate()
        f.write(json.dumps(all_))
        return out


def text_of(content):
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return '\n'.join(b.get('text', '') for b in content
                         if isinstance(b, dict) and b.get('type') == 'text')
    return ''


def last_reply(path):
    """Claude's final reply of the turn: the assistant text after the last user entry (a prompt or a
    tool result), in order, from the session transcript."""
    try:
        with open(path) as f:
            lines = f.readlines()[-400:]
    except OSError:
        return ''
    parts = []
    for line in reversed(lines):
        try:
            e = json.loads(line)
        except ValueError:
            continue
        if e.get('type') == 'user':
            break
        if e.get('type') == 'assistant':
            t = text_of((e.get('message') or {}).get('content'))
            if t.strip():
                parts.append(t)
    return NOTE.sub('', '\n'.join(reversed(parts))).strip()


def is_prompt(e):
    """A turn start: a message from the person or a task notification, not a tool result or a meta line."""
    if e.get('type') != 'user' or e.get('isMeta') or e.get('isSidechain'):
        return False
    c = (e.get('message') or {}).get('content')
    if isinstance(c, list):
        return any(isinstance(b, dict) and b.get('type') == 'text' for b in c) and not any(
            isinstance(b, dict) and b.get('type') == 'tool_result' for b in c)
    return isinstance(c, str)


def is_person(e):
    """A prompt of the person: not a task notification, and not the check-in timer's prompt (checkin-timer.py), which,
    as a notification does, starts a new turn of the same piece of work."""
    return is_prompt(e) and not text_of((e.get('message') or {}).get('content')).lstrip().startswith(
        ('<task-notification>', CHECKIN))


def chat_calls(path):
    """(tool calls the session made itself since the person's last message, of them made before the turn that
    just ended, whether any of them started or steered an agent). Subagent lines (sidechain) don't count."""
    try:
        with open(path, 'rb') as f:
            f.seek(0, 2)
            f.seek(max(0, f.tell() - 4000000))
            lines = f.read().decode('utf-8', 'replace').splitlines()
    except (OSError, TypeError):
        return 0, 0, False
    calls, before, agent = 0, 0, False
    for line in lines:
        try:
            e = json.loads(line)
        except ValueError:
            continue
        if e.get('isSidechain'):
            continue
        if is_person(e):
            calls, before, agent = 0, 0, False
        elif is_prompt(e):  # a task notification starts a new turn of the same piece of work
            before = calls
        elif e.get('type') == 'assistant':
            for b in (e.get('message') or {}).get('content') or []:
                if isinstance(b, dict) and b.get('type') == 'tool_use':
                    calls += 1
                    agent = agent or b.get('name') in AGENT_TOOLS
    return calls, before, agent


ICONS = ('✅', '🔄', '🔴', '⚪')


def icon_check(data):
    """No model call: a status table row with more than one status icon in one cell gets a note in front of
    the session's next prompt."""
    full = data.get('session_id') or ''
    if not full:
        return
    bad = [c.strip() for line in prose(last_reply(data.get('transcript_path') or '')).splitlines()
           if line.strip().startswith('|') for c in line.strip().strip('|').split('|')
           if sum(c.count(i) for i in ICONS) > 1]
    if not bad:
        return
    notes(lambda a: a.__setitem__(full, (a.get(full, []) + [
        'Your last status table had a cell with more than one status icon (%s). Show exactly one icon per row: '
        'the state that matters now, with the other part in words, or split the ask into two rows.'
        % bad[0][:80]])[-3:]))
    log('%s status cell with more than one icon: noted for the next prompt' % full[:8], 'icons  ')


def claude_args():
    """The command line of this session's Claude Code process (STTARK_CLAUDE_ARGS stands in for it in tests)."""
    if 'STTARK_CLAUDE_ARGS' in os.environ:
        return os.environ['STTARK_CLAUDE_ARGS']
    try:
        return subprocess.run(['/bin/ps', '-ww', '-o', 'args=', '-p', os.environ.get('CLAUDE_PID') or str(os.getppid())],
                              capture_output=True, encoding='utf-8', errors='replace', timeout=5).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return ''


def person(data):
    """'' for a session a person talks to, else why not: a `claude -p` run (print mode with no Remote Control link and no
    app that feeds it prompts), or a builder (its questions go to its lead with claude-send; `builders` in the state
    file, builder.py). An agent never gets here: UserPromptSubmit does not run for one, and its end is SubagentStop."""
    a = ' ' + claude_args() + ' '
    if re.search(r' (-p|--print) ', a) and '--sdk-url' not in a and not re.search(r'--input-format[= ]stream-json', a):
        return 'a claude -p run'
    b = os.environ.get('CLAUDE_CODE_BRIDGE_SESSION_ID', '')
    m = re.search(r'--session-id[= ](cse_\w+)', a)
    cse = ('cse_' + b.split('_', 1)[1] if b.startswith('session_') else b) or (m.group(1) if m else '')
    if not cse:
        return ''
    try:
        builders = json.load(open(os.path.join(KIT_DIR, 'state.json'))).get('builders') or {}
    except (OSError, ValueError):
        return ''
    if any(k == cse or (isinstance(x, dict) and x.get('cse') == cse) for k, x in builders.items()):
        return 'a builder'
    return ''


def ste_on():
    return not os.path.exists(STE_OFF_FILE)


def mc_on():
    return not os.path.exists(MC_OFF_FILE)


def mc_part(data):
    """The rule the "Multiple choice questions" switch adds after the rules: MC_ON while it is on, in a session a person
    talks to, and Q_ASK when the whole prompt is `q` (any case, trimmed); else nothing."""
    if not mc_on() or person(data):
        return ''
    return MC_ON + ('\n\n' + Q_ASK if (data.get('prompt') or '').strip().lower() == 'q' else '')


NEWS_CLOSED = 'a card that news closed'


def turn_tools(path):
    """The names of the tools the session called itself since the person's last message. Subagent lines don't count. A
    question card that news closed (cards.py) does not count as asked: NEWS_CLOSED is in the set in its place, until the
    session asks on a new one. The Kit's words for that count only for a card of the session that got no answer: in the
    card's own result, or, for the Kit's own copy, in a prompt or a hook's words after it. A command can print them too."""
    try:
        with open(path, 'rb') as f:
            f.seek(0, 2)
            f.seek(max(0, f.tell() - 4000000))
            lines = f.read().decode('utf-8', 'replace').splitlines()
    except (OSError, TypeError):
        return set()
    names, card = set(), ''  # `card`: the id of the newest question card, while it has no answer
    for line in lines:
        try:
            e = json.loads(line)
        except ValueError:
            continue
        if e.get('isSidechain'):
            continue
        said = (e.get('message') or {}).get('content') if e.get('type') == 'user' else None
        results = [b for b in said if isinstance(b, dict) and b.get('type') == 'tool_result'] if isinstance(said, list) else []
        mine = [b for b in results if card and b.get('tool_use_id') == card]
        words = e.get('type') in ('user', 'attachment') and any(t in line for t in CLOSED_BY_NEWS)
        news = bool(card) and words and (
            bool(mine) if results else e.get('type') == 'user'
            or (e.get('attachment') or {}).get('type') in ('queued_command', 'hook_additional_context'))
        if news or any(not b.get('is_error') for b in mine):
            card = ''
        if is_person(e):
            names = set()
        if news:
            names = (names - {'AskUserQuestion'}) | {NEWS_CLOSED}
        elif e.get('type') == 'assistant':
            calls = [b for b in (e.get('message') or {}).get('content') or [] if isinstance(b, dict) and b.get('type') == 'tool_use']
            names |= {b.get('name') for b in calls}
            card = next((b.get('id') for b in reversed(calls) if b.get('name') == 'AskUserQuestion'), card)
    return names


def mc_check(data):
    """No model call, while the switch is on, in a session a person talks to. A reply with 2 or more open 🔴 rows in its
    status table that asked nothing with AskUserQuestion since the person's last message, or with a row marked "not
    now", no card in that turn and no `q` line, gets a note in front of the next prompt. So does one with a single open
    row, when news closed a card in that turn and no new card came."""
    full = data.get('session_id') or ''
    tp = data.get('transcript_path') or ''
    if not full or not tp or not mc_on():
        return
    reply = prose(last_reply(tp))
    red = [l for l in reply.splitlines() if l.strip().startswith('|') and '🔴' in l]
    later = [l for l in red if NOT_NOW in l.lower()]
    rows = len(red) - len(later)
    if not red:
        return
    tools = turn_tools(tp)
    news = NEWS_CLOSED in tools
    if rows < (1 if news else 2) and not later:
        return
    what = '%d open 🔴 rows, %d not now' % (rows, len(later))
    why = person(data)
    if why:
        return log('%s %s, not checked: %s' % (full[:8], what, why), 'mc     ')
    if 'AskUserQuestion' in tools:
        return log('%s ok: %s, asked on the card' % (full[:8], what), 'mc     ')
    miss = []
    if rows >= (1 if news else 2):
        miss.append(('no card', (MC_NOTE_NEWS if news else MC_NOTE) % rows))
    if later and not Q_LINE.search(reply):
        miss.append(('no q line', MC_NOTE_Q % len(later)))
    if not miss:
        return log('%s ok: %s, with the q line' % (full[:8], what), 'mc     ')
    notes(lambda a: a.__setitem__(full, (a.get(full, []) + [' '.join(m[1] for m in miss)])[-3:]))
    log('%s %s, %s: noted for the next prompt' % (full[:8], what, ' and '.join(m[0] for m in miss)), 'mc     ')


def kit_module(name):
    import importlib.util
    spec = importlib.util.spec_from_file_location(name.replace('-', '_'), os.path.join(
        os.path.dirname(os.path.abspath(__file__)), name + '.py'))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def reply_wait_check(data):
    """No model call: the work since the person's last message contacted someone whose answer comes as a message (a
    mail or a draft, a web form, a supplier's messenger: watch.py reads it from the session's records and its
    agents'), and set no wait for it, only a time or none. A note goes in front of the next prompt, with the
    command to set. The Kit's reply watch brings the session back for the answer in any case."""
    full = data.get('session_id') or ''
    tp = data.get('transcript_path') or ''
    if not full or not tp:
        return
    try:
        waits = json.load(open(os.path.join(os.path.dirname(NOTES), 'state.json'))).get('waits') or {}
    except (OSError, ValueError):
        waits = {}
    w = kit_module('watch')
    miss = w.missing_wait(tp, full, waits)
    if not miss:
        return
    names = ', '.join(sorted({m['v'] for m in miss}))[:200]
    hows = {'draft': 'a draft', 'email': 'a mail', 'form': 'a web form', 'messenger': 'a supplier messenger'}
    how = ' and '.join(sorted({hows.get(m['how'], m['how']) for m in miss}))
    mark = 'replywait:' + full  # the contacts noted last, so the same work is noted once, not at each end of turn

    def seen(a):
        if a.get(mark) == names:
            return True
        a[mark] = names
        return False
    if notes(seen):
        return
    notes(lambda a: a.__setitem__(full, (a.get(full, []) + [
        'Your last work contacted %s (%s) and set no wait for the answer. An answer to a message comes as a message: '
        'set the wait on that channel, with the deadline in --by, for example: %s. A claude-wait at alone does not '
        'see the answer. The Kit also brings this session back when an answer comes, for %d days, but not after the '
        'person archives it with no open wait.'
        % (names, how, w.wait_hint(miss), w.WATCH_DAYS)])[-3:]))
    log('%s contacted %s (%s) with no reply wait: noted for the next prompt' % (full[:8], names, how), 'watch  ')


def manager_check(data):
    """No model call: a turn that made more than MANAGER_MAX tool calls in the chat with no agent gets a note
    in front of the session's next prompt. Noted once, in the turn that passed the count."""
    full = data.get('session_id') or ''
    calls, before, agent = chat_calls(data.get('transcript_path') or '')
    if agent or calls <= MANAGER_MAX or before > MANAGER_MAX or not full:
        return
    notes(lambda a: a.__setitem__(full, (a.get(full, []) + [
        'This work made %d tool calls in the chat and started no agent. When parts of such work can run at the same '
        'time, or it is a long read, agents get it done sooner.' % calls])[-3:]))
    log('%s %d tool calls in the chat, no agent: noted for the next prompt' % (full[:8], calls), 'agents ')


def queued_work(path):
    """(SendMessage calls to an agent since the person's last message that read as new work, how many of them were
    made before the turn that just ended, whether that work started a new agent). Subagent lines don't count."""
    try:
        with open(path, 'rb') as f:
            f.seek(0, 2)
            f.seek(max(0, f.tell() - 4000000))
            lines = f.read().decode('utf-8', 'replace').splitlines()
    except (OSError, TypeError):
        return 0, 0, False
    sent, before, started = 0, 0, False
    for line in lines:
        try:
            e = json.loads(line)
        except ValueError:
            continue
        if e.get('isSidechain'):
            continue
        if is_person(e):
            sent, before, started = 0, 0, False
        elif is_prompt(e):
            before = sent
        elif e.get('type') == 'assistant':
            for b in (e.get('message') or {}).get('content') or []:
                if not isinstance(b, dict) or b.get('type') != 'tool_use':
                    continue
                i = b.get('input') or {}
                if b.get('name') in NEW_AGENT_TOOLS:
                    started = True
                elif b.get('name') == 'SendMessage' and i.get('recipient_kind', 'agent') == 'agent' and len(
                        str(i.get('message') or i.get('content') or '')) >= QUEUE_MIN:
                    sent += 1
    return sent, before, started


def queue_check(data):
    """No model call: the person's last message got new work sent to an agent that runs, with SendMessage, and no
    new agent. A note goes in front of the next prompt, once, in the turn that sent it."""
    full = data.get('session_id') or ''
    sent, before, started = queued_work(data.get('transcript_path') or '')
    if not full or started or sent <= before:
        return
    notes(lambda a: a.__setitem__(full, (a.get(full, []) + [
        'Your last turn sent new work to an agent that runs, with SendMessage. Added scope stalls an agent. When its '
        'spec changes, stop it and start a new one with the final spec; start a separate agent for separate work.'])[-3:]))
    log('%s new work sent to a running agent with SendMessage, no new agent: noted for the next prompt' % full[:8],
        'agents ')


def prose(text):
    """The reply without its code blocks: what the check reads."""
    return FENCE.sub('', text).strip()


def at_limit(sid=None, transcript=None):
    """True when this session must wait under its usage setting (limit-hook.py); with no session, at the
    usage limit when no one chose usage credits."""
    try:
        import importlib.util
        spec = importlib.util.spec_from_file_location(
            'limit', os.path.join(os.path.dirname(os.path.abspath(__file__)), 'limit-hook.py'))
        m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)
        return m.held(sid, transcript)
    except Exception:
        return False


def ask(text, sid=None, transcript=None):
    """Haiku's list of breaks, or OK. Hooks off and this session's variables dropped, so the check is a plain
    call that never starts another check. Skipped (OK) while the session waits at its usage limit or its own
    hold, so it spends nothing."""
    if at_limit(sid, transcript):
        return 'OK'
    env = kit_env.clean_env(drop_prefixes=kit_env.SESSION_PREFIXES)
    env['STE_JUDGE'] = '1'
    t = text if len(text) <= 6000 else text[:3000] + '\n[...]\n' + text[-3000:]
    r = subprocess.run(
        [CLAUDE, '-p', '--model', MODEL, '--effort', 'low', '--no-session-persistence', '--strict-mcp-config',
         '--tools', '', '--settings', '{"disableAllHooks":true}', '--system-prompt', CHECK,
         'Reply to check:\n\n' + t],
        capture_output=True, text=True, timeout=TIMEOUT, env=env, cwd='/tmp')
    if r.returncode:
        raise RuntimeError('exit %d %s' % (r.returncode, (r.stderr or r.stdout).strip()[:120]))
    return r.stdout.strip()


def check(data):
    full = data.get('session_id') or ''
    sid = full[:8]
    if data.get('stop_hook_active'):
        return  # another hook sent this reply back; its rewrite isn't checked again
    text = prose(last_reply(data.get('transcript_path') or ''))
    if len(text) < MIN_PROSE:
        return
    t0 = time.time()
    try:
        answer = ask(text, full or None, data.get('transcript_path'))
    except Exception as e:
        return log('%s error %s: %s' % (sid, type(e).__name__, str(e)[:160]))
    secs = time.time() - t0
    if not answer:
        return log('%s error empty answer (%.1fs)' % (sid, secs))
    if answer.strip().upper().rstrip('.') == 'OK':
        return log('%s ok (%.1fs)' % (sid, secs))
    lines = [l.strip(' -*') for l in answer.splitlines() if l.strip()]
    asks = any(l.upper().rstrip('.') == 'ASKS FOR A GO' for l in lines)
    items = [l for l in lines if l.upper().rstrip('.') not in ('ASKS FOR A GO', 'OK')][:8]
    if (not items and not asks) or len(answer) > 1200:  # not the list asked for: let the reply through
        return log('%s error unreadable answer %r (%.1fs)' % (sid, answer[:80], secs))
    if not ste_on():  # the person's own style: only the go counts
        items = []
        if not asks:
            return log('%s ok, own style (%.1fs)' % (sid, secs))
    note = []
    if items:
        note.append(STE_NOTE % '; '.join(items))
    if asks:
        note.append(GO)
    if full:
        notes(lambda a: a.__setitem__(full, (a.get(full, []) + [' '.join(note)])[-3:]))
    log('%s noted for the next prompt (%.1fs): %s'
        % (sid, secs, '; '.join(items + (['asks for a go'] if asks else []))))


def pending(data):
    """The saved misses for this session, cleared as they are read. A miss on words that are not STE, saved before the
    person turned "Simplified Technical English" off, is dropped."""
    full = data.get('session_id') or ''
    missed = notes(lambda a: a.pop(full, [])) if full else []
    return missed if ste_on() else [m for m in (STE_NOTED.sub('', n).strip() for n in missed) if m]


def parts():
    """LEAD and RULES in pieces of at most SIZE characters, cut between rules (each rule is one line that starts
    "- "); every piece after the first starts with MORE, so the session knows it goes on from the one before."""
    text = RULES if ste_on() else RULES.replace(STE_RULE, OWN_RULE)
    rules = ['- ' + r for r in text.strip('\n').split('\n- ')]
    rules[0] = rules[0][2:]
    out, cur = [], LEAD
    for r in rules:
        if len(cur) + 2 + len(r) > SIZE:
            out.append(cur)
            cur = MORE
        cur += ('\n\n' if cur in (LEAD, MORE) else '\n') + r
    out.append(cur)
    n = len(out)
    return [p.replace(MORE, MORE % (i + 1, n), 1) if i else p for i, p in enumerate(out)]


def main():
    if os.environ.get('STE_JUDGE') or os.environ.get('EFFORT_JUDGE'):
        return
    try:
        data = json.load(sys.stdin)
    except ValueError:
        return
    if '--check' in sys.argv:
        try:
            manager_check(data)
        except Exception as e:
            log('%s error manager check %s: %s' % ((data.get('session_id') or '')[:8], type(e).__name__, e), 'agents ')
        try:
            queue_check(data)
        except Exception as e:
            log('%s error agent queue check %s: %s' % ((data.get('session_id') or '')[:8], type(e).__name__, e), 'agents ')
        try:
            icon_check(data)
        except Exception as e:
            log('%s error icon check %s: %s' % ((data.get('session_id') or '')[:8], type(e).__name__, e), 'icons  ')
        try:
            reply_wait_check(data)
        except Exception as e:
            log('%s error reply wait check %s: %s' % ((data.get('session_id') or '')[:8], type(e).__name__, e), 'watch  ')
        try:
            mc_check(data)
        except Exception as e:
            log('%s error multiple choice check %s: %s' % ((data.get('session_id') or '')[:8], type(e).__name__, e), 'mc     ')
        return check(data)
    try:
        part = int(sys.argv[1])
    except (IndexError, ValueError):
        part = 1
    pieces = parts()
    if not 1 <= part <= len(pieces):
        return
    text = pieces[part - 1]
    if part == len(pieces):  # the multiple choice rule, then the note from the last reply's check, once, after the rules
        try:
            mc = mc_part(data)
        except Exception as e:
            mc = ''
            log('%s error multiple choice rule %s: %s' % ((data.get('session_id') or '')[:8], type(e).__name__, e), 'mc     ')
        if mc:
            text += '\n' + mc
        try:
            missed = pending(data)
        except OSError:
            missed = []
        if missed:
            text += '\n\nFrom the check of your last reply: ' + ' '.join(missed)
    print(json.dumps({'hookSpecificOutput': {'hookEventName': 'UserPromptSubmit', 'additionalContext': text}}))


if __name__ == '__main__':
    main()

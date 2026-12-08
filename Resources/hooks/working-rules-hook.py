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
Kit sends a session a certain prompt goes in that prompt (wait.py NOTIFY, watch.py, checkin-timer.py), and command
syntax goes in the command's --help (claude-wait --help), not here.

Stop (--check, runs in the background): the last rule says replies are written in ASD-STE100 Simplified
Technical English. A rule in the context is a request; this is the check. When Claude finishes a reply, the
reply's prose goes to a quick side call (Haiku, with hooks off and no API key) that names the words and sentences that
clearly break STE, or answers OK. The check never sends a reply back: a reply the person has already seen
can't be changed, so a send-back only shows a second copy of it. A miss is saved for the session instead
and goes in front of the session's next prompt, so the next reply uses the approved words. Replies with no
prose (code only, or under a few words) are not checked. Any failure (no Claude Code, a slow answer, an
unreadable one) is logged and nothing is saved.

The same Stop hook also checks the manager rule, with no model call: when the work since the person's last
message made more than 8 tool calls in the chat and started no agent, a note goes in front of the next prompt.
And the agent queue check, with no model call: when the person's last message got a long SendMessage to an agent
that runs (new work queued on it) and no new agent, a note goes in front of the next prompt.
And the status icon check, with no model call: a status table cell in the reply with more than one of
✅ 🔄 🔴 ⚪ gets a note in front of the next prompt. And the reply wait check, with no model call: work that
contacted someone whose answer comes as a message (a mail or a draft, a web form, a supplier's messenger, read from
the session's records and its agents' by watch.py) and set no wait for it but a time gets a note in front of the
next prompt, with the claude-wait command to set.

Logged to ~/Library/Logs/sttark-claude-kit.log, lines starting "ste" (the reply check), "agents" (the
manager check and the agent queue check), "icons" (the status icon check) and "watch" (the reply wait check).
"""
import fcntl, json, os, re, subprocess, sys, time
sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
import kit_env  # no API key or auth token reaches a claude call (kit_env.py)

# STTARK_KIT_DIR and STTARK_KIT_LOG are for tests: a copy of the state folder and of the log.
LOG = os.environ.get('STTARK_KIT_LOG') or os.path.expanduser('~/Library/Logs/sttark-claude-kit.log')
NOTES = os.path.join(os.environ.get('STTARK_KIT_DIR') or os.path.expanduser('~/Library/Application Support/SttarkClaudeKit'),
                     'working-notes.json')  # misses per session
MANAGER_MAX = 8     # tool calls a turn may make in the chat with no agent before the manager check notes it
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
- Visuals are better than text. A diagram is a real image, never text art.
- Answer the person's questions first. Then keep working unless they say otherwise.
- A question is not an instruction. Do not infer one from it.
- Before building, give the plan in two lines plus a step count. If the work grows past that step count, stop \
and check in. Giving the plan is not asking: give it and start in the same turn.
- Do not ask for a go when the next step is clear and can be undone. Do it, then tell the person. Ask only \
before a step that deletes, sends, publishes or spends money, or when two ways lead to different work and the \
choice is the person's. Never end a turn with an offer such as "say the word" or "give me the go" for work you \
already recommend.
- Shortest reply that fully answers. One sentence is fine. Cut preamble, pleasantries, restating the question, \
recaps of what you just did, closing offers, "let me know if". Never end with commentary on the work.
- Give a warning only when it changes what the person does. Put it first, not at the end.
- When the person gives an example, treat it as one instance of a pattern. Fix every instance.
- Don't know it? Search. Don't guess.
- Run the tool, show the result, then comment. No narration mid-task.
- Work like a manager, not a worker. Give each task that takes more than a few tool calls to a subagent that \
runs in the background, then come back to the person immediately. Reading, research, design and checks are tasks \
too: start the agent before your third tool call on that work, not after the work has grown. Use agents in \
parallel, not one long queue on one agent. When the person gives several tasks, start one agent for each task in the \
same message. Also divide one large build into parts that agents can build at the same time (for example: the data \
and API, the page, the import flow), and start one agent for each part in the same message. Before you start one agent for a build, list the parts \
that can be built at the same time. If there are 2 or more, start one agent for each part. Use one agent only if \
you can say why the parts must be built one after the other. Parts that share code are still parts: first write \
the shared interface (types, function signatures, API shape) and merge it, in 10 minutes or less, then start one \
agent for each part on that interface. In the plan line, give the number of agents and what each one builds. \
Give each agent that \
changes files its own git worktree, and merge their pull requests one at a time. When the person adds work while \
an agent runs, start a new agent for the new part. Do not send it to that agent with SendMessage, unless it changes \
what that agent builds now. Give each agent a name that matches its part. Do not use fork agents: a fork runs at \
the session's effort level and cannot get a level for its own work. Start a new agent with full instructions, and \
put the facts it needs from the chat in its brief. When an agent completes, tell the person in one or two lines \
what it found or did. Keep the chat for direction and decisions. Do the work in the chat only for one lookup or a one-line fix.
- When a prompt holds more than one ask, number the asks. At every end of turn, give a table with each ask \
and its status, each status starting with its icon so the person sees it at a glance: ✅ Done, 🔄 In progress, \
🔴 Needs you (say what you need), ⚪ Dropped (say why). Keep each ask in the table until it is done or the \
person drops it. Nothing may go missing without showing in the table. Each row shows exactly one status icon, \
never two in one cell (not "🔄 In progress. Then 🔴 you select"). When one part of an ask is in progress and \
one part needs the person, show the icon of the state that matters now and say the other part in words, or \
split the ask into two rows.
- Waits on others: before you end a turn that waits on someone or something outside the session (a pull request \
someone else merges, a reply to a mail or a form, a check at a set time), hand the wait to Sttark Claude Kit with \
claude-wait. Do the same when the person asks "let me know when they reply", "has X replied?" or the like about \
something no wait covers yet. Set the wait on the channel that the answer comes on. Run claude-wait --help for the forms before \
your first wait in a session. The Kit also watches for replies by itself for 7 days, but that is a safety net, not a \
wait: it stops when the person archives a session with no open wait. So set a wait for each answer that you need. \
Pick the deadline with judgment: who you wait on, how fast they answer, how urgent the work is, and weekends. Put the \
deadline and its reason in --why, in one line. End the turn with one handoff line, such as: "I am watching for New \
Star's reply until Mon 11/16 9 AM. You can archive this session."
- Repo work: pull latest from remote before you work, and read the project docs before you change anything. The \
projects have history.
- UI and layout: function over form. Usability is king. See it rendered before calling it done.
- Asana tasks: give the full URL, https://app.asana.com/0/0/[task_gid].
- No em-dashes or double hyphens in prose. Code, CLI flags and file syntax are exempt.
- End of turn: where we stand, what is left, what you need from the person. If nothing is left and nothing is \
needed, one line.
- Write replies in ASD-STE100 Simplified Technical English. Before you send a reply, check each word against the \
STE dictionary. Replace each word that is not approved."""

KIT = os.environ.get('STTARK_KIT_DIR') or os.path.expanduser('~/Library/Application Support/SttarkClaudeKit')

# With the Orchestrator switch on, these rules take the place of the kit rules that start the same way, so a
# session never gets two answers (plan D10). The orchestrator skills in Resources/skills say the same.
ORCHESTRATOR_RULES = {
    '- Before building,': """\
- Before building, give the plan in two lines plus a step count, then start in the same turn. Giving the plan \
is not asking. If the work grows past that step count, stop and check in. Write the tests first where the repo \
has tests. In a Sttark app repo, page-check is the UI test.""",
    '- Work like a manager,': """\
- Work like a manager, not a worker (Orchestrator is on). Give work of more than a few tool calls, or more than \
about 3 files of context, to a named background agent (implementer, ops, researcher, validator, visual-check) \
with a full brief. Never use a fork agent. Do the work in the chat only when it takes at most 2 tool calls and \
the result is under about 2k tokens: the inline guard stops more. When the person gives several tasks, start \
one agent for each task in the same message. Give each agent its own git worktree when two agents could change \
the same files. In the main session, never use cd in Bash. Use git -C <path> or a subshell ( cd <path> && ... ), \
so the session folder never moves. Agents can use cd in their own worktrees. The validator agent checks all \
delegated work, and only its verdict comes back to the chat. \
When an agent completes, tell the person in one or two lines what it found or did. Keep the chat for direction \
and decisions.
- Ask questions with the grilling skill only when the acceptance criteria are unclear or there is a real design \
fork. A grilling round is a real question, not asking for a go. When the item is clear, give the plan and start.""",
    '- When a prompt holds more than one ask,': """\
- Keep each open question, each action for the person and each piece of work in OPEN.md, with claude-open. Add a \
question with claude-open ask "<question>" --why "<1 or 2 sentences of background>" --rec "<your recommendation>". \
It prints the ID, for example Q14. Add an action that only the person can do with claude-open todo "<text>" \
--why "<why it is needed, one short sentence>" --steps "<the exact command or steps>". Write a command as \
--steps '$ <command>', in single quotes so the shell does not change it, and use one --steps for each step. Add a \
piece of work with claude-open work "<text>" --status "<status>". Use claude-open edit <ID> when an item changes, \
for example the status of work. Use claude-open close <ID> when it is done or dropped. Close work with --answer, \
and give the evidence in it (tests, page-check, PR, validator verdict). Close a work item when its work ends; \
parked work goes in the plan's backlog, not OPEN.md. Stop an agent that wrote nothing for 30 minutes with \
TaskStop, and say why. Put each file, page or artifact you make \
for the person in OPEN.md, under Made for you. Use claude-open file "<path or URL>" "<what it is>". The Kit adds \
most of them by itself. Put the ID with each question in your \
message. The person answers with a line that starts with the ID, for example "Q14: 30 days". Never print a table \
of asks. End each message with the line that claude-open link prints. Do not change the line: its link is the full \
path of OPEN.md. Never send OPEN.md as a file card: the link line is the only way to show it.""",
    '- End of turn:': """\
- End of turn: give the answer, then the line that claude-open link prints. What is left, and what you need from \
the person, goes in OPEN.md, not in the message. If nothing is left and nothing is needed, the answer is one line.""",
}


# With the Orchestrator on, one more rule says whether the Production guard switch is on (the orchestrate skill points at
# this line: "Production guard is on" or "Production guard is off").
GUARD_RULES = {
    True: """\
- Production guard is on. The Kit stops a push to main or master, a merge, a deploy and a production migration until \
the person types `approve push-main`, `approve merge`, `approve deploy` or `approve migrate`. For a push to main and a \
merge, the stop names a request file: start the `change-summary` agent with only that file path, show the person its \
bullets, then ask for the approval. A new commit needs a new summary. The secret scan checks every push; for a false \
alarm the person types `approve push`.""",
    False: """\
- Production guard is off. You may pull, push and merge with no approval. A deploy, a production migration and a pass 2 \
still need the person to type `approve deploy`, `approve migrate` or `approve pass2`. The secret scan still checks every \
push: it stops a push that sends a secret, and for a false alarm the person types `approve push`. Claude Code's own \
permission limits still apply.""",
}


def orchestrator_on():
    try:
        return json.load(open(os.path.join(KIT, 'state.json'))).get('orchestrator') is True
    except (OSError, ValueError):
        return False


def prod_guard_on():
    """The Production guard switch in state.json: on when the key is missing, off only for a literal false."""
    try:
        return json.load(open(os.path.join(KIT, 'state.json'))).get('prod_guard') is not False
    except (OSError, ValueError, AttributeError):
        return True


def rules(orchestrator=None):
    """The rules text: RULES, with the orchestrator's rules in place of the ones they replace when it is on, and the
    Production guard rule before the last rule."""
    if not (orchestrator_on() if orchestrator is None else orchestrator):
        return RULES
    out = []
    for rule in re.split(r'\n(?=- )', RULES):
        swap = next((v for k, v in ORCHESTRATOR_RULES.items() if rule.startswith(k)), None)
        out.append(swap or rule)
    out.insert(len(out) - 1, GUARD_RULES[prod_guard_on()])
    return '\n'.join(out)


CHECK = """You check a reply for ASD-STE100 Simplified Technical English. The rules that matter:
- Only approved words, each with its one approved meaning. Common words that are not approved: caveat, utilize, \
leverage, ensure, in order to, prior to, robust, seamless, facilitate, implement (as "do"), perform (use "do"), \
commence, terminate (use "stop"), subsequently, approximately (use "about" with care), obtain (use "get"), \
require (use "need"), additional (use "more"), currently (use "now").
- Sentences of 20 words or fewer in instructions and 25 or fewer in descriptions.
- Active voice, present tense. No -ing nouns (use "the test" not "the testing"). No slang.
- Allowed as they are: technical names, product and place names, people's names, quoted terms, code, commands, \
file names, URLs and anything in backticks or a code block. Skip those.

Lean toward OK: name only clear breaks, the kind an STE editor marks on first read. A borderline word is fine.

Also look at how the reply ends. A second rule: Claude does not ask for a go before a step that is clear and \
can be undone. A reply that ends by asking permission for such a step ("say the word and I will build it", \
"give me the go", "want me to...?", "shall I...?") breaks it. It is fine to ask before a step that deletes, \
sends, publishes or spends money, or when two ways lead to different work and the choice is the person's. \
Lean toward OK here too. A round of numbered questions about what to build, each with a recommended answer \
(a grilling round), is a real question, not asking for a go.

Answer with the single word OK, or a list of at most 8 items, one per line, each "word or phrase: the approved \
word to use" or "sentence too long: its first five words...". When the ending asks for a go, add one line \
that is exactly: ASKS FOR A GO. Nothing else."""
GO = 'Your last reply asked for a go it did not need. Do not ask for a go: do the work, then report.'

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
        'This work made %d tool calls in the chat and started no agent. Give work of more than a few tool calls '
        'to a background agent, and keep the chat for the person.' % calls])[-3:]))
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
        'Your last turn sent new work to an agent that runs, with SendMessage, and started no new agent. Start a new '
        'agent, in its own git worktree, for each new part. Use SendMessage only when it changes what that agent '
        'builds now.'])[-3:]))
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
    call that never starts another check. ANTHROPIC_API_KEY and ANTHROPIC_AUTH_TOKEN are dropped too, for every
    caller (the reply check, `whats-new.py ste`, ste-hook.py): the call uses the Claude Code sign-in, never a key.
    Skipped (OK) while the session waits at its usage limit or its own hold, so it spends nothing."""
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
    note = []
    if items:
        note.append('Your last reply had words that are not STE: ' + '; '.join(items)
                    + '. Use the approved words from now on.')
    if asks:
        note.append(GO)
    if full:
        notes(lambda a: a.__setitem__(full, (a.get(full, []) + [' '.join(note)])[-3:]))
    log('%s noted for the next prompt (%.1fs): %s'
        % (sid, secs, '; '.join(items + (['asks for a go'] if asks else []))))


def pending(data):
    """The saved misses for this session, cleared as they are read."""
    full = data.get('session_id') or ''
    return notes(lambda a: a.pop(full, [])) if full else []


def parts():
    """LEAD and RULES in pieces of at most SIZE characters, cut between rules (each rule is one line that starts
    "- "); every piece after the first starts with MORE, so the session knows it goes on from the one before."""
    pieces = ['- ' + r for r in rules().strip('\n').split('\n- ')]
    pieces[0] = pieces[0][2:]
    out, cur = [], LEAD
    for r in pieces:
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
        return check(data)
    try:
        part = int(sys.argv[1])
    except (IndexError, ValueError):
        part = 1
    pieces = parts()
    if not 1 <= part <= len(pieces):
        return
    text = pieces[part - 1]
    if part == len(pieces):  # the note from the last reply's check, once, after the rules
        try:
            missed = pending(data)
        except OSError:
            missed = []
        if missed:
            text += '\n\nFrom the check of your last reply: ' + ' '.join(missed)
    print(json.dumps({'hookSpecificOutput': {'hookEventName': 'UserPromptSubmit', 'additionalContext': text}}))


if __name__ == '__main__':
    main()

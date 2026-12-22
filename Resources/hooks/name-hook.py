#!/usr/bin/python3
"""Claude Code UserPromptSubmit hook, turned on with "Name sessions automatically" in the Sttark Claude Kit menu.

Gives each session a short handle for its project or area, like "Order Page" or "Label Printer", instead of
the long description Claude generates. On each prompt, if the session has no custom name yet (Claude Code
passes the name in `session_title` once one is set, by you or by this hook), a quick side call reads the
prompt and the conversation so far and picks a handle. On the first prompt after a resume Claude Code passes no
`session_title`, so the hook reads the session's name from its transcript or the Kit's record first (name_now()). It reuses one of your existing handles when the
session belongs to the same area. If it can't tell yet what the session is about, it waits for a later
prompt. It looks again at a name it chose after the 3rd, 6th and 12th prompt and every 12th after that,
and renames the session when the work has moved to another topic. It never changes a name you set. When it names
or renames a lead, the lead's open builders take the new name before their work (push(), builder.py follow()).

A builder (claude-builder, builder.py) gets its title on the server, "<lead title> · <work>", which Claude Code does
not pass here. When its lead gave no --work, this hook names the work from the builder's first prompt (the spec)
and looks again as above, always with its lead's "<lead title> · " start (the new one after a lead's rename), and
never with a title that another open builder of the same lead has. A work name that is the lead's title gives
"<lead title> · Builder" (builder.py work_in()). Other builders it leaves alone.

A session that names other sessions by their id (to ask about them, say) never takes one of their titles
(named_others()).

Every handle it sees on a named session is remembered, so new names follow your own. Decisions go to the
same log as the effort checks, ~/Library/Logs/sttark-claude-kit.log.
"""
import importlib.util, json, os, re, sys, time
sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
import kit_env  # no API key or auth token reaches a claude call (kit_env.py)

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location('effort', os.path.join(HERE, 'effort-hook.py'))
effort = importlib.util.module_from_spec(spec)
spec.loader.exec_module(effort)

NAMER = """You name Claude Code sessions. The name is the topic in the person's day that the session \
belongs to: the bucket they'd file it under, shared by every session on that topic. 1 to 3 words, like a \
folder name. Think of their day as a handful of ongoing topics (a website, a machine, a building, a project, a \
person they manage, a hobby) and pick the one this session is part of. Never name the task, part, symptom or \
question inside the topic: a broken comment link on the docs site is "Docs", not "Comment Highlight"; a code \
question about the warehouse's walkways is "Warehouse", not "Warehouse Egress"; a reply about someone's \
promotion is that person's name or "Team", not "Reply to Manager". Keep names, product names and acronyms as they \
are written.

If the session belongs to the topic of one of the person's existing names, use that name exactly as written. \
It has to fit the name's whole meaning, not just share a word with it: a name about one building's monitoring \
tool doesn't fit work on the controls of every building. When the work is broader than an existing name, make a \
broader one ("HVAC Updates", not "South B LGMV"). A name with a specific tool, unit, code or acronym in it \
(LGMV, CH03, a model number) fits only sessions about that specific thing; general work on the same system \
goes under the general name. Never reuse a name just because nothing else fits.

If the conversation doesn't yet show what the session is about (a greeting, a bare "yes", a question with \
no subject), answer WAIT.

Answer with the handle alone on one line, or WAIT."""


RECHECK_EVERY = (3, 6, 12)  # prompts after which a name this hook chose is looked at again; then every 12th

RENAMER = NAMER.replace("If the conversation doesn't yet show", "The session already has a name this tool chose \
earlier. Sessions drift: the first message may have been about something the session soon left behind. Read \
what the session is mostly about now. If the current name still fits, answer KEEP. If not, answer the new \
name.\n\nIf the conversation doesn't yet show") + " Or KEEP."


BUILDER_NAMER = """You name a builder: a Claude Code session that does one build in a repo for a lead session. \
The name says what it builds, in 2 to 4 words, in sentence case, like a short task name: "Roll count", "Label \
sizes", "Quote form fix". Name the build, not the repo, the lead's topic or the steps. Keep names, product names \
and acronyms as they are written. Never use a name that one of the lead's other builders has.

If the text doesn't yet show what the builder builds, answer WAIT.

Answer with the name alone on one line, or WAIT."""

BUILDER_RENAMER = BUILDER_NAMER.replace("If the text doesn't yet show", "The builder already has a name this tool \
chose earlier. If it still fits what the builder builds now, answer KEEP. If the work moved to another build, \
answer the new name.\n\nIf the text doesn't yet show") + " Or KEEP."

KIT_LINE = '[Sttark Claude Kit] '  # the start of each line that claude-builder and claude-send put before a text
BUILDER_WAIT = 10  # seconds the hook waits on a builder's first prompt for claude-builder to record the builder


def known_handles(state):
    return state.get('handles', [])


LINK_ID = re.compile(r'\b(?:cse|session|cshk)_([A-Za-z0-9]{12,})')  # a claude.ai id, or a session link (id + more)
CONV_ID = re.compile(r'\b([0-9a-f]{8})(?:-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})?\b')  # a conversation id, or its start


def named_others(sid, local_id, text, state):
    """The titles of the other sessions that `text` names by id: their claude.ai id (cse_, session_ or a link), or
    their conversation id (whole, or its first 8 characters as in the Kit's log). This session asks about them but is
    not them, so none of these is its name. Lowercase."""
    tokens = set(LINK_ID.findall(text or ''))
    starts = set(CONV_ID.findall(text or '')) - {(local_id or '')[:8]}
    known = {}
    for x in ((state.get('app_list') or {}).get('sessions') or []):
        if x.get('id') and x.get('title'):
            known.setdefault(x['id'], [x['title'], ''])
    for cse, x in (state.get('sessions') or {}).items():
        k = known.setdefault(cse, ['', ''])
        k[0] = k[0] or x.get('title') or ''
        k[1] = os.path.basename(x.get('transcript') or '')[:8]
    out = set()
    for cse, (t, cid) in known.items():
        body = cse.split('_', 1)[-1]
        if t.strip() and cse != sid and ((len(body) >= 12 and any(x.startswith(body) for x in tokens))
                                         or (cid and cid in starts)):
            out.add(t.strip().lower())
    return out


def push(sid, name):
    """Claude Code keeps the name on this Mac, and the Claude app sets its own automatic title a few seconds
    after the first prompt, which replaces it there. So set the name on the server too, after that title lands,
    and once more in case it lands late. A lead's open builders take the new name at once (effort follow_lead())."""
    effort.follow_lead(sid, name, 'the name hook renamed it')
    for wait in (15, 45):
        time.sleep(wait)
        try:
            if effort.sse().session(sid).get('title') != name:
                effort.sse().rename(sid, name)
                effort.log(f'name   {sid[4:12]} set "{name}" in the Claude app')
        except Exception as e:
            effort.log(f'name   {sid[4:12]} could not set "{name}" in the Claude app: {e!r}')
            return
    effort.fetch_title(sid)


def main():
    if len(sys.argv) == 4 and sys.argv[1] == '--push':
        push(sys.argv[2], sys.argv[3])
        return
    if os.environ.get('EFFORT_JUDGE'):
        return
    data = json.load(sys.stdin)
    sid = effort.own_cse(data.get('session_id'), data.get('transcript_path'))
    title = (data.get('session_title') or '').strip() or name_now(data.get('transcript_path'), sid)
    effort.limit_for(data.get('session_id'), data.get('transcript_path'), sid)   # this session's usage setting decides
    st = effort.peek()
    bld = builder_of(st, sid)
    if bld is None and sid and (data.get('prompt') or '').startswith(KIT_LINE + 'Work in '):
        # a builder's first prompt: claude-builder records it when its Claude Code runs; none in time: leave it alone
        bld = wait_builder(sid) or {}
    if bld is not None:
        return name_builder(data, sid, title, bld)
    mine = st.get('auto_names', {}).get(sid) if sid else None
    if title and title == mine:
        # A name this hook chose: look again now and then, in case the session moved to another topic.
        with effort.state() as s:
            n = s.setdefault('name_prompts', {}).get(sid, 0) + 1
            s['name_prompts'][sid] = n
        if n in RECHECK_EVERY or (n > 12 and n % 12 == 0):
            return rename(data, sid, title)
        return
    if title:
        # Named already: remember the handle so new names can reuse it, and leave the session alone.
        with effort.state() as s:
            h = s.setdefault('handles', [])
            # only short names are handles; a long one is Claude's own description, or a message used as a name
            if title not in h and len(title.split()) <= 4 and len(title) <= 40 and title not in s.get('auto_names', {}).values():
                h.insert(0, title)
                del h[60:]
                effort.log(f'name   {data.get("session_id", "")[:8]} has "{title}", remembered as a handle')
        return
    name_it(data, sid)


def name_now(path, sid):
    """The session's name when Claude Code passes no `session_title`, as on the first prompt after a resume: the
    last custom-title in its transcript, else the title in the Kit's record of it. '' when it has none, so only a
    session with no name anywhere is named from the start."""
    last = ''
    try:
        for line in open(path or ''):
            if '"custom-title"' in line:
                try:
                    last = (json.loads(line).get('customTitle') or '').strip() or last
                except ValueError:
                    pass
    except OSError:
        pass
    if last or not sid:
        return last
    return ((effort.peek().get('sessions') or {}).get(sid) or {}).get('title') or ''


def ask_model(system, ask):
    import subprocess
    if effort.at_limit():
        return ''   # no name for now: nothing is spent at the usage limit
    env = kit_env.clean_env(drop_prefixes=kit_env.SESSION_PREFIXES)
    env['EFFORT_JUDGE'] = '1'
    r = subprocess.run([effort.CLAUDE, '-p', '--model', effort.model(), '--effort', 'low',
                        '--no-session-persistence', '--strict-mcp-config', '--tools', '',
                        '--settings', '{"disableAllHooks":true}', '--system-prompt', system, ask],
                       capture_output=True, text=True, timeout=25, env=env, cwd='/tmp')
    return (r.stdout.strip().splitlines() or [''])[0].strip().strip('"').strip()


def first_prompts(path, n=2, cut=400):
    out = []
    try:
        for line in open(path):
            e = json.loads(line)
            if e.get('type') == 'user' and not e.get('isMeta'):
                t = effort.clean(effort.text_of((e.get('message') or {}).get('content')))
                if t and not t.startswith('<'):
                    out.append(t[:cut])
                    if len(out) >= n:
                        break
    except (OSError, ValueError):
        pass
    return out


def not_theirs(others):
    """The line of the ask that names the other sessions' titles (named_others()), or ''."""
    return (f'This session refers to other sessions by their id. Their names are never its name: '
            f'{", ".join(sorted(others))}\n\n') if others else ''


def rename(data, sid, current):
    prompt = effort.clean(data.get('prompt'))
    st = effort.peek()
    start = first_prompts(data.get('transcript_path', ''))
    context = effort.recent(data.get('transcript_path', ''), prompt, turns=10)
    others = named_others(sid, data.get('session_id'), '\n'.join([prompt, context] + start), st)
    if current.lower() in others:  # it took the name of a session it only asks about: a new name, not KEEP
        effort.log(f'name   {sid[4:12]} "{current}" is the name of a session it names by id; names it again')
        return name_it(data, sid)
    handles = [h for h in known_handles(st) if h != current and h.lower() not in others]
    ask = (f'Current name: {current}\n\nThe person\'s other names: {", ".join(handles) or "(none)"}\n\n' + not_theirs(others) +
           f'How the session started:\n' + '\n'.join('- ' + p for p in start) +
           f'\n\nRecent conversation:\n{context or "(none)"}\n\nLatest message:\n{prompt[:2000]}\n\nKEEP or new name?')
    t0 = time.time()
    try:
        name = ask_model(RENAMER, ask)
    except Exception as e:
        effort.log(f'name   {sid[4:12]} recheck failed: {e!r}')
        return
    if not name or name.upper() in ('KEEP', 'WAIT') or len(name) > 40 or name == current or name.lower() in others:
        effort.log(f'name   {sid[4:12]} keeps "{current}" ({time.time() - t0:.1f}s)'
                   + (f': "{name}" is the name of a session it names by id' if name and name.lower() in others else ''))
        return
    effort.log(f'name   {sid[4:12]} "{current}" -> "{name}": the session moved on ({time.time() - t0:.1f}s)')
    apply(sid, name)


def apply(sid, name, work=None):
    print(json.dumps({'hookSpecificOutput': {'hookEventName': 'UserPromptSubmit', 'sessionTitle': name}}))
    if not sid:
        return
    with effort.state() as s:
        s['sessions'].setdefault(sid, {}).update(title=name, title_at=time.time())
        s.setdefault('auto_names', {})[sid] = name
        if work is not None and sid in (s.get('builders') or {}):
            s['builders'][sid].update(title=name, work=work)
    push_later(sid, name)


def push_later(sid, name):
    import subprocess
    subprocess.Popen([sys.executable, os.path.abspath(__file__), '--push', sid, name],
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                     stderr=subprocess.DEVNULL, start_new_session=True)


def builder_of(st, sid):
    """The record of the builder that session `sid` is, when it is not done, else None (builder.py, `builders`)."""
    return next((b for b in (st.get('builders') or {}).values()
                 if sid and b.get('cse') == sid and not b.get('done_at')), None)


def wait_builder(sid):
    end = time.time() + BUILDER_WAIT
    while time.time() < end:
        time.sleep(0.5)
        b = builder_of(effort.peek(), sid)
        if b is not None:
            return b
    return None


def spec_of(text):
    """A builder's prompt without the Kit's own lines (where it works, that it is the builder, who sent it)."""
    return '\n'.join(l for l in effort.clean(text).splitlines() if not l.startswith(KIT_LINE)).strip()


def name_builder(data, sid, title, b):
    """Name the work of a builder that its lead started with no --work (`auto`), and look again now and then, as for
    any session: "<start><work>", where the start ("<lead title> · ") stays, unique among the lead's open builders."""
    if not b.get('auto') or not b.get('start'):
        return  # its lead named its work (--work), or gave it its whole title (--title)
    mine = effort.peek().get('auto_names', {}).get(sid)
    if title and title not in (mine, b.get('title'), *(b.get('was') or [])):
        return  # a name set by hand (`was`: its titles before its lead's renames, which Claude Code here still has)
    if mine:
        with effort.state() as s:
            n = s.setdefault('name_prompts', {}).get(sid, 0) + 1
            s['name_prompts'][sid] = n
        if not (n in RECHECK_EVERY or (n > 12 and n % 12 == 0)):
            return
    prompt = spec_of(data.get('prompt'))
    if not prompt:
        return
    bh = builder_module()
    start, taken = b['start'], bh.taken(b.get('lead') or '', sid)
    others = sorted(t for t in taken if t)
    first = spec_of('\n'.join(first_prompts(data.get('transcript_path', ''), 1, 3000))) if mine else ''
    ask = ((f'Current name: {b.get("work") or ""}\n\n' if mine else '') +
           f'The lead\'s title: {b.get("lead_title") or "(none)"}\n\n'
           f'Titles of the lead\'s other builders: {", ".join(others) or "(none)"}\n\n' +
           (f'The first spec:\n{first}\n\n' if first else '') +
           (f'Recent conversation:\n{effort.recent(data.get("transcript_path", ""), prompt, turns=10) or "(none)"}\n\n'
            if mine else '') +
           f'Latest message:\n{prompt[:3000]}\n\n' + ('KEEP or new name?' if mine else 'Name?'))
    t0 = time.time()
    try:
        work = ask_model(BUILDER_RENAMER if mine else BUILDER_NAMER, ask)
    except Exception as x:
        effort.log(f'name   {sid[4:12]} builder name failed: {x!r}')
        return
    work = work.rsplit(' · ', 1)[-1].strip()  # the work alone, also when the model gave the start too
    name = bh.unique(start + bh.work_in(work, b.get('lead_title')), taken)
    if (not work or work.upper() in ('KEEP', 'WAIT') or len(work) > bh.WORK_CHARS
            or name in (mine, b.get('title'))):
        effort.log(f'name   {sid[4:12]} builder ' + (f'keeps "{mine}"' if mine else 'wait') +
                   f' ({time.time() - t0:.1f}s)')
        return
    effort.log(f'name   {sid[4:12]} builder ' + (f'"{mine}" -> ' if mine else '-> ') + f'"{name}" '
               f'({time.time() - t0:.1f}s)')
    apply(sid, name, name[len(start):])


def builder_module():
    spec_ = importlib.util.spec_from_file_location('builder', os.path.join(HERE, 'builder.py'))
    m = importlib.util.module_from_spec(spec_)
    spec_.loader.exec_module(m)
    return m


def name_it(data, sid):
    prompt = effort.clean(data.get('prompt'))
    if not prompt:
        effort.log(f'name   {data.get("session_id", "")[:8]} wait: only automatic notes, nothing from the person yet')
        return
    st = effort.peek()
    context = effort.recent(data.get('transcript_path', ''), prompt)
    others = named_others(sid, data.get('session_id'), prompt + '\n' + context, st)
    handles = [h for h in known_handles(st) if h.lower() not in others]
    ask = (f'The person\'s existing handles: {", ".join(handles) if handles else "(none yet)"}\n\n' + not_theirs(others) +
           f'Conversation so far:\n{context or "(none)"}\n\nLatest message:\n{prompt[:3000]}\n\nName?')
    t0 = time.time()
    try:
        name = ask_model(NAMER, ask)
    except Exception as e:
        effort.log(f'name   {data.get("session_id", "")[:8]} failed: {e!r}')
        return
    snippet = re.sub(r'\s+', ' ', prompt)[:60]
    if name and name.lower() in others:
        effort.log(f'name   {data.get("session_id", "")[:8]} wait ({time.time() - t0:.1f}s): "{name}" is the name of a '
                   f'session it names by id | {snippet}')
        return
    if not name or name.upper() == 'WAIT' or len(name) > 40:
        effort.log(f'name   {data.get("session_id", "")[:8]} wait ({time.time() - t0:.1f}s) | {snippet}')
        return
    effort.log(f'name   {data.get("session_id", "")[:8]} -> "{name}" ({time.time() - t0:.1f}s) | {snippet}')
    apply(sid, name)


if __name__ == '__main__':
    main()

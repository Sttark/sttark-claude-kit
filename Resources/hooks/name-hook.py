#!/usr/bin/python3
"""Claude Code UserPromptSubmit hook, turned on with "Name sessions automatically" in the Sttark Claude Kit menu.

Gives each session a short handle for its project or area, like "Order Page" or "Label Printer", instead of
the long description Claude generates. A name has one of three sources, and only the person's is fixed:
- The person typed it, in the Claude app or with /rename (effort-hook.py own_name(), the only place that decides it; a
  name that the person possibly typed counts too). This hook never changes it, and remembers it as a handle.
- This hook chose it (`auto_names`). It looks again after the 3rd, 6th and 12th prompt and every 12th after that, and
  renames the session when the work has moved to another topic.
- All others: the Claude app's automatic title, or a title from another session. A session with an automatic title is
  one with no name, at each prompt until it has one: a quick side call reads the prompt and the conversation so far and
  picks a handle, one of your existing handles when the session belongs to the same area. If it can't tell yet what the
  session is about, it waits for a later prompt. The call gets the repositories that the session and its builders work
  in too (where_it_works()), for a prompt that does not show the topic. A session started with claude-builder --title
  keeps that title, but when the person talks with it, it gets the same looks, counted in the person's own prompts.
When this hook names or renames a lead, the lead's open builders take the new name before their work (push(),
builder.py follow()).

A builder (claude-builder, builder.py) gets its title on the server, "<lead title> · <work>", which Claude Code does
not pass here. When its lead gave no --work, this hook names the work from the builder's first prompt (the spec)
and looks again as above, always with its lead's "<lead title> · " start (the new one after a lead's rename), and
never with a title that another open builder of the same lead has. A work name that is the lead's title gives
"<lead title> · Builder" (builder.py work_in()). A builder with --work it leaves alone.

A session that names other sessions by their id (to ask about them, say) never takes one of their titles
(named_others()).

Every handle that you gave a session is remembered, so new names follow your own. Decisions go to the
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

The facts can say which repositories the session and its builders work in. Use them only when the words don't show \
the topic: a repository's folder name points to a topic, and an existing name for it comes first.

A guess is worse than WAIT, as the next message can show the topic. A part of a page or an app (a tab, a button, a \
comment, an error) with no word or fact on which app it is shows no topic, also when an existing name could fit it.

If the conversation doesn't yet show what the session is about (a greeting, a bare "yes", a question with \
no subject) and the facts don't either, answer WAIT.

Answer with the handle alone on one line, or WAIT."""


RECHECK_EVERY = (3, 6, 12)  # prompts after which a name this hook chose is looked at again; then every 12th

RENAMER = NAMER.replace("If the conversation doesn't yet show", "The session already has a name that this tool or \
another session chose earlier. Sessions drift: the first message may have been about something the session soon left behind. Read \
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
PEER_LINE = 'Another Claude session sent a message:'  # what Claude Code puts before a message from another session
BUILDER_WAIT = 10  # seconds the hook waits on a builder's first prompt for claude-builder to record the builder


def known_handles(state):
    return state.get('handles', [])


def remember(sid, name):
    """The person's own name `name` is a handle that new names can reuse. Only a short one: a long one is a sentence,
    or a message used as a name."""
    if len(name.split()) > 4 or len(name) > 40:
        return
    with effort.state() as s:
        h = s.setdefault('handles', [])
        if name in h or name in s.get('auto_names', {}).values():
            return
        h.insert(0, name)
        del h[60:]
    effort.log(f'name   {(sid or "")[4:12]} has "{name}", remembered as a handle')


def drop_handles():
    """Once (`handles_checked` in the state file): the handles that came from an automatic title or a builder's title,
    before only the person's names were remembered, are no handles."""
    st = effort.peek()
    if st.get('handles_checked'):
        return
    sessions, handles = st.get('sessions') or {}, set(known_handles(st))
    theirs, others = set(), set()
    for b in (st.get('builders') or {}).values():
        others |= {b.get('title'), *(b.get('was') or [])} & handles
    for sid, x in sessions.items():
        for t in {x.get('title'), x.get('server_title')} & handles:
            (theirs if effort.own_name(st, sid) == t or t in effort.kit_titles(st, sid) and t not in others
             else others).add(t)
    gone = others - theirs - set((st.get('auto_names') or {}).values())
    with effort.state() as s:
        s['handles_checked'] = time.time()
        s['handles'] = [h for h in s.get('handles') or [] if h not in gone]
    if gone:
        effort.log('name   no handles any more, as the person did not give them: '
                   + ', '.join(f'"{g}"' for g in sorted(gone)))


def by_person(prompt):
    """Whether the person typed this prompt: not a message from another session, a notice, or a prompt from the Kit.
    A reply to a part of an answer starts with an HTML comment in the Claude app, and is the person's."""
    t = effort.clean(prompt)
    return bool(t) and not re.match(r'<(?!!--)', t) and not t.startswith((KIT_LINE.strip(), PEER_LINE))


def typed_before(path):
    """How many prompts the person typed in this conversation until now (builder.py person_said())."""
    bh, n = builder_module(), 0
    sw = bh.load('same-work')
    try:
        for line in open(path or '', errors='replace'):
            if '"tool_use_id"' not in line and ('"user"' in line or '"queued_command"' in line):
                try:
                    d = json.loads(line)
                except ValueError:
                    continue
                n += isinstance(d, dict) and bh.person_said(d, sw) is not None
    except OSError:
        pass
    return n


FOLDER = re.compile(rb'(?:~|/Users/[^/"\\\s]+|/home/[^/"\\\s]+)/[^\s"\'\\;|&()<>$`*]+')
WORK_TAIL = 2 * 1024 * 1024  # bytes at the end of the conversation in which where_it_works() reads the tool calls


def repos_of(path, cwd):
    """The names of the repositories a session works in, at most 2, the most used first: from the folder it runs in and
    the paths in its tool calls."""
    sw, seen, n = builder_module().load('same-work'), {}, {}
    paths = [cwd] if cwd else []
    for line in effort.tail_bytes(path, WORK_TAIL).split(b'\n') if path else []:
        if b'"tool_use"' in line and b'"assistant"' in line:
            paths += [p.decode('utf-8', 'replace') for p in FOLDER.findall(line)]
    for p in paths:
        if p not in seen:
            if len(seen) >= 400:
                break
            seen[p] = sw.repo(os.path.expanduser(p))
        if seen[p] and not seen[p].startswith(effort.CLAUDE_DIR):
            n[seen[p]] = n.get(seen[p], 0) + 1
    return [os.path.basename(r) for r in sorted(n, key=n.get, reverse=True)[:2]]


def where_it_works(data, sid, state):
    """The line of the ask that says which repositories the session and its builders work in, or ''."""
    try:
        mine = repos_of(data.get('transcript_path') or '', data.get('cwd') or '')
    except Exception as e:
        effort.log(f'name   {(sid or "")[4:12]} its repositories could not be read: {e!r}'[:200])
        mine = []
    theirs = sorted({os.path.basename((b.get('repo') or b.get('folder') or '').rstrip('/'))
                     for b in (state.get('builders') or {}).values() if sid and b.get('lead') == sid} - {''})
    facts = ([f'the session works in the repository {" and ".join(mine)}'] if mine else []) + \
            ([f'its builders work in {", ".join(theirs)}'] if theirs else [])
    return f'Facts: {"; ".join(facts)}.\n\n' if facts else ''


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
    and once more in case it lands late. A lead's open builders take the new name at once (effort follow_lead()).
    When the person renames the session in that time, their name stays."""
    effort.follow_lead(sid, name, 'the name hook renamed it')
    own = effort.own_name(effort.peek(), sid)
    for wait in (15, 45):
        time.sleep(wait)
        now = effort.own_name(effort.peek(), sid)
        if now and now not in (own, name):
            effort.log(f'name   {sid[4:12]} the person named it "{now}": "{name}" is not set in the Claude app')
            break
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
    path, passed = data.get('transcript_path'), (data.get('session_title') or '').strip()
    effort.limit_for(data.get('session_id'), path, sid)   # this session's usage setting decides
    drop_handles()
    st = effort.peek()
    bld = builder_of(st, sid)
    if bld is None and sid and (data.get('prompt') or '').replace(PEER_LINE, '', 1).lstrip().startswith(KIT_LINE + 'Work in '):
        # a builder's first prompt: claude-builder records it when its Claude Code runs; none in time: leave it alone
        bld = wait_builder(sid) or {}
    given = bool(bld) and bld.get('start') == '' and not bld.get('auto')  # a whole title from its lead (--title)
    if bld is not None and not given:
        return name_builder(data, sid, passed or name_now(path, sid), bld)
    if bld is None and sid and any(b.get('cse') == sid for b in (st.get('builders') or {}).values()):
        return  # a builder that is done keeps its title
    own = effort.own_name(st, sid, path, passed)
    if own:
        return remember(sid, own)
    mine = (st.get('auto_names') or {}).get(sid) if sid else None
    if not mine:
        title, by, _ = effort.custom_title(path)
        if title and by == 'hook':  # this hook named it, with no id for the session yet or on an older link of it
            if not sid:
                return
            mine = title
            with effort.state() as s:
                s.setdefault('auto_names', {}).setdefault(sid, title)
    if given and not by_person(data.get('prompt')):
        return  # from its lead or a notice: a builder keeps the title that its lead gave
    if mine or given:
        # Not the person's name: look again now and then, in case the session moved to another topic.
        late = given and sid not in (st.get('name_prompts') or {}) and typed_before(path) or 0  # before the Kit counted
        with effort.state() as s:
            n = s.setdefault('name_prompts', {}).get(sid, late) + 1
            s['name_prompts'][sid] = n
        if n in RECHECK_EVERY or (n > 12 and n % 12 == 0) or (late and n > RECHECK_EVERY[0]):
            return rename(data, sid, mine or bld.get('title') or passed)
        return
    name_it(data, sid)


def name_now(path, sid):
    """A builder's title when Claude Code passes no `session_title`, as on the first prompt after a resume: the name
    Claude Code keeps for it, else the title in the Kit's record of it."""
    return effort.custom_title(path)[0] or ((effort.peek().get('sessions') or {}).get(sid) or {}).get('title') or ''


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
    start = [p for p in map(spec_of, first_prompts(data.get('transcript_path', ''))) if p]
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
        b = (s.get('builders') or {}).get(sid)
        if b and work is not None:
            b.update(title=name, work=work)
        elif b:  # started with --title: the old title still counts as the Kit's (effort kit_titles())
            b.update(title=name, was=[t for t in b.get('was') or [] if t != b.get('title')] + [b.get('title') or ''])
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
    return '\n'.join(l for l in effort.clean(text).splitlines() if not l.startswith((KIT_LINE, PEER_LINE))).strip()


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
           where_it_works(data, sid, st) +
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

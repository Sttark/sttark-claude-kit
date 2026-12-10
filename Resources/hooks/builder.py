#!/usr/bin/python3
"""claude-builder and claude-send: a lead session starts its builder, and two sessions on this Mac talk, with no
server tool. Installed and kept up to date by the Sttark Claude Kit app (install-hooks.py links both commands in
~/.local/bin to this file).

claude-builder starts a NEW Remote Control session on this Mac, the way the Kit starts every session by itself
(effort-hook.py start_screen(): its folder marked trusted, Claude Code's first-run questions answered, its first turn
held until Claude's connectors are in, in a screen named kit-<first 8 of its id>), with a fresh id (--session-id) and
its title (--name, --remote-control <title>). Its first prompt says it is the builder and who its lead is, then the
spec. It waits for the Remote Control link, keeps the session running as keep() keeps the sessions it starts on
their own (keep.alone, `own`), keeps the first prompt until the session answers it (wait.py typed_in()), and
remembers it in `builders` in the state file for --list. Its title is "<lead title> · Builder", the lead's title cut
to LEAD_CHARS so the end shows on a phone, else "<project> Builder".

claude-builder --done ends a builder whose work is done: the one archive the Kit makes (README, "Only you archive a
session"). Only a builder the Kit started, and only when it is idle (busy(); --force skips that): it leaves keep.alone
under keep.lock, so keep() never starts it again, gets `done_at` in `builders`, loses what the Kit still had to type
into it (typed, queued messages, open waits), and its Claude Code gets SIGTERM, so Claude Code archives the chat
itself. claude-send refuses a builder that is done.

claude-send types a message into another session on this Mac as a new prompt, with the Kit's typed-prompt path:
same-work.py send_now(), which runs wait.py bring_back(). A session in a turn, or with agents still at work, gets it
when they end: the message waits in same-work.json's queue, which wait.py's minute check sends (same-work.py
deliver()). Its first line says which session sent it, so the receiver knows it is a peer session, not the person.

Logged with lines starting "builder". STTARK_KIT_DIR, STTARK_KIT_LOG, STTARK_CLAUDE_JSON and STTARK_CHAT_CLAUDE (a
stand-in for Claude Code) point it at copies, STTARK_CLAUDE_DIR at a test ~/.claude (where the new session's
conversation is), STTARK_BUILDER_WAIT sets the seconds it waits for the link, and STTARK_SAME_DRY=1 sends no
message. tools/builder-test.py uses them.
"""
import fcntl, glob, importlib.util, json, os, re, signal, sys, time, uuid
sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
import kit_env  # no API key or auth token reaches a claude call (kit_env.py)

HERE = os.path.dirname(os.path.realpath(__file__))


def load(name):
    spec = importlib.util.spec_from_file_location(name.replace('-', '_'), os.path.join(HERE, name + '.py'))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


e = load('effort-hook')
KIT = os.path.dirname(e.STATE)
CLAUDE_DIR = os.environ.get('STTARK_CLAUDE_DIR') or os.path.expanduser('~/.claude')
LINK_WAIT = int(os.environ.get('STTARK_BUILDER_WAIT') or 150)  # seconds to wait for the new session's link
DONE_WAIT = 45  # seconds to wait for the Claude app to show a builder archived after --done
LEAD_CHARS = 40  # the lead's title in a builder's title is cut to this, so " · Builder" shows on a phone
MARK = '[Sttark Claude Kit]'

BUILDER_USAGE = """usage: claude-builder <folder> <spec-file-or-text> [--title T] [--lead <session>] [--model M]
       claude-builder --list [<folder>]
       claude-builder --done <builder> [--force]

Starts a builder: a new Remote Control session on this Mac, in <folder>, with the spec as its first prompt
(Sttark Claude Kit). The first prompt tells it that it is the builder and that its lead is <session>, and to
report with claude-send. Prints the new session's Remote Control id and title when its link is up.
  <spec-file-or-text>  a file with the spec, or the spec as text
  --title T            the session's title; "<lead title> · Builder" when left out, or "<project> Builder"
                       when the lead has no title
  --lead <session>     the lead; this session when left out (same forms as claude-send)
  --model M            the model; Claude Code's default when left out
--list prints the builders the Kit started that are not archived, only those of the folder's repository
when a folder is given. Use it before you start a builder: one builder for each repository.
--done archives a builder the Kit started, when its work is done: the Kit stops keeping it running and ends its
Claude Code, which archives the chat. <builder> takes the forms of claude-send. It refuses while the builder
works (a turn, agents, a prompt or message not yet answered, an open claude-wait); --force skips that check."""

SEND_USAGE = """usage: claude-send <session> <text-or-file>

Types a message into another Claude Code session on this Mac as a new prompt (Sttark Claude Kit). Its first
line names this session, so the receiver knows the message is from a session, not from the person. A session
in a turn gets it when the turn ends. Exits 0 when the message is typed in or waits in the queue.
  <session>       a session id, a cse_ or session_ id, a unique start of one (6 or more characters), or a
                  session's full name
  <text-or-file>  a file with the message, or the message as text"""


class Bad(Exception):
    pass


def log(line):
    e.log('builder ' + line)


def one_line(s, n=80):
    s = re.sub(r'\s+', ' ', s or '').strip()
    return s if len(s) <= n else s[:n - 1].rstrip() + '…'


def text_arg(x):
    """The text of an argument that is a file's path, or the argument itself."""
    p = os.path.expanduser(x)
    if os.path.isfile(p):
        with open(p, encoding='utf-8', errors='replace') as f:
            return f.read()
    return x


# --- sessions ------------------------------------------------------------------------------------------------------

def session(who):
    """{sid, cse, title, transcript} of the session `who` names ('.' or '' for this one), in the forms that
    claude-limit-mode takes (limit-hook.py resolve()). Raises Bad."""
    lh = load('limit-hook')
    s = e.peek()
    try:
        sid, cse = lh.resolve(who or '.', s)
    except lh.Bad as x:
        raise Bad(str(x))
    x = (s.get('sessions') or {}).get(cse) or {} if cse else {}
    tp = x.get('transcript') or ''
    if not tp and sid:
        tp = next(iter(sorted(glob.glob(os.path.join(CLAUDE_DIR, 'projects', '*', sid + '.jsonl')))), '')
    if cse and not x.get('title'):  # a builder whose link came up moments ago: its record has the title too
        for b in (s.get('builders') or {}).values():
            if b.get('cse') == cse:
                x = dict(x, title=b.get('title'))
    return {'sid': sid or '', 'cse': cse or '', 'title': (x.get('title') or '').strip(), 'transcript': tp}


def url_of(cse):
    return 'https://claude.ai/code/session_' + cse.split('_', 1)[-1]


def name_of(x):
    return '"%s" (%s)' % (x['title'], x['cse']) if x['title'] else x['cse'] or x['sid']


# --- claude-send ---------------------------------------------------------------------------------------------------

def sender_line(me):
    """The first line of a message: which session sent it, and how to answer."""
    if me and me.get('cse'):
        return ('%s A message from the session %s, not from the person. Answer with claude-send %s "<message>".'
                % (MARK, name_of(me), me['cse']))
    return '%s A message from a command on this Mac, not from a session or the person.' % MARK


def send(who, text, me=None):
    """Type `text` into session `who` as a new prompt, with the sender's line first: ('typed' | 'queued', why,
    the session). Raises Bad when it can't go."""
    if not text.strip():
        raise Bad('the message is empty')
    t = session(who)
    if not t['cse']:
        raise Bad('%s has no Remote Control link, so the Kit cannot type a prompt into it' % name_of(t))
    if not t['transcript'] or not os.path.exists(t['transcript']):
        raise Bad('the conversation of %s is not on this Mac' % name_of(t))
    if me is None:
        try:
            me = session('.')
        except Bad:
            me = {}
    if me.get('cse') and me['cse'] == t['cse']:
        raise Bad('that is this session')
    if record_of(t)[1].get('done_at'):
        raise Bad('%s is a builder whose work is done: its lead archived it. Start a new builder with claude-builder'
                  % name_of(t))
    sw = load('same-work')
    rid = uuid.uuid4().hex[:10]
    os.makedirs(sw.PROMPTS, exist_ok=True)
    pfile = os.path.join(sw.PROMPTS, 'send-%s.txt' % rid)
    with open(pfile, 'w') as f:
        f.write(sender_line(me) + '\n\n' + text.strip() + '\n')
    sender = me.get('title') or me.get('cse') or 'a command'
    item = {'at': time.time(), 'from_sid': me.get('sid') or 'send-' + rid, 'from_cse': me.get('cse') or '',
            'wid': 'send-' + rid, 'source': 'claude-send', 'what': 'a message from %s' % sender,
            'target': {'cse': t['cse'], 'transcript': t['transcript'], 'folder': e.chat_folder(t['transcript']),
                       'title': t['title'], 'url': url_of(t['cse'])},
            'prompt_file': pfile}
    key = 'send-' + rid
    if any((q.get('target') or {}).get('cse') == t['cse'] for q in sw.read()['queue'].values()):
        res, why = 'busy', 'a message sent before waits for it, so this one goes after it'
    else:
        res, why = sw.send_now(item)
    if res == 'sent':
        log(f'send   {t["cse"]} "{t["title"]}" got a message from {sender}, typed in' + (f' ({why})' if why else ''))
        return 'typed', why, t
    if res == 'gone':
        os.unlink(pfile)
        log(f'send   {t["cse"]} "{t["title"]}" could not get a message from {sender}: {why}')
        raise Bad(why)
    with sw.record() as d:
        d['queue'][key] = dict(item, tried_at=time.time(), tries=1, why=why)
    log(f'send   {t["cse"]} "{t["title"]}" gets a message from {sender} when it can: {why}')
    return 'queued', why, t


def send_main(args):
    if not args or args[0] in ('-h', '--help', 'help'):
        print(SEND_USAGE)
        return 0 if args else 2
    if len(args) < 2:
        print(SEND_USAGE, file=sys.stderr)
        return 2
    try:
        res, why, t = send(args[0], text_arg(' '.join(args[1:])))
    except Bad as x:
        print('claude-send: %s' % x, file=sys.stderr)
        return 1
    if res == 'typed':
        print('Typed in: the message went to %s as a new prompt%s.' % (name_of(t), ' (%s)' % why if why else ''))
    else:
        print('Queued: %s gets the message when it can (%s). The Kit tries each minute.' % (name_of(t), why))
    return 0


# --- claude-builder ------------------------------------------------------------------------------------------------

def repo_of(folder):
    """The repository a folder is in (same-work.py repo(): a worktree counts as its main checkout), else ''."""
    try:
        return load('same-work').repo(folder) or ''
    except Exception:
        return ''


def project_of(folder):
    r = repo_of(folder)
    return os.path.basename(r.rstrip('/')) if r else os.path.basename(folder.rstrip('/')) or 'Project'


def default_title(lead, folder):
    """"<lead title> · Builder" (the lead's title cut to LEAD_CHARS), else "<project> Builder"."""
    if (lead or {}).get('title'):
        return '%s · Builder' % one_line(lead['title'], LEAD_CHARS)
    return '%s Builder' % project_of(folder)


def first_prompt(lead, spec):
    head = '%s You are the builder. Load the sttark-lead-and-builder skill. ' % MARK
    if lead and lead.get('cse'):
        head += 'Your lead is the session %s; report to it with claude-send %s "<message>".' % (name_of(lead), lead['cse'])
    else:
        head += 'You have no lead session; report to the person.'
    return head + '\n\n' + spec.strip() + '\n'


def conversation(cid):
    hits = glob.glob(os.path.join(CLAUDE_DIR, 'projects', '*', cid + '.jsonl'))
    return hits[0] if hits else ''


def links(tp):
    try:
        with open(tp) as f:
            return [json.loads(l).get('bridgeSessionId') for l in f if '"type":"bridge-session"' in l]
    except (OSError, ValueError):
        return []


def record_link(cid):
    """The link in Claude Code's own record of the running session (~/.claude/sessions/<pid>.json,
    bridgeSessionId), '' when none has it yet."""
    for p in glob.glob(os.path.join(CLAUDE_DIR, 'sessions', '*.json')):
        try:
            with open(p) as f:
                d = json.load(f)
        except (OSError, ValueError):
            continue
        if isinstance(d, dict) and d.get('sessionId') == cid and d.get('bridgeSessionId'):
            return d['bridgeSessionId']
    return ''


def register(rec, cse, tp, prompt):
    """The builder's link is up: the Kit keeps it running on its own from now on, as keep() keeps the sessions it
    starts (keep.alone, `own`: the server never ran it, so no wake through the server first), remembers its link
    and title, and keeps its first prompt until it answers (wait.py typed_in()). Returns the link as cse_."""
    cid, title = rec['cid'], rec['title']
    if cse.startswith('session_'):
        cse = 'cse_' + cse.split('_', 1)[1]
    now = time.time()
    with open(os.path.join(KIT, 'keep.lock'), 'w') as lock:  # keep() writes `keep` whole when it's done; wait for it
        fcntl.flock(lock, fcntl.LOCK_EX)
        with e.state() as s:
            s.setdefault('keep', {}).setdefault('alone', {})[cse] = {'transcript': tp, 'title': title, 'at': now,
                                                                    'own': True, 'model': rec.get('model') or ''}
            s['sessions'].setdefault(cse, {}).update(title=title, title_at=now, transcript=tp, at=now)
            s.setdefault('builders', {}).setdefault(cid, rec).update(cse=cse, transcript=tp)
    rec.update(cse=cse, transcript=tp)
    try:  # the first prompt is kept until the session answers it, and typed in again if its copy ends first
        w = {'id': 'builder-' + cid[:8], 'title': title, 'cwd': rec.get('folder') or '', 'session_url': url_of(cse),
             'source': 'claude-builder'}
        load('wait').typed_in(e, w, cse, tp, prompt, now, '', '', [])
    except Exception as x:
        log(f'error  {cse} could not keep its first prompt: {x!r}'[:300])
    if not e.CHAT_CLAUDE:  # the real Claude Code: the Claude app shows the title, not the first prompt
        try:
            if e.sse().session(cse).get('title') != title:
                e.sse().rename(cse, title)
        except Exception as x:
            log(f'error  {cse} could not set "{title}" in the Claude app: {x!r}'[:300])
    log(f'link   {cse} "{title}" is up, {round(now - rec["at"])} s after the start; the Kit keeps it running')
    return cse


def builders(folder=''):
    """The builders the Kit started, not archived, newest first: [(cid, record, what runs)]. With `folder`, only
    those in its repository (or in the folder itself when it is in none)."""
    s = e.peek()
    sessions = s.get('sessions') or {}
    want = (repo_of(folder) or os.path.realpath(folder)) if folder else ''
    out = []
    for cid, b in (s.get('builders') or {}).items():
        if b.get('done_at'):  # its lead archived it (--done)
            continue
        if not b.get('cse'):  # no link when claude-builder stopped waiting: it can come later
            tp = conversation(cid)
            got = [l for l in (links(tp) if tp else []) if l] or [record_link(cid)]
            if tp and got[-1]:
                try:
                    with open(b.get('prompt_file') or '') as f:
                        prompt = f.read()
                except OSError:
                    prompt = ''
                register(b, got[-1], tp, prompt) if prompt else b.update(cse=got[-1], transcript=tp)
            elif not runs(cid, ''):
                continue  # it never connected and it runs no more: nothing to use
        x = sessions.get(b.get('cse') or '') or {}
        if (x.get('app') or {}).get('archived') or not os.path.exists(b.get('transcript') or conversation(cid) or '/-'):
            continue
        if want and (b.get('repo') or b.get('folder')) != want:
            continue
        on = runs(cid, b.get('cse') or '')
        kept = (b.get('cse') or '') in ((s.get('keep') or {}).get('alone') or {})
        out.append((cid, dict(b, title=x.get('title') or b.get('title') or ''),
                    'runs' if on else 'stopped, the Kit starts it again' if kept else 'stopped'))
    return sorted(out, key=lambda r: -r[1].get('at', 0))


def runs(cid, cse):
    """Whether a Claude Code process runs the session now: the Kit's screen, or the server's copy."""
    if e.screen_ids('kit-' + cid[:8]):
        return True
    pat = re.compile(r'(' + re.escape(cid) + (r'|' + re.escape(cse) if cse else '') + r')(\s|$)')
    return any(e.is_claude(c) and pat.search(c) for _, _, c in e.ps_rows())


def list_main(args):
    folder = os.path.realpath(os.path.expanduser(args[0])) if args else ''
    found = builders(folder)
    if not found:
        print('No builder' + (' for %s' % folder if folder else '') + '. Start one with claude-builder.')
        return 0
    for cid, b, on in found:
        print('%s  %s  %s  %s\n    folder %s, lead %s, started %s' % (
            b.get('cse') or '(no link yet)', b['title'], on,
            url_of(b['cse']) if b.get('cse') else 'screen kit-' + cid[:8], b.get('folder') or '',
            b.get('lead_title') or b.get('lead') or 'none',
            time.strftime('%a %-d %b %-I:%M %p', time.localtime(b.get('at', 0)))))
    return 0


def record_of(t):
    """(cid, record) of the builder that session `t` (session()) is, or ('', {}) when the Kit did not start it."""
    for cid, b in (e.peek().get('builders') or {}).items():
        if (t.get('cse') and b.get('cse') == t['cse']) or (t.get('sid') and cid == t['sid']):
            return cid, b
    return '', {}


def busy(cid, b, rows=None):
    """Why the builder is not idle, in words, or []: its turn runs or it waits on the person (Claude Code's own record
    of a copy, ~/.claude/sessions/<pid>.json), its agents, background commands or Monitors run (copy_work()), a
    prompt the Kit typed into it has no answer (typed), a claude-send message for it waits (same-work.json's queue),
    or it has an open claude-wait."""
    cse, tp = b.get('cse') or '', b.get('transcript') or conversation(cid)
    rows = rows if rows is not None else e.ps_rows()
    out = []
    for pid in sorted(e.copies(cse, cid, rows)):
        status, waiting = e.copy_state(pid)
        if waiting:
            out.append('it waits on the person (%s)' % waiting)
            break
        if status and status != 'idle':
            out.append('its turn runs')
            break
    try:
        work = e.copy_work(tp, cse, None, rows)[0] if tp else None
    except Exception as x:
        work = None
        log(f'error  {cse} could not read what runs in it: {x!r}'[:300])
    if e.work_ids(work):
        out.append(e.work_words(work))
    s = e.peek()
    for r in e.typed_list(cse, s) if cse else []:
        if not r.get('lost') and (not tp or e.typed_state(tp, r)[0] != 'answered'):
            out.append('it has not answered the prompt the Kit typed in at %s' % e.hm(r.get('at', 0)))
            break
    n = sum(1 for q in load('same-work').read()['queue'].values() if (q.get('target') or {}).get('cse') == cse)
    if cse and n:
        out.append('%d claude-send message%s for it wait%s in the queue' % (n, '' if n == 1 else 's', 's' if n == 1 else ''))
    w = [x for x in (s.get('waits') or {}).values() if cse and x.get('cse') == cse and x.get('stage') != 'back']
    if w:
        out.append('it has %d open claude-wait%s' % (len(w), '' if len(w) == 1 else 's'))
    return out


def done(who, force=False):
    """--done: archive a builder whose work is done. Returns (title, cse, archived: True, False or None when Claude
    could not be asked). Raises Bad."""
    t = session(who)
    cid, b = record_of(t)
    if not cid:
        raise Bad('%s is not a builder that claude-builder started' % name_of(t))
    cse = b.get('cse') or t.get('cse') or ''
    title = t.get('title') or b.get('title') or ''
    try:
        me = session('.')
    except Bad:
        me = {}
    if (me.get('cse') and me['cse'] == cse) or (me.get('sid') and me['sid'] == cid):
        raise Bad('that is this session: its lead archives a builder')
    if b.get('done_at'):
        raise Bad('"%s" is done already: its lead archived it' % title)
    rows = e.ps_rows()
    why = busy(cid, b, rows)
    if why and not force:
        raise Bad('"%s" still works: %s. Wait until it reports, or give --force' % (title, '; '.join(why)))
    now = time.time()
    with open(os.path.join(KIT, 'keep.lock'), 'w') as lock:  # keep() writes `keep` whole when it's done; wait for it
        fcntl.flock(lock, fcntl.LOCK_EX)
        with e.state() as s:
            ((s.get('keep') or {}).get('alone') or {}).pop(cse, None)  # keep() never starts it again
            s.setdefault('builders', {}).setdefault(cid, b)['done_at'] = now
            waits = [k for k, x in (s.get('waits') or {}).items() if cse and x.get('cse') == cse]
            for k in waits:  # an open wait would bring it back
                s['waits'].pop(k)
    if cse:
        e.typed_edit(cse, lambda rs: [])  # nothing for it to answer: no "the session was archived" notice
        sw = load('same-work')
        with sw.record() as d:  # a queued message would bring it back
            for k in [k for k, q in d['queue'].items() if (q.get('target') or {}).get('cse') == cse]:
                d['queue'].pop(k)
    # Claude Code archives a Remote Control chat when it ends on its own: SIGTERM, not the Kit's SIGKILL (end_copy())
    pids = sorted(p for p, kind in e.copies(cse, cid, rows).items() if kind in ('kit', 'server', 'other'))
    for p in pids:
        try:
            os.kill(p, signal.SIGTERM)
        except OSError:
            pass
    ended = e.gone(pids, 15) if pids else True
    e.quit_screen('kit-' + cid[:8])  # what is left of its screen; its Claude Code ended first, so nothing archives twice
    archived = None
    end = time.time() + (DONE_WAIT if pids else 5)
    while cse:
        try:
            archived = e.sse().session(cse).get('status') == 'archived'
        except Exception as x:
            log(f'error  {cse} could not read its status: {x!r}'[:300])
        if archived or time.time() >= end:
            break
        time.sleep(3)
    log(f'done   {cse or cid[:8]} "{title}" its lead ended it'
        + (f' with --force ({"; ".join(why)})' if why else '')
        + (f'; SIGTERM to {len(pids)} Claude Code process{"es" if len(pids) != 1 else ""}' if pids else '; no process ran it')
        + ('' if ended else ', not all ended')
        + ('; the Claude app shows it archived' if archived else '; the Claude app does not show it archived'
           if archived is False else '; its status could not be read')
        + (f'; dropped {len(waits)} open wait(s)' if waits else ''))
    return title, cse, archived


def done_main(args):
    args = list(args)
    force = '--force' in args
    args = [a for a in args if a != '--force']
    if len(args) != 1:
        print(BUILDER_USAGE, file=sys.stderr)
        return 2
    try:
        title, cse, archived = done(args[0], force)
    except Bad as x:
        print('claude-builder: %s' % x, file=sys.stderr)
        return 1
    if archived:
        print('Archived: "%s" (%s). The Kit does not start it again.' % (title, cse))
        return 0
    print('claude-builder: "%s" (%s) ended, and the Kit does not start it again, but the Claude app does not show it '
          'archived%s.' % (title, cse, '' if archived is False else ': Claude did not answer'), file=sys.stderr)
    return 1


def opt(args, name):
    if name in args:
        i = args.index(name)
        if i + 1 >= len(args):
            raise Bad('%s needs a value' % name)
        v = args[i + 1]
        del args[i:i + 2]
        return v
    return None


def start(folder, spec, title='', lead='.', model=''):
    """Start the builder. Returns (cid, cse, title, screen); cse is '' when no link came within LINK_WAIT."""
    folder = os.path.realpath(os.path.expanduser(folder))
    if not os.path.isdir(folder):
        raise Bad('no folder %s' % folder)
    if folder == os.path.realpath(os.path.expanduser('~')):
        raise Bad('not the home folder: Claude Code keeps its trust for one session only, so the builder would '
                  'stop at the safety question. Give the repository folder')
    if not spec.strip():
        raise Bad('the spec is empty')
    if model and not re.fullmatch(r'[\w.\[\]-]+', model):
        raise Bad('not a model name: %s' % model)
    try:
        boss = session(lead)
    except Bad as x:
        if lead not in ('.', ''):
            raise
        boss = {}
        log(f'start  with no lead session: {x}')
    title = (title or default_title(boss, folder)).strip()
    cid = str(uuid.uuid4())
    prompt = first_prompt(boss, spec)
    pf = os.path.join(KIT, 'builder')
    os.makedirs(pf, exist_ok=True)
    pfile = os.path.join(pf, cid + '.txt')
    with open(pfile, 'w') as f:
        f.write(prompt)
    try:  # the Kit's own prompt: One session for the same work never asks in a builder
        sw = load('same-work')
        with sw.record() as d:
            d['checked'][cid] = time.time()
    except Exception:
        pass
    rec = {'cid': cid, 'cse': '', 'title': title, 'folder': folder, 'repo': repo_of(folder) or folder,
           'lead': boss.get('cse') or '', 'lead_title': boss.get('title') or '', 'at': time.time(), 'model': model,
           'prompt_file': pfile}
    with e.state() as s:
        s.setdefault('builders', {})[cid] = rec
    name = e.start_screen(cid, folder, model, first=pfile, new=title)
    log(f'start  {cid[:8]} "{title}" in {folder}, lead {boss.get("cse") or "none"} "{boss.get("title") or ""}", '
        f'screen {name}')
    cse, tp, end = '', '', time.time() + LINK_WAIT
    while time.time() < end:
        tp = tp or conversation(cid)
        got = [l for l in (links(tp) if tp else []) if l] or [record_link(cid)]
        if got[-1]:
            cse = got[-1]
            break
        if not e.screen_ids(name):
            break
        time.sleep(1)
    for _ in range(30 if cse and not tp else 0):  # the record can come first: the conversation file comes with
        time.sleep(1)                              # the first prompt
        tp = conversation(cid)
        if tp:
            break
    if not cse or not tp:
        shown = ''
        for sid in e.screen_ids(name):
            shown = one_line(' '.join(e.screen_text(sid).split()[-30:]), 200)
        log(f'nolink {cid[:8]} "{title}" has no Remote Control link ' + ('' if not cse else 'and no conversation ')
            + f'after {LINK_WAIT} s'
            + (f'; its screen shows: {shown}' if shown else '; its screen ended'))
        return cid, '', title, name
    cse = register(rec, cse, tp, prompt)
    return cid, cse, title, name


def builder_main(args):
    if not args or args[0] in ('-h', '--help', 'help'):
        print(BUILDER_USAGE)
        return 0 if args else 2
    if args[0] == '--list':
        return list_main(args[1:])
    if args[0] == '--done':
        return done_main(args[1:])
    args = list(args)
    try:
        title = opt(args, '--title') or ''
        lead = opt(args, '--lead') or '.'
        model = opt(args, '--model') or ''
        if len(args) < 2:
            print(BUILDER_USAGE, file=sys.stderr)
            return 2
        cid, cse, title, name = start(args[0], text_arg(' '.join(args[1:])), title, lead, model)
    except Bad as x:
        print('claude-builder: %s' % x, file=sys.stderr)
        return 1
    if not cse:
        print('claude-builder: "%s" started in screen %s, but it has no Remote Control link after %d s. It can still '
              'connect: run claude-builder --list in a minute.' % (title, name, LINK_WAIT), file=sys.stderr)
        return 1
    print('Builder started: %s\n  session: %s\n  link: %s\n  screen: %s' % (title, cse, url_of(cse), name))
    return 0


def main():
    me = os.path.basename(sys.argv[0])
    args = sys.argv[1:]
    if me == 'claude-send' or (args[:1] == ['send']):
        return send_main(args[1:] if me != 'claude-send' else args)
    if me == 'claude-builder' or (args[:1] == ['builder']):
        return builder_main(args[1:] if me != 'claude-builder' else args)
    print(BUILDER_USAGE + '\n\n' + SEND_USAGE)
    return 2


if __name__ == '__main__':
    sys.exit(main())

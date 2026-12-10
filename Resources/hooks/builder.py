#!/usr/bin/python3
"""claude-builder and claude-send: a lead session starts its builder, and two sessions on this Mac talk. Installed and
kept up to date by the Sttark Claude Kit app (install-hooks.py links both commands in ~/.local/bin to this file).

claude-builder makes the builder a session on this Mac's Remote Control server, like every other session on it,
through the sessions API with the Claude app's own request shapes (set-session-effort.py create()), in the server's
environment: the one in keep.envs (keep() learns them) whose server runs now. Its title is "<lead title> · Builder",
the lead's title cut to LEAD_CHARS so the end shows on a phone, else "<project> Builder". Then it posts the first
prompt (say()): a line that says to work in the repo folder (the server starts each session in its own folder, so
the builder cds there first and reads the repo's CLAUDE.md and AGENTS.md, which do not load by themselves), then
that it is the builder and who its lead is, then the spec. It waits START_WAIT seconds for the server's Claude Code
for it (a child with --sdk-url .../sessions/<cse>), checks that Claude Code did not hold the prompt
(peer_message_hold), and remembers it in `builders` in the state file (kind 'server') for --list. When no server
runs, the API refuses, the prompt is held or no Claude Code starts, it says why and exits 1, and archives a session
it made, so the lead does the work itself. The Kit's effort changes, agent effort, the check-in timer, same-work and
keep() treat the builder as any server session.

claude-builder --done ends a builder whose work is done: the one archive the Kit makes (README, "Only you archive a
session"). Only a builder the Kit started, and only when it is idle (busy(); --force skips that): it gets `done_at`
in `builders`, loses its open waits and what the Kit still had to type into it, and is archived through the API
(archive()). A builder from before builders ran on the server (a Kit copy in keep.alone) also leaves keep.alone
under keep.lock, so keep() never starts it again, and its copy is ended first. claude-send refuses a builder that
is done.

claude-send posts a message to another session through the API (say()), as the Claude app does: a session in a
turn gets it in that turn, an idle one starts a turn. Its first line says which session sent it, so the receiver
knows it is a peer session, not the person. Then it reads the session's events for SEND_WAIT seconds: when Claude
Code holds the message (peer_message_hold, with its cause), it tells the caller and the person in one line.

Logged with lines starting "builder". STTARK_KIT_DIR, STTARK_KIT_LOG and STTARK_CLAUDE_DIR point it at copies,
STTARK_SESSIONS_API at a stand-in for the sessions API (set-session-effort.py), and STTARK_BUILDER_WAIT sets the
seconds it waits for the builder's Claude Code. tools/builder-test.py uses them.
"""
import fcntl, importlib.util, os, re, shlex, subprocess, sys, time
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
START_WAIT = int(os.environ.get('STTARK_BUILDER_WAIT') or 150)  # seconds to wait for the builder's Claude Code
SEND_WAIT = 15  # seconds claude-send reads the target's events for a hold
POLL = 2  # seconds between reads while it waits
LEAD_CHARS = 40  # the lead's title in a builder's title is cut to this, so " · Builder" shows on a phone
MARK = '[Sttark Claude Kit]'

BUILDER_USAGE = """usage: claude-builder <folder> <spec-file-or-text> [--title T] [--lead <session>]
       claude-builder --list [<folder>]
       claude-builder --done <builder> [--force]

Starts a builder: a new session on this Mac's Remote Control server, which works in <folder>, with the spec
in its first prompt (Sttark Claude Kit). The first prompt tells it that it is the builder and that its lead is
<session>, and to report with claude-send. Prints the new session's id, title and link when its Claude Code
runs.
  <spec-file-or-text>  a file with the spec, or the spec as text
  --title T            the session's title; "<lead title> · Builder" when left out, or "<project> Builder"
                       when the lead has no title
  --lead <session>     the lead; this session when left out (same forms as claude-send)
--list prints the builders the Kit started that are not archived, only those of the folder's repository
when a folder is given. Use it before you start a builder: one builder for each repository.
--done archives a builder the Kit started, when its work is done. <builder> takes the forms of claude-send.
It refuses while the builder works (a turn, agents or background commands, a prompt the Kit typed in and not
yet answered, an open claude-wait); --force skips that check."""

SEND_USAGE = """usage: claude-send <session> <text-or-file>

Sends a message to another Claude Code session as a new prompt, through Claude (Sttark Claude Kit). Its first
line names this session, so the receiver knows the message is from a session, not from the person. A session
in a turn gets it in that turn; an idle one starts a turn. Exits 1 when it cannot go, or when Claude Code
holds it, with the reason.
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


def api():
    """The sessions API (set-session-effort.py)."""
    return e.sse()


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
    if cse and not x.get('title'):  # a builder made moments ago: its record has the title too
        for b in (s.get('builders') or {}).values():
            if b.get('cse') == cse:
                x = dict(x, title=b.get('title'))
    return {'sid': sid or '', 'cse': cse or '', 'title': (x.get('title') or '').strip(),
            'transcript': x.get('transcript') or ''}


def url_of(cse):
    return 'https://claude.ai/code/session_' + cse.split('_', 1)[-1]


def name_of(x):
    return '"%s" (%s)' % (x['title'], x['cse']) if x['title'] else x['cse'] or x['sid']


def hold_of(cse, mid):
    """Claude Code's newest peer_message_hold event for message `mid` in session `cse` (its payload), or None."""
    for ev in api().events(cse, 50):
        p = ev.get('payload') or {}
        if p.get('type') == 'system' and p.get('subtype') == 'peer_message_hold' and p.get('message_uuid') == mid:
            return p
    return None


def held(cse, mid, wait):
    """Read the session's events for up to `wait` seconds: the cause when Claude Code holds message `mid`, else ''.
    Raises when the events can't be read."""
    end = time.time() + wait
    while True:
        h = hold_of(cse, mid)
        if h and h.get('state') == 'held':
            return h.get('cause') or 'no cause given'
        if time.time() >= end:
            return ''
        time.sleep(POLL)


# --- claude-send ---------------------------------------------------------------------------------------------------

def sender_line(me):
    """The first line of a message: which session sent it, and how to answer."""
    if me and me.get('cse'):
        return ('%s A message from the session %s, not from the person. Answer with claude-send %s "<message>".'
                % (MARK, name_of(me), me['cse']))
    return '%s A message from a command on this Mac, not from a session or the person.' % MARK


def send(who, text, me=None, wait=None):
    """Post `text` to session `who` as a new prompt, with the sender's line first: ('sent' | 'held', Claude Code's
    cause of a hold or '', the session). Raises Bad when it can't go."""
    if not text.strip():
        raise Bad('the message is empty')
    t = session(who)
    if not t['cse']:
        raise Bad('%s has no Remote Control link, so Claude cannot take a message for it' % name_of(t))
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
    sender = me.get('title') or me.get('cse') or 'a command'
    try:
        code, mid, d = api().say(t['cse'], sender_line(me) + '\n\n' + text.strip() + '\n')
    except Exception as x:
        log(f'send   {t["cse"]} "{t["title"]}" could not get a message from {sender}: {x!r}'[:300])
        raise Bad('Claude could not be reached: %s' % one_line(str(x), 160))
    if not 200 <= code < 300:
        why = 'Claude refused the message (HTTP %d: %s)' % (code, one_line(str(d.get('error') or d), 160))
        log(f'send   {t["cse"]} "{t["title"]}" could not get a message from {sender}: {why}')
        raise Bad(why)
    try:
        cause = held(t['cse'], mid, SEND_WAIT if wait is None else wait)
    except Exception as x:
        log(f'send   {t["cse"]} "{t["title"]}" got a message from {sender}; its events could not be read: {x!r}'[:300])
        return 'sent', '', t
    if not cause:
        log(f'send   {t["cse"]} "{t["title"]}" got a message from {sender}')
        return 'sent', '', t
    line = 'Claude Code holds the message from %s to %s, so it does not get it now. Claude Code\'s reason: %s.' % (
        sender, name_of(t), cause)
    try:
        e.tell('A message waits: %s' % (t['title'] or t['cse']), line, t['title'] or t['cse'], t['cse'])
        told = 'the Kit told you'
    except Exception as x:
        told = f'the Kit could not tell you: {x!r}'[:160]
    log(f'held   {t["cse"]} "{t["title"]}" Claude Code holds a message from {sender} ({cause}); {told}')
    return 'held', cause, t


def send_main(args):
    if not args or args[0] in ('-h', '--help', 'help'):
        print(SEND_USAGE)
        return 0 if args else 2
    if len(args) < 2:
        print(SEND_USAGE, file=sys.stderr)
        return 2
    try:
        res, cause, t = send(args[0], text_arg(' '.join(args[1:])))
    except Bad as x:
        print('claude-send: %s' % x, file=sys.stderr)
        return 1
    if res == 'held':
        print('claude-send: Claude Code holds the message to %s, so it does not get it now. Claude Code\'s reason: %s. '
              'The Kit told the person.' % (name_of(t), cause), file=sys.stderr)
        return 1
    print('Sent: the message went to %s as a new prompt.' % name_of(t))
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
    """"<lead title> · Builder" (the lead's title cut to LEAD_CHARS; a lead that is a builder itself gives no second
    " · Builder"), else "<project> Builder"."""
    if (lead or {}).get('title'):
        return '%s · Builder' % one_line(re.sub(r'(\s·\s*Builder)+$', '', lead['title'].strip()) or lead['title'],
                                         LEAD_CHARS)
    return '%s Builder' % project_of(folder)


def where_line(folder, start):
    """The first line of a builder's first prompt: where it works. The server starts it in its own folder."""
    return ('%s Work in %s. This session starts in %s, so run cd %s first, and read the CLAUDE.md and AGENTS.md '
            'there: they do not load by themselves here.' % (MARK, folder, start or 'the server\'s folder',
                                                              shlex.quote(folder)))


def first_prompt(lead, spec):
    head = '%s You are the builder. Load the sttark-lead-and-builder skill. ' % MARK
    if lead and lead.get('cse'):
        head += 'Your lead is the session %s; report to it with claude-send %s "<message>".' % (name_of(lead), lead['cse'])
    else:
        head += 'You have no lead session; report to the person.'
    return head + '\n\n' + spec.strip() + '\n'


SERVER = re.compile(r'(^|\s)claude (rc|remote-control)(\s|$)')


def server_pid(rows=None):
    """The pid of this Mac's Remote Control server (`claude rc`), or 0."""
    for pid, _, command in rows if rows is not None else e.ps_rows():
        if e.is_claude(command) and SERVER.search(' '.join(['claude'] + command.split()[1:])):
            return pid
    return 0


def server_folder(pid):
    """The folder the server runs in, where it starts each session (lsof), or ''."""
    try:
        out = subprocess.run(['/usr/sbin/lsof', '-a', '-p', str(pid), '-d', 'cwd', '-Fn'], capture_output=True,
                             text=True, timeout=10).stdout
    except Exception:
        return ''
    return next((l[1:] for l in out.splitlines() if l.startswith('n/')), '')


def server():
    """(environment id, the server's folder) of this Mac's Remote Control server: of the envs keep() learned
    (keep.envs), the one whose server runs a session now, else the one with the newest session. Raises Bad."""
    pid = server_pid()
    if not pid:
        raise Bad('no Remote Control server runs on this Mac')
    envs = list((e.peek().get('keep') or {}).get('envs') or [])
    if not envs:
        raise Bad('the Kit has not learned this Mac\'s server yet: it does at its next check, in a minute')
    env = envs[0]
    if len(envs) > 1:
        running = e.server_chats(e.processes()) or {}
        try:
            chats = [c for c in e.open_chats() if c.get('environment_id') in envs
                     and c.get('environment_kind') == 'bridge']
        except Exception as x:
            raise Bad('Claude could not be reached: %s' % one_line(repr(x), 160))
        chats.sort(key=lambda c: (c['id'] in running, c.get('last_event_at') or ''), reverse=True)
        env = chats[0].get('environment_id') if chats else env
    return env, server_folder(pid)


def child(cse, rows=None):
    """The pids of the server's Claude Code for session `cse` (--sdk-url .../sessions/<cse>)."""
    return sorted(p for p, kind in e.copies(cse, '', rows).items() if kind == 'server')


def record_of(t):
    """(key, record) of the builder that session `t` (session()) is, or ('', {}) when the Kit did not start it. A
    builder on the server is kept under its cse id; one from before, a Kit copy, under its conversation's id."""
    for k, b in (e.peek().get('builders') or {}).items():
        if (t.get('cse') and b.get('cse') == t['cse']) or (t.get('sid') and k == t['sid']):
            return k, b
    return '', {}


def on_server(b):
    return b.get('kind') == 'server'


def runs(key, b, rows=None):
    """Whether a Claude Code process runs the builder now: the server's child, or an old builder's Kit copy."""
    cid = '' if on_server(b) else key
    return bool(e.copies(b.get('cse') or '', cid, rows)) or bool(cid and e.screen_ids('kit-' + cid[:8]))


def builders(folder=''):
    """The builders the Kit started, not archived and not done, newest first: [(key, record, what runs)]. With
    `folder`, only those in its repository (or in the folder itself when it is in none)."""
    s = e.peek()
    sessions = s.get('sessions') or {}
    want = (repo_of(folder) or os.path.realpath(folder)) if folder else ''
    rows = e.ps_rows()
    out = []
    for k, b in (s.get('builders') or {}).items():
        if b.get('done_at') or not b.get('cse'):  # its lead archived it (--done), or an old one that never connected
            continue
        x = sessions.get(b['cse']) or {}
        if (x.get('app') or {}).get('archived'):
            continue
        if want and (b.get('repo') or b.get('folder')) != want:
            continue
        on = runs(k, b, rows)
        if on_server(b):
            what = 'runs' if on else 'on the server, no Claude Code now'
        else:
            kept = b['cse'] in ((s.get('keep') or {}).get('alone') or {})
            what = 'runs' if on else 'stopped, the Kit starts it again' if kept else 'stopped'
        out.append((k, dict(b, title=x.get('title') or b.get('title') or ''), what))
    return sorted(out, key=lambda r: -r[1].get('at', 0))


def list_main(args):
    folder = os.path.realpath(os.path.expanduser(args[0])) if args else ''
    found = builders(folder)
    if not found:
        print('No builder' + (' for %s' % folder if folder else '') + '. Start one with claude-builder.')
        return 0
    for k, b, on in found:
        print('%s  %s  %s  %s\n    folder %s, lead %s, started %s' % (
            b['cse'], b['title'], on, url_of(b['cse']), b.get('folder') or '',
            b.get('lead_title') or b.get('lead') or 'none',
            time.strftime('%a %-d %b %-I:%M %p', time.localtime(b.get('at', 0)))))
    return 0


def busy(key, b, tp, rows=None):
    """Why the builder is not idle, in words, or []: its turn runs or it waits on the person (Claude Code's own record
    of the copy that runs it, ~/.claude/sessions/<pid>.json), its agents, background commands or Monitors run
    (copy_work()), a prompt the Kit typed into it has no answer (typed, when a wait brought it back), or it has an
    open claude-wait."""
    cse = b.get('cse') or ''
    cid = '' if on_server(b) else key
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
    w = [x for x in (s.get('waits') or {}).values() if cse and x.get('cse') == cse and x.get('stage') != 'back']
    if w:
        out.append('it has %d open claude-wait%s' % (len(w), '' if len(w) == 1 else 's'))
    return out


def archive(cse):
    """Archive the session through the API: (True, '') when it is archived (409: it was already), else (False or
    None when Claude could not be reached, why)."""
    try:
        code, d = api().archive(cse)
    except Exception as x:
        return None, one_line(repr(x), 160)
    if 200 <= code < 300 or code == 409:
        return True, ''
    return False, 'HTTP %d: %s' % (code, one_line(str(d.get('error') or d), 160))


def done(who, force=False):
    """--done: archive a builder whose work is done. Returns (title, cse, archived: True, False, or None when Claude
    could not be reached, why). Raises Bad."""
    t = session(who)
    key, b = record_of(t)
    if not key:
        raise Bad('%s is not a builder that claude-builder started' % name_of(t))
    cse = b.get('cse') or t.get('cse') or ''
    title = t.get('title') or b.get('title') or ''
    try:
        me = session('.')
    except Bad:
        me = {}
    if (me.get('cse') and me['cse'] == cse) or (me.get('sid') and me['sid'] == key):
        raise Bad('that is this session: its lead archives a builder')
    if b.get('done_at'):
        raise Bad('"%s" is done already: its lead archived it' % title)
    tp = t.get('transcript') or b.get('transcript') or ''
    rows = e.ps_rows()
    why = busy(key, b, tp, rows)
    if why and not force:
        raise Bad('"%s" still works: %s. Wait until it reports, or give --force' % (title, '; '.join(why)))
    now = time.time()
    with open(os.path.join(KIT, 'keep.lock'), 'w') as lock:  # keep() writes `keep` whole when it's done; wait for it
        fcntl.flock(lock, fcntl.LOCK_EX)
        with e.state() as s:
            ((s.get('keep') or {}).get('alone') or {}).pop(cse, None)  # an old builder: keep() never starts it again
            s.setdefault('builders', {}).setdefault(key, b)['done_at'] = now
            waits = [k for k, x in (s.get('waits') or {}).items() if cse and x.get('cse') == cse]
            for k in waits:  # an open wait would bring it back
                s['waits'].pop(k)
    if cse:
        e.typed_edit(cse, lambda rs: [])  # nothing for it to answer: no "the session was archived" notice
        sw = load('same-work')
        with sw.record() as d:  # a message queued for it before would bring it back
            for k in [k for k, q in d['queue'].items() if (q.get('target') or {}).get('cse') == cse]:
                d['queue'].pop(k)
    ended = []
    if not on_server(b):  # an old builder: the Kit's copy ends first (SIGKILL, which never archives), then the archive
        ended = e.end_copy(sorted(p for p, kind in e.copies(cse, key, rows).items() if kind in ('kit', 'other')), rows)
        e.quit_screen('kit-' + key[:8])
    archived, err = archive(cse) if cse else (False, 'it has no Remote Control link')
    log(f'done   {cse or key[:8]} "{title}" its lead ended it'
        + (f' with --force ({"; ".join(why)})' if why else '')
        + (f'; ended its Kit copy ({len(ended)} process{"es" if len(ended) != 1 else ""})' if ended else '')
        + ('; archived through the API' if archived else f'; not archived: {err}')
        + (f'; dropped {len(waits)} open wait(s)' if waits else ''))
    return title, cse, archived, err


def done_main(args):
    args = list(args)
    force = '--force' in args
    args = [a for a in args if a != '--force']
    if len(args) != 1:
        print(BUILDER_USAGE, file=sys.stderr)
        return 2
    try:
        title, cse, archived, err = done(args[0], force)
    except Bad as x:
        print('claude-builder: %s' % x, file=sys.stderr)
        return 1
    if archived:
        print('Archived: "%s" (%s). The Kit does not start it again.' % (title, cse))
        return 0
    print('claude-builder: "%s" (%s) is done, and the Kit does not start it again, but Claude did not archive it: %s.'
          % (title, cse, err), file=sys.stderr)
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


def abandon(cse, title, why):
    """The builder did not start: archive the session made for it, so it never starts later beside the lead's own
    work, and log why."""
    archived, err = archive(cse)
    log(f'nostart {cse} "{title}" {why}; ' + ('archived it' if archived else f'could not archive it: {err}'))


def start(folder, spec, title='', lead='.'):
    """Start the builder on this Mac's server. Returns (cse, title). Raises Bad with why it did not start."""
    folder = os.path.realpath(os.path.expanduser(folder))
    if not os.path.isdir(folder):
        raise Bad('no folder %s' % folder)
    if folder == os.path.realpath(os.path.expanduser('~')):
        raise Bad('not the home folder: give the repository folder')
    if not spec.strip():
        raise Bad('the spec is empty')
    try:
        boss = session(lead)
    except Bad as x:
        if lead not in ('.', ''):
            raise
        boss = {}
        log(f'start  with no lead session: {x}')
    title = (title or default_title(boss, folder)).strip()
    env, base = server()
    if base and os.path.realpath(base) != folder and not folder.startswith(os.path.realpath(base).rstrip('/') + '/'):
        raise Bad('the server starts each session in %s, and %s is not in it, so the builder could not stay there'
                  % (base, folder))
    try:
        code, cse, d = api().create(env, title)
    except Exception as x:
        raise Bad('Claude could not be reached: %s' % one_line(repr(x), 160))
    if not cse:
        log(f'nostart "{title}" Claude refused the session (HTTP {code}): {one_line(str(d), 200)}')
        raise Bad('Claude refused the session (HTTP %d: %s)' % (code, one_line(str(d.get('error') or d), 160)))
    prompt = where_line(folder, base) + '\n' + first_prompt(boss, spec)
    log(f'start  {cse} "{title}" on the server ({env}) for {folder}, lead {boss.get("cse") or "none"} '
        f'"{boss.get("title") or ""}"')
    try:
        code, mid, d = api().say(cse, prompt)
    except Exception as x:
        abandon(cse, title, f'its first prompt could not be posted: {x!r}'[:200])
        raise Bad('Claude could not be reached: %s' % one_line(repr(x), 160))
    if not 200 <= code < 300:
        abandon(cse, title, f'Claude refused its first prompt (HTTP {code})')
        raise Bad('Claude refused the first prompt (HTTP %d: %s)' % (code, one_line(str(d.get('error') or d), 160)))
    t0, end, pids, cause = time.time(), time.time() + START_WAIT, [], ''
    while True:
        pids = child(cse)
        try:
            h = hold_of(cse, mid)
        except Exception:
            h = None
        cause = (h or {}).get('cause') or 'no cause given' if (h or {}).get('state') == 'held' else ''
        if pids or cause or time.time() >= end:
            break
        time.sleep(POLL)
    if cause:
        abandon(cse, title, f'Claude Code holds its first prompt ({cause})')
        raise Bad('Claude Code holds the first prompt, so the builder did not start. Claude Code\'s reason: %s' % cause)
    if not pids:
        abandon(cse, title, f'the server started no Claude Code for it in {START_WAIT} s')
        raise Bad('the server started no Claude Code for the builder in %d s' % START_WAIT)
    now = time.time()
    rec = {'cse': cse, 'title': title, 'folder': folder, 'repo': repo_of(folder) or folder, 'lead': boss.get('cse') or '',
           'lead_title': boss.get('title') or '', 'at': now, 'kind': 'server', 'env': env, 'message': mid}
    with e.state() as s:
        s.setdefault('builders', {})[cse] = rec
        x = s.setdefault('sessions', {}).setdefault(cse, {})
        if not x.get('title'):
            x.update(title=title, title_at=now)
    log(f'up     {cse} "{title}" runs on the server, {round(now - t0)} s after its first prompt')
    return cse, title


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
        if opt(args, '--model'):  # the server starts the builder on its own model: the sessions API takes none for it
            print('claude-builder: --model is not used: the builder runs on the model of the server.', file=sys.stderr)
        if len(args) < 2:
            print(BUILDER_USAGE, file=sys.stderr)
            return 2
        cse, title = start(args[0], text_arg(' '.join(args[1:])), title, lead)
    except Bad as x:
        print('claude-builder: %s. Do the work in this session.' % x, file=sys.stderr)
        return 1
    print('Builder started: %s\n  session: %s\n  link: %s' % (title, cse, url_of(cse)))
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

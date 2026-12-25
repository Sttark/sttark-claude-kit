#!/usr/bin/python3
"""Tests keep() in Resources/hooks/effort-hook.py while the Kit's own server is not connected (--server-down), and
the quit of every copy of a chat's kit- screen, on copies: a temp state folder and log, stand-ins for the process list,
the Claude app's list of sessions, each session's events and the send to the server, and real screens with test names
that run `sleep`. No model is called, no session is changed and no real screen is touched. Prints each case; exits 1
if any fails.
Also that the Kit never makes Claude Code archive a chat: quit_screen() and halt_copies() end a stand-in `claude`
(a small program built here, that writes a file when its terminal closes or it gets a hang-up, SIGTERM or SIGINT,
as Claude Code archives then) with SIGKILL, so it writes nothing, also when time passes between the kills, as on a busy
Mac (then it also sees no tool of its own end, and no process stays behind); and keep() leaves a chat archived when it was
archived while halted.
Also that keep() stops a copy only when the chat is archived for sure (the list of sessions and a read of the chat
itself both say so, on a complete read of the list): a chat that the list does not show keeps its copy and the prompt
typed into it, with one log line. And the reader of the list (list_chats()) on stand-in pages: a page with no list is
a failed read; a read with far fewer chats than the last complete read stops no copy; and at the page limit a chat
that is archived in the read and in its own read is stopped, and one that is not in the read is kept.
Run: /usr/bin/python3 tools/keep-test.py"""
import importlib.util, json, os, shutil, subprocess, tempfile, time

HERE = os.path.dirname(os.path.abspath(__file__))
HOOK = os.path.normpath(os.path.join(HERE, '../Resources/hooks/effort-hook.py'))
T = tempfile.mkdtemp(prefix='keep-test-')
KIT, LOG = os.path.join(T, 'kit'), os.path.join(T, 'log')
os.environ.update(STTARK_KIT_DIR=KIT, STTARK_KIT_LOG=LOG)
os.makedirs(KIT)
spec = importlib.util.spec_from_file_location('eh', HOOK)
eh = importlib.util.module_from_spec(spec)
spec.loader.exec_module(eh)

failed = []


def check(name, ok, detail=''):
    print(('ok    ' if ok else 'FAIL  ') + name + ('' if ok else f'  -- {detail}'))
    if not ok:
        failed.append(name)


ENV = 'env_01TESTserver'
A, B = 'cse_01TESTstoppedTwice', 'cse_01TESTstoppedOnce'
chats = [{'id': A, 'title': 'Order page', 'status': 'active', 'environment_id': ENV, 'environment_kind': 'bridge'},
         {'id': B, 'title': 'Label printer', 'status': 'active', 'environment_id': ENV, 'environment_kind': 'bridge'}]
sent, moved = [], []
# a `claude rc` process is there (stuck at a question, say) and runs no session
eh.processes = lambda: '/Users/x/.local/share/claude/stable/claude rc --permission-mode bypassPermissions\n'
read_list, own, asked = eh.all_chats, {}, []  # own: what a read of one session says, else what the list says
eh.all_chats = lambda pages=5: (chats, False)
eh.chat_status = lambda sid: asked.append(sid) or own.get(sid, next((c.get('status') for c in chats if c['id'] == sid), ''))
eh.api = lambda *a, **k: (_ for _ in ()).throw(AssertionError('the test called the Claude API'))
eh.chat_events = lambda sid, pages=5: []
eh.send = lambda sid, level: (sent.append(sid) or (200, 'ok', 'rid'))
eh.move = lambda c, seq, why='': (moved.append(c['id']) or None)
eh.archived = lambda *a, **k: None
eh.app_process = lambda: None  # no Claude app runs: keep() reads what archived a session only when one does (quit-archive-test.py)


def state(keep):
    with open(eh.STATE, 'w') as f:
        json.dump({'sessions': {}, 'keep': keep}, f)


def log_lines():
    try:
        return open(LOG).read().splitlines()
    except OSError:
        return []


# A was woken twice with no result, so the next check would start it on its own; B is due its first wake
woke = {A: {'at': 0, 'tries': 2}}
state({'envs': [ENV], 'woke': woke, 'alone': {}})
eh.keep(server_down=True)
check('server down: no session is woken through it', sent == [], sent)
check('server down: none is started on its own (a second copy once it is back)', moved == [], moved)
held = [l for l in log_lines() if 'the server is not connected' in l]
check('it says so in the log, once', len(held) == 1 and '2 session(s) on it wait until it connects' in held[0], held)
check('the wakes so far are kept for when it connects', eh.peek().get('keep', {}).get('woke') == woke, eh.peek().get('keep'))
eh.keep(server_down=True)
check('a second check while it is down says nothing more', len([l for l in log_lines() if 'the server is not connected' in l]) == 1)

eh.keep(server_down=False)
check('connected: the stopped session is woken', sent == [B], sent)
check('connected: the one woken twice with no result starts on its own, as before', moved == [A], moved)
check('connected: the hold is over', 'held' not in eh.peek().get('keep', {}), eh.peek().get('keep'))
eh.keep(server_down=True)
check('down again: it says so again', len([l for l in log_lines() if 'the server is not connected' in l]) == 2)

# Two screens with one name: `screen -S <name>` acts on neither, so a second copy of a chat could never be quit by name.
# quit_screen() quits each by its full id.
name = f'kit-test{os.getpid()}'
for _ in range(2):
    subprocess.run(['/usr/bin/screen', '-dmS', name, '/bin/sleep', '300'])
time.sleep(0.5)
check('two screens with one name', len(eh.screen_ids(name)) == 2, eh.screen_ids(name))
r = subprocess.run(['/usr/bin/screen', '-S', name, '-X', 'quit'], capture_output=True, text=True)
check('screen -S <name> quits neither of them', len(eh.screen_ids(name)) == 2 and 'several suitable screens' in r.stdout + r.stderr, r.stdout)
eh.quit_screen(name)
time.sleep(0.5)
check('quit_screen() quits both', eh.screen_ids(name) == [], eh.screen_ids(name))
check('a name that only starts the same is not one of them', eh.screen_ids('kit-test') == [] or all(
    s.split('.', 1)[1] == 'kit-test' for s in eh.screen_ids('kit-test')))

# The Kit never makes Claude Code archive a chat. Claude Code archives a Remote Control chat when it ends on its own:
# its terminal closes (a screen that quits), a hang-up, SIGTERM (what the system sends as the Mac shuts down) or
# SIGINT. The stand-in `claude` writes a file then, so a file means "archived". Screen runs it under `login`.
src = os.path.join(T, 'claude.c')
with open(src, 'w') as f:
    f.write('#include <signal.h>\n#include <stdio.h>\n#include <stdlib.h>\n#include <unistd.h>\n'
            'static const char *mark;\n'
            'static void bye(int s) { FILE *f = fopen(mark, "w"); if (f) { fprintf(f, "%d", s); fclose(f); } _exit(0); }\n'
            'int main(int c, char **v) { char b[64]; mark = v[1]; signal(SIGHUP, bye); signal(SIGTERM, bye);'
            ' signal(SIGINT, bye); while (read(0, b, sizeof b) > 0) ; bye(0); }\n')
fake = os.path.join(T, 'bin', 'claude')
os.makedirs(os.path.dirname(fake))
if subprocess.run(['/usr/bin/cc', '-o', fake, src], capture_output=True).returncode:
    print('skip  the stand-in claude could not be built (no C compiler)')
else:
    def copy(name, mark, nested=False):
        cmd = f'{fake} {mark}' + ('; true' if nested else '')  # nested: under a shell that did not exec it
        subprocess.run(['/usr/bin/screen', '-dmS', name, '/bin/zsh', '-c', cmd if nested else 'exec ' + cmd])
    def up(mark):
        return mark in subprocess.run(['ps', '-axww', '-o', 'command='], capture_output=True, text=True).stdout

    m0 = os.path.join(T, 'old-way')
    copy(name + 'x', m0)
    time.sleep(0.7)
    subprocess.run(['/usr/bin/screen', '-S', eh.screen_ids(name + 'x')[0], '-X', 'quit'])
    time.sleep(0.7)
    check('the old way (screen quit: a hang-up) makes the stand-in archive', os.path.exists(m0))

    m1, m2 = os.path.join(T, 'quit-1'), os.path.join(T, 'quit-2')
    copy(name, m1)
    copy(name, m2, nested=True)
    time.sleep(0.7)
    check('two stand-in copies run', up(m1) and up(m2) and len(eh.screen_ids(name)) == 2)
    eh.quit_screen(name)
    time.sleep(0.7)
    check('quit_screen() ends both copies', not up(m1) and not up(m2) and eh.screen_ids(name) == [])
    check('quit_screen() makes neither archive (SIGKILL; also under a shell)', not os.path.exists(m1) and not os.path.exists(m2))

    # A busy Mac: time passes between two of the kills. No hang-up may reach Claude Code from its shell or login, it may
    # not see a tool end, and nothing may stay behind. This stand-in has two tools: one ends at SIGTERM and writes a
    # file, one ignores SIGTERM and a hang-up. It writes a file itself when a tool ends (SIGCHLD).
    with open(src, 'w') as f:
        f.write('#include <signal.h>\n#include <stdio.h>\n#include <stdlib.h>\n#include <string.h>\n#include <unistd.h>\n'
                'static char base[900];\n'
                'static void note(const char *what) { char p[999]; snprintf(p, sizeof p, "%s-%s", base, what);'
                ' FILE *f = fopen(p, "w"); if (f) fclose(f); }\n'
                'static void bye(int s) { note("archived"); _exit(0); }\n'
                'static void child(int s) { note("saw-a-tool-end"); }\n'
                'static void clean(int s) { note("tool-ended-cleanly"); _exit(0); }\n'
                'int main(int c, char **v) { strncpy(base, v[1], sizeof base - 1);\n'
                '  if (c > 2) { signal(SIGHUP, SIG_IGN); signal(SIGTERM, strcmp(v[2], "stays") ? clean : SIG_IGN); while (1) pause(); }\n'
                '  signal(SIGHUP, bye); signal(SIGTERM, bye); signal(SIGINT, bye); signal(SIGCHLD, child);\n'
                '  char *tools[] = {"ends", "stays"};\n'
                '  for (int i = 0; i < 2; i++) if (!fork()) { execl(TOOL, "tool", base, tools[i], (char *)0); _exit(1); }\n'
                '  while (1) pause(); }\n')
    tool = os.path.join(T, 'bin', 'tool')
    busy = os.path.join(T, 'busy', 'claude')
    os.makedirs(os.path.dirname(busy))
    for out in (tool, busy):
        subprocess.run(['/usr/bin/cc', '-w', f'-DTOOL="{tool}"', '-o', out, src], check=True)
    kill = os.kill

    def slow(pid, sig):
        kill(pid, sig)
        time.sleep(0.3)

    def wrote(mark):
        return sorted(f[len(os.path.basename(mark)) + 1:] for f in os.listdir(T) if f.startswith(os.path.basename(mark) + '-'))

    def runs(mark):
        return [c for _, _, c in eh.ps_rows() if mark in c]

    def until(cond, secs=15):
        end = time.time() + secs
        while not cond() and time.time() < end:
            time.sleep(0.05)
        return cond()

    def quit_slowly():
        eh.os.kill = slow
        try:
            eh.quit_screen(name)
        finally:
            eh.os.kill = kill

    def left(mark):
        """What still runs, ended here so that a failed check leaves nothing on this Mac."""
        out = [(p, c) for p, _, c in eh.ps_rows() if mark in c]
        for p, _ in out:
            kill(p, 9)
        return [c for _, c in out]

    for what, cmd in (('Claude Code in place of the shell, as the Kit starts it', 'cd / && exec {0} {1}'),
                      ('Claude Code under a shell', '{0} {1}; true')):
        mark = os.path.join(T, 'busy-' + ('exec' if 'exec' in cmd else 'shell'))
        subprocess.run(['/usr/bin/screen', '-dmS', name, '/bin/zsh', '-c', cmd.format(busy, mark)])
        started = until(lambda: len([c for c in runs(mark) if c.startswith('tool ')]) == 2)
        time.sleep(0.3)  # the tools set what they do at a signal
        quit_slowly()
        until(lambda: not runs(mark))
        check(f'time passes between the kills, {what}: no hang-up reaches it, it sees no tool end, and a tool ends cleanly',
              started and wrote(mark) == ['tool-ended-cleanly'], (started, wrote(mark)))
        stays = left(mark)
        check('... and no process and no screen stays behind, also a tool that ignores SIGTERM', stays == []
              and eh.screen_ids(name) == [], (stays, eh.screen_ids(name)))

    # the screen's shell has not started Claude Code yet: it does not go on to it while its screen ends
    mark, nap = os.path.join(T, 'not-yet'), f'3{os.getpid():06d}'
    subprocess.run(['/usr/bin/screen', '-dmS', name, '/bin/zsh', '-c', f'/bin/sleep {nap}; exec {busy} {mark}'])
    started = until(lambda: any(c == f'/bin/sleep {nap}' for _, _, c in eh.ps_rows()))
    quit_slowly()
    time.sleep(0.5)
    stays = left(mark) + left(f'/bin/sleep {nap}')
    check('a screen that has not started Claude Code yet: it never starts, and nothing stays behind', started
          and wrote(mark) == [] and stays == [] and eh.screen_ids(name) == [], (started, wrote(mark), stays, eh.screen_ids(name)))

    # the Mac shuts down: halt_copies() ends every copy first, and marks the ones keep() runs
    # A chat's copy runs in screen kit-<first 8 of its conversation id>; real ids are hex, so kit-t... is only ours.
    C, D = 'cse_01TESThalted', 'cse_01TESTnotRunning'
    pre = 'kit-t' + str(os.getpid() % 1000).zfill(3)
    tdir = os.path.join(T, 'projects')
    os.makedirs(tdir)
    tp = os.path.join(tdir, pre[4:] + 'halt-0000.jsonl')  # its screen: kit-t<3 digits>halt
    other = os.path.join(tdir, '0ddba11e-0000-4000-8000-000000000000.jsonl')
    for f in (tp, other):
        open(f, 'w').close()
    m3 = os.path.join(T, 'halt')
    copy(pre + 'halt', m3)
    time.sleep(0.7)
    state({'envs': [ENV], 'woke': {}, 'alone': {C: {'transcript': tp, 'title': 'Halted', 'at': 1},
                                                D: {'transcript': other, 'title': 'Not running', 'at': 1, 'tries': eh.KEEP_MOVE}}})
    eh.halt_copies(prefix=pre)
    time.sleep(0.7)
    check('halt_copies() ends the copy', not up(m3) and eh.screen_ids(pre + 'halt') == [])
    check('halt_copies() makes it archive nothing', not os.path.exists(m3))
    k = eh.peek().get('keep', {}).get('alone', {})
    check('halt_copies() marks the copy it ended, not one that was not running', bool(k.get(C, {}).get('halted')) and not k.get(D, {}).get('halted'), k)
    check('halt_copies() logs it', any(' halt ' in f' {l} ' for l in log_lines()))
    starts = []
    eh.start_alone = lambda transcript, model='': starts.append(transcript)
    eh.point_at = lambda *a: None
    eh.processes = lambda: '/Users/x/.local/share/claude/stable/claude rc --permission-mode bypassPermissions\n'
    chats[:] = [{'id': C, 'title': 'Halted', 'status': 'archived'}, {'id': D, 'title': 'Not running', 'status': 'archived'}]
    eh.keep(server_down=False)
    check('keep() starts nothing for a while after the halt (the Mac shuts down)', starts == [] and C in eh.peek()['keep']['alone'], starts)
    os.utime(os.path.join(KIT, 'halt'), (time.time() - eh.KEEP_HALT - 1,) * 2)
    eh.keep(server_down=False)
    k = eh.peek().get('keep', {}).get('alone', {})
    check('archived while halted: the person did it, so keep() leaves it archived', C not in k and k.get(D) is not None and tp not in starts, k)
    check('archived after a copy ended another way: keep() starts it again (its own end may have archived it)', starts == [other], starts)
    check('it logs that it left the halted one archived', any('while it was stopped; left it so' in l for l in log_lines()))

# A chat that runs on its own and stopped: one on this Mac's server is woken through the server first; one the
# server can't run (no environment of this Mac's server: a builder from before builders ran on the server) starts on
# its own at once, with no wake.
E, F = 'cse_01TESTonServer', 'cse_01TESTnoServer'
tE, tF = os.path.join(T, 'e0000000-0000.jsonl'), os.path.join(T, 'f0000000-0000.jsonl')
for f in (tE, tF):
    open(f, 'w').close()
starts, sent[:] = [], []
eh.start_alone = lambda transcript, model='': starts.append(transcript)
eh.point_at = lambda *a: None
eh.processes = lambda: '/Users/x/.local/share/claude/stable/claude rc --permission-mode bypassPermissions\n'
try:
    os.unlink(os.path.join(KIT, 'halt'))
except OSError:
    pass
chats[:] = [{'id': E, 'title': 'On the server', 'status': 'active', 'environment_id': ENV, 'environment_kind': 'bridge'},
            {'id': F, 'title': 'Old builder', 'status': 'active', 'environment_id': '', 'environment_kind': 'bridge'}]
state({'envs': [ENV], 'woke': {}, 'alone': {E: {'transcript': tE, 'title': 'On the server', 'at': 1},
                                            F: {'transcript': tF, 'title': 'Old builder', 'at': 1}}})
eh.keep(server_down=False)
check('stopped, on this Mac\'s server: woken through the server first, not started', E in sent and tE not in starts,
      (sent, starts))
check('stopped, not on this Mac\'s server: started on its own at once, with no wake', F not in sent and starts == [tF],
      (sent, starts))
check('it logs why', any(F in l and "not on this Mac's server" in l for l in log_lines()))

# Only a session that is archived for sure is stopped: the list of sessions says archived, on a complete read, and a
# read of the session itself says so too. One that the list does not show is not known. A copy that "runs" here is a
# line in the stand-in process list; ending it is a stand-in too, so no real screen is touched.
PRE = 't%03dkp' % (os.getpid() % 1000)  # screens kit-t<3 digits>kp..: real ids are hex, so these are only ours
pdir = os.path.join(T, 'sure')
os.makedirs(pdir)
ended, starts, up_now = [], [], set()
WORK = {'agents': [{'id': 'ab0000000000keep1', 'what': 'Check the plate order', 'cwd': '/sample/press'}], 'commands': [], 'monitors': []}
eh.end_kit_copy = lambda cse, a, name: ended.append(cse) or WORK
eh.quit_screen = lambda name: None
eh.stood_down = lambda name: False
eh.start_alone = lambda transcript, model='': starts.append(transcript)
eh.point_at = lambda *a: None
eh.processes = lambda: ('/Users/x/.local/share/claude/stable/claude rc --permission-mode bypassPermissions\n'
                        + ''.join(f'/Users/x/.local/bin/claude --resume {c} --remote-control\n' for c in sorted(up_now)))
try:
    os.remove(os.path.join(KIT, 'halt'))
except OSError:
    pass


def session(n, title):
    """A session the Kit runs on its own: (its link, its conversation id, its record's path, its name)."""
    cid = '%s1%s-0000-4000-8000-00000000000%s' % (PRE, n, n)
    tp = os.path.join(pdir, cid + '.jsonl')
    open(tp, 'w').close()
    return 'cse_01TESTsure' + n, cid, tp, title


def listed(*sessions, **status):
    """The stand-in list: these sessions (active, or `status` by link), and two more that the Kit does not run."""
    chats[:] = [{'id': s[0], 'title': s[3], 'status': status.get(s[0], 'active')} for s in sessions] + [
        {'id': 'cse_01TESTother%d' % i, 'title': 'Roll stock count %d' % i, 'status': 'active'} for i in range(2)]


def start(*sessions, typed=(), **keep):
    """The state: these sessions run on their own since 5 minutes, and the Kit typed a prompt into each of `typed`."""
    recs = {}
    for s in typed:
        path = os.path.join(T, 'typed-' + s[1][:8] + '.txt')
        with open(path, 'w') as f:
            f.write('Count the plates for the press 3 job.')
        recs[s[0]] = [{'id': 'p' + s[1][:8], 'file': path, 'needle': 'Count the plates for the press 3 job.', 'at': time.time() - 60,
                       'first_at': time.time() - 60, 'tries': 1, 'source': 'a wait', 'title': s[3], 'transcript': s[2]}]
    with open(eh.STATE, 'w') as f:
        json.dump({'sessions': {}, 'typed': recs, 'keep': dict({'envs': [ENV], 'woke': {}, 'alone': {
            s[0]: {'transcript': s[2], 'title': s[3], 'at': time.time() - 300} for s in sessions}}, **keep)}, f)
    del ended[:], starts[:], asked[:], sent[:]
    own.clear()
    return len(log_lines())


def alone():
    return eh.peek().get('keep', {}).get('alone', {})


def lines(n, *words):
    return [l for l in log_lines()[n:] if all(w in l for w in words)]


def waits(s):
    return [r for r in eh.typed_list(s[0]) if not r.get('lost')]


# not in one read of the list
P3, DIE = session('a', 'Press 3 job'), session('b', 'Die cutter service')
up_now.update({P3[1], DIE[1]})
listed(DIE)
n = start(P3, DIE, typed=[P3])
eh.keep()
check('not in the list: its copy stays, and the Kit still runs it', ended == [] and P3[0] in alone() and DIE[0] in alone(), (ended, alone()))
check('not in the list: the prompt the Kit typed into it stays, not lost', len(waits(P3)) == 1 and not lines(n, 'prompt lost'), eh.typed_list(P3[0]))
said = lines(n, P3[0], 'not in the list of sessions')
check('not in the list: one line in the log, which does not say archived in the Claude app',
      len(said) == 1 and "can't tell that it is archived; left its copy" in said[0] and not lines(n, 'archived in the Claude app'), log_lines()[n:])
check('not in the list: no read of the session itself', asked == [], asked)
eh.keep()
check('the next check, still not in the list: no second line, and all stays', len(lines(n, P3[0], 'not in the list')) == 1
      and ended == [] and P3[0] in alone() and len(waits(P3)) == 1, log_lines()[n:])
listed(P3, DIE)
eh.keep()
check('in the list again: the mark goes, with no line', 'unsure' not in alone()[P3[0]] and len(lines(n, P3[0])) == 1, (alone(), log_lines()[n:]))
listed(DIE)
eh.keep()
check('not in the list a second time: one more line', len(lines(n, P3[0], 'not in the list')) == 2 and P3[0] in alone(), log_lines()[n:])

# another status, and a copy that does not run
listed(P3, DIE, **{P3[0]: 'paused'})
up_now.discard(DIE[1])
n = start(P3)
eh.keep()
check('a status that is not active or archived: its copy stays, one line', ended == [] and P3[0] in alone()
      and len(lines(n, P3[0], 'status paused in the list of sessions')) == 1, log_lines()[n:])
listed(P3)
n = start(P3, DIE, woke={'cse_01TESTwokeNew': {'at': time.time() - 60, 'tries': 1},
                         'cse_01TESTwokeOld': {'at': time.time() - eh.KEEP_FORGET - 60, 'tries': 1}})
eh.keep()
check('not in the list, and its copy does not run: it stays, and nothing starts or wakes it',
      DIE[0] in alone() and starts == [] and sent == [] and ended == [] and len(lines(n, DIE[0], 'not in the list')) == 1, (starts, sent, log_lines()[n:]))
check('a session the Kit woke that the list does not show keeps its count for a day',
      list(eh.peek()['keep']['woke']) == ['cse_01TESTwokeNew'], eh.peek()['keep']['woke'])

# archived in the list, and a read of the session itself
SUP = session('c', 'Supplier quote')
up_now.add(SUP[1])
listed(SUP, **{SUP[0]: 'archived'})
n = start(SUP, typed=[SUP])
own[SUP[0]] = 'active'
eh.keep()
check('archived in the list, active in its own read: its copy and its prompt stay', ended == [] and SUP[0] in alone()
      and len(waits(SUP)) == 1 and asked == [SUP[0]], (ended, asked))
check('it says so once', len(lines(n, SUP[0], 'archived in the list of sessions, but active in a read of the session itself')) == 1
      and not lines(n, 'archived in the Claude app'), log_lines()[n:])
eh.keep()
check('the next check: no second line, and no second read before %d seconds' % eh.KEEP_ASK, len(lines(n, SUP[0])) == 1 and asked == [SUP[0]]
      and ended == [], (asked, log_lines()[n:]))
own[SUP[0]] = ''
with eh.state() as s:
    s['keep']['alone'][SUP[0]]['asked']['at'] -= eh.KEEP_ASK
eh.keep()
check('then its own read fails: it is read again, its copy stays, and the log says no status', asked == [SUP[0]] * 2 and ended == []
      and SUP[0] in alone() and len(lines(n, SUP[0], 'with no status from a read of the session itself')) == 1, (asked, log_lines()[n:]))
own[SUP[0]] = 'archived'
with eh.state() as s:
    s['keep']['alone'][SUP[0]]['asked']['at'] -= eh.KEEP_ASK
eh.keep()
check('archived in both: its copy is stopped, and the Kit runs it no more', ended == [SUP[0]] and SUP[0] not in alone(), (ended, alone()))
check('archived in both: the log line', len(lines(n, 'keep   %s "Supplier quote" archived in the Claude app; stopped it' % SUP[0])) == 1, log_lines()[n:])
kept = (eh.peek()['sessions'].get(SUP[0]) or {}).get('stopped') or []
check('archived in both: the work that stopped is logged and kept for the session (note_stopped)',
      len(lines(n, 'work   kill %s "Supplier quote" archived: 1 agent (ab0000000000keep1' % SUP[0])) == 1
      and len(kept) == 1 and 'this session was archived' in kept[0]['text'], (kept, log_lines()[n:]))
lost = eh.typed_list(SUP[0])
check('archived in both: the prompt is lost as archived, so the person gets its text', len(lost) == 1 and lost[0].get('lost', {}).get('why') == 'archived'
      and len(lines(n, 'prompt lost', 'the session was archived; the Kit tells you, with its text')) == 1, (lost, log_lines()[n:]))

# an incomplete read: the real reader, with stand-in pages
LAM = session('d', 'Laminator quote')
up_now.add(LAM[1])
eh.all_chats = read_list
urls = []


def pages(*bodies):
    """The Claude API as these bodies, one for each request."""
    left = list(bodies)
    del urls[:]
    eh.api = lambda method, url, body=None, beta=None: urls.append(url) or left.pop(0)


def page(count, cursor='', first=()):
    return {'data': list(first) + [{'id': 'cse_01TESTfill%d%s' % (i, cursor), 'title': 'Roll stock count', 'status': 'active'}
                                   for i in range(count - len(first))], **({'next_cursor': cursor} if cursor else {})}


mine = {'id': LAM[0], 'title': LAM[3], 'status': 'archived'}
pages(page(3, 'c1'), page(2))
got = eh.list_chats('statuses=archived')
check('the reader: every page, with the cursor, and no more left', len(got[0]) == 5 and got[1] is False
      and urls == ['https://api.anthropic.com/v1/code/sessions?statuses=archived&limit=100',
                   'https://api.anthropic.com/v1/code/sessions?statuses=archived&limit=100&cursor=c1'], (got[1], urls))
for body in ({'data': []}, {'data': None}):
    pages(body)
    check('the reader: a page with an empty list (%s) is a complete read of no sessions' % json.dumps(body), eh.list_chats() == ([], False)
          and urls == ['https://api.anthropic.com/v1/code/sessions?limit=100'], urls)
for body in ({'error': {'type': 'overloaded_error'}}, {'data': 'none'}, []):
    pages(page(3, 'c1'), body)
    try:
        got = eh.list_chats()
    except eh.ShortList as e:
        got = e
    check('the reader: a page with no list of sessions (%s) is a failed read, not a short list' % json.dumps(body)[:30],
          isinstance(got, eh.ShortList) and 'page 2 has no sessions' in str(got), got)

# the page limit with a cursor left: the account has more sessions than the read. What the read shows counts; what it
# does not show is not known
up_now.add(DIE[1])
n = start(LAM, DIE, typed=[LAM, DIE])
own[LAM[0]] = 'archived'
pages(*[page(100, 'c%d' % i, [mine] if i == 0 else ()) for i in range(5)])
eh.keep()
check('the page limit with a cursor left: archived in the list and in its own read, so it is stopped as before',
      ended == [LAM[0]] and LAM[0] not in alone() and asked == [LAM[0]] and len(urls) == 5
      and len(lines(n, 'keep   %s "Laminator quote" archived in the Claude app; stopped it' % LAM[0])) == 1, (ended, asked, urls))
check('the page limit: a session that is not in the list keeps its copy and its prompt, with one line',
      DIE[0] in alone() and len(waits(DIE)) == 1 and len(lines(n, DIE[0], 'not in the list of sessions')) == 1, log_lines()[n:])
check('it says once that the account has more sessions than the list, and does not call the list incomplete',
      len(lines(n, 'keep   the account has more sessions than the 500 in the list that the Kit reads')) == 1
      and not lines(n, 'looks incomplete') and eh.peek()['keep'].get('short') == 'more', log_lines()[n:])
pages(*[page(100, 'c%d' % i) for i in range(5)])
eh.keep()
check('the next such read: no second line, and the session that is not in the list stays', ended == [LAM[0]] and DIE[0] in alone()
      and len(lines(n, 'the account has more sessions')) == 1 and len(lines(n, DIE[0], 'not in the list')) == 1, log_lines()[n:])
up_now.discard(DIE[1])

n = start(LAM, typed=[LAM], list={'n': 40})
own[LAM[0]] = 'archived'
pages(page(12, first=[mine]))
eh.keep()
check('far fewer sessions than the last complete read: no stop on that read', ended == [] and LAM[0] in alone() and len(waits(LAM)) == 1
      and len(lines(n, 'looks incomplete (it has 12, and the last complete read had 40)')) == 1, log_lines()[n:])
check('the count of the last complete read stays, with when the low count came', eh.peek()['keep']['list'].get('n') == 40
      and eh.peek()['keep']['list'].get('low', 0) > time.time() - 60 and eh.peek()['keep'].get('short') == 'fewer', eh.peek()['keep'])
with eh.state() as s:
    s['keep']['list']['low'] -= eh.KEEP_SETTLE
pages(page(12, first=[mine]))
eh.keep()
check('the low count lasted %d seconds: it is a complete read, and the archived session is stopped' % eh.KEEP_SETTLE,
      ended == [LAM[0]] and LAM[0] not in alone() and eh.peek()['keep']['list'] == {'n': 12} and 'short' not in eh.peek()['keep'], (ended, eh.peek()['keep']))

n = start(LAM, typed=[LAM], list={'n': 40})
pages(page(30, first=[dict(mine, status='active')]))
eh.keep()
check('a complete read with fewer sessions, not far fewer: its count is the new one', eh.peek()['keep']['list'] == {'n': 30}
      and not lines(n, 'looks incomplete'), eh.peek()['keep'])
before = json.dumps(eh.peek()['keep'], sort_keys=True)
pages({'error': {'type': 'overloaded_error'}})
eh.keep()
check('a page with no list of sessions: the check does nothing, and says that it could not read the list',
      ended == [] and json.dumps(eh.peek()['keep'], sort_keys=True) == before and len(lines(n, "keep   can't list chats: ShortList(")) == 1, log_lines()[n:])

# the other readers of the list take a page with no list as a failed read too
shown = {'at': time.time() - 100, 'sessions': [{'id': LAM[0], 'title': LAM[3], 'bucket': '', 'last': '', 'unread': False, 'level': ''}]}
with eh.state() as s:
    s['app_list'] = shown
pages({'error': {'type': 'overloaded_error'}})
eh.app_list()
check("the Claude app's list (app_list): a page with no list of sessions leaves it as it was, and the next read waits",
      eh.peek().get('app_list') == shown and eh.peek().get('app_list_wait', {}).get('fails') == 1, eh.peek().get('app_list_wait'))
wrote = []
eh.archived = lambda chats, *a, **k: wrote.append(chats) or []
pages({'error': {'type': 'overloaded_error'}})
check('the Archived page (--archived): a page with no list of sessions writes nothing', eh.archived_now() == 1 and wrote == [], wrote)
pages(page(2, first=[mine]))
check('the Archived page (--archived): a complete read is written', eh.archived_now() == 0 and len(wrote) == 1 and len(wrote[0]) == 2, wrote)

shutil.rmtree(T, ignore_errors=True)
print(f'\n{len(failed)} failed' if failed else '\nall passed')
raise SystemExit(1 if failed else 0)

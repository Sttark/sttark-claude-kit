#!/usr/bin/env python3
"""claude-job: start a heavy job (FEA, CFD, SPICE, image work, a large build) so that it cannot stop the machine.

Records, in the Kit folder (claude-jobs/): <name>.json (the job: command, folder, memory limit, GPU, start, end, exit,
peak memory), <name>.log (its output) and <name>.check (a check script for claude-wait). The Kit log gets a line
starting "job" for each start, refusal and end. STTARK_KIT_DIR and STTARK_KIT_LOG point it at a test folder and log;
STTARK_JOB_FREE stands in for the free memory (such as 12G) and STTARK_JOB_RESERVE for the 24 GB reserve.
"""
import fcntl, glob, json, os, re, shlex, signal, subprocess, sys, time

USAGE = '''\
claude-job: start a heavy job (FEA, CFD, SPICE, image work, a large build) so that it cannot stop the machine.

    claude-job start [--name <name>] [--mem <24G>] [--gpu] [--force] -- <command> [args...]
          start the command in the background, in this folder, and print its name and log.
          --mem   its memory limit. Default: the free memory now minus a 24 GB reserve for the sessions,
                  Chrome and the desktop.
          --gpu   a GPU job. Only one GPU job runs at a time.
          --force start it even when the limits of the running jobs and this one add up to more than the
                  free memory, or when another GPU job runs.
    claude-job list               the running jobs, and the jobs that ended in the last 24 hours
    claude-job wait <name>        wait until the job ends, then print how it ended and the end of its log.
                                  Run it as a background command: Claude Code tells you when it exits.
    claude-job ended <name>       exit 0 and say how it ended when it has ended, else exit 1 (for
                                  claude-wait check-script, which brings an archived session back)
    claude-job stop <name>        stop the job
    claude-job log <name>         print its log

Rules: a second heavy job does not start when the memory limits of the running jobs plus its own are more than
the free memory (the free memory counts what the running jobs use now as free). Its output goes to its log in
the Kit folder.
'''
LINUX_NOTE = '''\
On Linux each job runs in a systemd user scope, claude-job-<name>, with MemoryMax set to its limit and
MemorySwapMax=0: when the job goes over its limit, the kernel stops that job only, and the machine and the
sessions keep running.
'''
MAC_NOTE = '''\
On macOS there is no memory limit for one job (no cgroups): the Kit only keeps to the rules above (one GPU job,
and the sum of the limits), and the limit you give is only counted, not enforced. Watch the job's memory.
'''

LINUX = sys.platform.startswith('linux')
KIT = os.environ.get('STTARK_KIT_DIR') or (
    os.path.join(os.environ.get('XDG_DATA_HOME') or os.path.expanduser('~/.local/share'), 'sttark-claude-kit')
    if LINUX else os.path.expanduser('~/Library/Application Support/SttarkClaudeKit'))
LOG = os.environ.get('STTARK_KIT_LOG') or (os.path.join(KIT, 'sttark-claude-kit.log') if LINUX
                                           else os.path.expanduser('~/Library/Logs/sttark-claude-kit.log'))
JOBS = os.path.join(KIT, 'claude-jobs')
NAME_OK = re.compile(r'[A-Za-z0-9_-]{1,40}')
GIB = 1 << 30
KEEP = 7 * 86400   # a record of a job that ended is kept this long


def log(line):
    try:
        os.makedirs(os.path.dirname(LOG), exist_ok=True)
        with open(LOG, 'a') as f:
            f.write(time.strftime('%F %T ') + 'job ' + line + '\n')
    except OSError:
        pass


def size(text):
    m = re.fullmatch(r'\s*([0-9]+(?:\.[0-9]+)?)\s*([KMGT]?)i?B?\s*', str(text), re.I)
    if not m:
        raise ValueError(f'not a size: {text} (use 512M, 24G)')
    return int(float(m.group(1)) * (1 << (10 * ' KMGT'.index(m.group(2).upper() or ' '))))


def human(n):
    n = int(n or 0)
    return f'{n / GIB:.1f} GB' if n >= GIB else f'{n / (1 << 20):.0f} MB'


def free_now():
    if os.environ.get('STTARK_JOB_FREE'):
        return size(os.environ['STTARK_JOB_FREE'])
    if LINUX:
        with open('/proc/meminfo') as f:
            for line in f:
                if line.startswith('MemAvailable:'):
                    return int(line.split()[1]) * 1024
    out = subprocess.run(['vm_stat'], capture_output=True, text=True).stdout
    page = int(re.search(r'page size of (\d+)', out).group(1))
    pages = lambda k: int((re.search(rf'{k}:\s+(\d+)', out) or [0, 0])[1])
    return (pages('Pages free') + pages('Pages inactive') + pages('Pages speculative')) * page


# ---- records ----

def path(name, ext):
    return os.path.join(JOBS, f'{name}.{ext}')


def load(name):
    try:
        with open(path(name, 'json')) as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def save(j):
    os.makedirs(JOBS, exist_ok=True)
    tmp = path(j['name'], f'json.{os.getpid()}.tmp')
    with open(tmp, 'w') as f:
        json.dump(j, f, indent=1)
    os.replace(tmp, path(j['name'], 'json'))


def update(name, **kv):
    with lock():
        j = load(name) or {'name': name}
        j.update(kv)
        save(j)
        return j


class lock:
    def __enter__(self):
        os.makedirs(JOBS, exist_ok=True)
        self.f = open(os.path.join(JOBS, '.lock'), 'a')
        fcntl.flock(self.f, fcntl.LOCK_EX)
        return self

    def __exit__(self, *a):
        self.f.close()


def pid_alive(pid):
    try:
        os.kill(int(pid), 0)
        return True
    except (OSError, ValueError, TypeError):
        return False


def unit(name):
    return f'claude-job-{name}.scope'


def cgroup(name):
    """The job's cgroup folder on Linux, while its scope runs."""
    r = subprocess.run(['systemctl', '--user', 'show', '-p', 'ControlGroup', '--value', unit(name)],
                       capture_output=True, text=True)
    cg = r.stdout.strip()
    return '/sys/fs/cgroup' + cg if cg else ''


def read_int(p):
    try:
        with open(p) as f:
            return int(f.read().split()[0])
    except (OSError, ValueError, IndexError):
        return 0


def running(j):
    if not j or j.get('state') not in ('starting', 'running'):
        return False
    if pid_alive(j.get('supervisor')):
        return True
    if j.get('state') == 'starting' and time.time() - j.get('start', 0) < 10:
        return True
    if LINUX:
        return subprocess.run(['systemctl', '--user', 'is-active', '--quiet', unit(j['name'])]).returncode == 0
    return bool(j.get('pid')) and pid_alive(j['pid'])


def used(j):
    """Memory the running job uses now."""
    if LINUX:
        cg = cgroup(j['name'])
        return read_int(os.path.join(cg, 'memory.current')) if cg else 0
    if not j.get('pid'):
        return 0
    out = subprocess.run(['ps', '-A', '-o', 'pgid=,rss='], capture_output=True, text=True).stdout
    return sum(int(r) for g, r in (l.split() for l in out.splitlines() if len(l.split()) == 2)
               if g == str(j['pid']) and r.isdigit()) * 1024   # its process group: the job and what it started


def jobs():
    out = []
    for f in glob.glob(os.path.join(JOBS, '*.json')):
        j = load(os.path.basename(f)[:-5])
        if j:
            out.append(j)
    return sorted(out, key=lambda j: j.get('start', 0))


def tidy():
    """A job whose supervisor and process are gone, but whose record still says running, ended without a word;
    records of jobs that ended more than 7 days ago go."""
    for j in jobs():
        if j.get('state') in ('starting', 'running') and not running(j):
            j.update(state='ended', end=time.time(), how='its supervisor stopped; how the job ended is not known')
            save(j)
        elif j.get('state') == 'ended' and time.time() - (j.get('end') or 0) > KEEP:
            for ext in ('json', 'log', 'check'):
                try:
                    os.remove(path(j['name'], ext))
                except OSError:
                    pass


def how(j):
    """One line: how the job ended."""
    if j.get('how'):
        return j['how']
    rc = j.get('rc')
    peak = f', peak memory {human(j["peak"])}' if j.get('peak') else ''
    if j.get('stopped'):
        return f'stopped by claude-job stop{peak}'
    if j.get('oom'):
        return f'killed: it went over its memory limit of {human(j["mem"])}{peak}'
    if rc is not None and rc < 0:
        return f'killed by signal {-rc}{peak}'
    return f'exit {rc}{peak}'


# ---- commands ----

def preflight_linux():
    """The job gets a memory limit only through a systemd user scope with the memory controller: check both."""
    r = subprocess.run(['systemd-run', '--user', '--scope', '--quiet', '-p', 'MemoryMax=1G', 'true'],
                       capture_output=True, text=True)
    if r.returncode:
        return ('systemd-run --user does not work here (' + (r.stderr.strip().splitlines() or ['?'])[-1] +
                '), so the job would have no memory limit. Run it from a login session of this user, or with '
                'XDG_RUNTIME_DIR=/run/user/$(id -u) set.')
    uid = os.getuid()
    ctl = f'/sys/fs/cgroup/user.slice/user-{uid}.slice/user@{uid}.service/cgroup.controllers'
    if os.path.exists(ctl) and 'memory' not in open(ctl).read().split():
        return 'the memory controller is not delegated to this user, so the job would have no memory limit.'
    return ''


def start(args):
    name = mem = None
    gpu = force = False
    while args and args[0] != '--':
        a = args.pop(0)
        if a in ('--name', '--mem') and args:
            v = args.pop(0)
            if a == '--name':
                name = v
            else:
                mem = v
        elif a.startswith(('--name=', '--mem=')):
            k, v = a.split('=', 1)
            name, mem = (v, mem) if k == '--name' else (name, v)
        elif a == '--gpu':
            gpu = True
        elif a == '--force':
            force = True
        else:
            args.insert(0, a)
            break
    if args and args[0] == '--':
        args.pop(0)
    if not args:
        print('usage: claude-job start [--name <name>] [--mem <24G>] [--gpu] [--force] -- <command> [args...]',
              file=sys.stderr)
        return 2
    if name is None:
        name = re.sub(r'[^A-Za-z0-9_-]', '-', os.path.basename(args[0]))[:24].strip('-') + time.strftime('-%H%M%S')
    if not NAME_OK.fullmatch(name):
        print('--name: letters, digits, - and _ only, at most 40', file=sys.stderr)
        return 2
    if LINUX:
        why = preflight_linux()
        if why:
            print('Not started: ' + why, file=sys.stderr)
            log(f'refused {name}: {why}')
            return 1
    reserve = size(os.environ.get('STTARK_JOB_RESERVE') or '24G')
    with lock():
        tidy()
        others = [j for j in jobs() if running(j)]
        free = free_now()
        if mem is None:
            limit = free - reserve
            if limit < GIB:
                print(f'Not started: the free memory ({human(free)}) minus the {human(reserve)} reserve for the '
                      f'sessions, Chrome and the desktop leaves no room. Give the limit with --mem, or wait for '
                      f'other work to end.', file=sys.stderr)
                log(f'refused {name}: no room for a default limit (free {human(free)})')
                return 1
        else:
            try:
                limit = size(mem)
            except ValueError as e:
                print(f'--mem: {e}', file=sys.stderr)
                return 2
        if any(j['name'] == name for j in others):
            print(f'Not started: a job named {name} runs already (claude-job list).', file=sys.stderr)
            return 1
        if gpu and not force:
            g = [j['name'] for j in others if j.get('gpu')]
            if g:
                print(f'Not started: the GPU job {g[0]} runs. Only one GPU job runs at a time; wait for it '
                      f'(claude-job wait {g[0]}), or give --force.', file=sys.stderr)
                log(f'refused {name}: GPU job {g[0]} runs')
                return 1
        held = sum(j.get('mem') or 0 for j in others)
        room = free + sum(used(j) for j in others)   # what the running jobs use now is theirs to use
        if others and held + limit > room and not force:
            print(f'Not started: the running jobs ({", ".join(j["name"] for j in others)}) may use {human(held)}, '
                  f'and with this one {human(held + limit)}; the free memory is {human(room)}. Wait for one '
                  f'(claude-job wait <name>), give a smaller --mem, or give --force.', file=sys.stderr)
            log(f'refused {name}: limits {human(held)} + {human(limit)} > free {human(room)}')
            return 1
        os.makedirs(JOBS, exist_ok=True)
        j = {'name': name, 'cmd': args, 'cwd': os.getcwd(), 'mem': limit, 'gpu': gpu, 'force': force,
             'state': 'starting', 'start': time.time(), 'log': path(name, 'log'),
             'session': os.environ.get('CLAUDE_CODE_SESSION_ID') or ''}
        save(j)
        with open(path(name, 'check'), 'w') as f:
            f.write('#!/bin/sh\n'
                    f'STTARK_KIT_DIR={shlex.quote(KIT)} exec {shlex.quote(sys.executable)} '
                    f'{shlex.quote(os.path.realpath(__file__))} ended {name}\n')
        os.chmod(path(name, 'check'), 0o755)
        with open(path(name, 'log'), 'w') as out:
            out.write(f'# claude-job {name}: {shlex.join(args)}\n# in {os.getcwd()}, memory limit {human(limit)}'
                      f'{", GPU" if gpu else ""}, started {time.strftime("%F %T")}\n')
            sup = subprocess.Popen([sys.executable, os.path.realpath(__file__), '_run', name], stdin=subprocess.DEVNULL,
                                   stdout=out, stderr=out, start_new_session=True, cwd=os.getcwd())
        j['supervisor'] = sup.pid
        save(j)
    log(f'start  {name} limit {human(limit)}{" gpu" if gpu else ""}{" force" if force else ""}: {shlex.join(args)[:120]}')
    for _ in range(30):
        time.sleep(0.1)
        j = load(name) or j
        if j.get('state') != 'starting':
            break
    if j.get('state') == 'ended':
        print(f'Job {name} ended at once: {how(j)}. Log: {j["log"]}')
        return 1 if j.get('rc') else 0
    print(f'Started job {name}, memory limit {human(limit)}{" (enforced)" if LINUX else " (counted, not enforced on macOS)"}'
          f'{", GPU" if gpu else ""}.\nLog: {j["log"]}\n'
          f'To be told when it ends, run as a background command: claude-job wait {name}\n'
          f'To archive this session until it ends: claude-wait check-script {path(name, "check")} --every 10m '
          f'--by <deadline> --why "<one line>"')
    return 0


def supervise(name):
    """The job's own process, outside its scope: runs it, watches its memory, and records how it ended."""
    j = load(name)
    if not j:
        return 1
    cmd = list(j['cmd'])
    if LINUX:
        subprocess.run(['systemctl', '--user', 'reset-failed', unit(name)], capture_output=True)
        # no --collect: a scope the OOM killer ended stays, failed, with Result=oom-kill, until it is read below
        cmd = ['systemd-run', '--user', '--scope', '--quiet', f'--unit={unit(name)}',
               '-p', f'MemoryMax={j["mem"]}', '-p', 'MemorySwapMax=0', '--'] + cmd
    stopped = {'n': 0}

    def on_term(sig, frame):   # claude-job stop of the supervisor: pass it on to the job
        stopped['n'] += 1
        try:
            os.killpg(p.pid, signal.SIGTERM if stopped['n'] == 1 else signal.SIGKILL)
        except OSError:
            pass
    try:
        p = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, start_new_session=True, cwd=j['cwd'])
    except OSError as e:
        update(name, state='ended', end=time.time(), rc=127, how=f'could not start: {e}')
        log(f'end    {name}: could not start: {e}')
        return 1
    signal.signal(signal.SIGTERM, on_term)
    update(name, state='running', pid=p.pid)
    peak = oom = 0
    cg = ''
    t0 = time.time()
    while p.poll() is None:
        if LINUX:
            cg = cg or cgroup(name)
            if cg:
                peak = max(peak, read_int(os.path.join(cg, 'memory.peak')), read_int(os.path.join(cg, 'memory.current')))
                try:
                    with open(os.path.join(cg, 'memory.events')) as f:
                        oom = max(oom, int((re.search(r'oom_kill (\d+)', f.read()) or [0, 0])[1]))
                except OSError:
                    pass
        else:
            peak = max(peak, used({'name': name, 'pid': p.pid}))
        try:
            p.wait(timeout=0.2 if time.time() - t0 < 10 else 1)
        except subprocess.TimeoutExpired:
            pass
    rc = p.returncode
    if LINUX:
        r = subprocess.run(['systemctl', '--user', 'show', '-p', 'Result', '--value', unit(name)],
                           capture_output=True, text=True).stdout.strip()
        oom = oom or r == 'oom-kill'
        subprocess.run(['systemctl', '--user', 'reset-failed', unit(name)], capture_output=True)
    cur = load(name) or {}
    j = update(name, state='ended', end=time.time(), rc=rc, peak=peak,
               oom=bool(oom or (LINUX and rc == -9 and peak >= 0.9 * j['mem'] and not cur.get('stopped'))))
    print(f'# {time.strftime("%F %T")} {how(j)}', flush=True)
    log(f'end    {name}: {how(j)}')
    return 0


def find(name):
    j = load(name) if NAME_OK.fullmatch(name or '') else None
    if not j:
        print(f'No job named {name} (claude-job list).', file=sys.stderr)
    return j


def stop(name):
    j = find(name)
    if not j:
        return 1
    if not running(j):
        print(f'Job {name} has ended: {how(j)}.')
        return 0
    update(name, stopped=True)
    if LINUX:
        subprocess.run(['systemctl', '--user', 'stop', unit(name)], capture_output=True)
    elif j.get('pid'):
        try:
            os.killpg(int(j['pid']), signal.SIGTERM)
        except OSError:
            pass
    for _ in range(100):
        if not running(load(name)):
            break
        time.sleep(0.1)
    else:
        if j.get('pid'):
            try:
                os.killpg(int(j['pid']), signal.SIGKILL)
            except OSError:
                pass
    log(f'stop   {name}')
    print(f'Stopped job {name}.')
    return 0


def tail(j, n=20):
    try:
        with open(j['log'], errors='replace') as f:
            return ''.join(f.readlines()[-n:])
    except OSError:
        return ''


def wait(name):
    j = find(name)
    if not j:
        return 1
    while running(j):
        time.sleep(2)
        j = load(name) or j
    with lock():
        tidy()
    j = load(name) or j
    print(f'Job {name} ended: {how(j)}. Log: {j["log"]}\n--- the end of its log ---\n{tail(j)}', end='')
    rc = j.get('rc')
    return 128 - rc if isinstance(rc, int) and rc < 0 else (rc if isinstance(rc, int) else 1)


def ended(name):
    j = load(name) if NAME_OK.fullmatch(name or '') else None
    if not j:
        print(f'job {name}: no record')
        return 0
    if running(j):
        return 1
    print(f'Job {name} ended: {how(j)}. Log: {j.get("log")}')
    return 0


def listing():
    with lock():
        tidy()
    rows = []
    for j in jobs():
        on = running(j)
        if not on and time.time() - (j.get('end') or 0) > 86400:
            continue
        t = time.strftime('%m-%d %H:%M', time.localtime(j.get('start', 0)))
        what = ('running, uses ' + human(used(j))) if on else how(j)
        rows.append(f'{j["name"]:<28} {t}  limit {human(j.get("mem")):>8}{"  GPU" if j.get("gpu") else "     "}  '
                    f'{what}\n    {shlex.join(j.get("cmd") or [])[:100]}')
    print('\n'.join(rows) if rows else 'No jobs in the last 24 hours.')
    print(f'Free memory now: {human(free_now())}')
    return 0


def main(argv):
    if not argv or argv[0] in ('-h', '--help', 'help'):
        print(USAGE + (LINUX_NOTE if LINUX else MAC_NOTE), end='')
        return 0 if argv else 2
    cmd = argv[0]
    try:
        if cmd == 'start':
            return start(argv[1:])
        if cmd == '_run':
            return supervise(argv[1])
        if cmd == 'list':
            return listing()
        if cmd in ('stop', 'wait', 'ended', 'log') and len(argv) == 2:
            if cmd == 'log':
                j = find(argv[1])
                print(tail(j, 10 ** 9) if j else '', end='')
                return 0 if j else 1
            return {'stop': stop, 'wait': wait, 'ended': ended}[cmd](argv[1])
        if cmd.startswith('-'):
            return start(argv)
        print(f'unknown command: {cmd} (use start, list, wait, stop, ended or log; claude-job --help)', file=sys.stderr)
        return 2
    except ValueError as e:
        print(str(e), file=sys.stderr)
        return 2


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))

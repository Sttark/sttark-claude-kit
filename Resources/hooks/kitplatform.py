"""What differs between macOS and Linux for the Kit's hooks: where the Kit keeps its files, the Claude Code login,
and the few programs that are not the same on both. On macOS every value is the one the hooks used before.

Each hook loads this file from its own folder by path (load() below, or the same lines in the hook), as hooks load
their siblings, so it also works when a test runs a hook with python3 -I. The app copies it with the other hooks;
on Linux install-hooks.py copies it.

STTARK_KIT_DIR and STTARK_KIT_LOG always win. On Linux the defaults follow the XDG base directories.
"""
import json, os, shutil, subprocess, sys

MAC = sys.platform == 'darwin'


def _home(*parts):
    return os.path.join(os.path.expanduser('~'), *parts)


def kit_dir():
    """The Kit's folder: state.json, the hooks, the records."""
    env = os.environ.get('STTARK_KIT_DIR')
    if env:
        return env
    if MAC:
        return _home('Library/Application Support/SttarkClaudeKit')
    return os.path.join(os.environ.get('XDG_DATA_HOME') or _home('.local/share'), 'sttark-claude-kit')


def log_dir():
    """The folder of the Kit's logs. With STTARK_KIT_LOG, the folder of that log."""
    env = os.environ.get('STTARK_KIT_LOG')
    if env:
        return os.path.dirname(env) or '.'
    if MAC:
        return _home('Library/Logs')
    d = os.path.join(os.environ.get('XDG_STATE_HOME') or _home('.local/state'), 'sttark-claude-kit')
    try:
        os.makedirs(d, exist_ok=True)  # ~/Library/Logs is always there on a Mac; this folder is not
    except OSError:
        pass
    return d


def kit_log():
    """The Kit's one log file."""
    env = os.environ.get('STTARK_KIT_LOG')
    if env:
        return env
    return os.path.join(log_dir(), 'sttark-claude-kit.log' if MAC else 'kit.log')


def claude_app_dir():
    """The Claude desktop app's own folder. Linux has no official app; this is where an Electron app keeps it."""
    if MAC:
        return _home('Library/Application Support/Claude')
    return os.path.join(os.environ.get('XDG_CONFIG_HOME') or _home('.config'), 'Claude')


def claude_app_log():
    """The Claude desktop app's log (which session is open in it, and when it quit). With STTARK_APP_LOGS (tests),
    main.log in that folder."""
    env = os.environ.get('STTARK_APP_LOGS')
    if env:
        return os.path.join(env, 'main.log')
    if MAC:
        return _home('Library/Logs/Claude/main.log')
    return os.path.join(claude_app_dir(), 'logs', 'main.log')


# --- the Claude Code login ---------------------------------------------------------------------------------------

def credentials_file():
    """Where Claude Code keeps its login on Linux. It honors CLAUDE_CONFIG_DIR."""
    return os.path.join(os.environ.get('CLAUDE_CONFIG_DIR') or _home('.claude'), '.credentials.json')


def credentials(timeout=None):
    """The Claude Code login as a dict ({"claudeAiOauth": {"accessToken", "expiresAt", ...}}).
    macOS: the Keychain item "Claude Code-credentials". Linux: the file credentials_file().
    Raises as the Keychain read did (CalledProcessError, TimeoutExpired), or OSError and ValueError."""
    if MAC:
        raw = subprocess.run(['security', 'find-generic-password', '-s', 'Claude Code-credentials', '-w'],
                             capture_output=True, text=True, check=True, timeout=timeout).stdout
    else:
        with open(credentials_file()) as f:
            raw = f.read()
    return json.loads(raw)


def access_token(timeout=None):
    """The login's access token. Raises KeyError when the login has none."""
    return credentials(timeout)['claudeAiOauth']['accessToken']


# --- programs ----------------------------------------------------------------------------------------------------

def shell():
    """The shell for a login shell command (-lc) and scripts with no #! line: zsh, else bash, else sh."""
    if MAC:
        return '/bin/zsh'
    return shutil.which('zsh') or shutil.which('bash') or '/bin/sh'


def path_env():
    """PATH for a session the Kit starts in screen."""
    home = os.path.expanduser('~')
    if MAC:
        return f'{home}/.local/bin:/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin'
    return f'{home}/.local/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin'


def lsof():
    """The lsof program, or None (Linux may not have it)."""
    return '/usr/sbin/lsof' if MAC else shutil.which('lsof')


def openssl():
    return '/usr/bin/openssl' if MAC else (shutil.which('openssl') or '/usr/bin/openssl')


def gh():
    """The GitHub CLI: Homebrew's first on a Mac, else the one on PATH."""
    places = ('/opt/homebrew/bin/gh', '/usr/local/bin/gh', _home('.local/bin/gh'))
    if not MAC:
        places = (shutil.which('gh'),) + places
    for p in places:
        if p and os.access(p, os.X_OK):
            return p
    return 'gh'


# --- processes ---------------------------------------------------------------------------------------------------

def ps_all(fields):
    """The ps command for every process with full lines: -axww on macOS, -eww (procps) on Linux."""
    return ['ps', '-axww' if MAC else '-eww', '-o', fields]


def _proc(pid, name):
    try:
        with open('/proc/%s/%s' % (int(pid), name), 'rb') as f:
            return f.read()
    except (OSError, ValueError):
        return b''


def args(pid, ps='ps', timeout=None):
    """A process's command line as `ps -ww -o args=` prints it ('' when it is gone), read as UTF-8 with replacement.
    Linux reads /proc/<pid>/cmdline."""
    if MAC:
        return subprocess.run([ps, '-ww', '-o', 'args=', '-p', str(pid)], capture_output=True, encoding='utf-8',
                              errors='replace', timeout=timeout).stdout
    raw = _proc(pid, 'cmdline')
    return raw.rstrip(b'\0').replace(b'\0', b' ').decode('utf-8', 'replace') + '\n' if raw else ''


def ppid_args(pid, ps='ps', timeout=None):
    """A process's parent pid and command line, as `ps -ww -o ppid=,args=` prints them ('' when it is gone)."""
    if MAC:
        return subprocess.run([ps, '-ww', '-o', 'ppid=,args=', '-p', str(pid)], capture_output=True, encoding='utf-8',
                              errors='replace', timeout=timeout).stdout
    stat = _proc(pid, 'stat').decode('utf-8', 'replace')
    rest = stat.rsplit(')', 1)[-1].split()  # after "(name)": state, ppid, ...
    if len(rest) < 2:
        return ''
    return '%5s %s' % (rest[1], args(pid).rstrip('\n')) + '\n'


def environ(pid):
    """A process's environment, {name: value}; {} when it can't be read. Linux only (/proc/<pid>/environ)."""
    out = {}
    for item in _proc(pid, 'environ').split(b'\0'):
        k, eq, v = item.decode('utf-8', 'replace').partition('=')
        if eq:
            out[k] = v
    return out


def mac_only(what, log=None):
    """Says that a step runs only on macOS. Logs it once through `log` when given. True on Linux (skip it)."""
    if MAC:
        return False
    if log:
        try:
            log('skipped on Linux: ' + what)
        except Exception:
            pass
    return True


def load(name):
    """A sibling hook file as a module, by path (name without .py)."""
    import importlib.util
    here = os.path.dirname(os.path.realpath(__file__))
    spec = importlib.util.spec_from_file_location(name.replace('-', '_'), os.path.join(here, name + '.py'))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m

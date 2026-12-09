#!/usr/bin/python3
"""Claude Code hook: the secret scan. Installed by the Sttark Claude Kit app with its other hooks, always: it has no
switch. It applies to the main thread and to every subagent. It makes no model calls and no network calls.

PreToolUse, for a Bash `git push` (the matcher is Bash and MCP tools; a command with `git` or `push` in it is read, so a
push through an alias or xargs is found too, see command_pushes()): it reads which commits the push sends, with
push_plan() (each refspec's local ref against its remote-tracking ref; with no tracking ref, the commits that no
remote-tracking ref has), and scans the lines those commits add (`git log -p -U0`, one commit after the other,
so a secret that is added and removed again inside one push is still found; a merge commit's own lines, such as a
conflict fix, are not shown by git and so not read, but the commits it merges are) and the names of the files they add or
change. For an MCP tool that writes files to GitHub (a name with push_files or create_or_update_file) it scans the
content in the tool input. What it looks for:
  - tokens and keys: GitHub (ghp_, gho_, ghu_, ghs_, ghr_, github_pat_), AWS access keys, Slack, Google API keys,
    Stripe live keys (sk_live_, rk_live_, in quotes or not), Anthropic (sk-ant-), OpenAI-style (sk-), private key blocks
  - a password, secret, token or api_key set to a long quoted value (placeholders and paths do not count)
  - in a template (.env.example, .env.sample, .env.template): a line NAME=value, in quotes or not, where the name holds
    password, passwd, secret, token or key (and not public or publishable) and the value is no placeholder. A value
    counts when it holds a letter and also a digit or a symbol. Empty, changeme, your-..., <...>, xxx, ${VAR}, a word,
    a number, a path, a URL and a file name do not count. The rule is for the three templates only
  - a high-entropy string of 40 characters or more (not a hash, not in a lock file, not a table of characters, a public
    key, a PEM block that is not a private key or a Google client id: public things that are long on purpose)
  - file names .env, .env.*, *.pem, *.p12, id_rsa, id_ed25519 (a deleted file does not count). The three templates
    .env.example, .env.sample and .env.template hold no values, so their names are not flagged; their contents are
    scanned like any file.
How it finds a push: shell_commands.py, next to this file, splits the command line quote-aware, so a commit message that
names `git push` is no push. It reads into `bash -c`, `eval`, `$( )`, a heredoc fed to a shell and `find -exec`, and past
prefixes such as timeout, env, sudo and VAR=x. A `cd`, `pushd` or `popd` before the push, `git -C`, `--git-dir`, GIT_DIR
and the variables the line sets (`x=git; $x push`) are followed. So is an alias for push: `git -c alias.p=push p`, an
alias in git's config (`git config --get alias.<name>`, for a name that is no git command), an alias that the same line
sets (`git config alias.p push && git p`) and a shell alias that runs git (`!git push ...`). `xargs git push` (and npx,
bunx, pnpx, bundle exec, pnpm or yarn dlx and exec) is looked through; the input of xargs can name any branch, so that
push is read as `git push --all`. A push in a script file, or in code of another language, is not read.
When `gitleaks` is on PATH, it runs on the same commit range, and its hits are merged in (a hit on the same file and
line counts once). Any gitleaks failure is logged and ignored.
A hit denies the call (never "ask": the kit's Bypass hook approves ask prompts). The message gives file:line, what it is
and the value masked (its first 4 characters, then ***; a short value in a template line shows a third at most), at
most 10 hits and a count of the rest.
The scan stops at MAX_BYTES of diff text or BUDGET seconds (the hook entry allows 10) and logs a `secret capped` line. The
time limit counts when it kills a git that hangs, when a git call times out or cannot run, and when the last read ends
past it. A scan that stopped after a hit denies as usual, and its message says that later changes were not scanned. A scan
that stopped with no hit denies too, because it cannot say that the rest is clean: its message says that the scan did not
read all of it, and `approve push` passes it once, as it does for a hit.
An error while it reads or scans a push (or an MCP file write) denies too, a shell_commands.py that cannot be loaded
included, with a short reason that names the error's type and never its text, and `approve push` passes that call once.
The approval is bound to the call itself (tool, folder and input), because the error may come before the commits are
known. Bad hook input, and an error in any call that is not a push, still let the call through with no output.

UserPromptSubmit: a prompt that is exactly `approve push` is the way past a false alarm. It records an approval for the
session, bound to the repo and the commits of the push that was denied last in the session (a prompt in a session with no
denial binds it to HEAD of the folder it runs in), valid for 10 minutes. The next call with the same repo and commits
goes through once without a scan. Another commit, another repo, another session or other content in an MCP call is not
covered. Subagents share the session id, so the approval in the main thread covers an agent's push.

State is kept per session in state.json under "secret_denied" and "secret_approved", under the shared lock. Every error
is logged (lines start `secret`). STTARK_KIT_DIR and STTARK_KIT_LOG point it at a test folder; STTARK_SECRET_NOW sets
the clock, STTARK_SECRET_MAX_BYTES and STTARK_SECRET_BUDGET set the limits (tests use them).
"""
import base64, fcntl, hashlib, importlib.util, json, math, os, re, shlex, shutil, subprocess, sys, tempfile, threading, time
from contextlib import contextmanager

T_START = time.time()
HERE = os.path.dirname(os.path.abspath(__file__))
DIR = os.environ.get('STTARK_KIT_DIR') or os.path.expanduser('~/Library/Application Support/SttarkClaudeKit')
STATE = os.path.join(DIR, 'state.json')
LOG = os.environ.get('STTARK_KIT_LOG') or os.path.expanduser('~/Library/Logs/sttark-claude-kit.log')

APPROVAL_SECONDS = 600
KEEP = 86400
SHOWN = 10          # hits the message lists; the rest are counted
MAX_LINE = 20000    # characters of one added line that are scanned
MIN_ENTROPY = 4.5   # bits per character of a high-entropy string
MIN_LENGTH = 40     # characters of a high-entropy string


def number(name, default, kind):
    try:
        return kind(os.environ.get(name) or default)
    except ValueError:
        return default


MAX_BYTES = number('STTARK_SECRET_MAX_BYTES', 5_000_000, int)   # bytes of diff text it reads
BUDGET = number('STTARK_SECRET_BUDGET', 7.0, float)             # seconds for the whole scan, under the hook's 10


def now():
    try:
        return float(os.environ.get('STTARK_SECRET_NOW') or time.time())
    except ValueError:
        return time.time()


def left():
    return BUDGET - (time.time() - T_START)


def log(line):
    try:
        with open(LOG, 'a') as f:
            f.write(time.strftime('%F %T ') + 'secret ' + line + '\n')
    except OSError:
        pass


@contextmanager
def state():
    """The app's shared state file, under the same lock the app and the other hooks use."""
    os.makedirs(DIR, exist_ok=True)
    with open(STATE + '.lock', 'w') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        try:
            s = json.load(open(STATE))
        except (OSError, ValueError):
            s = {}
        if not isinstance(s, dict):
            s = {}
        yield s
        tmp = STATE + '.tmp'
        with open(tmp, 'w') as f:
            json.dump(s, f, indent=1)
        os.replace(tmp, STATE)


def digest(parts):
    return hashlib.sha1(json.dumps(parts, sort_keys=True, default=str).encode()).hexdigest()[:16]


# ---- what a secret looks like ----

TOKENS = [   # (what it is, pattern); the first that matches a line names it
    ('GitHub token', re.compile(r'\b(?:gh[pousr]_[A-Za-z0-9]{36,}|github_pat_[A-Za-z0-9_]{22,})')),
    ('AWS access key', re.compile(r'\b(?:AKIA|ASIA)[A-Z0-9]{16}\b')),
    ('Slack token', re.compile(r'\b(?:xox[abposr]-[A-Za-z0-9-]{10,}|xapp-[0-9]-[A-Za-z0-9-]{10,})')),
    ('Google API key', re.compile(r'\bAIza[0-9A-Za-z_\-]{35}(?![0-9A-Za-z_\-])')),
    ('Stripe live key', re.compile(r'\b[sr]k_live_(?![xX]{8})[A-Za-z0-9]{20,}')),   # not a run of x: that is the placeholder in the docs
    ('Anthropic API key', re.compile(r'\bsk-ant-[A-Za-z0-9_\-]{20,}')),
    ('OpenAI-style API key', re.compile(r'\bsk-(?:proj-[A-Za-z0-9_\-]{40,}|[A-Za-z0-9]{20,})')),
    ('private key block', re.compile(r'-----BEGIN (?:[A-Z0-9]+ )*PRIVATE KEY(?: BLOCK)?-----')),
]
TOKEN_HINT = re.compile(r'gh[pousr]_|github_pat_|AKIA|ASIA|xox|xapp-|AIza|sk-|[sr]k_live_|-----BEGIN')
END_KEY = re.compile(r'-----END (?:[A-Z0-9]+ )*PRIVATE KEY(?: BLOCK)?-----')
PEM_BEGIN = re.compile(r'-----BEGIN [A-Z0-9 ]+-----')   # any other block (a public key, a certificate): its body is base64, not a secret
PEM_END = re.compile(r'-----END [A-Z0-9 ]+-----')
GENERIC_HINT = re.compile(r'pass|secret|token|key', re.I)
GENERIC = re.compile(r'''(?:password|passwd|secret|token|api[_-]?key|apikey|access[_-]?key|private[_-]?key)[\w.\-]*["']?\s*[:=]\s*'''
                     r'''["']([A-Za-z0-9_\-+=./~]{12,})["']''', re.I)
PLACEHOLDERS = ('your', 'example', 'changeme', 'change_me', 'placeholder', 'xxxxx', 'redacted', 'dummy', 'sample', 'insert',
                'replace', 'fake', 'todo', 'secret_here', 'token_here', 'key_here')
HIGH = re.compile(r'[A-Za-z0-9+/_=\-]{%d,}' % MIN_LENGTH)
NO_ENTROPY_FILE = re.compile(r'(?:^|/)(?:package-lock\.json|npm-shrinkwrap\.json|pnpm-lock\.yaml|yarn\.lock|go\.sum|Cargo\.lock|'
                             r'poetry\.lock|Gemfile\.lock|composer\.lock|Pipfile\.lock)$|'
                             r'\.(?:lock|map|svg|snap|min\.js|min\.css|pem|crt|cer|der|pub|asc)$', re.I)
NO_ENTROPY_LINE = re.compile(r'integrity|base64,|\bsha(?:1|256|384|512)-', re.I)
# Long base64 that is public on purpose, and not worth a stop (each one was a false alarm in a real repo): a table of
# characters, the DER start of a public key (EC, Ed25519, X25519, RSA), an ssh public key and a Google client id.
ALPHABET_RUNS = ('ABCDEFGHIJ', 'abcdefghij', '0123456789', 'JIHGFEDCBA', 'jihgfedcba', '9876543210')
SPKI_PREFIXES = ('MFkwEwYHKoZIzj0CAQYIKoZIzj0DAQcDQgAE', 'MHYwEAYHKoZIzj0CAQYFK4EEACIDYgAE', 'MCowBQYDK2VwAyEA', 'MCowBQYDK2VuAyEA')
RSA_SPKI = re.compile(r'MII[A-Za-z0-9+/]{2}jANBgkqhkiG9w0BAQEFAAOC')
CLIENT_ID_END = '.apps.googleusercontent.com'
MCP_WRITES = ('pushfiles', 'createorupdatefile')   # the end of an MCP tool's name, with _ and - taken out and lowercase


def entropy(s):
    counts = {}
    for c in s:
        counts[c] = counts.get(c, 0) + 1
    return -sum(v / len(s) * math.log2(v / len(s)) for v in counts.values())


def plausible(value):
    """A quoted value after password, secret or token that is not a placeholder, a path, a URL or a plain word."""
    low = value.lower()
    if any(w in low for w in PLACEHOLDERS) or value.startswith(('/', './', '../', '~/')) or '://' in value:
        return False
    classes = sum(bool(re.search(p, value)) for p in ('[a-z]', '[A-Z]', '[0-9]'))
    return classes >= 2 and entropy(value) >= 3.0


TEMPLATE_NAMES = ('.env.example', '.env.sample', '.env.template')   # .env files with no values: their contents are scanned, their names are not flagged
TEMPLATE_LINE = re.compile(r'^\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_.\-]*)\s*=(.*)$')   # no lazy group before \s*$: a line of spaces cannot make it slow
SECRET_NAME = re.compile(r'password|passwd|secret|token|key', re.I)
PUBLIC_NAME = re.compile(r'public|publishable', re.I)   # a public key, a publishable key: public on purpose
NOT_A_VALUE = re.compile(r'<[^>]*>|\$\{[^}]*\}|\$\w+|\{\{.*\}\}|x{3,}.*|[\W_]+', re.I)   # <...>, ${VAR}, $VAR, {{ ... }}, xxx, *** and ...


def template_value(value):
    """The value after NAME= in a template, or None when there is none or it is a placeholder. A value that counts holds a
    letter and also a digit or a symbol. A word, a number, a path, a URL, a file name, ${VAR} and <...> do not count."""
    value = re.split(r'(?:^|\s)#', value, 1)[0].strip()   # a comment after the value
    if len(value) > 1 and value[0] == value[-1] and value[0] in '"\'':
        value = value[1:-1].strip()
    low = value.lower()
    if not value or any(w in low for w in PLACEHOLDERS) or NOT_A_VALUE.fullmatch(value):
        return None
    if value.startswith(('/', './', '../', '~/')) or '://' in value or re.fullmatch(r'[\w\-]+\.[A-Za-z]{2,5}', value):
        return None
    return value if re.search(r'[A-Za-z]', value) and re.search(r'[^A-Za-z\-_. ]', value) else None


def secret_name(path):
    base = os.path.basename(path)
    if base in TEMPLATE_NAMES:
        return False
    return base == '.env' or base.startswith('.env.') or base.endswith(('.pem', '.p12')) or base in ('id_rsa', 'id_ed25519')


def ssh_blob(tok):
    """A public key as ssh writes it: base64 of a length, then the key type (ssh-ed25519, ssh-rsa, ecdsa-sha2-...)."""
    try:
        head = base64.b64decode(tok[:32] + '=' * (-len(tok[:32]) % 4))
    except ValueError:
        return False
    return b'ssh-' in head or b'ecdsa-sha2-' in head


def public_blob(tok, after):
    """True for long base64 that is public on purpose: a table of characters, a public key, a Google client id."""
    return (any(run in tok for run in ALPHABET_RUNS) or tok.startswith(SPKI_PREFIXES) or bool(RSA_SPKI.match(tok))
            or (tok.startswith('AAAA') and ssh_blob(tok)) or after.startswith(CLIENT_ID_END))


def scan_line(path, text, flags):
    """(what it is, the value) of the first secret in one added line, or None. flags['key'] is True inside a private key
    block, and flags['pem'] inside any other PEM block (a public key, a certificate): their body lines are not scanned."""
    text = text[:MAX_LINE]
    if flags.get('key'):
        if END_KEY.search(text):
            flags['key'] = False
        return None
    if flags.get('pem'):
        if PEM_END.search(text):
            flags['pem'] = False
        return None
    if TOKEN_HINT.search(text):
        for what, rx in TOKENS:
            m = rx.search(text)
            if m:
                flags['key'] = what == 'private key block' and not END_KEY.search(text, m.end())   # one-line PEM: no body follows
                return what, m.group(0)
        m = PEM_BEGIN.search(text)
        if m and not PEM_END.search(text, m.end()):
            flags['pem'] = True
            return None
    if GENERIC_HINT.search(text):
        for m in GENERIC.finditer(text):
            if plausible(m.group(1)):
                return 'password or secret in an assignment', m.group(1)
    if os.path.basename(path) in TEMPLATE_NAMES:   # a template holds no value: a value after a secret-like name is a leak
        m = TEMPLATE_LINE.match(text)
        if m and SECRET_NAME.search(m.group(1)) and not PUBLIC_NAME.search(m.group(1)):
            value = template_value(m.group(2))
            if value:
                return 'password or secret in an assignment', value[:len(value) // 3]   # a short value shows a third at most
    if len(text) >= MIN_LENGTH and not NO_ENTROPY_FILE.search(path) and not NO_ENTROPY_LINE.search(text):
        for m in HIGH.finditer(text):
            tok = m.group(0)
            if re.search(r'[0-9]', tok) and re.search(r'[A-Za-z]', tok) and not re.fullmatch(r'[0-9a-fA-F]+', tok) \
                    and entropy(tok) >= MIN_ENTROPY and not public_blob(tok, text[m.end():m.end() + len(CLIENT_ID_END)]):
                return 'high-entropy string', tok
    return None


def mask(value):
    return value[:4] + '***'


# ---- the commits of a push ----

class Scan:
    """What one run found: hits as (path, line or None, what, masked value, who found it), and whether a limit stopped it."""

    def __init__(self):
        self.hits, self.keys, self.seen, self.read, self.capped = [], set(), set(), 0, False   # seen: commits already scanned

    def add(self, path, line, what, value, who='own'):
        if (path, line) not in self.keys:
            self.keys.add((path, line))
            self.hits.append((path, line, what, mask(value) if value else '', who))

    def room(self):
        if left() <= 0 or self.read > MAX_BYTES:
            self.capped = True
        return not self.capped


HUNK = re.compile(r'^@@ -\d+(?:,(\d+))? \+(\d+)(?:,(\d+))? @@')


def scan_diff(sc, folder, revs):
    """Scans the lines that the commits in `revs` add: `git log -p -U0`, parsed with the hunk headers."""
    cmd = ['git', '-C', folder, '-c', 'core.quotepath=off', 'log', '-p', '-U0', '--no-color', '--no-ext-diff', '--no-textconv',
           '--src-prefix=a/', '--dst-prefix=b/', '--format=commit %H'] + revs
    try:
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    except OSError as e:
        sc.capped = True   # git did not run: nothing was read
        return log('error  git log: %s' % e)

    def time_up():   # a git that hangs cannot hold the hook past its budget; what it had not sent is not read
        sc.capped = True
        try:
            proc.kill()
        except OSError:
            pass
    timer = threading.Timer(max(0.1, left()), time_up)
    timer.start()
    path, line_no, old_left, new_left, flags, skip, cont = '', 0, 0, 0, {}, False, False
    try:
        while sc.room():
            chunk = proc.stdout.readline(1 << 16)
            if not chunk:
                break
            sc.read += len(chunk)
            text = chunk.decode('utf-8', 'replace')
            if cont:   # the rest of a very long line that was read in pieces: its first 64 KiB were scanned already
                cont = not text.endswith('\n')
                continue
            cont = not text.endswith('\n')
            text = text.rstrip('\n')
            if old_left > 0 or new_left > 0:   # inside a hunk
                if text.startswith('+'):
                    new_left -= 1
                    line_no += 1
                    if not skip and path:
                        hit = scan_line(path, text[1:], flags)
                        if hit:
                            sc.add(path, line_no, hit[0], hit[1])
                    continue
                if text.startswith('-'):
                    old_left -= 1
                    continue
                if text.startswith('\\'):
                    continue
                old_left = new_left = 0
            if text.startswith('commit '):
                sha = text[7:].strip()
                skip = sha in sc.seen   # a commit that two refs of one push share is scanned once
                sc.seen.add(sha)
                path, flags = '', {}
            elif text.startswith('diff --git '):
                path, flags = '', {}
            elif text.startswith('+++ '):
                name = text[4:].rstrip('\t')
                if name.startswith('"') and name.endswith('"') and len(name) > 1:
                    name = name[1:-1]
                path = name[2:] if name.startswith('b/') else ''
            else:
                m = HUNK.match(text)
                if m:
                    old_left = int(m.group(1)) if m.group(1) is not None else 1
                    new_left = int(m.group(3)) if m.group(3) is not None else 1
                    line_no = int(m.group(2)) - 1
                    flags = {}
    finally:
        timer.cancel()
        try:
            proc.kill()
        except OSError:
            pass
        proc.stdout.close()
        proc.wait()


def scan_names(sc, folder, revs):
    """The names of the files the commits add or change (a deleted file is not scanned)."""
    cmd = ['git', '-C', folder, 'log', '--no-color', '--format=', '--name-only', '--diff-filter=ACMRT', '-z'] + revs
    try:
        r = subprocess.run(cmd, capture_output=True, timeout=max(0.5, left()))
    except (OSError, subprocess.SubprocessError) as e:
        sc.capped = True   # the names were not read, a timeout included
        return log('error  git log --name-only: %s' % type(e).__name__)
    for name in r.stdout.decode('utf-8', 'replace').split('\0'):
        name = name.strip('\n')
        if name and secret_name(name):
            sc.add(name, None, 'file name that often holds a secret', os.path.basename(name), 'name')


def scan_gitleaks(sc, folder, revs):
    """Runs gitleaks on the same range, when it is on PATH, and merges its hits. Every failure is logged and ignored."""
    exe = shutil.which('gitleaks')
    if not exe or left() < 1.5:
        return
    fd, report = tempfile.mkstemp(prefix='secret-scan-', suffix='.json')
    os.close(fd)
    try:
        r = subprocess.run([exe, 'detect', '--source', folder, '--log-opts', ' '.join(revs), '--report-format', 'json',
                            '--report-path', report, '--no-banner', '--exit-code', '0'],
                           capture_output=True, timeout=max(1.0, left() - 0.5))
        if r.returncode != 0:
            return log('error  gitleaks exited with %d' % r.returncode)
        try:
            found = json.load(open(report))
        except (OSError, ValueError):
            return log('error  gitleaks wrote no report that can be read')
        for h in found if isinstance(found, list) else []:
            if isinstance(h, dict) and isinstance(h.get('File'), str) and isinstance(h.get('Secret'), str):
                sc.add(h['File'], h.get('StartLine') if isinstance(h.get('StartLine'), int) else None,
                       h.get('Description') or h.get('RuleID') or 'gitleaks rule', h['Secret'], 'gitleaks')
    except (OSError, subprocess.SubprocessError) as e:
        log('error  gitleaks: %s' % type(e).__name__)
    finally:
        try:
            os.remove(report)
        except OSError:
            pass


def scan_plans(plans):
    sc = Scan()
    for plan in plans:
        for ref in plan['refs']:
            if ref['delete'] or not ref['head']:
                continue
            if not sc.room():
                break
            revs = [ref['head'], '--not', ref['tracking'] or '--remotes', '--']
            scan_diff(sc, plan['repo'], revs)
            scan_names(sc, plan['repo'], revs)
            scan_gitleaks(sc, plan['repo'], revs[:-1])
    sc.room()   # a limit that the last ref reached counts too: no loop checks it after the last read
    return sc


def scan_files(files):
    """The files of an MCP call that writes to GitHub: (path, content) pairs."""
    sc = Scan()
    for path, content in files:
        if secret_name(path):
            sc.add(path, None, 'file name that often holds a secret', os.path.basename(path), 'name')
        flags = {}
        for n, text in enumerate(content.splitlines(), 1):
            sc.read += len(text) + 1
            if not sc.room():
                break
            hit = scan_line(path, text, flags)
            if hit:
                sc.add(path, n, hit[0], hit[1])
    return sc


# ---- the answer ----

def clean(text, limit):
    """Text from the repo (a file name, a gitleaks rule's words) as one line of at most `limit` characters: the message
    goes to the model, so a file name must not add lines or length to it."""
    text = re.sub(r'[\x00-\x1f\x7f-\x9f]', '?', str(text))
    return text if len(text) <= limit else text[:limit - 3] + '...'


def describe(hit):
    path, line, what, masked, who = hit
    path, what, masked = clean(path or '(no file name)', 200), clean(what, 80), clean(masked, 12)
    where = '%s:%s' % (path, line) if line else path
    if who == 'name':
        return '%s: %s (%s)' % (where, what, masked)
    return '%s: %s (%s%s)' % (where, what, masked, ', found by gitleaks' if who == 'gitleaks' else '')


def denial(sc, what):
    if not sc.hits:   # the scan reached its size or time limit and found nothing in what it read
        return ('Secret scan: the scan of what %s stopped at its size or time limit, so it did not read all of it. It found no '
                'secret in the part that it read. It cannot say that the rest is clean, so it was stopped. Nothing was sent.\n'
                'Tell the person that the scan could not read all of it. If they accept that, they type `approve push` in this '
                'session, and the same call then goes through once within 10 minutes. The approval holds for this commit (or '
                'this content) only.' % what)
    lines = ['Secret scan: %s what looks like a secret, so it was stopped. Nothing was sent.' % what]
    lines += ['- ' + describe(h) for h in sc.hits[:SHOWN]]
    if len(sc.hits) > SHOWN:
        lines.append('and %d more not shown.' % (len(sc.hits) - SHOWN))
    if sc.capped:
        lines.append('The scan stopped at its size or time limit: later changes were not scanned.')
    lines.append('Tell the person what it found. If these are false alarms, they type `approve push` in this session, and the '
                 'same call then goes through once within 10 minutes. The approval holds for this commit (or this content) only.')
    return '\n'.join(lines)


def deny(data, sc, what, key, label):
    sid = data.get('session_id', '')
    with state() as s:
        prune(s)
        s.setdefault('secret_denied', {})[sid] = {'key': key, 'at': now(), 'label': label}
    if sc.hits:
        log('deny   %s %s %d hit(s): %s' % (sid[:8], what, len(sc.hits), ', '.join(
            '%s:%s' % (h[0], h[1]) if h[1] else h[0] for h in sc.hits[:5])))
    else:
        log('deny   %s %s: the scan stopped at its size or time limit, no hit in what it read' % (sid[:8], what))
    print(json.dumps({'hookSpecificOutput': {'hookEventName': 'PreToolUse', 'permissionDecision': 'deny',
                                             'permissionDecisionReason': denial(sc, what)}}))


def prune(s):
    t = now()
    for name, keep in (('secret_denied', KEEP), ('secret_approved', APPROVAL_SECONDS)):
        m = s.get(name)
        if not isinstance(m, dict):
            s.pop(name, None)
            continue
        for sid in list(m):
            at = m[sid].get('at') if isinstance(m[sid], dict) else None
            if not isinstance(at, (int, float)) or t - at > keep:
                del m[sid]
        if not m:
            del s[name]


def used(sid, key):
    """True, once, when the session has a fresh approval for exactly this repo and these commits (or this content)."""
    with state() as s:
        prune(s)
        rec = (s.get('secret_approved') or {}).get(sid)
        if not rec or rec.get('key') != key or not 0 <= now() - rec['at'] <= APPROVAL_SECONDS:
            return False
        del s['secret_approved'][sid]
        if not s['secret_approved']:
            del s['secret_approved']
    log('use    %s one approval used for %s' % (sid[:8], rec.get('label', '')))
    return True


# ---- the pushes in a Bash command ----

UNKNOWN = '<unknown folder>'   # a folder that the command line does not tell: cd "$X", cd -, git -C "$X"
GLOB = '*?['
GIT_VALUE = {'-C', '-c', '--git-dir', '--work-tree', '--namespace', '--exec-path'}   # git options with a value in the next word
PUSH_VALUE = {'-o', '--push-option', '--receive-pack', '--exec', '--repo'}          # the same, after `push`
WRAPPERS = {'npx', 'bunx', 'pnpx'}
XARGS_VALUE = {'-E', '-I', '-J', '-L', '-n', '-P', '-R', '-S', '-s', '-a', '-d',   # xargs options that take a value in the next word
               '--arg-file', '--delimiter', '--max-args', '--max-chars', '--max-procs', '--process-slot-var'}
GIT_BUILTINS = frozenset((   # git ignores an alias that has the name of one of its commands, so these are never looked up
    'add am annotate apply archive bisect blame branch bundle cat-file check-attr check-ignore checkout cherry cherry-pick clean '
    'clone commit commit-tree config count-objects describe diff diff-files diff-index diff-tree difftool fetch filter-branch '
    'for-each-ref format-patch fsck gc gitk grep hash-object help init log ls-files ls-remote ls-tree maintenance merge '
    'merge-base mergetool mv name-rev notes pack-objects prune pull push range-diff read-tree rebase reflog remote repack '
    'replace request-pull reset restore rev-list rev-parse revert rm send-email shortlog show show-branch show-ref '
    'sparse-checkout stash status submodule switch symbolic-ref tag update-index update-ref var verify-commit verify-tag '
    'version whatchanged worktree write-tree').split())
CD_PROGS = ('cd', 'pushd', 'popd')
DECLARE = ('export', 'declare', 'local', 'readonly', 'typeset')
ASSIGN_RE = re.compile(r'^([A-Za-z_]\w*)\+?=(.*)$', re.S)
VAR_RE = re.compile(r'\$\{(\w+)\}|\$(\w+)')
SC = None   # shell_commands.py, loaded at the first Bash call that may push


def load_commands():
    """shell_commands.py, next to this file. If it cannot be loaded, the error goes up to main(), which denies a push:
    a push that cannot be read does not go through."""
    global SC
    if SC is None:
        spec = importlib.util.spec_from_file_location('shell_commands', os.path.join(HERE, 'shell_commands.py'))
        m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)
        SC = m
    return SC


def raw_words(part):
    try:
        return shlex.split(part)
    except ValueError:
        return part.split()


def words_of(part):
    try:
        return SC.shsplit(SC.strip_prefix(part))
    except ValueError:
        return SC.strip_prefix(part).split()


def dir_unknown(p):
    """True for a folder name that the command line does not tell: a variable or a substitution that the line did not set,
    a glob, `-` (the last folder) or `~user`."""
    return (p == UNKNOWN or p == '-' or any(c in p for c in '$`' + GLOB)
            or (p.startswith('~') and p != '~' and not p.startswith('~/')))


def join_dir(base, rel):
    """The folder that `rel` names for a command that runs in `base`. UNKNOWN when either one cannot be told. A base of
    None says `rel` is meant to be joined later, so a relative `rel` stays as it is."""
    if dir_unknown(rel):
        return UNKNOWN
    rel = os.path.expanduser(rel)
    if os.path.isabs(rel) or base is None:
        return rel
    return UNKNOWN if dir_unknown(base) else os.path.join(base, rel)


def subst(word, env):
    """The word with the variables that the command line set (`x=git; $x push`) and $HOME put in. A variable that is
    not known stays as it is."""
    def one(m):
        value = env.get(m.group(1) or m.group(2))
        return m.group(0) if value is None else value
    if word.startswith('~+') and env.get('PWD'):   # ~+ is the folder the command runs in
        word = env['PWD'] + word[2:]
    return VAR_RE.sub(one, word) if '$' in word else word


def assignments(raw):
    """[(name, value)] when the command is only assignments (`x=git`, `export A=1 B=2`), else None."""
    toks = raw
    if toks and toks[0] in DECLARE:
        toks = [t for t in toks[1:] if not t.startswith('-')]
    found = [ASSIGN_RE.match(t) for t in toks]
    return [m.groups() for m in found] if toks and all(found) else None


def prefix_env(raw):
    """The NAME=value words in front of the command (`GIT_DIR=x git push`, `env GIT_DIR=x git push`) as a dict."""
    out = {}
    for t in raw:
        m = ASSIGN_RE.match(t)
        if m:
            out[m.group(1)] = m.group(2)
        elif t not in ('env', 'command', 'nohup', 'time', 'exec', 'sudo') and not t.startswith('-'):
            break
    return out


def change_dir(prog, words, here, stack):
    """The folder after `cd`, `pushd` or `popd`. pushd and popd keep a stack."""
    args = [w for w in words[1:] if not re.match(r'^\d*[<>&]', w)]
    if prog == 'popd':
        return stack.pop() if stack else here
    if prog == 'pushd':
        if '-n' in args:
            return here   # only the stack changes
        arg = next((a for a in args if a == '-' or not a.startswith('-')), None)
        if arg is None or re.match(r'^[+-]\d+$', arg):
            return UNKNOWN   # a swap or a rotation of the stack
        stack.append(here)
        return join_dir(here, arg)
    arg = next((a for a in args if a == '-' or not a.startswith('-')), None)
    return os.path.expanduser('~') if arg is None else join_dir(here, arg)


def walk(cmd, cwd):
    """(words, folder, GIT_DIR) for each command in a Bash command line. words are the words of the command with its
    prefixes taken off and the variables that the line set put in; folder is where it runs (a `cd`, `pushd` or `popd`
    before it is followed; UNKNOWN when the line does not tell); GIT_DIR is the one that the command or the line sets."""
    here = cwd or os.getcwd()
    stack, env = [], {'HOME': os.path.expanduser('~')}
    for part in SC.commands(cmd, log):
        if dir_unknown(here):   # $PWD and ~+ are the folder the command runs in, when the line tells it
            env.pop('PWD', None)
        else:
            env['PWD'] = here
        raw = raw_words(part)
        found = assignments(raw)
        if found:
            for name, value in found:
                value = subst(value, env)
                env[name] = None if any(c in value for c in '$`' + GLOB) else value
            continue
        own = prefix_env(raw)
        words = [subst(w, env) for w in raw_words(SC.strip_prefix(part))]
        if not words:
            continue
        prog = os.path.basename(words[0])
        if prog in CD_PROGS:
            here = change_dir(prog, words, here, stack)
            continue
        yield words, here, subst(own['GIT_DIR'], env) if own.get('GIT_DIR') else env.get('GIT_DIR')


def unwrap(words):
    """(the words of the command a wrapper runs, True when xargs hands that command more words from its input). The
    wrappers: npx x, bunx x, bundle exec x, pnpm dlx|exec x, yarn dlx|exec x, xargs [options] x."""
    fed = False
    for _ in range(3):
        if not words:
            break
        w0 = os.path.basename(words[0])
        rest = words[1:]
        if w0 == 'xargs':
            while rest and rest[0].startswith('-') and rest[0] != '--':
                rest = rest[2:] if rest[0] in XARGS_VALUE else rest[1:]
            words, fed = (rest[1:] if rest[:1] == ['--'] else rest), True
            continue
        if w0 in WRAPPERS or (w0 in ('pnpm', 'yarn') and rest[:1] in (['dlx'], ['exec'])) or (w0 == 'bundle' and rest[:1] == ['exec']):
            if w0 not in WRAPPERS:
                rest = rest[1:]
            while rest and rest[0].startswith('-'):
                rest = rest[1:]
            words = rest
            continue
        break
    return words, fed


def git_split(words, folder=None, aliases=None, depth=0, gitdir=None):
    """(folder given with -C or None, subcommand, the words after it) for a git command line. A subcommand that is an
    alias gives the command it stands for. The aliases come from `-c alias.x=...` in the line, from `aliases` (set earlier
    in the same Bash command line, see line_aliases) and, for a name that is no git command, from git's config in `folder`
    (with no folder, git's config is not read). A shell alias that runs git (`!git push ...`) gives that git command. The
    folder is the one git works in: `-C` folders added up, and when `--git-dir` (or GIT_DIR, the `gitdir` argument) names the
    repo, that repo's folder. `--work-tree` does not change the repo, so it is skipped."""
    i, cwd, known, gd = 1, None, dict(aliases or {}), gitdir
    while i < len(words):
        w = words[i]
        if w in GIT_VALUE and i + 1 < len(words):
            if w == '-C':
                cwd = join_dir(cwd, words[i + 1])
            elif w == '--git-dir':
                gd = words[i + 1]
            elif w == '-c':
                name, eq, value = words[i + 1].partition('=')
                if eq and name.lower().startswith('alias.'):
                    known[name[6:].lower()] = value
            i += 2
        elif w.startswith('--git-dir='):
            gd, i = w[len('--git-dir='):], i + 1
        elif w.startswith('-'):
            i += 1
        else:
            if gd:   # the repo is the one git-dir names: its work tree's folder, or the folder of a bare repo
                base = join_dir(cwd, gd)
                cwd = base if base == UNKNOWN else (os.path.dirname(base) or '.') if os.path.basename(base.rstrip('/')) == '.git' else base
            return follow_alias(cwd, w, words[i + 1:], known, folder, depth)
    return cwd, '', []


def follow_alias(cwd, sub, args, known, folder, depth):
    """git_split's last step: (cwd, subcommand, args) after the aliases that `sub` stands for, up to 5 in a row."""
    for _ in range(5):
        if not sub or sub.lower() in GIT_BUILTINS:
            break
        value = known.get(sub.lower())
        if value is None and folder is not None and not dir_unknown(folder) and not dir_unknown(cwd or ''):
            value = git_out(join_dir(folder, cwd) if cwd else folder, 'config', '--get', 'alias.' + sub)
        if not value:
            break
        if value.startswith('!'):   # a shell alias: its command, with the words after it
            nested = words_of(value[1:]) + args
            if depth < 3 and nested and os.path.basename(nested[0]) == 'git':
                ncwd, sub, args = git_split(nested, folder, known, depth + 1)
                return (join_dir(cwd, ncwd) if cwd and ncwd else ncwd or cwd), sub, args
            return cwd, '', []
        words = raw_words(value)
        if not words:
            break
        sub, args = words[0], words[1:] + args
    return cwd, sub, args


def line_aliases(cmd, cwd):
    """{name: value} for each `git config [options] alias.<name> <value>` in a Bash command line. The line runs it before
    the commands after it, so a later `git <name>` is that alias, though git's config does not hold it yet."""
    out = {}
    if 'alias.' not in cmd.lower():
        return out
    for words, _, _ in walk(cmd, cwd):
        words, _ = unwrap(words)
        if not words or os.path.basename(words[0]) != 'git':
            continue
        _, sub, args = git_split(words)
        if sub != 'config':
            continue
        pos, i = [], 0
        while i < len(args):
            if args[i] in ('-f', '--file', '--blob') and i + 1 < len(args):
                i += 2
            elif args[i].startswith('-'):
                i += 1
            else:
                pos.append(args[i])
                i += 1
        if pos[:1] == ['set']:   # `git config set alias.x push`
            pos = pos[1:]
        if len(pos) >= 2 and pos[0].lower().startswith('alias.'):
            out[pos[0][6:].lower()] = pos[1]
    return out


def command_pushes(cmd, cwd):
    """(folder, the words after `push`) for each `git push` in a Bash command line. An alias for push is followed; a push
    that xargs hands words to is read as `--all`, as its input can name any branch."""
    load_commands()
    cmd = cmd.replace('>|', '>')   # shell_commands.py cuts the line at |, so `> file` and `>| file` must read the same
    aliases, out = line_aliases(cmd, cwd), []
    for words, here, gitdir in walk(cmd, cwd):
        inner, fed = unwrap(words)
        if not inner:
            continue
        if inner != words:   # a wrapper was looked through: its command may start with a prefix again (xargs sudo git push)
            inner = raw_words(SC.strip_prefix(shlex.join(inner))) or inner
        if os.path.basename(inner[0]) != 'git':
            continue
        gcwd, sub, args = git_split(inner, here, aliases, 0, gitdir)
        if sub == 'push':
            folder = join_dir(here, gcwd) if gcwd else here
            out.append((cwd or os.getcwd() if folder == UNKNOWN else folder, args + ['--all'] if fed else args))
    return out


def dry_run(words, short=False, values=()):
    """True when the last of --dry-run and --no-dry-run in the words says a dry run (`--dry-run=false`, `=0`, `=no`, `=off`
    and `=none` say it is not one). With short, `-n` is --dry-run too, alone or in a group such as `-fn` (a group stops at
    `o`, which takes a value). The value of an option in `values` is not an option."""
    dry, skip = False, False
    for w in words:
        if skip:
            skip = False
        elif w in values:
            skip = True
        elif w == '--dry-run':
            dry = True
        elif w == '--no-dry-run':
            dry = False
        elif w.startswith('--dry-run='):
            dry = w.split('=', 1)[1].lower() not in ('false', '0', 'no', 'off', 'none')
        elif short and re.match(r'^-[A-Za-z]+$', w):
            for ch in w[1:]:
                if ch == 'o':
                    break
                if ch == 'n':
                    dry = True
    return dry


def has_flag(words, flags):
    return any(w == f or w.startswith(f + '=') for w in words for f in flags)


def push_args(args):
    """(remote or None, the refspec words) of the words after `git push`."""
    pos, i, repo = [], 0, None
    while i < len(args):
        w = args[i]
        if w in PUSH_VALUE and i + 1 < len(args):
            if w == '--repo':
                repo = args[i + 1]
            i += 2
        elif w.startswith('--repo='):
            repo = w[7:]
            i += 1
        elif w.startswith('-') and w != '-':
            i += 1
        else:
            pos.append(w)
            i += 1
    if repo is None and pos:
        repo, pos = pos[0], pos[1:]
    return repo, pos


def git_out(cwd, *args):
    """Standard output of `git -C cwd <args>` with the end trimmed, or None when git fails."""
    try:
        r = subprocess.run(['git', '-C', cwd or os.getcwd()] + list(args), capture_output=True, text=True, timeout=5)
    except (OSError, subprocess.SubprocessError):
        return None
    return r.stdout.strip() if r.returncode == 0 else None


def commit_of(folder, name):
    """The commit that a ref or rev name points at in the repo of folder, or ''."""
    return git_out(folder, 'rev-parse', '--verify', '-q', name + '^{commit}') or ''


def push_plan(args, cwd):
    """What the `git push` with these words after `push` sends, read from the repo in cwd: {'repo': the repo's folder (or
    cwd when it is no repo), 'refs': [ref, ...]}. A ref: {'dst': its name on the remote, 'head': the commit it sends or '',
    'tracking': the remote-tracking ref or '', 'delete': bool}. A --dry-run, and a folder that is no repo, send nothing."""
    folder = cwd or os.getcwd()
    top = git_out(folder, 'rev-parse', '--show-toplevel')
    plan = {'repo': os.path.realpath(top) if top else folder, 'refs': []}
    if not top or dry_run(args, True, PUSH_VALUE):
        return plan
    remote, pos = push_args(args)
    known = []

    def branch():   # the branch checked out, read once, and only when the push needs it
        if not known:
            known.append(git_out(folder, 'symbolic-ref', '--short', '-q', 'HEAD') or '')
        return known[0]
    remote = remote or (git_out(folder, 'config', 'branch.%s.remote' % branch()) if branch() else None) or 'origin'
    every, tags, delete = has_flag(args, ('--all', '--mirror')), has_flag(args, ('--tags', '--mirror')), has_flag(args, ('--delete', '-d'))
    want = []   # (local name, name on the remote, is a delete)
    if every:
        want += [(b, b, False) for b in (git_out(folder, 'for-each-ref', '--format=%(refname:short)', 'refs/heads') or '').splitlines()]
    if tags:
        want += [('refs/tags/' + t, t, False) for t in (git_out(folder, 'for-each-ref', '--format=%(refname:short)', 'refs/tags') or '').splitlines()]
    for ref in pos:
        src, colon, dst = ref.lstrip('+').partition(':')
        if delete or (colon and not src):
            want.append(('', dst or src, True))
            continue
        dst = dst or src
        dst = dst[len('refs/heads/'):] if dst.startswith('refs/heads/') else dst
        want.append((src, branch() if dst == 'HEAD' else dst, False))
    if not pos and not every and not has_flag(args, ('--tags',)) and branch():
        want.append((branch(), branch(), False))
    seen = set()
    for local, dst, is_delete in want:
        if not dst or (local, dst) in seen:
            continue
        seen.add((local, dst))
        head = '' if is_delete else commit_of(folder, local)
        tracking = 'refs/remotes/%s/%s' % (remote, dst)
        if not head or not commit_of(folder, tracking):
            tracking = ''
        plan['refs'].append({'dst': dst, 'head': head, 'tracking': tracking, 'delete': is_delete})
    return plan


# ---- the hook ----

def iter_files(obj, depth=0):
    """(path, content) for each dict with a text `content`, anywhere in an MCP tool's input."""
    if depth > 6:
        return
    if isinstance(obj, dict):
        if isinstance(obj.get('content'), str):
            yield (obj['path'] if isinstance(obj.get('path'), str) else ''), obj['content']
        for v in obj.values():
            if isinstance(v, (dict, list)):
                for item in iter_files(v, depth + 1):
                    yield item
    elif isinstance(obj, list):
        for v in obj:
            for item in iter_files(v, depth + 1):
                yield item


def writes_files(tool):
    name = re.sub(r'[_\-]', '', tool.split('__')[-1]).lower()
    return tool.startswith('mcp__') and any(w in name for w in MCP_WRITES)


def on_tool(data):
    sid, tool = data.get('session_id', ''), data.get('tool_name') or ''
    ti = data.get('tool_input')
    ti = ti if isinstance(ti, dict) else {}
    if tool == 'Bash':
        cmd = ti.get('command')
        if not isinstance(cmd, str) or ('push' not in cmd and 'git' not in cmd):   # `git` too: an alias can stand for push
            return
        plans = [push_plan(args, folder) for folder, args in command_pushes(cmd, data.get('cwd'))]
        plans = [p for p in plans if any(r['head'] and not r['delete'] for r in p['refs'])]
        if not plans:
            return
        pairs = sorted(set((p['repo'], r['head']) for p in plans for r in p['refs'] if r['head'] and not r['delete']))
        key, label, what = digest(pairs), 'the push of ' + ', '.join(sorted(set(h[:7] for _, h in pairs))), 'this push sends'
        if used(sid, key):
            return
        sc = scan_plans(plans)
    elif writes_files(tool):
        files = list(iter_files(ti))
        if not files:
            return
        key = digest(['mcp', ti.get('owner'), ti.get('repo'), ti.get('branch'),
                      [(p, hashlib.sha1(c.encode('utf-8', 'replace')).hexdigest()) for p, c in files]])
        label, what = 'the GitHub file write', 'this call writes to GitHub'
        if used(sid, key):
            return
        sc = scan_files(files)
    else:
        return
    if sc.capped:
        log('capped  %s: %d bytes read, %.1f s of %.1f s used%s' % (sid[:8], sc.read, time.time() - T_START, BUDGET,
                                                                  '' if sc.hits else ', no hit in what was read'))
    if sc.hits or sc.capped:   # a scan that stopped at its limit cannot say that the rest is clean: it denies too
        deny(data, sc, what, key, label)


def folder_key(cwd):
    """(key, label) of HEAD in the repo of a folder, as a push of that commit would give them, or (None, None)."""
    top, head = git_out(cwd, 'rev-parse', '--show-toplevel'), commit_of(cwd, 'HEAD')
    if not top or not head:
        return None, None
    return digest([(os.path.realpath(top), head)]), 'the push of ' + head[:7]


def on_prompt(data):
    text = data.get('prompt')
    if not isinstance(text, str) or text.strip().lower().split() != ['approve', 'push']:
        return
    sid = data.get('session_id', '')
    with state() as s:
        prune(s)
        den = (s.get('secret_denied') or {}).get(sid)
    key, label = (den['key'], den.get('label', '')) if den else folder_key(data.get('cwd') or os.getcwd())
    if not key:
        note = ('No approval recorded: the secret scan has not stopped a push in this session, and this folder has no commit '
                'to approve. Push first; if the scan stops it, type `approve push` again.')
        log('note   %s approve push: nothing to approve' % sid[:8])
    else:
        with state() as s:
            prune(s)
            s.setdefault('secret_approved', {})[sid] = {'key': key, 'at': now(), 'label': label}
        note = ('Approved: the secret scan lets %s through once, in the next 10 minutes. It holds for this one only.' % label)
        log('approve %s %s' % (sid[:8], label))
    print(json.dumps({'hookSpecificOutput': {'hookEventName': 'UserPromptSubmit', 'additionalContext': note}}))


def push_call(data):
    """True for a call that may send content to GitHub: a Bash command with `push` in it, or an MCP file write."""
    tool, ti = data.get('tool_name'), data.get('tool_input')
    if not isinstance(tool, str) or not isinstance(ti, dict):
        return False
    if tool == 'Bash':
        return isinstance(ti.get('command'), str) and 'push' in ti['command']
    return writes_files(tool)


def fail_closed(data, error):
    """An error while the scan ran: a push that was not scanned does not go through. The call is denied with a short reason
    (the error's type, never its text), and `approve push` lets the same call through once, as it does for a scan that
    stopped at its limit. The key is the call itself, because the error may come before the commits are known."""
    if not push_call(data):
        return
    sid = data.get('session_id')
    sid = sid if isinstance(sid, str) else ''
    what = 'this push sends' if data.get('tool_name') == 'Bash' else 'this call writes to GitHub'
    kind = type(error).__name__
    try:
        key = digest(['error', data.get('tool_name'), data.get('cwd'), data.get('tool_input')])
        if used(sid, key):   # the person approved this call after an error: it goes through once
            return
        with state() as s:
            prune(s)
            s.setdefault('secret_denied', {})[sid] = {'key': key, 'at': now(), 'label': 'the call that could not be scanned'}
    except Exception as e:   # the state file cannot be used: the call is denied all the same
        log('error  %s: %s' % (type(e).__name__, e))
    log('deny   %s %s: an error stopped the scan (%s)' % (sid[:8], what, kind))
    reason = ('Secret scan: an error (%s) stopped the scan of what %s, so it cannot say that this is clean. It was stopped. '
              'Nothing was sent.\nTell the person that the scan could not run. If they accept that, they type `approve push` in '
              'this session, and the same call then goes through once within 10 minutes. The approval holds for this call only.'
              % (kind, what))
    print(json.dumps({'hookSpecificOutput': {'hookEventName': 'PreToolUse', 'permissionDecision': 'deny',
                                             'permissionDecisionReason': reason}}))


def main():
    try:
        data = json.load(sys.stdin)
    except ValueError:
        return log('error  input is not JSON, let through')
    if not isinstance(data, dict):
        return log('error  input is not an object, let through')
    event = data.get('hook_event_name')
    try:
        if event == 'PreToolUse':
            on_tool(data)
        elif event == 'UserPromptSubmit':
            on_prompt(data)
    except Exception as e:   # an error in the scan of a push stops the push (fail_closed); any other error lets the call through
        log('error  %s: %s' % (type(e).__name__, e))
        if event == 'PreToolUse':
            fail_closed(data, e)


if __name__ == '__main__':
    main()

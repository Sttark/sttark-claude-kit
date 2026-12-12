#!/usr/bin/python3
"""Git pre-push hook: the secret scan. install-hooks.py links it as pre-push in the Kit's git-hooks folder and points
git's global core.hooksPath there, so it runs before every push from this Mac: Claude, its agents, a script or Terminal.
A repo that sets its own core.hooksPath (husky, for example) is not covered.

It reads the refs git gives on stdin (`<local ref> <local sha> <remote ref> <remote sha>`) and skips a delete. Each ref
sends <remote sha>..<local sha>; a new branch, or a remote sha this repo does not have, sends the commits that no
remote-tracking ref has (`--not --remotes`). Each commit is read once, so a key that a later commit of the same push
takes out again is still found. It scans the lines they add (`git diff-tree -p -U0`) and the names of the files they add
or change. A line that holds `secret-scan: allow` passes; a flagged file name passes when the file has such a line in
a pushed commit that adds or changes it (the marker may be from an earlier push; it does not let an added line pass).

A hit prints the commit, file, line, what it is and the value masked (its first 4 characters), and exits 1: nothing is
sent. With no hit it runs the repo's own pre-push hook (<git common dir>/hooks/pre-push, when it can run) with the same
arguments and input, and exits with its code. A ref line it cannot read is skipped. An error while it scans stops the
push (fail closed, as the Claude hook before it did); `git push --no-verify` skips the scan and the repo's hook. No model,
no network. A stop or an error is logged (lines start `secret`), never with a value. Runs on macOS's own Python 3.9.
"""
import base64, math, os, re, subprocess, sys, tempfile, time

ALLOW = 'secret-scan: allow'


def _kit_log():
    """The Kit's log (kitplatform.kit_log(): macOS or Linux). This hook runs from a link in git-hooks, so it finds
    kitplatform.py next to its real file; when that fails the push still goes on, with the log of this platform."""
    try:
        import importlib.util
        spec = importlib.util.spec_from_file_location(
            'kitplatform', os.path.join(os.path.dirname(os.path.realpath(__file__)), 'kitplatform.py'))
        kp = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(kp)
        return kp.kit_log()
    except Exception:
        if os.environ.get('STTARK_KIT_LOG'):
            return os.environ['STTARK_KIT_LOG']
        if sys.platform == 'darwin':
            return os.path.expanduser('~/Library/Logs/sttark-claude-kit.log')  # macOS
        return os.path.join(os.environ.get('XDG_STATE_HOME') or os.path.expanduser('~/.local/state'),
                            'sttark-claude-kit', 'kit.log')


LOG = _kit_log()
SHOWN = 10          # hits the message lists; the rest are counted
MAX_LINE = 20000    # characters of one added line that are scanned
MIN_ENTROPY = 4.5   # bits per character of a high-entropy string
MIN_LENGTH = 40     # characters of a high-entropy string

TOKENS = [   # (what it is, pattern); the first that matches a line names it
    ('GitHub token', re.compile(r'\b(?:gh[pousr]_[A-Za-z0-9]{36,}|github_pat_[A-Za-z0-9_]{22,})')),
    ('AWS access key', re.compile(r'\b(?:AKIA|ASIA)[A-Z0-9]{16}\b')),
    ('Slack token', re.compile(r'\b(?:xox[abposr]-[A-Za-z0-9-]{10,}|xapp-[0-9]-[A-Za-z0-9-]{10,})')),
    ('Google API key', re.compile(r'\bAIza[0-9A-Za-z_\-]{35}(?![0-9A-Za-z_\-])')),
    ('Stripe live key', re.compile(r'\b[sr]k_live_(?![xX]{8})[A-Za-z0-9]{20,}')),   # not a run of x: the docs' placeholder
    ('Anthropic API key', re.compile(r'\bsk-ant-[A-Za-z0-9_\-]{20,}')),
    ('OpenAI-style API key', re.compile(r'\bsk-(?:proj-[A-Za-z0-9_\-]{40,}|[A-Za-z0-9]{20,})')),
    ('private key block', re.compile(r'-----BEGIN (?:[A-Z0-9]+ )*PRIVATE KEY(?: BLOCK)?-----')),
]
TOKEN_HINT = re.compile(r'gh[pousr]_|github_pat_|AKIA|ASIA|xox|xapp-|AIza|sk-|[sr]k_live_|-----BEGIN')
END_KEY = re.compile(r'-----END (?:[A-Z0-9]+ )*PRIVATE KEY(?: BLOCK)?-----')
PEM_BEGIN = re.compile(r'-----BEGIN [A-Z0-9 ]+-----')   # any other block (a public key, a certificate): base64, no secret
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
# Long base64 that is public on purpose: a table of characters, the DER start of a public key (EC, Ed25519, X25519, RSA),
# an ssh public key and a Google client id.
ALPHABET_RUNS = ('ABCDEFGHIJ', 'abcdefghij', '0123456789', 'JIHGFEDCBA', 'jihgfedcba', '9876543210')
SPKI_PREFIXES = ('MFkwEwYHKoZIzj0CAQYIKoZIzj0DAQcDQgAE', 'MHYwEAYHKoZIzj0CAQYFK4EEACIDYgAE', 'MCowBQYDK2VwAyEA', 'MCowBQYDK2VuAyEA')
RSA_SPKI = re.compile(r'MII[A-Za-z0-9+/]{2}jANBgkqhkiG9w0BAQEFAAOC')
CLIENT_ID_END = '.apps.googleusercontent.com'
TEMPLATE_NAMES = ('.env.example', '.env.sample', '.env.template')   # hold no values: contents scanned, names not flagged
TEMPLATE_LINE = re.compile(r'^\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_.\-]*)\s*=(.*)$')
SECRET_NAME = re.compile(r'password|passwd|secret|token|key', re.I)
PUBLIC_NAME = re.compile(r'public|publishable', re.I)
NOT_A_VALUE = re.compile(r'<[^>]*>|\$\{[^}]*\}|\$\w+|\{\{.*\}\}|x{3,}.*|[\W_]+', re.I)   # <...>, ${VAR}, $VAR, {{ }}, xxx, ***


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
    return sum(bool(re.search(p, value)) for p in ('[a-z]', '[A-Z]', '[0-9]')) >= 2 and entropy(value) >= 3.0


def template_value(value):
    """The value after NAME= in a template, or None for none or a placeholder. A value that counts holds a letter and
    also a digit or a symbol; a word, a number, a path, a URL and a file name do not count."""
    value = re.split(r'(?:^|\s)#', value, 1)[0].strip()   # a comment after the value
    if len(value) > 1 and value[0] == value[-1] and value[0] in '"\'':
        value = value[1:-1].strip()
    if not value or any(w in value.lower() for w in PLACEHOLDERS) or NOT_A_VALUE.fullmatch(value):
        return None
    if value.startswith(('/', './', '../', '~/')) or '://' in value or re.fullmatch(r'[\w\-]+\.[A-Za-z]{2,5}', value):
        return None
    return value if re.search(r'[A-Za-z]', value) and re.search(r'[^A-Za-z\-_. ]', value) else None


def secret_name(path):
    base = os.path.basename(path)
    if base in TEMPLATE_NAMES:
        return False
    return base == '.env' or base.startswith('.env.') or base.endswith(('.pem', '.p12')) or base in ('id_rsa', 'id_ed25519')


def public_blob(tok, after):
    """True for long base64 that is public on purpose: a table of characters, a public key, a Google client id."""
    if tok.startswith('AAAA'):   # an ssh public key: base64 of a length, then the key type
        try:
            head = base64.b64decode(tok[:32] + '=' * (-len(tok[:32]) % 4))
            if b'ssh-' in head or b'ecdsa-sha2-' in head:
                return True
        except ValueError:
            pass
    return (any(run in tok for run in ALPHABET_RUNS) or tok.startswith(SPKI_PREFIXES) or bool(RSA_SPKI.match(tok))
            or after.startswith(CLIENT_ID_END))


def scan_line(path, text, flags):
    """(what it is, the value) of the first secret in one added line, or None. flags['key'] is True inside a private key
    block, flags['pem'] inside any other PEM block: their body lines are not scanned."""
    text = text[:MAX_LINE]
    if flags.get('key') or flags.get('pem'):
        if (END_KEY if flags.get('key') else PEM_END).search(text):
            flags['key'] = flags['pem'] = False
        return None
    if TOKEN_HINT.search(text):
        for what, rx in TOKENS:
            m = rx.search(text)
            if m:
                flags['key'] = what == 'private key block' and not END_KEY.search(text, m.end())   # one-line PEM: no body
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


# ---- the push ----

SHA = re.compile(r'[0-9a-f]{40}(?:[0-9a-f]{24})?')
HUNK = re.compile(r'^@@ -\d+(?:,(\d+))? \+(\d+)(?:,(\d+))? @@')


def git(args, **kw):
    return subprocess.run(['git'] + args, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, check=True, **kw).stdout


def commits(refs):
    """The commits the push sends, each once, in a temp file for `git diff-tree --stdin`; None when there are none."""
    seen, out = set(), []
    for line in refs.decode('utf-8', 'replace').splitlines():
        f = line.split()
        if len(f) != 4 or not SHA.fullmatch(f[1]) or not SHA.fullmatch(f[3]):
            log('skip   a ref line it cannot read')
            continue
        local, remote = f[1], f[3]
        if not local.strip('0'):
            continue   # a delete
        shas = None
        if remote.strip('0'):
            try:
                shas = git(['rev-list', local, '^' + remote])
            except subprocess.CalledProcessError:   # a remote sha this repo does not have
                pass
        if shas is None:   # a new branch: the commits that no remote-tracking ref has
            shas = git(['rev-list', local, '--not', '--remotes'])
        for sha in shas.decode().split():
            if sha not in seen:
                seen.add(sha)
                out.append(sha)
    if not out:
        return None
    tmp = tempfile.TemporaryFile()
    tmp.write(('\n'.join(out) + '\n').encode())
    return tmp


def scan(revs):
    """Hits as (commit, path, line or None, what, masked value), from the added lines and the file names."""
    hits, keys, allowed = [], set(), set()

    def add(sha, path, line, what, value):
        if (path, line) not in keys:
            keys.add((path, line))
            hits.append((sha[:7], path, line, what, value[:4] + '***'))
    revs.seek(0)
    proc = subprocess.Popen(['git', '-c', 'core.quotepath=off', 'diff-tree', '--stdin', '-r', '-M', '--root', '-p', '-U0',
                             '--no-color', '--no-ext-diff', '--src-prefix=a/', '--dst-prefix=b/'],
                            stdin=revs, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    sha, path, line_no, old_left, new_left, flags = '', '', 0, 0, 0, {}
    for raw in proc.stdout:
        text = raw.decode('utf-8', 'replace').rstrip('\n')
        if old_left > 0 or new_left > 0:   # inside a hunk
            if text.startswith('+'):
                new_left, line_no = new_left - 1, line_no + 1
                hit = path and scan_line(path, text[1:], flags)
                if ALLOW in text:
                    allowed.add(path)
                elif hit:
                    add(sha, path, line_no, hit[0], hit[1])
                continue
            if text.startswith('-'):
                old_left -= 1
                continue
            if text.startswith('\\'):
                continue
            old_left = new_left = 0
        if SHA.fullmatch(text):
            sha, path, flags = text, '', {}
        elif text.startswith('diff --git '):
            path, flags = '', {}
        elif text.startswith('+++ '):
            name = text[4:].rstrip('\t')
            if len(name) > 1 and name[0] == name[-1] == '"':
                name = name[1:-1]
            path = name[2:] if name.startswith('b/') else ''
        else:
            m = HUNK.match(text)
            if m:
                old_left = int(m.group(1)) if m.group(1) is not None else 1
                new_left = int(m.group(3)) if m.group(3) is not None else 1
                line_no, flags = int(m.group(2)) - 1, {}
    if proc.wait():
        raise RuntimeError('git diff-tree exited with %d' % proc.returncode)
    revs.seek(0)
    pushed = set(revs.read().decode().split())
    revs.seek(0)
    names = git(['diff-tree', '--stdin', '-r', '-M', '--root', '--name-only', '--diff-filter=ACMRT', '-z'], stdin=revs)
    flagged, sha = {}, ''   # flagged name -> the commits that add or change it
    for name in names.decode('utf-8', 'replace').split('\0'):
        if name in pushed:
            sha = name
        elif name and secret_name(name) and name not in allowed:
            flagged.setdefault(name, []).append(sha)
    for name, shas in flagged.items():
        if not any(ALLOW in git(['cat-file', 'blob', '%s:%s' % (s, name)]).decode('utf-8', 'replace') for s in shas):
            add('', name, None, 'file name that often holds a secret', os.path.basename(name))
    return hits


def clean(text):
    return re.sub(r'[\x00-\x1f\x7f-\x9f]', '?', text)[:200]


def log(line):
    try:
        with open(LOG, 'a') as f:
            f.write(time.strftime('%F %T ') + 'secret ' + line + '\n')
    except OSError:
        pass


def stop(hits):
    out = ['Secret scan: this push sends what looks like a secret, so it was stopped. Nothing was sent.']
    for sha, path, line, what, masked in hits[:SHOWN]:
        out.append('  %s%s: %s (%s)' % (sha + ' ' if sha else '', clean('%s:%s' % (path, line) if line else path), what,
                                        clean(masked)))
    if len(hits) > SHOWN:
        out.append('  and %d more not shown.' % (len(hits) - SHOWN))
    out.append('If one is not a secret, put "%s" in a comment on that line, in the commit that adds it, and push '
               'again. For a file name, put it on a line of the file.' % ALLOW)
    sys.stderr.write('\n'.join(out) + '\n')
    log('deny   %s %d hit(s): %s' % (os.path.basename(os.getcwd()), len(hits),
                                     ', '.join('%s:%s' % (h[1], h[2]) if h[2] else h[1] for h in hits[:5])))
    return 1


def repo_hook(args, refs):
    """The repo's own pre-push hook, which git does not run while core.hooksPath points here."""
    hook = os.path.join(git(['rev-parse', '--git-common-dir']).decode().strip(), 'hooks', 'pre-push')
    if os.path.isdir(hook) or not os.access(hook, os.X_OK) or os.path.realpath(hook) == os.path.realpath(__file__):
        return 0
    try:
        return subprocess.run([hook] + args, input=refs).returncode
    except OSError:   # no #! line: git runs such a hook with sh
        return subprocess.run(['/bin/sh', hook] + args, input=refs).returncode


def main():
    refs = sys.stdin.buffer.read()
    try:
        revs = commits(refs)
        hits = scan(revs) if revs else []
        return stop(hits) if hits else repo_hook(sys.argv[1:], refs)
    except Exception as e:   # fail closed: a push that was not scanned does not go
        log('error  %s: %s' % (type(e).__name__, e))
        sys.stderr.write('Secret scan: an error (%s) stopped the push. Nothing was sent. `git push --no-verify` sends '
                         'it with no scan and no pre-push hook.\n' % type(e).__name__)
        return 1


if __name__ == '__main__':
    sys.exit(main())

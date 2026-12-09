"""The quote-aware command splitter that secret-scan.py uses to find each `git push` in a Bash command line (no hook
entry of its own). The app copies it next to the hooks. Plain functions, Python 3.9, no third-party imports.

commands(cmd): the commands in a Bash command line, split quote-aware.
strip_prefix(part): one command without the words in front that only wrap it. The prefixes are
VAR=x, timeout <n> and gtimeout <n> (with options like -k 5), time, env (with options), nohup, exec,
sudo (with options like -E or -u user), command (with -p) and builtin, nice (with -n N), and the shell keywords if, then, else, elif, do,
while, until, { } and ! at the start of a command.
Nested commands: $( ), backticks, `bash -c "..."`, `eval <command>`, `bash <<< 'cmd'`, and the body of a heredoc fed to a shell
(`bash <<EOF`, `cat <<EOF | sh`, `source /dev/stdin <<EOF`, `cat <<EOF | xargs sh -c ...`, and a heredoc in the `$( )` of
`eval` or `bash -c`). Redirects in front of a command (`>f`, `2>&1`, `<<"EOF" bash`, `<<<'x' bash`) come off with the
prefixes. The text that echo, printf or a `<<<` writes into a pipe that leads to a shell (`echo x | bash`, `| sh -s`,
`| xargs sh -c`) is read as commands. A quote that opens inside backticks ends at the closing backtick, as the shell
ends the backticks there. The body of a heredoc fed to any other command is data, not commands. The end word
of a heredoc is read as the shell reads it (`<<EOF`, `<<-EOF`, `<<'EOF'`, `<<"EOF"`, `<<\\EOF`, `<<$'EOF'`), and the end line
must be that word exactly. A comment (a `#` that starts a word, to the end of the line) is text: a quote in it does not
open a string. A body or a comment is text only when the shell surely reads it as text; in any doubt the text is read as
commands (a reader may see too much, never too little).
A quote that does not close is read as the shell may read it in no way we can tell: the text is read again with every quote,
comment and backslash as plain text, split at every `;`, `|`, `&`, `(`, `)`, backtick and new line. A `$( )` in `"..."` has its
own quotes. A `#` in `${ }` is no comment. Backticks and `$( )` in single quotes are text (nested_texts, NESTED_RE).
Also read: quoted values in VAR=x prefixes, a backslash or quotes on a command word, `>|`, `sudo -iu me`, `time -l`,
`command --`, `bash -c -- 'x'`, `find -exec`, `script`, `su -c`, `trap 'x' SIG`, and eval of backticks or `$( )`.
A command nested deeper than 4 levels is not read.
heredocs() gives (head, body) pairs; heredocs_quoted() adds whether the end word was quoted.
unreadable(cmd) says why a command line cannot be read (an open quote, a nest deeper than 4 levels, a command word built at
run time), for a caller that stops what it cannot read. secret-scan.py does not call it: it scans the pushes it finds.
"""
import fnmatch, os, re, shlex, time

# A word, with its quotes ('..', "..", $'..') and backslashes: a blank in them does not end it.
_QUOTED = r"""(?:\$'(?:[^'\\]|\\.)*'|'[^']*'|"(?:[^"\\]|\\.)*"|\\.|\$(?!')|[^\s'"\\$])"""   # no word is matched two ways: a $ before ' starts a $'..' word only
_SUDO_LONG = 'user|group|chdir|chroot|host|prompt|role|type|other-user|close-from|command-timeout'
_SUDO = r'(?:\S*/)?sudo(?:\s+(?:--(?:%s)\s+\S+|-[^ugCDhprRtTU\s-]*(?:[ugCDhprRtTU](?:\S+|\s+\S+))?|-\S*))*' % _SUDO_LONG   # -iu me, -uroot, --user me
PREFIX_RE = re.compile(r'^(?:(?:\w+(?:\[[^\]\s]*\])?\+?=' + _QUOTED + r'*|' + _SUDO + r'|(?:\S*/)?time(?:\s+(?:-[fo]\s+' + _QUOTED + r'+|-\S+))*|function\s+[\w.:-]+|(?:\S*/)?env(?:\s+(?:-[uCP]\s+\S+|-\S+))*|(?:\S*/)?nohup(?:\s+--)?|(?:\S*/)?lockf(?:\s+(?:-[ks]+|-t\s+\S+))*\s+\S+|(?:\S*/)?sandbox-exec(?:\s+(?:-p\s+' + _QUOTED + r'+|-[fnD]\s+\S+))*|(?:\S*/)?xcrun(?:\s+(?:--?(?:sdk|toolchain)\s+\S+|-\S+))*|(?:\S*/)?taskpolicy(?:\s+(?:-[cdgBp]\s+\S+|-\S+))*|repeat\s+\S+|always(?=\s+\{)|-|exec(?:\s+(?:-a\s+\S+|-\S+))*|command(?:\s+-[pP]+)*(?:\s+--)?|builtin|coproc(?:\s+[A-Za-z_]\w*(?=\s+\{))?|noglob|nocorrect|(?:\S*/)?caffeinate(?:\s+(?:-[a-z]+(?:\s+\d+)?|--))*|(?:\S*/)?arch(?:\s+(?:-arch\s+\S+|-\S+))*|(?:\S*/)?stdbuf(?:\s+-\S+)*|if|then|else|elif|do|while|until|\{|\}|!|(?:\S*/)?nice(?:\s+-n\s*[-+]?\d+|\s+--adjustment=\S+|\s+-+\d+)*|(?:\S*/)?g?timeout\s+(?:-[sk]\s+\S+\s+|-(?![sk]\s)\S+\s+(?:(?=\d\S*\s+\d)\S+\s+)?)*\d\S*)\s+)*')

SHELLS = {'bash', 'sh', 'zsh', 'dash', 'ksh', 'fish', 'ash', 'mksh', 'csh', 'tcsh'}
NOTED = []   # one parse line per hook run
WORK_BUDGET = 0.75   # CPU seconds that unreadable() may use; past it the text is "too complex to read"
_DEADLINE = [None]


class TooComplex(Exception):
    pass


def budget_check():
    d = _DEADLINE[0]
    if d is not None and time.process_time() > d:
        raise TooComplex()


UNREADABLE = []   # why a text cannot be read (see unreadable)
MAX_DEPTH = 4
GUARD_WORDS = ('push', 'deploy', 'migrate', 'publish', 'merge', 'fly', 'prisma', 'security')
GUARDED_PROGS = ('git', 'gh', 'fly', 'flyctl', 'prisma', 'npm', 'npx', 'pnpm', 'yarn', 'bun', 'make', 'just', 'task', 'security', 'sudo',
                 'swift', 'xcodebuild', 'pytest', 'pip', 'pip3', 'cargo', 'go', 'brew', 'gradle', 'gradlew', 'gcloud', 'aws', 'vercel',
                 'netlify', 'heroku', 'kubectl', 'terraform', 'docker', 'python', 'python3', 'node', 'bash', 'sh', 'zsh')
WORD_END = ' \t\n;&|<>()'   # a heredoc's end word stops at a blank or one of these


def skip_dquote(s, i, depth=0):
    """The index after the `"` that closes a double-quoted string whose text starts at s[i], or None. A `$( )` in it has
    its own quotes."""
    n, steps = len(s), 0
    while i < n:
        steps += 1
        if not steps & 255:
            budget_check()
        c = s[i]
        if c == '\\':
            i += 2
        elif c == '"':
            return i + 1
        elif c == '$' and s[i + 1:i + 2] == '(':
            i = match_paren(s, i + 2, depth + 1)
            if i is None:
                return None
        else:
            i += 1
    return None


def match_paren(s, i, depth=0):
    """The index after the `)` that closes a `$(` whose text starts at s[i], reading the quotes in it as the shell does
    (a `)` in a string does not close it), or None when there is none (or the text nests too deep to read)."""
    n = len(s)
    if depth > 40:
        return None
    level, steps = 1, 0
    while i < n:
        steps += 1
        if not steps & 255:
            budget_check()
        c = s[i]
        if c == '\\':
            i += 2
        elif c == "'":
            i = s.find("'", i + 1)
            if i < 0:
                return None
            i += 1
        elif c == '$' and s[i + 1:i + 2] == "'":
            i += 2
            while i < n and s[i] != "'":
                i += 2 if s[i] == '\\' else 1
            i += 1
        elif c == '"':
            i = skip_dquote(s, i + 1, depth)
            if i is None:
                return None
        elif c == '`':
            i += 1
            while i < n and s[i] != '`':
                i += 2 if s[i] == '\\' else 1
            i += 1
        elif c == '(':
            level += 1
            i += 1
        elif c == ')':
            level -= 1
            i += 1
            if level == 0:
                return i
        else:
            i += 1
    return None


_NT_SPECIAL = re.compile(r'[\\\'"$`]')


def nested_texts(s):
    """[(1 for `$( )` or 2 for backticks, the text inside it)] for each one that the shell runs in `s`: not in single
    quotes or `$'..'` (text there), not after a backslash; in double quotes and in unquoted text, yes. A `$( )` with no
    close, a pair of backticks with no close and a quote with no close are read to the end of the text (a reader may
    see too much, never too little). The text of a `$((..))` is read for the `$( )` in it."""
    out, i, n, dq = [], 0, len(s), False
    while i < n:
        m = _NT_SPECIAL.search(s, i)
        if not m:
            break
        i = m.start()
        c = s[i]
        if c == '\\':
            i += 2
        elif not dq and c == "'":
            j = s.find("'", i + 1)
            i = i + 1 if j < 0 else j + 1
        elif not dq and c == '$' and s[i + 1:i + 2] == "'":
            j = i + 2
            while j < n and s[j] != "'":
                j += 2 if s[j] == '\\' else 1
            i = i + 2 if j >= n else j + 1
        elif c == '"':
            dq = not dq
            i += 1
        elif c == '$' and s[i + 1:i + 2] == '(':
            j = match_paren(s, i + 2)
            if j is None:
                out.append((1, s[i + 2:]))
                break
            if s[i + 2:i + 3] == '(' and s[j - 2:j] == '))':   # arithmetic: look for a $( ) in it
                i += 3
            else:
                out.append((1, s[i + 2:j - 1]))
                i = j
        elif c == '`':
            j = i + 1
            while j < n and s[j] != '`':
                j += 2 if s[j] == '\\' else 1
            out.append((2, s[i + 1:j]))
            i = j + 1
        else:
            i += 1
    return out


class _Hit:
    def __init__(self, kind, text):
        self.kind, self.text = kind, text

    def group(self, k=0):
        return self.text if k == self.kind else None


class _Nested:
    """What NESTED_RE was (a regular expression with group 1 for `$( )` and group 2 for backticks), now read with the
    quotes: `finditer(text)` gives the hits outside single quotes. Another module that calls it keeps working."""
    @staticmethod
    def finditer(s):
        return [_Hit(k, t) for k, t in nested_texts(s)]


NESTED_RE = _Nested()


def spaced(s):
    """The text with spaces around `<<<`, `<<` and `<<-` outside quotes, so `bash<<<"x"` splits into words."""
    if '<<' not in s:
        return s
    out, quote, i = [], None, 0
    while i < len(s):
        c = s[i]
        if quote:
            out.append(c)
            if c == '\\' and quote == '"' and i + 1 < len(s):
                out.append(s[i + 1])
                i += 1
            elif c == quote:
                quote = None
        elif c == '\\' and i + 1 < len(s):
            out.append(c + s[i + 1])
            i += 1
        elif c in '\'"':
            quote = c
            out.append(c)
        elif s.startswith('<<<', i):
            out.append(' <<< ')
            i += 2
        elif s.startswith('<<', i):
            out.append(' << ')
            i += 1
        else:
            out.append(c)
        i += 1
    return ''.join(out)


_DQ_SPECIAL = re.compile(r'["\\$`]')
_PLAIN = re.compile(r'[^\s\'"\\]+')


def shsplit(s):
    """shlex.split(s) in linear time (shlex joins a long quoted word one character at a time): the words as a POSIX shell
    reads them (quotes, backslashes; in "..." a backslash takes only a quote or a backslash). ValueError for an open
    quote or a backslash at the end."""
    out, cur, have, i, n = [], [], False, 0, len(s)
    while i < n:
        c = s[i]
        if c in ' \t\r\n':
            if have:
                out.append(''.join(cur))
                cur, have = [], False
            i += 1
        elif c == "'":
            j = s.find("'", i + 1)
            if j < 0:
                raise ValueError('No closing quotation')
            cur.append(s[i + 1:j])
            have, i = True, j + 1
        elif c == '"':
            i += 1
            while True:
                m = _DQ_SPECIAL.search(s, i)
                if not m:
                    raise ValueError('No closing quotation')
                cur.append(s[i:m.start()])
                if m.group() == '"':
                    i = m.end()
                    break
                if m.group() == '$':   # a $( ) in a string has its own quotes, a pair of backticks too: kept as they are
                    j = match_paren(s, m.end() + 1) if s[m.end():m.end() + 1] == '(' else None
                    cur.append(s[m.start():j] if j else '$')
                    i = j or m.end()
                    continue
                if m.group() == '`':
                    j = m.end()
                    while j < n and s[j] != '`':
                        j += 2 if s[j] == '\\' else 1
                    cur.append(s[m.start():j + 1])
                    i = j + 1
                    continue
                if m.end() >= n:
                    raise ValueError('No escaped character')
                d = s[m.end()]
                cur.append(d if d in '"\\' else '\\' + d)
                i = m.end() + 1
            have = True
        elif c == '\\':
            if i + 1 >= n:
                raise ValueError('No escaped character')
            cur.append(s[i + 1])
            have, i = True, i + 2
        else:
            m = _PLAIN.match(s, i)
            cur.append(m.group())
            have, i = True, m.end()
    if have:
        out.append(''.join(cur))
    return out


def has_var(s, subst=False):
    """True when the text holds a `$name`, `${`, `$1`, `$@` and the like outside single quotes (a value known only at run time).
    `subst`: a `$( )` or a backtick counts too (in or out of double quotes)."""
    i, n, sq = 0, len(s), False
    while i < n:
        c = s[i]
        if sq:
            sq = c != "'"
        elif c == '\\':
            i += 1
        elif c == "'":
            sq = True
        elif c == '$' and re.match(r'[A-Za-z_{@*#?!\d' + ('(`' if subst else '') + '-]', s[i + 1:i + 2] or ' '):
            return True
        elif c == '`' and subst:
            return True
        i += 1
    return False


def glob_word(w):
    """True when the word `w` (raw) has a `*`, `?` or `[` outside quotes and a backslash."""
    i, n, q = 0, len(w), None
    while i < n:
        c = w[i]
        if q:
            if c == '\\' and q == '"':
                i += 1
            elif c == q:
                q = None
        elif c == '\\':
            i += 1
        elif c in '\'"':
            q = c
        elif c in '*?[':
            return True
        i += 1
    return False


def first_word(s):
    e = word_end(s, 0)
    return s[:e] if e else ''


def guard_piece(words):
    """True when one of the words holds a guarded word (push, deploy, migrate, publish, merge, fly, prisma, security) or a
    piece of one (3 letters or more). A path is no word: `tools/merge-check.py` does not count."""
    for t in words:
        for w in re.findall(r'[a-z]{3,}', t.lower()):
            if any(g in w or w in g for g in GUARD_WORDS):
                return True
    return False


def brace_split(w):
    """(start of `{`, its `}`, the top-level commas) of the first `{a,b}` in the raw word `w`, or None. A `${`, a `{}` and a
    brace in quotes are not one."""
    i, n, q = 0, len(w), None
    stack = []
    while i < n:
        c = w[i]
        if q:
            if c == '\\' and q == '"':
                i += 1
            elif c == q:
                q = None
        elif c == '\\':
            i += 1
        elif c in '\'"':
            q = c
        elif c == '{' and w[i - 1:i] != '$':
            stack.append([i, []])
        elif c == ',' and stack:
            stack[-1][1].append(i)
        elif c == '}' and stack:
            a, commas = stack.pop()
            if commas:
                return a, i, commas
        i += 1
    return None


def brace_words(w, budget=None):
    """The words that the raw word `w` makes by brace expansion (`{fly,deploy}` is `fly deploy`, `a{b,c}` is `ab ac`)."""
    budget = [64] if budget is None else budget
    b = brace_split(w)
    if not b or budget[0] <= 0:
        return [w]
    a, e, commas = b
    cuts = [a] + commas + [e]
    out = []
    for x, y in zip(cuts, cuts[1:]):
        budget[0] -= 1
        out += brace_words(w[:a] + w[x + 1:y] + w[e + 1:], budget)
    return out


def brace_expand(s):
    """The command text with each unquoted `{a,b}` word expanded into its words, as the shell does before it runs the command."""
    if '{' not in s or ',' not in s:
        return s
    out, i, n, start, q = [], 0, len(s), 0, None
    while i <= n:
        c = s[i] if i < n else ' '
        if q:
            if c == '\\' and q == '"':
                i += 1
            elif c == q:
                q = None
        elif c == '\\':
            i += 1
        elif c in '\'"':
            q = c
        elif c in ' \t\n' or i >= n:
            w = s[start:i]
            out.append(' '.join(brace_words(w)) if '{' in w and ',' in w else w)
            out.append(c if i < n else '')
            start = i + 1
        i += 1
    return ''.join(out)


def heredoc_word(line, k):
    """(the end word of the heredoc that `<<` opens at line[k], the index after it, whether the word was quoted: then
    the body is text, else the shell expands it), or None. The word is read like the shell reads it: quotes ('..', "..", $'..') and backslashes are taken off, so <<EOF, <<-EOF, <<'EOF', <<"EOF",
    <<\\EOF, <<E\\OF and <<$'EOF' all end at a line that is just EOF. None (not a heredoc: the body is read as commands)
    when the shell may read the word in another way: <<$"EOF", a $'..' word with a backslash, a word with $( ${ or a
    backtick, a quote that does not close on the line, and a backslash at the end of the line."""
    i, n, word, found, quoted = k + 2, line.find('\n', k), [], False, False
    n = len(line) if n < 0 else n
    if line[i:i + 1] == '-':
        i += 1
    while i < n and line[i] in ' \t':
        i += 1
    while i < n and line[i] not in WORD_END:
        c = line[i]
        found = True
        quoted = quoted or c in '\\\'"' or (c == '$' and line[i + 1:i + 2] == "'")
        if c == '\\':
            if i + 1 >= n:
                return None
            word.append(line[i + 1])
            i += 2
        elif c in '\'"' or (c == '$' and line[i + 1:i + 2] == "'"):
            i += 1 if c != '$' else 2
            q = line[i - 1]
            j = line.find(q, i, n)
            if j < 0 or (c == '$' and '\\' in line[i:j]):
                return None
            word.append(line[i:j])
            i = j + 1
        elif c == '`' or (c == '$' and line[i + 1:i + 2] in ('"', '(', '{')):
            return None
        else:
            word.append(c)
            i += 1
    return (''.join(word), i, quoted) if found else None


def comment_at(s, i):
    """True when s[i] is a `#` that starts a comment: at the start of a word, not in `$#`, `${#x}` or `a#b`. The text is
    read as the shell reads it, with a backslash-newline joined: `a \\<newline>#b` is a comment, `a\\<newline>#b` is
    not. Not after an escaped blank or `;` (`a\\ #b` and `a\\;#b` are one word), and not after `)` or a backtick (`$(x)#b` and `` `x`#b `` are
    one word; the shell does not run `(x)#b` at all)."""
    if s[i] != '#':
        return False
    j = i - 1
    while j >= 0 and s[j] == '\n':   # skip the line joins: a newline after an odd run of backslashes
        k = j
        while k > 0 and s[k - 1] == '\\':
            k -= 1
        if (j - k) % 2 == 0:
            break
        j -= 2
    if j < 0:
        return True
    if j > 0 and s[j - 1] == '\\':   # an escaped blank, `;`, `|`, `&` or `(` is part of the word
        return False
    return s[j] in ' \t\n;|&('


def clobber(s, i):
    """True when the `|` at s[i] ends a `>|` redirect (not a pipe): the `>` before it is not escaped."""
    if s[i - 1:i] != '>':
        return False
    k = i - 1
    while k > 0 and s[k - 1] == '\\':
        k -= 1
    return (i - 1 - k) % 2 == 0


_QUOTE_NEXT = {"'": re.compile("'"), '"': re.compile(r'["\\$]'), "$'": re.compile(r"['\\]")}
CMDLIKE = 'cpkn'   # contexts where the shell reads commands: base, $( ), backticks, ( )


def heredocs(cmd):
    """(the command without heredoc bodies, [(the line that opens it, its body)]), as in the base: two values per heredoc,
    for callers that unpack `head, body`. heredocs_quoted() gives the third value."""
    out, found = heredocs_quoted(cmd)
    return out, [(head, body) for head, body, _ in found]


def heredocs_quoted(cmd):
    """(the command without heredoc bodies, [(the line that opens it, its body, whether its end word was quoted)]). The
    text is read with a stack of what the shell is in (quotes, $( ), $(( )), ${ }, backticks, parens), over all lines. A
    `<<` is a heredoc where the shell reads commands (also inside `"$( )"`), not in quotes, a comment, `$(( ))`,
    `(( ))`, `$[ ]` or `${ }`; a `<<<` and a heredoc with no end line are left alone (the text is then read as
    commands). The body starts after the next new line at the same level, and ends at a line that is the end word,
    exactly (`<<-`: after leading tabs). In `$( )` a line that holds the end word and `)` ends it too, and is read as commands. The line
    that opens it is the text from the start of the command (or of the `$( )` that holds it). Where the shell may read
    it another way, the text is kept as commands: a reader may see too much, never too little."""
    n, i, last, ls = len(cmd), 0, 0, 0
    out, found, pend, st, lss = [], [], [], ['c'], [0]   # pend: (end word, <<-, level in the stack, inside $( ), quoted)

    def push(x, start):
        nonlocal ls
        st.append(x)
        lss.append(ls)
        if x in CMDLIKE:   # a command inside: its line starts here
            ls = start

    def pop():
        nonlocal ls
        st.pop()
        ls = lss.pop()
        while pend and pend[-1][2] > len(st):   # opened in a level that has ended: not read as a heredoc
            pend.pop()
    steps = 0
    while i < n:
        steps += 1
        if not steps & 255:
            budget_check()
        c, top, nx = cmd[i], st[-1], cmd[i + 1:i + 2]
        if top == 's':
            if c == "'":
                pop()
        elif top == 'e':   # $'...': a backslash takes the next character
            if c == '\\':
                i += 1
            elif c == "'":
                pop()
        elif c == '\n':
            if top in CMDLIKE:   # the end of a line at the command level: the bodies of the heredocs open here follow
                mine = []
                while pend and pend[-1][2] == len(st):
                    mine.insert(0, pend.pop())
                head, pos = cmd[ls:i], i + 1
                out.append(cmd[last:pos])
                for word, dash, _, insub, quoted in mine:
                    hit, j = None, pos   # hit: (start of the end line, where the text goes on, ended at `EOF)`)
                    while j <= n and not hit:
                        e = cmd.find('\n', j)
                        e = n if e < 0 else e
                        line = cmd[j:e]
                        t = line.lstrip('\t') if dash else line
                        if t == word:
                            hit = (j, e + 1, False)
                        elif insub and word + ')' in line:   # bash may end the body here: this line is read as commands
                            hit = (j, j, True)
                        j = e + 1
                    if hit:
                        found.append((head, cmd[pos:hit[0] - 1] if hit[0] > pos else '', quoted))
                        pos = hit[1]
                        if hit[2]:
                            break   # the other heredocs of this line are read as commands
                    else:   # no end line: the text stays as commands, and the shell still expands an unquoted body
                        found.append((head, cmd[pos:], quoted))
                last = i = ls = min(pos, n)
                continue
        elif c == '\\':
            i += 1
        elif c == '`':
            pop() if top == 'k' else push('k', i + 1)
        elif c == '$' and nx in ('(', '{', '[') or (c == '$' and nx in ('"', "'") and top != 'd'):
            if nx == '(':
                push('a' if cmd[i + 2:i + 3] == '(' else 'p', i + 2)
                i += 1 + (cmd[i + 2:i + 3] == '(')
            else:
                push({'{': 'b', '[': 'r', '"': 'd', "'": 'e'}[nx], i + 2)
                i += 1
        elif top == 'd':
            if c == '"':
                pop()
        elif c == "'":
            push('s', i + 1)
        elif c == '"':
            push('d', i + 1)
        elif c == '(':
            if top in 'arm':   # a paren in arithmetic
                push('m', i + 1)
            elif top != 'b':
                if top in CMDLIKE and nx == '(':
                    push('a', i + 2)
                    i += 1
                else:
                    push('n', i + 1)
        elif c == ')':
            if top in 'npm':
                pop()
            elif top == 'a' and nx == ')':
                pop()
                i += 1
        elif c == '}':
            if top == 'b':
                pop()
        elif c == ']':
            if top == 'r':
                pop()
        elif c == '#' and top in CMDLIKE and comment_at(cmd, i):   # to the end of the line: its quotes and `<<` are text
            j = cmd.find('\n', i)
            j = n if j < 0 else j
            if top == 'k':   # in backticks the comment ends at the closing backtick
                b = cmd.find('`', i)
                j = b if 0 <= b < j else j
            i = j
            continue
        elif c == '<' and top in CMDLIKE and nx == '<' and cmd[i + 2:i + 3] != '<' and cmd[i - 1:i] != '<':
            m = heredoc_word(cmd, i)
            if m:
                pend.append((m[0], cmd[i + 2:i + 3] == '-', len(st), 'p' in st, m[2]))
                i = m[1]
                continue
        i += 1
    out.append(cmd[last:])
    return ''.join(out), found


ANSI = {'n': '\n', 't': '\t', 'r': '\r', 'a': '\a', 'b': '\b', 'e': '\x1b', 'E': '\x1b', 'f': '\f', 'v': '\v', '\\': '\\',
        "'": "'", '"': '"', '?': '?'}


def ansi_decode(t):
    """The text of a $'..' word with its backslash escapes read as the shell reads them."""
    out, i, n = [], 0, len(t)
    while i < n:
        c = t[i]
        d = t[i + 1:i + 2]
        m = re.match(r'x[0-9a-fA-F]{1,2}|[0-7]{1,3}|u[0-9a-fA-F]{1,4}|U[0-9a-fA-F]{1,8}', t[i + 1:]) if c == '\\' else None
        if m:
            g = m.group()
            out.append(chr(int(g[1:] if g[0] in 'xuU' else g, 16 if g[0] in 'xuU' else 8) or 32))
            i += 1 + len(g)
        elif c == '\\' and d in ANSI:
            out.append(ANSI[d])
            i += 2
        else:
            out.append(c)
            i += 1
    return ''.join(out)


def dollar_quotes(s):
    """The text with each $'..' word turned into a plain single-quoted word (its escapes read), and $".." into "..", as
    the shell reads them, so that shlex splits the words the way the shell does."""
    if '$' not in s:
        return s
    out, i, n, q = [], 0, len(s), None
    while i < n:
        c = s[i]
        if q:
            out.append(c)
            if c == '\\' and q == '"' and i + 1 < n:
                out.append(s[i + 1])
                i += 1
            elif c == q:
                q = None
        elif c == '\\' and i + 1 < n:
            out.append(c + s[i + 1])
            i += 1
        elif c == '$' and s[i + 1:i + 2] == "'":
            j = i + 2
            while j < n and s[j] != "'":
                j += 2 if s[j] == '\\' else 1
            if j >= n:
                out.append(c)
            else:
                t = ansi_decode(s[i + 2:j])
                out.append(t if re.fullmatch(r'[\w./:=+,@%-]+', t) else "'" + t.replace("'", "'\\''") + "'")
                i = j
        elif c == '$' and s[i + 1:i + 2] == '"':
            pass
        else:
            if c in '\'"':
                q = c
            out.append(c)
        i += 1
    return ''.join(out)


def expansions(text):
    """The commands that the shell runs when it expands `text` (an unquoted heredoc body): each `$( )` and each pair of
    backticks, as their inner text. A `\\$` and a `\\`` do not expand."""
    out, i, n = [], 0, len(text)
    while i < n:
        c = text[i]
        if c == '\\':
            i += 2
        elif c == '`':
            j = i + 1
            while j < n and text[j] != '`':
                j += 2 if text[j] == '\\' else 1
            out.append(text[i + 1:j])
            i = j + 1
        elif c == '$' and text[i + 1:i + 2] == '(':
            depth, j = 1, i + 2
            while j < n and depth:
                if text[j] == '\\':
                    j += 1
                elif text[j] == '(':
                    depth += 1
                elif text[j] == ')':
                    depth -= 1
                j += 1
            out.append(text[i + 2:j - 1 if depth == 0 else j])
            i = j
        else:
            i += 1
    return out


def words_of(part, found=None):
    """The words of one command, without its prefixes and leading redirects (`found` gets them, see strip_redirects)."""
    try:
        return shsplit(spaced(dollar_quotes(strip_redirects(part, found))))
    except ValueError:
        UNREADABLE.append('a word it cannot read')
        return []


def unquoted(word):
    try:
        return ' '.join(shsplit(dollar_quotes(word)))
    except ValueError:
        return word


def feeds_shell(w):
    """True when the command `w` (its words) runs the commands it reads: a shell without -c, or xargs that runs one."""
    if not w:
        return False
    b = os.path.basename(w[0])
    if b in SHELLS:
        return not any(re.match(r'^-\w*c$', x) for x in w[1:])
    return b == 'xargs' and any(os.path.basename(x) in SHELLS for x in w[1:])


def literal_text(w):
    """The text that the command `w` writes to a pipe when it is echo, printf or print (each word and all words together; a `\\n` also as a
    new line), and the word after a `<<<`. When the pipe leads into a shell, the text is commands."""
    out = [w[k + 1] for k in range(len(w) - 1) if w[k] == '<<<']
    if w and os.path.basename(w[0]) in ('echo', 'printf', 'print'):
        args = w[1:]
        while args and os.path.basename(w[0]) != 'printf' and re.match(r'^-[neE]+$', args[0]):   # echo -n, -e, -E
            args = args[1:]
        for x in args + [' '.join(args)] + [' '.join(args[1:])]:   # each word, and all of them as echo writes them (printf: after the format)
            out.append(x)
            if '\\n' in x:
                out.append(x.replace('\\n', '\n'))
    return out


REDIR_TOKEN = re.compile(r'^(\d*(?:<<<|<<-?|>>|>&|<&|>\||>|<)|&>>?)(.*)$', re.S)


def redirects(w):
    """(the words of `w` that are no redirect, [(operator, target)]) for the words of one command after `spaced()`."""
    pos, ops, i = [], [], 0
    while i < len(w):
        m = REDIR_TOKEN.match(w[i])
        if m:
            tgt = m.group(2)
            if not tgt and i + 1 < len(w):
                tgt = w[i + 1]
                i += 1
            ops.append((m.group(1), tgt))
        else:
            pos.append(w[i])
        i += 1
    return pos, ops


STDIN_FILES = ('/dev/stdin', '/dev/fd/0', '/proc/self/fd/0', '-')


def reads_stdin(w):
    """True when the command `w` (its words) is a shell, or `source`/`.`, that reads its commands from its standard input:
    a shell with no script file (or with -s, or -), and `source /dev/stdin`."""
    if not w:
        return False
    b = os.path.basename(w[0])
    pos, _ = redirects(w[1:])
    if b in ('source', '.'):
        return bool(pos) and pos[0] in STDIN_FILES
    if b not in SHELLS:
        return False
    opts, k, s_flag = [], 0, False
    while k < len(pos) and pos[k].startswith(('-', '+')) and pos[k] not in ('-', '--'):
        if re.match(r'^-\w*c', pos[k]):   # -c: the text is in the command
            return False
        s_flag = s_flag or bool(re.match(r'^-\w*s', pos[k]))
        k += 2 if pos[k] in ('-o', '+o', '-O', '+O') else 1
    rest = pos[k:]
    if rest[:1] == ['--']:
        rest = rest[1:]
    return s_flag or not rest or rest[0] in STDIN_FILES


def commands(cmd, note=None, depth=0, all_bodies=False):
    """The commands in a Bash command line, as strings. Splits at ; & | and new lines, and at ( ) and backticks
    (which open a nested command), but not inside quotes ('...', "...", $'...'). A nested command in double
    quotes ($(...) or backticks) and the text after `bash -c`, `sh -c` or `zsh -c` are split too.
    `note` is called once per run with a text when a quote is left open. The text is then unreadable (see unreadable()).
    `all_bodies`: the text is run by `eval` or `bash -c` and may hold what a command writes: every heredoc body in it
    and the text of every echo or printf in it is read as commands."""
    if not isinstance(cmd, str):
        return []
    budget_check()
    if UNREADABLE and _DEADLINE[0] is not None:   # unreadable() has its answer: no more work
        return []
    if depth > MAX_DEPTH:   # not read: unreadable() says so
        UNREADABLE.append('it nests deeper than %d levels' % MAX_DEPTH)
        return []
    if ('$(' in cmd or '`' in cmd) and EXEC_SQ.search(cmd):
        UNREADABLE.append('a ${(e)} flag, PS4= or PROMPT_COMMAND= runs the text of a $( ) again')
    cmd, bodies = heredocs_quoted(cmd) if '<<' in cmd else (cmd, [])
    n = len(cmd)
    out, seps, buf = [], [], []

    def end(sep=';'):
        seg = ''.join(buf).strip()
        buf.clear()
        if seg:
            out.append(seg)
            seps.append(sep)   # '|' when a pipe follows
    quote, i, brace = None, 0, 0   # brace: how many `${` are open (a # in them is no comment)
    qbt = bt = False   # bt: inside backticks; qbt: the open quote began inside backticks
    steps = 0
    opened, closed, piped, last_close = [], [], [], None   # groups ( ): (first segment, kind), and the closed ones
    while i < n:
        steps += 1
        if not steps & 255:
            budget_check()
        c = cmd[i]
        if c not in ' \t|' and not quote:
            last_close = None
        if quote:
            if not qbt:   # inside a string: jump to the next character that matters
                m = _QUOTE_NEXT[quote].search(cmd, i)
                if not m:
                    buf.append(cmd[i:])
                    break
                if m.start() > i:
                    buf.append(cmd[i:m.start()])
                    i = m.start()
                    c = cmd[i]
            if c == '`' and qbt:   # the shell ends the backticks here, quote or not: read the rest as commands
                quote, bt = None, False
                end()
            elif c == '$' and quote == '"' and cmd[i + 1:i + 2] == '(' and (j := match_paren(cmd, i + 2)):   # a $( ) in a string has its own quotes
                buf.append(cmd[i:j])
                i = j - 1
            else:
                buf.append(c)
                if c == '\\' and quote != "'" and i + 1 < n:
                    buf.append(cmd[i + 1])
                    i += 1
                elif c == quote[-1]:
                    quote = None
        elif c == '\\' and i + 1 < n:
            if cmd[i + 1] != '\n':   # a backslash-newline joins two lines: the shell drops it
                buf.append(c + cmd[i + 1])
            i += 1
        elif c == "'" or c == '"':
            quote, qbt = c, bt
            buf.append(c)
        elif c == '$' and cmd[i + 1:i + 2] == "'":
            quote, qbt = "$'", bt   # a backslash takes the next character, a quote too
            buf.append("$'")
            i += 1
        elif c == '$' and cmd[i + 1:i + 2] == '{':
            brace += 1
            buf.append('${')
            i += 1
        elif c == '}' and brace:
            brace -= 1
            buf.append(c)
        elif not brace and comment_at(cmd, i):   # a comment runs to the end of the line (in backticks: to the closing backtick)
            while i + 1 < n and cmd[i + 1] != '\n' and not (bt and cmd[i + 1] == '`'):
                i += 1
        elif (c in ';|\n(`)' and not (c == '|' and clobber(cmd, i))) or (c == '&' and cmd[i - 1:i] not in ('>', '<') and cmd[i + 1:i + 2] != '>'):
            single = c == '|' and cmd[i + 1:i + 2] != '|' and cmd[i - 1:i] != '|'
            empty = ''.join(buf).strip() in ('', '$')   # a substitution at the start of a command: its output is run
            if c == '`':
                bt = not bt
                if bt:
                    opened.append((len(out) + (1 if ''.join(buf).strip() else 0), 'cmdsub' if empty else 'sub'))
                elif opened:
                    first, kind = opened.pop()
                    closed.append((first, len(out) + (1 if ''.join(buf).strip() else 0), kind))
            if c == '|' and single and not ''.join(buf).strip() and last_close:   # ( ... ) | next: the group writes into the pipe
                piped.append((last_close, len(out)))
            end('|' if single else ';')
            if c == '(':
                opened.append((len(out), 'cmdsub' if cmd[i - 1:i] == '$' and empty else {'<': 'proc<', '>': 'proc>', '$': 'sub'}.get(cmd[i - 1:i], 'plain')))
            elif c == ')' and opened:
                first, kind = opened.pop()
                last_close = (first, len(out), kind)
                closed.append(last_close)
        else:
            buf.append(c)
        i += 1
    end()
    if quote:
        UNREADABLE.append('a quote does not close')
        if depth == 0 and not NOTED:
            NOTED.append(1)
            if note:
                note(f'parse  unbalanced quote: {cmd[:60]!r}')
    if UNREADABLE and _DEADLINE[0] is not None:
        return out
    more, every_body = [], all_bodies
    parsed = [None] * len(out)

    def parse(k):
        if parsed[k] is None:
            found = []
            parsed[k] = (words_of(out[k], found), found)
        return parsed[k]
    for k, seg in enumerate(out):   # eval or sh -c of a text with $( ): what a heredoc in it writes is run
        w = parse(k)[0]
        if ('$(' in seg or '`' in seg) and w and (os.path.basename(w[0]) == 'eval' or (os.path.basename(w[0]) in SHELLS and any(re.match(r'^-\w*c$', x) for x in w[1:]))):
            every_body = True
    for head, body, quoted in bodies:   # fed to a shell (not `sh -c`), source or xargs sh -c: the body is commands; any other command: data
        if every_body:
            more += commands(body, note, depth + 1)
            continue
        fed = False
        for part in commands(head, None, depth + 1):
            w = words_of(part)
            if w and (feeds_shell(w) or os.path.basename(w[0]) in ('source', '.')):
                more += commands(body, note, depth + 1)
                fed = True
                break
        if not quoted and not fed:   # the shell expands an unquoted body: its $( ) and backticks run
            for t in expansions(body):
                more += commands(t, note, depth + 1)
    def consumer(k):   # a segment that runs the commands it reads
        w = parse(k)[0]
        return feeds_shell(w) or (bool(w) and os.path.basename(w[0]) in ('source', '.')) or k in readers
    readers, links, braces = set(), [[] for _ in out], []   # links[k]: the segments that k writes into
    for k in range(len(out)):
        if seps[k] == '|' and k + 1 < len(out):
            links[k].append(k + 1)
    for (first, last, _), nxt in piped:
        for k in range(first, last):
            if nxt < len(out):
                links[k].append(nxt)
    opens = []
    for k, seg in enumerate(out):   # { ... } groups: the segments from `{` to the `}` segment
        for tok in seg.split()[:4]:
            if tok == '{':
                opens.append(k)
            elif tok == '}' and opens:
                braces.append((opens.pop(), k))
                break
            elif tok not in ('if', 'then', 'else', 'elif', 'do', 'while', 'until', '!', 'time'):
                break
    for first, k in braces:
        if seps[k] == '|' and k + 1 < len(out):
            for j in range(first, k + 1):
                links[j].append(k + 1)
    feeding = set()   # segments whose text runs: they write into a shell, or into a process substitution of one
    for first, last, kind in closed:
        if kind == 'proc>' and any(consumer(k) for k in range(first, last)) and first > 0:
            readers.add(first - 1)
        if kind == 'proc<' and first > 0 and consumer(first - 1):   # bash <( ... ), source <( ... )
            feeding.update(range(first, last))
        if kind == 'cmdsub':   # `echo x` or $(echo x) as the command: what it writes is run
            feeding.update(range(first, last))
        if kind == 'sub' and first > 0:   # eval `echo x`, bash -c `echo x`: what it writes is run
            w = parse(first - 1)[0]
            if w and (os.path.basename(w[0]) == 'eval' or (os.path.basename(w[0]) in SHELLS and any(re.match(r'^-\w*c$', x) for x in w[1:]))):
                feeding.update(range(first, last))
                if any(decoder(parse(j)[0]) for j in range(first, last)):
                    UNREADABLE.append('eval or -c of text that a decoder or a download writes')
    check_words(out, parse, links, closed, cmd, depth)
    for k in range(len(out) - 1, -1, -1):
        if any(t in feeding or consumer(t) for t in links[k]):
            feeding.add(k)
        if k in feeding or all_bodies:
            words, found = parse(k)
            for t in literal_text(words) + [unquoted(tg) for op, tg in found if op.endswith('<<<')]:
                more += commands(t, note, depth + 1, '$(' in t or '`' in t)
    for k, seg in enumerate(out):
        for text in (t for _, t in nested_texts(seg)):   # not what sits in single quotes
            more += commands(text, note, depth + 1)
        words, found = parse(k)
        if words and (os.path.basename(words[0]) in SHELLS or reads_stdin(words)):   # <<<'cmd' bash: a here-string in front of the shell
            for op, target in found:
                if op.endswith('<<<'):
                    text = unquoted(target)
                    more += commands(text, note, depth + 1, '$(' in text or '`' in text)
        if words and os.path.basename(words[0]) == 'eval' and len(words) > 1:
            text = ' '.join(words[2:] if words[1] == '--' else words[1:])
            more += commands(text, note, depth + 1, '$(' in seg or '`' in seg)
        if words and (os.path.basename(words[0]) in SHELLS or reads_stdin(words)) and '<<<' in words[1:-1]:   # bash <<< 'cmd'
            text = words[words.index('<<<') + 1]
            more += commands(text, note, depth + 1, '$(' in text or '`' in text)
        more += wrapped(words, note, depth)
        if words and (os.path.basename(words[0]) == 'eval' or (os.path.basename(words[0]) in SHELLS and any(re.match(r'^-\w*c$', x) for x in words[1:]))):
            for _, t in nested_texts(seg):   # eval "$(base64 -d ..)", bash -c "`curl ..`": what a decoder writes is run
                if any(decoder(words_of(s2)) for s2 in commands(t, None, depth + 1)):
                    UNREADABLE.append('eval or -c of text that a decoder or a download writes')
        m_al = re.search(r'\}\s+always\s+\{', seg)   # zsh: { try } always { cmd }
        if m_al:
            more += commands(seg[m_al.end():], note, depth + 1)
        for j, w in enumerate(words):   # a shell anywhere in the command, with -c: sh -c 'x', find -exec sh -c 'x', xargs bash -c 'x'
            if os.path.basename(w) in SHELLS:
                for k2, w2 in enumerate(words[j + 1:-1], j + 1):
                    if re.match(r'^-\w*c$', w2):
                        t = words[k2 + 2] if words[k2 + 1] == '--' and k2 + 2 < len(words) else words[k2 + 1]   # -c -- 'cmd'
                        more += commands(t, note, depth + 1, '$(' in t or '`' in t)
                        break
                break
    return out + more


DECODERS = ('base64', 'xxd', 'rev', 'openssl', 'uudecode', 'gzip', 'gunzip', 'zcat', 'tr', 'sed', 'awk', 'gawk', 'curl', 'wget', 'nc', 'ncat', 'perl', 'ruby', 'node')


def decoder(w):
    """True when the command `w` (its words) decodes or fetches text: base64, xxd, rev, openssl, curl, python -c and the like."""
    if not w:
        return False
    b = os.path.basename(w[0])
    return b in DECODERS or bool(re.match(r'^python[\d.]*$', b))


EXEC_SQ = re.compile(r'\$\{\([a-zA-Z@]*e|\b(?:PS4|PROMPT_COMMAND)=')   # a zsh ${(e)x} flag, PS4 and PROMPT_COMMAND: they run text a second time


def mask_subst(x):
    """The text with each `$( )` and each pair of backticks written as x's of the same length (so that a prefix pattern
    does not stop at a quote inside them)."""
    out, i, n = [], 0, len(x)
    while i < n:
        if x[i] == '$' and x[i + 1:i + 2] == '(':
            j = match_paren(x, i + 2) or n
            out.append('x' * (j - i))
            i = j
        elif x[i] == '`':
            j = x.find('`', i + 1)
            j = n if j < 0 else j + 1
            out.append('x' * (j - i))
            i = j
        else:
            out.append(x[i])
            i += 1
    return ''.join(out)


def drop_prefix(x):
    if '$(' in x or '`' in x:
        return x[PREFIX_RE.match(mask_subst(x)).end():]
    return PREFIX_RE.sub('', x)


def check_words(out, parse, links, closed, cmd, depth):
    """Marks the text unreadable (see unreadable()) when a shell reads its input from something that is no literal, when
    the command word is a glob that may match a guarded program, or when it is built at run time on a line with a
    guarded word."""
    preds = [[] for _ in out]
    for j, t in enumerate(links):
        for x in t:
            preds[x].append(j)
    procs = {}
    for first, last, kind in closed:
        if kind == 'proc<' and first > 0:
            procs.setdefault(first - 1, []).append(range(first, last))

    def literal_seg(seg, d=0):   # echo, printf or print of plain text: no variable, and only such $( ) in it
        w = words_of(seg)
        if not w:
            return True
        if os.path.basename(w[0]) not in ('echo', 'printf', 'print') or has_var(seg) or d > 3:
            return False
        return all(literal_seg(s2, d + 1) for _, t in nested_texts(seg) for s2 in commands(t, None, depth + 1 + d))

    def literal(j, seen=()):
        if j in seen:
            return True
        seen += (j,)
        w = parse(j)[0]
        if not w or w in (['{'], ['}']):
            return True
        if not all(literal(x, seen) for r in procs.get(j, []) for x in r):
            return False
        b = os.path.basename(w[0])
        if b in ('cat', 'tee'):   # passes its input on: a literal when what goes in is one
            pos, ops = redirects(w[1:])
            files = [x for x in pos if not x.startswith('-')]
            if (b == 'cat' and files) or any(op == '<' and t not in ('', '<', '/dev/null') for op, t in ops):
                return False
            if any(op in ('<<', '<<<', '<<-') for op, _ in ops):
                return True
            return all(literal(x, seen) for x in preds[j])
        return literal_seg(out[j])
    for k in range(len(out)):
        w, found = parse(k)
        if w and os.path.basename(w[0]) in (SHELLS | {'source', '.'}) and not all(literal(x) for r in procs.get(k, []) for x in r):
            UNREADABLE.append('a shell reads its commands from input that is no literal text')   # bash <(curl x)
        if not reads_stdin(w):
            continue
        ops = found + redirects(w[1:])[1]
        bad = not all(literal(x) for x in preds[k]) or not all(literal(x) for r in procs.get(k, []) for x in r)
        for op, t in ops:
            if op == '<' and t not in ('', '<', '/dev/null'):
                bad = True
            elif op == '<<<' and (has_var(t) or any(not literal_seg(s2) for _, x in nested_texts(t) for s2 in commands(x, None, depth + 1))):
                bad = True
        if bad:
            UNREADABLE.append('a shell reads its commands from input that is no literal text')
    run_time = any(kind == 'cmdsub' for _, _, kind in closed)
    pieces = []
    for k, seg in enumerate(out):
        w = parse(k)[0]
        for x in w[:1] + [y for y in w[1:] if re.fullmatch(r'[A-Za-z][\w-]*', y)]:   # the command word, and the words that are plain
            pieces.append(os.path.basename(x) if x is w[0] else x)
        fw = first_word(strip_leading(seg))
        if not fw or re.match(r'^[\d<>&]', fw):
            continue
        base = fw.rsplit('/', 1)[-1]
        if glob_word(base) and (re.search(r'[\w.-]', base) or '/' in fw) and any(fnmatch.fnmatchcase(g, unquoted(base)) for g in GUARDED_PROGS):
            UNREADABLE.append('a command word with a glob that may match a guarded program')
        if has_var(fw, True):
            run_time = True
            pieces.append(re.sub(r'\$\{?\w+\}?', ' ', fw))
    if run_time and guard_piece(pieces):
        UNREADABLE.append('a command word built at run time, on a line with a guarded word')


SCRIPT_VALUE = ('-t', '-T', '-I', '-O', '-B', '-E', '-m', '-o')   # script options that take a value in the next word


def wrapped(words, note, depth):
    """The commands that `find -exec`/`-execdir`/`-ok`/`-okdir`, `script [-q] file cmd` (also `-c cmd`), `su -c 'cmd'` and `trap 'cmd' SIGNAL`
    run, from the words of one command."""
    more = []
    prog = os.path.basename(words[0]) if words else ''
    if prog == 'find':
        for j, w in enumerate(words):
            if w in ('-exec', '-execdir', '-ok', '-okdir'):
                k = j + 1
                while k < len(words) and words[k] not in (';', '+'):
                    k += 1
                if k > j + 1:
                    more += commands(shlex.join(words[j + 1:k]), note, depth + 1)
    elif prog == 'script':
        k = 1
        while k < len(words) and words[k].startswith('-') and words[k] != '--':
            w = words[k]
            if w in ('-c', '--command') and k + 1 < len(words):
                more += commands(words[k + 1], note, depth + 1)
                k += 1
            elif w.startswith('--command='):
                more += commands(w[len('--command='):], note, depth + 1)
            elif w in SCRIPT_VALUE:
                k += 1
            k += 1
        k += 1 if k < len(words) and words[k] == '--' else 0
        if k + 1 < len(words):   # script [options] file command...
            more += commands(shlex.join(words[k + 1:]), note, depth + 1)
    elif prog == 'su':   # su [user] -c 'cmd'
        for k, w in enumerate(words[1:-1], 1):
            if w in ('-c', '--command'):
                more += commands(words[k + 1], note, depth + 1)
                break
    elif prog == 'trap':
        args = words[1:]
        while args and args[0] in ('-p', '--'):
            args = args[1:]
        if len(args) > 1 and args[0] != '-' and not args[0].startswith('-'):
            more += commands(args[0], note, depth + 1)
    return more


def unreadable(cmd):
    """Why the Bash command `cmd` cannot be read (a short text), or None. A caller that stops what it cannot read
    stops it before any other check. A quote that does not close; a nest deeper than 4 levels of
    `"$( )"`, backticks, `bash -c`, `eval` or heredoc bodies; a word that cannot be split; a shell that reads its input
    from a source that is no literal (`curl x | sh`, `cat f | bash`, `base64 -d <<<x | bash`); a command word that is
    a glob that may match a guarded program; a command word built at run time on a line that has a guarded word."""
    UNREADABLE.clear()
    noted = list(NOTED)   # this look is silent: the real parse still logs its open quote
    _DEADLINE[0] = time.process_time() + WORK_BUDGET
    try:
        commands(cmd)
    except (TooComplex, RecursionError):
        UNREADABLE.insert(0, 'it is too complex to read')
    except Exception as e:   # a text that makes the reader fail is a text it cannot read
        UNREADABLE.insert(0, 'the reader failed on it (%s)' % type(e).__name__)
    finally:
        _DEADLINE[0] = None
        NOTED[:] = noted
    return UNREADABLE[0] if UNREADABLE else None


REDIR_RE = re.compile(r'(?:\d*(?:<<<|<<-?|>>|>&|<&|>\||>|<)|&>>?)')   # a redirect operator, with its file number


def word_end(s, i):
    """The index after the word that starts at s[i] (after blanks): quotes and backslashes keep a blank in the word."""
    n, q = len(s), None
    while i < n and s[i] in ' \t':
        i += 1
    start = i
    while i < n:
        c = s[i]
        if q:
            if c == '\\' and q == '"':
                i += 1
            elif c == q:
                q = None
        elif c == '\\':
            i += 1
        elif c in '\'"':
            q = c
        elif c == '$' and s[i + 1:i + 2] == "'":
            q = "'"
            i += 1
        elif c in ' \t':
            break
        i += 1
    return min(i, n) if i > start else None


def plain_word(s):
    """The text with a command word that has quotes or backslashes (`\\sudo`, `"sudo"`, `s'u'do`) written plain, as the
    shell reads it: a plain word of letters, digits and . / + - _ only; any other word stays as it is. A redirect glued to
    that word (`exec<<<x cmd`, `time>f cmd`) is set apart from it."""
    s = re.sub(r'^([A-Za-z_][\w.-]*)(?=[<>])', r'\1 ', s)
    e = word_end(s, 0)
    if not e:
        return s
    w = s[:e]
    if not re.search(r'[\\\'"]', w) or re.match(r'\w+=', w):
        return s
    t = unquoted(w)
    return t + s[e:] if re.fullmatch(r'[\w./+-]+', t) else s


def strip_redirects(part, found=None):
    """(the command with its prefixes and the redirects in front of it taken off, with their targets). `found` gets
    (operator, target word) for each one taken off. A text that is only redirects is kept. A `$'..'` word is written
    plain, and a `{a,b}` word is expanded, as the shell reads them."""
    return brace_expand(dollar_quotes(strip_leading(part, found)))


def strip_leading(part, found=None):
    s = part.strip().lstrip('(')
    while True:
        t = drop_prefix(plain_word(s))
        m = REDIR_RE.match(t)
        if m:
            e = word_end(t, m.end())
            if e and t[e:].strip():
                if found is not None:
                    found.append((m.group(), t[m.end():e].strip()))
                t = t[e:].lstrip()
        if t == s:
            return s
        s = t


def strip_prefix(part):
    """The command with its wrapping prefixes (see PREFIX_RE) and the redirects in front of it (`>f`, `2>&1`, `<in`,
    `<<EOF`, `<<<'x'`, each with its target) taken off."""
    return strip_redirects(part)

"""Shared by the Orchestrator hooks inline-guard.py and prod-guard.py (no hook entry of its own).
The app copies it next to them. Plain functions, Python 3.9, no third-party imports.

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
commands (the guards may see too much, never too little).
"""
import os, re, shlex

PREFIX_RE = re.compile(r'^(?:(?:\w+=\S*|sudo(?:\s+-[ugCDhpRrT]\s+\S+|\s+-\S+)*|time|env(?:\s+-\S+)*|nohup|exec|command(?:\s+-p)?|builtin|if|then|else|elif|do|while|until|\{|\}|!|nice(?:\s+-n\s*\d+|\s+-\d+)*|g?timeout\s+(?:-\S+\s+(?:(?=\d\S*\s+\d)\S+\s+)?)*\d\S*)\s+)*')

SHELLS = {'bash', 'sh', 'zsh'}
NOTED = []   # one parse line per hook run
WORD_END = ' \t\n;&|<>()'   # a heredoc's end word stops at a blank or one of these
NESTED_RE = re.compile(r'\$\(([^()]*)\)|`([^`]*)`')


def spaced(s):
    """The text with spaces around `<<<`, `<<` and `<<-` outside quotes, so `bash<<<"x"` splits into words."""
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


def heredoc_word(line, k):
    """(the end word of the heredoc that `<<` opens at line[k], the index after it), or None. The word is read like the
    shell reads it: quotes ('..', "..", $'..') and backslashes are taken off, so <<EOF, <<-EOF, <<'EOF', <<"EOF",
    <<\\EOF, <<E\\OF and <<$'EOF' all end at a line that is just EOF. None (not a heredoc: the body is read as commands)
    when the shell may read the word in another way: <<$"EOF", a $'..' word with a backslash, a word with $( ${ or a
    backtick, a quote that does not close on the line, and a backslash at the end of the line."""
    i, n, word, found = k + 2, line.find('\n', k), [], False
    n = len(line) if n < 0 else n
    if line[i:i + 1] == '-':
        i += 1
    while i < n and line[i] in ' \t':
        i += 1
    while i < n and line[i] not in WORD_END:
        c = line[i]
        found = True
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
    return (''.join(word), i) if found else None


def comment_at(s, i):
    """True when s[i] is a `#` that starts a comment: at the start of a word, not in `$#`, `${#x}` or `a#b`. The text is
    read as the shell reads it, with a backslash-newline joined: `a \\<newline>#b` is a comment, `a\\<newline>#b` is
    not. Not after an escaped blank (`a\\ #b` is one word), and not after `)` or a backtick (`$(x)#b` and `` `x`#b `` are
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
    if s[j] in ' \t' and j > 0 and s[j - 1] == '\\':
        return False
    return s[j] in ' \t\n;|&('


CMDLIKE = 'cpkn'   # contexts where the shell reads commands: base, $( ), backticks, ( )


def heredocs(cmd):
    """(the command without heredoc bodies, [(the line that opens it, its body)]). The text is read with a stack of
    what the shell is in (quotes, $( ), $(( )), ${ }, backticks, parens), over all lines. A `<<` is a heredoc only
    where the shell reads commands, not in quotes, a comment, `$(( ))`, `(( ))`, `$[ ]` or `${ }`; a `<<<` and a heredoc
    with no end line are left alone (the text is then read as commands). The body starts after the next new line at
    the same level, and ends at a line that is the end word, exactly (`<<-`: after leading tabs). In `$( )` a line
    that starts with the end word and `)` ends it too. Where the shell may read it another way, the text is kept as
    commands: the guards may see too much, never too little."""
    n, i, last, ls = len(cmd), 0, 0, 0
    out, found, pend, st = [], [], [], ['c']   # pend: (end word, <<-, level in the stack, inside $( )) in the order they open

    def pop():
        st.pop()
        while pend and pend[-1][2] > len(st):   # opened in a level that has ended: not read as a heredoc
            pend.pop()
    while i < n:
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
                for word, dash, _, insub in mine:
                    hit, j = None, pos   # hit: (start of the end line, where the text goes on, ended at `EOF)`)
                    while j <= n and not hit:
                        e = cmd.find('\n', j)
                        e = n if e < 0 else e
                        line = cmd[j:e]
                        t = line.lstrip('\t') if dash else line
                        if t == word:
                            hit = (j, e + 1, False)
                        elif insub and t.startswith(word + ')'):
                            hit = (j, j + len(line) - len(t) + len(word), True)
                        j = e + 1
                    if hit:
                        found.append((head, cmd[pos:hit[0] - 1] if hit[0] > pos else ''))
                        pos = hit[1]
                        if hit[2]:
                            break   # the other heredocs of this line are read as commands
                last = i = ls = min(pos, n)
                continue
        elif c == '\\':
            i += 1
        elif c == '`':
            pop() if top == 'k' else st.append('k')
        elif c == '$' and nx in ('(', '{', '[') or (c == '$' and nx in ('"', "'") and top != 'd'):
            if nx == '(':
                st.append('a' if cmd[i + 2:i + 3] == '(' else 'p')
                i += 1 + (cmd[i + 2:i + 3] == '(')
            else:
                st.append({'{': 'b', '[': 'r', '"': 'd', "'": 'e'}[nx])
                i += 1
        elif top == 'd':
            if c == '"':
                pop()
        elif c == "'":
            st.append('s')
        elif c == '"':
            st.append('d')
        elif c == '(':
            if top != 'b':
                if top in CMDLIKE and nx == '(':
                    st.append('a')
                    i += 1
                else:
                    st.append('n')
        elif c == ')':
            if top in 'np':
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
            i = n if j < 0 else j
            continue
        elif c == '<' and top in CMDLIKE and all(x in CMDLIKE for x in st) and nx == '<' and cmd[i + 2:i + 3] != '<' and cmd[i - 1:i] != '<':
            m = heredoc_word(cmd, i)
            if m:
                pend.append((m[0], cmd[i + 2:i + 3] == '-', len(st), 'p' in st))
                i = m[1]
                continue
        i += 1
    out.append(cmd[last:])
    return ''.join(out), found


def words_of(part, found=None):
    """The words of one command, without its prefixes and leading redirects (`found` gets them, see strip_redirects)."""
    try:
        return shlex.split(spaced(strip_redirects(part, found)))
    except ValueError:
        return []


def unquoted(word):
    try:
        return ' '.join(shlex.split(word))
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
        for x in w[1:] + [' '.join(w[1:])]:   # each word, and all of them as echo writes them
            out.append(x)
            if '\\n' in x:
                out.append(x.replace('\\n', '\n'))
    return out


def commands(cmd, note=None, depth=0, all_bodies=False):
    """The commands in a Bash command line, as strings. Splits at ; & | and new lines, and at ( ) and backticks
    (which open a nested command), but not inside quotes ('...', "...", $'...'). A nested command in double
    quotes ($(...) or backticks) and the text after `bash -c`, `sh -c` or `zsh -c` are split too.
    `note` is called once per run with a text when a quote is left open (the command is then not split).
    `all_bodies`: every heredoc body in the text is read as commands (the text is run by `eval` or `bash -c`)."""
    if not isinstance(cmd, str) or depth > 4:
        return []
    cmd, bodies = heredocs(cmd) if '<<' in cmd else (cmd, [])
    out, seps, buf, quote, i, n = [], [], [], None, 0, len(cmd)
    qbt = bt = False   # bt: inside backticks; qbt: the open quote began inside backticks

    def end(sep=';'):
        seg = ''.join(buf).strip()
        buf.clear()
        if seg:
            out.append(seg)
            seps.append(sep)   # '|' when a pipe follows
    while i < n:
        c = cmd[i]
        if quote:
            if c == '`' and qbt:   # the shell ends the backticks here, quote or not: read the rest as commands
                quote, bt = None, False
                end()
            else:
                buf.append(c)
                if c == '\\' and quote != "'" and i + 1 < n:
                    buf.append(cmd[i + 1])
                    i += 1
                elif c == quote:
                    quote = None
        elif c == '\\' and i + 1 < n:
            if cmd[i + 1] != '\n':   # a backslash-newline joins two lines: the shell drops it
                buf.append(c + cmd[i + 1])
            i += 1
        elif c == "'" or c == '"':
            quote, qbt = c, bt
            buf.append(c)
        elif c == '$' and cmd[i + 1:i + 2] == "'":
            quote, qbt = "'", bt
            buf.append("$'")
            i += 1
        elif comment_at(cmd, i):   # a comment runs to the end of the line; its quotes and words are text
            while i + 1 < n and cmd[i + 1] != '\n':
                i += 1
        elif c in ';|\n(`)' or (c == '&' and cmd[i - 1:i] not in ('>', '<') and cmd[i + 1:i + 2] != '>'):
            if c == '`':
                bt = not bt
            end('|' if c == '|' and cmd[i + 1:i + 2] != '|' and cmd[i - 1:i] != '|' else ';')
        else:
            buf.append(c)
        i += 1
    end()
    if quote and depth == 0 and not NOTED:   # an open quote: the command is not split, and the call is let through
        NOTED.append(1)
        if note:
            note(f'parse  unbalanced quote: {cmd[:60]!r}')
    more = []
    for head, body in bodies:   # fed to a shell (not `sh -c`), source or xargs sh -c: the body is commands; any other command: data
        if all_bodies:
            more += commands(body, note, depth + 1)
            continue
        for part in commands(head, None, depth + 1):
            w = words_of(part)
            if w and feeds_shell(w) or w and os.path.basename(w[0]) in ('source', '.'):
                more += commands(body, note, depth + 1)
                break
    feeding, m = set(), len(out)   # segments in front of a shell in a pipe: the text they write is run (echo x | bash)
    for k in range(m - 1, -1, -1):
        if k + 1 < m and seps[k] == '|' and ((k + 1) in feeding or feeds_shell(words_of(out[k + 1]))):
            feeding.add(k)
        if k in feeding or all_bodies:
            found = []
            for t in literal_text(words_of(out[k], found)) + [unquoted(tg) for op, tg in found if op.endswith('<<<')]:
                more += commands(t, note, depth + 1)
    for seg in out:
        for m in NESTED_RE.finditer(seg):
            more += commands(m.group(1) or m.group(2), note, depth + 1)
        found = []
        words = words_of(seg, found)
        if words and os.path.basename(words[0]) in SHELLS:   # <<<'cmd' bash: a here-string in front of the shell
            for op, target in found:
                if op.endswith('<<<'):
                    more += commands(unquoted(target), note, depth + 1)
        if words and os.path.basename(words[0]) == 'eval' and len(words) > 1:
            more += commands(' '.join(words[1:]), note, depth + 1, '$(' in seg or '`' in seg)
        if words and os.path.basename(words[0]) in SHELLS and '<<<' in words[1:-1]:   # bash <<< 'cmd'
            more += commands(words[words.index('<<<') + 1], note, depth + 1)
        if words and os.path.basename(words[0]) in SHELLS:
            for k, w in enumerate(words[1:-1], 1):
                if re.match(r'^-\w*c$', w):
                    more += commands(words[k + 1], note, depth + 1, '$(' in words[k + 1] or '`' in words[k + 1])
                    break
    return out + more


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


def strip_redirects(part, found=None):
    """(the command with its prefixes and the redirects in front of it taken off, with their targets). `found` gets
    (operator, target word) for each one taken off. A text that is only redirects is kept."""
    s = part.strip().lstrip('(')
    while True:
        t = PREFIX_RE.sub('', s)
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

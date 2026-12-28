"""Which files a Bash command writes, read from its text: for the skill trigger hook (skill-trigger-hook.py), which loads
the repo rules before the first change of a file in a git work tree. Not a hook; the app copies it next to the hooks.
Standard library only; it starts no program and reads no file.

writes(cmd, cwd) gives (how, absolute path) for each file that the command writes with:
- a redirect (>, >>, >|, &>) or tee;
- sed -i or perl -i, also after xargs or find -exec;
- git apply or patch (the path is the folder they work in, with a made-up name);
- python: open() with a mode that writes, write_text, write_bytes and fileinput with inplace, in a heredoc, in -c, or in
  a script that the same command wrote.
cp, mv, a formatter and a script file that was there before are not read: they are seldom an edit.

Paths are followed through cd, git -C, shell variables and for loops, and in Python through names, loops, parameters of
functions, Path and os.path. A path that stays unknown ($(mktemp), a list from a pipe) gives nothing, and a command that
cannot be read (an open quote) raises ValueError: the hook then lets the call through.
"""
import ast, itertools, os, re

# A command with none of these writes nothing that this file knows.
MAYBE = re.compile(r'>|\btee\b|\bg?sed\b|\bperl\b|\bpython|\bapply\b|\bpatch\b')
UNKNOWN = 'sttark_unknown_text'      # stands for text that only the running shell knows, such as $(mktemp)
VAR = re.compile('\ue000([A-Za-z_][A-Za-z0-9_]*)\ue001')   # a shell variable in a word, until its command is reached
NAME = re.compile(r'[A-Za-z_][A-Za-z0-9_]*')
ASSIGN = re.compile(r'([A-Za-z_][A-Za-z0-9_]*)\+?=(.*)', re.S)
PLAIN = re.compile(r'[^\s\'"\\$`#;&|()<>]+')
MOST = 40                            # values followed for one variable or path
KEYWORDS = {'then', 'do', 'else', 'elif', 'if', 'while', 'until', '!', '{', '}', 'time'}
WRAPPERS = {'sudo', 'env', 'exec', 'command', 'nice', 'caffeinate', 'nohup', 'timeout', 'gtimeout', 'uv', 'poetry'}
PYTHON = re.compile(r'^python(3(\.\d+)?)?$')
SHELLS = {'sh', 'bash', 'zsh'}
READS_FILES = {'sed', 'gsed', 'perl', 'tee', 'git', 'patch'}
XARGS_VALUE = {'-I', '-J', '-n', '-P', '-L', '-s', '-d', '-a', '-E', '-R', '-S'}


# ---------------------------------------------------------------- the shell line

class Command(object):
    def __init__(self):
        self.words, self.outs, self.body = [], [], None   # body: the text of its last heredoc or here-string


class Shell(object):
    """Reads a shell line into self.found: a Command for each simple command, in order, with '(' and ')' around those of
    a subshell or a $( )."""
    def __init__(self, text):
        self.s, self.i, self.found, self.waiting, self.stop = text, 0, [], [], ''

    def read(self, stop=''):
        """Commands up to the character `stop` (')' or '`'), or to the end of the text."""
        outer, self.stop = self.stop, stop
        self.commands(stop)
        self.stop = outer

    def commands(self, stop):
        s, cmd = self.s, Command()

        def done():
            if cmd.words or cmd.outs or cmd.body is not None:
                self.found.append(cmd)
            return Command()
        while self.i < len(s):
            c = s[self.i]
            if c == stop:
                self.i += 1
                done()
                return
            if c in ' \t\r':
                self.i += 1
            elif s.startswith('\\\n', self.i):
                self.i += 2
            elif c == '\n':
                self.i += 1
                cmd = done()
                self.heredocs()
            elif c == '#':
                end = s.find('\n', self.i)
                self.i = len(s) if end < 0 else end
            elif s.startswith('&>', self.i):
                self.i += 3 if s.startswith('&>>', self.i) else 2
                cmd.outs.append(self.target())
            elif c in ';&|':
                self.i += 1
                cmd = done()
            elif s.startswith('((', self.i) and not cmd.words:
                self.arithmetic(self.i + 2)
            elif c == '(':
                self.i += 1
                cmd = done()
                self.found.append('(')
                self.read(')')
                self.found.append(')')
            elif c == ')':   # the end of a case pattern, or one too many
                self.i += 1
                cmd = done()
            elif c in '<>' and s.startswith('(', self.i + 1):   # <( ) or >( )
                cmd.words.append(self.word())
            elif c in '<>':
                self.redirect(cmd)
            else:
                start = self.i
                w = self.word()
                if w.isdigit() and self.i < len(s) and s[self.i] in '<>' and s[start:self.i] == w:
                    self.redirect(cmd)   # 2>file: the digit names the stream
                else:
                    cmd.words.append(w)
                    if w == '[[':   # > and < compare in it
                        end = s.find(']]', self.i)
                        self.i = len(s) if end < 0 else end + 2
        if stop:
            raise ValueError('no closing ' + stop)
        done()

    def arithmetic(self, start):
        end = self.s.find('))', start)
        if end < 0:
            raise ValueError('no closing ))')
        self.i = end + 2

    def target(self):
        while self.i < len(self.s) and self.s[self.i] in ' \t':
            self.i += 1
        return self.word()

    def redirect(self, cmd):
        s = self.s
        op = re.compile(r'<<<|<<-?|<>|<&|<|>>|>\||>&|>').match(s, self.i).group(0)
        self.i += len(op)
        if op in ('<<', '<<-'):
            while self.i < len(s) and s[self.i] in ' \t':
                self.i += 1
            start = self.i
            mark = self.word()
            self.waiting.append((cmd, mark, op == '<<-', not re.search(r'[\'"\\]', s[start:self.i])))
            return
        w = self.target()
        if op == '<<<':
            cmd.body = w
        elif op[0] == '>' and not (op == '>&' and re.match(r'^(\d+-?|-)$', w)):
            cmd.outs.append(w)

    def heredocs(self):
        """The bodies of the heredocs of the line that ended."""
        for cmd, mark, tabs, open_ in self.waiting:
            lines = []
            while self.i < len(self.s):
                end = self.s.find('\n', self.i)
                end = len(self.s) if end < 0 else end
                line = self.s[self.i:end]
                self.i = end + 1
                if (line.lstrip('\t') if tabs else line) == mark:
                    break
                lines.append(line)
            text = '\n'.join(lines)
            if open_:   # the shell puts its variables in
                text = re.sub(r'\$(?:\{([A-Za-z_]\w*)\}|([A-Za-z_]\w*))',
                              lambda m: '\ue000%s\ue001' % (m.group(1) or m.group(2)), text)
            cmd.body = text
        self.waiting = []

    def word(self):
        """One word, with its quotes taken off; a variable stays marked (VAR), other expansions are UNKNOWN."""
        s, out = self.s, []
        while self.i < len(s):
            c = s[self.i]
            m = PLAIN.match(s, self.i)
            if m:
                out.append(m.group(0))
                self.i = m.end()
            elif c == self.stop:
                break
            elif c == '#' and out:
                out.append(c)
                self.i += 1
            elif c == "'":
                end = s.find("'", self.i + 1)
                if end < 0:
                    raise ValueError('no closing quote')
                out.append(s[self.i + 1:end])
                self.i = end + 1
            elif c == '"':
                self.i += 1
                out.append(self.quoted())
            elif c == '\\':
                out.append('' if s.startswith('\\\n', self.i) else s[self.i + 1:self.i + 2])
                self.i += 2
            elif c in '$`':
                out.append(self.expansion())
            elif c in '<>' and not out and s.startswith('(', self.i + 1):
                self.i += 2
                self.sub(')')
                out.append(UNKNOWN)
            elif c == '(' and out and out[-1].endswith('='):   # an array: a=(x y)
                self.i += 1
                depth = Shell(s)
                depth.i = self.i
                depth.read(')')
                self.i = depth.i
                out.append(' '.join(w for f in depth.found if isinstance(f, Command) for w in f.words))
            else:
                break
        return ''.join(out)

    def quoted(self):
        s, out = self.s, []
        while self.i < len(s):
            c = s[self.i]
            if c == '"':
                self.i += 1
                return ''.join(out)
            if c == '\\' and self.i + 1 < len(s):
                n = s[self.i + 1]
                out.append('' if n == '\n' else n if n in '$`"\\' else c + n)
                self.i += 2
            elif c in '$`':
                out.append(self.expansion())
            else:
                m = re.compile(r'[^"\\$`]+').match(s, self.i)
                out.append(m.group(0))
                self.i = m.end()
        raise ValueError('no closing quote')

    def sub(self, stop):
        self.found.append('(')
        waiting, self.waiting = self.waiting, []
        self.read(stop)
        self.waiting = waiting
        self.found.append(')')

    def expansion(self):
        s = self.s
        if s[self.i] == '`':
            self.i += 1
            self.sub('`')
            return UNKNOWN
        if s.startswith('$((', self.i):
            self.arithmetic(self.i + 3)
            return UNKNOWN
        if s.startswith('$(', self.i):
            self.i += 2
            start = self.i
            self.sub(')')
            inner = s[start:self.i - 1].strip()
            return '\ue000PWD\ue001' if inner in ('pwd', 'git rev-parse --show-toplevel') else UNKNOWN
        if s.startswith('${', self.i):
            end, depth = self.i + 2, 1
            while end < len(s) and depth:
                depth += {'{': 1, '}': -1}.get(s[end], 0)
                end += 1
            inner = s[self.i + 2:end - 1]
            self.i = end
            m = NAME.match(inner)
            return '\ue000%s\ue001' % inner if m and m.group(0) == inner else UNKNOWN
        m = NAME.match(s, self.i + 1)
        if m:
            self.i = m.end()
            return '\ue000%s\ue001' % m.group(0)
        self.i += 1
        if self.i < len(s) and (s[self.i].isdigit() or s[self.i] in '@*#?$!-'):   # $1, $@, $?
            self.i += 1
            return UNKNOWN
        return '$'


# ---------------------------------------------------------------- what each command writes

class Run(object):
    """Goes through the commands of a line in order, with the folder and the variables as they are at each."""
    def __init__(self, cwd, env):
        self.cwd, self.env, self.before, self.scripts = cwd, env, cwd, {}

    def values(self, word):
        """What a word can be: one text for each value of its variables ([] when one of them is not known)."""
        out = [word]
        for name in dict.fromkeys(VAR.findall(word)):
            got = [self.cwd or UNKNOWN] if name == 'PWD' else self.env.get(name)
            if got is None:
                got = [os.environ.get(name, UNKNOWN)]
            out = [w.replace('\ue000%s\ue001' % name, v) for w in out for v in got][:MOST]
        return out

    def paths(self, word):
        return [p for p in (self.path(v) for v in self.values(word)) if p]

    def path(self, text, base=None):
        base = base or self.cwd
        text = os.path.expanduser(text)
        if not text or text.startswith(UNKNOWN) or '\n' in text or not (base or os.path.isabs(text)):
            return ''
        text = text.replace(UNKNOWN, '*')   # a part of the name only: the folder is known
        return os.path.normpath(os.path.join(base or '/', text))

    def go(self, text):
        sh = Shell(text)
        sh.read()
        saved = []
        for c in sh.found:
            if c == '(':
                saved.append((self.cwd, dict(self.env)))
            elif c == ')':
                self.cwd, self.env = saved.pop()
            else:
                for one in self.command(c):
                    yield one

    def command(self, c):
        words = list(c.words)
        while words and words[0] in KEYWORDS:
            words.pop(0)
        if words and words[0] in ('export', 'local', 'readonly', 'declare', 'typeset'):
            words = [w for w in words[1:] if not w.startswith('-')]
        while words and ASSIGN.match(words[0]):
            name, value = ASSIGN.match(words.pop(0)).groups()
            self.env[name] = self.values(value)
        if len(words) > 2 and words[0] == 'for' and words[2] == 'in':
            self.env[words[1]] = [v for w in words[3:] for v in self.values(w)][:MOST] or [UNKNOWN]
            return
        if words and words[0] == 'read':
            for w in words[1:]:
                self.env[w] = [UNKNOWN]
        for out in c.outs:
            for p in self.paths(out):
                if c.body is not None and words[:1] == ['cat']:
                    self.scripts[p] = c.body
                yield '>', p
        words = [self.values(w)[0] if VAR.search(w) else w for w in words[:1]] + words[1:]
        while words and os.path.basename(words[0]) in WRAPPERS:   # sudo -u x, timeout 60, uv run --with y
            n = next((n for n, w in enumerate(words) if n and self.known(w)), None)
            if n is None:
                return
            words = words[n:]
        if not words:
            return
        for one in self.program(os.path.basename(words[0]), words[1:], c):
            yield one

    @staticmethod
    def known(word):
        w = os.path.basename(word)
        return w in READS_FILES or w in SHELLS or bool(PYTHON.match(w)) or w in ('xargs', 'find')

    def program(self, name, args, c, piped=None):
        """What one program writes. piped: the folder of the files that xargs or find gives it."""
        if name in ('cd', 'pushd'):
            to = next((a for a in args if not a.startswith('-') or a == '-'), '~')
            now = self.cwd
            self.cwd = self.before if to == '-' else (self.paths(to) or [None])[0]
            self.before = now
        elif name == 'popd':
            self.cwd, self.before = self.before, self.cwd
        elif name == 'tee':
            for a in args:
                if not a.startswith('-'):
                    for p in self.paths(a):
                        yield 'tee', p
        elif name in ('sed', 'gsed', 'perl'):
            files = in_place(name, args)
            for a in files or []:
                for p in self.paths(a) if '{}' not in a else []:
                    yield name + ' -i', p
            if files is not None and piped:
                yield name + ' -i', os.path.join(piped, 'file')
        elif name == 'git':
            at = self.cwd
            while args and args[0].startswith('-'):
                if args[0] == '-C' and len(args) > 1:
                    at = (self.paths(args[1]) or [None])[0]
                args = args[2 if args[0] in ('-C', '-c') else 1:]
            if args[:1] == ['apply'] and at and not ({'--check', '--stat', '--numstat', '--summary', '--cached'} & set(args)):
                yield 'git apply', os.path.join(at, 'file')
        elif name == 'patch':
            at = self.cwd
            if '-d' in args[:-1]:
                at = (self.paths(args[args.index('-d') + 1]) or [None])[0]
            if at and not ({'--dry-run', '-C', '--check', '--version', '--help'} & set(args)):
                yield 'patch', os.path.join(at, 'file')
        elif PYTHON.match(name):
            for one in self.python(args, c):
                yield one
        elif name in SHELLS:
            n = next((n for n, a in enumerate(args) if re.match(r'^-[a-z]*c$', a)), None)
            text = args[n + 1] if n is not None and n + 1 < len(args) else c.body if not [
                a for a in args if not a.startswith('-')] else None
            if text:
                inner = Run(self.cwd, dict(self.env))
                for one in inner.go(self.filled(text)):
                    yield one
        elif name == 'xargs':
            while args and args[0].startswith('-'):
                args = args[2 if args[0] in XARGS_VALUE else 1:]
            if args and os.path.basename(args[0]) in ('sed', 'gsed', 'perl') and self.cwd:
                for one in self.program(os.path.basename(args[0]), args[1:], c, self.cwd):
                    yield one
        elif name == 'find':
            n = next((n for n, a in enumerate(args) if a in ('-exec', '-execdir', '-ok')), None)
            if n is not None and args[n + 1:] and os.path.basename(args[n + 1]) in ('sed', 'gsed', 'perl'):
                root = next((a for a in args[:n] if not a.startswith('-')), '.')
                inner = list(itertools.takewhile(lambda a: a not in (';', '+'), args[n + 2:]))
                for p in self.paths(root):
                    for one in self.program(os.path.basename(args[n + 1]), inner, c, p):
                        yield one

    def filled(self, text):
        return VAR.sub(lambda m: self.values(m.group(0))[0] if self.values(m.group(0)) else UNKNOWN, text)

    def python(self, args, c):
        code, rest = c.body, []
        for n, a in enumerate(args):
            if re.match(r'^-[A-Za-z]*c$', a):
                code, rest = (args[n + 1] if n + 1 < len(args) else ''), args[n + 2:]
                break
            if a == '-' or not a.startswith('-'):
                rest = args[n + 1:]
                if a != '-':
                    code = next((self.scripts[p] for p in self.paths(a) if p in self.scripts), None)
                break
            if a in ('-m', '--version'):
                return
        if not code or not re.search(r'open|write_|fileinput', code):
            return
        for p in Python(self.filled(code), [self.filled(a) for a in rest]).writes():
            p = self.path(p)
            if p:
                yield 'python write', p


def in_place(name, args):
    """The files that sed or perl changes in place, or None when it does not (no -i)."""
    inplace, script, files, skip = False, False, [], False
    takes = {'perl': 'eE'}.get(name, 'ef')    # letters with a script after them
    for n, a in enumerate(args):
        if skip:
            skip = False
        elif a.startswith('--'):
            inplace = inplace or a.startswith('--in-place')
            script = script or a.startswith(('--expression', '--file'))
        elif a.startswith('-') and len(a) > 1:
            for k, letter in enumerate(a[1:], 2):
                if letter == 'i':                    # what comes after it is the ending of the copy
                    inplace = True
                    skip = args[n + 1:n + 2] == ['']   # -i '' on a Mac
                    break
                if letter in takes:
                    script, skip = True, k == len(a)
                    break
                if name == 'perl' and letter in 'MmIF':
                    break
        elif not script:
            script = True
        else:
            files.append(a)
    return files if inplace else None


# ---------------------------------------------------------------- what Python code writes

class Python(object):
    """The paths that a piece of Python code writes, as texts. Names are followed to each value that the code gives them
    (an assignment, a loop, the arguments of a call), so `def edit(p): open(p, 'w')` with edit('cli.py') gives cli.py."""
    def __init__(self, code, args):
        self.args, self.names, self.busy, self.calls = args, {}, set(), []
        try:
            tree = ast.parse(code)
        except (SyntaxError, ValueError, RecursionError):   # newer Python than this one, or a part the shell fills in
            self.calls, self.plain = None, code
            return
        functions, base = {}, []
        for n in ast.walk(tree):
            if isinstance(n, ast.Assign):
                for t in n.targets:
                    self.bind(t, n.value, ())
                    if isinstance(t, ast.Name) and isinstance(n.value, ast.Lambda):
                        functions[t.id] = n.value
            elif isinstance(n, (ast.AnnAssign, ast.NamedExpr)) and n.value is not None:
                self.bind(n.target, n.value, ())
            elif isinstance(n, (ast.For, ast.comprehension)):
                self.bind(n.target, n.iter, ('each',))
            elif isinstance(n, ast.FunctionDef):
                functions[n.name] = n
            elif isinstance(n, ast.Call):
                self.calls.append(n)
        for n in self.calls:
            f = functions.get(n.func.id) if isinstance(n.func, ast.Name) else None
            if f:
                for a, v in zip(f.args.args, n.args):
                    self.bind(a, v.value, ('each',)) if isinstance(v, ast.Starred) else self.bind(a, v, ())
                for k in n.keywords:
                    if k.arg:
                        self.names.setdefault(k.arg, []).append((k.value, ()))
            elif dotted(n.func) == 'os.chdir' and n.args:
                base += self.values(n.args[0])
        self.base = base[-1] if base else ''

    def bind(self, target, value, how):
        """The name in target gets value, or with how a part of it: 'each' one of its items, a number that item."""
        if isinstance(target, (ast.Name, ast.arg)):
            self.names.setdefault(getattr(target, 'id', None) or target.arg, []).append((value, how))
        elif isinstance(target, (ast.Tuple, ast.List)):
            for n, t in enumerate(target.elts):
                self.bind(t.value if isinstance(t, ast.Starred) else t, value, how + (n,))

    def parts(self, node, how):
        """The nodes that a part of a value can be."""
        if not how:
            return [node]
        if isinstance(node, ast.Name):
            if node.id in self.busy:
                return []
            self.busy.add(node.id)
            try:
                return [x for v, h in self.names.get(node.id, []) for x in self.parts(v, h + how)][:MOST]
            finally:
                self.busy.discard(node.id)
        first, rest = how[0], how[1:]
        if dotted(getattr(node, 'value', None)) == 'sys.argv' and isinstance(node.slice, ast.Slice):   # sys.argv[1:]
            low = getattr(node.slice.lower, 'value', 0) or 0
            got = [ast.Constant(a) for n, a in enumerate(self.args, 1 - low) if n == first or first == 'each']
        elif isinstance(node, (ast.Tuple, ast.List, ast.Set)):
            got = node.elts if first == 'each' else node.elts[first:first + 1]
        elif isinstance(node, ast.Dict):
            got = [k for k in node.keys if k is not None] if first == 'each' else node.values if first == 'value' else []
        elif isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == 'items' and \
                first == 'each' and rest:
            return self.parts(node.func.value, ('each',) + rest[1:]) if rest[0] == 0 else []
        elif isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.args and \
                node.func.id in ('sorted', 'list', 'set', 'tuple', 'reversed'):
            return self.parts(node.args[0], how)
        elif isinstance(node, ast.Call) and first == 'each' and not rest and (
                dotted(node.func) in ('glob.glob', 'glob.iglob', 'glob') or
                isinstance(node.func, ast.Attribute) and node.func.attr in ('glob', 'rglob', 'iterdir', 'split')):
            return [node]
        else:
            return []
        return [x for g in got for x in self.parts(g, rest)][:MOST]

    @staticmethod
    def mix(put, *lists):
        """The parts of a path put together. A part that is not known is a '*', but not the first: the folder."""
        if not lists or not lists[0]:
            return []
        return [put(x) for x in itertools.islice(itertools.product(lists[0], *[x or ['*'] for x in lists[1:]]), MOST)]

    def values(self, node):
        """Each text that an expression can be, as far as the code says; [] when it does not."""
        v = self.values
        if isinstance(node, ast.Constant):
            return [node.value] if isinstance(node.value, str) else [str(node.value)] if isinstance(node.value, int) else []
        if isinstance(node, ast.Name):
            if node.id in self.busy:
                return []
            self.busy.add(node.id)
            try:
                found = [x for value, how in self.names.get(node.id, []) for x in self.parts(value, how)]
                return list(dict.fromkeys(x for n in found[:MOST] for x in v(n)))[:MOST]
            finally:
                self.busy.discard(node.id)
        if isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Add, ast.Div)):
            return self.mix(''.join if isinstance(node.op, ast.Add) else joined, v(node.left), v(node.right))
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Mod):
            right = node.right.elts if isinstance(node.right, ast.Tuple) else [node.right]
            try:
                return [f % x for f in v(node.left) for x in itertools.islice(itertools.product(*map(v, right)), MOST)]
            except (TypeError, ValueError):
                return []
        if isinstance(node, ast.JoinedStr):
            return self.mix(''.join, *[v(x.value if isinstance(x, ast.FormattedValue) else x) for x in node.values])
        if isinstance(node, ast.IfExp):
            return v(node.body) + v(node.orelse)
        if isinstance(node, ast.Attribute) and node.attr == 'parent':
            return [os.path.dirname(x) or '.' for x in v(node.value)]
        if isinstance(node, ast.Subscript):
            i = getattr(node.slice, 'value', node.slice)   # Python 3.8 has an Index around it
            i = i.value if isinstance(i, ast.Constant) else i
            of = dotted(node.value)
            if of == 'sys.argv':
                return self.args[i - 1:i] if isinstance(i, int) and i > 0 else []
            if of == 'os.environ' and isinstance(i, str):
                return [os.environ[i]] if i in os.environ else []
            return [x for n in self.parts(node.value, (i if isinstance(i, int) and i >= 0 else 'value',)) for x in v(n)]
        if isinstance(node, ast.Call):
            return self.called(node)
        return []

    def called(self, node):
        v, name = self.values, dotted(node.func)
        last = node.func.attr if isinstance(node.func, ast.Attribute) else name
        if name in ('os.path.join', 'Path', 'pathlib.Path', 'PurePath') and node.args:
            return self.mix(joined, *map(v, node.args))
        if name in ('str', 'os.fspath', 'os.path.abspath', 'os.path.realpath', 'os.path.normpath', 'os.path.expanduser',
                    'os.path.expandvars', 'glob.glob', 'glob.iglob', 'glob') and node.args:
            return [os.path.expanduser(x) for x in v(node.args[0])]
        if name == 'os.path.dirname' and node.args:
            return [os.path.dirname(x) or '.' for x in v(node.args[0])]
        if name in ('os.getcwd', 'Path.cwd', 'pathlib.Path.cwd'):
            return ['.']
        if name in ('Path.home', 'pathlib.Path.home'):
            return [os.path.expanduser('~')]
        if name in ('os.environ.get', 'os.getenv') and node.args:
            return [os.environ[x] for x in v(node.args[0]) if x in os.environ] or (v(node.args[1]) if node.args[1:] else [])
        if isinstance(node.func, ast.Attribute):
            of = node.func.value
            if last in ('resolve', 'absolute', 'expanduser', 'as_posix', 'iterdir', 'strip'):
                return [os.path.expanduser(x) for x in v(of)]
            if last in ('joinpath', 'glob', 'rglob'):
                return self.mix(joined, v(of), *map(v, node.args))
            if last in ('with_suffix', 'with_name'):
                return [os.path.join(os.path.dirname(x), '*') for x in v(of)]
            if last == 'split' and not node.args:
                return [w for x in v(of) for w in x.split()][:MOST]
        return []

    def writes(self):
        if self.calls is None:
            return self.plain_writes()
        out = []
        for n in self.calls:
            name = dotted(n.func)
            last = n.func.attr if isinstance(n.func, ast.Attribute) else name
            if last == 'open':
                path_first = name in ('open', 'io.open', 'codecs.open', 'gzip.open')
                mode = next((k.value for k in n.keywords if k.arg == 'mode'), None) or \
                    next(iter(n.args[1:2] if path_first else n.args[:1]), None)
                of = n.args[0] if path_first and n.args else n.func.value if not path_first else None
                if of is not None and isinstance(mode, ast.Constant) and re.search(r'^[rwaxbt+U]*$', str(mode.value)) and \
                        re.search(r'[wax+]', str(mode.value)):
                    out += self.values(of)
            elif last in ('write_text', 'write_bytes') and isinstance(n.func, ast.Attribute):
                out += self.values(n.func.value)
            elif name in ('fileinput.input', 'fileinput.FileInput') and n.args and any(k.arg == 'inplace' for k in n.keywords):
                out += self.values(n.args[0]) + [x for p in self.parts(n.args[0], ('each',)) for x in self.values(p)]
        return [os.path.join(self.base, x) if self.base else x for x in dict.fromkeys(out)]

    def plain_writes(self):
        """For code that ast cannot read: a text or a name with one text as the path of open() or Path().write_text."""
        text = self.plain
        names = {}
        for m in re.finditer(r'(?m)(?:^|;)\s*(\w+)\s*=\s*(?:Path\()?([\'"])([^\'"\n]+)\2', text):
            names.setdefault(m.group(1), []).append(m.group(3))
        out = []
        for m in re.finditer(r'\bopen\(\s*(?:([\'"])([^\'"\n]+)\1|(\w+))\s*,\s*[\'"][wax]', text):
            out += [m.group(2)] if m.group(2) else names.get(m.group(3), [])
        for m in re.finditer(r'(?:\bPath\(\s*([\'"])([^\'"\n]+)\1\s*\)|\b(\w+))\.write_(?:text|bytes)\(', text):
            out += [m.group(2)] if m.group(2) else names.get(m.group(3), [])
        return out


def joined(parts):
    return os.path.join(*parts)


def dotted(node):
    """'os.path.join' for that expression, '' for one that is not names with dots."""
    out = []
    while isinstance(node, ast.Attribute):
        out.append(node.attr)
        node = node.value
    return '.'.join([node.id] + out[::-1]) if isinstance(node, ast.Name) else ''


# ---------------------------------------------------------------- the door

def writes(cmd, cwd):
    """(how, absolute path) for each file that a Bash command writes, as far as its text says."""
    if not isinstance(cmd, str) or not MAYBE.search(cmd):
        return
    for one in Run(cwd if isinstance(cwd, str) and cwd else None, {}).go(cmd):
        yield one

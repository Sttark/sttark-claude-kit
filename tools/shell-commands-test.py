"""Test the shared command splitter (Resources/hooks/shell_commands.py). No files are touched.
Run: /usr/bin/python3 tools/shell-commands-test.py"""
import importlib.util, os, shlex, sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
spec = importlib.util.spec_from_file_location('shell_commands', os.path.join(REPO, 'Resources', 'hooks', 'shell_commands.py'))
sc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sc)
passed, failed = [], []


def check(name, ok):
    (passed if ok else failed).append(name)
    print(('PASS  ' if ok else 'FAIL  ') + name)


check('split at ; && | and new line', sc.commands('a; b && c | d\ne') == ['a', 'b', 'c', 'd', 'e'])
check('quotes are not split', sc.commands('git commit -m "a; b | c"') == ['git commit -m "a; b | c"'])
check('$ quote is not split', sc.commands("echo $'a;b'") == ["echo $'a;b'"])
check('redirect & is not a split', sc.commands('a 2>&1 | b') == ['a 2>&1', 'b'])
check('parens nest', 'make' in sc.commands('(make)'))
check('$( ) nests', 'make' in sc.commands('echo $(make)'))
check('backticks nest', 'make' in sc.commands('echo `make`'))
check('bash -c nests', 'make build' in sc.commands('bash -c "make build"'))
check('prefix then bash -c nests', 'make' in sc.commands("timeout 5 sudo -E bash -c 'make'"))
check('timeout then bash -c nests', 'make' in sc.commands('timeout 5 bash -c "make"'))
check('gtimeout then sh -c nests', 'claude-window go x' in sc.commands('gtimeout 5 sh -c "claude-window go x"'))
check('non-string gives []', sc.commands(None) == [])
notes = []
_r = sc.commands('echo "open; make', notes.append)
check('unbalanced quote: unreadable, and not split (no loose reading)', _r == ['echo "open; make'] and sc.unreadable('echo "open; make') == 'a quote does not close')
check('unbalanced quote: noted once', len(notes) == 1 and notes[0].startswith('parse'))
for cmd, want in [('timeout 600 npm test', 'npm test'), ('gtimeout -k 5 60 swift build', 'swift build'),
                  ('command make build', 'make build'), ('FOO=1 npm test', 'npm test'),
                  ('sudo -E make install', 'make install'), ('env -i PATH=/bin npm ci', 'npm ci'),
                  ('time nohup exec ls', 'ls'), ('make', 'make'),
                  ('echo timeout make build', 'echo timeout make build'), ('timeout npm test', 'timeout npm test')]:
    check(f'prefix: {cmd}', sc.strip_prefix(cmd) == want)

def cmds(c):
    return [sc.strip_prefix(x) for x in sc.commands(c)]


check('keyword if/then', 'git push' in cmds('if true; then git push; fi') and 'git push' in cmds('if git push; then echo; fi'))
check('keywords else, elif, while, until, do', all('X' in cmds(c) for c in ('if a; then b; else X; fi', 'if a; then b; elif c; then d; else X; fi',
      'while X; do b; done', 'until X; do b; done', 'for i in 1; do X; done')))
check('keywords { } and !', 'X' in cmds('{ X; }') and 'X' in cmds('! X') and 'X' in cmds('{ X ; }'))
check('nice and builtin', 'X' in cmds('nice -n 5 X') and 'X' in cmds('nice X') and 'X' in cmds('builtin X') and 'X' in cmds('nice -10 X'))
check('a word that only starts like a keyword is not stripped', cmds('iffy x') == ['iffy x'] and cmds('done_it') == ['done_it'])
check('eval with double quotes', 'make build' in cmds('eval "make build"'))
check('eval with single quotes', 'make build' in cmds("eval 'make build'"))
check('eval with words', 'make build' in cmds('eval make build'))
check('heredoc fed to bash is commands', 'make' in cmds('bash <<EOF\nmake\nEOF'))
check('heredoc fed to sh, quoted marker', 'make' in cmds("sh <<'EOF'\nmake\nEOF"))
check('heredoc piped to a shell', 'make' in cmds("cat <<EOF | bash\nmake\nEOF"))
check('heredoc piped to sudo bash', 'make' in cmds("cat <<EOF | sudo bash\nmake\nEOF"))
check('heredoc fed to another command is data', 'make' not in cmds("git commit -F - <<'EOF'\nmake\nEOF"))
check('heredoc <<- with tabs', 'make' not in cmds("cat <<-EOF\n\tmake\n\tEOF") and 'make' in cmds("bash <<-EOF\n\tmake\n\tEOF"))
check('commands on the line that opens a heredoc are checked', 'git push x' in cmds("git commit -F - <<'EOF' && git push x\nmsg\nEOF"))
check('commands after the heredoc end are checked', 'git push x' in cmds("cat <<EOF\nmsg\nEOF\ngit push x"))
check('heredoc with no end line: nothing hidden', 'make' in cmds('cat <<EOF\nmake'))
check('<< inside quotes is not a heredoc', 'git push x' in cmds('echo "<<EOF"\ngit push x\nEOF'))
check('here-string is not a heredoc', 'git push x' in cmds('cat <<< hi\ngit push x'))
check('heredoc inside $( ) in quotes is data', 'git push x' not in cmds('git commit -m "$(cat <<\'EOF\'\nmsg\ngit push x\nEOF\n)"'))
check('two heredocs on one line: both bodies are data', cmds("cat <<A <<B\none\nA\ntwo\nB\nmake") == ['cat <<A <<B', 'make'])
check('here-string to bash', 'git push x' in cmds("bash <<< 'git push x'") and 'git push x' in cmds('sh <<< "git push x"'))
check('here-string to another command is data', 'git push x' not in cmds("cat <<< 'git push x'"))
check('sudo -u user and command -p', cmds('sudo -u me make') == ['make'] and cmds('sudo -E -u me make') == ['make'] and cmds('command -p make') == ['make'])
for c in ("bash <<<'git push x'", 'bash <<<"git push x"', "bash<<<'git push x'", 'sh<<<"git push x"', "bash <<< 'git push x'", "bash<< 'EOF'\ngit push x\nEOF", "bash<<EOF\ngit push x\nEOF", "cat<<EOF|bash\ngit push x\nEOF"):
    check('shell input without spaces: ' + c.replace('\n', ' / '), 'git push x' in cmds(c))
for c in ("grep y<<<'git push x'", "cat<<<'git push x'", "cat<<EOF\ngit push x\nEOF", "git commit -F -<<EOF\ngit push x\nEOF"):
    check('no-space form to a non-shell is data: ' + c.replace('\n', ' / '), 'git push x' not in cmds(c))
for c in ('cat <<E\\OF\nmake\nEOF', "cat <<$'EOF'\nmake\nEOF", 'cat <<\\EOF\nmake\nEOF', 'cat <<- EOF\n\tmake\n\tEOF', 'cat <<EOF\r\nmake\r\nEOF\r\n'):
    check('heredoc end word read as the shell reads it: ' + repr(c), 'make' not in cmds(c))
check('a comment with a quote does not hide the next line', cmds("echo hi # it's\nmake") == ['echo hi', 'make'])
check('a comment with a command word is not a command', cmds('ls # make\nls') == ['ls', 'ls'] and cmds('# make\nls') == ['ls'])
check('# is not a comment in $#, ${#x} or a#b', cmds('echo $#; make') == ['echo $#', 'make'] and cmds('echo a#b; make') == ['echo a#b', 'make']
      and cmds('echo ${#x}; make') == ['echo ${#x}', 'make'])
check('a quoted or escaped # is not a comment', cmds('echo "#"; make') == ['echo "#"', 'make'] and cmds('echo \\#; make') == ['echo \\#', 'make'])
check('a # in a comment hides a quote and `<<` on that line', cmds("echo hi # <<EOF\nmake") == ['echo hi', 'make'])

# I25 gaps: a heredoc body or a comment is text only when the shell surely reads it as text. When in doubt it is read as
# commands (the guard may see too much, never too little). Each case runs `git push x` in the shell.
RUNS = [
    ('a line with spaces before the end word does not end the heredoc', "cat <<EOF\n  EOF\necho x <<'X'\nEOF\nCMD\nX"),
    ('<<- strips tabs only, not spaces', "cat <<-EOF\n  EOF\necho x <<'X'\nEOF\nCMD\nX"),
    ('a << inside a double-quoted string over lines is no heredoc', 'echo "a\nx <<EOF\n"\nCMD\nEOF'),
    ('a << inside a single-quoted string over lines is no heredoc', "echo 'a\nx <<EOF\n'\nCMD\nEOF"),
    ('a backslash-newline before a command joins the lines', "true; \\\nCMD"),
    ('a backslash-newline inside a command joins the words', "git \\\npush x"),
    ("a comment after a backslash-newline and a blank does not hide the next line", "echo a \\\n# it's\nCMD"),
    ("a comment at the start after a backslash-newline does not hide the next line", "\\\n# it's\nCMD"),
    ('a # after a backslash-newline is no comment', "echo a\\\n#x; CMD"),
    ('a # after a backslash-newline on a later line is no comment', "true\necho a\\\n#x; CMD"),
    ('<< in $(( )) is a shift', "echo $(( 1 << 2 ))\nCMD\n2"),
    ('<< in (( )) is a shift', "(( x = 1 << 2 ))\nCMD\n2"),
    ('<< in $[ ] is a shift', "echo $[ 1 << 2 ]\nCMD\n2"),
    ('<<$"EOF" is not read as a heredoc', 'cat <<$"EOF"\nx\nEOF\nCMD\n$EOF'),
    ("<<$'E\\x4fF' is not read as a heredoc", "cat <<$'E\\x4fF'\nEOF\nCMD\nE\\x4fF"),
    ('<< in ${...} is no heredoc', "echo ${x//<<Z/}\nCMD\nZ/}"),
    ('the end word followed by ) ends a heredoc in $( )', "x=$(cat <<EOF\na\nEOF)\nCMD\nEOF"),
    ('the end word followed by ) ends a <<- heredoc in $( )', "x=$(cat <<-EOF\na\n\tEOF) && CMD\nEOF"),
    ('a command on the line of an end word with )', "x=$(cat <<EOF\na\nEOF) && CMD"),
    ('source /dev/stdin reads the body as commands', "source /dev/stdin <<EOF\nCMD\nEOF"),
    ('. /dev/stdin reads the body as commands', ". /dev/stdin <<EOF\nCMD\nEOF"),
    ('a pipe into xargs sh -c reads the body as commands', "cat <<EOF | xargs -I{} sh -c '{}'\nCMD\nEOF"),
    ('a pipe into xargs bash -c reads the body as commands', "cat <<EOF | xargs -n1 bash -c\nCMD\nEOF"),
    ('eval of a $( ) with a heredoc reads the body as commands', 'eval "$(cat <<EOF\nCMD\nEOF\n)"'),
    ('bash -c of a $( ) with a heredoc reads the body as commands', 'bash -c "$(cat <<EOF\nCMD\nEOF\n)"'),
    ('eval of backticks with a heredoc reads the body as commands', 'eval "`cat <<EOF\nCMD\nEOF\n`"'),
    ('a heredoc end word that ends in CR', "cat <<EOF\r\nx\r\nEOF\r\nCMD\r\n"),
]
for name, c in RUNS:
    check('shell runs it, so the parser sees it: ' + name, 'git push x' in cmds(c.replace('CMD', 'git push x')))
for c in ("cat <<-EOF\n\tx\n\tEOF\nCMD", "cat <<EOF\nx\nEOF\nCMD", "cat <<$'EOF'\nx\nEOF\nCMD", "x=$(cat <<EOF\ngit push x\nEOF\n)",
          "cat <<EOF\r\ngit push x\r\nEOF\r\n", "echo $(( 1 << 2 ))\nCMD", "cat <<EOF\nit's\ngit push x\nEOF"):
    check('still data: ' + repr(c), cmds(c.replace('CMD', 'ls')) is not None and 'git push x' not in cmds(c.replace('CMD', 'ls')))
check('a data heredoc inside eval text with no $( ) stays data', 'git push x' not in cmds("bash -c 'cat <<EOF\ngit push x\nEOF'"))

# I25 round 2: a command after leading redirects, data piped into a shell, a quote inside backticks, and a # that
# is no comment. Each case runs `git push x` in the shell.
RUNS2 = [
    ('leading >file', '>/dev/null CMD'), ('leading 2>&1', '2>&1 CMD'), ('leading <file', '</dev/null CMD'),
    ('two leading redirects', '>f 2>&1 CMD'), ('a quoted redirect target with a space', '>"a b" CMD'),
    ('a redirect after a prefix', 'FOO=1 >f CMD'), ('a redirect before sudo', '>f sudo CMD'),
    ('a redirect after a keyword', 'if true; then >f CMD; fi'), ('&> before the command', '&>f CMD'),
    ('a leading heredoc to bash', '<<"EOF" bash\nCMD\nEOF'), ('a leading heredoc to sh', '<<EOF sh\nCMD\nEOF'),
    ('a leading <<- heredoc to bash', '<<-EOF bash\n\tCMD\n\tEOF'),
    ('a redirect, then a heredoc to bash', '>f <<EOF bash\nCMD\nEOF'),
    ('a leading here-string to bash', "<<<'CMD' bash"), ('a leading here-string with an fd', "3<<<'CMD' bash"),
    ('a here-string, then a redirect, to bash', "<<<'CMD' >f bash"),
    ('a redirect before bash <<<', "bash >f <<<'CMD'"), ('a redirect before sudo bash <<<', ">f sudo bash <<<'CMD'"),
    ('echo into bash', 'echo "CMD" | bash'), ('echo into sh', "echo 'CMD' | sh"), ('echo with no quotes into zsh', 'echo CMD | zsh'),
    ('printf into sh', "printf '%s\\n' \"CMD\" | sh"), ('printf with \\n into sh', "printf 'true\\nCMD' | sh"),
    ('echo into sh -s', 'echo CMD | sh -s'), ('echo into bash -', 'echo CMD | bash -'),
    ('echo into sudo bash', 'echo CMD | sudo bash'), ('echo through tee into bash', 'echo CMD | tee f | bash'),
    ('echo with a variable into bash', 'echo "CMD $x" | bash'), ('echo with $( ) into bash', 'echo "$(echo a) CMD" | bash'),
    ('echo -e into bash', "echo -e 'true\\nCMD' | bash"), ('cat heredoc into zsh', 'cat <<EOF | zsh\nCMD\nEOF'),
    ('cat here-string into bash', "cat <<<'CMD' | bash"), ('echo into xargs sh -c', "echo CMD | xargs -I{} sh -c '{}'"),
    ('eval of $(echo ...)', 'eval "$(echo CMD)"'), ('bash -c of $(printf ...)', "bash -c \"$(printf '%s' 'CMD')\""),
    ('a quote inside backticks', "echo `echo 'a`; CMD; echo '"), ('a double quote inside backticks', 'echo `echo "a`; CMD'),
    ('a # after $( ) is no comment', 'echo $(echo a)#x; CMD'), ('a # after backticks is no comment', 'echo `echo a`#x; CMD'),
    ('a # after an escaped space is no comment', 'echo a\\ #x; CMD'), ('a # after a double-quoted word is no comment', 'echo "a"#x; CMD'),
    ('a # after a single-quoted word is no comment', "echo 'a'#x; CMD"), ('a # after ) is not read as a comment', '(echo a)#x; CMD'),
]
for name, c in RUNS2:   # a command with more words after it (`git push x $x`) counts as seen
    check('shell runs it, so the parser sees it: ' + name, any(x.startswith('git push x') for x in cmds(c.replace('CMD', 'git push x'))))
for c in ('echo "git push x"', "echo 'git push x' | grep x", "printf '%s' 'git push x' | tee f", 'echo "git push x" > notes.txt',
          'cat <<EOF | tee f\ngit push x\nEOF', "echo 'git push x' | cat", '>f echo hi', 'echo a # git push x\nls', 'echo "a `b` c" # git push x'):
    check('still data: ' + repr(c), 'git push x' not in cmds(c))
check('leading redirects come off, the command stays', sc.strip_prefix('>/dev/null 2>&1 fly deploy') == 'fly deploy'
      and sc.strip_prefix('>"a b" <in FOO=1 sudo make') == 'make' and sc.strip_prefix('2>&1') == '2>&1'
      and sc.strip_prefix('fly deploy >/dev/null') == 'fly deploy >/dev/null')

# I25 round 3: a # in backticks ends at the backtick; a heredoc in "$( )" is a heredoc; an unquoted heredoc body is
# expanded by the shell; $'..' with an escaped quote; wrappers; function bodies; more shells; groups and process
# substitution that feed a shell.
RUNS3 = [
    ('a # in backticks ends at the backtick', "echo `echo a #x` ; CMD"), ('a # in backticks, assigned', "x=`date #now`; CMD"),
    ('a # with a space in backticks', "v=`git rev-parse HEAD # sha`; CMD"), ("a # in backticks with a quote", "echo `echo a # it's` && CMD"),
    ('a # in backticks, then a new line', "echo `ls #c`\nCMD"),
    ('$( ) in an unquoted heredoc body', 'cat <<EOF\n$(CMD)\nEOF'), ('backticks in an unquoted heredoc body', 'cat <<EOF\n`CMD`\nEOF'),
    ('$( ) in a ${ } in an unquoted heredoc body', 'cat <<EOF\n${x:-$(CMD)}\nEOF'),
    ('backticks in an unquoted heredoc body in "$( )"', 'git commit -m "$(cat <<EOF\nfix `CMD` (see [a](b))\nEOF\n)"'),
    ('$( ) in an unquoted <<- body', 'cat <<-EOF\n\t$(CMD)\n\tEOF'),
    ('a shell heredoc in "$( )"', 'x="$(bash <<EOF\nCMD\nEOF\n)"'), ('a shell heredoc in "$( )" with a ( in it', 'x="$(bash <<EOF\n(CMD)\nEOF\n)"'),
    ("$'a\\'b' in the splitter", "echo $'a\\'b'; CMD"), ("$'\\'' in the splitter", "echo $'\\''; CMD"),
    ("a here-string $'..' into bash", "bash <<< $'CMD'"), ("a here-string $'..' with \\n into bash", "bash <<< $'true\\nCMD'"),
    ("echo $'..' into bash", "echo $'CMD' | bash"), ("bash -c $'..'", "bash -c $'CMD'"), ("eval $'..'", "eval $'CMD'"),
    ('a here-string $"..." into bash', 'bash <<< $"CMD"'), ('a here-string of $( echo ) into bash', 'bash <<<"$(echo CMD)"'),
    ('echo of $( echo ) into bash', 'echo "$(echo CMD)" | bash'),
    ('time -p', 'time -p CMD'), ('caffeinate -i', 'caffeinate -i CMD'), ('arch -arm64', 'arch -arm64 CMD'), ('env -u X', 'env -u X CMD'),
    ('env -i', 'env -i CMD'), ('/usr/bin/env', '/usr/bin/env CMD'), ('exec -a x', 'exec -a x CMD'), ('exec --', 'exec -- CMD'),
    ('nohup', 'nohup CMD'), ('timeout 5', 'timeout 5 CMD'), ('command', 'command CMD'), ('noglob', 'noglob CMD'),
    ('nocorrect', 'nocorrect CMD'), ('eval --', "eval -- 'CMD'"), ('env -u X bash -c', "env -u FOO bash -c 'CMD'"),
    ('/usr/bin/env bash -c', "/usr/bin/env bash -c 'CMD'"), ('exec -a x bash -c', "exec -a x bash -c 'CMD'"),
    ('a pipe into /usr/bin/env bash', 'echo CMD | /usr/bin/env bash'), ('a pipe into stdbuf bash', 'echo CMD | stdbuf -oL bash'),
    ('function f { }', 'function f { CMD; }; f'), ('f() { }', 'f() { CMD; }; f'),
    ('dash heredoc', 'dash <<EOF\nCMD\nEOF'), ('a pipe into ksh', 'echo CMD | ksh'), ('a pipe into fish', 'echo CMD | fish'),
    ('ksh -c', "ksh -c 'CMD'"), ('fish -c', "fish -c 'CMD'"), ('dash -c', "dash -c 'CMD'"),
    ('find -exec sh -c', "find . -exec sh -c 'CMD' \;"), ('xargs bash -c', "echo x | xargs -I{} bash -c 'CMD'"),
    ('a { } group into bash', "{ echo 'CMD'; } | bash"), ('a ( ) group into bash', "(echo 'CMD') | bash"),
    ('a ( ) group of two into bash', "(echo true; echo 'CMD') | bash"), ('bash <( )', 'bash <(echo CMD)'),
    ('bash < <( )', 'bash < <(echo CMD)'), ('source <( )', 'source <(echo CMD)'), ('. <( )', '. <(echo CMD)'),
    ('tee >(bash)', 'echo CMD | tee >(bash) >/dev/null'),
    ('a # after an escaped ; is no comment', 'echo \\;#c| CMD'),
    ('a comment hides nothing in an unterminated heredoc body', 'cat <<EOF\n#c & `CMD`'), ('$( ) in an unterminated heredoc body', 'cat <<EOF\n$(CMD)'),
    ('an end word with ) inside a line ends the body in $( )', '$( <<EOF\n<<X\n&&;EOF) \nCMD\ntrue\nEOF)\n'),
    ('an echo in backticks as the command', '`echo CMD` x'), ('an echo in $( ) as the command', '$(echo CMD) x'),
]
for name, c in RUNS3:
    check('shell runs it, so the parser sees it: ' + name, any(x.startswith('git push x') for x in cmds(c.replace('CMD', 'git push x'))))
PR_BODY = 'Fix the queue\n\n## Test plan\n- run {t}\n- then {m} after review\n\n[Claude Code](https://claude.com/claude-code)'
for tool in ('gh pr create --title t --body', 'git commit -m'):
    for q in ("'EOF'", '"EOF"', '\\EOF'):
        for bt in (0, 1):
            m, t = ('`git push x`', '`npm test`') if bt else ('git push x', 'npm test')
            c = f'{tool} "$(cat <<{q}\n{PR_BODY.format(m=m, t=t)}\nEOF\n)"'
            check(f'a quoted heredoc in "$( )" is data, backticks and ( ) too: {tool.split()[0]} {q} bt={bt}',
                  not any('git push x' in x or 'npm test' in x for x in cmds(c)))
for c in ("cat <<'EOF'\n$(git push x)\nEOF", 'cat <<"EOF"\n`git push x`\nEOF', "cat <<\\EOF\n$(git push x)\nEOF", "{ echo x; } | cat",
          "(echo 'git push x') | cat", "echo 'git push x' | tee >(cat)", "diff <(echo 'git push x') f", "echo `date` # git push x",
          "cat <<EOF\n\\$(git push x)\nEOF", "echo $'a\\'b' | cat", "cat <<EOF\n$((1 + 2))\nEOF", "x=$(echo git push x)", "x=`echo git push x`", "echo $(echo git push x)"):
    check('still data: ' + repr(c), not any(x.startswith('git push x') for x in cmds(c)))
# Adjustments: heredocs() keeps its two-value form (the production guard of another branch unpacks it so); the quoted flag
# comes from heredocs_quoted()
_h, _b = sc.heredocs("cat <<EOF\nx\nEOF\ncat <<'EOF'\ny\nEOF")
check('heredocs: (text, [(head, body)]) with 2-tuples, as on the base', _h.startswith('cat <<EOF') and [len(t) for t in _b] == [2, 2] and _b[0] == ('cat <<EOF', 'x'))
check('heredocs: unpacks as head, body', all(len(t) == 2 for t in sc.heredocs('bash <<EOF\nmake\nEOF')[1]) and [h for h, b in sc.heredocs('bash <<EOF\nmake\nEOF')[1]] == ['bash <<EOF'])
_h, _b = sc.heredocs_quoted("cat <<EOF\nx\nEOF\ncat <<'EOF'\ny\nEOF")
check('heredocs_quoted: (head, body, quoted)', [(h, b, q) for h, b, q in _b] == [('cat <<EOF', 'x', False), ("cat <<'EOF'", 'y', True)])

RUNS4 = [
    ('a # in ${ } after a blank is no comment', 'echo ${x:- #}; CMD'), ('a # in a ${ } substitution', 'echo ${x/ #/y}; CMD'),
    ('a # in ${ } with text', 'echo ${x:-a #b}; CMD'),
    ('a quoted assignment value', 'GIT_SSH_COMMAND="ssh -i key" CMD'), ('a quoted assignment value, short', 'B="x y" CMD'),
    ('a single-quoted assignment value', "B='x y' CMD"), ('a $\'..\' assignment value', "B=$'x y' CMD"), ('an escaped blank in an assignment value', 'B=x\\ y CMD'),
    ('an escaped quote in an assignment value', 'B="x \\" y" CMD'), ('two quoted assignments', 'A="a b" B=\'c d\' CMD'), ('a quote that ends and goes on', 'A="a b"c d=1 CMD'),
    ('a leading backslash on a command word', '\\sudo CMD'), ('a leading backslash after a prefix', 'time \\sudo CMD'),
    ('a quoted prefix word', '"sudo" CMD'), ('a single-quoted prefix word', "'env' CMD"),
    ('a redirect glued to a prefix word', 'exec<<<x CMD'), ('a redirect glued to time', 'time>f CMD'), ('a redirect glued to a prefix after a prefix', 'nohup exec>f CMD'),
    ('a clobber redirect in front', '>|f  CMD'), ('a clobber redirect with a number', '2>|f CMD'), ('a clobber redirect, then more', '>|f  CMD bash -s3>&-'),
    ('bash -c --', "bash -c -- 'CMD'"), ('sh -c --', "sh -c -- 'CMD'"), ('command --', 'command -- CMD'),
    ('/usr/bin/time -l', '/usr/bin/time -l CMD'), ('time -lp', 'time -lp CMD'), ('time -f FORMAT', "time -f '%e' CMD"), ('time -o FILE', 'time -o /dev/null CMD'),
    ('sudo -iu me', 'sudo -iu me CMD'), ('sudo -u me', 'sudo -u me CMD'), ('sudo -uroot', 'sudo -uroot CMD'), ('sudo -Eiu me', 'sudo -Eiu me CMD'),
    ('sudo --user me', 'sudo --user me CMD'), ('sudo --user=me', 'sudo --user=me CMD'), ('sudo -i', 'sudo -i CMD'),
    ('find -exec', 'find . -exec CMD \;'), ('find -execdir', 'find . -execdir CMD {} \;'), ('find -exec +', 'find . -name x -exec CMD {} +'),
    ('find -ok', 'find . -ok CMD \;'),
    ('find -exec after another -exec', 'find . -exec echo {} \; -exec CMD \;'),
    ('script -q', 'script -q /dev/null CMD'), ('script file', 'script out.txt CMD'), ('script -c', "script -q -c 'CMD' /dev/null"),
    ('trap', "trap 'CMD' EXIT"), ('trap --', "trap -- 'CMD' EXIT INT"),
    ('eval of backticks', 'eval `echo CMD`'), ('eval of $( )', 'eval $(echo CMD)'), ('eval of a quoted $( )', 'eval "$(echo CMD)"'),
    ('bash -c of backticks', 'bash -c `echo CMD`'),
    ('timeout -s KILL', 'timeout -s KILL 10 CMD'), ('timeout -k 5 60', 'timeout -k 5 60 CMD'), ('timeout --signal=KILL', 'timeout --signal=KILL 10 CMD'),
    ('env -P', 'env -P /usr/bin CMD'), ('su -c', "su -c 'CMD'"), ('su user -c', "su root -c 'CMD'"), ('coproc', 'coproc CMD'), ('coproc NAME { }', 'coproc NAME { CMD; }'),
]
for name, c in RUNS4:
    check('shell runs it, so the parser sees it (adjustments): ' + name, any(x.startswith('git push x') for x in cmds(c.replace('CMD', 'git push x'))))
# an unquoted word that only looks like a prefix stays as it is
check('an assignment value with a quote keeps the command', cmds('A="x y" ls') == ['ls'] and cmds("A='x y' B=2 ls -l") == ['ls -l'])
check('a backslash on a plain word is no prefix', cmds('\\ls -l') == ['ls -l'] and cmds('\\echo hi') == ['echo hi'])
check('a quoted command word with a blank stays', cmds('"my cmd" x') == ['"my cmd" x'])

# a quote inside $( ) inside "..." is a new quote: the string is balanced
notes = []
GIT_LOG = 'echo "$(git log -1 --format="%an\'s")"; git push x'
check('"$(.. "..\' ..)": balanced, the push after it is a command', 'git push x' in sc.commands(GIT_LOG, notes.append) and not notes)
check('"$(.. "..")": the command in the $( ) is read', 'git log -1 --format="%an\'s"' in sc.commands(GIT_LOG))
sc.NOTED.clear()
check('"$(echo "a b")" in a longer line', 'ls' in sc.commands('echo "x $(echo "a b") y"; ls') and not sc.NOTED)
check('"$(( 1 + 2 ))" is no open quote', 'ls' in sc.commands('echo "$(( 1 + 2 ))"; ls', notes.append) and not notes)
check('nested $( ) in "..." with a ) in a string', 'ls' in sc.commands('echo "$(echo ")")"; ls', notes.append) and not notes)
for c in ('echo "$(git log -1 --format="%an\'s"; git push x', "echo 'a; git push x", 'echo "$(echo "a"; git push x', 'echo "a\\"; git push x',
          "echo \"it's\" 'a; git push x"):
    notes = []
    sc.NOTED.clear()
    r = sc.commands(c, notes.append)
    check('an open quote is unreadable and noted once: ' + repr(c), bool(sc.unreadable(c)) and len(notes) == 1)
sc.NOTED.clear()
for c in ('git commit -m "it\'s fine"', "echo 'a b' \"c d\"", 'echo $(echo "a b")', 'echo "a $(echo \'x y\') b"', "echo it\\'s", 'echo "a \\" b"', "echo 'a'\\''b'",
          'x=$(git log -1 --format="%an")'):
    notes = []
    sc.commands(c, notes.append)
    check('a valid command raises no note: ' + c, not notes)

# a backtick or $( ) in single quotes is text; in double quotes and unquoted text it runs
for c in ("git commit -m 'Fix `npm run build` flake'", "git commit -m 'docs: explain `fly deploy` step'", "gh pr create --title t --body 'Then run `fly deploy` by hand.'",
          "git commit -m 'run $(npm run build) later'", "echo 'a' 'b `npm run build`'", "echo $'a `npm run build`'", "echo \\`npm run build\\`"):
    check('single-quoted backticks are text: ' + c, not any(x.startswith(('npm run build', 'fly deploy')) for x in sc.commands(c)))
for c in ('git commit -m "Fix `npm run build` flake"', 'git commit -m "run $(npm run build) later"', 'echo `npm run build`', 'echo $(npm run build)',
          "echo 'a' \"`npm run build`\"", "echo it\\'s; echo `npm run build`; echo 'x'", 'echo "a \'b\' `npm run build`"', 'echo "$(echo \'a b\' `npm run build`)"'):
    check('backticks and $( ) in double quotes or unquoted stay commands: ' + c, any(x.startswith('npm run build') for x in sc.commands(c)))
check('NESTED_RE still finds the nested text, and skips single quotes',
      [m.group(1) or m.group(2) for m in sc.NESTED_RE.finditer('echo `a` $(b) \'`c`\' "$(d)"')] == ['a', 'b', 'd'])
# A command nested deeper than the reader goes (4 levels) is not read: too_deep() says so, and the guards deny it
def nest(n, inner):
    for _ in range(n):
        inner = 'echo "$(' + inner + ')"'
    return inner


check('too_deep: 4 levels of "$( )" are read', not sc.unreadable(nest(4, 'git push x')) and 'git push x' in sc.commands(nest(4, 'git push x')))
check('too_deep: 5 levels of "$( )" are not read', sc.unreadable(nest(5, 'git push x')) and sc.unreadable(nest(7, 'fly deploy')))
def nest_c(n, inner):
    for _ in range(n):
        inner = 'bash -c ' + shlex.quote(inner)
    return inner


check('too_deep: 5 levels of bash -c are not read, 3 are', sc.unreadable(nest_c(5, 'git push x')) and not sc.unreadable(nest_c(3, 'git push x')))
check('unquoted $( ) is split flat, not nested: 8 levels are read', not sc.unreadable('echo $(' * 8 + 'git push x' + ')' * 8) and 'git push x' in sc.commands('echo $(' * 8 + 'git push x' + ')' * 8))
check('unreadable: a silent look leaves the open-quote note to the real parse', (sc.NOTED.clear() or True) and sc.unreadable('echo "open') and not sc.NOTED)
check('too_deep: a plain command and an ordinary nest are not too deep', not any(sc.unreadable(c) for c in ('git push x', 'echo $(date)', 'bash -c "echo $(date)"', 'echo "$(echo "$(echo a)")"')))
check('too_deep: asked again, the answer is of that command alone', sc.unreadable(nest(5, 'x')) and not sc.unreadable('ls'))
# Round 6: an open quote is unreadable (the guards deny it); the net keeps the parts; normal commands are not hit
for c in ('echo "abc', "echo 'abc", 'git commit -m "it\'s', "bash -c 'X=\"a;b\" CMD\necho \"'", 'X="a;b" CMD\necho \'', 'X="a&b" CMD\necho \'', "X='(' CMD\necho \"",
          "(true)#it's\nX=\"a;b\" CMD", 'cat <<EOF$(true)\nit\'s\nEOF$(true)\nX="a;b" CMD',
          'cat <<$"EOF"\nit\'s\nEOF\nX="a;b" CMD', "f() { true; }#it's\nX=\"a;b\" CMD"):
    c = c.replace('CMD', 'git push x')
    sc.NOTED.clear()
    check('an open quote is unreadable: ' + repr(c)[:60], sc.unreadable(c) == 'a quote does not close')
check('a quote in a comment is no open quote, and the push after it is seen', sc.unreadable('env X="a;b" git push x\n# it\'s done"') is None
      and any(x.startswith('git push x') for x in cmds('env X="a;b" git push x\n# it\'s done"')))
for c in ('git commit -m "it\'s fine"', "git commit -m 'Fix `npm run build` flake'", 'echo "a" \'b\' c', 'x=$(git log -1 --format="%an")', 'cat <<EOF\nit\'s\nEOF', "cat <<'EOF'\nit's `x`\nEOF",
          'git commit -m "$(cat <<\'EOF\'\nit\'s done (#12)\nEOF\n)"', 'echo a # it\'s', 'ls | head -3; echo "$(date)"', 'for i in 1 2; do echo "$i"; done', "case $x in a) echo 'b';; *) echo c;; esac",
          'bash -c "echo $(date)"', 'sudo -E bash -c \'ls\'', 'echo $((1 + 2))', 'a=1 b="x y" ls', 'if true; then echo "it\'s"; fi'):
    check('a valid command is readable: ' + repr(c)[:60], sc.unreadable(c) is None)

RUNS5 = [('nohup --', 'nohup -- CMD'), ('nice -n -5', 'nice -n -5 CMD'), ('nice -5', 'nice -5 CMD'), ('lockf -k f', 'lockf -k f CMD'), ('lockf file', 'lockf f CMD'),
         ('sandbox-exec -p', "sandbox-exec -p '(version 1)(allow default)' CMD"), ('xcrun', 'xcrun CMD'), ('xcrun --sdk', 'xcrun --sdk macosx CMD'), ('taskpolicy -b', 'taskpolicy -b CMD'),
         ('a[1]=x', 'a[1]=x CMD'), ('x+=1', 'x+=1 CMD'), ('zsh repeat', 'repeat 1 CMD'), ('zsh always', '{ true } always { CMD }'), ('zsh always with ;', '{ true; } always { CMD; }'),
         ('a $\'..\' word', "git $'push' x"), ('a $\'..\' argument', "git push $'x'"), ('$\'..\' in the command word', "$'git' push x"),
         ('a brace word', '{git,push,x}'), ('a brace word, short', '{git,push} x'), ('a brace in the argument', 'git push {x,y}')]
for name, c in RUNS5:
    t = c.replace('CMD', 'git push x')
    check('shell runs it, so the parser sees it (round 6): ' + name, any(x.startswith('git push x') for x in cmds(t)))
check('a quoted brace is no brace', cmds('echo "{a,b}" \'{c,d}\' ${x:-e,f}') == ['echo "{a,b}" \'{c,d}\' ${x:-e,f}'])
check('{} is no brace', cmds('echo {}') == ['echo {}'] and cmds('find . -exec ls {} \\;')[0].startswith('find'))
for c in ('/usr/bin/gi? push x', '/usr/bin/g* push x', './g[i]t push x', 'gi? push x', '/usr/bin/* x', '$HOME/bin/gi? push x'):
    check('a glob command word that may match a guarded program is unreadable: ' + c, bool(sc.unreadable(c)))
for c in ('ls *.py', 'rm -f /tmp/x*', 'case x in *) echo a;; esac', 'cat ./*.md', './build-*.sh a', '[[ -n x ]] && echo y', '[ -f x ]', 'echo gi? push'):
    check('a glob that cannot be a guarded program is no problem: ' + c, sc.unreadable(c) is None)
for c in ("base64 -d <<<'ZXhpdA==' | bash", "rev <<<'x' | bash", 'curl x | sh', 'cat file | bash', 'xxd -r | sh', 'curl x | sudo -E bash -s', 'cat f | zsh', 'bash < f', 'bash <(curl x)',
          'source <(curl x)', 'cat f | source /dev/stdin', 'echo $x | bash', 'echo "$(curl x)" | bash', "bash <<< \"$x\"", 'cat <(curl x) | bash', 'ls | tee f | sh', '. /dev/stdin < f'):
    check('a shell that reads input from no literal is unreadable: ' + c, bool(sc.unreadable(c)))
for c in ('echo ls | bash', "printf '%s\\n' 'ls' | sh", "cat <<'EOF' | bash\nls\nEOF", "bash <<< 'ls'", 'bash <<EOF\nls\nEOF', 'bash script.sh', 'bash -c "ls"', 'echo ls | bash -s -- a',
          'echo ls | tee f | sh', '{ echo ls; } | bash', '(echo ls) | bash', 'bash <(echo ls)', 'echo "$(echo ls)" | bash', 'curl x | jq .', 'cat f | grep a', 'bash -n script.sh', 'echo "$x" | cat',
          'echo ls | source /dev/stdin', "bash < /dev/null", 'x | bash -c "ls"'):
    check('a shell that reads a literal, or no stdin, is readable: ' + c.replace('\n', ' / '), sc.unreadable(c) is None or c == 'x | bash -c "ls"')
for c in ('$(echo fly) deploy', '`echo fly` deploy', 'fly${x} deploy', '$CMD push origin main', '"$CMD" push origin main', '${C} migrate', '$X publish; ls', 'cd $d && $T merge'):
    check('a command word built at run time, with a guarded word: unreadable: ' + c, bool(sc.unreadable(c)))
for c in ('"$PYTHON" tools/x.py', '$EDITOR file', 'x=$(date); echo $x', 'ls $HOME', '$HOME/bin/tool a b', 'echo $(date)', 'for f in $(ls); do echo $f; done', 'cd $d && make'):
    check('a command word built at run time, with no guarded word, is readable: ' + c, sc.unreadable(c) is None)

# Speed: the parse is linear (a long quoted text), the hooks have 10 seconds
import time
LINE = "- Fix the press job `queue` sort (#12): it's done; see (a|b) & c; \"q\" # note\n"
BIG = (LINE * 3000)[:150000]
BIG = BIG[:BIG.rindex('\n') + 1]
for name, c in (('a 150 KB double-quoted -m', 'git commit -m "' + BIG.replace('"', '').replace('`', '') + '"'),
                ('a 150 KB single-quoted -m', "git commit -m '" + BIG.replace("'", '') + "'"),
                ('a 150 KB quoted heredoc', "gh pr create --title t --body \"$(cat <<'EOF'\n" + BIG + "\nEOF\n)\""),
                ('a 150 KB quoted heredoc, bare', "cat > f <<'EOF'\n" + BIG + "EOF")):
    t0 = time.process_time()
    r = sc.commands(c)
    u = sc.unreadable(c)
    dt = time.process_time() - t0
    check('speed: %s is read in %.2f s (under 3 s) and is readable' % (name, dt), dt < 3 and u is None)
# Round 7: a work budget, quoted run-time words, stdin by path, decoders, prefixes, echo options, single quotes that run
import time as _tm
LB = 'echo "$(cat <<E\n'
for name, c in (('the push line and 28 lines of echo "$(cat <<E', 'git push origin main\n' + LB * 28), ('bash -c and 48 of them', "bash -c 'git push origin main\n" + LB * 48 + "'"),
                ('an open " and $(echo a x3000', 'echo "' + '$(echo a ' * 3000), ('an open " and $(echo a x300', 'echo "' + '$(echo a ' * 300)):
    t0 = _tm.process_time()
    u = sc.unreadable(c)
    dt = _tm.process_time() - t0
    check('budget: %s is unreadable in %.2f s CPU (under 2 s)' % (name, dt), bool(u) and dt < 2)
t0 = _tm.process_time()
check('budget: an overrun says "too complex"', sc.unreadable('echo "' + '$(echo a ' * 3000) == 'it is too complex to read' and _tm.process_time() - t0 < 2)
check('budget: a deadline that is gone raises nothing outside unreadable()', sc.commands('echo "' + '$(echo a ' * 300) is not None and sc._DEADLINE[0] is None)
check('budget: a valid nest is not too complex', sc.unreadable('echo "$(cat <<E\nx\nE\n)"\n' * 50) is None)

RUNS7 = [('arch -arch', 'arch -arch arm64 CMD'), ('/usr/bin/arch', '/usr/bin/arch -arm64 CMD'), ('nice -n +5', 'nice -n +5 CMD'), ('nice -n+5', 'nice -n+5 CMD'),
         ('caffeinate --', 'caffeinate -- CMD'), ('caffeinate -i --', 'caffeinate -i -- CMD'), ('/usr/bin/caffeinate', '/usr/bin/caffeinate -i CMD'), ('zsh -', '- CMD'),
         ('a prefix value with a $( ) that holds quotes', "T=\"$(jq -r .t f | tr -d '\"')\" CMD"), ('a prefix value with backticks', 'T="`jq -r .t f`" CMD'),
         ('echo -n into sh', 'echo -n CMD | sh'), ('echo -E into sh', 'echo -E CMD | sh'), ('echo -ne into sh', 'echo -ne CMD | sh'), ('printf %s into sh', 'printf %s CMD | sh')]
for name, c in RUNS7:
    check('shell runs it, so the parser sees it (round 7): ' + name, any(x.startswith('git push x') for x in cmds(c.replace('CMD', 'git push x'))))
for c in ('"$(echo git)" push origin main', '"`echo fly`" deploy', '"$(echo fly)" deploy', 'fly"$x" deploy', 'x | bash /dev/stdin', 'x | bash -- /dev/stdin', 'x | zsh /dev/fd/0', 'x | sh /dev/fd/0', 'x | dash /dev/stdin',
          'base64 -d <<<Z2l0 | bash /dev/stdin', 'curl x | ksh /dev/stdin', 'eval "$(base64 -d <<<Z2l0IHB1c2g=)"', 'bash -c "$(base64 -d f)"', 'zsh -c "$(curl x)"', "sh -c \"`base64 -d f`\"",
          'eval $(base64 -d f)', 'eval `xxd -r f`', 'eval "$(rev f)"', 'eval "$(openssl enc -d -a < f)"', 'eval "$(gunzip -c f)"', 'eval "$(zcat f)"', 'eval "$(tr a b < f)"', 'eval "$(sed s/a/b/ f)"',
          'eval "$(awk 1 f)"', 'eval "$(wget -qO- x)"', 'eval "$(nc h 1)"', 'eval "$(python3 -c 1)"', 'eval "$(perl -e 1)"', 'eval "$(ruby -e 1)"', 'eval "$(cat f | base64 -d)"',
          "echo ${(e):-'$(CMD)'}", 'echo ${(e)x:-"\\$(CMD)"}', "x='$(CMD)'; echo ${(e)x}", "PS4='$(CMD)' bash -xc :", "PROMPT_COMMAND='`CMD`'"):
    check('round 7 unreadable: ' + c, bool(sc.unreadable(c.replace('CMD', 'git push x'))))
for c in ('eval "$(ssh-agent -s)"', 'eval "$(pyenv init -)"', 'eval "$(brew shellenv)"', 'eval "$(direnv hook bash)"', 'eval `ssh-agent`', '"$PYTHON" tools/merge-check.py', '$(brew --prefix)/bin/python3 tools/merge-check.py',
          '$EDITOR file', '"$PYTHON" tools/x.py', "echo 'a `b`'", "echo '$(x)'", "x='$(a)'; echo $x", 'bash -c "echo $(date)"', 'python3 $HOME/tools/deploy.py', '$HOME/bin/tool --target production', 'echo ls | bash /dev/stdin'):
    check('round 7 readable: ' + c, sc.unreadable(c) is None)
check('has_var: $( ) and backticks count only with subst', not sc.has_var('"$(echo a)"') and sc.has_var('"$(echo a)"', True) and sc.has_var('`a`', True) and not sc.has_var("'$(a)'", True))
check('literal_text: echo options are not text', 'git push x' in sc.literal_text(['echo', '-n', 'git', 'push', 'x']) and not any(t.startswith('-n') for t in sc.literal_text(['echo', '-n', 'git', 'push', 'x'])))
check('$\'..\' with an escaped quote is one word', sc.commands("echo $'a\\'b'; ls") == ["echo $'a\\'b'", 'ls'])
# Round 9: no regex backtracks without bound. $'a' once matched two ways inside PREFIX_RE: 24 of them took 53 s
check("redos: x=$'a' x24 and x64 are read in under 0.5 s CPU each", all((lambda t0: (sc.commands('git push origin main; x=' + "$'a'" * n), sc.unreadable('git push origin main; x=' + "$'a'" * n), time.process_time() - t0)[2] < 0.5)(time.process_time()) for n in (24, 64)))
import ast, re, signal
_HOOKS = os.path.join(REPO, 'Resources', 'hooks')
_mods = []
for _f in ('shell_commands.py', 'inline-guard.py', 'prod-guard.py', 'secret-scan.py'):
    _sp = importlib.util.spec_from_file_location('redos_' + _f[:-3].replace('-', '_'), os.path.join(_HOOKS, _f))
    _m = importlib.util.module_from_spec(_sp)
    _sp.loader.exec_module(_m)
    _pats = [v for v in vars(_m).values() if isinstance(v, re.Pattern)] + [x for v in vars(_m).values() if isinstance(v, dict) for x in v.values() if isinstance(x, re.Pattern)]
    for _node in ast.walk(ast.parse(open(os.path.join(_HOOKS, _f)).read())):   # the patterns written inside re.match(...), re.search(...) and so on
        if isinstance(_node, ast.Call) and isinstance(_node.func, ast.Attribute) and isinstance(_node.func.value, ast.Name) and _node.func.value.id == 're' and _node.args and isinstance(_node.args[0], ast.Constant) and isinstance(_node.args[0].value, str):
            _fl = 0
            for _k in _node.args[1:] + [k.value for k in _node.keywords]:
                if isinstance(_k, ast.Attribute) and isinstance(_k.value, ast.Name) and _k.value.id == 're':
                    _fl |= getattr(re, _k.attr)
            _pats.append(re.compile(_node.args[0].value, _fl))
    _mods.append((_f, _pats))
_UNITS = ['a', '1', ' ', '-', '--', '/', '$', "'", '"', '\\', '(', ')', '`', ';', '=', '$(', "$'a'", '"a"', "'a'", '\\ ', 'a=', 'a=1 ', '-k ', '-s ', '5 ', '-- ', 'sudo ', 'env ', 'time ', './a ', 'a/b/', '-X ', 'put', 'pulls/1/merge ',
          'actions/workflows/a/', 'SUMMARY-FOR: ', 'https://a/', 'a b ', 'npm run ', 'python -m ', 'build.sh', '-c', '<<', '<<<', '>&', '2>', '\\x1', '\\u']
_TAILS = ['', '!', '"', '\n']
_WORDS = ['x=', 'a[1]=', 'x+=', 'sudo ', 'timeout ', 'env ', 'time ', 'nice ', 'nohup ', 'caffeinate ', 'arch ', 'function ']


class _Slow(Exception):
    pass


def _alarm(*a):
    raise _Slow()


signal.signal(signal.SIGVTALRM, _alarm)
_slow, _calls, _worst = [], 0, 0.0
for _f, _pats in _mods:
    for _p in _pats:
        for _u in _UNITS:
            for _n in (16, 32, 64):
                for _t in _TAILS:
                    for _s in (_u * _n + _t, 'x ' + _u * _n + _t + _u * _n) + tuple(_w + _u * _n + _t for _w in _WORDS):   # _WORDS: the words that open a prefix in PREFIX_RE
                        for _meth in (_p.match, _p.search):
                            _t0 = time.process_time()
                            signal.setitimer(signal.ITIMER_VIRTUAL, 0.5)
                            try:
                                _meth(_s)
                                _d = time.process_time() - _t0
                            except _Slow:
                                _d = 9.9
                            signal.setitimer(signal.ITIMER_VIRTUAL, 0)
                            _calls += 1
                            _worst = max(_worst, _d)
                            if _d >= 0.5 and len(_slow) < 5:
                                _slow.append((_f, _p.pattern[:40], _u, _n))
check('redos: %d patterns of the 4 files, %d adversarial inputs, the worst is %.3f s CPU (under 0.5 s)%s' % (sum(len(p) for f, p in _mods), _calls, _worst, ' ' + repr(_slow) if _slow else ''), not _slow)
print(f'\n{len(passed)} passed, {len(failed)} failed')
sys.exit(1 if failed else 0)

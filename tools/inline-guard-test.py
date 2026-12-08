"""Test the inline guard (Resources/hooks/inline-guard.py) and its install (install-hooks.py), on copies only:
a temp state folder, a temp log, and a temp HOME with a temp kit folder. No model calls.
Run: /usr/bin/python3 tools/inline-guard-test.py"""
import json, os, shutil, subprocess, sys, tempfile

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HOOKS = os.path.join(REPO, 'Resources', 'hooks')
GUARD = os.path.join(HOOKS, 'inline-guard.py')
passed, failed = [], []


def check(name, ok):
    (passed if ok else failed).append(name)
    print(('PASS  ' if ok else 'FAIL  ') + name)


tmp = tempfile.mkdtemp(prefix='inline-guard-test-')
KIT = os.path.join(tmp, 'kit')
LOG = os.path.join(tmp, 'kit.log')
os.makedirs(KIT)
ENV = dict(os.environ, STTARK_KIT_DIR=KIT, STTARK_KIT_LOG=LOG)


def switch(on):
    p = os.path.join(KIT, 'state.json')
    try:
        s = json.load(open(p))
    except (OSError, ValueError):
        s = {}
    s['orchestrator'] = on
    json.dump(s, open(p, 'w'))


def run(event, sid='s1', **kw):
    data = dict(hook_event_name=event, session_id=sid, **kw)
    r = subprocess.run([sys.executable, GUARD], input=json.dumps(data), capture_output=True, text=True, env=ENV)
    return json.loads(r.stdout) if r.stdout.strip() else None


def tool(name, sid='s1', **ti):
    return run('PreToolUse', sid, tool_name=name, tool_input=ti)


def denied(out, reason=None):
    h = (out or {}).get('hookSpecificOutput') or {}
    return h.get('permissionDecision') == 'deny' and (reason is None or h.get('permissionDecisionReason') == reason)


LOOK = 'Delegate this. Write a brief and start an agent.'
IMPL = 'Delegate to implementer.'
OPS = 'Delegate to implementer or ops.'

# Switch off: nothing at all
switch(False)
outs = [tool('Read', file_path='/x') for _ in range(4)] + [tool('Bash', command='make')]
check('switch off: no output for 4 reads and a build', all(o is None for o in outs))
check('switch off: no state written', 'guard' not in json.load(open(os.path.join(KIT, 'state.json'))))

switch(True)
# Subagent: always let through
outs = [run('PreToolUse', 'sa', tool_name='Read', tool_input={'file_path': '/x'}, agent_id='a1') for _ in range(4)]
outs.append(run('PreToolUse', 'sa', tool_name='Bash', tool_input={'command': 'npm test'}, agent_id='a1'))
outs.append(run('PreToolUse', 'sa', tool_name='Write', tool_input={'file_path': '/x.py', 'content': 'a\n' * 50},
                agent_id='a1'))
check('subagent (agent_id): every call let through', all(o is None for o in outs))

# Count: 2 allowed, the 3rd denied, and the deny does not count
check('1st lookup allowed', tool('Read', file_path='/a') is None)
check('2nd lookup allowed', tool('Grep', pattern='x') is None)
check('3rd lookup denied with the lookup reason', denied(tool('Glob', pattern='*'), LOOK))
check('4th lookup still denied', denied(tool('WebSearch', query='x'), LOOK))
check('count stays at 2 (denied calls not counted)',
      json.load(open(os.path.join(KIT, 'state.json')))['guard']['s1']['n'] == 2)
check('other session has its own count', tool('Read', 's2', file_path='/a') is None)

# Reset on prompt
run('UserPromptSubmit', prompt='next')
check('after a prompt: lookup allowed', tool('Read', file_path='/a') is None)
check('after a prompt: 2nd allowed', tool('WebFetch', url='https://x') is None)
check('after a prompt: 3rd denied', denied(tool('Read', file_path='/a'), LOOK))

# Reset on Agent and on Task
check('Agent call itself let through', tool('Agent', prompt='brief') is None)
check('after Agent: lookup allowed', tool('Read', file_path='/a') is None)
tool('Read', file_path='/a')
check('after Agent: 3rd denied again', denied(tool('Read', file_path='/a'), LOOK))
tool('Task', prompt='brief')
check('after Task: lookup allowed', tool('Read', file_path='/a') is None)

# MCP read tools count, mcp__ccd_ and MCP write tools do not
run('UserPromptSubmit')
for _ in range(5):
    tool('mcp__ccd_session__list_sessions')
    tool('mcp__github__create_issue')
check('mcp__ccd_ and mcp write tools not counted', tool('Read', file_path='/a') is None)
check('mcp read tool counted (2nd)', tool('mcp__github__get_file_contents') is None)
check('mcp read tool denied as 3rd', denied(tool('mcp__x__search_code'), LOOK))
run('UserPromptSubmit')
check('mcp read tool allowed after reset', tool('mcp__x__list_issues') is None)

# claude-daylog: never a lookup, never a long run
run('UserPromptSubmit', 'dl', prompt='x')
outs = [tool('Bash', 'dl', command=c) for c in ['claude-daylog add --repo x --kind done --text "a | b; make"',
        'claude-daylog show', '~/.local/bin/claude-daylog open --item x', 'timeout 5 claude-daylog path --create',
        'claude-daylog show && claude-daylog path']]
check('claude-daylog commands are not lookups and not long runs', all(o is None for o in outs))
check('claude-daylog did not count', 'dl' not in (json.load(open(os.path.join(KIT, 'state.json'))).get('guard') or {}))
check('claude-daylog next to a lookup still counts', tool('Bash', 'dl', command='claude-daylog show; cat a') is None
      and tool('Bash', 'dl', command='claude-daylog show; cat a') is None
      and denied(tool('Bash', 'dl', command='claude-daylog show; cat a'), LOOK))
check('claude-daylog next to a build is still a long run', denied(tool('Bash', 'dl2', command='claude-daylog show; make'), OPS))

# claude-open (the open items, OPEN.md): never a lookup, never a long run, because every message ends with its link line
run('UserPromptSubmit', 'op', prompt='x')
outs = [tool('Bash', 'op', command=c) for c in ['claude-open link', 'claude-open ask "Which die?" --why "Two fit. One costs more." --rec "The cheaper one."',
        '~/.local/bin/claude-open show', 'timeout 5 claude-open close Q1 --answer "make it"', 'claude-open link && claude-daylog show',
        'claude-open work "run make" --status "npm test is running"', 'claude-open todo "Sign the form"; claude-open edit A1 --text "x"']]
check('claude-open commands are not lookups and not long runs', all(o is None for o in outs))
check('claude-open did not count', 'op' not in (json.load(open(os.path.join(KIT, 'state.json'))).get('guard') or {}))
check('claude-open next to a lookup still counts', tool('Bash', 'op', command='claude-open link; cat a') is None
      and tool('Bash', 'op', command='claude-open link; cat a') is None
      and denied(tool('Bash', 'op', command='claude-open link; cat a'), LOOK))
check('claude-open next to a build is still a long run', denied(tool('Bash', 'op2', command='claude-open link; make'), OPS))
check('a command that only starts with the same letters is a lookup (claude-opener)', tool('Bash', 'op3', command='claude-opener x') is None
      and tool('Bash', 'op3', command='claude-opener x') is None and denied(tool('Bash', 'op3', command='claude-opener x'), LOOK))

# Edits
run('UserPromptSubmit')
small_old = 'a\nb\nc\nd\ne\nf\n'
small_new = 'a\nB\nC\nD\ne\nf\n'
check('Edit of 3 lines allowed', tool('Edit', file_path='/r/x.py', old_string=small_old, new_string=small_new) is None)
check('Edit of 1 line in 10 lines of context allowed',
      tool('Edit', file_path='/r/x.py', old_string='\n'.join('l%d' % i for i in range(10)),
           new_string='\n'.join('l%d' % i if i != 4 else 'X' for i in range(10))) is None)
big_old = '\n'.join('o%d' % i for i in range(10))
big_new = '\n'.join('n%d' % i for i in range(10))
check('Edit of 10 lines denied', denied(tool('Edit', file_path='/r/x.py', old_string=big_old, new_string=big_new), IMPL))
check('Edit adding 10 lines denied', denied(tool('Edit', file_path='/r/x.py', old_string='a', new_string='a\n' * 10), IMPL))
check('MultiEdit of 2 + 2 lines denied',
      denied(tool('MultiEdit', file_path='/r/x.py', edits=[{'old_string': 'a\nb', 'new_string': 'c\nd'},
                                                           {'old_string': 'e\nf', 'new_string': 'g\nh'}]), IMPL))
check('NotebookEdit of 10 lines denied', denied(tool('NotebookEdit', notebook_path='/r/n.ipynb', new_source='x\n' * 10), IMPL))
check('day log edit allowed (big)',
      tool('Edit', file_path=os.path.join(KIT, 'daylog', '2026-11-09.md'), old_string=big_old, new_string=big_new) is None)
check('state file write allowed (big)',
      tool('Write', file_path=os.path.join(KIT, 'orchestrator', 'state', 'plan.json'), content='x\n' * 100) is None)
check('NEXT.md edit allowed (big)', tool('Edit', file_path='/r/NEXT.md', old_string=big_old, new_string=big_new) is None)
check('next-steps.txt write allowed (any case)', tool('Write', file_path='/r/next-steps.txt', content='x\n' * 40) is None)
check('Write of a big new file denied', denied(tool('Write', file_path=os.path.join(tmp, 'new.py'), content='x\n' * 40), IMPL))
check('Write of a 3-line new file allowed', tool('Write', file_path=os.path.join(tmp, 'new.py'), content='a\nb\nc\n') is None)
open(os.path.join(tmp, 'old.py'), 'w').write('x\n')
check('Write over an existing file denied', denied(tool('Write', file_path=os.path.join(tmp, 'old.py'), content='a\n'), IMPL))
check('edits do not count as lookups', tool('Read', file_path='/a') is None)

# Long Bash runs: denied as the 1st call
for cmd in ['npm install', 'pnpm test', 'yarn build', 'npm run build', 'npm ci', 'pytest -q', 'python3 -m pytest tests',
            'swift build', 'swift test', 'xcodebuild -scheme X', 'make', 'cargo test', 'go build ./...',
            'pip install requests', 'brew install jq', './gradlew assemble', './build.sh', './install.sh',
            'cd /r && make all', 'FOO=1 sudo npm install', 'bash build.sh',
            'timeout 600 npm test', 'gtimeout -k 5 60 swift build', 'command make build', 'FOO=1 npm test',
            'sudo -E make install', 'env -i PATH=/bin npm ci']:
    run('UserPromptSubmit')
    check(f'long run denied as 1st call: {cmd}', denied(tool('Bash', command=cmd), OPS))
run('UserPromptSubmit')
for cmd in ['git status', 'ls -la', 'grep -n make Makefile', 'echo timeout make build', 'git commit -m "timeout 5 make"']:
    check(f'short Bash allowed: {cmd}', tool('Bash', command=cmd) is None)
    run('UserPromptSubmit')
check('denied long run not counted', [tool('Bash', command='make'), tool('Read', file_path='/a'),
                                       tool('Read', file_path='/a')][1:] == [None, None])

# Quotes and nesting in the command splitter
for cmd in ['git commit -m "note; make build"', "git commit -m 'a && npm install'", 'git commit -m "x\nnpm test\ny"',
            "echo $'a;make'", 'echo "a | pytest"', 'cat a 2>&1 | head -1']:
    run('UserPromptSubmit')
    check(f'quoted text is not a long run: {cmd!r}', tool('Bash', command=cmd) is None)
for cmd in ['(make)', 'echo $(npm install)', 'echo `make`', 'bash -c "make build"', "sh -c 'cd x && npm test'",
            'sleep 1 & make', 'echo "$(make)"']:
    run('UserPromptSubmit')
    check(f'nested long run denied: {cmd!r}', denied(tool('Bash', command=cmd), OPS))
run('UserPromptSubmit')
run('UserPromptSubmit')
out = tool('Bash', command='echo "open; make')
check('unbalanced quote: denied, cannot read this command, no approve word', denied(out) and 'cannot read this command' in out['hookSpecificOutput']['permissionDecisionReason'] and 'approve' not in out['hookSpecificOutput']['permissionDecisionReason'].lower())
check('unbalanced quote: logged once', sum('Bash cannot read: a quote does not close' in l for l in open(LOG).read().splitlines()) == 1)

# Adjustments: what the shell runs is a command, however it is hidden; text in single quotes is not
GAP_RUNS = ['echo ${x:- #}; CMD', 'echo ${x/ #/y}; CMD', 'GIT_SSH_COMMAND="ssh -i key" CMD', 'B="x y" CMD', "B='x y' CMD", '\\sudo CMD', '>|f  CMD',
            "bash -c -- 'CMD'", 'command -- CMD', '/usr/bin/time -l CMD', 'sudo -iu me CMD', 'find . -exec CMD \;', 'find . -execdir CMD {} \;',
            'script -q /dev/null CMD', "trap 'CMD' EXIT", 'eval `echo CMD`', 'echo "$(git log -1 --format="%an\'s")"; CMD',
            ]
for c in GAP_RUNS:
    run('UserPromptSubmit')
    check(f'long run the shell runs is denied: {c!r}', denied(tool('Bash', command=c.replace('CMD', 'npm run build')), OPS))
for c in ["git commit -m 'Fix `npm run build` flake'", "git commit -m 'docs: explain `make` step'", "gh pr create --title t --body 'Then run `npm test` by hand.'",
          "git commit -m 'a $(npm run build) b'", 'echo "$(git log -1 --format=\\"%an\\")"', 'git commit -m "it\'s fine"']:
    run('UserPromptSubmit')
    check(f'backticks in single quotes are text: {c!r}', tool('Bash', command=c) is None)
for c in ['git commit -m "Fix `npm run build` flake"', 'echo $(npm run build)', 'echo `npm test`']:
    run('UserPromptSubmit')
    check(f'backticks in double quotes and unquoted text are commands: {c!r}', denied(tool('Bash', command=c), OPS))

# A command nested deeper than 4 levels cannot be read: denied, with no approve word
def nest(n, inner):
    return inner if n == 0 else 'echo "$(' + nest(n - 1, inner) + ')"'


NEST5, NEST4 = nest(5, 'npm run build'), nest(4, 'npm run build')
for c in (NEST5, nest(5, 'ls')):
    run('UserPromptSubmit')
    o = tool('Bash', command=c)
    check(f'nested too deep: denied as unreadable: {c[:30]!r}', denied(o) and 'cannot read this command' in o['hookSpecificOutput']['permissionDecisionReason'] and 'approve' not in o['hookSpecificOutput']['permissionDecisionReason'].lower())
run('UserPromptSubmit')
check('nested 4 levels: read as before (a long run is denied as a long run)', denied(tool('Bash', command=NEST4), OPS))

# Round 6: what the guard cannot read is denied plainly (no approve word); what it can read is read
def unread(c):
    run('UserPromptSubmit')
    o = tool('Bash', command=c)
    r = ((o or {}).get('hookSpecificOutput') or {}).get('permissionDecisionReason', '')
    return denied(o) and 'cannot read this command' in r and 'approve' not in r.lower()


for c in ('echo "abc', "echo 'abc", 'echo "$(git log -1 --format="%an\'s"; npm run build', "bash -c 'GIT_SSH_COMMAND=\"ssh;x\" npm run build\necho \"'", 'X="a;b" npm run build\necho \'',
          'X="a&b" npm run build\necho \'', "X='(' npm run build\necho \"", "(true)#it's\nX=\"a;b\" npm run build", 'cat <<EOF$(true)\nit\'s\nEOF$(true)\nX="a;b" npm run build',
          'cat <<$"EOF"\nit\'s\nEOF\nX="a;b" npm run build', "base64 -d <<<'x' | bash", "rev <<<'x' | bash", 'curl x | sh', 'cat file | bash', 'xxd -r | sh', 'bash <(curl x)',
          '/usr/bin/np? run build', '$(echo git) push origin main', '$CMD push origin main'):
    check(f'unreadable: denied plainly: {c!r}', unread(c))
for c in ['nohup -- CMD', 'nice -n -5 CMD', 'lockf -k f CMD', "sandbox-exec -p '(version 1)' CMD", 'xcrun CMD', 'taskpolicy -b CMD', 'a[1]=x CMD', 'x+=1 CMD', 'repeat 1 CMD',
          '{ true } always { CMD }', 'npm $\'run\' build', 'BRACE', '{npm,run} build', 'npm run {build,test}']:
    run('UserPromptSubmit')
    check(f'long run the shell runs is denied (round 6): {c!r}', denied(tool('Bash', command=c.replace('CMD', 'npm run build').replace('BRACE', '{npm,run,build}')), OPS))
for c in ['"$PYTHON" tools/x.py', '$EDITOR file', 'echo ls | bash', "cat <<'EOF' | bash\nls\nEOF", 'curl x | jq .', 'ls *.py', 'case x in *) echo a;; esac']:
    run('UserPromptSubmit')
    check(f'readable, no long run: allowed: {c!r}', tool('Bash', command=c) is None)
import resource as _r, time as _t


def _cpu():   # CPU time of the child processes: a busy machine does not change it
    u = _r.getrusage(_r.RUSAGE_CHILDREN)
    return u.ru_utime + u.ru_stime


_LINE = "- Fix the press job `queue` sort (#12): it's done; see (a|b) & c; \"q\" # note\n"
_BIG = (_LINE * 3000)[:150000]
_BIG = _BIG[:_BIG.rindex('\n') + 1]
for name, c in (('a 150 KB double-quoted -m', 'git commit -m "' + _BIG.replace('"', '').replace('`', '') + '"'),
                ('a 150 KB quoted heredoc', "gh pr create --title t --body \"$(cat <<'EOF'\n" + _BIG + "\nEOF\n)\"")):
    run('UserPromptSubmit')
    t0 = _cpu()
    o = tool('Bash', command=c)
    dt = _cpu() - t0
    check('speed: %s is allowed in %.2f s (CPU, under 3 s)' % (name, dt), o is None and dt < 3)
# Round 9: $'a' matched two ways in a regex: 24 of them took 58 s
for n in (24, 64):
    run('UserPromptSubmit')
    t0 = _cpu()
    tool('Bash', command='git push origin main; x=' + "$'a'" * n)
    dt = _cpu() - t0
    check("redos: x=$'a' x%d is decided in %.2f s CPU (under 0.5 s)" % (n, dt), dt < 0.5)
# Round 7: a work budget, and the hidden forms of the validator's round 7
for name, c in (('the push line and 28 lines of echo "$(cat <<E', 'git push origin main\n' + 'echo "$(cat <<E\n' * 28), ('bash -c and 48 of them', "bash -c 'git push origin main\n" + 'echo "$(cat <<E\n' * 48 + "'"),
                ('an open " and $(echo a x3000', 'echo "' + '$(echo a ' * 3000)):
    t0 = _cpu()
    ok = unread(c)
    dt = _cpu() - t0
    check('budget: %s is denied plainly in %.2f s CPU (under 2 s)' % (name, dt), ok and dt < 2)
for c in ("bash -c \"$(base64 -d f)\"", 'eval "$(base64 -d f)"', 'x | bash /dev/stdin', 'x | zsh /dev/fd/0', "echo ${(e):-'$(npm run build)'}", "PS4='$(npm run build)' bash -xc :"):
    check(f'round 7: unreadable or long run: denied: {c!r}', unread(c) or denied(tool('Bash', command=c), OPS))
for c in ['arch -arch arm64 CMD', '/usr/bin/arch -arm64 CMD', 'nice -n +5 CMD', 'nice -n+5 CMD', 'caffeinate -- CMD', 'caffeinate -i -- CMD', '/usr/bin/caffeinate -i CMD', '- CMD',
          "T=\"$(jq -r .t f | tr -d '\"')\" CMD", 'echo -n CMD | sh', 'echo -E CMD | sh', 'printf %s CMD | sh']:
    run('UserPromptSubmit')
    check(f'long run the shell runs is denied (round 7): {c!r}', denied(tool('Bash', command=c.replace('CMD', 'npm run build')), OPS))
for c in ['eval "$(ssh-agent -s)"', 'eval "$(pyenv init -)"', 'eval "$(brew shellenv)"', 'eval "$(direnv hook bash)"', '"$PYTHON" tools/merge-check.py', '$(brew --prefix)/bin/python3 tools/merge-check.py']:
    run('UserPromptSubmit')
    check(f'readable, allowed (round 7): {c!r}', tool('Bash', command=c) is None)
# I25: a heredoc body, a quoted string and a comment are text, not commands. A long-run word at the start of a line in
# them is not a long run. The command around them, and a body that a shell reads, still are.
HEREDOC_TEXT = [
    'cat <<EOF\nnpm test\nEOF', "cat <<'EOF'\nnpm test\nEOF", 'cat <<"EOF"\nmake\nEOF', 'cat <<-EOF\n\tnpm test\n\tEOF',
    'cat <<- EOF\n\tmake\n\tEOF', 'cat <<\\EOF\nmake\nEOF', 'cat <<E\\OF\nmake\nEOF', "cat <<$'EOF'\nmake\nEOF",
    'cat > notes.txt <<EOF\nmake build\nnpm install\nEOF', 'cat <<EOF >out.txt\nmake\nEOF', "cat <<'EOF' | tee f\nmake\nEOF",
    'cat <<EOF && echo ok\nmake\nEOF', 'cat <<EOF\r\nmake\r\nEOF\r\n', "cat <<EOF\nit's\nmake\nEOF",
    'cat <<EOF\nsay "hi\nmake\nEOF', 'cat <<\'EOF\'\n$(make)\n`make`\nEOF', 'cat <<A; cat <<B\nmake\nA\nnpm test\nB',
    "git commit -F - <<'EOF'\nFix the build\n\nmake works again\nEOF", 'git commit -m "$(cat <<\'EOF\'\nmsg\nmake\nEOF\n)"',
    "python3 - <<'PY'\nprint('x')\nnpm test\nPY", 'gh pr create --body "$(cat <<\'EOF\'\nRun `npm test` and make (see [a](b))\nEOF\n)"',
    'git commit -m "$(cat <<\'EOF\'\nfix `make` [Claude Code](https://claude.com/claude-code)\nnpm test\nEOF\n)"', 'tee f <<EOF >/dev/null\nmake\nEOF', 'cat <<EOF\nmake\nEOF\n',
    'echo "line one\nmake\nline three"', "echo 'a\nnpm test\nb'", 'git commit -m "fix\nnpm install\nmore"',
    "echo hi # it's done\nls", '# note: make sure\nls', 'ls # npm test\nls', 'echo $#\nls', 'echo ${#PATH}\nls']
for cmd in HEREDOC_TEXT:
    run('UserPromptSubmit')
    check(f'heredoc, quote or comment text is not a long run: {cmd!r}', tool('Bash', command=cmd) is None)
for cmd in ['cat <<EOF\nnpm test\nEOF\nmake', 'cat <<EOF\nnpm test\nEOF\n\nnpm run build', 'cat <<EOF && make\ntext\nEOF',
            "git commit -F - <<'EOF' && npm test\nmsg\nEOF", 'bash <<EOF\nmake\nEOF', "sh <<'EOF'\nnpm test\nEOF",
            'cat <<EOF | bash\nmake\nEOF', 'echo "a\nb" && make', "echo hi # it's\nnpm test", "echo 'it''s'\nnpm test",
            'echo x # c\nmake', 'cat <<EOF\ntext\nEOF\n# note\nnpm test', 'echo $#; make',
            '>/dev/null make', '2>&1 npm test', '<<"EOF" bash\nmake\nEOF', 'echo "make" | bash', 'echo $(echo a)#x; make',
            "echo `echo 'a`; make; echo '", 'echo `echo a #x` ; make', 'x=`date #now`; npm test', 'cat <<EOF\n$(make)\nEOF',
            'cat <<EOF\n`npm test`\nEOF', "echo $'a\\'b'; make", 'time -p make', 'caffeinate -i make', 'function f { make; }; f',
            "{ echo 'make'; } | bash", 'bash <(echo make)']:
    run('UserPromptSubmit')
    out = tool('Bash', command=cmd)
    check(f'long run beside text or in a shell body is denied: {cmd!r}', denied(out, OPS) or (cmd == "echo `echo 'a`; make; echo '" and denied(out)))
run('UserPromptSubmit')

# File count: read-type Bash commands count more than one lookup for many files
def fresh():
    run('UserPromptSubmit')


def count():
    return json.load(open(os.path.join(KIT, 'state.json')))['guard']['s1']['n']


for cmd, cost in [('head -1 a b c', 1), ('head -1 a b c d', 2), ('cat *.md', 2), ('grep x a b c d e', 1),
                  ('head -n 5 a b c', 1), ('tail -n 5 a', 1), ('sed -n 1,5p a b c d', 2),
                  ('wc -l a b c d', 2), ('cat a b | head -1', 1), ('cat a b c && wc -l d', 2), ('nl a', 1),
                  ('ls a b c d e f', 1), ('cat a >/dev/null', 1),
                  ('timeout 5 head -1 a b c d', 2), ('command cat *.md', 2)]:
    fresh()
    check(f'file count {cost} lookup(s): {cmd}', tool('Bash', command=cmd) is None and count() == cost)
fresh()
tool('Bash', command='git commit -m "a; cat b c d e f g h"')
check('quoted file names are not counted', count() == 1)
fresh()
tool('Bash', command='head -1 a b c d')
check('4 files then a 2nd call: denied', denied(tool('Read', file_path='/a'), LOOK))
fresh()
tool('Bash', command='head -1 a b c')
check('3 files then a 2nd call: allowed', tool('Read', file_path='/a') is None)
fresh()
# I22 (decided: keep): a 1st call of cost 2 (4 to 6 files) is the whole budget, the same total as two calls of 3 files.
# Splitting the files gives no more, and the 7th file is denied either way.
check('1st call of 6 files (cost 2): allowed, and it is the whole budget', tool('Bash', command='head -1 a b c d e f') is None
      and count() == 2 and denied(tool('Bash', command='head -1 g'), LOOK))
fresh()
check('6 files in two calls of 3: allowed, same total', tool('Bash', command='head -1 a b c') is None
      and tool('Bash', command='head -1 d e f') is None and count() == 2)
check('the 7th file after them: denied', denied(tool('Bash', command='head -1 g'), LOOK))
fresh()
check('first call of 7 files (cost 3): denied', denied(tool('Bash', command='head -1 a b c d e f g'), LOOK))
check('denied call not counted: a Read then passes', tool('Read', file_path='/a') is None)
fresh()
tool('Read', file_path='/a')
check('1 lookup then a 4-file command (1+2>2): denied', denied(tool('Bash', command='head -1 a b c d'), LOOK))

# PostToolUse: a note over 8,000 characters
note = 'That lookup was too big for inline. Delegate the next one.'
big = run('PostToolUse', tool_name='Read', tool_input={}, tool_response={'file': {'content': 'x' * 9000}})
check('PostToolUse over 8,000 adds the note',
      (big or {}).get('hookSpecificOutput', {}).get('additionalContext') == note
      and big['hookSpecificOutput']['hookEventName'] == 'PostToolUse' and 'decision' not in big)
check('PostToolUse under 8,000: nothing',
      run('PostToolUse', tool_name='Read', tool_input={}, tool_response='x' * 7000) is None)
check('PostToolUse of a non-lookup tool: nothing',
      run('PostToolUse', tool_name='Edit', tool_input={}, tool_response='x' * 9000) is None)
check('PostToolUse in a subagent: nothing',
      run('PostToolUse', tool_name='Read', tool_input={}, tool_response='x' * 9000, agent_id='a1') is None)

# Log
log = open(LOG).read().splitlines()
check('deny lines logged with "guard  deny"', any(l[20:].startswith('guard  deny   s1') for l in log))
check('big result logged with "guard  big"', any(l[20:].startswith('guard  big') for l in log))
check('no error lines in the log', not any('error' in l for l in log))

# Old entries dropped after a day
st = json.load(open(os.path.join(KIT, 'state.json')))
st['guard']['old'] = {'n': 2, 'at': 0}
json.dump(st, open(os.path.join(KIT, 'state.json'), 'w'))
run('UserPromptSubmit')
check('entries older than a day dropped', 'old' not in json.load(open(os.path.join(KIT, 'state.json'))).get('guard', {}))

# install-hooks.py: a temp HOME, and a temp kit folder (the parent of the hooks folder)
home = os.path.join(tmp, 'home')
ikit = os.path.join(tmp, 'ikit')
os.makedirs(os.path.join(home, '.claude'))
shutil.copytree(HOOKS, os.path.join(ikit, 'hooks'))
other = {'hooks': {'PreToolUse': [{'hooks': [{'type': 'command', 'command': 'other-hook.sh'}]}]}}
SET = os.path.join(home, '.claude', 'settings.json')
json.dump(other, open(SET, 'w'))
IENV = dict(os.environ, HOME=home)
IENV.pop('STTARK_KIT_DIR', None)


def install(*args):
    return subprocess.run([sys.executable, os.path.join(ikit, 'hooks', 'install-hooks.py')] + list(args),
                          capture_output=True, text=True, env=IENV).stdout.strip()


def guard_events():
    s = json.load(open(SET))
    return sorted(e for e, gs in s.get('hooks', {}).items()
                  if any('inline-guard.py' in h.get('command', '') for g in gs for h in g.get('hooks', [])))


ALL = ['PostToolUse', 'PreToolUse', 'UserPromptSubmit']


def guard_groups(event):
    return [g for g in json.load(open(SET))['hooks'][event]
            if any('inline-guard.py' in h.get('command', '') for h in g['hooks'])]

install()
check('install, switch off: no guard entries', guard_events() == [])
check('--status inline false', json.loads(install('--status'))['inline'] is False)
out = install('--orchestrator', 'on')
check('--orchestrator on: guard entries in all three events', guard_events() == ALL)
check('--orchestrator on: output says inline on, subrules on, uicheck on, daylog on', out.endswith('inline on, subrules on, uicheck on, daylog on, prod on'))
pre, post, ups = (guard_groups(e)[0] for e in ('PreToolUse', 'PostToolUse', 'UserPromptSubmit'))
check('PreToolUse matcher set',
      pre['matcher'] == '^(Read|Grep|Glob|Bash|WebFetch|WebSearch|Edit|Write|MultiEdit|NotebookEdit|Agent|Task|mcp__.*)$')
check('PostToolUse matcher set', post['matcher'] == '^(Read|Grep|Glob|Bash|WebFetch|WebSearch|mcp__.*)$')
check('UserPromptSubmit has no matcher', 'matcher' not in ups)
import re
for name, want in [('Read', 1), ('Bash', 1), ('Edit', 1), ('Agent', 1), ('Task', 1), ('mcp__x__get_y', 1),
                   ('mcp__plugin_a_b__list', 1), ('NotebookEdit', 1), ('Thread', 0), ('Reader', 0), ('TodoWrite', 0)]:
    check(f'PreToolUse matcher on {name}: {"match" if want else "no match"}',
          bool(re.search(pre['matcher'], name)) == bool(want))
check('PostToolUse matcher: lookups and mcp only',
      all(re.search(post['matcher'], n) for n in ('Grep', 'mcp__a__b')) and not re.search(post['matcher'], 'Edit'))
check('--status inline true', json.loads(install('--status'))['inline'] is True)
install()
check('launch run, switch on: guard entries kept, one copy each',
      guard_events() == ALL and json.dumps(json.load(open(SET))).count('inline-guard.py') == 3)
check('launch run with nothing new: unchanged', install() == 'unchanged')
out = install('--orchestrator', 'off')
check('--orchestrator off: guard entries out', guard_events() == [])
check('--orchestrator off: output says inline off, subrules off, uicheck off, daylog off', out.endswith('inline off, subrules off, uicheck off, daylog off, prod off'))
json.dump({'orchestrator': True}, open(os.path.join(ikit, 'state.json'), 'w'))   # switched on by hand
install()
check('launch run brings guard entries in line with the switch (on)', guard_events() == ALL)
json.dump({'orchestrator': False}, open(os.path.join(ikit, 'state.json'), 'w'))
install()
check('launch run brings guard entries in line with the switch (off)', guard_events() == [])
install('--orchestrator', 'on')
install('--remove')
check('--remove: guard entries out, switch on', guard_events() == [])
check('other hooks left alone',
      any(h.get('command') == 'other-hook.sh' for g in json.load(open(SET))['hooks']['PreToolUse'] for h in g['hooks']))

# "left alone, not ours": said once, then only when the list changes
os.makedirs(os.path.join(ikit, 'skills', 'mine'))
open(os.path.join(ikit, 'skills', 'mine', 'SKILL.md'), 'w').write('ours\n')
os.makedirs(os.path.join(home, '.claude', 'skills', 'mine'))
open(os.path.join(home, '.claude', 'skills', 'mine', 'SKILL.md'), 'w').write('theirs\n')
install('--orchestrator', 'off')
NOTE = 'left alone, not ours'
check('same-named skill: said on the first run', NOTE in install('--orchestrator', 'on'))
check('same-named skill: not said on the next run', NOTE not in install() and NOTE not in install('--orchestrator', 'on'))
os.makedirs(os.path.join(ikit, 'skills', 'mine2'))
open(os.path.join(ikit, 'skills', 'mine2', 'SKILL.md'), 'w').write('ours\n')
os.makedirs(os.path.join(home, '.claude', 'skills', 'mine2'))
check('same-named skill: said again when the list changes', NOTE in install())
check('same-named skill: not said after that', NOTE not in install())

shutil.rmtree(tmp)
print(f'\n{len(passed)} passed, {len(failed)} failed')
sys.exit(1 if failed else 0)

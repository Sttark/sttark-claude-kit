#!/usr/bin/python3
"""Tests the rule about files that the effort hook gives with each prompt (FILE_RULE in Resources/hooks/effort-hook.py):
a file in the session's folders gets a Markdown link with a path from the working directory, any other file gets
claude-show <path> and its link (also a file an agent wrote in its own worktree), a reader on a phone gets the SendUserFile tool, claude-link only comes in while the link server is on and only when
SendUserFile is not in the session, and never a network address of the Mac. On copies: a temp state folder, log and
HOME; the hook runs as the app runs it, with the prompt on its input. No model is called. Prints each case; exits 1 if
any fails.
Run: /usr/bin/python3 tools/file-rule-test.py"""
import json, os, re, shutil, subprocess, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
HOOK = os.path.normpath(os.path.join(HERE, '../Resources/hooks/effort-hook.py'))
T = tempfile.mkdtemp(prefix='file-rule-test-')
HOME, KIT, LOG = (os.path.join(T, x) for x in ('home', 'kit', 'log'))
os.makedirs(KIT)
os.makedirs(os.path.join(HOME, '.claude'))
ENV = {k: v for k, v in os.environ.items() if not k.startswith('CLAUDE') and k != 'STTARK_WAIT_LEVEL'}
ENV.update(HOME=HOME, STTARK_KIT_DIR=KIT, STTARK_KIT_LOG=LOG, STTARK_EFFORT_DRY='1')
failed = []


def check(name, ok, detail=''):
    print(('ok    ' if ok else 'FAIL  ') + name + ('' if ok else f'  -- {detail}'))
    if not ok:
        failed.append(name)


def prompt_rules(state):
    """What the hook adds to a prompt, with this state file: the additionalContext of its answer."""
    with open(os.path.join(KIT, 'state.json'), 'w') as f:
        json.dump(state, f)
    r = subprocess.run([sys.executable, HOOK], input=json.dumps({'hook_event_name': 'UserPromptSubmit', 'prompt': 'Make the chart',
                       'session_id': 'x'}), capture_output=True, text=True, env=ENV, timeout=60)
    try:
        return json.loads(r.stdout.strip().splitlines()[-1])['hookSpecificOutput']['additionalContext']
    except (ValueError, IndexError, KeyError):
        return ''


def sentences(text):
    return [s for s in re.split(r'(?<=[.:])\s+(?=[A-Z])', text) if s]


try:
    # ---- 1. the rule comes with every prompt, with no switch and no state file ----
    try:
        os.remove(os.path.join(KIT, 'state.json'))
    except OSError:
        pass
    r = subprocess.run([sys.executable, HOOK], input=json.dumps({'hook_event_name': 'UserPromptSubmit', 'prompt': 'Hi', 'session_id': 'x'}),
                       capture_output=True, text=True, env=ENV, timeout=60)
    first = json.loads(r.stdout.strip().splitlines()[-1])['hookSpecificOutput']['additionalContext'] if r.stdout.strip() else ''
    check('a Mac with no state file still gets the rule about files', first.startswith('Files from Sttark Claude Kit:'), first[:120] or r.stderr[-200:])

    off = prompt_rules({'file_links': False})
    check('the link server off: the rule is there', off.startswith('Files from Sttark Claude Kit:'), off[:120])
    check('a file in the working directory or an added folder: a Markdown link, a path from the working directory, with the example',
          'Markdown link' in off and 'working directory' in off and 'added folder' in off and '[README.md](README.md)' in off
          and ':39' not in off, off)
    check('a person on a phone: SendUserFile, a file card on the Mac and on the phone',
          'SendUserFile' in off and 'can read on a phone' in off and 'file card' in off
          and 'on the Mac and on the phone' in off, off)
    check('any other place, an agent\'s own worktree too: run claude-show <path> and give the link it prints',
          'any other place' in off and 'own worktree' in off and 'run claude-show <path> and give the link it prints' in off, off)
    check('claude-show comes once, before the SendUserFile sentence',
          off.count('claude-show') == 1 and off.index('claude-show') < off.index('SendUserFile'), off)
    check('never a file path alone', 'do not give a file path alone' in off.lower(), off)
    check('the link server off: no claude-link and no address of the Mac', 'claude-link' not in off and 'http' not in off and '8732' not in off
          and '.local' not in off, off)
    check('the old words about a link that claude-link prints are gone', 'link it prints, as a clickable link' not in off
          and 'opens nothing' not in off, off)
    check('the rule is short (under 650 characters)', len(off) < 650, len(off))

    on = prompt_rules({'file_links': True})
    check('the link server on: the same rule, then claude-link', on.startswith(off) and 'claude-link <path>' in on, on)
    check('claude-link only when SendUserFile is not in the session, and the person turned the link server on',
          'If SendUserFile is not in this session' in on and 'turned on the link server' in on
          and on.index('SendUserFile') < on.index('claude-link'), on)
    check('claude-link comes once and after the SendUserFile sentence', on.count('claude-link') == 1, on)

    # ---- 2. the other rules and the file rule together ----
    both = prompt_rules({'file_links': False, 'claude_window': True})
    parts = both.split('\n\n')
    check('the browser rule and the file rule are two paragraphs of one answer',
          len(parts) == 2 and parts[0].startswith('Browser rule from Sttark Claude Kit:') and parts[1] == off, [p[:40] for p in parts])
    check('the browser rule off: the answer is only the file rule', '\n\n' not in off and 'Browser rule' not in off, off)

    # ---- 3. the words: STE-sized sentences, no dash marks ----
    long_ = [s for s in sentences(on) if len(s.split()) > 20]
    check('no sentence is longer than 20 words', not long_, long_)
    check('no em dash and no double hyphen in the rule', '—' not in on and '--' not in on, on)
finally:
    shutil.rmtree(T, ignore_errors=True)

print('\n%d failed: %s' % (len(failed), ', '.join(failed)) if failed else '\nall passed')
sys.exit(1 if failed else 0)

#!/usr/bin/python3
"""Tests the reply watch (Resources/hooks/watch.py) on copies: a test folder and log (STTARK_KIT_DIR, STTARK_KIT_LOG),
made-up sessions and transcripts, a JSON file for the Keychain (STTARK_MAIL_KEYS), a stand-in for Google on this Mac
(STTARK_MAIL_GOOGLE) and a stand-in for `claude -p` (no model call, no real mailbox, no session is started):
- the facts from a session's records: a draft's addresses, domain and thread, a web form an agent sent (on a form
  service, so the site that holds it counts), an Asana comment, a Chat post, an email reply wait; and what is no
  contact: a sign-in, an order, a read of an old message; a new line read once, a line still being written later;
- a mailbox this Mac reads (no model): the form's answer, a ticket system's notice and a reply in the draft's thread
  bring the session back, once, with one prompt; a newsletter from that domain, mail older than the contact or the
  watch, and a message the session already read do not; one message goes to one session (a thread before a domain,
  then the newest); a colleague's address counts only in its thread;
- the first read after an update looks back to a session's oldest open wait (the backfill), not further;
- the person's own mailbox with no sign-in: one Haiku run for every session (stand-in), an Asana notice and a Chat
  post; a run that skips a call fails the read and tries the same window again;
- delivery: a session in a turn is tried again; one that read the message by itself is not brought back; one the
  Kit started moments ago (a wait brought it back) waits for that turn; a wait never ends on a message the watch
  brought the session back for, and the watch skips one a wait ended on;
- narrow and broad matches, with a stand-in for the Haiku check (STTARK_WATCH_MODEL): a reply in a draft's thread, a
  comment on an Asana task and a Chat reply in the thread of the session's post come back with no check; a post in a
  direct message or a room, mail from the same sender in a new thread, from the domain and from a form's site are
  checked, and only a YES comes back; a NO is logged and sends nothing; two sessions are each asked; a check that
  fails comes back all the same; the check waits at a usage hold, and holds 8 checks a minute; the check reads the
  session's name, its first prompt, the text it typed and sent, and the new message;
- the Stop check: a web form or a draft with only a time wait is noted, with the command to set; a reply wait is not;
- only a command the shell runs counts: claude-window or claude-wait named in a here-document (an agent that edits a
  test), in quotes or in a commit message is no contact and no wait; one run by a variable set to its path, with
  code from a file the same command writes, is;
- the person's own replies, from the case that asked for it (with made-up names): the watch brings a session back for
  a new thread, its note kept in the Kit is about that thread, and the person's own reply there, in the same read,
  marks the note You replied and brings the session back with a note (no alert); a draft is no reply; once only; a
  kept message in a turn for a wait with no thread is about no place; an email reply wait stays open, shows You
  replied and brings its session back the first time, a later reply only notes it for the next prompt, which gets it
  once; the person sends the session's draft and its next turn is about other work: told, with the wait to set; a reply
  the session read itself, or a mail it sent itself with claude-window, is not told; Chat (in the thread of its post
  with no check, else checked) and Asana (the person's own comment, never the session's own or someone else's) go in
  one note;
- the person's voice, with a voice file in the test folder (STTARK_VOICE_FILE) and a stand-in for its Haiku check: a
  Gmail draft the person sent with a softer opening (one line learned, the file made from the drafts skill's text),
  one with only a date changed (NONE, nothing written), each message once, nothing with the working rules switch off;
  a mail whose start matches a draft is read whole (a mailbox this Mac reads: with the Gmail API at once; with no
  sign-in: one gmail_read_message in the next Workrouter run, the body from the tool's result), its words up to the
  quote compared with the whole draft, and no other mail read whole; a whole read that fails, or no run in a day: the
  start, as before; drafts shown in the chat after their label lines, one sent in Chat with changes (a second line) and
  one sent in Asana as it was (no call); a call that fails is tried once more; an answer that is not one plain line is
  not written;
- the person sends a session's draft in a Chat space the session only read (the case that asked for it, with made-up
  names): a Workrouter read of a space is a key for 3 days (not one with only old posts, never one that weakens a
  post's); the message goes to that session alone, with no check, as its own reply with a note that says the person
  sent its draft, and its voice check; the session watches the space from then on; a draft it posted itself through
  Workrouter is not told; a message of the person's that is no draft is checked for each session as before.
Run from the repo root: /usr/bin/python3 tools/watch-test.py"""
import base64, contextlib, importlib.util, io, json, os, re, stat, sys, tempfile, threading, time, urllib.parse
from http.server import BaseHTTPRequestHandler, HTTPServer

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HOOKS = os.path.join(ROOT, 'Resources', 'hooks')
d = tempfile.mkdtemp(prefix='kit-watch-')
ME = 'person@sample.example'
fails = 0


def check(what, ok):
    global fails
    print(('ok   ' if ok else 'FAIL ') + what)
    fails += not ok


NOW = time.time()
T0 = NOW - 6 * 3600


def iso(t):
    return time.strftime('%Y-%m-%dT%H:%M:%S.000Z', time.gmtime(t))


def rfc(t):
    return time.strftime('%a, %d %b %Y %H:%M:%S +0000', time.gmtime(t))


# --- made-up mail, served by a stand-in for Google (direct reads) and for claude -p (Workrouter) --------------------
MAIL = []


def mail(mid, tid, sender, subject, at, snippet='', body='', to=ME):
    MAIL.append({'id': mid, 'thread_id': tid, 'from': sender, 'to': to, 'subject': subject, 'at': int(at),
                 'snippet': snippet or subject, 'body': body or snippet or subject})


def search(q, box):
    """What Gmail answers for a watch search: after:, -from:me and the {...} group of from: and subject: terms; or,
    for the person's own replies, from:<address> before the group and -in:drafts."""
    after = int(re.search(r'after:(\d+)', q).group(1))
    group = re.search(r'\{(.*)\}', q)
    src = group.group(1) if group else q.replace('-from:me', '')
    terms = [(k, v.strip('()')) for k, v in re.findall(r'(from|subject):("[^"]*"|\S+)', src)]
    own = re.search(r'(?:^|\s)from:(\S+@\S+)\s', q.split('{')[0] + ' ') if group else None
    out = []
    for m in sorted(MAIL, key=lambda m: -m['at']):
        if m['at'] <= after or (own.group(1).lower() not in m['from'].lower() or m.get('draft') if own
                                else box in m['from'].lower()):
            continue
        if terms and not any((k == 'from' and v.lower() in m['from'].lower()) or
                             (k == 'subject' and v.strip('"').lower() in m['subject'].lower()) for k, v in terms):
            continue
        out.append(m)
    return out


g = {'queries': [], 'full': []}


class Google(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def answer(self, body):
        raw = json.dumps(body).encode()
        self.send_response(200)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_POST(self):
        self.rfile.read(int(self.headers['Content-Length']))
        self.answer({'access_token': 'at-1', 'expires_in': 3599})

    def do_GET(self):
        u = urllib.parse.urlparse(self.path)
        q = {k: v[0] for k, v in urllib.parse.parse_qs(u.query).items()}
        base = '/gmail/v1/users/me/messages'
        if u.path == base:
            g['queries'].append(q['q'])
            hits, start, n = search(q['q'], ME), int(q.get('pageToken') or 0), int(q.get('maxResults') or 100)
            body = {'messages': [{'id': m['id'], 'threadId': m['thread_id']} for m in hits[start:start + n]]}
            if start + n < len(hits):
                body['nextPageToken'] = str(start + n)
            return self.answer(body)
        def message(m):
            headers = [{'name': 'From', 'value': m['from']}, {'name': 'To', 'value': m['to']},
                       {'name': 'Subject', 'value': m['subject']}, {'name': 'Date', 'value': rfc(m['at'])}]
            return {'id': m['id'], 'threadId': m['thread_id'], 'internalDate': str(m['at'] * 1000), 'snippet': m['snippet'],
                    'payload': {'headers': headers, 'mimeType': 'text/plain',
                                'body': {'data': base64.urlsafe_b64encode(m['body'].encode()).decode()}}}
        if u.path.startswith('/gmail/v1/users/me/threads/'):  # a wait's read of its thread: oldest first
            tid = urllib.parse.unquote(u.path.rsplit('/', 1)[1])
            return self.answer({'messages': [message(x) for x in sorted(MAIL, key=lambda x: x['at'])
                                             if x['thread_id'] == tid and not x.get('draft')]})
        m = [x for x in MAIL if u.path == base + '/' + x['id']][0]
        if q.get('format') == 'full':  # a read of the whole message, not a search's metadata
            g['full'].append(m['id'])
        self.answer(message(m))


server = HTTPServer(('127.0.0.1', 0), Google)
threading.Thread(target=server.serve_forever, daemon=True).start()
KIT = os.path.join(d, 'kit')
os.makedirs(KIT)
KEYS = os.path.join(d, 'keys.json')
os.environ.update(STTARK_KIT_DIR=KIT, STTARK_KIT_LOG=os.path.join(d, 'log'), STTARK_MAIL_KEYS=KEYS,
                  STTARK_MAIL_GOOGLE='http://127.0.0.1:%d' % server.server_address[1], STTARK_WAIT_DRY='1',
                  STTARK_VOICE_FILE=os.path.join(d, 'skills', 'my-voice', 'SKILL.md'))


def load(name):
    spec = importlib.util.spec_from_file_location(name.replace('-', '_'), os.path.join(HOOKS, name + '.py'))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


watch, wait = load('watch'), load('wait')
watch.ME = ME
wait.me = lambda: ME
watch.held = lambda: False

fake = os.path.join(d, 'claude')
open(fake, 'w').write('''#!/usr/bin/python3
import json, os, re, sys
p = sys.stdin.read()
open(os.environ['FAKE_DIR'] + '/prompts', 'a').write(p + '\\n')
answers = json.load(open(os.environ['FAKE_DIR'] + '/answers.json'))
print(json.dumps({'type': 'system', 'subtype': 'init', 'mcp_servers': [], 'tools': []}))
for n, line in enumerate(re.findall(r'^\\d+\\. (\\S+) (\\{.*\\})$', p, re.M)):
    name, args = line[0], json.loads(line[1])
    key = args.get('query') or args.get('space_id') or args.get('task_gid') or args.get('message_id') or name
    if os.environ.get('FAKE_SKIP') and os.environ['FAKE_SKIP'] in name:
        continue
    print(json.dumps({'type': 'assistant', 'message': {'content': [{'type': 'tool_use', 'id': 't%d' % n, 'name': name, 'input': args}]}}))
    print(json.dumps({'type': 'user', 'message': {'content': [{'type': 'tool_result', 'tool_use_id': 't%d' % n, 'is_error': False,
                                                              'content': [{'type': 'text', 'text': json.dumps(answers.get(key[:40], {}))}]}]}}))
print(json.dumps({'type': 'result', 'result': 'done'}))
''')
os.chmod(fake, os.stat(fake).st_mode | stat.S_IEXEC)
wait.CLAUDE = fake
os.environ['FAKE_DIR'] = d
json.dump({}, open(os.path.join(d, 'answers.json'), 'w'))
# a stand-in for the Haiku check of a broad match: each rule [session name, words in the new message, answer], the
# first that fits; YES when none does. FAIL exits 1, as a call that fails. The voice check (a question that starts with
# the lines already learned) has its own rules [words in the sent message, answer], NONE when none fits.
judge = os.path.join(d, 'judge')
open(judge, 'w').write('''#!/usr/bin/python3
import json, os, sys
q = sys.stdin.read()
if q.startswith('Lines already learned:'):
    open(os.environ['FAKE_DIR'] + '/voiceasked', 'a').write(q + '\\n=====\\n')
    for words, answer in json.load(open(os.environ['FAKE_DIR'] + '/voice.json')):
        if words in q.split('The message the person sent')[-1]:
            if answer == 'FAIL':
                sys.exit(1)
            print(answer)
            sys.exit(0)
    print('NONE')
    sys.exit(0)
open(os.environ['FAKE_DIR'] + '/asked', 'a').write(q + '\\n=====\\n')
name = q.split('\\n')[0]
new = q.split('The new message.')[-1]
for who, words, answer in json.load(open(os.environ['FAKE_DIR'] + '/judge.json')):
    if who in name and words in new:
        if answer == 'FAIL':
            sys.exit(1)
        print(answer)
        sys.exit(0)
print('YES - it answers the session')
''')
os.chmod(judge, os.stat(judge).st_mode | stat.S_IEXEC)
watch.STUB = judge
json.dump([], open(os.path.join(d, 'judge.json'), 'w'))
json.dump([], open(os.path.join(d, 'voice.json'), 'w'))

def fresh():
    """A watch with no state yet, as on the first check after an update."""
    if os.path.exists(watch.FILE):
        os.remove(watch.FILE)


# --- made-up sessions: their records -------------------------------------------------------------------------------
n = [0]


def use(name, inp, at, result, err=False):
    n[0] += 1
    i = 'toolu_%04d' % n[0]
    return [{'type': 'assistant', 'timestamp': iso(at), 'cwd': '/tmp/site', 'message': {'content': [
                {'type': 'tool_use', 'id': i, 'name': name, 'input': inp}]}},
            {'type': 'user', 'timestamp': iso(at), 'message': {'content': [
                {'type': 'tool_result', 'tool_use_id': i, 'is_error': err, 'content': [{'type': 'text', 'text': result}]}]}}]


def person(text, at):
    return [{'type': 'user', 'timestamp': iso(at), 'message': {'role': 'user', 'content': text}}]


def write(path, lines, mode='w'):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, mode) as f:
        f.write(''.join(json.dumps(x, ensure_ascii=False) + '\n' for x in lines))


WR = 'mcp__claude_ai_Sttark_Workrouter__'
PROJ = os.path.join(d, 'projects')
TP1 = os.path.join(PROJ, 'site.jsonl')
draft = use(WR + 'gmail_create_draft', {'to': 'Alex <alex@kingsample.example>', 'cc': 'pat@banksample.example, friend@gmail.com',
                                         'subject': 'Closing', 'body': 'Alex, ...'}, T0 + 60,
            json.dumps({'draft_id': 'r-1', 'message_id': 'm-own1', 'thread_id': 'thr1alex0000001', 'to': 'Alex <alex@kingsample.example>',
                        'subject': 'Closing for Unit 4'}))
team = use(WR + 'gmail_create_draft', {'to': 'Pat <pat@sample.example>'}, T0 + 65,
           json.dumps({'draft_id': 'r-3', 'thread_id': 'thrteam0000001', 'to': 'Pat <pat@sample.example>', 'subject': 'Wire request'}))
old_read = use(WR + 'gmail_read_message', {'message_id': 'oldmsg'}, T0 + 70,
               json.dumps({'id': 'oldmsg', 'thread_id': 'throld00000001', 'from': 'Shop <orders@shop.example>',
                           'subject': 'Your order', 'date': rfc(T0 - 400 * 86400)}))
new_read = use(WR + 'gmail_read_message', {'message_id': 'newmsg'}, T0 + 80,
               json.dumps({'id': 'newmsg', 'thread_id': 'thrread0000001', 'from': 'Kim <kim@agentsample.example>',
                           'subject': 'Offer on the lot', 'date': rfc(T0 - 3600)}))
comment = use(WR + 'asana_add_comment', {'task_gid': '1200000000000001', 'text': 'Can you check the survey?'}, T0 + 90,
              '{"comment_added":true}')
chat = use('mcp__claude_ai_Google_Chat__send_message', {'space': 'spaces/AAAAtest01', 'text': 'Is the press ready – for the new die?'},
           T0 + 100, '{"name":"spaces/AAAAtest01/messages/m1"}')
only_at = use('Bash', {'command': 'claude-wait at "+2d" --why "Thu 5 PM: check for the utility reply"'}, T0 + 400,
              'Wait aaa111 set: the time Thu 5:00 PM. The Kit watches it now.')
write(TP1, person('Buy the site', T0) + draft + team + old_read + new_read + comment + chat)
# its agent sends the utility's contact form (on a form service), signs in to a bank, and places an order
AG = os.path.join(PROJ, 'site', 'subagents', 'agent-form1.jsonl')
write(AG, person('Ask the utility about water', T0 + 200)
      + use('Bash', {'command': 'claude-window go https://www.utilitysample.example/contact/ ; claude-window text | head'},
            T0 + 210, 'Contact - Utility\nhttps://www.utilitysample.example/contact/\nAccount Login | Pay My Bill')
      + use('Bash', {'command': 'claude-window js \'JSON.stringify([...document.querySelectorAll("iframe")].map(i=>i.src))\''},
            T0 + 215, '["https://form.jotform.com/123?isIframeEmbed=1&parentURL=https%3A%2F%2Fwww.utilitysample.example%2Fcontact%2F"]')
      + use('Bash', {'command': 'claude-window go "https://form.jotform.com/123"; claude-window js \'set("input_4","%s")\'' % ME},
            T0 + 220, 'Contact Us\nhttps://form.jotform.com/123\n["%s"]' % ME)
      + use('Bash', {'command': 'claude-window js \'const b=[...document.querySelectorAll("button")].find(b=>/submit/i.test(b.textContent)); b.click()\'; sleep 6; claude-window url; claude-window text | head -30'},
            T0 + 230, 'clicked\nThank You\nhttps://submit.jotform.com/123\nThank You for your inquiry! Your submission has been received and a representative will contact you soon.')
      + use('Bash', {'command': 'claude-window go https://www.banksample.example/login; claude-window js \'document.querySelector("#password").value="x"; document.querySelector("button[type=submit]").click()\''},
            T0 + 240, 'Bank\nhttps://www.banksample.example/login\nThank you for contacting us')
      + use('Bash', {'command': 'claude-window go https://www.shopsample.example/cart; claude-window js \'document.querySelector("#place-order").click(); "submit"\''},
            T0 + 250, 'Shop\nhttps://www.shopsample.example/done\nThank you for your order. Order number 12345.')
      + use('Bash', {'command': 'claude-window go "https://message.alibaba.com/message/messenger.htm"; claude-window js \'document.querySelector("[aria-label=Send]").click(); "sent"\''},
            T0 + 260, 'Messenger\nhttps://message.alibaba.com/message/messenger.htm\nsent')
      + use('Bash', {'command': 'claude-window go "https://mail.google.com/mail/u/0/#inbox?compose=new"; claude-window js \'to.value="quotes@vendorsample.example"; [...document.querySelectorAll("div[role=button]")].find(b=>/^Send/.test(b.dataset.tooltip)).click()\''},
            T0 + 270, 'Gmail\nhttps://mail.google.com/mail/u/0/#inbox\nok'))
# a second session that emailed someone at the utility earlier
TP2 = os.path.join(PROJ, 'water.jsonl')
write(TP2, person('Ask about water', T0 - 3000)
      + use(WR + 'gmail_create_draft', {'to': 'ops@utilitysample.example', 'subject': 'Water'}, T0 - 2900,
            json.dumps({'draft_id': 'r-2', 'thread_id': 'thrwater000001', 'to': 'ops@utilitysample.example', 'subject': 'Water'})))
CSE1, CSE2 = 'cse_01SitePurchase00001', 'cse_01WaterQuestion0002'
state = {'sessions': {CSE1: {'transcript': TP1, 'title': 'Site purchase', 'url': 'https://claude.ai/code/session_01Site'},
                      CSE2: {'transcript': TP2, 'title': 'Water question'}},
         'waits': {'aaa111': {'id': 'aaa111', 'kind': 'at', 'at': NOW + 2 * 86400, 'cse': CSE1, 'transcript': TP1,
                              'set_at': T0 + 400, 'title': 'Site purchase', 'why': 'Thu 5 PM'}}}
json.dump(state, open(os.path.join(KIT, 'state.json'), 'w'))

# --- the facts --------------------------------------------------------------------------------------------------------
own = watch.own_sites(ME)
e1 = {'files': {}, 'keys': []}
watch.refresh(e1, TP1, NOW, ME, own)
keys = {(k['k'], k['v']): k for k in e1['keys']}
check('a draft: each address, the domains that are not free mail, and the thread with its subject',
      ('addr', 'alex@kingsample.example') in keys and ('domain', 'kingsample.example') in keys
      and ('domain', 'banksample.example') in keys and ('addr', 'friend@gmail.com') in keys
      and ('domain', 'gmail.com') not in keys and keys[('thread', 'thr1alex0000001')].get('subject') == 'Closing for Unit 4')
check('a web form an agent sent on a form service: the site that holds it, in the mailbox it gave',
      keys.get(('domain', 'utilitysample.example'), {}).get('how') == 'form'
      and keys[('domain', 'utilitysample.example')]['box'] == ME and ('domain', 'jotform.com') not in keys)
check('a colleague (the person\'s own domain): only the thread, not the address or the domain',
      ('thread', 'thrteam0000001') in keys and ('addr', 'pat@sample.example') not in keys and ('domain', 'sample.example') not in keys)
check('a message on a supplier\'s messenger: the platform, in any mailbox the Kit reads; a mail sent in Gmail: its address',
      keys.get(('domain', 'alibaba.com'), {}).get('how') == 'messenger' and keys[('domain', 'alibaba.com')]['box'] == '*'
      and keys.get(('addr', 'quotes@vendorsample.example'), {}).get('how') == 'email')
check('a sign-in and an order are no contact', ('domain', 'shopsample.example') not in keys
      and keys.get(('domain', 'banksample.example'), {}).get('how') == 'draft')
check('a read of a recent message is a thread; of an old one, nothing',
      keys.get(('thread', 'thrread0000001'), {}).get('how') == 'read' and ('thread', 'throld00000001') not in keys)
check('an Asana comment and a Chat post', ('asana', '1200000000000001') in keys and ('chat', 'spaces/AAAAtest01') in keys)
check('the folder the session runs in', e1.get('cwd') == '/tmp/site')
size = len(e1['keys'])
write(TP1, only_at, 'a')
late = use(WR + 'asana_add_comment', {'task_gid': '1200000000000099'}, T0 + 500, '{"comment_added":true}')
with open(TP1, 'a') as f:
    f.write(json.dumps(late[0]))
watch.refresh(e1, TP1, NOW, ME, own)
check('a new line is read once; a line still being written waits', len(e1['keys']) == size
      and ('asana', '1200000000000099') not in {(k['k'], k['v']) for k in e1['keys']})
with open(TP1, 'a') as f:
    f.write('\n' + json.dumps(late[1]) + '\n')
watch.refresh(e1, TP1, NOW, ME, own)
check('then the whole line is read', ('asana', '1200000000000099') in {(k['k'], k['v']) for k in e1['keys']})
wf = watch.wait_facts('claude-wait email-reply 1a1e60af2112d6ff --from alex@kingsample.example --by "+1d" --why "x"; '
                      'claude-wait email-reply --query "from:(water.example OR ops@pipes.example)" --by +2d --why "y"',
                      'Wait abc123 set: a reply\nWait def456 set: new mail', T0, ME, own)
wf2 = watch.wait_facts('claude-wait email-reply 1a1e60af2112d6ff --from sam@contsample.example \\\n  --by "+1d" --why "two\nlines"',
                       'Wait abc124 set: a reply', T0, ME, own)
check('a claude-wait that goes on over lines', ('addr', 'sam@contsample.example') in {(k['k'], k['v']) for k in wf2})
check('an email reply wait: its thread, its sender and the domains of its search',
      {('thread', '1a1e60af2112d6ff'), ('addr', 'alex@kingsample.example'), ('domain', 'water.example'),
       ('domain', 'pipes.example'), ('wait', 'email-reply')} <= {(k['k'], k['v']) for k in wf})

AG2 = os.path.join(PROJ, 'site', 'subagents', 'agent-cookie.jsonl')
write(AG2, person('Look at the shop', T0 + 280)
      + use('Bash', {'command': 'claude-window go https://www.shopx.example/contact-us; claude-window text | head -40'}, T0 + 281,
            'Contact\nhttps://www.shopx.example/contact-us\nThank you for contacting us! Our team will contact you soon.\nhttps://www.linkedin.com/company/shopx')
      + use('Bash', {'command': 'claude-window js \'document.querySelector("#accept").click(); "ok"\''}, T0 + 282, 'ok')
      + use('Bash', {'command': 'claude-window js \'document.querySelector("button[type=submit]").click()\'; claude-window text | head'}, T0 + 283,
            'Thank you for contacting us! Our team will contact you soon.\nhttps://www.linkedin.com/company/shopx'))
e3 = {'files': {}, 'keys': []}
watch.refresh(e3, TP1, NOW, ME, own)
k3 = {(k['k'], k['v']) for k in e3['keys']}
check('no form from a contact page\'s own words before the click, a cookie button, or a link in the page\'s text',
      ('domain', 'shopx.example') not in k3 and ('domain', 'linkedin.com') not in k3 and ('domain', 'utilitysample.example') in k3)

# --- a mailbox this Mac reads itself: no model ------------------------------------------------------------------------
json.dump({ME: '1//rt'}, open(KEYS, 'w'))
mail('m-ack', 'thrack', 'Helpdesk <help@utilitysample.example>', '[Ticket 1] Contact Us', T0 + 450, 'We received a request')
mail('m-ans', 'thrans', 'Sam <help@utilitysample.example>', '[Ticket 1] Contact Us', NOW - 600, 'We do not serve water to this address')
mail('m-auto', 'thrauto', 'Utility News <newsletter@utilitysample.example>', 'Save water this winter', NOW - 500, 'Tips')
mail('m-ticket', 'thrticket', 'donotreply@utilitysample.example', 'You have a new message regarding Ticket #1', NOW - 450, 'Log in to read it')
mail('m-alex', 'thr1alex0000001', 'Alex <alex@kingsample.example>', 'Re: Closing for Unit 4', NOW - 400, 'Yes, we can close on 12/14')
mail('m-team', 'thrteam0000001', 'Pat <pat@sample.example>', 'Re: Wire request', NOW - 350, 'Sent today')
mail('m-team2', 'throther', 'Pat <pat@sample.example>', 'Lunch?', NOW - 340, 'Pizza at noon')
mail('m-ali', 'thrali', 'Alibaba <credit@notice.alibaba.com>', 'Your order has been updated by the supplier (321)', NOW - 420, 'Order')
mail('m-ali2', 'thrali2', 'Alibaba <service@alibaba.com>', 'Factory-direct machines, made for you', NOW - 410, 'Sale')
mail('m-early', 'threarly', 'Pat <pat@banksample.example>', 'Rates', T0 - 7200, 'Old mail from before the draft')
mail('m-quoted', 'thrquoted', 'Sam <help@utilitysample.example>', 'Re: meter', NOW - 200,
     'We checked the meter, and the water line is ready to connect today. Call us to set a time.')
write(TP1, person('[Sttark Claude Kit] A wait you handed to the Kit has ended. Sam replied: "Re: meter" (We checked the meter, '
                  'and the water line is ready to connect today. Call us to set a time.)', T0 + 470), 'a')
# the session already read the ticket mail: its id is in its records
write(TP1, use(WR + 'gmail_search', {'query': 'from:utilitysample.example'}, T0 + 460, json.dumps({'emails': [{'id': 'm-ack'}]})), 'a')
out = io.StringIO()
with contextlib.redirect_stdout(out):
    picked = watch.check(wait, NOW)
said = out.getvalue()
check('the form\'s answer, a ticket notice from a no-reply sender, and the reply in the draft\'s thread bring the '
      'session back, with one prompt', set(picked.get(CSE1, {})) == {'m-ans', 'm-ticket', 'm-alex', 'm-team', 'm-ali'}
      and said.count('would wake Site purchase') == 1)
check('a newsletter from the domain, mail before the watch, mail it already read (by id, or quoted in a wait\'s '
      'prompt), a colleague\'s mail in another thread, or a messenger platform\'s sales mail: nothing',
      not any(x in json.dumps(picked) for x in ('m-auto', 'm-early', 'm-ack', 'm-quoted', 'm-team2', 'm-ali2')))
check('the read: one search for the mailbox with every session\'s terms, after the oldest open wait, one for '
      'Asana\'s notices, and one for the person\'s own replies in the threads it watches (never a draft)',
      len(g['queries']) == 3 and 'from:utilitysample.example' in g['queries'][0]
      and 'from:kingsample.example' in g['queries'][0] and 'subject:"Closing for Unit 4"' in g['queries'][0]
      and 'after:%d' % (T0 + 400) in g['queries'][0] and g['queries'][1] == 'after:%d from:no-reply@asana.com' % (T0 + 400)
      and g['queries'][2].startswith('after:%d from:%s -in:drafts {' % (T0 + 400, ME))
      and 'subject:"Closing for Unit 4"' in g['queries'][2] and 'subject:"Wire request"' in g['queries'][2]
      and 'from:utilitysample' not in g['queries'][2])
W = watch.peek()
check('the floor: the oldest open wait for a session with one, the watch\'s start for one with none',
      W['sessions'][CSE1]['floor'] == T0 + 400 and W['sessions'][CSE2]['floor'] == NOW)
check('read again within 5 minutes: nothing', not watch.check(wait, NOW + 60))
mail('m-alex2', 'thr1alex0000001', 'Alex <alex@kingsample.example>', 'Re: Closing for Unit 4', NOW + 200, 'And the survey')
mail('m-water', 'thrwater000001', 'Ops <ops@utilitysample.example>', 'Re: Water', NOW + 210, 'About your water')
with contextlib.redirect_stdout(io.StringIO()):
    picked = watch.check(wait, NOW + 301)
check('the next read: only what is new, and never a message twice', set(picked.get(CSE1, {})) == {'m-alex2'}
      and 'after:%d' % (NOW - watch.OVERLAP) in g['queries'][-1])
check('one message, one session: a reply in a thread goes to the session of that thread, not to the newer form',
      set(picked.get(CSE2, {})) == {'m-water'})
mail('m-dup', 'thrwater000001', 'Ops <ops@utilitysample.example>', 'Re: Water', NOW + 250, 'Same mail')
watch.mark_told(CSE1, ['m-dup'])
with contextlib.redirect_stdout(io.StringIO()):
    picked = watch.check(wait, NOW + 700)
check('a message one session got never goes to another', 'm-dup' not in json.dumps(picked))
for i in range(130):
    mail('m-bulk%03d' % i, 'thrbulk%d' % i, 'News <news@bulksample.example>', 'Deal %d' % i, NOW - 5000 + i, 'x')
check('a search reads more than one page', len(load('mail').search(ME, 'after:0 -from:me {from:bulksample.example}', 100, 5)) == 130)
MAIL[:] = [m for m in MAIL if not m['id'].startswith('m-bulk')]
p = watch.prompt_for(CSE1, W['sessions'][CSE1], [dict(MAIL[1], kind='mail', box=ME, why='you sent a web form on utilitysample.example')], wait)
check('the prompt: what came, why it counts, how to read it, the question, and the open waits',
      p.startswith('[Sttark Claude Kit] New messages came in that may concern this session') and 'claude-mail read %s m-ans' % ME in p
      and 'you sent a web form on utilitysample.example' in p and 'decide if it needs action' in p and 'aaa111' in p)
check('the prompt carries the whole claude-notify instruction, as the working rules do not: the command, Reach me by, '
      'the push, a message that stands alone, the example, no claude-notify in a live chat or for no action',
      wait.NOTIFY in p and 'claude-notify "<subject>" "<message>" [--link <url>]' in p and 'PushNotification' in p
      and 'Nothing needed from you.' in p and 'live chat' in p and 'with no claude-notify' in p)

# --- the person's own mailbox with no sign-in: one Haiku run for all sessions ---------------------------------------
json.dump({}, open(KEYS, 'w'))
wait._direct.clear()

fresh()
MAIL[:] = []
mail('m-ans', 'thrans', 'Sam <help@utilitysample.example>', '[Ticket 1] Contact Us', NOW - 600, 'We do not serve water to this address')
mail('m-asana', 'thrasana', 'Wil via Asana <no-reply@asana.com>', 'New comment on: Survey', NOW - 500,
     body='Wil added a comment\r\nReply in Asana: https://app.asana.com/1/31841170284884/task/1200000000000001/comment/9')
mail('m-asana2', 'thrasana2', 'Wil via Asana <no-reply@asana.com>', 'New comment on: Other', NOW - 450,
     body='Reply in Asana: https://app.asana.com/1/31841170284884/task/1299999999999999/comment/9')
# A time in the Haiku hours (7 am to 9 pm) that is never before NOW: the mailbox reads above set read_at at NOW, so
# mail stamped earlier than that is (rightly) never read again.
_H = time.localtime(NOW).tm_hour
NOON = NOW if 7 <= _H < 21 else NOW + ((12 - _H) % 24) * 3600


def answers(skip=''):
    """The stand-in's answer to each call it gets, by the start of its query or its space."""
    a = {}
    for line in open(os.path.join(d, 'want')).read().splitlines():
        args = json.loads(line)
        if 'query' in args:
            box = ME
            a[args['query'][:40]] = {'emails': [{'id': m['id'], 'thread_id': m['thread_id'], 'from': m['from'], 'to': ME,
                                                 'subject': m['subject'], 'date': rfc(m['at']), 'snippet': m['snippet'],
                                                 'body': m['body'][:300]} for m in search(args['query'], box)]}
        else:
            a[args['space_id'][:40]] = {'messages': [
                {'name': 'spaces/AAAAtest01/messages/m9', 'sender': 'users/1', 'text': 'Yes, the press is ready now.', 'createTime': iso(NOW - 300)},
                {'name': 'spaces/AAAAtest01/messages/m8', 'sender': 'users/2', 'text': 'Is the press ready – for the new die?', 'createTime': iso(NOW - 350)},
                {'name': 'spaces/AAAAtest01/messages/m7', 'sender': 'users/2', 'text': 'Ok, thanks!', 'createTime': iso(NOW - 340)},
                {'name': 'spaces/AAAAtest01/messages/m6', 'sender': 'users/3', 'text': 'Ok, thanks!', 'createTime': iso(NOW - 330)}]}
    json.dump(a, open(os.path.join(d, 'answers.json'), 'w'))
    os.environ['FAKE_SKIP'] = skip


# the calls the watch will ask for: worked out the same way, so the stand-in can answer them
W0 = {}
sess = watch.watched(W0, wait, NOON, ME, own)
ks = [k for e in sess.values() for k in e['keys'] if k['k'] != 'chat']
since = int(max(min(e['floor'] for e in sess.values()), NOON - watch.BACK_DAYS * 86400))
mine_t = {}  # the threads where the person's own reply counts, for its search
for e in sess.values():
    for (b, tid), subj in watch.watch_places(e, [], ME)[0].items():
        if b == ME:
            mine_t[tid] = mine_t.get(tid) or subj
oq = watch.own_queries(mine_t, since, ME)
with open(os.path.join(d, 'want'), 'w') as f:
    for q in watch.queries(ks, since) + oq:
        f.write(json.dumps({'query': q}) + '\n')
    f.write(json.dumps({'space_id': 'spaces/AAAAtest01'}) + '\n')
answers()
open(os.path.join(d, 'prompts'), 'w').close()
fresh()
with contextlib.redirect_stdout(io.StringIO()):
    picked = watch.check(wait, NOON)
prompts = open(os.path.join(d, 'prompts')).read()
check('one Haiku run for every session: gmail_search with include_body (the person\'s own replies too), one '
      'gchat_search_messages per space, and the comments of each Asana task a session touched this week',
      prompts.count('Make each of these tool calls') == 1 and len(oq) == 1
      and prompts.count('gmail_search {') == len(watch.queries(ks, since)) + 1
      and '"include_body": true' in prompts and 'gchat_search_messages {"space_id": "spaces/AAAAtest01"' in prompts
      and 'asana_get_task_stories {"task_gid": "1200000000000001", "limit": 5}' in prompts and 'asana_whoami {}' in prompts)
check('the form\'s answer through Workrouter, an Asana notice for its task (the id in the notice), a Chat reply',
      {'m-ans', 'm-asana', 'spaces/AAAAtest01/messages/m9'} <= set(picked.get(CSE1, {})))
check('an Asana notice for another task, the session\'s own Chat post (with a non-ASCII dash), and the person\'s '
      'other posts: nothing', 'm-asana2' not in json.dumps(picked) and 'messages/m8' not in json.dumps(picked)
      and 'messages/m7' not in json.dumps(picked))
check('a short reply from someone else counts, also when the same words are in the records',
      'spaces/AAAAtest01/messages/m6' in picked.get(CSE1, {}))
W = watch.peek()
check('the read is recorded as through Workrouter', W['boxes'][ME].get('via') == 'model' and W['chat'].get('read_at') == NOON)
fresh()
answers(skip='gmail_search')
with contextlib.redirect_stdout(io.StringIO()):
    picked = watch.check(wait, NOON)
W = watch.peek()
check('a run that skips a call: the read fails, says why, and its window is read again next time',
      not W['boxes'][ME].get('read_at') and W['boxes'][ME].get('failing') and 'read failed' in open(os.environ['STTARK_KIT_LOG']).read())
runs = open(os.path.join(d, 'prompts')).read().count('Make each of these tool calls')
watch.check(wait, NOON + 60)
again = open(os.path.join(d, 'prompts')).read().count('Make each of these tool calls')
watch.check(wait, NOON + 601)
check('a failed read is tried again after 10 minutes, not each minute',
      again == runs and open(os.path.join(d, 'prompts')).read().count('Make each of these tool calls') == runs + 1)
fresh()
check('the hours: no Haiku run at night', watch.check(wait, NOON - time.localtime(NOON).tm_hour * 3600 + 3 * 3600) == {})

# --- delivery -----------------------------------------------------------------------------------------------------------
os.environ.pop('STTARK_WAIT_DRY')
watch.DRY = False
json.dump({ME: '1//rt'}, open(KEYS, 'w'))
wait._direct.clear()
fresh()
TA = NOON + 1000
calls = []


def busy(w, prompt):
    calls.append(w['cse'])
    raise RuntimeError('busy')


wait.bring_back = busy
watch.check(wait, TA)
mail('m-d1', 'thrd1', 'Sam <help@utilitysample.example>', 'Re: [Ticket 1]', TA + 100, 'One more thing')
mail('m-d2', 'thrwater000001', 'Ops <ops@utilitysample.example>', 'Re: Water', TA + 100, 'Water is on')
del calls[:]
# m-d1 is a broad match for both sessions (the form's site, and the domain of the other's draft): each is asked
json.dump([['Water question', 'One more thing', 'NO - it is about the site form, not the water question']],
          open(os.path.join(d, 'judge.json'), 'w'))
watch.check(wait, TA + 301)
W = watch.peek()
check('a session in a turn: its messages wait, and it is tried again each minute', set(calls) == {CSE1, CSE2}
      and {'m-ans', 'm-d1'} <= {m['id'] for m in W['sessions'][CSE1]['pending']})
brought = []
wait.bring_back = lambda w, prompt: brought.append((w['cse'], prompt)) or True
write(TP2, use(WR + 'gmail_read_message', {'message_id': 'm-d2'}, TA + 200, json.dumps({'id': 'm-d2'})), 'a')
watch.check(wait, TA + 362)
W = watch.peek()
check('then it comes back once with all of them; one that read its message by itself meanwhile does not',
      [c for c, _ in brought] == [CSE1] and not W['sessions'][CSE1]['pending'] and 'm-d1' in W['sessions'][CSE1]['told']
      and not W['sessions'][CSE2].get('pending') and 'm-d1' in brought[0][1] and 'm-ans' in brought[0][1])
check('the log says who came back and why', 'brought back for' in open(os.environ['STTARK_KIT_LOG']).read())
st = json.load(open(os.path.join(KIT, 'state.json')))
st.setdefault('keep', {}).setdefault('alone', {})[CSE1] = {'transcript': TP1, 'title': 'Site purchase', 'at': time.time()}
json.dump(st, open(os.path.join(KIT, 'state.json'), 'w'))
try:
    load('wait').bring_back({'id': 'x', 'cse': CSE1, 'transcript': TP1}, 'hello')
    check('a session the Kit started moments ago is not started again (its first prompt runs)', False)
except RuntimeError as x:
    check('a session the Kit started moments ago is not started again (its first prompt runs)', str(x) == 'busy')
st['keep']['alone'].pop(CSE1)
st['waits']['back1'] = {'id': 'back1', 'kind': 'email-reply', 'cse': CSE2, 'stage': 'back', 'back_at': time.time(), 'transcript': TP2}
json.dump(st, open(os.path.join(KIT, 'state.json'), 'w'))
W = watch.peek()
W['sessions'][CSE2]['pending'] = [dict(MAIL[-1], id='m-d3', kind='mail', box=ME, why='test')]
watch.save(W)
del brought[:]
watch.check(wait, TA + 400)
check('nor one a wait brought back moments ago: its messages wait for that turn', brought == []
      and [m['id'] for m in watch.peek()['sessions'][CSE2]['pending']] == ['m-d3'])
st['waits'].pop('back1')
json.dump(st, open(os.path.join(KIT, 'state.json'), 'w'))
q = {'kind': 'email-reply', 'id': 'bbb222', 'cse': CSE1, 'target': '', 'query': 'from:(help@utilitysample.example)',
     'set_at': TA, 'by': TA + 86400}
wait._direct.clear()
happened, what = wait.check_email_reply(q)
check('a wait never ends on a message the watch brought the session back for', not happened)
q2 = dict(q, id='ccc333', cse=CSE2, query='from:(utilitysample.example)')
happened, what = wait.check_email_reply(q2)
check('a wait that ends keeps every message it found, for the watch to skip', happened and set(q2.get('found_ids') or []) >= {'m-d2', 'm-d1'})
watch.mark_told(CSE2, ['m-new'])
check('and the watch skips a message a wait brought its session back for', 'm-new' in watch.told(CSE2))
check('a message a check said is about other work is not told: a wait of the session still sees it',
      'm-d1' in (watch.peek()['sessions'][CSE2].get('skipped') or []) and 'm-d1' not in watch.told(CSE2)
      and "skip %s \"Water question\" Sam <help@utilitysample.example>: not about this session's work: Re: [Ticket 1] One more thing"
      % CSE2[:12] in open(os.environ['STTARK_KIT_LOG']).read())

# --- narrow and broad matches: a broad one is checked (a stand-in for Haiku) before it brings a session back ----------
lt = time.localtime(NOW)
TB = time.mktime((lt.tm_year, lt.tm_mon, lt.tm_mday + 1, 12, 0, 0, 0, 0, -1))  # noon tomorrow: Chat is read then
ROOM, DM = 'spaces/ROOMtest01', 'spaces/DMtest0001'
TPA, TPB, TPC = (os.path.join(PROJ, x + '.jsonl') for x in ('chairs', 'die', 'laminator'))
TPD, TPE, TPF = (os.path.join(PROJ, x + '.jsonl') for x in ('ink', 'install', 'glue'))
# A: posts in a direct message from the browser; the text is typed from a file the command writes
write(TPA, person('Find 12 matching chairs on casters for the meeting room', T0)
      + use('Bash', {'command': 'claude-window go "https://mail.google.com/chat/u/0/#chat/dm/DMtest0001"'}, T0 + 10,
            'Chat\nhttps://mail.google.com/chat/u/0/#chat/dm/DMtest0001')
      + use('Bash', {'command': "cat > /tmp/t.js <<'EOF'\n(()=>{const t=\"Our meeting room chairs creak, so I found 12 "
                                "matching chairs on casters. Which do you like?\";\nconst e=document.querySelector("
                                "\"[contenteditable=true]\"); e.focus(); document.execCommand(\"insertText\",false,t); "
                                "return e.innerText})()\nEOF\nclaude-window js \"$(cat /tmp/t.js)\""}, T0 + 20, 'ok')
      + use('Bash', {'command': 'claude-window js \'(()=>{[...document.querySelectorAll("button")].find(b=>b.getAttribute('
                                '"aria-label")==="Send message").click(); return "sent"})()\''}, T0 + 30, 'sent'))
# B: posts in a room with the Chat connector; the created message names its thread
write(TPB, person('Ask the press team to check the die for job 4417', T0)
      + use('mcp__claude_ai_Google_Chat__send_message', {'conversationId': ROOM, 'messageText':
            'Can someone check the die for job 4417 before the press run?'}, T0 + 10,
            json.dumps({'messageId': ROOM + '/messages/t5.t5', 'threadId': ROOM + '/threads/t5'})))
# C and E: drafts to the same supplier, one to the rep, one to the installs desk
write(TPC, person('Get a quote for the 13 inch laminator', T0) + use(WR + 'gmail_create_draft', {
    'to': 'rep@suppliersample.example', 'subject': 'Laminator quote', 'body': 'Please quote the 13 inch laminator.'}, T0 + 10,
    json.dumps({'draft_id': 'r-l', 'thread_id': 'thrlam01', 'to': 'rep@suppliersample.example', 'subject': 'Laminator quote'})))
write(TPE, person('Book the laminator install', T0) + use(WR + 'gmail_create_draft', {
    'to': 'installs@suppliersample.example', 'subject': 'Install date'}, T0 + 20,
    json.dumps({'draft_id': 'r-i', 'thread_id': 'thrinst01', 'to': 'installs@suppliersample.example', 'subject': 'Install date'})))
# D: a web form on a site (the utility's form, made the ink maker's) and an Asana comment
write(TPD, person('Ask the ink maker about the white ink', T0) + [
    json.loads(l) for l in open(AG).read().replace('utilitysample', 'inksample').splitlines()[1:9]]
    + use(WR + 'asana_add_comment', {'task_gid': '1300000000000001'}, T0 + 300, '{"comment_added":true}'))
# F: a draft whose check fails
write(TPF, person('Order glue', T0) + use(WR + 'gmail_create_draft', {'to': 'orders@gluesample.example', 'subject': 'Glue'},
                                          T0 + 10, json.dumps({'draft_id': 'r-g', 'thread_id': 'thrglue01', 'to': 'orders@gluesample.example'})))
CA, CB, CC, CD, CE, CF = ('cse_01BroadTest%07d' % i for i in range(6))
names = {CA: ('Meeting room chairs', TPA), CB: ('Die check', TPB), CC: ('Laminator quote', TPC), CD: ('Ink question', TPD),
         CE: ('Laminator install', TPE), CF: ('Glue order', TPF)}
json.dump({'sessions': {c: {'transcript': tp, 'title': t} for c, (t, tp) in names.items()},
           'waits': {'w%d' % i: {'id': 'w%d' % i, 'kind': 'at', 'at': TB + 86400, 'cse': c, 'transcript': names[c][1],
                                 'set_at': TB - 7200, 'title': names[c][0]} for i, c in enumerate(names)}},
          open(os.path.join(KIT, 'state.json'), 'w'))
fresh()
MAIL[:] = []
mail('m-l1', 'thrlam01', 'Rep <rep@suppliersample.example>', 'Re: Laminator quote', TB - 3000, 'Here is the quote')
mail('m-l2', 'thrhol', 'Rep <rep@suppliersample.example>', 'Holiday hours', TB - 2900, 'We close for the holiday')
mail('m-l3', 'thrrev', 'Sales <sales@suppliersample.example>', 'Your laminator quote, revised', TB - 2800, 'New price')
mail('m-f1', 'thrink', 'Help <help@inksample.example>', 'Your question', TB - 2700, 'About the white ink: it ships Monday')
mail('m-a1', 'thrasn', 'Wil via Asana <no-reply@asana.com>', 'New comment on: White ink', TB - 2600,
     body='Reply in Asana: https://app.asana.com/1/31841170284884/task/1300000000000001/comment/9')
mail('m-g1', 'thrglue2', 'Orders <orders@gluesample.example>', 'Order shipped', TB - 2500, 'Your glue shipped')


def post(space, mid, sender, text, at):
    return {'name': '%s/messages/%s' % (space, mid), 'sender': sender, 'text': text, 'createTime': iso(at)}


json.dump({DM: {'messages': [
    post(DM, 'c0.c0', 'Person Sample', 'Our meeting room chairs creak, so I found 12 matching chairs on casters. Which do you like?', TB - 5000),
    post(DM, 'c1.c1', 'Jo Sample', 'I think 12 is right, and the mesh ones look good.', TB - 2000),
    post(DM, 'c2.c2', 'Jo Sample', 'Two other things for the building: the front windows are cloudy, and the lobby lights are out.', TB - 1900)]},
    ROOM: {'messages': [
    post(ROOM, 't5.r1', 'Lee Sample', 'Checked it, it is fine.', TB - 1800),
    post(ROOM, 't6.t6', 'Lee Sample', 'Lunch is here.', TB - 1700)]}}, open(os.path.join(d, 'answers.json'), 'w'))
os.environ['FAKE_SKIP'] = ''
json.dump([['Meeting room chairs', 'windows', 'NO - it is about the windows and the lights, not the chairs'],
           ['Die check', 'Lunch', 'NO - lunch, not the die'],
           ['Laminator', 'Holiday hours', 'NO - a notice about hours'],
           ['Laminator install', 'revised', 'NO - about the quote, not the install'],
           ['Glue order', '', 'FAIL']], open(os.path.join(d, 'judge.json'), 'w'))
open(os.path.join(d, 'asked'), 'w').close()
brought = []
wait.bring_back = lambda w, prompt: brought.append((w['cse'], prompt)) or True
logpos = os.path.getsize(os.environ['STTARK_KIT_LOG'])
watch.CHECKS_A_MINUTE = 20  # this read has 9 checks; the cap of one minute is tested below
watch.check(wait, TB)
asked = open(os.path.join(d, 'asked')).read()
logged = open(os.environ['STTARK_KIT_LOG']).read()[logpos:]
back = {c: p for c, p in brought}


def came(cse, *ids):
    """Brought back with these messages (a Chat post's id is its name's end)."""
    told = watch.told(cse)
    return cse in back and all(any(t == i or t.endswith('/' + i) for t in told) for i in ids)


check('narrow: a reply in the draft\'s thread, an Asana comment on its task and a Chat reply in its post\'s thread '
      'bring the session back with no check', came(CC, 'm-l1') and came(CD, 'm-a1') and came(CB, 't5.r1')
      and 'Here is the quote' not in asked and 'White ink' not in asked and 'Checked it' not in asked)
check('the Chat reply in the thread counts as a reply in the thread of its post',
      'a reply in the thread of your post' in back.get(CB, ''))
check('broad, a direct message: the reply about the chairs is asked about and brings it back; the post about the '
      'windows does not', came(CA, 'c1.c1') and not came(CA, 'c2.c2') and 'cloudy' not in back.get(CA, '')
      and 'the mesh ones' in asked)
check('the check reads the session\'s name, its first prompt, what it sent and the new message',
      'Session name: Meeting room chairs' in asked and 'Find 12 matching chairs on casters for the meeting room' in asked
      and 'What the session sent on it: Our meeting room chairs creak, so I found 12 matching chairs' in asked
      and 'the front windows are cloudy' in asked)
check('a session\'s own post is no new message, and teaches the watch its text and thread',
      'c0.c0' not in json.dumps(watch.peek()['sessions'][CA].get('skipped')) and 'Which do you like' not in back.get(CA, '')
      and [k.get('threads') for k in watch.peek()['sessions'][CA]['keys'] if k['k'] == 'chat'] == [['c0']])
check('broad, a room: a new post outside the thread is asked about and skipped', CB in back and 'Lunch' not in back[CB]
      and 'Lunch is here' in asked)
check('broad, mail from the same sender in a new thread, and from a form\'s site: asked about',
      'Holiday hours' in asked and came(CD, 'm-f1') and 'About the white ink' in asked and 'Holiday hours' not in back.get(CC, ''))
check('two sessions match one message: each is asked, and only the one with YES comes back',
      asked.count('Your laminator quote, revised') == 2 and came(CC, 'm-l3') and CE not in back)
check('a NO: no bring-back, no message, one log line with the first words, for the Events page',
      "skip %s \"Meeting room chairs\" Jo Sample in Chat: not about this session's work: Two other things for the building"
      % CA[:12] in logged and 'it is about the windows and the lights' in logged and 'message failed' not in logged
      and 'sent you the message' not in logged)
check('a check that fails brings the session back all the same, and says so', came(CF, 'm-g1')
      and '"Glue order" could not check a message' in logged)
del brought[:]
mail('m-l4', 'thrl4', 'Rep <rep@suppliersample.example>', 'The laminator ships Friday', TB + 400, 'Ships Friday')
watch.held = lambda: True
watch.check(wait, TB + 600)
held_log = open(os.environ['STTARK_KIT_LOG']).read()[logpos:]
check('at the usage hold the check waits, and the message with it', brought == [] and 'ships Friday' not in
      open(os.path.join(d, 'asked')).read() and '"Laminator quote" waits for the usage hold to end' in held_log)
watch.held = lambda: False
watch.check(wait, TB + 660)
check('then it is checked once for each session it matches, and they come back', sorted(c for c, _ in brought) == [CC, CE]
      and open(os.path.join(d, 'asked')).read().count('ships Friday') == 2)
del brought[:]
mail('m-g2', 'thrg2', 'Orders <orders@gluesample.example>', 'Glue invoice', TB + 700, 'Invoice 1')
mail('m-g3', 'thrg3', 'Orders <orders@gluesample.example>', 'Glue tracking', TB + 710, 'Tracking 2')
json.dump([['Glue order', 'Glue', 'YES - the glue order']], open(os.path.join(d, 'judge.json'), 'w'))
watch.CHECKS_A_MINUTE = 1
watch.check(wait, TB + 960)
first = list(brought)
watch.check(wait, TB + 1020)
watch.CHECKS_A_MINUTE = 20
check('more checks than a minute holds: the rest wait for the next minute, then the session comes back once with all',
      first == [] and [c for c, _ in brought] == [CF] and 'Glue invoice' in brought[0][1] and 'Glue tracking' in brought[0][1])

# --- the Stop check ---------------------------------------------------------------------------------------------------
TP3 = os.path.join(PROJ, 'stop.jsonl')
write(TP3, person('Ask the utility', NOW - 100))
os.makedirs(os.path.join(PROJ, 'stop', 'subagents'))
with open(os.path.join(PROJ, 'stop', 'subagents', 'agent-x.jsonl'), 'w') as f:
    f.write(open(AG).read().replace(iso(T0 + 230), iso(NOW - 50)).replace(iso(T0 + 220), iso(NOW - 60)).replace(
        iso(T0 + 215), iso(NOW - 70)).replace(iso(T0 + 210), iso(NOW - 80)))
write(TP3, use('Bash', {'command': 'claude-wait at "+2d" --why "Thu: check"'}, NOW - 40, 'Wait ccc333 set: the time Thu 5:00 PM.'), 'a')
miss = watch.missing_wait(TP3, 'sid-3', {})
check('the Stop check: a web form with only a time wait is noted, with the command to set',
      [m['v'] for m in miss] == ['utilitysample.example']
      and watch.wait_hint(miss).startswith('claude-wait email-reply --query "from:(utilitysample.example)"'))
write(TP3, use('Bash', {'command': 'claude-wait email-reply --query "from:(utilitysample.example)" --by +2d --why "x"'},
               NOW - 30, 'Wait ddd444 set: new mail that matches'), 'a')
check('a reply wait in the same work: no note', watch.missing_wait(TP3, 'sid-3', {}) == [])
TP4 = os.path.join(PROJ, 'draft.jsonl')
write(TP4, person('Write to Alex', NOW - 100) + use(WR + 'gmail_create_draft', {'to': 'alex@kingsample.example'}, NOW - 90,
                                                 json.dumps({'draft_id': 'r-9', 'thread_id': 'thr9', 'to': 'alex@kingsample.example'})))
check('a draft with no wait is noted', [m['v'] for m in watch.missing_wait(TP4, 'sid-4', {})] == ['kingsample.example'])
check('unless an open email reply wait already names it', watch.missing_wait(TP4, 'sid-4', {'x': {
    'kind': 'email-reply', 'sid': 'sid-4', 'from': 'alex@kingsample.example', 'target': ''}}) == [])
TP5 = os.path.join(PROJ, 'msgr.jsonl')
write(TP5, person('Ask the supplier', NOW - 100) + use('Bash', {'command': 'claude-window go "https://message.alibaba.com/message/messenger.htm"; claude-window js \'document.querySelector("[aria-label=Send]").click()\''},
                                                    NOW - 90, 'Messenger\nhttps://message.alibaba.com/message/messenger.htm\nok'))
miss = watch.missing_wait(TP5, 'sid-5', {})
check('a supplier messenger with no wait is noted, with a time to look at it',
      [m['v'] for m in miss] == ['alibaba.com'] and watch.wait_hint(miss).startswith('claude-wait at <time>'))
write(TP5, use('Bash', {'command': 'claude-wait at "+12h" --why "look at the messenger"'}, NOW - 80, 'Wait eee555 set: the time'), 'a')
check('and a time wait is enough for it', watch.missing_wait(TP5, 'sid-5', {}) == [])
rules = load('working-rules-hook')
rules.NOTES = os.path.join(KIT, 'working-notes.json')
rules.reply_wait_check({'session_id': 'sid-4', 'transcript_path': TP4})
note = json.load(open(rules.NOTES)).get('sid-4', [''])[0]
check('the working rules\' Stop check notes it for the next prompt, with no model call',
      'kingsample.example' in note and 'claude-wait email-reply' in note)
rules.reply_wait_check({'session_id': 'sid-4', 'transcript_path': TP4})
check('once: the next end of turn of the same work adds no second note', len(json.load(open(rules.NOTES))['sid-4']) == 1)

# --- only what the shell runs: text that names claude-window or claude-wait is no contact and no wait -----------------
SEND = ('claude-window go "https://message.alibaba.com/message/messenger.htm"; '
        'claude-window js \'document.querySelector("[aria-label=Send]").click(); "sent"\'')
TP6 = os.path.join(PROJ, 'kitwork.jsonl')
write(TP6, person('Make the watch better', NOW - 100))
write(os.path.join(PROJ, 'kitwork', 'subagents', 'agent-k.jsonl'), person('Add a test', NOW - 95)
      + use('Bash', {'command': "cd kit && python3 - <<'EOF'\ns = open('tools/t.py').read()\ns += %r\n"
                                "open('tools/t.py', 'w').write(s)\nEOF\npython3 tools/t.py" % SEND}, NOW - 90, 'all passed')
      + use('Bash', {'command': 'echo "%s" >> notes.txt; git commit -qm \'Test: %s\'; grep -n "claude-window go" tools/t.py'
                                % (SEND.replace('"', '\\"'), SEND.replace("'", '')), 'cwd': '/tmp'}, NOW - 85,
            '12: ' + SEND + '\nhttps://message.alibaba.com/message/messenger.htm')
      + use('Bash', {'command': "cd kit && python3 - <<'EOF'\ns = open('wait.py').read().replace('claude-wait at <time>', "
                                "'claude-wait at <time> --why <line>')\nEOF\npython3 tools/wait-test.py"}, NOW - 80,
            'Wait abc123 set: the time Thu 5:00 PM.\nall passed'))
e6 = {'files': {}, 'keys': []}
watch.refresh(e6, TP6, NOW, ME, own)
check('an agent that only writes claude-window into a test, an echo or a commit message: no contact for the watch',
      e6['keys'] == [])
check('nor for the Stop check, and a test that prints "Wait ... set" is no wait',
      watch.turn_facts(TP6, ME, own)[0] == [] and watch.missing_wait(TP6, 'sid-6', {}) == [])
rules.reply_wait_check({'session_id': 'sid-6', 'transcript_path': TP6})
check('so the working rules\' Stop check notes nothing', 'sid-6' not in json.load(open(rules.NOTES)))
TP7 = os.path.join(PROJ, 'msgr2.jsonl')
write(TP7, person('Ask the supplier', NOW - 100) + use('Bash', {'command': (
    'CW="$HOME/Library/Application Support/SttarkClaudeKit/hooks/claude-window.sh"; "$CW" go '
    '"https://message.alibaba.com/message/messenger.htm" >/dev/null\ncat > /tmp/send.js <<\'EOF\'\n'
    'document.querySelector("[aria-label=Send]").click(); "sent"\nEOF\ntimeout 60 "$CW" js "$(cat /tmp/send.js)"')},
    NOW - 90, 'sent'))
check('a real send by a variable set to claude-window\'s path, with its code in a file the command writes, counts',
      [m['v'] for m in watch.missing_wait(TP7, 'sid-7', {})] == ['alibaba.com'])

# --- the person's own replies ------------------------------------------------------------------------------------------
# The case that asked for it, with made-up names: the watch brings a session back for a supplier's "Lunch" mail (a new
# thread, from an address it wrote to), the session keeps a note in the Kit (its alerts are off), and the person
# replies in that thread themselves 3 minutes after the session's turn ended. A mailbox this Mac reads (no model).
notify = load('notify')
effort = load('effort-hook')
json.dump({ME: '1//rt'}, open(KEYS, 'w'))
wait._direct.clear()
fresh()
open(os.path.join(KIT, 'kept.json'), 'w').write('{"items": []}')
R = time.time()
TPL = os.path.join(PROJ, 'lunch.jsonl')
write(TPL, person('Get the 13 inch laminator quote from the supplier', R - 10800)
      + use(WR + 'gmail_create_draft', {'to': 'Rep <rep@lunchsample.example>', 'subject': 'Laminator quote',
                                        'body': 'Please quote the 13 inch laminator at $1,850 with the stand and the cutter.'},
            R - 10790,
            json.dumps({'draft_id': 'r-q', 'thread_id': 'thrquote01', 'to': 'Rep <rep@lunchsample.example>',
                        'subject': 'Laminator quote'})))
CL, CJ = 'cse_01OwnReplyLunch0001', 'cse_01OwnReplyJob00002'
TPJ = os.path.join(PROJ, 'job.jsonl')
write(TPJ, person('Send the proof for press job 4417', R - 9000))
st = {'sessions': {CL: {'transcript': TPL, 'title': 'Laminator quote'}, CJ: {'transcript': TPJ, 'title': 'Press job 4417'}},
      'waits': {'jobw01': {'id': 'jobw01', 'kind': 'email-reply', 'target': 'thrjob0001', 'subject': 'Press job 4417 proof',
                           'cse': CJ, 'transcript': TPJ, 'set_at': R - 8000, 'by': R + 86400, 'title': 'Press job 4417',
                           'why': 'Fri: the customer approves the proof'},
                'clw001': {'id': 'clw001', 'kind': 'at', 'at': R + 86400, 'cse': CL, 'transcript': TPL, 'set_at': R - 5000,
                           'title': 'Laminator quote', 'why': 'Mon: ask the supplier again'}}}
json.dump(st, open(os.path.join(KIT, 'state.json'), 'w'))
MAIL[:] = []
mail('m-lunch', 'thrlunch01', 'Rep <rep@lunchsample.example>', 'Lunch', R - 1200,
     'Would you like to get lunch next week to talk about the laminator?')
json.dump([], open(os.path.join(d, 'judge.json'), 'w'))
brought = []
wait.bring_back = lambda w, prompt: brought.append((w['cse'], prompt)) or True
logpos = os.path.getsize(os.environ['STTARK_KIT_LOG'])
watch.check(wait, R - 900)
W = watch.peek()
check('own replies, the case: the supplier\'s new thread brings the session back, and the Kit keeps that thread for it',
      [c for c, _ in brought] == [CL] and W['sessions'][CL]['back'][-1]['places'] == ['mail:%s:thrlunch01' % ME]
      and W['sessions'][CL]['back'][-1]['mail'] == [[ME, 'thrlunch01', 'Lunch']])
# its turn: the Kit's prompt, then claude-notify, kept in the Kit (its alerts are off); the turn ends at R - 860
write(TPL, person(brought[0][1], R - 890) + [{'type': 'assistant', 'timestamp': iso(R - 860), 'message': {'content': [
    {'type': 'text', 'text': 'Kept a note for the person.'}]}}], 'a')
res = notify.send('Supplier asks you to lunch next week', 'The supplier rep asks for lunch next week. Tell me a day, or '
                  'reply yourself.', title='Laminator quote', url='https://claude.ai/code/session_01Lunch', cse=CL)
kept = json.load(open(os.path.join(KIT, 'kept.json')))['items']
check('the note the session keeps in that turn is about that thread',
      res[0][0] == notify.IN_KIT and kept[-1]['about']['places'] == ['mail:%s:thrlunch01' % ME]
      and kept[-1]['about']['at'] == R - 900 and not kept[-1].get('replied'))
mail('m-mine', 'thrlunch01', 'Person Sample <%s>' % ME, 'Re: Lunch', R - 680,
     'Tuesday works for me, at noon. On Wed, Nov 18, 2026 at 2:20 PM Rep <rep@lunchsample.example> wrote: Would you like')
mail('m-draft', 'thrlunch01', 'Person Sample <%s>' % ME, 'Re: Lunch', R - 670, 'A draft the person did not send')
MAIL[-1]['draft'] = True
del brought[:]
watch.check(wait, R - 590)
kept = json.load(open(os.path.join(KIT, 'kept.json')))['items']
logged = open(os.environ['STTARK_KIT_LOG']).read()[logpos:]
check('the person\'s own reply in that thread, read in the same search: the kept note shows You replied, with when',
      (kept[-1].get('replied') or {}).get('at') == int(R - 680) and kept[-1]['replied']['id'] == 'm-mine'
      and kept[-1]['replied']['where'] == 'the email thread "Lunch"'
      and any(q.startswith('after:') and 'from:%s -in:drafts' % ME in q and 'subject:"Lunch"' in q for q in g['queries']))
check('the kept note depends on it, so the session comes back at once with a note, and no alert: where, when, the '
      'first lines (not the quote), and that it marks the item handled', [c for c, _ in brought] == [CL]
      and brought[0][1].startswith('[Sttark Claude Kit] The person replied themselves in a place this session watches')
      and 'In the email thread "Lunch", ' in brought[0][1] and ', the person sent it: "Tuesday works for me, at noon."' in brought[0][1]
      and 'claude-mail read %s m-mine' % ME in brought[0][1] and 'do not send claude-notify' in brought[0][1]
      and 'that item is done: mark it handled in your notes and your status table' in brought[0][1]
      and 'do not ask the person about it' in brought[0][1]
      and 'You replied' in brought[0][1] and 'wrote:' not in brought[0][1])
check('one log line, for the Events page: where, when, the first words and what the Kit did',
      'watch  replied %s "Laminator quote" in the email thread "Lunch", ' % CL[:12] in logged
      and ': Tuesday works for me, at noon. | its message in the Kit "Supplier asks you to lunch next week" now shows '
          'You replied ' in logged and '; brought back with a note: a message kept in the Kit depends on it' in logged)
check('a draft in the thread is no reply', 'm-draft' not in json.dumps(watch.peek()['sessions'][CL]))
del brought[:]
watch.check(wait, R - 280)
check('once: the next read tells nothing again', brought == [] and open(os.environ['STTARK_KIT_LOG']).read()[logpos:].count('watch  replied') == 1)
# a wait with no thread (a pull request) brings it back later: a message kept in that turn is about no place
watch.note_back(CL, TPL)
write(TPL, person('[Sttark Claude Kit] A wait you handed to the Kit has ended. Pull request x/y#1 was merged.', time.time()), 'a')
notify.send('The fix merged', 'Pull request x/y#1 merged.', title='Laminator quote', url='', cse=CL)
check('a message kept in a turn the Kit started for a wait with no thread is about no place',
      'about' not in json.load(open(os.path.join(KIT, 'kept.json')))['items'][-1])

# an email reply wait's thread: the reply does not end the wait; its row says so, and the wait brings the session back
write(TPJ, [{'type': 'assistant', 'timestamp': iso(R - 7990), 'message': {'content': [{'type': 'text', 'text': 'Waiting.'}]}}], 'a')
mail('m-job', 'thrjob0001', 'Person Sample <%s>' % ME, 'Re: Press job 4417 proof', R - 200, 'I called them; they approve it today.')
del brought[:]
watch.check(wait, R + 30)
st = json.load(open(os.path.join(KIT, 'state.json')))
happened, _ = wait.check_mailbox(dict(st['waits']['jobw01'], set_at=R - 8000), ME)
check('a reply wait: the person\'s reply in its thread puts You replied on it, and it still waits for the other person',
      (st['waits']['jobw01'].get('replied') or {}).get('at') == int(R - 200) and st['waits']['jobw01'].get('stage') != 'back'
      and not happened)
check('the wait depends on it: the session comes back with the note, which says the wait stays open',
      [c for c, _ in brought] == [CJ] and 'Your email reply wait jobw01 stays open' in brought[0][1]
      and 'its wait jobw01 shows You replied' in open(os.environ['STTARK_KIT_LOG']).read())
mail('m-job2', 'thrjob0001', 'Person Sample <%s>' % ME, 'Re: Press job 4417 proof', R + 100, 'And the plates are ready.')
write(TPJ, [{'type': 'assistant', 'timestamp': iso(R + 40), 'message': {'content': [{'type': 'text', 'text': 'Noted.'}]}}], 'a')
del brought[:]
watch.check(wait, R + 340)
st = json.load(open(os.path.join(KIT, 'state.json')))
note = (st['sessions'].get(CJ) or {}).get('replied') or []
check('a later reply there: the wait shows the newer time, and nothing depends on it now, so a note waits for its '
      'next prompt instead', brought == [] and st['waits']['jobw01']['replied']['at'] == int(R + 100) and len(note) == 1
      and 'And the plates are ready.' in note[0]['text'])
effort.STATE = os.path.join(KIT, 'state.json')
effort.LOG = os.environ['STTARK_KIT_LOG']
got = effort.take_replied(CJ, 'with its next prompt') if effort.pending_replied(CJ) else []
check('the next prompt gets it once, and the log says so', len(got) == 1 and 'And the plates are ready.' in got[0]
      and not effort.pending_replied(CJ) and 'watch  told %s "Press job 4417" of your reply in the email thread "Press job 4417 proof", '
      'with its next prompt' % CJ in open(os.environ['STTARK_KIT_LOG']).read())
# The case that asked for this: the person sends the session's draft in Gmail between two turns. The session's next
# turn is about other work (it even quotes its draft as "not sent"), so it does not know: it is told, with a note for
# its next prompt (it had a turn since, so nothing brings it back), that says the person sent its draft, and gives the
# wait to set, since it has no email reply wait on that thread. Gmail's snippet writes "$1,850" as "$1850": the words
# around it still show it is the session's draft.
mail('m-sent', 'thrquote01', 'Person Sample <%s>' % ME, 'Re: Laminator quote', R + 360,
     'Please quote the 13 inch laminator at $1850 with the stand and the cutter. On Wed, Nov 18, 2026 at 9:00 AM Rep '
     'wrote:',
     to='Rep <rep@lunchsample.example>')
write(TPL, person('Change the draft', R + 300) + [{'type': 'assistant', 'timestamp': iso(R + 330), 'message': {'content': [
    {'type': 'text', 'text': 'The draft is ready in Gmail but not sent: Please quote the 13 inch laminator at $1,850 '
                             'with the stand and the cutter.'}]}}]
      + person('What does 13 inches come to in mm?', R + 370) + [{'type': 'assistant', 'timestamp': iso(R + 380),
                                                                  'message': {'content': [{'type': 'text', 'text': '330 mm.'}]}}], 'a')
del brought[:]
logpos = os.path.getsize(os.environ['STTARK_KIT_LOG'])
watch.check(wait, R + 650)
logged = open(os.environ['STTARK_KIT_LOG']).read()[logpos:]
note = (json.load(open(os.path.join(KIT, 'state.json')))['sessions'].get(CL) or {}).get('replied') or []
check('the person sent the session\'s draft, and its turn after was about other work: told, with a note for its next '
      'prompt, not brought back', brought == [] and len(note) == 1
      and 'In the email thread "Laminator quote", ' in note[0]['text']
      and ', the person sent your draft: "Please quote the 13 inch laminator at $1850 with the stand and the cutter."'
      in note[0]['text'])
check('the note gives the wait to set: the thread and the other person, as it has no email reply wait there',
      'You have no email reply wait on the email thread "Laminator quote". If you expect an answer' in note[0]['text']
      and 'claude-wait email-reply thrquote01 --from rep@lunchsample.example --by <deadline>' in note[0]['text']
      and '--mailbox' not in note[0]['text'])
check('the log says why it was told', '"Laminator quote" in the email thread "Laminator quote", ' in logged
      and '| noted for its next prompt: its records do not show your reply' in logged)
got = effort.take_replied(CL, 'with its next prompt') if effort.pending_replied(CL) else []
check('the next prompt gets it once', len(got) == 1 and 'the person sent your draft' in got[0] and not effort.pending_replied(CL))

# the session read the person's reply itself (its id in a read after it): not told, and the log says when
mail('m-read', 'thrquote01', 'Person Sample <%s>' % ME, 'Re: Laminator quote', R + 700, 'Any news on the quote, please?',
     to='Rep <rep@lunchsample.example>')
write(TPL, person('Did I send it?', R + 710) + use(WR + 'gmail_read_message', {'message_id': 'm-read'}, R + 720,
      json.dumps({'id': 'm-read', 'thread_id': 'thrquote01', 'from': ME, 'subject': 'Re: Laminator quote',
                  'date': rfc(R + 700)})), 'a')
del brought[:]
watch.check(wait, R + 1000)
logged = open(os.environ['STTARK_KIT_LOG']).read()[logpos:]
check('a reply the session read itself: not told, and logged with when it read it', brought == []
      and not (json.load(open(os.path.join(KIT, 'state.json')))['sessions'].get(CL) or {}).get('replied')
      and ': Any news on the quote, please? | not told: it read the reply at %s' % wait.clock(R + 720) in logged)

# a mail the session sent itself in Gmail with claude-window: the person's address sent it, but it is no reply of theirs
write(TPL, person('Send the rep a reminder', R + 1100) + use('Bash', {'command': 'claude-window go "https://mail.google.com/mail/u/0/#inbox?compose=new"; claude-window js \'to.value="rep@lunchsample.example"; [...document.querySelectorAll("div[role=button]")].find(b=>/^Send/.test(b.dataset.tooltip)).click()\''},
      R + 1110, 'Gmail\nhttps://mail.google.com/mail/u/0/#inbox\nok'), 'a')
mail('m-self', 'thrquote01', 'Person Sample <%s>' % ME, 'Re: Laminator quote', R + 1111, 'A short reminder about the quote.',
     to='Rep <rep@lunchsample.example>')
del brought[:]
watch.check(wait, R + 1400)
logged = open(os.environ['STTARK_KIT_LOG']).read()[logpos:]
check('a mail the session sent itself with claude-window: not told, and logged so', brought == []
      and not (json.load(open(os.path.join(KIT, 'state.json')))['sessions'].get(CL) or {}).get('replied')
      and 'not told: it sent this mail itself with claude-window at %s' % wait.clock(R + 1110) in logged)

# Chat and Asana, through the Workrouter run: the person's own post in the thread of the session's post (no check), a
# post elsewhere in a direct message it posted in (checked: yes, then no), and their own comment on its Asana task
lt = time.localtime(NOW)
TD = time.mktime((lt.tm_year, lt.tm_mon, lt.tm_mday + 2, 12, 0, 0, 0, 0, -1))  # noon the day after tomorrow
OWNDM, OWNROOM = 'spaces/DMown0001', 'spaces/ROOMown01'
TPG = os.path.join(PROJ, 'chatown.jsonl')
write(TPG, person('Ask Jo for the 13 inch laminator quote, and the press team about the die', TD - 6000)
      + use('mcp__claude_ai_Google_Chat__send_message', {'conversationId': OWNDM, 'messageText':
            'Can you send the 13 inch laminator quote by Friday, please?'}, TD - 5000,
            json.dumps({'messageId': OWNDM + '/messages/d1.d1'}))
      + use('mcp__claude_ai_Google_Chat__send_message', {'conversationId': OWNROOM, 'messageText':
            'Can someone check the die for job 4417 before the press run?'}, TD - 4990,
            json.dumps({'messageId': OWNROOM + '/messages/t7.t7', 'threadId': OWNROOM + '/threads/t7'}))
      + use(WR + 'asana_add_comment', {'task_gid': '1300000000000077', 'text': 'Please check the die for job 4417 before Friday.'},
            TD - 4980, '{"comment_added":true}')
      + [{'type': 'assistant', 'timestamp': iso(TD - 4900), 'message': {'content': [{'type': 'text', 'text': 'Asked.'}]}}])
CG = 'cse_01OwnReplyChat00003'
json.dump({'sessions': {CG: {'transcript': TPG, 'title': 'Laminator and die'}},
           'waits': {'cgw001': {'id': 'cgw001', 'kind': 'at', 'at': TD + 86400, 'cse': CG, 'transcript': TPG,
                                'set_at': TD - 7000, 'title': 'Laminator and die', 'why': 'Fri: ask again'}}},
          open(os.path.join(KIT, 'state.json'), 'w'))
json.dump({}, open(KEYS, 'w'))
wait._direct.clear()
fresh()
MAIL[:] = []
json.dump({OWNDM: {'messages': [
    post(OWNDM, 'd1.d1', 'Person Sample', 'Can you send the 13 inch laminator quote by Friday, please?', TD - 5000),
    post(OWNDM, 'd2.d2', 'Person Sample', 'Also, the quote should include the install.', TD - 2000),
    post(OWNDM, 'd3.d3', 'Person Sample', 'Lunch at noon?', TD - 1900)]},
    OWNROOM: {'messages': [
    post(OWNROOM, 't7.t7', 'Person Sample', 'Can someone check the die for job 4417 before the press run?', TD - 4990),
    post(OWNROOM, 't7.r2', 'Person Sample', 'Never mind, I checked it myself. It is fine.', TD - 1800)]},
    '1300000000000077': {'comments': [
        {'comment_id': 'c3', 'author': 'Lee Sample', 'text': 'ok', 'created_at': iso(TD - 1400)},
        {'comment_id': 'c2', 'author': 'Person Sample', 'text': 'Done, the die is fine.', 'created_at': iso(TD - 1500)},
        {'comment_id': 'c1', 'author': 'Person Sample', 'text': 'Please check the die for job 4417 before Friday.',
         'created_at': iso(TD - 4980)}]},
    (WR + 'asana_whoami')[:40]: {'gid': '1', 'name': 'Person Sample'}}, open(os.path.join(d, 'answers.json'), 'w'))
os.environ['FAKE_SKIP'] = ''
json.dump([['Laminator and die', 'Lunch at noon', 'NO - lunch, not the quote or the die']], open(os.path.join(d, 'judge.json'), 'w'))
open(os.path.join(d, 'asked'), 'w').close()
logpos = os.path.getsize(os.environ['STTARK_KIT_LOG'])
del brought[:]
watch.check(wait, TD)
logged = open(os.environ['STTARK_KIT_LOG']).read()[logpos:]
asked = open(os.path.join(d, 'asked')).read()
note = (json.load(open(os.path.join(KIT, 'state.json')))['sessions'].get(CG) or {}).get('replied') or []
check('Chat: the person\'s reply in the thread of the session\'s post counts with no check; a post elsewhere in the '
      'space is checked first, as the person\'s own', 'Never mind' not in asked and 'Also, the quote' in asked
      and 'from the person themselves' in asked and 'Lunch at noon' in asked)
check('Chat and Asana: one note for the next prompt with each reply of the person\'s that counts, and nothing that '
      'brings it back', brought == [] and len(note) == 1 and 'Never mind, I checked it myself' in note[0]['text']
      and 'Also, the quote should include the install.' in note[0]['text'] and 'Done, the die is fine.' in note[0]['text']
      and 'https://app.asana.com/0/0/1300000000000077' in note[0]['text'] and 'Lunch at noon' not in note[0]['text'])
check('not the session\'s own post or comment, and not someone else\'s comment',
      'Can you send the 13 inch' not in note[0]['text'] and 'Please check the die' not in note[0]['text']
      and '"ok"' not in note[0]['text'])
check('the log: a line for each that counts, and a skip line for the post about other work',
      logged.count('watch  replied %s' % CG[:12]) == 3 and 'in the thread of its Chat post' in logged
      and 'in a Chat space it posted in' in logged and 'on its Asana task 1300000000000077' in logged
      and 'skip %s "Laminator and die" you in Chat: not about this session\'s work: Lunch at noon?' % CG[:12] in logged)

# --- the person's voice: learned from their edits of a session's drafts, sent in Gmail, Chat and Asana --------------
# A mailbox this Mac reads (no model): two Gmail drafts the person sent. One with a softer opening (a line is learned,
# and the voice file is made from the drafts skill's text), one with only a date changed (the check answers NONE).
VFILE = os.environ['STTARK_VOICE_FILE']


def _raises(f, x):
    try:
        f(x)
    except Exception:
        return True
    return False

VASKED = os.path.join(d, 'voiceasked')


def voice_rules(rules):
    json.dump(rules, open(os.path.join(d, 'voice.json'), 'w'))


def vasked():
    return open(VASKED).read().count('=====') if os.path.exists(VASKED) else 0


SKILL = open(os.path.join(ROOT, 'Resources', 'skills', 'sttark-message-drafts', 'SKILL.md')).read()
TEMPLATE = re.search(r'^```\n(---\nname: my-voice\n.*?)^```', SKILL, re.M | re.S).group(1)
json.dump({ME: '1//rt'}, open(KEYS, 'w'))
wait._direct.clear()
fresh()
MAIL[:] = []
json.dump({}, open(os.path.join(d, 'answers.json'), 'w'))
VT = time.time()
TPV1, TPV2 = os.path.join(PROJ, 'voice-ink.jsonl'), os.path.join(PROJ, 'voice-proof.jsonl')
DINK = ('Send the 4 cases of white ink by Friday. We need them for the press run on Monday. Ship them to the main dock '
        'and put the PO number on the box.')
write(TPV1, person('Ask the supplier for the white ink', VT - 4000)
      + use(WR + 'gmail_create_draft', {'to': 'Lee <lee@inksample.example>', 'subject': 'White ink',
                                        'body': DINK}, VT - 3900,
            json.dumps({'draft_id': 'r-v1', 'thread_id': 'thrvink01', 'to': 'Lee <lee@inksample.example>',
                        'subject': 'White ink'})))
write(TPV2, person('Tell the customer when the proof goes out', VT - 4000)
      + use(WR + 'gmail_create_draft', {'to': 'Sam <sam@custsample.example>', 'subject': 'Proof for job 5120',
                                        'body': 'The proof for job 5120 goes out on Tuesday at 10 AM. Tell me if the '
                                                'colors look right.'}, VT - 3800,
            json.dumps({'draft_id': 'r-v2', 'thread_id': 'thrvproof01', 'to': 'Sam <sam@custsample.example>',
                        'subject': 'Proof for job 5120'})))
CV1, CV2 = 'cse_01VoiceInk00000001', 'cse_01VoiceProof000002'
json.dump({'sessions': {CV1: {'transcript': TPV1, 'title': 'White ink'}, CV2: {'transcript': TPV2, 'title': 'Proof date'}},
           'waits': {'vw0001': {'id': 'vw0001', 'kind': 'at', 'at': VT + 86400, 'cse': CV1, 'transcript': TPV1,
                                'set_at': VT - 5000, 'title': 'White ink', 'why': 'Fri: ask again'},
                     'vw0002': {'id': 'vw0002', 'kind': 'at', 'at': VT + 86400, 'cse': CV2, 'transcript': TPV2,
                                'set_at': VT - 5000, 'title': 'Proof date', 'why': 'Tue: check the proof'}}},
          open(os.path.join(KIT, 'state.json'), 'w'))
# Gmail's snippet is only the start of the mail; the whole one has a second paragraph and the message it answers
mail('m-vink', 'thrvink01', 'Person Sample <%s>' % ME, 'Re: White ink', VT - 100,
     'Hi Lee, could you send the 4 cases of white ink by Friday? We need them for the press run on Monday.',
     'Hi Lee,\r\n\r\ncould you send the 4 cases of white ink by Friday? We need them for the press run on Monday.\r\n\r\n'
     'Please ship them to the main dock with the PO number on the box. Thanks!\r\n\r\nOn Mon, Dec 7, 2026 at 9:00 AM '
     'Lee Sample <lee@inksample.example>\r\nwrote:\r\n> We have the white ink in stock.\r\n',
     to='Lee <lee@inksample.example>')
mail('m-vproof', 'thrvproof01', 'Person Sample <%s>' % ME, 'Proof for job 5120', VT - 90,
     'The proof for job 5120 goes out on Wednesday at 10 AM. Tell me if the colors look right.',
     to='Sam <sam@custsample.example>')
mail('m-vthanks', 'thrvproof01', 'Person Sample <%s>' % ME, 'Re: Proof for job 5120', VT - 80, 'Thanks Sam, talk soon.',
     to='Sam <sam@custsample.example>')  # the person's own, and no draft: never read whole
LINE1 = 'Opened with a short greeting and asked instead of told; open with the name and phrase asks as questions'
voice_rules([['Hi Lee', LINE1], ['Wednesday', 'NONE - only the day changed']])
logpos = os.path.getsize(os.environ['STTARK_KIT_LOG'])
del g['full'][:]
watch.check(wait, VT)
logged = open(os.environ['STTARK_KIT_LOG']).read()[logpos:]
asked = open(VASKED).read() if os.path.exists(VASKED) else ''
day = time.strftime('%-m/%-d/%Y', time.localtime(VT))
check('voice: a Gmail draft the person sent with a softer opening: one Haiku call with the draft (no subject in front) '
      'and what was sent, and one line under Learned from edits in a voice file made from the drafts skill\'s text',
      os.path.exists(VFILE) and open(VFILE).read() == TEMPLATE + '- %s (%s)\n' % (LINE1, day)
      and '\n' + DINK + '\n' in asked and 'White ink: Send' not in asked and 'Lines already learned:\n(none)' in asked)
check('voice: a mailbox this Mac reads: the start matched the draft, so the Kit read that whole mail with the Gmail API '
      '(no model) and compared the whole draft with its words up to the quote, line breaks kept',
      'only its start' not in asked and 'Hi Lee,\n\ncould you send the 4 cases' in asked
      and 'on the box. Thanks!\n\nThe draft' not in asked and 'on the box. Thanks!\n\nDid the person' in asked
      and 'We have the white ink' not in asked and 'wrote:' not in asked)
check('voice: only the mails that matched a draft are read whole: not the person\'s other mail',
      sorted(g['full']) == ['m-vink', 'm-vproof'])
check('voice: the log says what it learned, where, and that it made the file',
      'watch  voice %s "White ink" in the email thread "White ink": learned: %s | added to %s, made from the drafts '
      'skill' % (CV1[:12], LINE1, VFILE) in logged)
check('voice: only a fact changed (the day): the check answers NONE, nothing is written, and the log says so',
      vasked() == 2 and open(VFILE).read().count('\n- ') == 1
      and 'watch  voice %s "Proof date" in the email thread "Proof for job 5120": no change in how it sounds | The proof '
          'for job 5120 goes out on Wednesday' % CV2[:12] in logged)
check('voice: the own-reply path still tells the session of the reply',
      'watch  replied %s "White ink" in the email thread "White ink"' % CV1[:12] in logged)
watch.check(wait, VT + 310)  # the next read looks back past the last one, and gets both mails again
logged = open(os.environ['STTARK_KIT_LOG']).read()[logpos:]
check('voice: a message handled once is not judged again, nor read again', vasked() == 2
      and logged.count('watch  voice') == 2 and 'm-vink' in watch.peek()['sessions'][CV1].get('voiced', [])
      and sorted(g['full']) == ['m-vink', 'm-vproof'])
# the "Sttark working rules" switch off: nothing is learned, and no call is made
open(os.path.join(KIT, 'working-rules.off'), 'w').close()
mail('m-vink2', 'thrvink01', 'Person Sample <%s>' % ME, 'Re: White ink', VT + 400,
     'Hi Lee, could you also send the 4 cases of cyan by Friday? We need them for the press run on Monday. Thanks!',
     to='Lee <lee@inksample.example>')
before = open(VFILE).read()
watch.check(wait, VT + 700)
logged = open(os.environ['STTARK_KIT_LOG']).read()[logpos:]
check('voice: with the working rules switch off, nothing is compared or learned', vasked() == 2
      and logged.count('watch  voice') == 2 and open(VFILE).read() == before
      and 'm-vink2' not in watch.peek()['sessions'][CV1].get('voiced', []))
os.remove(os.path.join(KIT, 'working-rules.off'))
# the person rewrote most of a draft: the start still matches, the whole does not; the Kit learns from the whole
mail('m-vproof2', 'thrvproof01', 'Person Sample <%s>' % ME, 'Re: Proof for job 5120', VT + 800,
     'The proof for job 5120 is ready Tuesday.',
     'The proof for job 5120 is ready Tuesday.\r\n\r\nSam, call me with your sign-off on the blues before we run it, '
     'since the last batch ran dark.\r\n', to='Sam <sam@custsample.example>')
LINE3 = 'Rewrote the ask as a direct call with the reason; give the reason with the ask'
voice_rules([['call me with your sign-off', LINE3]])
logpos = os.path.getsize(os.environ['STTARK_KIT_LOG'])
watch.check(wait, VT + 1100)
logged = open(os.environ['STTARK_KIT_LOG']).read()[logpos:]
check('voice: a draft the person rewrote most of (the start matches, the whole does not): learned from the whole',
      vasked() == 3 and 'rewrote most of the draft; learned from the whole message' in logged
      and LINE3 in open(VFILE).read())
if LINE3 not in open(VFILE).read(): print(logged[-1500:])

# Through the Workrouter run: a session showed two drafts in its chat, each after a label line, for the person to
# paste. The person posts the Chat one with changes (its start is the same, so the own-reply path takes it for the
# session's own post) and the Asana one as it was.
lt = time.localtime(NOW)
TV = time.mktime((lt.tm_year, lt.tm_mon, lt.tm_mday + 3, 12, 0, 0, 0, 0, -1))  # noon in 3 days
VSP, VTASK = 'spaces/ROOMvoice1', '1400000000000044'
DCHAT = 'The die for job 4417 is ready for the press run. Run it at 9 AM tomorrow and send me the first proof.'
DASANA = 'The die for job 4417 passed the check.\n\nClose this task when the first proof is approved.'
TPV3 = os.path.join(PROJ, 'voice-die.jsonl')
write(TPV3, person('Get the press team going on job 4417', TV - 6000)
      + use('mcp__claude_ai_Google_Chat__send_message', {'conversationId': VSP, 'messageText':
            'Is anyone free to check the die for job 4417 this week?'}, TV - 5000,
            json.dumps({'messageId': VSP + '/messages/v1.v1', 'threadId': VSP + '/threads/v1'}))
      + use(WR + 'asana_add_comment', {'task_gid': VTASK, 'text': 'Starting the die check for job 4417 now.'}, TV - 4990,
            '{"comment_added":true}')
      + [{'type': 'assistant', 'timestamp': iso(TV - 4000), 'message': {'content': [{'type': 'text', 'text':
          'Two drafts for you to paste.\n\n**Draft for the Chat reply to the press team:**\n\n' + DCHAT
          + '\n\nDraft for the Asana comment:\n\n' + DASANA + '\n\n---\n\nTell me when they are posted.'}]}}])
CV3 = 'cse_01VoiceDie000000003'
json.dump({'sessions': {CV3: {'transcript': TPV3, 'title': 'Die for job 4417'}},
           'waits': {'vw0003': {'id': 'vw0003', 'kind': 'at', 'at': TV + 86400, 'cse': CV3, 'transcript': TPV3,
                                'set_at': TV - 7000, 'title': 'Die for job 4417', 'why': 'Fri: ask again'}}},
          open(os.path.join(KIT, 'state.json'), 'w'))
json.dump({}, open(KEYS, 'w'))
wait._direct.clear()
fresh()
MAIL[:] = []
SENT = ('The die for job 4417 is ready for the press run. Could you run it at 9 AM tomorrow and send me the first '
        'proof? Thanks!')
json.dump({VSP: {'messages': [
    post(VSP, 'v1.v1', 'Person Sample', 'Is anyone free to check the die for job 4417 this week?', TV - 5000),
    post(VSP, 'v1.v2', 'Person Sample', SENT, TV - 1000)]},
    VTASK: {'comments': [
        {'comment_id': 'cv2', 'author': 'Person Sample', 'text': DASANA, 'created_at': iso(TV - 900)},
        {'comment_id': 'cv1', 'author': 'Person Sample', 'text': 'Starting the die check for job 4417 now.',
         'created_at': iso(TV - 4990)}]},
    (WR + 'asana_whoami')[:40]: {'gid': '1', 'name': 'Person Sample'}}, open(os.path.join(d, 'answers.json'), 'w'))
os.environ['FAKE_SKIP'] = ''
LINE2 = 'Asked the team as a question and added thanks; phrase requests to the team as questions and close with thanks'
voice_rules([['Could you run it', LINE2]])
open(VASKED, 'w').close()
logpos = os.path.getsize(os.environ['STTARK_KIT_LOG'])
watch.check(wait, TV)
logged = open(os.environ['STTARK_KIT_LOG']).read()[logpos:]
asked = open(VASKED).read()
shown = watch.peek()['sessions'][CV3].get('shown') or []
check('voice: the drafts a session showed in the chat, found by their label lines, each up to the next label or a rule',
      [x['label'] for x in shown] == ['Draft for the Chat reply to the press team:', 'Draft for the Asana comment:']
      and [x['text'] for x in shown] == [DCHAT, DASANA])
check('voice: a pasted Chat draft sent with changes: one call with the whole draft, the whole post and the line already '
      'learned, and a second line at the end of Learned from edits', vasked() == 1
      and '\n' + DCHAT + '\n' in asked and '\n' + SENT + '\n' in asked and 'only its start' not in asked
      and '- %s (%s)' % (LINE1, day) in asked
      and open(VFILE).read() == TEMPLATE + '- %s (%s)\n- %s (%s)\n- %s (%s)\n' % (
          LINE1, day, LINE3, day, LINE2, time.strftime('%-m/%-d/%Y', time.localtime(TV)))
      and 'watch  voice %s "Die for job 4417" in a Chat space it posted in: learned: %s' % (CV3[:12], LINE2) in logged)
check('voice: an Asana comment sent the same as the draft: no call, and the log says so',
      'Close this task' not in asked and 'watch  voice %s "Die for job 4417" on its Asana task %s: same as the draft, '
      'nothing to learn | The die for job 4417 passed the check. Close this task' % (CV3[:12], VTASK) in logged)
check('voice: the session\'s own post and comment from before its drafts match no draft',
      logged.count('watch  voice') == 2)
# a call that fails is tried once more on a later minute, then dropped
ev = {'title': 'Ink order', 'voice_jobs': [{'id': 'm-x', 'where': 'in the email thread "Ink"', 'draft': 'Send the ink.',
                                             'sent': 'Please send the ink, thanks.', 'part': False, 'tries': 0}]}
voice_rules([['Please send the ink', 'FAIL']])
for minute in (1, 2):
    watch.BUDGET[0] = watch.CHECKS_A_MINUTE
    watch.learn_voice(wait, 'cse_01VoiceFail00000004', ev, TV + 60 * minute)
logged = open(os.environ['STTARK_KIT_LOG']).read()[logpos:]
check('voice: a call that fails is tried once more on a later minute, then not again',
      'watch  voice cse_01VoiceF "Ink order" in the email thread "Ink": check failed (RuntimeError: exit 1: ); tried '
      'again on a later minute' in logged and '; not tried again' in logged and ev['voice_jobs'] == [] and vasked() == 3)
check('voice: an answer that is more than one plain line is not written',
      watch.voice_line('NONE - only the date') is None and watch.voice_line('- Opens with the ask; open with the ask.')
      == 'Opens with the ask; open with the ask' and all(_raises(watch.voice_line, x) for x in (
          'Line one\nLine two', '**Opens** with the ask, always', 'Use `this` in drafts from now on')))

# The person's own mailbox with no sign-in: the search gives only the start of a mail (300 characters). A mail whose
# start matches a draft gets one gmail_read_message in the next Workrouter run, and the Kit learns from the whole mail.
# A read that fails, or no run in a day: the start, as before.
lt = time.localtime(NOW)
TG = time.mktime((lt.tm_year, lt.tm_mon, lt.tm_mday + 4, 12, 0, 0, 0, 0, -1))  # noon in 4 days
DGLUE = ('Order 6 pails of the blue glue for the laminator. We need them on site by Thursday for job 6120. Put the order '
         'on the plant account and send me the order number. If the blue glue is out, tell me today and we will pick '
         'another one.')
SGLUE = ('Kai,\r\n\r\nplease order 6 pails of the blue glue for the laminator. We need them on site by Thursday for job '
         '6120, as the run starts that morning.\r\n\r\nCould you put the order on the plant account and send me the order '
         'number when you have it? Thank you!\r\n\r\nIf the blue glue is out, let me know today and we will pick another '
         'one with the press team.\r\n\r\nOn Tue, Dec 8, 2026 at 8:00 AM Kai Sample <kai@gluesample.example> wrote:\r\n'
         '> Which glue do you need?\r\n')
DPLATE = ('The plates for job 6121 are ready at the plate maker. Pick them up on Friday morning and bring them to press 3 '
          'before the run.')
SPLATE = ('Hi Ana, the plates for job 6121 are ready at the plate maker. Could you pick them up on Friday morning and '
          'bring them to press 3 before the run? The run starts at noon, so there is time, but the plates need a check '
          'on the light table first. Thanks a lot for the help with this one, and tell me if the plate maker is late.'
          '\r\n\r\nOn Tue, Dec 8, 2026 at 7:00 AM Ana Sample <ana@platesample.example> wrote:\r\n> When do you need them?')
VG = {}
for cse, name, who, tid, body in (('cse_01VoiceGlue00000005', 'Glue for job 6120', 'Kai <kai@gluesample.example>',
                                   'thrvglue01', DGLUE),
                                  ('cse_01VoicePlate0000006', 'Plates for job 6121', 'Ana <ana@platesample.example>',
                                   'thrvplate01', DPLATE)):
    tp = os.path.join(PROJ, cse + '.jsonl')
    write(tp, person('Write to %s' % who, TG - 6000)
          + use(WR + 'gmail_create_draft', {'to': who, 'subject': name, 'body': body}, TG - 5000,
                json.dumps({'draft_id': 'r-' + tid, 'thread_id': tid, 'to': who, 'subject': name})))
    VG[cse] = {'transcript': tp, 'title': name}
CV4, CV5 = list(VG)
json.dump({'sessions': VG, 'waits': {'vw%d' % i: {'id': 'vw%d' % i, 'kind': 'at', 'at': TG + 86400, 'cse': c,
                                                 'transcript': VG[c]['transcript'], 'set_at': TG - 7000,
                                                 'title': VG[c]['title'], 'why': 'Fri: ask again'}
                                    for i, c in enumerate(VG)}}, open(os.path.join(KIT, 'state.json'), 'w'))
json.dump({}, open(KEYS, 'w'))
wait._direct.clear()
fresh()
MAIL[:] = []


def own_found(mid, tid, subject, at, body):
    return {'id': mid, 'thread_id': tid, 'from': 'Person Sample <%s>' % ME, 'to': 'x@sample.example',
            'subject': subject, 'date': rfc(at), 'snippet': body[:200], 'body': body[:300]}


GSINCE = int(TG - 7000)
json.dump({('after:%d from:%s -in:drafts {' % (GSINCE, ME))[:40]: {'emails': [
    own_found('m-vglue', 'thrvglue01', 'Re: Glue for job 6120', TG - 100, SGLUE),
    own_found('m-vplate', 'thrvplate01', 'Re: Plates for job 6121', TG - 90, SPLATE),
    own_found('m-vok', 'thrvglue01', 'Re: Glue for job 6120', TG - 80, 'Thanks Kai, got it.')]},
    'm-vglue': {'id': 'm-vglue', 'thread_id': 'thrvglue01', 'subject': 'Re: Glue for job 6120', 'body': SGLUE,
                'truncated': False, 'total_chars': len(SGLUE)},
    'm-vplate': {'error': 'Gmail answered 404: message not found'}}, open(os.path.join(d, 'answers.json'), 'w'))
os.environ['FAKE_SKIP'] = ''
LINE3 = 'Asked for the order as a question and added thanks; phrase requests as questions and thank the person'
voice_rules([['Could you put the order', LINE3]])
open(VASKED, 'w').close()
PROMPTS = os.path.join(d, 'prompts')
ppos = os.path.getsize(PROMPTS) if os.path.exists(PROMPTS) else 0
logpos = os.path.getsize(os.environ['STTARK_KIT_LOG'])
watch.check(wait, TG)
first = open(PROMPTS).read()[ppos:]
ppos = os.path.getsize(PROMPTS)
S = watch.peek()['sessions']
check('voice: no sign-in: the start of a mail matched a draft, so the mail waits for its whole read in the next '
      'Workrouter run; no read in this run and no Haiku call yet',
      'gmail_search' in first and 'gmail_read_message' not in first and vasked() == 0
      and [(j['id'], j['read'], j['part']) for j in S[CV4].get('voice_jobs') or []] == [('m-vglue', 'model', True)]
      and [(j['id'], j['read']) for j in S[CV5].get('voice_jobs') or []] == [('m-vplate', 'model')])
watch.check(wait, TG + 900)
second = open(PROMPTS).read()[ppos:]
logged = open(os.environ['STTARK_KIT_LOG']).read()[logpos:]
blocks = open(VASKED).read().split('=====')
glue = next((b for b in blocks if 'Kai' in b), '')
plate = next((b for b in blocks if 'Ana' in b), '')
check('voice: the next Workrouter run reads each such mail whole, one gmail_read_message each, and no other mail',
      second.count('gmail_read_message') == 2 and '%sgmail_read_message {"message_id": "m-vglue", "max_chars": %d}'
      % (WR, watch.VOICE_SENT + 1000) in second and '"message_id": "m-vplate"' in second and 'm-vok' not in second
      and 'gmail_search' in second)
check('voice: the Kit learns from the whole mail, with the body from the tool\'s result: the whole draft, the person\'s '
      'words up to the quote with their line breaks, and a line learned', vasked() == 2
      and 'only its start' not in glue and '\n' + DGLUE + '\n' in glue
      and 'Kai,\n\nplease order 6 pails' in glue and 'pick another one with the press team.\n\nDid the person' in glue
      and 'Which glue' not in glue and '- %s (%s)' % (LINE3, time.strftime('%-m/%-d/%Y', time.localtime(TG + 900)))
      in open(VFILE).read()
      and 'watch  voice %s "Glue for job 6120" in the email thread "Glue for job 6120": learned: %s' % (CV4[:12], LINE3)
      in logged)
check('voice: a whole read that fails: the start, as before, and the log says why',
      'watch  voice %s "Plates for job 6121" in the email thread "Plates for job 6121": could not read the whole message '
      '(Gmail answered 404: message not found); compared its start' % CV5[:12] in logged
      and 'The draft (only its start' in plate and 'The message the person sent (only its start' in plate
      and 'Hi Ana, the plates for job 6121' in plate and 'When do you need them' not in plate
      and 'watch  voice %s "Plates for job 6121" in the email thread "Plates for job 6121": no change in how it sounds'
      % CV5[:12] in logged and not watch.peek()['sessions'][CV5].get('voice_jobs'))
# no Workrouter run reads it in a day (outside the run hours, or at a usage hold): the start, as before
ev = {'title': 'Core order', 'keys': [], 'voice_jobs': [
    {'id': 'm-y', 'where': 'in the email thread "Cores"', 'draft': 'Send the cores for job 6122 on Monday.',
     'sent': 'Could you send the cores for job 6122 on Monday?', 'part': True, 'tries': 0, 'at': TG,
     'read': 'model', 'box': ME, 'since': TG}]}
watch.BUDGET[0] = watch.CHECKS_A_MINUTE
watch.learn_voice(wait, 'cse_01VoiceCore00000007', ev, TG + 3600)
waited = vasked() == 2 and ev['voice_jobs'][0].get('read') == 'model'
watch.learn_voice(wait, 'cse_01VoiceCore00000007', ev, TG + watch.VOICE_WAIT + 60)
logged = open(os.environ['STTARK_KIT_LOG']).read()[logpos:]
check('voice: a mail that no Workrouter run reads waits for a day, then its start is compared',
      waited and vasked() == 3 and ev['voice_jobs'] == [] and 'watch  voice cse_01VoiceC "Core order" in the email '
      'thread "Cores": could not read the whole message (no Workrouter run read it in 24 hours); compared its start'
      in logged)

# --- the person sends a session's draft in a Chat space the session only read ------------------------------------------
# The case that asked for it, with made-up names: session K read a direct message with Jo through Workrouter
# (gchat_search_messages) and showed a draft reply after a label line; the person pasted it with a small change and
# sent it. Session P posted in the same direct message earlier with the Chat connector, so the watch reads it for P too.
lt = time.localtime(NOW)
TK = time.mktime((lt.tm_year, lt.tm_mon, lt.tm_mday + 5, 12, 0, 0, 0, 0, -1))  # noon in 5 days
KDM, KLEE, KOLD = 'spaces/DMdraft001', 'spaces/DMdraft002', 'spaces/ROOMold001'
DK = ('The proof for job 5230 looks right to me. Print the first 500 labels on press 2 and keep the rest of the run '
      'for Monday.')
SK = ('The proof for job 5230 looks right to me. Please print the first 500 labels on press 2 and keep the rest of the '
      'run for Monday.')
DL = 'The die for job 5231 came in today. It is on the rack by press 3, with the job ticket taped to it.'


def found_msgs(space, *ms):
    return json.dumps({'messages': [post(space, *x) for x in ms]})


TPK = os.path.join(PROJ, 'draft-owner.jsonl')
write(TPK, person('Answer Jo about the proof for job 5230, and tell Lee the die is in', TK - 6500)
      + use(WR + 'gchat_search_messages', {'space_id': KDM.split('/')[1], 'filter': 'createTime > "x"'}, TK - 6000,
            found_msgs(KDM, ('jo1abc.jo1abc', 'Jo Sample', 'Is the proof for job 5230 good to print?', TK - 9500)))
      + use(WR + 'gchat_search_messages', {'space_id': KLEE}, TK - 5990, '{"messages":[]}')
      + use(WR + 'gchat_search_messages', {'space_id': KOLD}, TK - 5980,
            found_msgs(KOLD, ('old1abc.old1abc', 'Lee Sample', 'The old die order.', TK - 40 * 86400)))
      + use(WR + 'gchat_search_messages', {'query': 'proof 5230'}, TK - 5970, '{"messages":[]}')
      + [{'type': 'assistant', 'timestamp': iso(TK - 5000), 'message': {'content': [{'type': 'text', 'text':
          '**Draft for the Chat reply to Jo:**\n\n' + DK + '\n\nDraft for the Chat message to Lee:\n\n' + DL}]}}]
      + use(WR + 'gchat_send_message', {'to_email': 'lee@sample.example', 'text': DL}, TK - 3000,
            json.dumps({'sent': True, 'message_id': KLEE + '/messages/lee1abc.lee1abc', 'space_id': KLEE})))
TPP = os.path.join(PROJ, 'draft-other.jsonl')
write(TPP, person('Send Jo the ink guide', TK - 9200)
      + use('mcp__claude_ai_Google_Chat__send_message', {'conversationId': KDM, 'messageText':
            'Here is the ink guide for the new press, with the white ink steps.'}, TK - 9000,
            json.dumps({'messageId': KDM + '/messages/p1abcd.p1abcd'}))
      + use(WR + 'gchat_search_messages', {'space_id': KDM}, TK - 8000, '{"messages":[]}'))
CK, CP2 = 'cse_01DraftOwner0000007', 'cse_01DraftOther0000008'
own = watch.own_sites(ME)
ek = {'files': {}, 'keys': []}
watch.refresh(ek, TPK, TK - 4000, ME, own)
kk = {(k['k'], k['v']): k for k in ek['keys']}
check('a Workrouter read of a Chat space (gchat_search_messages, by its space_id, with or without "spaces/"): a chat '
      'key "read"; a read with only old posts, or a search with no space, is none',
      kk.get(('chat', KDM), {}).get('how') == 'read' and ('chat', KOLD) not in kk
      and len([k for k in ek['keys'] if k['k'] == 'chat']) == 2)
check('a Workrouter post to a person\'s email (gchat_send_message with to_email): a chat key "post" on the direct '
      'message its result names, with the post\'s thread and its text, over the read before it',
      (kk.get(('chat', KLEE)) or {}).get('how') == 'post' and kk[('chat', KLEE)].get('threads') == ['lee1abc']
      and kk[('chat', KLEE)].get('said', '').startswith('The die for job 5231'))
ek2 = {'files': {}, 'keys': []}
watch.refresh(ek2, TPK, TK - 6000 + 4 * 86400, ME, own)
ep = {'files': {}, 'keys': []}
watch.refresh(ep, TPP, TK - 4000, ME, own)
check('a Chat read counts as long as a read thread (3 days), and a read after a post never weakens the post',
      not [k for k in ek2['keys'] if k['k'] == 'chat' and k['how'] == 'read']
      and [(k['how'], k['at']) for k in ep['keys'] if k['k'] == 'chat'] == [('post', TK - 8000)])
json.dump({'sessions': {CK: {'transcript': TPK, 'title': 'Proof for job 5230'}, CP2: {'transcript': TPP, 'title': 'Ink guide'}},
           'waits': {'kw%d' % i: {'id': 'kw%d' % i, 'kind': 'at', 'at': TK + 86400, 'cse': c, 'transcript': tp,
                                  'set_at': TK - 9300, 'title': t, 'why': 'Fri: ask again'}
                     for i, (c, tp, t) in enumerate(((CK, TPK, 'Proof for job 5230'), (CP2, TPP, 'Ink guide')))}},
          open(os.path.join(KIT, 'state.json'), 'w'))
json.dump({}, open(KEYS, 'w'))
wait._direct.clear()
fresh()
watch.save({'chat': {'me': 'Person Sample'}})  # the person's account in Chat, learned from an earlier read
MAIL[:] = []
json.dump({KDM: {'messages': [
    post(KDM, 'jo1abc.jo1abc', 'Jo Sample', 'Is the proof for job 5230 good to print?', TK - 9500),
    post(KDM, 'kd2abc.kd2abc', 'Person Sample', SK, TK - 1000),
    post(KDM, 'kd3abc.kd3abc', 'Person Sample', 'Lunch at noon on Friday?', TK - 900)]},
    KLEE: {'messages': [post(KLEE, 'lee1abc.lee1abc', 'Person Sample', DL, TK - 3000)]}},
    open(os.path.join(d, 'answers.json'), 'w'))
os.environ['FAKE_SKIP'] = ''
json.dump([['', 'Lunch at noon', 'NO - lunch, not this work']], open(os.path.join(d, 'judge.json'), 'w'))
voice_rules([])
open(os.path.join(d, 'asked'), 'w').close()
open(VASKED, 'w').close()
logpos = os.path.getsize(os.environ['STTARK_KIT_LOG'])
del brought[:]
watch.check(wait, TK)
logged = open(os.environ['STTARK_KIT_LOG']).read()[logpos:]
asked = open(os.path.join(d, 'asked')).read()
W = watch.peek()
note = (json.load(open(os.path.join(KIT, 'state.json')))['sessions'].get(CK) or {}).get('replied') or []
check('the watch reads a Chat space a session only read', 'gchat_search_messages {"space_id": "%s"' % KLEE
      in open(os.path.join(d, 'prompts')).read())
check('the person\'s message that is a session\'s draft goes to that session alone, as its own reply, with no check: '
      'one note that says the person sent its draft, and nothing that brings it back',
      brought == [] and len(note) == 1 and 'the person sent your draft: "The proof for job 5230 looks right to me. '
      'Please print' in note[0]['text'] and 'In the Chat space it wrote the draft for' in note[0]['text']
      and 'that item is done' in note[0]['text'] and 'do not ask the person about it' in note[0]['text']
      and 'Lunch' not in note[0]['text'] and 'works for):\n' + SK not in asked
      and 'kd2abc.kd2abc' not in json.dumps(W['sessions'][CP2].get('own') or []))
check('the log: one replied line for that session, and no skip line for the other session',
      'watch  replied %s "Proof for job 5230" in the Chat space it wrote the draft for' % CK[:12] in logged
      and 'skip %s "Ink guide" you in Chat: not about this session\'s work: The proof' % CP2[:12] not in logged)
check('the session watches that space from then on as if it posted there, with the thread of the sent draft',
      [(k['how'], k.get('threads')) for k in W['sessions'][CK]['keys'] if k['k'] == 'chat' and k['v'] == KDM]
      == [('post', ['kd2abc'])])
check('the person\'s edit of the draft goes to the voice check of that session',
      'watch  voice %s "Proof for job 5230" in the Chat space it wrote the draft for' % CK[:12] in logged
      and 'Please print the first 500 labels' in open(VASKED).read())
check('a draft the session posted itself through Workrouter (its id is in its records): not told, not checked',
      'Lee' not in note[0]['text'] and 'works for):\n' + DL not in asked and 'on the rack' not in logged)
check('a message of the person\'s that matches no draft: routed as before, to each session whose place has it, checked',
      'skip %s "Ink guide" you in Chat: not about this session\'s work: Lunch at noon' % CP2[:12] in logged
      and 'skip %s "Proof for job 5230" you in Chat: not about this session\'s work: Lunch at noon' % CK[:12] in logged)
del brought[:]
logpos = os.path.getsize(os.environ['STTARK_KIT_LOG'])
watch.check(wait, TK + 900)
logged = open(os.environ['STTARK_KIT_LOG']).read()[logpos:]
check('the next read gets the same posts: nothing more', brought == [] and 'watch  replied' not in logged
      and len((json.load(open(os.path.join(KIT, 'state.json')))['sessions'].get(CK) or {}).get('replied') or []) == 1)

# --- a Workrouter post (gchat_send_message) in a space, as a reply in a thread: a key, and a reply in it is narrow --
WSP = 'spaces/ROOMwr0001'
TPW = os.path.join(PROJ, 'wr-post.jsonl')
write(TPW, person('Tell the press room the new die is in', TK - 7000)
      + use(WR + 'gchat_send_message', {'space_id': WSP.split('/')[1], 'thread': WSP + '/messages/th1abc.th1abc',
                                        'text': 'The new die for job 5232 is on the rack by press 3.'}, TK - 6900,
            json.dumps({'sent': True, 'message_id': WSP + '/messages/th1abc.wr2abc', 'space_id': WSP}))
      + use(WR + 'gchat_send_message', {'space_id': 'spaces/ROOMwr0002', 'text': 'Not posted.'}, TK - 6800,
            json.dumps({'error': 'The connection can read Chat but not post.'}))
      + use(WR + 'gchat_send_message', {'space_id': 'spaces/ROOMwr0003', 'text': 'Not posted either.'}, TK - 6700,
            'No approval received', err=True))
ew = {'files': {}, 'keys': []}
watch.refresh(ew, TPW, TK - 6000, ME, own)
wk = [k for k in ew['keys'] if k['k'] == 'chat']
check('a Workrouter post by space_id (with or without "spaces/") and thread: one chat key "post" with that thread and '
      'its text; a post that failed is none',
      [(k['v'], k['how'], k.get('threads')) for k in wk] == [(WSP, 'post', ['th1abc'])]
      and wk[0].get('said', '').startswith('The new die for job 5232'))
m_in = {'kind': 'chat', 'space': WSP, 'id': WSP + '/messages/th1abc.rp1abc', 'at': TK - 100, 'text': 'Thanks'}
m_out = {'kind': 'chat', 'space': WSP, 'id': WSP + '/messages/zz9abc.zz9abc', 'at': TK - 100, 'text': 'Lunch?'}
own_post = {'kind': 'chat', 'space': WSP, 'id': WSP + '/messages/th1abc.wr2abc', 'at': TK - 6890,
            'text': 'The new die for job 5232 is on the rack by press 3, by the ticket.'}
watch.learn_post(ew, own_post)
check('a reply in the thread of a Workrouter post is narrow, another post in the space broad; learn_post keeps its '
      'thread and text on that key',
      (watch.chat_match(m_in, ew) or (0,))[0] == 3 and (watch.chat_match(m_out, ew) or (0,))[0] == 1
      and wk[0]['threads'] == ['th1abc'] and wk[0]['said'].endswith('by the ticket.'))

# --- archived sessions: one the person archived with no open wait is not watched; one with a wait is ----------------
TX = time.time() + 3 * 86400
ARCH = {}
for cse, name, who in (('cse_01ArchNoWait000001', 'Ink quote', 'lee@inksample.example'),
                       ('cse_01ArchWithWait00002', 'Die order', 'kai@diesample.example'),
                       ('cse_01OpenSession000003', 'Press job 5120', 'ana@platesample.example'),
                       ('cse_01ArchBackInList004', 'Core quote', 'bo@coresample.example'),
                       ('cse_01ArchPending000005', 'Label stock', 'mo@stocksample.example')):
    tp = os.path.join(PROJ, cse + '.jsonl')
    write(tp, person('Ask %s for a quote' % who, TX - 6000)
          + use(WR + 'gmail_create_draft', {'to': who, 'subject': name}, TX - 5000,
                json.dumps({'draft_id': 'r-' + cse[-2:], 'thread_id': 'thr' + cse[-6:], 'to': who, 'subject': name})))
    ARCH[cse] = {'tp': tp, 'name': name, 'who': who, 'tid': 'thr' + cse[-6:]}
CA, CW, CO, CB, CP = list(ARCH)


def arch_state(app_at=0, shown=()):
    json.dump({'sessions': {c: {'transcript': a['tp'], 'title': a['name']} for c, a in ARCH.items()},
               'waits': {'cww001': {'id': 'cww001', 'kind': 'at', 'at': TX + 86400, 'cse': CW, 'transcript': ARCH[CW]['tp'],
                                    'set_at': TX - 4000, 'title': 'Die order', 'why': 'Fri: ask again'}},
               'app_list': {'at': app_at, 'sessions': [{'id': c} for c in shown]}},
              open(os.path.join(KIT, 'state.json'), 'w'))


def archive(ids, at):
    json.dump({'at': at, 'rev': 'x', 'items': [{'cse': c, 'title': ARCH[c]['name']} for c in ids]},
              open(os.path.join(KIT, 'archived.json'), 'w'))


def reply(cse, mid, at):
    a = ARCH[cse]
    mail(mid, a['tid'], a['who'], 'Re: ' + a['name'], at, 'Here is the quote')


json.dump({ME: '1//rt'}, open(KEYS, 'w'))
wait._direct.clear()
fresh()
MAIL[:] = []
arch_state()
archive([], TX - 100)
del brought[:]
watch.check(wait, TX)  # all five in the person's list: each is watched from now
check('sessions in the person\'s list are watched', set(watch.peek()['sessions']) >= set(ARCH)
      and not any(watch.peek()['sessions'][c].get('archived') for c in ARCH))
# the person archives four of them; one of those has a wait, and one shows in the account's list read after that
W = watch.peek()
W['sessions'][CP]['pending'] = [{'id': 'm-p1', 'kind': 'mail', 'box': ME, 'from': 'Mo <mo@stocksample.example>',
                                 'subject': 'Re: Label stock', 'at': TX + 30, 'why': 'test'}]
watch.save(W)
archive([CA, CW, CB, CP], TX + 50)
arch_state(app_at=TX + 60, shown=[CO, CB])
for c, mid in ((CA, 'm-a1'), (CW, 'm-w1'), (CO, 'm-o1'), (CB, 'm-b1')):
    reply(c, mid, TX + 100)
logpos = os.path.getsize(os.environ['STTARK_KIT_LOG'])
watch.check(wait, TX + 301)
logged = open(os.environ['STTARK_KIT_LOG']).read()[logpos:]
W = watch.peek()
check('archived with no open wait: a reply in its thread does not bring it back',
      CA not in [c for c, _ in brought] and 'm-a1' not in json.dumps(W['sessions'][CA]))
check('archived with an open wait, not archived, and back in the account\'s list read after the Archived page: each '
      'comes back', sorted(c for c, _ in brought) == sorted([CW, CO, CB]))
check('the log says it in plain words, once for each: not watched, or not told of what came for it',
      'watch  %s "Ink quote" not watched: archived with no wait' % CA[:12] in logged
      and 'watch  %s "Label stock" not told of 1 new message: archived with no wait: Mo <mo@stocksample.example> '
          '"Re: Label stock"' % CP[:12] in logged
      and not W['sessions'][CP]['pending'] and '"Die order" not' not in logged and '"Core quote" not' not in logged)
reply(CA, 'm-a2', TX + 400)
del brought[:]
watch.check(wait, TX + 700)
logged = open(os.environ['STTARK_KIT_LOG']).read()[logpos:]
out = io.StringIO()
with contextlib.redirect_stdout(out):
    watch.listing()
check('while it stays archived: still nothing, logged once, and claude-wait --watching says why',
      brought == [] and logged.count('not watched: archived with no wait') == 1
      and 'Ink quote  %s\n    not watched: archived with no wait, since ' % CA in out.getvalue()
      and not any(q for q in g['queries'][-3:] if 'inksample' in q))
# the person brings it back to their list: a message from while it was archived does not count, a newer one does
archive([CW, CP], TX + 900)
reply(CA, 'm-a3', TX + 950)
del brought[:]
watch.check(wait, TX + 1001)
reply(CA, 'm-a4', TX + 1100)
watch.check(wait, TX + 1302)
check('back in the person\'s list: watched from then on, and only a newer message brings it back',
      [c for c, _ in brought] == [CA] and 'm-a4' in brought[0][1] and 'm-a3' not in brought[0][1]
      and 'm-a2' not in brought[0][1] and not watch.peek()['sessions'][CA].get('archived'))
print('%d failed' % fails if fails else 'all passed')
sys.exit(1 if fails else 0)

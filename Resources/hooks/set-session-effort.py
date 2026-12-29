#!/usr/bin/python3
"""Send an effort change to a Claude Code Remote Control session, the same
message the Claude app's effort picker sends. Signs in with the Claude Code
login saved in this Mac's Keychain.

It also makes and reaches a session on this Mac's Remote Control server, with the request shapes of the Claude
app's own sessions code (claude-builder and claude-send, builder.py): create(), say(), events() and archive(); and
unarchive(), for a session that the Claude app's quit archived (effort-hook.py keep()).

STTARK_SESSIONS_API (tests): the base URL of a stand-in for https://api.anthropic.com. All requests here go to
it, and no token is read from the Keychain.

usage: set-session-effort.py <cse_... session id> <low|medium|high|xhigh|max>
"""
import json, os, subprocess, sys, urllib.error, urllib.request, uuid

TEST_API = (os.environ.get('STTARK_SESSIONS_API') or '').rstrip('/')
BASE = TEST_API or 'https://api.anthropic.com'
API = BASE + '/v1/code/sessions/'


def token():
    if TEST_API:
        return 'test'
    raw = subprocess.run(['security', 'find-generic-password', '-s',
                          'Claude Code-credentials', '-w'],
                         capture_output=True, text=True, check=True).stdout
    return json.loads(raw)['claudeAiOauth']['accessToken']


def org():
    if TEST_API:
        return 'test'
    with open(os.path.expanduser('~/.claude.json')) as f:
        return json.load(f)['oauthAccount']['organizationUuid']


def headers():
    return {'Authorization': f'Bearer {token()}',
            'Content-Type': 'application/json',
            'anthropic-version': '2023-06-01',
            'anthropic-beta': 'ccr-byoc-2025-07-29',
            'x-organization-uuid': org()}


def send(session, level, request_id=None):
    body = {'session_id': session, 'events': [{'payload': {
        'type': 'control_request', 'request_id': request_id or str(uuid.uuid4()), 'uuid': str(uuid.uuid4()),
        'request': {'subtype': 'apply_flag_settings',
                    'settings': {'effortLevel': level}}}}]}
    r = urllib.request.Request(API + session + '/events', data=json.dumps(body).encode(),
                               method='POST', headers=headers())
    try:
        with urllib.request.urlopen(r, timeout=15) as resp:
            return resp.status, resp.read().decode()[:300]
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode()[:300]


def session(session):
    """The session as the server sees it: title, status, link."""
    r = urllib.request.Request(API + session, headers=headers())
    with urllib.request.urlopen(r, timeout=15) as resp:
        d = json.load(resp)
    return d.get('response_shape', d)


def rename(session, title):
    """Set the session's name in the Claude app. Takes the cse_ or session_ id."""
    sid = 'session_' + session.split('_', 1)[1]
    r = urllib.request.Request(BASE + '/v1/sessions/' + sid,
                               data=json.dumps({'title': title}).encode(),
                               method='PATCH', headers=headers())
    with urllib.request.urlopen(r, timeout=15) as resp:
        return resp.status


def call(method, url, body=None, timeout=20):
    """One request with the sessions headers and `anthropic-client-feature: ccr`, as the Claude app sends them:
    (HTTP status, the answer as JSON, or {'text': ...} when it is not JSON). An HTTP error is a status, not an
    exception; no answer at all raises."""
    h = dict(headers(), **{'anthropic-client-feature': 'ccr'})
    r = urllib.request.Request(url, data=None if body is None else json.dumps(body).encode(), method=method, headers=h)
    try:
        with urllib.request.urlopen(r, timeout=timeout) as resp:
            code, raw = resp.status, resp.read().decode('utf-8', 'replace')
    except urllib.error.HTTPError as e:
        code, raw = e.code, e.read().decode('utf-8', 'replace')
    try:
        return code, json.loads(raw) if raw.strip() else {}
    except ValueError:
        return code, {'text': raw[:300]}


def create(env, title, model=''):
    """A new session on the Remote Control server of environment `env` (an env_ id), with `title`:
    (status, its cse_ id or '', the answer). The server starts its Claude Code at the first message (say()), on `model`
    when it is given, as the Claude app sends the model picked there; else on the model of Claude Code's settings."""
    code, d = call('POST', BASE + '/v1/sessions', {'title': title, 'events': [], 'environment_id': env,
                                                   'session_context': dict({'sources': []}, **({'model': model} if model else {})),
                                                   'tags': []})
    sid = d.get('id') or '' if 200 <= code < 300 else ''
    return code, ('cse_' + sid.split('_', 1)[1] if sid.startswith('session_') else sid), d


def post(session, payloads):
    """Post events to the session in one request, in this order, as the Claude app does: (status, the answer)."""
    cse = 'cse_' + session.split('_', 1)[1]
    return call('POST', API + cse + '/events', {'events': [
        {'payload': dict({'uuid': str(uuid.uuid4()), 'session_id': cse}, **p)} for p in payloads]})


def say(session, text, after=()):
    """Post `text` to the session as a user message, as the Claude app does: (status, the message's uuid, the
    answer). A message sent in a turn joins that turn; one sent while it is idle starts a turn; one sent while a
    question card shows waits behind the card. `after`: events that go right after it in the same request (cards.py: the
    reply that closes the card, so the session's next step has the message too)."""
    mid = str(uuid.uuid4())
    code, d = post(session, [{'uuid': mid, 'type': 'user', 'parent_tool_use_id': None,
                              'message': {'role': 'user', 'content': text}}] + list(after))
    return code, mid, d


def events(session, n=50, timeout=20):
    """The session's last `n` events, newest first: [{created_at, payload}]."""
    cse = 'cse_' + session.split('_', 1)[1]
    code, d = call('GET', API + cse + '/events?limit=%d' % n, timeout=timeout)
    if not 200 <= code < 300:
        raise RuntimeError('events: HTTP %d %s' % (code, json.dumps(d)[:200]))
    return d.get('data') or []


def archive(session):
    """Archive the session: (status, the answer). 409 means it is archived already."""
    cse = 'cse_' + session.split('_', 1)[1]
    return call('POST', API + cse + '/archive', {})


def unarchive(session):
    """Put an archived session back in the person's list, as the Claude app's own Unarchive does: (status, the answer)."""
    cse = 'cse_' + session.split('_', 1)[1]
    return call('POST', API + cse + '/unarchive', {})


if __name__ == '__main__':
    status, text = send(sys.argv[1], sys.argv[2])
    print(status, text)
    sys.exit(0 if 200 <= status < 300 else 1)

#!/usr/bin/env python3
"""Developers only: the inventory and mail calls of the skill, against a LOCAL Sttark Inventory dev server.

The skill uses the Sttark Workrouter tools, which reach the live site. To test the skill without a write to the live
site, set INVENTORY_DEV_ENV to the .env of a local sttark-inventory checkout. Its APP_ORIGIN must be a localhost
address, and it must hold INVENTORY_SERVICE_TOKEN and DEV_FAKE_USER; GMAIL_FIXTURES_DIR stands in for the mailbox.
This script refuses any address that is not on this Mac.

    local_inventory.py search <words>              like inventory_search
    local_inventory.py get <item id>               like inventory_get
    local_inventory.py from-link <url>             like inventory_from_link
    local_inventory.py save '<json fields>'        like inventory_save for a new item (name, ..., space, spot, qty)
    local_inventory.py putback <item id> <n> [note]  like inventory_return: adds n to a part
    local_inventory.py origin                      the local address, for "Open it" links
    local_inventory.py mail-search <words>         like gmail_search, in the fixture mailbox (from:, subject:, words)
    local_inventory.py mail-read <message id>      like gmail_read_message
    local_inventory.py mail-attachment <message id> [attachment id]   writes the file and prints its path

Every answer is JSON on stdout.
"""
import json
import os
import re
import sys
import tempfile
import urllib.error
import urllib.parse
import urllib.request


def env():
    path = os.environ.get('INVENTORY_DEV_ENV')
    if not path or not os.path.isfile(path):
        sys.exit('INVENTORY_DEV_ENV is not set to the .env of a local sttark-inventory checkout.')
    out = {}
    for line in open(path, encoding='utf-8'):
        m = re.match(r'\s*(?:export\s+)?([A-Z_][A-Z0-9_]*)=(.*)$', line)
        if m:
            out[m.group(1)] = m.group(2).strip().strip('"').strip("'")
    origin = (out.get('APP_ORIGIN') or 'http://localhost:4330').rstrip('/')
    host = urllib.parse.urlparse(origin).hostname
    if host not in ('localhost', '127.0.0.1', '::1'):
        sys.exit('APP_ORIGIN is %s, not an address on this Mac: this script never calls the live site.' % origin)
    if not out.get('INVENTORY_SERVICE_TOKEN') or not out.get('DEV_FAKE_USER'):
        sys.exit('The .env needs INVENTORY_SERVICE_TOKEN and DEV_FAKE_USER.')
    return origin, out


def call(method, path, body=None):
    origin, e = env()
    req = urllib.request.Request(origin + path, method=method,
                                 data=json.dumps(body).encode() if body is not None else None)
    req.add_header('Authorization', 'Bearer ' + e['INVENTORY_SERVICE_TOKEN'])
    req.add_header('X-Acting-User', e['DEV_FAKE_USER'])
    req.add_header('Accept', 'application/json')
    if body is not None:
        req.add_header('Content-Type', 'application/json')
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            return json.loads(r.read() or b'{}')
    except urllib.error.HTTPError as err:
        try:
            return {'status': err.code, **json.loads(err.read() or b'{}')}
        except ValueError:
            return {'status': err.code, 'error': err.reason}


def mail_dir():
    d = env()[1].get('GMAIL_FIXTURES_DIR')
    if not d or not os.path.isdir(os.path.join(d, 'messages')):
        sys.exit('GMAIL_FIXTURES_DIR in the .env is not a fixture mailbox (a folder with messages/).')
    return d


def messages():
    d = os.path.join(mail_dir(), 'messages')
    for f in sorted(os.listdir(d)):
        if f.endswith('.json'):
            with open(os.path.join(d, f), encoding='utf-8') as fh:
                yield json.load(fh)


def mail_search(words):
    """from:x, subject:x and plain words, all of them, case-insensitive."""
    terms = re.findall(r'(\w+:)?("[^"]*"|\S+)', words)
    out = []
    for m in messages():
        hay = {'from:': m.get('from', ''), 'subject:': m.get('subject', ''), 'to:': m.get('to', '')}
        every = ' '.join([m.get('from', ''), m.get('subject', ''), m.get('snippet', ''), m.get('text', '')]
                         + [a.get('filename', '') for a in m.get('attachments', [])])
        ok = True
        for op, val in terms:
            val = val.strip('"').lower()
            if op in hay:
                ok = val in hay[op].lower()
            elif op in ('', None):
                ok = val in every.lower()
            else:
                continue            # other Gmail operators are not in the fixtures: ignored
            if not ok:
                break
        if ok:
            out.append({k: m.get(k) for k in ('id', 'from', 'subject', 'date', 'snippet')}
                       | {'attachments': [a.get('filename') for a in m.get('attachments', [])]})
    return {'messages': out}


def main(argv):
    if len(argv) < 2:
        print(__doc__.strip(), file=sys.stderr)
        return 2
    cmd, args = argv[1], argv[2:]
    if cmd == 'origin':
        out = {'origin': env()[0]}
    elif cmd == 'search':
        out = call('GET', '/api/search?' + urllib.parse.urlencode({'q': ' '.join(args), 'limit': 40}))
    elif cmd == 'get':
        out = call('GET', '/api/items/%d' % int(args[0]))
    elif cmd == 'from-link':
        out = call('POST', '/api/from-link', {'url': args[0]})
    elif cmd == 'save':
        out = call('POST', '/api/items', json.loads(args[0]))
    elif cmd == 'putback':
        out = call('POST', '/api/items/%d/putback' % int(args[0]),
                   {'qty': int(args[1]), 'note': ' '.join(args[2:])})
    elif cmd == 'mail-search':
        out = mail_search(' '.join(args))
    elif cmd == 'mail-read':
        m = next((m for m in messages() if m.get('id') == args[0]), None)
        out = m if m else {'error': 'no message %s' % args[0]}
    elif cmd == 'mail-attachment':
        m = next((m for m in messages() if m.get('id') == args[0]), None)
        atts = (m or {}).get('attachments', [])
        a = next((a for a in atts if len(args) < 2 or args[1] in (a.get('id'), a.get('filename'))), None)
        if not a:
            out = {'error': 'no such attachment', 'attachments': atts}
        else:
            src = os.path.join(mail_dir(), 'attachments', args[0], a['id'])
            dst = os.path.join(tempfile.mkdtemp(prefix='inventory-add-'), os.path.basename(a.get('filename') or a['id']))
            with open(src, 'rb') as i, open(dst, 'wb') as o:
                o.write(i.read())
            out = {'path': dst, 'filename': a.get('filename'), 'mimeType': a.get('mimeType')}
    else:
        print(__doc__.strip(), file=sys.stderr)
        return 2
    print(json.dumps(out, ensure_ascii=False))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))

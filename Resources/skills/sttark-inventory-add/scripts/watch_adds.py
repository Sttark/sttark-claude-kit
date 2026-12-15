#!/usr/bin/env python3
"""Watch the Sttark Inventory for the items that a person adds in the app after an "Open it" link.

Run it with the Monitor tool right after you give the links. Each line it prints is one event for the session:

    ADDED <key> <item id> <name> | <place> | count <n> | <item link>
        the person added a new item, or added to the count of an existing item, in the app (on a phone or a
        computer). Tell them, and mark the item done.
    SAVED <key> <item id>
        the item was saved through a tool (a "Save it" in a chat). The session knows this already; nothing to say.
    DONE      every item is added or saved; the watch stops.
    STOPPED <minutes> still open: <keys>      the time is up; the watch stops.
    ERROR <text>      a read failed (printed once for each new text; the watch goes on).

    watch_adds.py --items '<json>' [--since <ISO time>] [--minutes 30] [--every 20] [--once]

--items is a JSON list, one object for each proposed item:
    {"key": "1", "part_number": "...", "link": "...", "name": "..."}   a new item: matched by part number, link or name
    {"key": "2", "item_id": 247}                                       an existing item: a count that goes up
--since is the time the links were given (default: now). Only changes made at or after it count.
--once reads one time, prints what is added already, and stops: use it before a "Save it", so that an item that
the person added in the app is never saved again.

Only the changes of the person who is signed in count. It reads inventory.sttark.com with the person's sign-in,
through the Chrome tab that `claude-window` gives it (its own tab, not the session's). When INVENTORY_DEV_ENV is set,
it reads the local test Inventory of local_inventory.py instead.
"""
import argparse
import json
import os
import re
import subprocess
import sys
import time
import urllib.parse
from datetime import datetime, timezone

LIVE = 'https://inventory.sttark.com'
HERE = os.path.dirname(os.path.abspath(__file__))


def iso(t):
    return t.astimezone(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


class Local:
    """The local test Inventory, with the service token of local_inventory.py."""

    def __init__(self):
        sys.dont_write_bytecode = True  # no __pycache__ in the skill folder
        sys.path.insert(0, HERE)
        import local_inventory  # noqa: E402
        self.li = local_inventory
        self.origin, e = local_inventory.env()
        self.me = e['DEV_FAKE_USER']

    def get(self, path):
        return self.li.call('GET', path)

    def close(self):
        pass


class Live:
    """inventory.sttark.com, read in a Chrome tab of its own with the person's sign-in."""

    def __init__(self):
        self.origin = LIVE
        self.env = dict(os.environ, CLAUDE_WINDOW_AGENT='inventory-watch-%d' % os.getpid())
        self.cw('go', LIVE + '/')
        url = self.cw('url').strip()
        if 'inventory.sttark.com' not in url or '/login' in url or 'accounts.google' in url:
            raise RuntimeError('the Inventory did not open (it shows %s); sign in at %s' % (url, LIVE))
        self.me = self.js("(document.querySelector('.who')||{}).textContent||''").strip()
        if '@' not in self.me:
            raise RuntimeError('nobody is signed in to %s in Chrome' % LIVE)

    def cw(self, *a):
        r = subprocess.run(['claude-window', *a], env=self.env, capture_output=True, text=True, timeout=90)
        if r.returncode:
            raise RuntimeError((r.stderr or r.stdout).strip() or 'claude-window %s failed' % a[0])
        return r.stdout

    def js(self, code):
        return self.cw('js', code).strip()

    def get(self, path):
        code = ("(function(){var x=new XMLHttpRequest();x.open('GET',%s,false);x.send();"
                "return x.status==200?x.responseText:'HTTP '+x.status})()") % json.dumps(path)
        out = self.js(code)
        if not out.startswith('{'):
            raise RuntimeError('%s gave %s' % (path, out[:120]))
        return json.loads(out)

    def close(self):
        try:
            self.cw('done')
        except Exception:  # noqa: BLE001
            pass


def norm(s):
    return re.sub(r'[\s_-]+', '', (s or '').lower())


def norm_link(s):
    s = (s or '').strip().lower()
    s = re.sub(r'^https?://(www\.)?', '', s)
    return s.split('?')[0].split('#')[0].rstrip('/')


def same_name(s):
    return (s or '').strip().lower()


def match_new(want, fields):
    for k, f in (('part_number', norm), ('link', norm_link), ('name', same_name)):
        if want.get(k) and f(want[k]) and f(want[k]) == f(fields.get(k)):
            return True
    return False


def hit_of(e, want, base):
    """The item id when event e is the add that want waits for."""
    if want.get('item_id'):
        if e.get('item_id') != int(want['item_id']):
            return None
        up = (e.get('qty_change') or 0) > 0
        b = base.get(want['key'])
        if e.get('kind') in ('edited', 'counted') and e.get('qty_after') is not None and b is not None:
            up = up or e['qty_after'] > b
        return e['item_id'] if up else None
    if e.get('kind') == 'created' and match_new(want, (e.get('detail') or {}).get('fields') or {}):
        return e['item_id']
    return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--items', required=True)
    ap.add_argument('--since')
    ap.add_argument('--minutes', type=float, default=30)
    ap.add_argument('--every', type=float, default=20)
    ap.add_argument('--once', action='store_true')
    a = ap.parse_args()
    items = json.loads(a.items)
    since = a.since or iso(datetime.now(timezone.utc))
    until = time.time() + a.minutes * 60
    errors = set()

    def say(s):
        print(s, flush=True)

    try:
        inv = Local() if os.environ.get('INVENTORY_DEV_ENV') else Live()
    except Exception as e:  # noqa: BLE001
        say('ERROR %s' % e)
        sys.exit(1)

    try:
        base = {it['key']: inv.get('/api/items/%d' % int(it['item_id']))['item'].get('qty')
                for it in items if it.get('item_id')}
        left = {it['key']: it for it in items}
        while left:
            try:
                q = urllib.parse.urlencode({'since': since, 'actor': inv.me, 'limit': 500})
                events = inv.get('/api/history?' + q)['events']
            except Exception as e:  # noqa: BLE001
                if str(e) not in errors:
                    errors.add(str(e))
                    say('ERROR %s' % e)
                events = []
            for e in sorted(events, key=lambda x: x['id']):
                for key, want in list(left.items()):
                    hit = hit_of(e, want, base)
                    if not hit:
                        continue
                    del left[key]
                    if e.get('via') == 'web':
                        d = inv.get('/api/items/%d' % hit)
                        say('ADDED %s %d %s | %s | count %s | %s/items/%d' % (
                            key, hit, d['item']['name'], d.get('place') or 'no place', d['item'].get('qty'),
                            inv.origin, hit))
                    else:
                        say('SAVED %s %d' % (key, hit))
                    break
            if not left:
                if not a.once:
                    say('DONE')
                break
            if a.once:
                break
            if time.time() >= until:
                say('STOPPED %g still open: %s' % (a.minutes, ' '.join(left)))
                break
            time.sleep(a.every)
    finally:
        inv.close()


if __name__ == '__main__':
    main()

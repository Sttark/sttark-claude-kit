#!/usr/bin/env python3
"""Read the person's own Amazon or McMaster-Carr order history in this session's Claude window.

    order_lookup.py amazon <words>     https://www.amazon.com/your-orders/search?search=<words>
    order_lookup.py mcmaster           https://www.mcmaster.com/order-history/

Prints one JSON object: {site, url, signed_in, text, links: [{text, href}]}, or {site, error}. The text of an Amazon
page starts at its "Your Orders" heading. links are the product links on the page. The page opens with claude-window
in the person's own signed-in Chrome, and the tab is given back at the end. Exit status 0 when the page was read
(signed in or not), 1 on an error.

Only these two order pages are opened. A page that is not signed in gives signed_in false and no text: ask the person
to sign in to that site in Chrome, or look for the receipt in their mail.
"""
import json
import re
import subprocess
import sys
import time
import urllib.parse

SETTLE = 1.0          # seconds between two reads of a page that is still changing
LOAD_LIMIT = 20       # seconds a page may keep changing before it is read as it is
RELOOK = 4            # McMaster-Carr: looks again, 2 s apart, at a page that says "Log in"
TEXT_CHARS = 40000

SITES = {'amazon': 'www.amazon.com', 'mcmaster': 'www.mcmaster.com'}

# The address the page ended at (a sign-in redirect), a sign-in form or a "Log in" control that shows, and the links.
PROBE = r"""(function (sel) {
  function t(a) { return (a.innerText || a.getAttribute('aria-label') || a.title || '').replace(/\s+/g, ' ').trim().slice(0, 300) }
  // only a control that shows: McMaster-Carr keeps a hidden "Log in" in the page for a signed-in person, and the
  // innerText of a hidden element is its text all the same
  function shows(e) { return e.getClientRects().length > 0 && getComputedStyle(e).visibility !== 'hidden' }
  var links = Array.prototype.slice.call(document.querySelectorAll(sel)).slice(0, 600).map(function (a) { return {text: t(a), href: a.href} })
  var login = Array.prototype.some.call(document.querySelectorAll('a, button'), function (e) { return /^log ?in$/i.test(t(e)) && shows(e) })
  var signin = !!document.querySelector('form[name="signIn"], form#ap_signin_form, input#ap_email')
  return JSON.stringify({href: location.href, signin: signin, login: login, links: links})
})(%s)"""
AMAZON_LINKS = 'a[href*="/dp/"], a[href*="/gp/product/"]'
MCMASTER_LINKS = 'a[href]'
MCMASTER_PRODUCT = re.compile(r'^https://www\.mcmaster\.com/(?:[0-9][0-9A-Za-z-]*|products/[^?#]+)/?(?:[?#].*)?$')


class WindowError(Exception):
    pass


def window(*args):
    try:
        r = subprocess.run(['claude-window'] + list(args), capture_output=True, text=True, timeout=120)
    except (OSError, subprocess.TimeoutExpired) as e:
        raise WindowError('claude-window did not run: %s' % e)
    if r.returncode:
        raise WindowError(((r.stderr or r.stdout).strip() or 'claude-window failed')[-300:])
    return r.stdout.rstrip('\n')


def read_page(links_selector):
    """The page's text once it stops changing (or after 20 s), and the probe's answer."""
    deadline = time.monotonic() + LOAD_LIMIT
    text = prev = None
    while True:
        text = window('text', str(TEXT_CHARS))
        if text and text == prev:
            break
        prev = text
        if time.monotonic() >= deadline:
            break
        time.sleep(SETTLE)
    try:
        probe = json.loads(window('js', PROBE % json.dumps(links_selector)))
        if isinstance(probe, str):
            probe = json.loads(probe)
        assert isinstance(probe, dict)
    except (ValueError, AssertionError):
        raise WindowError('the page did not answer the check for sign-in and links')
    return text or '', probe


def signed_in(site, text, probe, href):
    if site == 'amazon':
        return '/ap/signin' not in href and not probe.get('signin')
    return not probe.get('login') and not re.search(r'^[ \t]*log ?in[ \t]*$', text, re.I | re.M)


def lookup(site, words):
    url = ('https://www.amazon.com/your-orders/search?search=' + urllib.parse.quote(words)) if site == 'amazon' \
        else 'https://www.mcmaster.com/order-history/'
    sel = AMAZON_LINKS if site == 'amazon' else MCMASTER_LINKS
    try:
        for _ in (1, 2):
            window('go', url)
            text, probe = read_page(sel)
            href = probe.get('href') if isinstance(probe.get('href'), str) else url
            if urllib.parse.urlparse(href).hostname == SITES[site]:
                break       # else the tab was replaced while it loaded: open it once more
        ok = signed_in(site, text, probe, href)
        # McMaster-Carr shows "Log in" for a moment before it shows a signed-in person's account.
        for _ in range(RELOOK if site == 'mcmaster' else 0):
            if ok:
                break
            time.sleep(2 * SETTLE)
            text, probe = read_page(sel)
            href = probe.get('href') if isinstance(probe.get('href'), str) else url
            ok = signed_in(site, text, probe, href)
    finally:
        try:
            window('done')
        except WindowError:
            pass
    if urllib.parse.urlparse(href).hostname != SITES[site]:
        raise WindowError('Chrome did not open the order page (it showed %s)' % href[:100])
    if not ok:
        return {'site': site, 'url': href, 'signed_in': False, 'text': '', 'links': []}
    if site == 'amazon':
        m = re.search(r'^Your Orders[ \t]*$', text, re.M) or re.search(r'Your Orders', text)
        text = text[m.start():] if m else text
        keep = lambda h: h.startswith('https://www.amazon.com/') and ('/dp/' in h or '/gp/product/' in h)
    else:
        keep = MCMASTER_PRODUCT.match
    seen = {}
    for l in probe.get('links') or []:
        h, t = (l or {}).get('href'), ((l or {}).get('text') or '').strip()
        if isinstance(h, str) and keep(h) and (h not in seen or (t and not seen[h])):
            seen[h] = t
    return {'site': site, 'url': href, 'signed_in': True, 'text': text,
            'links': [{'text': t, 'href': h} for h, t in seen.items()][:100]}


def main(argv):
    if len(argv) < 2 or argv[1] not in SITES or (argv[1] == 'amazon' and len(argv) < 3):
        print(__doc__.strip(), file=sys.stderr)
        return 2
    site = argv[1]
    try:
        out = lookup(site, ' '.join(argv[2:]))
    except WindowError as e:
        print(json.dumps({'site': site, 'error': str(e)}))
        return 1
    print(json.dumps(out, ensure_ascii=False))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))

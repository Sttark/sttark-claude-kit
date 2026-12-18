#!/usr/bin/env python3
"""Get an item's product photo from a page that inventory_from_link cannot read (DigiKey, McMaster-Carr, a maker's
page), and put it in the Inventory's photo store.

    product_photo.py <product link> --put <upload_url>
    product_photo.py mcmaster <McMaster-Carr number> --put <upload_url>
    product_photo.py digikey <DigiKey number or maker part number> --put <upload_url>

<upload_url> comes from inventory_photo with no item_id. The page opens in the person's own Chrome with
claude-window (sites that block the Inventory server show it there), and the tab is given back at the end. The photo
is the page's main product picture: its og:image, or else its largest picture. Logos, icons and McMaster-Carr's
CAD drawings are left out.

Prints one JSON object: {"photo": "<photo_name for inventory_save or the photo= field>", "image": "<picture url>"},
or {"error": "<why there is no photo>"}. Exit status 0 with a photo, 1 without.
"""
import json
import os
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request

UA = 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/140 Safari/537.36'

# The page's main picture: og:image unless it is a logo, then the largest picture on the page that is not a logo,
# an icon, an svg or a CAD drawing. Answers the candidate addresses, best first.
PICK = r"""(function () {
  function bad(u) { return !u || /logo|icon|sprite|\.svg(\?|$)|\/CAD2?\/|placeholder|blank\.gif/i.test(u) }
  var out = [];
  var o = document.querySelector('meta[property="og:image"], meta[name="og:image"], meta[name="twitter:image"]');
  if (o && o.content && !bad(o.content)) out.push(new URL(o.content, location.href).href);
  var hi = document.querySelector('#landingImage[data-old-hires]');
  if (hi && hi.getAttribute('data-old-hires')) out.push(hi.getAttribute('data-old-hires'));
  [].slice.call(document.images)
    .filter(function (i) { return i.naturalWidth >= 150 && i.naturalHeight >= 150 && !bad(i.currentSrc || i.src) })
    .sort(function (a, b) { return b.naturalWidth * b.naturalHeight - a.naturalWidth * a.naturalHeight })
    .forEach(function (i) { out.push(i.currentSrc || i.src) });
  return JSON.stringify({href: location.href, title: document.title, images: out.slice(0, 5)});
})()"""


def window(*args):
    r = subprocess.run(['claude-window'] + list(args), capture_output=True, text=True, timeout=120)
    if r.returncode:
        raise RuntimeError(((r.stderr or r.stdout).strip() or 'claude-window failed')[-300:])
    return r.stdout.rstrip('\n')


def page_url(rest):
    if rest[0] == 'mcmaster':
        return 'https://www.mcmaster.com/%s/' % urllib.parse.quote(rest[1])
    if rest[0] == 'digikey':
        return 'https://www.digikey.com/en/products/result?keywords=' + urllib.parse.quote(rest[1])
    return rest[0]


def candidates(url):
    try:
        window('go', url)
        found = {}
        for _ in range(8):          # the page can still be loading its pictures
            time.sleep(1.5)
            v = window('js', PICK)
            found = json.loads(json.loads(v) if v.startswith('"') else v)
            if found.get('images'):
                break
        return found
    finally:
        try:
            window('done')
        except Exception:  # noqa: BLE001
            pass


def download(src, folder):
    req = urllib.request.Request(src, headers={'User-Agent': UA, 'Accept': 'image/*'})
    with urllib.request.urlopen(req, timeout=30) as r:
        kind = r.headers.get('Content-Type', '')
        data = r.read(20 * 1024 * 1024 + 1)
    if not kind.startswith('image/') or len(data) < 2000:
        raise RuntimeError('not a photo (%s, %d bytes)' % (kind or 'no type', len(data)))
    path = os.path.join(folder, 'photo')
    with open(path, 'wb') as f:
        f.write(data)
    return path


def put(path, upload_url):
    with open(path, 'rb') as f:
        req = urllib.request.Request(upload_url, data=f.read(), method='PUT',
                                     headers={'Content-Type': 'application/octet-stream'})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read().decode())['photo']


def main(argv):
    if '--put' not in argv or argv.index('--put') + 1 >= len(argv):
        print(__doc__.strip(), file=sys.stderr)
        return 2
    i = argv.index('--put')
    upload_url, rest = argv[i + 1], argv[1:i]
    if not rest or (rest[0] in ('mcmaster', 'digikey') and len(rest) < 2):
        print(__doc__.strip(), file=sys.stderr)
        return 2
    try:
        found = candidates(page_url(rest))
    except Exception as e:  # noqa: BLE001
        print(json.dumps({'error': 'the page did not open in Chrome: %s' % e}))
        return 1
    images = found.get('images') or []
    if not images:
        page = (found.get('title') or found.get('href') or 'the page')[:120]
        print(json.dumps({'error': '%s shows no product photo' % page}))
        return 1
    why = ''
    with tempfile.TemporaryDirectory() as folder:
        for src in images:
            try:
                path = download(src, folder)
            except Exception as e:  # noqa: BLE001
                why = 'the picture did not download (%s)' % e
                continue
            try:
                print(json.dumps({'photo': put(path, upload_url), 'image': src}))
                return 0
            except urllib.error.HTTPError as e:
                why = 'the Inventory did not take it (HTTP %d)' % e.code
                if e.code != 422:
                    break   # the upload link is spent or wrong: another picture does not help
            except Exception as e:  # noqa: BLE001
                why = 'the Inventory did not answer (%s)' % e
                break
    print(json.dumps({'error': 'no photo was saved: %s' % why}))
    return 1


if __name__ == '__main__':
    sys.exit(main(sys.argv))

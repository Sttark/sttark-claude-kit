#!/usr/bin/env python3
"""Parse an Alibaba messenger chat export (saved HTML / copied page source)
into a clean chronological transcript.

Usage:
    python3 parse_alibaba_chat.py <file.html> [--json]

Output: one line per message, oldest first:
    [idx] timestamp | SIDE | name | text [attachments]

Requires: beautifulsoup4 (macOS python3: python3 -m pip install --user beautifulsoup4)

Notes on Alibaba markup (stable as of 2026-07):
  - Each message: div.message-item-wrapper
  - Direction: class contains 'item-left' (supplier) or 'item-right' (us);
    neither means a system/order/tax card
  - Sender + time: p.item-base-info > span.name, last span = timestamp
  - Text: div.session-rich-content; data-original attr holds pre-translation
    text or card/file URLs
  - Order cards carry workspace.alibaba.com/card?type=9 links; the order ID
    and terms in these cards are CONTRACT data, extract them
"""
import sys
import json
import re

try:
    from bs4 import BeautifulSoup
except ImportError:
    sys.exit("Needs BeautifulSoup: python3 -m pip install --user beautifulsoup4")


def parse(path):
    with open(path, "r", encoding="utf-8", errors="replace") as f:
        soup = BeautifulSoup(f.read(), "html.parser")

    msgs = []
    for it in soup.select("div.message-item-wrapper"):
        base = it.select_one("p.item-base-info")
        name, time = "", "?"
        if base:
            spans = base.find_all("span")
            if spans:
                first = spans[0]
                if first.get("class") and "name" in first.get("class"):
                    name = first.get_text(strip=True)
                time = spans[-1].get_text(strip=True)

        cls = " ".join(it.get("class", []))
        if "item-left" in cls:
            side = "SUPPLIER"
        elif "item-right" in cls:
            side = "US"
        else:
            side = "CARD/SYS"

        content_el = it.select_one("div.session-rich-content")
        text = content_el.get_text(" ", strip=True) if content_el else ""

        orig = it.get("data-original", "") or ""
        attachments = []
        if content_el:
            for img in content_el.select("img"):
                attachments.append(("image", img.get("src", "")[:120]))
        # file cards
        for fc in it.select(".inquiry-file-item, [data-exp='card-file']"):
            fname = fc.get_text(" ", strip=True)[:80]
            attachments.append(("file", fname))
        # order / system card links
        m = re.search(r"https://workspace\.alibaba\.com/card\?[^\s\"']+", orig)
        if m:
            url = m.group(0)
            oid = re.search(r"orderId=(\d+)", url)
            attachments.append(("card", f"orderId={oid.group(1)}" if oid else url[:100]))

        if not text and not attachments:
            continue
        msgs.append({
            "time": time, "side": side, "name": name,
            "text": text, "original": orig if orig[:40] != text[:40] else "",
            "attachments": attachments,
        })

    msgs.reverse()  # Alibaba exports newest-first
    return msgs


def main():
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    msgs = parse(sys.argv[1])
    if "--json" in sys.argv:
        print(json.dumps(msgs, ensure_ascii=False, indent=1))
        return
    for i, m in enumerate(msgs):
        att = " ".join(f"[{k}:{v}]" for k, v in m["attachments"])
        line = f"[{i:03d}] {m['time']} | {m['side']:8s} | {m['name']}: {m['text']}"
        if m["original"]:
            line += f"  <<orig: {m['original'][:150]}>>"
        if att:
            line += "  " + att
        print(line)


if __name__ == "__main__":
    main()

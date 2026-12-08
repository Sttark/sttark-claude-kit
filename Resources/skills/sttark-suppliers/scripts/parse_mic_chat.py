#!/usr/bin/env python3
"""Parse a Made-in-China TradeMessenger chat export (saved HTML / page source)
into a clean chronological transcript.

Usage:
    python3 parse_mic_chat.py <file.html> [--json]

Output: one line per message, oldest first:
    [idx] timestamp | SIDE | name | text [attachments]

Requires: beautifulsoup4 (macOS python3: python3 -m pip install --user beautifulsoup4)

Notes on MIC markup (stable as of 2026-07):
  - Each message: div.msg-box containing div.chatTime and a chat-info block
  - Direction: div.mine-chatInfo = us; any other *-chatInfo = supplier
  - Sender: div.fromUserName
  - Text: div.chat-content (inquiry cards duplicate content in .is-hidden
    blocks; strip those before extracting)
  - MIC already displays messages oldest-first (no reversal needed)
  - Payment links look like membercenter.made-in-china.com/newtrade/payment/...
    and are bound to ONE buyer account; flag them in output
"""
import sys
import json
import re

try:
    from bs4 import BeautifulSoup
except ImportError:
    sys.exit("Needs BeautifulSoup: python3 -m pip install --user beautifulsoup4")

PAY_RE = re.compile(r"https://membercenter\.made-in-china\.com/newtrade/payment/[^\s\"'<]+")


def parse(path):
    with open(path, "r", encoding="utf-8", errors="replace") as f:
        soup = BeautifulSoup(f.read(), "html.parser")

    msgs = []
    for box in soup.select("div.msg-box"):
        t = box.select_one("div.chatTime")
        time = t.get_text(strip=True) if t else "?"
        side = "US" if box.select_one("div.mine-chatInfo") else "SUPPLIER"
        name_el = box.select_one("div.fromUserName")
        name = name_el.get_text(strip=True) if name_el else ""

        parts, attachments = [], []
        for c in box.select("div.chat-content"):
            for hidden in c.select(".is-hidden"):
                hidden.decompose()
            for img in c.select("img"):
                attachments.append(("image", (img.get("src") or "")[:120]))
            txt = c.get_text(" ", strip=True)
            if txt:
                parts.append(txt)
        text = " | ".join(parts)

        for m in PAY_RE.finditer(str(box)):
            attachments.append(("PAYMENT_LINK", m.group(0)))

        if not text and not attachments:
            continue
        msgs.append({"time": time, "side": side, "name": name,
                     "text": text, "attachments": attachments})

    return msgs  # MIC is already chronological


def main():
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    msgs = parse(sys.argv[1])
    if "--json" in sys.argv:
        print(json.dumps(msgs, ensure_ascii=False, indent=1))
        return
    for i, m in enumerate(msgs):
        att = " ".join(f"[{k}:{v}]" for k, v in m["attachments"])
        print(f"[{i:03d}] {m['time']} | {m['side']:8s} | {m['name']}: {m['text']}"
              + ("  " + att if att else ""))


if __name__ == "__main__":
    main()

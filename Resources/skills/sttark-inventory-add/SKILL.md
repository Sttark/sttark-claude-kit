---
name: sttark-inventory-add
description: Sttark rules for adding things to the shop inventory (spare parts, tools and shop supplies at inventory.sttark.com) from what the person bought. Load before you add, inventory or put away items for the person ("add the 608-2RS bearings I bought off Amazon", "inventory the EK1100 modules from this receipt", "put the McMaster order in inventory"), or when they give an order, an invoice, a receipt PDF or a product link to add. It finds the order in their Amazon or McMaster-Carr history or their mail, proposes every field and a home, and saves only after they say so.
---
<!-- sttark-claude-kit-skill: Sttark Claude Kit installs this file and replaces it at each update. Change it in Sttark/sttark-claude-kit, Resources/skills. -->

# Add to the Sttark inventory

The person tells you what they bought. You find the order, fill in every field of each item, propose a home, and show it. Nothing is saved until the person says "Save it" or adds it in the app. The tools are the Sttark Workrouter tools (`inventory_*`, `gmail_*`), `claude-window`, and this skill's three scripts: `scripts/order_lookup.py` reads an order history, `scripts/watch_adds.py` sees an add that the person makes in the app, and `scripts/local_inventory.py` is only for a test on a local Inventory (see the last section).

## 1. Find what was bought

Use the source the person names. When they name none, try the inbox.

- **Amazon:** `python3 <this skill>/scripts/order_lookup.py amazon <words>` (a part number or one word, such as `608-2RS` or `bearing`). It reads the person's own order search in their signed-in Chrome and prints JSON: the order text from "Your Orders" on, and the product links.
- **McMaster-Carr:** `python3 <this skill>/scripts/order_lookup.py mcmaster`. It reads the order history. McMaster-Carr also sends each invoice as a PDF from `invoice.reply@mcmaster.com`: `gmail_search` with `from:invoice.reply@mcmaster.com`, then `gmail_get_attachment` reads the PDF.
- **Other vendors:** `gmail_search` by the vendor, for example `from:airtacs.com` (AirTAC), or `JLCMC`. Read a mail with `gmail_read_message`, and a PDF in it with `gmail_get_attachment`.
- **A PDF or a photo the person gives:** read it with the Read tool.
- **A product link:** `inventory_from_link` with that link.

When `signed_in` is false, tell the person to sign in to that site in Chrome, or look for the receipt in their mail. When the item is not in the history, say so plainly ("I don't see the 608-2RS bearings in your Amazon orders") and ask where to look next. Never make up an order.

## 2. Get the count right

- A count is single pieces, never packs. Two 10-packs are 20 bearings.
- When it is not clear if a number means pieces or packs ("2X" with a 10-pack), ask in one short question with the two answers: "2 bearings, or 2 packs of 10 = 20 bearings?". Do not guess.
- Ask one question at a time, and only when you must.

## 3. Fill in each item

For each item, in this order:

1. **Already in the inventory?** `inventory_search` with the part number, then with the main words of the name. The same maker and part number, or clearly the same thing, is the same item: then you add to its count, not a new item.
2. **The product page:** `inventory_from_link` with the item's product link (an Amazon `/dp/` link from the order page, or the maker's page). It gives a `photo_name`, the maker, the part number and a guess for the other fields. McMaster-Carr pages cannot be read: use the invoice's words, and the McMaster-Carr number as the part number with maker McMaster-Carr.
3. **The fields:** name (short and specific, with the key size: look at how similar items are named in the search results), description (what it is, what it is for, its sizes, the other names a technician searches for; no store words), category (one that similar items use), kind (`part` is counted; `supply` is in stock or out, no count; `tool` is checked out to people), how many, maker, part number, link, and notes with where it came from ("Amazon order 112-..., Dec 9"). Reorder at stays empty unless the person says it. Never invent a maker or a part number, and never use a store code (an Amazon ASIN, a UPC) as a part number.
4. **The home:** `inventory_search` (or `inventory_ask`) for items of the same family, for example `bearing`. Where most of them are (their `space` and `spot`) is the home to propose. Use only a space and spot that a result showed. When no family is clear, you are not sure of the home: the Home row says so (part 4).

## 4. Show it, and let the person approve it in chat or in the app

The reply is only these three parts, in this order:

1. One table for each item, with every field that has a value. Leave out empty fields, in the table and in the link. The Home row holds the place, and "(not sure)" after it when you are not sure. For an item already in the inventory, the table has only its name, its count now and after the save ("6 now, 26 after"), and its home.
2. Under each table, its **Open it** link.
3. Once, as the last line: "Say **Save it** here, or open the link and press Add it in the app; I see an add in the app by myself."

Write nothing else: no line before the table (such as "not saved yet" or "this is a new item"), no reason for the home, no list of sources, and no summary, status line or question after the last line. This holds over a general rule to end with where things stand. When you have no home to propose, the Home row says "Not sure: tell me the bin". Give a reason or a source only when the person asks.

- **Open it link, new item:** `https://inventory.sttark.com/items/new?` with every field, each value URL-encoded: `name`, `description`, `category`, `kind`, `qty`, `min_qty`, `maker`, `part_number`, `link`, `notes`, `machines`, `space`, `spot`, `photo`. `space` is the space name and `spot` is the code on the label (`Shop Floor 2` and `G3`), the same as for `inventory_save`. The person checks the page and presses Add it there.
- **Open it link, item already in the inventory:** `https://inventory.sttark.com/items/<id>`, where they add the count.

The person approves each item in one of two ways. Both must work, for each item on its own.

**A. Save it in chat.** First run `python3 <this skill>/scripts/watch_adds.py --once --since <link time> --items '<json>'` for the items to save. For each `ADDED` line, say that the item is already added in the app, with its link, and do not save it. Save only the others:

- a new item: `inventory_save` with every field, `space` + `spot`, `link` and `photo_name`.
- more of an item that is there: `inventory_return` with its `item_id`, the count and a note such as "Amazon order 112-..., Dec 9".

Then confirm in one line for each item, and nothing else: "Saved: [<name>](https://inventory.sttark.com/items/<id>), <count>, <place>".

**B. Add it in the app.** In the same turn that gives the links, start the watch with the Monitor tool: command `python3 <this skill>/scripts/watch_adds.py --since <link time> --items '<json>'`, `timeout_ms` 1800000, description "Inventory adds in the app".

- `<link time>` is the UTC time just before you give the links, from `date -u +%Y-%m-%dT%H:%M:%SZ`.
- `<json>` is one object for each item: `{"key": "1", "part_number": "...", "link": "...", "name": "..."}` for a new item, `{"key": "2", "item_id": 247}` for an item that is there. The key is the item's number in your table.

Each line of the watch is an event:

- `ADDED <key> <id> <name> | <place> | count <n> | <link>`: say "Added: <name> at <place>" with the link. That item is done: never save it, and if the person then says Save it for it, say that it is already added.
- `SAVED <key> <id>`: your own Save it. Say nothing.
- `DONE`: every item is done. Say nothing more.
- `STOPPED`: 30 minutes passed. Say in one line which items are not added yet; they can still say Save it.
- `ERROR`: the watch cannot read the Inventory (for example, the person is not signed in to it in Chrome). Say so in one line. Before each Save it, the `--once` check still runs.

The person can change any field first. Save only what they said to save, after they saw the table in this chat. Words such as "they are here" or "add it" in the first message are not a Save it: show the table and the links first.

## Test on a local Inventory (developers only)

The Workrouter tools reach the live site. To test this skill against a local sttark-inventory dev server, with no write to the live site, the developer sets `INVENTORY_DEV_ENV` to the local checkout's `.env` (its `APP_ORIGIN` on localhost, with `INVENTORY_SERVICE_TOKEN`, `DEV_FAKE_USER` and `GMAIL_FIXTURES_DIR`). When that variable is set, use `python3 <this skill>/scripts/local_inventory.py` for every inventory and mail call (`search`, `get`, `from-link`, `save`, `putback`, `mail-search`, `mail-read`, `mail-attachment`), and the address from `local_inventory.py origin` in place of `https://inventory.sttark.com` in every link. Never use the Workrouter inventory tools then. The order lookup with `order_lookup.py` is the same. `watch_adds.py` reads the local Inventory by itself when the variable is set.

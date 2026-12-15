---
name: sttark-inventory-add
description: Sttark rules for adding things to the shop inventory (spare parts, tools and shop supplies at inventory.sttark.com) from what the person bought. Load before you add, inventory or put away items for the person ("add the 608-2RS bearings I bought off Amazon", "inventory the EK1100 modules from this receipt", "put the McMaster order in inventory"), or when they give an order, an invoice, a receipt PDF or a product link to add. It finds the order in their Amazon or McMaster-Carr history or their mail, proposes every field and a home, and saves only after they say so.
---
<!-- sttark-claude-kit-skill: Sttark Claude Kit installs this file and replaces it at each update. Change it in Sttark/sttark-claude-kit, Resources/skills. -->

# Add to the Sttark inventory

The person tells you what they bought. You find the order, fill in every field of each item, propose a home, and show it. Nothing is saved until the person says "Save it". The tools are the Sttark Workrouter tools (`inventory_*`, `gmail_*`), `claude-window`, and this skill's two scripts: `scripts/order_lookup.py` reads an order history, and `scripts/local_inventory.py` is only for a test on a local Inventory (see the last section).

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
4. **The home:** `inventory_search` (or `inventory_ask`) for items of the same family, for example `bearing`. Where most of them are (their `space` and `spot`) is the home to propose, with the reason in a few words ("Shop Floor 2, Rack G, Shelf 2 holds the other deep groove bearings"). Use only a space and spot that a result showed. When no family is clear, say plainly that you are not sure, and ask the person for a bin.

## 4. Show it

For each item, show a short table of every field, then the home and why. For an item already in the inventory, show that item's name, its count now, its home, and the count after the save ("6 now; Save it makes it 26").

Then ask, in one line: **Save it** or **Open it**?

- **Save it:** a new item: `inventory_save` with every field, `space` + `spot`, `link` and `photo_name`. More of an item that is there: `inventory_return` with its `item_id`, the count and a note such as "Amazon order 112-..., Dec 9". Then give the item's link, `https://inventory.sttark.com/items/<id>`.
- **Open it:** one link for each new item to `https://inventory.sttark.com/items/new?` with every field, each value URL-encoded: `name`, `description`, `category`, `kind`, `qty`, `min_qty`, `maker`, `part_number`, `link`, `notes`, `machines`, `space`, `spot`, `photo`. The person checks the page and presses Add it there. For an item already in the inventory, the link to that item, `https://inventory.sttark.com/items/<id>`, where they add the count.

The person can change any field first. Save only what they said to save.

## Test on a local Inventory (developers only)

The Workrouter tools reach the live site. To test this skill against a local sttark-inventory dev server, with no write to the live site, the developer sets `INVENTORY_DEV_ENV` to the local checkout's `.env` (its `APP_ORIGIN` on localhost, with `INVENTORY_SERVICE_TOKEN`, `DEV_FAKE_USER` and `GMAIL_FIXTURES_DIR`). When that variable is set, use `python3 <this skill>/scripts/local_inventory.py` for every inventory and mail call (`search`, `get`, `from-link`, `save`, `putback`, `mail-search`, `mail-read`, `mail-attachment`), and the address from `local_inventory.py origin` in place of `https://inventory.sttark.com` in every link. Never use the Workrouter inventory tools then. The order lookup with `order_lookup.py` is the same.

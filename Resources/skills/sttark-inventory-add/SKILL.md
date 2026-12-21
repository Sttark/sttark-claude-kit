---
name: sttark-inventory-add
description: Sttark rules for adding things to the shop inventory (inventory.sttark.com). Load before you add, inventory or put away an item that someone bought or found ("add the 608-2RS bearings", "put the McMaster order in inventory", "74405T2 is here"), and when the person gives an order, invoice, receipt, photo or product link to add. Uses the Sttark Workrouter inventory tools.
---
<!-- sttark-claude-kit-skill: Sttark Claude Kit installs this file and replaces it at each update. Change it in Sttark/sttark-claude-kit, Resources/skills. -->

# Add to the shop inventory

## Steps

Do steps 1 to 5 without a stop. Stop only at step 6.

1. **Find the order.** Look for the item in this sequence. Stop at the first source that gives the item:
   - the order, invoice, receipt, photo or link that the person gave;
   - Gmail (`gmail_search`): `from:mcmaster.com <part number>`, or `from:amazon.com <item words>`;
   - the store's order history in the Claude window (`claude-window go`). For McMaster-Carr, the product page shows "N each ordered on <date> <PO>" when you are signed in.
   Record: the order number, the delivery date, the quantity, and the pack size or length.
2. **Look for a duplicate.** Use `inventory_search` with the part number, then with one to three words of the name. Then use `inventory_ask` with the item in plain words.
3. **Get the data.**
   - Product link: use `inventory_from_link`.
   - McMaster-Carr: `inventory_from_link` cannot read the page. Read the title and the spec table with one `claude-window js` call. In the same call, read the largest product picture (not the logo and not `og:image`, which is the McMaster logo). Then do `claude-window done`.
4. **Get a photo.** Use `inventory_photo` with `image_url`. If there is no photo, write the reason in the Photo row.
5. **Get the location.** Use the space and spot of the duplicate. If there is no duplicate, use the space and spot of the most similar item from step 2. If no result has a place, write "Location not known".
6. **Show the output** (below), then stop. Save with `inventory_save` (new item) or `inventory_return` (more of an item that is there) only after the person says so. If the person answers a question and changes nothing more, save at once. Do not show the output again.
7. **After the save,** write one line: the item name, the quantity, the location, and the item link from the save result.

## Field rules

- **Name:** what it is first, then the size that makes it different. Example: `Tight-seal strip brush, nylon bristles, 1" overall height, 5 ft`.
- **Description:** what it is, what it is for, the main specifications, and other names that a technician can search for.
- **Category:** an existing category from the `inventory_save` description.
- **Kind:** `part` (counted), `supply` (in stock or out), or `tool` (checked out).
- **Qty:** single pieces, never packs. Two 10-packs are 20. A length sold by the foot is 1 piece, and the length goes in the name.
- **Maker / part no.:** the maker's number only. McMaster-Carr items use maker `McMaster-Carr` and the McMaster number. Never use an ASIN, a UPC or a distributor stock number. Never make up a value.
- **Notes:** `<Store> order <number>, delivered <YYYY-MM-DD>.`
- If a value is not known, write `Not known` in the table and ask for it in Questions. Never guess a value to fill a row.

## Output

Use this exact layout and these row labels in this sequence. Do not add more text before or after it.

```
Working on <part number or item name> from <store> order <number>.
Found it: <where you found it, with the delivery date>. <"Not in the inventory yet." | "Already in the inventory: <name> at <place> (<qty> on hand).">
<"Recommended location: <space>, <unit>, <spot> (next to <similar item>)." | "Existing location: <space>, <unit>, <spot>." | "Location not known.">

| Field | Value |
|---|---|
| Name | ... |
| Description | ... |
| Category / kind | ... |
| Qty | ... |
| Maker / part no. | ... |
| Link | ... |
| Notes | ... |
| Photo | [view](<photo_url>) or the reason there is none |

[Open the filled-in Add page](<https://inventory.sttark.com/items/new?...>)

**Questions**
1. <one question for each value marked "Not known", with the possible answers>
```

- For an item that is already in the inventory, the table shows the item that is there, the Qty row shows `<qty on hand> + <qty received> = <new qty>`, and the link is the item url, not the Add page.
- Build the Add page link with a script (for example Python `urllib.parse.urlencode` with `quote_via=quote`). Leave out empty values. Include `photo=<photo_name>`.
- If there are no questions, write `**Questions**` then `None. Say "save" to add it.`
- Each line before the table is one sentence.

---
name: sttark-purchases
description: Sttark rules for buying and paying. Load before you pick parts or supplies to buy, make a buy list, check out on a store's site, type or paste a card number or tax ID into a page, move money (a payment, a sale for a withdrawal), or finish an order for Sttark with its receipt and expense category.
---
<!-- sttark-claude-kit-skill: Sttark Claude Kit installs this file and replaces it at each update. Change it in Sttark/sttark-claude-kit, Resources/skills. -->

# Purchases and payments for Sttark

## Pick what to buy

- Pick Amazon Prime items first for parts and supplies. Use another store only when Prime has nothing that fits, and say why.
- Give each item as a link with its delivery date. On each link's page, check the price, the stock and the buy button before you give it. Pick the option on the page yourself before you say what the page shows for it.

## After the go

- Get the person's go for the purchase itself. After the go, do every step yourself until the order is confirmed: sign in, fill the card, fix small blockers (a slow or broken button, a small account fee), place the order and find the confirmation mail. Do not hand a step back ("click Continue", "type the code").
- Do the checkout in this session, where the approval is. When an agent does not act on an approval that you relay, do the step yourself in this session.

## Card numbers and tax IDs

- Fill a card number, a security code or a tax ID in this session's Claude window: the password manager's fill, or a value set in the field with `claude-window js`. Neither needs Chrome in front, so never bring it forward for this.
- Right before the fill, check in one step that your tab is the one with the checkout and the target is the correct field. Stop when the check fails.
- Do not use the clipboard for these values. A paste goes to whatever window is in front, which can be another session's tab.
- Only one agent clicks and types in a browser at a time.

## After the order

- Forward the receipt or the order confirmation to creditcard@sttark.com, with its expense category in the message, so it goes into QuickBooks. Use the category names from earlier mail to that address: search the mailbox first.
- On Amazon Business, set the accounting category at checkout. Then that order needs no forward.
- Send the forward from the person's own mailbox. Then check that it left Drafts and is in Sent.

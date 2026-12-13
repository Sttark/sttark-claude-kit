# Supplier sites in the Claude window

How to work on Alibaba, Made-in-China, Gmail compose and QQ Mail with `claude-window`, the Kit's browser command. Alibaba shows a CAPTCHA to any client that is not a signed-in browser (curl, WebFetch, a new Playwright profile), so do not try to scrape it. Use the signed-in Claude window.

## How `claude-window js` sees a page

- The code runs in an isolated world. It shares the page's DOM, but not the page's JavaScript, so framework data (`__reactProps$...`, `_valueTracker`) looks absent. To see how a field is wired, add a `<script>` element (it runs in the page's own world, when the site's CSP allows inline scripts; Alibaba's does), let it write what it finds into a `data-` attribute, and read that back.
- `document.execCommand('insertText')` returns false unless the window has real focus, which you must never take. When a field ignores a fill, find which events its handlers listen for before you try more fills.
- To put long Chinese text in a field: encode it as base64, decode it in the page with `atob` and `TextDecoder('utf-8')`, set the value through the native setter, then send `input` and `change`. Text put directly in the code breaks Chinese and quotes.
- A `js` click is not a real click. Chrome gives the page a password that the password manager filled only after a real click, so a `js` click on Sign in sends an empty password. On the Linux server, run `claude-window click 'input[type=password]'`, then `claude-window click` on the sign-in button. Never read or print the field's value.
- Before you leave a page where you typed, clear what you typed. A "Leave site?" dialog stops every script in that tab until a person clicks it.
- A tab that answered before and now times out (`-1712`) is stuck, not blocked (a permission denial is `-1743`). Stop using that tab and tell the person.

## Find the real selectors first

Dump the DOM tree to find the real selectors before you decide that an app does not work. Never write an untested conclusion into a note that other runs read. A guess at selectors once returned 1 to 4 nodes, a banner gave a story that fit, and "the messenger does not work" was copied into each later run for four days. Seventeen threads were there all the time.

## Alibaba messenger

The messenger is `message.alibaba.com/message/messenger.htm`. It works; use it as the main channel.

- **Thread list.** The rows are `.contact-item-container`; click one to open it. To read an open thread, take the LAST `textarea` on the page and go up its parents until `innerText.length > 600`. That container is `.message-box`. It holds the conversation, with Alibaba's English translations in line. Newest messages are at the TOP of its text.
- **The banner "The network connection has been disconnected"** is only cosmetic. The app works around it.
- **A blank list means the tab is in the background.** Then `document.visibilityState` is `hidden`, and the app does not load the list, also after a reload, while the header still shows unread counts. Run this in the tab, and the list loads in about 2 seconds with no change to focus:
  `Object.defineProperty(document,'visibilityState',{configurable:true,get:()=>'visible'}); Object.defineProperty(document,'hidden',{configurable:true,get:()=>false}); document.dispatchEvent(new Event('visibilitychange')); window.dispatchEvent(new Event('focus')); window.dispatchEvent(new Event('pageshow'));`
  Do it again after each reload.
- **Reload before each check.** A background tab also stops receiving new messages. The open thread shows only what was there at the last load, and your own messages keep "Unread" after the supplier read and answered them. One order update and two answers waited twelve hours this way. Reload, run the visibility fix, open the thread, then read. Look at the order page too: a changed order shows "The seller has modified the contract" with a time.

### Send in the messenger

1. Open the thread and check that the first 40 characters of `.message-box` contain the contact's name. Before you change threads, check that the open thread's compose box is empty: text there means that the person is writing.
2. The compose box is `#send-box-wrapper textarea.new-send-textarea`. Its placeholder says "View translation", but it is the compose box. The other textarea, "Type here to translate", is the translation box. Never fill it.
3. The box listens only for `onKeyUp` and `onPaste`. A value set with an `input` event leaves the app sure that the box is empty. After the native-setter fill, also send `new KeyboardEvent('keyup',{key:'End',code:'End',keyCode:35,which:35,bubbles:true})`.
4. Send is the `#send-box-wrapper button` with the exact text "Send" (class `send-tool-button`). It has the class `gray` while the app sees an empty box. Click only when `gray` is gone; that is your check that step 3 worked.
5. Wait about 6 seconds. Confirm that a clear phrase of your message is near the top of `.message-box` and that the compose box is empty. A "Read" mark often shows in a few seconds.
6. If you left the thread that the person had open, go back to it.

### A "cancelled account" notice

A notice in one chat that the other account is cancelled does not prove that the supplier is gone. A listing's chat can belong to a salesperson's account while the company account is live. In a background tab the notice can also be old, and a missing reply box means that the thread did not load yet. Always answer a supplier in their existing thread: reload, run the visibility fix, open the thread again, and look for the compose box several times over about 20 seconds. Only after that, use an inquiry, and say nothing to the supplier about the chat. A needless inquiry with a false excuse looks odd to them. Before you tell the person, check the company profile (Verified, years, orders) and the account ID that the chat panel reports (`imConversationChange`).

### Start a chat with a supplier who has no thread

The messenger cannot start one: a `messenger.htm?chatToken=` link opens a dead thread that falsely says the other account is cancelled. "Chat now" on a supplier page opens the chat panel (`onetalk.alibaba.com/message/weblite.htm`) in a cross-origin iframe that scripts cannot reach. What works:

1. On the supplier's company profile page, add a `<script>` element that replaces the `HTMLIFrameElement.prototype.contentWindow` getter with one that returns a Proxy whose `postMessage` writes its first argument into a `data-` attribute. Then click "Chat now". The page posts one string: a JSON object with `type: "weblite:selectContact"` and `webliteConfig.attrs` (chatToken, and bizId, the company ID). Save it.
2. Go to `https://onetalk.alibaba.com/message/weblite.htm`, wait about 20 seconds, and run `window.postMessage(savedString, "https://onetalk.alibaba.com")`. The supplier's chat opens at the top level. `.contact-name` shows the contact.
3. The compose box is `textarea.send-textarea`, the same key-up box as the messenger. Fill it, send `input` and `keyup`, wait a second or two, confirm that the Send button lost `gray`, click it, and confirm the text in `.message-box`. A check of the button in the same script as the fill reads gray even when the fill worked.
4. After the first message, the thread shows in the main messenger, and the normal send steps work.

## Alibaba inquiry form

- The inquiry form on a product page is in a cross-origin iframe (`message.alibaba.com/msgsend/contact.htm`). Read the iframe `src` from the product page, then go to that address, so that it becomes the top page.
- The `id_f` token in that address is for one product, and necessary: the bare `?id=<productId>` form shows no text box.
- The message field has no length limit.
- After a send, the redirect carries the whole message in the address. For a long message the address is too long and you get an Akamai "Bad Request" page. **That does not mean the send failed.** Check in the messenger, not on that page.
- Some suppliers are chat only: no "Send inquiry" button and no contact iframe. Use the chat steps above, or their published email, and write in the ledger why.
- "This supplier can't reply inquiry at present" on the FIRST try means the supplier is not active. Do not try again; note it and move on. The same text after about three inquiries to one supplier in one day is a limit, not a dead supplier: check whether your earlier messages to them that day went through.

## Alibaba images and limits

- **The square images are the product.** On a product page, the gallery images are under `s.alicdn.com/@sc04/kf/` and are about square. Wide images (for example 1518 x 360) are banners and store art. To download one, send a browser user agent and the referer `https://www.alibaba.com/`, or the CDN can refuse.
- **Slider CAPTCHA.** A long run of automatic page loads at last shows a slider CAPTCHA in the signed-in browser. It stops all platform work until a person drags it; once it cleared by itself within the hour. Go slowly, do all the work for one page at once, and when it shows, work on email threads and come back later.

## Made-in-China

Made-in-China TradeMessenger shows messages oldest first. Its payment links (`membercenter.made-in-china.com/newtrade/payment/...`) are for ONE buyer account (`payment-safety.md`). To read a saved chat page, use `scripts/parse_mic_chat.py`.

## Gmail

- Search the mailbox by subject and words, not only by known senders. Suppliers reply from addresses you never saw: a formal PI once came from a salesperson's `@outlook.com` address and waited for hours, because each search used the senders in the ledger. For example: `in:anywhere (quotation OR proposal OR PI OR <product word>) newer_than:2d`. Add each new address to the identity card.
- Gmail compose uses Trusted Types: setting `innerHTML` on the body fails. Clear the body and add one `div` for each line, made with `createElement` and `textContent`. Send `input`, check the recipient and the body, then click the button with the exact text "Send".
- A draft made through an API can open in the compose window with the correct recipient and an EMPTY body. Never click Send on that. Put the body in through the DOM and check both, or send another way.
- In a minimized or hidden window, Gmail's Send button has `offsetParent === null`, so a visibility filter finds no Send button. Look only in the one open `div[role=dialog]`, confirm the recipient there, and click the button without the visibility check.

## QQ Mail big files (超大附件)

A link such as `wx.mail.qq.com/ftn/download?func=3&k=...&key=...&code=...` does not download from a script click on the page. It needs no click and no sign-in:

1. `curl "https://wx.mail.qq.com/ftn/download?f=json&func=3&key=<key>&code=<code>"` returns JSON with `body.url`.
2. `curl -L -c jar -b jar "<body.url>" -o "<name>"`. The redirect sets the cookie that the download needs.
3. Check the MD5 that QQ gives. Test a zip with `unzip -tq <name>`.

Do this yourself; never ask the person to click. The links stop working about 30 days after they are sent.

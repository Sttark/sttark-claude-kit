# Kit on your phone: design

How the Kit's phone web app works: where its server runs, how a Mac and a phone sign in, what goes up from a Mac and what never does, how a tap on the phone runs on the Mac, and the build steps.

The contract is in this folder and is the source of truth for every message: `asyncapi.yaml` (both sockets), `schema/` (JSON Schemas that refuse unknown fields), and `fixtures/` (sample messages, and cases that must fail; `fixtures/from-mac/` is made by the Mac's own builder, `tools/phone-test.swift`). `node phone/schema/check.mjs` checks them; `.github/workflows/phone-contract.yml` runs it on each change. Change the schema, a fixture and this note in the same pull request.

![How the data moves: phone, kit.sttark.com, your Mac](design.png)

## The answer in short

| Question | Answer |
|---|---|
| Repo | Sttark/sttark-claude-kit, new folder `phone/` (server and pages), next to the Mac code it mirrors |
| Host | Its own Linode, sttark-kit (Nanode 1 GB, Atlanta), set up from `phone/ansible` |
| URL | `https://kit.sttark.com`, its own origin (it started at `building.sttark.com/kit`) |
| Phone sign-in | Google, verified @sttark.com, checked on the server, on the Workrouter roster |
| Mac sign-in | Each Mac makes its own key. One browser sign-in links it to the person. No typed secret |
| Mac to server | One WebSocket the Mac opens and keeps (`/mac`), so NAT and any network work |
| Server to phone | WebSocket `/live` while the app is open; Web Push when it is closed |
| Same code as the window | A new `KitActions` that both the window's buttons and the phone call |
| Storage | One SQLite file, the same as Building |
| Cost | The Linode, $5 a month |

## 1. Where the server lives

**Repo.** A new `phone/` folder in Sttark/sttark-claude-kit. The phone shows what the window shows, so one pull request changes both sides of the contract. The release workflow builds the Mac app only from `Sources`, `Resources`, `Helpers`, `Info.plist`, `build.sh` and `whats-new`, so a change in `phone/` makes no Mac release. The repo is public. That is fine: no secret is in code, the server's secrets are in the repo's GitHub `production` environment (admits only `main`), and the deploy key can only run one deploy script.

**Host.** Its own Linode, `sttark-kit`: a Nanode (1 GB, 1 CPU) in Atlanta (`us-southeast`), on Ubuntu 24.04, behind a Linode Cloud Firewall that lets in 22, 80 and 443 only. Each Sttark app has a Linode of its own, so a restart, an upgrade or a fault on one never reaches another. The Kit server is small: about 60 to 100 MB of memory, no build on the box.

**URL.** `https://kit.sttark.com`: its own origin, with an A record to the box and its own nginx site and certificate. The site passes every path to the Kit as it came, so the Kit is built with an empty `BASE_PATH` and runs with `APP_ORIGIN=https://kit.sttark.com`. A Home Screen app, its service worker, its push permission and its sign-in cookie belong to an origin, so on its own origin they are the Kit's alone, with no work: its manifest's `id`, `start_url` and `scope` are `/`, its service worker is `/sw.js` with the scope `/`, and its cookie has the path `/`.

**Where it started.** At `https://building.sttark.com/kit`, a path on Building's origin, which needed no DNS change and no new certificate: built with `BASE_PATH=/kit`, its cookie, manifest and service worker kept under `/kit/`, and nginx passing it only its own cookie. The move to kit.sttark.com changed `APP_ORIGIN` and `BASE_PATH` only, plus the DNS record, the site and the redirect URI; the server's code did not change, except that a phone's notices now end when the address they were turned on at is not the server's (section 5). Each Mac keeps its link: the server, its database and each Mac's key are the same, and only the Kit's address changed. A Home Screen app saved from the old address does not work any more: the person adds Claude Kit again from kit.sttark.com and turns notices on there. Then building.sttark.com has no `/kit` at all.

**What it needs from people.**
- The redirect URI `https://kit.sttark.com/auth/callback` (and the origin `https://kit.sttark.com`) on the shared Workspace sign-in client (Google Cloud project `frontier-account`, the client docs.sttark.com and www.sttark.com use). Its id and secret then go into the Kit repo's production environment.
- The A record `kit.sttark.com` to the box (DNSimple, account 89129).
- A Workrouter org-sync key (`sk_org_...`) for the Kit, from Workrouter's admin API keys page.
- A Linode token for one `phone-provision` run, which makes the box, its firewall, its backup bucket and the bucket's key; the token is revoked after (`phone/README.md`, "The box").

**Set up on the box by `phone/ansible`** (the `phone-site` workflow; `phone/README.md`, "The box"):
- SSH by key only, fail2ban, unattended security upgrades, Node 24, nginx and certbot;
- user `kit`; `/srv/claude-kit` (code) and `/srv/claude-kit-data/kit.db` (data);
- systemd unit `claude-kit` on `127.0.0.1:4350`, with `EnvironmentFile=/srv/claude-kit/env`;
- its own nginx site for `kit.sttark.com`: every path to 4350 as it came, `/mac` and `/live` with the Upgrade headers and `proxy_read_timeout 3600s`; its own certificate;
- `/usr/local/bin/kit-deploy` (owned by root), the `kit` user's `authorized_keys` line with `command="/usr/local/bin/kit-deploy"`, and one sudoers line for `systemctl restart claude-kit`;
- a nightly backup of `kit.db` alone, `kit-<time>.db.age`, encrypted to an age key, into the private bucket `sttark-kit-backups`; `RESTORE.md` beside the files on the box is how to restore.

**Deploy.** `.github/workflows/phone-deploy.yml` in the Kit repo, on a push to `main` under `phone/` and by hand. The runner tests, copies in the fonts from Sttark/sttark-docs (`npm run fonts`), builds with an empty `BASE_PATH`, packs the built app and its production modules, and writes the env file from the secrets without printing it. It sends the pack over SSH to the forced command. `kit-deploy` refuses a pack built for a path, unpacks to `releases/<sha>`, writes the env file (mode 600, with the box's own `NODE_ENV`, `HOST`, `PORT`, `KIT_DB` and `APP_ORIGIN`), moves the `current` link, restarts, checks `/healthz`, and goes back to the last release when the check fails. Then the workflow asks the public `https://kit.sttark.com/healthz` for its commit.

**Looked at and left out.**
- `building.sttark.com/kit`, a path on Building's origin: where it started, because it needed no DNS record. It shared Building's origin, so its cookie, service worker and Home Screen app had to be kept under `/kit/` by hand, and they shared one push permission. It moved to kit.sttark.com once the DNS record could be made.
- `*.eng.sttark.com` (the Machine Broker's proxy): its Google sign-in gate blocks the Mac's socket and the phone's cookie-less icon and manifest fetches.
- The Machine Broker as the Mac's transport: one shared key for all devices, which a public app cannot carry. It is made for plant machines.
- docs.sttark.com's box: a document platform on MariaDB; nothing to share.
- A place on another app's Linode, such as Building's: a restart, an upgrade or a fault on one app would reach the other, and the Kit's box setup would live in another app's repo.

## 2. How a Mac proves who it is

**The key.** When the switch is on and the Mac is not linked, the Kit makes a P-256 signing key. On a Mac with a Secure Enclave (Apple silicon, T2) the key is made there and can never leave it; its saved form is useless on another Mac. Other Macs keep the key in the Keychain, this device only. Only the public half leaves the Mac.

**Linking, once.**
1. The Kit sends `POST /api/mac/link` with the public key (SPKI, DER, base64), the Mac's name, the Kit version, a random Mac id, where the key lives, and the Claude Code login as the account hint (`schema/link.v1.json` has every field and answer). The server answers with a link page address, a poll token and a 4-letter code. The link page works once, for 10 minutes. A Mac id the server knows is refused: a Mac id is linked once.
2. The Kit shows one Mac notice: "Use the Kit on your phone. Click to link this Mac with your Sttark sign-in." Settings shows **Link this Mac...** too. The Kit never opens the browser by itself, since it never takes the screen.
3. The click opens the link page. Google sign-in comes first, with the Claude Code login as the account hint when it is a @sttark.com address. The server checks a verified @sttark.com account on the roster.
4. The page says "Link MacBook Pro to your account?" with one green **Link** button. When the browser is not on the same public address as the Mac that asked, the page also shows the code and asks the person to check that the Kit shows the same code.
5. **Link** saves the Mac's public key to the person, and records the change. The Kit sees the answer (it polls every 2 seconds) and connects.
6. The page then says "Linked. On your phone, open kit.sttark.com", with a QR code.

**Each connection.** The server sends a random challenge. The Mac signs the UTF-8 text "kit-mac-v1", its Mac id and the challenge, one per line with no newline at the end (ECDSA P-256 with SHA-256; DER or the 64-byte r and s). The server checks the signature with the saved key, that the Mac is not removed and that its person is on the roster. Otherwise it closes with code 4401 (removed, unknown or a wrong signature) or 4403 (not on the roster); 4400 when no valid auth comes in 15 seconds, and 4409 when a newer connection of the same Mac takes over. A copy of the server's database cannot pose as a Mac, because the server holds only public keys. This follows the door controllers: the device's own key, saved when it is admitted.

**Removing a Mac.**
- On the phone: Menu > Macs > **Remove** (red, asks first). The server marks it removed (the record stays) and closes its socket. The Kit drops its key, shows "Removed from your phone" in Settings, and does not link again by itself.
- On the Mac: turn **Kit on your phone** off. The Kit tells the server to remove it, drops its key, and records the choice (`turnedOff`).
- Off the roster: at the hourly roster sync, all of that person's Macs, phone sign-ins and push subscriptions end.
- Not heard from in 90 days: the daily job removes it.
- `uninstall.sh`: removes the link if it can, and drops the key.

## 3. What the Kit sends, and when

**When.**
- On connect: the full snapshot.
- On change: the Kit already posts `kitStateChanged` 0.2 seconds after any write in its folder (`Sync.swift`; every hook writes with a new file and a rename). The phone part builds the snapshot and sends it only when it differs from the last one sent, at most once every 2 seconds.
- Every 5 minutes it builds the snapshot again and sends it only if it changed. This catches words that change with age, such as how often a wait is checked.
- Times are sent as timestamps, not words, so the clock alone never makes a send.
- A ping every 25 seconds keeps the socket and the router's mapping open. It carries no data.
- Before sleep, quit or an update the Kit sends `bye` with why (`sleep`, `quit`, `update`).

**What.** The same rows the window draws: `Inbox.snapshot()`, reduced to the four groups the phone shows (Needs you, Claude working, Waiting on someone else, Held at usage limit), and the idle sessions that have a message kept in the Kit in the last 24 hours (Idle with a message). One more idle session goes up: the lead of a project with a session in the four groups, with only its name, its link and its time, since its builders show under it. Idle builders stay on the Mac: only how many goes up, on their lead. Other idle sessions and On this Mac only sessions are not sent, nor is a row with no Remote Control id (a held or waiting session that runs only in Terminal), since the schema needs each row's `cse` and claude.ai link. Each label is cut to 160 characters on the Mac, and the server's schema refuses any field it does not know.

| Field | What it is | Where the window gets it today |
|---|---|---|
| `v`, `at` | Format version, time built | |
| `mac.name`, `mac.kit`, `mac.tz` | Mac name, Kit version, time zone | |
| `mac.account` | Short hash of the Claude Code login, to merge usage across Macs | `Reach.loginEmail` (`~/.claude.json`) |
| `flags.paused`, `flags.credits_all` | Auto effort off; Use credits at the usage limit | `Inbox.Snapshot.paused`, `.creditsAll` (`paused`, `limit_credits_all`) |
| `flags.effort_range` (`min`, `max`) | Levels Claude can pick in Settings: the range of each session with no range of its own, and for a builder none on its lead. Optional: a Kit from before it sends none, which reads as Low to Max | `Inbox.Snapshot.effortRange` (`effort_range`) |
| `flags.alerts_off` | Sent, as true, only while Alerts are off in Reach me by: nothing alerts outside the Kit, and each message is kept in it. Absent: on | Reach me by's Alerts switch |
| `reach` | The names of the Reach me by ways only | `Reach.summary()` (`reach.ways`) |
| `usage.at`, `usage.bars[]` (`kind`, `name`, `percent`, `resets`) | The 5-hour and weekly bars | `Usage.read()` (`usage.json`) |
| `usage.reached` (`name`, `until`) | At the limit now | `Limit.reached` |
| `rows[].id`, `cse`, `sid` | Row id, Remote Control id, Claude Code session id | `Inbox.Row.id`, `.target` |
| `rows[].group`, `title`, `sub`, `sub_strong`, `sub_warn`, `late` | Group and the row's words. `idle`: a session the Claude app lists that needs nothing now but has a message kept in the Kit in the last 24 hours; its `sub` is "Message: " and the subject, its `time_at` when the newest one came. Also `idle`: the lead of a session in the four groups, when it has no such message. Its row has only `id`, `cse`, `title`, `url` and `time_at` (when it was last active), and `idle_builders`; each other field that the schema needs is null, empty or as it is (`limit_mode`), and the page shows none of them | `Inbox.snapshot()`, `.blocks()` |
| `rows[].time_at` | What the time column counts from or to | `waitingSince`, turn or background start, `wait.by`, `hold.until`; an idle lead's last activity |
| `rows[].url` | The claude.ai link that Open in Claude uses | `Inbox.Row.url` |
| `rows[].session` (`level`, `manual`, `reason`, `needs_you`, `why`, `waiting_since`, `turn_at`) | Effort and why it needs you | `State.sessions()` (`sessions[cse]`, `.app`, `app_list`) |
| `rows[].session.effort_range` (`min`, `max`) | The session's own Levels Claude can pick, which replaces the range in Settings (on a builder, its lead's) for it and each agent it starts; `null`: Same as Settings, or on a builder Same as its lead. Optional: a Kit from before it sends no key, and the phone shows no control for that session | `State.sessionEffortRange(cse)` (`sessions[cse].effort_range`) |
| `rows[].background` (`agents`, `bash`, `what`, `since`) | What still runs after the turn | `Inbox.background()` |
| `rows[].checkin` (`note`, `at`) | Optional. The last progress check-in of the work that runs (Claude working only): the Kit's 2 or 3 sentences, cut to 400 characters, and when it wrote them. Null when there is none, and when the work ends; a Kit from before it sends none | `Checkins.latest()` (`checkins.json`, which `checkin.py` writes) |
| `rows[].waits[]` (`id`, `kind`, `what`, `from`, `why`, `by`, `checks`, `failing`, `failing_since`, `replied`) | Each wait, its deadline and how the Kit checks it. On a row of any group: a session has one row, in its most urgent group, and one that needs you, works or is held can also wait. Its page then shows them under "Also waits on someone else", with the same Stop, and only a row in Waiting has its effort controls off. `replied`, optional, on an email reply: when the person replied in its thread themselves (the wait goes on: it still waits for the other person); the page says "You replied" and the time, on the wait and first on its row. Never the thread or what they wrote | `Waits.list()` (`state.waits`, `replied` from the reply watch), `Inbox.checks()` |
| `rows[].hold` (`hold`, `at`, `percent`, `limit`, `since`, `until`, `agents`) | Held at the limit, or at its own percentage | `Limit.waiting` (`limit_pauses` with a live process) |
| `rows[].limit_mode` (`mode`, `at`) | The session's own At the usage limit setting. `follow`: Same as Settings, or on a builder Same as its lead | `Limit.mode(target)` (`limit_modes`) |
| `rows[].lead` (`limit_mode`, `effort_range`) | Optional, only on a builder: what Same as its lead gives it now, for each of the two settings. The lead's own setting, or the one the lead has from its own lead; `follow` and `null`: no lead above has one, so Settings. The phone never works out what a lead gives. A Kit from before it sends none: its builders use Settings, and the page says so | `Lead.gives(target)` (`builders`, then `limit_modes` and `effort_range` of each lead) |
| `rows[].under` (`cse`, `work`) | Optional, only on a builder whose lead is in this snapshot: the id of the lead it shows under (the top lead that goes up, so a builder of a builder is under it too, one level) and its work, its name without its lead's. The Mac works out who leads whom; the page only puts the builder there. None when no lead of it goes up: the builder is a row of its own, with its whole title. Sent only to a server that takes it (`welcome`, `takes`, in the Appendix) | `Inbox.blocks()`, `Inbox.Row.work` |
| `rows[].idle_builders` | Optional, only on a lead: how many of its builders are idle and did not go up. The page says "3 idle builders", in plain words: the window has the list. An idle builder with a kept message goes up as a row and is not in this count | `Inbox.blocks()` |
| `rows[].builders` (`limit`, `range`) | Optional, only on a lead with an open builder that follows it: how many builders each of the two settings also applies to. One with a setting of its own does not count for that one. The page says it under the control, as credits on a lead are credits for its builders too | `Lead.followers(cse)` (`builders`) |
| `rows[].messages[]` (`at`, `subject`, `text`, `why`, `replied`) | Optional, on a row of any group: at most 3 messages, newest first, from the last 24 hours, that the session (`claude-notify`) or the Kit would have sent and kept in the Kit instead. `text` at most 1000 characters with its line breaks; `why` is the Mac's words for why it was not sent ("alerts are off", "this session's alerts are off"). `replied`, optional: when the person replied themselves where the message is about (its email thread, Chat space or Asana task), so it is handled; the page says "You replied" and the time on the message, and first on an idle row whose newest message it is. Never where, or what they wrote | The messages the Kit kept (`kept.json`, `replied` from the reply watch) |
| `rows[].alerts` | The session's alerts: `true` only when the person turned them on for it; `false` for every other session, as each session starts off. Optional: a Kit from before the switch sends none, which reads as on, since it has no switch | `Alerts.on(cse)` (`alerts`) |
| `rows[].folder` | Optional: the folder the session works in, its own name only (for example `src`), never the path, so the phone's search finds a session by it and its page shows it. None when the Mac does not know it, or for the home folder, whose name is the person's account on the Mac | `Inbox.Row.folder`: the last `cwd` of its saved conversation (`Folders`), its wait's `cwd`, or a session on this Mac only |
| `rows[].agents[]` (`id`, `type`, `task`, `level`, `state`, `started`, `done`) | Optional, at most 30: the agents the session started, as the window lists them under its row, running first, then finished, newest first. `state` is `running`, `done` or `ended` (the Kit saw no end). Only when there is one; a Kit from before it sends none | `Inbox.Row.agents` (`Agents.read`) |
| `archived_rev`, `archived_count` | The archived list's version and length; the list itself goes up only when the server asks (section 13) | `archived.json` (`rev`, `items`) |

**Never leaves the Mac.** Prompts, replies, transcript lines, file contents, and the log. File and folder paths: transcripts, working folders, the server's folder. A session's folder, archived or not, goes up as its own name only (for example `src`), never the path. A wait's target (Gmail thread id, pull request), its check script and its output. A check-prompt's question: the phone shows "A yes/no check" unless the session gave `--what`. An email wait's sender address: `from` gets its domain only (sessions give `--from` as a full address). The Reach me by address, phone number and Chat webhook. Tokens and the Keychain. Idle sessions with no kept message, and On this Mac only sessions. One exception: the idle lead of a project with a session in the four groups goes up, with its name, link and time, since without it its builders would be loose rows with long names. Its idle builders do not: not their names, their ids or their times, only how many they are. Which lead a builder has when that lead does not go up. A kept message's link, and any address it would have gone to.

Some labels are short lines the Kit or Claude wrote about the work. They are not prompt or reply text, and the window already shows them: the effort reason, why a session needs you, an agent's task, a wait's what and why, and a progress check-in (a Haiku summary of the work's steps, told to name no file path or id).

A kept message's subject and text do go up (the last 24 hours, at most 3 per session). The session or the Kit wrote it to be sent to the person by email, Chat or a text, so it is not reply text; with Alerts off it stays in the Kit, and the phone is where the person reads it. Its link does not go up.

**What the server keeps.** Only the last snapshot of each Mac, replaced each time, and deleted when the Mac is removed. No history of snapshots.

## 4. Actions from the phone

**Transport.** The Mac is behind NAT, so it opens the socket: `wss://kit.sttark.com/mac`, with `URLSessionWebSocketTask` (built into macOS, no new dependency). After a drop it connects again: at once on wake or a network change, else after 1, 2, 4 ... 60 seconds. The Engineering Handbook asks for WebSocket between backend and UI, with an AsyncAPI file and messages shaped `{event, success, payload}`. `phone/asyncapi.yaml` describes both sockets.

**The same code the window runs.** New `Sources/Actions.swift`: one function per action, each with an origin (`window` or `phone`), each returning a result with before and after. The window's buttons change to call them. The phone calls the same ones.

| Phone control | Action | `KitActions` (the window calls it too) | What runs |
|---|---|---|---|
| (no button since Unarchive replaced it; a page from before can still send it) | `bring_back {wait}` | `bringBack(wait:origin:)` | `wait.py --now <id> --by <origin>`, `check(only=id)` |
| Stop watching | `stop_waits {waits}` | `stopWaits(_:origin:)` with each wait of the row | `wait.py --cancel <id> --by <origin>` for each |
| Stop (one wait) | `stop_waits {waits: [id]}` | `stopWaits(_:origin:)` with one id | `wait.py --cancel <id> --by <origin>` |
| Effort level | `set_level {cse, level}` | `setLevel(cse:level:origin:)` | `effort-hook.py --set <cse> <level> --by <origin>`: Manual, then `apply_flag_settings` |
| Auto | `set_auto {cse, on}` | `setAuto(cse:on:origin:)` | `State.setManual`: `sessions[cse].manual` |
| Levels Claude can pick | `set_range {cse, range}`: `range` is `{min, max}` (its own levels) or `null` (Same as Settings, or on a builder Same as its lead); the Mac answers `bad` for a `min` above the `max` | `setRange(cse:range:origin:)` | `State.setSessionEffortRange`: `sessions[cse].effort_range`, which the effort hook reads |
| At the usage limit | `set_limit {cse, sid, mode, at}`: `follow` is Same as Settings, or on a builder Same as its lead. On a lead it also applies to its builders, and the Mac's answer and the record say so | `setLimit(cse:sid:mode:origin:)` | `Limit.setMode`: `limit_modes` |
| Alerts | `set_alerts {cse, alerts}` | `setAlerts(cse:on:origin:)` | `Alerts.set`: `alerts[cse]`, `{on, at, by, title}`, which `notify.py` and `Waiting.notifyDue` read |
| Unarchive (Archived, and an archived session that waits) | `unarchive {cse}` | `unarchive(cse:origin:)` (section 13) | `wait.py --unarchive <cse> --by <origin>`, then the existing `bring_back(w, None)` |
| Open in Claude | none | `Waiting.open` | The phone opens the claude.ai link. Nothing runs on the Mac |
| Use credits at the usage limit | none | `Menu.toggleCredits` | Read only on the phone: "Change it in Settings on your Mac" |

No other action exists. The server sends no free text, no command and no prompt. A server that someone broke into can do only these nine things, and only to linked Macs, and each one is in the Mac's log.

**The flow.**
1. The phone sends `action` with an id, the Mac, the action and the snapshot time it saw. The button says "Sending...".
2. The server checks that the person owns the Mac and that the Mac is connected. If the Mac is not connected, it answers `offline` at once. It never keeps an action for later.
3. The server sends the action to the Mac, with who asked.
4. The Mac reads its state again (`Inbox.snapshot(hours: 24)` and `state.waits`), runs the `KitActions` function off the main thread, logs it, and answers with the result, before and after. The state change sends a new snapshot by itself.
5. The server records the change and tells the phone. With no answer in 20 seconds it says "Your Mac did not answer in time. Check the session before you try again." The phone never shows a success the Mac did not confirm.

**A session the Mac no longer has.** The Mac checks at the moment it runs, never from the phone's copy:
- The wait is gone (it ended, or the person stopped it on the Mac): `gone`, "That wait already ended. Nothing was changed."
- The session is in no group, idle included: `gone`, "This session is no longer on your Mac. It may be archived. Nothing was changed."
- An effort change for a session that waits on someone else: `not_now`, "It does not run while it waits. Set the effort when it comes back."
- A wait the phone did not show (added since) is never stopped by Stop watching. The Mac stops only the ids the phone sent.
- Unarchive for a session that is no longer archived: `gone`, "It is not archived now. It is in your list."
- Unarchive for a session whose conversation is not on this Mac: `not_here`, "Its conversation is not on this Mac, so this Mac cannot bring it back."

The Mac always sends a new snapshot after, so the phone draws the truth.

**Every change has a name on it.** The server's `records` table gets one row per change: who, when, the Mac and session names at the time, the action, before, after, the result and the words. Linking and removing a Mac are recorded too. SQLite triggers refuse any edit or delete. The only delete is a daily job for rows over one year old, and the README says so. The One session page lists its changes from the phone ("Set effort to High from the phone, 11:32 AM"). The Mac's log gets a `phone` line for each, and the Events page shows it.

## 5. Live updates and Web Push

**Live.** The page is drawn on the server from the last snapshots, then opens `/live` (sign-in cookie, Origin checked). The server sends each Mac's state and snapshot, and forwards each new snapshot at once. While any of a person's phone pages is visible, the server tells that person's Macs `watching: true`. The Kit then reads the Claude app's session list every 10 seconds, as it does while its window is open, so a change in the Claude app shows on the phone in about 10 seconds. On iPhone the socket closes when the app goes to the background; on return it connects again and redraws.

**Web Push needs.**
- iPhone: a Home Screen web app, iOS 16.4 or later. Permission is asked only from a tap inside the installed app ("Turn on Needs you notices"). Every push must show a notice: there is no silent push, so the server sends only when a notice must show. The app badge shows the Needs you count (`setAppBadge`).
- Android: Chrome or Samsung Internet. Push also works in a tab; installing gives the Home Screen icon.
- One VAPID key pair (in GitHub secrets). Payloads are encrypted for the phone, so Apple and Google see only an endpoint. Payload: a title and one line ("Claude needs you: Order page login", "Waiting 10 min: a plan waits for you."). A tap opens the One session page.

**No double notices.**
1. One kind only: Needs you. No push for working, waits, holds or a finished reply.
2. Same moment as today's Mac notice: once per reply, when a session that needs you has waited 10 minutes (`Waiting.notifyDue` with `waitingTold`).
3. One place, chosen by the Mac. If the person is at the Mac (screen on and unlocked, input in the last 2 minutes), the Mac notice shows. If they are away, the phone push goes out. Never both. With no linked phone, or no socket, the Mac notice shows as today. The Mac knows how many phones can get a push from `welcome`'s `phones`, then from each `phones` message when it changes (a phone turns notices on or off, signs out, or its push service says it is gone).
4. The Claude app's own push (`inputNeededNotifEnabled`) comes the moment Claude asks. The Kit's comes 10 minutes later and only if the session is still not opened, so it is a reminder, not a repeat.
5. Reach me by: a session that sent a Reach me by message in the last 30 minutes gets no reminder, on the phone or the Mac. `notify.py` records the time in `reach_sent[cse]` in the state file. A session whose alerts are off gets none either: each session starts off, and only one the person turned on (`alerts[cse].on`) gets a reminder. Its row in Needs you is the reminder.
6. A visible phone page gets no push. The page already shows it.
7. Each push has the tag `needs-<cse>`, so a newer one replaces the old one. The server keeps the person, session and waiting time for 2 days, so a reconnect or two Macs never send it twice.
8. Notices can be turned off per phone in Menu.
9. Alerts off in Reach me by on a Mac: that Mac sends no `remind` and shows no Mac notice; the message is kept in the Kit and shows on the session (section 3, `rows[].messages`). When every live Mac has Alerts off, Menu says so in one quiet line under the notices switch.

A subscription belongs to the address it was made at (its service worker is that address's). When the Kit moves, no page at the new address can turn the old one off, and a phone with notices on at both would get each notice twice. So at start the server ends each subscription made at another address, with a record, and the person turns notices on again at the new address.

## 6. Several Macs, sign out, a Mac that is away

**Several Macs.** Link each one. Rows of all live Macs go into the same groups. A row shows its Mac's name only when the person has more than one Mac. Usage shows one block per Claude account (the account hash), from the newest read. Menu > Macs lists each Mac, its state and when it was last seen.

**A Mac that is away.** The server knows each socket.
- Live: connected, heard from in the last 60 seconds.
- Updating: after `bye update`, for up to 2 minutes; no alarm.
- Asleep: after `bye sleep`. Kit quit: after `bye quit`. Not heard from: 60 seconds of silence with no `bye`.

A Mac that is not live is never drawn as live. Its sessions leave the groups (a sleeping Mac runs nothing). One row stands for it under "Macs away": "Mac mini: asleep since 6:12 PM. 4 sessions then." A tap shows its last list, headed "As of 6:12 PM", in gray, with no buttons and the line "Actions work when this Mac is back." Its usage says "Read 6:12 PM". Open in Claude still works, since the session lives in the Claude app.

**Sign out.** Menu > **Sign out** ends this phone's sign-in and deletes its push subscription. Menu > Macs > **Sign out everywhere** ends every sign-in and push subscription of the person. Neither removes a Mac.

## 7. Storage and keys

**One SQLite file** (`/srv/claude-kit-data/kit.db`, WAL), as Building does.

| Table | What | Kept |
|---|---|---|
| `web_sessions`, `oauth_states` | Phone and browser sign-ins (random ids, no data in the cookie) | 30 days, rolling |
| `people`, `roster` | Who signed in; the last good roster from Workrouter | A failed sync keeps the last good one |
| `macs` | Id, person, name, public key, key kind, linked, last seen, last `bye`, Kit version, removed and why | Never deleted; removed is a mark |
| `links` | Link pages waiting for a sign-in | 1 day |
| `snapshots` | The last snapshot per Mac | Replaced; deleted with the Mac |
| `archived` | One row per Mac: the archived list's `rev` and its items (section 13) | Replaced at each update; deleted with the Mac |
| `usage_lists` | One row per Mac and period: its Usage by session list (section 14) | Replaced at each update; only the newest range of days per Mac; deleted with the Mac |
| `push_subs` | Endpoint and keys per phone, notices on or off, when that changed, the kind of device | Until sign-out or the push service says gone |
| `pushes_sent` | Person, session, waiting time | 2 days |
| `records` | Every change, append only | 1 year |

In memory only: the open sockets, which phone pages are visible, actions waiting for an answer (20 seconds). A database is needed for the Mac keys, push subscriptions and records. Memory alone would also lose the "as of" view of an away Mac at each deploy. The nightly backup covers the records and links. Snapshots refill from the Macs.

**Keys**, in Sttark/sttark-claude-kit's GitHub `production` environment, which admits only `main`:

| Secret | What | Made by |
|---|---|---|
| `DEPLOY_SSH_KEY` | Forced-command key for the `kit` user; it runs only `kit-deploy`. Its public half is `kit_deploy_keys` in `phone/ansible` | A repo admin: `ssh-keygen` piped into `gh secret set`, then deleted |
| `VAULT_GOOGLE_CLIENT_ID`, `VAULT_GOOGLE_CLIENT_SECRET` | The shared Workspace sign-in client | A frontier-account project owner |
| `VAULT_ORG_SYNC_TOKEN` | The Kit's own read-only org-sync key | A Workrouter admin |
| `VAULT_VAPID_PUBLIC_KEY`, `VAULT_VAPID_PRIVATE_KEY` | Web Push key pair. A new one breaks every phone's subscription, so it also gets a break-glass copy in Google Secret Manager (frontier-account) | A repo admin, made and set without showing it |

No session secret (sign-ins are random ids in the database) and no Mac secret (each Mac holds its own key).

## 8. The Kit side

**Files that change.**

| File | Change |
|---|---|
| `Sources/Phone.swift` (new) | The switch; the key; linking; the socket; the snapshot builder; send on change; `bye`; `watching`; reminder routing; facts for Settings |
| `Sources/Actions.swift` (new) | `KitActions`: bring back, stop waits, set level, set Auto, set the usage setting, unarchive (bring an archived session back), each with an origin and a result |
| `Sources/Window.swift` | The buttons call `KitActions`; new Settings box **Phone** |
| `Sources/Menu.swift` | Starts `Phone`; `Sync.watching` is also true while a phone page is visible; `MenuFacts` gets the phone's state |
| `Sources/Waiting.swift` | `notifyDue` asks `Phone` where the reminder goes |
| `Sources/Limit.swift`, `Sources/State.swift` | `setMode` and `setManual` take an origin; log word `(phone)` |
| `Sources/Defaults.swift` | `phone` in the switches the Kit turns on |
| `Sources/Events.swift` | Reads the `phone` lines |
| `Resources/hooks/effort-hook.py` | `--set ... --by phone` for the log; `STTARK_EFFORT_DRY`; `keep()` writes `archived.json` when the archived part of the session list changes; new `--archived` for a Mac with no server (section 13) |
| `Resources/hooks/wait.py` | `--by phone` on `--now` and `--cancel` for the log; new `--unarchive <cse> [--by phone]`; `bring_back` takes an empty prompt |
| `Resources/hooks/notify.py` | Records `reach_sent[cse]` |
| `uninstall.sh` | Removes the link, drops the key |
| `README.md` | Settings table row, a section "Kit on your phone", How it works item 23, Files rows, the new test variables |
| `DESIGN-DECISIONS.md` | Phone pages: no Access page (one rule: everyone on the roster, each person sees only their own Macs); changes listed on the session page; bottom tab bar on the phone |
| `whats-new/kit-on-your-phone.md` and pictures | Below |
| `tools/phone-test.swift` (new) | Tests on copies, below |
| `phone/`, `.github/workflows/phone-deploy.yml`, `phone-checks.yml` | The server, its pages, `asyncapi.yaml`, tests, page check and app review |

**The switch.** Settings, new box **Phone**, after Reach me by:
- **Kit on your phone**. On, not linked: "Link this Mac with your Sttark sign-in to see your sessions on your phone." and **Link this Mac...**. On and linked: "Your sessions show at kit.sttark.com, signed in as name@sttark.com. Last sent 11:30 AM." Off: "Nothing goes to kit.sttark.com."
- One line: "Needs you notices go to your phone when you are away from this Mac."

On by default, the Kit's rule: `KitDefaults` turns `phone` on at the first start after the update. It sends nothing until a person links the Mac, and linking shows its own notice once. Turning it off records `turnedOff`, and the Kit never turns it on again.

**Tests on copies.** Never the live server or a live Kit.
- Existing: `STTARK_KIT_DIR`, `STTARK_KIT_LOG`, `STTARK_WAIT_DRY`, `STTARK_NOTIFY_DRY`, `STTARK_CLAUDE_KIT_TEST`.
- New: `STTARK_PHONE_URL` (a local server), `STTARK_PHONE_KEY` (a key file in the test folder, not the Keychain), `STTARK_PHONE_DRY=1` (builds and logs snapshots, connects to nothing), `STTARK_EFFORT_DRY=1` (`--set` writes Manual and logs, sends nothing).
- `tools/phone-test.swift`: builds snapshots and the archived list from sample state in a temp folder. It plants marker words in transcripts, prompts, paths (archived folder paths included), wait targets, the Reach me by settings and the names of idle builders, and fails if any marker is in the JSON. It writes the fixture the server and the pages test against. It runs every `KitActions` function on copies with the dry variables, including a gone wait, an archived session, an effort change while waiting, and `unarchive` with `STTARK_WAIT_DRY=1`. It talks to a local copy of the server with a test database.
- Server: `vitest` for linking, the signed challenge, ownership (one person cannot act on another's Mac), the action allowlist, offline and timeout, append-only records and their expiry, the push skip rules, roster removal, and a schema that refuses extra fields. Local runs use `DEV_FAKE_USER`, as Building does, and a stand-in push service (`tools/push-sink.mjs`) that decrypts each push.

**What's new note** (`whats-new/kit-on-your-phone.md`, with `kit-on-your-phone.png` and `-dark.png`, a crop of the phone screens at most 880 by 560 at 2x):

    # Your sessions on your phone

    **Icon:** iphone

    **Kind:** New

    You can see your sessions on your phone and act on them, also when you are away from this Mac.

    - To start, click the Kit's notice, or click Link this Mac in Settings, then sign in with Google.
    - On your phone, open building.sttark.com/kit, add it to the Home Screen, and turn on notices.
    - When a session needs you for 10 minutes and you are away, your phone gets one notice.

    ![The Kit on a phone: sessions in groups, one session with Stop watching, and the usage bars.](kit-on-your-phone.png)

Run `python3 tools/whats-new.py check` and `ste` on it, and check the words against the code.

## 9. Build steps

Sizes: S is about half a day, M about one day, L two to three days.

| # | Step | Size | Needs | Worktree |
|---|---|---|---|---|
| 1 | Contract: `phone/asyncapi.yaml` for `/mac` and `/live`, the snapshot JSON Schema v1 (no extra fields, length caps), the archived list schema, the result reasons | S | | main |
| 2 | Clickable prototype from the mockup: every state (Mac away, two Macs, action sending, gone, signed out, notices off), phone and desktop width, tried on a phone | S | 1 | A |
| 3 | Kit: `KitActions`, the window calls it, origin words in Swift and the two hooks, `STTARK_EFFORT_DRY`. The window works as before | S | | B |
| 4 | Kit: snapshot builder and `tools/phone-test.swift` (marker test, fixture) | S | 1 | C |
| 5 | Server base in `phone/`: Astro SSR, Google sign-in and sessions and roster sync (copied from Building), the SQLite schema with append-only records, `/healthz`, the shared style file, page check and app review | M | 1 | D |
| 6 | Hosting: the box from `phone/ansible`, `phone-deploy.yml`, a blank `/healthz` live at kit.sttark.com | S to M | | E |
| 7a | Server: link pages, the signed challenge, removal, the Macs page | M | 5 | D |
| 7b | Kit: the key, the link notice, the Settings box, the socket, reconnect, `bye`, `watching` | M | 3, 4 | B |
| 8 | Phone pages: Sessions, Archived, One session, Usage, Menu and Macs, Macs away; first from the fixture and a fake Mac script, then live | L | 2, 4, 5 | A |
| 9 | Actions end to end: forward, timeout, records with before and after, the list on the session page; on the Mac, `gone` and `not_now`, log lines, the Events page | M | 7a, 7b, 8 | D |
| 9b | Archived: `archived.json` writer and `--archived` in effort-hook.py, `wait.py --unarchive`, `KitActions.unarchive`, `want_archived` and `archived_delta` on both ends, the Archived tab live | M | 7a, 7b, 8 | F |
| 10 | Web Push: manifest and icons (sttark-docs icon script), service worker, turning notices on inside the installed app, the VAPID sender and its skip rules; on the Mac, reminder routing and `reach_sent` | M | 7a, 7b | C |
| 11 | Docs: README parts, DESIGN-DECISIONS rows, the What's new note with light and dark pictures, the STE check | S | 9, 10 | main |
| 12 | Try it: local server and a test build on copies. Then a person on the live server, with a test build run from `build/` (it does not take over the login item), one iPhone and one Android phone. Then merge the Kit change, which releases to every Mac | S | 11 | main |

**At the same time.** Step 1 first; it is small. Then steps 2, 3, 4, 5 and 6 in five worktrees. Then 7a, 7b and 8 at once. Then 9, 9b and 10 at once. Then 11 and 12. The longest chain is 1, 5, 7a, 9, 12. About 10 days of agent work, about a week from start to release.

## 10. Needs a person

1. A frontier-account Google Cloud project owner: add `https://kit.sttark.com/auth/callback` to the shared Workspace sign-in client, and give its id and secret to the Kit repo's production environment.
2. A Workrouter admin: an org-sync key for the Kit.
3. A Kit repo admin: make the `production` environment, set `DEPLOY_SSH_KEY` and the VAPID keys, and put the VAPID break-glass copy in Secret Manager.
4. A Linode admin: a short-lived Linode token for one `phone-provision` run, revoked after.
5. sttark-docs: the Kit's icon in the icon script, and the row in the guide's App icons table. A candidate is Lucide `inbox`.

Money: the Linode, $5 a month.

## 11. Test these first

- Google sign-in inside an iPhone Home Screen web app. Its storage is separate from Safari, so the sign-in must finish inside the installed app. Try it on a blank page in step 6.
- Turning notices on in the installed app, and a push arriving with the app closed, on iPhone and Android.
- A Secure Enclave key that keeps working across Kit updates (the same certificate signs each release).
- The socket on plant Wi-Fi, a hotel network and cell data, and the reconnect after sleep.
- Whether the session list gives an archive time, and whether it accepts `statuses=archived`. The code already sends `statuses=active&statuses=paused` (`open_chats()`), so `statuses=archived` is likely to work. No code reads an archive time today, only `last_event_at`, so `archived_at` falls back to `last_event_at` until a response shows a better field.

## 12. Phone layout

The phone is used one-handed, often while walking. Two of the app guide's rules are set aside on the phone for that reason:

- **Tabs in a bottom tab bar**, within thumb reach: **Sessions**, **Archived**, **Usage**. The Sessions tab shows the Needs you count as a badge. The guide's tabs under the top bar stay the rule for desktop pages.
- **A ↗ button on each session row** (Sessions, Archived, and the held rows on Usage) opens that session in the Claude app with one tap. Its accessible name is "Open in Claude". A tap on the rest of the row opens the session's own page, as the guide says. A builder's line under its lead has no ↗: its page is one tap away and has Open in Claude first.

Everything else follows the guide: the black top bar with the Sttark mark, "Claude Kit", search and Menu; groups with their icon, count and time label; the most urgent group first; one green button per page (Open in Claude on a session page); explanations behind an ⓘ.

| Tab | What it shows |
|---|---|
| Sessions | The four groups (Needs you, Claude working, Waiting on someone else, Held at usage limit), each with its blocks: a lead with its builders under it, one line each, or a session that is alone. A block shows once, in the group of its most urgent session (needs you, working, held, waiting, idle), and a heading counts its blocks; under Needs you, each session that needs the person. The agents of a row fold into one line, closed at first. Then Idle with a message (an idle session with a message kept in the Kit; its page shows the messages under Open in Claude), then "Macs away"; a compact 5-hour and weekly strip above the tab bar |
| Archived | Archived sessions, newest first (section 13). The top bar's search finds them with every other session (section 15) |
| Usage | The 5-hour and weekly bars with reset times and the 60% and 80% marks, the held sessions and when each goes on, and By session: each session's share of your use in a period (section 14) |

![The phone screens with sample data: Sessions, One session (a lead with its builders), Usage and Archived, with the bottom tab bar](screens.png)

Dark mode: `screens-dark.png`. Both are from the sample server (`npm run sample`).

## 13. Archived sessions

The phone and the Mac window both list archived sessions, so a person can find an old session and bring it back.

**The source.** The account's list of sessions (`GET /v1/code/sessions?limit=100`, `all_chats()` in `Resources/hooks/effort-hook.py`), the ones with `status == 'archived'`, without runs of a scheduled task (`trigger_id`, or a tag that starts with `routine`, as `app_list()` drops them). `keep()` reads the newest 5 pages every 15 seconds while the server runs, and every 10 minutes it has `effort-hook.py --archived` read all pages beside it. A Mac with no server runs that one every 10 minutes and when an Archived page opens. The Kit keeps every archived session that a read showed in `archived-known.json`, and makes `archived.json` in its folder from that when something changes. The window's Archived page and the phone part both read `archived.json`.

**When one leaves.** A session leaves the list only when it is deleted, brought back, in an open wait, or its conversation is gone from the Mac. That a read does not show it is no proof: the read can fail, stop early, or not go back far enough. So the Kit then reads that one session, and takes it off when the answer is that it is gone or not archived.

**`archived.json`.** `{at, rev, items: [{cse, title, folder, transcript, archived_at, url}]}`. `folder` and `transcript` are full paths and stay on the Mac. `rev` is a hash of the items as the phone sees them. `archived_at` is the API's archive time if it gives one, else `last_event_at` (archiving writes an `end_session` event with reason `archived`).

**Which sessions are listed.** A session is listed only when it is archived, is not a run of a scheduled task, its conversation is on this Mac, and it has no open Kit wait. A session with an open wait shows under "Waiting on someone else", so a session is never in two lists.

**What goes up, and when.** The snapshot carries only `archived_rev` and `archived_count`. The Kit makes the rev itself from the items it sends (after it drops a session that has a wait, or that the Claude app lists again), so the rev always names the list sent, whatever `archived.json`'s own rev covers. The full list goes up only when the server asks with `want_archived {have}`, which it sends when a phone opens the Archived tab, or the search on Sessions, and its copy is older than the Mac's `archived_rev`. After that, the Mac sends changes as `archived_delta {base, rev, add, remove}` (`remove` is a list of `cse`). When the server does not have `base`, it asks for the full list again.

**How long a list can be.** A list holds every archived session of the Mac, at most 5,000. That one limit is only a safety stop, and it is one number in three places that the tests compare: `schema/archived.v1.json`, `MAX_ARCHIVED` in `src/view/model.ts` (the server and the pages) and `Phone.maxArchived` on the Mac. An item is about 190 bytes, and can be over 600, so a long list does not fit in the 1 MiB that one message can have. Then it goes up in parts: `archived` with the newest sessions, then an `archived_delta` from each part to the next, until the rev is the snapshot's. A server from before this took 200 and refuses a whole snapshot whose `archived_count` is over that. So the server names `long_archived` in `welcome` (`takes`), and a Mac sends its newest 200 to a server that does not. Each item sent:

| Field | What it is |
|---|---|
| `cse` | Remote Control id (the claude.ai session) |
| `title` | The session name, cut to 160 characters |
| `folder` | The working folder's own name only (for example `src`), never a path |
| `archived_at` | When it was archived (or its last event, as above) |
| `url` | The claude.ai link that Open in Claude uses |

**The action.** `unarchive {cse}`, with the other actions on both sockets. A new `wait.py --unarchive <cse> [--by phone]` builds the facts from `archived.json` and calls the existing `bring_back(w, None)`: it skips the archive step, takes `keep.lock`, writes the `bridge-session` line with `point_at()` at `waiting_since_reply()`, starts `claude --resume <conversation> --remote-control` in a `kit-` screen in its folder, and adds it to `keep.alone`. The one change to `bring_back`: the prompt may be empty (no first message is typed). Claude Code unarchives the same link, so the person's link and the phone's ↗ keep working, and the session joins the normal groups in the next snapshot. `KitActions.unarchive(cse:by:)` runs it for the window and for the phone. The log line is `wait ... brought back from the archive (phone)`. After it runs, the Kit writes `archived.json` again.

Results:
- `ok`: started again on the same link.
- `gone`: "It is not archived now. It is in your list."
- `not_here`: "Its conversation is not on this Mac, so this Mac cannot bring it back."

**Never leaves the Mac.** The saved conversation, the `transcript` and `folder` paths, transcript text and prompts.

**On the server.** Table `archived`: one row per Mac with its `rev` and list, replaced at each update, deleted with the Mac.

**On the phone.** The Archived tab sends `open_archived`, and so does Sessions while its search shows (section 15); the server answers with `archived {mac, rev, items}` from its copy and asks the Mac for a newer one if needed. `open_archived` says which lists the page holds (`have`, each Mac's rev): the server sends no list that the page has, and then only the changes, as `archived_delta`. A page has the lists from its HTML on the Archived tab and in an open search, the one session on the page of an archived session, and none on any other page. A long list goes to the page compressed, on the socket as in the HTML. The tab draws the 100 newest rows, each day with its full count, and more as the person scrolls near the end (or presses **Show more**); the way back to the tab keeps the place. The tab has no search of its own: the top bar's search finds archived sessions with every other session. Rows show the name and when archived, with the ↗ button. A tap on a row opens its page with **Unarchive** and **Open in Claude**.

## 14. Usage by session

The Mac window's Usage page and the phone's Usage tab show how much of the person's Claude Code use each session took, so they can see which work fills the limit.

**The source, on the Mac.** `Resources/hooks/usage-scan.py` reads each session's record in `~/.claude/projects` and its agents' records, a little at a time (it keeps, for each file, its size, time and how far it was read). Each reply counts once, at its model's API price for each kind of token, because the limit also counts a larger model as more use. A share is a session's part of the person's use in the period, never a percent of the limit: Anthropic gives only the total percent, and the page says so. Use in the Claude app or on other computers is not in it.

**What goes up.** Only after `want_usage {period}`: `usage` (`schema/usage.v1.json`), for one period: `today`, `7d`, `30d` or a range of days (`2026-11-02..2026-11-09`), the days it covers, when it was made, the totals (sessions, tokens, the agents' share, the use in dollars at API prices), at most 100 rows (biggest share first), and the rest together. Each row: the session's name (cut to 160), its Remote Control id (or null: a session only on that Mac, the Kit's own checks, runs in temporary folders), its share and the part its agents did (percent of the person's use), when it was last active, and how many agents it started.

**Human work.** A Kit that knows it also sends an estimate of what the same work takes people. The scanner counts the hours Claude was at work in each session (its agents too: model replies and tool runs; waits do not count: for the person, at the usage limit, for checks and timers), then counts each hour as the hours a person needs for that kind of work. The factor for each kind (software, design, browser and admin, small or mixed) lives only in the scanner and goes up in the list, so the note on the page never has a fixed number. All of these are optional, so a list from an older Kit, or one the server kept from before, still passes and shows as before: `total.human_hours`, each row's `human_hours`, `more.human_hours` (hours, to 0.1), and `factors` (at most 8: each kind's `name` and `x`, the hours a person needs for each hour Claude was at work on it). The page shows, under the totals, "Human work ≈ 1 person for 4.7 months · ≈ 20 people full time over these 7 days" with an ⓘ that opens the note in place, and ends each row's line with "· ≈ 1 person for 2.5 days". The Mac window says the same words by the same rule: `src/view/human.ts` here, with the same examples in the tests on both sides.

**Leads and their builders.** A server that takes `usage_blocks` (`welcome`, `takes`) gets the list in blocks, as the Sessions tab shows them: each lead with its builders is one row, and a session with no lead and no builders is a row as before. The Mac works out the blocks from the Kit's `builders` records (`SessionUsage.tree()`): each builder goes under the highest lead above it, so a builder of a builder goes under the top lead too. A builder that is done or archived still goes under its lead, because use is history. Records that make a loop put all of the loop under one of it, so each session is in one place only. A lead with no use in the period, or one that is not in the scan, still heads its block. The rows are in the order of the block's total, biggest first, at most 100. A lead's row has the block's total in `share`, `agent_share`, `agents`, `human_hours` and `last_active` (its newest reply), with the lead's name and link, and two more fields:

| Field | What it is |
|---|---|
| `own_share` | The lead's own part of `share`; 0 when the lead had no use in the period |
| `builders` | Its builders with use in the period, the biggest first, each with its full `title`, its `work` (its name under its lead, without its lead's name), `cse`, `share`, `agent_share`, `last_active`, `agents` and `human_hours` |
| `builders_more` | How many of its builders did not fit: a list holds at most 100 builder lines in all, the biggest blocks first. Their share is in `share` only |

`total.sessions` and `more.sessions` still count sessions, so the top line says the same as before ("21 sessions · ..."). A server from before this does not name `usage_blocks`, and gets each session as a row of its own, as before. The page draws a lead's row as a session's row, with the block's numbers, then one line under it, "3 builders", closed at first, that opens them in place, as the agents of a row do on Sessions. Open, it shows the lead's own part first, "The lead itself" with its share (only when the lead had use: a line of 0% tells nothing), then each builder by its work, with its share, a thin bar on the same scale and its ↗. The phone keeps each open fold (`u-<mac>-<cse>` in the folds cookie), as it keeps the agents' folds. A list with no block fields draws as before.

**Never leaves the Mac.** Paths and folder names of sessions, prompts, replies, record lines, model names and the tokens of each session.

**The flow.** The Usage tab sends `open_usage {period}` when it opens, shows again, changes its period, and every minute. The server answers with each Mac's kept list for that period (`usage {mac, list}`), and sends `want_usage {period}` to each live Mac (at most once for a period in 10 seconds). The Mac answers with `usage`; the server keeps it and sends it to the person's pages that show that period. A Mac that connects while a page shows Usage is asked at once. A Mac that is away shows its last list for the period, "As of" its time, in gray. A Kit from before this list never answers; the page says so after 15 seconds.

**On the server.** Table `usage_lists`: one row per Mac and period, replaced at each update, only the newest range of days per Mac, deleted with the Mac.

## 15. One search

The window and the phone have one search each, over every session, so a person finds a session without knowing its group or whether it is archived.

**Where.** On the phone, the top bar's Search on every page opens Sessions with the search field (`/?find=1`); the Archived tab has none of its own. In the Mac window, **Search sessions** sits at the top right of every page.

**What it finds.** Each word typed must be in what the device knows of a session, in any order, with case and accents ignored: its name, its lead's name when the lead goes up, the words on its row, its folder's own name (`rows[].folder`), its Mac's name, what each wait is for, why then and from whom, what each of its agents does (`rows[].agents[].task`), its last check-in and its kept messages; for an archived session, its name, its folder and its Mac's name. The window matches the same fields from the Mac's own data, except its agents' tasks, plus an archived session's summary of its last turn (`doing`, which stays on the Mac). Prompts and replies are never searched: the Kit keeps none for this, and none goes up.

**What it shows.** The groups of Sessions, with the same blocks, each with its count, then **Archived**, every Mac's archived sessions, newest first, each with the day and time. A Mac that is away has its rows in their groups too, in gray, as of its last list. A builder whose lead does not match is a row of its own, with its whole title. Of the archived sessions found, the 100 newest show at first and more on scroll, as on the Archived tab; the count is of all. A row opens the session's page (`?from=search`), whose way back returns to the search with its words (the page's script goes back in the history when the page before is Sessions). Nothing matches: "No session matches" and what the search looks at. It never says more than that: while a Mac's archived list is on its way, the page says so and not that nothing matches, and for a list that holds only the newest sessions (a Kit from before `long_archived`, or a list at the limit) it says how many it looks at.

**The data.** The rows are in each snapshot already. The archived lists come with `open_archived`, which the Sessions page sends once a connection while its search shows, as the Archived tab does; the server then sends each change. The phone searches its own copy as each key is typed: no message per key. With 3,000 archived sessions, a key and the Archived tab stay quick on a phone (`test/archived-speed.mjs` measures both).

## Appendix: the two sockets

Every message is `{event, success, payload}`. Linking comes before `/mac`, over HTTP: `POST /api/mac/link` and `GET /api/mac/link/<poll>` (`schema/link.v1.json`).

| Socket | From | Event | Payload |
|---|---|---|---|
| `/mac` | server | `challenge` | `nonce` |
| `/mac` | Mac | `auth` | `mac`, `sig`, `kit` |
| `/mac` | server | `welcome` | `phones` (how many can get a push), `watching`, `takes` (what this server takes beyond the first version of the messages, today `builders`: `rows[].under`, `rows[].idle_builders` and the rows of idle leads; and `usage_blocks`: a `usage` whose rows are blocks, with `rows[].own_share`, `rows[].builders` and `rows[].builders_more`, section 14; and `long_archived`: an archived list of over 200 sessions, section 13) |
| `/mac` | Mac | `snapshot` | as in section 3 |
| `/mac` | server | `want_archived` | `have` (the rev the server holds, or null) |
| `/mac` | Mac | `archived` | `rev`, `items` (section 13); a long list goes on in `archived_delta` |
| `/mac` | Mac | `archived_delta` | `base`, `rev`, `add`, `remove` |
| `/mac` | server | `want_usage` | `period` (`today`, `7d`, `30d`, or `first..last`) |
| `/mac` | Mac | `usage` | `v`, `period`, `from`, `to`, `at`, `total`, `rows`, `more`, from a Kit with the human work estimate `factors` and the `human_hours` fields, and to a server that takes `usage_blocks` each lead's `own_share`, `builders` and `builders_more` (section 14) |
| `/mac` | server | `watching` | `on` |
| `/mac` | server | `phones` | `phones` (how many can get a push, when it changes after `welcome`) |
| `/mac` | server | `action` | `id`, `act`, `args`, `by` (email, name) |
| `/mac` | Mac | `result` | `id`, `reason` (`ok`, `gone`, `not_now`, `not_here`, `bad`), `words`, `before`, `after` |
| `/mac` | Mac | `remind` | `cse`, `waiting_since`, `title`, `why` |
| `/mac` | Mac | `bye` | `why`: `sleep`, `quit` or `update` |
| `/mac` | Mac | `unlink` | |
| `/mac` | server | `error` | `code` (`bad_message`, `old_version`, `too_fast`), `words`; the socket closes after `old_version` |
| `/live` | phone | `hello`, `visible` | `visible` |
| `/live` | server | `macs` | each Mac: id, name, state, last seen |
| `/live` | server | `snapshot` | `mac`, the snapshot |
| `/live` | phone | `open_archived` | `have` (the `mac` and `rev` of each list the page holds) |
| `/live` | server | `archived` | `mac`, `rev`, `items` |
| `/live` | server | `archived_delta` | `mac`, `base`, `rev`, `add`, `remove` (to a page that holds `base`) |
| `/live` | phone | `open_usage` | `period` |
| `/live` | server | `usage` | `mac`, `list` (a Mac's `usage`, new or the server's copy) |
| `/live` | phone | `action` | `id`, `mac`, `act`, `args`, `basis` |
| `/live` | server | `action_result` | `id`, `reason` (also `offline`, `timeout`, `denied`), `words` |
| `/live` | server | `record` | a new change record for the session that is open |
| `/live` | server | `error` | `code`, `words` |

`success` is true, except on `error` and on a `result` or `action_result` whose reason is not `ok`. Times are Unix seconds.

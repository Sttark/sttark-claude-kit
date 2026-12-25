// The phone pages as HTML: Sessions, One session, Archived and an archived
// session, Usage, a Mac's page and Menu. The server draws a page with
// these from the last snapshots, and the browser draws it again with the
// same functions when /live sends something new, so the two never differ.
// Every word from a Mac goes through esc(). Layout, words and behavior
// follow the clickable prototype the owner approved (see phone/README.md).
import { ic, type IconName } from '../lib/icons.ts';
import { agentsNow, blocksOf, countIn, idleWords, nameOnly, repliedOf, says, stateCounts, timeOf, type Block } from './blocks.ts';
import {
  FALLBACK_WORDS,
  GROUPS,
  LEVELS,
  REACH_WAYS,
  STATE_WORD,
  agentCounts,
  agentFold,
  agentRuns,
  agentsListed,
  alertsOn,
  alsoBuilders,
  archivedComing,
  archivedCut,
  archivedOf,
  awayMacs,
  findArchived,
  findRow,
  finishedCount,
  followedRange,
  isLive,
  leadsIn,
  levelLabel,
  limitChoices,
  limitNote,
  limitValue,
  liveMacs,
  liveRows,
  macById,
  multi,
  noticesOf,
  periodOf,
  rowsOf,
  searchAll,
  sessionLink,
  tzOf,
  usageBlocks,
  usageFold,
  waitsInWords,
  type Agent,
  type EffortRange,
  type Group,
  type Kit,
  type MacInfo,
  type Notices,
  type Placed,
  type PlacedArchived,
  type Result,
  type Row,
  type Snapshot,
  type Ui,
  type UsageList,
  type UsagePick,
  type UsageRow,
  type UsageView,
  type Wait,
} from './model.ts';
import { ago, clock, dayKey, dayLabel, dayWords, span, until, when, whenFull } from './time.ts';
import { humanNote, peopleWords, personWords } from './human.ts';

export type View =
  | { page: 'sessions' }
  | { page: 'session'; cse: string; from: string }
  | { page: 'archived' }
  | { page: 'archived-item'; cse: string; from?: string }
  | { page: 'usage'; usage?: UsageView }
  | { page: 'mac'; id: string }
  | { page: 'menu' };

export type Drawn = {
  /** The page's name in the tab title ("Page · Claude Kit · Sttark"). */
  title: string;
  html: string;
  /** Which of the three tabs is current. */
  tab: 'sessions' | 'archived' | 'usage' | null;
  /** 404 when the thing the address names is not there. */
  status: number;
};

export const esc = (s: unknown) =>
  String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c]!);
const enc = encodeURIComponent;
const lowerFirst = (t: string) => (/^[A-Z][a-z]/.test(t) ? t[0].toLowerCase() + t.slice(1) : t);
const noStop = (t: string) => t.replace(/[.\s]+$/, '');
const L = (k: Kit, path: string) => k.base + path;
/** A limit's name in a sentence: "5-hour limit", "weekly limit". */
const limitName = (name: string) => {
  const n = lowerFirst(name.trim());
  return /limit$/i.test(n) ? n : `${n} limit`;
};

// ---------- links ----------

/** A session's own page; from says where its way back goes. */
export const sessionHref = (k: Kit, cse: string, from = 'sessions') => L(k, `/s/${enc(cse)}${from && from !== 'sessions' ? `?from=${enc(from)}` : ''}`);
const backOf = (k: Kit, from: string): { href: string; label: string; tab: Drawn['tab'] } => {
  if (from.startsWith('mac:')) {
    const id = from.slice(4);
    return { href: L(k, `/mac/${enc(id)}`), label: macById(k, id)?.name ?? 'Mac', tab: 'sessions' };
  }
  if (from === 'usage') return { href: L(k, '/usage'), label: 'Usage', tab: 'usage' };
  if (from === 'archived') return { href: L(k, '/archived'), label: 'Archived', tab: 'archived' };
  // what a search found, on Sessions: back goes to it (the page's script goes back in the history, to the words typed)
  if (from === 'search') return { href: L(k, '/?find=1'), label: 'Search', tab: 'sessions' };
  return { href: L(k, '/'), label: 'Sessions', tab: 'sessions' };
};
const crumbs = (href: string, label: string) => `<nav class="crumbs" aria-label="Back"><a href="${esc(href)}" data-act="back">${ic('chevron-left')}${esc(label)}</a></nav>`;
const openLink = (url: string, cls: string, words: boolean) =>
  words
    ? `<a class="${cls}" href="${esc(url)}" target="_blank" rel="noopener" data-k="open">${ic('arrow-up-right')}Open in Claude</a>`
    : `<a class="btn quiet icon" href="${esc(url)}" target="_blank" rel="noopener" aria-label="Open in Claude">${ic('arrow-up-right')}</a>`;

// ---------- small parts ----------

/** An ⓘ and its note, which opens in place under what it explains. */
const infoBtn = (ui: Ui, key: string, label: string) =>
  `<button type="button" class="info-btn" data-act="info" data-key="${esc(key)}" data-k="info:${esc(key)}" aria-expanded="${ui.notes.includes(key)}" aria-controls="note-${esc(key)}" aria-label="${esc(label)}">${ic('info')}</button>`;
const noteHtml = (ui: Ui, key: string, text: string) =>
  `<div class="note" id="note-${esc(key)}"${ui.notes.includes(key) ? '' : ' hidden'}>${esc(text)}<button type="button" class="x" data-act="info" data-key="${esc(key)}" aria-label="Close">${ic('x')}</button></div>`;

/** The answer to an action: its first sentence bold, the rest after it.
 *  Only the words the server sent (the Mac's, or the server's for offline,
 *  timeout and denied), so the page never claims what the Mac did not. */
export function resultHtml(r: Result): string {
  const kind = r.reason === 'ok' ? 'ok' : r.reason === 'gone' || r.reason === 'not_now' || r.reason === 'not_here' ? 'nochange' : 'fail';
  const icon: IconName = kind === 'ok' ? 'check' : kind === 'nochange' ? 'info' : 'circle-alert';
  const words = (r.words || FALLBACK_WORDS[r.reason]).trim();
  const m = words.match(/^(.+?[.!?])(\s+[\s\S]*)?$/);
  const head = m ? m[1] : words;
  const rest = m?.[2] ?? '';
  return `<div class="note result ${kind}" role="status">${ic(icon)}<div><b>${esc(head)}</b>${esc(rest)}</div><button type="button" class="x" data-act="clear-result" aria-label="Close">${ic('x')}</button></div>`;
}
const resultAt = (ui: Ui, scope: string, sec: Result['sec']) => (ui.result && ui.result.scope === scope && ui.result.sec === sec ? resultHtml(ui.result) : '');

/** An action button: "Sending..." while its answer is out. */
function actBtn(ui: Ui, key: string, label: string, attrs: string, cls = 'btn ghost'): string {
  const sending = ui.sending === key;
  const busy = !!ui.sending;
  return `<button type="button" class="${cls}${sending ? ' sending' : ''}" data-k="${esc(key)}" ${attrs}${busy ? ' aria-disabled="true"' : ''}>${sending ? 'Sending...' : esc(label)}</button>`;
}

const chip = (cls: string, words: string) => `<span class="chip${cls ? ' ' + cls : ''}">${esc(words)}</span>`;

// ---------- rows and groups ----------

/** A row's time in a block of the group `g`: the time only, while that
 *  group's heading says what it is; else with its word, "idle 2 hr" for an
 *  idle lead under Claude working. On a phone the word of a row of two lines
 *  is over its time, which leaves the width to the name. */
function rowTime(row: Row, g: Group, now: number, tz: string, late: boolean): string {
  const t = timeOf(row, now, tz);
  const word = t.word && (row.group !== g || nameOnly(row)) ? `<span class="t-word">${t.word} </span>` : '';
  return `<span class="time${late ? ' late' : ''}">${word}${esc(t.time)}</span>`;
}

function rowSub(k: Kit, p: Placed, now: number): string {
  const { row, mac, snap } = p;
  let out = '';
  if (row.sub_warn) out += `<span class="warn">${esc(row.sub_warn)}</span> · `;
  if (multi(k)) out += `<span class="mac">${esc(mac.name)}</span> · `;
  // first, so the line's end never cuts it: the person answered it, so it no longer reads as open
  const rep = repliedOf(row);
  if (rep) out += `<span class="rep">You replied ${esc(whenFull(rep, now, snap.mac.tz))}</span> · `;
  // an idle lead has no words of its own, so nothing follows its Mac's name
  return row.sub ? out + esc(row.sub) : out.replace(/ · $/, '');
}

/** The latest progress check-in of a working row, or null: the Kit writes
 *  one every 15 minutes while the work runs, and drops it when the work ends. */
const checkinOf = (row: Row) => (row.group === 'working' && row.checkin?.note ? row.checkin : null);
/** "Check-in 12 min ago", "Check-in just now". */
const checkinAge = (at: number, now: number) => (now - at < 60 ? 'Check-in just now' : `Check-in ${span(now - at)} ago`);
/** After the name of a session whose alerts are off: a bell with a line
 *  through it, with its words for screen readers. */
const ALERTS_OFF = `<span class="alerts-off">${ic('bell-off')}<span class="vh">Alerts off</span></span>`;
/** On a builder's line: a bell while its alerts are on. Every session starts
 *  with them off, so a mark for off on each line would hide the others. */
const ALERTS_ON = `<span class="alerts-on">${ic('bell')}<span class="vh">Alerts on</span></span>`;

// ---------- agents ----------
// A session's agents, as the Mac window lists them under its row: one step
// in, behind a thin line; a running one with a blue dot, in ink; a finished
// one with a check, in steel.

/** An agent's time, as the Mac window says it: long ("running 6 min",
 *  "done 12 min ago", "ended") and short for a phone's narrow line ("6 min",
 *  "12 min ago"), where the dot or the check says which. */
export function agentTime(a: Agent, now: number): { long: string; short: string } {
  if (a.state === 'ended') return { long: 'ended', short: 'ended' };
  if (a.state === 'running') {
    const w = ago(now - a.started);
    return w === 'just now' ? { long: 'started just now', short: w } : { long: `running ${w}`, short: w };
  }
  if (a.done == null) return { long: 'done', short: 'done' };
  const w = ago(now - a.done);
  return w === 'just now' ? { long: 'done just now', short: w } : { long: `done ${w} ago`, short: `${w} ago` };
}

/** One agent: its mark, what it does (its type when it had no task), its
 *  type in steel (on a phone only a fork's: the task needs the room), its
 *  effort as the session rows show theirs, and its time. */
function agentLine(a: Agent, now: number): string {
  const runs = agentRuns(a);
  const t = agentTime(a, now);
  const fork = a.type.toLowerCase() === 'fork';
  return (
    `<li class="agl${runs ? '' : ' fin'}"><span class="ag-mark">${runs ? '<span class="dot"></span>' : ic('check')}<span class="vh">${runs ? 'Running' : 'Finished'}:</span></span>` +
    `<span class="ag-task">${esc(a.task || a.type)}</span>` +
    (a.task ? `<span class="ag-type${fork ? ' fork' : ''}">${esc(a.type)}</span>` : '') +
    (a.level ? `<span class="lvl">${esc(levelLabel(a.level))}</span>` : '') +
    `<span class="ag-time"><span class="long">${esc(t.long)}</span><span class="short">${esc(t.short)}</span></span></li>`
  );
}

/** Under a row on a list: its agents in one line, "3 agents running · 23
 *  finished", closed at first, which opens them in place. Its button is
 *  beside the row's link, never in it. */
function foldedAgents({ row, mac }: Placed, now: number, ui: Ui): string {
  const all = row.agents ?? [];
  if (!all.length) return '';
  const open = ui.folds.includes(row.cse);
  // two Macs can each have the session, so its id alone names no list
  const id = esc(`ag-${mac.id}-${row.id}`);
  return (
    `<button type="button" class="ag-fold" data-act="fold" data-cse="${esc(row.cse)}" data-k="${esc(`fold-${row.cse}`)}" aria-expanded="${open}" aria-controls="${id}">` +
    `${ic(open ? 'chevron-down' : 'chevron-right')}<span>${esc(agentFold(all))}<span class="vh">, ${esc(row.title)}</span></span></button>` +
    `<ul class="ag-lines" id="${id}" aria-label="Agents"${open ? '' : ' hidden'}>${all.map((a) => agentLine(a, now)).join('')}</ul>`
  );
}

/** On the session's page: every agent, running first; more than
 *  AGENTS_INLINE finished fold into one line, "8 finished agents", that
 *  opens them in place. */
function agentsHtml(row: Row, now: number, ui: Ui): string {
  const all = row.agents ?? [];
  if (!all.length) return '';
  const open = ui.agentsOpen;
  const l = agentsListed(all);
  const lines = (list: Agent[], attrs = '') => `<ul class="ag-list"${attrs}>${list.map((a) => agentLine(a, now)).join('')}</ul>`;
  let body = l.running.length ? lines(l.running) : '';
  if (l.fold !== null) {
    body += `<button type="button" class="ag-fold" data-act="agents" data-k="agents" aria-expanded="${open}" aria-controls="ag-fin">${ic(open ? 'chevron-down' : 'chevron-right')}${finishedCount(all)} finished agents</button>`;
  }
  if (l.finished.length) body += lines(l.finished, l.fold === null ? '' : ` id="ag-fin"${open ? '' : ' hidden'}`);
  return (
    `<section class="sec" aria-labelledby="ag-h"><div class="sub-h"><h2 class="l" id="ag-h">Agents</h2><span class="ag-n">${esc(agentCounts(all))}</span></div>` +
    `<div class="ag-lines">${body}</div></section>`
  );
}

// ---------- builders ----------

/** A session's state as a mark: its group's icon, with its words for screen
 *  readers, so color is never alone. */
const stateMark = (g: Group) => {
  const x = GROUPS.find((y) => y.key === g)!;
  return `<span class="st-mark ${g}">${ic(x.icon)}<span class="vh">${esc(x.label)}:</span></span>`;
};

/** A builder under its lead, on one line: its state's mark, its work, why it
 *  needs the person or the start of its latest check-in, its agents that run
 *  now and its time, and a bell only while its alerts are on. `g`: the group
 *  its block shows in. On a phone the state is the mark alone. */
function builderLine(k: Kit, p: Placed, g: Group, from: string, now: number, stale: boolean): string {
  const { row, snap } = p;
  const tz = snap.mac.tz;
  const t = timeOf(row, now, tz);
  const word = row.group !== g ? t.word : '';
  const w = says(row, now, tz);
  // with no words, its state in one, where its time does not say it
  const none = row.group === 'working' ? 'Working' : '';
  const long = w.long || (word ? '' : none);
  const short = w.short || none;
  const agents = agentsNow(row);
  return (
    `<li><a class="bl" href="${esc(sessionHref(k, row.cse, from))}" data-k="${esc(`row-${row.cse}`)}">${stateMark(row.group)}<span class="bl-work">${esc(row.under?.work ?? row.title)}</span>` +
    `<span class="bl-says${row.group === 'needs_you' || row.sub_warn ? ' warn' : ''}"><span class="long">${esc(long)}</span><span class="short">${esc(short)}</span></span>` +
    (agents ? `<span class="bl-n">${agents}<span class="vh"> running</span></span>` : '') +
    `<span class="time${row.late && !stale ? ' late' : ''}">${word ? `<span class="long">${word} </span>` : ''}${esc(t.time)}</span>` +
    `${alertsOn(row) ? ALERTS_ON : ''}</a></li>`
  );
}

// ---------- the list ----------

/** One block: the lead's row (or a session that is alone), its agents folded
 *  into one line, then its builders one step in, behind a thin line, and how
 *  many more are idle: only their count goes up, so those are plain words. */
function blockHtml(k: Kit, b: Block, from: string, ui: Ui, stale: boolean): string {
  const { row, snap } = b.lead;
  const now = stale ? snap.at : k.now;
  const lvl = row.group === 'working' && row.session?.level ? `<span class="lvl${row.session.manual ? ' manual' : ''}">${esc(levelLabel(row.session.level))}</span>` : '';
  const off = alertsOn(row) ? '' : ALERTS_OFF;
  const ck = checkinOf(row);
  const sub = rowSub(k, b.lead, now);
  const idle = idleWords(row.idle_builders);
  // a builder on a row of its own: its work is the end of its title, so the title has two lines
  const whole = row.lead || row.under ? ' whole' : '';
  return (
    // a Mac's last list, in gray (among what a search found, the block alone)
    `<li${stale ? ' class="stale"' : ''}><a class="row" href="${esc(sessionHref(k, row.cse, from))}" data-k="${esc(`row-${row.cse}`)}"><div class="row-main"><div class="name-line"><span class="name${whole}">${esc(row.title)}</span>${lvl}${off}</div>` +
    (sub ? `<div class="sub">${sub}</div>` : '') +
    `</div>${rowTime(row, b.group, now, snap.mac.tz, row.late && !stale)}` +
    // under the name and the time, the row's whole width, so more of the note shows
    (ck ? `<div class="ck">${ic('message-square-text')}<span class="ck-text"><span class="ck-age">${esc(checkinAge(ck.at, now))}:</span> ${esc(ck.note)}</span></div>` : '') +
    `</a>${openLink(row.url, '', false)}` +
    foldedAgents(b.lead, now, ui) +
    (b.builders.length || idle
      ? `<ul class="bls" aria-label="${esc(`Builders of ${row.title}`)}">${b.builders.map((p) => builderLine(k, p, b.group, from, now, stale)).join('')}${idle ? `<li class="bl-idle">${idle}</li>` : ''}</ul>`
      : '') +
    `</li>`
  );
}

/** The groups, each with its count, and the blocks in each. `stale`: every
 *  row is a Mac's last list (an away Mac's page); `mixed`: the search, where
 *  only an away Mac's rows are, each in gray as of its Mac's last list. */
function groupsHtml(k: Kit, list: Placed[], from: string, ui: Ui, stale: boolean | 'mixed' = false): string {
  const old = (p: Placed) => (stale === 'mixed' ? !isLive(p.mac) : stale);
  const blocks = blocksOf(list);
  return GROUPS.map((g) => {
    const here = blocks.filter((b) => b.group === g.key);
    if (!here.length) return '';
    // a search can find an idle lead alone, which has no message
    const some = g.key === 'idle' && here.some((b) => nameOnly(b.lead.row));
    const label = some ? 'Idle' : g.label;
    return (
      `<section class="grp" aria-label="${esc(label)}"><h2 class="grp-h ${g.key}">${ic(some ? 'moon' : g.icon)}${esc(label)} <span class="n">${countIn(g.key, blocks)}</span><span class="col">${stale === true || some ? '' : esc(g.col)}</span></h2>` +
      `<ul class="rows">${here.map((b) => blockHtml(k, b, from, ui, old(b.lead))).join('')}</ul></section>`
    );
  }).join('');
}

const emptyHtml = (icon: IconName, head: string, words: string) => `<div class="empty-list">${ic(icon)}<h2>${esc(head)}</h2><p>${esc(words)}</p></div>`;

/** Until a Mac is linked: how to link one, in the Kit's own words. */
export function noMacHtml(lead: string): string {
  return (
    `<section class="empty" aria-labelledby="no-mac"><h2 id="no-mac">${ic('laptop')}No Mac linked yet</h2><p class="lede">${esc(lead)}</p>` +
    `<p class="steps-h">To link your Mac:</p><ol class="steps">` +
    `<li>On your Mac, click the Kit's gauge in the menu bar, then <b>Open Sttark Claude Kit</b>.</li>` +
    `<li>Click <b>Settings</b>, then <b>Link this Mac</b> in the <b>Phone</b> box.</li>` +
    `<li>Sign in with your Sttark Google account, then click <b>Link</b>.</li></ol></section>`
  );
}

/** How a Mac that is not live is now: "Asleep since Thu 6:12 PM." */
function awaySince(k: Kit, m: MacInfo): string {
  const t = m.last_seen;
  const at = t ? whenFull(t, k.now, tzOf(k, m.id)) : null;
  switch (m.state) {
    case 'updating':
      return 'Updating the Kit. It is back in a moment.';
    case 'asleep':
      return at ? `Asleep since ${at}.` : 'Asleep.';
    case 'quit':
      return at ? `The Kit quit at ${at}.` : 'The Kit quit.';
    default:
      return at ? `Not heard from since ${at}.` : 'Not heard from yet.';
  }
}
/** The head of an away Mac's pages: "Mac mini is asleep." */
function awayHead(m: MacInfo): string {
  switch (m.state) {
    case 'updating':
      return `${m.name} is updating the Kit.`;
    case 'asleep':
      return `${m.name} is asleep.`;
    case 'quit':
      return `The Kit on ${m.name} quit.`;
    default:
      return `${m.name} does not answer.`;
  }
}

// ---------- Sessions ----------

/** An archived session's row: a tap opens its page, with Unarchive. On
 *  the Archived tab the day is the heading over it, so the row says the
 *  time; among what a search found, the day too. */
function archivedRow(k: Kit, a: PlacedArchived, search: boolean): string {
  const t = a.item.archived_at;
  return (
    `<li><a class="row" href="${esc(L(k, `/archived/${enc(a.item.cse)}${search ? '?from=search' : ''}`))}"><div class="row-main"><div class="name-line"><span class="name">${esc(a.item.title)}</span></div>` +
    (multi(k) ? `<div class="sub"><span class="mac">${esc(a.mac.name)}</span></div>` : '') +
    `</div><span class="time">${t ? esc(search ? when(t, k.now, a.tz) : clock(t, a.tz)) : ''}</span></a>${openLink(a.item.url, '', false)}</li>`
  );
}

/** Under a long archived list: the rows that do not show yet. The page shows
 *  more by itself as the person scrolls near it (scripts/app.ts). */
function moreHtml(n: number): string {
  return n > 0 ? `<div class="rows-more"><span>${n} more ${n === 1 ? 'session' : 'sessions'}</span><button type="button" class="btn quiet" data-act="more-rows" data-k="more-rows">Show more</button></div>` : '';
}

/** What the search found: the sessions in their groups (a Mac that is away:
 *  its last list, in gray), then Archived, every Mac's archived sessions,
 *  newest first; each group with its count. A row opens the session's page,
 *  whose way back is the search. */
function searchList(k: Kit, ui: Ui): string {
  const f = searchAll(k, ui.q);
  const q = ui.q.trim();
  const waiting = archivedComing(k);
  const note = waiting.length ? `<p class="gray-line">Getting the archived sessions from ${esc(waiting.map((m) => m.name).join(' and '))}...</p>` : '';
  if (!f.rows.length && !f.archived.length) {
    // not yet: a list on its way can have it
    if (waiting.length) return note;
    const cut = archivedCut(k).map((m) => `the newest ${k.archived[m.id].length} from ${m.name}`);
    return emptyHtml('search', `No session matches “${q}”`, `Search looks at each session’s name, folder, waits, agents, last check-in and messages, archived sessions too${cut.length ? ` (${cut.join(' and ')})` : ''}.`);
  }
  let html = note + groupsHtml(k, f.rows, 'search', ui, 'mixed');
  if (f.archived.length) {
    html +=
      `<section class="grp" aria-label="Archived"><h2 class="grp-h">${ic('archive')}Archived <span class="n">${f.archived.length}</span><span class="col">Archived</span></h2>` +
      `<ul class="rows">${f.archived.slice(0, ui.rows).map((a) => archivedRow(k, a, true)).join('')}</ul></section>` +
      moreHtml(f.archived.length - ui.rows);
  }
  return html;
}

function sessionsList(k: Kit, ui: Ui): string {
  if (!k.macs.length) return noMacHtml('Your Claude sessions show here: the ones that need you, the ones Claude works on, and the ones that wait.');
  if (ui.q.trim()) return searchList(k, ui);
  const shown = liveRows(k);
  let html = '';
  if (!shown.length && !k.macs.some(isLive)) html += emptyHtml('moon', 'No Mac is live now', 'The last list of each Mac is under Macs away. Actions work when a Mac is back.');
  else if (!shown.length) html += emptyHtml('inbox', 'Nothing needs you', 'No session works, waits or holds now.');
  html += groupsHtml(k, shown, 'sessions', ui);
  const away = awayMacs(k);
  if (away.length) {
    html +=
      `<section class="grp" aria-label="Macs away"><h2 class="grp-h">${ic('moon')}Macs away <span class="n">${away.length}</span></h2><ul class="rows">` +
      away
        .map((m) => {
          const n = k.snaps[m.id]?.rows.length ?? 0;
          const then = k.snaps[m.id] ? ` ${n} ${n === 1 ? 'session' : 'sessions'} then.` : '';
          return (
            `<li><a class="row nav" href="${esc(L(k, `/mac/${enc(m.id)}`))}"><div class="row-main"><div class="name-line"><span class="name">${esc(m.name)}</span></div>` +
            `<div class="sub">${esc(awaySince(k, m) + then)}</div></div><span class="chev">${ic('chevron-right')}</span></a></li>`
          );
        })
        .join('') +
      `</ul></section>`;
  }
  return html;
}

/** The 5-hour and weekly strip above the tab bar; a tap opens Usage. */
function stripHtml(k: Kit): string {
  const b = usageBlocks(k)[0];
  if (!b || !b.usage.bars.length) return '';
  const tz = b.snap.mac.tz;
  return (
    `<div class="strip" id="strip"><a href="${esc(L(k, '/usage'))}" aria-label="Usage: open the Usage tab">` +
    b.usage.bars
      .slice(0, 2)
      .map((bar) => {
        const full = bar.percent >= 100;
        return (
          `<div><div class="u-top"><span>${esc(bar.name)}</span><b${full ? ' class="warn"' : ''}>${bar.percent}%</b></div>` +
          `<div class="u-bar${full ? ' full' : ''}"><i style="width:${Math.min(100, bar.percent)}%"></i></div>` +
          `<div class="u-reset">${bar.resets ? `Resets ${esc(when(bar.resets, k.now, tz))}` : '&nbsp;'}</div></div>`
        );
      })
      .join('') +
    `</a></div>`
  );
}

function pageSessions(k: Kit, ui: Ui): Drawn {
  const find = ui.find || !!ui.q;
  // the top bar's Search: one search over every session, archived ones too
  const field = find
    ? `<div class="search-row" role="search"><div class="search-field">${ic('search')}<input id="sq" type="search" name="q" placeholder="Search sessions" aria-label="Search sessions" value="${esc(ui.q)}" autocomplete="off" data-form-type="other" data-1p-ignore data-lpignore="true"></div>` +
      `<button type="button" class="btn quiet icon" data-act="close-search" aria-label="Close search">${ic('x')}</button></div>`
    : '';
  return { title: 'Sessions', tab: 'sessions', status: 200, html: `<h1 class="vh">Sessions</h1>${field}<div id="list">${sessionsList(k, ui)}</div>${k.macs.length ? stripHtml(k) : ''}` };
}

// ---------- One session ----------

function gone(k: Kit, from: string, ui: Ui, scope: string): Drawn {
  const back = backOf(k, from);
  return {
    title: 'Not in your list',
    tab: back.tab,
    status: 404,
    html:
      crumbs(back.href, back.label) +
      (ui.result && ui.result.scope === scope ? resultHtml(ui.result) : '') +
      `<h1 class="vh">Not in your list</h1>` +
      emptyHtml('inbox', 'This session is not in your list now', 'It may be archived, or its Mac may be away.'),
  };
}

function waitCard(k: Kit, w: Wait, ro: boolean, ui: Ui, tz: string, now: number): string {
  const by = w.by ? `Deadline ${when(w.by, now, tz)} · ${until(w.by, now)}` : 'No deadline';
  return (
    `<div class="card wait"><div><div class="w-what">${esc(w.what)}</div><div class="w-by">${esc(by)}</div>` +
    // the person replied in its thread themselves: the wait goes on, for the other person's reply
    (w.replied ? `<div class="w-rep">${esc(`You replied ${whenFull(w.replied, now, tz)}. It still waits for their reply.`)}</div>` : '') +
    (w.checks ? `<div class="w-how">${esc(w.checks)}</div>` : '') +
    (w.failing ? `<div class="w-fail">Check failing${w.failing_since ? ` since ${esc(whenFull(w.failing_since, k.now, tz))}` : ''}</div>` : '') +
    `</div>` +
    (ro ? '' : actBtn(ui, `stop:${w.id}`, 'Stop', `data-act="stop" data-wait="${esc(w.id)}"`)) +
    `</div>`
  );
}

function stillRuns(b: NonNullable<Row['background']>): string {
  const parts: string[] = [];
  if (b.agents) parts.push(`${b.agents} ${b.agents === 1 ? 'agent' : 'agents'}`);
  if (b.bash) parts.push(`${b.bash} ${b.bash === 1 ? 'command' : 'commands'}`);
  return parts.length ? `${parts.join(' and ')}: ${lowerFirst(b.what)}` : b.what;
}

function changesHtml(k: Kit, cse: string): string {
  const recs = k.records.filter((r) => r.cse === cse && r.reason === 'ok');
  if (!recs.length) return '';
  return (
    `<section class="sec" aria-labelledby="changes-h"><h2 class="sub-h" id="changes-h">Changes from the phone</h2><ul class="log card">` +
    recs.map((r) => `<li>${esc(noStop(r.words))}, ${esc(whenFull(r.at, k.now, tzOf(k, r.mac)))}</li>`).join('') +
    `</ul></section>`
  );
}

/** The messages the Kit kept for this session instead of sending them,
 *  newest first, each with its subject, time and words (their line breaks
 *  kept), then one line on why: the newest one's reason, in the Mac's
 *  words. Alerts off is the person's choice, so the line is steel, never a
 *  warning. */
function messagesHtml(k: Kit, row: Row, tz: string): string {
  const list = row.messages ?? [];
  if (!list.length) return '';
  const why = lowerFirst(noStop(list[0].why.trim()));
  return (
    `<section class="sec msgs" aria-labelledby="msgs-h"><h2 class="sub-h" id="msgs-h">Messages</h2>` +
    list
      .map((m) => {
        const text = m.text.replace(/^\n+|\s+$/g, '');
        return (
          `<article class="card msg"><div class="msg-subj">${esc(m.subject)}</div><div class="msg-at">${esc(whenFull(m.at, k.now, tz))}</div>` +
          (text ? `<p class="msg-text">${esc(text)}</p>` : '') +
          // the person answered it themselves, where it is about: it is handled (a status, with its words)
          (m.replied ? `<div class="msg-rep">${chip('good', `You replied ${whenFull(m.replied, k.now, tz)}`)}</div>` : '') +
          `</article>`
        );
      })
      .join('') +
    `<p class="why">${esc(`${why ? `Not sent: ${why} on your Mac.` : 'Not sent.'} Messages stay here and in the Kit on your Mac.`)}</p></section>`
  );
}

/** What a session waits for, each wait with its Stop. A session that needs
 *  the person, works or holds can also wait on someone else: then its state
 *  is first on the page, and this says "also". */
function waitsHtml(k: Kit, p: Placed, ui: Ui, ro: boolean, now: number): string {
  const { row, snap } = p;
  const also = row.group !== 'waiting';
  const many = row.waits.length > 1;
  const tells = snap.flags.alerts_off
    ? 'Then its message stays in the Kit on this session, since alerts are off in Reach me by on your Mac.'
    : !alertsOn(row)
      ? 'Then its message stays in the Kit on this session, since its alerts are off.'
      : `Then ${also ? 'the session' : 'it'} tells you the way you set in Reach me by on your Mac.`;
  return (
    `<section class="sec" aria-labelledby="waits-h"><div class="sub-h"><h2 class="l" id="waits-h">${also ? 'Also waits on someone else' : `Waits on ${esc(waitsInWords(row.waits))}`}</h2>${infoBtn(ui, 'waits', 'About these waits')}</div>` +
    noteHtml(
      ui,
      'waits',
      `${also ? 'The Kit tells the session when any one wait ends' : 'It comes back when any one wait ends'}: when the thing occurs, or at its deadline. ${tells}${many ? ' Its other waits stay open.' : ''}`,
    ) +
    resultAt(ui, row.cse, 'waits') +
    row.waits.map((w) => waitCard(k, w, ro, ui, snap.mac.tz, now)).join('') +
    (ro
      ? ''
      : `<div class="btn-row">${row.archived ? actBtn(ui, 'unarchive', 'Unarchive', 'data-act="unarchive"') : ''}` +
        `${actBtn(ui, 'stopall', 'Stop watching', 'data-act="stopall"')}</div>`) +
    `</section>`
  );
}

/** On a lead's page: its builders, the most urgent first, each with its
 *  state, its time, what it says and its agents that run; a tap opens the
 *  builder's page. Then how many more are idle, in words: only their count
 *  goes up. */
function buildersHtml(k: Kit, p: Placed, list: Placed[], from: string, now: number, stale: boolean): string {
  const { row, snap } = p;
  const builders = blocksOf(list).find((b) => b.lead.row === row)?.builders ?? [];
  const idle = idleWords(row.idle_builders);
  if (!builders.length && !idle) return '';
  const tz = snap.mac.tz;
  const line = ({ row: b }: Placed) => {
    const t = timeOf(b, now, tz);
    const w = says(b, now, tz);
    const agents = agentsNow(b);
    return (
      `<li><a class="bl-card" href="${esc(sessionHref(k, b.cse, from))}" data-k="${esc(`row-${b.cse}`)}">${stateMark(b.group)}<span class="bl-work">${esc(b.under?.work ?? b.title)}</span>` +
      `<span class="time${b.late && !stale ? ' late' : ''}">${esc([t.word, t.time].filter(Boolean).join(' '))}</span>` +
      (w.long ? `<span class="bl-says${b.group === 'needs_you' || b.sub_warn ? ' warn' : ''}">${esc(w.long)}</span>` : '') +
      (agents ? `<span class="bl-n">${agents} running</span>` : '') +
      `</a></li>`
    );
  };
  return (
    `<section class="sec" aria-labelledby="bl-h"><div class="sub-h"><h2 class="l" id="bl-h">Builders</h2><span class="ag-n">${esc(stateCounts(builders, row.idle_builders))}</span></div>` +
    (builders.length ? `<ul class="card bl-list">${builders.map(line).join('')}</ul>` : '') +
    (idle ? `<p class="why">${idle}. The Kit on your Mac lists ${row.idle_builders === 1 ? 'it' : 'them'}.</p>` : '') +
    `</section>`
  );
}

function pageSession(k: Kit, cse: string, from: string, ui: Ui): Drawn {
  const p = findRow(k, cse);
  if (!p) {
    if (findArchived(k, cse)) return pageArchivedItem(k, cse, ui, from);
    return gone(k, from, ui, cse);
  }
  const { row, mac, snap } = p;
  const ro = !isLive(mac);
  const tz = snap.mac.tz;
  const now = ro ? snap.at : k.now;
  const back = backOf(k, from);
  const failing = row.waits.some((w) => w.failing);
  const head = ro
    ? chip('', `As of ${whenFull(snap.at, k.now, tz)}`)
    : row.group === 'needs_you'
      ? chip('warn', 'Needs you')
      : row.group === 'working'
        ? chip('info', 'Claude working')
        : row.group === 'held'
          ? chip('', 'Held')
          : row.group === 'idle'
            ? chip('', 'Idle')
            : failing
              ? chip('warn', 'Check failing')
              : chip('', 'Waiting');
  let html = crumbs(back.href, back.label) + `<div class="title-row"><h1 class="page-title">${esc(row.title)}</h1>${head}</div>`;
  // its Mac (with several), and the folder it works in, which the search finds it by
  const where = [multi(k) ? `On ${esc(mac.name)}` : '', row.folder ? `Folder <span class="folder">${esc(row.folder)}</span>` : ''].filter(Boolean);
  if (where.length) html += `<p class="page-sub">${where.join(' · ')}</p>`;
  const list = rowsOf(k, [mac]);
  const lead = leadsIn(list)(p);
  if (lead) html += `<p class="builder-of">Builder of <a href="${esc(sessionHref(k, lead.row.cse, from))}">${esc(lead.row.title)}</a></p>`;
  if (ro) html += `<div class="card away-head">${ic('moon')}<span><b>${esc(awayHead(mac))}</b> Actions work when this Mac is back.</span></div>`;
  // An idle lead that is here for its builders: the Mac sent no more of it, so the page has no control and no setting.
  const bare = nameOnly(row);
  const effortHere = !ro && !!row.session;
  // A Kit from before Levels Claude can pick sends no key and cannot set it.
  const rangeHere = !ro && !!row.session && 'effort_range' in row.session;
  const waitsHere = row.waits.length > 0;
  const r = ui.result && ui.result.scope === cse ? ui.result : null;
  // An answer shows where it was asked, or at the top when that part is gone.
  if (
    r &&
    (r.sec === 'top' ||
      (r.sec === 'waits' && !waitsHere) ||
      (r.sec === 'effort' && !effortHere) ||
      (r.sec === 'range' && !rangeHere) ||
      ((r.sec === 'limit' || r.sec === 'alerts') && (ro || bare)))
  )
    html += resultHtml(r);
  html += openLink(row.url, 'btn full', true);
  // Reading the message is why the person opened the page: right under Open in Claude.
  html += messagesHtml(k, row, tz);

  if (row.group === 'needs_you') {
    html +=
      `<section class="sec" aria-labelledby="needs-h"><h2 class="sub-h" id="needs-h">Needs you</h2><div class="card facts">` +
      `<div class="f"><span>Waiting for</span><span>${esc(row.session?.waiting_since ? span(now - row.session.waiting_since) : row.time_at ? span(now - row.time_at) : '')}</span></div>` +
      (row.session?.why ? `<div class="f"><span>Why</span><span>${esc(row.session.why)}</span></div>` : '') +
      `</div><p class="why">Answer it in Claude. Opening it there clears it from Needs you.</p></section>`;
  } else if (row.group === 'working') {
    const since = row.session?.turn_at ?? row.time_at;
    const ck = checkinOf(row);
    html +=
      `<div class="sec"><div class="card facts"><div class="f"><span>Working for</span><span>${esc(since ? span(now - since) : '')}</span></div>` +
      (row.background ? `<div class="f"><span>Still runs</span><span>${esc(stillRuns(row.background))}</span></div>` : '') +
      `</div></div>`;
    if (ck) {
      html +=
        `<section class="sec" aria-labelledby="ck-h"><h2 class="sub-h" id="ck-h">Last check-in</h2>` +
        `<div class="card ck-card"><p>${esc(ck.note)}</p><p class="ck-when">${esc(`${now - ck.at < 60 ? 'Just now' : `${span(now - ck.at)} ago`}, at ${clock(ck.at, tz)}`)}</p></div>` +
        `<p class="why">A new one every 15 min while the work runs.</p></section>`;
    }
  } else if (row.group === 'held' && row.hold) {
    const h = row.hold;
    html +=
      `<div class="sec"><div class="card facts">` +
      `<div class="f"><span>Holds at</span><span>${esc(h.at ? `${h.at}% of the ${limitName(h.limit)}` : `The ${limitName(h.limit)}`)}</span></div>` +
      (h.until ? `<div class="f"><span>Goes on</span><span>${esc(`${when(h.until, now, tz)} · ${until(h.until, now)}`)}</span></div>` : '') +
      (h.agents ? `<div class="f"><span>Agents</span><span>${h.agents} ${h.agents === 1 ? 'agent holds' : 'agents hold'} too</span></div>` : '') +
      `</div><p class="why">It uses no credits while it holds. To let it go on now, set At the usage limit to Always use credits.</p></div>`;
  } else if (bare && row.time_at) {
    html += `<div class="sec"><div class="card facts"><div class="f"><span>Last active</span><span>${esc(`${span(now - row.time_at)} ago, at ${whenFull(row.time_at, now, tz)}`)}</span></div></div></div>`;
  }
  if (waitsHere) html += waitsHtml(k, p, ui, ro, now);

  // A lead's builders, each with its state.
  html += buildersHtml(k, p, list, from, now, ro);

  // Its agents: what each one does and how long it runs or since it finished.
  html += agentsHtml(row, now, ui);

  // Effort.
  if (row.session) {
    const s = row.session;
    if (ro) {
      html += `<section class="sec" aria-labelledby="eff-h"><h2 class="sub-h" id="eff-h">Effort</h2><div class="card readout"><span>${esc(levelLabel(s.level) || 'Not set')}</span><span class="time">${s.manual ? 'Manual' : 'Auto'}</span></div></section>`;
    } else {
      const waiting = row.group === 'waiting';
      const busy = !!ui.sending;
      const off = waiting ? ' aria-disabled="true"' : busy ? ' aria-disabled="true"' : '';
      html +=
        `<section class="sec" aria-labelledby="eff-h"><div class="eff-h"><h2 class="sub-h" id="eff-h">Effort</h2>` +
        `<button type="button" class="switch${waiting ? ' off' : ''}" role="switch" aria-checked="${!s.manual}" data-act="${waiting ? 'noop' : 'auto'}" data-k="auto"${off}>${ui.sending === 'auto' ? 'Sending...' : 'Auto'} <span class="track"></span></button></div>` +
        `<div class="segments${waiting ? ' off' : ''}" role="group" aria-label="Effort level">` +
        LEVELS.map((l) => {
          const key = `lvl:${l.key}`;
          const sending = ui.sending === key;
          return `<button type="button" aria-pressed="${s.level === l.key}" data-act="${waiting ? 'noop' : 'level'}" data-level="${l.key}" data-k="${key}"${off}${sending ? ' class="sending"' : ''}>${sending ? 'Sending...' : l.label}</button>`;
        }).join('') +
        `</div>` +
        resultAt(ui, cse, 'effort') +
        `<p class="why">${esc(
          waiting
            ? 'It does not run while it waits. Set the effort when it comes back.'
            : s.manual
              ? 'Manual: you set the effort. Turn Auto on to give it back to Claude.'
              : `Auto: Claude sets the effort.${s.reason ? ` Latest reason: ${noStop(lowerFirst(s.reason))}.` : ''}`,
        )}</p></section>`;
    }
  }

  // Levels Claude can pick: the range in Settings (on a builder, its lead's), or its own. A lasting
  // setting, like At the usage limit, so a session that waits gets it too.
  if (row.session && 'effort_range' in row.session) html += rangeHtml(ui, row, snap, ro);

  if (bare) {
    html += `<p class="why sec">While it is idle, its settings show only in the Kit on your Mac.</p>` + changesHtml(k, cse);
    return { title: row.title, tab: back.tab, status: 200, html };
  }

  // At the usage limit.
  const choices = limitChoices(row, snap.flags.credits_all);
  const value = limitValue(row);
  if (ro) {
    html += `<section class="sec" aria-labelledby="lim-h"><h2 class="sub-h" id="lim-h">At the usage limit</h2><div class="card readout"><span>${esc(choices.find((c) => c.value === value)?.label ?? '')}</span></div></section>`;
  } else {
    const sending = ui.sending === 'limit';
    html +=
      `<section class="sec"><label class="sub-h" for="limit-sel">At the usage limit</label><div class="select-wrap${sending ? ' sending' : ''}">` +
      `<select id="limit-sel" data-act="limit" data-k="limit"${sending || ui.sending ? ' disabled' : ''}>` +
      (sending ? `<option>Sending...</option>` : choices.map((c) => `<option value="${c.value}"${c.value === value ? ' selected' : ''}>${esc(c.label)}</option>`).join('')) +
      `</select>${ic('chevron-down')}</div>` +
      resultAt(ui, cse, 'limit') +
      `<p class="why">${esc(limitNote(row, snap.flags.credits_all))}</p></section>`;
  }

  // Alerts: whether this session may reach the person the Reach me by ways.
  const on = alertsOn(row);
  if (ro) {
    html += `<section class="sec" aria-labelledby="al-h"><h2 class="sub-h" id="al-h">Alerts</h2><div class="card readout"><span>${on ? 'On' : 'Off'}</span></div></section>`;
  } else {
    const ways = snap.reach.map((w) => REACH_WAYS[w as keyof typeof REACH_WAYS] ?? w);
    const list = ways.length > 1 ? `${ways.slice(0, -1).join(', ')} and ${ways[ways.length - 1]}` : ways[0];
    html +=
      `<section class="sec" aria-labelledby="al-h"><div class="eff-h"><h2 class="sub-h" id="al-h">Alerts</h2>` +
      `<button type="button" class="switch" role="switch" aria-checked="${on}" aria-labelledby="al-h" data-act="alerts" data-k="alerts"${ui.sending ? ' aria-disabled="true"' : ''}>` +
      `${ui.sending === 'alerts' ? 'Sending...' : on ? 'On' : 'Off'} <span class="track"></span></button></div>` +
      resultAt(ui, cse, 'alerts') +
      `<p class="why">${esc(
        !on
          ? 'Off, as each session starts: nothing about it goes out, not even a Needs you notice. Its messages stay here and in the Kit on your Mac.'
          : snap.flags.alerts_off
            ? 'On, but alerts are off for every session in Reach me by on your Mac, so its messages stay in the Kit.'
            : list
              ? `On: it reaches you by ${list}, as set in Reach me by on your Mac.`
              : 'On, but no way is checked in Reach me by on your Mac.',
      )}</p></section>`;
  }
  html += changesHtml(k, cse);
  return { title: row.title, tab: back.tab, status: 200, html };
}

/** "Medium to Extra". */
const rangeWords = (r: EffortRange) => (r.min === r.max ? `${levelLabel(r.min)} only` : `${levelLabel(r.min)} to ${levelLabel(r.max)}`);
/** "from High to Max", or "only High" for a range of one level. */
const pickWords = (r: EffortRange) => (r.min === r.max ? `only ${levelLabel(r.min)}` : `from ${levelLabel(r.min)} to ${levelLabel(r.max)}`);

/** Levels Claude can pick for one session: Same as Settings (on a builder,
 *  Same as its lead) or Its own levels, and with its own, From and To under
 *  it. As the Mac window has it under Effort. */
function rangeHtml(ui: Ui, row: Row, snap: Snapshot, ro: boolean): string {
  const cse = row.cse;
  const own = row.session?.effort_range ?? null;
  const set = followedRange(snap, row);
  const who = row.lead ? 'its lead' : 'Settings';
  const same = `Same as ${who} (${rangeWords(set)})`;
  if (ro) {
    return `<section class="sec" aria-labelledby="rng-h"><h2 class="sub-h" id="rng-h">Levels Claude can pick</h2><div class="card readout"><span>${esc(own ? `Its own levels: ${rangeWords(own)}` : same)}</span></div></section>`;
  }
  const busy = !!ui.sending;
  const sending = ui.sending === 'range';
  /** From or To: the five levels, or Sending... while its answer is out. */
  const end = (key: 'min' | 'max', label: string, value: string) => {
    const k = `range:${key}`;
    const out = ui.sending === k;
    return (
      `<div class="range-end"><label for="range-${key}">${label}</label><div class="select-wrap${out ? ' sending' : ''}">` +
      `<select id="range-${key}" data-act="range" data-k="${k}"${busy ? ' disabled' : ''}>` +
      (out ? `<option>Sending...</option>` : LEVELS.map((l) => `<option value="${l.key}"${l.key === value ? ' selected' : ''}>${esc(l.label)}</option>`).join('')) +
      `</select>${ic('chevron-down')}</div></div>`
    );
  };
  return (
    `<section class="sec"><label class="sub-h" for="range-sel">Levels Claude can pick</label><div class="select-wrap${sending ? ' sending' : ''}">` +
    `<select id="range-sel" data-act="range" data-k="range"${busy ? ' disabled' : ''}>` +
    (sending
      ? `<option>Sending...</option>`
      : `<option value="settings"${own ? '' : ' selected'}>${esc(same)}</option><option value="own"${own ? ' selected' : ''}>Its own levels</option>`) +
    `</select>${ic('chevron-down')}</div>` +
    (own ? `<div class="range-ends">${end('min', 'From', own.min)}${end('max', 'To', own.max)}</div>` : '') +
    resultAt(ui, cse, 'range') +
    `<p class="why">${esc(
      (own
        ? `${row.builders?.range ? 'Its own' : 'Only this session'}: Auto effort and its agents pick ${pickWords(own)}, whatever ${who} says.`
        : `${row.lead?.effort_range ? 'From its lead' : 'Settings'}: Auto effort and its agents pick ${pickWords(set)}.`) +
        ` A level you pick yourself can be any level. ${alsoBuilders(row.builders?.range)}`.trimEnd(),
    )}</p></section>`
  );
}

// ---------- Archived ----------

function archivedList(k: Kit, ui: Ui): string {
  if (!k.macs.length) return noMacHtml('Your archived sessions show here, so you can find an old session and bring it back.');
  const list = archivedOf(k);
  const waiting = archivedComing(k);
  const note = waiting.length ? `<p class="gray-line">Getting the list from ${esc(waiting.map((m) => m.name).join(' and '))}...</p>` : '';
  // A session that waits on someone else is under Sessions, archived or not,
  // so it is never in this list; the top bar's Search finds both.
  if (!list.length) return note + (waiting.length ? '' : emptyHtml('archive', 'No archived sessions', 'Sessions you archive in the Claude app show here.'));
  // The days down to the last row that shows, each with its count of all.
  const days = new Map<string, { label: string; n: number; rows: typeof list }>();
  for (const [i, a] of list.entries()) {
    const t = a.item.archived_at;
    const key = t ? dayKey(t, a.tz) : 'none';
    let d = days.get(key);
    if (!d) {
      if (i >= ui.rows) break;
      days.set(key, (d = { label: t ? dayLabel(t, k.now, a.tz) : 'Earlier', n: 0, rows: [] }));
    }
    d.n++;
    if (i < ui.rows) d.rows.push(a);
  }
  return (
    note +
    [...days.values()]
      .map(
        (d) =>
          `<section class="grp" aria-label="${esc(d.label)}"><h2 class="grp-h">${esc(d.label)} <span class="n">${d.n}</span><span class="col">Archived</span></h2><ul class="rows">` +
          d.rows.map((a) => archivedRow(k, a, false)).join('') +
          `</ul></section>`,
      )
      .join('') +
    moreHtml(list.length - ui.rows)
  );
}

/** Archived: the list, by day. The top bar's Search finds archived sessions
 *  with every other session, so this tab has no search of its own. */
function pageArchived(k: Kit, ui: Ui): Drawn {
  return { title: 'Archived', tab: 'archived', status: 200, html: `<h1 class="vh">Archived</h1><div id="list">${archivedList(k, ui)}</div>` };
}

function pageArchivedItem(k: Kit, cse: string, ui: Ui, from = 'archived'): Drawn {
  const a = findArchived(k, cse);
  // the way back: the Archived tab, or where the page was opened from (what the search found, Usage, a Mac)
  const way = from === 'sessions' ? 'archived' : from;
  if (!a) {
    // Brought back: it is in the list again, on its own page.
    if (findRow(k, cse)) return pageSession(k, cse, way, ui);
    return gone(k, way, ui, cse);
  }
  const back = backOf(k, way);
  const { item, mac, tz } = a;
  const live = isLive(mac);
  let html =
    crumbs(back.href, back.label) +
    `<div class="title-row"><h1 class="page-title">${esc(item.title)}</h1>${chip('', 'Archived')}</div>` +
    // Any answer for it: also Stop watching's, after which it shows here.
    (ui.result && ui.result.scope === cse ? resultHtml(ui.result) : '') +
    `<div class="card facts">` +
    (item.archived_at ? `<div class="f"><span>Archived</span><span>${esc(`${dayLabel(item.archived_at, k.now, tz)}, ${clock(item.archived_at, tz)}`)}</span></div>` : '') +
    `<div class="f"><span>Folder</span><span class="folder">${esc(item.folder)}</span></div>` +
    (multi(k) ? `<div class="f"><span>Mac</span><span>${esc(mac.name)}</span></div>` : '') +
    `</div>`;
  // The Mac said its conversation is not there: Unarchive cannot work.
  const cannot = ui.result?.scope === cse && ui.result.reason === 'not_here';
  if (live && !cannot) {
    const sending = ui.sending === 'unarchive';
    html +=
      `<div class="sec">${
        sending
          ? `<button type="button" class="btn full sending" aria-disabled="true" data-k="unarchive">Sending...</button>`
          : `<button type="button" class="btn full" data-act="unarchive" data-k="unarchive"${ui.sending ? ' aria-disabled="true"' : ''}>${ic('rotate-ccw')}Unarchive</button>`
      }` +
      `<p class="why">It goes back to your list on the same link, and Claude goes on with it.</p>` +
      `${openLink(item.url, 'btn ghost full open-second', true)}</div>`;
  } else if (cannot) {
    html += `<div class="sec">${openLink(item.url, 'btn full', true)}</div>`;
  } else {
    html +=
      `<div class="sec"><div class="card away-head">${ic('moon')}<span><b>${esc(awayHead(mac))}</b> Unarchive works when this Mac is back.</span></div>` +
      `${openLink(item.url, 'btn full', true)}</div>`;
  }
  html += changesHtml(k, cse);
  return { title: item.title, tab: back.tab, status: 200, html };
}

// ---------- Usage ----------

function meters(k: Kit, b: ReturnType<typeof usageBlocks>[number]): string {
  const tz = b.snap.mac.tz;
  const u = b.usage;
  if (!u.bars.length) return `<div class="card meters"><div class="m-foot"><span>No usage read yet.</span></div></div>`;
  return (
    `<div class="card meters">` +
    u.bars
      .map((bar) => {
        const full = bar.percent >= 100;
        return (
          `<div class="meter"><div class="m-top"><span class="m-label">${esc(bar.name)}</span><span class="m-pct${full ? ' warn' : ''}">${bar.percent}%</span></div>` +
          `<div class="m-bar${full ? ' full' : ''}" role="img" aria-label="${esc(`${bar.name}: ${bar.percent}%`)}"><i style="width:${Math.min(100, bar.percent)}%"></i><s style="left:60%"></s><s style="left:80%"></s></div>` +
          `<div class="m-ticks" aria-hidden="true"><span style="left:60%">60%</span><span style="left:80%">80%</span></div>` +
          `<div class="m-reset">${bar.resets ? esc(`Resets ${when(bar.resets, k.now, tz)} · ${until(bar.resets, k.now)}`) : ''}</div></div>`
        );
      })
      .join('') +
    `<div class="m-foot"><span class="key"><s></s>Where a session holds</span><span>${u.at ? esc(`Read ${whenFull(u.at, k.now, tz)}`) : 'Not read yet'}</span></div></div>`
  );
}

// ---------- Usage: By session ----------
// Each session's share of the person's use on each Mac in a period, and the
// part its agents did (schema/usage.v1.json), under the limits. A share is
// never a percent of the limit, and the note says so. The session's part is
// the info blue and its agents' a lighter tint of it (never green, which
// means "do this" and "you are here"). No folder or path anywhere. A Kit
// that sends it adds the human work estimate (view/human.ts): a line under
// the totals with its ⓘ, and the end of each row's line.

const PICKS: [UsagePick, string][] = [
  ['today', 'Today'],
  ['7d', '7 days'],
  ['30d', '30 days'],
  ['custom', 'Custom'],
];
/** Rows shown before Show all. */
export const USAGE_SHOWN = 15;
/** A live Mac that has not sent its list this long after the page asked is
 *  said so. */
export const USAGE_WAIT_S = 15;
const DEFAULT_USAGE: UsageView = { pick: '7d', from: null, to: null, all: false };

/** 28.3%; under 0.05, <0.1%. */
const pct1 = (p: number) => (p > 0 && p < 0.05 ? '<0.1%' : `${p.toFixed(1)}%`);
/** 77%; under 0.5, <1%. */
const pct0 = (p: number) => (p > 0 && p < 0.5 ? '<1%' : `${Math.round(p)}%`);
/** 8.1 billion, 412 million, 15 thousand. */
function tokensWords(n: number): string {
  if (n >= 1e9) return `${(n / 1e9).toFixed(1)} billion`;
  if (n >= 1e6) return `${n >= 1e8 ? Math.round(n / 1e6) : (n / 1e6).toFixed(1)} million`;
  if (n >= 1e3) return `${Math.round(n / 1e3)} thousand`;
  return String(Math.round(n));
}
/** $3,106; under $100, $12.40. */
const usd = (x: number) => `$${x >= 100 ? Math.round(x).toLocaleString('en-US') : x.toFixed(2)}`;

/** The first and last day of Custom before the person picks: the 7 days to
 *  today, in the first Mac's time zone. */
function rangeDefault(k: Kit): { from: string; to: string } {
  const tz = tzOf(k);
  return { from: dayKey(k.now - 6 * 86400, tz), to: dayKey(k.now, tz) };
}

function rangeForm(k: Kit, u: UsageView): string {
  const d = rangeDefault(k);
  const field = (name: 'from' | 'to', label: string, value: string) =>
    `<label class="bys-field"><span>${label}</span><input type="date" name="${name}" value="${esc(value)}" max="${esc(d.to)}" required autocomplete="off" data-form-type="other" data-1p-ignore data-lpignore="true" data-k="${name}"></label>`;
  return (
    `<form class="bys-range" id="bys-range" method="get" action="${esc(L(k, '/usage'))}"><input type="hidden" name="p" value="custom">` +
    field('from', 'From', u.from ?? d.from) +
    field('to', 'To', u.to ?? d.to) +
    `<button type="submit" class="btn ghost" data-k="range-show">Show</button></form>`
  );
}

/** Words joined with " · ", each part kept whole when the line wraps. */
const parts = (words: string[]) => words.map((w, i) => `<span>${esc(w)}${i < words.length - 1 ? ' ·' : ''}</span>`).join(' ');

/** A usage bar: as long as the share against the list's biggest, the
 *  session's own part, then its agents'. */
function usageBar(share: number, agentShare: number, top: number, cls = ''): string {
  const own = Math.max(0, share - agentShare);
  const ag = Math.min(share, agentShare);
  const width = Math.max(1, Math.min(100, (share / top) * 100));
  const label = `${pct1(share)} of your use: the session ${pct1(own)}, its agents ${pct1(ag)}`;
  return (
    `<div class="bys-bar${cls}" style="width:${width.toFixed(1)}%" role="img" aria-label="${esc(label)}">` +
    (own > 0 ? `<i class="own" style="flex:${own.toFixed(2)}"></i>` : '') +
    (ag > 0 ? `<i class="ag" style="flex:${ag.toFixed(2)}"></i>` : '') +
    `</div>`
  );
}

/** How many sessions a row holds: a lead's row, the lead (when it had use)
 *  and its builders. */
const sessionsIn = (r: UsageRow) => (r.builders ? ((r.own_share ?? 0) > 0 ? 1 : 0) + r.builders.length + (r.builders_more ?? 0) : 1);

const builderWords = (n: number) => `${n} ${n === 1 ? 'builder' : 'builders'}`;

/** Under a lead's row: its builders in one line, "3 builders", closed at
 *  first, which opens them in place: the lead's own part (when it had use),
 *  then one line per builder with its work, its share and its ↗. */
function foldedBuilders(r: UsageRow, top: number, key: string, ui: Ui): string {
  const all = r.builders ?? [];
  const n = all.length + (r.builders_more ?? 0);
  const open = ui.folds.includes(key);
  const id = esc(`bys-${key}`);
  const line = (name: string, share: number, agentShare: number, end: string, cls = '') =>
    `<li class="bys-bl${cls}"><div class="bys-main"><div class="bys-top"><span class="name">${esc(name)}</span><b class="bys-pct">${pct1(share)}</b></div>` +
    `${usageBar(share, agentShare, top, ' thin')}</div>${end}</li>`;
  const none = '<span class="open-none" aria-hidden="true"></span>';
  const own = r.own_share ?? 0;
  const restShare = Math.max(0, r.share - own - all.reduce((a, b) => a + b.share, 0));
  return (
    `<button type="button" class="ag-fold bys-fold" data-act="fold" data-fold="${esc(key)}" data-k="${esc(`fold-${key}`)}" aria-expanded="${open}" aria-controls="${id}">` +
    `${ic(open ? 'chevron-down' : 'chevron-right')}<span>${esc(builderWords(n))}<span class="vh">, ${esc(r.title)}</span></span></button>` +
    `<ul class="bys-bls" id="${id}" aria-label="${esc(`Builders of ${r.title}`)}"${open ? '' : ' hidden'}>` +
    (own > 0 ? line('The lead itself', own, Math.min(own, Math.max(0, r.agent_share - all.reduce((a, b) => a + b.agent_share, 0))), none, ' bys-self') : '') +
    all.map((b) => line(b.work || b.title, b.share, b.agent_share, b.cse ? openLink(sessionLink(b.cse), '', false) : none)).join('') +
    (r.builders_more ? `<li class="bys-bl-more">${esc(`${r.builders_more} more ${r.builders_more === 1 ? 'builder' : 'builders'} · ${pct1(restShare)} of your use`)}</li>` : '') +
    `</ul>`
  );
}

/** One row: a session, or a lead with the total of its block and its
 *  builders folded under it. */
function usageRow(k: Kit, r: UsageRow, top: number, tz: string, key: string, ui: Ui): string {
  const meta = [
    r.last_active ? `last active ${when(r.last_active, k.now, tz)}` : '',
    r.agents ? `${r.agents} ${r.agents === 1 ? 'agent' : 'agents'}` : '',
    r.human_hours && r.human_hours > 0 ? `≈ ${personWords(r.human_hours)}` : '',
  ].filter(Boolean);
  return (
    `<li${r.builders ? ' class="bys-block"' : ''}><div class="bys-main"><div class="bys-top"><span class="name">${esc(r.title)}</span><b class="bys-pct">${pct1(r.share)}</b></div>` +
    (meta.length ? `<div class="sub bys-meta">${parts(meta)}</div>` : '') +
    `${usageBar(r.share, r.agent_share, top)}</div>${r.cse ? openLink(sessionLink(r.cse), '', false) : '<span class="open-none" aria-hidden="true"></span>'}` +
    (r.builders ? foldedBuilders(r, top, key, ui) : '') +
    `</li>`
  );
}

/** The human work estimate under the totals, with its ⓘ: only from a Kit
 *  that sends it, and only when there was work. Each Mac has its own. */
function humanLine(ui: Ui, mac: MacInfo, list: UsageList, live: boolean): string {
  const h = list.total.human_hours ?? 0;
  if (!(h > 0)) return '';
  const key = `human-${mac.id}`;
  return (
    `<div class="bys-human${live ? '' : ' stale'}"><p><span>Human work ≈ <b>${esc(personWords(h))}</b> ·</span> <span>${esc(peopleWords(h, list.from, list.to, list.period))}</span></p>` +
    `${infoBtn(ui, key, 'About human work')}</div>` +
    noteHtml(ui, key, humanNote(list.factors))
  );
}

/** One Mac's list: its totals, then its sessions, biggest share first. */
function macUsage(k: Kit, ui: Ui, u: UsageView, mac: MacInfo, list: UsageList | undefined, many: boolean): string {
  const head = many ? `<h3 class="bys-mac">${esc(mac.name)}</h3>` : '';
  const live = isLive(mac);
  if (!list) {
    if (!live) return `${head}<p class="gray-line">No list from ${esc(mac.name)} for this period. It comes when this Mac is back.</p>`;
    const waited = ui.usageAsked ? k.now - ui.usageAsked >= USAGE_WAIT_S : false;
    return (
      head +
      `<p class="gray-line">${
        waited
          ? `${esc(mac.name)} did not send the list. A Kit from before this list does not send it; the Kit updates by itself within an hour.`
          : `Getting the list from ${esc(mac.name)}...`
      }</p>`
    );
  }
  const tz = tzOf(k, mac.id);
  let html = head;
  if (!live) html += `<p class="gray-line">As of ${esc(whenFull(list.at, k.now, tz))}. ${esc(mac.name)} is away.</p>`;
  if (!list.rows.length) return `${html}<p class="gray-line">No use in this period.</p>`;
  const t = list.total;
  html += `<p class="bys-tot">${t.sessions} ${t.sessions === 1 ? 'session' : 'sessions'} · ${tokensWords(t.tokens)} tokens · agents did <b>${pct0(t.agent_share)}</b> · worth ${usd(t.usd)} at API prices</p>`;
  html += humanLine(ui, mac, list, live);
  const top = list.rows[0].share || 1;
  const shown = u.all ? list.rows : list.rows.slice(0, USAGE_SHOWN);
  html += `<div${live ? '' : ' class="stale"'}><ul class="bys-rows">${shown.map((r, i) => usageRow(k, r, top, tz, usageFold(mac.id, r, i), ui)).join('')}</ul></div>`;
  const rest = list.rows.slice(shown.length);
  const restN = rest.reduce((a, r) => a + sessionsIn(r), 0) + list.more.sessions;
  const restShare = rest.reduce((a, r) => a + r.share, 0) + list.more.share;
  if (restN > 0) {
    html +=
      `<div class="bys-more"><span>${restN} more ${restN === 1 ? 'session' : 'sessions'} · ${pct1(restShare)} of your use</span>` +
      (rest.length ? `<button type="button" class="btn quiet" data-act="usage-all" data-k="usage-all">Show all</button>` : '') +
      `</div>`;
  } else if (u.all && list.rows.length > USAGE_SHOWN) {
    html += `<div class="bys-more"><span>All ${list.rows.reduce((a, r) => a + sessionsIn(r), 0)} sessions</span><button type="button" class="btn quiet" data-act="usage-all" data-k="usage-all">Show the top ${USAGE_SHOWN}</button></div>`;
  }
  return html;
}

/** The By session section of Usage: the period, the note, the legend, and
 *  each Mac's list. */
export function bySession(k: Kit, ui: Ui, u: UsageView = DEFAULT_USAGE): string {
  const period = periodOf(u);
  const lists: Record<string, UsageList> = {};
  for (const [id, l] of Object.entries(k.usage ?? {})) if (l.period === period) lists[id] = l;
  let html =
    `<section class="bys sec" aria-labelledby="bys-h"><h2 class="sub-h" id="bys-h">By session</h2>` +
    `<div class="segments periods" role="group" aria-label="Period">` +
    PICKS.map(([key, label]) => `<button type="button" data-act="period" data-pick="${key}" data-k="period:${key}" aria-pressed="${u.pick === key}">${label}</button>`).join('') +
    `</div>`;
  if (u.pick === 'custom') html += rangeForm(k, u);
  const first = Object.values(lists)[0];
  if (first) html += `<p class="bys-days">Claude Code on ${k.macs.length > 1 ? 'your Macs' : 'this Mac'} · ${esc(first.from === first.to ? dayWords(first.from) : `${dayWords(first.from)} to ${dayWords(first.to)}`)}</p>`;
  html +=
    `<p class="bys-note">${ic('info')}<span>Each bar is the session’s share of <b>your use</b> in this period. ` +
    `It is not a percent of your limit: Anthropic gives only the total percent.</span></p>`;
  if (!period) return `${html}<p class="gray-line">Pick the first and last day, then Show.</p></section>`;
  html += `<p class="bys-key"><span><i class="own"></i>The session</span><span><i class="ag"></i>Its agents</span></p>`;
  const many = k.macs.length > 1;
  for (const mac of k.macs) html += macUsage(k, ui, u, mac, lists[mac.id], many);
  return `${html}</section>`;
}

function pageUsage(k: Kit, ui: Ui, u?: UsageView): Drawn {
  if (!k.macs.length) return { title: 'Usage', tab: 'usage', status: 200, html: `<h1 class="vh">Usage</h1>${noMacHtml('Your 5-hour and weekly usage shows here, with the sessions that hold at the limit.')}` };
  const blocks = usageBlocks(k);
  const held = liveRows(k).filter((p) => p.row.group === 'held');
  let html = `<h1 class="vh">Usage</h1>`;
  if (!blocks.length) html += emptyHtml('gauge', 'No usage yet', 'Your Mac sends its usage when it connects.');
  blocks.forEach((b, i) => {
    const tz = b.snap.mac.tz;
    const reached = b.usage.reached;
    const mine = held.filter((p) => p.snap.mac.account === b.account);
    const first = mine.map((p) => p.row.hold?.until ?? p.row.time_at).filter((t): t is number => !!t).sort((x, y) => x - y)[0];
    const firstAt = first ? when(first, k.now, tz) : '';
    if (blocks.length > 1) html += `<h2 class="sub-h${i ? ' block-h' : ''}">${esc(b.macs.map((m) => m.name).join(' and '))}</h2>`;
    html +=
      `<div class="lead">${reached ? chip('warn', `At the ${limitName(reached.name)}`) : chip('', 'Under the limits')}` +
      `<p>${esc(mine.length ? (mine.length === 1 ? `1 session holds.${firstAt ? ` It goes on at ${firstAt}.` : ''}` : `${mine.length} sessions hold.${firstAt ? ` The first goes on at ${firstAt}.` : ''}`) : 'No session holds now.')}</p></div>` +
      meters(k, b);
  });
  if (held.length) {
    html +=
      `<section class="grp sec" aria-label="Held at usage limit"><h2 class="grp-h has-info">${ic('circle-pause')}Held at usage limit <span class="n">${held.length}</span>${infoBtn(ui, 'holds', 'About holds')}<span class="col">Goes on</span></h2>` +
      noteHtml(ui, 'holds', 'Held sessions use no credits. Each one goes on by itself when its limit resets. To let one go on now, open it and set At the usage limit to Always use credits.') +
      `<ul class="rows">${blocksOf(held).map((b) => blockHtml(k, b, 'usage', ui, false)).join('')}</ul></section>`;
  }
  const credits = [...new Set(blocks.map((b) => b.snap.flags.credits_all))];
  if (credits.length === 1) {
    html += `<div class="card fact"><div class="f-top"><span>Use credits at the usage limit</span><b>${credits[0] ? 'On' : 'Off'}</b></div><p>Change it in Settings on your Mac.</p></div>`;
  } else if (credits.length > 1) {
    html +=
      `<div class="card fact"><div class="f-top"><span>Use credits at the usage limit</span></div>` +
      blocks.map((b) => `<div class="f-top f-mac"><span>${esc(b.mac.name)}</span><b>${b.snap.flags.credits_all ? 'On' : 'Off'}</b></div>`).join('') +
      `<p>Change it in Settings on your Mac.</p></div>`;
  }
  html += bySession(k, ui, u);
  return { title: 'Usage', tab: 'usage', status: 200, html };
}

// ---------- A Mac ----------

function pageMac(k: Kit, id: string, ui: Ui): Drawn {
  const m = macById(k, id);
  if (!m) {
    return {
      title: 'Not linked',
      tab: 'sessions',
      status: 404,
      html: crumbs(L(k, '/'), 'Sessions') + `<h1 class="vh">Not linked</h1>` + emptyHtml('laptop', 'This Mac is not linked to your account', 'It may have been removed. Menu lists your Macs.'),
    };
  }
  const snap = k.snaps[m.id];
  const from = `mac:${m.id}`;
  let html = crumbs(L(k, '/'), 'Sessions') + `<div class="title-row"><h1 class="page-title">${esc(m.name)}</h1>${isLive(m) ? chip('good', 'Live') : chip('', STATE_WORD[m.state])}</div>`;
  const list = rowsOf(k, [m]);
  if (isLive(m)) {
    html += list.length ? groupsHtml(k, list, from, ui) : emptyHtml('inbox', 'Nothing on this Mac now', 'No session works, waits or holds on it.');
  } else {
    html += `<div class="card away-head">${ic('moon')}<span><b>${snap ? esc(`As of ${whenFull(snap.at, k.now, snap.mac.tz)}.`) : esc(awayHead(m))}</b> Actions work when this Mac is back. Open in Claude works now.</span></div>`;
    html += list.length ? `<div class="stale">${groupsHtml(k, list, from, ui, true)}</div>` : emptyHtml('inbox', 'No sessions then', 'Its last list had no session that worked, waited or held.');
  }
  return { title: m.name, tab: 'sessions', status: 200, html };
}

// ---------- Menu ----------

const WHEN_AWAY = 'one notice when a session waits 10 min for you and you are away from your Mac';

/** "MacBook Pro", "MacBook Pro and Mac mini", "A, B and C". */
const andList = (names: string[]) => (names.length < 2 ? names.join('') : `${names.slice(0, -1).join(', ')} and ${names[names.length - 1]}`);

/** Under Needs you notices, when every live Mac has Alerts off in Reach me
 *  by: those Macs send no notice (their messages stay in the Kit). Quiet
 *  words, no warning: alerts off is the person's choice. */
function alertsOffLine(k: Kit): string {
  const live = liveMacs(k);
  if (!live.length || !live.every((m) => k.snaps[m.id]?.flags.alerts_off === true)) return '';
  const one = live.length === 1;
  const who = `${andList(live.map((m) => m.name))} ${one ? 'sends' : 'send'}`;
  return `<p class="why" id="notices-alerts">${esc(`${who} no notices while ${one ? 'its' : 'their'} alerts are off in Reach me by on the Mac.`)}</p>`;
}

/** The line under Needs you notices: what this phone gets now, or what keeps
 *  it from getting them and what to do. */
function noticesLine(k: Kit, n: Notices): string {
  switch (n.state) {
    case 'on':
      return esc(`On for this phone${n.since ? ` since ${whenFull(n.since, k.now, tzOf(k))}` : ''}: ${WHEN_AWAY}.`);
    case 'turning_on':
      return 'Turning on...';
    case 'turning_off':
      return 'Turning off...';
    case 'install':
      return (
        `To get notices on this ${esc(n.device === 'phone' ? 'iPhone' : n.device)}, add Claude Kit to your Home Screen: in Safari, tap Share ` +
        `<span class="inline-i" role="img" aria-label="(the Share button)">${ic('share')}</span>, then Add to Home Screen. Open Claude Kit from your Home Screen and turn on notices here.`
      );
    case 'unsupported':
      return 'This browser cannot get notices. On an iPhone, open Claude Kit from your Home Screen (iOS 16.4 or later). On Android, use Chrome.';
    case 'blocked':
      return "Notices for Claude Kit are blocked on this phone. Allow them in the phone's settings, then turn them on here.";
    case 'not_set_up':
      return 'Notices are not set up on this server yet.';
    default:
      return esc(`Off for this phone. Turn on to get ${WHEN_AWAY}.`);
  }
}

/** Menu > Notices: one switch for this phone. It turns on only from a tap
 *  (the phone asks for permission then), and only where the phone can get
 *  notices: on an iPhone, Claude Kit on the Home Screen. */
function noticesHtml(k: Kit, ui: Ui): string {
  const n = noticesOf(k, ui);
  const on = n.state === 'on' || n.state === 'turning_off';
  const can = n.state === 'on' || n.state === 'off';
  const busy = n.state === 'turning_on' || n.state === 'turning_off';
  const problem = n.problem
    ? `<div class="note result fail" role="status">${ic('circle-alert')}<div><b>Notices did not change.</b> ${esc(n.problem)}</div>` +
      `<button type="button" class="x" data-act="notices-clear" aria-label="Close">${ic('x')}</button></div>`
    : '';
  const alerts = alertsOffLine(k);
  return (
    `<section class="m-sec" aria-labelledby="notices-h"><h2 class="sec" id="notices-h">Notices</h2>` +
    `<div class="card set-row" id="notices" data-state="${esc(n.state)}"><span class="s-l">Needs you notices<small id="notices-line">${noticesLine(k, n)}</small></span>` +
    `<button type="button" class="switch" role="switch" aria-checked="${on}" aria-label="Needs you notices" aria-describedby="notices-line${alerts ? ' notices-alerts' : ''}" data-act="notices" data-k="notices"` +
    `${can ? '' : ' aria-disabled="true"'}${busy ? ' aria-busy="true"' : ''}><span class="track"></span></button></div>${alerts}${problem}</section>`
  );
}

function pageMenu(k: Kit, ui: Ui): Drawn {
  const macRows = k.macs.length
    ? k.macs
        .map((m) => {
          const live = isLive(m);
          const seen = live ? 'now' : m.last_seen ? whenFull(m.last_seen, k.now, tzOf(k, m.id)) : 'never';
          const open = ui.confirm === m.id;
          return (
            `<div class="mac-row"><div class="mac-top"><span class="mac-name">${ic('laptop')}${esc(m.name)}</span>${live ? chip('good', 'Live') : chip('', STATE_WORD[m.state])}</div>` +
            `<div class="mac-seen">${esc(`Last seen ${seen} · Kit ${m.kit}`)}</div>` +
            `<div class="mac-acts"${open ? ' hidden' : ''}><button type="button" class="btn danger-line" data-act="remove" data-mac="${esc(m.id)}" data-k="remove:${esc(m.id)}" aria-expanded="${open}" aria-controls="rm-${esc(m.id)}">Remove</button></div>` +
            `<div class="confirm" id="rm-${esc(m.id)}"${open ? '' : ' hidden'}>Remove ${esc(m.name)}? Its sessions stop showing on your phone. To link it again, use the Kit on that Mac.` +
            `<div class="btn-row"><form method="post" action="${esc(L(k, `/macs/${enc(m.id)}/remove`))}"><button type="submit" class="btn danger">Remove</button></form>` +
            `<button type="button" class="btn quiet" data-act="remove-no">Cancel</button></div></div></div>`
          );
        })
        .join('')
    : `<div class="mac-row"><div class="mac-seen">No Mac is linked. On your Mac, open the Kit's Settings and click Link this Mac.</div></div>`;
  const html =
    `<h1 class="page-title">Menu</h1>` +
    `<section class="m-sec" aria-labelledby="macs-h"><h2 class="sec" id="macs-h">Macs</h2><div class="card">${macRows}</div>` +
    `<form method="post" action="${esc(L(k, '/auth/logout-everywhere'))}" data-confirm="Sign out on every phone and browser? Your Macs stay linked." class="btn-row"><button type="submit" class="btn ghost">Sign out everywhere</button></form>` +
    `<p class="why">Sign out everywhere ends each sign-in and notice of yours. Your Macs stay linked.</p></section>` +
    noticesHtml(k, ui) +
    `<section class="m-sec" aria-labelledby="look-h"><h2 class="sec" id="look-h">Look</h2><div class="segments theme-choice" id="theme-toggle" role="group" aria-label="Look">` +
    `<button type="button" data-mode="light" aria-pressed="false">Light</button><button type="button" data-mode="system" aria-pressed="false">Auto</button><button type="button" data-mode="dark" aria-pressed="false">Dark</button></div></section>` +
    `<section class="m-sec" aria-labelledby="phone-h"><h2 class="sec" id="phone-h">This phone</h2><p class="why first">Signed in as ${esc(k.email)}.</p>` +
    `<form method="post" action="${esc(L(k, '/auth/logout'))}"><button type="submit" class="btn ghost full">Sign out</button></form></section>`;
  return { title: 'Menu', tab: null, status: 200, html };
}

// ---------- one entry ----------

export function draw(view: View, k: Kit, ui: Ui): Drawn {
  switch (view.page) {
    case 'sessions':
      return pageSessions(k, ui);
    case 'session':
      return pageSession(k, view.cse, view.from, ui);
    case 'archived':
      return pageArchived(k, ui);
    case 'archived-item':
      return pageArchivedItem(k, view.cse, ui, view.from);
    case 'usage':
      return pageUsage(k, ui, view.usage);
    case 'mac':
      return pageMac(k, view.id, ui);
    case 'menu':
      return pageMenu(k, ui);
  }
}

/** Only the list part of a page with search (Sessions), drawn again as
 *  people type. */
export function drawList(view: View, k: Kit, ui: Ui): string | null {
  if (view.page === 'sessions') return sessionsList(k, ui);
  return null;
}

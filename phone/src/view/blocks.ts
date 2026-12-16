// The list's blocks: a lead with its builders is one block, in the group of
// its most urgent session, and every other session is a block of its own. The
// same rules as the Mac window (Sources/Inbox.swift, blocks()), from less:
// a builder's row names the lead that it shows under (rows[].under), which
// the Mac works out, and idle builders are a count on their lead. A Kit from
// before that sends neither, so each of its rows is a block of its own.
// Pure: no DOM, no HTML.
import { agentRuns, leadsIn, type Group, type Placed, type Row } from './model.ts';
import { span, when, whenFull } from './time.ts';

/** How urgent each group is in a block, 0 first. This is not the order of the
 *  groups on the page (GROUPS). */
const URGENCY: Record<Group, number> = { needs_you: 0, working: 1, held: 2, waiting: 3, idle: 4 };

export type Block = {
  lead: Placed;
  /** Every builder under it, in one level, the most urgent first. */
  builders: Placed[];
  /** The group the block shows in: the one of its most urgent session. */
  group: Group;
};

/** The blocks that these rows make, in the order of the rows: a block has
 *  the place of its most urgent session. Each row is in exactly one block: a
 *  builder whose lead is not in the list is a block of its own, one of a
 *  builder goes under the top lead, and rows that lead in a loop go under
 *  the first of them. */
export function blocksOf(list: Placed[]): Block[] {
  const at = new Map(list.map((p, i) => [p, i]));
  const up = leadsIn(list);
  const head = (p: Placed): Placed => {
    const path = [p];
    for (;;) {
      const next = up(path[path.length - 1]);
      if (!next) return path[path.length - 1];
      const i = path.indexOf(next);
      if (i >= 0) return path.slice(i).reduce((a, b) => (at.get(b)! < at.get(a)! ? b : a));
      path.push(next);
    }
  };
  const urgent = (a: Placed, b: Placed) => URGENCY[a.row.group] - URGENCY[b.row.group] || at.get(a)! - at.get(b)!;
  const by = new Map<Placed, Placed[]>();
  for (const p of list) {
    const h = head(p);
    by.set(h, [...(by.get(h) ?? []), p]);
  }
  return [...by]
    .map(([lead, all]) => ({ lead, all: all.sort(urgent) }))
    .sort((a, b) => at.get(a.all[0])! - at.get(b.all[0])!)
    .map(({ lead, all }) => ({ lead, builders: all.filter((p) => p !== lead), group: all[0].row.group }));
}

/** The count in a group's heading: its blocks; under Needs you, each session
 *  that needs the person. */
export function countIn(group: Group, blocks: Block[]): number {
  if (group !== 'needs_you') return blocks.filter((b) => b.group === group).length;
  return blocks.reduce((n, b) => n + [b.lead, ...b.builders].filter((p) => p.row.group === group).length, 0);
}

/** An idle lead that goes up only so that its builders show under it: the Mac
 *  sends its name, link and time, so the page says nothing else of it. */
export const nameOnly = (row: Row) => row.group === 'idle' && !row.messages?.length;

/** "2 idle builders"; empty with none. */
export const idleWords = (n = 0) => (n ? `${n} idle ${n === 1 ? 'builder' : 'builders'}` : '');

/** How many sessions are in each state: "1 needs you · 2 working · 2 idle". */
export function stateCounts(rows: Placed[], idle = 0): string {
  const n = (g: Group) => rows.filter((p) => p.row.group === g).length;
  const needs = n('needs_you');
  return [
    needs ? `${needs} ${needs === 1 ? 'needs' : 'need'} you` : '',
    n('working') ? `${n('working')} working` : '',
    n('held') ? `${n('held')} held` : '',
    n('waiting') ? `${n('waiting')} waiting` : '',
    n('idle') + idle ? `${n('idle') + idle} idle` : '',
  ]
    .filter(Boolean)
    .join(' · ');
}

// ---------- a row's time and words ----------

/** When the person replied themselves where a row's item is about, or
 *  null: an idle row's newest kept message (it is handled), or the newest
 *  reply in a wait's thread (the wait still waits for the other person). */
export function repliedOf(row: Row): number | null {
  if (row.group === 'idle') return row.messages?.[0]?.replied ?? null;
  if (row.group === 'waiting') return row.waits.reduce((a, w) => Math.max(a, w.replied ?? 0), 0) || null;
  return null;
}

/** A row's time, and the word for what it is: "working" and "26 min", "idle"
 *  and "2 hr". In a block of another group the list says both, as its
 *  heading names the time of that group. */
export function timeOf(row: Row, now: number, tz: string): { word: string; time: string } {
  const t = row.time_at;
  if (t == null) return { word: '', time: '' };
  switch (row.group) {
    case 'needs_you':
      return { word: 'waiting', time: span(now - t) };
    case 'working':
      return { word: 'working', time: span(now - t) };
    case 'waiting':
      return { word: 'deadline', time: when(t, now, tz) };
    case 'held':
      return { word: 'goes on', time: when(t, now, tz) };
    case 'idle':
      return nameOnly(row) ? { word: 'idle', time: span(now - t) } : { word: 'message', time: when(t, now, tz) };
  }
}

const upper = (s: string) => s.slice(0, 1).toUpperCase() + s.slice(1);

/** What a builder says on its line: the start of its latest check-in, why it
 *  needs the person, or what it holds or waits for; first a check that
 *  fails, as that never fails silently. short: for a phone's narrow line,
 *  where the mark says the state, the reason alone. */
export function says(row: Row, now: number, tz: string): { long: string; short: string } {
  const doing = (): string => {
    if (row.group === 'working') {
      if (row.checkin?.note) return row.checkin.note;
      // its agents have their own place on the line
      return !row.background ? '' : row.background.agents ? row.background.what : row.sub;
    }
    if (row.group === 'waiting') return [row.sub, row.sub_warn ?? row.sub_strong].filter(Boolean).join(' · ');
    const rep = row.group === 'idle' ? repliedOf(row) : null;
    return [rep ? `You replied ${whenFull(rep, now, tz)}` : '', row.sub].filter(Boolean).join(' · ');
  };
  const fails = row.group !== 'waiting' && row.sub_warn ? upper(row.sub_warn) : '';
  const all = (words: string) => [fails, words].filter(Boolean).join(' · ');
  const why = row.group === 'needs_you' ? row.session?.why : null;
  return { long: all(doing()), short: all(why ? upper(why) : doing()) };
}

/** The agents of a session that run now: "3 agents"; empty with none. */
export function agentsNow(row: Row): string {
  const n = (row.agents ?? []).filter(agentRuns).length;
  return n ? `${n} ${n === 1 ? 'agent' : 'agents'}` : '';
}

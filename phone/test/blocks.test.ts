// The list's blocks (view/blocks.ts): a lead with its builders is one block,
// in the group of its most urgent session, and every session that went up is
// in exactly one block. The cases of the window's own test
// (tools/inbox-blocks-test.swift), on made-up sessions, then an old Kit's
// rows and two Macs.
import { describe, it, expect } from 'vitest';
import { agentFold, finishedCount, foldsIn, foldsOut, searchAll, type Agent, type Group, type Kit, type MacInfo, type Placed, type Row, type Snapshot } from '../src/view/model.ts';
import { agentsNow, blocksOf, countIn, idleWords, nameOnly, says, stateCounts, timeOf, type Block } from '../src/view/blocks.ts';

const AT = 1794587400;
const TZ = 'America/New_York';
const mac = (id: string): MacInfo => ({ id, name: id, state: 'live', last_seen: AT, kit: '1.150' });
const ONE = mac('mac_One');
const snap = { at: AT, mac: { name: 'One', tz: TZ, kit: '1.150', mod_ready: true }, rows: [] } as unknown as Snapshot;

/** A made-up row: only what each test says, over an empty one. */
const row = (cse: string, group: Group, over: Partial<Row> = {}): Row =>
  ({ id: cse, cse, sid: null, title: cse, url: '', group, time_at: AT - 60, late: false, sub: '', sub_strong: null, sub_warn: null, background: null, session: null, waits: [], ...over }) as Row;
const under = (cse: string, work = cse): Partial<Row> => ({ under: { cse, work } });
const put = (rows: Row[], m = ONE): Placed[] => rows.map((r) => ({ row: r, mac: m, snap }));
/** "working:Lead[a b]": the group, the lead, its builders in order. Checks
 *  each time that every row is in exactly one block. */
function words(list: Placed[]): string {
  const blocks = blocksOf(list);
  const all = blocks.flatMap((b) => [b.lead, ...b.builders]);
  expect(all.length).toBe(list.length);
  expect(new Set(all)).toEqual(new Set(list));
  return blocks.map((b: Block) => `${b.group}:${b.lead.row.cse}${b.builders.length ? `[${b.builders.map((p) => p.row.cse).join(' ')}]` : ''}`).join(' ');
}

describe('blocks', () => {
  it('puts a lead with a builder in each state in one block, in the most urgent one’s group and place', () => {
    const list = put([
      row('Old', 'needs_you'),
      row('Ask', 'needs_you', under('Lead')),
      row('Lead', 'working'),
      row('Other', 'working'),
      row('Run', 'working', under('Lead')),
      row('Wait', 'waiting', under('Lead')),
      row('Hold', 'held', under('Lead')),
      row('Said', 'idle', { ...under('Lead'), messages: [{ id: 'm', at: AT, text: 'Done.' } as any] }),
    ]);
    expect(words(list)).toBe('needs_you:Old needs_you:Lead[Ask Run Hold Wait Said] working:Other');
    const b = blocksOf(list);
    // each session that needs the person; in the other groups, the blocks
    expect(countIn('needs_you', b)).toBe(2);
    expect(countIn('working', b)).toBe(1);
    expect(countIn('waiting', b)).toBe(0);
    expect(countIn('held', b)).toBe(0);
  });
  it('counts each builder that needs the person under Needs you', () => {
    const b = blocksOf(put([row('A', 'needs_you', under('Lead')), row('B', 'needs_you', under('Lead')), row('Lead', 'idle')]));
    expect(b.length).toBe(1);
    expect(countIn('needs_you', b)).toBe(2);
  });
  it('gives an idle lead the group of its builder, and orders the states needs you, working, held, waiting, idle', () => {
    const order: Group[] = ['needs_you', 'working', 'held', 'waiting', 'idle'];
    for (const [i, g] of order.entries()) {
      expect(words(put([row('Lead', 'idle'), row('A', g, under('Lead'))]))).toBe(`${g}:Lead[A]`);
      for (const less of order.slice(i + 1)) {
        expect(words(put([row('Lead', 'idle'), row('A', less, under('Lead')), row('B', g, under('Lead'))]))).toBe(`${g}:Lead[B A]`);
      }
    }
  });
  it('keeps a builder whose lead is not in the list as a block of its own', () => {
    expect(words(put([row('One', 'working', under('Gone')), row('Two', 'waiting', under('Gone'))]))).toBe('working:One waiting:Two');
  });
  it('puts a builder of a builder under the top lead, in one level', () => {
    expect(words(put([row('Low', 'working', under('Mid')), row('Mid', 'held', under('Top')), row('Top', 'idle')]))).toBe('working:Top[Low Mid]');
    // the top one is not in the list: under the highest that is
    expect(words(put([row('Low', 'working', under('Mid')), row('Mid', 'held', under('Top'))]))).toBe('working:Mid[Low]');
  });
  it('loses no session when rows lead in a loop, or a row leads itself', () => {
    expect(words(put([row('A', 'working', under('C')), row('B', 'working', under('A')), row('C', 'working', under('B')), row('D', 'waiting', under('D'))]))).toBe('working:A[B C] waiting:D');
    // a builder of a session in the loop
    expect(words(put([row('X', 'needs_you', under('B')), row('A', 'working', under('B')), row('B', 'working', under('A'))]))).toBe('needs_you:A[X B]');
  });
  it('keeps the order of the rows in a tie, the same each time', () => {
    const list = put([row('B1', 'working', under('Lead')), row('S', 'working'), row('Lead', 'working'), row('B2', 'working', under('Lead')), row('B3', 'working', under('Lead'))]);
    expect(new Set(Array.from({ length: 5 }, () => words(list)))).toEqual(new Set(['working:Lead[B1 B2 B3] working:S']));
  });
  it('joins a builder only to the lead’s row from its own Mac', () => {
    const two = mac('mac_Two');
    const list = [...put([row('Lead', 'working'), row('A', 'working', under('Lead'))]), ...put([row('Lead', 'needs_you'), row('A', 'held', under('Lead')), row('B', 'working', under('Lead'))], two)];
    const b = blocksOf(list);
    expect(words(list)).toBe('working:Lead[A] needs_you:Lead[B A]');
    for (const x of b) expect(x.builders.every((p) => p.mac.id === x.lead.mac.id)).toBe(true);
    // the lead is on the other Mac only: a row of its own
    expect(words([...put([row('A', 'working', under('Lead'))]), ...put([row('Lead', 'working')], two)])).toBe('working:A working:Lead');
  });
  it('makes each row of a Kit from before this a block of its own, also two rows of one session', () => {
    expect(words(put([row('A', 'working', { lead: {} as any }), row('B', 'waiting'), row('B', 'held')]))).toBe('working:A waiting:B held:B');
  });
});

describe('what a builder’s line says', () => {
  it('says why it needs the person, its check-in, what it waits for, or a check that fails first', () => {
    const asks = row('Job card', 'needs_you', { sub: 'Asks: which plate goes first', session: { why: 'which plate goes first' } as any });
    expect(says(asks, AT, TZ)).toEqual({ long: 'Asks: which plate goes first', short: 'Which plate goes first' });
    const runs = row('Search', 'working', { checkin: { at: AT - 120, note: 'Racks 1 to 6 show their plates.' } });
    expect(says(runs, AT, TZ).long).toBe('Racks 1 to 6 show their plates.');
    expect(says(row('Search', 'working'), AT, TZ)).toEqual({ long: '', short: '' });
    expect(says(row('Labels', 'waiting', { sub: 'Waits for', sub_strong: 'an email reply' }), AT, TZ).long).toBe('Waits for · an email reply');
    expect(says({ ...runs, sub_warn: '1 check failing' }, AT, TZ).long).toBe('1 check failing · Racks 1 to 6 show their plates.');
  });
  it('gives each state its time and the word for it', () => {
    expect(timeOf(row('a', 'needs_you', { time_at: AT - 240 }), AT, TZ)).toEqual({ word: 'waiting', time: '4 min' });
    expect(timeOf(row('a', 'working', { time_at: AT - 2460 }), AT, TZ)).toEqual({ word: 'working', time: '41 min' });
    expect(timeOf(row('a', 'waiting'), AT, TZ).word).toBe('deadline');
    expect(timeOf(row('a', 'held'), AT, TZ).word).toBe('goes on');
    expect(timeOf(row('a', 'idle', { time_at: AT - 7200 }), AT, TZ)).toEqual({ word: 'idle', time: '2 hr' });
    expect(timeOf(row('a', 'idle', { time_at: null }), AT, TZ)).toEqual({ word: '', time: '' });
  });
  it('counts states, idle builders and running agents in words', () => {
    const list = put([row('a', 'needs_you'), row('b', 'needs_you'), row('c', 'working'), row('d', 'held'), row('e', 'waiting')]);
    expect(stateCounts(list, 2)).toBe('2 need you · 1 working · 1 held · 1 waiting · 2 idle');
    expect(stateCounts(list.slice(1, 2))).toBe('1 needs you');
    expect([idleWords(), idleWords(0), idleWords(1), idleWords(3)]).toEqual(['', '', '1 idle builder', '3 idle builders']);
    const a = (state: string, n: number) => Array.from({ length: n }, () => ({ state }) as Agent);
    expect(agentsNow(row('a', 'working', { agents: [...a('running', 3), ...a('done', 2)] }))).toBe('3 agents');
    expect(agentsNow(row('a', 'working', { agents: a('done', 2) }))).toBe('');
  });
  it('an idle row with no kept message is a lead that shows only its name', () => {
    expect(nameOnly(row('a', 'idle'))).toBe(true);
    expect(nameOnly(row('a', 'idle', { messages: [{} as any] }))).toBe(false);
    expect(nameOnly(row('a', 'working'))).toBe(false);
  });
});

describe('the agents’ line on a row', () => {
  const a = (running: number, done: number): Agent[] => [
    ...Array.from({ length: running }, (_, i) => ({ id: `r${i}`, state: 'running' }) as Agent),
    ...Array.from({ length: done }, (_, i) => ({ id: `d${i}`, state: i % 2 ? 'done' : 'ended' }) as Agent),
  ];
  it('says how many run and how many finished', () => {
    expect(agentFold(a(3, 23))).toBe('3 agents running · 23 finished');
    expect(agentFold(a(1, 0))).toBe('1 agent running');
    expect(agentFold(a(0, 1))).toBe('1 agent finished');
    expect(agentFold(a(0, 8))).toBe('8 agents finished');
  });
  it('says at least so many when the list is full, as the Mac sends 30 at most', () => {
    expect(finishedCount(a(3, 27))).toBe('27+');
    expect(agentFold(a(3, 27))).toBe('3 agents running · 27+ finished');
    expect(agentFold(a(0, 30))).toBe('30+ agents finished');
  });
  it('keeps which are open in a cookie of ids, and drops what is not one', () => {
    expect(foldsIn(foldsOut(['session_01A', 'session_01B']))).toEqual(['session_01A', 'session_01B']);
    expect(foldsIn(undefined)).toEqual([]);
    expect(foldsIn('~session_01A~"><b>~')).toEqual(['session_01A']);
    expect(foldsIn(foldsOut(Array.from({ length: 60 }, (_, i) => `s${i}`))).length).toBe(40);
  });
});

describe('the search', () => {
  it('finds a builder by its name, its lead’s name and its folder; with no lead found it is a row of its own', () => {
    const rows = [
      row('Lead', 'idle', { title: 'Plate room board' }),
      row('One', 'working', { ...under('Lead', 'Search'), title: 'Search for plates', folder: 'plate-search' }),
      row('Two', 'held', { ...under('Lead', 'Wash log'), title: 'Plate room board · Wash log' }),
      row('Three', 'working', { title: 'Dock door repair' }),
    ];
    const k = { base: '', now: AT, email: '', macs: [ONE], snaps: { [ONE.id]: { ...snap, rows } }, archived: {}, records: [] } as Kit;
    const find = (q: string) => words(searchAll(k, q).rows);
    expect(find('plate room')).toBe('working:Lead[One Two]');
    expect(find('wash')).toBe('held:Two');
    expect(find('plate-search')).toBe('working:One');
    expect(find('for plates')).toBe('working:One');
    expect(find('dock')).toBe('working:Three');
  });
});

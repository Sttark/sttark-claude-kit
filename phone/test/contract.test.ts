// The server's checks are the contract's: every fixture passes them, every
// invalid case fails, and a field planted anywhere in a message fails
// (schema/check.mjs checks the schemas the same way, with its own code).
import { describe, it, expect } from 'vitest';
import { readFileSync, readdirSync } from 'node:fs';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { checkLink, checkMessage, EVENTS, type Direction } from '../src/lib/contract.ts';
import { MAX_ARCHIVED } from '../src/view/model.ts';

const fixtures = fileURLToPath(new URL('../fixtures/', import.meta.url));
const read = (...p: string[]) => JSON.parse(readFileSync(join(fixtures, ...p), 'utf8'));
const DIRS: Direction[] = ['server_to_mac', 'mac_to_server', 'phone_to_server', 'server_to_phone'];

/** Every object in a value, as a path to plant a field at. */
function objects(v: any, path: (string | number)[] = [], out: (string | number)[][] = []) {
  if (Array.isArray(v)) v.forEach((x, i) => objects(x, [...path, i], out));
  else if (v && typeof v === 'object') {
    out.push(path);
    for (const [k, x] of Object.entries(v)) objects(x, [...path, k], out);
  }
  return out;
}
function plant(v: any, path: (string | number)[]) {
  const copy = structuredClone(v);
  let node = copy;
  for (const p of path) node = node[p];
  node.planted_extra = 'x';
  return copy;
}

describe('contract', () => {
  it('every message fixture passes, and a field planted in any of its objects fails', () => {
    let planted = 0;
    for (const d of DIRS) {
      for (const m of read('messages', `${d}.json`)) {
        expect(checkMessage(d, m), `${d} ${m.event}`).toMatchObject({ ok: true });
        for (const p of objects(m)) {
          planted++;
          expect(checkMessage(d, plant(m, p)).ok, `${d} ${m.event} at ${p.join('.')}`).toBe(false);
        }
      }
    }
    expect(planted).toBeGreaterThan(150);
  });

  it('every invalid case fails', () => {
    for (const f of readdirSync(join(fixtures, 'invalid'))) {
      const target = f.replace(/\.json$/, '');
      if (!DIRS.includes(target as Direction)) continue;
      for (const c of read('invalid', f)) expect(checkMessage(target as Direction, c.value).ok, `${f}: ${c.why}`).toBe(false);
    }
  });

  it('a snapshot takes alerts_off, idle rows and kept messages; one from a Kit before them still passes', () => {
    const snapshot = (payload: any) => ({ event: 'snapshot', success: true, payload });
    const snap = read('snapshot.macbook-pro.json');
    expect(snap.flags.alerts_off).toBe(true);
    const idle = snap.rows.filter((r: any) => r.group === 'idle' && r.messages);
    expect(idle.length).toBeGreaterThan(0);
    expect(idle.every((r: any) => r.messages.length > 0 && r.sub.startsWith('Message: '))).toBe(true);
    expect(snap.rows.some((r: any) => r.group !== 'idle' && r.messages)).toBe(true);
    expect(checkMessage('mac_to_server', snapshot(snap))).toMatchObject({ ok: true });
    // The server forwards it to the person's pages as it came.
    expect(checkMessage('server_to_phone', { event: 'snapshot', success: true, payload: { mac: 'mac_7Hq2Lx9Kp4', snapshot: snap } })).toMatchObject({ ok: true });
    // A Kit before them sends none of the three.
    const old = structuredClone(snap);
    delete old.flags.alerts_off;
    old.rows = old.rows.filter((r: any) => r.group !== 'idle');
    for (const r of old.rows) delete r.messages;
    expect(checkMessage('mac_to_server', snapshot(old))).toMatchObject({ ok: true });
    // At most 3 messages, text at most 1000, why at most 80, no field it does not know (a link never goes up).
    const row = idle[0];
    const bad = (change: (r: any) => void) => {
      const s = structuredClone(snap);
      change(s.rows.find((r: any) => r.cse === row.cse));
      return checkMessage('mac_to_server', snapshot(s)).ok;
    };
    expect(bad((r) => (r.messages = [r.messages[0], r.messages[0], r.messages[0]]))).toBe(true);
    expect(bad((r) => (r.messages = [r.messages[0], r.messages[0], r.messages[0], r.messages[0]]))).toBe(false);
    expect(bad((r) => (r.messages[0].text = 'x'.repeat(1000)))).toBe(true);
    expect(bad((r) => (r.messages[0].text = 'x'.repeat(1001)))).toBe(false);
    expect(bad((r) => (r.messages[0].why = 'y'.repeat(81)))).toBe(false);
    expect(bad((r) => (r.messages[0].subject = 's'.repeat(161)))).toBe(false);
    expect(bad((r) => (r.messages[0].url = 'https://claude.ai/code/x'))).toBe(false);
    expect(bad((r) => delete r.messages[0].at)).toBe(false);
    expect(bad((r) => (r.group = 'local'))).toBe(false);
    expect(checkMessage('mac_to_server', snapshot({ ...snap, flags: { ...snap.flags, alerts_off: 'yes' } })).ok).toBe(false);
    // Every invalid snapshot case fails here too.
    for (const c of read('invalid', 'snapshot.json')) expect(checkMessage('mac_to_server', snapshot(c.value)).ok, c.why).toBe(false);
  });

  it('a snapshot takes which lead a builder shows under, its count of idle builders, and an idle lead with only its name; one from a Kit before them still passes', () => {
    const snapshot = (payload: any) => ({ event: 'snapshot', success: true, payload });
    const snap = read('snapshot.macbook-pro.json');
    const here = new Set(snap.rows.map((r: any) => r.cse));
    const built = snap.rows.filter((r: any) => r.under);
    expect(built.length).toBeGreaterThan(3);
    expect(built.every((r: any) => here.has(r.under.cse))).toBe(true);
    // the one idle row with no message: the lead of sessions that are active, with nothing else in it
    const lead = snap.rows.filter((r: any) => r.group === 'idle' && !r.messages);
    expect(lead.length).toBe(1);
    expect(snap.rows.some((r: any) => r.under?.cse === lead[0].cse && r.group !== 'idle')).toBe(true);
    expect(lead[0]).toMatchObject({ sid: null, sub: '', sub_strong: null, sub_warn: null, background: null, session: null, waits: [] });
    for (const x of ['messages', 'agents', 'folder', 'alerts', 'checkin', 'lead', 'under']) expect(lead[0]).not.toHaveProperty(x);
    // a count, never names; a lead's id, never its title
    const bad = (change: (r: any) => void) => {
      const s = structuredClone(snap);
      change(s.rows.find((r: any) => r.cse === built[0].cse));
      return checkMessage('mac_to_server', snapshot(s)).ok;
    };
    expect(bad(() => {})).toBe(true);
    expect(bad((r) => (r.idle_builders = ['Wash log']))).toBe(false);
    expect(bad((r) => (r.under.title = 'Plate room board'))).toBe(false);
    expect(bad((r) => delete r.under.work)).toBe(false);
    const old = structuredClone(snap);
    old.rows = old.rows.filter((r: any) => r.group !== 'idle' || r.messages);
    for (const r of old.rows) {
      delete r.under;
      delete r.idle_builders;
    }
    expect(checkMessage('mac_to_server', snapshot(old))).toMatchObject({ ok: true });
  });

  it('a snapshot takes Levels Claude can pick, in Settings and for one session; one from a Kit before it still passes', () => {
    const snapshot = (payload: any) => ({ event: 'snapshot', success: true, payload });
    const snap = read('snapshot.macbook-pro.json');
    expect(snap.flags.effort_range).toEqual({ min: 'medium', max: 'xhigh' });
    expect(snap.rows.filter((r: any) => r.session?.effort_range).length).toBe(1);
    expect(snap.rows.some((r: any) => r.session && r.session.effort_range === null)).toBe(true);
    const old = structuredClone(snap);
    delete old.flags.effort_range;
    for (const r of old.rows) if (r.session) delete r.session.effort_range;
    expect(checkMessage('mac_to_server', snapshot(old))).toMatchObject({ ok: true });
    const bad = (change: (s: any) => void) => {
      const s = structuredClone(snap);
      change(s);
      return checkMessage('mac_to_server', snapshot(s)).ok;
    };
    expect(bad((s) => (s.flags.effort_range = null))).toBe(false);
    expect(bad((s) => (s.flags.effort_range = { min: 'medium' }))).toBe(false);
    expect(bad((s) => (s.rows[0].session.effort_range = { min: 'low', max: 'extra' }))).toBe(false);
    expect(bad((s) => (s.rows[0].session.effort_range = 'low'))).toBe(false);
  });

  it('a row takes what a builder has from its lead, and how many builders a lead has; one from a Kit before it still passes', () => {
    const snap = read('snapshot.macbook-pro.json');
    const ok = (change: (builder: any, lead: any) => void) => {
      const s = structuredClone(snap);
      change(s.rows.find((r: any) => r.lead), s.rows.find((r: any) => r.builders));
      return checkMessage('mac_to_server', { event: 'snapshot', success: true, payload: s }).ok;
    };
    expect(ok(() => {})).toBe(true);
    expect(ok((b, l) => (delete b.lead, delete l.builders))).toBe(true);
    expect(ok((b) => (b.lead = { limit_mode: { mode: 'follow', at: null }, effort_range: { min: 'medium', max: 'xhigh' } }))).toBe(true);
    expect(ok((b) => (b.lead = null))).toBe(false);
    expect(ok((b) => (b.lead.cse = 'session_01SampleHvacUpdates'))).toBe(false);
    expect(ok((b) => (b.lead.limit_mode.mode = 'lead'))).toBe(false);
    expect(ok((_, l) => (l.builders.limit = -1))).toBe(false);
    expect(ok((_, l) => delete l.builders.range)).toBe(false);
  });

  it('a usage list takes each lead with its builders as one row; one from a Kit or a server before it still passes', () => {
    const usage = (payload: any) => ({ event: 'usage', success: true, payload });
    const ok = (l: any) => checkMessage('mac_to_server', usage(l)).ok;
    // the Mac's own lists, alone and in blocks, and the pages' sample with a lead of 3 builders
    const blocks = read('from-mac', 'usage-blocks.json');
    expect(ok(read('from-mac', 'usage.json'))).toBe(true);
    expect(ok(blocks)).toBe(true);
    const list = read('usage.macbook-pro.json');
    expect(ok(list)).toBe(true);
    const lead = list.rows.find((r: any) => r.builders);
    expect(lead).toMatchObject({ title: 'HVAC updates', own_share: 3.1 });
    expect(lead.builders.map((b: any) => b.work)).toEqual(['Filter dates', 'Fan schedule', 'Sensor map']);
    expect(blocks.rows.some((r: any) => r.builders && r.own_share === 0)).toBe(true);
    // the server forwards it to the person's pages as it came
    expect(checkMessage('server_to_phone', { event: 'usage', success: true, payload: { mac: 'mac_7Hq2Lx9Kp4', list: blocks } })).toMatchObject({ ok: true });
    // a list with no block fields, as before
    const old = structuredClone(list);
    for (const r of old.rows) {
      delete r.own_share;
      delete r.builders;
    }
    expect(ok(old)).toBe(true);
    const bad = (change: (r: any) => void) => {
      const l = structuredClone(list);
      change(l.rows.find((r: any) => r.builders));
      return ok(l);
    };
    expect(bad(() => {})).toBe(true);
    expect(bad((r) => (r.builders_more = 2))).toBe(true);
    expect(bad((r) => (r.builders = []))).toBe(true);
    expect(bad((r) => (r.builders[0].folder = 'src'))).toBe(false);
    expect(bad((r) => (r.builders[0].work = ''))).toBe(false);
    expect(bad((r) => (r.builders[0].share = 101))).toBe(false);
    expect(bad((r) => delete r.builders[0].cse)).toBe(false);
    expect(bad((r) => (r.builders[0].builders = []))).toBe(false);
    expect(bad((r) => (r.builders = r.builders[0]))).toBe(false);
    expect(bad((r) => (r.builders = Array(101).fill(r.builders[0])))).toBe(false);
    expect(bad((r) => delete r.own_share)).toBe(false);
    expect(bad((r) => delete r.builders)).toBe(false);
    expect(bad((r) => (r.builders_more = 0))).toBe(false);
    // every invalid usage case fails here too
    for (const c of read('invalid', 'usage.json')) expect(ok(c.value), c.why).toBe(false);
  });

  it('refuses an event of the other direction, and what is not a message', () => {
    expect(checkMessage('mac_to_server', { event: 'welcome', success: true, payload: { phones: 0, watching: false } }).ok).toBe(false);
    expect(checkMessage('phone_to_server', [1]).ok).toBe(false);
    expect(checkMessage('phone_to_server', null).ok).toBe(false);
    expect([...EVENTS.mac_to_server].sort()).toEqual(['archived', 'archived_delta', 'auth', 'bye', 'remind', 'result', 'snapshot', 'unlink', 'usage']);
    expect([...EVENTS.phone_to_server].sort()).toEqual(['action', 'hello', 'open_archived', 'open_usage', 'visible']);
  });

  it('has one limit for an archived list, the same in the schema and the code', () => {
    const defs = JSON.parse(readFileSync(new URL('../schema/archived.v1.json', import.meta.url), 'utf8')).$defs;
    expect([defs.items.maxItems, defs.ids.maxItems, defs.count.maximum]).toEqual([MAX_ARCHIVED, MAX_ARCHIVED, MAX_ARCHIVED]);
  });

  it('the link refusals and answers have their shape', () => {
    expect(checkLink('refusal', { error: 'mac_taken', words: 'Make a new Mac id and ask again.' })).toEqual({ ok: true });
    expect(checkLink('refusal', { error: 'nope', words: 'x' }).ok).toBe(false);
    expect(checkLink('poll', { status: 'waiting', email: null, name: null })).toEqual({ ok: true });
    expect(checkLink('poll', { status: 'linked', email: 'someone@example.com', name: 'x' }).ok).toBe(false);
  });
});

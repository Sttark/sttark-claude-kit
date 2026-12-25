// The phone pages as drawn from the Kit's data (view/render.ts), the same
// code on the server and in the browser: the four groups, a Mac that is
// away, several Macs, every action's answer, BASE_PATH in every link, and
// the data from the database (lib/state.ts), with Remove for a Mac.
import { describe, it, expect, beforeEach } from 'vitest';
import { readFileSync } from 'node:fs';
import { agentTime, draw, resultHtml, type View } from '../src/view/render.ts';
import { FIRST_ROWS, MAX_ARCHIVED, changeArchived, emptyUi, followedRange, moreRows, periodOf, rangeWith, usageQuery, usageView, type Kit, type MacInfo, type Snapshot, type UsageView } from '../src/view/model.ts';
import { ago, span, until, when } from '../src/view/time.ts';
import { db, resetDbForTests } from '../src/lib/db.ts';
import { loadKit, kitJson } from '../src/lib/state.ts';
import { macState, removeOwnMac } from '../src/lib/macs.ts';
import { manyArchived, seed, sample } from './sample.mjs';

const fixture = (f: string) => JSON.parse(readFileSync(new URL(`../fixtures/${f}`, import.meta.url), 'utf8'));
const PRO = 'mac_7Hq2Lx9Kp4';
const MINI = 'mac_2Vd8Rt5Wn1';
const AT = 1794587400;

function kit(over: Partial<Kit> = {}, macs?: MacInfo[]): Kit {
  const pro: Snapshot = fixture('snapshot.macbook-pro.json');
  const mini: Snapshot = fixture('snapshot.mac-mini-away.json');
  return {
    base: '',
    now: AT,
    email: 'avery.stone@sttark.com',
    macs: macs ?? [
      { id: PRO, name: 'MacBook Pro', state: 'live', last_seen: AT, kit: '1.140' },
      { id: MINI, name: 'Mac mini', state: 'asleep', last_seen: mini.at, kit: '1.139' },
    ],
    snaps: { [PRO]: pro, [MINI]: mini },
    archived: { [PRO]: fixture('archived.json').items },
    records: [],
    ...over,
  };
}
const one = () => kit({}, [{ id: PRO, name: 'MacBook Pro', state: 'live', last_seen: AT, kit: '1.140' }]);
const html = (v: View, k = kit(), ui = emptyUi()) => draw(v, k, ui).html;
/** A block on a list: from the link to its row to the next block. */
const rowOf = (h: string, cse: string) => {
  const from = h.indexOf(`<a class="row" href="/s/${cse}`);
  expect(from).toBeGreaterThan(0);
  const next = h.indexOf('<a class="row"', from + 1);
  return h.slice(from, next < 0 ? undefined : next);
};

describe('Sessions', () => {
  it('draws the groups, Needs you first, then Idle with a message, then the Macs away', () => {
    const h = html({ page: 'sessions' });
    const order = ['Needs you', 'Claude working', 'Waiting on someone else', 'Held at usage limit', 'Idle with a message', 'Macs away'].map((w) => h.indexOf(`>${w} <`));
    expect(order.every((i) => i > 0)).toBe(true);
    expect([...order].sort((a, b) => a - b)).toEqual(order);
  });
  it('leaves the sessions of a Mac that is away out of the groups, and stands one row for it', () => {
    const h = html({ page: 'sessions' });
    expect(h).not.toContain('Nozzle check page');
    expect(h).toContain('Mac mini');
    expect(h).toMatch(/Asleep since [^<]+\. 2 sessions then\./);
  });
  it('gives each row its page and a ↗ named Open in Claude', () => {
    const h = html({ page: 'sessions' });
    expect(h).toContain('href="/s/session_01SampleOrderLogin"');
    expect(h).toContain('href="https://claude.ai/code/session_01SampleOrderLogin" target="_blank" rel="noopener" aria-label="Open in Claude"');
  });
  it('marks each row whose alerts are off (every session starts off) with a bell with a line through it and its words, not one turned on', () => {
    const h = html({ page: 'sessions' });
    expect(h).toMatch(/>Powder watch<\/span><span class="alerts-off"><svg[^>]*>.*?<\/svg><span class="vh">Alerts off<\/span><\/span>/);
    expect(h).toMatch(/>Press color<\/span>(<span class="lvl[^"]*">[^<]*<\/span>)?<span class="alerts-off">/);
    // turned on by hand: no mark
    expect(h).toMatch(/>Order page login<\/span><\/div>/);
    expect(h).toMatch(/>Laminator quote<\/span><\/div>/);
    expect(h.match(/class="alerts-off"/g)?.length).toBeGreaterThan(5);
  });
  it('names the Mac on a row only with more than one Mac', () => {
    expect(html({ page: 'sessions' })).toContain('<span class="mac">MacBook Pro</span>');
    expect(html({ page: 'sessions' }, one())).not.toContain('<span class="mac">');
  });
  it('searches every session, archived ones too, with Archived as the last group', () => {
    const h = html({ page: 'sessions' }, kit(), { ...emptyUi(), q: 'lam' });
    expect(h).toContain('Laminator quote');
    expect(h).not.toContain('Press color');
    // the archived one, after the groups, with its count and the day it was archived
    expect(h).toMatch(/>Archived <span class="n">1<\/span>/);
    expect(h.indexOf('Laminator quote')).toBeLessThan(h.indexOf('Laminator RFQ'));
    expect(h).toContain('href="/archived/session_01SampleLaminatorRfq?from=search"');
    expect(h).toMatch(/Laminator RFQ<\/span><\/div><div class="sub"><span class="mac">MacBook Pro<\/span><\/div><\/div><span class="time">Wed 9:30 AM<\/span>/);
    // a row opens the session's page, whose way back is the search
    expect(h).toContain('href="/s/session_01SampleLaminator?from=search"');
    // no Macs away under a search
    expect(h).not.toContain('Macs away');
    expect(html({ page: 'sessions' }, kit(), { ...emptyUi(), q: 'zzz' })).toContain('No session matches “zzz”');
  });
  it('finds a session by its name, folder, waits, check-in and messages, with case and accents ignored', () => {
    const find = (q: string) => html({ page: 'sessions' }, one(), { ...emptyUi(), q });
    expect(find('web path drawing')).toContain('>Laminator quote<'); // what a wait is for
    expect(find('purchasing')).toContain('>Laminator quote<'); // its folder
    expect(find('matte profile')).toContain('>Press color<'); // its last check-in
    expect(find('crate size')).toContain('>Freight quotes<'); // a kept message
    expect(find('order-site')).toContain('>Order page login<');
    expect(find('ORDER LOGIN')).toContain('>Order page login<'); // every word, in any order, any case
    expect(find('order zzz')).toContain('No session matches “order zzz”');
    expect(find('blind_control')).toContain('>Blinds Wi-Fi watchdog<'); // an archived session's folder
    expect(find('powdér')).toContain('>Powder watch<'); // accents ignored
    // what it looks at, when nothing matches
    expect(find('zzz')).toContain('Search looks at each session’s name, folder, waits, agents, last check-in and messages, archived sessions too.');
  });
  it('finds the sessions of a Mac that is away, in gray as of its last list', () => {
    const h = html({ page: 'sessions' }, kit(), { ...emptyUi(), q: 'label printer' });
    expect(h).toContain('href="/s/session_01SampleBinLabels?from=search"');
    expect(h).toContain(`<li class="stale"><a class="row" href="/s/session_01SampleBinLabels?from=search"`);
    expect(html({ page: "sessions" }, kit(), { ...emptyUi(), q: "lam" })).toContain(`<li><a class="row" href="/s/session_01SampleLaminator?from=search"`);
  });
  it('shows a session’s folder on its page, which the search finds it by', () => {
    expect(html({ page: 'session', cse: 'session_01SampleLaminator', from: 'search' }, one())).toContain('<p class="page-sub">Folder <span class="folder">purchasing</span></p>');
    expect(html({ page: 'session', cse: 'session_01SampleLaminator', from: 'search' })).toContain('<p class="page-sub">On MacBook Pro · Folder <span class="folder">purchasing</span></p>');
    expect(html({ page: 'session', cse: 'session_01SampleHvacUpdates', from: 'sessions' }, one())).not.toContain('class="page-sub"');
  });
  it('goes back to the search from a session it found, also an archived one', () => {
    const s = html({ page: 'session', cse: 'session_01SampleLaminator', from: 'search' });
    expect(s).toContain('<nav class="crumbs" aria-label="Back"><a href="/?find=1" data-act="back">');
    expect(s).toContain('Search</a></nav>');
    const d = draw({ page: 'archived-item', cse: 'session_01SampleLaminatorRfq', from: 'search' }, kit(), emptyUi());
    expect(d.html).toContain('<a href="/?find=1" data-act="back">');
    expect(d.tab).toBe('sessions');
    expect(d.html).toContain('Unarchive</button>');
    // from the Archived tab, back to it
    const a = draw({ page: 'archived-item', cse: 'session_01SampleLaminatorRfq' }, kit(), emptyUi());
    expect(a.html).toContain('<a href="/archived" data-act="back">');
    expect(a.tab).toBe('archived');
  });
  it('says how to link a Mac when none is linked', () => {
    expect(html({ page: 'sessions' }, kit({ snaps: {}, archived: {} }, []))).toContain('No Mac linked yet');
  });
  it('says no Mac is live when every Mac is away', () => {
    const k = kit({}, [
      { id: PRO, name: 'MacBook Pro', state: 'quit', last_seen: AT, kit: '1.140' },
      { id: MINI, name: 'Mac mini', state: 'asleep', last_seen: AT, kit: '1.139' },
    ]);
    const h = html({ page: 'sessions' }, k);
    expect(h).toContain('No Mac is live now');
    expect(h).toContain('The Kit quit at');
  });
  it('shows the latest progress check-in on a working row, with its age, and none on a row without one', () => {
    const h = html({ page: 'sessions' }, one());
    expect(h).toContain('<span class="ck-age">Check-in 2 min ago:</span> It finished the matte profile');
    expect(h.match(/class="ck"/g)?.length).toBe(1);
  });
  it('shows no check-in when the work ended, or from a Kit that sends none', () => {
    const k = one();
    const press = k.snaps[PRO].rows.find((r) => r.title === 'Press color')!;
    press.group = 'needs_you';
    expect(html({ page: 'sessions' }, k)).not.toContain('class="ck"');
    press.group = 'working';
    delete press.checkin;
    expect(html({ page: 'sessions' }, k)).not.toContain('class="ck"');
  });
  it('escapes every word from a Mac', () => {
    const k = one();
    k.snaps[PRO].rows[0].title = '<img src=x onerror=alert(1)>';
    const h = html({ page: 'sessions' }, k);
    expect(h).not.toContain('<img src=x');
    expect(h).toContain('&lt;img src=x onerror=alert(1)&gt;');
  });
});

describe('One session', () => {
  it('shows the whole check-in of a working session, with when it was written', () => {
    const h = html({ page: 'session', cse: 'session_01SamplePressColor', from: 'sessions' }, one());
    expect(h).toContain('>Last check-in</h2><div class="card ck-card"><p>It finished the matte profile and printed the test strip, and the blues match the reference. Next it checks the reds against the proof.</p><p class="ck-when">2 min ago, at ');
    expect(h).toContain('A new one every 15 min while the work runs.');
    expect(html({ page: 'session', cse: 'session_01SampleHvacUpdates', from: 'sessions' }, one())).not.toContain('check-in');
  });
  it('has Open in Claude as its one green button, and Stop and Stop watching for a wait, with no Bring it back now', () => {
    const h = html({ page: 'session', cse: 'session_01SampleLaminator', from: 'sessions' });
    expect(h.match(/class="btn full"/g)?.length).toBe(1);
    expect(h).toContain('Waits on 2 email replies');
    expect(h.match(/data-act="stop"/g)?.length).toBe(2);
    expect(h).not.toContain('Bring it back now');
    expect(h).toContain('Stop watching');
    expect(h).not.toContain('data-act="unarchive"');
    expect(h).toContain('It does not run while it waits.');
    expect(h).toContain('Check failing since');
  });
  it('offers Unarchive next to Stop watching on a wait whose session is archived', () => {
    const k = one();
    for (const s of Object.values(k.snaps)) for (const r of s.rows) if (r.cse === 'session_01SampleLaminator') r.archived = true;
    const h = html({ page: 'session', cse: 'session_01SampleLaminator', from: 'sessions' }, k);
    expect(h).toContain('data-act="unarchive"');
    expect(h.indexOf('data-act="unarchive"')).toBeLessThan(h.indexOf('data-act="stopall"'));
    expect(h).not.toContain('Bring it back');
  });
  it('says You replied on a wait whose thread the person replied in, and that it still waits; its row says so first', () => {
    const h = html({ page: 'session', cse: 'session_01SampleLaminator', from: 'sessions' }, one());
    expect(h).toMatch(/<div class="w-what">Supplier&#39;s reply to the deposit email<\/div><div class="w-by">[^<]+<\/div><div class="w-rep">You replied 10:30 AM\. It still waits for their reply\.<\/div>/);
    // the other wait: no reply of the person's, no line
    expect(h.match(/class="w-rep"/g)?.length).toBe(1);
    // its Stop and the session's buttons stay: the wait goes on
    expect(h.match(/data-act="stop"/g)?.length).toBe(2);
    const s = html({ page: 'sessions' }, one());
    expect(s).toContain('<span class="warn">1 check failing</span> · <span class="rep">You replied 10:30 AM</span> · 2 email replies</div>');
  });
  it('shows "Sending..." on the button that sent, and holds the others', () => {
    const h = html({ page: 'session', cse: 'session_01SampleHvacUpdates', from: 'sessions' }, kit(), { ...emptyUi(), sending: 'lvl:high' });
    expect(h).toMatch(/data-level="high"[^>]*>Sending\.\.\.</);
    expect(h).toMatch(/data-level="low"[^>]*aria-disabled="true"/);
  });
  it('shows a session of a Mac that is away as of its time, with no buttons', () => {
    const h = html({ page: 'session', cse: 'session_01SampleNozzleCheck', from: `mac:${MINI}` });
    expect(h).toContain('As of ');
    expect(h).toContain('Mac mini is asleep.');
    expect(h).toContain('Actions work when this Mac is back.');
    expect(h).not.toContain('data-act="level"');
    expect(h).not.toContain('<select');
    expect(h).toContain('Open in Claude');
    expect(h).toContain(`href="/mac/${MINI}"`);
  });
  it('says so when the session is no longer in the list', () => {
    const d = draw({ page: 'session', cse: 'session_gone', from: 'usage' }, kit(), emptyUi());
    expect(d.status).toBe(404);
    expect(d.html).toContain('This session is not in your list now');
    expect(d.html).toContain('href="/usage"');
  });
  it('lists its changes from the phone, with the time', () => {
    const k = kit({ records: [{ at: AT, mac: PRO, cse: 'session_01SampleLaminator', act: 'set_level', reason: 'ok', words: 'Set effort to High from the phone.' }] });
    expect(html({ page: 'session', cse: 'session_01SampleLaminator', from: 'sessions' }, k)).toMatch(/Set effort to High from the phone, \d+:\d\d [AP]M/);
  });
  it('has the Alerts switch: on with the Reach me by ways, off with where its messages go', () => {
    // Reach me by's Alerts on, on the Mac
    const k = kit();
    delete k.snaps[PRO].flags.alerts_off;
    const on = html({ page: 'session', cse: 'session_01SampleLaminator', from: 'sessions' }, k);
    expect(on).toMatch(/role="switch" aria-checked="true" aria-labelledby="al-h" data-act="alerts"[^>]*>On </);
    expect(on).toContain('On: it reaches you by Google Chat and Claude app, as set in Reach me by on your Mac.');
    const off = html({ page: 'session', cse: 'session_01SamplePowderWatch', from: 'sessions' }, k);
    expect(off).toMatch(/role="switch" aria-checked="false" aria-labelledby="al-h" data-act="alerts"[^>]*>Off </);
    expect(off).toContain('Its messages stay here and in the Kit on your Mac.');
    expect(off).toContain('Then its message stays in the Kit on this session, since its alerts are off.');
    const sending = html({ page: 'session', cse: 'session_01SamplePowderWatch', from: 'sessions' }, k, { ...emptyUi(), sending: 'alerts' });
    expect(sending).toMatch(/data-act="alerts"[^>]*>Sending\.\.\. </);
    // Reach me by's Alerts off on the Mac (the fixture): a session's own switch still shows, and says nothing goes out now
    expect(html({ page: 'session', cse: 'session_01SampleLaminator', from: 'sessions' })).toContain(
      'On, but alerts are off for every session in Reach me by on your Mac, so its messages stay in the Kit.',
    );
  });
  it('has Levels Claude can pick under Effort, before At the usage limit: Same as Settings with the range in Settings', () => {
    // a session that waits gets it too: a range is a lasting setting
    const h = html({ page: 'session', cse: 'session_01SampleLaminator', from: 'sessions' });
    expect(h).toContain('<label class="sub-h" for="range-sel">Levels Claude can pick</label>');
    expect(h.indexOf('id="eff-h"')).toBeLessThan(h.indexOf('for="range-sel"'));
    expect(h.indexOf('for="range-sel"')).toBeLessThan(h.indexOf('for="limit-sel"'));
    expect(h).toMatch(/<select id="range-sel" data-act="range" data-k="range"><option value="settings" selected>Same as Settings \(Medium to Extra\)<\/option><option value="own">Its own levels<\/option><\/select>/);
    expect(h).not.toContain('class="range-ends"');
    expect(h).toContain('<p class="why">Settings: Auto effort and its agents pick from Medium to Extra. A level you pick yourself can be any level.</p>');
    // a Kit with no range in Settings sends none: every level
    const k = kit();
    delete k.snaps[PRO].flags.effort_range;
    expect(html({ page: 'session', cse: 'session_01SampleLaminator', from: 'sessions' }, k)).toContain('>Same as Settings (Low to Max)</option>');
  });
  it('has Its own levels with From and To, each with its label, under the select', () => {
    const h = html({ page: 'session', cse: 'session_01SampleKitDesign', from: 'sessions' });
    expect(h).toContain('<option value="own" selected>Its own levels</option>');
    expect(h).toMatch(/<div class="range-ends"><div class="range-end"><label for="range-min">From<\/label><div class="select-wrap"><select id="range-min" data-act="range" data-k="range:min">.*?<\/select>/);
    expect(h).toMatch(/<label for="range-max">To<\/label><div class="select-wrap"><select id="range-max" data-act="range" data-k="range:max">/);
    expect(h).toContain('<option value="low">Low</option><option value="medium">Medium</option><option value="high" selected>High</option><option value="xhigh">Extra</option><option value="max">Max</option></select>');
    expect(h).toMatch(/<option value="xhigh">Extra<\/option><option value="max" selected>Max<\/option><\/select>.*?<\/div><\/div><\/div><p class="why">Only this session/);
    expect(h).toContain('Only this session: Auto effort and its agents pick from High to Max, whatever Settings says. A level you pick yourself can be any level.');
    expect(h.indexOf('id="range-sel"')).toBeLessThan(h.indexOf('id="range-min"'));
  });
  it('shows "Sending..." in the select that sent, and holds the others', () => {
    const k = kit();
    const min = html({ page: 'session', cse: 'session_01SampleKitDesign', from: 'sessions' }, k, { ...emptyUi(), sending: 'range:min' });
    expect(min).toContain('<select id="range-min" data-act="range" data-k="range:min" disabled><option>Sending...</option></select>');
    expect(min).toMatch(/<select id="range-max"[^>]* disabled><option value="low">/);
    expect(min).toMatch(/<select id="range-sel"[^>]* disabled><option value="settings">/);
    expect(min).toMatch(/<select id="limit-sel"[^>]* disabled>/);
    const sel = html({ page: 'session', cse: 'session_01SampleLaminator', from: 'sessions' }, k, { ...emptyUi(), sending: 'range' });
    expect(sel).toContain('<div class="select-wrap sending"><select id="range-sel" data-act="range" data-k="range" disabled><option>Sending...</option></select>');
  });
  it('shows the answer under Levels Claude can pick, and at the top for a session that has none', () => {
    const r = { scope: 'session_01SampleKitDesign', sec: 'range' as const, reason: 'ok' as const, words: 'Claude picks only High to Max for this session and its agents now.' };
    const h = html({ page: 'session', cse: 'session_01SampleKitDesign', from: 'sessions' }, kit(), { ...emptyUi(), result: r });
    expect(h.match(/result ok/g)?.length).toBe(1);
    expect(h.indexOf('result ok')).toBeGreaterThan(h.indexOf('id="range-max"'));
    expect(h.indexOf('result ok')).toBeLessThan(h.indexOf('Only this session:'));
    const k = kit();
    for (const row of k.snaps[PRO].rows) if (row.session) delete row.session.effort_range;
    const top = html({ page: 'session', cse: 'session_01SampleKitDesign', from: 'sessions' }, k, { ...emptyUi(), result: r });
    expect(top.indexOf('result ok')).toBeLessThan(top.indexOf('Open in Claude'));
  });
  it('shows no Levels Claude can pick for a Kit from before it, and the levels as words for a Mac that is away', () => {
    const k = kit();
    for (const row of k.snaps[PRO].rows) if (row.session) delete row.session.effort_range;
    const old = html({ page: 'session', cse: 'session_01SampleKitDesign', from: 'sessions' }, k);
    expect(old).not.toContain('Levels Claude can pick');
    expect(old).toContain('for="limit-sel"');
    // Mac mini's Kit is from before it
    expect(html({ page: 'session', cse: 'session_01SampleNozzleCheck', from: `mac:${MINI}` })).not.toContain('Levels Claude can pick');
    const away = kit({}, [{ id: PRO, name: 'MacBook Pro', state: 'asleep', last_seen: AT, kit: '1.140' }]);
    const own = html({ page: 'session', cse: 'session_01SampleKitDesign', from: 'sessions' }, away);
    expect(own).not.toContain('id="range-sel"');
    expect(own).toContain('<h2 class="sub-h" id="rng-h">Levels Claude can pick</h2><div class="card readout"><span>Its own levels: High to Max</span></div>');
    expect(html({ page: 'session', cse: 'session_01SampleLaminator', from: 'sessions' }, away)).toContain('<div class="card readout"><span>Same as Settings (Medium to Extra)</span></div>');
  });
  describe('a builder and its lead', () => {
    const LEAD = 'session_01SampleHvacUpdates';
    const BUILDER = 'session_01SampleHvacFilters';
    const page = (cse: string, change: (row: any, snap: Snapshot) => void = () => {}, macs?: MacInfo[]) => {
      const k = kit({}, macs);
      change(k.snaps[PRO].rows.find((r) => r.cse === cse), k.snaps[PRO]);
      return html({ page: 'session', cse, from: 'sessions' }, k);
    };
    it('a builder has Same as its lead in both, with what that is now', () => {
      const h = page(BUILDER);
      expect(h).toContain('<option value="follow" selected>Same as its lead (hold at 100%)</option>');
      expect(h).toContain('<p class="why">Its lead: never use credits. Hold at 100%, and go on by itself when the limit resets.</p>');
      // its lead has no range, so it is the one in Settings
      expect(h).toContain('<option value="settings" selected>Same as its lead (Medium to Extra)</option>');
      expect(h).toContain('<p class="why">Settings: Auto effort and its agents pick from Medium to Extra.');
      expect(h).not.toContain('Same as Settings');
      expect(h).not.toContain('also applies');
    });
    it('says its lead always uses credits, and has its lead\'s range', () => {
      const h = page(BUILDER, (r) => (r.lead = { limit_mode: { mode: 'credits', at: null }, effort_range: { min: 'low', max: 'high' } }));
      expect(h).toContain('>Same as its lead (always use credits)</option>');
      expect(h).toContain('<p class="why">Its lead: always use credits at the limit.</p>');
      expect(h).toContain('>Same as its lead (Low to High)</option>');
      expect(h).toContain('<p class="why">From its lead: Auto effort and its agents pick from Low to High.');
    });
    it('says what Settings does when its lead has no setting', () => {
      const none = (credits: boolean) => page(BUILDER, (r, s) => ((r.lead = { limit_mode: { mode: 'follow', at: null }, effort_range: null }), (s.flags.credits_all = credits)));
      expect(none(true)).toContain('>Same as its lead (use credits)</option>');
      expect(none(true)).toContain('Settings on your Mac: use credits at the limit.');
      expect(none(false)).toContain('>Same as its lead (hold at the limit)</option>');
    });
    it('keeps a setting of its own, each one by itself', () => {
      const h = page(BUILDER, (r) => ((r.limit_mode = { mode: 'credits', at: null }), (r.session.effort_range = { min: 'high', max: 'max' })));
      expect(h).toContain('<option value="credits" selected>Always use credits</option>');
      expect(h).toContain('<option value="own" selected>Its own levels</option>');
      expect(h).toContain('Only this session: Auto effort and its agents pick from High to Max, whatever its lead says.');
    });
    it('a lead says each setting also applies to its builders, and how many', () => {
      const h = page(LEAD);
      expect(h).toContain('Same as Settings (hold at the limit)');
      expect(h).toContain('<option value="hold:100" selected>');
      expect(h.match(/This setting also applies to its builder\./g)?.length).toBe(2);
      const three = page(LEAD, (r) => (r.builders = { limit: 3, range: 0 }));
      expect(three.match(/This setting also applies to its 3 builders\./g)?.length).toBe(1);
      expect(three).toContain('<p class="why">This setting also applies to its 3 builders. Settings on your Mac: hold at the limit, and go on by itself when it resets.</p>');
      expect(page(LEAD, (r) => (r.session.effort_range = { min: 'high', max: 'max' }))).toContain('Its own: Auto effort and its agents pick from High to Max, whatever Settings says. A level you pick yourself can be any level. This setting also applies to its builder.');
    });
    it('shows the same words for a Mac that is away, and Same as Settings for a builder of a Kit from before it', () => {
      const away: MacInfo[] = [{ id: PRO, name: 'MacBook Pro', state: 'asleep', last_seen: AT, kit: '1.140' }];
      const h = page(BUILDER, () => {}, away);
      expect(h).toContain('<div class="card readout"><span>Same as its lead (hold at 100%)</span></div>');
      expect(h).toContain('<div class="card readout"><span>Same as its lead (Medium to Extra)</span></div>');
      expect(page(BUILDER, (r) => delete r.lead)).toContain('>Same as Settings (hold at the limit)</option>');
    });
    it('starts a builder\'s own levels from its lead\'s', () => {
      const snap: Snapshot = fixture('snapshot.macbook-pro.json');
      const b = snap.rows.find((r) => r.cse === BUILDER)!;
      expect(followedRange(snap, b)).toEqual({ min: 'medium', max: 'xhigh' });
      b.lead!.effort_range = { min: 'low', max: 'high' };
      expect(followedRange(snap, b)).toEqual({ min: 'low', max: 'high' });
    });
  });
  it('moves the other end with an end picked past it', () => {
    const r = { min: 'medium', max: 'xhigh' } as const;
    expect(rangeWith(r, 'min', 'low')).toEqual({ min: 'low', max: 'xhigh' });
    expect(rangeWith(r, 'min', 'max')).toEqual({ min: 'max', max: 'max' });
    expect(rangeWith(r, 'max', 'high')).toEqual({ min: 'medium', max: 'high' });
    expect(rangeWith(r, 'max', 'low')).toEqual({ min: 'low', max: 'low' });
  });
  it('shows a session of a Mac that is away with its alerts as words, and a Kit from before the switch as on', () => {
    const h = html({ page: 'session', cse: 'session_01SampleNozzleCheck', from: `mac:${MINI}` });
    expect(h).not.toContain('data-act="alerts"');
    expect(h).toMatch(/id="al-h">Alerts<\/h2><div class="card readout"><span>On</);
  });
});

describe('Agents', () => {
  const HVAC = 'session_01SampleHvacUpdates';
  const page = (cse = HVAC, k = one(), ui = emptyUi()) => html({ page: 'session', cse, from: 'sessions' }, k, ui);
  /** The words of each agent line, in order: its task, type, level and time. */
  const lines = (h: string) =>
    [...h.matchAll(/<li class="agl( fin)?">(.*?)<\/li>/g)].map((m) => ({
      fin: !!m[1],
      words: m[2]
        .replace(/<span class="short">.*?<\/span>/g, '')
        .replace(/<span class="vh">.*?<\/span>/g, '')
        .replace(/<svg.*?<\/svg>/g, '')
        .replace(/<[^>]+>/g, '|')
        .split('|')
        .filter(Boolean)
        .join(' · '),
    }));

  it('lists them on the session page, running first with a dot, then one line that opens the finished ones', () => {
    const h = page();
    expect(h).toContain('<h2 class="l" id="ag-h">Agents</h2><span class="ag-n">2 running · 5 finished</span>');
    expect(lines(h).filter((l) => !l.fin)).toEqual([
      { fin: false, words: 'Sort the B unit head photos · Explore · Medium · running 9 min' },
      { fin: false, words: 'Match each head to the line diagram · general-purpose · High · running 6 min' },
    ]);
    expect(h).toContain('<span class="ag-mark"><span class="dot"></span><span class="vh">Running:</span></span>');
    // more than 2 finished: one line, closed, that names its list; the list is there, hidden
    expect(h).toMatch(/<button type="button" class="ag-fold" data-act="agents" data-k="agents" aria-expanded="false" aria-controls="ag-fin"><svg[^>]*>.*?<\/svg>5 finished agents<\/button><ul class="ag-list" id="ag-fin" hidden>/);
    // the running ones come before it, the finished ones after it
    expect(h.indexOf('Match each head')).toBeLessThan(h.indexOf('class="ag-fold"'));
    expect(h.indexOf('class="ag-fold"')).toBeLessThan(h.indexOf('Find the B unit service manual'));
    // where it sits: after the work it does, before Effort
    expect(h.indexOf('id="ag-h"')).toBeGreaterThan(h.indexOf('Still runs'));
    expect(h.indexOf('id="ag-h"')).toBeLessThan(h.indexOf('id="eff-h"'));
  });
  it('opens the finished ones in place, newest first, each with a check in steel; the type stands for a missing task', () => {
    const h = page(HVAC, one(), { ...emptyUi(), agentsOpen: true });
    expect(h).toContain('aria-expanded="true" aria-controls="ag-fin"');
    expect(h).toContain('<ul class="ag-list" id="ag-fin">');
    expect(lines(h).filter((l) => l.fin).map((l) => l.words)).toEqual([
      'Find the B unit service manual · Explore · Low · done 12 min ago',
      'Read the last service report · general-purpose · Medium · done 25 min ago',
      'Check the filter change dates · Fork · Medium · done 1 hr ago',
      // no task: its type is its name, said once; no level, no chip
      'Explore · done 1 hr ago',
      // the Kit saw no end: no time
      'Count the open service tasks · general-purpose · Medium · ended',
    ]);
    expect(h).toContain('<li class="agl fin"><span class="ag-mark"><svg');
    expect(h).toContain('<span class="vh">Finished:</span>');
    // a fork's type is marked, so a phone's narrow line keeps it
    expect(h).toContain('<span class="ag-type fork">Fork</span>');
  });
  it('shows 2 finished or fewer as lines of their own, with no fold; Extra for xhigh', () => {
    const h = page('session_01SampleKitDesign');
    expect(h).not.toContain('ag-fold');
    expect(lines(h)).toEqual([
      { fin: false, words: 'Test the menu bar update · Fork · Extra · running 5 min' },
      { fin: true, words: 'Agent · Medium · done 2 min ago' },
    ]);
    expect(h).toContain('<span class="ag-n">1 running · 1 finished</span>');
    // only finished ones: they show, with their count
    const o = page('session_01SampleOrderLogin');
    expect(o).toContain('<span class="ag-n">1 finished</span>');
    expect(lines(o)).toEqual([{ fin: true, words: 'Find the login error in the logs · Explore · Medium · done 23 min ago' }]);
  });
  it('has a short time for a phone’s narrow line beside the long one', () => {
    const h = page(HVAC, one(), { ...emptyUi(), agentsOpen: true });
    expect(h).toContain('<span class="ag-time"><span class="long">running 9 min</span><span class="short">9 min</span></span>');
    expect(h).toContain('<span class="long">done 12 min ago</span><span class="short">12 min ago</span>');
    expect(h).toContain('<span class="long">ended</span><span class="short">ended</span>');
  });
  it('says the times as the window does, and they move on with the clock', () => {
    const a = { id: 'a', type: 'Explore', task: 'x', level: null, state: 'running' as const, started: AT, done: null };
    expect(agentTime(a, AT + 30)).toEqual({ long: 'started just now', short: 'just now' });
    expect(agentTime(a, AT + 6 * 60)).toEqual({ long: 'running 6 min', short: '6 min' });
    expect(agentTime(a, AT + 3 * 3600 + 50 * 60)).toEqual({ long: 'running 3 hr', short: '3 hr' });
    expect(agentTime({ ...a, state: 'done', done: AT }, AT + 20)).toEqual({ long: 'done just now', short: 'just now' });
    expect(agentTime({ ...a, state: 'done', done: AT }, AT + 3 * 86400)).toEqual({ long: 'done 3 days ago', short: '3 days ago' });
    expect(agentTime({ ...a, state: 'ended' }, AT + 99999)).toEqual({ long: 'ended', short: 'ended' });
    // the page draws them from its clock, as every other time on it
    const later = one();
    later.now = AT + 10 * 60;
    expect(page(HVAC, later)).toContain('<span class="long">running 19 min</span>');
  });
  it('folds them into one line under each row on Sessions, closed at first, beside the row’s link', () => {
    const h = html({ page: 'sessions' }, one());
    const hvac = rowOf(h, HVAC);
    const id = `ag-${PRO}-${HVAC}`;
    expect(hvac).toMatch(new RegExp(`<button type="button" class="ag-fold" data-act="fold" data-cse="${HVAC}" data-k="fold-${HVAC}" aria-expanded="false" aria-controls="${id}"><svg[^>]*>.*?</svg><span>2 agents running · 5 finished<span class="vh">, HVAC updates</span></span></button><ul class="ag-lines" id="${id}" aria-label="Agents" hidden>`));
    // not in the row's link, nor in its ↗
    expect(hvac.indexOf('class="ag-fold"')).toBeGreaterThan(hvac.lastIndexOf('</a>', hvac.indexOf('class="ag-fold"')));
    expect(hvac.slice(0, hvac.indexOf('class="ag-fold"')).match(/<a /g)?.length).toBe(hvac.slice(0, hvac.indexOf('class="ag-fold"')).match(/<\/a>/g)?.length);
    // every row with agents, also with only finished ones; none on a row with no agents
    expect(rowOf(h, 'session_01SampleOrderLogin')).toContain('1 agent finished<');
    expect(rowOf(h, 'session_01SamplePressColor')).not.toContain('ag-fold');
    // every fold's list is there, with an id of its own
    const ids = [...h.matchAll(/ id="(ag-[^"]+)"/g)].map((m) => m[1]);
    expect(new Set(ids).size).toBe(ids.length);
    expect([...h.matchAll(/ aria-controls="(ag-[^"]+)"/g)].map((m) => m[1])).toEqual(ids);
  });
  it('opens a row’s agents in place, running first, and only that row’s', () => {
    const h = html({ page: 'sessions' }, one(), { ...emptyUi(), folds: [HVAC] });
    expect(h.match(/aria-expanded="true"/g)?.length).toBe(1);
    const hvac = rowOf(h, HVAC);
    expect(hvac).toContain(`aria-expanded="true" aria-controls="ag-${PRO}-${HVAC}"`);
    expect(hvac).toContain('aria-label="Agents">');
    expect(lines(hvac).map((l) => l.fin)).toEqual([false, false, true, true, true, true, true]);
    expect(lines(hvac)[0].words).toBe('Sort the B unit head photos · Explore · Medium · running 9 min');
  });
  it('gives each row’s list its own id when two Macs have the session', () => {
    const k = kit({}, [
      { id: PRO, name: 'MacBook Pro', state: 'live', last_seen: AT, kit: '1.140' },
      { id: MINI, name: 'Mac mini', state: 'live', last_seen: AT, kit: '1.140' },
    ]);
    k.snaps[MINI] = structuredClone(k.snaps[PRO]);
    const ids = [...html({ page: 'sessions' }, k).matchAll(/ id="([^"]+)"/g)].map((m) => m[1]);
    expect(new Set(ids).size).toBe(ids.length);
  });
  it('draws nothing for a Kit before agents, or a session with none', () => {
    const k = one();
    for (const r of k.snaps[PRO].rows) delete r.agents;
    expect(html({ page: 'sessions' }, k)).not.toContain('ag-lines');
    expect(page(HVAC, k)).not.toContain('id="ag-h"');
    expect(page('session_01SamplePressColor')).not.toContain('id="ag-h"');
    // the Still runs line stays as it was
    expect(page(HVAC, k)).toContain('<span>Still runs</span><span>2 agents: photos of the B unit heads</span>');
  });
  it('shows a Mac that is away as of its time, in gray', () => {
    const h = html({ page: 'mac', id: MINI });
    expect(h).toMatch(/<a class="row"[^>]*>.*?>Nozzle check page<.*?<ul class="ag-lines"/);
    // its time is as of the snapshot, not now
    expect(h).toContain('<span class="long">running 10 min</span>');
    const p = html({ page: 'session', cse: 'session_01SampleNozzleCheck', from: `mac:${MINI}` });
    expect(lines(p).map((l) => l.words)).toEqual(['Compare the nozzle rows · Explore · Medium · running 10 min', 'Find the last head cleaning · Explore · Low · done 15 min ago']);
  });
  it('finds a session by what its agents do, and escapes every word', () => {
    expect(html({ page: 'sessions' }, one(), { ...emptyUi(), q: 'service manual' })).toContain('>HVAC updates<');
    const k = one();
    k.snaps[PRO].rows.find((x) => x.cse === HVAC)!.agents![0].task = '<b>bold</b>';
    const h = page(HVAC, k);
    expect(h).not.toContain('<b>bold</b>');
    expect(h).toContain('&lt;b&gt;bold&lt;/b&gt;');
  });
});

describe('Builders', () => {
  const s = (name: string) => `session_01Sample${name}`;
  const open = (cse: string, k = one(), ui = emptyUi()) => html({ page: 'session', cse, from: 'sessions' }, k, ui);
  /** The builder lines in a piece of HTML: where each goes, and its words. */
  const builders = (h: string) =>
    [...h.matchAll(/<li><a class="bl" href="([^"]+)"[^>]*>(.*?)<\/a><\/li>/g)].map(([, to, x]) => ({
      to,
      words: x.replace(/<svg.*?<\/svg>/g, '').replace(/<span class="short">.*?<\/span>/g, '').replace(/<[^>]+>/g, ' ').replace(/\s+/g, ' ').trim(),
    }));

  it('shows each builder under its lead, the most urgent first, and the block once, where its most urgent session is', () => {
    const h = html({ page: 'sessions' }, one());
    const board = rowOf(h, s('PlateBoard'));
    expect(h.indexOf('>Plate room board<')).toBeLessThan(h.indexOf('>Claude working <'));
    expect(h.match(/>Plate room board</g)?.length).toBe(1);
    expect(builders(board)).toEqual([
      { to: `/s/${s('PlateJobCard')}`, words: 'Needs you: Job card Needs you: which plate number goes on the card 7 min' },
      { to: `/s/${s('PlateSearch')}`, words: expect.stringMatching(/^Claude working: Search .+ 3 agents running working 41 min Alerts on$/) },
      { to: `/s/${s('PlateCounts')}`, words: expect.stringMatching(/^Claude working: Plate counts .+ 2 agents running working 18 min$/) },
    ]);
    // the idle ones: their count in words, no link and no fold
    expect(board).toContain('<li class="bl-idle">2 idle builders</li>');
    // a builder's agents are on its own page
    expect(board.match(/class="ag-fold"/g)?.length).toBe(1);
    // the lead's own time says what it is, as the heading names another
    expect(board).toMatch(/<span class="time[^"]*">(<[^>]+>)*working/);
  });
  it('counts the blocks in each heading, and under Needs you each session that needs the person', () => {
    const k = one();
    const h = html({ page: 'sessions' }, k);
    const count = (label: string) => Number(h.match(new RegExp(`>${label} <span class="n">(\\d+)<`))?.[1] ?? 0);
    const rows = k.snaps[PRO].rows;
    expect(count('Needs you')).toBe(rows.filter((r) => r.group === 'needs_you').length);
    expect(count('Claude working')).toBeLessThan(rows.filter((r) => r.group === 'working').length);
    const sections = h.split('<section class="grp"').slice(1);
    for (const x of sections.slice(1)) expect(Number(x.match(/<span class="n">(\d+)</)![1])).toBe(x.match(/<a class="row"/g)!.length);
  });
  it('loses no session, with and without its lead', () => {
    const all = (h: string, k: Kit) => {
      for (const r of k.snaps[PRO].rows) expect(h.match(new RegExp(`href="/s/${r.cse}(\\?[^"]*)?"`, 'g'))?.length, r.title).toBe(1);
    };
    const k = one();
    all(html({ page: 'sessions' }, k), k);
    k.snaps[PRO].rows = k.snaps[PRO].rows.filter((r) => r.cse !== s('PlateBoard'));
    const h = html({ page: 'sessions' }, k);
    all(h, k);
    // with no lead there: rows of their own, with their whole titles
    expect(h).toContain('>Plate room board · Search</span>');
    expect(rowOf(h, s('PlateSearch'))).toContain('3 agents running · 2 finished');
  });
  it('shows an idle lead with its builders, and says no more of it than the Mac sent', () => {
    const h = html({ page: 'sessions' }, one());
    const list = rowOf(h, s('DieList'));
    expect(list).toMatch(/idle/);
    expect(list).not.toContain('alerts-off');
    expect(list).not.toContain('class="sub"');
    expect(builders(list).length).toBe(2);
    expect(list).toContain('<li class="bl-idle">1 idle builder</li>');
    const p = open(s('DieList'));
    expect(p).toContain('>Die cabinet list</h1>');
    expect(p).toContain('1 working · 1 waiting · 1 idle');
    expect(p).toContain('While it is idle, its settings show only in the Kit on your Mac.');
    // nothing that it has no data for
    for (const x of ['id="eff-h"', 'data-level=', 'data-act="alerts"', 'data-act="limit"', 'data-act="range"', 'data-act="stop']) expect(p).not.toContain(x);
    // Open in Claude is there
    expect(p).toContain(`href="https://claude.ai/code/${s('DieList')}"`);
  });
  it('lists a lead’s builders on its page with their states, and a builder’s page names its lead', () => {
    const p = open(s('PlateBoard'));
    expect(p).toContain('1 needs you · 2 working · 2 idle');
    for (const b of ['PlateJobCard', 'PlateSearch', 'PlateCounts']) expect(p).toContain(`href="/s/${s(b)}`);
    const b = open(s('PlateSearch'));
    expect(b).toMatch(new RegExp(`Builder of <a href="/s/${s('PlateBoard')}[^"]*"[^>]*>Plate room board</a>`));
    // with its lead not there, no such line
    const k = one();
    k.snaps[PRO].rows = k.snaps[PRO].rows.filter((r) => r.cse !== s('PlateBoard'));
    expect(open(s('PlateSearch'), k)).not.toContain('Builder of');
  });
  it('shows what a held session also waits on, with Stop, and leaves its effort on', () => {
    const p = open(s('InventoryPhotos'));
    expect(p).toContain('>Also waits on someone else<');
    expect(p.match(/data-act="stop"/g)?.length).toBe(2);
    expect(p).toContain('data-act="stopall"');
    expect(p).toContain('data-level=');
    expect(p).not.toContain('It does not run while it waits.');
    // a session that waits, and one with no waits, have no such part
    expect(open(s('Laminator'))).not.toContain('Also waits on someone else');
    expect(open(s('PressColor'))).not.toContain('Also waits on someone else');
    // the same on a session that works or needs the person
    for (const group of ['working', 'needs_you'] as const) {
      const k = one();
      k.snaps[PRO].rows.find((r) => r.cse === s('InventoryPhotos'))!.group = group;
      expect(open(s('InventoryPhotos'), k)).toContain('>Also waits on someone else<');
    }
  });
  it('finds a builder by its lead’s name, under the lead, and alone when the lead does not match', () => {
    const find = (q: string) => html({ page: 'sessions' }, one(), { ...emptyUi(), q });
    const both = find('plate room');
    expect(both.match(/<a class="row"/g)?.length).toBe(1);
    expect(builders(both).length).toBe(3);
    const alone = find('job card');
    expect(alone).toContain('>Plate room board · Job card</span>');
    expect(alone).not.toContain('>Plate room board</span>');
    // an idle lead alone: no message, so its group says no more than Idle
    const idle = find('die cabinet list').replace(/<a class="bl".*?<\/a>/g, '');
    expect(idle).toContain('>Die cabinet list</span>');
    const k = one();
    k.snaps[PRO].rows = k.snaps[PRO].rows.filter((r) => r.under?.cse !== s('DieList'));
    expect(html({ page: 'sessions' }, k, { ...emptyUi(), q: 'die cabinet' })).toMatch(/aria-label="Idle"/);
  });
  it('draws a Kit from before this as rows of their own, each with its agents', () => {
    const k = one();
    const now = k.snaps[PRO].rows.filter((r) => r.group !== 'idle' || r.messages?.length);
    for (const r of now) {
      delete r.under;
      delete r.idle_builders;
    }
    k.snaps[PRO].rows = now;
    const h = html({ page: 'sessions' }, k);
    expect(h.match(/<a class="row"/g)?.length).toBe(now.length);
    expect(h).not.toContain('class="bl');
    expect(rowOf(h, s('PlateSearch'))).toContain('3 agents running · 2 finished');
    expect(open(s('PlateSearch'), k)).not.toContain('Builder of');
    expect(open(s('PlateBoard'), k)).not.toContain('idle');
  });
  it('draws what the Mac’s own builder makes: each session once, its builders under their lead', () => {
    const k = kit({ now: AT, snaps: { [PRO]: fixture('from-mac/snapshot-builders.json') } }, [{ id: PRO, name: 'MacBook Pro', state: 'live', last_seen: AT, kit: '1.150' }]);
    const h = html({ page: 'sessions' }, k);
    const rows = k.snaps[PRO].rows;
    for (const r of rows) expect(h.match(new RegExp(`href="/s/${r.cse}(\\?[^"]*)?"`, 'g'))?.length, r.title).toBe(1);
    expect(builders(h).length).toBe(rows.filter((r) => r.under).length);
    expect(h).toContain('<li class="bl-idle">2 idle builders</li>');
  });
  it('escapes a builder’s work', () => {
    const k = one();
    k.snaps[PRO].rows.find((r) => r.cse === s('PlateSearch'))!.under!.work = '<b>x</b>';
    for (const h of [html({ page: 'sessions' }, k), open(s('PlateBoard'), k)]) {
      expect(h).not.toContain('<b>x</b>');
      expect(h).toContain('&lt;b&gt;x&lt;/b&gt;');
    }
  });
});

describe('answers', () => {
  it('shows only the words the server sent, the first sentence bold', () => {
    const h = resultHtml({ scope: 'x', sec: 'top', reason: 'ok', words: 'Effort is High now. Auto is off for this session.' });
    expect(h).toContain('result ok');
    expect(h).toContain('<b>Effort is High now.</b> Auto is off for this session.');
  });
  it('draws every reason: done, nothing changed, and not sent', () => {
    const kind = (reason: any) => resultHtml({ scope: 'x', sec: 'top', reason, words: '' }).match(/result (\w+)/)![1];
    expect(['gone', 'not_now', 'not_here'].map(kind)).toEqual(['nochange', 'nochange', 'nochange']);
    expect(['offline', 'timeout', 'denied', 'bad'].map(kind)).toEqual(['fail', 'fail', 'fail', 'fail']);
    expect(resultHtml({ scope: 'x', sec: 'top', reason: 'timeout', words: '' })).toContain('Your Mac did not answer in time.');
  });
  it('shows an answer where it was asked, and at the top once that part is gone', () => {
    const r = { scope: 'session_01SampleHvacUpdates', sec: 'effort' as const, reason: 'ok' as const, words: 'Effort is High now.' };
    const h = html({ page: 'session', cse: 'session_01SampleHvacUpdates', from: 'sessions' }, kit(), { ...emptyUi(), result: r });
    expect(h.indexOf('result ok')).toBeGreaterThan(h.indexOf('Effort level'));
  });
  it('hides Bring it back once the Mac says the conversation is not on it', () => {
    const ui = { ...emptyUi(), result: { scope: 'session_01SampleDoorPi', sec: 'top' as const, reason: 'not_here' as const, words: 'Its conversation is not on this Mac, so this Mac cannot bring it back.' } };
    const h = html({ page: 'archived-item', cse: 'session_01SampleDoorPi' }, kit(), ui);
    expect(h).not.toContain('data-act="unarchive"');
    expect(h).toContain('cannot bring it back');
  });
});

describe('Archived, Usage, a Mac, Menu', () => {
  it('groups archived sessions by day, newest first, with no folder in the rows', () => {
    const h = html({ page: 'archived' }, one());
    expect(h.indexOf('Weekly plan')).toBeLessThan(h.indexOf('South E building model'));
    expect(h).not.toContain('class="folder"');
    expect(h).toContain('href="/archived/session_01SampleLaminatorRfq"');
  });
  it('has no search of its own: the top bar’s Search finds archived sessions with every other one', () => {
    const h = html({ page: 'archived' }, one(), { ...emptyUi(), q: 'laminator' });
    expect(h).not.toContain('type="search"');
    expect(h).not.toContain('Waiting on someone else');
    // a q in its address does nothing here: the whole list
    expect(h).toContain('South E building model');
  });
  it('finds the oldest of a long archived list, and draws only the rows near the person', () => {
    const items = manyArchived(3000, AT);
    const k = kit({ archived: { [PRO]: items } }, one().macs);
    const count = (h: string) => h.match(/<a class="row" href="\/archived\//g)?.length ?? 0;
    const find = (q: string, rows = FIRST_ROWS) => html({ page: 'sessions' }, k, { ...emptyUi(), q, find: true, rows });
    expect(find(items.at(-1)!.title)).toContain(`href="/archived/${items.at(-1)!.cse}?from=search"`);
    // the group counts all that it found; Show more has the rest
    expect(find('laminator maintenance')).toContain('Archived <span class="n">375</span>');
    expect(count(find('laminator maintenance'))).toBe(FIRST_ROWS);
    expect(find('laminator maintenance')).toContain('275 more sessions');
    expect(count(find('laminator maintenance', moreRows(moreRows(FIRST_ROWS))))).toBe(375);
    // the Archived tab: the same, and each day that shows has its whole count
    const tab = (rows: number) => html({ page: 'archived' }, k, { ...emptyUi(), rows });
    expect(count(tab(FIRST_ROWS))).toBe(FIRST_ROWS);
    expect(tab(FIRST_ROWS)).toContain('2900 more sessions');
    expect(tab(FIRST_ROWS).match(/<span class="n">16<\/span>/g)!.length).toBeGreaterThan(4);
    expect(tab(3000)).not.toContain('data-act="more-rows"');
    expect(count(tab(3000))).toBe(3000);
    // a key looks at every session, and stays quick (the browser's part: test/archived-speed.mjs)
    find('l');
    const t = performance.now();
    for (const q of ['la', 'lam', 'lami', 'lamin', 'lamina']) find(q);
    expect((performance.now() - t) / 5).toBeLessThan(50);
  });
  it('says no more than the search looks at', () => {
    const none = (over: Partial<Kit>, macs = one().macs) => html({ page: 'sessions' }, kit(over, macs), { ...emptyUi(), q: 'zzz', find: true });
    expect(none({})).toContain('archived sessions too.');
    // a Kit from before long lists sends its newest 200; a list at the limit is the newest too
    expect(none({ archived: { [PRO]: manyArchived(200) } })).toContain('archived sessions too (the newest 200 from MacBook Pro).');
    expect(none({ archived: { [PRO]: manyArchived(MAX_ARCHIVED) } })).toContain('(the newest 5000 from MacBook Pro)');
    expect(none({ archived: { [PRO]: manyArchived(383) } })).toContain('archived sessions too.');
    // a list on its way: nothing is said of a match before it is here
    const coming = none({ archived: {}, archivedRevs: { [MINI]: 'a1b2c3d4' } }, kit().macs);
    expect(coming).toContain('Getting the archived sessions from MacBook Pro and Mac mini...');
    expect(coming).not.toContain('No session matches');
  });
  it('follows a change of an archived list, newest first', () => {
    const items = manyArchived(300, AT);
    const got = changeArchived(items, { add: [{ ...items[200], title: 'A new name' }, { ...items[0], cse: 'cse_new', archived_at: AT }], remove: [items[299].cse] });
    expect(got).toHaveLength(300);
    expect([got[0].cse, got[201].title]).toEqual(['cse_new', 'A new name']);
  });
  it('offers Unarchive for an archived session', () => {
    const h = html({ page: 'archived-item', cse: 'session_01SampleDoorPi' });
    expect(h).toContain('Unarchive</button>');
    expect(h).toContain('It goes back to your list on the same link');
  });
  it('shows the limits, the marks, the held sessions and the read time', () => {
    const h = html({ page: 'usage' });
    expect(h).toContain('At the 5-hour limit');
    expect(h).toContain('2 sessions hold.');
    expect(h).toContain('left:60%');
    expect(h).toMatch(/Read \d+:\d\d [AP]M/);
    expect(h).toContain('Change it in Settings on your Mac.');
  });
  it('shows an away Mac’s last list in gray, as of its time', () => {
    const h = html({ page: 'mac', id: MINI });
    expect(h).toContain('class="stale"');
    expect(h).toContain('As of ');
    expect(h).toContain('Open in Claude works now.');
  });
  it('lists the Macs with Remove and its confirm, and the light, auto and dark choice', () => {
    const h = html({ page: 'menu' });
    expect(h).toContain('aria-controls="rm-mac_2Vd8Rt5Wn1"');
    expect(h).toContain('action="/macs/mac_2Vd8Rt5Wn1/remove"');
    expect(h).toMatch(/>Light<.*>Auto<.*>Dark</s);
    expect(h).toContain('action="/auth/logout"');
  });
});

describe('Usage by session', () => {
  const lists = () => ({ [PRO]: fixture('usage.macbook-pro.json'), [MINI]: fixture('usage.mac-mini-away.json') });
  const u = (over: Partial<UsageView> = {}): View => ({ page: 'usage', usage: { pick: '7d', from: null, to: null, all: false, ...over } });
  /** The By session section only. */
  const bys = (h: string) => h.slice(h.indexOf('<section class="bys'));
  /** The rows of the list: a session, or a lead with its builders. */
  const rows = (h: string) => (bys(h).match(/<li(?: class="bys-block")?><div class="bys-main">/g) ?? []).length;

  it('lists the sessions under the limits, biggest share first, with the note, the totals and the legend', () => {
    const h = html(u(), kit({ usage: lists() }, one().macs));
    expect(h.indexOf('By session')).toBeGreaterThan(h.indexOf('Change it in Settings on your Mac.'));
    const b = bys(h);
    expect(b).toContain('It is not a percent of your limit: Anthropic gives only the total percent.');
    expect(b).toContain('21 sessions · 8.1 billion tokens · agents did <b>77%</b> · worth $3,106 at API prices');
    expect(b).toContain('<i class="own"></i>The session</span><span><i class="ag"></i>Its agents');
    expect(b).toContain('Claude Code on this Mac · Nov 7 to Nov 13');
    expect(b.indexOf('Site map plan')).toBeLessThan(b.indexOf('Sttark Claude Kit<'));
    expect(b).toMatch(/Site map plan<\/span><b class="bys-pct">28\.3%<\/b>/);
    expect(b).toContain('75 agents');
    // The biggest share is the whole width; a bar is the session's part, then its agents'.
    expect(b).toContain('style="width:100.0%" role="img" aria-label="28.3% of your use: the session 5.1%, its agents 23.2%"');
    expect(b).toContain('<i class="own" style="flex:5.10"></i><i class="ag" style="flex:23.20"></i>');
  });
  it('has no folder or path, and no green', () => {
    const b = bys(html(u({ all: true }), kit({ usage: lists() })));
    expect(b).not.toMatch(/~\/|\/Users\/|\/src\b|class="folder"/);
    expect(b).not.toMatch(/green/);
  });
  it('shows the top 15, then how many more and their share, with Show all; all of them with ?all=1', () => {
    const k = kit({ usage: lists() }, one().macs);
    const h = html(u(), k);
    expect(rows(h)).toBe(15);
    expect(bys(h)).toContain('3 more sessions · 3.5% of your use');
    expect(bys(h)).toContain('data-act="usage-all"');
    const all = html(u({ all: true }), k);
    expect(rows(all)).toBe(18);
    expect(bys(all)).toContain('Show the top 15');
  });
  it('gives a row with a session link its ↗ Open in Claude, and keeps the bars on one scale without one', () => {
    const b = bys(html(u({ all: true }), kit({ usage: lists() }, one().macs)));
    expect(b).toContain('href="https://claude.ai/code/session_01SampleSiteMap" target="_blank" rel="noopener" aria-label="Open in Claude"');
    expect(b).toMatch(/Bin label sizes<\/span>.*?<span class="open-none" aria-hidden="true"><\/span>/s);
    // a row opens nothing in the app
    expect(b).not.toContain('href="/s/');
  });
  it('lists each Mac under its name; an away Mac’s list is as of its time, in gray', () => {
    const b = bys(html(u(), kit({ usage: lists() })));
    expect(b).toContain('Claude Code on your Macs');
    expect(b).toContain('<h3 class="bys-mac">MacBook Pro</h3>');
    expect(b).toContain('<h3 class="bys-mac">Mac mini</h3>');
    expect(b).toMatch(/As of Thu 6:12 PM\. Mac mini is away\.<\/p>.*<div class="stale"><ul class="bys-rows">.*Nozzle check page/s);
  });
  it('waits for a live Mac’s list, and says after 15 seconds that it did not come', () => {
    const k = kit({ usage: {} }, one().macs);
    expect(bys(html(u(), k))).toContain('Getting the list from MacBook Pro...');
    const late = bys(draw(u(), k, { ...emptyUi(), usageAsked: AT - 20 }).html);
    expect(late).toContain('MacBook Pro did not send the list. A Kit from before this list does not send it; the Kit updates by itself within an hour.');
    // An away Mac with no list says when it comes.
    expect(bys(html(u(), kit({ usage: {} })))).toContain('No list from Mac mini for this period. It comes when this Mac is back.');
  });
  it('draws only the lists of the period it shows, and says when there is no use', () => {
    const k = kit({ usage: lists() }, one().macs);
    expect(bys(html(u({ pick: '30d' }), k))).toContain('Getting the list from MacBook Pro...');
    const empty = { ...fixture('usage.macbook-pro.json'), rows: [], total: { sessions: 0, tokens: 0, agent_share: 0, usd: 0 } };
    expect(bys(html(u(), kit({ usage: { [PRO]: empty } }, one().macs)))).toContain('No use in this period.');
  });
  it('the period buttons, and Custom with its two days and Show', () => {
    const k = kit({ usage: lists() }, one().macs);
    const h = bys(html(u(), k));
    expect(h).toMatch(/data-pick="today"[^>]*aria-pressed="false">Today<.*data-pick="7d"[^>]*aria-pressed="true">7 days<.*>30 days<.*>Custom</s);
    const c = bys(html(u({ pick: 'custom', from: '2026-11-02', to: '2026-11-09' }), k));
    expect(c).toContain('name="from" value="2026-11-02"');
    expect(c).toContain('name="to" value="2026-11-09" max="2026-11-13"');
    expect(c).toContain('>Show</button>');
    expect(bys(html(u({ pick: 'custom' }), k))).toContain('name="from" value="2026-11-07"');
  });
  it('says the human work under the totals, with an ⓘ whose note opens in place', () => {
    const k = kit({ usage: lists() }, one().macs);
    const b = bys(html(u(), k));
    const line = '<p><span>Human work ≈ <b>1 person for 4.7 months</b> ·</span> <span>≈ 20 people full time over these 7 days</span></p>';
    expect(b).toContain(line);
    expect(b.indexOf('class="bys-tot"')).toBeLessThan(b.indexOf(line));
    expect(b.indexOf(line)).toBeLessThan(b.indexOf('<ul class="bys-rows">'));
    expect(b).toContain(`data-act="info" data-key="human-${PRO}" data-k="info:human-${PRO}" aria-expanded="false" aria-controls="note-human-${PRO}" aria-label="About human work"`);
    expect(b).toContain(`<div class="note" id="note-human-${PRO}" hidden>An estimate. The Kit counts the hours Claude was at work, its agents too:`);
    expect(b).toContain('that kind of work: software 12, design 5, browser and admin 2.5, small or mixed 2. Full time is 8 hours a day, 5 days a week.');
    const open = bys(draw(u(), k, { ...emptyUi(), notes: [`human-${PRO}`] }).html);
    expect(open).toContain(`aria-expanded="true" aria-controls="note-human-${PRO}"`);
    expect(open).toContain(`<div class="note" id="note-human-${PRO}">An estimate`);
  });
  it('ends each row’s line with its human work, when it has some', () => {
    const b = bys(html(u({ all: true }), kit({ usage: lists() }, one().macs)));
    const text = (h: string) => h.replace(/<[^>]+>/g, '');
    const meta = [...b.matchAll(/<div class="sub bys-meta">(.*?)<\/div>/g)].map((m) => text(m[1]));
    expect(meta[0]).toMatch(/^last active \d+:\d\d [AP]M · 75 agents · ≈ 1 person for 5\.9 weeks$/);
    expect(meta[1]).toMatch(/ · 51 agents · ≈ 1 person for 7\.4 weeks$/);
    expect(meta).toContainEqual(expect.stringMatching(/ · ≈ 1 person for 6 hours$/));
    expect(meta).toContainEqual(expect.stringMatching(/ · ≈ 1 person for 18 minutes$/));
    // A row with no human work (the Kit's own checks) ends as before.
    expect(b).toMatch(/Sttark Claude Kit checks<\/span>.*?<div class="sub bys-meta"><span>last active [^<]*<\/span><\/div>/s);
  });
  it('gives each Mac its own human work line', () => {
    const b = bys(html(u(), kit({ usage: lists() })));
    expect(b).toContain('Human work ≈ <b>1 person for 4.7 months</b>');
    expect(b).toContain('<div class="bys-human stale"><p><span>Human work ≈ <b>1 person for 5.8 days</b> ·</span> <span>≈ 1.2 people full time over these 7 days</span>');
    expect(b).toContain(`aria-controls="note-human-${PRO}"`);
    expect(b).toContain(`aria-controls="note-human-${MINI}"`);
    expect(b).toContain('≈ 1 person for 30 minutes');
  });
  it('shows a list from a Kit before the estimate as before: no human work line, no ≈ on the rows', () => {
    const old = (f: string) => {
      const l = fixture(f);
      delete l.total.human_hours;
      delete l.more.human_hours;
      delete l.factors;
      for (const r of l.rows) delete r.human_hours;
      return l;
    };
    const b = bys(html(u({ all: true }), kit({ usage: { [PRO]: old('usage.macbook-pro.json'), [MINI]: old('usage.mac-mini-away.json') } })));
    expect(b).not.toContain('Human work');
    expect(b).not.toContain('≈');
    expect(b).not.toContain('note-human');
    expect(b).toContain('21 sessions · 8.1 billion tokens · agents did <b>77%</b> · worth $3,106 at API prices</p><div><ul class="bys-rows">');
    expect(b).toMatch(/<div class="sub bys-meta"><span>last active \d+:\d\d [AP]M ·<\/span> <span>75 agents<\/span><\/div>/);
    // A list whose work comes to 0 hours says nothing either.
    const none = fixture('usage.macbook-pro.json');
    none.total.human_hours = 0;
    expect(bys(html(u(), kit({ usage: { [PRO]: none } }, one().macs)))).not.toContain('Human work');
  });
  describe('a lead with its builders', () => {
    const key = `u-${PRO}-session_01SampleHvacUpdates`;
    const k = () => kit({ usage: lists() }, one().macs);
    /** The HVAC updates row, from its <li> to the next row. */
    const lead = (h: string) => {
      const b = bys(h);
      const at = b.indexOf('<li class="bys-block">');
      return b.slice(at, b.indexOf('<li><div class="bys-main">', at));
    };
    const text = (h: string) => h.replace(/<[^>]+>/g, ' ').replace(/\s+/g, ' ').trim();

    it('shows the block’s total on the lead’s line, and its builders in one line under it, closed at first', () => {
      const l = lead(html(u(), k()));
      expect(l).toMatch(/^<li class="bys-block"><div class="bys-main"><div class="bys-top"><span class="name">HVAC updates<\/span><b class="bys-pct">8\.5%<\/b>/);
      expect(text(l)).toMatch(/last active \d+:\d\d [AP]M · 26 agents · ≈ 1 person for 8 days 3 builders/);
      expect(l).toContain('aria-label="8.5% of your use: the session 1.6%, its agents 6.9%"');
      expect(l).toContain('href="https://claude.ai/code/session_01SampleHvacUpdates"');
      expect(l).toContain(
        `<button type="button" class="ag-fold bys-fold" data-act="fold" data-fold="${key}" data-k="fold-${key}" aria-expanded="false" aria-controls="bys-${key}">`,
      );
      expect(text(l)).toContain('3 builders , HVAC updates');
      expect(l).toContain(`<ul class="bys-bls" id="bys-${key}" aria-label="Builders of HVAC updates" hidden>`);
      // the top line still counts sessions, the builders too
      expect(bys(html(u(), k()))).toContain('21 sessions · 8.1 billion tokens');
    });
    it('opens in place: the lead’s own part first, then each builder by its work, with its share and its ↗', () => {
      const l = lead(draw(u(), k(), { ...emptyUi(), folds: [key] }).html);
      expect(l).toContain(`aria-expanded="true" aria-controls="bys-${key}"`);
      expect(l).toContain(`<ul class="bys-bls" id="bys-${key}" aria-label="Builders of HVAC updates">`);
      const lines = [...l.matchAll(/<li class="bys-bl(?: bys-self)?">(.*?)<\/li>/g)].map((m) => text(m[1]));
      expect(lines).toEqual(['The lead itself 3.1%', 'Filter dates 2.6%', 'Fan schedule 1.7%', 'Sensor map 1.1%']);
      expect(l).toMatch(/<li class="bys-bl bys-self">.*?<span class="open-none" aria-hidden="true"><\/span><\/li>/);
      expect(l).toContain('href="https://claude.ai/code/session_01SampleHvacFilters" target="_blank" rel="noopener" aria-label="Open in Claude"');
      expect(l).toContain('href="https://claude.ai/code/session_01SampleHvacSensors"');
      // each builder's bar is on the list's scale, thin, with its agents' part
      expect(l).toContain('<div class="bys-bar thin" style="width:9.2%" role="img" aria-label="2.6% of your use: the session 0.4%, its agents 2.2%">');
      // a builder line opens nothing in the app, and has no green
      expect(l).not.toContain('href="/s/');
      expect(l).not.toMatch(/green/);
    });
    it('keeps the fold of each Mac’s lead apart from a row’s agents', () => {
      const ui = { ...emptyUi(), folds: ['session_01SampleHvacUpdates'] };
      expect(lead(draw(u(), k(), ui).html)).toContain('aria-expanded="false"');
      expect(html({ page: 'sessions' }, one(), { ...emptyUi(), folds: [key] })).not.toContain('aria-expanded="true"');
    });
    it('leaves out the lead’s own line when it had no use, and names a builder with no work by its title', () => {
      const l = fixture('usage.macbook-pro.json');
      const r = l.rows.find((x: any) => x.builders);
      r.own_share = 0;
      delete r.builders[2].work;
      const open = lead(draw(u(), kit({ usage: { [PRO]: l } }, one().macs), { ...emptyUi(), folds: [key] }).html);
      const lines = [...open.matchAll(/<li class="bys-bl(?: bys-self)?">(.*?)<\/li>/g)].map((m) => text(m[1]));
      expect(lines).toEqual(['Filter dates 2.6%', 'Fan schedule 1.7%', 'HVAC updates · Sensor map 1.1%']);
    });
    it('counts the builders that did not fit, and says their share', () => {
      const l = fixture('usage.macbook-pro.json');
      const r = l.rows.find((x: any) => x.builders);
      r.builders = r.builders.slice(0, 1);
      r.builders_more = 2;
      const open = lead(draw(u(), kit({ usage: { [PRO]: l } }, one().macs), { ...emptyUi(), folds: [key] }).html);
      expect(text(open)).toContain('3 builders , HVAC updates');
      expect(open).toContain('<li class="bys-bl-more">2 more builders · 2.8% of your use</li>');
    });
    it('counts the sessions of a block in the rest, after the top 15', () => {
      const l = fixture('usage.macbook-pro.json');
      const [hvac] = l.rows.splice(2, 1);
      l.rows.push(hvac);
      const h = html(u(), kit({ usage: { [PRO]: l } }, one().macs));
      expect(rows(h)).toBe(15);
      expect(bys(h)).toContain('6 more sessions · 11.1% of your use');
      expect(bys(html(u({ all: true }), kit({ usage: { [PRO]: l } }, one().macs)))).toContain('All 21 sessions');
    });
    it('draws a list from a Kit before blocks as before: each row alone, with no fold', () => {
      const l = fixture('usage.macbook-pro.json');
      for (const r of l.rows) {
        delete r.own_share;
        delete r.builders;
      }
      const b = bys(html(u({ all: true }), kit({ usage: { [PRO]: l } }, one().macs)));
      expect(b).not.toContain('bys-fold');
      expect(b).not.toContain('bys-block');
      expect(b).toMatch(/<li><div class="bys-main"><div class="bys-top"><span class="name">HVAC updates<\/span><b class="bys-pct">8\.5%<\/b><\/div>/);
      expect(rows(b)).toBe(18);
    });
  });
  it('reads its choice from the address, and writes it back', () => {
    const v = usageView(new URLSearchParams('p=custom&from=2026-11-09&to=2026-11-02&all=1'));
    expect(v).toEqual({ pick: 'custom', from: '2026-11-02', to: '2026-11-09', all: true });
    expect(periodOf(v)).toBe('2026-11-02..2026-11-09');
    expect(usageQuery(v)).toBe('?p=custom&from=2026-11-02&to=2026-11-09&all=1');
    expect(usageView(new URLSearchParams('p=nope'))).toEqual({ pick: '7d', from: null, to: null, all: false });
    expect(periodOf(usageView(new URLSearchParams('p=custom&from=2026-11-02')))).toBeNull();
    expect(usageQuery(usageView(new URLSearchParams('')))).toBe('');
  });
});

describe('Menu > Notices', () => {
  const menu = (k: Kit, notices: Partial<NonNullable<ReturnType<typeof emptyUi>['notices']>> | null = null) =>
    html({ page: 'menu' }, k, { ...emptyUi(), notices: notices ? { state: 'off', since: null, problem: null, device: 'phone', ...notices } : null });
  const sw = (h: string) => h.match(/<button type="button" class="switch"[^>]*data-act="notices"[^>]*>/)?.[0] ?? '';
  it('draws what the server knows first: this sign-in\'s notices, on since a time, or off', () => {
    const on = menu(kit({ notices: { key: 'k', mine: { on: true, since: AT - 3600 } } }));
    expect(on).toMatch(/On for this phone since \d+:\d\d [AP]M: one notice when a session waits 10 min for you and you are away from your Mac\./);
    expect(sw(on)).toContain('aria-checked="true"');
    expect(sw(on)).not.toContain('aria-disabled');
    const off = menu(kit({ notices: { key: 'k', mine: null } }));
    expect(off).toContain('Off for this phone. Turn on to get one notice when a session waits 10 min');
    expect(sw(off)).toContain('aria-checked="false"');
  });
  it('says when the server has no keys, and the switch waits', () => {
    const h = menu(kit({ notices: { key: null, mine: null } }));
    expect(h).toContain('Notices are not set up on this server yet.');
    expect(sw(h)).toContain('aria-disabled="true"');
  });
  it('on an iPhone in the browser: how to add it to the Home Screen, with the Share icon', () => {
    const h = menu(kit({ notices: { key: 'k', mine: null } }), { state: 'install', device: 'iPhone' });
    expect(h).toContain('To get notices on this iPhone, add Claude Kit to your Home Screen: in Safari, tap Share');
    expect(h).toContain('aria-label="(the Share button)"');
    expect(h).toContain('then Add to Home Screen. Open Claude Kit from your Home Screen and turn on notices here.');
    expect(sw(h)).toContain('aria-disabled="true"');
    expect(menu(kit({ notices: { key: 'k', mine: null } }), { state: 'install', device: 'iPad' })).toContain('on this iPad');
  });
  it('blocked, no Web Push, a change under way, and a tap that did not work', () => {
    const k = kit({ notices: { key: 'k', mine: null } });
    expect(menu(k, { state: 'blocked' })).toContain("Allow them in the phone's settings, then turn them on here.");
    expect(menu(k, { state: 'unsupported' })).toContain('This browser cannot get notices.');
    const busy = menu(k, { state: 'turning_on' });
    expect(busy).toContain('Turning on...');
    expect(sw(busy)).toContain('aria-busy="true"');
    const failed = menu(k, { state: 'off', problem: "The phone's push service did not answer. Try again." });
    expect(failed).toContain('<div class="note result fail" role="status">');
    expect(failed).toContain("<b>Notices did not change.</b> The phone&#39;s push service did not answer. Try again.");
  });
});

describe('Alerts off: kept messages', () => {
  /** One section of a page, from its start to its end. */
  const part = (h: string, start: string) => {
    const i = h.indexOf(start);
    return i < 0 ? '' : h.slice(i, h.indexOf('</section>', i) + 10);
  };
  const noAlertsOff = (k: Kit) => {
    for (const s of Object.values(k.snaps)) delete s.flags.alerts_off;
    return k;
  };

  it('lists idle sessions with a message in their own group after Held: mail icon, Message column, newest first, a clock time', () => {
    const h = html({ page: 'sessions' }, one());
    const g = part(h, '<section class="grp" aria-label="Idle with a message">');
    expect(g).toContain('<h2 class="grp-h idle"><svg class="i"');
    expect(g).toContain('<path d="m22 7-8.991 5.727a2 2 0 0 1-2.009 0L2 7"/>');
    expect(g).toContain('Idle with a message <span class="n">2</span><span class="col">Message</span>');
    expect(g.indexOf('Freight quotes')).toBeLessThan(g.indexOf('Door log export'));
    expect(g).toContain('<div class="sub">Message: Door log export is ready</div>');
    expect(g).toMatch(/Message: Freight quotes are in<\/div><\/div><span class="time">\d+:\d\d [AP]M<\/span>/);
    expect(g).toContain('href="/s/session_01SampleFreightQuotes"');
    expect(g).toContain('href="https://claude.ai/code/session_01SampleFreightQuotes" target="_blank" rel="noopener" aria-label="Open in Claude"');
    // It needs nothing: the Needs you count is as before.
    expect(h.match(/aria-label="Needs you"/g)?.length).toBe(1);
  });

  it('a session page shows its messages right under Open in Claude: subject, time, words with their line breaks, and why they were not sent', () => {
    const h = html({ page: 'session', cse: 'session_01SampleFreightQuotes', from: 'sessions' }, one());
    expect(h).toContain('<h1 class="page-title">Freight quotes</h1><span class="chip">Idle</span>');
    const m = part(h, '<section class="sec msgs"');
    expect(m).toContain('<h2 class="sub-h" id="msgs-h">Messages</h2>');
    expect(m.match(/<article class="card msg">/g)?.length).toBe(2);
    expect(m.indexOf('Freight quotes are in')).toBeLessThan(m.indexOf('Crate size from the supplier'));
    expect(m).toMatch(/<div class="msg-subj">Freight quotes are in<\/div><div class="msg-at">\d+:\d\d [AP]M<\/div>/);
    expect(m).toContain('<p class="msg-text">Three forwarders answered for the laminator crate (2.4 x 1.6 x 1.9 m, 1,850 kg):\n\n1. Ocean, door to door, 34 days: $2,180\n');
    expect(m).toContain('<p class="why">Not sent: alerts are off on your Mac. Messages stay here and in the Kit on your Mac.</p>');
    // Alerts off is a choice: no warning or bad colors.
    expect(m).not.toMatch(/warn|bad|fail/);
    // Placed high: after Open in Claude, before effort.
    expect(h.indexOf('data-k="open"')).toBeLessThan(h.indexOf('id="msgs-h"'));
    expect(h.indexOf('id="msgs-h"')).toBeLessThan(h.indexOf('id="eff-h"'));
    // Open in Claude stays the one green button.
    expect(h.match(/class="btn full"/g)?.length).toBe(1);
  });

  it('a message the person replied to themselves: You replied and its time, as a good status, and its row says so first', () => {
    const h = html({ page: 'session', cse: 'session_01SampleFreightQuotes', from: 'sessions' }, one());
    const m = part(h, '<section class="sec msgs"');
    // only the newest one was answered; the older one has no such line
    expect(m.match(/class="msg-rep"/g)?.length).toBe(1);
    expect(m).toContain('<p class="msg-text">Three forwarders');
    expect(m).toMatch(/Reply in the session with the one to book\.<\/p><div class="msg-rep"><span class="chip good">You replied 11:15 AM<\/span><\/div><\/article>/);
    // never a warning: it is done
    expect(m).not.toMatch(/warn|bad|fail/);
    const g = part(html({ page: 'sessions' }, one()), '<section class="grp" aria-label="Idle with a message">');
    expect(g).toContain('<div class="sub"><span class="rep">You replied 11:15 AM</span> · Message: Freight quotes are in</div>');
  });

  it('a message from a Kit before it, or one not answered, shows no You replied', () => {
    const k = one();
    const row = k.snaps[PRO].rows.find((r) => r.cse === 'session_01SampleFreightQuotes')!;
    delete row.messages![0].replied;
    const h = html({ page: 'session', cse: 'session_01SampleFreightQuotes', from: 'sessions' }, k);
    expect(h).not.toContain('You replied');
    expect(html({ page: 'sessions' }, k)).toContain('<div class="sub">Message: Freight quotes are in</div>');
  });

  it('shows messages on a row of any group, before Needs you', () => {
    const h = html({ page: 'session', cse: 'session_01SampleOrderLogin', from: 'sessions' }, one());
    expect(h).toContain('<span class="chip warn">Needs you</span>');
    expect(h).toContain('<div class="msg-subj">Plan ready for your go-ahead</div>');
    expect(h.indexOf('id="msgs-h"')).toBeLessThan(h.indexOf('id="needs-h"'));
    // A session with no message has no Messages section.
    expect(html({ page: 'session', cse: 'session_01SamplePressColor', from: 'sessions' }, one())).not.toContain('msgs-h');
  });

  it('says the newest message’s reason in the Mac’s words, and escapes every word', () => {
    const k = one();
    const row = k.snaps[PRO].rows.find((r) => r.cse === 'session_01SampleFreightQuotes')!;
    row.messages![0].why = 'Alerts are off for this session.';
    row.messages![0].subject = '<b>x</b>';
    row.messages![0].text = '<script>alert(1)</script>\nsecond line';
    const h = html({ page: 'session', cse: 'session_01SampleFreightQuotes', from: 'sessions' }, k);
    expect(h).toContain('Not sent: alerts are off for this session on your Mac. Messages stay here and in the Kit on your Mac.');
    expect(h).toContain('<div class="msg-subj">&lt;b&gt;x&lt;/b&gt;</div>');
    expect(h).toContain('<p class="msg-text">&lt;script&gt;alert(1)&lt;/script&gt;\nsecond line</p>');
    expect(h).not.toContain('<script>alert');
  });

  it('the waits note says the message stays in the Kit while alerts are off, and Reach me by while they are on', () => {
    const v: View = { page: 'session', cse: 'session_01SampleLaminator', from: 'sessions' };
    const off = html(v, one());
    expect(off).toContain('Then its message stays in the Kit on this session, since alerts are off in Reach me by on your Mac. Its other waits stay open.');
    expect(off).not.toContain('the way you set in Reach me by');
    const on = html(v, noAlertsOff(one()));
    expect(on).toContain('Then it tells you the way you set in Reach me by on your Mac. Its other waits stay open.');
    expect(on).not.toContain('alerts are off');
  });

  it('Menu says, quietly under the switch, that the Macs send no notices when every live Mac has alerts off', () => {
    const menu = (k: Kit) => html({ page: 'menu' }, k);
    // MacBook Pro is the one live Mac, with alerts off; Mac mini is asleep.
    const h = menu(kit());
    expect(h).toContain('</div><p class="why" id="notices-alerts">MacBook Pro sends no notices while its alerts are off in Reach me by on the Mac.</p></section>');
    expect(h).toContain('aria-describedby="notices-line notices-alerts"');
    expect(part(h, '<section class="m-sec" aria-labelledby="notices-h">')).not.toMatch(/warn|bad/);
    // Alerts on, or no live Mac: no line.
    expect(menu(noAlertsOff(kit()))).not.toContain('notices-alerts');
    const asleep = kit({}, [{ id: PRO, name: 'MacBook Pro', state: 'asleep', last_seen: AT, kit: '1.140' }]);
    expect(menu(asleep)).not.toContain('notices-alerts');
    // Two live Macs: only when both have alerts off, and it names both.
    const two = (miniOff: boolean) => {
      const k = kit({}, [
        { id: PRO, name: 'MacBook Pro', state: 'live', last_seen: AT, kit: '1.140' },
        { id: MINI, name: 'Mac mini', state: 'live', last_seen: AT, kit: '1.139' },
      ]);
      if (miniOff) k.snaps[MINI].flags.alerts_off = true;
      return menu(k);
    };
    expect(two(false)).not.toContain('notices-alerts');
    expect(two(true)).toContain('MacBook Pro and Mac mini send no notices while their alerts are off in Reach me by on the Mac.');
  });
});

describe('BASE_PATH', () => {
  it('puts every link and form under the base', () => {
    const k = kit({ base: '/kit' });
    for (const v of [{ page: 'sessions' }, { page: 'archived' }, { page: 'menu' }, { page: 'usage' }, { page: 'mac', id: MINI }, { page: 'session', cse: 'session_01SampleLaminator', from: 'usage' }] as View[]) {
      const h = html(v, k);
      const own = [...h.matchAll(/(?:href|action)="([^"]+)"/g)].map((m) => m[1]).filter((u) => !u.startsWith('https://claude.ai/'));
      expect(own.length).toBeGreaterThan(0);
      for (const u of own) expect(u.startsWith('/kit/')).toBe(true);
    }
  });
});

describe('times', () => {
  it('says spans and deadlines in words', () => {
    expect(span(22 * 60)).toBe('22 min');
    expect(span(5 * 3600 + 10 * 60)).toBe('5 hr 10 min');
    expect(span(14 * 3600)).toBe('14 hr');
    expect(until(AT + 2 * 86400 + 60, AT)).toBe('in 2 days');
    expect(when(AT, AT, 'America/New_York')).toMatch(/^\d+:\d\d [AP]M$/);
    expect(when(AT + 3 * 86400, AT, 'America/New_York')).toMatch(/^[A-Z][a-z]{2} \d+:\d\d [AP]M$/);
    expect(when(AT + 40 * 86400, AT, 'America/New_York')).toMatch(/^[A-Z][a-z]{2} \d+$/);
  });
  it('says an agent’s span in whole units, as the window does', () => {
    expect(ago(59)).toBe('just now');
    expect(ago(-5)).toBe('just now');
    expect(ago(6 * 60 + 59)).toBe('6 min');
    expect(ago(65 * 60)).toBe('1 hr');
    expect(ago(47 * 3600)).toBe('47 hr');
    expect(ago(3 * 86400)).toBe('3 days');
  });
});

describe('the data from the database', () => {
  beforeEach(() => resetDbForTests());

  it('says a Mac’s state as the socket server does', () => {
    const now = 2_000_000_000;
    expect(macState({ lastSeen: now - 10, bye: null, byeAt: null }, now)).toBe('live');
    expect(macState({ lastSeen: now - 61, bye: null, byeAt: null }, now)).toBe('not_heard');
    expect(macState({ lastSeen: now - 100, bye: 'sleep', byeAt: now - 100 }, now)).toBe('asleep');
    expect(macState({ lastSeen: now - 100, bye: 'quit', byeAt: now - 100 }, now)).toBe('quit');
    expect(macState({ lastSeen: now - 30, bye: 'update', byeAt: now - 30 }, now)).toBe('updating');
    expect(macState({ lastSeen: now - 300, bye: 'update', byeAt: now - 300 }, now)).toBe('not_heard');
  });

  it('reads the person’s Macs, snapshots, archived list and the session’s changes', async () => {
    const now = Math.floor(Date.now() / 1000);
    await seed(':memory:', 'avery.stone@sttark.com', now);
    const k = loadKit({ email: 'avery.stone@sttark.com' }, { session: 'session_01SampleHvacUpdates', now, usage: '7d', archived: 'all' });
    expect(k.macs.map((m) => [m.name, m.state])).toEqual([
      ['MacBook Pro', 'live'],
      ['Mac mini', 'asleep'],
    ]);
    expect(k.snaps[PRO].rows.length).toBe(sample(now).snaps[PRO].rows.length);
    expect(k.archived[PRO].length).toBe(7);
    // the page of one session has only that one, and any other page none, with the rev of the list on the server
    const of = (archived?: string) => loadKit({ email: 'avery.stone@sttark.com' }, { archived });
    expect(of('session_01SampleDoorPi').archived[PRO].map((i) => i.title)).toEqual(['Door Pi cutover']);
    expect([of().archived, Object.keys(of().archivedRevs!)]).toEqual([{}, [PRO]]);
    expect(k.records[0].words).toBe('Turned Auto on from the phone.');
    expect(k.usage![PRO].rows.length).toBe(18);
    expect(k.usage![MINI].rows[0].title).toBe('Nozzle check page');
    expect(loadKit({ email: 'avery.stone@sttark.com' }, { usage: '30d' }).usage).toEqual({});
    expect(loadKit({ email: 'ada.anvil@sttark.com' }).macs).toEqual([]);
    expect(kitJson({ t: '</script>' })).not.toContain('</script>');
  });

  it('removes only the person’s own Mac, and records it', async () => {
    await seed(':memory:', 'avery.stone@sttark.com');
    expect(removeOwnMac({ email: 'ada.anvil@sttark.com', name: 'Ada Anvil' }, MINI)).toBe(false);
    expect(removeOwnMac({ email: 'avery.stone@sttark.com', name: 'Avery Stone' }, MINI)).toBe(true);
    expect(loadKit({ email: 'avery.stone@sttark.com' }).macs.map((m) => m.id)).toEqual([PRO]);
    expect(db().prepare("SELECT who, action, mac_name FROM records WHERE action = 'remove_mac'").get()).toEqual({ who: 'avery.stone@sttark.com', action: 'remove_mac', mac_name: 'Mac mini' });
    expect(db().prepare('SELECT COUNT(*) AS n FROM snapshots WHERE mac_id = ?').get(MINI)).toEqual({ n: 0 });
    expect(db().prepare('SELECT COUNT(*) AS n FROM usage_lists WHERE mac_id = ?').get(MINI)).toEqual({ n: 0 });
  });
});

describe('Usage bars', () => {
  it('keep the class .ag to themselves: no other rule in app.css styles it', () => {
    // The agent lines once used .ag too, and stretched every bar to 28 px.
    const css = readFileSync(new URL('../src/styles/app.css', import.meta.url), 'utf8');
    const rules = css.split('\n').filter((l) => /\.ag(?![\w-])/.test(l));
    expect(rules.every((l) => l.includes('.bys-'))).toBe(true);
  });
});

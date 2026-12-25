// How quickly the phone pages answer with a long archived list: the search
// for each key, and the Archived tab, at phone width with the processor
// slowed 4 times (about a phone's speed) and a 4G network. Against the built
// app, its real sockets and the fake Mac (test/sample-server.mjs), on
// made-up data. It prints the times and fails when a key or the tab is slow.
//
//   npm run build && node test/archived-speed.mjs [sessions, default 3000]
import { chromium } from '@playwright/test';
import { start } from './sample-server.mjs';

const N = Number(process.argv[2] || 3000);
const KEY_MS = 100; // the most work a key may give the page: more feels slow
const TAB_MS = 1500; // the most the Archived tab may take to load
const s = await start({ port: 4353, archived: N });
const browser = await chromium.launch();
const ctx = await browser.newContext({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true });
const page = await ctx.newPage();
const cdp = await ctx.newCDPSession(page);
await cdp.send('Network.enable');
await cdp.send('Network.emulateNetworkConditions', { offline: false, latency: 60, downloadThroughput: 9e6 / 8, uploadThroughput: 3e6 / 8 });
await cdp.send('Emulation.setCPUThrottlingRate', { rate: 4 });
let socket = 0;
cdp.on('Network.webSocketFrameReceived', (e) => (socket += e.response.payloadData.length));
const median = (a) => [...a].sort((x, y) => x - y)[Math.floor(a.length / 2)];
const connected = async () => {
  for (let i = 0; i < 100 && s.peers() < 1; i++) await page.waitForTimeout(50);
  await page.waitForTimeout(1500);
};

/** Opens a page 3 times: the median time to its first row and to loaded, and its size. */
async function open(path, row) {
  const rows = [];
  const loaded = [];
  let bytes = 0;
  for (let i = 0; i < 3; i++) {
    await page.goto('about:blank');
    const t = Date.now();
    await page.goto(s.url + path, { waitUntil: 'commit' });
    await page.waitForSelector(row);
    rows.push(Date.now() - t);
    await page.waitForLoadState('load');
    loaded.push(Date.now() - t);
    bytes = await page.evaluate(() => performance.getEntriesByType('navigation')[0].decodedBodySize);
  }
  return { rows: median(rows), loaded: median(loaded), kb: Math.round(bytes / 1024) };
}

const out = { sessions: await open('/', '#list section') };
socket = 0;
out.archived = await open('/archived', '#list .row');
await connected();
out.archivedRows = await page.locator('#list .row').count();
out.archivedSocketKb = Math.round(socket / 1024);

// The search, from Sessions, as a person opens it.
// The network stand-in is off: it slows a socket by its frames, not its bytes.
await cdp.send('Network.emulateNetworkConditions', { offline: false, latency: 0, downloadThroughput: -1, uploadThroughput: -1 });
await page.goto(s.url + '/', { waitUntil: 'load' });
await connected();
socket = 0;
const opened = Date.now();
await page.click('[data-act="search"]');
for (let i = 0; i < 200 && socket < 1000 * N * 0.1; i++) await page.waitForTimeout(20);
out.searchList = { ms: Date.now() - opened, kb: Math.round(socket / 1024) };
await page.waitForTimeout(300);
// the whole name of one of the oldest sessions
const typed = `laminator maintenance plan ${String(N - 1 - 8 * Math.floor((N - 2) / 8)).padStart(4, '0')}`;
/** The page's own work so far (scripts, styles, layout and painting), in ms:
 *  a busy computer changes this little, and the clock much. */
await cdp.send('Performance.enable');
const work = async () => (await cdp.send('Performance.getMetrics')).metrics.find((m) => m.name === 'TaskDuration').value * 1000;
const keys = [];
for (const ch of typed) {
  const before = await work();
  await page.keyboard.type(ch);
  await page.waitForTimeout(60);
  keys.push((await work()) - before);
}
out.key = { first: Math.round(keys[0]), median: Math.round(median(keys)), worst: Math.round(Math.max(...keys)) };
const names = await page.locator('section[aria-label="Archived"] .row .name').allTextContents();
out.found = names.length;
console.log(JSON.stringify(out, null, 1));
await browser.close();
const wrong = [];
if (!names.some((x) => x.toLowerCase() === typed)) wrong.push(`the search did not find the oldest "${typed}"`);
if (out.key.worst > KEY_MS) wrong.push(`a key took ${out.key.worst} ms, over ${KEY_MS}`);
if (out.archived.loaded > TAB_MS) wrong.push(`the Archived tab loaded in ${out.archived.loaded} ms, over ${TAB_MS}`);
for (const w of wrong) console.log(`FAIL  ${w}`);
process.exit(wrong.length ? 1 : 0);

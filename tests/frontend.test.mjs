import test from 'node:test';
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';

const importSource = source => import(`data:text/javascript;base64,${Buffer.from(source).toString('base64')}`);
globalThis.window = { location: { origin: 'http://localhost:8000' } };
const api = await importSource(await readFile(new URL('../frontend/js/api.js', import.meta.url), 'utf8'));

test('validation errors are readable and forecast sends no fake midnight observation', async () => {
  globalThis.fetch = async () => ({ ok: false, status: 422,
    json: async () => ({ detail: [{ loc: ['body', 'date'], msg: 'Invalid date' }] }) });
  await assert.rejects(api.fetchForecast('A', 'bad'), /date: Invalid date/);
  globalThis.fetch = async (_url, options) => {
    assert.deepEqual(JSON.parse(options.body), { station: 'A', date: '2025-09-25' });
    return { ok: true, json: async () => ({ ok: true }) };
  };
  assert.deepEqual(await api.fetchForecast('A', '2025-09-25'), { ok: true });
});

test('non-JSON server errors remain readable', async () => {
  globalThis.fetch = async () => ({ ok: false, status: 502, json: async () => { throw new Error(); } });
  await assert.rejects(api.fetchStations(), /502/);
});

const nodes = new Map();
globalThis.document = {
  querySelectorAll: () => [],
  getElementById: id => {
    if (!nodes.has(id)) nodes.set(id, { textContent: '', className: '', style: {},
      classList: { add() {}, remove() {} } });
    return nodes.get(id);
  },
};
let source = await readFile(new URL('../frontend/js/ui.js', import.meta.url), 'utf8');
source = source.replace("import { fetchForecast } from './api.js';", 'const fetchForecast = (...args) => globalThis.mockForecast(...args);');
source = source.replace("import { renderModalChart, destroyModalChart } from './charts.js';", 'const renderModalChart = () => {}; const destroyModalChart = () => {};');
const ui = await importSource(source);

test('closed modal ignores a late server response', async () => {
  let reject;
  globalThis.mockForecast = () => new Promise((_resolve, fail) => { reject = fail; });
  const loading = ui.openStationModal({ name: 'A', traffic_tier: 'Test', avg_hourly_traffic: 100 });
  ui.closeModal();
  const heading = ui.elements.mHeadline.textContent;
  reject(new Error('stale error'));
  await loading;
  assert.equal(ui.elements.mHeadline.textContent, heading);
  assert.equal(ui.currentModalStation, null);
});

test('Bengaluru date and hour do not depend on browser timezone', () => {
  const RealDate = globalThis.Date;
  globalThis.Date = class extends RealDate {
    constructor(...args) { super(...(args.length ? args : ['2025-09-25T20:00:00Z'])); }
  };
  try { assert.deepEqual(ui.metroClock(), { date: '2025-09-26', hour: 1 }); }
  finally { globalThis.Date = RealDate; }
});

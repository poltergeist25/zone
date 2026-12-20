// Regression: the real demo/demo.js initializes against every generated homepage (tiny DOM shim, no browser/camera).
// A capable browser must reveal the explicit #demo-start CTA without calling getUserMedia; an incapable one keeps it hidden.
// Cause fixed: the C1 template lacked id="hero-demo-frame", so demo.js threw on its first line and #demo-start stayed hidden.
// Paths: ZONE_SITE (default ../site) and ZONE_LANGUAGES (default ../../localization/LANGUAGES.json) override the frozen layout.
import {test} from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync, readdirSync, mkdtempSync, cpSync, writeFileSync} from 'node:fs';
import {tmpdir} from 'node:os';
import {join, resolve} from 'node:path';
import {fileURLToPath, pathToFileURL} from 'node:url';

const site = process.env.ZONE_SITE || fileURLToPath(new URL('../site', import.meta.url));
const languages = process.env.ZONE_LANGUAGES || fileURLToPath(new URL('../../localization/LANGUAGES.json', import.meta.url));
const VOID = new Set(['meta', 'link', 'img', 'source', 'track', 'br', 'input', 'rect', 'path', 'circle', 'use']);

class El {
  constructor(tag, attrs = {}) { this.tagName = tag.toUpperCase(); this.attrs = attrs; this.children = []; this.parentNode = null; this.text = '';
    this.style = {setProperty() {}, top: ''}; this.listeners = {};
    const self = this;
    this.classList = {contains: c => (self.attrs.class || '').split(/\s+/).includes(c),
      add: (...c) => { for (const x of c) if (!self.classList.contains(x)) self.attrs.class = ((self.attrs.class || '') + ' ' + x).trim(); },
      remove: (...c) => { self.attrs.class = (self.attrs.class || '').split(/\s+/).filter(x => !c.includes(x)).join(' '); },
      toggle: (c, on) => { (on ?? !self.classList.contains(c)) ? self.classList.add(c) : self.classList.remove(c); }};
    this.dataset = new Proxy({}, {get: (_, k) => self.attrs['data-' + String(k).replace(/[A-Z]/g, m => '-' + m.toLowerCase())]});
  }
  get id() { return this.attrs.id; }
  set id(v) { this.attrs.id = String(v); }
  set className(v) { this.attrs.class = String(v); }
  get className() { return this.attrs.class || ''; }
  set disabled(v) { if (v) this.attrs.disabled = ''; else delete this.attrs.disabled; }
  get disabled() { return 'disabled' in this.attrs; }
  get hidden() { return 'hidden' in this.attrs; }
  set hidden(v) { if (v) this.attrs.hidden = ''; else delete this.attrs.hidden; }
  set textContent(v) { this.text = String(v); this.children = []; }
  get textContent() { return this.text + this.children.map(c => c.textContent).join(''); }
  setAttribute(k, v) { this.attrs[k] = String(v); }
  getAttribute(k) { return this.attrs[k] ?? null; }
  append(...n) { for (const c of n) { c.parentNode = this; this.children.push(c); } }
  insertBefore(n, ref) { n.parentNode = this; const i = this.children.indexOf(ref); this.children.splice(i < 0 ? this.children.length : i, 0, n); }
  addEventListener(n, f) { (this.listeners[n] ||= []).push(f); }
  dispatchEvent() { return true; }
  pause() {} play() { return Promise.resolve(); }
  matches(sel) { return sel.split(',').some(s => {
    s = s.trim();
    const m = s.match(/^([a-z]*)((?:[.#][\w-]+)*)(?:\[([\w-]+)(?:="([^"]*)")?\])?$/i);
    if (!m) throw new Error('unsupported selector ' + s);
    if (m[1] && m[1].toUpperCase() !== this.tagName) return false;
    for (const part of m[2].match(/[.#][\w-]+/g) || []) {
      if (part[0] === '.' && !this.classList.contains(part.slice(1))) return false;
      if (part[0] === '#' && this.id !== part.slice(1)) return false;
    }
    if (m[3] && !(m[3] in this.attrs)) return false;
    if (m[4] !== undefined && this.attrs[m[3]] !== m[4]) return false;
    return true; }); }
  *walk() { for (const c of this.children) { yield c; yield* c.walk(); } }
  querySelector(sel) { for (const e of this.walk()) if (e.matches(sel)) return e; return null; }
  querySelectorAll(sel) { return [...this.walk()].filter(e => e.matches(sel)); }
  closest(sel) { for (let e = this; e; e = e.parentNode) if (e.matches?.(sel)) return e; return null; }
}

function parse(source) {
  const root = new El('#document'); const stack = [root];
  const body = source.replace(/<script\b[\s\S]*?<\/script>/g, '').replace(/<!--[\s\S]*?-->/g, '');
  for (const m of body.matchAll(/<(\/?)([a-zA-Z][\w-]*)((?:\s+[\w:-]+(?:="[^"]*")?)*)\s*(\/?)>|([^<]+)/g)) {
    if (m[5]) { if (m[5].trim()) stack.at(-1).text += m[5]; continue; }
    const tag = m[2].toLowerCase();
    if (m[1]) { while (stack.length > 1 && stack.pop().tagName !== tag.toUpperCase()); continue; }
    const attrs = {}; for (const a of (m[3] || '').matchAll(/([\w:-]+)(?:="([^"]*)")?/g)) attrs[a[1]] = a[2] ?? '';
    const el = new El(tag, attrs); stack.at(-1).append(el);
    if (!m[4] && !VOID.has(tag) && tag !== '!doctype') stack.push(el);
  }
  return root;
}

// Each boot gets a fresh copy of demo.js + its local imports + i18n, so runtime.mjs resolves that page's <html lang>.
const work = mkdtempSync(join(tmpdir(), 'zone-demo-'));
const tags = JSON.parse(readFileSync(resolve(languages), 'utf8')).languages.map(l => l.tag);
const demoSource = readFileSync(join(site, 'demo/demo.js'), 'utf8');
const {catalogs} = await import(pathToFileURL(join(site, 'i18n/catalogs.mjs')).href);
// Every node demo.js touches, derived from its source so a new lookup cannot silently go untested.
const IDS = [...new Set([...demoSource.matchAll(/\$\('([\w-]+)'\)/g)].map(m => m[1]))];
const FIGURE_SELECTORS = [...new Set([...demoSource.matchAll(/figure\.querySelector\('([^']+)'\)/g)].map(m => m[1]))];
// Dereferenced while the module body runs (before any click); losing one of these is what hid the CTA.
// The other ids are only dereferenced after an explicit click and are covered by the inventory test.
const INIT_IDS = ['hero-demo-frame', 'demo-chart'];
let run = 0;
const flush = () => new Promise(r => setTimeout(r, 0));

async function boot(tag, capable, {mutate = s => s, camera = () => new Promise(() => {})} = {}) {
  const page = mutate(readFileSync(join(site, tag === 'en' ? '' : tag, 'index.html'), 'utf8'));
  const doc = parse(page);
  const html = doc.querySelector('html');
  let cameraCalls = 0;
  globalThis.document = {documentElement: {lang: html.attrs.lang}, body: doc.querySelector('body'), hidden: false,
    getElementById: id => doc.querySelector('#' + id), querySelector: s => doc.querySelector(s), querySelectorAll: s => doc.querySelectorAll(s),
    createElement: t => new El(t), createElementNS: (_, t) => new El(t), addEventListener() {}};
  globalThis.window = {isSecureContext: capable, Worker: capable ? function () {} : undefined, OffscreenCanvas: capable ? function () {} : undefined,
    createImageBitmap: capable ? () => {} : undefined, addEventListener() {}, matchMedia: () => ({matches: false, addEventListener() {}})};
  Object.defineProperty(globalThis, 'navigator', {configurable: true, value: {mediaDevices: capable ? {getUserMedia: (...a) => { cameraCalls++; return camera(...a); }} : undefined}});
  globalThis.IntersectionObserver = class { observe() {} };
  globalThis.Event = class { constructor(t) { this.type = t; } };
  const dir = join(work, `run-${++run}`);
  for (const rel of ['demo/core.mjs', 'demo/availability.mjs', 'i18n/runtime.mjs', 'i18n/catalogs.mjs']) cpSync(join(site, rel), join(dir, rel));
  writeFileSync(join(dir, 'demo/demo.js'), demoSource);
  let error = null;
  try { await import(pathToFileURL(join(dir, 'demo/demo.js')).href); } catch (e) { error = e; }
  return {doc, error, cameras: () => cameraCalls, click: async id => { for (const f of doc.querySelector('#' + id).listeners.click || []) f(); await flush(); }};
}

test('every node demo.js looks up exists exactly once on all 51 homepages', () => {
  assert.ok(IDS.length >= 14 && FIGURE_SELECTORS.length >= 2, 'selector inventory extracted from demo.js');
  for (const tag of tags) {
    const doc = parse(readFileSync(join(site, tag === 'en' ? '' : tag, 'index.html'), 'utf8'));
    for (const id of IDS) assert.equal(doc.querySelectorAll('#' + id).length, 1, `${tag} #${id}`);
    const figure = doc.querySelector('#hero-demo-frame').closest('figure');
    assert.ok(figure, tag + ' #hero-demo-frame sits inside the hero figure');
    for (const sel of FIGURE_SELECTORS) assert.ok(figure.querySelector(sel), `${tag} figure ${sel}`);
    assert.ok(figure.querySelector('#demo-start') || doc.querySelector('#demo-start'), tag);
  }
});

test('demo.js initializes on all 51 homepages; capable browsers show the explicit Browser demo CTA', async () => {
  for (const tag of tags) {
    const {doc, error, cameras} = await boot(tag, true);
    assert.equal(error, null, tag + ' init threw: ' + error?.message);
    const start = doc.querySelector('#demo-start');
    assert.equal(start.hidden, false, tag + ' #demo-start revealed');
    assert.ok(start.dataset.idleLabel.trim(), tag + ' localized Browser demo label');
    assert.equal(start.querySelector('[data-demo-label]').textContent, start.dataset.idleLabel, tag + ' approved label kept');
    assert.equal(doc.querySelector('#camera-demo').hidden, true, tag + ' demo panel stays closed');
    assert.equal(cameras(), 0, tag + ' camera never requested before click');
    assert.equal(doc.querySelector('.shot').classList.contains('demo-recorded-only'), false, tag);
    assert.equal(doc.querySelector('.demo-limit').textContent, catalogs[tag]['demo.basic_functionality_only'], tag + ' demo-limit localized');
  }
});

test('explicit start asks for the camera once; NotAllowedError restores the CTA with the localized message (all 41)', async () => {
  for (const tag of tags) {
    const c = catalogs[tag];
    let reject;
    const {doc, error, cameras, click} = await boot(tag, true, {camera: () => new Promise((_, r) => { reject = r; })});
    assert.equal(error, null, tag);
    const start = doc.querySelector('#demo-start'), label = start.querySelector('[data-demo-label]');
    await click('demo-start');
    assert.equal(cameras(), 1, tag + ' one getUserMedia call after explicit click');
    assert.equal(doc.querySelector('#camera-demo').hidden, false, tag + ' panel opens');
    assert.equal(label.textContent, c['demo.stop_demo'], tag + ' localized Stop label');
    assert.ok(start.querySelector('svg'), tag + ' arrow icon kept beside label');
    assert.equal(doc.querySelector('#demo-status').textContent, c['demo.allow_camera_access_to_try_zone'], tag);
    const denied = new Error('denied'); denied.name = 'NotAllowedError'; reject(denied); await flush();
    const notice = doc.querySelector('#demo-notice');
    assert.equal(notice.hidden, false, tag);
    assert.equal(notice.textContent, c['demo.camera_access_was_declined_allow_this_site_s_camera_in_your_brow'], tag + ' localized denial');
    assert.equal(label.textContent, start.dataset.idleLabel, tag + ' CTA restored');
    assert.equal(doc.querySelector('#camera-demo').hidden, true, tag + ' panel closed after denial');
  }
});

test('Stop during camera prompt closes the demo without a second request', async () => {
  const {doc, cameras, click} = await boot('ja', true);
  await click('demo-start'); await click('demo-start');
  assert.equal(cameras(), 1);
  assert.equal(doc.querySelector('#camera-demo').hidden, true);
  const start = doc.querySelector('#demo-start');
  assert.equal(start.querySelector('[data-demo-label]').textContent, start.dataset.idleLabel);
});

test('localized guidance, stop and calibrate strings remain wired for all 51 locales', () => {
  const keys = ['demo.try_slouching_a_little', 'demo.stop_demo', 'demo.set_my_height', 'demo.reset_height', 'demo.sit_upright_then_set_your_height',
    'demo.camera_access_was_declined_allow_this_site_s_camera_in_your_brow'];
  for (const key of keys) assert.ok(demoSource.includes(`translate('${key}')`), key + ' used by demo.js');
  for (const tag of tags) for (const key of keys) assert.ok(catalogs[tag]?.[key]?.trim(), `${tag} ${key}`);
  for (const tag of tags.filter(t => t !== 'en')) assert.notEqual(catalogs[tag]['demo.try_slouching_a_little'], catalogs.en['demo.try_slouching_a_little'], tag);
});

test('missing-node fixture: dropping an init-time id breaks init (the original hidden-CTA bug is reproduced)', async () => {
  for (const id of INIT_IDS) {
    const {doc, error, cameras} = await boot('de', true, {mutate: s => s.replace(`id="${id}"`, `data-removed-id="${id}"`)});
    assert.ok(error instanceof TypeError, id + ' removal must throw during init');
    assert.equal(doc.querySelector('#demo-start').listeners.click, undefined, id + ' removal leaves the CTA without a click handler');
    if (id === 'hero-demo-frame') assert.equal(doc.querySelector('#demo-start').hidden, true, 'missing #hero-demo-frame keeps #demo-start hidden');
    assert.equal(cameras(), 0, id);
  }
});

test('unsupported browsers keep the CTA hidden and show the localized limit', async () => {
  const {doc, error, cameras} = await boot('de', false);
  assert.equal(error, null);
  assert.equal(doc.querySelector('#demo-start').hidden, true);
  assert.ok(doc.querySelector('.shot').classList.contains('demo-recorded-only'));
  assert.equal(doc.querySelector('.demo-limit').textContent, catalogs.de['demo.live_demo_unavailable_in_this_browser']);
  assert.equal(cameras(), 0);
});

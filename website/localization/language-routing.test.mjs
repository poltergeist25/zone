// Synthetic tests for the inlined browser-language routing (no browser, network or camera).
import {test} from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import vm from 'node:vm';
import {fileURLToPath} from 'node:url';

const site = process.argv.find(a => a.startsWith('--site='))?.slice(7) || process.env.ZONE_SITE || fileURLToPath(new URL('../site', import.meta.url));
const registry = JSON.parse(readFileSync(process.env.ZONE_LANGUAGES || new URL('../../localization/LANGUAGES.json', import.meta.url))).languages.map(l => l.tag);

function scriptFor(path) {
  const page = readFileSync(`${site}/${path}`, 'utf8');
  return {code: page.match(/<script data-zone-language-routing>\n([\s\S]*?)<\/script>/)[1], lang: page.match(/<html lang="([^"]+)"/)[1]};
}
function run(path, href, languages, {session = new Map(), blocked = false} = {}) {
  const {code, lang} = scriptFor(path);
  const listeners = {};
  const out = {replaced: null, history: null, listeners, session};
  const storage = {getItem: k => { if (blocked) throw new Error('blocked'); return session.get(k) ?? null; },
    setItem: (k, v) => { if (blocked) throw new Error('blocked'); session.set(k, v); }};
  const context = {URL, JSON, sessionStorage: storage,
    localStorage: {getItem() { throw new Error('localStorage must not be read'); }, setItem() { throw new Error('localStorage must not be written'); }},
    navigator: {languages, language: languages[0]}, document: {documentElement: {lang}},
    history: {replaceState: (_s, _t, u) => { out.history = u; }},
    window: {location: {href, replace: u => { out.replaced = u; }}, addEventListener: (n, f) => { listeners[n] = f; }}};
  context.window.navigator = context.navigator;
  vm.runInNewContext(code, context);
  out.fire = langs => { context.navigator.languages = langs; listeners.languagechange?.(); };
  return out;
}

test('every route carries the accepted locale registry', () => {
  for (const tag of registry) {
    const prefix = tag === 'en' ? '' : tag + '/';
    for (const page of ['index.html', '404.html']) {
      const {code, lang} = scriptFor(prefix + page);
      assert.equal(lang, tag);
      assert.deepEqual(JSON.parse(code.match(/const supported = (\[.*?\]);/)[1]), registry);
    }
  }
});

test('root follows the ordered browser languages with script-aware Chinese and Serbian', () => {
  const cases = [[['de-DE'], '/de/'], [['zh-TW'], '/zh-Hant/'], [['zh-HK'], '/zh-Hant/'], [['zh-CN'], '/zh-Hans/'], [['zh'], '/zh-Hans/'],
    [['zh-Hant-CN'], '/zh-Hant/'], [['zh-Hans-TW'], '/zh-Hans/'], [['sr'], '/sr-Cyrl/'], [['sr-Latn-RS'], '/sr-Latn/'], [['sr-RS-u-nu-latn'], '/sr-Cyrl/'],
    [['sh'], '/sr-Latn/'], [['pt'], '/pt-BR/'], [['pt-PT'], '/pt-PT/'], [['iw-IL'], '/he/'], [['in-ID'], '/id/'], [['no-NO'], '/nb/'], [['tl'], '/fil/'],
    [['xx-XX', 'lt-LT'], '/lt/'], [['xx'], null], [['en-US', 'de'], null], [['nn-NO'], null]];
  for (const [langs, expected] of cases) {
    const r = run('index.html', 'https://zoneatwork.com/?utm_source=x#habits', langs);
    if (expected === null) assert.equal(r.replaced, null, String(langs));
    else assert.equal(r.replaced, `https://zoneatwork.com${expected}?utm_source=x#habits`, String(langs));
  }
});

test('root routes South Asian and Persian browser languages with explicit Punjabi/Urdu script rules', () => {
  const routed = [[['bn-BD'], '/bn/'], [['bn-IN'], '/bn/'], [['ur'], '/ur/'], [['ur-PK'], '/ur/'], [['ur-Arab-PK'], '/ur/'], [['ur-Aran'], '/ur/'],
    [['ta-LK'], '/ta/'], [['te-IN'], '/te/'], [['fa-IR'], '/fa/'], [['fa-AF'], '/fa/'], [['mr-IN'], '/mr/'], [['gu'], '/gu/'], [['kn-IN'], '/kn/'],
    [['ml-IN'], '/ml/'], [['pa'], '/pa-Guru/'], [['pa-IN'], '/pa-Guru/'], [['pa-Guru-IN'], '/pa-Guru/'], [['pa-guru'], '/pa-Guru/'],
    [['pa-IN-u-nu-arab'], '/pa-Guru/'], [['pa-Arab-PK', 'ur'], '/ur/'], [['ur-Latn', 'hi'], '/hi/'], [['pa-PK', 'pa-Arab', 'ur-Latn'], null]];
  const available = new Set(registry);
  for (const [langs, expected] of routed) {
    if (expected && !available.has(expected.slice(1, -1))) continue;
    const r = run('index.html', 'https://zoneatwork.com/', langs);
    assert.equal(r.replaced, expected === null ? null : `https://zoneatwork.com${expected}`, String(langs));
  }
});

test('explicit locale URLs keep their language and never read or write a saved choice', () => {
  const r = run('fr/index.html', 'https://zoneatwork.com/fr/', ['de-DE']);
  assert.equal(r.replaced, null);
  assert.equal(r.listeners.languagechange, undefined);
  assert.equal(run('es/404.html', 'https://zoneatwork.com/es/missing', ['de']).replaced, null);
});

test('legacy ?lang= links keep their language once and drop the parameter', () => {
  const a = run('es/index.html', 'https://zoneatwork.com/es/?lang=es&utm=1', ['de']);
  assert.equal(a.replaced, null); assert.equal(a.history, '/es/?utm=1');
  const b = run('index.html', 'https://zoneatwork.com/?lang=en', ['de']);
  assert.equal(b.replaced, null); assert.equal(b.history, '/');
  const c = run('index.html', 'https://zoneatwork.com/?lang=ja#download', ['de']);
  assert.equal(c.replaced, 'https://zoneatwork.com/ja/#download');
});

test('languagechange follows the browser on root and auto-detected pages only', () => {
  const session = new Map();
  const root = run('index.html', 'https://zoneatwork.com/', ['en-US'], {session});
  assert.equal(root.replaced, null);
  root.fire(['ko-KR']);
  assert.equal(root.replaced, 'https://zoneatwork.com/ko/');
  const ko = run('ko/index.html', 'https://zoneatwork.com/ko/', ['ko-KR'], {session});
  ko.fire(['en-GB']);
  assert.equal(ko.replaced, 'https://zoneatwork.com/');
  const typed = run('it/index.html', 'https://zoneatwork.com/it/', ['ko-KR'], {session});
  assert.equal(typed.listeners.languagechange, undefined);
  const blocked = run('index.html', 'https://zoneatwork.com/', ['en'], {blocked: true});
  blocked.fire(['zh-TW']);
  assert.equal(blocked.replaced, 'https://zoneatwork.com/zh-Hant/');
});

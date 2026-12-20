import {catalogs, releasedLocales} from './catalogs.mjs';

export function resolveLocale(requested, available = releasedLocales) {
  const candidates = Array.isArray(requested) ? requested : [requested];
  for (const candidate of candidates) {
    if (typeof candidate !== 'string') continue;
    const tag = candidate.replaceAll('_', '-').toLowerCase();
    const exact = available.find(value => value.toLowerCase() === tag);
    if (exact) return exact;
    const parts = tag.split('-');
    if (parts[0] === 'sr' || parts[0] === 'sh') {
      const extension = parts.findIndex((part, index) => index > 0 && /^[a-z0-9]$/.test(part));
      const core = extension < 0 ? parts : parts.slice(0, extension);
      const script = core.slice(1).find(part => /^[a-z]{4}$/.test(part));
      const wanted = script === 'latn' || (!script && parts[0] === 'sh') ? 'sr-Latn'
        : script === 'cyrl' || !script ? 'sr-Cyrl' : null;
      if (available.includes(wanted)) return wanted;
      continue;
    }
    if (parts[0] === 'pa' || parts[0] === 'ur') {
      // Explicit script wins: Gurmukhi Punjabi only (not Shahmukhi pa-Arab/pa-PK); Urdu in Arabic/Nastaliq script only.
      const extension = parts.findIndex((part, index) => index > 0 && /^[a-z0-9]$/.test(part));
      const core = extension < 0 ? parts : parts.slice(0, extension);
      const script = core.slice(1).find(part => /^[a-z]{4}$/.test(part));
      const wanted = parts[0] === 'pa' ? (script === 'guru' || (!script && !core.includes('pk')) ? 'pa-guru' : null)
        : !script || script === 'arab' || script === 'aran' ? 'ur' : null;
      const match = available.find(value => value.toLowerCase() === wanted);
      if (match) return match;
      continue;
    }
    if (parts[0] === 'tl') {
      if (available.includes('fil')) return 'fil';
      continue;
    }
    if (parts[0] === 'zh') {
      const script = parts.find(part => part === 'hans' || part === 'hant');
      const wanted = script === 'hant' || (!script && parts.some(part => ['tw','hk','mo'].includes(part))) ? 'zh-hant'
        : script === 'hans' || tag === 'zh' || parts.some(part => ['cn','sg'].includes(part)) ? 'zh-hans' : null;
      const match = available.find(value => value.toLowerCase() === wanted);
      if (match) return match;
      continue;
    }
    const alias=({'pt':'pt-br','iw':'he','iw-il':'he','in':'id','in-id':'id','no':'nb','no-no':'nb'})[tag];
    if(alias){const match=available.find(value=>value.toLowerCase()===alias);if(match)return match;}
    const language = tag.split('-')[0];
    if(tag.startsWith('pt-pt-')){const match=available.find(value=>value.toLowerCase()==='pt-pt');if(match)return match;}
    if(language==='no'){const match=available.find(value=>value==='nb');if(match)return match;}
    const base = available.find(value => value.toLowerCase() === language);
    if (base) return base;
  }
  return 'en';
}

export function createTranslator(requested, resources = catalogs) {
  const locale = resolveLocale(requested, Object.keys(resources));
  const english = resources.en || {};
  const pluralRules = new Intl.PluralRules(locale);
  return (key, values = {}) => {
    const fallback = english[key];
    const translated = resources[locale]?.[key];
    let message = translated ?? fallback;
    if (typeof message === 'object' && message !== null) {
      const category = pluralRules.select(Number(values.count));
      message = message[category] ?? message.other;
    }
    if (typeof message !== 'string') throw new Error(`Unknown translation key: ${key}`);
    if(!message.includes('{'))return message;
    return message.replace(/\{([a-zA-Z][a-zA-Z0-9_]*)\}/g, (_, name) => {
      if (!Object.hasOwn(values, name)) throw new Error(`Missing translation value: ${name}`);
      return String(values[name]);
    });
  };
}

export const locale = resolveLocale(typeof document === 'undefined' ? 'en' : document.documentElement.lang);
export const t = createTranslator(locale);
const numberFormatter = new Intl.NumberFormat(locale, {maximumFractionDigits: 0});
export const formatInteger = value => numberFormatter.format(value);

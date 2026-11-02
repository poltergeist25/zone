// Inlined before page content by build.py; no request, cookie or translation service.
(() => {
  const supported = __ZONE_RELEASED_LOCALES__;
  const key = 'zone.website.language';
  const url = new URL(window.location.href);
  const pageLanguage = document.documentElement.lang;
  const selected = url.searchParams.get('lang');
  const read = () => { try { return localStorage.getItem(key); } catch { return null; } };
  const save = value => { try { localStorage.setItem(key, value); } catch { /* Private storage may be unavailable. */ } };

  // Picker links carry their choice even when opened in another tab or when
  // storage is blocked. Direct locale links otherwise keep their own language.
  if (supported.includes(selected) && selected === pageLanguage) {
    save(selected);
    url.searchParams.delete('lang');
    try { history.replaceState(null, '', url.pathname + url.search + url.hash); } catch { /* Keep the usable URL. */ }
    return;
  }
  if (url.pathname !== '/' && url.pathname !== '/index.html') return;

  const match = candidate => {
    if (typeof candidate !== 'string') return null;
    const tag = candidate.replaceAll('_', '-').toLowerCase();
    const exact = supported.find(value => value.toLowerCase() === tag);
    if (exact) return exact;
    const parts = tag.split('-');
    if (parts[0] === 'sr' || parts[0] === 'sh') {
      // An explicit Serbian script wins over region and Unicode extensions.
      const extension = parts.findIndex((part, index) => index > 0 && /^[a-z0-9]$/.test(part));
      const core = extension < 0 ? parts : parts.slice(0, extension);
      const script = core.slice(1).find(part => /^[a-z]{4}$/.test(part));
      const wanted = script === 'latn' || (!script && parts[0] === 'sh') ? 'sr-Latn'
        : script === 'cyrl' || !script ? 'sr-Cyrl' : null;
      return supported.includes(wanted) ? wanted : null;
    }
    if (parts[0] === 'tl') return supported.includes('fil') ? 'fil' : null;
    if (parts[0] === 'zh') {
      const script = parts.find(part => part === 'hans' || part === 'hant');
      const wanted = script === 'hant' || (!script && parts.some(part => ['tw','hk','mo'].includes(part))) ? 'zh-Hant'
        : script === 'hans' || tag === 'zh' || parts.some(part => ['cn','sg'].includes(part)) ? 'zh-Hans' : null;
      return supported.includes(wanted) ? wanted : null;
    }
    const alias = ({pt: 'pt-BR', iw: 'he', in: 'id', no: 'nb', 'no-no': 'nb'})[tag];
    if (alias && supported.includes(alias)) return alias;
    const base = tag.split('-')[0];
    if (tag.startsWith('pt-pt-') && supported.includes('pt-PT')) return 'pt-PT';
    if (base === 'no' && supported.includes('nb')) return 'nb';
    if (base === 'pt' && supported.includes('pt-BR')) return 'pt-BR';
    if (base === 'iw' && supported.includes('he')) return 'he';
    if (base === 'in' && supported.includes('id')) return 'id';
    return supported.includes(base) ? base : null;
  };
  const saved = read();
  const preferences = navigator.languages?.length ? navigator.languages : [navigator.language];
  const chosen = supported.includes(selected) ? selected
    : supported.includes(saved) ? saved : preferences.map(match).find(Boolean) || 'en';
  if (supported.includes(selected)) save(selected);
  if (chosen === 'en') return;
  url.pathname = '/' + chosen + '/';
  // Preserve campaign parameters, anchors and an explicit choice if storage fails.
  window.location.replace(url.href);
})();

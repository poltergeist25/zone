// Inlined before page content by build_c1_live.py; no request, cookie or translation service.
// Browser language only (no picker, no saved choice): a root visit follows navigator.languages,
// explicit locale URLs keep their language, and an auto-detected page follows a languagechange.
(() => {
  const supported = __ZONE_RELEASED_LOCALES__;
  const autoKey = 'zone.website.auto';
  const url = new URL(window.location.href);
  const pageLanguage = document.documentElement.lang;
  const selected = url.searchParams.get('lang');
  const isRoot = url.pathname === '/' || url.pathname === '/index.html';
  const readAuto = () => { try { return sessionStorage.getItem(autoKey); } catch { return null; } };
  const markAuto = value => { try { sessionStorage.setItem(autoKey, value); } catch { /* Storage may be unavailable. */ } };
  const route = tag => tag === 'en' ? '/' : '/' + tag + '/';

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
    if (parts[0] === 'pa' || parts[0] === 'ur') {
      // Explicit script wins: Gurmukhi Punjabi only (not Shahmukhi pa-Arab/pa-PK); Urdu in Arabic/Nastaliq script only.
      const extension = parts.findIndex((part, index) => index > 0 && /^[a-z0-9]$/.test(part));
      const core = extension < 0 ? parts : parts.slice(0, extension);
      const script = core.slice(1).find(part => /^[a-z]{4}$/.test(part));
      const wanted = parts[0] === 'pa' ? (script === 'guru' || (!script && !core.includes('pk')) ? 'pa-Guru' : null)
        : !script || script === 'arab' || script === 'aran' ? 'ur' : null;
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
  const browserChoice = () => {
    const preferences = navigator.languages?.length ? navigator.languages : [navigator.language];
    return preferences.map(match).find(Boolean) || 'en';
  };
  const go = tag => {
    const next = new URL(window.location.href);
    next.pathname = route(tag);
    next.searchParams.delete('lang');
    markAuto(tag);
    // Preserve campaign parameters and anchors.
    window.location.replace(next.href);
  };

  // Older shared links may still carry ?lang=; they keep that language once, then the parameter is removed.
  if (supported.includes(selected)) {
    if (selected !== pageLanguage) { go(selected); return; }
    url.searchParams.delete('lang');
    try { history.replaceState(null, '', url.pathname + url.search + url.hash); } catch { /* Keep the usable URL. */ }
    return;
  }
  const followsBrowser = isRoot || readAuto() === pageLanguage;
  if (isRoot) {
    const chosen = browserChoice();
    if (chosen !== 'en') { go(chosen); return; }
    markAuto('en');
  }
  if (followsBrowser) {
    window.addEventListener('languagechange', () => {
      const chosen = browserChoice();
      if (chosen !== document.documentElement.lang) go(chosen);
    });
  }
})();

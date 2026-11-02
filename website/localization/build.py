#!/usr/bin/env python3
"""Render reviewed Zone locales at build time; runtime strings stay same-origin."""
from __future__ import annotations
import argparse
import html
import json
from pathlib import Path
import re
from urllib.parse import urlsplit

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
SOURCE = HERE.parent / 'site'
TOKEN = re.compile(r'\[\[zone:([a-zA-Z0-9_.-]+)\]\]')
PLACEHOLDER = re.compile(r'\{([a-zA-Z][a-zA-Z0-9_]*)\}')
TAG = re.compile(r'^[a-z]{2,3}(?:-[A-Z][a-z]{3})?(?:-[A-Z]{2})?$')
BASE_URL = 'https://zoneatwork.com'
DOWNLOAD_UPDATES = {
    '/beta/1.0-b83/Zone-1.0-beta.1-b83-macOS-arm64.dmg':'/beta/1.0-b88/Zone-1.0-beta.6-b88-macOS-arm64.dmg',
    '/beta/1.0-b83/Zone-1.0-beta.1-b83-macOS-arm64.zip':'/beta/1.0-b88/Zone-1.0-beta.6-b88-macOS-arm64.zip',
    '/beta/1.0-b83/Zone-Beta-PRIVACY.md':'/beta/1.0-b88/Zone-Beta-PRIVACY.md',
    '/beta/1.0-b83/Zone-Beta-README.txt':'/beta/1.0-b88/Zone-Beta-README.txt',
    '/beta/1.0-b83/SHA256SUMS-beta1.txt':'/beta/1.0-b88/SHA256SUMS-beta6.txt',
    '/beta/windows-1.0.0-beta.1/Zone-1.0.0-beta.1-Windows-x64-Setup.exe':'/beta/windows-1.0.0-beta.6/Zone-1.0.0-beta.6-Windows-x64-Setup.exe',
    '/beta/windows-1.0.0-beta.1/Zone-1.0.0-beta.1-Dependency-Sources.zip':'/beta/windows-1.0.0-beta.6/Zone-1.0.0-beta.6-Dependency-Sources.zip',
    '/beta/windows-1.0.0-beta.1/Zone-Windows-Beta-README.txt':'/beta/windows-1.0.0-beta.6/Zone-Windows-Beta-README.txt',
    '/beta/windows-1.0.0-beta.1/SHA256SUMS-Windows-beta1.txt':'/beta/windows-1.0.0-beta.6/SHA256SUMS-Windows-beta6.txt',
}
def release_downloads(document):
    # Keep the original extraction baseline intact; release paths are identical
    # in every language and never supplied by a translation.
    for old,new in DOWNLOAD_UPDATES.items(): document=document.replace(old,new)
    return document.replace('Zone%20beta%201%20feedback','Zone%20beta%206%20feedback')
def language_metadata():
    # Shared cross-platform language registry at the repository root.
    path = REPO/'localization/LANGUAGES.json'
    return {item['tag']:item for item in load(path)['languages']}

FILM_CAPTIONS = {
    'en':'Even when work pulls you in.', 'es':'Aun cuando el trabajo te absorbe.',
    'fr':'Même quand le travail vous absorbe.', 'de':'Auch wenn dich die Arbeit ganz einnimmt.',
    'pt-BR':'Mesmo quando o trabalho prende sua atenção.', 'ja':'仕事に夢中になっても。',
    'ko':'일에 푹 빠져 있어도.', 'zh-Hans':'即使工作让你全神贯注。',
    'ar':'حتى عندما يستحوذ العمل على انتباهك.', 'he':'גם כשהעבודה סוחפת אותך.'
}

UI_ENGLISH = {
    'language_label':'Language',
    'system_default':'System default',
    'media_language_note':'The recorded videos are in English, with translated captions.',
    'english_video_label':'English video',
    'captions_label':'Captions'
}

HOST_LANGUAGE_CSS = '''
.language-picker{position:relative;display:inline-block;text-align:start;font-size:14px;line-height:1.5}
.language-picker summary{display:flex;align-items:center;gap:.5rem;min-height:44px;cursor:pointer;list-style:none}
.language-picker summary::-webkit-details-marker{display:none}
.language-picker nav{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:4px;padding:12px;margin-block:8px;border:1px solid #526959;border-radius:8px;max-width:100%;max-block-size:60svh;overflow-y:auto;overscroll-behavior:contain;background:#f6f4eb;color:#203f32}
.language-picker nav a{display:flex;align-items:center;min-height:44px;padding:8px 12px;overflow-wrap:anywhere;color:inherit}
.language-picker nav a[aria-current]{font-weight:700;background:#e1ecd9;border-radius:4px}
[dir=rtl] body{text-align:start}[dir=rtl] .links{justify-content:start}
'''

def ui_messages(locale):
    if locale == 'en': return UI_ENGLISH
    extras = REPO/f'localization/translations/{locale}-extras.json'
    result = load(extras)['web_ui']
    if set(result) != set(UI_ENGLISH) or not all(isinstance(v,str) and v.strip() for v in result.values()):
        raise ValueError('Incomplete language-control messages: '+locale)
    return result

def language_links(locale, released, page='index.html', host=False):
    if len(released) < 2: return ''
    metadata = language_metadata()
    label = html.escape(ui_messages(locale)['language_label'], quote=True)
    links=[]
    for tag in released:
        prefix='' if tag=='en' else '/'+tag
        route=prefix+'/' if host or page=='index.html' else prefix+'/'+page
        if not host: route += '?lang='+tag
        current=' aria-current="page"' if tag==locale else ''
        links.append(f'<a href="{route}" lang="{tag}" hreflang="{tag}"{current}><bdi>{html.escape(metadata[tag]["name"])}</bdi></a>')
    name=html.escape(metadata[locale]['name'])
    return f'<details class="language-picker"><summary aria-label="{label}"><bdi>{name}</bdi><svg viewBox="0 0 16 16" width="14" height="14" aria-hidden="true"><path d="m4 6 4 4 4-4" fill="none" stroke="currentColor" stroke-width="1.5"/></svg></summary><nav aria-label="{label}">{"".join(links)}</nav></details>'

def load(path):
    return json.loads(Path(path).read_text(encoding='utf-8'))

def reviewed_resources():
    released = load(HERE/'locales.json')['released']
    if not isinstance(released, list) or 'en' not in released or len(released) != len(set(released)) or any(not isinstance(x, str) or not TAG.fullmatch(x) for x in released):
        raise ValueError('Invalid released locales')
    english = load(HERE/'en.json')
    resources = {tag:load(HERE/f'{tag}.json') for tag in released}
    for messages in resources.values():
        validate(messages, english)
    return released, english, resources

def validate(catalog, english):
    if set(catalog) != set(english):
        missing = sorted(set(english) - set(catalog))
        extra = sorted(set(catalog) - set(english))
        raise ValueError(f'Catalog keys differ: missing={missing}; extra={extra}')
    for key, original in english.items():
        value = catalog[key]
        if type(value) is not type(original):
            raise ValueError(f'{key}: inconsistent message type')
        values = value.values() if isinstance(value, dict) else [value]
        bases = original.values() if isinstance(original, dict) else [original]
        expected = set().union(*(set(PLACEHOLDER.findall(x)) for x in bases))
        if isinstance(value, dict) and 'other' not in value:
            raise ValueError(f'{key}: plural message requires other')
        for text in values:
            if not isinstance(text, str) or not text.strip():
                raise ValueError(f'{key}: empty or non-string translation')
            if set(PLACEHOLDER.findall(text)) != expected:
                raise ValueError(f'{key}: named placeholders differ')

def render(template, messages, slots):
    def replace(match):
        key = match.group(1)
        if key not in messages or key not in slots:
            raise ValueError(f'Unknown template key: {key}')
        value = messages[key]
        if not isinstance(value, str):
            raise ValueError(f'HTML message must be a string: {key}')
        slot = slots[key]
        # Exact default bytes retain apostrophes, entities and editorial spacing.
        if value == slot['english']:
            return slot['raw']
        if slot['kind'] == 'json':
            return json.dumps(value, ensure_ascii=False)[1:-1].replace('<', '\\u003c').replace('>', '\\u003e').replace('&', '\\u0026')
        return html.escape(value, quote=slot['kind'] == 'attribute')
    return TOKEN.sub(replace, template)

def localize_routes(document, locale, page, released):
    """Keep media/shared assets absolute while local page links stay in locale."""
    if locale == 'en' and released == ['en']:
        return document
    prefix = '' if locale == 'en' else '/' + locale
    direction = 'rtl' if locale in ('ar','he') else 'ltr'
    document = re.sub(r'<html lang="en">', f'<html lang="{locale}" dir="{direction}">', document, count=1)
    def route(match):
        attr, quote, value = match.groups()
        parsed = urlsplit(value)
        if parsed.scheme or parsed.netloc or value.startswith(('#', 'mailto:', 'data:')):
            return match.group(0)
        path = value.split('?', 1)[0].split('#', 1)[0]
        if attr == 'href' and path == '/':
            value = prefix + value
        elif path.startswith('../'):
            value = '/' + value[3:]
        elif path.endswith('.html'):
            value = prefix + '/' + value.lstrip('/')
        elif path and not path.startswith('/'):
            value = '/' + value
        return f'{attr}={quote}{value}{quote}'
    document = re.sub(r'\b(href|src|poster)=("|\')([^"\']*)\2', route, document)
    # Keep install help in the page's language; immutable binary URLs never move.
    if locale != 'en':
        document = re.sub(r'https://downloads\.zoneatwork\.com/(#(?:install|windows))', 'https://downloads.zoneatwork.com/'+locale+r'/\1', document)
    route_name = '/' if page == 'index.html' else '/' + page
    canonical = BASE_URL + prefix + route_name
    if '<link rel="canonical"' in document:
        document = re.sub(r'(<link rel="canonical" href=")[^"]+("\s*/?>)', lambda m:m[1]+canonical+m[2], document)
    else:
        document = document.replace('</head>', f'  <link rel="canonical" href="{canonical}">\n</head>')
    document = re.sub(r'(<meta property="og:url" content=")[^"]+("\s*/?>)', lambda m:m[1]+canonical+m[2], document)
    links = '\n'.join(f'  <link rel="alternate" hreflang="{tag}" href="{BASE_URL}{"" if tag == "en" else "/"+tag}{route_name}">' for tag in released)
    links += f'\n  <link rel="alternate" hreflang="x-default" href="{BASE_URL}{route_name}">'
    document = document.replace('</head>', links + '\n</head>')
    if len(released)>1:
        picker=language_links(locale,released,page)
        marker='<div class="footer-details">'
        if marker in document: document=document.replace(marker,marker+picker,1)
        elif '</footer>' in document: document=document.replace('</footer>',picker+'</footer>',1)
        else: document=document.replace('</body>',picker+'</body>',1)
    return document

def build(output=SOURCE):
    released, english, reviewed = reviewed_resources()
    slots = load(HERE/'slots.json')
    resources = {}
    output = Path(output)
    # Validate picker/caption labels before writing any locale pages.
    for locale in released: ui_messages(locale)
    for locale in released:
        messages = reviewed[locale]
        resources[locale] = {key:value for key,value in messages.items() if key.startswith(('demo.', 'playback.', 'viewer.'))}
        resources[locale].update({'ui.'+key:value for key,value in ui_messages(locale).items()})
        for template in sorted((HERE/'templates').glob('*.html')):
            page = template.name
            rendered = localize_routes(render(template.read_text(), messages, slots), locale, page, released)
            rendered = release_downloads(rendered)
            routing = (HERE/'language-routing.js').read_text().replace('__ZONE_RELEASED_LOCALES__', json.dumps(released))
            # Inline before CSS/body: a root visit chooses the language before
            # rendering, while locale URLs remain directly shareable/indexable.
            rendered = re.sub(r'<meta charset="UTF-8"\s*/?>', lambda m: m[0]+'\n<script data-zone-language-routing>\n'+routing+'</script>', rendered, count=1, flags=re.I)
            rendered = re.sub(r'((?:src|href)="/(?:styles\.css|app\.js|demo/demo\.(?:css|js)))(?:\?[^"#]*)?("|#)',r'\1?v=20261101-languages40\2',rendered)
            rendered = rendered.replace('/demo/demo.css?v=20261101-languages40"', '/demo/demo.css?v=20261101-languages40-fit1"')
            if page=='index.html' and locale!='en':
                metadata=language_metadata()[locale]
                for video_id,caption_name in [('zone-dashboard-demo','dashboard'),('stand-tall-film','film')]:
                    track=f'<track kind="captions" src="/captions/{locale}/{caption_name}.vtt" srclang="{locale}" label="{html.escape(metadata["name"],quote=True)}" default>'
                    rendered=re.sub(r'(<video\b[^>]*id="'+video_id+r'"[^>]*>)(.*?)</video>',lambda m:m[1]+m[2]+track+'</video>',rendered,flags=re.S)
                note=html.escape(ui_messages(locale)['media_language_note'])
                rendered=rendered.replace('<p class="video-status"',f'<p class="media-language-note">{note}</p><p class="video-status"',1)
            dest = output/page if locale == 'en' else output/locale/page
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_text(rendered, encoding='utf-8')
        if locale!='en':
            captions=output/'captions'/locale
            captions.mkdir(parents=True,exist_ok=True)
            # Descriptive captions translate the recorded visual sequence, not
            # an invented speech transcript or inferred live score.
            for name,key in [('dashboard','index.aria_label.029'),('film','index.h1.017')]:
                text=messages[key].replace('-->','→')
                if name=='dashboard': text=messages['index.h2.033']+' · '+messages['index.span.040']
                if name=='film':
                    caption = FILM_CAPTIONS.get(locale)
                    if caption is None:
                        caption = load(REPO/f'localization/translations/{locale}-extras.json')['film_caption']
                    text=caption+' '+text
                (captions/(name+'.vtt')).write_text('WEBVTT\n\n00:00:00.000 --> 00:01:00.000\n'+html.escape(text)+'\n',encoding='utf-8')
    target = output/'i18n/catalogs.mjs'
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text('// Generated by localization/build.py. Edit localization/*.json.\nexport const releasedLocales = '+json.dumps(released)+';\nexport const catalogs = '+json.dumps(resources, ensure_ascii=False, indent=2)+';\n', encoding='utf-8')
    urls=[BASE_URL+('' if tag=='en' else '/'+tag)+'/' for tag in released]
    sitemap='<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'+''.join('  <url><loc>'+html.escape(url)+'</loc></url>\n' for url in urls)+'</urlset>\n'
    (output/'sitemap.xml').write_text(sitemap,encoding='utf-8')
    return {'locales':released, 'messages':len(english), 'pages':len(list((HERE/'templates').glob('*.html')))}

def build_host(output):
    """Generate the existing Worker's English export plus approved locale pages."""
    output = Path(output)
    output.mkdir(parents=True, exist_ok=True)
    released, english, reviewed = reviewed_resources()
    slots = load(HERE/'slots.json')
    pages = {}
    for locale in released:
        messages = reviewed[locale]
        document = render((HERE/'host-templates/beta.html').read_text(), messages, slots)
        document = release_downloads(document)
        direction='rtl' if locale in ('ar','he') else 'ltr'
        if len(released)>1:
            document = document.replace('<html lang="en">', f'<html lang="{locale}" dir="{direction}">', 1)
            document = document.replace('</footer>',language_links(locale,released,host=True)+'</footer>',1)
            document = document.replace('</style>',HOST_LANGUAGE_CSS+'</style>',1)
        pages[locale] = document
    (output/'beta.html').write_text(pages['en'], encoding='utf-8')
    # Keep the established default export and publish only explicitly approved maps.
    module = 'export const localizedBetaPages = '+json.dumps(pages, ensure_ascii=False)+';\nexport default localizedBetaPages.en;\n'
    (output/'beta-page.mjs').write_text(module, encoding='utf-8')
    return {'host_locales':list(pages)}

if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, default=SOURCE)
    parser.add_argument('--host-output', type=Path, help='Also regenerate download-host beta.html and beta-page.mjs here')
    args = parser.parse_args()
    print(json.dumps(build(args.output)))
    if args.host_output:
        print(json.dumps(build_host(args.host_output)))

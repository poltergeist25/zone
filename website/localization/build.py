#!/usr/bin/env python3
"""Render reviewed Zone locales at build time; runtime strings stay same-origin."""
from __future__ import annotations
import argparse, hashlib, shutil, tempfile
import html
import json
from pathlib import Path
import re
from urllib.parse import urlsplit

HERE = Path(__file__).resolve().parent
SOURCE = HERE.parent / 'site'
TOKEN = re.compile(r'\[\[zone:([a-zA-Z0-9_.-]+)\]\]')
PLACEHOLDER = re.compile(r'\{([a-zA-Z][a-zA-Z0-9_]*)\}')
TAG = re.compile(r'^[a-z]{2,3}(?:-[A-Z][a-z]{3})?(?:-[A-Z]{2})?$')
BASE_URL = 'https://zoneatwork.com'
def language_metadata():
    path = HERE.parents[1]/'localization/LANGUAGES.json'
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

def ui_messages(locale):
    if locale == 'en': return UI_ENGLISH
    extras = HERE.parents[1]/f'localization/translations/{locale}-extras.json'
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

# A locale may carry its Mateo closing invitation separately (used by the C1 homepage emitter instead of splitting).
OPTIONAL_KEYS = {'index.p.mateo_closing'}

def validate(catalog, english):
    if set(catalog) - OPTIONAL_KEYS != set(english):
        missing = sorted(set(english) - set(catalog))
        extra = sorted(set(catalog) - set(english) - OPTIONAL_KEYS)
        raise ValueError(f'Catalog keys differ: missing={missing}; extra={extra}')
    for key in OPTIONAL_KEYS & set(catalog):
        if not isinstance(catalog[key], str) or not catalog[key].strip() or PLACEHOLDER.search(catalog[key]):
            raise ValueError(f'{key}: invalid optional message')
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
    direction = language_metadata()[locale]['direction']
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

def fragments(output):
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
        for template in [HERE/'templates/index.html', HERE/'templates/404.html']:
            page = template.name
            rendered = localize_routes(render(template.read_text(), messages, slots), locale, page, released)

            routing = ''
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
        if locale in released:
            captions=output/'captions'/locale
            captions.mkdir(parents=True,exist_ok=True)
            # Descriptive captions translate the recorded visual sequence, not
            # an invented speech transcript or inferred live score.
            for name,key in [('dashboard','index.aria_label.029'),('film','index.h1.017')]:
                if locale == 'en' and name == 'dashboard':
                    continue
                text=messages[key].replace('-->','→')
                if name=='dashboard': text=messages['index.h2.033']+' · '+messages['index.span.040']
                if name=='film':
                    caption = FILM_CAPTIONS.get(locale)
                    if caption is None:
                        caption = load(HERE.parents[1]/f'localization/translations/{locale}-extras.json')['film_caption']
                    text=caption+' '+text
                (captions/(name+'.vtt')).write_text('WEBVTT\n\n00:00:00.000 --> 00:01:00.000\n'+html.escape(text)+'\n',encoding='utf-8')
    target = output/'i18n/catalogs.mjs'
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text('// Generated by localization/build.py. Edit localization/*.json.\nexport const releasedLocales = '+json.dumps(released)+';\nexport const catalogs = '+json.dumps(resources, ensure_ascii=False, indent=2)+';\n', encoding='utf-8')
    urls=[BASE_URL+('' if tag=='en' else '/'+tag)+'/' for tag in released]
    sitemap='<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'+''.join('  <url><loc>'+html.escape(url)+'</loc></url>\n' for url in urls)+'</urlset>\n'
    (output/'sitemap.xml').write_text(sitemap,encoding='utf-8')
    return {'locales':released, 'messages':len(english), 'pages':2}


C1_KEYS = ['title', 'h1', 'skip', 'dl_mac', 'dl_win', 'github', 'open_source', 'pause_demo', 'free_beta', 'free_note', 'lede', 'annot',
           'learn_h2', 'learn_p1', 'learn_p2', 'privacy', 'privacy_local', 'nav_learn', 'nav_download', 'video_label',
           'g_alt', 'g_morning', 'g_midday', 'g_evening', 'move_h', 'move_p', 'pat_h', 'pat_p', 'g_move', 'g_move_alt',
           'learn_demo', 'try']
def split_story(tag, story):
    """Split the translated story into body + closing invitation (own paragraph) without rewriting either."""
    if tag == 'th':
        body, separator, closing = story.rpartition(' มานั่ง')
        assert separator, tag
        return body, 'มานั่ง' + closing
    if tag in ('ja', 'zh-Hans', 'zh-Hant'):
        body, separator, closing = story[:-1].rpartition('。')
        assert separator and story.endswith('。'), tag
        return body + '。', closing + '。'
    # Last sentence end followed by a space: Latin/Cyrillic/Greek/Arabic '.', Indic danda '।', Urdu full stop '۔'.
    at, mark = max((story.rfind(m + ' '), m) for m in ('.', '।', '۔'))
    assert at > 0, tag
    return story[:at] + mark, story[at + 2:]


def one(pattern, text, what, flags=re.S):
    found = re.findall(pattern, text, flags)
    if len(found) != 1:
        raise SystemExit(f'{what}: expected 1 match, found {len(found)}')
    return found[0]


def routing_script(released):
    return (HERE / 'language-routing.js').read_text(encoding='utf-8').replace('__ZONE_RELEASED_LOCALES__', json.dumps(released))


def head_meta(page, title):
    meta = one(r'(  <meta name="description".*?)\n  <link rel="stylesheet"', page, 'head meta')
    meta = re.sub(r'<meta name="theme-color" content="[^"]*">', '<meta name="theme-color" content="#1f1029">', meta)
    meta = re.sub(r'<title>[^<]*</title>', '<title>' + html.escape(title, quote=False) + '</title>', meta)
    return meta


def render_home(template, values, raw):
    def repl(m):
        if m.group(1):
            return raw[m.group(1)]
        return html.escape(values[m.group(2)], quote=True)
    return re.sub(r'\{\{\{(\w+)\}\}\}|\{\{(\w+)\}\}', repl, template)


def version(data: bytes):
    return hashlib.sha256(data).hexdigest()[:12]



def build(output=SOURCE):
    released, _, _ = reviewed_resources()
    languages = list(language_metadata().values())
    if [item['tag'] for item in languages] != released:
        raise ValueError('Locale registry mismatch')
    with tempfile.TemporaryDirectory() as tmp:
        stats = fragments(Path(tmp))
        compose(Path(tmp), Path(output), languages)
        return stats


def compose(LIVE, SITE, languages):
    LOC = HERE
    DOWNLOADS = load(HERE / 'downloads.json')
    released = [entry['tag'] for entry in languages]
    demo_js = (SOURCE / 'demo/demo.js').read_bytes()
    shutil.copytree(LIVE / 'captions', SITE / 'captions', dirs_exist_ok=True)
    (SITE / 'i18n').mkdir(parents=True, exist_ok=True)
    shutil.copyfile(LIVE / 'i18n/catalogs.mjs', SITE / 'i18n/catalogs.mjs')
    stamps = {'v_shared': version((SOURCE / 'c1/shared.css').read_bytes()), 'v_css': version((SOURCE / 'c1/c1-selected.css').read_bytes()),
              'v_demo_css': version((SOURCE / 'demo/demo.css').read_bytes()), 'v_live_css': version((SOURCE / 'c1/c1-live.css').read_bytes()),
              'v_demo_js': version(demo_js), 'v_live_js': version((SOURCE / 'c1/c1-live.js').read_bytes())}
    template = (HERE / 'home.html').read_text(encoding='utf-8')
    routing = routing_script(released)
    hreflang = '\n'.join(f'<link rel="alternate" hreflang="{t}" href="{BASE_URL}{"/" if t == "en" else "/" + t + "/"}">' for t in released)
    hreflang += f'\n<link rel="alternate" hreflang="x-default" href="{BASE_URL}/">'
    for lang in languages:
        tag = lang['tag']
        prefix = '' if tag == 'en' else tag + '/'
        live_page = (LIVE / prefix / 'index.html').read_text(encoding='utf-8')
        catalog = load(LOC / f'{tag}.json')
        values = {key: catalog['c1.' + key] for key in C1_KEYS}
        values.update(lang=tag, dir=lang['direction'])
        for name, key in {
            'mateo_h1': 'index.h2.052', 'mateo_h2': 'index.h2.053',
            'mateo_p1': 'index.p.054', 'mateo_p2': 'index.p.055',
            'mateo_film_label': 'index.aria_label.057',
            'mateo_video_fallback': 'index.video.058', 'mateo_play': 'index.aria_label.060',
        }.items():
            values[name] = catalog[key]
        # Keep the final invitation in its own paragraph without duplicating
        # or rewriting the existing translated story text.
        story = values['mateo_p2']
        if 'index.p.mateo_closing' in catalog:
            values['mateo_p3'] = catalog['index.p.mateo_closing']
        else:
            values['mateo_p2'], values['mateo_p3'] = split_story(tag, story)
        tracks = re.findall(r'<track [^>]*>', live_page)
        raw = dict(stamps)
        raw.update(
            routing=routing, hreflang=hreflang, head_meta=head_meta(live_page, values['title']),
            mac_url=html.escape(DOWNLOADS['mac'], quote=True), win_url=html.escape(DOWNLOADS['windows'], quote=True),
            caption_track=next((t for t in tracks if '/dashboard.vtt' in t), ''),
            camera_demo='        ' + one(r'(<section class="camera-demo".*?</section>\s*<p id="demo-notice"[^>]*></p>)', live_page, tag + ' demo'),
            play_label=one(r'<button class="film-toggle" type="button" aria-controls="zone-dashboard-demo" aria-label="([^"]*)"', live_page, tag + ' play'),
            install_help=one(r'(<a href="https://downloads\.zoneatwork\.com/(?:[\w-]+/)?#install">[^<]*</a>)', live_page, tag + ' install help'),
        )
        page = render_home(template, values, raw)
        (SITE / prefix).mkdir(parents=True, exist_ok=True)
        (SITE / prefix / 'index.html').write_text(page, encoding='utf-8')
        # 404: accepted page, minus the footer language picker; routing switches to browser-language only.
        notfound = (LIVE / prefix / '404.html').read_text(encoding='utf-8')
        notfound, n1 = re.subn(r'<script data-zone-language-routing>.*?</script>', lambda m: '<script data-zone-language-routing>\n' + routing + '</script>', notfound, count=1, flags=re.S)
        notfound, n2 = re.subn(r'<details class="language-picker">.*?</details>', '', notfound, count=1, flags=re.S)
        if n1 != 1 or n2 != 1:
            raise SystemExit(f'{tag} 404 transform failed')
        (SITE / prefix / '404.html').write_text(notfound, encoding='utf-8')
    urls = [BASE_URL + ('/' if t == 'en' else '/' + t + '/') for t in released]
    (SITE / 'sitemap.xml').write_text('<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
                                      + ''.join(f'  <url><loc>{u}</loc></url>\n' for u in urls) + '</urlset>\n', encoding='utf-8')


def build_host(output):
    released, _, _ = reviewed_resources()
    pages = load(HERE / 'download-help.json')
    if list(pages) != released:
        raise ValueError('Mismatched download guide locales')
    dest = Path(output)
    dest.mkdir(parents=True, exist_ok=True)
    (dest/'beta.html').write_text(pages['en'],encoding='utf-8')
    text='export const localizedBetaPages = '+json.dumps(pages,ensure_ascii=False)+';\nexport default localizedBetaPages.en;\n'
    (dest/'beta-page.mjs').write_text(text,encoding='utf-8')
    return {'host_locales':released}


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--output', type=Path, default=SOURCE)
    parser.add_argument('--host-output', type=Path)
    args = parser.parse_args()
    print(build(args.output))
    if args.host_output:
        print(build_host(args.host_output))

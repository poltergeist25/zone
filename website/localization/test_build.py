import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location('zone_localization_build', HERE/'build.py')
build = importlib.util.module_from_spec(spec)
spec.loader.exec_module(build)

class LocalizationBuildChecks(unittest.TestCase):
    def test_every_generated_file_matches_public_tree(self):
        with tempfile.TemporaryDirectory() as tmp:
            build.build(tmp)
            for path in Path(tmp).rglob('*'):
                if path.is_file():
                    self.assertEqual(path.read_bytes(), (build.SOURCE/path.relative_to(tmp)).read_bytes(), str(path))

    def test_missing_and_extra_keys_rejected(self):
        with self.assertRaises(ValueError):build.validate({}, {'a':'Text'})
        with self.assertRaises(ValueError):build.validate({'a':'Text','b':'Extra'}, {'a':'Text'})

    def test_interpolation_and_plural_contracts(self):
        build.validate({'greet':'Hola {name}'}, {'greet':'Hello {name}'})
        with self.assertRaises(ValueError):build.validate({'greet':'Hola {other}'}, {'greet':'Hello {name}'})
        build.validate({'minutes':{'one':'{count} minute','other':'{count} minutes'}}, {'minutes':{'one':'{count} minute','other':'{count} minutes'}})
        with self.assertRaises(ValueError):build.validate({'minutes':{'one':'{count} minute'}}, {'minutes':{'one':'{count} minute','other':'{count} minutes'}})

    def test_translations_cannot_insert_html_or_attributes(self):
        slots={'x':{'english':'Safe','raw':'Safe','kind':'text'}, 'a':{'english':'Safe','raw':'Safe','kind':'attribute'}}
        output=build.render('<p>[[zone:x]]</p><a title="[[zone:a]]">x</a>', {'x':'<script>alert(1)</script>','a':'" onclick="bad()'}, slots)
        self.assertNotIn('<script>',output)
        self.assertIn('&lt;script&gt;',output)
        self.assertIn('&quot; onclick=&quot;bad()',output)

    def test_structured_data_cannot_escape_script(self):
        out=build.render('"[[zone:x]]"', {'x':'</script><script>bad()</script>'}, {'x':{'english':'Safe','raw':'Safe','kind':'json'}})
        self.assertNotIn('</script>',out)
        self.assertEqual(json.loads(out),'</script><script>bad()</script>')

    def test_locale_routes_preserve_asset_and_download_destinations(self):
        page='<html lang="en"><head><link rel="canonical" href="https://zoneatwork.com/"></head><body><a href="/">Home</a><script type="module" src="demo/demo.js?v=1"></script><a href="getting-started.html#one">Help</a><video poster="../sprint-20261026/film.jpg"></video><a href="https://downloads.zoneatwork.com/#install">Install</a></body></html>'
        out=build.localize_routes(page,'es','index.html',['en','es'])
        self.assertIn('lang="es"',out)
        self.assertIn('href="/es/">Home',out)
        self.assertIn('src="/demo/demo.js?v=1"',out)
        self.assertIn('href="/es/getting-started.html#one"',out)
        self.assertIn('poster="/sprint-20261026/film.jpg"',out)
        self.assertIn('href="https://downloads.zoneatwork.com/es/#install"',out)
        self.assertIn('hreflang="es" href="https://zoneatwork.com/es/"',out)

    def test_nested_locale_page_and_404_home_are_local(self):
        out=build.localize_routes('<html lang="en"><head></head><body><a href="/">Home</a><link href="styles.css"><img src="assets/example.webp"></body></html>','es','404.html',['en','es'])
        self.assertIn('href="/es/">Home',out)
        self.assertIn('href="/styles.css"',out)
        self.assertIn('src="/assets/example.webp"',out)
        self.assertIn('rel="canonical" href="https://zoneatwork.com/es/404.html"',out)
        self.assertIn('hreflang="en" href="https://zoneatwork.com/404.html"',out)

    def test_invalid_locale_registry_rejected_before_either_build_writes(self):
        original=build.load
        for released in [['en','../es'],['en','es/'],['en','en'],['es']]:
            def fake_load(path):
                return {'released':released} if Path(path).name=='locales.json' else original(path)
            with tempfile.TemporaryDirectory() as tmp, patch.object(build,'load',side_effect=fake_load):
                with self.assertRaises(ValueError):build.build(tmp)
                with self.assertRaises(ValueError):build.build_host(tmp)
                self.assertEqual(list(Path(tmp).iterdir()),[])

    def test_build_has_exactly_the_released_locales_and_native_language_links(self):
        with tempfile.TemporaryDirectory() as tmp:
            result=build.build(tmp)
            self.assertEqual(result['locales'],['en','es','fr','de','pt-BR','ja','ko','zh-Hans','ar','he','it','zh-Hant','pl','id','tr','ru','nl','vi','hi','sv','uk','cs','th','ro','fi','da','nb','hu','el','pt-PT','bg','sk','hr','lt','sr-Latn','sr-Cyrl','sl','et','ms','lv','fil','bn','ur','ta','te','fa','mr','gu','kn','ml','pa-Guru'])
            output=Path(tmp)
            self.assertTrue((output/'es/index.html').exists())
            self.assertIn('hreflang="es"',(output/'index.html').read_text())
            self.assertNotIn('[[zone:',(output/'index.html').read_text())
            for tag in result['locales']:
                page=output/'index.html' if tag=='en' else output/tag/'index.html'
                document=page.read_text()
                self.assertIn('lang="'+tag+'"',document)
                self.assertIn('dir="'+('rtl' if tag in ('ar','he','ur','fa') else 'ltr')+'"',document)
                self.assertEqual(document.count('hreflang="es"'),1)
                self.assertIn('class="hero-source"',document)
                self.assertEqual(document.count('data-zone-language-routing'),1)
                self.assertLess(document.index('<meta charset='), document.index('data-zone-language-routing'))
                self.assertLess(document.index('data-zone-language-routing'), document.index('</head>'))
                self.assertEqual(document.count('href="https://github.com/poltergeist25/zone"'),2)
                self.assertIn(build.load(HERE/'downloads.json')['windows'],document)
                self.assertNotIn('__ZONE_RELEASED_LOCALES__',document)
                if tag!='en':self.assertTrue((output/'captions'/tag/'dashboard.vtt').is_file())
            self.assertEqual((output/'sitemap.xml').read_text().count('<url>'),51)

    def test_no_static_copy_is_outside_catalog(self):
        slots=build.load(HERE/'slots.json');english=build.load(HERE/'en.json')
        self.assertTrue(set(slots).issubset(english))
        self.assertGreaterEqual(len(slots),268)

    def test_download_host_provides_signed_windows_help(self):
        with tempfile.TemporaryDirectory() as tmp:
            result=build.build_host(tmp)
            self.assertEqual(result['host_locales'],['en','es','fr','de','pt-BR','ja','ko','zh-Hans','ar','he','it','zh-Hant','pl','id','tr','ru','nl','vi','hi','sv','uk','cs','th','ro','fi','da','nb','hu','el','pt-PT','bg','sk','hr','lt','sr-Latn','sr-Cyrl','sl','et','ms','lv','fil','bn','ur','ta','te','fa','mr','gu','kn','ml','pa-Guru'])
            output=Path(tmp)
            self.assertIn('class="language-picker"',(output/'beta.html').read_text())
            self.assertIn('localizedBetaPages',(output/'beta-page.mjs').read_text())
            self.assertNotIn('unsigned',(output/'beta.html').read_text())
            self.assertIn('signed the Windows installer and app',(output/'beta.html').read_text())

if __name__=='__main__':unittest.main()

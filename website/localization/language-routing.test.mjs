import {test} from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {runInNewContext} from 'node:vm';

const released = JSON.parse(readFileSync(new URL('./locales.json', import.meta.url))).released;
const script = readFileSync(new URL('./language-routing.js', import.meta.url), 'utf8')
  .replace('__ZONE_RELEASED_LOCALES__', JSON.stringify(released));
function visit({path='/', language='en', languages=['es-MX','en-US'], saved=null, blocked=false}={}) {
  const writes=[]; const redirects=[]; const cleaned=[];
  runInNewContext(script, {
    URL, document: {documentElement:{lang:language}}, navigator:{languages,language:languages[0]},
    window:{location:{href:'https://zoneatwork.com'+path,replace:url=>redirects.push(url)}},
    history:{replaceState:(_,__,url)=>cleaned.push(url)},
    localStorage:{getItem:()=>{if(blocked)throw Error('denied');return saved;},
      setItem:(key,value)=>{if(blocked)throw Error('denied');writes.push([key,value]);}},
  });
  return {writes,redirects,cleaned};
}
test('first root visit follows browser preference order and keeps parameters/anchor',()=>{
  assert.deepEqual(visit({path:'/?utm_source=test#demo'}).redirects,
    ['https://zoneatwork.com/es/?utm_source=test#demo']);
  assert.deepEqual(visit({languages:['xx','de-AT','fr']}).redirects,['https://zoneatwork.com/de/']);
  assert.deepEqual(visit({languages:['en-US','es']}).redirects,[]);
});
test('all released language families and aliases resolve without traditional-to-simplified confusion',()=>{
  const cases={'es-AR':'es','fr-CA':'fr','de-CH':'de','pt-PT':'pt-PT','pt':'pt-BR','pt-PT-u-nu-latn':'pt-PT','ja-JP':'ja','ko-KR':'ko',
    'zh-CN':'zh-Hans','zh-Hans-SG':'zh-Hans','ar-EG':'ar','iw-IL':'he','he-IL':'he',
    'zh-TW':'zh-Hant','zh-HK':'zh-Hant','zh-MO':'zh-Hant','zh-Hant-HK':'zh-Hant','zh-Hans-TW':'zh-Hans','zh-Hant-CN':'zh-Hant',
    'it-CH':'it','pl-PL':'pl','id-ID':'id','in-ID':'id','tr-TR':'tr','ru-RU':'ru','nl-BE':'nl','vi-VN':'vi','hi-IN':'hi','sv-FI':'sv',
    'uk-UA':'uk','cs-CZ':'cs','th-TH':'th','ro-MD':'ro','fi-FI':'fi','da-DK':'da','nb-NO':'nb','no':'nb','no-NO':'nb','hu-HU':'hu','el-CY':'el'};
  for(const [requested,expected] of Object.entries(cases))
    assert.deepEqual(visit({languages:[requested]}).redirects,['https://zoneatwork.com/'+expected+'/']);
  for(const languages of [['xx'],['nn-NO'],[]])
    assert.deepEqual(visit({languages}).redirects,[]);
});
test('saved manual choice overrides the browser including English',()=>{
  assert.deepEqual(visit({saved:'fr'}).redirects,['https://zoneatwork.com/fr/']);
  assert.deepEqual(visit({saved:'en'}).redirects,[]);
  assert.deepEqual(visit({saved:'bogus'}).redirects,['https://zoneatwork.com/es/']);
});
test('Serbian scripts and Filipino aliases resolve deliberately',()=>{
  const cases={'bg-BG':'bg','sk-SK':'sk','hr-HR':'hr','lt-LT':'lt','sl-SI':'sl','et-EE':'et','ms-MY':'ms','lv-LV':'lv','fil-PH':'fil','tl-PH':'fil','sr':'sr-Cyrl','sr-RS':'sr-Cyrl','sr-Latn-RS':'sr-Latn','sr-Cyrl-BA':'sr-Cyrl','sh-BA':'sr-Latn','sr-Latn-ME-u-nu-latn':'sr-Latn'};
  for(const [requested,expected] of Object.entries(cases))
    assert.deepEqual(visit({languages:[requested]}).redirects,['https://zoneatwork.com/'+expected+'/']);
  assert.deepEqual(visit({languages:['sr-Arab-RS','en']}).redirects,[]);
  assert.deepEqual(visit({languages:['sr-u-nu-latn']}).redirects,['https://zoneatwork.com/sr-Cyrl/']);
  assert.deepEqual(visit({path:'/sr-Latn/?lang=sr-Latn',language:'sr-Latn',blocked:true}),{writes:[],redirects:[],cleaned:['/sr-Latn/']});
});
test('picker arrival saves and cleans the URL without redirect loops',()=>{
  const result=visit({path:'/?lang=en&utm_source=test#privacy',saved:'es'});
  assert.deepEqual(result,{writes:[['zone.website.language','en']],redirects:[],cleaned:['/?utm_source=test#privacy']});
  assert.deepEqual(visit({path:'/fr/?lang=fr',language:'fr',saved:'es'}),
    {writes:[['zone.website.language','fr']],redirects:[],cleaned:['/fr/']});
});
test('explicit locale links and 404/deep paths stay in place',()=>{
  for(const path of ['/ar/','/fr/','/es/404','/missing','/getting-started'])
    assert.deepEqual(visit({path,saved:'de'}),{writes:[],redirects:[],cleaned:[]});
});
test('blocked storage keeps detection, manual English and translated picker destinations usable',()=>{
  assert.deepEqual(visit({blocked:true}).redirects,['https://zoneatwork.com/es/']);
  assert.deepEqual(visit({blocked:true,path:'/?lang=en'}).redirects,[]);
  assert.deepEqual(visit({blocked:true,path:'/fr/?lang=fr',language:'fr'}).redirects,[]);
});

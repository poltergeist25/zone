import {test} from 'node:test';
import assert from 'node:assert/strict';
import {createTranslator, resolveLocale, t} from '../site/i18n/runtime.mjs';
import {catalogs, releasedLocales} from '../site/i18n/catalogs.mjs';

test('dashboard viewer labels are complete in the shared catalog for every released language',()=>{
  for(const language of releasedLocales){
    const translate=createTranslator(language);
    for(const key of ['title','expand','close','zoom_in','fit']){
      const id='viewer.'+key;
      assert.equal(typeof catalogs[language][id],'string',`${language} ${id}`);
      assert.ok(catalogs[language][id].trim().length>0,`${language} ${id}`);
      assert.equal(translate(id),catalogs[language][id]);
    }
  }
});

test('unsupported browser languages fall back to released English',()=>{
  assert.equal(resolveLocale('xx-XX'),'en');
  assert.equal(resolveLocale(['de-DE','en-US']),'de');
  assert.equal(resolveLocale('es-MX',['en','es']),'es');
  assert.equal(resolveLocale('pt_BR',['en','pt-BR']),'pt-BR');
  assert.equal(resolveLocale('zh-CN'),'zh-Hans');
  assert.equal(resolveLocale('zh-TW'),'zh-Hant');
  assert.equal(resolveLocale('zh-Hant-CN'),'zh-Hant');
  assert.equal(resolveLocale('zh-Hans-TW'),'zh-Hans');
  assert.equal(resolveLocale(['zh-TW','ja'],['en','zh-Hans','ja']),'ja');
  assert.equal(resolveLocale('in-ID'),'id');
  assert.equal(resolveLocale('pt-PT'),'pt-PT');
  assert.equal(resolveLocale('pt-PT-u-nu-latn'),'pt-PT');
  assert.equal(resolveLocale('no-NO'),'nb');
  assert.equal(resolveLocale('nn-NO'),'en');
  assert.equal(resolveLocale('iw-IL'),'he');
});
test('English source and named placeholders are safe plain strings',()=>{
  const translate=createTranslator('es',{en:{greet:'Hello {name}'},es:{greet:'Hola {name}'}});
  assert.equal(translate('greet',{name:'<b>Arun</b>'}),'Hola <b>Arun</b>');
  assert.throws(()=>translate('greet'),/Missing translation value/);
  assert.throws(()=>translate('missing'),/Unknown translation key/);
});
test('Serbian script boundaries and legacy Filipino aliases are preserved',()=>{
  const available=['en','sr-Latn','sr-Cyrl','fil'];
  for(const [requested,expected] of [['sr','sr-Cyrl'],['sr-RS','sr-Cyrl'],['sr-Latn-BA','sr-Latn'],['sr-Cyrl-ME','sr-Cyrl'],['sr-Latn-RS-u-nu-latn','sr-Latn'],['sh-BA','sr-Latn'],['tl-PH','fil'],['fil-PH','fil']])
    assert.equal(resolveLocale(requested,available),expected);
  assert.equal(resolveLocale('sr-Arab-RS',available),'en');
  assert.equal(resolveLocale('sr-u-nu-latn',available),'sr-Cyrl');
  assert.equal(resolveLocale(['sr-Cyrl','sr-Latn'],['en','sr-Latn']),'sr-Latn');
});
test('Punjabi and Urdu script boundaries match the native negotiators',()=>{
  const available=['en','hi','bn','ur','fa','pa-Guru'];
  for(const [requested,expected] of [['pa','pa-Guru'],['pa-IN','pa-Guru'],['pa-Guru','pa-Guru'],['pa-Guru-IN','pa-Guru'],['pa_IN','pa-Guru'],
    ['pa-IN-u-nu-arab','pa-Guru'],['ur','ur'],['ur-PK','ur'],['ur-IN','ur'],['ur-Arab','ur'],['ur-Aran-PK','ur'],['bn-BD','bn'],['bn-IN','bn'],['fa-AF','fa']])
    assert.equal(resolveLocale(requested,available),expected,requested);
  for(const requested of ['pa-Arab','pa-PK','pa-Arab-PK','ur-Latn','ur-Latn-PK'])assert.equal(resolveLocale(requested,available),'en',requested);
  assert.equal(resolveLocale(['pa-PK','ur-Latn','hi-IN'],available),'hi');
});
test('new South Asian and Persian plural families follow CLDR numeric rules',()=>{
  // Numeric operands only: Number(1.0)===1, so visible-decimal distinctions (ur v=0) cannot be expressed here.
  const forms={one:'one {count}',other:'other {count}'};
  const cases={hindi:[[0,'one'],[0.5,'one'],[1,'one'],[1.5,'other'],[2,'other'],[21,'other']],
    english:[[0,'other'],[1,'one'],[1.5,'other'],[2,'other']],number1:[[0,'other'],[0.5,'other'],[1,'one'],[2,'other']],
    punjabi:[[0,'one'],[0.5,'other'],[1,'one'],[1.5,'other'],[2,'other']]};
  const families={bn:'hindi',fa:'hindi',gu:'hindi',kn:'hindi',ur:'english',ta:'number1',te:'number1',mr:'number1',ml:'number1','pa-Guru':'punjabi'};
  for(const [locale,family] of Object.entries(families)){
    const translate=createTranslator(locale,{en:{n:{other:'other {count}'}},[locale]:{n:forms}});
    for(const [count,category] of cases[family])assert.equal(translate('n',{count}),`${category} ${count}`,`${locale} ${count}`);
  }
});
test('missing translation falls back per key',()=>{
  assert.equal(createTranslator('es',{en:{hello:'Hello'},es:{}})('hello'),'Hello');
});
test('plural categories use locale grammar',()=>{
  const translate=createTranslator('en',{en:{minutes:{one:'{count} minute',other:'{count} minutes'}}});
  assert.equal(translate('minutes',{count:1}),'1 minute');
  assert.equal(translate('minutes',{count:2}),'2 minutes');
});
test('shipped dynamic catalog contains real guided demo recovery',()=>{
  assert.equal(t('demo.try_slouching_a_little'),'Try slouching a little.');
  assert.equal(t('demo.back_in_green_the_cue_is_gone'),'Back in green. The cue is gone.');
  assert.equal(t('playback.pause_demo'),'Pause demo');
});
test('all shipped dynamic catalogs contain translated guidance and safe plural rules',()=>{
  const languages=['es','fr','de','pt-BR','ja','ko','zh-Hans','ar','he','it','zh-Hant','pl','id','tr','ru','nl','vi','hi','sv','uk','cs','th','ro','fi','da','nb','hu','el','pt-PT','bg','sk','hr','lt','sr-Latn','sr-Cyrl','sl','et','ms','lv','fil','bn','ur','ta','te','fa','mr','gu','kn','ml','pa-Guru'];
  for(const language of languages){
    const translate=createTranslator(language);
    assert.notEqual(translate('demo.try_in_the_browser'),'Try in the browser',language);
    assert.notEqual(translate('demo.try_slouching_a_little'),'Try slouching a little.',language);
    assert.ok(translate('ui.language_label').length>0);
  }
  const arabic=createTranslator('ar',{en:{n:{other:'{count} items'}},ar:{n:{zero:'zero {count}',one:'one {count}',two:'two {count}',few:'few {count}',many:'many {count}',other:'other {count}'}}});
  for(const [count,prefix] of [[0,'zero'],[1,'one'],[2,'two'],[3,'few'],[11,'many'],[100,'other']])assert.equal(arabic('n',{count}),`${prefix} ${count}`);
});
test('new plural families preserve decimals and Slavic categories',()=>{
  const forms={one:'one {count}',few:'few {count}',many:'many {count}',other:'other {count}'};
  for(const locale of ['pl','ru']){
    const translate=createTranslator(locale,{en:{n:{other:'other {count}'}},[locale]:{n:forms}});
    for(const [count,category] of [[1,'one'],[2,'few'],[5,'many'],[12,'many'],[22,'few'],[1.5,'other']])
      assert.equal(translate('n',{count}),`${category} ${count}`,`${locale} ${count}`);
  }
});

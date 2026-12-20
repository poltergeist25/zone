import {calibrate,measure,chooseFace} from './core.mjs';
import {demoAvailability} from './availability.mjs?v=20261028-mobile';

import {t as translate, formatInteger} from '../i18n/runtime.mjs';

const $=id=>document.getElementById(id);
const figure=$('hero-demo-frame').closest('figure'), panel=$('camera-demo');
const video=$('demo-camera'), start=$('demo-start'), capture=$('demo-calibrate');
const startLabel=start.querySelector('[data-demo-label]')||start;
const setStart=text=>{startLabel.textContent=text;};
const pause=figure.querySelector('.film-toggle');
const status=$('demo-status'), notice=$('demo-notice');
const availability=demoAvailability({secure:window.isSecureContext,camera:!!navigator.mediaDevices?.getUserMedia,
  worker:!!window.Worker,canvas:!!window.OffscreenCanvas,bitmap:!!window.createImageBitmap});
start.hidden=availability!=='available';
figure.classList.toggle('demo-recorded-only',availability!=='available');
figure.querySelector('.demo-limit').textContent=availability==='available'?translate('demo.basic_functionality_only'):translate('demo.live_demo_unavailable_in_this_browser');
const tide=document.createElement('div');
tide.className='demo-tide is-clear';tide.setAttribute('aria-hidden','true');document.body.append(tide);
const colors={green:'#408863',yellow:'#b37416',red:'#c34237'};
let generation=0,active=false,livePaused=false,stream=null,worker=null,timer,watchdog,setupTimer;
let base=null,previous=null,lastSeen=0,reading=null,history=[],sampling=false,samples=[],redSince=null;
let lastMessage='',lastZone='',lastFrame=-1,hasSlouched=false;
const traces={green:$('demo-line')};
for(const zone of ['yellow','red','gap']){
  const path=document.createElementNS('http://www.w3.org/2000/svg','path');path.id=`demo-line-${zone}`;path.classList.add('demo-trace');
  path.style.stroke=colors[zone]||'#82977c';
  if(zone==='gap')path.setAttribute('stroke-dasharray','3 6');
  $('demo-chart').insertBefore(path,$('demo-dot'));traces[zone]=path;
}
function clearChart(){for(const path of Object.values(traces))path.setAttribute('d','');$('demo-dot').setAttribute('visibility','hidden');}

function say(text){if(text!==lastMessage){status.textContent=text;lastMessage=text;}}
function clearEffect(){tide.classList.add('is-clear');tide.style.opacity='0';$('demo-red-card').hidden=true;redSince=null;}
function cleanup(message=''){
  generation++;active=false;clearTimeout(timer);clearTimeout(watchdog);clearTimeout(setupTimer);
  worker?.terminate();worker=null;
  stream?.getTracks().forEach(t=>t.stop());stream=null;
  video.pause();video.srcObject=null;
  base=null;previous=null;reading=null;history=[];samples=[];sampling=false;lastFrame=-1;lastZone='';
  hasSlouched=false;panel.classList.remove('has-height');$('demo-zone').textContent=translate('demo.camera_off');
  clearEffect();clearChart();$('demo-score').textContent='—';panel.hidden=true;figure.classList.remove('demo-active');
  livePaused=false;pause.disabled=false;pause.setAttribute('aria-controls','zone-dashboard-demo');
  figure.dispatchEvent(new Event('demostatechange'));
  start.disabled=false;setStart(start.dataset.idleLabel||translate('demo.try_in_the_browser'));notice.textContent=message;notice.hidden=!message;
}
function zoneEffect(zone,time){
  if(zone==='green'){clearEffect();}
  else {
    tide.classList.remove('is-clear');
    tide.style.setProperty('--tide-color',zone==='yellow'?'#c38832':'#bd4034');
    tide.style.opacity=zone==='yellow'?'.48':'.68';
    if(zone==='red'){redSince??=time;$('demo-red-card').hidden=time-redSince<2000;}
    else {$('demo-red-card').hidden=true;redSince=null;}
  }
  if(zone!==lastZone){panel.style.setProperty('--demo-color',colors[zone]);lastZone=zone;}
}
function renderChart(time){
  history=history.filter(p=>time-p.time<=60000);
  const paths={green:'',yellow:'',red:'',gap:''};let previousPoint=null,hadGap=false;
  for(const p of history){
    if(p.score===null){hadGap=true;continue;}
    const x=520-Math.min(60000,time-p.time)/60000*520,y=216-p.score*1.92;
    if(previousPoint){const key=hadGap?'gap':p.zone;paths[key]+=`M${previousPoint.x.toFixed(1)},${previousPoint.y.toFixed(1)}L${x.toFixed(1)},${y.toFixed(1)} `;}
    previousPoint={x,y};hadGap=false;
  }
  for(const [zone,path] of Object.entries(traces))path.setAttribute('d',paths[zone]);
  const latest=history.at(-1),dot=$('demo-dot');
  dot.setAttribute('visibility',latest?.score!=null?'visible':'hidden');
  if(latest?.score!=null){dot.setAttribute('cx','520');dot.setAttribute('cy',216-latest.score*1.92);}
}
function handleFaces(faces,time){
  const p=chooseFace(faces,time-lastSeen<1000?previous:null,base);
  if(!p){
    if(sampling){samples=[];say(translate('demo.keep_your_face_in_view_to_set_your_height'));}
    else say(translate('demo.come_back_into_view_to_continue'));
    $('demo-zone').textContent=translate('demo.finding_you');
    capture.disabled=true;reading=null;$('demo-score').textContent='—';history.push({time,score:null});renderChart(time);
    // Retain a downward exit warning, but never treat a sideways departure as red.
    if(base && previous?.chin>.92 && Math.abs(previous.x-base.x)<.18 && lastZone==='red') zoneEffect('red',time);
    else clearEffect();
    return;
  }
  previous=p;lastSeen=time;capture.disabled=sampling;
  if(!base){
    if(!sampling){say(translate('demo.sit_upright_then_set_your_height'));capture.hidden=false;return;}
    samples.push(p);
    say(translate('demo.hold_still_for_two_seconds'));
    // A continuous, stable window; movement starts a new window automatically.
    if(samples.length>=16){
      base=calibrate(samples.slice(-16));
      if(!base){samples.shift();say(translate('demo.hold_still_a_moment_we_re_setting_your_height'));return;}
      sampling=false;samples=[];capture.textContent=translate('demo.reset_height');capture.disabled=false;history=[];panel.classList.add('has-height');
    } else return;
  }
  reading=measure(base,p);
  if(!reading)return;
  const {zone,score,d}=reading;
  $('demo-score').textContent=formatInteger(Math.round(score));
  $('demo-height-dot').style.top=`${Math.min(98,d<.45?d/.45*25:25+(d-.45)/.4*30)}%`;
  zoneEffect(zone,time);
  if(zone!=='green')hasSlouched=true;
  $('demo-zone').textContent=zone==='green'?translate('demo.in_green'):zone==='yellow'?translate('demo.in_yellow'):translate('demo.in_red');
  say(zone==='green'?(hasSlouched?translate('demo.back_in_green_the_cue_is_gone'):translate('demo.try_slouching_a_little')):zone==='yellow'?translate('demo.that_s_yellow_now_sit_upright'):translate('demo.that_s_red_now_sit_upright'));
  history.push({time,score,zone});renderChart(time);
}
async function nextFrame(token){
  if(!active || livePaused || token!==generation)return;
  if(video.readyState<2 || video.currentTime===lastFrame){timer=setTimeout(()=>nextFrame(token),125);return;}
  lastFrame=video.currentTime;
  try {
    const bitmap=await createImageBitmap(video,{resizeWidth:480,resizeHeight:Math.round(480*video.videoHeight/video.videoWidth)});
    if(!active || livePaused || token!==generation){bitmap.close();return;}
    worker.postMessage({type:'frame',bitmap,time:performance.now()},[bitmap]);
    watchdog=setTimeout(()=>{if(active && token===generation)cleanup(translate('demo.tracking_stalled_try_the_demo_again'));},8000);
  } catch {if(token===generation)cleanup(translate('demo.your_camera_couldn_t_be_read_try_the_demo_again'));}
}
async function begin(){
  if(active || availability!=='available')return;
  if(!window.isSecureContext || !navigator.mediaDevices?.getUserMedia || !window.Worker || !window.OffscreenCanvas || !window.createImageBitmap){
    notice.textContent=translate('demo.this_demo_needs_a_current_browser_with_camera_support_try_chrome');notice.hidden=false;return;
  }
  const token=++generation;active=true;livePaused=false;setStart(translate('demo.stop_demo'));panel.hidden=false;notice.hidden=true;figure.classList.add('demo-active');pause.disabled=true;
  $('demo-zone').textContent=translate('demo.getting_ready');panel.style.setProperty('--demo-color','#82977c');
  figure.dispatchEvent(new Event('demostatechange'));clearEffect();
  $('demo-score').textContent='—';clearChart();$('demo-height-dot').style.top='0';
  capture.hidden=true;capture.disabled=true;lastMessage='';say(translate('demo.allow_camera_access_to_try_zone'));
  setupTimer=setTimeout(()=>{if(active && token===generation)cleanup(translate('demo.setup_took_too_long_check_camera_access_and_try_again'));},45000);
  try {
    const acquired=await navigator.mediaDevices.getUserMedia({video:{width:{ideal:640},height:{ideal:480},frameRate:{ideal:15,max:15},facingMode:'user'},audio:false});
    if(!active || token!==generation){acquired.getTracks().forEach(t=>t.stop());return;}
    stream=acquired;stream.getVideoTracks().forEach(t=>t.addEventListener('ended',()=>{if(token===generation)cleanup(translate('demo.your_camera_disconnected_reconnect_it_and_try_again'));},{once:true}));
    video.srcObject=stream;await video.play();
    if(!active || token!==generation)return;
    say(translate('demo.loading_the_on_device_tracker'));
    worker=new Worker(new URL('./face-worker.js',import.meta.url));
    worker.onerror=()=>{if(token===generation)cleanup(translate('demo.the_tracker_couldn_t_load_refresh_the_page_and_try_again'));};
    worker.onmessage=({data})=>{
      if(!active || token!==generation)return;
      if(data.type==='error'){cleanup(translate('demo.the_tracker_couldn_t_run_in_this_browser_try_a_current_chrome_ed'));return;}
      if(data.type==='ready'){clearTimeout(setupTimer);capture.hidden=false;capture.textContent=translate('demo.set_my_height');pause.disabled=false;pause.classList.add('is-playing');pause.setAttribute('aria-label',translate('demo.pause_live_demo'));pause.setAttribute('aria-controls','camera-demo');say(translate('demo.sit_upright_then_set_your_height'));nextFrame(token);}
      if(data.type==='result'){clearTimeout(watchdog);if(livePaused)return;handleFaces(data.faces,data.time);timer=setTimeout(()=>nextFrame(token),125);}
    };
    worker.postMessage({type:'init'});
  } catch(error){
    if(token!==generation)return;
    const messages={NotAllowedError:translate('demo.camera_access_was_declined_allow_this_site_s_camera_in_your_brow'),NotFoundError:translate('demo.no_camera_was_found_connect_one_and_try_again'),NotReadableError:translate('demo.your_camera_is_busy_or_unavailable_close_other_camera_apps_and_t')};
    cleanup(messages[error.name] || translate('demo.your_camera_couldn_t_start_check_camera_access_and_try_again'));
  }
}
start.addEventListener('click',()=>{if(active)cleanup();else begin();});
pause.addEventListener('click',()=>{
  if(!active || pause.disabled)return;
  livePaused=!livePaused;pause.classList.toggle('is-playing',!livePaused);pause.setAttribute('aria-label',livePaused?translate('demo.resume_live_demo'):translate('demo.pause_live_demo'));
  if(livePaused){clearTimeout(timer);clearTimeout(watchdog);video.pause();clearEffect();capture.disabled=true;history.push({time:performance.now(),score:null});$('demo-zone').textContent=translate('demo.paused');say(translate('demo.demo_paused'));}
  else {const token=generation;say(base?translate('demo.tracking_resumed'):translate('demo.sit_upright_then_set_your_height'));video.play().then(()=>nextFrame(token)).catch(()=>{if(token===generation)cleanup(translate('demo.your_camera_couldn_t_resume_try_the_demo_again'));});}
});
capture.addEventListener('click',()=>{base=null;samples=[];sampling=true;history=[];hasSlouched=false;panel.classList.remove('has-height');clearEffect();clearChart();capture.disabled=true;$('demo-score').textContent='—';$('demo-zone').textContent=translate('demo.setting_height');say(translate('demo.hold_still_for_two_seconds'));});
figure.addEventListener('dashboardviewchange',()=>{
  // Reparenting a media element can pause playback even when its stream stays
  // live. Resume that same stream without changing the user's pause choice.
  if(active && !livePaused)video.play().catch(()=>cleanup(translate('demo.your_camera_couldn_t_resume_try_the_demo_again')));
});
document.addEventListener('visibilitychange',()=>{if(document.hidden && active)cleanup();});
window.addEventListener('pagehide',()=>{if(active)cleanup();});
new IntersectionObserver(([entry])=>{
  if(active && !entry.isIntersecting && !figure.dataset.dashboardReparenting && !figure.closest('dialog[open]'))cleanup();
},{threshold:0}).observe(figure);

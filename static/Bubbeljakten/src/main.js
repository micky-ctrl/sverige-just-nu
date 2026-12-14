import {Game} from './game.js';
import {View} from './view.js';
import {Music} from './music.js';
import {names,STEP,clamp} from './course.js';

const $=id=>document.getElementById(id),icon=name=>'<svg><use href="#'+name+'"/></svg>';
const music=new Music(),keys=new Set(),holds=new Map();
const touch=matchMedia('(pointer:coarse)').matches;
if(touch){
 const labels=['Riktningspilarna','Uppåtpilen','Bubbelknappen','Sprejburken','Pausknappen'];
 document.querySelectorAll('#manual span').forEach((a,i)=>a.textContent=labels[i]);
}
let game,view,mode='menu',last=performance.now(),acc=0;
const clock=s=>Math.floor(s/60)+':'+String(Math.floor(s%60)).padStart(2,'0');
const map={KeyA:'left',ArrowLeft:'left',KeyD:'right',ArrowRight:'right',KeyW:'jump',ArrowUp:'jump',Space:'jump',KeyF:'fire',KeyJ:'fire',KeyX:'fire',KeyE:'spray',KeyK:'spray'};
const heart=$('hearts');
heart.innerHTML=icon('heart').repeat(5);
for(let i=0;i<33;i++){
 const a=document.createElement('i');
 a.style.cssText='left:'+Math.random()*100+'%;top:'+Math.random()*110+'%;animation-delay:-'+Math.random()*9+'s;animation-duration:'+(5+Math.random()*8)+'s;';
 $('pollen').appendChild(a);
}
function clear(){keys.clear();holds.clear()}
function change(s){
 mode=s;clear();acc=0;
 const menu=s==='menu'||s==='help'||s==='error';
 $('intro').hidden=!menu;$('field').hidden=menu;
 $('stop').hidden=s!=='play';$('screen').hidden=!menu||!document.fullscreenEnabled;
 $('shade').hidden=s==='menu'||s==='play';
 $('hud').hidden=s==='won';$('audio').parentElement.hidden=!$('shade').hidden;
 if(!$('shade').hidden){
   const win=s==='won',pause=s==='pause',err=s==='error';
   $('heading').textContent=win?'Skogen är räddad!':pause?'Spelpaus':err?'Grafiken kunde inte starta':'Så spelar du';
   $('desc').textContent=win?'Du besegrade kackerlacksdrottningen och bröt förtrollningen över skogen.':pause?names[game.area]+'  ·  '+clock(game.time):err?'Öppna spelet i en webbläsare med WebGL 2 och grafikacceleration.':'Besatta insekter har invaderat skogen! Hitta två uppgraderingar och insektssprejen på vägen mot drottningens bo. Besegra varje kull och spreja drottningen när hon lyser grönt.';
   $('results').innerHTML=win?'<span>⏱ '+clock(game.time)+'</span><span>'+game.kills+' insekter</span><span>'+game.score+' knappar</span>':'';
   $('manual').hidden=win||err;
   $('go').textContent=win?'Spela igen':pause?'Fortsätt':err?'Tillbaka':'Spela';
   $('back').hidden=err;$('back').textContent=pause?'Avsluta rundan':'Till menyn';
   $('go').focus({preventScroll:true});
 }
}
function begin(){
 music.unlock();change('play');
 try{
   if(!view)view=new View($('world'),[...document.querySelectorAll('#layers img')]);
   view.resize();
   game=new Game((name,...args)=>{view.event(name,...args);music.effect(name)});
   music.effect('start');view.draw(game,0);hud();last=performance.now();
 }catch(e){console.error(e);change('error')}
}
function togglePause(){if(mode==='play')change('pause');else if(mode==='pause')change('play')}
function mute(){
 music.toggle();$('audio').innerHTML=icon(music.enabled?'sound':'mute');
 $('audio').setAttribute('aria-label',music.enabled?'Stäng av ljudet':'Slå på ljudet');
}
$('go').onclick=()=>mode==='pause'?change('play'):mode==='error'?change('menu'):begin();
$('back').onclick=()=>change('menu');
$('start').onclick=begin;$('stop').onclick=togglePause;$('audio').onclick=mute;
$('help').onclick=()=>{music.unlock();music.effect('coin');change('help')};
$('screen').onclick=()=>{if(document.fullscreenElement)document.exitFullscreen();else document.documentElement.requestFullscreen().catch(()=>{})};
window.addEventListener('keydown',e=>{
 if(e.ctrlKey||e.metaKey||e.altKey)return;
 const c=e.code;
 if(c==='KeyM'&&!e.repeat)mute();
 if((c==='Escape'||c==='KeyP')&&!e.repeat){
   if(mode==='help'||mode==='error')change('menu');else togglePause();return;
 }
 if(mode==='menu'&&c==='Enter'&&document.activeElement===document.body){begin();return}
 if(mode!=='play'||!map[c])return;
 e.preventDefault();if(e.repeat)return;
 keys.add(c);if(map[c]==='jump')game.jump();
});
window.addEventListener('keyup',e=>keys.delete(e.code));
function down(e,action){
 if(mode!=='play')return;
 e.preventDefault();e.currentTarget.setPointerCapture(e.pointerId);
 holds.set(e.pointerId,action);if(action==='jump')game.jump();
}
for(const button of document.querySelectorAll('[data-key]')){
 button.onpointerdown=e=>down(e,button.dataset.key);
}
$('world').onpointerdown=e=>down(e,e.button===2?'spray':'fire');
$('frame').oncontextmenu=e=>e.preventDefault();
for(const name of ['pointerup','pointercancel','lostpointercapture'])window.addEventListener(name,e=>holds.delete(e.pointerId));
function blur(){clear();if(mode==='play')togglePause()}
window.addEventListener('blur',blur);
document.addEventListener('visibilitychange',()=>{if(document.hidden)blur()});
window.addEventListener('resize',()=>{if(view&&!$('field').hidden){view.resize();view.draw(game,0)}});
function set(id,content){const a=$(id);if(a.innerHTML!==content)a.innerHTML=content}
function hud(){
 const g=game,t=g.time,r=g.round,b=g.boss;
 for(let i=0;i<5;i++)heart.children[i].classList.toggle('empty',i>=g.heart);
 heart.setAttribute('aria-label',g.heart+' av 5 hjärtan');
 set('coins',String(g.score));set('power',['','Enkelpuff','Dubbelpuff','Trippelpuff'][g.power]);
 $('spray').hidden=$('touchSpray').hidden=!g.spray;
 $('route').classList.toggle('queen',!!b);
 set('chapter',b?'Kackerlacksdrottningen':names[g.area]+'  ·  '+(Math.min(11,g.next)%4+1)+' / 4');
 $('track').firstChild.style.width=100*(b?1-(b.phase+clamp(b.damage/2.6,0,1))/3:g.progress)+'%';
 $('ouch').style.opacity=clamp((g.p.immune-1.21)*2.1,0,1);
 let hint='',tone='';
 if(g.revive>0)hint='Tillbaka till flaggan …';
 else if(g.ending>0)hint='';
 else if(b&&g.exposed){
   tone='ready';
   hint=(!g.close?'Gå närmare drottningen!':touch?'Håll inne sprejknappen!':'Håll <kbd>E</kbd> för att spreja!')+'  ·  '+Math.ceil(b.open)+' s';
 }else if(r){
   let pulse=b?b.pulse:g.next>=3?r.pulse:4;
   if(pulse<.95||g.danger.some(d=>d.wave&&d.x>g.p.x-.2)){
     hint='Hoppa över stötvågen!';tone='urgent';
   }else if(r.wave===0)hint=b?'Fånga drottningens ungar!':'Fånga hela svärmen!';
   else hint=(b?'Kull '+(b.phase+1)+' av 3':'Rensa boet')+'  ·  Våg '+r.wave+' av '+(b?4:3);
 }else if(g.notice?.until>t)hint=g.notice.msg;
 else if(g.next===0&&g.p.x<6)hint=touch?'Håll inne bubbelknappen för att skjuta':'<span><kbd>A</kbd><kbd>D</kbd> Gå</span><span><kbd>Mellanslag</kbd> Hoppa</span><span><kbd>F</kbd> Skjut</span>';
 else if(g.next===0&&g.p.x>12&&g.kills===0)hint=touch?'Håll inne bubbelknappen!':'Håll <kbd>F</kbd> för att fånga insekter!';
 else if(g.next===0&&g.p.x>21&&g.p.x<34)hint='Spring under avsatsen eller dubbelhoppa upp från sidan.';
 else if(g.next===2&&g.p.x-g.home>7&&g.p.x-g.home<19)hint='Den röda trampolinen skjuter dig uppåt!';
 else if(g.next===12)hint='Drottningens bo ligger framför dig.';
 $('hint').hidden=!hint;$('hint').className='cloth '+tone;set('hint',hint);
 $('banner').hidden=g.banner<=0||g.next===12;
 if(g.banner>0){set('banner',names[g.area]);$('banner').style.opacity=Math.min(1,g.banner*2)}
}
function frame(now){
 const delta=Math.min(.09,Math.max(0,(now-last)/1000));last=now;
 if(mode==='play'){
   const input={};
   for(const c of keys)input[map[c]]=true;
   for(const c of holds.values())input[c]=true;
   acc+=delta;
   while(acc>=STEP){game.tick(STEP,input);acc-=STEP}
   view.draw(game,delta);hud();music.tick(game.area);
   if(game.finished){music.effect('won');change('won')}
 }
 requestAnimationFrame(frame);
}
change('menu');requestAnimationFrame(frame);
if(location.search==='?test')window.probe={get mode(){return mode},get game(){return game},get view(){return view},hud,change};

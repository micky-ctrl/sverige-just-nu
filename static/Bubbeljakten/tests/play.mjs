import {Game} from '../src/game.js';
import {STEP,EXIT,LEDGE_DEPTH,waves} from '../src/course.js';
import assert from 'node:assert/strict';

export function pilot(g,careful=false){
 const p=g.p;
 const k={fire:true,right:!g.round,spray:g.exposed};
 if(!g.round){
   const a=p.platform;
   if(a){
     if(g.level.pins.some(z=>z.x-p.x<2.1&&z.x>p.x&&z.y===a.y))k.jump=true;
     if(a.kind!=='spring'&&a.x+a.w-p.x<.65&&a.x+a.w<g.gate.x-.1)k.jump=true;
   }else if(p.vy<0&&p.extra){
     let next=g.level.pads.find(z=>z.x>p.x-.1&&z.w>=5);
     if(next&&next.x-p.x<4&&next.y>p.y-.65)k.jump=true;
   }
   if(careful&&g.time%11<.85)k.right=false;
 }else{
   const dest=g.gate.x+(g.exposed?10:6);
   k.right=p.x<dest-.2;k.left=p.x>dest+.2;
   if(g.danger.some(d=>d.x-p.x<2.2&&d.x>p.x)&&p.platform)k.jump=true;
 }
 return k;
}
export function run(careful=false){
 let events={},prev='',open=false,steps=0;
 const g=new Game(name=>{events[name]=(events[name]||0)+1});
 for(;steps<650/STEP&&!g.finished;steps++){
   const k=pilot(g,careful);
   if(k.jump)g.jump();
   const before=g.boss?.damage;
   if(g.boss){
     assert.ok(g.spray);
     if(g.exposed){assert.equal(g.bugs.length,0);open=true}
   }
   g.tick(STEP,k);
   if(before!==undefined&&g.boss.damage>before)assert.ok(k.spray&&g.spray&&g.close);
   let id=g.next+'-'+!!g.round;
   if(id!==prev){
     if(!careful)console.log(id,g.area,Math.round(g.time),Math.round(g.p.x),g.power,g.heart,g.score,g.deaths);
     prev=id;
   }
 }
 console.log('Duration',g.time.toFixed(1),g.kills,g.deaths,events);
 assert.equal(g.finished,true);assert.ok(open);assert.equal(g.power,3);
 assert.equal(events.phase,3);assert.equal(events.upgrade,3);assert.ok(g.kills>120);
 assert.ok(g.time>=360&&g.time<=480);
 return g;
}
function checkLedges(){
 const g=new Game(),p=g.p;
 const {pads,ledges,pins}=g.level;
 assert.ok(ledges.length>0);
 for(const a of ledges){
   const base=pads.find(b=>b.y<a.y&&b.x<=a.x&&b.x+b.w>=a.x+a.w);
   assert.ok(base,'No floor under ledge '+a.id);
   const ceiling=a.y-LEDGE_DEPTH;
   assert.ok(ceiling-base.y>=3.49);
   assert.ok(!pins.some(z=>z.x>=a.x&&z.x<=a.x+a.w));
   g.next=a.section;
   const reset=x=>Object.assign(p,{x,y:base.y,vx:0,vy:0,platform:base,buffer:0,extra:true,stun:0});
   reset(a.x+a.w/2);
   g.jump();
   let high=base.y;
   for(let i=0;i<80;i++){
     g.move(STEP,{});high=Math.max(high,p.y);
     assert.ok(p.y+2.9<=ceiling,'Head inside ledge '+a.id);
   }
   assert.ok(high>base.y);
   assert.equal(p.platform,base);
   for(const dir of [-1,1]){
     const keys=dir>0?{right:true}:{left:true};
     const edge=dir>0?a.x:a.x+a.w;
     reset(edge-dir*1.14);
     for(let i=0;i<240&&dir*(p.x-edge)<a.w+1;i++){
       g.move(STEP,keys);
       assert.equal(p.platform,base);
     }
     assert.ok(dir*(p.x-edge)>=a.w+1,'Blocked passage '+a.id);
     reset(edge-dir*1.14);
     g.jump();
     for(let i=0;i<150&&p.platform!==a;i++){
       if(i===54)g.jump();
       g.move(STEP,keys);
       if(p.y+2.9>ceiling&&p.y<a.y)assert.ok(dir*(p.x-edge)<0,'Entered side '+a.id);
     }
     assert.equal(p.platform,a,'Cannot land on ledge '+a.id);
   }
 }
 console.log(ledges.length+' ledges: walking, ceiling and double jumps from both sides PASS');
}
function checks(){
 checkLedges();
 // Upgrades hit distinct insects with a single press, and trapped bugs pop together.
 for(const count of [1,2,3]){
   const g=new Game();g.level.guards=[];g.power=count;
   for(let j=0;j<3;j++)g.spawn('g',4+j*.44,.5);
   g.tick(STEP,{fire:true});
   for(let n=0;n<65;n++)g.tick(STEP,{});
   assert.equal(g.bugs.filter(a=>a.catch).length,count);
   for(let n=0;n<95;n++)g.tick(STEP,{});
   assert.equal(g.kills,count);
 }
 // Extra enemies appear in nests without changing the queen's waves.
 for(const kind of ['p','r','n','l'])assert.ok(waves.slice(0,EXIT).flat().join('').includes(kind));
 {
   const g=new Game();
   const spider=g.spawn('p',3,.55),roach=g.spawn('r',6,.57);
   assert.equal(spider.hits,1);assert.equal(roach.hits,2);
   let crouched=false, airborne=false;
   for(let i=0;i<180;i++){
     g.enemies(STEP);
     if(spider.windup)crouched=true;
     if(spider.y>spider.size*.59+.25){assert.ok(crouched);airborne=true;break;}
   }
   assert.ok(airborne);
   const speeds=[];
   for(let i=0;i<190;i++){const x=roach.x;g.enemies(STEP);if(roach.x>1)speeds.push((x-roach.x)/STEP);}
   assert.ok(Math.max(...speeds)>3&&Math.min(...speeds)<1.2);
 }
 {
   const g=new Game();
   const moth=g.spawn('n',7,3.3), ladybug=g.spawn('l',4,.56);
   let lo=Infinity,hi=-Infinity,sawGuard=false,sawOpen=false;
   for(let i=0;i<420;i++){
     g.enemies(STEP);
     lo=Math.min(lo,moth.y);hi=Math.max(hi,moth.y);
     if(ladybug.guarded)sawGuard=true;else sawOpen=true;
   }
   assert.ok(lo<1.6&&hi>2.9,'Moth should dive and climb back up');
   assert.ok(sawGuard&&sawOpen,'Ladybug should close and reopen its shell');
   const shot=()=>{
     g.shots=[{x:ladybug.x,y:ladybug.y,age:0,target:ladybug,vx:0,vy:0}];
     g.shoot(STEP,{});
   };
   ladybug.guarded=true;shot();assert.equal(ladybug.hits,2);
   ladybug.guarded=false;shot();assert.equal(ladybug.hits,1);
   shot();assert.ok(ladybug.catch>0);
 }
 // Test the boss with the spray missing, with the shield active, out of range,
 // after a missed opening, and after losing the last heart in phase two.
 const g=new Game();g.level.goods=[];g.next=EXIT;g.startRound();
 const a=g.level.pads.at(-1),p=g.p;
 Object.assign(p,{x:g.boss.x-5,y:0,platform:a});
 const play=(seconds,k)=>{for(let n=0;n<Math.round(seconds/STEP);n++)g.tick(STEP,k)};
 play(.65,{spray:true});assert.equal(g.boss.damage,0);
 const expose=()=>{g.round.wave=4;g.bugs=[];g.tick(STEP,{});assert.ok(g.exposed)};
 expose();play(.7,{spray:true});assert.equal(g.boss.damage,0);
 g.spray=true;play(.7,{fire:true});assert.equal(g.boss.damage,0);
 p.x=g.boss.x-8;play(.7,{spray:true});assert.equal(g.boss.damage,0);
 play(6.7,{fire:true});assert.ok(!g.exposed&&g.bugs.length>0);
 p.x=g.boss.x-5;expose();play(2.75,{spray:true});assert.equal(g.boss.phase,1);
 g.heart=1;p.immune=0;g.hurt(-1);play(1.3,{});
 assert.equal(g.heart,5);assert.equal(g.boss.phase,1);assert.equal(g.deaths,1);
 assert.ok(g.spray);assert.ok(p.x>g.gate.x&&p.x<g.gate.end);
 console.log('Upgrades, boss shield, spray, timeout and checkpoint PASS');
}
if(typeof window==='undefined'&&process.argv[1].endsWith('play.mjs')){
 checks();run();run(true);
}

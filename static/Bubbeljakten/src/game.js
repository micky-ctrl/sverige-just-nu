import {buildCourse,clamp,waves,EXIT,SPEED,WIDE,LEDGE_DEPTH} from './course.js';

const kindData={
 g:{size:.79,hits:1,speed:2.3}, f:{size:.72,hits:1,speed:2.15},
 b:{size:1.26,hits:3,speed:1.55}, q:{size:1,hits:2,speed:1.22},
 p:{size:.92,hits:1,speed:1.33}, r:{size:.97,hits:2,speed:1.48},
 n:{size:.88,hits:1,speed:1.85}, l:{size:.94,hits:2,speed:1.66},
 c:{size:1.05,hits:2,speed:2.05}, w:{size:.82,hits:1,speed:2.45}
};
const BUBBLE_DURATION = 4.8; // Sekunder innan insekten bryter sig ut ur bubblan
const toward=(a,b,d)=>a+clamp(b-a,-d,d);
const dist=(a,x,y)=>Math.hypot(a.x-x,a.y-y);
const FOX_HEIGHT=2.94, FOOT_RADIUS=.21, HEAD_RADIUS=.84;

// Only the suspended bonus and arena ledges have a walkable path below.
// The narrow feet can step off a lip, while the wider head clears its side.
function resolveLedges(p,ledges,lastX,lastY){
 for(const a of ledges){
   const bottom=a.y-LEDGE_DEPTH;
   if(p.y>=a.y||p.y+FOX_HEIGHT<=bottom||lastY>=a.y)continue;
   const radius=Math.min(HEAD_RADIUS,FOOT_RADIUS+(a.y-p.y)*.65);
   const left=a.x-radius,right=a.x+a.w+radius;
   if(p.x<=left||p.x>=right)continue;
   if(lastY+FOX_HEIGHT<=bottom+1e-8){
     p.y=bottom-FOX_HEIGHT;
     p.vy=0;
   }else{
     p.x=lastX<a.x+a.w/2?left:right;
     p.vx=0;
   }
 }
}

export class Game{
 constructor(effect=()=>{}){
   this.effect=effect;
   this.level=buildCourse();
   this.time=0;this.next=0;this.kills=0;this.score=0;this.power=1;this.spray=false;
   this.deaths=0;this.heart=5;this.tips={};this.notice=null;this.shots=[];this.danger=[];
   this.p={x:0,y:0,vx:0,vy:0,face:1,walk:0,platform:this.level.pads[0],
     grace:.12,extra:true,buffer:0,immune:0,reload:0,stun:0,aim:0,spraying:false};
   this.safe=this.p.platform;this.home=0;
   this.bugs=[];this.round=null;this.boss=null;this.finished=false;
   this.revive=0;this.ending=0;this.banner=0;
 }
 get gate(){return this.level.gates[this.next]}
 get area(){return this.next===EXIT && !this.round ? 2 : Math.floor(this.next/4)}
 get distance(){return this.boss?this.boss.x-this.p.x:Infinity}
 get exposed(){return this.boss?.open>0}
 get close(){return this.distance<=6.5}
 get progress(){
   const i=Math.min(11,this.next),start=this.level.gates[i-i%4].start;
   return clamp((this.p.x-start)/(this.level.gates[i-i%4+3].end-start),0,1);
 }
 say(msg,duration=3){this.notice={msg,until:this.time+duration}}
 once(id,msg,duration){if(!this.tips[id]){this.say(msg,duration);this.tips[id]=true}}
 heal(){
   if(this.heart<5){this.heart++;this.effect('heal',this.p.x,this.p.y+1)}
 }
 respawn(full=false){
   const p=this.p;
   let pad=this.safe;
   if(full){
     this.heart=5;this.deaths++;
     pad=this.level.pads.find(a=>a.section===this.next&&(this.round?a.kind==='arena':a.kind==='land'));
     this.safe=pad;this.danger=[];this.shots=[];
     if(this.round){
       this.startRound(this.boss?.phase||0);
     }
   }
   Object.assign(p,{x:full?(this.round?this.gate.x+2.3:this.home):clamp(pad.x+1,this.home,pad.x+pad.w-.5),
      y:pad.y,vx:0,vy:0,face:1,platform:pad,extra:true,immune:2.15,stun:0,grace:.12});
   this.effect('return',p.x,p.y+1);
   if(full)this.say('Ny chans! Du är tillbaka vid flaggan.',2.1);
 }
 hurt(direction,fall=false){
   const p=this.p;
   if(this.revive || (p.immune>0&&!fall))return;
   if(p.immune<=0)this.heart--;
   p.immune=1.6;
   this.effect('hurt',p.x,p.y+1);
   if(this.heart<=0){this.revive=1.12;p.spraying=false;return}
   if(fall){
     const trampoline=this.level.pads.some(a=>a.kind==='spring'&&p.x>a.x&&p.x<a.x+a.w+6);
     this.respawn();
     this.say(trampoline?'Spring över trampolinen. Hoppa igen på väg ner!':'Hoppa igen i luften för att nå längre.',2.94);
     return;
   }
   p.vx=direction*4;p.vy=5.8;p.stun=.16;p.platform=null;
 }
 jump(){this.p.buffer=.16}
 move(dt,k){
   const p=this.p;
   p.reload-=dt;p.stun-=dt;p.buffer-=dt;p.immune=Math.max(0,p.immune-dt);
   if(p.platform){p.grace=.105;p.y=p.platform.y}else p.grace-=dt;
   if(p.buffer>0&&(p.grace>0||p.extra)&&p.stun<=0){
     const extra=p.grace<=0;
     if(extra)p.extra=false;
     p.vy=extra?9.8:11.5;p.buffer=p.grace=0;p.platform=null;
     this.effect(extra?'double':'jump',p.x,p.y);
   }
   const dir=+!!k.right-+!!k.left;
   if(p.stun<=0)p.vx=toward(p.vx,dir*SPEED,(dir?42:52)*dt);
   if(dir)p.face=dir;
   const lo=this.round?this.gate.x+.45:this.next?this.level.gates[this.next-1].x+.45:-4.7;
   const hi=this.boss?this.boss.x-4.58:this.gate.end-.83;
   const lastX=p.x,nextX=p.x+p.vx*dt;
   p.x=clamp(nextX,lo,hi);
   if(p.x!==nextX)p.vx=0;
   const lastY=p.y;
   p.vy=Math.max(-20,p.vy-25*dt);p.y+=p.vy*dt;
   resolveLedges(p,this.level.ledges,lastX,lastY);
   p.walk+=Math.abs(p.vx)*dt*2.35;
   p.platform=null;
   if(p.vy<=0){
     for(const a of this.level.pads){
       if(p.x<a.x-FOOT_RADIUS||p.x>a.x+a.w+FOOT_RADIUS||lastY<a.y-.045||p.y>a.y)continue;
       if(p.platform&&p.platform.y>a.y)continue;
       if(p.vy<-6)this.effect('land',p.x,a.y);
       p.y=a.y;p.vy=0;p.platform=a;p.extra=true;
       if(a.kind==='spring'&&p.x>a.x+a.w*.48){
         p.vy=17.7;p.platform=null;p.grace=0;a.bounce=this.time;
         this.effect('spring',p.x,p.y);break;
       }
       if(a.w>=5&&p.x>a.x+.45&&a.kind!=='spring'&&a.kind!=='lift'&&a.kind!=='ledge'&&a.section===this.next)this.safe=a;
     }
   }
   if(p.y< -4.4){this.hurt(0,true);return}
   for(const a of this.level.pins){
     if(Math.abs(p.x-a.x)<a.w/2+.18&&p.y<a.y+.48&&p.y>a.y-.12)this.hurt(-1);
   }
   for(const a of this.level.buttons){
     if(!a.got&&Math.abs(p.x-a.x)<.72&&Math.abs(p.y+.96-a.pad.y-a.dy)<1.15){
       a.got=true;this.score++;this.effect('coin',a.x,a.pad.y+a.dy);
       if(this.score%15===0)this.heal();
     }
   }
   for(const a of this.level.goods){
     if(!a.got&&p.x>=a.x-.8){
       a.got=true;
       if(a.kind==='spray'){this.spray=true;this.say('Insektssprej! Spara den till drottningen.',4.5)}
       else {this.power++;this.say(this.power===2?'Dubbelpuff! Fånga två insekter i taget.':'Trippelpuff! Fånga tre insekter i taget.',4)}
       this.effect('upgrade',p.x,p.y+1);
     }
   }
 }
 spawn(kind,x,y,pad=null,origin=null){
   const d=kindData[kind],n=this.bugs.length;
   const bug={kind,size:d.size,hits:d.hits,speed:d.speed,home:x,x,y,pad,origin,
     age:0,seed:n*2.48+x,fire:.45+(n%3)*.2,face:-1,flash:0,catch:0,angry:0,dx:x,dy:y};
   if(origin){bug.x=origin.x;bug.y=origin.y}
   this.bugs.push(bug);return bug;
 }
 startRound(phase=0){
   this.bugs=[];this.danger=[];this.shots=[];this.notice=null;
   this.round={wave:0,timer:.68,group:this.next+phase,pulse:3.05};
   if(this.next===EXIT){
     this.boss={phase,x:this.gate.end-2.95,y:0,open:0,damage:0,pulse:2.7,birth:0,shake:0};
     this.round.timer=1.4;
   }
   this.effect('lock',this.gate.x+WIDE/2,1.3);
 }
 hatch(){
   const r=this.round, list=waves[r.group][r.wave],boss=this.boss;
   const root=this.gate.x;
   const origin=boss?{x:boss.x+.8,y:1.44}:{x:root+(r.wave%2?1.2:WIDE-1.4),y:1.4};
   for(let j=0;j<list.length;j++){
     let u=(j*5+r.wave*7+this.next*3)%13, x=root+2+u*(boss?.86:1.04);
     if(Math.abs(x-this.p.x)<3.25)x=root+(this.p.x>root+7?2+j*.82:(boss?12:15)-j*.8);
     const kind=list[j];
     const y=(kind==='n'||kind==='w')?3.15+j%3*.32:kind==='f'?2.55+j%3*.55:kindData[kind].size*.59;
     const b=this.spawn(kind,x,y,null,origin);b.age=-j*.166;
   }
   r.wave++;r.timer=boss?4.05:(this.next<3?2.75:3.41);
   if(boss)boss.birth=.8;
   this.effect('hatch',origin.x,origin.y);
 }
 fight(dt,k){
   const r=this.round,b=this.boss,p=this.p;
   if(!r){
     if(p.x>this.gate.x+1.25){this.startRound();return}
     if(this.next===0&&p.x>6)this.once('jump','Hoppa igen i luften för ett dubbelhopp.',3);
     if(this.next===1&&p.x>this.home+4)this.once('collect','Var 15:e guldknapp ger ett hjärta.',3);
     for(const g of this.level.guards){
       if(!g.active&&g.x<p.x+16&&g.pad.section===this.next){
         g.active=true;
         const flyHeight=(g.kind==='f'||g.kind==='w')?2.4:kindData[g.kind].size*.59;
         this.spawn(g.kind,g.x,g.pad.y+flyHeight,g.pad);
       }
     }
     return;
   }
   if(b){
     b.shake=Math.max(0,b.shake-dt);b.birth=Math.max(0,b.birth-dt);
     if(b.open>0){
       b.open-=dt;
       if(k.spray&&this.close&&this.spray){
         p.spraying=true;p.face=1;b.damage+=dt;
         this.effect('spritz',p.x+1.05,p.y+1.005,b.x-1.45,1.65);
         if(b.damage>=2.6){
           this.effect('phase',b.x,2);b.shake=.9;
           if(b.phase===2){this.ending=2.8;this.danger=[];return}
           b.phase++;b.damage=0;b.open=0;b.pulse=2.7;r.group++;r.wave=0;r.timer=1.65;this.heal();
         }
       }
       if(b.open<=0&&r.wave>0){
         r.wave=waves[r.group].length-1;r.timer=.65;b.pulse=2.6;
       }
       return;
     }
     b.pulse-=dt;
     if(b.pulse<=0){
       this.danger.push({x:b.x-1.15,y:.39,vx:-6.3,vy:0,life:2.4,wave:true});
       b.pulse=4.5-b.phase*.49;this.effect('thump',b.x,.12);
     }
   }
   if(!b&&this.next>=3){
     r.pulse-=dt;
     if(r.pulse<=0){
       const x=this.gate.end-.33;
       this.danger.push({x,y:.39,vx:-5.85,vy:0,life:2.9,wave:true});
       this.effect('thump',x,.12);r.pulse=this.next>=8?3.5:4.6;
     }
   }
   r.timer-=dt;
   if(r.wave<waves[r.group].length){
     if(r.timer<=0&&this.bugs.length<8)this.hatch();
   }else if(!this.bugs.length){
     this.danger=[];
     if(b){b.open=8;this.effect('open',b.x,2)}
     else{
       this.effect('open',this.gate.end,1.5);
       this.home=this.gate.end+.5;this.next++;this.round=null;this.heal();
       // The next checkpoint cannot pull the player across a pit.
       this.safe=this.level.pads.find(a=>a.section===this.next&&a.kind==='land');
       if(this.next%4===0)this.banner=2.6;
     }
   }
 }
 enemies(dt){
   const p=this.p,t=this.time;
   for(const a of this.bugs){
     a.age+=dt;a.flash-=dt;
     if(a.angry>0)a.angry-=dt;

     // --- FÅNGAD I BUBBLA ---
     if(a.catch>0){
       a.catch+=dt;
       const ceiling=(a.pad?.y||0)+3.15;
       if(a.y<ceiling)a.y=Math.min(ceiling,a.y+dt*.82);
       a.x+=Math.sin(t*3.2+a.seed)*dt*.45;
       if(a.pad)a.x=clamp(a.x,a.pad.x+.3,a.pad.x+a.pad.w-.3);
       else if(this.round)a.x=clamp(a.x,this.gate.x+.5,this.gate.end-.5);

       // Räven måste röra vid bubblan för att spräcka den
       const touchX=Math.abs(p.x-a.x)<a.size*.68+.58;
       const touchY=a.y+a.size*.68>p.y-.05 && a.y-a.size*.68<p.y+2.55;
       if(touchX&&touchY){
         a.dead=true;
         this.kills++;
         this.score+=2;
         this.effect('pop',a.x,a.y);
         if(!p.platform&&p.vy<5.5){p.vy=6.4;p.extra=true;}
         continue;
       }

       // Om tiden går ut bryter sig fienden fri ur bubblan
       if(a.catch>=BUBBLE_DURATION){
         a.catch=0;
         a.hits=kindData[a.kind].hits;
         a.angry=4.0;
         a.flash=.3;
         if(a.kind!=='f'&&a.kind!=='n'&&a.kind!=='w'){
           a.y=(a.pad?.y||0)+a.size*.59;
         }
         this.effect('escape',a.x,a.y);
         this.once('pop_tip','Rör vid bubblorna innan insekterna bryter sig ut!',3.6);
       }
       continue;
     }

     if(a.origin&&a.age<1.05){
       const f=clamp(a.age/1.05,0,1);
       a.x=a.origin.x+(a.dx-a.origin.x)*f;
       a.y=a.origin.y+(a.dy-a.origin.y)*f+Math.sin(f*Math.PI)*2.65;
       continue;
     }

     const dx=p.x-a.x,dy=p.y+.79-a.y;
     const onPad=a.pad;
     if(onPad&&dx>13){a.dead=true;continue}
     const chase=!onPad||Math.abs(dx)<6;
     const mid=chase?p.x:a.home+Math.sin(t*1.5+a.seed)*1.25;
     const rage=a.angry>0?1.35:1;
     a.face=Math.sign(mid-a.x)||a.face;

     if(a.kind==='f'){
       a.x=toward(a.x,mid,dt*a.speed*rage);
       const goal=chase?p.y+1.32+Math.sin(a.age*2.55+a.seed)*.99:a.dy+.4*Math.sin(a.age*3);
       a.y=toward(a.y,goal,dt*2.4*rage);
     }else if(a.kind==='n'){
       const phase=(a.age+a.seed*.07)%3.45;
       a.dive=phase>=1.55&&phase<2.35;
       const low=a.dive?Math.sin((phase-1.55)*Math.PI/.8):0;
       const hover=3.12+Math.sin(a.age*3+a.seed)*.31;
       a.x=toward(a.x,mid,dt*a.speed*rage*(a.dive?2.45:.65));
       a.y=toward(a.y,hover+(1.02-hover)*low,dt*6.2);
     }else if(a.kind==='w'){
       // Geting (w) - hovrar och gör snabba utfall i sidled
       const cycle=(a.age+a.seed*.19)%2.7;
       a.dash=chase&&cycle>1.75&&cycle<2.25;
       if(a.dash){
         a.x+=a.face*a.speed*2.35*rage*dt;
         a.y=toward(a.y,p.y+1.05,dt*4.5);
       }else{
         a.x=toward(a.x,mid,dt*a.speed*.7*rage);
         const hover=(onPad?.y||0)+2.15+Math.sin(a.age*5.5+a.seed)*.38;
         a.y=toward(a.y,hover,dt*3.2);
       }
       if(onPad)a.x=clamp(a.x,onPad.x+.3,onPad.x+onPad.w-.3);
       else if(this.round)a.x=clamp(a.x,this.gate.x+.35,this.gate.end-.35);
     }else{
       const reach=Math.abs(dx), wantsPounce=a.kind==='p'&&chase&&reach>1.3&&reach<4.4;
       let lift=0, step=a.speed*rage;
       if(a.kind==='p'){
         a.cooldown=(a.cooldown??.55)-dt;
         if(!a.attack&&a.cooldown<=0&&wantsPounce)a.attack={time:0,dir:a.face};
         a.windup=false;
         if(a.attack){
           const attack=a.attack;
           attack.time+=dt;
           a.face=attack.dir;
           a.windup=attack.time<.38;
           const flight=clamp((attack.time-.38)/.52,0,1);
           if(!a.windup){
             a.x+=attack.dir*5.8*dt;
             lift=Math.sin(flight*Math.PI)*.92;
           }
           if(flight===1){a.attack=null;a.cooldown=1.48}
         }else a.x=toward(a.x,mid,step*dt);
       }else{
         const scurry=(a.age+a.seed*.13)%1.65;
         if(a.kind==='r'&&chase)step*=scurry<.5?2.9:.62;
         // Tusenfot (c) - pulserande fartvågor
         if(a.kind==='c')step*=(1+.55*Math.sin(a.age*7+a.seed));
         if(a.kind==='l'){
           a.guarded=(a.age+a.seed*.07)%2.65>=1.76;
           if(a.guarded)step*=.19;
         }
         if(a.kind==='b'&&a.age%4>3)step*=2.45;
         if(a.kind!=='q'||reach>5)a.x=toward(a.x,mid,step*dt);
       }
       if(onPad)a.x=clamp(a.x,onPad.x+.3,onPad.x+onPad.w-.3);
       else if(this.round&&a.kind==='p')a.x=clamp(a.x,this.gate.x+.35,this.gate.end-.35);
       a.y=(onPad?.y||0)+a.size*.59+lift;
       if(a.kind==='q'&&chase&&(a.fire-=dt)<=0){
         const v=4.5/Math.max(.5,Math.hypot(dx,dy));
         this.danger.push({x:a.x,y:a.y+.24,vx:dx*v,vy:dy*v,life:3.25});a.fire=3.12;
         this.effect('spit',a.x,a.y);
       }
     }
     const contact=p.x-a.x;
     if(Math.abs(contact)<a.size*.54+.35&&a.y+a.size*.43>p.y+.09&&a.y-a.size*.4<p.y+1.68)this.hurt(Math.sign(contact)||-1);
   }
   this.bugs=this.bugs.filter(a=>!a.dead);
   for(const d of this.danger){
     d.x+=d.vx*dt;d.y+=d.vy*dt;d.life-=dt;
     if(Math.abs(d.x-p.x)<(d.wave?.67:.47)&&d.y>p.y-.16&&d.y<p.y+1.7){
       this.hurt(Math.sign(d.vx));d.life=0;
     }
   }
   this.danger=this.danger.filter(d=>d.life>0);
 }
 shoot(dt,k){
   const p=this.p;
   const targets=this.bugs.filter(a=>!a.catch&&!a.dead&&(!a.origin||a.age>.91)&&dist(a,p.x,p.y+1)<9.4)
     .sort((a,b)=>dist(a,p.x,p.y+1)-dist(b,p.x,p.y+1));
   const aim=targets[0];
   if(aim&&k.fire&&!p.spraying){
     if(Math.abs(aim.x-p.x)>.15)p.face=Math.sign(aim.x-p.x);
     p.aim=clamp(Math.atan2(aim.y-p.y-.99,Math.abs(aim.x-p.x)),-.62,.82);
   }else p.aim=p.spraying?Math.atan2(1.65-p.y-1,this.distance):0;
   if(k.fire&&!p.spraying&&p.reload<=0&&p.stun<=0){
     p.reload=.48-.025*this.power;
     this.effect('shoot',p.x+p.face,p.y+1);
     for(let i=0;i<this.power;i++){
       const target=targets[i], angle=i===0?p.aim:i===1?.36:-.26;
       this.shots.push({x:p.x+p.face*.87,y:p.y+1+Math.sin(p.aim)*.46,age:0,target,
         vx:p.face*13*Math.cos(angle),vy:13*Math.sin(angle),i});
     }
   }
   for(const s of this.shots){
     s.age+=dt;
     let a=s.target;
     if(a&&(a.catch||a.dead||!this.bugs.includes(a)))a=s.target=null;
     if(a){
       const d=Math.max(.2,dist(a,s.x,s.y)),v=14/d;
       s.vx=v*(a.x-s.x);s.vy=v*(a.y-s.y);
     }
     s.x+=dt*s.vx;s.y+=dt*s.vy;
     if(!a)a=targets.find(b=>!b.catch&&dist(b,s.x,s.y)<.23+.46*b.size);
     if(a&&!a.catch&&dist(a,s.x,s.y)<.27+.54*a.size){
       s.age=2;
       if(a.guarded){this.effect('hit',a.x,a.y);continue;}
       a.hits--;a.flash=.16;
       if(a.hits<=0){
         a.catch=.001;
         this.effect('trap',a.x,a.y);
         this.once('catch_tip','Skynda dig och rör vid bubblan innan den spricker!',3.6);
       }
       else this.effect('hit',a.x,a.y);
     }
   }
   this.shots=this.shots.filter(s=>s.age<.81);
 }
 tick(dt,k){
   if(this.finished)return;
   this.time+=dt;this.banner-=dt;
   if(this.ending>0){
     this.p.spraying=false;this.ending-=dt;
     if(this.ending<=0)this.finished=true;
     return;
   }
   if(this.revive>0){
     this.revive-=dt;
     if(this.revive<=0)this.respawn(true);
     return;
   }
   for(const pad of this.level.pads)if(pad.kind==='lift')pad.y=pad.base+Math.sin(this.time*1.67+pad.id)*.84;
   this.p.spraying=false;
   this.move(dt,k);if(this.revive>0)return;
   this.fight(dt,k);this.enemies(dt);this.shoot(dt,k);
 }
}

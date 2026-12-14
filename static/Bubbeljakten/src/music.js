const notes=[0,2,4,7,9,12,14,16,19];
const phrase=[2,4,5,-1,7,5,4,-1,3,-1,4,2,1,-1,-1,-1,0,2,4,3,-1,-1,1,-1,3,2,1,0,-1,-1,-1,-1];
const hz=n=>220*Math.pow(2,n/12);
export class Music{
 enabled=true;
 unlock(){
   if(!window.AudioContext)return;
   if(!this.ctx){
     this.ctx=new AudioContext();this.master=this.ctx.createGain();this.master.connect(this.ctx.destination);
     this.master.gain.value=this.enabled?.59:0;
     this.delay=this.ctx.createDelay();this.delay.delayTime.value=.244;
     const echo=this.ctx.createGain();echo.gain.value=.18;this.delay.connect(echo);echo.connect(this.master);
     this.index=0;this.next=0;
   }
   if(this.ctx.state==='suspended')this.ctx.resume().catch(()=>{});
 }
 toggle(){
   this.enabled=!this.enabled;this.unlock();
   if(this.master)this.master.gain.setTargetAtTime(this.enabled?.59:0,this.ctx.currentTime,.015);
 }
 note(start,end,seconds,volume,type='sine',offset=0){
   if(!this.ctx||!this.enabled)return;
   const c=this.ctx,t=c.currentTime+offset;
   const osc=c.createOscillator(),gain=c.createGain();
   osc.type=type;osc.frequency.setValueAtTime(start,t);osc.frequency.exponentialRampToValueAtTime(end,t+seconds*.85);
   gain.gain.setValueAtTime(.0001,t);gain.gain.exponentialRampToValueAtTime(volume,t+.012);gain.gain.exponentialRampToValueAtTime(.0001,t+seconds);
   osc.connect(gain);gain.connect(this.master);if(seconds>.39)gain.connect(this.delay);
   osc.start(t);osc.stop(t+seconds+.008);
 }
 tick(area){
   if(!this.ctx||!this.enabled||this.ctx.currentTime<this.next)return;
   const n=this.index++%64, boss=area===3;
   const root=[0,3,-3,-5][area],tune=phrase[(n+(area===1?8:0))%32];
   this.next=this.ctx.currentTime+(boss?.196:.266);
   if(n%4===0){
     const f=hz(root+([0,-3,-5,-5,0,-3,2,-5][n>>3])-12);
     this.note(f,f,.98,.109,'triangle');this.note(f*1.5,f*1.5,.57,.047,'sine',.083);
   }
   if(tune>=0&&(n<32||n%2===0)){
     const f=hz(root+notes[tune]+(n>=32?0:12));
     this.note(f*1.011,f,.63,.057);this.note(f*2,f*2,.24,.013,'triangle');
   }
   if(boss&&n%2===0)this.note(115,37,.241,.15);
 }
 effect(name){
   const t=(...p)=>this.note(...p),r=1+Math.random()*.15;
   switch(name){
    case 'jump':t(205,494,.161,.079);break;
    case 'double':case 'spring':t(385,927,.24,.105);break;
    case 'shoot':t(334*r,714*r,.082,.063);break;
    case 'hit':case 'trap':t(234*r,978*r,.151,.117);break;
    case 'pop':t(862*r,275*r,.074,.142);t(1136*r,1536*r,.105,.044,'sine',.037);break;
    case 'escape':t(420,165,.19,.14,'sawtooth');break;
    case 'hurt':t(187,49,.31,.248,'triangle');break;
    case 'coin':t(875*r,886*r,.18,.103);t(1318*r,1318*r,.215,.056,'sine',.052);break;
    case 'lock':case 'hatch':case 'spit':t(152,72,.307,.155,'triangle');break;
    case 'thump':t(129,29,.46,.43);break;
    case 'spritz':if(Math.random()<.14)t(2395*r,1333,.083,.013,'triangle');break;
    case 'open':case 'phase':case 'upgrade':case 'start':case 'heal':case 'won':
      (name==='won'?[0,4,7,9,7,12,16,19,24]:[0,4,7,12]).forEach((n,i)=>t(hz(n+12),hz(n+12),.583,.106,'triangle',i*.102));break;
   }
 }
}

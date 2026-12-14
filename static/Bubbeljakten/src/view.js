import * as T from 'three';
import {group,oval,cyl,mesh,light,glow,shade,bubble,PI,TAU,seed,haloTexture} from './craft.js';
import {fox,insect,queen} from './puppets.js';
import {Stage} from './stage.js';
import {clamp,WIDE} from './course.js';

const pastel=[0xffd865,0xff85ad,0x68fff4,0xfff8d7,0x9ffffe];
const mist=[0xcdff9a,0x70ffde,0xeaffe0];
const dark=[0xf62361,0xaf44ec,0xff5d92];
const bright=[0xffca27,0xfff2a0,0xffec58];

class Effects{
 constructor(scene){
   this.pool=[];this.pieces=[];this.bursts=[];
   this.root=group(scene);
   this.geo=new T.SphereGeometry(1,7,5);
   this.line=new T.TorusGeometry(1,.032,5,36);
   this.mat=new T.MeshBasicMaterial({color:0xffffff});
   this.batch=new T.InstancedMesh(this.geo,this.mat,500);this.batch.frustumCulled=false;scene.add(this.batch);
   this.obj=new T.Object3D();this.col=new T.Color();
 }
 add(x,y,z,dx,dy,dz,r,c,life=.5,fall=7){this.pieces.push({x,y,z,dx,dy,dz,r,c,life,total:life,fall})}
 burst(x,y,c,n=10,s=3,bounce=false){
   for(let i=0;i<n;i++){
     let a=Math.random()*TAU,d=s*(.25+Math.random());
     this.add(x,y,.4,Math.cos(a)*d,Math.sin(a)*d+(bounce?s:0),Math.random()*1.7,.038+Math.random()*.086,c[i%c.length],.38+Math.random()*.49,bounce?14:5);
   }
 }
 ring(x,y,r,color){
   const a=this.pool.pop()||mesh(this.root,this.line,new T.MeshBasicMaterial({transparent:true,depthWrite:false}));
   a.position.set(x,y,.53);a.material.color.setHex(color);a.visible=true;
   this.bursts.push({a,r,age:0});
 }
 event(name,x,y,u,v){
   if(name==='spritz'){
     const d=.315+Math.random()*.22;
     this.add(x+.14,y+.36,.51,(u-x)/d,(v-y-.36)/d+(Math.random()-.5)*3.54,(Math.random()-.5)*2,
       .065+Math.random()*.121,mist[Math.floor(Math.random()*3)],d+.07,0);
   }else if(name==='pop'||name==='open'||name==='double'){
     this.ring(x,y,name==='open'?2.63:1.04,0x9afffa);this.burst(x,y,pastel,name==='open'?34:16);
   }else if(name==='escape'){
     this.ring(x,y,1.15,0xff5d92);this.burst(x,y,dark,14,2.8);
   }else if(name==='upgrade'||name==='phase'){
     this.ring(x,y,3.8,0xffebab);this.burst(x,y,pastel,name==='phase'?97:43,6,true);
   }else if(name==='coin'||name==='heal'||name==='return')this.burst(x,y,bright,8,2);
   else if(['hurt','hatch','thump','hit'].includes(name))this.burst(x,y,dark,13,2.4);
   else if(['land','jump','spring'].includes(name))this.burst(x,y,[0xffedb5],5,1.077,true);
 }
 draw(dt){
   let i=0;
   for(const a of this.pieces){
     a.life-=dt;if(a.life<=0||i>=500)continue;
     a.dy-=dt*a.fall;a.x+=dt*a.dx;a.y+=dt*a.dy;a.z+=dt*a.dz;
     this.obj.position.set(a.x,a.y,a.z);
     this.obj.scale.setScalar(a.r*Math.min(1,2.3*a.life/a.total));this.obj.updateMatrix();
     this.batch.setMatrixAt(i,this.obj.matrix);this.batch.setColorAt(i++,this.col.setHex(a.c));
   }
   this.batch.count=i;
   if(i){this.batch.instanceMatrix.needsUpdate=true;this.batch.instanceColor.needsUpdate=true}
   this.pieces=this.pieces.filter(a=>a.life>0);
   for(const b of this.bursts){
     b.age+=dt;
     if(b.age>=.33){b.a.visible=false;this.pool.push(b.a)}
     else{b.a.scale.setScalar(b.r*(.28+2.25*b.age));b.a.material.opacity=1-b.age/.33}
   }
   this.bursts=this.bursts.filter(a=>a.age<.33);
 }
}
export class View{
 constructor(canvas,backgrounds){
   this.renderer=new T.WebGLRenderer({canvas,alpha:true,antialias:true,powerPreference:'high-performance'});
   this.scene=new T.Scene();this.cam=new T.PerspectiveCamera(33,1,.1,75);
   this.bg=backgrounds;
   const scene=this.scene;
   const key=new T.DirectionalLight(0xffe6be,2.14);key.position.set(-5,9,5);
   const rim=new T.DirectionalLight(0xffdf8d,2.9);rim.position.set(1,3,-4);this.rim=rim;
   const fill=new T.HemisphereLight(0xfff4e3,0xdcabb6,1.53);
   scene.add(key,rim,fill);
   this.stage=new Stage(scene);this.hero=fox();this.queen=queen();
   scene.add(this.hero.root,this.queen.root);
   this.fx=new Effects(scene);this.cx=0;this.cy=0;this.jolt=0;
   this.pools={};this.indices={};
   this.rnd=seed(98753);
   const pts=[];
   for(let i=0;i<197;i++)pts.push(this.rnd()*38-19,this.rnd()*14-4,this.rnd()*8-5);
   const geo=new T.BufferGeometry();geo.setAttribute('position',new T.Float32BufferAttribute(pts,3));
   this.dust=new T.Points(geo,new T.PointsMaterial({color:0xffebb2,transparent:true,blending:T.AdditiveBlending,opacity:.85,map:haloTexture([[0,'#fff'],[.224,'#ffffffaa'],[1,'#ffffff00']]),size:.149,depthWrite:false}));
   scene.add(this.dust);this.pts=pts;
   this.resize();
 }
 resize(){
   const w=this.renderer.domElement.clientWidth,h=this.renderer.domElement.clientHeight;
   this.aspect=w/h;
   this.renderer.setPixelRatio(Math.min(window.devicePixelRatio||1,1.65,2050/w));
   this.renderer.setSize(w,h,false);
   this.cam.aspect=w/h;this.cam.updateProjectionMatrix();
 }
 take(k,make){
   const index=this.indices[k]||0;this.indices[k]=index+1;
   const list=this.pools[k]||(this.pools[k]=[]);
   if(!list[index]){
     const v=make();this.scene.add(v.root||v);list.push(v);
   }
   const o=list[index];(o.root||o).visible=true;return o;
 }
 shadow(g,x,y,w){
   let h=-10;
   for(const a of g.level.pads)if(a.x-.22<=x&&a.x+a.w+.22>=x&&a.y<=y+.059)h=Math.max(h,a.y);
   if(y-h>5||h===-10)return;
   const s=this.take('shadow',()=>shade(this.scene,1,1));
   s.position.set(x+.063,h+.043,0);s.scale.set(w*1.94,w*1.012,1);s.material.opacity=.85/(1+(y-h)*.68);
 }
 event(name,...args){
   this.fx.event(name,...args);
   if(name==='hurt'||name==='thump'||name==='phase')this.jolt=name==='phase'?.31:.127;
 }
 draw(g,dt){
   const t=g.time,p=g.p,act=Math.min(2,g.area),w=g.round?Math.max(20.64,11.44*this.aspect):Math.max(16.85,10.75*this.aspect);
   const d=w/this.aspect/(2*Math.tan(33*PI/360));
   let tx=g.round?g.gate.x+WIDE/2:p.x+Math.min(w*.189,4.27);
   if(p.platform||this.current!==g)this.baseY=Math.max(0,p.y);
   let rise=clamp(Math.max(this.baseY*.51,p.y-2.85),0,6.7);
   let ty=(g.round?3.11:2.99+rise)+(w/this.aspect-10.75)*.14;
   if(this.current!==g){this.cx=tx;this.cy=ty;this.current=g;this.fx.draw(4);this.jolt=0}
   const ease=1-Math.exp(-dt*6.6);
   this.cx+=(tx-this.cx)*ease;this.cy+=(ty-this.cy)*(1-Math.exp(-dt*4.38));this.jolt*=Math.exp(-dt*9.1);
   const x=this.cx+Math.cos(t*121)*this.jolt,y=this.cy+Math.sin(t*78)*this.jolt;
   this.cam.position.set(x,y+d*.207,d*.9784);this.cam.lookAt(x,y,0);
   this.rim.color.setHex(act===2?0x88dfff:0xffde8b);
   for(let i=0;i<3;i++){
     const a=this.bg[i];a.style.opacity=+(i===act);
     if(i===act)a.style.transform='translate3d('+(-6.5-6.37*Math.sin(x*.042))+'%,'+(-5+clamp((y-3)*1.12,-4.6,4.6))+'%,0)';
   }
   const positions=this.dust.geometry.attributes.position;
   for(let j=0;j<this.pts.length;j+=3){
     const u=this.pts[j]+Math.sin(t*.92+j)*.5;
     positions.setXYZ(j/3,x+((u-x*.68+1900)%38)-19,this.pts[j+1]+Math.sin(t*1.35+j)*.507,this.pts[j+2]);
   }
   positions.needsUpdate=true;this.dust.frustumCulled=false;
   this.indices={};this.stage.draw(g,x);
   this.hero.pose(g,t);this.shadow(g,p.x,p.y,1.56);
   for(const a of g.bugs){
     if(Math.abs(a.x-x)>15||a.age<0)continue;
     const o=this.take(a.kind,()=>insect(a.kind));o.update(a,t);
     this.shadow(g,a.x,a.y,a.size*1.31);
   }
   for(const s of g.shots){
     const obj=this.take('shot',()=>bubble(null,0,0,0,1));
     obj.position.set(s.x,s.y+Math.sin(s.age*11)*.064,.341);
     obj.scale.setScalar((.251+.305*s.age)*clamp((.81-s.age)*9,.01,1));
   }
   for(const a of g.danger){
     const v=this.take('warning',()=>{
       const o=group();oval(o,light(0xff3869),0,0,0,.235);
       glow(o,0xff2456,0,0,.19,1.823,.91);
       for(let i=0;i<8;i++)cyl(o,light(0xff85a1),Math.sin(i*TAU/8)*.21,Math.cos(i*TAU/8)*.21,0,.134,.34,.004,7).rotation.z=-i*TAU/8;
       return o;
     });
     v.position.set(a.x,a.y,.43);v.rotation.z=t*6;v.scale.setScalar(a.wave?1.41:1);
     if(dt>0)this.fx.add(a.x,a.y,.47,1,1,0,.114,0xff4466,.27);
   }
   const pulse=g.boss?g.boss.pulse:g.next>=3&&g.round?g.round.pulse:4;
   if(pulse<.94&&!g.exposed&&!g.ending){
     const warn=this.take('flash',()=>glow(this.scene,0xff194b,0,0,0,4.75));
     warn.position.set(g.boss?g.boss.x-1:g.gate.end-.33,.72,.91);
     warn.material.opacity=.73+.267*Math.sin(t*20);
   }
   this.queen.root.visible=!!g.boss&&!g.finished;
   if(g.boss){this.queen.update(g,t);this.shadow(g,g.boss.x,0,4)}
   for(const [k,list] of Object.entries(this.pools))for(let i=this.indices[k]||0;i<list.length;i++)(list[i].root||list[i]).visible=false;
   this.fx.draw(dt);
   this.renderer.render(this.scene,this.cam);
 }
}

import * as T from 'three';
import {RoundedBoxGeometry} from '../vendor/RoundedBoxGeometry.js';
import {PI,TAU,group,oval,cyl,box,torus,rope,bake,mesh,light,shine,glow,bubble,patch,shade,canvas,seed,geometry} from './craft.js';
import {bottle,blower} from './puppets.js';
import {LEDGE_DEPTH} from './course.js';

const knit=canvas(256,256,(c,w,h)=>{
 c.fillStyle='#665950';c.fillRect(0,0,w,h);
 const r=seed(91);c.lineCap='round';
 for(let j=-1;j<10;j++)for(let i=-1;i<10;i++){
   for(let s of [-1,1]){
     let x=i*32+16,y=j*32;
     for(let [width,col] of [[15,'#504949'],[13,'#99918a'],[11,'#ccc4bb'],[7,'#eee9df'],[3,'#fcf8f2']]){
       c.strokeStyle=col;c.lineWidth=width;c.beginPath();c.moveTo(x+2*s,y+30);c.quadraticCurveTo(x+13*s,y+18,x+10*s,y+2);c.stroke();
     }
   }
 }
 for(let i=0;i<19000;i++){
   let x=r()*w,y=r()*h;c.strokeStyle=r()<.5?'#fff5':'#3925222b';c.lineWidth=.85;c.beginPath();c.moveTo(x,y);c.lineTo(x+5*r()-2.5,y+5*r());c.stroke();
 }
});
const set=[
 {top:0x91bc3c,edge:0x547324,base:0x8c4c34,leaf:0x1e7560,bright:0x8aaf25,cap:0xf33632},
 {top:0x1cc1ad,edge:0x105764,base:0xa1453b,leaf:0x278e73,bright:0xe7981b,cap:0xec5952},
 {top:0x5987c7,edge:0x413773,base:0x50335b,leaf:0x13526c,bright:0x379f9c,cap:0x9b45e1}
];
const yarn=new Map();
function jumper(parent,color,x,y,z,w,h,d,r,scale=1){
 const geo=geometry('knit'+[w,h,d,r,scale],()=>{
   const a=new RoundedBoxGeometry(w,h,d,2,r),uv=a.attributes.uv;
   for(let i=0;i<uv.count;i++){
     const side=Math.floor(3*i/uv.count);
     uv.setXY(i,uv.getX(i)*(side===0?d:w)*scale,uv.getY(i)*(side===1?d:h)*scale);
   }
   return a;
 });
 if(!yarn.has(color)){
   const m=new T.MeshPhongMaterial({color,map:knit,specular:0x110e0c,shininess:3});
   m.onBeforeCompile=s=>{
     s.vertexShader='varying vec3 positionInSet;\n'+s.vertexShader.replace('#include <project_vertex>','#include <project_vertex>\npositionInSet=(modelMatrix*vec4(transformed,1.)).xyz;');
     s.fragmentShader='varying vec3 positionInSet;\n'+s.fragmentShader.replace('#include <opaque_fragment>',`
       vec3 p=positionInSet;
       float f=p.x*.91+p.z*.55;
       float dapple=sin(f)+.52*cos(2.48*f+p.z)+.23*sin(5.78*f-2.4*p.z);
       outgoingLight*=mix(vec3(.64,.73,.86),vec3(1.37,1.238,1.),smoothstep(-1.28,1.4,dapple));
       outgoingLight*=1.-.39*smoothstep(.3,1.4,p.z)*max(0.,normal.z);
       #include <opaque_fragment>`);
   };
   yarn.set(color,m);
 }
 return mesh(parent,geo,yarn.get(color),x,y,z);
}
function plant(p,pal,r,flower){
 const o=group(p);
 for(let i=-2;i<=2;i++){
   const a=group(o,0,0,i*.05);
   a.rotation.z=i*.48+.21*r();
   const h=.29+r()*.429;
   oval(a,i%2?pal.leaf:pal.bright,0,h*.79,0,h*.38,h,.079,10);
   oval(a,0xd3c645,0,h*.79,.083,.013,h*.73,.015,7);
 }
 if(flower){
   for(let j=0;j<2;j++){
     const s=group(o,.22*j,.11,.15);
     s.rotation.z=.51-j*.84;
     cyl(s,pal.leaf,0,.43,0,.036,.86);
     for(let i=0;i<6;i++)oval(s,j?0xff5642:0xfff0c1,.193*Math.sin(i*TAU/6),.86+.193*Math.cos(i*TAU/6),0,.099,.156,.095,9).rotation.z=-i*TAU/6;
     oval(s,0xffac20,0,.866,.089,.129);
   }
 }
 return bake(o);
}
function mushroom(p,pal){
 const o=group(p);o.rotation.z=.152;
 cyl(o,0xffdea6,0,.43,0,.222,.987,.132);
 oval(o,0xffe6c6,0,.87,0,.585,.157,.581);
 const cap=mesh(o,new T.SphereGeometry(.65,20,10,0,TAU,0,PI/2),pal.cap,0,.92,0);
 cap.scale.y=.74;
 for(let j=0;j<7;j++){
   const a=TAU*j/7;
   oval(o,0xfff0c3,.531*Math.cos(a),1.166,.531*Math.sin(a),.094,.092,.096,9);
 }
 oval(o,0xffefb4,.034,1.391,.054,.157,.035,.161);
 for(let i=0;i<22;i++){
   const a=TAU*i/22;
   oval(o,0xffb345,.639*Math.cos(a),.976,.639*Math.sin(a),.051,.016,.018,8).rotation.y=-a+PI/2;
 }
 return bake(o);
}
function thread(p,c){
 const o=group(p);
 for(let y of [.103,1.523])cyl(o,0xd6945e,0,y,0,.683,.197,.683,24);
 cyl(o,c,0,.8,0,.544,1.3);
 for(let j=0;j<13;j++)torus(o,c,0,.251+j*.091,0,.54,.07).rotation.x=PI/2+.065*Math.sin(j*23);
 return bake(o);
}
function sign(p,up=false){
 const o=group(p);
 box(o,0x844533,0,.86,0,.208,1.98,.241,.043).rotation.z=-.106;
 box(o,0x744024,.026,1.42,.113,1.76,.94,.27,.11);
 box(o,0xb05d2e,.026,1.497,.151,1.77,.91,.26,.116);
 const arrow=group(o,.02,1.506,.327);arrow.rotation.z=up?PI/2:.071;
 const yellow=light(0xffdf70);
 box(arrow,yellow,-.076,0,0,.97,.181,.07);
 for(let s of [-1,1])box(arrow,yellow,.29,.118*s,.002,.574,.182,.092).rotation.z=-s*.669;
 for(let s of [-1,1])oval(o,shine(0xffc270),s*.665+.028,1.81,.274,.056);
 return bake(o);
}
function padModel(a,pal){
 const o=group(),w=a.w,x=w/2,land=a.kind==='land'||a.kind==='arena',deep=land?8:1.04;
 if(a.kind==='ledge'){
   jumper(o,pal.base,x,-LEDGE_DEPTH/2,0,w-.12,LEDGE_DEPTH,2.38,.118,.72);
   jumper(o,pal.edge,x,-.242,0,w-.03,.252,2.557,.09,.82);
   jumper(o,pal.top,x,-.129,0,w,.302,2.66,.117,.68);
   for(let j=.24;j<w-.09;j+=.285)oval(o,0xffec9c,j,-.165,1.33,.025,.081,.018,8).rotation.z=-.51;
   return bake(o);
 }
 const lift=a.kind==='lift',spring=a.kind==='spring',top=spring?0xff5541:lift?0xffb539:pal.top;
 const ends=group(o);
 jumper(ends,pal.base,x,-.36-deep/2,0,w-.12,deep,2.38,.18,.55);
 jumper(ends,pal.edge,x,-.431,0,w-.03,.442,2.557,.139,.82);
 jumper(ends,top,x,-.198,0,w,.44,2.66,.182,.68);
 for(let j=.24;j<w-.09;j+=.285){
   oval(ends,0xffec9c,j,-.269,1.33,.025,.102,.018,8).rotation.z=-.51;
   if(land)oval(ends,pal.edge,j,-.554,1.213,.175,.183+.08*Math.sin(j*6),.076,9);
 }
 for(let j=.33;j<w-.1;j+=.367)oval(ends,0xe29d5e,j,-1.119,1.198,.123,.021,.022,8).rotation.z=.04*Math.sin(j);
 if(land)for(let j=1.44;j<w-.67;j+=3.81){
   patch(ends,j,-1.952+.296*Math.cos(j),1.229,.321,j%2<1?pal.leaf:0xe4783a).rotation.z=j;
 }
 if(spring){
   for(let j=-1;j<=1;j++)for(let s of [-1,1])box(ends,0xfff2ae,x*1.5+j*.84+s*.124,-.795,1.305,.37,.09,.07).rotation.z=-.64*s;
 }
 bake(ends);
 return o;
}
function gate(){
 const root=group(),o=group(root);
 for(let s of [-1,1]){
   const h=s>0?4.7:4.15;
   cyl(o,0x4c213e,s*.317,h/2,-.53,.129,h,.223,12).rotation.z=-.051*s;
   oval(o,0x922e66,s*.425,h,-.53,.266);
   for(let j=0;j<10;j++)box(o,0x751969,s*.334,j*.427+.255,-.49,.42,.202,.388).rotation.z=.418*s;
 }
 for(let j=0;j<8;j++)rope(o,j%2?0xa6338c:0x4f1858,[[-.6,.38+j*.43,-.35],[-.038,.644+j*.42,-.104],[.54,.8+j*.42,-.4]],.09);
 oval(o,0x2d0e37,0,2.33,-.18,.74,.698,.375);
 for(let s of [-1,1])oval(o,light(0xff386a),s*.262,2.39,.211,.204,.082,.051).rotation.z=.42*s;
 bake(o);
 glow(root,0xff0066,0,2.39,.286,2.8,.7);
 return root;
}
function flag(){
 const o=group();
 cyl(o,0x865035,0,1.47,0,.062,3);oval(o,shine(0xffcb43),0,3.029,0,.128);
 box(o,0x009d9b,.585,2.391,0,1.132,.834,.092);
 patch(o,.616,2.411,.079,.218);
 return bake(o);
}
function hanging(pal,n){
 const o=group(),r=seed(3741+n*11);
 rope(o,pal.leaf,[[-5.5,.51,0],[-3.4,-.54,0],[-.12,-1.31,0],[3.3,-.67,0],[5.41,.63,0]],.045);
 for(let i=0;i<13;i++){
   const x=(i-6)*.788,y=-1.291+x*x*.061;
   const a=group(o,x,y,0);
   a.rotation.z=x*.12+r()*.4-.2;
   if(n===1){
     const hue=[0xeb7153,0xfcac28,0x087472,0xf6d697][i%4];
     cyl(a,hue,0,-.478,0,.026,1.071,.41,3).scale.z=.11;
     box(a,0xf8d49f,0,-.025,.062,.61,.077,.056);
   }else if(i%3===0){
     const h=.448+r();
     cyl(a,0x65402f,0,-h/2,0,.029,h);
     cyl(a,0x926031,0,-h,0,.123,.14);
     oval(a,light(n===2?0xa9ffff:0xffe491),0,-h-.189,0,.18,.233,.18);
   }else{
     const leaf=group(a,0,-.06,0);leaf.rotation.z=i%2?.54:-.54;
     oval(leaf,i%2?pal.leaf:pal.bright,0,-.45,0,.281,.634,.08);
     oval(leaf,0xe1b664,0,-.407,.074,.022,.49,.017);
   }
 }
 bake(o);
 o.children.forEach(c=>{c.material=c.material.clone();c.material.transparent=true;c.material.opacity=.8});
 return o;
}
function item(k){
 const o=group();
 if(k==='spray'){const v=bottle(o);v.scale.setScalar(1.37)}
 else {const v=blower(o);v.scale.setScalar(1.43);v.position.x=-.14;v.rotation.z=.34}
 bubble(o,0,0,0,1.03);glow(o,0xffde47,0,0,-.61,4,.93);
 return o;
}
const prototypes=new Map();
function prefab(id,make){
 if(!prototypes.has(id))prototypes.set(id,make());
 return prototypes.get(id).clone();
}
export class Stage{
 constructor(scene){
   this.stage=group(scene);this.objects=new Map();this.current=null;
 }
 object(data,make,x,y,z){
   let a=this.objects.get(data);
   if(!a){a=make();this.objects.set(data,a);this.stage.add(a)}
   a.position.set(x,y,z);a.visible=true;return a;
 }
 terrain(a){
   const zone=Math.min(2,Math.floor(a.section/4)),pal=set[zone],rand=seed(5787+a.id*5523);
   const p=prefab('pad'+zone+a.w+a.kind,()=>padModel(a,pal));
   if(a.w>=5){
     for(let i=.43;i<a.w-.3;i+=.8+1.54*rand()){
       const n=Math.floor(rand()*3);
       const m=prefab('plant'+zone+n,()=>plant(null,pal,seed(n+325),n===2));
       m.position.set(i,.007,-.98);m.scale.setScalar(.54+.5*rand());p.add(m);
       shade(p,1.46,.74).position.set(i,.035,-.899);
     }
     if(a.id===0||rand()>.42){
       const m=prefab('prop'+zone,()=>zone===1?thread(null,pal.cap):mushroom(null,pal));
       m.position.set(a.id===0?4.18:a.w-.985,-.114,-1.1);m.scale.setScalar(1.43);p.add(m);
       const v=m.clone();v.position.x-=.953;v.scale.setScalar(.8);v.rotation.z=-.208;p.add(v);
       shade(p,2.77,1.37).position.set(m.position.x-.23,.035,-.93);
     }
     if(a.kind!=='ledge')for(let j=0;j<2;j++){
       const m=prefab('plant'+zone+1,()=>plant(null,pal,rand,false));
       m.position.set(j?a.w-.75:.791,-.324,1.068);m.rotation.z=j?-1.17:1.4;m.scale.setScalar(.82);p.add(m);
     }
   }
   return p;
 }
 draw(g,cx){
   if(this.current!==g){this.current=g;this.stage.clear();this.objects.clear()}
   for(const v of this.objects.values())v.visible=false;
   const near=x=>Math.abs(x-cx)<17,t=g.time;
   for(const a of g.level.pads){
     if(!near(a.x+a.w/2)&&Math.abs(a.x+a.w/2-cx)>16+a.w/2)continue;
     let v=this.object(a,()=>this.terrain(a),a.x,a.y,0);
     if(a.bounce&&t-a.bounce<.5)v.scale.y=1+.088*Math.sin((t-a.bounce)*22);
   }
   for(const a of g.level.signs)if(near(a.x))this.object(a,()=>prefab('sign'+a.dir,()=>sign(null,a.dir===2)),a.x,a.y,-.89);
   for(const a of g.level.pins)if(near(a.x))this.object(a,()=>prefab('pins',()=>{
     const r=group();box(r,0x892449,0,.089,0,1.65,.179,.913);
     for(let j=-2;j<=2;j++)cyl(r,shine(0xff4162),j*.317,.374,0,.181,.622,.017,9);
     return bake(r);
   }),a.x,a.y,0);
   for(const a of g.level.buttons)if(!a.got&&near(a.x)){
     const v=this.object(a,()=>prefab('button',()=>{
       const s=group();bake(patch(s,0,0,0,.277,0xffb114));
       glow(s,0xffda28,0,0,-.084,1.055,.695);return s;
     }),a.x,a.pad.y+a.dy+.085*Math.sin(3*t+a.x),.096);
     v.rotation.y=.56*Math.sin(t*2+a.x);v.rotation.z=.47*t+a.x;
   }
   for(const a of g.level.goods)if(!a.got&&near(a.x))this.object(a,()=>prefab(a.kind,()=>item(a.kind)),a.x,a.y+.15*Math.sin(t*3),0);
   for(const a of g.level.gates)if(near(a.x)){
     this.object(a,()=>prefab('flag',flag),a.x+.49,0,-1.264);
   }
   const zone=Math.min(g.area,2);
   if(!g.boss){
     const focus=cx*.68;
     for(let i=Math.floor(focus/23)-1;i<Math.floor(focus/23)+2;i++){
       const x=23*i+10-focus;
       if(Math.abs(x)>21)continue;
       const v=this.object('vine'+zone+'_'+i,()=>prefab('vine'+zone,()=>hanging(set[zone],zone)),cx+x,9.33+Math.cos(i*44)*1.12,-6);
       v.rotation.z=Math.sin(i*3.4)*.26+Math.sin(t*1.6+i)*.037;
     }
   }
   if(!g.boss&&near(g.gate.end)){
     const a=this.object('gate',()=>prefab('gate',gate),g.gate.end-.13,0,0);a.rotation.z=Math.sin(t*6)*.034;
   }
   // Clone only the nearby static scenery. All geometry and textures are shared.
   for(const [key,v] of this.objects)if(!v.visible){this.stage.remove(v);this.objects.delete(key)}
 }
}

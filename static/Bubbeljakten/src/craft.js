import * as T from 'three';
import {RoundedBoxGeometry} from '../vendor/RoundedBoxGeometry.js';
import {mergeGeometries} from '../vendor/BufferGeometryUtils.js';

export const PI=Math.PI,TAU=PI*2;
export function seed(n){return ()=>((n=(Math.imul(n,1664525)+1013904223)>>>0)/4294967296)}
const random=seed(324897);
export function canvas(w,h,draw){
 const c=document.createElement('canvas');c.width=w;c.height=h;
 draw(c.getContext('2d'),w,h);
 const tex=new T.CanvasTexture(c);tex.colorSpace=T.SRGBColorSpace;
 tex.wrapS=tex.wrapT=T.RepeatWrapping;tex.anisotropy=4;return tex;
}
const fuzz=canvas(256,256,(c,w,h)=>{
 c.fillStyle='#eeeeee';c.fillRect(0,0,w,h);
 for(let i=0;i<33000;i++){
   let x=random()*w,y=random()*h,a=random()*TAU,d=2+random()*11;
   c.strokeStyle=random()<.6?'#ffffffa8':'#4337413d';
   c.lineWidth=.38+random()*.72;c.beginPath();c.moveTo(x,y);
   c.quadraticCurveTo(x+Math.cos(a+.47)*d*.72,y+Math.sin(a+.47)*d*.72,x+Math.cos(a)*d,y+Math.sin(a)*d);
   c.stroke();
 }
});
const cache=new Map(),geos=new Map();
export function mat(color,type='wool'){
 if(color?.isMaterial)return color;
 const id=type+color;
 if(cache.has(id))return cache.get(id);
 let m;
 if(type==='light')m=new T.MeshBasicMaterial({color});
 else if(type==='wool'){
   m=new T.MeshPhongMaterial({color,map:fuzz,shininess:3,specular:0x151011});
   m.onBeforeCompile=s=>{
     s.fragmentShader=s.fragmentShader.replace('#include <opaque_fragment>',`
       float nap=pow(1.-abs(dot(normal,normalize(vViewPosition))),3.);
       outgoingLight+=nap*(.65*diffuseColor.rgb+vec3(.11,.075,.05))*smoothstep(-.7,.7,normal.y);
       #include <opaque_fragment>`);
   };
 }else m=new T.MeshPhongMaterial({color,shininess:57,specular:0x6a483d});
 cache.set(id,m);return m;
}
export const light=color=>mat(color,'light');
export const shine=color=>mat(color,'shine');
export function group(parent,x=0,y=0,z=0){
 const m=new T.Group();m.position.set(x,y,z);parent?.add(m);return m;
}
export function mesh(parent,g,m,x=0,y=0,z=0){
 const obj=new T.Mesh(g,mat(m));obj.position.set(x,y,z);parent?.add(obj);return obj;
}
export function geometry(key,make){
 if(!geos.has(key))geos.set(key,make());return geos.get(key);
}
export function oval(o,m,x,y,z,w,h=w,d=w,n=14){
 const obj=mesh(o,geometry('s'+n,()=>new T.SphereGeometry(1,n,Math.ceil(n*.72))),m,x,y,z);
 obj.scale.set(w,h,d);return obj;
}
export function box(o,m,x,y,z,w,h,d,r=.08){
 return mesh(o,geometry([w,h,d,r].join(),()=>new RoundedBoxGeometry(w,h,d,2,r)),m,x,y,z);
}
export function cyl(o,m,x,y,z,r,h,top=r,n=16){
 return mesh(o,geometry('c'+[r,h,top,n].join(),()=>new T.CylinderGeometry(top,r,h,n)),m,x,y,z);
}
export function torus(o,m,x,y,z,r,t){
 return mesh(o,geometry('r'+[r,t].join(),()=>new T.TorusGeometry(r,t,8,24)),m,x,y,z);
}
export function rope(o,m,pts,t=.03){
 const curve=new T.CatmullRomCurve3(pts.map(p=>new T.Vector3(...p)));
 return mesh(o,new T.TubeGeometry(curve,Math.max(7,pts.length*3),t,6,false),m);
}
// Merge the rigid parts of a puppet limb or a prop. Moving joints stay separate.
export function bake(o){
 if(!o.children.length)return o;
 o.updateMatrixWorld(true);
 const inv=o.matrixWorld.clone().invert(), byMat=new Map();
 o.traverse(child=>{
   if(!child.isMesh)return;
   const g=(child.geometry.index?child.geometry.toNonIndexed():child.geometry.clone());
   g.applyMatrix4(new T.Matrix4().multiplyMatrices(inv,child.matrixWorld));
   if(!byMat.has(child.material))byMat.set(child.material,[]);
   byMat.get(child.material).push(g);
 });
 o.clear();
 for(const [m,gs] of byMat)mesh(o,gs.length===1?gs[0]:mergeGeometries(gs),m);
 return o;
}
export function haloTexture(stops){
 return canvas(128,128,c=>{
   const g=c.createRadialGradient(64,64,0,64,64,64);
   for(const [t,col] of stops)g.addColorStop(t,col);
   c.fillStyle=g;c.fillRect(0,0,128,128);
 });
}
const soft=haloTexture([[0,'#fff'],[.25,'#ffffffaa'],[.6,'#ffffff35'],[1,'#ffffff00']]);
const flat=new T.PlaneGeometry(1,1);
export function glow(parent,color,x,y,z,w,alpha=.7){
 const s=new T.Sprite(new T.SpriteMaterial({map:soft,color,opacity:alpha,transparent:true,blending:T.AdditiveBlending,depthWrite:false}));
 parent.add(s);s.position.set(x,y,z);s.scale.set(w,w,1);return s;
}
export function shade(parent,w,d){
 const s=mesh(parent,flat,new T.MeshBasicMaterial({map:soft,color:0x180d24,transparent:true,opacity:.7,depthWrite:false}));
 s.rotation.x=-PI/2;s.scale.set(w,d,1);return s;
}
export function patch(parent,x,y,z,r,color=0xffba24){
 const a=group(parent,x,y,z);
 cyl(a,shine(color),0,0,0,r,.26*r,r,24).rotation.x=PI/2;
 torus(a,shine(color),0,0,.15*r,r*.82,r*.11);
 for(let i of [-1,1])for(let j of [-1,1])oval(a,0x552d27,i*r*.25,j*r*.25,.135*r,.118*r,.118*r,.04*r,9);
 return a;
}
// Iridescent film with a see-through centre, a thin spectral rim and studio glints.
const film=new T.ShaderMaterial({
 transparent:true,depthWrite:false,vertexShader:`
 varying vec3 norm;
 void main(){norm=normalize(normalMatrix*normal);gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.);}
 `,fragmentShader:`
 varying vec3 norm;
 void main(){
   vec3 n=normalize(norm);
   float e=1.-abs(n.z);
   vec3 c=.54+.45*cos(9.*n.y+vec3(0.,2.1,4.2)+e*8.);
   c=mix(vec3(.4,.96,1.),c,.83);
   float shine=pow(max(0.,dot(n,normalize(vec3(-.57,.72,.47)))),32.)+
     pow(max(0.,dot(n,normalize(vec3(.44,-.76,.46)))),70.);
   c+=shine*.82+smoothstep(.72,.93,e)*.51;
   float w=pow(max(0.,dot(n,normalize(vec3(-.52,.62,.62)))),170.);
   gl_FragColor=vec4(c+w,clamp(.115+pow(e,1.25)*1.48+shine*.76+w,0.,1.));
 }`
});
export function bubble(parent,x,y,z,r){return oval(parent,film,x,y,z,r,r,r,32)}
// Tufts follow the ellipsoid normal. Warm fibres catch light at the silhouette.
export function nap(parent,x,y,z,w,h,d,color,count=850,len=.04){
 const pos=[],norm=[],uv=[];
 for(let i=0;i<count;i++){
   const a=random()*TAU,b=random()*2-1,q=Math.sqrt(1-b*b),u=Math.sin(a)*q,v=Math.cos(a)*q;
   const l=len*(.25+random()),r=.0075;
   pos.push(w*u-r*v,b*h,v*d+r*u,w*u+r*v,b*h,v*d-r*u,(w+l)*u+r*2,b*(h+l)+r,(d+l)*v);
   for(let j=0;j<3;j++){norm.push(u,b,v);uv.push(0,0)}
 }
 const g=new T.BufferGeometry();
 for(const [k,v,n] of [['position',pos,3],['normal',norm,3],['uv',uv,2]])g.setAttribute(k,new T.Float32BufferAttribute(v,n));
 const m=mat(color).clone();m.side=T.DoubleSide;
 return mesh(parent,g,m,x,y,z);
}

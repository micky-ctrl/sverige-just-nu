import * as T from 'three';
import {PI,TAU,group,oval,cyl,box,torus,rope,bake,mesh,light,shine,glow,bubble,patch,nap} from './craft.js';
const orange=0xff731c,cream=0xffedc4,brown=0x53242a,teal=0x0dc1bb,gold=0xffb415;
const glass=new T.MeshPhongMaterial({color:0xbfffff,transparent:true,opacity:.46,depthWrite:false,shininess:80});
const white=light(0xfff9df),red=light(0xff2961);
export function bottle(parent){
 const o=group(parent);
 cyl(o,shine(0xff6354),0,0,0,.26,.88,.26,24);
 cyl(o,0xffefb5,0,.02,0,.268,.49,.268,24);
 for(const y of [-.45,.46])cyl(o,shine(0xffd268),0,y,0,.273,.06);
 cyl(o,shine(0xfaf0da),0,.55,0,.23,.16,.135);
 box(o,shine(0x20b6a1),0,.675,0,.31,.16,.23,.05);
 for(const side of [-1,1]) oval(o,0x21775d,side*.048,0,.273,.057,.14,.026).rotation.z=side*-.6;
 return bake(o);
}
export function blower(parent){
 const o=group(parent);
 box(o,shine(teal),-.15,-.14,0,.2,.44,.19).rotation.z=-.23;
 oval(o,shine(0x00b8c5),0,0,0,.386,.216,.193,22);
 oval(o,shine(gold),0,0,.19,.084,.085,.032);
 cyl(o,shine(gold),.36,.018,0,.134,.21,.095).rotation.z=-PI/2;
 torus(o,shine(gold),.545,.025,0,.199,.051).rotation.y=PI*.38;
 cyl(o,shine(0xf7ba37),-.073,.201,0,.144,.064);
 oval(o,shine(0xfe5291),-.073,.313,0,.176,.153,.176);
 oval(o,glass,-.073,.36,0,.198,.203,.198);
 oval(o,white,-.131,.444,.157,.058,.032,.02);
 return bake(o);
}
function foxEar(parent,side){
 const e=group(parent,-.064,.343,.424*side);
 e.rotation.x=side*.37;
 // Rounded triangular ears, dark tips and a smaller cream inset.
 for(const [color,x,y,w,h,d] of [[brown,0,.336,.205,.41,.303],[orange,.012,.27,.217,.34,.335],[cream,.105,.264,.14,.256,.22]]){
   const geo=new T.SphereGeometry(1,18,14),p=geo.attributes.position;
   for(let i=0;i<p.count;i++){
     const s=1-.63*p.getY(i);p.setX(i,p.getX(i)*s);p.setZ(i,p.getZ(i)*s);
   }
   geo.computeVertexNormals();mesh(e,geo,color,x,y,0).scale.set(w,h,d);
 }
 return bake(e);
}
export function fox(){
 const root=group(),actor=group(root),body=group(actor,0,.49);
 const shirt=group(body);
 oval(shirt,orange,0,.26,0,.433,.53,.416,22);
 oval(shirt,cream,.219,.22,.11,.26,.409,.281);
 nap(shirt,0,.26,0,.43,.52,.412,orange,710);
 torus(shirt,teal,0,.58,0,.391,.12).rotation.x=PI/2;
 torus(shirt,0x008c9b,.008,.485,0,.396,.083).rotation.x=PI/2;
 for(let j=0;j<20;j++){
   const a=j*TAU/20;
   oval(shirt,teal,Math.cos(a)*.447,.553,Math.sin(a)*.447,.076,.114,.069,9).rotation.z=-.29;
 }
 patch(shirt,-.143,.539,.478,.128);
 bake(shirt);
 const scarf=group(body,-.26,.526,.29);
 for(const dy of [0,.12]){
   const len=.82+dy*1.35;
   rope(scarf,dy?teal:0x009baf,[[0,0,0],[-.35,dy-.04,.012],[-.61,dy-.2,0],[-len,dy-.13,.014]],.085);
   for(let j=-1;j<2;j++)oval(scarf,0x008c9b,-len-.07,dy-.122+j*.051,0,.106,.023,.024,8);
 }
 bake(scarf);
 const tail=group(actor,-.28,.444,-.07),fluff=group(tail,-.623,.389);
 fluff.scale.set(1.09,1.14,1.14);
 fluff.rotation.z=-.579;
 oval(fluff,orange,0,0,0,.73,.318,.305,20);
 oval(fluff,cream,-.489,0,0,.334,.27,.266,18);
 nap(fluff,0,0,0,.73,.322,.309,orange,900,.056);nap(fluff,-.49,0,0,.34,.27,.267,cream,570,.05);
 bake(fluff);
 const feet=[];
 for(const side of [-1,1]){
   const leg=group(actor,side*.125,.53,side*.204);
   oval(leg,orange,0,-.153,0,.151,.239,.168);
   oval(leg,brown,.039,-.359,0,.19,.177,.16);
   oval(leg,0x351b21,.087,-.409,0,.178,.113,.171);
   feet.push(bake(leg));
 }
 const head=group(body,.019,1.083), face=group(head);
 oval(face,orange,0,0,0,.613,.604,.804,32);
 nap(face,0,0,0,.614,.61,.812,orange,1850,.043);
 oval(face,cream,.255,-.196,0,.445,.382,.735,30);
 nap(face,.267,-.202,0,.445,.383,.726,cream,1060,.03);
 oval(face,brown,.694,-.22,0,.043,.082,.097);
 oval(face,0xff7466,.721,-.248,0,.022,.042,.063);
 for(const s of [-1,1]){
   oval(face,cream,.55,-.126,s*.222,.186,.158,.304,20).rotation.x=s*.31;
   oval(face,0xe9884d,.544,-.145,s*.47,.032,.057,.097).rotation.y=-s*.51;
   for(let j=0;j<2;j++){
     oval(face,cream,.132,-.184-j*.09,s*.626,.22,.123,.208,16).rotation.x=s*.35;
   }
 }
 oval(face,shine(0x221318),.75,-.071,0,.085,.08,.113,18);
 oval(face,white,.82,-.05,-.03,.009,.013,.021);
 bake(face);
 const eyes=[],ears=[];
 for(const s of [-1,1]){
   ears.push(foxEar(head,s));
   const eye=group(head,.528,.057,s*.34);
   oval(eye,shine(0x170f18),0,0,0,.133,.141,.129,20);
   oval(eye,white,.08,.058,.058,.027);
   oval(eye,white,.097,.012,.059,.011);
   eyes.push(bake(eye));
 }
 const arms=group(body,.23,.447,.29),sleeve=group(arms);
 oval(sleeve,orange,.079,-.054,.103,.25,.124,.125).rotation.z=.055;
 oval(sleeve,brown,.316,-.072,.125,.133,.119,.122);
 oval(sleeve,brown,.586,-.056,-.209,.121,.133,.115);
 bake(sleeve);
 const gun=blower(arms);gun.position.set(.531,.104,0);
 const can=bottle(arms);can.scale.setScalar(.674);can.position.set(.461,.062,0);can.rotation.z=-.28;
 const nozzles=[];
 for(const dy of [1,-1]){
   const n=torus(arms,shine(gold),1.032,.128+dy*.205,-.077,.133,.035);n.rotation.y=1.1;nozzles.push(n);
 }
 const wings=group(actor);
 const shield=bubble(wings,0,.08,0,.5);
 function pose(g,t){
   const p=g.p,speed=Math.min(1,Math.abs(p.vx)/5.45),w=p.walk,air=!p.platform;
   root.position.set(p.x,p.y,0);
   root.visible=!(g.revive>0)&&!(p.immune>0&&Math.floor(t*13)%3===1);
   actor.scale.x=p.face;actor.rotation.z=air?-.06*p.face:0;
   body.position.y=.49+Math.sin(t*4.3)*.024+(air?.055:Math.abs(Math.sin(w))*.081*speed);
   body.rotation.z=-speed*.091;
   tail.rotation.z=.1+Math.sin(t*5)*.11+speed*.28+(air?.19:0);
   scarf.rotation.z=.31-.52*speed+Math.sin(7*t)*.146;
   head.rotation.y=-1.047+speed*.144;
   head.rotation.z=.025+.032*Math.sin(t*3.2)+p.aim*.34;
   const blink=(t+.1)%3.06<.115;
   for(let i=0;i<2;i++){
     const s=i*2-1;
     feet[i].rotation.z=air?s*.55:Math.sin(w)*s*speed*.82;
     feet[i].position.y=.53+(air?.087:Math.max(0,Math.cos(w)*s)*speed*.115);
     eyes[i].scale.y=blink?.1:1;
     ears[i].rotation.x=s*(.38+.077*Math.sin(t*5+i)+speed*.13);
   }
   arms.rotation.z=p.aim+speed*.09;
   arms.position.x=.377-Math.max(0,p.reload-.28)*.32;
   arms.position.y=.414;
   gun.visible=!p.spraying;can.visible=p.spraying;
   nozzles.forEach((v,i)=>v.visible=!p.spraying&&g.power>i+1);
   shield.visible=air&&!p.extra&&p.vy>1;shield.scale.setScalar(.15+Math.max(0,p.vy)*.032);
 }
 return {root,pose};
}

function eyeSet(o,s,x,y,z,size=1){
 const e=group(o,x,y,s*z);e.rotation.x=-s*.46;e.rotation.y=-s*.48;e.scale.setScalar(size);
 oval(e,0x260d31,0,0,0,.11,.172,.209);
 oval(e,red,.062,0,0,.084,.136,.179);
 oval(e,light(0xffc7cf),.126,0,0,.041,.092,.057);
 oval(e,0x281232,.069,.12,0,.112,.053,.257);
}
function groundCritter(kind){
 const spider=kind==='p',root=group(),pose=group(root),body=group(pose);
 const dark=spider?0x251437:0x49271e, shell=spider?0x7143a7:0xb96831, accent=spider?0xec95f9:0xe9a258;
 oval(body,dark,-.27,-.015,0,spider?.53:.72,spider?.4:.24,spider?.42:.43,20);
 oval(body,shell,-.3,spider?.145:.11,0,spider?.49:.68,spider?.36:.18,spider?.39:.44,20);
 oval(body,dark,.37,.025,0,spider?.31:.28,spider?.26:.18,.30,18);
 const legs=[],feelers=[];
 for(const s of [-1,1]){
   if(spider){
     for(let j=0;j<4;j++)oval(body,red,.58-j*.045,.075+j*.059,s*(.092+j*.05),.058-j*.006,.061-j*.007,.052-j*.006,12);
     oval(body,accent,-.44,.38,s*.178,.16,.056,.084,12);
   }else{
     eyeSet(body,s,.565,.025,.173,.63);
     rope(body,dark,[[-.90,.13,s*.16],[-.64,.26,s*.08],[-.28,.29,s*.07],[.23,.20,s*.11]],.023);
     for(let j=0;j<3;j++)rope(body,accent,[[-.67+j*.24,.25,s*.20],[-.59+j*.24,.21,s*.34],[-.54+j*.24,.10,s*.42]],.024);
     const f=group(pose,.48,.12,s*.13);
     rope(f,accent,[[0,0,0],[.23,.27,s*.19],[.59,.41,s*.32],[.89,.33,s*.50]],.029);
     feelers.push(bake(f));
   }
   const count=spider?4:3;
   for(let j=0;j<count;j++){
     const spread=(j-(count-1)/2)*(spider?.31:.24);
     const leg=group(pose,.10+spread*.64,-.08,s*.24);
     rope(leg,dark,[[0,0,0],[spread*.65,spider?.28:.01,s*(spider?.33:.20)],[spread*1.38,-.50,s*(spider?.58:.31)]],spider?.054:.044);
     oval(leg,accent,spread*.65,spider?.28:.01,s*(spider?.33:.20),.065,.056,.061,10);
     legs.push({leg,phase:(j+(s===1?1:0))*PI});
   }
 }
 bake(body);
 const trapped=bubble(root,0,0,0,1.14);
 function update(a,t){
   root.position.set(a.x,a.y,.12);
   const arriving=a.origin?Math.min(1,Math.max(0,a.age*2.35)):1;
   const size=a.size*arriving*(a.catch?1-.48*a.catch:1);
   const crouch=spider&&a.windup&&!a.catch;
   pose.scale.set(a.face*size,size*(a.flash>0?.76:crouch?.65:1),size);
   pose.rotation.y=-a.face*.64;
   pose.rotation.z=a.catch?Math.sin(a.catch*13)*.38:spider&&a.attack&&!crouch?.12*a.face:0;
   pose.position.y=crouch?-.12:0;
   const fast=!spider&&(a.age+a.seed*.13)%1.65<.5;
   for(const {leg,phase} of legs)leg.rotation.z=Math.sin(t*(fast?32:17)+a.seed+phase)*(crouch?.1:.34);
   feelers.forEach((f,i)=>f.rotation.y=Math.sin(t*12+i*PI)*.18);
   trapped.visible=a.catch>0;
   trapped.scale.setScalar(a.size*(1.12+.043*Math.sin(t*13)));
 }
 return {root,update};
}

export function insect(kind){
 if(kind==='p'||kind==='r')return groundCritter(kind);
 const root=group(),pose=group(root),o=group(pose),beetle=kind==='b',fly=kind==='f',spit=kind==='q';
 const shell=beetle?0x9f214c:spit?0x247477:fly?0x6944ac:0x65317d;
 const skin=0x351845,tip=spit?light(0x73ffb6):red;
 oval(o,skin,-.146,0,0,.595,.452,.481,18);
 oval(o,shell,-.226,.114,0,.592,.435,.514,20);
 oval(o,skin,.344,.084,0,.41,.423,.503,18);
 nap(o,.34,.084,0,.413,.421,.505,skin,430,.059);
 if(beetle||spit){
   for(let j=0;j<3;j++)cyl(o,spit?0x46dfb3:0xffb66a,-.59+j*.298,.524-Math.abs(j-1)*.07,0,.141,.33,.017,9).rotation.z=.25;
 }
 for(const s of [-1,1]){
   eyeSet(o,s,.668,.098,.203);
   rope(o,skin,[[.399,.377,.173*s],[.443,.72,.291*s],[.68,.78,.39*s]],.04);
   oval(o,tip,.68,.78,.39*s,.066);
   for(let j=0;j<3;j++)oval(o,beetle?0xf66b46:0xad63be,-.55+j*.236,.215+.126*(j%2),s*(j===0?.406:.45),.075,.082,.045,10);
   cyl(o,0xffdfae,.66,-.158,.128*s,.005,.193,.077,8);
 }
 if(spit)torus(o,0x96ed99,.797,-.094,0,.12,.056).rotation.y=PI/2;
 bake(o);
 const legs=[],wings=[];
 for(const s of [-1,1]){
   for(let j=0;j<3;j++){
     const a=group(pose,(j-1)*.37,-.163,s*.266);
     rope(a,skin,[[0,0,0],[(j-1)*.155,-.028,s*.208],[(j-1)*.216,-.39,s*.33]],.057);
     oval(a,0x25142a,(j-1)*.216,-.389,s*.33,.115,.066,.082);
     legs.push(bake(a));
   }
   if(fly){
     const a=group(pose,-.12,.4,.19*s);
     oval(a,glass,-.115,.38,.27*s,.227,.585,.112,15).rotation.x=s*.55;
     rope(a,0xf9cbff,[[0,0,0],[-.23,.312,.18*s],[-.1,.832,.51*s]],.027);
     wings.push(a);
   }
 }
 glow(pose,0xff045c,.667,.107,.282,.96,.58);
 const shellBubble=bubble(root,0,0,0,1.03);
 function update(a,t){
   root.position.set(a.x,a.y,.12);
   const arriving=a.origin?Math.min(1,Math.max(0,a.age*2.35)):1;
   const size=a.size*arriving*(a.catch?1-.48*a.catch:1);
   pose.scale.set(a.face*size,size*(a.flash>0?.76:1),size);
   pose.rotation.y=-a.face*.64;
   pose.rotation.z=a.catch?Math.sin(a.catch*13)*.38:Math.sin(t*12+a.seed)*.039;
   pose.position.y=fly?Math.sin(t*10+a.seed)*.065:Math.abs(Math.cos(t*10+a.seed))*.047;
   legs.forEach((l,i)=>l.rotation.z=Math.sin(t*14+a.seed+i*PI)*.36);
   wings.forEach((v,i)=>v.rotation.x=(i*2-1)*(.49+Math.sin(t*39)*.67));
   shellBubble.visible=a.catch>0;
   shellBubble.scale.setScalar(a.size*(1.12+.043*Math.sin(t*13)));
 }
 return {root,update};
}

export function queen(){
 const root=group(),actor=group(root),body=group(actor),o=group(body);
 const dark=0x471933,rust=0xa9432a,rim=0xff9856;
 oval(o,dark,-.51,0,0,1.85,.929,1.014,28);
 for(let i=0;i<6;i++)oval(o,i%2?rust:0x702633,-1.89+i*.428,-.13,0,.418,.846-Math.abs(i-3)*.084,1.05-Math.abs(i-3)*.106,18);
 for(const s of [-1,1]){
   oval(o,0x9c3425,-.74,.47,s*.49,1.825,.644,.635,26).rotation.z=.23;
   for(let j=0;j<5;j++)rope(o,j%2?0x632035:0xeb7741,[[-2.25,.354-j*.076,.72*s],[-.9,.997-j*.19,(.78+j*.08)*s],[.44,.933-j*.093,.723*s]],.022);
 }
 oval(o,0x632038,.794,.442,0,1.087,1.092,1.168,28);
 oval(o,0xae4529,.69,1.076,0,.885,.675,1.09,24);
 torus(o,0xeca842,1.035,.52,0,1.072,.063).rotation.y=1.29;
 bake(o);
 const head=group(body,1.35,.431),mask=group(head);
 oval(mask,dark,.239,.122,0,.839,.883,1.06,22);
 oval(mask,0x351129,.751,-.294,0,.505,.438,.68,19);
 for(const s of [-1,1]){
   eyeSet(mask,s,.928,.237,.504,2.1);
   rope(mask,rim,[[.89,-.27,s*.632],[1.276,-.619,s*.626],[1.367,-.421,s*.18]],.118);
   cyl(mask,0xffedbb,1.19,-.318,s*.24,.012,.36,.15,9);
 }
 cyl(mask,shine(gold),.032,1.049,0,.57,.379,.713);
 for(let j=0;j<7;j++){
   const x=.53*Math.cos(j*TAU/7),z=.53*Math.sin(j*TAU/7);
   cyl(mask,shine(gold),x,1.337,z,.222,.585,.035,8);oval(mask,shine(0xff3163),x,1.64,z,.109);
 }
 bake(mask);
 const legs=[],feelers=[];
 for(const s of [-1,1]){
   const f=group(head,.67,.794,.56*s);
   rope(f,dark,[[0,0,0],[.57,.96,.22*s],[1.68,1.43,.5*s],[2.67,1.14,.91*s],[3.14,.79,1.38*s]],.059);
   oval(f,red,3.14,.79,1.38*s,.137);feelers.push(bake(f));
   for(let j=0;j<3;j++){
     const a=group(actor,-1.15+j*1.18,1,.62*s),k=(j-1)*.856;
     rope(a,dark,[[0,0,0],[k*.82,.156,s*.926],[k,-.09,s*1.19],[k*1.49,-.949,s*1.43]],.126);
     oval(a,rust,k*.82,.143,s*.93,.208);oval(a,0x351529,k*1.49,-.935,s*1.43,.273,.111,.152);
     legs.push(bake(a));
   }
 }
 actor.rotation.y=.259;actor.scale.x=-1;head.rotation.y=-.69;
 const aura=glow(head,0xff0944,1.19,.18,.39,2.88,.5);
 const hurt=glow(root,0x45ff97,-1.7,1.61,3.37,5.78,.44);
 function update(g,t){
   const b=g.boss;
   const shrink=g.ending?Math.max(.001,(g.ending-1.11)/1.69):1;
   root.position.set(b.x,0,-1.03);root.scale.setScalar(shrink);
   root.rotation.z=g.ending?1.9*(1-shrink):0;
   actor.rotation.z=Math.sin(t*34)*b.shake*.14;
   body.position.y=1.36+Math.sin(t*3.58)*.089+(!g.exposed?.65*Math.max(0,Math.min(1,(.82-b.pulse)*3.9)):0);
   body.rotation.z=g.exposed?-.21+Math.sin(t*8)*.047:b.birth*.37;
   head.rotation.z=b.birth>0?.32:Math.sin(t*2.35)*.12;
   aura.visible=!g.exposed;hurt.visible=g.exposed;
   hurt.material.opacity=.34+.14*Math.sin(t*7);
   feelers.forEach((v,i)=>v.rotation.z=.12*Math.sin(t*4+i*2.36));
   legs.forEach((v,i)=>v.rotation.z=.094*Math.cos(t*8+i*PI));
 }
 return {root,update};
}

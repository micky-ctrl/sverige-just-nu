export const names = ['Svampskogen', 'Syateljén', 'Rotvalven', 'Drottningens bo'];
export const clamp = (x, a, b) => Math.min(b, Math.max(a, x));
export const STEP = 1/120;
export const SPEED = 5.45;
export const WIDE = 17;
export const EXIT = 12;
// A double jump reaches 4.45 units. Leave room under the knitted lip
// for the ears, the running animation and the camera's downward angle.
export const LEDGE_DEPTH = .56;
const LEDGE_RISE = 3.5 + LEDGE_DEPTH;

// Each cell gives the gap, the landing width, the height in half-steps and
// an optional feature. A trailing + adds a bonus ledge. Keep the space
// above spike jumps, trampolines and moving platforms clear.
// Nya fiendekoder: c = tusenfot (centipede), w = geting (wasp)
const trails = [
 '192 283f+ 270 194g 284+ 270f 190 280g+',
 '283+ 275p 172 280! 263+ 275c 193+ 270b',
 '180s 577f 263+ 270g 183! 264+ 162w 280',
 '293b 260+ 263m 177f 275+ 282! 260 294c+ 270',

 '280+ 183! 266w 274r+ 170s 570 274+ 263! 180g',
 '173m 265f+ 171! 274m 277l 272+ 183c 266 270+',
 '280s 578 276w 262! 173+ 276m 163f 271! 290b+',
 '283+ 276b 271 160s 577f 266m 272+ 283! 260 180+',

 '184w 265m 162! 274+ 276q 270s 576p 172+ 280!',
 '270! 164m 267 275q 162+ 170s 577c 274! 270b+',
 '183g+ 276 263m 270! 164+ 277q 275m 172 180s 570+',
 '270q 183! 265m 277b 274 170s 579w 275 271! 180q+'
];

// g = skitterer, f = winged, b = armored beetle, q = spitter, p = spider, r = roach.
// n = moth, l = ladybug, c = centipede, w = wasp.
// The order within each wave determines where the bugs enter the nest.
export const waves = [
 ['g','fg','gpf'], ['fg','gcr','bf'], ['pgf','ffg','cgg'], ['bf','fwfg','bpf'],
 ['pnfg','rfg','ggcb'], ['qfg','blfp','gbqf'], ['bfcr','qgnw','flfb'], ['bprg','nfqb','glqcg'],
 ['qnbf','prbq','blfwf'], ['grbnf','wqbfg','lbqp'], ['bffbp','grlqq','cgnbf'], ['fprbq','gnwbq','blfqfg'],
 ['ggbff','fbfgb','fbqcg','gbbqf'],
 ['wgbfq','bgfbg','fggbqf','bqbfg'],
 ['bgfgbf','fqbbg','ffggbq','bbqwfg']
];

export function buildCourse(){
 const pads=[], ledges=[], buttons=[], gates=[], goods=[], pins=[], signs=[], guards=[];
 const floor=(x,w,y,kind='land',section=0)=>{
   const p={x,w,y,base:y,kind,section,id:pads.length};
   pads.push(p);return p;
 };
 const ledge=(lower,offset,width)=>{
   const a=floor(lower.x+offset,width,lower.y+LEDGE_RISE,'ledge',lower.section);
   ledges.push(a);
   return a;
 };
 let x=0;
 for(let i=0;i<EXIT;i++){
   let start=x;
   const runway=floor(x-(i?0:8),i?8:21,0,'land',i);
   if(i%4===0) signs.push({x:x+(i?4:-2),y:0,dir:1});
   if(i===0) guards.push({pad:runway,kind:'g',x:8.8});
   for(const [which,at] of [[2,'two'],[6,'three'],[8,'spray']]){
     if(which===i)goods.push({x:x+4,y:1.55,kind:at});
   }
   x+=i?8:13;
   let j=0;
   for(const token of trails[i].split(' ')){
     const [gap,w,h,kind='']=token.replace('+','');
     const base=+h/2;
     const pad=floor(x+Number(gap),+w,base,kind==='m'?'lift':kind==='s'?'spring':(j+i)%4===1?'float':'land',i);
     x=pad.x+pad.w;
     if(kind==='!') pins.push({x:x-pad.w*.44,y:base,w:1.45});
     if(kind && 'gfbqprlcw'.includes(kind)) guards.push({pad,kind,x:x-2.5});
     if(kind==='s') signs.push({x:pad.x+1.5,y:base,dir:2});
     if(token.endsWith('+')){
       // Both ends need a run-up for the double jump to the upper path.
       const high=ledge(pad,1.5,pad.w-3);
       for(let n=0;n<3;n++)buttons.push({pad:high,x:high.x+high.w/2+(n-1)*1.13,dy:.95});
     }
     if(!kind || (kind!=='!'&&kind!=='s'&&j%2===0)){
       for(let n=0;n<3;n++)buttons.push({pad,x:pad.x+1+n*1.23,dy:1+(.5-Math.abs(n-1))*.32});
     }
     j++;
   }
   gates.push({start,x,end:x+WIDE,i});
   const arena=floor(x,WIDE,0,'arena',i);
   if(i%3!==0){
     // Keep the middle of the arena open for jumping over shock waves.
     ledge(arena,i%2?12:1.8,3);
   }
   x+=WIDE;
 }
 floor(x,12,0,'land',EXIT);
 signs.push({x:x+5,y:0,dir:1});
 x+=12;
 gates.push({start:x-12,x,end:x+WIDE,i:EXIT});
 floor(x,WIDE+8,0,'arena',EXIT);
 return {pads,ledges,buttons,guards,pins,gates,signs,goods};
}

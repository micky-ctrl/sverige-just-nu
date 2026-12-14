import fs from 'node:fs';
import {pathToFileURL,fileURLToPath} from 'node:url';
import assert from 'node:assert/strict';
import path from 'node:path';
import {pilot} from './play.mjs';
process.chdir(path.dirname(fileURLToPath(import.meta.url))+'/..');
const {chromium}=await import('playwright-core').catch(()=>import('../../.tools/package/index.mjs'));
const executablePath=process.env.CHROME_PATH||['C:/Program Files/Google/Chrome/Application/chrome.exe','C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe','/usr/bin/chromium'].find(p=>fs.existsSync(p));
const browser=await chromium.launch({executablePath,headless:true,args:['--enable-webgl','--enable-unsafe-swiftshader']});
const errors=[];
fs.mkdirSync('tests/output',{recursive:true});
try{
 const page=await browser.newPage({viewport:{width:1440,height:810}});
 page.on('console',m=>{if(m.type()==='error')errors.push(m.text());console.log(m.type(),m.text().slice(-1100))});
 page.on('pageerror',e=>{errors.push(e.message);console.log(e.stack)});
 const shot=name=>page.screenshot({path:'tests/output/'+name+'.jpg',quality:94});
 const pause=t=>page.waitForTimeout(t);
 await page.goto(pathToFileURL('Bubbeljakten.html').href+'?test');
 await page.waitForFunction(()=>window.probe);
 await shot('menu');await page.click('#help');await shot('help');await page.click('#go');
 await pause(450);await shot('field');
 assert.equal(await page.evaluate(()=>probe.mode),'play');
 await page.keyboard.down('f');await page.keyboard.down('d');await pause(662);await shot('shoot');
 await page.keyboard.press('Space');await pause(270);
 await page.keyboard.up('d');await page.keyboard.up('f');await shot('hop');
 assert.ok(await page.evaluate(()=>probe.game.p.y>0));
 await page.keyboard.press('Escape');await shot('pause');assert.equal(await page.evaluate(()=>probe.mode),'pause');
 await page.keyboard.press('Escape');
 console.log('speed',await page.evaluate(async()=>{
   let times=[];
   for(let i=0;i<36;i++)times.push(await new Promise(requestAnimationFrame));
   return {fps:35000/(times.at(-1)-times[0]),calls:probe.view.renderer.info.render.calls,tris:probe.view.renderer.info.render.triangles};
 }));
 await page.keyboard.press('m');
 await page.evaluate(()=>{
   probe.change('pause');
   document.querySelector('#shade').hidden=true;
   document.querySelector('nav').hidden=false;
   document.querySelector('#stop').hidden=false;
   document.querySelectorAll('#layers img').forEach(a=>a.style.transition='none');
 });
 await page.evaluate('window.pilot='+pilot.toString());
 for(const [name,time] of Object.entries({first:22,bridge:41,double:61,attic:135,triple:187,cave:247,gate:284,boss:373,hatch:375,late:388,final:480})){
   const state=await page.evaluate(time=>{
     const g=probe.game;
     let prev=g.time;
     while(g.time<time&&!g.finished){
       let k=pilot(g);if(k.jump)g.jump();g.tick(1/120,k);
       if(time-g.time<.6&&g.time-prev>.101){probe.view.draw(g,g.time-prev);prev=g.time}
     }
     probe.view.draw(g,g.time-prev);probe.hud();
     if(g.finished)probe.change('won');
     return [g.time,g.p.x,g.p.y,g.kills,g.deaths,g.next,g.power,g.boss?.phase];
   },time);console.log(name,state);await shot(name);
 }
 assert.equal(await page.evaluate(()=>probe.mode),'won');
 await page.click('#go');await pause(170);assert.equal(await page.evaluate(()=>probe.game.kills),0);
 await page.mouse.move(800,450);await page.mouse.down();await pause(440);await page.mouse.up();
 assert.ok(await page.evaluate(()=>probe.game.shots.length>0||probe.game.bugs.some(b=>b.catch)));
 // Reproduce the passage with three buttons on each level. Measure the
 // projected gap from the lowest stitch to the highest ear over a run cycle.
 const gap=await page.evaluate(()=>{
   probe.change('pause');document.querySelector('#shade').hidden=true;
   const g=probe.game,v=probe.view,p=g.p;
   const a=g.level.ledges.find(z=>z.section===1);
   const base=g.level.pads.find(z=>z.x<a.x&&z.x+z.w>a.x+a.w);
   g.next=a.section;g.bugs=[];g.shots=[];
   Object.assign(p,{x:a.x+a.w+1,y:base.y,platform:base,face:-1,vx:0,vy:0,aim:0});
   v.draw(g,3);
   const vertex=v.cam.position.clone();
   function extreme(root,sign){
     let value=-Infinity;
     root.traverseVisible(obj=>{
       if(!obj.isMesh)return;
       const pos=obj.geometry.attributes.position;
       for(let j=0;j<pos.count;j++){
         vertex.fromBufferAttribute(pos,j).applyMatrix4(obj.matrixWorld).project(v.cam);
         value=Math.max(value,sign*vertex.y);
       }
     });
     return sign*value;
   }
   let minimum=Infinity;
   for(let i=0;i<94;i++){
     g.move(1/120,{left:true});g.time+=1/120;
     if(i%8===5){
       v.draw(g,8/120);
       const lip=extreme(v.stage.objects.get(a),-1);
       minimum=Math.min(minimum,lip-extreme(v.hero.root,1));
     }
   }
   probe.hud();return minimum*innerHeight/2;
 });
 console.log('Clearance (px)',gap);assert.ok(gap>8);
 await shot('underpass');
 const phone=await browser.newPage({viewport:{width:844,height:390},hasTouch:true,isMobile:true});
 phone.on('pageerror',e=>errors.push(e.message));
 await phone.goto(pathToFileURL('Bubbeljakten.html').href+'?test');
 await phone.tap('#start');await phone.waitForFunction(()=>probe.mode==='play');
 await phone.screenshot({path:'tests/output/touch.jpg'});
 await phone.tap('[data-key="jump"]');await phone.waitForTimeout(170);
 assert.ok(await phone.evaluate(()=>probe.game.p.y>0));
 await phone.tap('#stop');assert.equal(await phone.evaluate(()=>probe.mode),'pause');
 await phone.close();
 assert.deepEqual(errors,[]);
 console.log('PASS');
}finally{await browser.close()}

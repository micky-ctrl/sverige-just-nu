import fs from 'node:fs';
import path from 'node:path';
import {fileURLToPath} from 'node:url';
process.chdir(path.dirname(fileURLToPath(import.meta.url)));
const read=f=>fs.readFileSync(f,'utf8');
const modules={};
for(const dir of ['src','vendor']){
 for(const file of fs.readdirSync(dir).filter(name=>name.endsWith('.js'))){
   modules['bj/'+dir+'/'+file]=read(dir+'/'+file).replace(/(\bfrom\s*["'])(\.\.?\/[^"']+)/g,
      (_,prefix,id)=>prefix+'bj/'+path.posix.normalize(dir+'/'+id));
 }
}
const bootstrap='<script>const modules='+JSON.stringify(modules).replace(/</g,'\\u003c')+
  ';const imports={};for(const [id,code] of Object.entries(modules)){imports[id]=URL.createObjectURL(new Blob([code],{type:"text/javascript"}))}'+
  'imports.three=imports["bj/vendor/three.module.min.js"];const map=document.createElement("script");map.type="importmap";'+
  'map.textContent=JSON.stringify({imports});document.head.appendChild(map);</script>';
const html=read('index.html')
 .replace(/<link rel="stylesheet".*?>/,()=>'<style>'+read('style.css')+'</style>')
 .replace(/<script type="importmap">.*?<\/script>/,()=>bootstrap)
 .replace('<script type="module" src="./src/main.js"></script>','<script type="module">import "bj/src/main.js"</script>')
 .replace(/assets\/\w+\.png/g,file=>'data:image/png;base64,'+fs.readFileSync(file).toString('base64'));
fs.writeFileSync('Bubbeljakten.html',html+'\n<!-- Three.js r180\n'+read('vendor/LICENSE')+'-->\n');
console.log('Bubbeljakten.html');

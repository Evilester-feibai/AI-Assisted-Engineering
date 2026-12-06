import {createRequire} from 'node:module';
const require=createRequire(import.meta.url);
let esbuild;try{esbuild=require('esbuild');}catch{esbuild=createRequire(require.resolve('vite'))('esbuild');}
const {build}=esbuild;
import fs from 'node:fs/promises';
await build({entryPoints:['src/app.js'],bundle:true,outfile:'extension/app.js',format:'iife',platform:'browser',target:['chrome112','safari16'],minify:true,legalComments:'none'});
const html=await fs.readFile('src/index.html','utf8'),css=await fs.readFile('src/style.css','utf8'),js=await fs.readFile('extension/app.js','utf8');
await fs.writeFile('extension/index.html',html);await fs.writeFile('extension/style.css',css);
await fs.writeFile('即创-离线工作台.html',html.replace('<link rel="stylesheet" href="style.css">',()=>'<style>'+css+'</style>').replace('<script src="app.js" defer></script>',()=>'<script>'+js.replace(/<\/script/gi,'<\\/script')+'</script>'));
console.log('Built standalone HTML and Manifest V3 extension.');

import {createRequire} from 'node:module';
import {spawnSync} from 'node:child_process';
import {mkdtemp,rm} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import path from 'node:path';
const require=createRequire(import.meta.url);let esbuild;try{esbuild=require('esbuild');}catch{esbuild=createRequire(require.resolve('vite'))('esbuild');}
const dir=await mkdtemp(path.join(tmpdir(),'jichuang-local-test-'));
try{const file=path.join(dir,'test.mjs');await esbuild.build({entryPoints:['tests/core.test.js'],bundle:true,platform:'node',format:'esm',outfile:file});const r=spawnSync(process.execPath,[file],{stdio:'inherit'});process.exitCode=r.status??1;}finally{await rm(dir,{recursive:true,force:true});}

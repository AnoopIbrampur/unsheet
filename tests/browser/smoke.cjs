const { chromium } = require('playwright');
const { spawn } = require('node:child_process');
const { mkdir, mkdtemp, readFile, rm } = require('node:fs/promises');
const { tmpdir } = require('node:os');
const path = require('node:path');
const assert = require('node:assert/strict');

(async () => {
 const repo=path.resolve(__dirname,'../..');
 const data=await mkdtemp(path.join(tmpdir(),'unsheet-ui-'));
 const server=spawn(process.env.UNSHEET_PYTHON || 'python3',
   ['-m','unsheet.server','--port','0','--data-dir',data],
   {cwd:repo,env:{...process.env,UNSHEET_PROVIDER:'local'},stdio:['ignore','pipe','pipe']});
 server.stderr.on('data',value=>process.stderr.write(value));
 let browser;
 const screenshots=process.argv.includes('--screenshots');
 const png = async (page,name) => {
   if (!screenshots) return;
   const panel={
    'data-preview': '.source-list', 'workflow-editor':'#review',
    'execution-results':'#results', 'validation':'#results', 'python-export':'#results',
   }[name];
   const options={path:path.join(repo,'docs/screenshots',name+'.png'),animations:'disabled'};
   return panel ? page.locator(panel).screenshot(options) : page.screenshot({...options,fullPage:true});
 };
 try {
  const base=await new Promise((resolve,reject)=>{
   const timer=setTimeout(()=>reject(new Error('Timed out waiting for Unsheet server startup.')),10000);
   let output='';
   server.stdout.on('data',chunk=>{
    output+=chunk.toString();
    const match=output.match(/http:\/\/127\.0\.0\.1:\d+/);
    if (match) { clearTimeout(timer); resolve(match[0]); }
   });
   server.once('error',error=>{clearTimeout(timer);reject(error);});
   server.once('exit',code=>{clearTimeout(timer);reject(new Error(`Server exited (${code}).`));});
  });
  if (screenshots) await mkdir(path.join(repo,'docs/screenshots'),{recursive:true});
  const chromePath=process.env.UNSHEET_CHROME_PATH;
  browser=await chromium.launch({headless:true,...(chromePath?{executablePath:chromePath}:{})});
  const page=await browser.newPage({viewport:{width:1440,height:960},acceptDownloads:true,reducedMotion:'reduce'});
  page.setDefaultTimeout(7500);
  const errors=[];
  page.on('pageerror',error=>errors.push(error.message));
  await page.goto(base);
  await page.getByRole('link',{name:'Try the interactive demo'}).waitFor();
  await png(page,'landing');
  await page.getByRole('button',{name:'Raw transactions'}).click();
  await page.getByRole('columnheader',{name:'transaction_id'}).waitFor();
  await page.getByRole('link',{name:'Open workspace'}).first().click();
  await page.getByRole('heading',{name:'Start with an example'}).waitFor();
  await page.getByRole('button',{name:'Load demo'}).first().waitFor();
  await png(page,'dashboard');
  await page.getByRole('button',{name:'New workflow'}).first().click();
  await page.getByRole('heading',{name:'Add input files'}).waitFor();
  await png(page,'file-upload');
  await page.getByLabel('Upload input').setInputFiles({name:'tiny.csv',mimeType:'text/csv',buffer:Buffer.from('region,revenue\nWest,200\nEast,100\n')});
  await page.getByText('tiny.csv uploaded.').waitFor();
  await page.getByText('Preview dataset').click();
  await page.getByRole('columnheader',{name:'region',exact:true}).waitFor();
  await png(page,'data-preview');
  await page.getByText('Compare against expected output',{exact:true}).click();
  await page.getByLabel('Upload __expected').setInputFiles({
    name:'expected.csv',mimeType:'text/csv',buffer:Buffer.from('Area\nWest\nEast\n'),
  });
  await page.getByRole('button',{name:'Infer from file comparison'}).click();
  await page.getByText('Inferred steps reproduce the example.',{exact:false}).waitFor();
  await page.getByRole('button',{name:'Run workflow'}).click();
  await page.getByText('Verified against expected').waitFor();
  await page.goto(base+'/app?demo=sales');
  await page.getByText('Reference screen recording',{exact:true}).click();
  await page.locator('#recording-file').setInputFiles(path.join(repo,'docs/media/sales-recording.mp4'));
  await page.getByText('Recording uploaded.').waitFor();
  await page.getByRole('button',{name:'Prepare manual review'}).click();
  await page.getByText('Recording saved locally.',{exact:false}).waitFor();
  const recording=await page.locator('#reference-video').getAttribute('src');
  const videoResponse=await page.request.get(new URL(recording,base).href,{headers:{Range:'bytes=4-7'}});
  assert.equal(videoResponse.status(),206);
  assert.equal((await videoResponse.body()).toString(),'ftyp');
  await page.locator('#recording-panel').getByRole('button',{name:'Remove',exact:true}).click();
  await page.getByText('Recording removed.').waitFor();
  await page.getByRole('button',{name:'Generate workflow'}).click();
  await page.getByRole('heading',{name:'Review proposed steps'}).waitFor();
  await page.getByRole('button',{name:'Edit',exact:true}).first().click();
  await page.getByLabel('Step configuration (JSON)').waitFor();
  await page.getByRole('button',{name:'Apply edit'}).click();
  await png(page,'workflow-editor');
  await page.getByRole('button',{name:'Run workflow'}).click();
  await page.getByText('Verified against expected').waitFor();
  await png(page,'execution-results');
  const csvReady=page.waitForEvent('download');
  await page.getByRole('link',{name:'Download CSV'}).click();
  const csv=await csvReady;
  assert.match(await readFile(await csv.path(),'utf8'), /^region,revenue\r?\n/);
  await page.getByRole('button',{name:'Validation',exact:true}).click();
  await page.getByText('Matches the expected output').waitFor();
  await png(page,'validation');
  await page.getByRole('button',{name:'Python',exact:true}).click();
  await page.locator('.code-block').waitFor();
  await png(page,'python-export');
  const pyReady=page.waitForEvent('download');
  await page.getByRole('link',{name:'Export Python'}).click();
  assert((await pyReady).suggestedFilename().endsWith('.py'));
  const jsonReady=page.waitForEvent('download');
  await page.getByRole('link',{name:'Workflow JSON'}).click();
  const definition=JSON.parse(await readFile(await (await jsonReady).path(),'utf8'));
  assert.equal(definition.steps.length,8);
  await page.getByRole('button',{name:'Save workflow',exact:true}).first().click();
  await page.getByText('Saved version 1.',{exact:true}).waitFor();
  const workflowName=await page.getByLabel('Workflow name').inputValue();
  await page.getByRole('link',{name:'Workflows',exact:true}).click();
  await page.getByRole('button',{name:new RegExp(workflowName)}).click();
  await page.getByText('Saved workflow opened.',{exact:false}).waitFor();
  const chosen=page.getByLabel('Or use a workspace file').first();
  const options=await chosen.locator('option').evaluateAll(elements=>elements.map(option=>({name:option.textContent,id:option.value})));
  await chosen.selectOption(options.find(option=>option.name.startsWith('sales-')&&!option.name.includes('expected')).id);
  await page.getByRole('button',{name:'Run workflow'}).click();
  await page.getByRole('heading',{name:'Execution results'}).waitFor();
  await page.getByRole('button',{name:'Validation',exact:true}).click();
  await page.getByText('No expected file was supplied',{exact:false}).waitFor();
  await page.getByRole('cell',{name:'Duplicate rows'}).waitFor();
  await page.getByRole('button',{name:'Remove',exact:true}).first().click();
  await page.getByLabel('Or use a workspace file').first().selectOption(options.find(option=>option.name==='tiny.csv').id);
  await page.getByRole('button',{name:'Run workflow'}).click();
  await page.getByRole('alert').waitFor();
  await page.getByRole('link',{name:'Execution history',exact:true}).click();
  await page.getByRole('button',{name:/Failed/i}).click();
  await page.getByRole('alert').waitFor();
  await page.getByRole('link',{name:'Data files',exact:true}).click();
  page.on('dialog', dialog=>dialog.accept());
  await page.getByText('tiny.csv',{exact:true}).locator('../..').getByRole('button',{name:'Delete'}).click();
  await page.getByText('File deleted.').waitFor();

  const mobile=await browser.newPage({viewport:{width:390,height:844},isMobile:true,deviceScaleFactor:1,reducedMotion:'reduce'});
  mobile.on('pageerror',error=>errors.push(error.message));
  await mobile.goto(base);
  await mobile.getByRole('link',{name:'Try the interactive demo'}).waitFor();
  assert(await mobile.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),'mobile landing width');
  await png(mobile,'mobile-landing');
  await mobile.getByRole('link',{name:'Try the interactive demo'}).click();
  await mobile.getByRole('button',{name:'Generate workflow'}).click();
  await mobile.getByRole('heading',{name:'Review proposed steps'}).waitFor();
  assert(await mobile.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),'mobile builder width');
  await png(mobile,'mobile-builder');
  assert.deepEqual(errors,[]);
  console.log('Browser smoke passed.');
 } finally {
  await browser?.close();
  if (server.exitCode===null && server.signalCode===null) {
   const stopped=new Promise(resolve=>server.once('close',resolve));
   server.kill();
   await stopped;
  }
  await rm(data,{recursive:true,force:true});
 }
})().catch(error=>{console.error(error);process.exitCode=1;});

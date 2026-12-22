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
    'data-preview': '.source-list', 'workflow-editor':'#review', 'repair':'#review',
    'execution-results':'#results', 'lineage':'#results', 'validation':'#results', 'python-export':'#results','sql-export':'#results',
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
  page.setDefaultTimeout(20000);
  const errors=[];
  page.on('pageerror',error=>{errors.push(error.message); console.error(error.message);});
  page.on('requestfailed',request=>{
    if (request.resourceType()==='script') errors.push(new URL(request.url()).pathname+' failed');
  });
  page.on('response',response=>{if(response.status()>=500)console.error(response.status(),response.url());});
  if (process.argv.includes('--corrections')) {
    await page.route('**/api/recordings/local',route=>route.fulfill({json:{available:true,models:['qwen3.5:2b','qwen3.5:9b']}}));
    await page.route('**/api/recordings/*/local',route=>{
      const {model,frames}=route.request().postDataJSON();
      assert.equal(model,'qwen3.5:9b');
      assert.equal(frames.length,1);
      return route.fulfill({json:{status:'requires_review',readings:[
        {time:frames[0].time,heading:'Sort unrecognized descending',subtitle:'',controls:''}
      ]}});
    });
  }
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
  if (process.argv.includes('--corrections')) {
    await page.getByRole('button',{name:'Try a local video example'}).click();
    await page.getByLabel('Local vision model').selectOption('qwen3.5:9b');
    await page.getByRole('button',{name:'Read current frame'}).click();
    await page.getByText('Correct frame readings').click();
    await page.getByLabel('Action or caption').fill('Sort region descending');
    await page.getByRole('button',{name:'Rebuild suggestion'}).click();
    await page.getByRole('button',{name:'Review suggested workflow'}).click();
    await page.getByRole('heading',{name:'Review proposed steps'}).waitFor();
    assert.deepEqual(errors,[]);
    assert.equal(await page.getByText('Remember these corrections').count(),0);
    await page.getByRole('button',{name:'New workflow'}).first().click();
    await page.getByLabel('Upload input').setInputFiles({name:'test.csv',mimeType:'text/csv',buffer:Buffer.from('region,revenue\nWest,100\nEast,200\n')});
    await page.getByText('test.csv uploaded.').waitFor();
    await page.getByText('Reference screen recording',{exact:true}).click();
    await page.locator('#recording-file').setInputFiles(path.join(repo,'docs/media/sales-recording.mp4'));
    await page.getByText('Recording uploaded.').waitFor();
    await page.getByLabel('Local vision model').selectOption('qwen3.5:9b');
    await page.getByRole('button',{name:'Read current frame'}).click();
    await page.getByText('Correct frame readings').click();
    await page.getByLabel('Action or caption').fill('Sort region descending');
    await page.getByRole('button',{name:'Rebuild suggestion'}).click();
    await page.getByText('Remember these corrections').click();
    await page.getByRole('button',{name:'Save corrections on this browser'}).click();
    await page.getByText('Clear saved corrections (1)').waitFor();
    // The saved pair survives a reload. It must not match reordered inputs.
    await page.reload();
    await page.getByLabel('Upload input').setInputFiles({name:'other.csv',mimeType:'text/csv',buffer:Buffer.from('revenue,region\n300,South\n')});
    await page.getByText('other.csv uploaded.').waitFor();
    await page.getByText('Reference screen recording',{exact:true}).click();
    await page.locator('#recording-file').setInputFiles(path.join(repo,'docs/media/sales-recording.mp4'));
    await page.getByText('Recording uploaded.').waitFor();
    await page.getByLabel('Local vision model').selectOption('qwen3.5:9b');
    await page.getByRole('button',{name:'Read current frame'}).click();
    await page.getByText('Correct frame readings').waitFor();
    assert.equal(await page.getByText(/Saved correction ·/).count(),0);
    await page.locator('[data-action="remove-source"][data-role="input"]').click();
    await page.getByLabel('Upload input').setInputFiles({name:'same.csv',mimeType:'text/csv',buffer:Buffer.from('region,revenue\nSouth,300\nNorth,400\n')});
    await page.getByText('same.csv uploaded.').waitFor();
    await page.getByRole('button',{name:'Read current frame'}).click();
    await page.getByText(/Saved correction ·/).waitFor();
    assert.equal(await page.getByRole('button',{name:'Review suggested workflow'}).count(),0);
    await page.getByRole('button',{name:'Apply and rebuild'}).click();
    await page.getByRole('button',{name:'Review suggested workflow'}).waitFor();
    page.once('dialog',dialog=>dialog.accept());
    await page.getByText('Clear saved corrections (1)').click();
    await page.getByText('Saved corrections cleared.').waitFor();
    assert.deepEqual(errors,[]);
    console.log('Model selection, offline correction, opt-in memory, recall and deletion passed.');
    return;
  }
  if (process.argv.includes('--stock')) {
    await page.getByRole('button',{name:'Try a scrolling macro'}).click();
    const gap=process.argv.includes('--gap');
    const counts=[];
    if (gap) {
      // Simulate a missed scroll position. All images and model responses remain real.
      await page.route('**/api/recordings/*/local',route=>{
        const data=route.request().postDataJSON();
        counts.push(data.frames.length);
        if (counts.length===1) data.frames.splice(1,1);
        return route.continue({postData:JSON.stringify(data)});
      });
    }
    const response=page.waitForResponse(r=>r.request().method()==='POST' && r.url().endsWith(gap?'/propose':'/local'),{timeout:90000});
    await page.getByRole('button',{name:'Read frames locally'}).click();
    const review=await (await response).json();
    if (gap) assert.deepEqual(counts,[3,1]);
    assert.equal(review.reference_check?.matched,true,JSON.stringify(review.ambiguities));
    assert.deepEqual(review.workflow.steps.map(step=>step.operation),['calculate','filter']);
    assert.equal(review.observations.length,1);
    await page.getByText('Correct frame readings').click();
    const views=page.getByRole('button',{name:'View this part of the macro'});
    assert.equal(await views.count(),3);
    await views.last().click();
    await page.getByRole('button',{name:'Review suggested workflow'}).click();
    await page.getByRole('button',{name:'Run workflow'}).click();
    await page.getByText('Verified against expected').waitFor();
    assert.deepEqual(errors,[]);
    console.log('Verified scrolling inventory loop, filter and reference.');
    return;
  }
  const tiers=process.argv.includes('--tiers');
  const freight=process.argv.includes('--freight');
  if (process.argv.includes('--advanced') || freight || tiers) {
    if (freight) {
      async function upload(role,data){
        await page.getByLabel('Upload '+role,{exact:true}).setInputFiles({
          name:role+'.csv',mimeType:'text/csv',buffer:Buffer.from(data)});
        await page.getByText(role+'.csv uploaded.').waitFor();
      }
      await upload('input','Depot,Service,Pallets,Lane\nHarbor,Rush,7,South\nHarbor,Ground,8,North\nMetro,Rush,9,North\nMetro,Rush,12,North');
      page.once('dialog',dialog=>dialog.accept('Fees'));
      await page.getByRole('button',{name:'Add input',exact:true}).click();
      await upload('Fees','City,Speed,Fee\nHarbor,Rush,12\nHarbor,Ground,8\nMetro,Rush,4');
      await page.getByText('Compare against expected output',{exact:true}).click();
      await upload('__expected','Lane,Ground,Rush\nNorth,64,84');
      await page.getByText('Reference screen recording',{exact:true}).click();
      await page.locator('#recording-file').setInputFiles(path.join(__dirname,'fixtures/freight.mp4'));
      await page.getByText('Recording uploaded.').waitFor();
    } else if (process.argv.includes('--workbook')) {
      const book=require('node:child_process').execFileSync(process.env.UNSHEET_PYTHON||'python3',
        ['-c',"import sys;sys.path.insert(0,'tests');from test_advanced_review import synthetic_book;sys.stdout.buffer.write(synthetic_book())"]);
      await page.getByLabel('Upload input').setInputFiles({name:'orders.xlsm',mimeType:'application/octet-stream',buffer:book});
      await page.getByText('orders.xlsm uploaded.').waitFor();
      await page.getByLabel('Add a lookup worksheet').selectOption('West');
      await page.getByText('Added West as lookup input West.').waitFor();
      await page.getByText('Compare against expected output',{exact:true}).click();
      await page.getByLabel('Upload __expected').setInputFiles(path.join(repo,'examples/expected_outputs/advanced.csv'));
      await page.getByText('advanced.csv uploaded.').waitFor();
      await page.getByText('Reference screen recording',{exact:true}).click();
      await page.locator('#recording-file').setInputFiles(path.join(repo,'docs/media/advanced-recording.mp4'));
      await page.getByText('Recording uploaded.').waitFor();
    } else {
      await page.getByRole('button',{name:tiers?'Try pricing tiers':'Try lookup and pivot'}).click();
    }
    const response=page.waitForResponse(r=>r.request().method()==='POST' && r.url().endsWith('/local'),{timeout:180000});
    await page.getByRole('button',{name:'Read frames locally'}).click();
    let review=await (await response).json();
    console.log(review.message,review.ambiguities);
    if (process.argv.includes('--workbook')) {
      assert.equal(review.workflow,null);
      assert.match(review.ambiguities.join(' '),/Rates/);
      await page.getByText('Correct frame readings').click();
      const fields=page.locator('[data-reading="0"][data-key="controls"]');
      await fields.fill((await fields.inputValue()).replaceAll('Rates!', 'West!'));
      const rebuilt=page.waitForResponse(r=>r.url().endsWith('/propose'));
      await page.getByRole('button',{name:'Rebuild suggestion'}).click();
      review=await (await rebuilt).json();
    }
    assert.deepEqual(review.workflow?.steps.map(s=>s.operation),
      ['lookup',freight||tiers?'calculate':'drop_duplicates','filter','pivot']);
    if (freight) assert.deepEqual(review.workflow.steps[0].extra_keys,['Speed']);
    else if (tiers) {
      assert.equal(review.workflow.steps[0].match,'floor');
      assert.equal(review.workflow.steps[3].show_as,'percent_row');
    } else assert(review.observations.some(item=>item.observed_action==='Building PivotTable'));
    assert.equal(review.reference_check.matched,true);
    await page.getByRole('button',{name:'Review suggested workflow'}).click();
    await page.locator('[data-action="edit-step"]').first().click();
    await page.getByRole('button',{name:'Apply edit'}).click();
    await page.getByRole('button',{name:'Run workflow'}).click();
    await page.getByText('Verified against expected').waitFor();
    assert.deepEqual(errors,[]);
    console.log('Verified multi-sheet lookup, translated macro and pivot.');
    return;
  }
  if (process.argv.includes('--complex')) {
    // Exercise the actual sampler on lossy re-encodes of the same recording.
    const variant=process.argv.find(arg=>['--compressed','--reduced'].includes(arg));
    if (variant) {
      const output=path.join(data,'variant.mp4');
      const options=variant==='--reduced'?['-vf','scale=1280:-2','-crf','24']:['-crf','31'];
      const encoded=require('node:child_process').spawnSync(process.env.FFMPEG||'ffmpeg',
        ['-v','error','-nostdin','-i',path.join(repo,'docs/media/complex-recording.mp4'),
         '-c:v','libx264',...options,output],{timeout:30000});
      assert.equal(encoded.status,0,String(encoded.error||encoded.stderr));
      await page.getByLabel('Upload input').setInputFiles(path.join(repo,'examples/datasets/formula.csv'));
      await page.getByText('formula.csv uploaded.').waitFor();
      await page.getByText('Compare against expected output',{exact:true}).click();
      await page.getByLabel('Upload __expected').setInputFiles(path.join(repo,'examples/expected_outputs/complex.csv'));
      await page.getByText('complex.csv uploaded.').waitFor();
      await page.getByText('Reference screen recording',{exact:true}).click();
      await page.locator('#recording-file').setInputFiles(output);
      await page.getByText('Recording uploaded.').waitFor();
      await page.getByLabel('Local vision model').selectOption('apple-vision');
    } else {
      await page.getByRole('button',{name:'Try multi-step Excel'}).click();
    }
    const response=page.waitForResponse(r=>r.request().method()==='POST' && r.url().endsWith('/local'),{timeout:180000});
    await page.getByRole('button',{name:'Read frames locally'}).click();
    const review=await (await response).json();
    console.log(review.message,review.ambiguities);
    assert.equal(review.reference_check?.matched,true);
    await page.locator('[data-reference-check]').waitFor();
    assert.deepEqual(review.workflow?.steps.map(s=>s.operation),
      ['calculate','filter','calculate','conditional','calculate','sort','sort']);
    await page.getByText('Already counted',{exact:false}).waitFor();
    await page.getByText('4 → 3 rows',{exact:false}).waitFor();
    await page.getByRole('button',{name:'Review suggested workflow'}).click();
    await page.getByRole('button',{name:'Run workflow'}).click();
    await page.getByText('Verified against expected').waitFor();
    console.log('Mixed sort, filter and repeated formula matched the reference.');
    return;
  }
  if (process.argv.includes('--wide')) {
    await page.getByLabel('Upload input').setInputFiles(path.join(repo,'examples/datasets/formula.csv'));
    await page.getByText('formula.csv uploaded.').waitFor();
    await page.getByText('Compare against expected output',{exact:true}).click();
    await page.getByLabel('Upload __expected').setInputFiles({
      name:'expected.csv',mimeType:'text/csv',buffer:Buffer.from(
        'Region,Units,Price,Status,Total\nWest,1,10,Open,10\nNorth,3,10,Open,30\nWest,3,10,Open,30\n'),
    });
    await page.getByText('expected.csv uploaded.').waitFor();
    await page.getByText('Reference screen recording',{exact:true}).click();
    await page.locator('#recording-file').setInputFiles(path.join(__dirname,'fixtures/excel-filter.mp4'));
    await page.getByText('Recording uploaded.').waitFor();
    await page.getByLabel('Local vision model').selectOption('apple-vision');
    await page.getByRole('button',{name:'Read frames locally'}).click();
    await page.getByText('Local review complete.').waitFor({timeout:180000});
    const summary=await page.locator('#recording-panel .callout').innerText();
    console.log(summary);
    assert.match(summary,/proposed 2 steps/);
    await page.getByRole('button',{name:'Review suggested workflow'}).click();
    await page.getByRole('button',{name:'Run workflow'}).click();
    await page.getByText('Verified against expected').waitFor();
    console.log('Wide-screen Excel formula and filter matched all three open orders.');
    return;
  }
  const formula=process.argv.includes('--formula');
  const excel=process.argv.includes('--excel');
  if (process.argv.includes('--vision') || formula || excel) {
    await page.getByRole('button',{name:excel?'Try Excel formulas':formula?'Try a formula recording':'Try a local video example'}).click();
    if (process.env.UNSHEET_EVAL_MODEL) await page.getByLabel('Local vision model').selectOption(process.env.UNSHEET_EVAL_MODEL);
    await page.getByRole('button',{name:'Read frames locally'}).click();
    await page.getByText('Local review complete.').waitFor({timeout:480000});
    const summary=await page.locator('#recording-panel .callout').innerText();
    console.log(summary);
    assert.match(summary,excel?/proposed 5 steps/:formula?/proposed 4 steps/:/proposed 3 steps/);
    if (excel) {
      await page.getByText('Focus on part of the recording').click();
      await page.getByLabel('Start (seconds)').fill('3');
      await page.getByLabel('End (seconds)').fill('4.4');
      const partial=page.waitForResponse(response=>response.url().endsWith('/propose'));
      await page.getByRole('button',{name:'Read frames locally'}).click();
      const rebuilt=await (await partial).json();
      assert.deepEqual(rebuilt.workflow.steps.map(s=>s.operation),['calculate','calculate','conditional','calculate','sort']);
      assert.equal(rebuilt.workflow.steps[1].column,'Net');
      assert.equal(rebuilt.reference_check.matched,true);
      console.log('Partial rescan retained the other steps.');
    }
    await page.getByRole('button',{name:'Review suggested workflow'}).click();
    await page.getByRole('button',{name:'Run workflow'}).click();
    await page.getByText('Verified against expected').waitFor();
    console.log('Real local vision matched expected output.');
    return;
  }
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
  await page.getByText('Advanced configuration',{exact:true}).click();
  await page.getByLabel('Step configuration (JSON)').waitFor();
  await page.getByRole('button',{name:'Apply edit'}).click();
  await png(page,'workflow-editor');
  await page.getByRole('button',{name:'Run workflow'}).click();
  await page.getByText('Verified against expected').waitFor();
  await png(page,'execution-results');
  await page.getByRole('button',{name:'Step results'}).click();
  await page.getByRole('list',{name:'Data lineage'}).getByText(/Drop duplicates/).click();
  await page.getByText('5,945 → 5,800',{exact:true}).waitFor();
  await png(page,'lineage');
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
  await page.getByRole('button',{name:'SQL',exact:true}).click();
  const sqlReady=page.waitForEvent('download');
  await page.getByRole('link',{name:'Export SQL'}).click();
  const sql=await readFile(await (await sqlReady).path(),'utf8');
  assert.match(sql,/SELECT/i);
  assert.match(sql,/revenue/i);
  await png(page,'sql-export');
  const bundleReady=page.waitForEvent("download");
  await page.getByRole("link",{name:"Automation bundle"}).click();
  const bundle=await bundleReady;
  assert.match(bundle.suggestedFilename(),/\.zip$/);
  assert.equal((await readFile(await bundle.path())).subarray(0,2).toString(),"PK");
  const jsonReady=page.waitForEvent('download');
  await page.getByRole('link',{name:'Workflow JSON'}).click();
  const definition=JSON.parse(await readFile(await (await jsonReady).path(),'utf8'));
  assert.equal(definition.steps.length,8);
  await page.getByRole('button',{name:'Save workflow',exact:true}).first().click();
  await page.getByText('Saved version 1.',{exact:true}).waitFor();
  const workflowName=await page.getByLabel('Workflow name').inputValue();
  await page.getByText('Schedule this workflow',{exact:false}).click();
  await page.getByRole('button',{name:'Create schedule'}).click();
  await page.getByText('Schedule created.',{exact:true}).waitFor();
  await page.getByRole('button',{name:'Run now'}).click();
  await page.getByText('Scheduled run finished.',{exact:true}).waitFor();
  await page.getByRole('button',{name:'View last run'}).waitFor();
  await png(page,'schedules');
  await page.getByRole('button',{name:'Pause',exact:true}).click();
  await page.getByRole('button',{name:'Resume',exact:true}).click();
  await page.getByText('Schedule resumed.',{exact:true}).waitFor();
  page.once('dialog',dialog=>dialog.accept());
  await page.getByRole('button',{name:'Delete',exact:true}).click();
  await page.getByText('Schedule deleted.',{exact:true}).waitFor();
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
  await page.getByLabel('Upload sales').setInputFiles({
    name:'replacement.csv',mimeType:'text/csv',
    buffer:Buffer.from('Transaction ID,region,quantity,unit_price,discount,status\nTX7,west,2,10,0,Completed\n'),
  });
  await page.getByText('replacement.csv uploaded.').waitFor();
  assert.equal(await page.getByLabel('Source for transaction_id').inputValue(),'Transaction ID');
  await png(page,'repair');
  await page.getByRole('button',{name:'Apply mapping to draft'}).click();
  await page.getByRole('button',{name:'Run workflow'}).click();
  await page.getByRole('cell',{name:'West',exact:true}).waitFor();
  await page.getByRole('button',{name:'Save new version'}).click();
  await page.getByText('Saved version 2.').waitFor();
  await page.getByRole('button',{name:'Version history'}).click();
  await page.getByText('Compare with version 2').click();
  await page.getByRole('cell',{name:'sales mapping'}).waitFor();
  await page.getByRole('button',{name:'Open as draft'}).last().click();
  await page.getByText('Version 1 opened as a draft.').waitFor();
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

  await page.getByRole('link',{name:'Templates',exact:true}).click();
  await page.getByRole('button',{name:new RegExp(workflowName)}).click();
  await page.getByText('Template copied.',{exact:false}).waitFor();
  assert.equal(await page.getByLabel('Workflow name').inputValue(),'Copy of '+workflowName);
  await page.getByRole('button',{name:'Save workflow',exact:true}).click();
  await page.getByText('Saved version 1.').waitFor();
  const savedWorkflows=await (await page.request.get(base+'/api/workflows')).json();
  assert.deepEqual(savedWorkflows.map(item=>item.version).sort(),[1,2]);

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

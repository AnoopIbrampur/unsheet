// Capture real local screens in a temporary workspace. Run with --encode to rebuild the MP4.
const {chromium} = require('playwright');
const {spawn,execFileSync} = require('node:child_process');
const {mkdtemp,rm,writeFile} = require('node:fs/promises');
const path = require('node:path');
const {tmpdir} = require('node:os');
const assert = require('node:assert/strict');

(async()=>{
  const repo=path.resolve(__dirname,'../..');
  const temp=await mkdtemp(path.join(tmpdir(),'unsheet-tour-'));
  const server=spawn(process.env.UNSHEET_PYTHON || 'python3',
    ['-m','unsheet.server','--port','0','--data-dir',temp],
    {cwd:repo,env:{...process.env,UNSHEET_PROVIDER:'local'},stdio:['ignore','pipe','inherit']});
  let browser;
  try {
    const base=await new Promise((resolve,reject)=>{
      server.stdout.once('data',d=>resolve(d.toString().trim().split(' ').pop()));
      server.once('exit',code=>reject(new Error('Server exited '+code)));
      server.once('error',reject);
    });
    browser=await chromium.launch({executablePath:process.env.UNSHEET_CHROME_PATH});
    const page=await browser.newPage({viewport:{width:1440,height:780},reducedMotion:'reduce'});
    page.setDefaultTimeout(45000);
    page.on('pageerror',e=>console.error(e));
    page.on('response',r=>{if (r.status()>=400) console.error(r.url(),r.status())});
    const frame=await browser.newPage({viewport:{width:1440,height:900}});
    const btn=name=>page.getByRole('button',{name,exact:true});
    const frames=[];
    const shot=async (section,caption,target,duration=4)=>{
      const el=page.locator(target);
      await el.waitFor();
      await el.evaluate(e=>e.scrollIntoView({block:'nearest',behavior:'instant'}));
      const box=await el.boundingBox();
      assert(box && box.y>=0 && box.y+box.height<=781,target+' clipped');
      const png=await page.screenshot({animations:'disabled'});
      const i=frames.length+1;
      await frame.setContent(`<style>
        *{box-sizing:border-box}body{margin:0;background:#142e24;color:white;font-family:-apple-system,BlinkMacSystemFont,sans-serif}
        img{display:block}aside{position:absolute;border-radius:10px;border:3px solid #32865b;box-shadow:0 0 0 3px #fff9,0 0 0 2000px #0f392211}
        footer{display:flex;height:114px;padding:0 46px;align-items:center;gap:36px}
        b{font:600 18px ui-monospace,monospace;color:#d9efa9;letter-spacing:1px;width:195px}
        span{border-left:1px solid #567769;padding-left:36px;font-size:27px;line-height:1.28;letter-spacing:-.25px}
        div{height:6px;background:#d9efa9;width:${i*10}%}
      </style><img src="data:image/png;base64,${png.toString('base64')}">
      <aside style="top:${box.y-4}px;left:${box.x-4}px;width:${box.width+8}px;height:${box.height+8}px"></aside>
      <div></div><footer><b>${String(i).padStart(2,'0')} / ${section}</b><span>${caption}</span></footer>`);
      await frame.screenshot({path:path.join(temp,i+'.png')});
      frames.push("file '"+i+".png'\nduration "+duration);
      console.log(section);
    };
    await page.goto(base+'/app',{waitUntil:'networkidle'});
    await page.locator('.template-card').first().waitFor().catch(async e=>{console.log(await page.locator('body').innerText());throw e});
    await shot('START','Build a weekly sales report from sample data. Start the walkthrough.', '.first-report');
    await btn('Start walkthrough').click();
    await btn('Read instructions').waitFor();
    await page.locator('#sources').evaluate(e=>e.scrollIntoView({block:'start'}));
    await shot('INPUTS','Use 5,945 transactions as input and a finished report as the reference.', '#sources');
    await btn('Read instructions').click();
    await page.locator('#instructions').evaluate(e=>e.scrollIntoView({block:'start'}));
    await shot('INSTRUCTIONS','Read the cleanup rules, then select Generate workflow to see the proposed steps.', '#instructions',5);
    await btn('Generate workflow').click();
    const steps=page.locator('.step-list > li');
    await steps.nth(7).waitFor();
    assert.equal(await steps.count(),8);
    await shot('REVIEW','Check the eight steps. Each rule lists the columns it affects.', '.step-list');
    await steps.nth(4).getByRole('button',{name:'Edit',exact:true}).click();
    await btn('Apply edit').waitFor();
    await steps.nth(4).evaluate(e=>e.scrollIntoView({block:'center'}));
    await shot('FILTER','The filter keeps orders whose status differs from “Cancelled”. Edit any field here.', '.step-list > li:nth-child(5)',5);
    await btn('Apply edit').click();
    await btn('Run workflow').evaluate(e=>e.scrollIntoView({block:'center'}));
    await shot('RUN','Run the reviewed workflow. Revenue is adjusted for discounts and summed by region.', '[data-action="run"]');
    await btn('Run workflow').click();
    await page.getByText('Verified against expected').waitFor();
    await page.locator('#results').evaluate(e=>e.scrollIntoView({block:'start'}));
    await shot('OUTPUT','The report has five regional totals. Missing regions appear under Unknown.', '.result-body');
    await btn('Step results').click();
    await page.getByRole('list',{name:'Data lineage'}).getByText(/Drop duplicates/).click();
    await page.getByText('5,945 → 5,800',{exact:true}).waitFor();
    await shot('INSPECT','Removing duplicate transaction IDs takes the sales file from 5,945 rows to 5,800.', '.lineage li:nth-child(2)',5);
    await btn('Validation').click();
    await page.getByText('Matches the expected output').waitFor();
    await shot('VALIDATE','Compare the output with the reference. All five rows match.', '.validation-view .callout');
    await btn('SQL').click();
    await page.getByRole('link',{name:'Export SQL'}).waitFor();
    await btn('Output').click();
    await page.locator('#results').evaluate(e=>e.scrollIntoView({block:'start'}));
    await shot('REUSE','Download the report, export the code or save this workflow for next week’s file.', '#results .action-row',5);
    if (process.argv.includes('--encode')) {
      await writeFile(path.join(temp,'frames.txt'),frames.join('\n')+"\nfile '10.png'\n");
      execFileSync(process.env.FFMPEG || 'ffmpeg',['-loglevel','error','-y','-f','concat','-i','frames.txt',
        '-vf','fps=25,format=yuv420p','-c:v','libx264','-preset','fast','-crf','15','-t','44','-movflags','+faststart',
        path.join(repo,'docs/media/unsheet-tour.mp4')],{cwd:temp});
    }
  } finally {
    await browser?.close();
    server.kill();
    await rm(temp,{recursive:true,force:true});
  }
})().catch(e=>{console.error(e);process.exitCode=1});

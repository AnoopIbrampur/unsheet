// Run at the repository root. Stream only generated frames to the local evaluator.
const {chromium}=require('playwright');
const {execFileSync}=require('node:child_process');
const fs=require('node:fs');
const os=require('node:os');
const path=require('node:path');
const {once}=require('node:events');

(async()=>{
  const holdout=process.argv.includes('--holdout');
  const tasks=JSON.parse(execFileSync('python3',['benchmarks/cases.py',...(holdout?['--holdout']:[])]));
  const mod='data:text/javascript;base64,'+fs.readFileSync('web/frames.js').toString('base64');
  const browser=await chromium.launch({executablePath:process.env.UNSHEET_CHROME_PATH});
  const dir=fs.mkdtempSync(path.join(os.tmpdir(),'unsheet-bench-'));
  try {
    const page=await browser.newPage();
    for(const {id,domain,screens} of tasks){
      const style=Math.floor(id/6)%3;
      const width=(holdout?[1280,1024,832]:[1440,1152,960])[style];
      await page.setViewportSize({width,height:width*9/16});
      for(const [i,screen] of screens.entries()){
        const challenge=holdout?`body{font:1.72vw Helvetica;background:repeating-linear-gradient(#fafafa,#fafafa 2vw,#ccc 2.08vw)}
          main{background:#1d2934;color:white;width:35vw;margin:6vw 0 0 52vw;padding:2vw}
          h2{font-size:2.1vw}article{line-height:1.65}aside{float:left;margin:5vw 2vw;white-space:pre;line-height:2.08vw}`:'';
        await page.setContent(`<style>body{margin:0;background:#e6ecee;color:#143034;font:2.1vw Arial}
          header{padding:2vw;background:#155944;color:white}main{margin:4vw 0 0 ${[6,43,22][style]}vw;
          background:white;padding:3vw;width:43vw;border:1px solid #bcc}h2{font-size:2.6vw;margin:0 0 2vw}
          article{line-height:1.85;white-space:pre}${challenge}</style><header>${domain} workbook</header>
          ${holdout?'<aside>North     West     Central<br>380        470       225<br>410        285       139</aside>':''}
          <main><h2>${screen.heading}</h2><article>${screen.controls}</article></main>`);
        await page.screenshot({path:path.join(dir,i+'.png')});
      }
      execFileSync(process.env.FFMPEG?path.resolve(process.env.FFMPEG):'ffmpeg',['-loglevel','error','-y','-framerate','1/2','-i','%d.png',
        '-vf','fps=6','-c:v','libx264','-preset','ultrafast','-crf',String([17,24,30][style]),
        '-pix_fmt','yuv420p','clip.mp4'],{cwd:dir});
      const data=fs.readFileSync(path.join(dir,'clip.mp4')).toString('base64');
      const start=Date.now();
      const frames=await page.evaluate(async({mod,data})=>{
        const {sampleFrames}=await import(mod);
        const url=URL.createObjectURL(new Blob([Uint8Array.from(atob(data),x=>x.charCodeAt(0))],{type:'video/mp4'}));
        try{return await sampleFrames(url,null,{fast:true})}finally{URL.revokeObjectURL(url)}
      },{mod,data});
      if(!process.stdout.write(JSON.stringify({id,width,ms:Date.now()-start,frames})+'\n')) await once(process.stdout,'drain');
    }
  } finally {
    await browser.close();
    fs.rmSync(dir,{recursive:true,force:true});
  }
})().catch(e=>{console.error(e);process.exitCode=1});

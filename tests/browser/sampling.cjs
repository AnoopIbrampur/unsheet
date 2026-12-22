// Exercise the real video decoder and compare sampled action coverage without a model.
const assert = require('node:assert/strict');
const {mkdtempSync,readFileSync,writeFileSync,rmSync} = require('node:fs');
const {spawnSync} = require('node:child_process');
const {tmpdir} = require('node:os');
const {resolve} = require('node:path');
const {chromium} = require('playwright');

(async()=>{
  const root = resolve(__dirname,'../..');
  const moduleURL = 'data:text/javascript;base64,'+readFileSync(resolve(root,'web/frames.js')).toString('base64');
  const {selectFrameTimes} = await import(moduleURL);
  const width = 512;
  const smallChange = new Uint8Array(width*288*4);
  for(let i=0;i<30;i++) smallChange[4*((60+i%4)*width+65+Math.floor(i/4))] = 220;
  const still = new Uint8Array(smallChange.length);
  const probes = [still,still,smallChange,smallChange,still,still].map((pixels,time)=>({pixels,time}));
  assert.equal(selectFrameTimes(probes).length,1);
  assert.deepEqual(selectFrameTimes(probes,{fast:true,width}),[0,2,4]);
  const paneProbes = count=>{
    const pixels=still.slice();
    for(let i=0;i<count;i++) pixels[4*((225+(i>>4))*width+416+(i%16))]=220;
    return [still,pixels,still].map((pixels,time)=>({time,pixels}));
  };
  assert.equal(selectFrameTimes(paneProbes(40),{fast:true,width}).length,1);
  assert.deepEqual(selectFrameTimes(paneProbes(80),{fast:true,width}),[0,1,2]);
  const noisy = Array.from({length:192},(_,time)=>({time,pixels:time%2 ? smallChange : still}));
  const times=selectFrameTimes(noisy,{fast:true,width});
  assert.equal(times.length,24);
  assert.equal(times[0],0);
  assert.equal(times.at(-1),191);
  assert(times.every((time,i)=>!i || (time>times[i-1] && time-times[i-1]<=16)));

  const browser = await chromium.launch({executablePath:process.env.UNSHEET_CHROME_PATH});
  try {
    const page = await browser.newPage();
    async function sample(bytes,fast,point=null,options={}) {
      return page.evaluate(async({moduleURL,b64,fast,point,options})=>{
        const {sampleFrames} = await import(moduleURL);
        const url = URL.createObjectURL(new Blob([Uint8Array.from(atob(b64),s=>s.charCodeAt(0))],{type:'video/mp4'}));
        const start = performance.now();
        const frames = await sampleFrames(url,point,{fast,...options});
        const elapsed = Math.round(performance.now()-start);
        URL.revokeObjectURL(url);
        const image=new Image();
        image.src='data:image/jpeg;base64,'+frames[0].image;
        await image.decode();
        return {times:frames.map(f=>+f.time.toFixed(2)),width:image.width,elapsed,
          total:frames.reduce((sum,f)=>sum+f.image.length,0),max:Math.max(...frames.map(f=>f.image.length))};
      },{moduleURL,b64:bytes.toString('base64'),fast,point,options});
    }
    for(const [clip,seconds,steps] of [['sales',3,3],['formula',1.7,4]]) {
      const bytes = readFileSync(resolve(root,'docs/media',clip+'-recording.mp4'));
      for(const fast of [false,true]) {
        const result=await sample(bytes,fast);
        console.log(clip,fast?'fast':'default',result);
        assert(result.times.length<=(fast?24:8));
        for(let i=0;i<steps;i++) assert(result.times.some(t=>Math.floor(t/seconds)===i));
      }
      assert.deepEqual((await sample(bytes,true,1.1)).times,[1.1]);
    }
    const excelBytes=readFileSync(resolve(root,'docs/media/excel-recording.mp4'));
    for(const area of ['left','right','upperLeft']) {
      const part=await sample(excelBytes,true,null,{area,start:3,end:4.4});
      assert.equal(part.width,790);
      assert(part.times.length>0&&part.times.every(t=>t>=3&&t<4.4));
    }
    await assert.rejects(sample(excelBytes,true,null,{start:6,end:3}),/time range/);
    if (process.env.FFMPEG) {
      // Generate a 120-second synthetic sheet with a static, noisy grid. Only
      // the small formula bar changes, once every five seconds.
      const pngs=await page.evaluate(()=>{
        const c=document.createElement('canvas');
        c.width=1920;
        c.height=1080;
        const ctx=c.getContext('2d');
        ctx.fillStyle='#fff';
        ctx.fillRect(0,0,c.width,c.height);
        ctx.fillStyle='#193f30';
        ctx.font='15px sans-serif';
        for(let r=0;r<44;r++) for(let col=0;col<21;col++) {
          ctx.fillText(String((r*241+col)*35947),col*92,200+20*r);
        }
        return Array.from({length:24},(_,i)=>{
          ctx.fillStyle='#fff';
          ctx.fillRect(80,125,800,40);
          ctx.fillStyle='#101010';
          ctx.font='18px sans-serif';
          ctx.fillText(i%2?'=B2*C2*(1-D2)':'=ROUND(D2+E2, 2)',92,146);
          return c.toDataURL().split(',')[1];
        });
      });
      const dir=mkdtempSync(resolve(tmpdir(),'unsheet-sampling-'));
      let result;
      try {
        pngs.forEach((png,i)=>writeFileSync(resolve(dir,i+'.png'),Buffer.from(png,'base64')));
        const path=resolve(dir,'test.mp4');
        const clip=spawnSync(process.env.FFMPEG,['-v','error','-nostdin','-framerate','1/5',
          '-i',resolve(dir,'%d.png'),'-r','2','-c:v','libx264','-pix_fmt','yuv420p','-g','10',path],
          {timeout:30000,killSignal:'SIGKILL'});
        assert.equal(clip.status,0,String(clip.stderr));
        result=await sample(readFileSync(path),true);
      } finally {
        rmSync(dir,{recursive:true,force:true});
      }
      console.log('long clip',result);
      assert(result.width>=1600);
      assert(result.total<=11900000 && result.max<=800000);
      assert.equal(result.times.length,24);
      assert(result.times.every((t,i)=>Math.floor(t/5)===i));
    }
  } finally {await browser.close();}
})().catch(err=>{console.error(err);process.exitCode=1;});

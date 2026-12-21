const { chromium } = require('playwright');
const { readFile } = require('node:fs/promises');
const { spawnSync } = require('node:child_process');
(async () => {
  const browser = await chromium.launch({executablePath: process.env.UNSHEET_CHROME_PATH});
  try {
    const page = await browser.newPage();
    const module = 'data:text/javascript;base64,' + (await readFile('web/frames.js')).toString('base64');
    const captured = await page.evaluate(async (module) => {
      const canvas = document.createElement('canvas');
      canvas.width = 960;
      canvas.height = 540;
      document.body.append(canvas);
      const ctx = canvas.getContext('2d');
      const draws = [
        {title:'Filter rows', controls:['Column: Status','Operator: equals','Value: Open']},
        {title:'Calculated column', controls:['New column: Total','Formula: =B2*C2']},
        {title:'Group by', controls:['Group by: Region','Column: Total','Function: Sum']},
        {title:'Sort range', controls:['Column: sum_Total','Order: Descending']},
      ];
      function render(index) {
        ctx.fillStyle = '#eef4f1';
        ctx.fillRect(0, 0, 960, 540);
        ctx.fillStyle = 'white';
        ctx.fillRect(142, 70, 676, 380);
        ctx.fillStyle = '#182c28';
        ctx.font = 'bold 45px sans-serif';
        ctx.fillText(draws[index].title, 185, 155);
        ctx.font = '31px sans-serif';
        draws[index].controls.forEach((line, i) => {
          ctx.fillStyle = '#e2ede8';
          ctx.fillRect(185, 198+i*65, 560, 48);
          ctx.fillStyle = '#182c28';
          ctx.fillText(line, 201, 232+i*65);
        });
      }
      render(0);
      const stream = canvas.captureStream(15);
      const recorder = new MediaRecorder(stream, {mimeType:'video/mp4', videoBitsPerSecond:450000});
      const chunks = [];
      recorder.ondataavailable = event => chunks.push(event.data);
      const done = new Promise(resolve => recorder.onstop = resolve);
      recorder.start();
      const started = performance.now();
      await new Promise(resolve => {
        const timer = setInterval(() => {
          const elapsed = performance.now() - started;
          render(Math.min(3, Math.floor(elapsed / 1700)));
          if (elapsed >= 6800) {clearInterval(timer); resolve();}
        }, 67);
      });
      recorder.stop();
      await done;
      stream.getTracks().forEach(track => track.stop());
      const blob = new Blob(chunks, {type:'video/mp4'});
      const url = URL.createObjectURL(blob);
      const frames = await (await import(module)).sampleFrames(url);
      return {frames,clip:Array.from(new Uint8Array(await blob.arrayBuffer()))};
    }, module);
    if (process.argv.includes('--encode')) {
      const save=spawnSync(process.env.FFMPEG || 'ffmpeg', ['-v','error','-y','-i','pipe:0','-an',
        '-c:v','libx264','-crf','15','-pix_fmt','yuv420p','-movflags','+faststart','docs/media/formula-recording.mp4'],
        {input:Buffer.from(captured.clip),stdio:['pipe','inherit','inherit']});
      if (save.status !== 0) throw new Error('Could not finalize the MP4. Check FFMPEG.');
      return;
    }
    const run = spawnSync(process.env.UNSHEET_PYTHON || 'python3', ['-c',await readFile('tests/browser/vision_eval.py','utf8')], {
      input:JSON.stringify(captured.frames), encoding:'utf8', stdio:['pipe','inherit','inherit'],
    });
    if(run.status !== 0) throw new Error('Local formula evaluation failed');
    console.log('Adaptive times', captured.frames.map(frame => frame.time));
  } finally {
    await browser.close();
  }
})().catch(error=>{ console.error(error); process.exitCode=1; });

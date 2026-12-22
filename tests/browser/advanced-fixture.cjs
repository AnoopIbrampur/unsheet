// Synthetic recording for local OCR testing. No desktop, real files or macros are opened.
const {chromium} = require('playwright');
const {mkdtempSync,rmSync,readFileSync} = require('node:fs');
const {tmpdir} = require('node:os');
const {resolve} = require('node:path');
const {execFileSync} = require('node:child_process');
(async()=>{
  const dir=mkdtempSync(resolve(tmpdir(),'unsheet-video-'));
  const browser=await chromium.launch({executablePath:process.env.UNSHEET_CHROME_PATH});
  try {
    const page=await browser.newPage({viewport:{width:1600,height:900}});
    const orders=readFileSync('examples/datasets/advanced.csv','utf8').trim().split('\n').map(row=>row.split(','));
    const style=`<style>
      *{box-sizing:border-box}body{margin:0;font:24px Arial;color:#242c30;background:white}
      header{font:bold 22px Arial;color:white;background:#176947;padding:12px;text-align:center}
      nav{height:70px;background:#f4f6f7;padding:20px;word-spacing:38px;font:22px Arial}
      table{border-collapse:collapse;table-layout:fixed;width:100%}td,th{font:24px Arial;border:1px solid #ccd2d2;padding:10px 18px}
      th,td:first-child{background:#f1f3f5;text-align:center}td:first-child,th:first-child{width:75px}
      tr:nth-child(2) td:not(:first-child){background:#e7f0ea;font-weight:bold}
      main{display:grid;grid-template-columns:155px 90px auto;padding:10px;gap:22px;background:#eee}
      main span{font:26px Arial;background:white;padding:8px 16px}
      aside{background:#f6f7f8;position:absolute;right:0;top:47px;bottom:0;padding:24px;width:660px;border-left:1px solid #bbc6cc}
      section{display:grid;grid-template-columns:1fr 1fr;gap:18px}article{height:174px;font-weight:bold}
      article div{padding:16px 12px;background:white;margin-top:15px;border:1px solid #bbb;height:107px;font-weight:normal}
      pre{font:26px/1.9 Menlo,monospace;padding:24px 42px;color:#17213b}
      footer{position:absolute;bottom:0;background:#eee;width:100%;padding:15px 80px;font-size:20px;}
    </style>`;
    function grid(rows,letters){
      return '<table><tr><th></th>'+Array.from(letters,c=>'<th>'+c+'</th>').join('')+'</tr>'+
        rows.map((row,i)=>'<tr><td>'+(i+1)+'</td>'+row.map(c=>'<td>'+c+'</td>').join('')+'</tr>').join('')+'</table>';
    }
    const title='<header>Quarterly sales</header><nav>Home Insert Formulas Data Review View Developer</nav>';
    const frames=[
      title+'<main><span>F2</span><span>fx</span><span>=XLOOKUP(B2,Rates!A:A,Rates!B:B)</span></main>'+
        grid(orders.map((r,i)=>r.concat(i===0?'Region':i===1?'East':'')),'ABCDEF')+'<footer>Orders　　 Rates</footer>',
      '<header>Microsoft Visual Basic for Applications</header><nav>File Edit View Insert Format Debug Run Tools</nav>'+
        '<pre>Sub CleanOrders()\n    Range("A1").CurrentRegion.RemoveDuplicates Columns:=1, Header:=xlYes\n    Range("A1").CurrentRegion.AutoFilter Field:=4, Criteria1:="Open"\nEnd Sub</pre>',
      title+'<div style="width:840px">'+grid([['Region','Q1','Q2'],['East',160,55],['West',90,85]],'ABC')+'</div>'+
        '<aside><b>PivotTable Fields</b><p>Choose fields to add to report</p><div style="background:white;padding:16px;line-height:1.45">Order<br>SKU<br>Quarter<br>Status<br>Sales<br>Region</div>'+
        '<p>Drag fields between areas below</p><section><article>Filters<div></div></article><article>Columns<div>Quarter</div></article>'+
        '<article>Rows<div>Region</div></article><article>Values<div>Sum of Sales</div></article></section></aside>'
    ];
    // Drag the fields in stages. The changes in the lower right are small.
    const pane=frames[2].replace(/<table>.*?<\/table>/,'');
    const noValue=pane.replace('>Sum of Sales<','><');
    frames.splice(2,0,noValue.replace('<div>Quarter</div>','<div></div>'),noValue);
    for (const [i,html] of frames.entries()){
      await page.setContent(style+html);
      await page.screenshot({path:resolve(dir,i+'.png')});
    }
    execFileSync(process.env.FFMPEG||'ffmpeg',['-v','error','-nostdin','-y','-framerate','1/3','-i',resolve(dir,'%d.png'),
      '-r','10','-g','15','-pix_fmt','yuv420p','-c:v','libx264','-crf','18','-movflags','+faststart',
      'docs/media/advanced-recording.mp4']);
  } finally {await browser.close();rmSync(dir,{recursive:true,force:true});}
})().catch(e=>{console.error(e);process.exitCode=1;});

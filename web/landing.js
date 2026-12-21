import {icon, brand, esc, table} from './ui.js';

const raw = {columns:['transaction_id','region','status','revenue'],rows:[
  ['TX-1042',' North ','Completed',1240],['TX-1042',' North ','Completed',1240],
  ['TX-1043','West','Cancelled',450],['TX-1044','West','Completed',860],
  ['TX-1045','north','Completed',530],['TX-1046',null,'Completed',910],
]};
const unique = raw.rows.filter((row,i) => raw.rows.findIndex(other=>other[0] === row[0])===i);
const completed = unique.filter(row=>row[2] !== 'Cancelled');
const normalized = completed.map(([id, region, status, revenue])=>[id,region ? region.trim().toLowerCase().replace(/^./, c=>c.toUpperCase()) : 'Unknown',status,revenue]);
const grouped = Object.entries(normalized.reduce((totals, row)=>({...totals,[row[1]]:(totals[row[1]] || 0)+row[3]}),{}));
const stages = [
  ['grid','Raw transactions',raw,'Start with the transaction export. This sample includes a duplicate, a cancelled order, and inconsistent regions.'],
  ['layers','Remove duplicates',{...raw,rows:unique},'Keep the first row for each transaction ID.'],
  ['filter','Filter cancelled orders',{...raw,rows:completed},'Remove cancelled orders so they are excluded from the weekly report.'],
  ['refresh','Normalize regions',{...raw,rows:normalized},'Trim extra spaces, standardize casing, and label missing regions as Unknown.'],
  ['check','Aggregate revenue',{columns:['region','total_revenue'],rows:grouped},'Sum revenue within each region and return one row per region.'],
];

export function landing(root) {
  root.innerHTML = `<header class="site-header"><div class="site-wrap header-inner">${brand()}
    <nav aria-label="Main"><a href="#how">How it works</a><a href="#tour">Product tour</a><a href="#validation">Validation</a><a href="#faq">FAQ</a></nav>
    <a class="button small light" href="/app">Open workspace ${icon('diagonal',15)}</a>
  </div></header>
  <main id="main">
    <section class="hero site-wrap">
      <div class="hero-intro">
        <div class="hero-text">
          <h1>Record it once.<br><em>Automate it forever.</em></h1>
        </div>
        <div class="hero-description">
          <p>Give Unsheet a spreadsheet and show it what you do. Review the steps, check the result, and rerun the workflow on next week’s file.</p>
          <div class="hero-actions"><a class="button primary" href="/app?demo=sales">Try the interactive demo ${icon('arrow',17)}</a><a class="button plain" href="/app#new">Create a workflow</a></div>
        </div>
      </div>
      <div class="hero-preview" aria-label="Interactive sales report preview">
        <header class="preview-top">
          <span class="preview-mark">${icon('workflow',18)}</span>
          <div><strong>Weekly sales reporting</strong><span class="preview-context">Sample workflow</span></div>
          <span class="preview-source">${icon('file',15)} transactions.csv</span>
        </header>
        <div class="preview-body">
          <div class="preview-steps" aria-label="Transformation steps">
            ${stages.map(([symbol,title], i) => `<button type="button" data-stage="${i}" aria-pressed="${i === 4}">
              ${icon(symbol,17)}<span>${title}</span>${icon('chevron',14)}</button>`).join('')}
          </div>
          <div class="preview-result">
            <div class="preview-result-head"><div><h2 id="preview-title"></h2><p id="preview-detail"></p></div><span class="preview-count" id="preview-count" role="status"></span></div>
            <div id="preview-table"></div><div class="preview-chart" id="preview-chart"></div>
          </div>
        </div>
      </div>
      <div class="hero-meta">${icon('shield',16)} Local mode available <span></span> CSV and Excel <span></span> Python and SQL export</div>
    </section>
    <section class="site-wrap how" id="how">
      <div class="section-heading"><span class="eyebrow">How it works</span><h2>From spreadsheet to workflow</h2></div>
      <div class="feature-grid">
        <article><span class="feature-icon">${icon('upload')}</span><h3>Start with a spreadsheet</h3><p>Upload CSV or XLSX files and inspect column types, missing values, and sample rows.</p></article>
        <article><span class="feature-icon">${icon('workflow')}</span><h3>Describe the work</h3><p>Draft a workflow from written instructions, then review and edit the proposed steps. In a local workspace with a vision model, a screen recording can also suggest steps from visible actions.</p></article>
        <article><span class="feature-icon">${icon('refresh')}</span><h3>Reuse it next time</h3><p>Save the workflow, upload a fresh file, and rerun the same steps. Download the results or export a Python script.</p></article>
      </div>
    </section>
    <section class="site-wrap product-tour" id="tour">
      <div class="section-heading"><span class="eyebrow">Product tour</span>
        <h2>One report, start to finish</h2>
        <p>Follow a weekly sales export from 5,945 transactions to five regional totals. See how to check the numbers before reusing the workflow.</p>
        <a class="text-link" href="/app?demo=sales">Try it with sample data ${icon('arrow',17)}</a>
      </div>
      <div><video controls playsinline preload="metadata" aria-label="Weekly sales walkthrough with on-screen captions" src="/demo.mp4"></video>
        <details><summary>Read the walkthrough</summary><p>Open the weekly sales demo. Check the sales file and the five-row reference report. Read the supplied instructions and choose Generate workflow. Inspect the eight steps, including the rule excluding cancelled orders. Choose Run workflow. Under Step results, removing duplicate transaction IDs leaves 5,800 rows. Validation compares the five regional totals with the reference. Download the CSV or save the workflow to run it with a fresh file.</p></details></div>
    </section>
    <section class="site-wrap trust" id="validation"><div>
      <span class="eyebrow">Validation</span><h2>See what changed.</h2><p>Compare input and output, inspect the effect of each operation, and check the results against a known expected file.</p>
      <a href="/app?demo=sales" class="text-link">Review a demo workflow ${icon('arrow',17)}</a>
    </div><div class="trust-list"><div>${icon('grid')} <span><b>Before and after</b><small>Check row counts, columns, and values.</small></span></div><div>${icon('shield')} <span><b>Expected-output comparison</b><small>See how closely the run matches your reference data.</small></span></div><div>${icon('terminal')} <span><b>Portable Python</b><small>Run the exported workflow alongside your own scripts.</small></span></div></div></section>
    <section class="site-wrap faq" id="faq"><div class="section-heading"><span class="eyebrow">FAQ</span><h2>Using Unsheet</h2></div><div>
      <details><summary>What work can I automate?</summary><p>Try recurring sales reports, invoice cleanup, or customer reconciliation. Use supported operations such as filters, deduplication, joins, and grouping.</p></details>
      <details><summary>Where do my files go?</summary><p>A local workspace keeps files and history on the computer running Unsheet. A private pilot stores them on the operator’s server. Check Settings before uploading sensitive data.</p></details>
      <details><summary>Can I verify a report before sharing it?</summary><p>Yes. Supply an expected result, review the comparison, and inspect the changes made at each step.</p></details>
      <details><summary>Can I take the automation with me?</summary><p>Download the workflow definition, its processed result, or a standalone Python script. Compatible workflows also export to DuckDB SQL.</p></details>
    </div></section>
  </main>
  <footer class="site-footer"><div class="site-wrap">${brand()}<span>Reusable spreadsheet workflows</span><a class="text-link" href="/app">Open workspace ${icon('diagonal',15)}</a></div></footer>`;

  function draw(index) {
    const [, title, data, detail] = stages[index];
    root.querySelector('#preview-title').textContent = title;
    root.querySelector('#preview-count').textContent = `${data.rows.length} ${index===4?'output rows':'rows'}`;
    root.querySelector('#preview-detail').textContent = detail;
    root.querySelector('#preview-table').innerHTML = table(data);
    const max=Math.max(...grouped.map(([,revenue])=>revenue));
    root.querySelector('#preview-chart').innerHTML = index===4 ? `<div aria-hidden="true" class="report-bars">${grouped.map(([region,revenue])=>`
      <div><span>${esc(region)}</span><div class="report-track"><i style="width:${revenue/max*100}%"></i></div></div>`).join('')}</div>` : '';
    root.querySelectorAll('[data-stage]').forEach(button => {
      button.setAttribute('aria-pressed', Number(button.dataset.stage) === index);
    });
  }
  root.querySelector('.preview-steps').addEventListener('click', event => {
    const button = event.target.closest('[data-stage]');
    if (button) draw(Number(button.dataset.stage));
  });
  draw(4);
}

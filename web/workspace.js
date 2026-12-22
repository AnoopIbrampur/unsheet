import {correctionPanel,correction,schemaOf,remember,forget} from './corrections.js';
import {hasSavedVersion, scheduleForm, scheduleList} from './schedules.js';
import {editStep, readStep, summarizeStep} from './step-editor.js';
import {mergeReading, readingEditor, mergeInterval, scanOptions} from './evidence.js';
import {sampleFrames} from './frames.js';
import {lineage} from './lineage.js';
import {compareVersion} from './versions.js';
import {applyMapping, repairPanel} from './repair.js';
import {icon, esc, brand, number, label, date, table} from './ui.js';

const routes = [
  ['overview','grid','Overview'], ['workflows','workflow','Workflows'],
  ['templates','layers','Templates'], ['history','clock','Execution history'],
  ['schedules','calendar','Schedules'],
  ['files','file','Data files'], ['settings','shield','Settings'],
];
const defaultSummary = {workflow_count:0,run_count:0,rows_processed:0,successful_runs:0,workflows:[],runs:[]};
const samplePrompt = 'Remove duplicate transactions, remove cancelled orders, fill missing regions with Unknown, and calculate total revenue by region.';
const endpoint = (kind,id,suffix='') => `/api/${kind}/${encodeURIComponent(id)}${suffix}`;
const button = (action, text, glyph, variant='light', attrs='') =>
  `<button type="button" class="button ${variant}" data-action="${action}" ${attrs}>${glyph ? icon(glyph,16) : ''}${esc(text)}</button>`;
const empty = (glyph,title,body,action='') =>
  `<div class="empty"><span class="feature-icon">${icon(glyph)}</span><h3>${title}</h3><p>${body}</p>${action}</div>`;

async function api(path, options = {}) {
  const headers = {Accept:'application/json',...options.headers};
  let body = options.body;
  if (options.json !== undefined) {
    headers['Content-Type'] = 'application/json';
    body = JSON.stringify(options.json);
  }
  const response = await fetch(path,{method: options.method || 'GET', headers, body});
  if (response.status === 204) return null;
  const content = response.headers.get('content-type') || '';
  const result = content.includes('json') ? await response.json() : await response.text();
  if (!response.ok) throw Object.assign(new Error(result?.error || result?.detail || `Request failed (${response.status}).`),{status:response.status});
  return result;
}

function recordingDuration(file) {
  return new Promise(resolve=>{
    const url=URL.createObjectURL(file);
    const video=document.createElement('video');
    const finish=duration=>{
      clearTimeout(timer);
      video.onloadedmetadata=null;
      video.onerror=null;
      video.removeAttribute('src');
      URL.revokeObjectURL(url);
      resolve(Number.isFinite(duration) ? duration : null);
    };
    const timer=setTimeout(()=>finish(null),4000);
    video.preload='metadata';
    video.onloadedmetadata=()=>finish(video.duration);
    video.onerror=()=>finish(null);
    video.src=url;
  });
}

export function workspace(root) {
  const state = {
    screen:'overview', busy:false, message:'', error:'',
    overview:defaultSummary, templates:[], workflows:[], history:[], files:[], schedules:[],
    provider:'', operations:{}, prompt:'', sources:{input:null}, expected:null, workflow:null, saved:null,
    result:null, tab:'output', script:null, sql:null, sqlError:'', scheduleInterval:1, scheduleUnit:'1440', scheduleFormOpen:false,scheduleWatchRole:'', versions:null, tolerance:0, ordered:true, comparisonKeys:'',
    demo:null, stepEditor:null, stepDraft:null, recording:null,scan:{}, recordingReview:null, recordingConsent:false,
  };
  const pageTitle = {
    overview:'Overview', new:'Workflow builder', workflows:'Workflows', templates:'Templates',
    history:'Execution history', schedules:'Schedules', files:'Data files', settings:'Settings', result:'Run details',
  };
  let pendingRoute=false;
  const current = () => location.hash.slice(1) || 'overview';
  const navigate = screen => {
    if (current() === screen) render();
    else location.hash = screen;
  };
  async function load(screen) {
    state.screen = Object.hasOwn(pageTitle, screen) ? screen : 'overview';
    state.error = '';
    if (screen === 'overview') state.overview = await api('/api/dashboard');
    if (screen === 'templates' || screen === 'overview') state.templates = await api('/api/templates');
    if (screen === 'workflows' || screen === 'templates') state.workflows = await api('/api/workflows');
    if (screen === 'history') state.history = await api('/api/runs');
    if (screen === 'schedules') state.schedules = await api('/api/schedules');
    if (screen === 'files' || screen === 'new') state.files = await api('/api/files');
  }
  async function routeFromHash() {
    if (state.busy) { pendingRoute=true; return; }
    return job(async()=>{
      await load(current());
      state.message='';
      window.scrollTo({top:0});
    },'Loading workspace…');
  }
  async function job(work, message='') {
    if (state.busy) return;
    state.busy = true;
    state.message = message;
    state.error = '';
    render(false);
    try {
      await work();
    } catch (error) {
      state.error = error instanceof Error ? error.message : String(error);
      state.message = '';
    } finally {
      state.busy = false;
      render();
      if (state.error) root.querySelector('.notice.error')?.focus();
      if (pendingRoute) { pendingRoute=false; await routeFromHash(); }
    }
  }
  function reset() {
    Object.assign(state,{prompt:'',sources:{input:null},expected:null,workflow:null,saved:null,result:null,
      tab:'output',script:null,sql:null,sqlError:'',scheduleInterval:1,scheduleUnit:'1440',scheduleFormOpen:false,scheduleWatchRole:'',versions:null,tolerance:0,ordered:true,comparisonKeys:'',demo:null,stepEditor:null,stepDraft:null,recording:null,scan:{},recordingReview:null,recordingConsent:false});
  }
  async function demo(id) {
    const loaded = await api(endpoint('demos', id),{method:'POST'});
    reset();
    state.sources = loaded.inputs;
    state.expected = loaded.expected;
    state.prompt = loaded.prompt;
    state.demo = loaded;
    state.screen = 'new';
    history.replaceState(null,'','/app#new');
    state.message = `${loaded.name} loaded.`;
  }
  function templateCards(templates, compact=false) {
    if (!templates.length) return empty('layers','No templates available','Refresh the workspace to try again.');
    return `<div class="template-grid ${compact ? 'compact' : ''}">${templates.map((item,index)=>`
      <article class="card template-card"><span class="feature-icon">${icon(['grid','workflow','file','filter'][index%4])}</span>
        <h3>${esc(item.name)}</h3><p>${esc(item.description || item.prompt)}</p>
        ${button('demo','Load demo','arrow','plain',`data-id="${esc(item.id)}"`)}</article>`).join('')}</div>`;
  }
  function savedRows(items, copy=false) {
    if (!items.length) return empty('workflow','No saved workflows','Save a reviewed workflow to reuse it with a fresh file.',button('new','Create a workflow','plus','light'));
    return `<div class="record-list">${items.map(item=>`<button type="button" data-action="${copy ? 'copy-workflow' : 'open-workflow'}" data-id="${esc(item.id)}">
      <span class="list-icon">${icon('workflow',17)}</span><span><b>${esc(item.name || item.workflow?.name)}</b><small>Version ${number(item.version || 1)} · ${date(item.updated_at || item.created_at)}</small></span>${icon('chevron',16)}</button>`).join('')}</div>`;
  }
  function runRows(items) {
    if (!items.length) return empty('clock','No runs yet','Run a workflow to see results and validation here.');
    return `<div class="record-list">${items.map(item=>`<button type="button" data-action="open-run" data-id="${esc(item.id)}">
      <span class="list-icon">${icon('clock',17)}</span><span><b>${esc(item.name || item.workflow?.name || 'Workflow run')}</b><small>${date(item.created_at)} · ${number(item.rows_processed)} rows processed</small></span>
      <span class="pill">${esc(label(item.status))}</span>${icon('chevron',16)}</button>`).join('')}</div>`;
  }
  function overview() {
    const counts = [['Saved workflows','workflow',state.overview.workflow_count],['Executions','clock',state.overview.run_count],
      ['Rows processed','grid',state.overview.rows_processed],['Successful runs','check',state.overview.successful_runs]];
    const firstVisit = !state.overview.workflow_count && !state.overview.run_count;
    const guide = `<section class="first-report" aria-label="First report">
      <div><span class="eyebrow">Guided example</span><h2>Make your first sales report</h2>
      <p>Start with 5,945 sample transactions. Review how Unsheet calculates revenue, then check the totals against a finished report.</p></div>
      <div>${button('demo','Start walkthrough','arrow','primary','data-id="sales"')}
      <a href="/#tour" class="button plain">${icon('video',16)} Watch the tour</a></div>
    </section>`;
    return `<div class="page-head"><div><h1>Overview</h1><p>Build, validate, and reuse your spreadsheet workflows.</p></div></div>
      ${firstVisit ? guide : `<dl class="metrics">${counts.map(([name,glyph,count])=>`<div><dt>${esc(name)} ${icon(glyph,18)}</dt><dd>${number(count)}</dd></div>`).join('')}</dl>`}
      <section><div class="section-line"><h2>Start with an example</h2><a href="#templates" class="text-link">All templates ${icon('arrow',15)}</a></div>${templateCards(state.templates,true)}</section>
      <div class="split"><section class="card list-card"><div class="section-line"><h2>Recent workflows</h2><a href="#workflows">View all</a></div>${savedRows(state.overview.workflows || [])}</section>
      <section class="card list-card"><div class="section-line"><h2>Recent runs</h2><a href="#history">View all</a></div>${runRows(state.overview.runs || [])}</section></div>`;
  }
  function sourceCard(role, file, expected=false) {
    const profile = file?.profile || {};
    const safeRole = esc(role);
    const sheets = file?.sheets || [];
    return `<article class="source">
      <div class="source-head"><div class="source-title"><span class="feature-icon">${icon(expected?'check':'file',17)}</span>
        <div><h3>${esc(expected ? 'Expected output' : label(role))}</h3><p>${file ? `${esc(file.name)} · ${number(profile.row_count)} rows · ${number(profile.columns?.length)} columns` : 'No file selected'}</p></div></div>
        ${file ? button('remove-source','Remove','close','plain',`data-role="${safeRole}"`) : ''}
      </div>
      ${!file ? `<label class="drop-zone" data-drop="${safeRole}">${icon('upload',19)}<span><b>Choose a file</b> or drag it here</span><small>CSV or Excel (.xlsx, .xlsm)</small><input type="file" data-file-role="${safeRole}" aria-label="Upload ${safeRole}" accept=".csv,.xlsx,.xlsm"></label>`
        : `<details class="data-details"><summary>Preview dataset</summary>${table(profile.preview,{index:true,limit:8,name:`${role} preview`})}
          ${profile.columns?.length ? `<div class="schema">${profile.columns.map(column=>`<span><b>${esc(column.name)}</b> ${esc(column.type)}${column.nulls ? ` · ${number(column.nulls)} missing` : ''}</span>`).join('')}</div>` : ''}</details>`}
      ${sheets.length > 1 ? `<label class="field sheet-field">Worksheet<select data-resheet="${safeRole}">${sheets.map(sheet=>`<option ${sheet === file.sheet?'selected':''}>${esc(sheet)}</option>`).join('')}</select></label>` : ''}
      ${file?.name?.toLowerCase().endsWith('.xlsm')?'<p class="fine">Only saved worksheet values are read. Embedded VBA stays inactive.</p>':''}
      ${!expected && sheets.length>1 ? `<label class="field sheet-field">Add a lookup worksheet<select data-lookup-sheet="${safeRole}"><option value="">Choose another sheet</option>${sheets.filter(sheet=>sheet!==file.sheet).map(sheet=>`<option>${esc(sheet)}</option>`).join('')}</select></label>`:''}
      ${!file && state.files.length ? `<label class="field existing">Or use a workspace file<select data-existing="${safeRole}"><option value="">Select a file</option>${state.files.map(candidate=>`<option value="${esc(candidate.id)}">${esc(candidate.name)}${candidate.sheet?` · ${esc(candidate.sheet)}`:''}</option>`).join('')}</select></label>` : ''}
    </article>`;
  }
  function workflowSteps() {
    if (!state.workflow) return '';
    const workflow = state.workflow;
    const steps=state.stepDraft ? [...workflow.steps,state.stepDraft] : workflow.steps;
    const columns=[...new Set(Object.values(state.sources).flatMap(file=>file?.profile?.columns?.map(column=>column.name) || []))];
    return `<section class="card work-panel" id="review">
      <div class="panel-head"><span class="step-index">3</span><div><h2>Review proposed steps</h2><p>Check the inputs and logic before running the workflow.</p></div></div>
      <label class="field">Workflow name<input id="workflow-name" value="${esc(workflow.name)}" maxlength="120"></label>
      ${workflow.summary ? `<p>${esc(workflow.summary)}</p>` : ''}
      ${workflow.inputs?.length ? `<div class="schema">${workflow.inputs.map(input=>`<span><b>${esc(input.id)}</b> ${esc(input.required_columns?.join(', '))}</span>`).join('')}</div>` : ''}
      ${repairPanel(workflow,state.sources)}
      ${workflow.warnings?.length || workflow.assumptions?.length ? `<div class="callout" role="note">
        ${workflow.warnings?.length ? `<b>Review before execution</b><ul>${workflow.warnings.map(warning=>`<li>${esc(warning)}</li>`).join('')}</ul>` : ''}
        ${workflow.assumptions?.length ? `<b>Assumptions</b><ul>${workflow.assumptions.map(note=>`<li>${esc(note)}</li>`).join('')}</ul>` : ''}
      </div>` : ''}
      ${workflow.expected_output_schema?.length ? `<p class="fine"><b>Expected output columns</b> ${esc(workflow.expected_output_schema.join(', '))}</p>` : ''}
      ${workflow.validation_recommendations?.length ? `<p class="fine"><b>Suggested checks</b> ${esc(workflow.validation_recommendations.join(' '))}</p>` : ''}
      <ol class="step-list">${steps.map((step,index)=>`<li><div class="step-line"><span class="step-index">${index+1}</span><div><b>${esc(state.operations[step.operation]?.description || label(step.operation))}</b>
        <small>${esc(summarizeStep(step) || step.description || '')}</small></div>
        ${button('edit-step',state.stepEditor===index?'Close':'Edit','code','plain',`data-index="${index}"`)}
        ${button('move-step','↑',null,'plain',`data-index="${index}" aria-label="Move step ${index+1} up" ${index===0 || index===workflow.steps.length?'disabled':''}`)}
        ${button('delete-step','', 'trash','plain',`data-index="${index}" aria-label="Remove step ${index+1}"`)}</div>
        ${state.stepEditor===index ? editStep(step,state.operations[step.operation],columns,index,{
          apply:button('apply-step','Apply edit','check','primary',`data-index="${index}"`),
          json:button('apply-json','Apply JSON', 'code','light',`data-index="${index}"`),
        }):''}
      </li>`).join('')}</ol>
      <div class="action-row"><label class="field step-option"><select id="operation-choice" aria-label="Operation to add">
        ${Object.keys(state.operations).map(operation=>`<option value="${esc(operation)}">${esc(label(operation))}</option>`).join('')}
      </select></label>${button('add-step','Add step','plus','light')}${button('save',state.saved?'Save new version':'Save workflow','workflow','light')}
        ${state.saved ? button('versions','Version history','clock','plain') : ''}
        ${button('run','Run workflow','arrow','primary',workflow.steps.length?'':'disabled')}</div>
      ${scheduleForm(state,button)}
      ${state.versions ? `<div class="record-list static" aria-label="Workflow versions">${state.versions.map(version=>`<div>
        <span class="list-icon">${icon('clock',16)}</span><span><b>Version ${number(version.version)}</b><small>${date(version.created_at)}</small></span>
        ${button('use-version','Open as draft','workflow','plain',`data-id="${version.version}"`)}</div>
        ${compareVersion(version,state.versions[0])}`).join('')}</div>` : ''}
    </section>`;
  }
  function recordingPanel() {
    const recording=state.recording;
    const review=state.recordingReview;
    const roles=Object.keys(selected());
    const primary=roles.includes(state.scan.primary)?state.scan.primary:roles.includes('input')?'input':roles[0];
    return `<details class="expected-panel" id="recording-panel" ${recording?'open':''}>
      <summary>Reference screen recording</summary>
      ${!review?correctionPanel(null,button):''}
      ${recording ? `<div class="recording"><div class="source-head"><b>${esc(recording.name)}</b>
        ${button('delete-recording','Remove','close','plain')}</div>
        ${recording.name==='excel-recording.mp4'?'<p>Sample Excel windows show four formula selections and a sort dialog. Check that you want the proposed sort before running.</p>':''}
        ${recording.name==='complex-recording.mp4'?'<p>Excel captures and a simulated sort dialog show four formulas, an Open orders filter and two sort levels. Check the repeated Total formula and the final row order.</p>':''}
        ${recording.name==='stock-recording.mp4'?'<p>This simulated VBA editor shows an inventory check across three views. Verify the overlapping lines and the three positive shortages. No VBA runs.</p>':''}
        ${recording.name==='tiers-recording.mp4'?'<p>Excel capture with synthetic invoices and simulated VBA and pivot screens. Check the spend thresholds, the Open filter and each month’s share of its tier. No VBA runs.</p>':''}
        ${recording.name==='advanced-recording.mp4'?'<p>Simulated Excel workflow with two inputs. Verify the lookup, duplicate removal, Open filter and quarterly totals. No VBA runs.</p>':''}
        <video id="reference-video" controls playsinline preload="metadata" src="${endpoint('recordings',recording.id,'/media')}"></video>
        ${state.busy?'<div id="vision-progress" role="status"></div>':''}
        ${state.provider==='openai'? `<label class="consent"><input id="recording-consent" type="checkbox" ${state.recordingConsent?'checked':''}> Send this recording, instructions, and input column metadata to OpenAI</label>`:''}
        ${state.localVision ? `${roles.length>1?`<label class="field">Main input<select id="vision-primary">${roles.map(role=>`<option ${role===primary?'selected':''} value="${esc(role)}">${esc(role)} · ${esc(state.sources[role].sheet||state.sources[role].name)}</option>`).join('')}</select></label>`:''}
        <label class="field">Local vision model<select id="vision-model">
          ${state.visionModels.map(model=>`<option value="${esc(model)}" ${model===state.visionModel?'selected':''}>${model==='apple-vision'?'Apple Vision · fast Excel scan':model.endsWith(':9b')?'Qwen 9B · detailed':'Qwen 2B · general'}</option>`).join('')}
        </select></label><p>Scan the clip, then pause on a missed step and choose Read current frame. You can switch models for that frame. A full scan replaces earlier readings.</p>${scanOptions(state.scan)}` : ''}
        <div class="action-row">${state.localVision ? button('read-point','Read current frame','clock','light') : ''}${state.localVision ? button('local-review','Read frames locally','video','primary') : ''}${button('analyze-recording',state.provider==='openai'?'Analyze recording':'Prepare manual review','video','light')}</div>
        ${review ? `<div class="callout"><b>${esc(label(review.status))}</b><p>${esc(review.message)}</p>
          ${review.reference_check?'<p data-reference-check><strong>'+esc(review.reference_check.message)+'</strong></p>':''}
          ${review.ambiguities?.length?`<ul>${review.ambiguities.map(item=>`<li>${esc(item)}</li>`).join('')}</ul>`:''}</div>
          ${review.observations?.length?`<div class="record-list static">${review.observations.map(item=>`<div>
            ${button('seek-recording',`${Number(item.timestamp_start).toFixed(1)}s`, 'clock','light',`data-time="${Number(item.timestamp_start)}"`)}
            <span><b>${esc(item.observed_action)}</b><small>${item.translated_operations?esc(item.translated_operations.map(label).join(' → '))+' · ':''}${item.translated_operations?'<span style="display:block;white-space:pre-wrap;overflow-wrap:anywhere">'+esc(item.evidence)+'</span>':esc(item.evidence)}${item.repeated_formula?' · Already counted':Number.isInteger(item.rows_after)?' · '+Number(item.rows_before).toLocaleString()+' → '+item.rows_after.toLocaleString()+' rows':''}${item.requires_confirmation?' · Confirmation required':''}</small></span></div>`).join('')}</div>`:''}
          ${correctionPanel(review,button)}
          ${readingEditor(review,button)}
          ${review.workflow&&!review.dirty?button('recording-workflow','Review suggested workflow','workflow','light'):''}`:''}
        </div>` : `<label class="field recording">Upload MP4, MOV, or WebM<input id="recording-file" type="file" accept=".mp4,.mov,.webm"></label>`}
    </details>`;
  }

  function builder() {
    const roles = [...new Set([...Object.keys(state.sources),...(state.workflow?.inputs || []).map(spec=>spec.id)])];
    if (!roles.length) roles.push('input');
    return `<div class="page-head"><div><h1>${esc(state.saved?.name || state.demo?.name || 'New workflow')}</h1><p>Start with your data, describe the job, and review the result.</p></div>
      <a class="button light" href="#templates">${icon('layers',16)} Start with a template</a></div>
      <nav class="builder-stages" aria-label="Workflow stages">
        ${[['sources','Inputs',true],['instructions','Instructions',true],['review','Review',Boolean(state.workflow)],['results','Results',Boolean(state.result)]]
          .map(([id,name,enabled],index)=>`<button type="button" data-action="jump" data-id="${id}" ${enabled?'':'disabled'}><span>${index+1}</span>${name}</button>`).join('')}
      </nav>
      ${state.demo && !state.workflow && !state.recording ? `<aside class="demo-next">
        <div><b>Sample files loaded</b><p>The source and reference report are ready. Read the sample instructions, then choose <strong>Generate workflow</strong>.</p></div>
        ${button('jump','Read instructions','arrow','light','data-id="instructions"')}
      </aside>` : ''}
      <div class="workbench">
      <section class="card work-panel" id="sources"><div class="panel-head"><span class="step-index">1</span><div><h2>Add input files</h2><p>Use the same role name when rerunning with a new file.</p></div></div>
        <div class="source-list">${roles.map(role=>sourceCard(role,state.sources[role])).join('')}</div>
        <div class="action-row">${button('add-source','Add input','plus','plain')}</div>
        ${state.localVision?'<p class="fine">For a lookup, add the referenced sheet as an input. Match its role to the sheet name, using underscores for spaces.</p>':''}
        <details class="expected-panel" ${state.expected?'open':''}><summary>Compare against expected output</summary>
          ${sourceCard('__expected',state.expected,true)}<div class="comparison-options">
          <label class="field">Numeric tolerance<input id="tolerance" type="number" min="0" step="any" value="${esc(state.tolerance)}"></label>
          <label class="field">Comparison keys (optional)<input id="comparison-keys" value="${esc(state.comparisonKeys)}" placeholder="e.g. region, date"></label>
          <label><input id="ordered" type="checkbox" ${state.ordered?'checked':''}> Require matching row order</label></div>
          <p class="fine">Tolerance is the allowed numeric difference. Enter comma-separated key columns to align rows by value.</p></details>
      </section>
      <section class="card work-panel" id="instructions"><div class="panel-head"><span class="step-index">2</span><div><h2>Describe the workflow</h2><p>Include the columns, rules, and result you want.</p></div><span class="pill">${esc(label(state.provider || 'Local generator'))}</span></div>
        <label class="field">Workflow instructions<textarea id="instruction" maxlength="4000" rows="5" placeholder="${esc(samplePrompt)}">${esc(state.prompt)}</textarea></label>
        ${state.localVision && !state.recording ? `<div class="action-row">${button('example-video','Try a local video example','video','light')}${button('formula-video','Try a formula recording','grid','light')}${state.visionModels.includes('apple-vision')?button('excel-video','Try Excel formulas','grid','light')+button('complex-video','Try multi-step Excel','grid','light')+button('advanced-video','Try lookup and pivot','grid','light')+button('tiers-video','Try pricing tiers','grid','light')+button('stock-video','Try a scrolling macro','grid','light'):''}</div>` : ''}
        ${recordingPanel()}
        <div class="action-row">${state.demo?.workflow ? button('demo-workflow','Load predefined workflow','workflow','light') : ''}${button('generate','Generate workflow','arrow','primary')}${!state.demo && state.expected && Object.values(state.sources).filter(Boolean).length===1 ? button('infer','Infer from file comparison','grid','light') : ''}</div>
      </section>
      ${workflowSteps()}
      ${state.result ? results() : ''}
      </div>`;
  }
  function validationView(run) {
    const before=run.profile_before;
    const after=run.profile_after;
    const metrics=before && after ? table({
      columns:['Metric','Input','Output'],
      rows:[['Rows',before.rows,after.rows],['Columns',before.columns,after.columns],
        ['Missing values',before.missing_values,after.missing_values],
        ['Duplicate rows',before.duplicate_rows,after.duplicate_rows]],
    },{name:'Input and output profile'}) : '';
    const validation=run.validation;
    if (!validation) return `<div class="validation-view">
      <p class="subtle">No expected file was supplied for this run. Review the data profile and step results before reusing it.</p>${metrics}</div>`;
    const comparison = [
      ['Expected rows',validation.expected_rows],['Output rows',validation.output_rows],
      ['Missing rows',validation.missing_rows],['Extra rows',validation.extra_rows],
      ['Mismatched rows',validation.mismatched_rows],
    ].filter(([,value])=>typeof value==='number');
    return `<div class="validation-view"><div class="callout ${validation.matched?'success':''}">
      <b>${validation.matched?'Matches the expected output':'Differences found'}</b>
      ${validation.error?`<p>${esc(validation.error)}</p>`:''}
      ${comparison.length?`<dl class="validation-counts">${comparison.map(([title,value])=>`<div><dt>${title}</dt><dd>${number(value)}</dd></div>`).join('')}</dl>`:''}
      ${validation.missing_columns?.length?`<p><b>Missing columns</b> ${esc(validation.missing_columns.join(', '))}</p>`:''}
      ${validation.extra_columns?.length?`<p><b>Extra columns</b> ${esc(validation.extra_columns.join(', '))}</p>`:''}
      <details><summary>Comparison details</summary><pre>${esc(JSON.stringify(validation,null,2))}</pre></details>
    </div>${metrics}</div>`;
  }

  function results() {
    const run = state.result;
    const id = run.id;
    const validation = run.validation;
    const tabs = [['output','Output'],['input','Input'],['validation','Validation'],['steps','Step results'],['python','Python'],['sql','SQL']];
    let body = '';
    if (state.tab === 'output') body = run.error ? `<div class="notice error" role="alert">${esc(run.error)}</div>` : table(run.output,{index:true,name:'Workflow output'});
    if (state.tab === 'input') body = table(run.input_preview,{index:true,name:'Original data'});
    if (state.tab === 'steps') body = lineage(run);
    if (state.tab === 'validation') body = validationView(run);
    if (state.tab === 'python') body = state.script ? `<pre class="code-block"><code>${esc(state.script)}</code></pre>` : '<p class="subtle">Loading exported Python…</p>';
    if (state.tab === 'sql') body = state.sql ? `<pre class="code-block"><code>${esc(state.sql)}</code></pre>`
      : state.sqlError ? `<p class="callout">${esc(state.sqlError)}</p>` : '<p class="subtle">Checking SQL compatibility…</p>';
    return `<section class="card work-panel" id="results">
      <div class="panel-head"><span class="step-index">${icon('check',17)}</span><div><h2>Execution results</h2><p>${run.input_rows == null ? `${number(run.rows_processed)} rows processed` : `${number(run.input_rows)} input rows · ${number(run.output_rows)} output rows`} · ${esc(label(run.status || 'Executed'))}</p></div>
        ${validation ? `<span class="pill ${validation.matched?'green':'amber'}">${validation.matched?'Verified against expected':'Differences found'}</span>` : ''}</div>
      ${run.warnings?.length ? `<div class="callout"><b>Run warnings</b><ul>${run.warnings.map(warning=>`<li>${esc(warning)}</li>`).join('')}</ul></div>` : ''}
      <div class="tabs" aria-label="Result views">${tabs.map(([tab,title])=>`<button type="button" data-action="tab" data-tab="${tab}" aria-pressed="${state.tab===tab}">${title}</button>`).join('')}</div>
      <div class="result-body">${body}</div>
      <div class="action-row">${run.output ? `<a class="button primary" href="${endpoint('runs',id,'/download')}" download>${icon('download',16)} Download CSV</a>` : ''}
      <a class="button light" href="${endpoint('runs',id,'/python')}" download>${icon('code',16)} Export Python</a>
      ${state.sql ? `<a class="button light" href="${endpoint('runs',id,'/sql')}" download>${icon('terminal',16)} Export SQL</a>` : ''}
      ${run.output ? `<a class="button light" href="${endpoint('runs',id,'/bundle')}" download>${icon('download',16)} Automation bundle</a>` : ''}
      <a class="button light" href="${endpoint('runs',id,'/json')}" download>${icon('workflow',16)} Workflow JSON</a>
      <a class="button light" href="${endpoint('runs',id,'/validation')}" download>${icon('shield',16)} Validation report</a>
      ${state.screen === 'new' && !state.saved ? button('save','Save workflow','workflow','light') : ''}</div>
    </section>`;
  }
  function workspaceLabel() {
    return state.pilot == null ? 'Workspace' : state.pilot ? 'Private pilot' : 'Local workspace';
  }
  function storageNotice() {
    const location = state.pilot
      ? 'Files, recordings and workflow history are stored on the pilot operator’s server. Upload only approved data.'
      : 'This single-user workspace stores files and history on this computer.';
    const retention = state.retentionDays
      ? ` Runs and recordings expire after ${number(state.retentionDays)} days. Uploaded inputs and saved workflows are kept until removed.`
      : '';
    return `<h2>${state.pilot ? 'Server storage' : 'Local storage'}</h2>
      <p>${location}${retention} Use <a class="text-link" href="#files">Data files</a> to remove uploaded files. Existing run history may still contain values from those files.</p>`;
  }
  function heading(title,description,action='') {
    return `<div class="page-head"><div><span class="eyebrow">${workspaceLabel()}</span><h1>${title}</h1><p>${description}</p></div>${action}</div>`;
  }
  function fileRows() {
    return state.files.length ? `<div class="record-list static">${state.files.map(file=>`<div>
      <span class="list-icon">${icon('file',17)}</span><span><b>${esc(file.name)}</b><small>${number(file.profile?.row_count)} rows${file.sheet?` · ${esc(file.sheet)}`:''}</small></span>
      ${button('delete-file','Delete','trash','plain',`data-id="${esc(file.id)}"`)}</div>`).join('')}</div>`
      : empty('file','No files in this workspace','Upload a spreadsheet or load a demo to get started.',button('new','Create a workflow','plus','light'));
  }
  function screenView() {
    switch(state.screen) {
      case 'new': return builder();
      case 'workflows': return heading('Workflows','Reopen a saved workflow and rerun it with compatible data.',button('new','New workflow','plus','primary'))+`<section class="card">${savedRows(state.workflows)}</section>`;
      case 'templates': return heading('Templates','Explore synthetic datasets and reusable workflow examples.') +
        templateCards(state.templates) + (state.workflows.length ? `<section class="card work-panel">
          <h2>Use a saved workflow as a template</h2><p>Select a workflow to create an independent copy with fresh inputs.</p>
          ${savedRows(state.workflows,true)}</section>` : '');
      case 'schedules': return heading('Schedules','Manage recurring runs of saved workflows.',button('refresh-schedules','Refresh','refresh','light'))+
        '<p class="schedule-note">Schedules run while the Unsheet server is active. Refresh to see the latest checks.</p>'+scheduleList(state.schedules,button,empty);
      case 'history': return heading('Execution history','Inspect past runs, validation reports, and exports.')+`<section class="card">${runRows(state.history)}</section>`;
      case 'files': return heading('Data files','Review and manage spreadsheets stored in this workspace.',button('new','Add files to a workflow','upload','primary'))+`<section class="card">${fileRows()}</section>`;
      case 'settings': return heading('Settings','Review how this Unsheet instance processes and stores data.')+`<section class="card work-panel"><h2>Workflow provider</h2><p><span class="pill green">${esc(label(state.provider || 'Local generator'))}</span></p><p>The local provider works without an API key. A configured OpenAI provider receives instructions and column metadata for workflow generation.</p>${storageNotice()}</section>`;
      case 'result': return heading('Run details','Review the saved output and validation from this execution.',`<a class="button light" href="#history">${icon('clock',16)} Execution history</a>`)+(state.result ? results() : empty('clock','Select a run','Use execution history to open a saved run.'));
      default: return overview();
    }
  }
  function render(scroll=false) {
    const focus = document.activeElement;
    const action = focus?.dataset?.action;
    const focusId = focus?.id;
    const focusData = focus?.dataset;
    const selection = focus?.tagName === 'TEXTAREA' || focus?.type === 'text' ? [focus.selectionStart,focus.selectionEnd] : null;
    root.className = 'workspace';
    root.innerHTML = `<aside class="sidebar">${brand()}

        ${button('new','New workflow','plus','primary side-create')}
        <nav aria-label="Workspace navigation">${routes.map(([page,glyph,title])=>`<a href="#${page}" ${state.screen===page?'aria-current="page"':''}>${icon(glyph,18)}<span>${title}</span></a>`).join('')}</nav>
        <div class="sidebar-footer"><span class="status-dot"></span> ${workspaceLabel()}</div>
      </aside>
      <div class="workspace-main">
        <header class="work-header"><span>Workspace ${icon('chevron',13)} <b>${pageTitle[state.screen]}</b></span><a href="/" class="text-link">Product home ${icon('diagonal',14)}</a></header>
        <main id="main" tabindex="-1" class="work-content" aria-busy="${state.busy}">
          ${state.error ? `<div class="notice error" tabindex="-1" role="alert">${esc(state.error)}</div>`:''}
          ${state.message ? `<div class="notice ${state.busy?'busy':'ok'}" role="status">${state.busy?'<span class="spinner"></span>':icon('check',16)}${esc(state.message)}</div>`:''}
          ${screenView()}
        </main>
      </div>`;
    if (state.busy) root.querySelectorAll('button[data-action], #vision-model, [data-scan], [data-reading], [data-skip]').forEach(control=>control.disabled=true);
    if (focusId) {
      const replacement = document.getElementById(focusId);
      replacement?.focus({preventScroll:true});
      if (selection && replacement?.setSelectionRange) replacement.setSelectionRange(...selection);
    } else if (action) {
      const replacement = [...root.querySelectorAll('button[data-action]')].find(control=>
        control.dataset.action===action && control.dataset.id===focusData.id
        && control.dataset.tab===focusData.tab && control.dataset.index===focusData.index);
      replacement?.focus({preventScroll:true});
    }
    if (scroll) window.scrollTo({top:0});
  }
  function clearReferenceCheck() {
    if (state.recordingReview) delete state.recordingReview.reference_check;
    root.querySelector('[data-reference-check]')?.remove();
  }
  const setSource = (role, file) => {
    clearReferenceCheck();
    if (role === '__expected') state.expected = file;
    else state.sources = {...state.sources,[role]:file};
    if (role !== '__expected') {
      if (state.recordingReview?.readings?.length) {
        state.recordingReview={readings:state.recordingReview.readings,dirty:true,status:'requires_review',
          message:'Inputs changed. Rebuild the readings against the selected sheets or scan again.'};
      } else state.recordingReview=null;
    }
    if (state.screen === 'new') state.result = null;
  };
  const selected = () => Object.fromEntries(Object.entries(state.sources).filter(([,file])=>file?.id).map(([role,file])=>[role,file.id]));
  const requireFiles = () => {
    const inputs = selected();
    if (!Object.keys(inputs).length) throw new Error('Add a spreadsheet first.');
    return inputs;
  };
  const showPanel = id => requestAnimationFrame(()=>{
    const panel=document.getElementById(id);
    const target=panel?.querySelector('h2');
    target?.setAttribute('tabindex','-1');
    target?.focus({preventScroll:true});
    const reduce=matchMedia('(prefers-reduced-motion: reduce)').matches;
    panel?.scrollIntoView({block:'start',behavior:reduce?'instant':'smooth'});
  });
  async function upload(role,file,sheet='') {
    if (!file) return;
    await job(async()=>{
      const query = new URLSearchParams({name:file.name});
      if (sheet) query.set('sheet',sheet);
      const descriptor = await api(`/api/files?${query}`,{method:'POST',body:file});
      setSource(role,descriptor);
      state.files = [descriptor,...state.files];
      state.message = `${descriptor.name} uploaded.`;
    },'Reading spreadsheet…');
  }
  async function action(control) {
    const {action:name,id,role,index,tab} = control.dataset;
    const n = Number(index);
    if (state.busy) return;
    if (name==='jump') { showPanel(id); return; }
    if (name==='create-schedule') return job(async()=>{
      if (!hasSavedVersion(state.saved,state.workflow)) throw new Error('Save this workflow version before scheduling it.');
      const files=requireFiles();
      const roles=state.saved.workflow.inputs.map(input=>input.id);
      if (roles.some(role=>!files[role])) throw new Error('Select each scheduled input file.');
      const intervalMinutes=Number(state.scheduleInterval)*Number(state.scheduleUnit);
      if (!Number.isInteger(intervalMinutes) || intervalMinutes<1 || intervalMinutes>525600) throw new Error('Choose a whole interval from one minute to one year.');
      await api('/api/schedules',{method:'POST',json:{workflow_id:state.saved.id,version:state.saved.version,
        inputs:Object.fromEntries(roles.map(role=>[role,files[role]])),interval_minutes:intervalMinutes,
        watch_role:state.scheduleWatchRole || undefined,
        expected_id:state.expected?.id,ordered:state.ordered,tolerance:state.tolerance,
        keys:state.comparisonKeys.split(',').map(key=>key.trim()).filter(Boolean)}});
      await load('schedules');
      history.replaceState(null,'','/app#schedules');
      state.message='Schedule created.';
      window.scrollTo({top:0});
    },'Creating schedule…');
    if (name==='refresh-schedules') return job(async()=>{
      state.schedules=await api('/api/schedules');
      state.message='';
    },'Refreshing schedules…');
    if (['schedule-run','schedule-toggle','schedule-delete'].includes(name)) {
      const schedule=state.schedules.find(item=>item.id===id);
      if (!schedule || (name==='schedule-delete' && !window.confirm(`Delete the schedule for ${schedule.name}?${schedule.watch_role?' Files in its inbox will remain on disk.':''}`))) return;
      return job(async()=>{
        const checked=name==='schedule-run' ? await api(endpoint('schedules',id,'/run'),{method:'POST'}) : null;
        if (name==='schedule-toggle') await api(endpoint('schedules',id),{method:'PATCH',json:{enabled:!schedule.enabled}});
        if (name==='schedule-delete') await api(endpoint('schedules',id),{method:'DELETE'});
        state.schedules=await api('/api/schedules');
        if (checked?.last_error) { state.error=checked.last_error; return; }
        state.message=name==='schedule-run'?(checked.watch_note || 'Scheduled run finished.'):name==='schedule-delete'?'Schedule deleted.':schedule.enabled?'Schedule paused.':'Schedule resumed.';
      },'Updating schedule…');
    }
    if (name==='new') {
      reset();
      state.screen='new';
      state.message='';
      navigate('new');
      return;
    }
    if (name==='demo') return job(()=>demo(id),'Loading demo…');
    if (name==='open-workflow' || name==='copy-workflow') return job(async()=>{
      const saved=await api(endpoint('workflows',id));
      reset();
      const copy = name==='copy-workflow';
      state.saved=copy ? null : saved;
      state.workflow=structuredClone(saved.workflow);
      if (copy) state.workflow.name = ('Copy of ' + saved.name).slice(0,120);
      state.sources=Object.fromEntries((state.workflow.inputs || []).map(input=>[input.id,null]));
      state.files=await api('/api/files');
      state.screen='new';
      history.replaceState(null,'','/app#new');
      state.message=copy ? 'Template copied. Select fresh inputs and save as a new workflow.' : 'Saved workflow opened. Select compatible inputs to rerun it.';
    },'Opening workflow…');
    if (name==='open-run') return job(async()=>{
      state.result=await api(endpoint('runs',id));
      state.tab='output';
      state.script=null;
      state.sql=null;
      state.sqlError='';
      state.screen='result';
      history.replaceState(null,'','/app#result');
      state.message='';
    },'Opening run…');
    if (name==='add-source') {
      let next = 2;
      while (Object.hasOwn(state.sources,`input_${next}`)) next++;
      const input = window.prompt('Input role name',`input_${next}`);
      if (input===null) return;
      const clean=input.trim();
      if (!/^[A-Za-z][A-Za-z0-9_-]{0,39}$/.test(clean) || Object.hasOwn(state.sources,clean)) {
        state.error='Choose a unique role name using letters, numbers, hyphens, or underscores.';
      } else {
        state.error='';
        setSource(clean,null);
      }
      render();
      return;
    }
    if (name==='remove-source') {
      if (role==='__expected' || state.workflow?.inputs?.some(input=>input.id===role)) setSource(role,null);
      else { delete state.sources[role]; state.result=null; state.recordingReview=null; }
      render();
      return;
    }
    if (name==='delete-file') {
      const file=state.files.find(item=>item.id===id);
      if (!window.confirm(`Delete ${file?.name || 'this file'} from the workspace?`)) return;
      return job(async()=>{
        await api(endpoint('files',id),{method:'DELETE'});
        state.files=state.files.filter(item=>item.id!==id);
        Object.keys(state.sources).filter(key=>state.sources[key]?.id===id).forEach(key=>setSource(key,null));
        if (state.expected?.id===id) setSource('__expected',null);
        state.message='File deleted.';
      },'Deleting file…');
    }
    if (['example-video','formula-video','excel-video','complex-video','advanced-video','tiers-video','stock-video'].includes(name)) {
      if (Object.values(state.sources).some(Boolean) || state.workflow || state.prompt) {
        if (!window.confirm('Replace the current draft with a synthetic recording example?')) return;
      }
      return job(async()=>{
        const example={'formula-video':'formula','excel-video':'excel','complex-video':'complex','stock-video':'stock','tiers-video':'tiers','advanced-video':'advanced','example-video':'recording'}[name];
        const sample=await api('/api/recordings/example?example='+example,{method:'POST'});
        if (['excel','complex','advanced','tiers','stock'].includes(example)) state.visionModel='apple-vision';
        reset();
        state.sources=sample.inputs||{input:sample.source};
        state.expected=sample.expected;
        state.recording=sample.recording;
        state.message=example==='excel'?'Excel captures loaded. Verify four formulas and a proposed sort against the reference.':'Example ready. Select Read frames locally to propose steps.';
        showPanel('recording-panel');
      },'Loading example…');
    }
    if (name==='save-corrections' || name==='forget-corrections') {
      if(name==='forget-corrections' && !confirm('Clear all saved frame corrections on this browser?'))return;
      return job(async()=>{
        if(name==='save-corrections')remember(state.recordingReview);
        else forget();
        state.message=name==='save-corrections'?'Saved on this browser. Future matches need your confirmation.':'Saved corrections cleared.';
        showPanel('recording-panel');
      });
    }
    if (['read-point','local-review','rebuild-readings','accept-correction'].includes(name)) {
      const video=document.getElementById('reference-video');
      const point=name==='read-point'?video.currentTime:null;
      const previous=state.recordingReview?.readings?.filter(item=>!item.skip) || [];
      if (name==='local-review' && state.recordingReview?.dirty && !confirm('Replace your edited readings with a new scan?')) return;
      return job(async()=>{
        const inputs=requireFiles();
        const request=(action,data)=>api(endpoint('recordings',state.recording.id,action),{
          method:'POST',json:{inputs,...data,primary:Object.hasOwn(inputs,state.scan.primary)?state.scan.primary:undefined,expected_id:state.expected?.id,
            ordered:state.ordered,tolerance:state.tolerance,
            keys:state.comparisonKeys.split(',').map(key=>key.trim()).filter(Boolean)},
        });
        let review;
        const priorReview=state.recordingReview;
        const schema=schemaOf(state.sources,state.scan.primary);
        const rebuild=name==='rebuild-readings'||name==='accept-correction';
        if (rebuild) {
          if(name==='accept-correction'){
            if(priorReview.dirty || schema!==priorReview.schema)throw new Error('Rebuild after changing inputs.');
            const hint=correction(priorReview,n);
            if(!hint)throw new Error('This suggestion is no longer available.');
            previous[n]={...previous[n],...hint.after};
          }
          if (!previous.length) throw new Error('Keep at least one frame.');
          review=await request('/propose',{readings:previous});
        } else {
          const started=performance.now();
          const model=state.visionModel;
          const {area,start:from,end:to}=state.scan;
          const start=Number(from||0), end=to?Number(to):null;
          const interval=point===null && Boolean(start || end!==null);
          const frames=await sampleFrames(endpoint('recordings',state.recording.id,'/media'),point,{fast:model==='apple-vision',area,start,end});
          const prior=point===null&&!interval?[]:previous.filter(r=>r.time<(point===null?start:point-.05));
          const url=endpoint('recordings',state.recording.id,'/progress');
          const panel=document.getElementById('vision-progress');
          let finished=false, timer, lastStatus;
          const refresh=async()=>{
            const info=await api(url).catch(()=>null);
            if (finished || !panel?.isConnected) return;
            if (info?.active && lastStatus!==JSON.stringify(info)) {
              lastStatus=JSON.stringify(info);
              panel.innerHTML=`<progress max="${Number(info.total)}" value="${Number(info.completed)}"></progress>
                <span>${Number(info.completed)} of ${Number(info.total)} frames read</span>
                ${info.stopping?'Stopping after this frame…':'<button class="button light" type="button">Stop after frame</button>'}`;
              panel.querySelector('button')?.addEventListener('click',async event=>{
                event.target.disabled=true;
                await api(url,{method:'POST'}).catch(()=>{lastStatus=null;panel.textContent='Could not stop. Try again.';});
              });
            }
            timer=setTimeout(refresh,1500);
          };
          timer=setTimeout(refresh,1000);
          try {
            review=await request('/local',{frames,model,prior});
            if (point===null && !interval && model==='apple-vision' && !review.partial && review.gap_times?.length) {
              // One bounded pass at unsampled positions. Preserve every original reading.
              try {
                const extra=[];
                for (const time of review.gap_times) {
                  const media=endpoint('recordings',state.recording.id,'/media');
                  extra.push(...await sampleFrames(media,time,{fast:true,area}));
                }
                const fill=await request('/local',{frames:extra,model,prior:[]});
                if (!fill.partial) {
                  const readings=[...review.readings,...fill.readings].sort((a,b)=>a.time-b.time);
                  review=await request('/propose',{readings});
                  review.message+=' Checked '+extra.length+' additional scroll positions locally.';
                }
              } catch {
                review.message+=' Could not sample the scroll gap. Pause there and read the current frame.';
              }
            }
          } finally {
            finished=true;
            clearTimeout(timer);
          }
          if ((point!==null || interval) && previous.length) {
            const partial=review.partial;
            const stop=partial?review.readings.at(-1).time+.000001:(end??Infinity);
            const readings=point!==null?mergeReading(previous,review.readings[0]):mergeInterval(previous,review.readings,start,stop);
            review=await request('/propose',{readings});
            if (partial) {review.partial=true; review.message='Partial scan. '+review.message;}
          }
          review.message+=' Scan time including video sampling '+((performance.now()-started)/1000).toFixed(1)+' s.';
        }
        review.schema=schema;
        review.original=rebuild && priorReview?.schema===schema?priorReview.original:
          rebuild?[]:structuredClone(review.readings||[]);
        state.recordingReview=review;
        state.message=review.partial?'Partial review ready.':'Local review complete.';
        showPanel('recording-panel');
        if (point!==null) requestAnimationFrame(()=>{const v=document.getElementById('reference-video');if(v)v.currentTime=point;});
      },['rebuild-readings','accept-correction'].includes(name)?'Rebuilding suggestion…':'Reading frames on this Mac…');
    }
    if (name==='analyze-recording') return job(async()=>{
      const inputs=requireFiles();
      state.recordingReview=await api(endpoint('recordings',state.recording.id,'/analyze'),{
        method:'POST',json:{inputs,send_to_openai:state.recordingConsent,instruction:state.prompt.trim()},
      });
      state.message='';
    },'Preparing the recording…');
    if (name==='delete-recording') return job(async()=>{
      await api(endpoint('recordings',state.recording.id),{method:'DELETE'});
      state.recording=null;
      state.recordingReview=null;
      state.recordingConsent=false;
      state.message='Recording removed.';
    },'Removing recording…');
    if (name==='seek-recording') {
      const video=document.getElementById('reference-video');
      if (video) {video.currentTime=Number(control.dataset.time);video.focus();}
      return;
    }
    if (name==='recording-workflow') {
      state.workflow=structuredClone(state.recordingReview.workflow);
      state.saved=null;
      state.result=null;
      state.stepEditor=null;
      state.stepDraft=null;
      render();
      showPanel('review');
      return;
    }
    if (name==='demo-workflow') {
      state.workflow=structuredClone(state.demo.workflow);
      state.result=null;
      state.message='Predefined demo workflow loaded.';
      render();
      showPanel('review');
      return;
    }
    if (name==='infer') return job(async()=>{
      const inputs=requireFiles();
      if (!state.expected) throw new Error('Add an expected output file.');
      const response=await api('/api/workflows/infer',{method:'POST',json:{inputs,expected_id:state.expected.id}});
      state.workflow=response.workflow;
      state.saved=null;
      state.result=null;
      state.stepEditor=null;
      state.stepDraft=null;
      state.message='Inferred steps reproduce the example. Review the logic before reusing it.';
      showPanel('review');
    },'Comparing spreadsheets…');
    if (name==='generate') return job(async()=>{
      const inputs=requireFiles();
      if (!state.prompt.trim()) throw new Error('Enter your workflow instructions.');
      const response = await api('/api/workflows/generate',{method:'POST',json:{instruction:state.prompt.trim(),inputs}});
      state.workflow=response.workflow;
      state.saved=null;
      state.result=null;
      state.stepEditor=null;
      state.stepDraft=null;
      state.provider=response.provider || state.provider;
      state.message='Workflow drafted. Review each step before running it.';
      showPanel('review');
    },'Generating workflow…');
    if (name==='apply-mapping' || name==='clear-mapping') {
      const input = state.workflow.inputs[n];
      if (name==='clear-mapping') delete input.column_mapping;
      else if (!applyMapping(control.closest('[data-mapping]'), input)) return;
      state.result=null;
      state.error='';
      state.message='Draft updated. Run the workflow to check the result before saving.';
      render();
      return;
    }
    if (name==='run') return job(async()=>{
      const inputs=requireFiles();
      const spec=state.workflow.inputs || [];
      const missing=spec.filter(input=>!inputs[input.id]).map(input=>input.id);
      if (missing.length) throw new Error(`Add a file for: ${missing.join(', ')}.`);
      const assigned=spec.length ? Object.fromEntries(spec.map(input=>[input.id,inputs[input.id]])) : inputs;
      state.result=await api('/api/runs',{method:'POST',json:{workflow:state.workflow,inputs:assigned,
        expected_id:state.expected?.id,ordered:state.ordered,tolerance:state.tolerance,workflow_id:state.saved?.id,
        keys:state.comparisonKeys.split(',').map(key=>key.trim()).filter(Boolean)}});
      state.tab='output';
      state.script=null;
      state.sql=null;
      state.sqlError='';
      state.message='Run finished.';
      showPanel('results');
    },'Executing workflow…');
    if (name==='save') return job(async()=>{
      const saved=state.saved;
      state.saved=await api(saved?endpoint('workflows',saved.id):'/api/workflows',{method:saved?'PATCH':'POST',json:{workflow:state.workflow}});
      state.workflow=structuredClone(state.saved.workflow);
      state.versions=null;
      state.message=`Saved version ${state.saved.version}.`;
    },'Saving workflow…');
    if (name==='use-version') {
      const version=state.versions?.find(item=>item.version===Number(id));
      if (!version) return;
      state.workflow=structuredClone(version.workflow);
      state.sources=Object.fromEntries(state.workflow.inputs.map(input=>[input.id,state.sources[input.id] || null]));
      state.result=null;
      state.script=null;
      state.sql=null;
      state.sqlError='';
      state.stepEditor=null;
      state.stepDraft=null;
      state.message=`Version ${version.version} opened as a draft.`;
      render();
      showPanel('review');
      return;
    }
    if (name==='versions') return job(async()=>{
      state.versions=state.versions ? null : await api(endpoint('workflows',state.saved.id,'/versions'));
      state.message='';
    },'Loading versions…');
    if (name==='tab') {
      state.tab=tab;
      if (tab==='sql' && !state.sql && !state.sqlError) return job(async()=>{
        try { state.sql=await api(endpoint('runs',state.result.id,'/sql')); }
        catch (error) {
          if (error.status!==422) throw error;
          state.sqlError=error.message;
        }
        state.message='';
      },'Checking SQL compatibility…');
      if (tab==='python' && !state.script) return job(async()=>{
        state.script=await api(endpoint('runs',state.result.id,'/python'));
        state.message='';
      },'Loading Python…');
      render();
      return;
    }
    if (name==='edit-step') {
      state.stepEditor=state.stepEditor===n ? null : n;
      state.stepDraft=null;
    } else if (name==='add-step') {
      const selectedOperation=root.querySelector('#operation-choice')?.value || 'drop_duplicates';
      const fields=state.operations[selectedOperation]?.fields || {};
      const draft=Object.fromEntries(Object.entries(fields).filter(([,field])=>field.required).map(([name])=>[name,null]));
      state.stepDraft={operation:selectedOperation,...draft};
      state.stepEditor=state.workflow.steps.length;
    } else if (name==='apply-step' || name==='apply-json') {
      try {
        const original=state.workflow.steps[n] || state.stepDraft;
        const definition=state.operations[original.operation];
        const step=name==='apply-json' || !definition
          ? JSON.parse(root.querySelector('#step-json').value)
          : readStep(root.querySelector('.step-edit'),original,definition);
        if (!step || typeof step!=='object' || Array.isArray(step) || typeof step.operation!=='string') {
          throw new Error('A step needs a JSON object with an operation.');
        }
        state.workflow.steps[n]=step;
        state.stepEditor=null;
        state.stepDraft=null;
        state.result=null;
        state.error='';
      } catch(error) {
        state.error=error.message;
        const notice=document.createElement('div');
        notice.setAttribute('role','alert');
        notice.className='notice error';
        notice.textContent=state.error;
        root.querySelector('.step-edit .notice')?.remove();
        root.querySelector('.step-edit').prepend(notice);
        return;
      }
    } else if (name==='delete-step') {
      if (n<state.workflow.steps.length) {
        state.workflow.steps.splice(n,1);
        state.result=null;
      }
      state.stepEditor=null;
      state.stepDraft=null;
    } else if (name==='move-step' && n>0) {
      const steps=state.workflow.steps;
      [steps[n-1],steps[n]]=[steps[n],steps[n-1]];
      state.stepEditor=null;
      state.stepDraft=null;
      state.result=null;
    }
    render();
  }
  root.addEventListener('click',event=>{
    const control=event.target.closest('[data-action]');
    if (control) action(control);
  });
  root.addEventListener('input',event=>{
    const input=event.target;
    if (input.id==='instruction') state.prompt=input.value;
    if (input.id==='workflow-name' && state.workflow) state.workflow.name=input.value;
    if (input.id==='schedule-interval') state.scheduleInterval=input.value;
    if (input.id==='schedule-watch') state.scheduleWatchRole=input.value;
    if (input.id==='schedule-unit') state.scheduleUnit=input.value;
    if (['tolerance','comparison-keys','ordered'].includes(input.id)) clearReferenceCheck();
    if (input.id==='tolerance') state.tolerance=input.valueAsNumber || 0;
    if (input.id==='comparison-keys') state.comparisonKeys=input.value;
    if (input.id==='ordered') state.ordered=input.checked;
    if (input.dataset.scan) state.scan[input.dataset.scan]=input.value;
    if (input.id==='vision-primary') {
      state.scan.primary=input.value;
      state.recordingReview=null;
      render();
    }
    if (input.id==='vision-model') state.visionModel=input.value;
    if (input.dataset.reading!==undefined || input.dataset.skip!==undefined) {
      const review=state.recordingReview;
      if (input.dataset.skip!==undefined) review.readings[input.dataset.skip].skip=input.checked;
      else review.readings[input.dataset.reading][input.dataset.key]=input.value;
      clearReferenceCheck();
      review.dirty=true;
      root.querySelectorAll('[data-action="accept-correction"],[data-action="save-corrections"]').forEach(b=>b.remove());
      root.querySelector('[data-action="recording-workflow"]')?.remove();
    }
    if (input.id==='recording-consent') state.recordingConsent=input.checked;
  });
  root.addEventListener('change',event=>{
    const input=event.target;
    const role=input.dataset.fileRole;
    if (role) upload(role,input.files[0]);
    if (input.dataset.lookupSheet && input.value) {
      const file=state.sources[input.dataset.lookupSheet];
      const sheet=input.value;
      const key=sheet.replace(/\s+/g,'_');
      if (!/^[A-Za-z0-9_][A-Za-z0-9_-]{0,63}$/.test(key) ||
          Object.keys(state.sources).some(name=>name.toLowerCase()===key.toLowerCase())) {
        state.error='Choose a unique sheet name with letters, numbers, spaces, underscores or hyphens.';
        render();
        return;
      }
      job(async()=>{
        const descriptor=await api(endpoint('files',file.id,'/sheet'),{method:'POST',json:{sheet}});
        setSource(key,descriptor);
        state.files=[descriptor,...state.files];
        state.message=`Added ${sheet} as lookup input ${key}.`;
      },'Reading lookup worksheet…');
    }
    if (input.dataset.resheet) {
      const target=input.dataset.resheet;
      const file=target==='__expected' ? state.expected : state.sources[target];
      const sheet=input.value;
      if (file && sheet!==file.sheet) job(async()=>{
        const descriptor=await api(endpoint('files',file.id,'/sheet'),{method:'POST',json:{sheet}});
        setSource(target,descriptor);
        state.files=[descriptor,...state.files];
        state.message=`Worksheet ${descriptor.sheet} loaded.`;
      },'Reading worksheet…');
    }
    if (input.id==='recording-file' && input.files[0]) {
      const file=input.files[0];
      job(async()=>{
        const duration=await recordingDuration(file);
        const query=new URLSearchParams({name:file.name});
        if (duration) query.set('duration',duration);
        state.scan={};
        state.recording=await api(`/api/recordings?${query}`,{method:'POST',body:file});
        state.recordingReview=null;
        state.recordingConsent=false;
        state.message='Recording uploaded.';
      },'Reading recording…');
    }
    if (input.dataset.existing && input.value) {
      const file=state.files.find(item=>item.id===input.value);
      if (file) { setSource(input.dataset.existing,file); render(); }
    }
  });
  root.addEventListener('dragover',event=>{
    const drop=event.target.closest('[data-drop]');
    if (drop) {event.preventDefault();drop.classList.add('drag-over');}
  });
  root.addEventListener('dragleave',event=>{
    event.target.closest('[data-drop]')?.classList.remove('drag-over');
  });
  root.addEventListener('drop',event=>{
    const drop=event.target.closest('[data-drop]');
    if (drop) {
      event.preventDefault();
      drop.classList.remove('drag-over');
      upload(drop.dataset.drop,event.dataTransfer.files[0]);
    }
  });
  root.addEventListener('toggle',event=>{
    const panel=event.target;
    if (panel.isConnected && panel.classList?.contains('schedule-form')) state.scheduleFormOpen=panel.open;
  },true);
  window.addEventListener('hashchange',routeFromHash);
  render();
  const wantedDemo = new URLSearchParams(location.search).get('demo');
  job(async()=>{
    const [health,operations]=await Promise.all([api('/health'),api('/api/operations').catch(()=>({}))]);
    state.inboxAvailable=health.inbox_available!==false;
    state.pilot=Boolean(health.pilot);
    state.retentionDays=health.retention_days;
    state.provider=health.provider;
    const vision=await api('/api/recordings/local').catch(()=>({}));
    state.visionModels=vision.models||[];
    state.visionModel=state.visionModels[0];
    state.localVision=Boolean(state.visionModel);
    state.operations=operations;
    if (wantedDemo) await demo(wantedDemo);
    else {
      await load(current());
      state.message='';
    }
  },'Loading workspace…');
}

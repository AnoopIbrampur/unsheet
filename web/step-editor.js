import {esc, label} from './ui.js';

const titles = {match:'Match mode',search:'Search order',show_as:'Show values as',base_field:'Base field',columns:'Columns',left_on:'Left keys',right_on:'Right keys',right:'Right input',dtype:'Data type',
  names_from:'Label column',values_from:'Value column',names_to:'New label column',values_to:'New value column',
  aggregations:'Aggregations',mapping:'Column names',old:'Value to replace',new:'Replacement value',then:'If condition matches',
  else:'Otherwise',descending:'Sort direction',source:'Source column',key:'Lookup key',result:'Return column',fallback:'If missing',start_row:'First Excel row',end_row:'Last Excel row'};
const listFields = new Set(['columns','left_on','right_on','formats','extra_sources','extra_keys']);
const scalarFields = new Set(['value','old','new','then','else','fallback']);
const groupOperations = new Set(['group_by','pivot']);

function fieldType(name, config) {
  if (listFields.has(name)) return 'list';
  if (scalarFields.has(name)) return 'scalar';
  if (['mapping','aggregations','descending'].includes(name)) return name;
  if (config.label.includes(', ') && /^[a-z_]+(?:, [a-z_]+)+$/.test(config.label)) return 'choice';
  return 'text';
}

function fieldInput(step, name, config, columns, datalistId) {
  const data = `id="${datalistId}-${esc(name)}" data-step-field="${esc(name)}"`;
  const value = step[name];
  const type = fieldType(name, config);
  if (type==='descending') return `<select ${data}><option value="false">Ascending</option><option value="true" ${value===true?'selected':''}>Descending</option></select>`;
  if (type==='choice') return `<select ${data}><option value="">${config.required?'Choose…':'Default'}</option>${config.label.split(', ').map(choice=>`<option value="${esc(choice)}" ${choice===value?'selected':''}>${esc(label(choice))}</option>`).join('')}</select>`;
  if (type==='scalar') {
    const style=Array.isArray(value) ? 'list' : value==null ? 'null' : typeof value;
    const choices=[['string','Text'],['number','Number'],['boolean','True / false'],['null','Missing value'],['list','List']];
    return `<div class="scalar-edit"><select aria-label="${esc(titles[name] || label(name))} type" data-scalar-type="${esc(name)}">${choices.map(([key,name])=>`<option value="${key}" ${(value===undefined ? key==='string' : key===style)?'selected':''}>${name}</option>`).join('')}</select>
      <input type="text" ${data} aria-label="${esc(titles[name] || label(name))}" value="${esc(Array.isArray(value)?value.map(item=>String(item ?? '')).join(', '):value)}"></div>`;
  }
  if (type==='list') return `<input type="text" ${data} value="${esc((Array.isArray(value)?value:[]).join(', '))}" placeholder="${esc(name==='formats'?'%Y-%m-%d, %m/%d/%Y':columns.slice(0,2).join(', '))}"><small>${name==='columns' && !config.required?'Leave blank to use all columns.':'Separate entries with commas.'}</small>`;
  if (type==='mapping') return `<textarea rows="3" ${data} placeholder="old_name → new_name">${esc(Object.entries(value || {}).map(pair=>pair.join(' → ')).join('\n'))}</textarea><small>Enter one old name → new name pair per line.</small>`;
  if (type==='aggregations') return `<textarea rows="3" ${data} placeholder="sum, revenue, total_revenue">${esc((Array.isArray(value)?value:[]).filter(item=>item!=null && typeof item==='object').map(item=>[item.function,item.column || '',item.alias].join(', ')).join('\n'))}</textarea><small>One per line. Enter function, source column, and output name. Leave the source empty for a row count.</small>`;
  return `<input type="text" ${data} value="${esc(value)}" ${config.label==='a column name'?`list="${datalistId}"`:''}>`;
}

export function summarizeStep(step) {
  const columns=Array.isArray(step.columns) ? step.columns.join(', ') : '';
  const value=item=>Array.isArray(item) ? item.map(value).join(', ') : item===null ? 'missing' : item===undefined ? '' : String(item);
  switch (step.operation) {
    case 'lookup': return [step.source,...(step.extra_sources||[])].map((name,i)=>
      `${name} → ${step.right}.${i?step.extra_keys?.[i-1]:step.key}`).join(' · ')+` · ${step.result} → ${step.column}`+
      (step.match==='floor'?' · Exact or next smaller':step.match==='ceiling'?' · Exact or next larger':' · Exact');
    case 'pivot': return `${columns || 'All rows'} by ${step.names_from} · ${label(step.function || 'sum')} of ${step.values_from}`+
      (step.show_as?` · ${label(step.show_as)}${step.base_field?' by '+step.base_field:''}`:'');
    case 'group_by': return [columns && `By ${columns}`,
      (Array.isArray(step.aggregations)?step.aggregations:[]).filter(agg=>agg!=null && typeof agg==='object').map(agg=>`${label(agg.function)}${agg.column?` ${agg.column}`:''} → ${agg.alias}`).join(', ')].filter(Boolean).join(' · ');
    case 'rename': return Object.entries(step.mapping || {}).map(names=>names.join(' → ')).join(', ');
    case 'join': return [step.how ? label(step.how) : 'Inner',step.right,Array.isArray(step.left_on) && step.left_on.join(', '),Array.isArray(step.right_on) && step.right_on.join(', ')].filter(Boolean).join(' · ');
    case 'sort': return columns ? `${columns} · ${step.descending?'Descending':'Ascending'}` : '';
    case 'drop_duplicates': return columns ? `Match ${columns}` : 'Match all columns';
    case 'filter': return [step.column,label(step.operator || '').toLowerCase(),
      !['is_null','is_not_null'].includes(step.operator) ? value(step.value) : ''].filter(Boolean).join(' ');
    case 'fill_missing': return step.column ? `${step.column} → ${value(step.value)}` : '';
    case 'calculate': return step.column ? `${step.column} = ${step.expression || ''}` : '';
    case 'replace': return step.column ? `${step.column} · ${value(step.old)} → ${value(step.new)}` : '';
    default: return columns || Object.entries(step).filter(([key,item])=>
      !['operation','id','description'].includes(key) && ['string','number'].includes(typeof item))
      .slice(0,4).map(([,item])=>item).join(' · ');
  }
}

export function editStep(step, metadata, columns, index, controls) {
  const datalistId=`step-columns-${index}`;
  const fields=Object.entries(metadata?.fields || {});
  return `<div class="step-edit">
    ${metadata ? `<div class="step-fields">${fields.map(([name,config])=>`<div class="field">
      <label for="${datalistId}-${esc(name)}">${esc(titles[name] || label(name))}${config.required?'':' <small>(optional)</small>'}</label>
      ${fieldInput(step,name,config,columns,datalistId)}</div>`).join('') || '<p class="fine">This step has no settings.</p>'}</div>` : ''}
    <datalist id="${datalistId}">${columns.map(column=>`<option value="${esc(column)}"></option>`).join('')}</datalist>
    <div class="action-row">${controls.apply}</div>
    <details class="advanced-step" ${metadata?'':'open'}><summary>Advanced configuration</summary>
      <label class="field">Step configuration (JSON)<textarea id="step-json" rows="7" spellcheck="false">${esc(JSON.stringify(step,null,2))}</textarea></label>
      ${controls.json}
    </details>
  </div>`;
}

export function readStep(editor, step, metadata) {
  const draft={...step};
  for (const input of editor.querySelectorAll('[data-step-field]')) {
    const key=input.dataset.stepField;
    const config=metadata.fields[key];
    const type=fieldType(key,config);
    const value=input.value.trim();
    const title=titles[key] || label(key);
    if (type==='scalar') {
      const choice=[...editor.querySelectorAll('[data-scalar-type]')].find(item=>item.dataset.scalarType===key);
      const kind=choice.value;
      if (Object.hasOwn(step,key) && value===input.defaultValue.trim() && choice.selectedOptions[0].defaultSelected) continue;
      if (key==='fallback' && !Object.hasOwn(step,key) && kind==='string' && !value) continue;
      if (kind==='null') draft[key]=null;
      if (kind==='string') draft[key]=input.value;
      if (kind==='number') {
        if (!value || !Number.isFinite(Number(value))) throw new Error(`Enter a number for ${title.toLowerCase()}.`);
        draft[key]=Number(value);
      }
      if (kind==='boolean') {
        if (!['true','false'].includes(value.toLowerCase())) throw new Error(`Enter true or false for ${title.toLowerCase()}.`);
        draft[key]=value.toLowerCase()==='true';
      }
      if (kind==='list') draft[key]=value.split(',').map(item=>item.trim());
      continue;
    }
    if (Object.hasOwn(step,key) && ['list','mapping','aggregations'].includes(type) && value===input.defaultValue.trim()) continue;
    if (!value && type==='list' && groupOperations.has(step.operation) && key==='columns') {
      draft[key]=[];
      continue;
    }
    if (!value && config.required) throw new Error(`Enter ${title.toLowerCase()}.`);
    if (!value) { delete draft[key]; continue; }
    if (key==='start_row'||key==='end_row') draft[key]=Number(value);
    else if (type==='list') draft[key]=value.split(',').map(item=>item.trim()).filter(Boolean);
    else if (type==='descending') draft[key]=value==='true';
    else if (type==='mapping') draft[key]=Object.fromEntries(value.split('\n').filter(Boolean).map(line=>{
      const pair=line.split('→').map(item=>item.trim());
      if (pair.length!==2 || pair.some(item=>!item)) throw new Error('Use one old name → new name pair per line.');
      return pair;
    }));
    else if (type==='aggregations') draft[key]=value.split('\n').filter(Boolean).map(line=>{
      const parts=line.split(',').map(item=>item.trim());
      if (parts.length!==3 || !parts[0] || !parts[2]) throw new Error('Use function, source column, and output name on each line.');
      return {function:parts[0],column:parts[1] || null,alias:parts[2]};
    });
    else draft[key]=value;
  }
  return draft;
}

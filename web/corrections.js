// Explicit opt-in. Store only the schema and the individual text pairs on this browser.
import {esc} from './ui.js';

const key='unsheet.frameCorrections.v1';
const fields=['heading','subtitle','controls'];
const textOf=r=>fields.map(k=>r[k]);
const same=(a,b)=>a && b && fields.every(k=>a[k]===b[k]);

function stored(){
  try {
    const rows=JSON.parse(localStorage.getItem(key)||'[]');
    return Array.isArray(rows)?rows.filter(r=>typeof r?.schema==='string' &&
      [r.before,r.after].every(x=>fields.every(f=>typeof x?.[f]==='string' && x[f].length<=3000))).slice(-50):[];
  } catch {return []}
}

export function schemaOf(sources,primary){
  const roles=Object.keys(sources).filter(k=>sources[k]?.id);
  if(!roles.length || roles.some(k=>!sources[k].profile?.columns?.length))return null;
  const main=roles.includes(primary)?primary:roles.includes('input')?'input':roles[0];
  return JSON.stringify([main,roles.sort().map(k=>[k,sources[k].profile.columns.map(c=>[c.name,c.type])])]);
}

export function correction(review,i){
  const r=review.readings[i];
  const saved=review.schema && stored().find(x=>x.schema===review.schema && same(x.before,r));
  if(saved)return {source:'Saved correction',after:Object.fromEntries(fields.map(f=>[f,saved.after[f]]))};
  const controls=review.column_suggestions?.[i];
  if(controls)return {source:'Column match checked on your data',after:{...r,controls}};
}

function changes(review){
  if(!review.schema || !review.workflow || review.dirty || review.partial ||
     (review.reference_check && !review.reference_check.matched))return [];
  const edits=[];
  for(const r of review.readings){
    const original=review.original?.find(x=>x.time===r.time);
    if(!original || same(r,original) || !textOf(original).some(Boolean))continue;
    const applied=review.observations?.some(o=>o.proposed_operation &&
      o.timestamp_start<=r.time && r.time<=o.timestamp_end);
    if(!applied)continue;
    if(review.original.some(x=>same(x,original) && !same(r,review.readings.find(y=>y.time===x.time))))continue;
    edits.push({schema:review.schema,before:Object.fromEntries(fields.map(f=>[f,original[f]])),
      after:Object.fromEntries(fields.map(f=>[f,r[f]]))});
  }
  return edits;
}

export function remember(review){
  let rows=stored();
  for(const change of changes(review)){
    rows=rows.filter(x=>x.schema!==change.schema || !same(x.before,change.before));
    rows.push(change);
  }
  localStorage.setItem(key,JSON.stringify(rows.slice(-50)));
}

export function forget(){localStorage.removeItem(key)}

function diff(before,after){
  return fields.filter(k=>before[k]!==after[k]).map(k=>
    `<p><b>${esc(k)}</b> <del style="white-space:pre-wrap">${esc(before[k])}</del> → <ins style="white-space:pre-wrap">${esc(after[k])}</ins></p>`).join('');
}

export function correctionPanel(review,button){
  const rows=stored();
  const clear=rows.length?button('forget-corrections',`Clear saved corrections (${rows.length})`,'close','plain'):'';
  if(!review?.readings || review.dirty)return clear;
  const offers=review.readings.map((r,i)=>{
    const hint=correction(review,i);
    return hint?`<section class="callout"><b>${hint.source} · ${r.time.toFixed(1)}s</b>
      ${diff(r,hint.after)}${button('accept-correction','Apply and rebuild','workflow','light',`data-index="${i}"`)}</section>`:'';
  }).join('');
  const edits=changes(review).filter(edit=>!rows.some(x=>x.schema===edit.schema &&
      same(x.before,edit.before) && same(x.after,edit.after)));
  const save=edits.length?`<details class="data-details"><summary>Remember these corrections</summary>
    <p>Save the original and edited frame text, including values or code, and input column names and types in this browser. Anyone using this browser profile can access them. Up to 50 corrections stay here until cleared or replaced. Removing a video keeps these corrections.</p>
    ${edits.map(x=>diff(x.before,x.after)).join('')}
    ${button('save-corrections','Save corrections on this browser','workflow','light')}</details>`:'';
  return offers+save+clear;
}

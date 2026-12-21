import {date, esc, icon, label, number} from './ui.js';

function interval(minutes) {
  for (const [divisor, unit] of [[10080,'week'],[1440,'day'],[60,'hour'],[1,'minute']]) {
    if (minutes % divisor===0) {
      const count=minutes/divisor;
      return `Every ${number(count)} ${unit}${count===1?'':'s'}`;
    }
  }
  return `Every ${number(minutes)} minutes`;
}

function canonical(value) {
  if (Array.isArray(value)) return value.map(canonical);
  if (value!=null && typeof value==='object') {
    return Object.fromEntries(Object.keys(value).sort().map(key=>[key,canonical(value[key])]));
  }
  return value;
}

export function hasSavedVersion(saved, workflow) {
  return saved?.workflow && JSON.stringify(canonical(saved.workflow))===JSON.stringify(canonical(workflow));
}

export function scheduleForm(state, button) {
  if (!state.saved) return '';
  const pinned=hasSavedVersion(state.saved,state.workflow);
  const missing=state.saved.workflow.inputs.filter(input=>!state.sources[input.id]?.id);
  const ready=pinned && !missing.length;
  return `<details class="schedule-form" ${state.scheduleFormOpen?'open':''}>
    <summary>${icon('clock',17)} Schedule this workflow</summary>
    <p>Repeat version ${number(state.saved.version)} while the Unsheet server is running. Missed intervals are combined into one run.</p>
    ${!pinned?'<p class="fine">Save your changes before scheduling this draft.</p>':''}
    ${missing.length?`<p class="fine">Select files for ${esc(missing.map(input=>input.id).join(', '))}.</p>`:''}
    ${ready && state.inboxAvailable?`<label class="field">Input source<select id="schedule-watch">
      <option value="">Reuse selected files</option>
      ${state.saved.workflow.inputs.map(({id})=>`<option value="${esc(id)}" ${state.scheduleWatchRole===id?'selected':''}>Watch a folder for ${esc(id)}</option>`).join('')}
    </select></label>
    <p class="fine">Watching creates a private inbox for one input. Each check uses the newest changed CSV or XLSX with matching columns. Other files, including any expected output, stay fixed.</p>`:''}
    ${ready?`<div class="schedule-form-row">
      <label class="field">Repeat every<input id="schedule-interval" type="number" min="1" max="525600" step="1" value="${esc(state.scheduleInterval)}"></label>
      <label class="field">Interval unit<select id="schedule-unit">
        ${[['1','Minutes'],['60','Hours'],['1440','Days'],['10080','Weeks']].map(([value,name])=>`<option value="${value}" ${value===state.scheduleUnit?'selected':''}>${name}</option>`).join('')}
      </select></label>
      ${button('create-schedule','Create schedule','plus','primary')}
    </div>`:''}
  </details>`;
}

export function scheduleList(schedules, button, empty) {
  if (!schedules.length) return `<section class="card">${empty('clock','No schedules yet','Open a saved workflow, select its input files, and choose Schedule this workflow.','<a class="button light" href="#workflows">Open workflows</a>')}</section>`;
  return `<div class="schedule-list">${schedules.map(schedule=>{
    const id=esc(schedule.id);
    return `<article class="card schedule-card">
      <header><span class="feature-icon">${icon('clock')}</span><div><h2>${esc(schedule.name)}</h2><p>Version ${number(schedule.version)} · ${esc(interval(schedule.interval_minutes))}</p></div>
        <span class="pill ${schedule.enabled?'green':''}">${schedule.enabled?'Active':'Paused'}</span></header>
      <dl>
        <div><dt>${schedule.watch_role?'Next check':'Next run'}</dt><dd>${schedule.enabled ? esc(date(schedule.next_run_at)) : 'Paused'}</dd></div>
        <div><dt>Last run</dt><dd>${esc(schedule.last_status?label(schedule.last_status):'Pending')}</dd></div>
        <div><dt>Bound files</dt><dd>${number(Object.keys(schedule.inputs || {}).length)}</dd></div>
      </dl>
      ${schedule.watch_role?`<label class="field">Inbox for ${esc(schedule.watch_role)}<input readonly value="${esc(schedule.watch_directory)}"></label>
        <p class="fine">Place completed exports here. Run now reads the newest file even if unchanged.</p>
        <p class="fine" style="overflow-wrap:anywhere">${schedule.watch_checked_at?esc(date(schedule.watch_checked_at))+' · ':''}${esc(schedule.watch_note)}</p>`:''}
      ${schedule.last_error?`<p class="callout">${esc(schedule.last_error)}</p>`:''}
      <div class="action-row">
        ${button('schedule-run','Run now','arrow','light',`data-id="${id}"`)}
        ${button('schedule-toggle',schedule.enabled?'Pause':'Resume','clock','plain',`data-id="${id}"`)}
        ${schedule.last_run_id?button('open-run','View last run','grid','plain',`data-id="${esc(schedule.last_run_id)}"`):''}
        ${button('schedule-delete','Delete','trash','plain',`data-id="${id}"`)}
      </div>
    </article>`;
  }).join('')}</div>`;
}

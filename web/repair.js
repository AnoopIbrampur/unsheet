import {esc} from './ui.js';

function normalized(name) {
  return name.normalize('NFKC').toLowerCase().replace(/[^\p{L}\p{N}]/gu, '');
}

export function repairPanel(workflow, sources) {
  const panels = workflow.inputs.map((input, index) => {
    const file = sources[input.id];
    if (!file) return '';
    const columns = file.profile.columns.map(column => column.name);
    const mapping = input.column_mapping || {};
    const missing = input.required_columns.filter(name => !columns.includes(name));
    const available = columns.filter(name => !input.required_columns.includes(name));
    const current = Object.entries(mapping);
    const applied = current.length ? `<p>Mapped columns for ${esc(input.id)}</p>
      <ul>${current.map(([name,source])=>`<li>${esc(source)} → ${esc(name)}</li>`).join('')}</ul>
      <button class="button light" data-action="clear-mapping" data-index="${index}">Clear mapping</button>` : '';
    if (!missing.length && !current.length) return '';
    const complete = missing.length === current.length && missing.every(name =>
      Object.hasOwn(mapping,name) && available.includes(mapping[name]));
    const fields = missing.map(name => {
      const candidates = available.filter(column => normalized(column) && normalized(column) === normalized(name));
      const suggestion = candidates.length === 1 ? candidates[0] : null;
      const selected = Object.hasOwn(mapping,name) && available.includes(mapping[name]) ? mapping[name] : suggestion;
      return `<label class="field">Source for ${esc(name)}
        <select data-required="${esc(name)}"><option value="">Choose a column</option>
        ${available.map(column=>`<option value="${esc(column)}" ${column === selected ? 'selected' : ''}>${esc(column)}</option>`).join('')}
        </select></label>`;
    }).join('');
    return `<section class="callout ${complete ? 'success' : ''}" data-mapping="${index}">
      ${applied}
      ${complete ? '' : `<b>Check column names in ${esc(file.name)}</b>
        <p>${missing.length ? 'Match each missing name to a source column. Confirm any suggested matches before running.' : 'The original names are present. Clear the previous mapping to use them.'}</p>
        ${fields}
        ${missing.length ? `<button class="button light" data-action="apply-mapping" data-index="${index}">Apply mapping to draft</button>` : ''}`}
      </section>`;
  });
  return panels.join('');
}

export function applyMapping(panel, input) {
  const fields = [...panel.querySelectorAll('select[data-required]')];
  const values = fields.map(field => field.value);
  if (values.includes('') || new Set(values).size !== values.length) {
    panel.querySelector('[role="alert"]')?.remove();
    const message = document.createElement('p');
    message.setAttribute('role', 'alert');
    message.textContent = 'Select a different source column for each missing name.';
    panel.append(message);
    return false;
  }
  input.column_mapping = Object.fromEntries(fields.map(field => [field.dataset.required, field.value]));
  return true;
}

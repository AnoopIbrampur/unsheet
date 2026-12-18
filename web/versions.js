import {esc, label, table} from './ui.js';

function describe(value) {
  if (value === undefined) return '—';
  if (typeof value === 'string') return value;
  return JSON.stringify(value);
}

export function compareVersion(previous, latest) {
  if (previous.version === latest.version) return '';
  const rows = [];
  function difference(title, before, after) {
    if (JSON.stringify(before) !== JSON.stringify(after)) {
      rows.push([title, describe(before), describe(after)]);
    }
  }
  const before = previous.workflow;
  const after = latest.workflow;
  const keys = new Set([...Object.keys(before), ...Object.keys(after)]);
  for (const key of keys) {
    if (key !== 'steps' && key !== 'inputs') difference(label(key), before[key], after[key]);
  }
  const inputs = new Set([...before.inputs, ...after.inputs].map(item => item.id));
  for (const role of inputs) {
    const left = before.inputs.find(item => item.id === role);
    const right = after.inputs.find(item => item.id === role);
    difference(role + ' required columns', left?.required_columns, right?.required_columns);
    difference(role + ' mapping', left?.column_mapping, right?.column_mapping);
  }
  for (let i=0; i<Math.max(before.steps.length,after.steps.length); i++) {
    difference('Step ' + (i+1), before.steps[i], after.steps[i]);
  }
  const columns = ['Change', 'Version ' + previous.version, 'Version ' + latest.version];
  const title = 'Compare with version ' + latest.version;
  return `<details class="version-diff"><summary>${esc(title)}</summary>
    ${rows.length ? table({columns,rows},{limit:rows.length,name:title}) : '<p>These definitions are identical.</p>'}
  </details>`;
}

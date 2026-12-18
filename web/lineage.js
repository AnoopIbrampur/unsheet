import {esc, label, number} from './ui.js';

export function lineage(run) {
  if (!run.steps?.length) return '<p>No completed steps to display.</p>';
  const workflow = run.workflow;
  const source = workflow.steps[0].input || workflow.inputs[0].id;
  const elapsed = run.steps.reduce((sum, step) => sum + step.duration_ms, 0);
  const nodes = run.steps.map((step, index) => {
    const config = workflow.steps[index];
    const side = config.right ? `<p class="branch">↳ Input from ${esc(config.right)}</p>` : '';
    const details = Object.entries(config).filter(([name]) => !['operation','description','id'].includes(name));
    const stats = [
      ['Rows',step.rows_before,step.rows_after],
      ['Columns',step.columns_before,step.columns_after],
      ['Missing values',step.nulls_before,step.nulls_after],
    ];
    return `<li>${side}<details>
      <summary>${esc(label(step.operation))} · ${number(step.rows_after)} rows</summary>
      <p>${esc(step.description)} · ${number(step.duration_ms)} ms</p>
      <dl>${stats.map(([name,before,after])=>`<dt>${name}</dt><dd>${number(before)} → ${number(after)}</dd>`).join('')}
      ${details.map(([key,value])=>`<dt>${esc(label(key))}</dt><dd>${esc(typeof value==='object' ? JSON.stringify(value) : value)}</dd>`).join('')}</dl>
      ${step.warnings.map(warning=>`<p class="callout">${esc(warning)}</p>`).join('')}
    </details></li>`;
  });
  return `<p>Transformation time · ${number(elapsed.toFixed(2))} ms across ${run.steps.length} steps</p>
    <ol class="lineage" aria-label="Data lineage">
      <li>Input · ${esc(source)} · ${number(run.steps[0].rows_before)} rows</li>
      ${nodes.join('')}
      <li>Output · ${number(run.output_rows)} rows</li>
    </ol>`;
}

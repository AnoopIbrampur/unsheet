// Preserve the original model reading until the user explicitly rebuilds a draft.
import {esc} from './ui.js';

export function readingEditor(review, button) {
  if (!review?.readings?.length) return '';
  return `<details class="data-details"><summary>Correct frame readings</summary>
    <p>Check the video at each timestamp. Edit the text to match what you see, or skip an irrelevant frame. Rebuilding uses these readings without contacting the model.</p>
    ${review.readings.map((reading,i)=>`<fieldset>
      <legend>Frame ${i+1} · ${reading.time.toFixed(2)}s</legend>
      <label class="consent"><input type="checkbox" data-skip="${i}" ${reading.skip?'checked':''}> Skip this frame</label>
      ${['heading','subtitle','controls'].map(key=>`<label class="field">${key === 'controls'?'Controls (one label: value per line)':key==='heading'?'Action or caption':'Subtitle'}
        <textarea rows="${key==='controls'?3:1}" maxlength="500" data-reading="${i}" data-key="${key}">${esc(reading[key])}</textarea></label>`).join('')}
    </fieldset>`).join('')}
    ${button('rebuild-readings','Rebuild suggestion','workflow','light')}
    </details>`;
}

export function mergeReading(readings, reading) {
  const kept = readings.filter(item=>Math.abs(item.time-reading.time) > 0.05);
  if (kept.length >= 32) throw new Error('Skip a frame and rebuild before adding more readings.');
  return [...kept, reading].sort((a,b)=>a.time-b.time);
}

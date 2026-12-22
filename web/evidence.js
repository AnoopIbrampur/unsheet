// Preserve the original model reading until the user explicitly rebuilds a draft.
import {esc} from './ui.js';

export function readingEditor(review, button) {
  if (!review?.readings?.length) return '';
  return `<details class="data-details"><summary>Correct frame readings</summary>
    <p>Check the video at each timestamp. Edit the text to match what you see, or skip an irrelevant frame. Rebuilding uses these readings without contacting the model.</p>
    ${review.readings.map((reading,i)=>`<fieldset>
      <legend>Frame ${i+1} · ${reading.time.toFixed(2)}s</legend>
      ${reading.heading==='Macro fragment'?button('seek-recording','View this part of the macro','clock','light',`data-time="${Number(reading.time)}"`):''}
      <label class="consent"><input type="checkbox" data-skip="${i}" ${reading.skip?'checked':''}> Skip this frame</label>
      ${['heading','subtitle','controls'].map(key=>`<label class="field">${key === 'controls'?'Controls or visible VBA procedure':key==='heading'?'Action or caption':'Subtitle'}
        <textarea rows="${key==='controls'?(['Macro','Macro fragment'].includes(reading.heading)?9:3):1}" maxlength="${key==='controls'?3000:500}" data-reading="${i}" data-key="${key}">${esc(reading[key])}</textarea></label>`).join('')}
    </fieldset>`).join('')}
    ${button('rebuild-readings','Rebuild suggestion','workflow','light')}
    </details>`;
}

export function mergeReading(readings, reading) {
  const kept = readings.filter(item=>Math.abs(item.time-reading.time) > 0.05);
  if (kept.length >= 32) throw new Error('Skip a frame and rebuild before adding more readings.');
  return [...kept, reading].sort((a,b)=>a.time-b.time);
}

export function scanOptions(options={}) {
  const {area='full',start='',end=''}=options;
  const areas={full:'Full frame',left:'Left display',right:'Right display',top:'Top half',upperLeft:'Upper left quarter'};
  return `<details class="data-details scan-options" ${area!=='full'||start||end?'open':''}>
    <summary>Focus on part of the recording</summary>
    <p>For a long recording, scan a shorter interval. Readings outside it stay in the draft. For two equal displays, choose the one showing Excel. Keep the cell address, formula bar and headers in view.</p>
    <div class="scan-fields">
      <label class="field">Screen area<select data-scan="area">${Object.entries(areas).map(([value,title])=>
        `<option value="${value}" ${area===value?'selected':''}>${title}</option>`).join('')}</select></label>
      <label class="field">Start (seconds)<input data-scan="start" type="number" min="0" step="0.1" placeholder="0" value="${esc(start)}"></label>
      <label class="field">End (seconds)<input data-scan="end" type="number" min="0" step="0.1" placeholder="End of clip" value="${esc(end)}"></label>
    </div>
  </details>`;
}

export function mergeInterval(previous, incoming, start, end) {
  const readings=previous.filter(item=>item.time<start || item.time>=end).concat(incoming);
  if (readings.length>32) throw new Error('The combined draft exceeds 32 readings. Skip unneeded frames or narrow the interval.');
  return readings.sort((a,b)=>a.time-b.time);
}

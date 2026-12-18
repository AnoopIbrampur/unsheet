const paths = {
 logo:'<path d="M5 6h14M5 12h9M5 18h14"/><path d="m16 12 2 2 3-4"/>',
 arrow:'<path d="M4 12h15m-6-6 6 6-6 6"/>',
 diagonal:'<path d="M7 17 17 7M7 7h10v10"/>',
 grid:'<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M3 10h18M9 4v16"/>',
 workflow:'<rect x="3" y="3" width="6" height="6" rx="1"/><rect x="15" y="15" width="6" height="6" rx="1"/><path d="M6 9v6a3 3 0 0 0 3 3h6m1-14v6m-3-3h6"/>',
 plus:'<path d="M12 5v14M5 12h14"/>',
 layers:'<path d="m12 3 9 5-9 5-9-5 9-5Zm-9 9 9 5 9-5M3 16l9 5 9-5"/>',
 calendar:'<rect x="3" y="5" width="18" height="16" rx="2"/><path d="M16 3v4M8 3v4M3 10h18m-12 4h2m2 0h2m-6 3h2"/>',
 clock:'<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
 file:'<path d="M7 3h7l4 4v14H6V3h1Zm6 0v5h5M9 12h6m-6 4h6"/>',
 check:'<path d="m5 12 4 4L19 6"/>',
 code:'<path d="m8 6-5 6 5 6m8-12 5 6-5 6m-3-14-2 16"/>',
 upload:'<path d="M12 16V4m-5 5 5-5 5 5M4 15v5h16v-5"/>',
 download:'<path d="M12 4v12m-5-5 5 5 5-5M4 17v3h16v-3"/>',
 chevron:'<path d="m9 18 6-6-6-6"/>',
 refresh:'<path d="M19 7a8 8 0 1 0 1 8m0-11v5h-5"/>',
 shield:'<path d="M12 3 3 7v5c0 4 5 8 9 9 4-1 9-5 9-9V7l-9-4Z"/><path d="m8 12 2.5 2.5L16 9"/>',
 video:'<rect x="3" y="6" width="13" height="12" rx="2"/><path d="m16 10 5-3v10l-5-3"/>',
 filter:'<path d="M3 5h18l-7 8v6l-4 2v-8L3 5Z"/>',
 terminal:'<rect x="3" y="5" width="18" height="14" rx="2"/><path d="m7 9 3 3-3 3m6 0h4"/>',
 trash:'<path d="M4 7h16M9 7V4h6v3m3 0-1 13H7L6 7m4 4v5m4-5v5"/>',
 close:'<path d="m6 6 12 12M18 6 6 18"/>',
};
export const icon = (name, size = 18) => `<svg width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${paths[name] || paths.grid}</svg>`;
export const esc = value => String(value ?? '').replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;').replaceAll('"','&quot;').replaceAll("'",'&#39;');
export const brand = () => `<a href="/" class="brand"><span>${icon('logo', 20)}</span>Unsheet</a>`;
export const number = value => Number(value ?? 0).toLocaleString();
export const label = text => String(text || '').replaceAll('_',' ').replace(/^./, c => c.toUpperCase());
export const date = value => {
  const parsed = new Date(value);
  return Number.isNaN(parsed.getTime()) ? '—' : parsed.toLocaleString(undefined,{month:'short',day:'numeric',hour:'numeric',minute:'2-digit'});
};
export function table(data, options = {}) {
  if (!data?.columns?.length) return '<p class="subtle">No columns to display.</p>';
  const rows = (data.rows || []).slice(0, options.limit || 12);
  return `<div class="table-scroll" tabindex="0" role="region" aria-label="${esc(options.name || 'Data preview')}">
    <table><thead><tr>${options.index ? '<th scope="col">#</th>' : ''}${data.columns.map(column => `<th scope="col">${esc(column)}</th>`).join('')}</tr></thead>
    <tbody>${rows.length ? rows.map((row, i) => `<tr>${options.index ? `<td class="row-number">${i+1}</td>` : ''}${row.map(cell => `<td>${cell == null || cell === '' ? '<span class="null">—</span>' : esc(typeof cell === 'boolean' ? String(cell) : cell)}</td>`).join('')}</tr>`).join('') : `<tr><td colspan="${data.columns.length + (options.index ? 1 : 0)}">No rows match.</td></tr>`}</tbody></table>
  </div>`;
}

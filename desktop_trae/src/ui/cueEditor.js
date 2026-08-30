// Cue editor — table-based editor for SRT cues
// Each row: index | start (mm:ss.cs) | end (mm:ss.cs) | text | delete

const fmt = (s) => {
  if (s == null || isNaN(s)) return '00:00.00';
  const total = Math.max(0, Number(s));
  const m = Math.floor(total / 60);
  const sec = total - m * 60;
  return `${String(m).padStart(2, '0')}:${sec.toFixed(2).padStart(5, '0')}`;
};
const parse = (str) => {
  // accept mm:ss.cs, mm:ss, or raw seconds
  str = String(str).trim();
  if (/^\d+(\.\d+)?$/.test(str)) return Number(str);
  const m = str.match(/^(\d+):(\d{1,2})(?:\.(\d{1,3}))?$/);
  if (!m) return NaN;
  return Number(m[1]) * 60 + Number(m[2]) + (m[3] ? Number(m[3].padEnd(3, '0')) / 1000 : 0);
};

export function renderCues(tbody, cues, { onChange, onDelete } = {}) {
  tbody.innerHTML = '';
  cues.forEach((cue, i) => {
    const tr = document.createElement('tr');
    tr.dataset.idx = String(i);
    tr.innerHTML = `
      <td class="num">${i + 1}</td>
      <td class="ts"><input data-field="start" value="${fmt(cue.start)}" /></td>
      <td class="ts"><input data-field="end" value="${fmt(cue.end)}" /></td>
      <td><input data-field="text" value="${(cue.text || '').replace(/"/g, '&quot;')}" /></td>
      <td><button class="del-btn" title="Delete">×</button></td>
    `;
    tbody.appendChild(tr);

    tr.querySelectorAll('input').forEach((inp) => {
      inp.addEventListener('change', () => {
        const idx = Number(tr.dataset.idx);
        const field = inp.dataset.field;
        const val = field === 'text' ? inp.value : parse(inp.value);
        cues[idx][field] = val;
        if (field !== 'text' && isNaN(val)) {
          inp.value = fmt(cues[idx][field]);
          return;
        }
        onChange && onChange(cues);
      });
    });
    tr.querySelector('.del-btn').addEventListener('click', () => {
      const idx = Number(tr.dataset.idx);
      cues.splice(idx, 1);
      onDelete && onDelete(cues);
      renderCues(tbody, cues, { onChange, onDelete });
    });
  });
}

export { fmt, parse };

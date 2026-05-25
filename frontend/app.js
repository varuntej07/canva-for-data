const API = '';  // same-origin

const SUGGESTIONS = [
  { icon: '🏛️', text: 'Which agencies spent the most overall?' },
  { icon: '💰', text: 'Show me the top 10 vendors by total payments' },
  { icon: '📈', text: 'Show monthly spending trends across the fiscal year' },
  { icon: '🏷️', text: 'What are the biggest subcategories of spending?' },
  { icon: '🔍', text: 'Which vendors received more than $1 million?' },
  { icon: '⚖️', text: 'How much was spent on Travel vs Goods and Services?' },
];

const chatArea = document.getElementById('chat-area');
const input = document.getElementById('question-input');
const sendBtn = document.getElementById('send-btn');
let activeChart = null;
let _thinkingInterval = null;

function getThinkingPhrases(question) {
  const q = question.toLowerCase();
  if (/top|most|highest|largest|biggest|rank/.test(q))
    return ['Ranking results…', 'Sorting by total amount…', 'Finding the leaders…'];
  if (/trend|month|over time|fiscal|quarterly/.test(q))
    return ['Analyzing spending trends…', 'Mapping fiscal months…', 'Charting over time…'];
  if (/vendor|contractor|supplier|company|paid/.test(q))
    return ['Looking up vendor records…', 'Summing payments…', 'Checking contractor data…'];
  if (/agency|department|office|division/.test(q))
    return ['Scanning agency records…', 'Aggregating by department…', 'Pulling agency data…'];
  if (/categor|subcategor|type|kind/.test(q))
    return ['Grouping by spend category…', 'Classifying expenditures…', 'Scanning categories…'];
  if (/compar|vs\b|versus|between|differ/.test(q))
    return ['Comparing categories…', 'Running the numbers…', 'Pulling both sides…'];
  if (/total|sum|spend|spent|budget|how much/.test(q))
    return ['Totaling expenditures…', 'Summing the data…', 'Calculating spend…'];
  return ['Translating your question…', 'Running the query…', 'Pulling results…'];
}

// ── Init ───────────────────────────────────────────────────────────────────────
(async function init() {
  renderSuggestions();
  autoResizeTextarea();
  input.addEventListener('keydown', (e) => {
    if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); sendQuestion(); }
  });
})();

function renderSuggestions() {
  const grid = document.getElementById('suggestion-grid');
  SUGGESTIONS.forEach(s => {
    const pill = document.createElement('div');
    pill.className = 'suggestion-pill';
    pill.innerHTML = `<span class="pill-icon">${s.icon}</span><span>${escapeHtml(s.text)}</span>`;
    pill.onclick = () => {
      input.value = s.text;
      input.focus();
      input.dispatchEvent(new Event('input'));
    };
    grid.appendChild(pill);
  });
}

function autoResizeTextarea() {
  input.addEventListener('input', () => {
    input.style.height = 'auto';
    input.style.height = Math.min(input.scrollHeight, 140) + 'px';
  });
}

// ── Send ───────────────────────────────────────────────────────────────────────
async function sendQuestion() {
  const question = input.value.trim();
  if (!question || sendBtn.disabled) return;

  const welcome = document.getElementById('welcome');
  if (welcome) welcome.remove();

  appendUserBubble(question);
  input.value = '';
  input.style.height = 'auto';

  const thinkingEl = appendThinking(question);
  sendBtn.disabled = true;

  try {
    const res = await fetch(`${API}/api/query`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ question }),
    });

    const data = await res.json();
    clearInterval(_thinkingInterval);
    thinkingEl.remove();

    if (!res.ok) {
      appendError(data.detail || 'Something went wrong.');
    } else {
      appendAnswerCard(data);
      if (data.followups && data.followups.length > 0) {
        appendFollowups(data.followups);
      }
    }
  } catch (err) {
    clearInterval(_thinkingInterval);
    thinkingEl.remove();
    appendError('Could not reach the server. Is the backend running?');
  } finally {
    sendBtn.disabled = false;
    input.focus();
  }
}

// ── DOM builders ───────────────────────────────────────────────────────────────
function appendUserBubble(text) {
  const msg = document.createElement('div');
  msg.className = 'msg user';
  msg.innerHTML = `<div class="bubble">${escapeHtml(text)}</div>`;
  chatArea.appendChild(msg);
  scrollBottom();
}

function appendThinking(question) {
  const phrases = getThinkingPhrases(question);
  let idx = 0;
  const el = document.createElement('div');
  el.className = 'thinking';
  el.innerHTML = `
    <div class="dots"><div class="dot"></div><div class="dot"></div><div class="dot"></div></div>
    <span class="thinking-text">${phrases[0]}</span>`;
  chatArea.appendChild(el);
  scrollBottom();
  if (_thinkingInterval) clearInterval(_thinkingInterval);
  _thinkingInterval = setInterval(() => {
    idx = (idx + 1) % phrases.length;
    const span = el.querySelector('.thinking-text');
    if (span) span.textContent = phrases[idx];
  }, 2000);
  return el;
}

function appendAnswerCard(data) {
  const card = document.createElement('div');
  card.className = 'msg assistant';

  const isChart = shouldShowChart(data);
  const isTable = data.columns && data.columns.length > 0 && data.rows && data.rows.length > 0;

  let html = `<div class="answer-card">`;

  html += `<div class="answer-narrative">${escapeHtml(data.answer)}</div>`;

  const totalMs = (data.latency_sql_ms || 0) + (data.latency_narrate_ms || 0);
  html += `
    <div class="answer-meta">
      <span class="meta-badge"><span>${data.total_rows?.toLocaleString() ?? 0}</span> rows</span>
      <span class="meta-badge"><span>${(totalMs / 1000).toFixed(1)}s</span> total</span>
      <button class="sql-toggle" onclick="toggleSql(this)">Show SQL</button>
    </div>`;

  if (data.sql) {
    html += `<pre class="sql-block">${escapeHtml(data.sql)}</pre>`;
  }

  if (isTable) {
    html += `<div class="table-wrap">${buildTable(data.columns, data.rows)}</div>`;
    if (data.total_rows > data.rows.length) {
      html += `<div class="table-footer">Showing ${data.rows.length} of ${data.total_rows.toLocaleString()} rows</div>`;
    }
  }

  html += `</div>`;

  card.innerHTML = html;
  chatArea.appendChild(card);

  if (isChart) {
    renderChart(card.querySelector('.answer-card'), data);
  }

  scrollBottom();
}

function appendFollowups(followups) {
  const row = document.createElement('div');
  row.className = 'followup-row';
  followups.forEach(text => {
    const pill = document.createElement('button');
    pill.className = 'followup-pill';
    pill.textContent = text;
    pill.onclick = () => {
      input.value = text;
      input.focus();
      input.dispatchEvent(new Event('input'));
    };
    row.appendChild(pill);
  });
  chatArea.appendChild(row);
  scrollBottom();
}

function appendError(msg) {
  const el = document.createElement('div');
  el.className = 'msg assistant';
  el.innerHTML = `<div class="error-card">⚠️ ${escapeHtml(msg)}</div>`;
  chatArea.appendChild(el);
  scrollBottom();
}

// ── Table ──────────────────────────────────────────────────────────────────────
function buildTable(columns, rows) {
  let html = '<table><thead><tr>';
  columns.forEach(c => { html += `<th>${escapeHtml(String(c))}</th>`; });
  html += '</tr></thead><tbody>';
  rows.forEach(row => {
    html += '<tr>';
    row.forEach(cell => {
      const val = cell == null ? '—' : typeof cell === 'number' ? formatNum(cell) : String(cell).trim();
      html += `<td title="${escapeHtml(String(cell ?? ''))}">${escapeHtml(val)}</td>`;
    });
    html += '</tr>';
  });
  html += '</tbody></table>';
  return html;
}

// ── Chart ──────────────────────────────────────────────────────────────────────
function shouldShowChart(data) {
  if (!data.columns || !data.rows || data.rows.length < 2 || data.rows.length > 30) return false;
  const numericCols = data.columns.filter((_, i) =>
    data.rows.some(r => typeof r[i] === 'number' && r[i] !== null)
  );
  return numericCols.length >= 1 && data.columns.length >= 2;
}

function renderChart(cardEl, data) {
  const labelColIdx = data.columns.findIndex((_, i) =>
    data.rows.every(r => typeof r[i] !== 'number' || r[i] === null)
  );
  const numColIdx = data.columns.findIndex((_, i) =>
    i !== labelColIdx && data.rows.some(r => typeof r[i] === 'number')
  );
  if (labelColIdx === -1 || numColIdx === -1) return;

  const labels = data.rows.map(r => String(r[labelColIdx] ?? '').trim().substring(0, 35));
  const values = data.rows.map(r => r[numColIdx] ?? 0);
  const colName = data.columns[numColIdx];

  const wrap = document.createElement('div');
  wrap.className = 'chart-wrap';
  const canvas = document.createElement('canvas');
  wrap.appendChild(canvas);
  cardEl.appendChild(wrap);

  if (activeChart) { activeChart.destroy(); activeChart = null; }

  activeChart = new Chart(canvas, {
    type: 'bar',
    data: {
      labels,
      datasets: [{
        label: colName,
        data: values,
        backgroundColor: 'rgba(108, 99, 255, 0.7)',
        borderColor: 'rgba(108, 99, 255, 1)',
        borderWidth: 1,
        borderRadius: 4,
      }]
    },
    options: {
      responsive: true,
      plugins: {
        legend: { display: false },
        tooltip: {
          callbacks: {
            label: ctx => ' ' + formatNum(ctx.parsed.y),
          }
        }
      },
      scales: {
        x: {
          ticks: { color: '#8b8fa8', font: { size: 11 }, maxRotation: 35 },
          grid: { color: '#2a2d3e' },
        },
        y: {
          ticks: {
            color: '#8b8fa8',
            font: { size: 11 },
            callback: v => formatNum(v),
          },
          grid: { color: '#2a2d3e' },
        }
      }
    }
  });
}

// ── Helpers ────────────────────────────────────────────────────────────────────
function toggleSql(btn) {
  const block = btn.closest('.answer-card').querySelector('.sql-block');
  if (!block) return;
  block.classList.toggle('visible');
  btn.textContent = block.classList.contains('visible') ? 'Hide SQL' : 'Show SQL';
}

function formatNum(n) {
  if (n === null || n === undefined) return '—';
  if (Math.abs(n) >= 1_000_000) return '$' + (n / 1_000_000).toFixed(1) + 'M';
  if (Math.abs(n) >= 1_000) return '$' + n.toLocaleString('en-US', { maximumFractionDigits: 0 });
  if (Number.isInteger(n)) return n.toLocaleString();
  return typeof n === 'number' ? '$' + n.toFixed(2) : String(n);
}

function escapeHtml(str) {
  return String(str)
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;');
}

function scrollBottom() {
  chatArea.scrollTop = chatArea.scrollHeight;
}

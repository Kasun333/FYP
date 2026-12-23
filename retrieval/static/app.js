'use strict';
const $ = id => document.getElementById(id);
const labels = {hybrid: 'Combined · BM25 + BGE-M3', bm25: 'BM25 · Keyword search', bge: 'BGE-M3 · Semantic search'};
const descriptions = {
  hybrid: 'Blends keyword and semantic rankings to find up to 25 cases.',
  bm25: 'Finds cases sharing words and phrases with your facts.',
  bge: 'Finds cases with a similar meaning, even when the wording differs.'
};
const examples = {
  arrest: 'Police arrested a person without explaining the reason and detained them for several days without being brought before a magistrate. The person alleges that officers assaulted them while in custody.',
  employment: 'A public employee was refused a promotion despite meeting the required qualifications. Other employees with similar qualifications received promotions, and the employee alleges unequal treatment by the public authority.',
  environment: 'Residents complain that wastewater from an industrial facility has polluted nearby wells used for drinking water. They allege that the responsible public authorities failed to investigate their complaints or prevent the pollution.'
};
let lastResult = null;
let busy = false;
function element(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}
function selectedMode() { return document.querySelector('input[name="mode"]:checked').value; }
function updateCount() { $('character-count').textContent = `${$('query').value.length.toLocaleString()} / 6,000`; }
function showError(message) { $('error').textContent = message; $('error').hidden = false; }
async function request(path, options) {
  const response = await fetch(path, options);
  const data = await response.json();
  if (!response.ok) throw new Error(data.error || 'The request could not be completed.');
  return data;
}
async function connect() {
  try {
    const data = await request('/api/status');
    $('connection').className = 'connection ready';
    $('connection-text').textContent = 'Local indexes ready';
    $('corpus-count').textContent = `${data.case_count.toLocaleString()} indexed cases`;
    $('search-button').disabled = false;
  } catch (error) {
    $('connection').className = 'connection offline';
    $('connection-text').textContent = 'App unavailable';
    showError('Cannot connect to the local search service. Start the app, then reload this page.');
  }
}
function scoreItem(label, value) {
  const node = element('span', '', `${label} `);
  node.append(element('strong', '', value));
  return node;
}
function resultCard(row, mode) {
  const card = element('article', 'case-card');
  const head = element('div', 'case-top');
  head.append(element('span', 'rank-number', String(row.rank).padStart(2, '0')),
    element('span', 'case-id', row.case_id),
    element('span', 'year-tag', row.judgment_year ? `Decided ${row.judgment_year}` : 'Year unknown'));
  card.append(head, element('h3', '', row.display_name || row.case_name), element('p', 'facts-excerpt', row.facts_excerpt));
  const bottom = element('div', 'card-bottom');
  const scores = element('div', 'scores');
  if (mode === 'hybrid') scores.append(scoreItem('Fusion', row.score.toFixed(5)));
  if (row.bm25_score !== null) scores.append(scoreItem('BM25', row.bm25_score.toFixed(2)));
  if (row.bge_score !== null) scores.append(scoreItem('Cosine', row.bge_score.toFixed(4)));
  bottom.append(scores);
  if (row.pdf_available) {
    const link = element('a', 'pdf-link', 'Open judgment ↗');
    link.href = `/api/cases/${encodeURIComponent(row.case_id)}/pdf`;
    link.target = '_blank'; link.rel = 'noopener noreferrer';
    bottom.append(link);
  }
  card.append(bottom);
  const details = element('details', 'fact-details');
  details.append(element('summary', '', 'Read extracted facts'));
  const full = element('div', 'full-facts', 'Loading facts…');
  details.append(full);
  let loaded = false;
  details.addEventListener('toggle', async () => {
    if (!details.open || loaded) return;
    loaded = true;
    try {
      const data = await request(`/api/cases/${encodeURIComponent(row.case_id)}`);
      full.replaceChildren(...data.facts.split('\n').filter(Boolean).map(fact => element('p', '', fact)));
    } catch (error) { full.textContent = error.message; loaded = false; }
  });
  card.append(details);
  return card;
}
function render(data) {
  lastResult = data;
  $('results-title').textContent = `${data.returned} ${data.returned === 1 ? 'case' : 'cases'} found`;
  $('results-meta').replaceChildren(element('span', 'method-badge', labels[data.mode]),
    element('span', 'method-badge', data.through_year ? `Decided through ${data.through_year}` : 'All years'),
    element('span', '', `· ${(data.elapsed_ms / 1000).toFixed(2)} seconds · ${data.eligible_cases} cases searched`));
  $('results-meta').hidden = false;
  $('searched-query').textContent = data.query;
  $('searched-query').hidden = false;
  $('score-note').textContent = data.mode === 'hybrid'
    ? 'Ordered by combined rank. BM25 and cosine scores use different scales; none are confidence percentages.'
    : data.mode === 'bm25' ? 'Ordered by keyword match score. Cases with no positive keyword score are omitted.'
    : 'Ordered by cosine similarity to the facts. Similarity scores are not confidence percentages.';
  $('score-note').hidden = false;
  $('results-list').replaceChildren(...data.results.map(row => resultCard(row, data.mode)));
  $('export-button').hidden = data.returned === 0;
  if (!data.returned) {
    const empty = element('div', 'empty-state');
    const hint = data.through_year && !data.eligible_cases
      ? `No indexed judgments have a known decision year of ${data.through_year} or earlier. Try a later year or clear the field.`
      : 'Try different terms or use Combined search to include semantic matches.';
    empty.append(element('h3', '', 'No matching cases.'), element('p', '', hint));
    $('results-list').append(empty);
  }
}
$('query').addEventListener('input', updateCount);
document.querySelectorAll('input[name="mode"]').forEach(input => input.addEventListener('change', () => {
  $('mode-description').textContent = descriptions[selectedMode()];
}));
document.querySelectorAll('[data-example]').forEach(button => button.addEventListener('click', () => {
  $('query').value = examples[button.dataset.example]; updateCount(); $('query').focus();
}));
$('query').addEventListener('keydown', event => {
  if ((event.ctrlKey || event.metaKey) && event.key === 'Enter' && !busy && !$('search-button').disabled) {
    event.preventDefault(); $('search-form').requestSubmit();
  }
});
$('search-form').addEventListener('submit', async event => {
  event.preventDefault();
  if (busy) return;
  const query = $('query').value.trim();
  if (!query) { showError('Enter a description of the facts to search.'); $('query').focus(); return; }
  const mode = selectedMode();
  const through_year = $('through-year').value ? Number($('through-year').value) : null;
  busy = true; $('search-button').disabled = true; $('error').hidden = true;
  $('empty-state').hidden = true; $('progress').hidden = false;
  $('results-list').replaceChildren(); $('results-meta').hidden = true;
  $('searched-query').hidden = true; $('score-note').hidden = true;
  $('export-button').hidden = true; lastResult = null;
  $('results-title').textContent = 'Search results';
  $('progress-detail').textContent = mode === 'bm25' ? 'Matching keywords against the saved facts index…'
    : 'The first semantic search may take longer while the local model loads.';
  try {
    const data = await request('/api/search', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({query, mode, through_year})});
    render(data);
  } catch (error) { showError(error.message || 'Search failed. Please try again.'); }
  finally { busy = false; $('search-button').disabled = false; $('progress').hidden = true; }
});
$('export-button').addEventListener('click', () => {
  if (!lastResult) return;
  function cell(value) {
    let text = value === null || value === undefined ? '' : String(value);
    if (typeof value === 'string' && /^[=+\-@\t\r]/.test(text)) text = "'" + text;
    return `"${text.replaceAll('"', '""')}"`;
  }
  const fields = ['rank', 'case_id', 'case_name', 'display_name', 'judgment_year', 'through_year', 'score', 'bm25_score', 'bge_score', 'bm25_rank', 'bge_rank'];
  const csv = [fields.join(','), ...lastResult.results.map(row => fields.map(field => cell(field === 'through_year' ? lastResult.through_year : row[field])).join(','))].join('\r\n');
  const url = URL.createObjectURL(new Blob(['\ufeff' + csv], {type: 'text/csv;charset=utf-8'}));
  const link = element('a'); link.href = url; link.download = `legal-lense-${lastResult.mode}-top25.csv`;
  document.body.append(link); link.click(); link.remove(); setTimeout(() => URL.revokeObjectURL(url), 1000);
});
connect();

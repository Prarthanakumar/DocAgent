const byId = (id) => document.getElementById(id);
const state = { documents: [], activeView: 'library', toastTimer: null };

async function api(path, options = {}) {
  const response = await fetch(path, options);
  if (!response.ok) {
    let message = `Request failed (${response.status})`;
    try { message = (await response.json()).detail || message; } catch { /* Keep the status message. */ }
    throw new Error(message);
  }
  if (response.status === 204) return null;
  return response.json();
}

function notify(message, isError = false) {
  const toast = byId('toast');
  toast.textContent = message;
  toast.classList.toggle('error', isError);
  toast.classList.add('visible');
  clearTimeout(state.toastTimer);
  state.toastTimer = setTimeout(() => toast.classList.remove('visible'), 3300);
}

function escapeHtml(value) {
  return String(value).replace(/[&<>"']/g, (character) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[character]);
}

function formatDate(value) {
  return new Intl.DateTimeFormat(undefined, { month: 'short', day: 'numeric', year: 'numeric' }).format(new Date(value));
}

function typeLabel(filename) {
  const match = state.documents.find((document) => document.filename === filename);
  return match?.has_extraction ? 'extracted' : 'pdf';
}

function renderDocuments() {
  const docs = state.documents;
  byId('nav-count').textContent = docs.length;
  byId('document-total').textContent = String(docs.length).padStart(2, '0');
  byId('empty-state').hidden = docs.length > 0;
  byId('document-list').innerHTML = docs.map((document) => {
    const extraction = document.has_extraction ? '<span class="type-tag">ready</span>' : '<span class="type-tag">pdf</span>';
    return `<article class="document-row">
      <div class="file-identity"><span class="file-icon">PDF</span><div class="file-title-wrap"><div class="file-name" title="${escapeHtml(document.filename)}">${escapeHtml(document.filename)}</div><div class="file-meta">${formatDate(document.created_at)} · ${document.page_count} ${document.page_count === 1 ? 'page' : 'pages'}</div></div></div>
      ${extraction}<div class="row-stat"><strong>${document.storage_backend === 's3' ? 'Amazon S3' : 'On this device'}</strong></div><div class="row-stat">${document.has_extraction ? 'Fields ready' : 'Not extracted'}</div>
      <div class="row-actions"><button class="text-action" data-action="extract" data-id="${document.id}">${document.has_extraction ? 'Re-extract' : 'Extract'}</button><button class="text-action delete" data-action="delete" data-id="${document.id}" aria-label="Delete ${escapeHtml(document.filename)}">Remove</button></div>
    </article>`;
  }).join('');
  byId('sidebar-documents').innerHTML = docs.map((document) => `<button class="sidebar-file" data-select-doc="${document.id}" title="${escapeHtml(document.filename)}"><span class="pdf-mini">PDF</span><span class="sidebar-file-name">${escapeHtml(document.filename)}</span></button>`).join('');
  const selected = byId('scope-select').value;
  byId('scope-select').innerHTML = '<option value="all">All documents</option>' + docs.map((document) => `<option value="${document.id}">${escapeHtml(document.filename)}</option>`).join('');
  if (docs.some((document) => document.id === selected)) byId('scope-select').value = selected;
}

async function refreshDocuments() {
  state.documents = await api('/api/documents');
  renderDocuments();
}

function setView(view) {
  state.activeView = view;
  byId('library-view').hidden = view !== 'library';
  byId('ask-view').hidden = view !== 'ask';
  document.querySelectorAll('.nav-item').forEach((button) => button.classList.toggle('active', button.dataset.view === view));
  byId('breadcrumb-current').textContent = view === 'library' ? 'Library' : 'Ask documents';
}

async function uploadFiles(files) {
  const pdfs = [...files].filter((file) => file.name.toLowerCase().endsWith('.pdf'));
  if (!pdfs.length) return notify('Choose one or more PDF files.', true);
  byId('upload-progress').hidden = false;
  for (const [index, file] of pdfs.entries()) {
    byId('upload-message').textContent = `Indexing ${file.name} (${index + 1} of ${pdfs.length})…`;
    const body = new FormData();
    body.append('file', file);
    try {
      const result = await api('/api/documents', { method: 'POST', body });
      if (!result.has_text) notify(`${file.name} has no selectable text. OCR is needed for scanned PDFs.`, true);
    } catch (error) {
      notify(`${file.name}: ${error.message}`, true);
    }
  }
  byId('upload-progress').hidden = true;
  await refreshDocuments();
  if (state.documents.length) notify('Your PDFs are indexed and ready.');
}

async function extractFields(documentId) {
  const button = document.querySelector(`[data-action="extract"][data-id="${documentId}"]`);
  if (button) { button.disabled = true; button.textContent = 'Working…'; }
  try {
    const result = await api(`/api/documents/${documentId}/extract`, { method: 'POST' });
    const blob = new Blob([JSON.stringify(result, null, 2)], { type: 'application/json' });
    const url = URL.createObjectURL(blob);
    const anchor = document.createElement('a');
    anchor.href = url;
    anchor.download = `${state.documents.find((item) => item.id === documentId)?.filename.replace(/\.pdf$/i, '') || 'document'}-extraction.json`;
    anchor.click();
    URL.revokeObjectURL(url);
    await refreshDocuments();
    notify(`Extracted and saved ${Object.keys(result.fields).length} fields (${result.method}).`);
  } catch (error) {
    notify(error.message, true);
  } finally {
    if (button) { button.disabled = false; button.textContent = 'Extract'; }
  }
}

async function removeDocument(documentId) {
  const document = state.documents.find((item) => item.id === documentId);
  if (!document || !window.confirm(`Remove "${document.filename}" and its saved extraction?`)) return;
  try {
    await api(`/api/documents/${documentId}`, { method: 'DELETE' });
    await refreshDocuments();
    notify('Document removed.');
  } catch (error) { notify(error.message, true); }
}

function renderAnswer(result) {
  const answer = `<p class="answer-text">${escapeHtml(result.answer)}</p>`;
  const sources = result.sources.length ? `<div class="source-heading">SOURCE PAGES</div><div class="source-list">${result.sources.map((source) => {
    const doc = state.documents.find((item) => item.id === source.document_id);
    const href = doc ? `/api/documents/${doc.id}/download#page=${source.page}` : '#';
    return `<a class="source-link" href="${href}" target="_blank" rel="noopener"><b>p. ${source.page}</b> ${escapeHtml(source.filename)}</a>`;
  }).join('')}</div>` : '';
  byId('answer-content').innerHTML = answer + sources;
}

async function ask() {
  const question = byId('question-input').value.trim();
  if (question.length < 2) return notify('Write a question first.', true);
  if (!state.documents.length) return notify('Upload a PDF before asking a question.', true);
  const button = byId('ask-button');
  button.disabled = true;
  button.innerHTML = '<span class="spinner"></span> Searching';
  byId('answer-content').innerHTML = '<div class="answer-placeholder"><span class="spinner"></span><p>Searching your documents…</p></div>';
  try {
    const selected = byId('scope-select').value;
    const result = await api('/api/ask', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ question, document_ids: selected === 'all' ? null : [selected] }),
    });
    renderAnswer(result);
  } catch (error) {
    byId('answer-content').innerHTML = `<div class="answer-placeholder"><p>${escapeHtml(error.message)}</p></div>`;
  } finally {
    button.disabled = false;
    button.innerHTML = 'Ask <span aria-hidden="true">↗</span>';
  }
}

function bindEvents() {
  byId('browse-button').addEventListener('click', () => byId('file-input').click());
  byId('sidebar-upload').addEventListener('click', () => byId('file-input').click());
  byId('top-upload').addEventListener('click', () => byId('file-input').click());
  byId('file-input').addEventListener('change', (event) => { uploadFiles(event.target.files); event.target.value = ''; });
  const dropzone = byId('dropzone');
  dropzone.addEventListener('click', (event) => { if (event.target.closest('button')) return; byId('file-input').click(); });
  for (const eventName of ['dragenter', 'dragover']) dropzone.addEventListener(eventName, (event) => { event.preventDefault(); dropzone.classList.add('dragging'); });
  for (const eventName of ['dragleave', 'drop']) dropzone.addEventListener(eventName, (event) => { event.preventDefault(); dropzone.classList.remove('dragging'); });
  dropzone.addEventListener('drop', (event) => uploadFiles(event.dataTransfer.files));
  document.querySelectorAll('.nav-item').forEach((button) => button.addEventListener('click', () => setView(button.dataset.view)));
  byId('document-list').addEventListener('click', (event) => {
    const button = event.target.closest('[data-action]');
    if (!button) return;
    if (button.dataset.action === 'extract') extractFields(button.dataset.id);
    if (button.dataset.action === 'delete') removeDocument(button.dataset.id);
  });
  byId('sidebar-documents').addEventListener('click', (event) => {
    const button = event.target.closest('[data-select-doc]');
    if (button) { setView('ask'); byId('scope-select').value = button.dataset.selectDoc; }
  });
  byId('ask-button').addEventListener('click', ask);
  byId('question-input').addEventListener('keydown', (event) => { if (event.key === 'Enter' && (event.ctrlKey || event.metaKey)) ask(); });
  document.querySelectorAll('.suggestion').forEach((button) => button.addEventListener('click', () => { byId('question-input').value = button.dataset.question; byId('question-input').focus(); }));
}

async function initialize() {
  bindEvents();
  try {
    const health = await api('/api/health');
    byId('storage-label').textContent = health.storage === 's3' ? 'Amazon S3 connected' : 'Local storage';
    byId('engine-label').textContent = 'RAG ready';
    await refreshDocuments();
  } catch (error) {
    notify(`Could not connect to DocAgent: ${error.message}`, true);
  }
}

initialize();
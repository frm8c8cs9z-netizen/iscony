/* Headquarters-only map: detail operations stay in schedule.html. */
function setupHeadquartersMap(api) {
  const panel = document.getElementById('scheduleMapPanel');
  const detail = document.getElementById('scheduleDetailPanel');
  const content = document.getElementById('scheduleMapContent');
  const dialog = document.getElementById('scheduleMapDialog');
  const body = document.getElementById('scheduleMapDialogContent');
  const reason = document.getElementById('scheduleMapDialogReason');
  const cancel = document.getElementById('scheduleMapCancel');
  const proceed = document.getElementById('scheduleMapProceed');
  const blockSelect = document.getElementById('scheduleMapBlock');
  const tabs = document.querySelectorAll('[data-schedule-tab]');
  const views = document.querySelectorAll('[data-map-view]');
  let source = null, dragging = false, refreshing = false, pendingAction = null;
  let generation = 0;
  const read = (key, fallback) => { try { return localStorage.getItem(key) || fallback; } catch (_) { return fallback; } };
  const save = (key, value) => { try { localStorage.setItem(key, value); } catch (_) { /* optional */ } };
  let tab = read('scheduleViewTab', 'map');
  if (!['map', 'detail'].includes(tab)) tab = 'map';
  let view = read('scheduleMapView', 'all');
  if (!['all', 'block'].includes(view)) view = 'all';
  const savedBlock = read('scheduleMapBlock:' + location.pathname, '');
  if (Array.from(blockSelect.options).some(o => o.value === savedBlock)) blockSelect.value = savedBlock;
  // Result entry and undo keep the existing #schedule-N return contract.
  // Follow that match if it now belongs to another selected day.
  const anchorId = location.hash.match(/^#schedule-(\d+)$/)?.[1];
  const anchor = anchorId && detail.querySelector('#schedule-' + anchorId);
  if (tab === 'map' && view === 'block' && anchor) {
    blockSelect.value = anchor.dataset.blockId;
    save('scheduleMapBlock:' + location.pathname, blockSelect.value);
  }
  const cells = () => Array.from(content.querySelectorAll('td[data-map-cell]'));
  const isMatch = cell => Boolean(cell.dataset.matchLabel);
  const paused = () => panel.hidden || document.hidden || source || dragging || api.detailBusy() || document.querySelector('dialog[open]');
  const position = cell => `${cell.dataset.blockName} ${cell.dataset.courtName} 第${cell.dataset.order}試合`;
  function cancelMove() {
    clearUndoMarks();
    source = null;
    document.getElementById('scheduleMoveInstruction').textContent = '';
    updateCells();
  }
  function updateCells() {
    const mode = api.getMode();
    panel.classList.toggle('map-selecting', Boolean(source));
    cells().forEach(cell => {
      const enabled = mode === 'undo' ? Boolean(cell.dataset.undoMove) : mode === 'move'
        ? Boolean(cell.dataset.blockId) && !cell.dataset.moveLocked && (source || isMatch(cell))
        : isMatch(cell) && (mode === 'referee' || Boolean(cell.dataset[mode + 'Url']));
      const undoData = cell.dataset.undoMove ? JSON.parse(cell.dataset.undoMove) : null;
      cell.classList.toggle('undo-available', mode === 'undo' && Boolean(undoData) && !undoData.reason);
      cell.classList.toggle('undo-unavailable', mode === 'undo' && Boolean(undoData?.reason));
      cell.draggable = mode === 'move' && isMatch(cell) && !cell.dataset.moveLocked;
      cell.classList.toggle('is-mode-disabled', !enabled);
      cell.classList.toggle('map-target-disabled', Boolean(source) && Boolean(cell.dataset.moveLocked));
      cell.classList.toggle('is-move-source', cell === source);
      cell.setAttribute('aria-disabled', String(!enabled));
      cell.setAttribute('aria-label', `${position(cell)} ${cell.dataset.matchLabel || (cell.dataset.isGhost ? '移動済み' : '空き枠')}${cell.dataset.mapUmpireCode ? ' 審判 ' + cell.dataset.mapUmpireCode : ''}`);
    });
  }
  function showDialog(fragment, message, label, action) {
    body.replaceChildren();
    if (fragment) body.append(fragment);
    reason.textContent = message || '';
    pendingAction = action || null;
    proceed.hidden = !action;
    proceed.textContent = label || '';
    cancel.textContent = action ? 'やめる' : '閉じる';
    dialog.showModal();
  }
  cancel.addEventListener('click', () => dialog.close());
  dialog.addEventListener('close', () => { pendingAction = null; clearUndoMarks(); });
  proceed.addEventListener('click', () => {
    const action = pendingAction;
    dialog.close();
    if (action) action();
  });
  function clearUndoMarks() {
    content.querySelectorAll('.undo-mark').forEach(el => el.remove());
    content.querySelectorAll('[data-undo-role]').forEach(el => delete el.dataset.undoRole);
  }
  function undoCell(cell, mark) {
    if (!api.undoUrl || !cell.dataset.undoMove || api.detailBusy()) return;
    clearUndoMarks();
    const data = JSON.parse(cell.dataset.undoMove);
    const fragment = document.createDocumentFragment();
    const add = (text, warning = false) => {
      const p = document.createElement('p'); p.textContent = text;
      if (warning) p.className = 'undo-warning';
      fragment.append(p);
    };
    add(`${data.label}(${data.category})の移動を元に戻します`);
    if (data.reason) {
      add(data.reason); add('動かす場合は「移動」を使ってください。');
      showDialog(fragment); return;
    }
    if (data.count > 1) add(`この試合は ${data.count} 回移動しています。新しい移動から順に ${data.count} 回分戻し、押した枠まで戻します。`);
    data.steps.forEach(step => add(`${step.from} → ${step.to}(移動済みの枠に戻る)`));
    data.shifts.forEach(shift => add(`${shift.court}は第${shift.start}試合から後ろの ${shift.count} 枠が、1つずつ上がります。`));
    if (data.locked.length) add('呼出済・試合中の試合も番号が上がります: ' + data.locked.map(row => row.position + ' ' + row.label).join('、'), true);
    if (mark) {
      const badge = (id, text, role) => {
        const target = content.querySelector('#map-schedule-' + id);
        if (!target) return;
        const span = document.createElement('span');
        span.className = 'undo-mark ' + (role ? 'undo-role' : 'undo-raised');
        span.textContent = text; target.append(span);
        if (role) target.dataset.undoRole = role;
      };
      badge(data.current, '今', 'current'); badge(data.target, '戻り先', 'target');
      data.intermediate.forEach(id => badge(id, '途中', 'intermediate'));
      Object.entries(data.raised).forEach(([id, count]) => badge(id, '↑' + count));
    }
    showDialog(fragment, '', '元に戻す', () => api.postMove(api.undoUrl, {history_id: data.history_id}));
  }
  function selectSource(cell) {
    source = cell;
    updateCells();
    document.getElementById('scheduleMoveInstruction').textContent = '移動先のマスを押してください（取りやめ: もう一度押す / Esc）';
  }
  function moveTo(cell) {
    if (cell === source) { cancelMove(); return; }
    if (!cell.dataset.blockId) return;
    if (cell.dataset.moveLocked) { showDialog(null, api.targetLockedReason); return; }
    const from = source;
    const order = Number(cell.dataset.insertOrder);
    const shifted = Number(cell.dataset.shiftCount);
    const fragment = document.createDocumentFragment();
    const add = text => { const p = document.createElement('p'); p.textContent = text; fragment.append(p); };
    add(`${from.dataset.matchLabel}(${from.dataset.category})を移動します`);
    add(`${position(from)} → ${cell.dataset.blockName} ${cell.dataset.courtName} 第${order}試合`);
    if (from.dataset.blockId !== cell.dataset.blockId) add(`${from.dataset.blockName}から${cell.dataset.blockName}へ移動します`);
    add(shifted > 0 ? `${cell.dataset.courtName}の第${order}試合から後ろの${shifted}枠が1つずつ下がります` : `${cell.dataset.courtName}の最後に入ります`);
    add('元の場所には「移動済み」の枠が残ります');
    showDialog(fragment, '', '移動する', () => {
      if (view === 'block') save('scheduleMapBlock:' + location.pathname, cell.dataset.blockId);
      api.postMove(api.moveUrl, {
      schedule_id: Number(from.dataset.scheduleId), target_block_id: Number(cell.dataset.blockId),
      target_court_id: Number(cell.dataset.courtId), target_order: order,
      });
    });
  }
  function operate(cell) {
    if (api.detailBusy()) return;
    if (api.getMode() === 'undo') { undoCell(cell, true); return; }
    if (api.getMode() === 'move') {
      if (source) { moveTo(cell); return; }
      if (cell.dataset.moveLocked) { showDialog(null, cell.dataset.moveDisabledReason); return; }
      if (cell.dataset.isGhost) { showDialog(null, '移動済みの枠です。'); return; }
      if (isMatch(cell)) selectSource(cell);
      return;
    }
    if (cell.dataset.isGhost) { showDialog(null, '移動済みの枠です。'); return; }
    if (!isMatch(cell)) return;
    const mode = api.getMode();
    const fragment = cell.querySelector('template').content.cloneNode(true);
    const url = cell.dataset[mode + 'Url'];
    if (mode !== 'referee' && !url) {
      showDialog(fragment, cell.dataset[mode + 'DisabledReason'] || 'この操作はできません。'); return;
    }
    const labels = {score: cell.dataset.hasScore === 'true' ? '結果を修正する' : '結果入力へ進む', overview: '結果表示へ', pdf: 'スコアシートPDFを開く', referee: '審判を割り当てる'};
    showDialog(fragment, '', labels[mode], () => {
      if (mode === 'referee') api.openReferee(cell);
      else if (mode === 'pdf') window.open(url, '_blank', 'noopener');
      else location.assign(url);
    });
  }
  content.addEventListener('click', event => { const cell = event.target.closest('td[data-map-cell]'); if (cell) operate(cell); });
  content.addEventListener('keydown', event => {
    const cell = event.target.closest('td[data-map-cell]');
    if (cell && ['Enter', ' '].includes(event.key)) { event.preventDefault(); if (!event.repeat) operate(cell); }
  });
  document.addEventListener('keydown', event => { if (event.key === 'Escape') cancelMove(); });
  content.addEventListener('dragstart', event => {
    const cell = event.target.closest('td[data-map-cell]');
    if (!cell || !cell.draggable || api.detailBusy()) { event.preventDefault(); return; }
    dragging = true; selectSource(cell);
    event.dataTransfer.setData('text/plain', cell.dataset.scheduleId);
    event.dataTransfer.effectAllowed = 'move';
  });
  content.addEventListener('dragover', event => {
    const cell = event.target.closest('td[data-map-cell]');
    if (source && cell) { event.preventDefault(); cell.classList.add('is-move-target'); }
  });
  content.addEventListener('dragleave', event => event.target.closest('td')?.classList.remove('is-move-target'));
  content.addEventListener('drop', event => {
    const cell = event.target.closest('td[data-map-cell]');
    if (!source || !cell) return;
    event.preventDefault(); cell.classList.remove('is-move-target'); dragging = false;
    moveTo(cell); cancelMove();
  });
  content.addEventListener('dragend', () => { dragging = false; cancelMove(); });
  document.getElementById('scheduleModeToolbar').addEventListener('click', event => {
    if (event.target.closest('[data-mode]')) { if (dialog.open) dialog.close(); cancelMove(); updateCells(); }
  });
  function highlight() {
    const id = location.hash.match(/^#schedule-(\d+)$/)?.[1];
    if (!id || panel.hidden) return;
    const cell = content.querySelector('#map-schedule-' + id);
    if (!cell) return;
    cell.scrollIntoView({block: 'center', inline: 'center'});
    cell.classList.remove('map-highlight');
    requestAnimationFrame(() => cell.classList.add('map-highlight'));
    setTimeout(() => cell.classList.remove('map-highlight'), 2200);
  }
  function showTab() {
    panel.hidden = tab !== 'map'; detail.hidden = tab !== 'detail';
    tabs.forEach(button => button.setAttribute('aria-pressed', String(button.dataset.scheduleTab === tab)));
    updateCells();
  }
  tabs.forEach(button => button.addEventListener('click', () => {
    cancelMove(); api.cancelDetailMove(); tab = button.dataset.scheduleTab;
    save('scheduleViewTab', tab); showTab();
    window.dispatchEvent(new Event('resize'));
    if (tab === 'map') { highlight(); refresh().then(highlight); }
  }));
  function showView() {
    views.forEach(button => button.setAttribute('aria-pressed', String(button.dataset.mapView === view)));
    document.getElementById('scheduleMapBlockLabel').hidden = view !== 'block';
  }
  async function refresh(force = false) {
    if ((!force && paused()) || refreshing) return;
    const version = generation;
    refreshing = true;
    const url = new URL(location.href);
    url.searchParams.set('fragment', '1'); url.searchParams.set('view', view);
    if (view === 'block' && blockSelect.value) url.searchParams.set('block', blockSelect.value);
    else url.searchParams.delete('block');
    try {
      const response = await fetch(url, {cache: 'no-store', credentials: 'same-origin'});
      if (!response.ok || response.redirected) return;
      const html = await response.text();
      if (version !== generation || source || dragging || document.querySelector('dialog[open]') || api.detailBusy()) return;
      const next = document.createElement('template'); next.innerHTML = html;
      if (!next.content.querySelector('.map-summary')) return;
      const scroll = content.querySelector('.map-scroll');
      const left = scroll?.scrollLeft || 0, top = scroll?.scrollTop || 0;
      const x = scrollX, y = scrollY;
      content.replaceChildren(next.content);
      const replacement = content.querySelector('.map-scroll');
      if (replacement) { replacement.scrollLeft = left; replacement.scrollTop = top; }
      updateCells(); window.scrollTo(x, y);
    } catch (_) { /* retain the last successful snapshot */ }
    finally {
      refreshing = false;
      if (version !== generation) refresh(true);
    }
  }
  views.forEach(button => button.addEventListener('click', () => {
    cancelMove(); view = button.dataset.mapView; generation++;
    save('scheduleMapView', view); showView(); refresh(true);
  }));
  blockSelect.addEventListener('change', () => {
    cancelMove(); generation++; save('scheduleMapBlock:' + location.pathname, blockSelect.value); refresh(true);
  });
  showTab(); showView();
  const renderedView = content.querySelector('[data-view="all"]') ? 'all' : 'block';
  if (!panel.hidden && (view !== renderedView || view === 'block')) refresh(true).then(highlight);
  window.addEventListener('load', () => setTimeout(highlight, 0));
  window.addEventListener('hashchange', highlight);
  setInterval(refresh, 30000);
  document.addEventListener('visibilitychange', () => { if (!document.hidden) refresh(); });
  return {undoCell};
}

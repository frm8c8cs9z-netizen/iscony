(() => {
  const content = document.getElementById('map-content');
  const paper = document.getElementById('map-paper');
  const printMode = document.getElementById('map-print-mode');
  const orientation = document.getElementById('map-orientation');
  const colWidth = document.getElementById('map-col-width');
  const minFont = document.getElementById('map-min-font');
  const result = document.getElementById('map-print-result');
  try {
    const saved = localStorage.getItem('scheduleMapMinFont');
    if (['8', '9', '10', '11', '12.5'].includes(saved)) minFont.value = saved;
  } catch (_) { /* optional */ }
  let refreshing = false;
  let printing = false;
  function fitDays(root) {
    root.querySelectorAll('.map-day[rowspan]').forEach(cell => {
      cell.classList.remove('map-day-horizontal');
      const text = cell.querySelector('.map-day-text');
      if (!text) return;
      text.style.fontSize = '';
      const available = cell.offsetHeight - 8;
      if (text.offsetHeight > available) {
        cell.classList.add('map-day-horizontal');
        let size = 9;
        while (text.offsetHeight > available && size > 0.5) {
          size *= 0.8;
          text.style.fontSize = `${size}px`;
        }
      }
    });
  }
  fitDays(content);
  function preparePrint(preview = false) {
    document.querySelector('.map-print-pages')?.remove();
    document.body.classList.remove('map-printing-all');
    const source = content.querySelector('.progress-map');
    if (!source) return;
    const landscape = orientation.value === 'landscape';
    const dimensions = paper.value === 'A3' ? [297, 420] : [210, 297];
    // Reserve 6mm for the header inside each page box: Chromium can clip
    // headers positioned in @page margins on the second and later pages.
    // 8mm page margins on every side plus the 6mm header.
    const width = ((landscape ? dimensions[1] : dimensions[0]) - 16) * 96 / 25.4;
    const height = ((landscape ? dimensions[0] : dimensions[1]) - 22) * 96 / 25.4;
    const single = printMode.value === 'fit';
    const pages = document.createElement('div');
    pages.className = 'map-print-pages';
    // Measure the actual print DOM offscreen with the same wrapping and column geometry.
    pages.style.cssText = 'display:block;position:absolute;left:-100000px;top:0';
    document.body.append(pages);
    const measure = source.cloneNode(true);
    measure.classList.add('map-print-table');
    pages.append(measure);
    const wantedWidth = Number(colWidth.value);
    const minimum = Number(minFont.value);
    let chosenWidth = wantedWidth;
    const scaleAt = () => Math.min(3, width / measure.getBoundingClientRect().width,
      single ? (height - 1) / measure.getBoundingClientRect().height : Infinity);
    const measureAt = () => {
      pages.style.setProperty('--map-col-width', `${chosenWidth}px`);
      fitDays(measure);
      return scaleAt();
    };
    let scale = measureAt();
    while (12.5 * scale < minimum - 1e-6 && chosenWidth > 58) {
      chosenWidth -= 2;
      scale = measureAt();
    }
    const tableWidth = measure.getBoundingClientRect().width;
    const font = 12.5 * scale;
    const canUsePages = 12.5 * Math.min(3, width / tableWidth) >= minimum - 1e-6;
    measure.remove();
    let sheet, table;
    function newPage() {
      const page = document.createElement('section');
      page.className = 'map-print-page';
      page.style.width = `${width}px`;
      page.style.height = `${height + 6 * 96 / 25.4 - 1}px`;
      const header = content.querySelector('.map-print-header').cloneNode(true);
      header.querySelector('.map-print-time').textContent = `印刷日時 ${new Date().toLocaleString('ja-JP')}`;
      page.append(header);
      sheet = document.createElement('div');
      sheet.className = 'map-print-sheet';
      sheet.style.width = `${tableWidth}px`;
      sheet.style.transform = `scale(${scale})`;
      const body = document.createElement('div');
      body.className = 'map-print-body';
      body.append(sheet);
      page.append(body); pages.append(page);
      table = source.cloneNode(false);
      table.classList.add('map-print-table');
      table.append(source.querySelector('colgroup').cloneNode(true), source.tHead.cloneNode(true));
      sheet.append(table);
    }
    function normalize(body) {
      let current, count = 0;
      body.querySelectorAll('tr[data-order]').forEach(row => {
        row.querySelector('.map-day')?.remove();
        const meta = row._day;
        if (!meta) return;
        if (current && current._key === meta.key) {
          current.rowSpan = ++count;
        } else {
          current = meta.cell.cloneNode(true);
          current.rowSpan = count = 1;
          if (row.dataset.order !== meta.start) current.classList.remove('map-border-top');
          current._key = meta.key;
          row.prepend(current);
        }
      });
      fitDays(body);
    }
    newPage();
    if (single) {
      Array.from(source.tBodies).forEach(body => table.append(body.cloneNode(true)));
      fitDays(table);
    } else Array.from(source.tBodies).forEach(original => {
      const label = original.querySelector('.map-band-label');
      let body;
      const startBody = () => {
        body = original.cloneNode(false);
        if (label) body.append(label.cloneNode(true));
        table.append(body);
      };
      startBody();
      if (!original.querySelector('tr[data-order]')) {
        Array.from(original.rows).filter(row => row !== label).forEach(row => body.append(row.cloneNode(true)));
      }
      let meta;
      original.querySelectorAll('tr[data-order]').forEach((row, index) => {
        const day = row.querySelector('.map-day');
        if (day) meta = {key: index, cell: day, start: row.dataset.order};
        const clone = row.cloneNode(true);
        clone._day = meta;
        body.append(clone); normalize(body);
        if (sheet.getBoundingClientRect().height > height - 2 && table.querySelectorAll('tr[data-order]').length > 1) {
          clone.remove(); normalize(body);
          if (!body.querySelector('tr[data-order]')) body.remove();
          newPage(); startBody(); body.append(clone); normalize(body);
        }
      });
    });
    const allPages = pages.querySelectorAll('.map-print-page');
    allPages.forEach((page, index) => {
      page.querySelector('.map-print-number').textContent = `${index + 1}/${allPages.length}`;
    });
    const warning = font < minimum - 1e-6;
    let message;
    if (warning) {
      message = single && canUsePages
        ? `1枚に収めると、文字は約 ${font.toFixed(1)}px になり、最小サイズ（${minimum}px）を下回ります。「複数ページ」にすると ${minimum}px 以上で印刷できます。`
        : `列を58pxまで狭めても、文字は約 ${font.toFixed(1)}px になり、最小サイズ（${minimum}px）を下回ります。A3 にするか、横向きにすると大きくなります。`;
    } else {
      message = `印刷時の文字：約 ${font.toFixed(1)}px（列の幅 ${chosenWidth}px${chosenWidth < wantedWidth ? `。文字の最小サイズを守るため、${wantedWidth}px から自動で狭めました` : ''}）`;
    }
    result.textContent = `${message}・${allPages.length}ページ`;
    result.classList.toggle('warn', warning);
    result.dataset.font = font;
    result.dataset.colWidth = chosenWidth;
    result.dataset.pages = allPages.length;
    if (preview) {
      pages.remove();
    } else {
      pages.style.cssText = `--map-col-width:${chosenWidth}px`;
      document.body.classList.add('map-printing-all');
    }
  }
  const pageSize = () => {
    document.getElementById('map-page-size').textContent = `@page { size: ${paper.value} ${orientation.value}; margin: 8mm; }`;
  };
  const updatePreview = () => { if (!printing) { fitDays(content); pageSize(); preparePrint(true); } };
  [paper, orientation, printMode, minFont].forEach(input => input.addEventListener('change', updatePreview));
  minFont.addEventListener('change', () => {
    try { localStorage.setItem('scheduleMapMinFont', minFont.value); } catch (_) { /* optional */ }
  });
  colWidth.addEventListener('mapwidthchange', updatePreview);
  updatePreview();
  window.addEventListener('beforeprint', () => {
    printing = true;
    pageSize();
    preparePrint();
  });
  window.addEventListener('afterprint', () => {
    printing = false;
    document.body.classList.remove('map-printing-all');
    document.querySelector('.map-print-pages')?.remove();
  });
  document.getElementById('map-print').addEventListener('click', () => window.print());
  async function refresh() {
    if (document.hidden || refreshing || printing) return;
    refreshing = true;
    try {
      const url = new URL(window.location.href);
      url.searchParams.set('fragment', '1');
      const response = await fetch(url, {cache: 'no-store', credentials: 'same-origin'});
      if (!response.ok || response.redirected) return;
      const html = await response.text();
      if (document.hidden || printing) return;
      const next = document.createElement('template');
      next.innerHTML = html;
      if (!next.content.querySelector('.progress-map') || !next.content.querySelector('.map-summary')) return;
      const scroll = content.querySelector('.map-scroll');
      const left = scroll.scrollLeft, top = scroll.scrollTop;
      const x = window.scrollX, y = window.scrollY;
      content.replaceChildren(next.content);
      fitDays(content);
      updatePreview();
      const replacement = content.querySelector('.map-scroll');
      replacement.scrollLeft = left; replacement.scrollTop = top;
      window.scrollTo(x, y);
    } catch (_) {
      // Keep the last successful display until the next attempt.
    } finally { refreshing = false; }
  }
  setInterval(refresh, 30000);
  document.addEventListener('visibilitychange', () => { if (!document.hidden) refresh(); });
})();

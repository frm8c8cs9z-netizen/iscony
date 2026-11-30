(() => {
  const content = document.getElementById('map-content');
  const paper = document.getElementById('map-paper');
  const printMode = document.getElementById('map-print-mode');
  const orientation = document.getElementById('map-orientation');
  let refreshing = false;
  let printing = false;
  function fitDays(root) {
    root.querySelectorAll('.map-day[rowspan]').forEach(cell => {
      cell.classList.remove('map-day-horizontal');
      const text = cell.querySelector('.map-day-text');
      if (!text) return;
      text.style.fontSize = '';
      const available = Number(cell.rowSpan) * 26 - 8;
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
  function preparePrint() {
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
    // Measure the actual print DOM offscreen with the same fixed row geometry.
    pages.style.cssText = 'display:block;position:absolute;left:-100000px;top:0';
    document.body.append(pages);
    const measure = source.cloneNode(true);
    measure.classList.add('map-print-table');
    pages.append(measure);
    const tableWidth = measure.getBoundingClientRect().width;
    measure.remove();
    let scale = width / tableWidth;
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
      table.append(source.tHead.cloneNode(true));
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
      const tableHeight = table.getBoundingClientRect().height / scale;
      scale = Math.min(3, width / tableWidth, (height - 1) / tableHeight);
      sheet.style.transform = `scale(${scale})`;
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
    pages.removeAttribute('style');
    document.body.classList.add('map-printing-all');
  }
  const pageSize = () => {
    document.getElementById('map-page-size').textContent = `@page { size: ${paper.value} ${orientation.value}; margin: 8mm; }`;
  };
  paper.addEventListener('change', pageSize);
  orientation.addEventListener('change', pageSize);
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

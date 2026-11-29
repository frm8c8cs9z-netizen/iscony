(() => {
  const content = document.getElementById('map-content');
  const paper = document.getElementById('map-paper');
  const orientation = document.getElementById('map-orientation');
  let refreshing = false;
  const pageSize = () => {
    document.getElementById('map-page-size').textContent = `@page { size: ${paper.value} ${orientation.value}; margin: 10mm; }`;
  };
  paper.addEventListener('change', pageSize);
  orientation.addEventListener('change', pageSize);
  window.addEventListener('beforeprint', () => {
    pageSize();
    content.querySelector('.map-print-time').textContent = `印刷日時 ${new Date().toLocaleString('ja-JP')}`;
  });
  document.getElementById('map-print').addEventListener('click', () => window.print());
  async function refresh() {
    if (document.hidden || refreshing) return;
    refreshing = true;
    try {
      const url = new URL(window.location.href);
      url.searchParams.set('fragment', '1');
      const response = await fetch(url, {cache: 'no-store', credentials: 'same-origin'});
      if (!response.ok || response.redirected) return;
      const html = await response.text();
      if (document.hidden) return;
      const next = document.createElement('template');
      next.innerHTML = html;
      if (!next.content.querySelector('.progress-map') || !next.content.querySelector('.map-summary')) return;
      const scroll = content.querySelector('.map-scroll');
      const left = scroll.scrollLeft, top = scroll.scrollTop;
      const x = window.scrollX, y = window.scrollY;
      content.replaceChildren(next.content);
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

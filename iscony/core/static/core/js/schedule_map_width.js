(() => {
  const input = document.getElementById('map-col-width');
  if (!input) return;
  const key = `scheduleMapColWidth:${input.dataset.tournamentId}`;
  const valid = value => Number.isInteger(Number(value)) && Number(value) >= 58 && Number(value) <= 140 && Number(value) % 2 === 0;
  function apply(value) {
    input.value = valid(value) ? value : 72;
    document.documentElement.style.setProperty('--map-col-width', `${input.value}px`);
    document.getElementById('map-col-width-value').value = `${input.value}px`;
    input.dispatchEvent(new Event('mapwidthchange'));
  }
  try { apply(localStorage.getItem(key)); } catch (_) { apply(72); }
  input.addEventListener('input', () => {
    apply(input.value);
    try { localStorage.setItem(key, input.value); } catch (_) { /* optional */ }
  });
  window.addEventListener('storage', event => { if (event.key === key) apply(event.newValue); });
})();

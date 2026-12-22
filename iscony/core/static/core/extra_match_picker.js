(() => {
    const root = document.getElementById('extra-match-picker');
    if (!root) return;
    const fields = ['schedule_block', 'court', 'order'].map(name => document.getElementById(`id_${name}`));
    const enabled = document.getElementById('id_add_to_schedule');
    const buttons = [...root.querySelectorAll('[data-picker-mode]')];
    const description = document.getElementById('picker-description');
    function refresh() {
        root.hidden = !enabled.checked;
        let selected;
        buttons.forEach(button => {
            const active = [button.dataset.block, button.dataset.court, button.dataset.order].every((value, i) => String(fields[i].value) === value);
            button.setAttribute('aria-pressed', String(active));
            button.closest('td')?.classList.toggle('picker-selected', active);
            if (active) selected = button;
        });
        root.querySelectorAll('td[data-picker-block]').forEach(cell => {
            cell.classList.toggle('picker-shift', Boolean(selected && selected.dataset.pickerMode === 'insert' && cell.dataset.pickerBlock === selected.dataset.block && cell.dataset.pickerCourt === selected.dataset.court && Number(cell.dataset.pickerOrder) >= Number(selected.dataset.order) && cell.classList.contains('map-match')));
        });
        description.textContent = enabled.checked && selected ? selected.dataset.description : '';
    }
    buttons.forEach(button => button.addEventListener('click', () => {
        [button.dataset.block, button.dataset.court, button.dataset.order].forEach((value, i) => { fields[i].value = value; });
        refresh();
    }));
    fields.forEach(field => field.addEventListener('input', refresh));
    enabled.addEventListener('change', refresh);
    refresh();
})();

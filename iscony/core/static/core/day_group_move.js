"use strict";
(() => {
    const choices = [...document.querySelectorAll(".day-swap-choice")];
    const button = document.getElementById("day-swap-button");
    const message = document.getElementById("day-swap-message");
    const bar = document.getElementById("day-swapbar");
    if (!button || !message || !bar) return;
    const updateSpacing = () => {
        document.body.style.setProperty("--day-swapbar-height", `${bar.getBoundingClientRect().height}px`);
    };
    const update = () => {
        const selected = choices.filter(choice => choice.checked);
        const same = selected.length === 2 && selected[0].dataset.group === selected[1].dataset.group;
        bar.hidden = selected.length === 0;
        document.body.classList.toggle("day-swap-active", !bar.hidden);
        button.disabled = selected.length !== 2 || same;
        message.textContent = selected.length > 2 ? "2組だけ選んでください。3組以上は入れ替えられません。" :
            same ? "同じグループの2組は入れ替えられません。" :
            selected.length === 2 ? `${selected[0].dataset.number}番 と ${selected[1].dataset.number}番 を入れ替えます。` :
            `入れ替える2組を選んでください(${selected.length}/2)。`;
        updateSpacing();
    };
    window.addEventListener("resize", updateSpacing);
    if (window.ResizeObserver) new ResizeObserver(updateSpacing).observe(bar);
    choices.forEach(choice => choice.addEventListener("change", update));
    update();
})();

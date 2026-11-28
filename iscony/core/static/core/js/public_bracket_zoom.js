(() => {
    "use strict";
    if (!window.CSS || !CSS.supports("zoom", "1")) return;
    const media = window.matchMedia("(max-width: 640px)");
    const renders = [];
    document.querySelectorAll(".public-bracket-panel").forEach((panel) => {
        const wrapper = panel.querySelector(".svg-bracket-wrap, .table-wrapper");
        const content = wrapper.querySelector("svg, .round-robin-table");
        const controls = panel.querySelector(".public-bracket-zoom");
        if (!content || !controls) return;
        const out = controls.querySelector('[data-zoom="out"]');
        const increase = controls.querySelector('[data-zoom="in"]');
        let zoom = 1;
        let userAdjusted = false;
        let pinch = null;
        let gesture = null;
        const padding = () => {
            const style = getComputedStyle(wrapper);
            return {left: parseFloat(style.paddingLeft) || 0,
                top: parseFloat(style.paddingTop) || 0,
                right: parseFloat(style.paddingRight) || 0};
        };
        function fitZoom() {
            const inset = padding();
            const width = content.getBoundingClientRect().width / (parseFloat(content.style.zoom) || 1);
            // 小さい表は100%まで。大きい表でも20%を下限にする。
            return Math.max(0.2, Math.min(1,
                (wrapper.clientWidth - inset.left - inset.right) / width));
        }
        function applyZoom(value, anchor = null, preserveAnchor = true) {
            if (!media.matches) return;
            const next = Math.max(fitZoom(), Math.min(1.5, value));
            const rect = wrapper.getBoundingClientRect();
            const inset = padding();
            const x = anchor ? anchor.clientX - rect.left - wrapper.clientLeft
                : wrapper.clientWidth / 2;
            const y = anchor ? anchor.clientY - rect.top - wrapper.clientTop
                : Math.max(0, Math.min(rect.bottom, window.innerHeight) - Math.max(rect.top, 0)) / 2
                    + Math.max(0, -rect.top);
            const left = (wrapper.scrollLeft + x - inset.left) * next / zoom - x + inset.left;
            // 枠は縦に伸びるため、縦方向の中心はページのスクロールで保つ。
            const shiftY = (y - inset.top) * (next / zoom - 1);
            content.style.zoom = String(next);
            wrapper.scrollLeft = left;
            if (preserveAnchor) window.scrollBy(0, shiftY);
            zoom = next;
            controls.querySelector("output").textContent = `${Math.round(zoom * 100)}%`;
            out.disabled = zoom <= fitZoom() + 0.001;
            increase.disabled = zoom >= 1.5;
        }
        function render() {
            pinch = null;
            gesture = null;
            controls.hidden = !media.matches;
            if (media.matches) {
                wrapper.setAttribute("data-zoom-active", "");
                applyZoom(userAdjusted ? zoom : fitZoom(), null, false);
            } else {
                content.style.removeProperty("zoom");
                wrapper.removeAttribute("data-zoom-active");
                controls.querySelector("output").textContent = "100%";
            }
        }
        controls.querySelectorAll("button").forEach((button) => {
            button.addEventListener("click", () => {
                const action = button.dataset.zoom;
                userAdjusted = action !== "fit";
                applyZoom(action === "fit" ? fitZoom() : zoom * (action === "in" ? 1.25 : 0.8));
            });
        });
        const distance = (touches) => Math.hypot(touches[1].clientX - touches[0].clientX,
            touches[1].clientY - touches[0].clientY);
        const center = (touches) => ({clientX: (touches[0].clientX + touches[1].clientX) / 2,
            clientY: (touches[0].clientY + touches[1].clientY) / 2});
        wrapper.addEventListener("touchstart", (event) => {
            if (!media.matches || event.touches.length !== 2) { pinch = null; return; }
            event.preventDefault();
            pinch = {distance: distance(event.touches), zoom, anchor: center(event.touches)};
        }, {passive: false});
        wrapper.addEventListener("touchmove", (event) => {
            if (!media.matches || event.touches.length !== 2 || !pinch) return;
            event.preventDefault();
            if (pinch.distance > 0) {
                userAdjusted = true;
                applyZoom(pinch.zoom * distance(event.touches) / pinch.distance, pinch.anchor);
            }
        }, {passive: false});
        const endPinch = () => { pinch = null; };
        wrapper.addEventListener("touchend", endPinch);
        wrapper.addEventListener("touchcancel", endPinch);
        wrapper.addEventListener("gesturestart", (event) => {
            if (!media.matches) return;
            event.preventDefault();
            gesture = {zoom, anchor: {clientX: event.clientX, clientY: event.clientY}};
        }, {passive: false});
        wrapper.addEventListener("gesturechange", (event) => {
            if (!media.matches) return;
            event.preventDefault();
            // Touch Eventsと同時に届く場合は二重に適用しない。
            if (gesture && !pinch && Number.isFinite(event.scale)) {
                userAdjusted = true;
                applyZoom(gesture.zoom * event.scale, gesture.anchor);
            }
        }, {passive: false});
        wrapper.addEventListener("gestureend", () => { gesture = null; });
        renders.push(render);
        // League layout finishes on DOMContentLoaded and once fonts are ready.
        // Measure after those shared layout passes, without changing their code.
        document.addEventListener("DOMContentLoaded", render);
        if (document.fonts) document.fonts.ready.then(render);
        if (content.matches(".round-robin-table")) {
            content.style.setProperty("--rr-columns", content.rows[0].cells.length - 2);
        }
        render();
    });
    window.addEventListener("resize", () => renders.forEach(render => render()));
    media.addEventListener("change", () => {
        // Rebuild the shared script's intrinsic desktop widths after leaving
        // compact mobile CSS. Measure unscaled content on both breakpoints.
        document.querySelectorAll(".public-bracket-panel svg, .public-league-panel .round-robin-table")
            .forEach(content => content.style.removeProperty("zoom"));
        if (window.isconyAlignRoundRobinTables) window.isconyAlignRoundRobinTables();
        renders.forEach(render => render());
    });
})();

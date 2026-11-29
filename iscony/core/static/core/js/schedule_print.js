/* One measured DOM page per sheet, court groups first, then whole order rows. */
(function () {
    "use strict";
    const root = document.getElementById("schedule-print");
    const pages = document.getElementById("print-pages");
    const source = document.querySelector("#print-sources table");
    const controls = {};
    ["paper", "orientation", "courts", "score"].forEach(key => {
        controls[key] = document.getElementById("print-" + key);
        controls[key].addEventListener("change", update);
    });
    document.getElementById("print-block").addEventListener("change", event => {
        const url = new URL(window.location.href);
        url.searchParams.set("block", event.target.value);
        window.location.assign(url);
    });
    function page(title) {
        const node = document.getElementById("print-page-template").content.firstElementChild.cloneNode(true);
        node.querySelector(".print-bracket-title").textContent = title;
        node.querySelector(".print-page-number").textContent = "99/99";
        pages.append(node);
        return node;
    }
    function fitOrganizations() {
        pages.querySelectorAll(".schedule-print-organization").forEach(line => {
            const pairFont = parseFloat(getComputedStyle(line.parentElement).fontSize);
            const base = pairFont * 0.8;
            const minimum = Math.max(6, pairFont * 0.55);
            // Freeze the line box before reducing only the glyph size.
            line.style.height = (base * 1.25) + "px";
            line.style.lineHeight = (base * 1.25) + "px";
            let size = base;
            line.style.fontSize = size + "px";
            while (line.scrollWidth > line.clientWidth && size > minimum) {
                size = Math.max(minimum, size - 0.25);
                line.style.fontSize = size + "px";
            }
        });
    }
    function update() {
        const paper = controls.paper.value;
        const orientation = controls.orientation.value;
        // Same printable dimensions and 8mm margins as Stage printing.
        const dimensions = paper === "A3" ? [281, 404] : [194, 281];
        if (orientation === "landscape") dimensions.reverse();
        pages.style.setProperty("--page-width", dimensions[0] + "mm");
        pages.style.setProperty("--page-height", dimensions[1] + "mm");
        document.getElementById("stage-print-page").textContent = "@page { size: " + paper + " " + orientation + "; margin: 8mm; }";
        root.classList.toggle("hide-scores", controls.score.value === "0");
        pages.replaceChildren();
        const heads = Array.from(source.tHead.rows[0].cells).slice(1);
        const rows = Array.from(source.tBodies[0].rows);
        const count = Number(controls.courts.value);
        // A uniform font derived from the narrowest (full court-group) cell.
        // 9px is the floor; ellipses handle names beyond the available width.
        const width = dimensions[0] * 96 / 25.4;
        const font = Math.max(9, Math.min(18, width / (Math.min(count, heads.length) * 12 + 4)));
        pages.style.setProperty("--schedule-font-size", font + "px");
        pages.dataset.fontSize = font.toFixed(3);
        pages.dataset.scale = (font / 14).toFixed(3);
        if (!heads.length) {
            page(pages.dataset.blockName || "進行表").querySelector(".print-page-body").textContent = "試合がありません。";
        } else for (let start = 0; start < heads.length; start += count) {
            const group = heads.slice(start, start + count);
            const title = pages.dataset.blockName + " / " + group[0].textContent.trim() + "〜" + group[group.length - 1].textContent.trim();
            let node, table, tbody;
            function next() {
                node = page(title);
                table = document.createElement("table");
                table.className = "schedule-print-table";
                const thead = table.createTHead();
                const tr = thead.insertRow();
                tr.append(source.tHead.rows[0].cells[0].cloneNode(true), ...group.map(h => h.cloneNode(true)));
                tbody = table.createTBody();
                node.querySelector(".print-page-body").append(table);
                node.dataset.courts = group.map(h => h.dataset.courtName).join(",");
            }
            next();
            rows.forEach(row => {
                const tr = document.createElement("tr");
                tr.dataset.order = row.dataset.order;
                tr.append(row.cells[0].cloneNode(true), ...Array.from(row.cells).slice(start + 1, start + 1 + count).map(cell => cell.cloneNode(true)));
                tbody.append(tr);
                // Measure actual rendered heights, including header and borders.
                if (tbody.rows.length > 1 && table.getBoundingClientRect().height > node.querySelector(".print-page-body").getBoundingClientRect().height - 1) {
                    tr.remove();
                    next();
                    tbody.append(tr);
                }
            });
        }
        Array.from(pages.children).forEach((node, index) => {
            node.querySelector(".print-page-number").textContent = (index + 1) + "/" + pages.children.length;
        });
        fitOrganizations();
    }
    document.getElementById("print-button").addEventListener("click", () => window.print());
    window.addEventListener("beforeprint", update);
    window.addEventListener("afterprint", update);
    window.addEventListener("resize", update);
    if (document.fonts) document.fonts.ready.then(update);
    update();
})();

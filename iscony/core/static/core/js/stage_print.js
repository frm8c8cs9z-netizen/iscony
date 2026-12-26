/* Read-only print layout: one DOM page per physical sheet. */
(function () {
    "use strict";
    const pages = document.getElementById("print-pages");
    const sources = document.getElementById("print-sources");
    const controls = {};
    ["paper", "orientation", "columns", "content", "winner-placement", "repeat-header", "frame"].forEach(key => {
        controls[key] = document.getElementById("print-" + key);
        if (controls[key]) controls[key].addEventListener("change", update);
    });

    function page(title = "") {
        const node = document.getElementById("print-page-template").content.firstElementChild.cloneNode(true);
        node.querySelector(".print-bracket-title").textContent = title;
        node.querySelector(".print-header").hidden = pages.children.length > 0 && !controls["repeat-header"].checked;
        // Reserve the number's height before measuring the body.
        const bound = Math.max(1, sources.querySelectorAll(".league-print-group, .print-diagram").length);
        node.querySelector(".print-page-number").textContent = bound + "/" + bound;
        pages.append(node);
        return node.querySelector(".print-page-body");
    }

    const combined = !!document.querySelector('[data-category-print]');
    let activeSource = sources;
    let stageOptions = {};
    let cursor;
    let previousFont = null;

    // One cursor owns sheet boundaries, row starts and the remaining height.
    class PageCursor {
        constructor() { this.body = null; this.rows = []; this.heading = ""; }
        nextPage() {
            this.body = page();
            if (!combined && activeSource.dataset.stageType === "tournament") this.body.classList.add("print-tournament-body");
            this.shelf = document.createElement("div");
            this.shelf.className = "print-tournament-shelf";
            if (combined || activeSource.dataset.stageType === "league") this.shelf.style.width = "100%";
            this.body.append(this.shelf);
            this.rows = [];
        }
        begin(source, options) {
            activeSource = source;
            stageOptions = options;
            if (!options.continue) this.body = null;
            this.newRow = true;
            this.heading = combined ? source.dataset.stageName : "";
        }
        headingNode() {
            const heading = document.createElement("h3");
            heading.className = "print-stage-heading";
            heading.textContent = this.heading;
            return heading;
        }
        usedHeight() {
            return this.rows.reduce((sum, row) => sum + row.height, 0) + this.gap() * Math.max(0, this.rows.length - 1);
        }
        gap() { return parseFloat(getComputedStyle(this.shelf).rowGap); }
        place(stack, width, height, isolated = false, fullRow = false) {
            if (!this.body) this.nextPage();
            if (isolated && this.rows.length) this.nextPage();
            let last = this.rows[this.rows.length - 1];
            const used = this.usedHeight(), gap = this.gap();
            if (!this.newRow && !isolated && !fullRow && last && !last.fullRow &&
                last.width + gap + width <= this.body.clientWidth + .5 &&
                used + Math.max(0, height - last.height) <= this.body.clientHeight + .5) {
                last.content.append(stack);
                last.width += gap + width;
                last.height = Math.max(last.height, height + last.headingHeight);
            } else {
                const node = document.createElement("div");
                let headingHeight = 0;
                if (this.heading) {
                    const heading = this.headingNode();
                    node.append(heading);
                    this.shelf.append(node);
                    headingHeight = heading.getBoundingClientRect().height + parseFloat(getComputedStyle(heading).marginBottom);
                    node.remove();
                }
                if (this.rows.length && used + gap + height + headingHeight > this.body.clientHeight + .5) this.nextPage();
                const content = document.createElement("div");
                content.className = "print-tournament-row";
                if (fullRow) content.style.display = "block";
                content.append(stack);
                node.append(content);
                this.shelf.append(node);
                this.rows.push({node, content, width, height: height + headingHeight, headingHeight, fullRow});
                this.heading = "";
            }
            this.newRow = fullRow;
            if (isolated) this.body = null;
        }
        measure() {
            const body = page();
            const heading = this.heading ? this.headingNode() : null;
            if (heading) body.append(heading);
            const reserve = heading ? heading.getBoundingClientRect().height + parseFloat(getComputedStyle(heading).marginBottom) : 0;
            return {body, width: body.clientWidth, height: body.clientHeight - reserve};
        }
    }

    function league() {
        const grid = activeSource.querySelector('[data-content="' + (controls.content ? controls.content.value : "league") + '"]');
        const probe = cursor.measure();
        let body = probe.body;
        const groups = Array.from(grid.querySelectorAll(".league-print-group"), group => group.cloneNode(true));
        if (!groups.length) {
            const message = document.createElement("p");
            message.textContent = grid.textContent.trim();
            body.append(message);
            const height = message.getBoundingClientRect().height;
            body.closest(".print-page").remove();
            cursor.place(message, probe.width, height, false, true);
            previousFont = 12;
            return;
        }
        const columns = Number(stageOptions.columns);
        const rows = [];
        for (let i = 0; i < groups.length; i += columns) {
            const row = document.createElement("div");
            row.className = "print-league-row";
            row.style.setProperty("--columns", columns);
            row.append(...groups.slice(i, i + columns));
            rows.push(row);
            body.append(row);
        }
        const bodyHeight = probe.height;
        // Preserve the Stage-wide font size derived from intrinsic table widths.
        let size = 12;
        groups.forEach(group => { group.style.fontSize = size + "px"; });
        window.isconyAlignRoundRobinTables(pages);
        let ratio = Infinity;
        groups.forEach(group => {
            const style = getComputedStyle(group);
            const width = group.clientWidth - parseFloat(style.paddingLeft) - parseFloat(style.paddingRight);
            group.querySelectorAll(".round-robin-table").forEach(table => {
                ratio = Math.min(ratio, width / table.getBoundingClientRect().width);
            });
        });
        if (Number.isFinite(ratio)) size = Math.max(2, Math.min(28, size * ratio));
        for (let pass = 0; pass < 12; pass++) {
            groups.forEach(group => { group.style.fontSize = size + "px"; });
            window.isconyAlignRoundRobinTables(pages);
            let correction = 1;
            groups.forEach(group => {
                const style = getComputedStyle(group);
                const width = group.clientWidth - parseFloat(style.paddingLeft) - parseFloat(style.paddingRight);
                group.querySelectorAll("table").forEach(table => {
                    correction = Math.min(correction, width / table.getBoundingClientRect().width);
                });
                correction = Math.min(correction, bodyHeight / group.getBoundingClientRect().height);
            });
            if (correction >= 0.999) break;
            size *= correction * 0.99;
        }
        groups.forEach(group => { group.style.fontSize = size + "px"; });
        window.isconyAlignRoundRobinTables(pages);
        rows.forEach(row => row.remove());
        const measuredRows = rows.map(row => {
            body.append(row);
            return {row, height: row.getBoundingClientRect().height};
        });
        // Remove the probe before creating sheets so the first real header is always shown.
        body.closest(".print-page").remove();
        measuredRows.forEach(({row, height}) => {
            row.style.marginBottom = "0";
            cursor.place(row, probe.width, height, false, true);
        });
        previousFont = size;
    }

    function tournament() {
        const brackets = activeSource.querySelectorAll("[data-bracket-name]");
        if (!brackets.length) {
            const message = document.createElement("p");
            message.textContent = "トーナメント表がありません。";
            cursor.place(message, 0, 24, false, true);
            previousFont = previousFont || 14;
            return;
        }
        // Measure every page unit against the first (fully headed) page.
        // Later pages can have more space when their header is hidden.
        const measurement = cursor.measure();
        const probe = measurement.body;
        probe.classList.add("print-tournament-body");
        const bodyWidth = measurement.width;
        const bodyHeight = measurement.height;
        const units = [];
        brackets.forEach(bracket => {
            const plans = [];
            bracket.querySelectorAll(".print-diagram").forEach(diagram => {
                if (diagram.dataset.splitRole === "winner" && stageOptions.winnerPlacement === "together" && plans.length) {
                    plans[plans.length - 1].push(diagram);
                } else plans.push([diagram]);
            });
            if (!plans.length) {
                const stack = document.createElement("div");
                stack.className = "print-diagrams";
                stack.dataset.pageUnit = "packable";
                const heading = document.createElement("h3");
                heading.textContent = bracket.dataset.bracketName;
                heading.style.maxWidth = bodyWidth + "px";
                const message = document.createElement("p");
                const comment = bracket.querySelector(".hq-comment");
                message.textContent = comment ? "対戦表がありません。" : bracket.textContent.trim();
                const diagram = document.createElement("div");
                diagram.className = "print-diagram";
                diagram.append(heading, message);
                if (comment) diagram.append(comment.cloneNode(true));
                stack.append(diagram);
                units.push({stack, isolated: false, svgs: [], scale: Infinity});
            }
            plans.forEach(plan => {
                const stack = document.createElement("div");
                stack.className = "print-diagrams";
                const isolated = plan.some(source => source.dataset.splitRole === "block");
                stack.dataset.pageUnit = isolated ? "split-block" : "packable";
                probe.append(stack);
                let width = 0;
                let height = 0;
                let headingsHeight = 0;
                const svgs = [];
                plan.forEach(source => {
                    const diagram = source.cloneNode(true);
                    stack.append(diagram);
                    const heading = diagram.querySelector("h3");
                    heading.style.maxWidth = bodyWidth + "px";
                    const svg = diagram.querySelector("svg");
                    const box = svg.viewBox.baseVal;
                    width = Math.max(width, box.width);
                    height += box.height;
                    headingsHeight += heading.getBoundingClientRect().height + parseFloat(getComputedStyle(heading).marginBottom);
                    const comment = diagram.querySelector(".hq-comment");
                    if (comment) {
                        comment.style.maxWidth = bodyWidth + "px";
                        const style = getComputedStyle(comment);
                        headingsHeight += comment.getBoundingClientRect().height + parseFloat(style.marginTop) + parseFloat(style.marginBottom);
                    }
                    svgs.push({svg, width: box.width, height: box.height});
                });
                const gap = parseFloat(getComputedStyle(stack).rowGap) * (plan.length - 1);
                units.push({stack, isolated, svgs, scale: Math.min(bodyWidth / width, (bodyHeight - headingsHeight - gap) / height)});
                stack.remove();
            });
        });
        // Use the page count at native size (or the fit limit when smaller)
        // as the budget, then enlarge all units together within that budget.
        const fitScale = Math.min(...units.map(unit => unit.scale));
        // SVG font sizes are in viewBox units; compare their printed size.
        let nameFont = 14;
        const sample = units.flatMap(unit => unit.svgs).find(item => item.svg.querySelector(".entry-text"));
        if (sample) {
            const owner = units.find(unit => unit.svgs.includes(sample));
            probe.append(owner.stack);
            nameFont = parseFloat(getComputedStyle(sample.svg.querySelector(".entry-text")).fontSize);
            owner.stack.remove();
        }
        probe.closest(".print-page").remove();
        const stageHeading = cursor.heading;
        function layout(scale, reset = true) {
            units.forEach(unit => unit.svgs.forEach(({svg, width, height}) => {
                svg.setAttribute("width", width * scale);
                svg.setAttribute("height", height * scale);
                svg.style.width = width * scale + "px";
                svg.style.height = height * scale + "px";
            }));
            if (reset) {
                pages.replaceChildren();
                cursor = new PageCursor();
                cursor.heading = stageHeading;
                cursor.newRow = true;
            }
            units.forEach(({stack, isolated}) => {
                // Measure in a full sheet, independent of the remaining space.
                const measure = cursor.measure();
                measure.body.append(stack);
                const width = stack.getBoundingClientRect().width;
                const height = stack.getBoundingClientRect().height;
                stack.remove();
                measure.body.closest(".print-page").remove();
                cursor.place(stack, width, height, isolated);
            });
            return pages.children.length;
        }
        if (previousFont !== null) {
            const scale = Math.min(fitScale, previousFont / nameFont);
            layout(scale, false);
            previousFont = nameFont * scale;
            return;
        }
        let scale = Math.min(1, fitScale);
        const budget = layout(scale);
        if (Number.isFinite(fitScale) && fitScale > scale) {
            if (layout(fitScale) <= budget) {
                scale = fitScale;
            } else {
                let upper = fitScale;
                for (let pass = 0; pass < 24; pass++) {
                    const candidate = (scale + upper) / 2;
                    if (layout(candidate) <= budget) scale = candidate;
                    else upper = candidate;
                }
            }
            layout(scale);
        }
        previousFont = nameFont * scale;
    }

    function update() {
        const paper = controls.paper.value;
        const orientation = controls.orientation.value;
        const dimensions = paper === "A3" ? [281, 404] : [194, 281];
        if (orientation === "landscape") dimensions.reverse();
        pages.style.setProperty("--page-width", dimensions[0] + "mm");
        pages.style.setProperty("--page-height", dimensions[1] + "mm");
        document.getElementById("stage-print-page").textContent = "@page { size: " + paper + " " + orientation + "; margin: 8mm; }";
        pages.replaceChildren();
        pages.classList.toggle("print-no-league-frame", !!controls.frame && !controls.frame.checked);
        cursor = new PageCursor();
        previousFont = null;
        const stageSources = combined ? [...sources.querySelectorAll("[data-print-stage]")] : [sources];
        let selectedIndex = 0;
        stageSources.forEach(source => {
            const fieldset = document.querySelector('[data-stage-control="' + source.dataset.stageId + '"]');
            const setting = key => fieldset && fieldset.querySelector('[data-setting="' + key + '"]');
            if (fieldset) setting("continue").disabled = !setting("selected").checked || selectedIndex === 0;
            if (fieldset && !setting("selected").checked) return;
            cursor.begin(source, {
                continue: selectedIndex > 0 && setting("continue").checked,
                columns: fieldset ? setting("columns")?.value : controls.columns?.value,
                winnerPlacement: fieldset ? (setting("winner-placement")?.value || "separate") : controls["winner-placement"]?.value,
            });
            if (source.dataset.stageType === "league") league(); else tournament();
            selectedIndex++;
        });
        const total = pages.children.length;
        Array.from(pages.children).forEach((node, index) => {
            node.querySelector(".print-page-number").textContent = (index + 1) + "/" + total;
        });
    }
    let saveQueue = Promise.resolve();
    function save(data, label) {
        const form = document.getElementById("print-settings");
        if (!form) return;
        saveQueue = saveQueue.then(async () => {
            const status = document.getElementById("print-save-status");
            try {
                const response = await fetch(form.dataset.url, {
                    method: "POST", headers: {"Content-Type": "application/json", "X-CSRFToken": form.querySelector("[name=csrfmiddlewaretoken]").value},
                    body: JSON.stringify(data),
                });
                if (!response.ok) throw new Error("save failed");
                status.textContent = label + "を保存しました。";
            } catch (_) { status.textContent = label + "を保存できませんでした。印刷は続けられます。"; }
        });
    }
    ["paper", "orientation", "columns"].forEach(key => {
        controls[key]?.addEventListener("change", () => {
            const data = {[key]: key === "columns" ? Number(controls[key].value) : controls[key].value};
            if (key === "columns") data.stage_id = Number(sources.dataset.stageId);
            save(data, {paper: "用紙", orientation: "向き", columns: "1行に並べる数"}[key]);
        });
    });
    document.querySelectorAll("[data-stage-control] [data-setting]").forEach(input => {
        input.addEventListener("change", () => {
            update();
            const key = input.dataset.setting;
            if (key === "columns" || key === "continue") save({
                stage_id: Number(input.closest("[data-stage-control]").dataset.stageControl),
                [key]: key === "columns" ? Number(input.value) : input.checked,
            }, key === "columns" ? "1行に並べる数" : "続けて印刷する設定");
        });
    });
    document.getElementById("print-button").addEventListener("click", () => window.print());
    window.addEventListener("beforeprint", update);
    window.addEventListener("afterprint", update);
    window.addEventListener("resize", update);
    if (document.fonts) document.fonts.ready.then(update);
    update();
})();

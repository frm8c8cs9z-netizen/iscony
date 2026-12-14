/* The form validates sizes before choosing whether to keep existing assignments. */
function canKeepLeagueGroupSizes(sizes, pairCount, groupCount, initialSizes, initialPairCount) {
    return sizes.length === groupCount
        && sizes.every(size => Number.isInteger(size) && size >= 3)
        && Math.max(...sizes) - Math.min(...sizes) <= 1
        && sizes.reduce((total, size) => total + size, 0) === pairCount
        && (pairCount !== initialPairCount || JSON.stringify(sizes) !== JSON.stringify(initialSizes));
}

/* League-only group-size confirmation; submission uses the form's deferred requestSubmit. */
function chooseLeagueGroupChange(sizes) {
    const dialog = document.getElementById("league-group-change-dialog");
    const impact = JSON.parse(document.getElementById("league-group-change-impact").textContent);
    const removed = [], sources = [], referees = [];
    const scheduleIds = new Set();
    impact.forEach((group, index) => {
        const delta = sizes[index] - group.size;
        if (delta >= 0) return;
        group.entries.slice(delta).forEach(entry => {
            removed.push(`${group.name}: ${entry.label}`);
            entry.schedule_ids.forEach(id => scheduleIds.add(id));
        });
        group.sources.filter(source => source.rank > sizes[index]).forEach(source => sources.push(source.label));
        group.referees.filter(referee => referee.rank > sizes[index]).forEach(referee => referees.push(referee));
    });
    const remainingReferees = referees.filter(referee => !scheduleIds.has(referee.id));
    document.getElementById("league-group-change-summary").textContent = [
        "未割り付けに戻る枠:\n" + (removed.join("\n") || "なし"),
        `消える日程(コートの割り付け): ${scheduleIds.size}件`,
        `後のStageで外れる進出元: ${sources.length}件\n` + (sources.join("\n") || "なし"),
        `外れる審判の指定: ${remainingReferees.length}件\n` + (remainingReferees.map(referee => referee.label).join("\n") || "なし"),
    ].join("\n\n");
    return new Promise(resolve => {
        function finish(mode) {
            dialog.removeEventListener("click", click);
            dialog.removeEventListener("close", close);
            dialog.close();
            resolve(mode);
        }
        function click(event) {
            const mode = event.target.dataset.leagueGroupMode;
            if (mode) finish(mode === "cancel" ? null : mode);
        }
        function close() { finish(null); }
        dialog.addEventListener("click", click);
        dialog.addEventListener("close", close);
        dialog.showModal();
        dialog.querySelector('[data-league-group-mode="keep"]').focus();
    });
}

/* Keep the current order; among equal sizes, change the last group first. */
function adjustLeagueGroupSizes(sizes, pairCount, groupCount) {
    if (!groupCount || sizes.length !== groupCount) {
        return {error: "グループ数と組数の数を揃えてから、もう一度押してください。"};
    }
    if (!sizes.every(size => Number.isSafeInteger(size) && size >= 3)
        || Math.max(...sizes) - Math.min(...sizes) > 1) {
        return {error: "各グループ3組以上、組数の差が1以内の内訳にしてから、もう一度押してください。"};
    }
    if (!Number.isSafeInteger(pairCount) || pairCount < groupCount * 3) {
        return {error: "今のグループ数では各グループ3組以上にできません。グループ数を見直してください。"};
    }
    const adjusted = sizes.slice();
    let delta = pairCount - adjusted.reduce((sum, size) => sum + size, 0);
    while (delta !== 0) {
        const increasing = delta > 0;
        const size = increasing ? Math.min(...adjusted) : Math.max(...adjusted);
        const index = adjusted.lastIndexOf(size);
        adjusted[index] += increasing ? 1 : -1;
        delta += increasing ? -1 : 1;
    }
    return {sizes: adjusted};
}

function leagueGroupSizesSubmissionError(sizes, pairCount, groupCount) {
    if (sizes.some(size => !Number.isSafeInteger(size) || size <= 0)) {
        return "組数は1以上の整数で入力してください。";
    }
    if (sizes.length !== groupCount) {
        return `組数の数(${sizes.length})がグループ数(${groupCount})と合いません。`;
    }
    const total = sizes.reduce((sum, size) => sum + size, 0);
    if (total !== pairCount) {
        return `組数の合計(${total})が参加ペア数(${pairCount})と合いません。`;
    }
    return "";
}

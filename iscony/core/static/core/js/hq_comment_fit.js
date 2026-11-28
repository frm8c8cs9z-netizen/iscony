(() => {
    'use strict';

    const comments = document.querySelectorAll('.hq-comment');
    if (!comments.length) return;

    const viewport = window.visualViewport;
    let timer;

    function fitComments() {
        const visibleWidth = viewport ? viewport.width : window.innerWidth;
        comments.forEach(comment => {
            const minimum = parseFloat(getComputedStyle(comment).getPropertyValue('--hq-comment-min-width')) || 570;
            // Keep the original left edge and cap the border box at its parent width.
            comment.style.maxWidth = `min(100%, ${Math.max(minimum, visibleWidth - 16)}px)`;
        });
    }

    function scheduleFit() {
        window.clearTimeout(timer);
        timer = window.setTimeout(fitComments, 200);
    }

    fitComments();
    window.addEventListener('resize', scheduleFit);
    if (viewport) viewport.addEventListener('resize', scheduleFit);
})();

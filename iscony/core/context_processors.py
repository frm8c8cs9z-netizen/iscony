"""Environment indicators shared by operator and public HTML pages."""

import re

from django.conf import settings


def environment_badge(request):
    label = settings.ISCONY_ENVIRONMENT_LABEL.strip()
    color = settings.ISCONY_ENVIRONMENT_COLOR
    if not isinstance(color, str) or not re.fullmatch(r"#[0-9A-Fa-f]{3}([0-9A-Fa-f]{3})?", color):
        color = "#c0392b"
    return {
        "environment_label": label,
        "environment_color": color,
        # CSS strings use hex escapes, not HTML/JavaScript escaping. Encode all
        # characters so quotes, newlines and </style> cannot escape @page content.
        "environment_print_label": "".join(f"\\{ord(char):x} " for char in label),
    }


def hq_worker_navigation(request):
    from django.urls import reverse
    from .hq_worker_access import worker_can_use
    from .middleware import PUBLIC_URLS
    worker = getattr(request, "hq_worker", None)
    # Public responses are shared by the short-lived page cache. Never put
    # operator identity, private tournament links or CSRF forms in that cache.
    name = getattr(getattr(request, "resolver_match", None), "url_name", None)
    if worker is None or name in PUBLIC_URLS:
        return {}
    links = [
        {"label": label, "url": reverse(name, args=[worker.tournament.code])}
        for key, name, label in (
            ("result_input", "result_input_select", "試合選択"),
            ("result_input", "reception_match_search", "QR/キー検索"),
            ("view", "schedule_view", "進行表"),
            ("view", "tournament_detail", "カテゴリ"),
            ("score_sheet", "bulk_score_sheet_select", "採点票の印刷"),
            ("day_change", "day_player_change_category_select", "選手変更"),
            ("day_change", "day_addition_category_select", "当日の追加・組み替え"),
        ) if worker_can_use(worker, name)
    ]
    if worker_can_use(worker, "schedule_block_detail"):
        links.extend({"label": f"配置：{block.name}", "url": reverse("schedule_block_detail", args=[worker.tournament.code, block.pk])}
                     for block in worker.tournament.scheduleblock_set.order_by("display_order", "pk"))
    return {"hq_worker": worker, "hq_worker_links": links}

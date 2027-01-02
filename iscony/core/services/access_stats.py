"""公開アクセスの独立した記録処理。個々の閲覧履歴やCookie原文は保存しない。"""
import hashlib
import hmac
import logging
import secrets
from collections import defaultdict
from datetime import timedelta
from decimal import Decimal

from django.conf import settings
from django.db import connections, router, transaction
from django.db.models import Count, Q, Sum
from django.utils import timezone

from ..models import Category, PublicAccessCount, PublicAccessDevice, Tournament

logger = logging.getLogger(__name__)
COOKIE_NAME = "iscony_vid"
COOKIE_MAX_AGE = 365 * 24 * 60 * 60
SHARED_PREVIEW_AGENTS = (
    "facebookexternalhit", "twitterbot", "slackbot-linkexpanding", "discordbot",
    "whatsapp", "telegrambot", "line/",
)
MACHINE_AGENTS = ("bot", "spider", "crawl")
PAGE_TYPES = {
    "public_tournament_detail": "top",
    "public_category_results_id_token": "category",
    "public_category_results_token": "category",
    "public_schedule_view_token": "schedule",
}


def device_hash(tournament_id, value):
    return hmac.new(settings.SECRET_KEY.encode(),
                    f"iscony-public-device:{tournament_id}:{value}".encode(),
                    hashlib.sha256).hexdigest()


def increment_count(tournament_id, page_type, category_number, category_name, moment, kind, *, using):
    # category_number=0 avoids NULL's distinctness in a normal PostgreSQL unique index.
    table = connections[using].ops.quote_name(PublicAccessCount._meta.db_table)
    with connections[using].cursor() as cursor:
        cursor.execute(f"""
            INSERT INTO {table}
                (tournament_id, page_type, category_number, category_name, date, hour, kind, count)
            VALUES (%s, %s, %s, %s, %s, %s, %s, 1)
            ON CONFLICT (tournament_id, page_type, category_number, category_name, date, hour, kind)
            DO UPDATE SET count = {table}.count + 1
        """, [tournament_id, page_type, category_number, category_name, moment.date(), moment.hour, kind])


def record_response(request, response):
    match = getattr(request, "resolver_match", None)
    page_type = PAGE_TYPES.get(getattr(match, "url_name", None))
    if (not page_type or request.method != "GET" or response.status_code != 200
            or response.get("Content-Type", "").split(";")[0].strip() != "text/html"
            or getattr(request.user, "is_authenticated", False)
            or getattr(request, "hq_worker", None)):
        return
    agent = request.headers.get("User-Agent", "").lower()
    preview = any(value in agent for value in SHARED_PREVIEW_AGENTS)
    if not preview and any(value in agent for value in MACHINE_AGENTS):
        return
    # Catch outside atomic: even a DB error rolls back to a savepoint before returning.
    try:
        using = router.db_for_write(PublicAccessCount)
        with transaction.atomic(using=using):
            tournament = Tournament.objects.using(using).get(
                public_token=match.kwargs["public_token"], is_public=True)
            category_number, category_name = 0, ""
            if page_type == "category":
                lookup = ({"pk": match.kwargs["category_id"]} if "category_id" in match.kwargs
                          else {"public_token": match.kwargs["category_public_token"]})
                category = Category.objects.using(using).get(tournament=tournament, **lookup)
                category_number, category_name = category.pk, category.name
            moment = timezone.localtime()
            increment_count(tournament.pk, page_type, category_number, category_name,
                            moment, "preview" if preview else "human", using=using)
            if not preview:
                value = request.COOKIES.get(COOKIE_NAME) or secrets.token_urlsafe(32)
                table = connections[using].ops.quote_name(PublicAccessDevice._meta.db_table)
                with connections[using].cursor() as cursor:
                    cursor.execute(f"""
                        INSERT INTO {table} (tournament_id, date, device_hash) VALUES (%s, %s, %s)
                        ON CONFLICT (tournament_id, date, device_hash) DO NOTHING
                    """, [tournament.pk, moment.date(), device_hash(tournament.pk, value)])
        if not preview and not request.COOKIES.get(COOKIE_NAME):
            response.set_cookie(COOKIE_NAME, value, max_age=COOKIE_MAX_AGE, httponly=True,
                                samesite="Lax", secure=request.is_secure())
    except Exception:
        logger.exception("公開アクセスの記録に失敗しました")


def percentage(value, baseline):
    if not baseline:
        return "—"
    ratio = Decimal(value) * 100 / Decimal(baseline)
    if 0 < ratio < Decimal("0.1"):
        return "0.1%未満"
    return f"{ratio:.1f}".removesuffix(".0") + "%"


def build_access_stats(tournament):
    """5 SELECTs at most, regardless of the number of dates/categories.

    Counts are aggregated in SQL; device identities never leave the database.
    Early and late summary device counts share a single SELECT.
    """
    buckets = list(PublicAccessCount.objects.filter(tournament=tournament).order_by(
        "date", "hour", "category_name").values("date", "hour", "page_type", "category_number",
                                     "category_name", "kind").annotate(total=Sum("count")))
    devices = PublicAccessDevice.objects.filter(tournament=tournament)
    device_days = dict(devices.order_by().values("date").annotate(total=Count("pk"))
                       .values_list("date", "total"))
    device_total = devices.aggregate(total=Count("device_hash", distinct=True))["total"]
    categories = dict(Category.objects.filter(tournament=tournament).values_list("pk", "name"))
    day_counts = defaultdict(lambda: {"human": 0, "preview": 0})
    hours = [0] * 24
    pages = {("top", 0): {"page_type": "top", "category_number": 0, "count": 0},
             ("schedule", 0): {"page_type": "schedule", "category_number": 0, "count": 0}}
    for number, name in categories.items():
        pages[("category", number)] = {"page_type": "category", "category_number": number,
                                       "name": name, "count": 0}
    totals = {"human": 0, "preview": 0}
    first_date = buckets[0]["date"] if buckets else None
    start = tournament.start_date
    for bucket in buckets:
        count, kind = bucket["total"], bucket["kind"]
        totals[kind] += count
        day_counts[bucket["date"]][kind] += count
        if bucket["date"] == start and kind == "human":
            hours[bucket["hour"]] += count
        key = (bucket["page_type"], bucket["category_number"])
        page = pages.setdefault(key, {"page_type": key[0], "category_number": key[1], "count": 0})
        page["name"] = bucket["category_name"]
        if kind == "human":
            page["count"] += count
    page_rows = []
    for key, page in sorted(pages.items(), key=lambda item: (
            {"top": 0, "category": 1, "schedule": 2}[item[0][0]], item[0][1])):
        if key[0] == "category":
            label = categories.get(key[1], "(削除したカテゴリ)" + page["name"])
        else:
            label = "トップ" if key[0] == "top" else "進行表"
        page_rows.append({**page, "label": label, "share": percentage(page["count"], totals["human"])})
    columns = []
    baseline = day_counts[start]["human"] if start else 0
    if start:
        window_start = start - timedelta(days=7)
        end = start + timedelta(days=10)
        summary_devices = devices.aggregate(
            early=Count("device_hash", distinct=True, filter=Q(date__lt=window_start)),
            late=Count("device_hash", distinct=True, filter=Q(date__gt=end)))
        current = min(first_date, start) if first_date else start
        if current < window_start:
            early = {kind: sum(counts[kind] for day, counts in day_counts.items()
                               if day < window_start) for kind in totals}
            columns.append({"label": "8日前以前", "detail": "まとめ", "is_event": False,
                            **early, "devices": summary_devices["early"], "ratio": ""})
            current = window_start
        while current <= end:
            offset = (current - start).days
            relative = ("当日" if offset == 0 else "翌日" if offset == 1 else
                        f"{offset}日後" if offset > 0 else f"{-offset}日前")
            columns.append({"date": current, "label": current.strftime("%-m/%-d"),
                            "detail": "月火水木金土日"[current.weekday()] + "・" + relative,
                            "is_event": offset == 0, **day_counts[current],
                            "devices": device_days.get(current, 0),
                            "ratio": percentage(day_counts[current]["human"], baseline) if offset >= 0 else ""})
            current += timedelta(days=1)
        tail = {kind: sum(counts[kind] for day, counts in day_counts.items() if day > end)
                for kind in totals}
        columns.append({"label": "11日後以降", "detail": "まとめ", "is_event": False,
                        **tail, "devices": summary_devices["late"], "ratio": percentage(tail["human"], baseline)})
    else:
        # No arbitrary event day or relative percentages when start_date is absent.
        for day in sorted(day_counts):
            columns.append({"label": day.strftime("%-m/%-d"), "detail": "月火水木金土日"[day.weekday()],
                            **day_counts[day], "devices": device_days.get(day, 0), "ratio": ""})
    peak = max(hours) or 1
    active_hours = [hour for hour, count in enumerate(hours) if count > 0]
    first_hour, last_hour = (active_hours[0], active_hours[-1]) if active_hours else (24, 23)
    hour_rows = []
    if first_hour > 0:
        hour_rows.append({"label": f"0時〜{first_hour}時", "count": 0, "collapsed": True})
    for hour in range(first_hour, last_hour + 1):
        count = hours[hour]
        hour_rows.append({"label": f"{hour}時〜{hour + 1}時", "count": count,
                          "width": round(count * 100 / peak, 2),
                          "opacity": round(.12 + .88 * count / peak, 2), "collapsed": False})
    if last_hour < 23:
        hour_rows.append({"label": f"{last_hour + 1}時〜24時", "count": 0, "collapsed": True})
    return {"human_total": totals["human"], "preview_total": totals["preview"],
            "device_total": device_total, "first_date": first_date, "columns": columns,
            "hour_rows": hour_rows, "pages": page_rows}

"""当日の変更の開始・終了と、終える・取りやめる画面。"""
from django.contrib import messages
from django.core.exceptions import ValidationError
from django.shortcuts import get_object_or_404, redirect, render
from django.db.models import Count
from django.views.decorators.http import require_GET, require_POST

from ..models import Tournament, DayChangeRecord, RoundRobinMatch, TournamentMatch
from ..services import day_change_session as service


def _perform(request, code, operation, message):
    tournament = get_object_or_404(Tournament, code=code)
    try:
        operation(tournament, request.user)
    except ValidationError as error:
        messages.error(request, " / ".join(error.messages))
    else:
        messages.success(request, message)
    for source in (request.POST, request.GET):
        next_url = source.get("next", "")
        if next_url.startswith("/") and not next_url.startswith("//"):
            return redirect(next_url)
    return redirect("day_addition_category_select", code=code)


@require_POST
def start(request, code):
    return _perform(request, code, service.start, "当日の変更を始めました。")


@require_POST
def finish(request, code):
    return _perform(request, code, service.finish, "当日の変更を終えました。")


@require_POST
def rollback(request, code):
    return _perform(request, code, service.rollback, "当日の変更をすべて取りやめました。")


@require_GET
def detail(request, code):
    tournament = get_object_or_404(Tournament, code=code)
    session = service.active_session(tournament)
    records = []
    unplaced_count = 0
    if session:
        records = DayChangeRecord.objects.filter(
            stage__category__tournament=tournament, created_at__gte=session.started_at,
        ).select_related("stage__category").annotate(
            discarded_count=Count("discarded_matches")).order_by("created_at", "pk")
        # Query live matches to exclude deleted ones and count each match once.
        unplaced_count = RoundRobinMatch.objects.filter(
            daychangenewmatch__record__in=records, schedule__isnull=True,
        ).distinct().count()
        unplaced_count += TournamentMatch.objects.filter(
            daychangenewmatch__record__in=records, schedule__isnull=True,
        ).distinct().count()
    return render(request, "core/day_change_session_detail.html", {
        "tournament": tournament, "session": session,
        "records": records, "unplaced_count": unplaced_count,
    })

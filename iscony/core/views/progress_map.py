"""Compact headquarters schedule overview, independent of schedule printing."""
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.db.models import Max
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST

from ..helpers.display import schedule_league_match_label
from ..models import ScheduleBlock, Tournament, TournamentColor
from ..services.category_colors import category_color_rows, delete_palette_color, get_tournament_palette


@login_required
@require_POST
def palette_update(request, code):
    tournament = get_object_or_404(Tournament, code=code)
    try:
        if request.POST.get("action") == "delete":
            try:
                color_id = int(request.POST.get("color_id", ""))
            except ValueError:
                raise ValidationError("削除する色を選んでください。")
            delete_palette_color(tournament, color_id)
        elif request.POST.get("action") == "add":
            get_tournament_palette(tournament)
            last = tournament.colors.aggregate(last=Max("display_order"))["last"]
            color = TournamentColor(tournament=tournament, color=request.POST.get("color", "").lower(), display_order=last + 1)
            color.full_clean()
            color.save()
        else:
            raise ValidationError("色の追加または削除を選んでください。")
    except ValidationError as error:
        messages.error(request, " / ".join(error.messages))
    return redirect("category_management", code=code)


@login_required
@never_cache
def schedule_progress_map(request, tournament_code):
    from .dashboard import _schedule_block_tables

    tournament = get_object_or_404(Tournament, code=tournament_code)
    tables = _schedule_block_tables(tournament, append_slots=True)
    for table in tables:
        table["table"] = [
            {"order": row["order"], "cells": [None if isinstance(cell, dict) else cell for cell in row["cells"]]}
            for row in table["table"][:-1]
        ]
    by_id = {table["block"].pk: table for table in tables}
    blocks = list(ScheduleBlock.objects.filter(tournament=tournament).order_by("display_order", "id"))
    selected_block = blocks[0] if blocks else None
    if "block" in request.GET:
        try:
            block_id = int(request.GET["block"])
        except (ValueError, TypeError):
            raise Http404
        selected_block = next((b for b in blocks if b.pk == block_id), None)
        if selected_block is None:
            raise Http404
    selected = by_id.get(selected_block.pk, {"block": selected_block, "courts": [], "table": []}) if selected_block else None
    categories = category_color_rows(tournament)
    colors = {c.pk: c.current_color for c in categories}
    used = set()
    total = finished = 0
    if selected:
        for row in selected["table"]:
            for schedule in row["cells"]:
                if not schedule or schedule.is_ghost:
                    continue
                if schedule.round_robin_match_id:
                    match = schedule.round_robin_match
                    category = match.group.category
                    schedule.map_label = schedule_league_match_label(match)
                elif schedule.tournament_match_id:
                    match = schedule.tournament_match
                    category = match.bracket.category
                    schedule.map_label = match.match_code or match.match_label
                else:
                    continue
                schedule.map_color = colors[category.pk]
                used.add(category.pk)
                total += 1
                finished += bool(schedule.finished)
    context = {"tournament": tournament, "blocks": blocks, "selected": selected,
               "legend": [c for c in categories if c.pk in used], "total": total,
               "finished": finished, "updated_at": timezone.localtime()}
    template = "core/_schedule_progress_map_content.html" if request.GET.get("fragment") == "1" else "core/schedule_progress_map.html"
    return render(request, template, context)

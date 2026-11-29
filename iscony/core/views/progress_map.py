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
from ..models import Court, ScheduleBlock, Tournament, TournamentColor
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


def _all_schedule_bands(tables, courts):
    """Pack only into the current band; ghosts occupy cells, append slots do not."""
    bands = []
    for table in tables:
        slots = {(court.pk, row["order"]): cell
                 for row in table["table"]
                 for court, cell in zip(table["courts"], row["cells"]) if cell}
        if not slots:
            continue
        if not bands or bands[-1]["slots"].keys() & slots.keys():
            bands.append({"slots": {}, "tables": []})
        bands[-1]["slots"].update(slots)
        bands[-1]["tables"].append(table)
    header_blocks = set()
    for index, band in enumerate(bands):
        slots = band.pop("slots")
        start = min(order for _, order in slots)
        end = max(order for _, order in slots)
        band.update(index=index, start=start, end=end,
                    total=sum(t["total"] for t in band["tables"]),
                    finished=sum(t["finished"] for t in band["tables"]))
        opening = [t for t in band["tables"] if min(
            row["order"] for row in t["table"] if any(row["cells"])) == start]
        # Empty cells inherit their nearest preceding schedule, or the first below.
        owners = []
        for court in courts:
            actual = {order: cell.schedule_block for (cid, order), cell in slots.items() if cid == court.pk}
            previous = actual[min(actual)] if actual else None
            column = []
            for order in range(start, end + 1):
                previous = actual.get(order, previous)
                column.append(previous)
            owners.append(column)
        labels = []
        if len(opening) > 1:
            opening_ids = {t["block"].pk for t in opening}
            stats = {t["block"].pk: t for t in opening}
            for column in owners:
                owner = column[0]
                owner = owner if owner and owner.pk in opening_ids else None
                if labels and labels[-1]["block"] == owner:
                    labels[-1]["span"] += 1
                else:
                    labels.append({"block": owner, "span": 1, "stats": stats.get(owner.pk) if owner else None})
                if owner:
                    header_blocks.add(owner.pk)
        band["labels"] = labels
        rows = []
        group = None
        for offset, order in enumerate(range(start, end + 1)):
            left_owner = owners[0][offset]
            new_group = group is None or group["owner"] != left_owner
            if new_group:
                group = {"owner": left_owner, "span": 0,
                         "names": [t["block"].name for t in opening] if offset == 0 else ([left_owner.name] if left_owner else [])}
            group["span"] += 1
            cells = []
            for c, court in enumerate(courts):
                owner = owners[c][offset]
                cells.append({"schedule": slots.get((court.pk, order)), "owner": owner,
                              "left": c > 0 and owner != owners[c - 1][offset],
                              "top": offset > 0 and owner != owners[c][offset - 1]})
            rows.append({"order": order, "cells": cells, "group": group if new_group else None,
                         "group_start": new_group, "first": offset == 0})
        band["rows"] = rows
    return bands, header_blocks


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
    view_mode = "block" if request.GET.get("view") == "block" else "all"
    categories = category_color_rows(tournament)
    colors = {c.pk: c.current_color for c in categories}
    used = set()
    total = finished = 0
    for table in tables:
        table["total"] = table["finished"] = 0
        for row in table["table"]:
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
                table["total"] += 1
                table["finished"] += bool(schedule.finished)
                if view_mode == "all" or table is selected:
                    used.add(category.pk)
                    total += 1
                    finished += bool(schedule.finished)
    used_courts = {court.pk for table in tables for row in table["table"]
                   for court, cell in zip(table["courts"], row["cells"]) if cell}
    courts = list(Court.objects.filter(tournament=tournament, pk__in=used_courts).order_by("display_order", "name"))
    bands, header_blocks = _all_schedule_bands(tables, courts)
    context = {"view_mode": view_mode, "bands": bands, "courts": courts,
               "block_summaries": [t for t in tables if t["block"].pk not in header_blocks],
               "tournament": tournament, "blocks": blocks, "selected": selected,
               "legend": [c for c in categories if c.pk in used], "total": total,
               "finished": finished, "updated_at": timezone.localtime()}
    template = "core/_schedule_progress_map_content.html" if request.GET.get("fragment") == "1" else "core/schedule_progress_map.html"
    return render(request, template, context)

"""Compact headquarters schedule overview, independent of schedule printing."""
from ..hq_worker_access import account_or_worker_required
from unicodedata import east_asian_width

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


@account_or_worker_required
@never_cache
def schedule_progress_map(request, tournament_code):
    tournament = get_object_or_404(Tournament, code=tournament_code)
    context = build_schedule_map_context(request, tournament)
    template = "core/_schedule_progress_map_content.html" if request.GET.get("fragment") == "1" else "core/schedule_progress_map.html"
    return render(request, template, context)


def build_schedule_map_context(request, tournament, *, block_tables=None, interactive=False, public_map=False, show_map_umpire=None):
    """Share map geometry; public maps use real rows, all blocks and no operator controls."""
    from .dashboard import _schedule_block_tables

    source = block_tables if block_tables is not None else _schedule_block_tables(tournament, append_slots=not public_map)
    if show_map_umpire is None:
        show_map_umpire = not public_map
    if show_map_umpire:
        from .dashboard import _attach_resolved_referee_participants
        _attach_resolved_referee_participants(source)
    tables = [dict(table, table=[
        {"order": row["order"], "cells": [None if isinstance(cell, dict) else cell for cell in row["cells"]]}
        for row in (table["table"] if public_map else table["table"][:-1])
    ]) for table in source]
    by_id = {table["block"].pk: table for table in tables}
    blocks = [table["block"] for table in source]
    selected_block = blocks[0] if blocks else None
    if not public_map and "block" in request.GET:
        try:
            block_id = int(request.GET["block"])
        except (ValueError, TypeError):
            raise Http404
        selected_block = next((b for b in blocks if b.pk == block_id), None)
        if selected_block is None:
            raise Http404
    selected = by_id.get(selected_block.pk, {"block": selected_block, "courts": [], "table": []}) if selected_block else None
    view_mode = "block" if not public_map and request.GET.get("view") == "block" else "all"
    categories = category_color_rows(tournament, read_only=True)
    colors = {c.pk: c.current_color for c in categories}
    used = set()
    total = finished = 0
    for table in tables:
        table["total"] = table["finished"] = 0
        for row in table["table"]:
            for schedule in row["cells"]:
                if schedule and schedule.is_ghost:
                    current = schedule.ghost_current
                    if current:
                        day = current.schedule_block.name + " " if current.schedule_block_id != schedule.schedule_block_id else ""
                        schedule.map_destination = f"→{day}{current.court.name}{current.order}"
                    else:
                        schedule.map_destination = "移動先なし"
                    units = sum(2 if east_asian_width(char) in "WF" else 1 for char in schedule.map_destination)
                    schedule.map_destination_size = f"{min(8, 54 / max(units * .56, 1)):.2f}"
                if not schedule or schedule.is_ghost:
                    continue
                if schedule.round_robin_match_id:
                    match = schedule.round_robin_match
                    category = match.group.category
                    schedule.map_label = schedule_league_match_label(match)
                elif schedule.tournament_match_id:
                    match = schedule.tournament_match
                    category = match.bracket.category
                    schedule.map_label = match.match_label or match.match_code
                else:
                    continue
                schedule.map_umpire_code = ""
                if show_map_umpire:
                    participant = schedule.referee_participant
                    if not participant and schedule.referee_source_type:
                        resolved = getattr(schedule, "referee_resolved_participant", None)
                        # The resolver returns a LeagueEntry/TournamentEntry slot.
                        participant = resolved.participant if resolved else None
                    if participant:
                        schedule.map_umpire_code = participant.entry_code or ""
                schedule.map_color = colors[category.pk]
                table["total"] += 1
                table["finished"] += bool(schedule.finished)
                if view_mode == "all" or table is selected:
                    used.add(category.pk)
                    total += 1
                    finished += bool(schedule.finished)
    used_courts = {court.pk for table in tables for row in table["table"]
                   for court, cell in zip(table["courts"], row["cells"]) if cell}
    courts = sorted({court.pk: court for table in tables for court in table["courts"]
                     if court.pk in used_courts}.values(), key=lambda court: (court.display_order, court.name))
    bands, header_blocks = _all_schedule_bands(tables, courts)
    context = {"show_map_umpire": show_map_umpire, "public_map": public_map, "interactive_map": interactive, "view_mode": view_mode, "bands": bands, "courts": courts,
               "block_summaries": [t for t in tables if t["block"].pk not in header_blocks],
               "tournament": tournament, "blocks": blocks, "selected": selected,
               "legend": [c for c in categories if c.pk in used], "total": total,
               "finished": finished, "updated_at": timezone.localtime()}
    prepare_map_targets(tables, bands, courts)
    return context


def prepare_map_targets(tables, bands, courts):
    """Attach insertion metadata, including per-column append slots, without SQL."""
    columns = {}
    for table in tables:
        for court in table["courts"]:
            columns[(table["block"].pk, court.pk)] = [
                row["cells"][i] for row in table["table"]
                for i, c in enumerate(table["courts"])
                if c.pk == court.pk and row["cells"][i]
            ]

    def target(owner, court, order, append=False):
        if owner is None:
            return None
        rows = columns.get((owner.pk, court.pk), [])
        last = max((row.order for row in rows), default=0)
        insert = min(order, last + 1)
        return {"schedule_block_id": owner.pk, "schedule_block": owner,
                "court_id": court.pk, "court": court, "order": insert if append else order,
                "insert_order": insert,
                "is_append_slot": True, "shift_count": sum(row.order >= insert for row in rows),
                "append": append}

    for table in tables:
        for row in table["table"]:
            row["map_cells"] = [
                {"schedule": schedule, "owner": table["block"], "court": court,
                 "target": target(table["block"], court, row["order"])}
                for court, schedule in zip(table["courts"], row["cells"])]
        table["append_cells"] = [
            {"court": court, "target": target(table["block"], court, 10**9, True)}
            for court in table["courts"]]
    for band in bands:
        for row in band["rows"]:
            for court, cell in zip(courts, row["cells"]):
                cell["court"] = court
                cell["target"] = target(cell["owner"], court, row["order"])
        band["append_cells"] = [
            {"court": court, "target": target(cell["owner"], court, 10**9, True)}
            for court, cell in zip(courts, band["rows"][-1]["cells"])]


def build_extra_match_picker(request, tournament, group):
    """Reuse all-day map geometry and targets without enabling headquarters actions."""
    from .dashboard import _schedule_block_tables
    from ..services.operations import extra_match_insertion_locked

    source = _schedule_block_tables(tournament, append_slots=True)
    context = build_schedule_map_context(request, tournament, block_tables=source, show_map_umpire=False)
    context.update(picker_map=True, view_mode="all")
    columns = {}
    for table in source:
        for row in table["table"]:
            for court, schedule in zip(table["courts"], row["cells"]):
                if schedule and not isinstance(schedule, dict):
                    columns.setdefault((table["block"].pk, court.pk), []).append(schedule)
    replacements = []
    def attach(cell):
        target = cell["target"]
        schedule = cell.get("schedule")
        if not target or (schedule and schedule.is_ghost):
            return
        rows = columns.get((target["schedule_block_id"], target["court_id"]), [])
        mode = None
        if target["append"]:
            mode = "append"
        elif schedule and schedule.is_replaceable_retirement_slot:
            mode = "replace"
        elif schedule and not extra_match_insertion_locked(rows, target["order"]):
            mode = "insert"
        if not mode:
            return
        label = str(schedule.round_robin_match) if mode == "replace" else getattr(schedule, "map_label", "")
        if mode == "replace":
            match = schedule.round_robin_match
            retired = [str(entry) for entry in (match.pair1, match.pair2) if entry.retired]
            if retired:
                label += "（リタイア: " + "、".join(retired) + "）"
        court = target["court"].name
        if len(context["blocks"]) > 1:
            court = f'{target["schedule_block"].name} / {court}'
        order = target["order"]
        if mode == "replace":
            description = f"{court} 第{order}試合({label})を、この追加対戦に差し替えます。後ろの試合はずれません。"
            aria = f"{court} 第{order}試合 {label} 不戦を差し替える"
        elif mode == "insert":
            description = f"{court} 第{order}試合の位置に割り込みます。第{order}試合から後ろの{target['shift_count']}試合が1つずつ下がります。"
            aria = f"{court} 第{order}試合 {label} の前に割り込む"
        else:
            description = f"{court}の最後(第{order}試合)に入れます。ほかの試合は動きません。"
            aria = description
        cell["picker"] = dict(target, mode=mode, label=label, description=description, aria=aria)
        if mode == "replace":
            match = schedule.round_robin_match
            rank = 0 if match.group_id == group.pk else (1 if match.group.category_id == group.category_id else 2)
            cell["picker"].update(section=["このリーグ", "同じカテゴリ", "ほかのカテゴリ"][rank], rank=rank)
            replacements.append(cell["picker"])

    # Count ghosts as occupied slots, just as prepare_map_targets does.
    append_orders = {key: max(schedule.order for schedule in rows) + 1
                     for key, rows in columns.items()}
    appended = set()
    for band in context["bands"]:
        for row in band["rows"]:
            for cell in row["cells"]:
                target = cell["target"]
                if target and not cell.get("schedule"):
                    key = (target["schedule_block_id"], target["court_id"])
                    if (key not in appended
                            and row["order"] == append_orders.get(key)):
                        cell["target"] = dict(target, append=True)
                        appended.add(key)
                attach(cell)
        for cell in band["append_cells"]:
            target = cell["target"]
            key = (target["schedule_block_id"], target["court_id"]) if target else None
            if (not columns.get(key) or key in appended
                    or target["insert_order"] != band["end"] + 1):
                cell["target"] = None
                continue
            attach(cell)
            appended.add(key)
        if not any(cell.get("picker") for cell in band["append_cells"]):
            band["append_cells"] = []
    context["replacement_slots"] = sorted(replacements, key=lambda t: (
        t["rank"], t["schedule_block"].display_order, t["schedule_block_id"],
        t["court"].display_order, t["court"].name, t["order"]))
    return context

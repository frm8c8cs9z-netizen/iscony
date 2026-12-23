"""公開情報だけを使い、移動元・行き先をまとめて表示へ付ける。"""
from ..models import Schedule, ScheduleMoveHistory
from .advancement_labels import prepare_related_result_labels


def attach_schedule_moves(rows, tournament):
    entry_paths = [f'{kind}_match__pair{number}'
                   for kind in ('round_robin', 'tournament') for number in (1, 2)]
    related = [f'{path}__{relation}' for path in entry_paths for relation in (
        'participant', 'advancement_source__source_group', 'advancement_source__source_match',
    )]
    current = list(Schedule.all_objects.filter(schedule_block__tournament=tournament).select_related(
        'court', 'schedule_block', 'round_robin_match__group__category',
        'round_robin_match__pair1__participant', 'round_robin_match__pair2__participant',
        'tournament_match__bracket__category', 'tournament_match__pair1__participant',
        'tournament_match__pair2__participant', *related,
    ))
    prepare_related_result_labels(current)
    by_id = {row.pk: row for row in current}
    histories = list(ScheduleMoveHistory.objects.filter(
        tournament=tournament, reverted_at__isnull=True,
    ).order_by("-pk"))
    candidates = schedule_move_candidates(current, histories)
    latest = {}
    for history in histories:
        if history.ghost_id in by_id:
            latest.setdefault(history.schedule_id, by_id[history.ghost_id])
    latest_history = {}
    ghost_history = {}
    for history in histories:
        latest_history.setdefault(history.schedule_id, history.pk)
        ghost_history[history.ghost_id] = history.pk
    import json
    for row in rows:
        candidate_id = ghost_history.get(row.pk) if row.is_ghost else latest_history.get(row.pk)
        candidate = candidates.get(candidate_id)
        row.undo_move_data = json.dumps(
            {key: value for key, value in candidate.items() if key != "positions"},
            ensure_ascii=False,
        ) if candidate else ""
        if row.is_ghost:
            row.ghost_current = by_id.get(row.ghost_of_id)
        else:
            row.move_origin = latest.get(row.pk)


def schedule_move_candidates(rows, histories):
    """DB書込みなし。読み込んだ現在位置を候補ごとにコピーしてundoを再現する。"""
    from collections import Counter
    from ..templatetags.core_extras import court_label
    from ..helpers.display import schedule_league_match_label
    rows = list(rows)
    histories = sorted(histories, key=lambda h: h.pk, reverse=True)
    by_id = {r.pk: r for r in rows}
    multiple_blocks = len({r.schedule_block_id for r in rows}) > 1

    court_names = {r.court_id: court_label(r.court.name) for r in rows}
    block_names = {r.schedule_block_id: r.schedule_block.name for r in rows}

    def position(pos):
        block, court, order = pos
        prefix = block_names[block] + " " if multiple_blocks else ""
        return f"{prefix}{court_names[court]}第{order}試合"

    def match_label(row):
        match = row.match
        if row.is_round_robin:
            return schedule_league_match_label(match)
        return match.match_label or match.match_code

    result = {}
    for history in histories:
        if history.ghost_id not in by_id:
            continue
        schedule = by_id[history.schedule_id]
        chain = [h for h in histories if h.schedule_id == history.schedule_id and h.pk >= history.pk]
        positions = {r.pk: (r.schedule_block_id, r.court_id, r.order) for r in rows}
        steps, shifts, locked = [], [], {}
        counts = Counter()
        reason = ""
        if schedule.is_locked_for_move:
            reason = "試合に入ったため、元に戻せません。"
        if not reason and any(h.ghost_id not in positions for h in chain):
            reason = "移動元の枠が残っていないため、元に戻せません。"
        if not reason:
            for item in chain:
                source = positions[schedule.pk]
                shifted = [pk for pk, pos in positions.items()
                           if pos[:2] == source[:2] and pos[2] > source[2]]
                steps.append({"from": position(source)})
                if shifted:
                    shifts.append({"court": position(source).rsplit("第", 1)[0],
                                   "start": source[2] + 1, "count": len(shifted)})
                for pk in shifted:
                    pos = positions[pk]
                    if not by_id[pk].is_ghost and by_id[pk].is_locked_for_move:
                        locked.setdefault(pk, {"id": pk, "position": position(pos),
                            "label": match_label(by_id[pk])})
                    positions[pk] = (*pos[:2], pos[2] - 1)
                    counts[pk] += 1
                target = positions.pop(item.ghost_id)
                positions[schedule.pk] = target
                steps[-1]["to"] = position(target)
        match = schedule.match
        label = match_label(schedule)
        category = match.group.category if schedule.is_round_robin else match.bracket.category
        result[history.pk] = {
            "history_id": history.pk, "schedule_id": schedule.pk, "count": len(chain),
            "current": schedule.pk, "target": history.ghost_id,
            "intermediate": [h.ghost_id for h in chain[:-1]],
            "steps": steps, "shifts": shifts, "raised": dict(counts),
            "locked": list(locked.values()), "reason": reason,
            "label": label, "category": category.name,
            "positions": {str(pk): list(pos) for pk, pos in positions.items()},
        }
    return result

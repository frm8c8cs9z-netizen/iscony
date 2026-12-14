"""当日の追加・取り消し・移動と入れ替え。記録は操作時の文字で保存する。"""
from uuid import uuid4

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Max, Q
from django.utils import timezone

from ..constants import PARTICIPANT_ORGANIZATION_INPUT_CODES
from ..models import AdvancementSource, Schedule, Category, Group, LeagueEntry, Participant, RoundRobinMatch, Stage, TournamentEntry
from .draw_confirmation import stage_draw_confirmed
from .match_defaults import default_match_games
from .operations import update_group_ranking, auto_apply_stage_advancements_if_ready
from ..models import DayChangeRecord, DayChangeEntry, DayChangeDiscardedMatch, DayChangeNewMatch, GroupRanking
from .participants import save_participant_organization_values
from .day_change_session import require_active_session
from .backups import create_tournament_backup
from ..models import TournamentBackup


DRAW_REQUIRED_REASON = "組み合わせを確定してから使えます。確定前の入れ替えは、組み合わせの調整の画面で行ってください。"

def unavailable_reason(stage):
    if stage.stage_type != Stage.TYPE_LEAGUE:
        return "トーナメントのStageには追加できません。"
    if stage.advancement_source_stage_id:
        return "予選などの結果から組が入るStageには追加できません。"
    return ""


def removal_rank_impact(group, *, after=None, entry=None):
    """操作後の出場できる組数を超える参照。省略時は1組の取り消しを想定。"""
    if after is None:
        after = max(0, group.leagueentry_set.filter(retired=False).count() - (0 if entry and entry.retired else 1))
    sources = AdvancementSource.objects.filter(
        source_type=AdvancementSource.SOURCE_LEAGUE_RANK,
        source_group=group, source_rank__gt=after,
    ).select_related(
        "target_league_entry__group__stage__category__tournament",
        "target_tournament_entry__bracket__stage__category__tournament",
    ).order_by("source_rank", "pk")
    references = []
    for source in sources:
        if source.target_league_entry_id:
            stage = source.target_league_entry.group.stage
            bracket = None
        elif source.target_tournament_entry_id:
            bracket = source.target_tournament_entry.bracket
            stage = bracket.stage
        else:
            continue
        references.append({"rank": source.source_rank, "stage": stage, "bracket": bracket})
    for schedule in Schedule.objects.filter(
        referee_source_type=AdvancementSource.SOURCE_LEAGUE_RANK,
        referee_source_group=group, referee_source_rank__gt=after,
    ).select_related("schedule_block__tournament").order_by("referee_source_rank", "pk"):
        references.append({"rank": schedule.referee_source_rank, "block": schedule.schedule_block})
    references = [ref for i, ref in enumerate(references) if ref not in references[:i]]
    return {"group_name": group.name, "after": after, "references": references}


def next_number(stage):
    codes = list(Participant.objects.filter(category=stage.category).values_list("entry_code", flat=True))
    codes += list(LeagueEntry.objects.filter(group__stage=stage).values_list("pair_code", flat=True))
    return max((int(code) for code in codes if code.isdecimal()), default=0) + 1


def addition_organization_values(form):
    """当日の追加でだけ、相方の空欄の所属を選手1から補う。"""
    values = form.organization_values()
    if form.cleaned_data.get("player2_name"):
        for code in PARTICIPANT_ORGANIZATION_INPUT_CODES:
            if not values["player2"].get(code):
                values["player2"][code] = values["player1"].get(code, "")
    return values


def preview(stage, forms):
    check_groups([form.cleaned_data["group"] for form in forms])
    number = next_number(stage)
    counts = {}
    rows = []
    for offset, form in enumerate(forms):
        group = form.cleaned_data["group"]
        before = counts.get(group.pk, group.leagueentry_set.count())
        counts[group.pk] = before + 1
        code = str(number + offset)
        if len(code) > 20 or Participant.objects.filter(category=stage.category, entry_code=code).exists():
            raise ValidationError("予定の番号を使用できません。名簿を確認してください。")
        rows.append({"code": code, "group": group, "before": before, "after": before + 1,
                     "match_count": before, "form": form})
    return rows


def lock_stage(stage):
    require_active_session(stage.category.tournament)
    # 同一カテゴリの別Stageへの同時追加でも、名簿の番号を重複させない。
    Category.objects.select_for_update().get(pk=stage.category_id)
    stage = Stage.objects.select_for_update().get(pk=stage.pk)
    reason = unavailable_reason(stage)
    if reason:
        raise ValidationError(reason)
    list(stage.group_set.select_for_update().order_by("pk"))
    return stage


@transaction.atomic
def add(stage, forms, expected):
    stage = lock_stage(stage)
    rows = preview(stage, forms)
    if summary(rows) != expected:
        raise ValidationError("番号またはリーグの枠数が変わりました。もう一度確認してください。")
    order = Participant.objects.filter(category=stage.category).aggregate(value=Max("display_order"))["value"]
    order = order if order is not None else 0
    games = RoundRobinMatch.objects.filter(group__stage=stage).order_by("pk").values_list("match_games", flat=True).first() or default_match_games(stage.category)
    create_tournament_backup(
        stage.category.tournament,
        label=f"当日追加前自動: {stage.category.name} / {stage.name}"[:TournamentBackup._meta.get_field("label").max_length],
        kind=TournamentBackup.KIND_AUTO_BEFORE_DAY_ADDITION,
    )
    record = DayChangeRecord.objects.create(stage=stage, action="add", summary="")
    entries = []
    descriptions = []
    for row in rows:
        group = stage.group_set.get(pk=row["group"].pk)
        others = list(group.leagueentry_set.order_by("display_order", "pk"))
        form = row["form"]
        participant = form.save(commit=False)
        order += 1
        participant.entry_code = row["code"]
        participant.display_order = order
        participant.save()
        save_participant_organization_values(stage.category.tournament, participant, addition_organization_values(form))
        last = max((entry.display_order for entry in others), default=0)
        entry = LeagueEntry.objects.create(category=stage.category, group=group, participant=participant,
                                           pair_code=row["code"], display_order=last + 1, added_on_day=True,
                                           added_on_day_participant=participant)
        group.planned_slot_count = (group.planned_slot_count if group.planned_slot_count is not None else len(others)) + 1
        group.save(update_fields=["planned_slot_count"])
        for other in others:
            save_new_match(record, create_match(group, other, entry, games))
        save_entry(record, entry, None, group, len(entries))
        descriptions.append(f"{entry.pair_code}番 {entry.display_name} を {group.name}に追加")
        entry.day_change_record = record
        entries.append(entry)
    record.summary = "、".join(descriptions)
    record.save(update_fields=["summary"])
    confirmed_now = stage.draw_confirmed_at is None
    if confirmed_now:
        stage.draw_confirmed_at = timezone.now()
        stage.save(update_fields=["draw_confirmed_at"])
        DayChangeRecord.objects.create(stage=stage, action="confirm", summary="当日の追加で組み合わせを確定")
    return entries, confirmed_now


def summary(rows):
    return [[row["code"], row["group"].pk, row["before"]] for row in rows]


@transaction.atomic
def cancel(stage, entry_id):
    stage = lock_stage(stage)
    try:
        entry = LeagueEntry.objects.select_related("group", "added_on_day_participant").get(
            pk=entry_id, group__stage=stage, added_on_day=True)
    except LeagueEntry.DoesNotExist:
        raise ValidationError("取り消す組が見つかりません。")
    check_groups([entry.group])
    impact = removal_rank_impact(entry.group, entry=entry)
    record = make_record(stage, "cancel", [(entry, entry.group, None)])
    save_discarded(record, discarded_rows(entry_matches([entry])))
    impact["record"] = record
    group, participant = entry.group, entry.added_on_day_participant
    count = group.planned_slot_count
    if count is None:
        count = group.leagueentry_set.count()
    entry.delete()
    group.planned_slot_count = max(0, count - 1)
    group.save(update_fields=["planned_slot_count"])
    if participant and not LeagueEntry.objects.filter(participant=participant).exists() and not TournamentEntry.objects.filter(participant=participant).exists():
        participant.delete()
    return impact



def stage_has_day_changes(stage):
    return DayChangeRecord.objects.filter(stage=stage, action__in=["add", "cancel", "move", "swap"]).exists()


def group_has_real_results(group):
    return RoundRobinMatch.objects.filter(group=group, result_type=RoundRobinMatch.RESULT_NORMAL).filter(
        Q(completed=True) | Q(pair1_games__isnull=False) | Q(pair2_games__isnull=False)).exists()


def check_groups(groups):
    for group in {g.pk: g for g in groups}.values():
        if group_has_real_results(group):
            raise ValidationError(f"{group.name}には実際の結果があるため、当日の変更はできません。")


def entry_matches(entries):
    return RoundRobinMatch.objects.filter(Q(pair1__in=entries) | Q(pair2__in=entries)).select_related(
        "pair1__participant", "pair2__participant").order_by("pk")


def match_text(match):
    return {"match_key": match.match_key, "pair1_code": match.pair1.pair_code,
            "pair1_name": match.pair1.display_name, "pair2_code": match.pair2.pair_code,
            "pair2_name": match.pair2.display_name}


def discarded_rows(matches):
    """Schedule.orderは進行表・CSVのコート内の試合目。未配置はNone。"""
    rows = []
    for match in matches:
        schedules = list(Schedule.objects.filter(round_robin_match=match).select_related(
            "schedule_block", "court").order_by("schedule_block_id", "court_id", "order", "pk"))
        for schedule in schedules or [None]:
            rows.append({**match_text(match), "schedule_block_name": schedule.schedule_block.name if schedule else "",
                         "court_name": schedule.court.name if schedule else "",
                         "order": schedule.order if schedule else None, "display_order": len(rows)})
    return rows


def save_discarded(record, rows):
    DayChangeDiscardedMatch.objects.bulk_create([DayChangeDiscardedMatch(record=record, **row) for row in rows])


def save_entry(record, entry, source, destination, order):
    DayChangeEntry.objects.create(record=record, entry=entry, pair_code=entry.pair_code,
        pair_name=entry.display_name, from_group=source, to_group=destination,
        from_group_name=source.name if source else "", to_group_name=destination.name if destination else "",
        display_order=order)


def make_record(stage, action, changes):
    descriptions = []
    for entry, source, destination in changes:
        path = f"{source.name} → {destination.name}" if destination else f"{source.name}から取り消し"
        descriptions.append(f"{entry.pair_code}番 {entry.display_name} を {path}")
    record = DayChangeRecord.objects.create(stage=stage, action=action, summary="、".join(descriptions))
    for order, (entry, source, destination) in enumerate(changes):
        save_entry(record, entry, source, destination, order)
    return record


def create_match(group, other, incoming, games):
    match = RoundRobinMatch.objects.create(group=group, pair1=other, pair2=incoming, match_games=games)
    if incoming.retired or other.retired:
        # 両方リタイアなら、移してきた側が負け。
        match.pair1_games = match.winning_games() if incoming.retired else 0
        match.pair2_games = 0 if incoming.retired else match.winning_games()
        match.completed = True
        match.result_type = RoundRobinMatch.RESULT_RETIREMENT
        match.save()
    return match


def save_new_match(record, match):
    DayChangeNewMatch.objects.create(record=record, round_robin_match=match, **match_text(match),
        filled_by_retirement=match.result_type == RoundRobinMatch.RESULT_RETIREMENT,
        display_order=record.new_matches.count())


def resolve_changes(stage, entry_id_a, destination_id=None, entry_id_b=None):
    try:
        entry = LeagueEntry.objects.select_related("group", "participant").get(pk=entry_id_a, group__stage=stage)
        if entry_id_b is not None:
            other = LeagueEntry.objects.select_related("group", "participant").get(pk=entry_id_b, group__stage=stage)
            destination = other.group
        else:
            destination = stage.group_set.get(pk=destination_id)
    except (LeagueEntry.DoesNotExist, Group.DoesNotExist):
        raise ValidationError("移す組または移す先のリーグが見つかりません。")
    if entry.group_id == destination.pk:
        raise ValidationError("同じリーグの組は移動・入れ替えできません。")
    changes = [(entry, entry.group, destination)]
    if entry_id_b is not None:
        changes.append((other, other.group, entry.group))
    return changes


def changes_preview(stage, changes):
    groups = {g.pk: g for _, source, destination in changes for g in (source, destination)}
    moving_ids = [entry.pk for entry, _, _ in changes]
    reasons = [unavailable_reason(stage)] if unavailable_reason(stage) else []
    if not stage_draw_confirmed(stage):
        reasons.append(DRAW_REQUIRED_REASON)
    for group in groups.values():
        if group_has_real_results(group):
            reasons.append(f"{group.name}には実際の結果があるため、当日の変更はできません。")
    for entry, _, destination in changes:
        if destination.leagueentry_set.exclude(pk__in=moving_ids).filter(pair_code=entry.pair_code).exists():
            reasons.append(f"{destination.name}には同じ番号 {entry.pair_code} があります。")
    group_rows, warnings = [], []
    new_count = 0
    for group in groups.values():
        before = group.leagueentry_set.count()
        active_before = group.leagueentry_set.filter(retired=False).count()
        outgoing = [e for e, src, _ in changes if src.pk == group.pk]
        incoming = [e for e, _, dst in changes if dst.pk == group.pk]
        after = before - len(outgoing) + len(incoming)
        active_after = active_before - sum(not e.retired for e in outgoing) + sum(not e.retired for e in incoming)
        group_rows.append({"group": group, "before": before, "after": after,
                           "active_before": active_before, "active_after": active_after})
        impact = removal_rank_impact(group, after=active_after)
        if impact["references"]:
            warnings.append(impact)
        new_count += len(incoming) * (before - len(outgoing))
    matches = list(entry_matches([e for e, _, _ in changes]))
    discarded = discarded_rows(matches)
    return {"groups": group_rows, "discarded_matches": discarded,
            "discarded_match_count": len(matches), "new_match_count": new_count,
            "warnings": warnings, "blocking_reasons": reasons,
            "expected": {
                "changes": [[e.pk, src.pk, dst.pk] for e, src, dst in changes],
                "entries": list(LeagueEntry.objects.filter(group_id__in=groups).order_by("pk").values(
                    "pk", "group_id", "pair_code", "participant_id", "retired", "display_order")),
                "groups": [[r["group"].pk, r["group"].planned_slot_count, r["before"], r["active_before"]] for r in group_rows],
                "matches": list(entry_matches([e for e, _, _ in changes]).values(
                    "pk", "match_key", "pair1_games", "pair2_games", "completed", "result_type")),
                "discarded": discarded,
                "new_match_count": new_count,
                "warnings": [[w["group_name"], w["after"], [
                    [ref["rank"], ref.get("stage").pk if ref.get("stage") else None,
                     ref.get("bracket").pk if ref.get("bracket") else None,
                     ref.get("block").pk if ref.get("block") else None] for ref in w["references"]]] for w in warnings],
            }}


def move_preview(stage, entry_id, group_id):
    """書き込みなし。対象不正はValidationError、結果あり等はblocking_reasons。"""
    return changes_preview(stage, resolve_changes(stage, entry_id, destination_id=group_id))


def swap_preview(stage, entry_id_a, entry_id_b):
    return changes_preview(stage, resolve_changes(stage, entry_id_a, entry_id_b=entry_id_b))


@transaction.atomic
def apply_changes(stage, changes, action, expected=None):
    stage = lock_stage(stage)
    plan = changes_preview(stage, changes)
    if expected is not None and plan["expected"] != expected:
        raise ValidationError("内容が変わりました。もう一度確認してください。")
    if plan["blocking_reasons"]:
        raise ValidationError(plan["blocking_reasons"])
    create_tournament_backup(stage.category.tournament,
        label=f"当日追加前自動: {stage.category.name} / {stage.name}"[:TournamentBackup._meta.get_field("label").max_length],
        kind=TournamentBackup.KIND_AUTO_BEFORE_DAY_ADDITION)
    record = make_record(stage, action, changes)
    old_ids = list(entry_matches([entry for entry, _, _ in changes]).values_list("pk", flat=True))
    save_discarded(record, plan["discarded_matches"])
    games = RoundRobinMatch.objects.filter(group__stage=stage).order_by("pk").values_list("match_games", flat=True).first() or default_match_games(stage.category)
    # swapでも全対象の旧IDを固定し、移動後の相手だけで新試合を作る。
    # 同番号の交換でも一時的な一意制約衝突を避ける。最終番号は必ず復元する。
    if action == "swap":
        for entry, _, _ in changes:
            temporary_code = uuid4().hex[:20].upper()
            while LeagueEntry.objects.filter(group__stage=stage, pair_code=temporary_code).exists():
                temporary_code = uuid4().hex[:20].upper()
            LeagueEntry.objects.filter(pk=entry.pk).update(pair_code=temporary_code)
    for entry, _, destination in changes:
        entry.group = destination
        entry.display_order = (destination.leagueentry_set.aggregate(value=Max("display_order"))["value"] or 0) + 1
        LeagueEntry.objects.filter(pk=entry.pk).update(group=destination, display_order=entry.display_order)
    if action == "swap":
        for entry, _, _ in changes:
            LeagueEntry.objects.filter(pk=entry.pk).update(pair_code=entry.pair_code)
    for entry, _, destination in changes:
        for other in destination.leagueentry_set.exclude(pk=entry.pk).order_by("display_order", "pk"):
            save_new_match(record, create_match(destination, other, entry, games))
    RoundRobinMatch.objects.filter(pk__in=old_ids).delete()
    for row in plan["groups"]:
        group = row["group"]
        if action == "move":
            count = group.planned_slot_count if group.planned_slot_count is not None else row["before"]
            group.planned_slot_count = max(0, count + row["after"] - row["before"])
            group.save(update_fields=["planned_slot_count"])
        GroupRanking.objects.filter(group=group).exclude(pair__group=group).delete()
        update_group_ranking(group, reset_rank=True)
    auto_apply_stage_advancements_if_ready(stage)
    return {"record": record, "warnings": plan["warnings"], "entries": [entry for entry, _, _ in changes]}


@transaction.atomic
def move(stage, entry_id, group_id, expected=None):
    stage = lock_stage(stage)
    changes = resolve_changes(stage, entry_id, destination_id=group_id)
    result = apply_changes(stage, changes, "move", expected)
    entry = result["entries"][0]
    entry.day_change_record = result["record"]
    entry.day_change_warnings = result["warnings"]
    entry.removal_rank_impact = removal_rank_impact(changes[0][1], after=changes[0][1].leagueentry_set.filter(retired=False).count())
    return entry


@transaction.atomic
def swap(stage, entry_id_a, entry_id_b, expected=None):
    stage = lock_stage(stage)
    return apply_changes(stage, resolve_changes(stage, entry_id_a, entry_id_b=entry_id_b), "swap", expected)

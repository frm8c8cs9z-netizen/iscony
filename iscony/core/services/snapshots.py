"""Operation snapshot services.

大会・カテゴリ・進行枠単位で、結果や進行状態を戻せるようにJSON化して保存し、
必要に応じて復元する処理をまとめる。

スナップショットは、運用中に「ここまでは戻して問題ない」と判断できる地点を残すための
保険として使う。特に、後続Stageへの自動反映前や、進行表を再取込する前など、
複数のモデルにまたがる変更の直前に重要になる。

主な保存対象:
- LeagueEntry / TournamentEntry の枠状態
- RoundRobinMatch / TournamentMatch の結果
- GroupRanking の順位情報
- Schedule と ScheduleReplacementHistory の進行情報
- AdvancementSource の反映元情報

ここでは、試合結果の妥当性判定や順位計算そのものは行わない。
復元対象範囲の選び方はUI側で決め、ここでは指定された範囲を一貫した状態へ戻すことに集中する。
将来的にUndo機能を強化する場合も、この層を起点に履歴・復元単位を整理する。
"""

from django.core.exceptions import ValidationError
from django.db import IntegrityError, connection, transaction
from django.db.models import Q
from django.utils import timezone
from django.utils.dateparse import parse_datetime

from django.core import serializers
import json

from ..models import (
    AdvancementSource,
    Category,
    Group,
    GroupRanking,
    TournamentBracket,
    LeagueEntry,
    OperationSnapshot,
    RoundRobinMatch,
    Schedule,
    ScheduleBlock,
    ScheduleReplacementHistory,
    ScheduleMoveHistory,
    Stage,
    Tournament,
    TournamentEntry,
    TournamentMatch,
)


AUTO_TYPE_STAGE_ADVANCEMENT = "before_stage_advancement"

SNAPSHOT_STRUCTURE_DELETED_MESSAGE = (
    "このスナップショットを取ったあとで、カテゴリ・リーグ・トーナメント表のどれかが"
    "削除されています。そのため、このスナップショットでは元に戻せません。"
    "「大会バックアップ」画面から戻してください。"
)


SNAPSHOT_DAY_ADDITION_MESSAGE = (
    "このスナップショットを取った後に、当日追加でペアが増えています(またはグループを移動しています)。"
    "スナップショットでは戻せません。大会バックアップから戻してください"
    "(当日追加の直前に自動で取ったバックアップがあります)。"
    "バックアップから戻すと、その後に入力した結果も戻るため、入れ直しが必要です。"
)


def _validate_category_day_addition(category, payload):
    """スナップショットでは戻せない枠の追加・移動を、変更前に検出する。"""
    entries = dict(LeagueEntry.objects.filter(category=category).values_list("id", "group_id"))
    for current_ids, key in (
        (set(entries), "league_entries"),
        (set(TournamentEntry.objects.filter(bracket__category=category).values_list("id", flat=True)), "tournament_entries"),
        (set(TournamentMatch.objects.filter(bracket__category=category).values_list("id", flat=True)), "tournament_matches"),
    ):
        if current_ids - {item["id"] for item in payload.get(key, [])}:
            raise ValidationError(f"{category.name}: {SNAPSHOT_DAY_ADDITION_MESSAGE}")

    # 古い保存形式は、試合から一意に推定できる枠だけ比較する。
    inferred_groups = {}
    for match in payload.get("round_robin_matches", []):
        for key in ("pair1_id", "pair2_id"):
            inferred_groups.setdefault(match[key], set()).add(match["group_id"])
    for item in payload.get("league_entries", []):
        if "group_id" in item:
            group_id = item["group_id"]
        else:
            groups = inferred_groups.get(item["id"], set())
            if len(groups) != 1:
                continue
            group_id = next(iter(groups))
        if item["id"] in entries and entries[item["id"]] != group_id:
            raise ValidationError(f"{category.name}: {SNAPSHOT_DAY_ADDITION_MESSAGE}")


def _category_schedule_queryset(category):
    """カテゴリに属する試合の進行表だけを取得する。"""

    return (
        Schedule.objects.filter(
            round_robin_match__group__category=category
        )
        | Schedule.objects.filter(
            tournament_match__bracket__category=category
        )
    )


def _category_replacement_history_queryset(category):
    """カテゴリに属する差し替え履歴を取得する。"""

    return ScheduleReplacementHistory.objects.filter(
        Q(original_match__group__category=category)
        | Q(replacement_match__group__category=category)
    )


def _iso_or_none(value):
    if not value:
        return None

    return value.isoformat()


def _parse_datetime_or_none(value):
    if not value:
        return None

    parsed = parse_datetime(value)

    if parsed and timezone.is_naive(parsed):
        return timezone.make_aware(parsed)

    return parsed


def build_category_snapshot_payload(category):
    """カテゴリ単位で、進行・結果に関係する状態をJSON化する。"""

    league_entries = []

    for entry in LeagueEntry.objects.filter(
        category=category
    ).order_by("id"):
        league_entries.append({
            "id": entry.id,
            "group_id": entry.group_id,
            "participant_id": entry.participant_id,
            "display_order": entry.display_order,
            "retired": entry.retired,
            "retired_reason": entry.retired_reason,
        })

    tournament_entries = []

    for entry in TournamentEntry.objects.filter(
        bracket__category=category
    ).order_by("id"):
        tournament_entries.append({
            "id": entry.id,
            "participant_id": entry.participant_id,
            "source_pair_id": entry.source_pair_id,
            "leg_number": entry.leg_number,
            "leg_branch": entry.leg_branch,
            "start_round": entry.start_round,
            "display_order": entry.display_order,
        })

    round_robin_matches = []

    for match in RoundRobinMatch.objects.filter(
        group__category=category
    ).order_by("id"):
        round_robin_matches.append({
            "id": match.id,
            "group_id": match.group_id,
            "pair1_id": match.pair1_id,
            "pair2_id": match.pair2_id,
            "meeting_number": match.meeting_number,
            "counts_for_ranking": match.counts_for_ranking,
            "note": match.note,
            "result_type": match.result_type,
            "pair1_games": match.pair1_games,
            "pair2_games": match.pair2_games,
            "match_games": match.match_games,
            "completed": match.completed,
            "match_key": match.match_key,
        })

    tournament_matches = []

    for match in TournamentMatch.objects.filter(
        bracket__category=category
    ).order_by("id"):
        tournament_matches.append({
            "id": match.id,
            "pair1_id": match.pair1_id,
            "pair2_id": match.pair2_id,
            "pair1_games": match.pair1_games,
            "pair2_games": match.pair2_games,
            "match_games": match.match_games,
            "result_type": match.result_type,
            "winner_id": match.winner_id,
            "next_match_id": match.next_match_id,
            "next_slot": match.next_slot,
            "match_label": match.match_label,
            "match_key": match.match_key,
        })

    rankings = []

    for ranking in GroupRanking.objects.filter(
        group__category=category
    ).order_by("id"):
        rankings.append({
            "id": ranking.id,
            "group_id": ranking.group_id,
            "pair_id": ranking.pair_id,
            "wins": ranking.wins,
            "losses": ranking.losses,
            "games_won": ranking.games_won,
            "games_lost": ranking.games_lost,
            "game_diff": ranking.game_diff,
            "rank": ranking.rank,
        })

    schedules = []

    for schedule in _category_schedule_queryset(category).order_by("id"):
        schedules.append({
            "id": schedule.id,
            "schedule_block_id": schedule.schedule_block_id,
            "court_id": schedule.court_id,
            "order": schedule.order,
            "round_robin_match_id": schedule.round_robin_match_id,
            "tournament_match_id": schedule.tournament_match_id,
            "called": schedule.called,
            "started": schedule.started,
            "finished": schedule.finished,
        })

    replacement_histories = []

    for history in _category_replacement_history_queryset(
        category
    ).order_by("id"):
        replacement_histories.append({
            "id": history.id,
            "schedule_id": history.schedule_id,
            "original_match_id": history.original_match_id,
            "replacement_match_id": history.replacement_match_id,
            "replacement_label": history.replacement_label,
            "original_schedule_block_id": history.original_schedule_block_id,
            "original_court_id": history.original_court_id,
            "original_order": history.original_order,
            "original_called": history.original_called,
            "original_started": history.original_started,
            "original_finished": history.original_finished,
            "created_at": _iso_or_none(history.created_at),
            "reverted_at": _iso_or_none(history.reverted_at),
        })

    advancement_sources = []

    for source in AdvancementSource.objects.filter(
        Q(target_league_entry__category=category)
        | Q(target_tournament_entry__bracket__category=category)
    ).order_by("id"):
        advancement_sources.append({
            "id": source.id,
            "target_league_entry_id": source.target_league_entry_id,
            "target_tournament_entry_id": source.target_tournament_entry_id,
            "source_type": source.source_type,
            "source_stage_id": source.source_stage_id,
            "source_group_id": source.source_group_id,
            "source_rank": source.source_rank,
            "source_match_id": source.source_match_id,
            "source_result": source.source_result,
        })

    return {
        "version": 2,
        "scope_type": OperationSnapshot.SCOPE_CATEGORY,
        "category_id": category.id,
        "tournament_id": category.tournament_id,
        "created_at": timezone.now().isoformat(),
        "group_comments": list(Group.objects.filter(category=category).order_by("pk").values("id", "hq_comment")),
        "bracket_comments": list(TournamentBracket.objects.filter(category=category).order_by("pk").values("id", "hq_comment")),
        "league_entries": league_entries,
        "tournament_entries": tournament_entries,
        "print_settings": {
            "paper": category.print_paper, "orientation": category.print_orientation,
            "stages": list(Stage.objects.filter(category=category).values("id", "print_columns", "print_continue")),
        },
        "stage_leg_settings": [
            {"id": stage.pk, "leg_number_start": stage.leg_number_start,
             "show_leg_numbers": stage.show_leg_numbers}
            for stage in Stage.objects.filter(category=category).order_by("pk")
        ],
        "round_robin_matches": round_robin_matches,
        "tournament_matches": tournament_matches,
        "group_rankings": rankings,
        "schedules": schedules,
        "schedule_replacement_histories": replacement_histories,
        "advancement_sources": advancement_sources,
    }


def _serialize_schedule_records(queryset):
    # DjangoのJSONエンコーダによる日時のミリ秒への丸めを避ける。
    return json.loads(json.dumps(
        serializers.serialize("python", queryset),
        default=lambda value: value.isoformat(),
    ))


def build_tournament_snapshot_payload(tournament):
    """大会全体を、カテゴリ単位スナップショットの束としてJSON化する。"""

    categories = []

    for category in Category.objects.filter(
        tournament=tournament
    ).order_by("display_order", "id"):
        categories.append(build_category_snapshot_payload(category))

    return {
        "version": 1,
        "scope_type": OperationSnapshot.SCOPE_TOURNAMENT,
        "tournament_id": tournament.id,
        "created_at": timezone.now().isoformat(),
        "categories": categories,
        "score_sheet_print_match_code": tournament.score_sheet_print_match_code,
        "score_sheet_print_match_key": tournament.score_sheet_print_match_key,
        "schedule_ghosts": _serialize_schedule_records(Schedule.all_objects.filter(
            schedule_block__tournament=tournament, is_ghost=True,
        ).order_by("id")),
        "schedule_move_histories": _serialize_schedule_records(ScheduleMoveHistory.objects.filter(
            tournament=tournament,
        ).order_by("id")),
    }


def create_tournament_snapshot(tournament, label, note=""):
    """大会全体の進行・結果スナップショットを作成する。"""

    if not isinstance(tournament, Tournament):
        raise ValidationError("スナップショット対象の大会が見つかりません。")

    if not label:
        label = timezone.localtime().strftime("%Y-%m-%d %H:%M")

    payload = build_tournament_snapshot_payload(tournament)

    snapshot = OperationSnapshot(
        tournament=tournament,
        scope_type=OperationSnapshot.SCOPE_TOURNAMENT,
        label=label,
        note=note,
        snapshot_json=payload,
    )
    snapshot.full_clean()
    snapshot.save()

    return snapshot


def create_stage_advancement_snapshot_once(stage):
    """後続Stage反映前の大会全体スナップショットを、Stageごとに1回だけ作る。"""

    if not isinstance(stage, Stage):
        raise ValidationError("反映元Stageを指定してください。")

    tournament = stage.category.tournament

    for snapshot in OperationSnapshot.objects.filter(
        tournament=tournament,
        scope_type=OperationSnapshot.SCOPE_TOURNAMENT,
    ):
        auto = snapshot.snapshot_json.get("auto", {})

        if (
            auto.get("type") == AUTO_TYPE_STAGE_ADVANCEMENT
            and auto.get("source_stage_id") == stage.id
        ):
            return snapshot, False

    payload = build_tournament_snapshot_payload(tournament)
    payload["auto"] = {
        "type": AUTO_TYPE_STAGE_ADVANCEMENT,
        "source_stage_id": stage.id,
        "source_stage_name": stage.name,
        "source_category_id": stage.category_id,
        "source_category_name": stage.category.name,
    }

    snapshot = OperationSnapshot(
        tournament=tournament,
        scope_type=OperationSnapshot.SCOPE_TOURNAMENT,
        label=f"自動: {stage.category.name} / {stage.name} 反映前",
        note=(
            "後続Stage反映の直前に自動作成。"
            f"反映元Stage: {stage.category.name} / {stage.name}"
        ),
        snapshot_json=payload,
    )
    snapshot.full_clean()
    snapshot.save()

    return snapshot, True


def _current_category_match_ids(category):
    rr_ids = set(
        RoundRobinMatch.objects.filter(
            group__category=category
        ).values_list("id", flat=True)
    )
    tournament_match_ids = set(
        TournamentMatch.objects.filter(
            bracket__category=category
        ).values_list("id", flat=True)
    )

    return rr_ids, tournament_match_ids


def _validate_category_restore_conflicts(category, payload):
    """復元対象の進行枠が他カテゴリに使われていないか確認する。"""

    for item in payload["schedules"]:
        schedule = Schedule.all_objects.filter(
            schedule_block_id=item["schedule_block_id"],
            court_id=item["court_id"],
            order=item["order"],
        ).select_related(
            "round_robin_match__group__category",
            "tournament_match__bracket__category",
        ).first()

        if not schedule:
            continue

        if schedule.is_ghost:
            schedule = schedule.ghost_of

        if schedule.round_robin_match_id:
            schedule_category = schedule.round_robin_match.group.category
        else:
            schedule_category = schedule.tournament_match.bracket.category

        if schedule_category.id != category.id:
            raise ValidationError(
                "復元先の進行枠が別カテゴリで使用されています。"
                f"{schedule.court.name} 第{schedule.order}試合: "
                f"{schedule_category.name}"
            )


def _validate_schedule_restore_conflicts(category, schedule_items):
    """進行表だけの復元で、別カテゴリの枠を上書きしないことを確認する。"""

    replacing_ids = set(_category_schedule_queryset(category).filter(
        Q(schedule_block_id__in={item["schedule_block_id"] for item in schedule_items})
        | Q(pk__in=[item["id"] for item in schedule_items])
    ).values_list("pk", flat=True))
    for item in schedule_items:
        schedule = Schedule.all_objects.filter(
            schedule_block_id=item["schedule_block_id"],
            court_id=item["court_id"],
            order=item["order"],
        ).select_related(
            "round_robin_match__group__category",
            "tournament_match__bracket__category",
        ).first()

        if not schedule:
            continue

        if schedule.is_ghost:
            if schedule.ghost_of_id not in replacing_ids:
                raise ValidationError(
                    "復元先に移動済みの抜け殻が残っています。"
                    f"{schedule.schedule_block.name} {schedule.court.name} 第{schedule.order}試合"
                )
            schedule = schedule.ghost_of

        if schedule.round_robin_match_id:
            schedule_category = schedule.round_robin_match.group.category
        else:
            schedule_category = schedule.tournament_match.bracket.category

        if schedule_category.id != category.id:
            raise ValidationError(
                "復元先の進行枠が別カテゴリで使用されています。"
                f"{schedule.court.name} 第{schedule.order}試合: "
                f"{schedule_category.name}"
            )


def _restore_category_payload(
    category,
    payload,
    *,
    validate_conflicts=True,
    delete_existing_schedules=True,
):
    """カテゴリ単位のJSONから進行・結果状態を復元する。"""

    if payload.get("category_id") != category.id:
        raise ValidationError("スナップショットとカテゴリが一致しません。")

    if validate_conflicts:
        _validate_category_restore_conflicts(category, payload)

    with transaction.atomic():
        # Older snapshots predate comments; their restored state has no comments.
        for model, key in ((Group, "group_comments"), (TournamentBracket, "bracket_comments")):
            model.objects.filter(category=category).update(hq_comment="")
            for item in payload.get(key, []):
                model.objects.filter(category=category, pk=item["id"]).update(
                    hq_comment=item.get("hq_comment", ""),
                )
        if "print_settings" in payload:
            printing = payload["print_settings"]
            Category.objects.filter(pk=category.pk).update(
                print_paper=printing.get("paper", "A4"), print_orientation=printing.get("orientation", "portrait"),
            )
            Stage.objects.filter(category=category).update(print_columns=3, print_continue=False)
            for item in printing.get("stages", []):
                Stage.objects.filter(pk=item["id"], category=category).update(
                    print_columns=item["print_columns"], print_continue=item["print_continue"],
                )
        current_rr_ids, _ = _current_category_match_ids(category)

        _category_replacement_history_queryset(category).delete()

        if delete_existing_schedules:
            _category_schedule_queryset(category).delete()

        GroupRanking.objects.filter(group__category=category).delete()
        AdvancementSource.objects.filter(
            Q(target_league_entry__category=category)
            | Q(target_tournament_entry__bracket__category=category)
        ).delete()
        RoundRobinMatch.objects.filter(group__category=category).delete()

        for item in payload["league_entries"]:
            LeagueEntry.objects.filter(id=item["id"]).update(
                participant_id=item["participant_id"],
                display_order=item["display_order"],
                retired=item["retired"],
                retired_reason=item["retired_reason"],
            )

        if "stage_leg_settings" not in payload:
            Stage.objects.filter(category=category).update(leg_number_start=1, show_leg_numbers=True)
        for item in payload.get("stage_leg_settings", []):
            Stage.objects.filter(pk=item["id"], category=category).update(
                leg_number_start=item["leg_number_start"], show_leg_numbers=item["show_leg_numbers"],
            )
        for item in payload["tournament_entries"]:
            TournamentEntry.objects.filter(id=item["id"]).update(
                participant_id=item["participant_id"],
                source_pair_id=item["source_pair_id"],
                leg_number=item.get("leg_number", 1),
                leg_branch=item.get("leg_branch"),
                start_round=item.get("start_round"),
                display_order=item["display_order"],
            )

        if any("leg_number" not in item for item in payload["tournament_entries"]):
            from .leg_numbers import renumber_stage_legs
            for stage in Stage.objects.filter(category=category):
                renumber_stage_legs(stage, preserve_additions=True)
            for bracket in category.tournamentbracket_set.filter(stage__isnull=True):
                renumber_stage_legs(None, bracket=bracket, preserve_additions=True)

        for item in payload["round_robin_matches"]:
            RoundRobinMatch.objects.create(
                id=item["id"],
                group_id=item["group_id"],
                pair1_id=item["pair1_id"],
                pair2_id=item["pair2_id"],
                meeting_number=item["meeting_number"],
                counts_for_ranking=item["counts_for_ranking"],
                note=item["note"],
                result_type=item["result_type"],
                pair1_games=item["pair1_games"],
                pair2_games=item["pair2_games"],
                match_games=item["match_games"],
                completed=item["completed"],
                match_key=item.get("match_key", ""),
            )

        for item in payload["tournament_matches"]:
            update_fields = {
                "pair1_id": item["pair1_id"],
                "pair2_id": item["pair2_id"],
                "pair1_games": item["pair1_games"],
                "pair2_games": item["pair2_games"],
                "match_games": item["match_games"],
                "result_type": item.get(
                    "result_type",
                    TournamentMatch.RESULT_NORMAL,
                ),
                "winner_id": item["winner_id"],
                "next_match_id": item["next_match_id"],
                "next_slot": item["next_slot"],
                "match_label": item["match_label"],
            }
            if item.get("match_key"):
                update_fields["match_key"] = item["match_key"]

            TournamentMatch.objects.filter(id=item["id"]).update(
                **update_fields,
            )

        for item in payload["group_rankings"]:
            GroupRanking.objects.create(
                id=item["id"],
                group_id=item["group_id"],
                pair_id=item["pair_id"],
                wins=item["wins"],
                losses=item["losses"],
                games_won=item["games_won"],
                games_lost=item["games_lost"],
                game_diff=item["game_diff"],
                rank=item["rank"],
            )

        for item in payload["advancement_sources"]:
            AdvancementSource.objects.create(
                id=item["id"],
                target_league_entry_id=item["target_league_entry_id"],
                target_tournament_entry_id=item["target_tournament_entry_id"],
                source_type=item["source_type"],
                source_stage_id=item["source_stage_id"],
                source_group_id=item["source_group_id"],
                source_rank=item["source_rank"],
                source_match_id=item["source_match_id"],
                source_result=item["source_result"],
            )

        for item in payload["schedules"]:
            Schedule.objects.create(
                id=item["id"],
                schedule_block_id=item["schedule_block_id"],
                court_id=item["court_id"],
                order=item["order"],
                round_robin_match_id=item["round_robin_match_id"],
                tournament_match_id=item["tournament_match_id"],
                called=item["called"],
                started=item["started"],
                finished=item["finished"],
            )

        for item in payload["schedule_replacement_histories"]:
            ScheduleReplacementHistory.objects.create(
                id=item["id"],
                schedule_id=item["schedule_id"],
                original_match_id=item["original_match_id"],
                replacement_match_id=item["replacement_match_id"],
                replacement_label=item["replacement_label"],
                original_schedule_block_id=item["original_schedule_block_id"],
                original_court_id=item["original_court_id"],
                original_order=item["original_order"],
                original_called=item["original_called"],
                original_started=item["original_started"],
                original_finished=item["original_finished"],
                created_at=_parse_datetime_or_none(item["created_at"]),
                reverted_at=_parse_datetime_or_none(item["reverted_at"]),
            )

        restored_rr_ids = set(
            item["id"]
            for item in payload["round_robin_matches"]
        )
        deleted_extra_count = len(current_rr_ids - restored_rr_ids)

    return {
        "league_entries": len(payload["league_entries"]),
        "tournament_entries": len(payload["tournament_entries"]),
        "round_robin_matches": len(payload["round_robin_matches"]),
        "tournament_matches": len(payload["tournament_matches"]),
        "group_rankings": len(payload["group_rankings"]),
        "schedules": len(payload["schedules"]),
        "schedule_replacement_histories": len(
            payload["schedule_replacement_histories"]
        ),
        "advancement_sources": len(payload["advancement_sources"]),
        "deleted_extra_matches": deleted_extra_count,
    }


def _find_category_payload(snapshot, category):
    """大会全体スナップショットから指定カテゴリのJSONを取り出す。"""

    payload = snapshot.snapshot_json

    if payload.get("tournament_id") != category.tournament_id:
        raise ValidationError("スナップショットとカテゴリの大会が一致しません。")

    for category_payload in payload.get("categories", []):
        if category_payload.get("category_id") == category.id:
            return category_payload

    raise ValidationError(
        f"スナップショット内に {category.name} のデータがありません。"
    )


def restore_category_from_tournament_snapshot(snapshot, category):
    """大会全体スナップショットから、指定カテゴリだけを復元する。"""

    if snapshot.scope_type != OperationSnapshot.SCOPE_TOURNAMENT:
        raise ValidationError("大会全体スナップショットだけ指定できます。")

    if snapshot.tournament_id != category.tournament_id:
        raise ValidationError("スナップショットとカテゴリの大会が一致しません。")

    payload = _find_category_payload(snapshot, category)

    try:
        with transaction.atomic():
            _validate_category_day_addition(category, payload)
            result = _restore_category_payload(category, payload)
            connection.check_constraints()
    except IntegrityError as error:
        raise ValidationError(SNAPSHOT_STRUCTURE_DELETED_MESSAGE) from error

    return result


def restore_tournament_snapshot(snapshot):
    """大会全体スナップショットから、大会全体の進行・結果状態を復元する。"""

    if snapshot.scope_type != OperationSnapshot.SCOPE_TOURNAMENT:
        raise ValidationError("大会全体スナップショットだけ復元できます。")

    payload = snapshot.snapshot_json

    if payload.get("tournament_id") != snapshot.tournament_id:
        raise ValidationError("スナップショットと大会が一致しません。")

    category_payloads = payload.get("categories", [])
    category_ids = [
        category_payload.get("category_id")
        for category_payload in category_payloads
    ]
    categories = {
        category.id: category
        for category in Category.objects.filter(
            tournament=snapshot.tournament,
            id__in=category_ids,
        )
    }
    missing_category_ids = [
        category_id
        for category_id in category_ids
        if category_id not in categories
    ]

    if missing_category_ids:
        raise ValidationError(
            SNAPSHOT_STRUCTURE_DELETED_MESSAGE
        )

    totals = {
        "categories": 0,
        "league_entries": 0,
        "tournament_entries": 0,
        "round_robin_matches": 0,
        "tournament_matches": 0,
        "group_rankings": 0,
        "schedules": 0,
        "schedule_replacement_histories": 0,
        "advancement_sources": 0,
        "deleted_extra_matches": 0,
    }

    try:
        with transaction.atomic():
            for category_payload in category_payloads:
                _validate_category_day_addition(categories[category_payload["category_id"]], category_payload)
            Tournament.objects.filter(pk=snapshot.tournament_id).update(
                score_sheet_print_match_code=payload.get("score_sheet_print_match_code", True),
                score_sheet_print_match_key=payload.get("score_sheet_print_match_key", True),
            )
            ScheduleMoveHistory.objects.filter(tournament=snapshot.tournament).delete()
            Schedule.all_objects.filter(
                schedule_block__tournament=snapshot.tournament, is_ghost=True,
            ).delete()
            for category in categories.values():
                _category_schedule_queryset(category).delete()

            for category_payload in category_payloads:
                category = categories[category_payload["category_id"]]
                result = _restore_category_payload(
                    category,
                    category_payload,
                    validate_conflicts=False,
                    delete_existing_schedules=False,
                )
                totals["categories"] += 1
                totals["league_entries"] += result["league_entries"]
                totals["tournament_entries"] += result["tournament_entries"]
                totals["round_robin_matches"] += result["round_robin_matches"]
                totals["tournament_matches"] += result["tournament_matches"]
                totals["group_rankings"] += result["group_rankings"]
                totals["schedules"] += result["schedules"]
                totals["schedule_replacement_histories"] += result[
                    "schedule_replacement_histories"
                ]
                totals["advancement_sources"] += result["advancement_sources"]
                totals["deleted_extra_matches"] += result["deleted_extra_matches"]
            for key in ("schedule_ghosts", "schedule_move_histories"):
                for item in serializers.deserialize("python", payload.get(key, [])):
                    item.save()
            connection.check_constraints()
    except IntegrityError as error:
        raise ValidationError(SNAPSHOT_STRUCTURE_DELETED_MESSAGE) from error

    return totals


def restore_category_schedule_block_from_tournament_snapshot(
    snapshot,
    category,
    schedule_block,
):
    """大会全体スナップショットから、指定カテゴリ・日程区分の進行だけ戻す。"""

    if snapshot.scope_type != OperationSnapshot.SCOPE_TOURNAMENT:
        raise ValidationError("大会全体スナップショットだけ指定できます。")

    if snapshot.tournament_id != category.tournament_id:
        raise ValidationError("スナップショットとカテゴリの大会が一致しません。")

    if not isinstance(schedule_block, ScheduleBlock):
        raise ValidationError("日程区分が見つかりません。")

    if schedule_block.tournament_id != category.tournament_id:
        raise ValidationError("日程区分とカテゴリの大会が一致しません。")

    payload = _find_category_payload(snapshot, category)
    schedule_items = [
        item
        for item in payload.get("schedules", [])
        if item["schedule_block_id"] == schedule_block.id
    ]

    _validate_category_day_addition(category, payload)
    _validate_schedule_restore_conflicts(category, schedule_items)

    try:
        with transaction.atomic():
            _category_schedule_queryset(category).filter(
                Q(schedule_block=schedule_block) | Q(pk__in=[item["id"] for item in schedule_items])
            ).delete()

            created_count = 0

            for item in schedule_items:
                Schedule.objects.create(
                    id=item["id"],
                    schedule_block_id=item["schedule_block_id"],
                    court_id=item["court_id"],
                    order=item["order"],
                    round_robin_match_id=item["round_robin_match_id"],
                    tournament_match_id=item["tournament_match_id"],
                    called=item["called"],
                    started=item["started"],
                    finished=item["finished"],
                )
                created_count += 1
            connection.check_constraints()
    except IntegrityError as error:
        raise ValidationError(SNAPSHOT_STRUCTURE_DELETED_MESSAGE) from error

    return {
        "schedules": created_count,
        "schedule_block_id": schedule_block.id,
    }

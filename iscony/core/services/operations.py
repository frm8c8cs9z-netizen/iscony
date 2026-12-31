"""Core business operations.

リーグ結果入力、トーナメント結果入力、後続Stageへの反映、進行表の差し替えなど、
DBの状態を変える業務処理を集約する。

ビューは、フォーム入力を受け取り、成功/失敗時にどこへ戻るかを決める。
このファイルは、入力された結果を保存してよいか、順位を再計算するか、後続Stageへ
自動反映できるか、反映先に入力済み試合があるため止めるべきか、といった業務判断を扱う。

主な責務:
- 大会複製時に、構造は引き継ぎ、結果や進行状態は初期化する
- リーグ結果保存後に順位を再計算し、手動順位が古く残らないようにする
- トーナメント結果保存後に勝ち上がりを反映する
- Bye/シード通過のような構造上必要な winner を扱う
- 後続Stageへの自動反映と、反映できない場合の警告情報を管理する
- 進行表上の試合差し替えとUndo用履歴を扱う

ここでは、HTML表示、PDF出力、CSVの行パース、SVG座標計算は扱わない。
結果を変える処理を追加する場合は、スナップショットを取る必要があるか、
後続Stageへ影響するか、入力済みの後続試合を壊さないかを必ず確認する。
"""

from threading import local

from django.conf import settings
from django.db import transaction
from django.db.models import Max, Q

from django.core.exceptions import ValidationError
from django.utils import timezone

from ..helpers.tournament_codes import validate_tournament_code
from ..models import (
    AdvancementSource,
    Category,
    Court,
    Group,
    LeagueEntry,
    GroupRanking,
    Participant,
    ParticipantOrganizationValue,
    RoundRobinMatch,
    RoundRobinMatchLeg,
    Schedule,
    ScheduleBlock,
    ScheduleReplacementHistory,
    Stage,
    Tournament,
    TournamentBracket,
    TournamentBackup,
    TournamentOrganizationField,
    TournamentEntry,
    TournamentMatch,
    TournamentMatchLeg,
)
from ..selectors.tournament_brackets import build_tournament_round_data
from ..validators import validate_star_score
from .backups import create_tournament_backup
from .snapshots import create_stage_advancement_snapshot_once


_stage_advancement_result_state = local()


def _set_stage_advancement_result(applied_count, blockers):
    _stage_advancement_result_state.value = {
        "applied_count": applied_count,
        "blockers": list(blockers or []),
    }


def consume_stage_advancement_result():
    """直近の自動反映結果を取り出して消費する。"""

    result = getattr(_stage_advancement_result_state, "value", None)
    _stage_advancement_result_state.value = None
    return result


def schedule_import_lock_reason(schedule):
    """ScheduleがCSV再取込で上書きしてよいかを判定し、理由文言を返す。

    進行状態(呼出/試合中/完了)か結果入力済みのいずれかであれば、
    理由の文字列を返す。問題なければ空文字列を返す。
    """

    if schedule.called or schedule.started or schedule.finished:
        return "進行状態が入っています"

    if schedule.match_has_score:
        return "試合結果が入力済みです"

    return ""


def clone_tournament_without_results(source, *, name, code, owner=None):
    """大会構成を複製し、結果・進行状態は未入力へ戻す。"""

    if not isinstance(source, Tournament):
        raise ValidationError("複製元の大会を指定してください。")

    name = (name or "").strip()
    code = (code or "").strip().upper()

    if not name:
        raise ValidationError("複製先の大会名を入力してください。")

    if not code:
        raise ValidationError("複製先の大会コードを入力してください。")

    validate_tournament_code(code)

    name_candidates = Tournament.objects.filter(name=name)
    if owner is not None:
        name_candidates = name_candidates.filter(owner=owner)
    if name_candidates.exists():
        raise ValidationError(f"大会名が既に存在します: {name}")

    if Tournament.objects.filter(code=code).exists():
        raise ValidationError(f"大会コードが既に存在します: {code}")

    category_map = {}
    stage_map = {}
    participant_map = {}
    group_map = {}
    league_entry_map = {}
    schedule_block_map = {}
    court_map = {}
    bracket_map = {}
    tournament_entry_map = {}
    organization_field_map = {}
    clone_organization_fields_by_code = {}
    round_robin_match_map = {}
    tournament_match_map = {}

    with transaction.atomic():
        clone = Tournament.objects.create(
            owner=owner,
            name=name,
            code=code,
            start_date=source.start_date,
            default_match_games=source.default_match_games,
            public_notice=source.public_notice,
            is_public=source.is_public,
            organization_display_mode=source.organization_display_mode,
            score_sheet_template=source.score_sheet_template,
            score_sheet_print_match_code=source.score_sheet_print_match_code,
            score_sheet_print_match_key=source.score_sheet_print_match_key,
            default_league_entry_display_mode=source.default_league_entry_display_mode,
            default_league_score_color_mode=source.default_league_score_color_mode,
            default_tournament_entry_display_mode=source.default_tournament_entry_display_mode,
            default_tournament_layout_type=source.default_tournament_layout_type,
            default_champion_display_mode=source.default_champion_display_mode,
            default_single_champion_display_mode=source.default_single_champion_display_mode,
            default_split_champion_display_mode=source.default_split_champion_display_mode,
            default_tournament_score_display_mode=source.default_tournament_score_display_mode,
            default_tournament_score_color=source.default_tournament_score_color,
            default_champion_text_layout=source.default_champion_text_layout,
            default_single_champion_text_layout=source.default_single_champion_text_layout,
            default_split_champion_text_layout=source.default_split_champion_text_layout,
        )

        from .category_colors import get_tournament_palette
        from ..models import TournamentColor
        source_palette = get_tournament_palette(source)
        clone.colors.all().delete()
        color_map = {old.pk: TournamentColor.objects.create(
            tournament=clone, color=old.color, display_order=old.display_order,
        ) for old in source_palette}

        for old in Category.objects.filter(
            tournament=source,
        ).order_by("id"):
            category_map[old.id] = Category.objects.create(
                tournament=clone,
                name=old.name,
                display_order=old.display_order,
                color=color_map.get(old.color_id),
                print_paper=old.print_paper,
                print_orientation=old.print_orientation,
            )

        for old in TournamentOrganizationField.objects.filter(
            tournament=source,
        ).order_by("display_order", "code"):
            new_field = TournamentOrganizationField.objects.create(
                tournament=clone,
                code=old.code,
                label=old.label,
                display_order=old.display_order,
                is_active=old.is_active,
            )
            organization_field_map[old.id] = new_field
            clone_organization_fields_by_code[new_field.code] = new_field

        for old in Stage.objects.filter(
            category__tournament=source,
        ).order_by("id"):
            stage_map[old.id] = Stage.objects.create(
                category=category_map[old.category_id],
                code=old.code,
                name=old.name,
                stage_type=old.stage_type,
                leg_number_start=old.leg_number_start,
                show_leg_numbers=old.show_leg_numbers,
                print_columns=old.print_columns,
                print_continue=old.print_continue,
                display_order=old.display_order,
            )

        for old in Participant.objects.filter(
            category__tournament=source,
        ).order_by("id"):
            participant_map[old.id] = Participant.objects.create(
                category=category_map[old.category_id],
                entry_code=old.entry_code,
                organization=old.organization,
                player1_name=old.player1_name,
                player2_name=old.player2_name,
                original_player1_name=(
                    old.original_player1_name
                    or old.player1_name
                ),
                original_player1_short_name=(
                    old.original_player1_short_name
                    or ""
                ),
                original_player2_name=(
                    old.original_player2_name
                    or old.player2_name
                ),
                original_player2_short_name=(
                    old.original_player2_short_name
                    or ""
                ),
                current_player1_name=None,
                current_player1_short_name=None,
                current_player2_name=None,
                current_player2_short_name=None,
                has_day_player_change=False,
                display_order=old.display_order,
            )

        def clone_org_field_for_code(code):
            field = clone_organization_fields_by_code.get(code)
            if field:
                return field

            number = int(code.removeprefix("org"))
            field = TournamentOrganizationField.objects.create(
                tournament=clone,
                code=code,
                label=f"所属{number}",
                display_order=number,
                is_active=True,
            )
            clone_organization_fields_by_code[code] = field
            return field

        for old in ParticipantOrganizationValue.objects.filter(
            participant__category__tournament=source,
        ).select_related("field").order_by("id"):
            new_participant = participant_map.get(old.participant_id)
            new_field = organization_field_map.get(old.field_id)

            if not new_participant:
                continue

            if not new_field:
                new_field = clone_org_field_for_code(old.field.code)

            ParticipantOrganizationValue.objects.create(
                participant=new_participant,
                player_no=old.player_no,
                field=new_field,
                original_value=old.original_value,
            )

        org1_field = None

        for old_id, new_participant in participant_map.items():
            old = Participant.objects.get(id=old_id)

            if not old.organization:
                continue

            has_values = ParticipantOrganizationValue.objects.filter(
                participant=new_participant,
            ).exists()

            if has_values:
                continue

            if org1_field is None:
                org1_field = clone_org_field_for_code("org1")

            player_numbers = [1]
            if (old.player2_name or "").strip():
                player_numbers.append(2)

            for player_no in player_numbers:
                ParticipantOrganizationValue.objects.create(
                    participant=new_participant,
                    player_no=player_no,
                    field=org1_field,
                    original_value=old.organization,
                )

        for old in Group.objects.filter(
            category__tournament=source,
        ).order_by("id"):
            group_map[old.id] = Group.objects.create(
                hq_comment="",
                category=category_map[old.category_id],
                stage=stage_map.get(old.stage_id),
                planned_slot_count=old.planned_slot_count,
                name=old.name,
                display_order=old.display_order,
            )

        for old in LeagueEntry.objects.filter(
            category__tournament=source,
        ).order_by("id"):
            league_entry_map[old.id] = LeagueEntry.objects.create(
                category=category_map[old.category_id],
                group=group_map[old.group_id],
                participant=participant_map.get(old.participant_id),
                pair_code=old.pair_code,
                display_order=old.display_order,
                retired=False,
                retired_reason="",
            )

        for old in ScheduleBlock.objects.filter(
            tournament=source,
        ).order_by("id"):
            schedule_block_map[old.id] = ScheduleBlock.objects.create(
                tournament=clone,
                name=old.name,
                display_order=old.display_order,
            )

        for old in Court.objects.filter(
            tournament=source,
        ).order_by("id"):
            court_map[old.id] = Court.objects.create(
                tournament=clone,
                name=old.name,
                display_order=old.display_order,
            )

        for old in TournamentBracket.objects.filter(
            category__tournament=source,
        ).order_by("id"):
            bracket_map[old.id] = TournamentBracket.objects.create(
                hq_comment="",
                category=category_map[old.category_id],
                stage=stage_map.get(old.stage_id),
                name=old.name,
                display_order=old.display_order,
                use_tournament_defaults=old.use_tournament_defaults,
                layout_type=old.layout_type,
                score_display_mode=old.score_display_mode,
                champion_display_mode=old.champion_display_mode,
                champion_text_layout=old.champion_text_layout,
                entry_display_mode=old.entry_display_mode,
            )

        for old in TournamentEntry.objects.filter(
            bracket__category__tournament=source,
        ).order_by("id"):
            tournament_entry_map[old.id] = TournamentEntry.objects.create(
                bracket=bracket_map[old.bracket_id],
                leg_number=old.leg_number,
                leg_branch=old.leg_branch,
                participant=participant_map.get(old.participant_id),
                pair_code=old.pair_code,
                display_order=old.display_order,
                source_pair=league_entry_map.get(old.source_pair_id),
                start_round=old.start_round,
            )

        for old in RoundRobinMatch.objects.filter(
            group__category__tournament=source,
        ).order_by("id"):
            round_robin_match_map[old.id] = RoundRobinMatch.objects.create(
                group=group_map[old.group_id],
                pair1=league_entry_map[old.pair1_id],
                pair2=league_entry_map[old.pair2_id],
                meeting_number=old.meeting_number,
                counts_for_ranking=old.counts_for_ranking,
                note=old.note,
                result_type=RoundRobinMatch.RESULT_NORMAL,
                pair1_games=None,
                pair2_games=None,
                match_games=old.match_games,
                completed=False,
                match_key=old.match_key,
            )

        old_tournament_matches = list(
            TournamentMatch.objects.filter(
                bracket__category__tournament=source,
            ).order_by("id")
        )
        for old in old_tournament_matches:
            tournament_match_map[old.id] = TournamentMatch.objects.create(
                bracket=bracket_map[old.bracket_id],
                round_number=old.round_number,
                match_number=old.match_number,
                match_code=old.match_code,
                match_label=old.match_label,
                pair1=tournament_entry_map.get(old.pair1_id),
                pair2=tournament_entry_map.get(old.pair2_id),
                pair1_games=None,
                pair2_games=None,
                match_games=old.match_games,
                result_type=TournamentMatch.RESULT_NORMAL,
                winner=None,
                next_match=None,
                next_slot=old.next_slot,
                match_key=old.match_key,
            )

        for old in old_tournament_matches:
            if old.next_match_id:
                TournamentMatch.objects.filter(
                    id=tournament_match_map[old.id].id,
                ).update(
                    next_match=tournament_match_map.get(old.next_match_id),
                )

        for old in old_tournament_matches:
            if (
                not old.winner_id
                or not old.next_match_id
                or not old.next_slot
            ):
                continue

            if (
                old.pair1_games is None
                and old.pair2_games is None
                and old.result_type == TournamentMatch.RESULT_NORMAL
            ):
                continue

            new_next = tournament_match_map.get(old.next_match_id)
            new_winner = tournament_entry_map.get(old.winner_id)

            if not new_next or not new_winner:
                continue

            update = {}

            if (
                old.next_slot == "pair1"
                and new_next.pair1_id == new_winner.id
            ):
                update["pair1"] = None

            if (
                old.next_slot == "pair2"
                and new_next.pair2_id == new_winner.id
            ):
                update["pair2"] = None

            if update:
                TournamentMatch.objects.filter(
                    id=new_next.id,
                ).update(**update)

        for bracket in TournamentBracket.objects.filter(
            category__tournament=clone,
        ):
            advance_tournament_bye_winners(bracket)

        sources = AdvancementSource.objects.filter(
            Q(target_league_entry__category__tournament=source)
            | Q(target_tournament_entry__bracket__category__tournament=source)
        ).order_by("id")
        for old in sources:
            new = AdvancementSource.objects.create(
                target_league_entry=league_entry_map.get(
                    old.target_league_entry_id
                ),
                target_tournament_entry=tournament_entry_map.get(
                    old.target_tournament_entry_id
                ),
                source_type=old.source_type,
                source_stage=stage_map.get(old.source_stage_id),
                source_group=group_map.get(old.source_group_id),
                source_rank=old.source_rank,
                source_match=tournament_match_map.get(old.source_match_id),
                source_result=old.source_result,
            )

            if new.target_league_entry_id:
                LeagueEntry.objects.filter(
                    id=new.target_league_entry_id,
                ).update(
                    participant=None,
                    retired=False,
                    retired_reason="",
                )

            if new.target_tournament_entry_id:
                TournamentEntry.objects.filter(
                    id=new.target_tournament_entry_id,
                ).update(
                    participant=None,
                    source_pair=None,
                )

        schedule_orders = {}
        for old in Schedule.objects.filter(
            court__tournament=source,
        ).order_by("schedule_block_id", "court_id", "order", "id"):
            key = (old.schedule_block_id, old.court_id)
            schedule_orders[key] = schedule_orders.get(key, 0) + 1
            referee = {"referee_note": old.referee_note}
            if old.referee_participant_id:
                referee["referee_participant"] = participant_map.get(
                    old.referee_participant_id
                )
            elif old.referee_source_type:
                source_refs = {
                    "referee_source_stage": stage_map.get(old.referee_source_stage_id),
                    "referee_source_group": group_map.get(old.referee_source_group_id),
                    "referee_source_match": tournament_match_map.get(old.referee_source_match_id),
                }
                # 参照先の一部だけを複製して、不完全な進出元指定を残さない。
                missing_reference = any(
                    getattr(old, f"{field}_id") is not None and value is None
                    for field, value in source_refs.items()
                )
                if not missing_reference:
                    referee.update(
                        source_refs,
                        referee_source_type=old.referee_source_type,
                        referee_source_rank=old.referee_source_rank,
                        referee_source_result=old.referee_source_result,
                    )
            Schedule.objects.create(
                schedule_block=schedule_block_map[old.schedule_block_id],
                court=court_map[old.court_id],
                order=schedule_orders[key],
                round_robin_match=round_robin_match_map.get(
                    old.round_robin_match_id
                ),
                tournament_match=tournament_match_map.get(
                    old.tournament_match_id
                ),
                called=False,
                started=False,
                finished=False,
                **referee,
            )

    return clone


def _cache_league_rank_references(cache, group_ids):
    """読み取りチェック内だけで共有する、リーグ別の確定状況。"""

    group_ids = set(group_ids) - cache.keys()
    if not group_ids:
        return

    pending_groups = set(RoundRobinMatch.objects.filter(
        group_id__in=group_ids,
        counts_for_ranking=True,
    ).filter(
        Q(pair1_games__isnull=True) | Q(pair2_games__isnull=True)
    ).values_list("group_id", flat=True))
    for group_id in group_ids:
        cache[group_id] = (group_id in pending_groups, {})
    for ranking in GroupRanking.objects.filter(
        group_id__in=group_ids,
    ).select_related("pair"):
        cache[ranking.group_id][1].setdefault(ranking.rank, []).append(ranking.pair)


def _resolve_rank_or_result_reference(
        source_type,
        source_group,
        source_rank,
        source_match,
        source_result,
        *,
        label,
        cache=None):
    """
    リーグ順位(source_group+source_rank)またはトーナメント結果
    (source_match+source_result)の参照から、確定した参加枠を1件取得する。
    まだ確定していなければ ValidationError を送出する。
    """

    if source_type == AdvancementSource.SOURCE_LEAGUE_RANK:
        if cache is not None:
            group_id = source_group.pk if source_group else None
            _cache_league_rank_references(cache, [group_id])
            unfinished, rankings_by_rank = cache[group_id]
            if unfinished:
                raise ValidationError(
                    f"{label}: 順位計算対象の試合が完了していません。"
                )
            pairs = rankings_by_rank.get(source_rank, [])
            if len(pairs) != 1:
                raise ValidationError(
                    f"{label}: {source_rank}位を1ペアに確定してください。"
                )
            return pairs[0]

        if RoundRobinMatch.objects.filter(
            group=source_group,
            counts_for_ranking=True,
        ).filter(
            Q(pair1_games__isnull=True)
            | Q(pair2_games__isnull=True)
        ).exists():
            raise ValidationError(
                f"{label}: 順位計算対象の試合が完了していません。"
            )

        rankings = GroupRanking.objects.filter(
            group=source_group,
            rank=source_rank,
        ).select_related("pair__participant")

        if rankings.count() != 1:
            raise ValidationError(
                f"{label}: {source_rank}位を1ペアに確定してください。"
            )

        return rankings.first().pair

    if source_type == AdvancementSource.SOURCE_TOURNAMENT_RESULT:
        match = source_match

        if match and match.is_empty_seed_match:
            raise ValidationError(f"{label}: 内部通過試合は進出元に指定できません。")

        if not match or not match.winner:
            raise ValidationError(
                f"{label}: トーナメント結果が確定していません。"
            )

        if source_result == AdvancementSource.RESULT_WINNER:
            return match.winner

        if source_result == AdvancementSource.RESULT_LOSER:
            if not match.pair1 or not match.pair2:
                raise ValidationError(
                    f"{label}: 対戦ペアが確定していません。"
                )

            return match.pair2 if match.winner_id == match.pair1_id else match.pair1

    raise ValidationError(f"{label}: 進出元設定を確認してください。")


def _resolved_advancement_entry(source, *, cache=None):
    """進出元設定から、確定した参加枠を1件取得する。"""

    return _resolve_rank_or_result_reference(
        source.source_type,
        source.source_group,
        source.source_rank,
        source.source_match,
        source.source_result,
        label=source.label,
        cache=cache,
    )


def schedule_match_participant_ids(schedule):
    """Scheduleが指す試合に出ている参加者(Participant)のIDの集合を返す。"""

    match = schedule.match
    participant_ids = set()

    for entry in (match.pair1, match.pair2):
        if entry and entry.participant_id:
            participant_ids.add(entry.participant_id)

    return participant_ids


def day_of_referee_status_map(schedule_block):
    """
    schedule_block内の各コートについて、「結果未入力のうち試合順が一番若いもの」を
    進行中(in_progress)、「2番目に若いもの」を次の試合(next)とみなし、
    その試合に出ているParticipant ID -> {"status": ..., "court_name": ..., "order": ...}
    のdictを返す。
    1つのコートに結果未入力の試合が1件もなければ何も登録しない。
    同じParticipantが複数コートの対象に該当する場合は、in_progressを優先する。
    """

    schedules = list(
        Schedule.objects.filter(
            schedule_block=schedule_block,
        ).select_related(
            "court",
            "round_robin_match__pair1__participant",
            "round_robin_match__pair2__participant",
            "tournament_match__pair1__participant",
            "tournament_match__pair2__participant",
        ).order_by("court_id", "order")
    )

    schedules_by_court = {}
    for schedule in schedules:
        schedules_by_court.setdefault(schedule.court_id, []).append(schedule)

    status_map = {}

    for court_schedules in schedules_by_court.values():
        pending = [
            schedule for schedule in court_schedules
            if not schedule.match_has_score
        ]

        for index, status in ((0, "in_progress"), (1, "next")):
            if index >= len(pending):
                continue

            target_schedule = pending[index]
            info = {
                "status": status,
                "court_name": target_schedule.court.name,
                "order": target_schedule.order,
            }

            for participant_id in schedule_match_participant_ids(
                    target_schedule):
                existing = status_map.get(participant_id)
                if existing and existing["status"] == "in_progress":
                    continue
                status_map[participant_id] = info

    return status_map


def resolve_schedule_referee(schedule):
    """
    Scheduleの審判指定を解決する。
    - 参加者が直接指定されていれば、その参加者を返す。
    - 進出元参照が指定されていて、まだ結果が確定していなければ None を返す
      (エラーにはしない。審判についてはこれが通常の状態のため)。
    - 進出元参照が指定されていて結果が確定していれば、解決した参加者を返す。
    - どちらも指定されていなければ None を返す。
    """

    if schedule.referee_participant_id:
        return schedule.referee_participant

    if schedule.referee_source_type:
        try:
            return _resolve_rank_or_result_reference(
                schedule.referee_source_type,
                schedule.referee_source_group,
                schedule.referee_source_rank,
                schedule.referee_source_match,
                schedule.referee_source_result,
                label=schedule.referee_source_label,
            )
        except ValidationError:
            return None

    return None


def schedule_referee_key(schedule):
    """
    Scheduleの審判指定を、重複比較用のキーに変換する。
    - 直接指定: ("participant", participant_id)
    - 進出元参照で解決済み: ("participant", 解決したentryのparticipant_id)
      (直接指定と同じ人物を指していれば同じキーになる)
    - 進出元参照で未解決: ("source", source_type, group_id, rank)
      または ("source", source_type, match_id, result)
    - 審判未指定: None
    """

    if schedule.referee_participant_id:
        return ("participant", schedule.referee_participant_id)

    if schedule.referee_source_type:
        resolved_entry = resolve_schedule_referee(schedule)
        if resolved_entry and resolved_entry.participant_id:
            return ("participant", resolved_entry.participant_id)

        if schedule.referee_source_type == AdvancementSource.SOURCE_LEAGUE_RANK:
            return (
                "source",
                schedule.referee_source_type,
                schedule.referee_source_group_id,
                schedule.referee_source_rank,
            )

        return (
            "source",
            schedule.referee_source_type,
            schedule.referee_source_match_id,
            schedule.referee_source_result,
        )

    return None


def schedule_umpire_conflict_groups(schedules):
    """同じ日程区分・順番で同じ審判を指定した、2件以上の日程の組を返す。"""

    grouped = {}
    for schedule in schedules:
        key = schedule_referee_key(schedule)
        if key:
            grouped.setdefault(
                (schedule.schedule_block_id, schedule.order), {}
            ).setdefault(key, []).append(schedule)

    return [
        (key, schedule_list)
        for key_map in grouped.values()
        for key, schedule_list in key_map.items()
        if len(schedule_list) >= 2
    ]


def schedule_referee_source_key(
        source_type,
        group=None,
        rank=None,
        source_match=None,
        result="",
        *,
        label=""):
    """審判の進出元候補を、Schedule保存前に重複比較用キーへ変換する。"""

    try:
        resolved_entry = _resolve_rank_or_result_reference(
            source_type,
            group,
            rank,
            source_match,
            result,
            label=label,
        )
        if resolved_entry.participant_id:
            return ("participant", resolved_entry.participant_id)
    except ValidationError:
        pass

    if source_type == AdvancementSource.SOURCE_LEAGUE_RANK:
        return ("source", source_type, group.id if group else None, rank)

    return (
        "source",
        source_type,
        source_match.id if source_match else None,
        result,
    )


def schedule_referee_conflicts_at_same_order(schedule):
    """
    schedule と同じ schedule_block・同じ order(=同時進行とみなす)の、
    他のコートのScheduleについて、審判キーごとに割り当て済みのScheduleを返す。
    戻り値: {referee_key: Schedule} (schedule自身は除く)
    """

    others = Schedule.objects.filter(
        schedule_block_id=schedule.schedule_block_id,
        order=schedule.order,
    ).exclude(
        id=schedule.id,
    ).select_related(
        "court",
        "referee_participant",
        "referee_source_group",
        "referee_source_match__bracket",
    )
    others = list(others)
    AdvancementSource.prepare_tournament_result_labels(
        other.referee_source_match for other in others if other.referee_source_match_id
    )

    result = {}
    for other in others:
        key = schedule_referee_key(other)
        if key:
            result[key] = other

    return result


def league_rank_advances_further(group, rank):
    """このグループの順位を進出元として参照するAdvancementSourceが存在するか。"""

    return AdvancementSource.objects.filter(
        source_type=AdvancementSource.SOURCE_LEAGUE_RANK,
        source_group=group,
        source_rank=rank,
    ).exists()


def tournament_result_advances_further(match, result):
    """このマッチの勝敗を進出元として参照するAdvancementSourceが存在するか。"""

    return AdvancementSource.objects.filter(
        source_type=AdvancementSource.SOURCE_TOURNAMENT_RESULT,
        source_match=match,
        source_result=result,
    ).exists()


def _target_has_score(target):
    """進出先の枠を使う試合で結果入力が始まっているか確認する。"""

    if isinstance(target, LeagueEntry):
        return RoundRobinMatch.objects.filter(
            Q(pair1=target) | Q(pair2=target)
        ).filter(
            Q(pair1_games__isnull=False)
            | Q(pair2_games__isnull=False)
        ).exists()

    return TournamentMatch.objects.filter(
        Q(pair1=target) | Q(pair2=target)
    ).filter(
        Q(pair1_games__isnull=False)
        | Q(pair2_games__isnull=False)
    ).exists()


def _advancement_target(source):
    """進出元設定が紐づいている進出先枠を返す。"""

    return (
        source.target_league_entry
        or source.target_tournament_entry
    )


def inspect_stage_advancement_readiness(source_stage):
    """Stage内の進出元設定がすべて反映可能かを確認する。"""

    if not isinstance(source_stage, Stage):
        raise ValidationError("確認対象のStageを指定してください。")

    sources = list(
        AdvancementSource.objects.select_related(
            "target_league_entry",
            "target_tournament_entry",
            "source_group",
            "source_match",
            "source_stage",
        ).filter(
            source_stage=source_stage,
        )
    )

    if not sources:
        return {
            "ready": False,
            "source_count": 0,
            "blockers": ["このStageを参照する後続枠はありません。"],
        }

    # 元の取得順を保つ。JOIN追加だけでもDBの実行計画によりblockersの順が変わる。
    tournament_source_ids = [source.pk for source in sources if source.source_match_id]
    if tournament_source_ids:
        loaded_sources = {
            source.pk: source
            for source in AdvancementSource.objects.filter(
                pk__in=tournament_source_ids,
            ).select_related(
                "source_match__winner", "source_match__pair1", "source_match__pair2",
                "source_match__bracket",
            )
        }
        for source in sources:
            if source.pk in loaded_sources:
                source.source_match = loaded_sources[source.pk].source_match
        AdvancementSource.prepare_tournament_result_labels(
            source.source_match for source in sources if source.source_match_id
        )

    cache = {}
    _cache_league_rank_references(cache, [
        source.source_group_id for source in sources
        if source.source_type == AdvancementSource.SOURCE_LEAGUE_RANK
    ])
    # 反映待ちの枠も、結果入力の有無を対象群ごとに確認する。
    def scored_targets(model, target_ids):
        if not target_ids:
            return set()
        matches = model.objects.filter(
            Q(pair1_id__in=target_ids) | Q(pair2_id__in=target_ids),
        ).filter(
            Q(pair1_games__isnull=False) | Q(pair2_games__isnull=False),
        ).values_list("pair1_id", "pair2_id")
        return {pair_id for pair_ids in matches for pair_id in pair_ids}

    scored_league_targets = scored_targets(RoundRobinMatch, {
        source.target_league_entry_id for source in sources
        if source.target_league_entry_id is not None
    })
    scored_tournament_targets = scored_targets(TournamentMatch, {
        source.target_tournament_entry_id for source in sources
        if source.target_tournament_entry_id is not None
    })
    blockers = []

    for source in sources:
        target = (
            source.target_league_entry
            or source.target_tournament_entry
        )

        try:
            source_entry = _resolved_advancement_entry(source, cache=cache)
        except ValidationError as error:
            blockers.extend(error.messages)
            continue

        if not target:
            blockers.append(
                f"{source.label}: 進出先枠が見つかりません。"
            )
            continue

        current_state = _target_advancement_state(target)
        desired_state = _desired_advancement_state(source_entry, target)

        scored_target_ids = (
            scored_league_targets if isinstance(target, LeagueEntry)
            else scored_tournament_targets
        )
        if current_state != desired_state and target.pk in scored_target_ids:
            blockers.append(
                f"{target.code}: 後続枠の試合結果が入力済みのため変更できません。"
            )

    return {
        "ready": not blockers,
        "source_count": len(sources),
        "blockers": blockers,
    }


def auto_apply_stage_advancements_if_ready(source_stage):
    """Stage内の進出元を、確定状況に合わせて自動で反映・消し戻しする。"""

    if not AdvancementSource.objects.filter(
        source_stage=source_stage,
    ).exists():
        _set_stage_advancement_result(0, [])
        return 0

    applied_count, blockers = apply_ready_stage_advancements(source_stage)
    _set_stage_advancement_result(applied_count, blockers)
    return applied_count


def _lock_stage_advancement_targets(sources):
    """進出先枠を更新前提でロックし、IDから引けるようにする。"""

    league_target_ids = [
        source.target_league_entry_id
        for source in sources
        if source.target_league_entry_id
    ]
    tournament_target_ids = [
        source.target_tournament_entry_id
        for source in sources
        if source.target_tournament_entry_id
    ]

    league_targets = {}
    tournament_targets = {}

    if league_target_ids:
        league_targets = {
            target.id: target
            for target in LeagueEntry.objects.select_for_update().filter(
                id__in=league_target_ids,
            )
        }

    if tournament_target_ids:
        tournament_targets = {
            target.id: target
            for target in TournamentEntry.objects.select_for_update().filter(
                id__in=tournament_target_ids,
            )
        }

    return league_targets, tournament_targets


def _target_advancement_state(target):
    """現在の進出先枠の反映状態を比較用の組にする。"""

    if isinstance(target, TournamentEntry):
        return (target.participant_id, target.source_pair_id)

    return (target.participant_id, None)


def _desired_advancement_state(source_entry, target):
    """進出元から見た、進出先枠に入るべき状態を返す。"""

    if source_entry is None:
        return (None, None)

    desired_source_pair_id = None
    if isinstance(target, TournamentEntry) and isinstance(source_entry, LeagueEntry):
        desired_source_pair_id = source_entry.id

    return (source_entry.participant_id, desired_source_pair_id)


def _sync_stage_advancement_targets(
    source_stage,
    sources,
    *,
    strict=False,
    allow_partial=False,
):
    """進出先枠を、現時点の進出元に合わせて同期する。"""

    league_targets, tournament_targets = _lock_stage_advancement_targets(sources)

    planned = []
    blockers = []

    for source in sources:
        if source.target_league_entry_id:
            target = league_targets.get(source.target_league_entry_id)
        else:
            target = tournament_targets.get(source.target_tournament_entry_id)

        if not target:
            blockers.append(
                f"{source.label}: 進出先枠が見つかりません。"
            )
            continue

        try:
            source_entry = _resolved_advancement_entry(source)
        except ValidationError as error:
            if strict:
                blockers.extend(error.messages)
                if not allow_partial:
                    continue
            source_entry = None

        current_state = _target_advancement_state(target)
        desired_state = _desired_advancement_state(source_entry, target)

        if current_state != desired_state and _target_has_score(target):
            blockers.append(
                f"{target.code}: 後続枠の試合結果が入力済みのため変更できません。"
            )
            if not allow_partial:
                continue
            else:
                continue

        planned.append((target, source_entry, current_state, desired_state))

    if blockers and not allow_partial:
        return 0, blockers, None

    changed_items = [
        item
        for item in planned
        if item[2] != item[3]
    ]

    snapshot_info = None
    if strict or changed_items:
        if getattr(settings, "ENABLE_AUTO_OPERATION_SNAPSHOT", True):
            snapshot_info = create_stage_advancement_snapshot_once(source_stage)

    if not changed_items:
        return (len(planned) if strict else 0), blockers, snapshot_info

    if snapshot_info is None and getattr(settings, "ENABLE_AUTO_OPERATION_SNAPSHOT", True):
        snapshot_info = create_stage_advancement_snapshot_once(source_stage)

    for target, source_entry, _, _ in changed_items:
        target.participant = (
            source_entry.participant
            if source_entry
            else None
        )

        update_fields = [
            "participant",
        ]

        if isinstance(target, TournamentEntry):
            target.source_pair = (
                source_entry
                if isinstance(source_entry, LeagueEntry)
                else None
            )
            update_fields.append("source_pair")

        target.save(update_fields=update_fields)

    return (
        len(planned) if strict else len(changed_items),
        blockers,
        snapshot_info,
    )


def apply_ready_stage_advancements(source_stage, *, include_snapshot_info=False):
    """Stage内の進出元を、確定状況に合わせて自動で同期する。"""

    if not isinstance(source_stage, Stage):
        raise ValidationError("反映元Stageを指定してください。")

    with transaction.atomic():
        sources = list(
            AdvancementSource.objects.select_for_update().filter(
                source_stage=source_stage,
            )
        )

        if not sources:
            raise ValidationError("このStageを参照する後続枠はありません。")

        applied_count, blockers, snapshot_info = _sync_stage_advancement_targets(
            source_stage,
            sources,
            strict=False,
            allow_partial=True,
        )

        if include_snapshot_info:
            return applied_count, snapshot_info, blockers

        return applied_count, blockers


def apply_stage_advancements(source_stage, *, include_snapshot_info=False):
    """確定済みStage結果をAdvancementSourceに従って後続枠へ反映する。"""

    if not isinstance(source_stage, Stage):
        raise ValidationError("反映元Stageを指定してください。")

    with transaction.atomic():
        sources = list(
            AdvancementSource.objects.select_for_update().filter(
                source_stage=source_stage,
            )
        )

        if not sources:
            raise ValidationError("このStageを参照する後続枠はありません。")

        applied_count, blockers, snapshot_info = _sync_stage_advancement_targets(
            source_stage,
            sources,
            strict=True,
        )

        if blockers:
            raise ValidationError(blockers)

        if include_snapshot_info:
            return applied_count, snapshot_info

        return applied_count


def _advancement_piece_conflict(source_group, source_rank, *, exclude_id=None):
    """指定した進出元ピース(グループ×順位)が既に使われているかを返す。"""

    conflicts = AdvancementSource.objects.filter(
        source_type=AdvancementSource.SOURCE_LEAGUE_RANK,
        source_group=source_group,
        source_rank=source_rank,
    )

    if exclude_id:
        conflicts = conflicts.exclude(id=exclude_id)

    return conflicts.first()


def _advancement_piece_conflict_for_tournament_result(
    source_match,
    source_result,
    *,
    exclude_id=None,
):
    """指定した進出元ピース(試合×勝者/敗者)が既に使われているかを返す。"""

    conflicts = AdvancementSource.objects.filter(
        source_type=AdvancementSource.SOURCE_TOURNAMENT_RESULT,
        source_match=source_match,
        source_result=source_result,
    )

    if exclude_id:
        conflicts = conflicts.exclude(id=exclude_id)

    return conflicts.first()


def assign_league_entry_advancement_piece(entry, source_group, source_rank):
    """LeagueEntryに進出元ピース(グループ×順位)を割り当てる。"""

    stage = entry.group.stage

    if not stage or not stage.advancement_source_stage_id:
        raise ValidationError(
            "このStageは進出元Stageが設定されていません。"
        )

    if source_group.stage_id != stage.advancement_source_stage_id:
        raise ValidationError(
            "このStageの進出元Stageと一致しないグループです。"
        )

    if _target_has_score(entry):
        raise ValidationError(
            "結果入力済みの試合があるため、進出元を割り当てできません。"
        )

    if entry.participant_id is not None:
        raise ValidationError(
            "この枠には参加者が割り当てられています。"
        )

    if hasattr(entry, "advancement_source"):
        raise ValidationError(
            "この枠には既に進出元が割り当てられています。"
        )

    if _advancement_piece_conflict(source_group, source_rank):
        raise ValidationError(
            "この進出元は既に他の枠に割り当てられています。"
        )

    source = AdvancementSource(
        target_league_entry=entry,
        source_type=AdvancementSource.SOURCE_LEAGUE_RANK,
        source_stage=source_group.stage,
        source_group=source_group,
        source_rank=source_rank,
    )
    source.full_clean()
    source.save()

    return source


def assign_league_entry_advancement_piece_from_tournament_result(
    entry,
    source_match,
    source_result,
):
    """LeagueEntryに進出元ピース(トーナメント試合×勝者/敗者)を割り当てる。"""

    stage = entry.group.stage

    if not stage or not stage.advancement_source_stage_id:
        raise ValidationError(
            "このStageは進出元Stageが設定されていません。"
        )

    if source_match.bracket.stage_id != stage.advancement_source_stage_id:
        raise ValidationError(
            "このStageの進出元Stageと一致しない試合です。"
        )

    if _target_has_score(entry):
        raise ValidationError(
            "結果入力済みの試合があるため、進出元を割り当てできません。"
        )

    if entry.participant_id is not None:
        raise ValidationError(
            "この枠には参加者が割り当てられています。"
        )

    if hasattr(entry, "advancement_source"):
        raise ValidationError(
            "この枠には既に進出元が割り当てられています。"
        )

    if _advancement_piece_conflict_for_tournament_result(
        source_match,
        source_result,
    ):
        raise ValidationError(
            "この進出元は既に他の枠に割り当てられています。"
        )

    source = AdvancementSource(
        target_league_entry=entry,
        source_type=AdvancementSource.SOURCE_TOURNAMENT_RESULT,
        source_stage=source_match.bracket.stage,
        source_match=source_match,
        source_result=source_result,
    )
    source.full_clean()
    source.save()

    return source


def unassign_league_entry_advancement_piece(entry):
    """LeagueEntryの進出元割当を解除する。"""

    try:
        source = entry.advancement_source
    except AdvancementSource.DoesNotExist:
        raise ValidationError("この枠には進出元が割り当てられていません。")

    if _target_has_score(entry):
        raise ValidationError(
            "結果入力済みの試合があるため、進出元の割当を解除できません。"
        )

    source.delete()


def move_league_entry_advancement_piece(source_entry, target_entry):
    """
    source_entry に割り当てられている進出元を target_entry へ移動する。

    target_entry が未割当なら、進出元をそこへ付け替える。target_entry に
    既に別の進出元が割り当たっている場合は、swap_advancement_sources を
    使って入れ替える(結果入力済みロックは同関数が確認する)。
    """

    if source_entry.id == target_entry.id:
        raise ValidationError("移動元と移動先が同じ枠です。")

    source_stage = source_entry.group.stage
    target_stage = target_entry.group.stage

    if (
        not source_stage
        or not target_stage
        or source_stage.advancement_source_stage_id
        != target_stage.advancement_source_stage_id
    ):
        raise ValidationError(
            "異なる進出元Stageを参照する枠の間では移動できません。"
        )

    try:
        source = source_entry.advancement_source
    except AdvancementSource.DoesNotExist:
        raise ValidationError("この枠には進出元が割り当てられていません。")

    if target_entry.participant_id is not None:
        raise ValidationError(
            "移動先の枠には参加者が割り当てられています。"
        )

    try:
        target_source = target_entry.advancement_source
    except AdvancementSource.DoesNotExist:
        target_source = None

    if target_source is not None:
        swap_advancement_sources(source, target_source)

        return {
            "mode": "swap",
            "source_entry": source_entry,
            "target_entry": target_entry,
        }

    if _target_has_score(source_entry) or _target_has_score(target_entry):
        raise ValidationError(
            "結果入力済みの試合があるため、移動できません。"
        )

    with transaction.atomic():
        source.target_league_entry = target_entry
        source.full_clean()
        source.save(update_fields=["target_league_entry"])

    return {
        "mode": "move",
        "source_entry": source_entry,
        "target_entry": target_entry,
    }


def assign_tournament_entry_advancement_piece(entry, source_group, source_rank):
    """TournamentEntryに進出元ピース(グループ×順位)を割り当てる。"""

    stage = entry.bracket.stage

    if not stage or not stage.advancement_source_stage_id:
        raise ValidationError(
            "このStageは進出元Stageが設定されていません。"
        )

    if source_group.stage_id != stage.advancement_source_stage_id:
        raise ValidationError(
            "このStageの進出元Stageと一致しないグループです。"
        )

    if _target_has_score(entry):
        raise ValidationError(
            "結果入力済みの試合があるため、進出元を割り当てできません。"
        )

    if entry.participant_id is not None:
        raise ValidationError(
            "この枠には参加者が割り当てられています。"
        )

    if hasattr(entry, "advancement_source"):
        raise ValidationError(
            "この枠には既に進出元が割り当てられています。"
        )

    if _advancement_piece_conflict(source_group, source_rank):
        raise ValidationError(
            "この進出元は既に他の枠に割り当てられています。"
        )

    source = AdvancementSource(
        target_tournament_entry=entry,
        source_type=AdvancementSource.SOURCE_LEAGUE_RANK,
        source_stage=source_group.stage,
        source_group=source_group,
        source_rank=source_rank,
    )
    source.full_clean()
    source.save()

    return source


def assign_tournament_entry_advancement_piece_from_tournament_result(
    entry,
    source_match,
    source_result,
):
    """TournamentEntryに進出元ピース(トーナメント試合×勝者/敗者)を割り当てる。"""

    stage = entry.bracket.stage

    if not stage or not stage.advancement_source_stage_id:
        raise ValidationError(
            "このStageは進出元Stageが設定されていません。"
        )

    if source_match.bracket.stage_id != stage.advancement_source_stage_id:
        raise ValidationError(
            "このStageの進出元Stageと一致しない試合です。"
        )

    if _target_has_score(entry):
        raise ValidationError(
            "結果入力済みの試合があるため、進出元を割り当てできません。"
        )

    if entry.participant_id is not None:
        raise ValidationError(
            "この枠には参加者が割り当てられています。"
        )

    if hasattr(entry, "advancement_source"):
        raise ValidationError(
            "この枠には既に進出元が割り当てられています。"
        )

    if _advancement_piece_conflict_for_tournament_result(
        source_match,
        source_result,
    ):
        raise ValidationError(
            "この進出元は既に他の枠に割り当てられています。"
        )

    source = AdvancementSource(
        target_tournament_entry=entry,
        source_type=AdvancementSource.SOURCE_TOURNAMENT_RESULT,
        source_stage=source_match.bracket.stage,
        source_match=source_match,
        source_result=source_result,
    )
    source.full_clean()
    source.save()

    return source


def unassign_tournament_entry_advancement_piece(entry):
    """TournamentEntryの進出元割当を解除する。"""

    try:
        source = entry.advancement_source
    except AdvancementSource.DoesNotExist:
        raise ValidationError("この枠には進出元が割り当てられていません。")

    if _target_has_score(entry):
        raise ValidationError(
            "結果入力済みの試合があるため、進出元の割当を解除できません。"
        )

    source.delete()


def move_tournament_entry_advancement_piece(source_entry, target_entry):
    """
    source_entry に割り当てられている進出元を target_entry へ移動する。

    target_entry が未割当なら、進出元をそこへ付け替える。target_entry に
    既に別の進出元が割り当たっている場合は、swap_advancement_sources を
    使って入れ替える(結果入力済みロックは同関数が確認する)。
    """

    if source_entry.id == target_entry.id:
        raise ValidationError("移動元と移動先が同じ枠です。")

    source_stage = source_entry.bracket.stage
    target_stage = target_entry.bracket.stage

    if (
        not source_stage
        or not target_stage
        or source_stage.advancement_source_stage_id
        != target_stage.advancement_source_stage_id
    ):
        raise ValidationError(
            "異なる進出元Stageを参照する枠の間では移動できません。"
        )

    try:
        source = source_entry.advancement_source
    except AdvancementSource.DoesNotExist:
        raise ValidationError("この枠には進出元が割り当てられていません。")

    if target_entry.participant_id is not None:
        raise ValidationError(
            "移動先の枠には参加者が割り当てられています。"
        )

    try:
        target_source = target_entry.advancement_source
    except AdvancementSource.DoesNotExist:
        target_source = None

    if target_source is not None:
        swap_advancement_sources(source, target_source)

        return {
            "mode": "swap",
            "source_entry": source_entry,
            "target_entry": target_entry,
        }

    if _target_has_score(source_entry) or _target_has_score(target_entry):
        raise ValidationError(
            "結果入力済みの試合があるため、移動できません。"
        )

    with transaction.atomic():
        source.target_tournament_entry = target_entry
        source.full_clean()
        source.save(update_fields=["target_tournament_entry"])

    return {
        "mode": "move",
        "source_entry": source_entry,
        "target_entry": target_entry,
    }


def swap_advancement_sources(source_a, source_b):
    """2つの進出元設定が紐づく枠を入れ替える。"""

    if source_a.id == source_b.id:
        return

    with transaction.atomic():

        source_a = AdvancementSource.objects.select_for_update().get(
            id=source_a.id
        )
        source_b = AdvancementSource.objects.select_for_update().get(
            id=source_b.id
        )

        a_target_league_entry = source_a.target_league_entry
        a_target_tournament_entry = source_a.target_tournament_entry
        b_target_league_entry = source_b.target_league_entry
        b_target_tournament_entry = source_b.target_tournament_entry

        for target in (
            _advancement_target(source_a),
            _advancement_target(source_b),
        ):
            if target and _target_has_score(target):
                raise ValidationError(
                    "結果入力済みの試合に含まれる枠は入れ替えできません。"
                )

        source_a.target_league_entry = None
        source_a.target_tournament_entry = None
        source_a.save(
            update_fields=[
                "target_league_entry",
                "target_tournament_entry",
            ]
        )

        source_b.target_league_entry = None
        source_b.target_tournament_entry = None
        source_b.save(
            update_fields=[
                "target_league_entry",
                "target_tournament_entry",
            ]
        )

        source_a.target_league_entry = b_target_league_entry
        source_a.target_tournament_entry = b_target_tournament_entry
        source_a.full_clean()
        source_a.save(
            update_fields=[
                "target_league_entry",
                "target_tournament_entry",
            ]
        )

        source_b.target_league_entry = a_target_league_entry
        source_b.target_tournament_entry = a_target_tournament_entry
        source_b.full_clean()
        source_b.save(
            update_fields=[
                "target_league_entry",
                "target_tournament_entry",
            ]
        )


def create_extra_round_robin_match(
    group,
    pair1,
    pair2,
    counts_for_ranking=True,
    note="",
):
    """同じ2枠の次のmeeting_numberで追加対戦を作成する。"""

    if pair1.id == pair2.id:
        raise ValidationError("異なる2枠を選択してください。")

    if pair1.group_id != group.id or pair2.group_id != group.id:
        raise ValidationError("選択した枠が対象Groupに属していません。")

    if pair1.retired or pair2.retired:
        raise ValidationError("リタイア済みの枠は追加対戦に選択できません。")

    with transaction.atomic():
        existing_matches = RoundRobinMatch.objects.select_for_update().filter(
            group=group,
        ).filter(
            Q(pair1=pair1, pair2=pair2)
            | Q(pair1=pair2, pair2=pair1)
        )
        previous_match = existing_matches.order_by(
            "-meeting_number",
            "-id",
        ).first()
        next_meeting_number = (
            existing_matches.aggregate(
                Max("meeting_number")
            )["meeting_number__max"]
            or 0
        ) + 1
        match_games = (
            previous_match.match_games
            if previous_match
            else RoundRobinMatch.objects.filter(
                group=group
            ).order_by("id").values_list(
                "match_games",
                flat=True,
            ).first()
            or 7
        )

        return RoundRobinMatch.objects.create(
            group=group,
            pair1=pair1,
            pair2=pair2,
            meeting_number=next_meeting_number,
            match_games=match_games,
            counts_for_ranking=counts_for_ranking,
            note=note,
        )


def extra_match_insertion_locked(rows, order):
    """Match the insertion service's bounded suffix, including moved-out slots."""
    return any(row.is_locked_for_move for row in rows
               if order <= row.order < 1000000)


def insert_round_robin_schedule(
    match,
    schedule_block,
    court,
    order,
):
    """追加対戦を指定位置へ挿入し、後続の未開始試合を後ろへずらす。"""

    tournament_id = match.group.category.tournament_id

    if (
        schedule_block.tournament_id != tournament_id
        or court.tournament_id != tournament_id
    ):
        raise ValidationError("日程区分・コート・試合の大会が一致しません。")

    if Schedule.objects.filter(round_robin_match=match).exists():
        raise ValidationError("この追加対戦はすでに進行表へ登録されています。")

    with transaction.atomic():
        target_schedule = Schedule.all_objects.select_for_update().filter(
            schedule_block=schedule_block,
            court=court,
            order=order,
        ).first()

        # リタイアで不戦となった試合は結果を残し、使わなくなった
        # コート進行枠だけを追加対戦へ差し替える。
        if (
            target_schedule
            and target_schedule.is_replaceable_retirement_slot
        ):
            original_match = target_schedule.round_robin_match
            ScheduleReplacementHistory.objects.create(
                schedule=target_schedule,
                original_match=original_match,
                replacement_match=match,
                replacement_label=str(match),
                original_schedule_block=target_schedule.schedule_block,
                original_court=target_schedule.court,
                original_order=target_schedule.order,
                original_called=target_schedule.called,
                original_started=target_schedule.started,
                original_finished=target_schedule.finished,
            )
            target_schedule.round_robin_match = match
            target_schedule.tournament_match = None
            target_schedule.called = False
            target_schedule.started = False
            target_schedule.finished = False
            target_schedule.save(
                update_fields=[
                    "round_robin_match",
                    "tournament_match",
                    "called",
                    "started",
                    "finished",
                ]
            )
            return target_schedule

        if target_schedule and target_schedule.is_locked_for_move:
            raise ValidationError(
                "呼出済・試合中・完了・結果入力済の試合の前には追加できません。"
            )

        target_schedules = list(
            Schedule.all_objects.select_for_update().filter(
                schedule_block=schedule_block,
                court=court,
                order__gte=order,
                order__lt=1000000,
            ).order_by("-order")
        )

        if extra_match_insertion_locked(target_schedules, order):
            raise ValidationError(
                "呼出済・試合中・完了・結果入力済の試合より前には追加できません。"
            )

        for item in target_schedules:
            item.order += 1000000
            item.save(update_fields=["order"])

        for item in reversed(target_schedules):
            item.order = item.order - 1000000 + 1
            item.save(update_fields=["order"])

        return Schedule.objects.create(
            schedule_block=schedule_block,
            court=court,
            order=order,
            round_robin_match=match,
        )


def update_extra_round_robin_match(match, *, counts_for_ranking, note):
    """追加試合の理由と順位計算への算入を変更する。"""
    with transaction.atomic():
        match = RoundRobinMatch.objects.select_for_update().get(pk=match.pk)
        if match.meeting_number <= 1 and match.counts_for_ranking:
            raise ValidationError("追加試合ではありません。")
        ranking_changed = match.counts_for_ranking != counts_for_ranking
        match.note = note
        fields = ["note"]
        if ranking_changed:
            match.counts_for_ranking = counts_for_ranking
            fields.append("counts_for_ranking")
        match.save(update_fields=fields)
        if ranking_changed:
            update_group_ranking(match.group, reset_rank=True)
            if match.group.stage_id:
                auto_apply_stage_advancements_if_ready(match.group.stage)


def extra_round_robin_match_deletion_block_reason(match):
    """追加試合を削除できない理由を返す。削除可能ならNone。"""
    if match.meeting_number <= 1:
        return "リーグの総当たりの試合は削除できません。2回目以降の追加対戦だけ削除できます。"
    if (match.pair1_games is not None or match.pair2_games is not None
            or match.completed):
        return "結果が入力済みのため削除できません。先に結果を削除してください。"
    if Schedule.objects.filter(round_robin_match=match).filter(
        Q(called=True) | Q(started=True) | Q(finished=True)
    ).exists():
        return "進行が始まっているため削除できません。"
    return None


def delete_extra_round_robin_match(match):
    """追加試合を削除し、進行枠・順位・進出先を更新する。"""
    with transaction.atomic():
        match = RoundRobinMatch.objects.select_for_update().get(pk=match.pk)
        schedules = list(Schedule.objects.select_for_update().filter(
            round_robin_match=match,
        ))
        reason = extra_round_robin_match_deletion_block_reason(match)
        if reason:
            raise ValidationError(reason)
        group = match.group
        history = ScheduleReplacementHistory.objects.select_for_update().filter(
            replacement_match=match, reverted_at__isnull=True,
        ).first()
        if history:
            undo_schedule_replacement(history)
        else:
            for schedule in schedules:
                unassign_schedule(schedule)
            match.delete()
        update_group_ranking(group, reset_rank=False)
        if group.stage_id:
            auto_apply_stage_advancements_if_ready(group.stage)


def undo_schedule_replacement(history):
    """未開始の追加対戦を削除し、差し替え前の進行枠へ戻す。"""

    with transaction.atomic():
        history = ScheduleReplacementHistory.objects.select_for_update().get(
            id=history.id
        )

        if history.reverted_at:
            raise ValidationError("この差し替えはすでに取り消されています。")

        schedule = Schedule.objects.select_for_update().get(
            id=history.schedule_id
        )
        replacement_match = history.replacement_match

        if not replacement_match:
            raise ValidationError("差し替え後の追加試合が見つかりません。")

        if schedule.round_robin_match_id != replacement_match.id:
            raise ValidationError("進行枠がその後変更されているため取り消せません。")

        if schedule.called or schedule.started or schedule.finished:
            raise ValidationError("追加試合の進行が始まっているため取り消せません。")

        if (
            replacement_match.pair1_games is not None
            or replacement_match.pair2_games is not None
        ):
            raise ValidationError("追加試合の結果が入力済みのため取り消せません。")

        schedule.round_robin_match = history.original_match
        schedule.called = history.original_called
        schedule.started = history.original_started
        schedule.finished = history.original_finished
        schedule.save(
            update_fields=[
                "round_robin_match",
                "called",
                "started",
                "finished",
            ]
        )

        history.reverted_at = timezone.now()
        history.save(update_fields=["reverted_at"])

        replacement_match.delete()

        return schedule


def unassign_schedule(schedule):
    """
    Scheduleへの割り付けを取り消し、同じ(schedule_block, court)内の
    後続の試合順を1つずつ前へ詰める。
    """

    if schedule.is_ghost:
        raise ValidationError("抜け殻は操作できません。")

    if schedule.is_locked_for_move:
        raise ValidationError(
            "呼出済・試合中・完了・結果入力済の試合は取り消せません。"
        )

    schedule_block = schedule.schedule_block
    court = schedule.court
    order = schedule.order

    with transaction.atomic():
        schedule.delete()

        later_schedules = Schedule.all_objects.filter(
            schedule_block=schedule_block,
            court=court,
            order__gt=order,
        ).order_by("order")

        for item in later_schedules:
            item.order -= 1
            item.save()


def move_schedule(
    schedule,
    source_court,
    source_order,
    target_court,
    target_order
):

    if target_court.tournament_id != schedule.schedule_block.tournament_id:
        raise ValidationError("同じ大会のコートを指定してください。")

    target_schedule = Schedule.objects.filter(
        schedule_block=schedule.schedule_block,
        court=target_court,
        order=target_order,
    ).first()

    if schedule.is_ghost:
        raise ValidationError("抜け殻は操作できません。")

    if schedule.is_locked_for_move:
        raise ValidationError(
            "呼出済・試合中・完了・結果入力済の試合は移動できません。"
        )

    if (
        target_schedule
        and target_schedule.is_locked_for_move
    ):
        raise ValidationError(
            "呼出済・試合中・完了・結果入力済の試合の前には移動できません。"
        )

    with transaction.atomic():

        if (
            source_court == target_court
            and source_order == target_order
        ):
            return

        insert_order = target_order

        if (
            source_court == target_court
            and target_order > source_order
        ):
            insert_order -= 1

        temp_order = -schedule.id

        # 移動対象を一旦退避
        schedule.order = temp_order
        schedule.save()

        # 元コートを前詰め
        source_schedules = Schedule.all_objects.filter(
            schedule_block=schedule.schedule_block,
            court=source_court,
            order__gt=source_order,
            order__lt=1000000,
        ).order_by(
            "order"
        )

        for item in source_schedules:
            item.order -= 1
            item.save()

        # 移動先を一旦かなり後ろへ退避
        target_schedules = list(
            Schedule.all_objects.filter(
                schedule_block=schedule.schedule_block,
                court=target_court,
                order__gte=insert_order,
                order__lt=1000000,
            ).order_by(
                "-order"
            )
        )

        for item in target_schedules:
            item.order += 1000000
            item.save()

        # 移動先を後ろへずらして戻す
        for item in reversed(target_schedules):
            item.order = item.order - 1000000 + 1
            item.save()

        # 移動対象を挿入
        schedule.court = target_court
        schedule.order = insert_order
        schedule.save()


def merge_schedule_blocks(source_block, target_block):
    """source_blockの全Scheduleをtarget_blockへ移し、source_blockを削除する。"""

    if source_block.id == target_block.id:
        raise ValidationError("統合元と統合先には別のブロックを選んでください。")

    if source_block.tournament_id != target_block.tournament_id:
        raise ValidationError("同じ大会内のブロック同士のみ統合できます。")

    from ..models import ScheduleMoveHistory

    courts = Court.objects.filter(
        pk__in=Schedule.all_objects.filter(
            schedule_block=source_block,
        ).values("court_id"),
    )

    with transaction.atomic():
        for court in courts:
            moving = list(
                Schedule.all_objects.filter(
                    schedule_block=source_block,
                    court=court,
                ).order_by(
                    "order"
                )
            )

            if any(item.is_locked_for_move for item in moving):
                raise ValidationError(
                    "呼出済み・進行中・完了済みの試合が含まれるため、"
                    "統合できません。"
                )

            max_order_in_target = (
                Schedule.all_objects.filter(
                    schedule_block=target_block,
                    court=court,
                )
                .order_by("-order")
                .values_list("order", flat=True)
                .first()
                or 0
            )

            for offset, item in enumerate(moving):
                item.order = 1000000 + offset

            Schedule.all_objects.bulk_update(moving, ["order"])

            for offset, item in enumerate(moving, start=1):
                item.schedule_block = target_block
                item.order = max_order_in_target + offset

            Schedule.all_objects.bulk_update(
                moving,
                [
                    "schedule_block",
                    "order",
                ],
            )

        # Keep move histories when deleting the source block. Undo uses the ghost
        # position after merging, rather than the original order in the history.
        ScheduleMoveHistory.objects.filter(from_schedule_block=source_block).update(
            from_schedule_block=target_block,
        )
        ScheduleMoveHistory.objects.filter(to_schedule_block=source_block).update(
            to_schedule_block=target_block,
        )
        source_block.delete()


def move_schedule_tail_to_block(schedule, target_block):
    """
    schedule と、同じ(schedule_block, court)内でschedule以降(order>=)の
    全Scheduleを、target_blockへ移す。
    """

    if schedule.is_ghost:
        raise ValidationError("抜け殻は操作できません。")

    source_block = schedule.schedule_block
    court = schedule.court

    if source_block.id == target_block.id:
        raise ValidationError("移動先には今のブロックとは別のブロックを選んでください。")

    if source_block.tournament_id != target_block.tournament_id:
        raise ValidationError("同じ大会内のブロックのみ指定できます。")

    moving = list(
        Schedule.objects.filter(
            schedule_block=source_block,
            court=court,
            order__gte=schedule.order,
        ).order_by(
            "order"
        )
    )

    if any(item.is_locked_for_move for item in moving):
        raise ValidationError(
            "呼出済み・進行中・完了済みの試合が含まれるため、移動できません。"
        )

    max_order_in_target = (
        Schedule.all_objects.filter(
            schedule_block=target_block,
            court=court,
        )
        .order_by("-order")
        .values_list("order", flat=True)
        .first()
        or 0
    )

    removed_orders = [item.order for item in moving]
    with transaction.atomic():
        for offset, item in enumerate(moving):
            item.order = 1000000 + offset

        Schedule.all_objects.bulk_update(moving, ["order"])

        for offset, item in enumerate(moving, start=1):
            item.schedule_block = target_block
            item.order = max_order_in_target + offset

        Schedule.all_objects.bulk_update(
            moving,
            [
                "schedule_block",
                "order",
            ],
        )

        # 範囲内に残した抜け殻も、取り除いた試合数だけ前へ詰める。
        for item in Schedule.all_objects.filter(
            schedule_block=source_block, court=court,
        ).order_by("order"):
            delta = sum(order < item.order for order in removed_orders)
            if delta:
                item.order -= delta
                item.save(update_fields=["order"])


def unassign_schedule_range(schedule_block, court, start_order, end_order):
    """
    コート内の指定した試合順範囲(start_order/end_order、両端含む、
    順序は問わない)のScheduleをすべて取り消し、後続の試合順を詰める。

    範囲内に呼出済み・進行中・完了済みの試合が含まれる場合は何も
    変更せず例外を出す。戻り値は削除した件数。
    """

    lo, hi = sorted((start_order, end_order))

    range_schedules = list(
        Schedule.objects.filter(
            schedule_block=schedule_block,
            court=court,
            order__gte=lo,
            order__lte=hi,
        ).order_by("order")
    )

    if not range_schedules:
        return 0

    if any(item.is_locked_for_move for item in range_schedules):
        raise ValidationError(
            "呼出済み・進行中・完了済みの試合が含まれるため、削除できません。"
        )

    removed_count = len(range_schedules)

    with transaction.atomic():
        for item in range_schedules:
            item.delete()

        removed_orders = [row.order for row in range_schedules]
        for item in Schedule.all_objects.filter(
            schedule_block=schedule_block, court=court,
        ).order_by("order"):
            delta = sum(order < item.order for order in removed_orders)
            if delta:
                item.order -= delta
                item.save(update_fields=["order"])

    return removed_count


def move_schedule_range(
    schedule_block,
    source_court,
    start_order,
    end_order,
    target_court,
    target_order,
):
    """
    コート内の指定した試合順範囲(両端含む)を、対戦順を保ったまま
    まとめて移動先コート・位置へ移す(同じコート内での並べ替えも含む)。
    同じコートで下の試合へ移す場合だけ、その試合の直後へ差し込む。

    戻り値は移動したSchedule idのリスト(元の対戦順を保った順序)。
    """

    lo, hi = sorted((start_order, end_order))

    range_schedules = list(
        Schedule.objects.filter(
            schedule_block=schedule_block,
            court=source_court,
            order__gte=lo,
            order__lte=hi,
        ).order_by("order")
    )
    range_schedule_ids = [item.id for item in range_schedules]

    if not range_schedule_ids:
        return []

    if any(item.is_locked_for_move for item in range_schedules):
        raise ValidationError(
            "呼出済・試合中・完了・結果入力済の試合は移動できません。"
        )

    target_schedule = Schedule.objects.filter(
        schedule_block=schedule_block,
        court=target_court,
        order=target_order,
    ).first()

    insert_after_target = (
        source_court == target_court
        and target_order > hi
        and target_schedule is not None
    )
    before_schedule = target_schedule
    if insert_after_target:
        before_schedule = Schedule.objects.filter(
            schedule_block=schedule_block,
            court=target_court,
            order__gt=target_order,
        ).order_by("order").first()

    if (
        before_schedule
        and before_schedule.id not in range_schedule_ids
        and before_schedule.is_locked_for_move
    ):
        if insert_after_target:
            raise ValidationError(
                "落とした試合の次が呼出済・試合中・完了・結果入力済のため、"
                "その間には移動できません。"
            )
        raise ValidationError(
            "呼出済・試合中・完了・結果入力済の試合の前には移動できません。"
        )

    with transaction.atomic():
        if source_court == target_court:
            if lo <= target_order <= hi or (
                target_order == hi + 1 and not insert_after_target
            ):
                return range_schedule_ids

            all_schedules = list(
                Schedule.all_objects.filter(
                    schedule_block=schedule_block,
                    court=source_court,
                    order__lt=1000000,
                ).order_by("order")
            )
            moving_ids = set(range_schedule_ids)
            moving = [
                item
                for item in all_schedules
                if item.id in moving_ids
            ]
            remaining = [
                item
                for item in all_schedules
                if item.id not in moving_ids
            ]

            if insert_after_target:
                insert_index = next(
                    index + 1
                    for index, item in enumerate(remaining)
                    if item.id == target_schedule.id
                )
            elif target_order <= lo:
                insert_index = target_order - 1
            else:
                insert_index = target_order - len(moving) - 1

            insert_index = max(0, min(insert_index, len(remaining)))
            reordered = (
                remaining[:insert_index]
                + moving
                + remaining[insert_index:]
            )

            for offset, item in enumerate(reordered):
                item.order = 1000000 + offset

            Schedule.all_objects.bulk_update(reordered, ["order"])

            for offset, item in enumerate(reordered, start=1):
                item.order = offset

            Schedule.all_objects.bulk_update(reordered, ["order"])
            return range_schedule_ids

        current_target_order = target_order

        for schedule_id in range_schedule_ids:
            schedule = Schedule.objects.select_related("court").get(
                id=schedule_id,
            )

            move_schedule(
                schedule,
                source_court=schedule.court,
                source_order=schedule.order,
                target_court=target_court,
                target_order=current_target_order,
            )

            current_target_order += 1

    return range_schedule_ids


def move_schedule_range_to_block(
    schedule_block, court, start_order, end_order, target_block,
):
    """
    コート内の指定した試合順範囲(両端含む)を、target_blockの同じ
    コートへまとめて移す(move_schedule_tail_to_blockの、任意の範囲
    向けの一般化)。

    移動元に残る試合(範囲より後ろの試合)の試合順を詰める処理が
    move_schedule_tail_to_blockには無い(「ここから最後尾まで」専用
    だったため不要だった)ので、ここでは追加する。
    """

    source_block = schedule_block

    if source_block.id == target_block.id:
        raise ValidationError(
            "移動先には今のブロックとは別のブロックを選んでください。"
        )

    if source_block.tournament_id != target_block.tournament_id:
        raise ValidationError("同じ大会内のブロックのみ指定できます。")

    lo, hi = sorted((start_order, end_order))

    moving = list(
        Schedule.objects.filter(
            schedule_block=source_block,
            court=court,
            order__gte=lo,
            order__lte=hi,
        ).order_by("order")
    )

    if not moving:
        return []

    if any(item.is_locked_for_move for item in moving):
        raise ValidationError(
            "呼出済み・進行中・完了済みの試合が含まれるため、移動できません。"
        )

    selected_orders = [row.order for row in moving]
    max_order_in_target = (
        Schedule.all_objects.filter(
            schedule_block=target_block,
            court=court,
        )
        .order_by("-order")
        .values_list("order", flat=True)
        .first()
        or 0
    )

    with transaction.atomic():
        for offset, item in enumerate(moving):
            item.order = 1000000 + offset

        Schedule.all_objects.bulk_update(moving, ["order"])

        removed_orders = selected_orders
        for item in Schedule.all_objects.filter(
            schedule_block=source_block, court=court, order__lt=1000000,
        ).order_by("order"):
            delta = sum(order < item.order for order in removed_orders)
            if delta:
                item.order -= delta
                item.save(update_fields=["order"])

        for offset, item in enumerate(moving, start=1):
            item.schedule_block = target_block
            item.order = max_order_in_target + offset

        Schedule.all_objects.bulk_update(moving, ["schedule_block", "order"])

    return [item.id for item in moving]


@transaction.atomic
def assign_match_to_schedule_slot(match, schedule_block, court, position=None):
    """
    match(RoundRobinMatchまたはTournamentMatchのインスタンス)を、
    schedule_block×courtへ新規のScheduleとして割り付ける。

    positionを指定すると、その順番へ挿入し(以降を後ろへ詰める)、
    指定しなければコートの最後尾に追加する。
    """

    if isinstance(match, RoundRobinMatch):
        match_kwargs = {"round_robin_match": match}
    elif isinstance(match, TournamentMatch):
        if is_internal_seed_match(match):
            raise ValidationError("内部通過試合は進行表へ割り付けできません。")
        match_kwargs = {"tournament_match": match}
    else:
        raise ValidationError("対応していない試合の種類です。")

    if Schedule.objects.filter(**match_kwargs).exists():
        raise ValidationError("この試合は既に進行表へ割り付けられています。")

    if court.tournament_id != schedule_block.tournament_id:
        raise ValidationError("同じ大会内のコートを指定してください。")

    max_order = (
        Schedule.all_objects.filter(
            schedule_block=schedule_block,
            court=court,
        )
        .order_by("-order")
        .values_list("order", flat=True)
        .first()
        or 0
    )

    schedule = Schedule.objects.create(
        schedule_block=schedule_block,
        court=court,
        order=max_order + 1,
        **match_kwargs,
    )

    if position is not None and position < schedule.order:
        move_schedule(
            schedule,
            source_court=court,
            source_order=schedule.order,
            target_court=court,
            target_order=position,
        )

    return schedule


def tournament_matches_in_round1_position_range(
    bracket,
    start_index,
    end_index,
):
    """
    1回戦の試合をmatch_number順に並べた配列のインデックス範囲
    [start_index, end_index](0始まり、両端を含む、順序は問わない)から
    出発し、そこから育つ部分木の試合を集めて返す。

    上位ラウンドの試合は、それを生む下位ラウンドの試合(next_matchで
    その試合を指している下位試合)が全て対象集合に含まれている場合のみ
    対象に加える。境界にかかって一部の下位試合しか対象に含まれない
    上位試合は対象外のままにする。
    S試合(内部シード試合)は部分木の完成判定には使うが、戻り値には含めない。

    戻り値は、ラウンドごとに(1回戦から順)、ラウンド内はmatch_number順で
    並んだTournamentMatchのリスト。
    """

    round_data = build_tournament_round_data(bracket)

    if not round_data:
        return []

    round1_matches = list(round_data[0]["matches"])

    if not round1_matches:
        return []

    lo, hi = sorted((start_index, end_index))
    lo = max(lo, 0)
    hi = min(hi, len(round1_matches) - 1)

    if lo > hi:
        return []

    all_matches = [
        match
        for round_item in round_data
        for match in round_item["matches"]
    ]

    feeders_by_next_match_id = {}
    for match in all_matches:
        if match.next_match_id:
            feeders_by_next_match_id.setdefault(
                match.next_match_id,
                [],
            ).append(match)

    selected_ids = set()
    result = []

    for match in round1_matches[lo:hi + 1]:
        selected_ids.add(match.id)
        if not is_internal_seed_match(match):
            result.append(match)

    for round_item in round_data[1:]:
        newly_selected = []

        for match in round_item["matches"]:
            feeders = feeders_by_next_match_id.get(match.id, [])

            if feeders and all(
                feeder.id in selected_ids for feeder in feeders
            ):
                newly_selected.append(match)

        if not newly_selected:
            break

        for match in newly_selected:
            selected_ids.add(match.id)
            if not is_internal_seed_match(match):
                result.append(match)

    return result


def auto_assign_tournament_range_to_court(
    bracket,
    start_index,
    end_index,
    schedule_block,
    court,
):
    """
    tournament_matches_in_round1_position_rangeで求めた試合を、
    既にScheduleが付いている試合を除いて、指定コートの最後尾へ
    match_number順に自動割り付けする。

    assign_match_to_schedule_slotをpositionを指定せずに呼ぶため、
    既にそのコートへ配置済みの試合がある場合は、その続き(最後尾)から
    追加される。
    """

    matches = tournament_matches_in_round1_position_range(
        bracket,
        start_index,
        end_index,
    )

    assigned = []

    for match in matches:
        if Schedule.objects.filter(tournament_match=match).exists():
            continue

        schedule = assign_match_to_schedule_slot(match, schedule_block, court)
        assigned.append(schedule)

    return assigned


def _round_robin_match_pair_display_orders(match):
    return (
        match.pair1.display_order,
        match.pair2.display_order,
    )


def sorted_round_robin_matches_for_group(group):
    """
    グループ内の試合を、以下の考え方で並べて返す。

    基本方針: pair1/pair2のdisplay_orderの差が小さい対戦を先に消化する
    (強さが近い対戦を先に、というセオリーに合わせるため)。
    同じ差の候補が複数ある場合は、グループ内のdisplay_orderの中心から
    遠い組(両端に近い者同士の対戦)を優先し、端の枠の初出場が遅れすぎない
    ようにする。

    ただし単純に差の昇順で並べると、同じペアが2試合続けて出場する
    (連続重複、休憩なしの連戦)ケースが多発するため、貪欲法で
    「直前の試合とペアが重複しない候補があれば優先する」ようにする。
    重複を避けられない場合(候補が尽きた場合)のみ、連続重複を許容する。

    これは循環法などのラウンドロビン理論上の「回戦」ではない。
    """

    candidates = list(
        RoundRobinMatch.objects.filter(
            group=group,
        ).select_related(
            "pair1",
            "pair2",
        )
    )
    all_orders = [
        entry.display_order
        for entry in LeagueEntry.objects.filter(group=group)
    ]
    center = (
        (min(all_orders) + max(all_orders)) / 2
        if all_orders
        else 0
    )

    def sort_key(match):
        order1, order2 = _round_robin_match_pair_display_orders(match)
        diff = abs(order1 - order2)
        average = (order1 + order2) / 2
        distance_from_center = abs(average - center)
        return (diff, -distance_from_center, average)

    candidates.sort(key=sort_key)

    ordered = []
    last_pair_ids = None

    while candidates:
        if last_pair_ids is None:
            chosen = candidates[0]
        else:
            chosen = None

            for candidate in candidates:
                candidate_pair_ids = {
                    candidate.pair1_id,
                    candidate.pair2_id,
                }

                if not (candidate_pair_ids & last_pair_ids):
                    chosen = candidate
                    break

            if chosen is None:
                chosen = candidates[0]

        candidates.remove(chosen)
        ordered.append(chosen)
        last_pair_ids = {chosen.pair1_id, chosen.pair2_id}

    return ordered


def auto_assign_league_groups_to_court(groups, schedule_block, court):
    """
    複数グループの試合を、各グループ内の出現順で交互に、指定した
    コートへ自動割り付けする。既にScheduleが付いている試合は対象外。
    """

    group_match_lists = [
        [
            match
            for match in sorted_round_robin_matches_for_group(group)
            if not Schedule.objects.filter(round_robin_match=match).exists()
        ]
        for group in groups
    ]

    max_length = max((len(matches) for matches in group_match_lists), default=0)

    assigned = []

    for position in range(max_length):
        for matches in group_match_lists:
            if position >= len(matches):
                continue

            schedule = assign_match_to_schedule_slot(
                matches[position],
                schedule_block,
                court,
            )
            assigned.append(schedule)

    return assigned


# =========================================================
# 順位再計算
# =========================================================
def _calculate_group_ranks(pairs, matches, wins):
    """勝数、同率ペア間の得失差の順に解決し、ペアIDごとの順位を返す。"""
    pairs = sorted(pairs, key=lambda pair: (pair.display_order, pair.pair_code))
    matches = [
        match for match in matches
        if match.counts_for_ranking
        and match.pair1_games is not None
        and match.pair2_games is not None
    ]
    ranks = {}

    def resolve(tied_pairs, start_rank):
        if len(tied_pairs) == 1:
            ranks[tied_pairs[0].id] = start_rank
            return

        differences = {pair.id: 0 for pair in tied_pairs}
        for match in matches:
            if match.pair1_id in differences and match.pair2_id in differences:
                difference = match.pair1_games - match.pair2_games
                differences[match.pair1_id] += difference
                differences[match.pair2_id] -= difference

        difference_groups = {}
        for pair in tied_pairs:
            difference_groups.setdefault(differences[pair.id], []).append(pair)

        # 分割できなければ再帰を止め、本部による手動順位入力に委ねる。
        if len(difference_groups) == 1:
            for pair in tied_pairs:
                ranks[pair.id] = None
            return

        for difference in sorted(difference_groups, reverse=True):
            subgroup = difference_groups[difference]
            resolve(subgroup, start_rank)
            start_rank += len(subgroup)

    win_groups = {}
    for pair in pairs:
        win_groups.setdefault(wins[pair.id], []).append(pair)

    start_rank = 1
    for win_count in sorted(win_groups, reverse=True):
        tied_pairs = win_groups[win_count]
        resolve(tied_pairs, start_rank)
        start_rank += len(tied_pairs)

    return ranks


def update_group_ranking(
    group,
    reset_rank=False
):

    with transaction.atomic():
        # 同じグループの集計を直列化し、先行処理の確定結果を読む。
        Group.objects.select_for_update().get(pk=group.pk)

        rankings = {}

        pairs = LeagueEntry.objects.filter(
            group=group
        )

        for pair in pairs:
            rankings[pair.id] = {
                "wins": 0,
                "losses": 0,
                "games_won": 0,
                "games_lost": 0,
            }

        matches = RoundRobinMatch.objects.filter(
            group=group,
            counts_for_ranking=True,
        )

        all_matches_finished = (
            not matches.filter(pair1_games__isnull=True).exists()
            and not matches.filter(pair2_games__isnull=True).exists()
        )

        for match in matches:

            if (
                match.pair1_games is None or
                match.pair2_games is None
            ):
                continue

            if match.pair1_games > match.pair2_games:
                rankings[match.pair1.id]["wins"] += 1
                rankings[match.pair2.id]["losses"] += 1
            else:
                rankings[match.pair2.id]["wins"] += 1
                rankings[match.pair1.id]["losses"] += 1

            rankings[match.pair1.id]["games_won"] += match.pair1_games
            rankings[match.pair1.id]["games_lost"] += match.pair2_games

            rankings[match.pair2.id]["games_won"] += match.pair2_games
            rankings[match.pair2.id]["games_lost"] += match.pair1_games

        for pair in pairs:
            data = rankings[pair.id]
            data["game_diff"] = (
                data["games_won"]
                - data["games_lost"]
            )

        if all_matches_finished:
            calculated_ranks = _calculate_group_ranks(
                pairs,
                matches,
                {pair_id: data["wins"] for pair_id, data in rankings.items()},
            )
        else:
            calculated_ranks = {pair.id: None for pair in pairs}

        for pair in pairs:
            data = rankings[pair.id]
            calculated_rank = calculated_ranks[pair.id]

            existing_ranking = GroupRanking.objects.filter(
                group=group,
                pair=pair
            ).first()

            if calculated_rank is None:
                rank = None
            elif reset_rank:
                rank = calculated_rank
            else:
                if (
                    existing_ranking and
                    existing_ranking.rank is not None
                ):
                    rank = existing_ranking.rank
                else:
                    rank = calculated_rank

            GroupRanking.objects.update_or_create(
                group=group,
                pair=pair,
                defaults={
                    "wins": data["wins"],
                    "losses": data["losses"],
                    "games_won": data["games_won"],
                    "games_lost": data["games_lost"],
                    "game_diff": data["game_diff"],
                    "rank": rank,
                }
            )


def delete_round_robin_score(match):

    with transaction.atomic():

        match = RoundRobinMatch.objects.select_for_update().get(
            id=match.id
        )

        # --------------------------------------
        # スコア・勝敗状態をリセット
        # --------------------------------------
        match.pair1_games = None
        match.pair2_games = None
        match.completed = False
        match.result_type = RoundRobinMatch.RESULT_NORMAL

        match.save()
        match.legs.all().delete()

        # --------------------------------------
        # 対応するSchedule状態を未着手へ戻す
        # --------------------------------------
        Schedule.objects.filter(
            round_robin_match=match
        ).update(
            called=False,
            started=False,
            finished=False,
        )

        # --------------------------------------
        # リーグ順位を再計算
        # reset_rank=True:
        # 結果修正に合わせて自動順位を作り直す
        # --------------------------------------
        update_group_ranking(
            match.group,
            reset_rank=True
        )

        auto_apply_stage_advancements_if_ready(
            match.group.stage
        )
    
    return None


def retire_league_entry(pair):
    """リーグ枠をリタイア扱いにし、未消化試合と後続Stageを更新する。"""

    with transaction.atomic():
        pair = LeagueEntry.objects.select_for_update().get(id=pair.id)

        if pair.retired:
            raise ValidationError("この枠はすでにリタイア扱いです。")

        pair.retired = True
        pair.save()

        matches = RoundRobinMatch.objects.filter(
            group=pair.group,
        ).filter(
            Q(pair1=pair) | Q(pair2=pair)
        )
        count = 0

        for match in matches:
            win_games = match.winning_games()

            if (
                match.pair1_games is not None
                and match.pair2_games is not None
            ):
                continue

            if match.pair1 == pair:
                match.pair1_games = 0
                match.pair2_games = win_games
            else:
                match.pair1_games = win_games
                match.pair2_games = 0

            match.completed = True
            match.result_type = RoundRobinMatch.RESULT_RETIREMENT
            match.save()

            Schedule.objects.filter(
                round_robin_match=match
            ).update(
                called=True,
                started=True,
                finished=True,
            )
            count += 1

        update_group_ranking(pair.group, reset_rank=True)

        if pair.group.stage:
            auto_apply_stage_advancements_if_ready(pair.group.stage)

        return count


def cancel_pair_retirement(pair):
    """リーグ枠のリタイアを取り消し、自動不戦結果だけを戻す。"""

    with transaction.atomic():
        pair = LeagueEntry.objects.select_for_update().get(id=pair.id)

        if not pair.retired:
            raise ValidationError("この枠はリタイア扱いではありません。")

        matches = RoundRobinMatch.objects.select_for_update().filter(
            group=pair.group,
        ).filter(
            Q(pair1=pair) | Q(pair2=pair)
        )
        retirement_matches = matches.filter(
            result_type=RoundRobinMatch.RESULT_RETIREMENT,
        )

        if ScheduleReplacementHistory.objects.filter(
            original_match__in=retirement_matches,
            reverted_at__isnull=True,
        ).exists():
            raise ValidationError(
                "追加対戦へ差し替え済みの進行枠があります。"
                "先に差し替えを取り消してください。"
            )

        pair.retired = False
        pair.retired_reason = ""
        pair.save(
            update_fields=[
                "retired",
                "retired_reason",
            ]
        )

        reset_count = 0

        for match in retirement_matches:
            opponent = (
                match.pair2
                if match.pair1_id == pair.id
                else match.pair1
            )

            if opponent.retired:
                win_games = match.winning_games()

                if match.pair1_id == pair.id:
                    match.pair1_games = win_games
                    match.pair2_games = 0
                else:
                    match.pair1_games = 0
                    match.pair2_games = win_games

                match.completed = True
                match.result_type = RoundRobinMatch.RESULT_RETIREMENT
                match.save()
                Schedule.objects.filter(
                    round_robin_match=match
                ).update(
                    called=True,
                    started=True,
                    finished=True,
                )
                continue

            match.pair1_games = None
            match.pair2_games = None
            match.completed = False
            match.result_type = RoundRobinMatch.RESULT_NORMAL
            match.save()
            Schedule.objects.filter(
                round_robin_match=match
            ).update(
                called=False,
                started=False,
                finished=False,
            )
            reset_count += 1

        update_group_ranking(
            pair.group,
            reset_rank=True
        )

        auto_apply_stage_advancements_if_ready(
            pair.group.stage
        )

        return reset_count


def save_round_robin_score(
    match,
    pair1_games,
    pair2_games
):
    with transaction.atomic():
        match = RoundRobinMatch.objects.select_for_update().get(
            id=match.id
        )

        match.pair1_games = pair1_games
        match.pair2_games = pair2_games
        match.completed = True
        match.result_type = RoundRobinMatch.RESULT_NORMAL

        match.save()

        Schedule.objects.filter(
            round_robin_match=match
        ).update(
            called=True,
            started=True,
            finished=True,
        )

        update_group_ranking(
            match.group,
            reset_rank=True
        )

        auto_apply_stage_advancements_if_ready(
            match.group.stage
        )
    
    return None


def save_round_robin_star_score(match, legs):
    pair1_legs = legs.count("pair1")
    pair2_legs = legs.count("pair2")

    error = validate_star_score(
        pair1_legs,
        pair2_legs,
        len(legs)
    )

    if error:
        return error

    with transaction.atomic():
        error = save_round_robin_score(
            match,
            pair1_legs,
            pair2_legs
        )

        if error:
            return error

        match.legs.all().delete()

        RoundRobinMatchLeg.objects.bulk_create([
            RoundRobinMatchLeg(
                match=match,
                leg_number=index + 1,
                winner_side=side,
            )
            for index, side in enumerate(legs)
            if side
        ])

    return None


def save_round_robin_star_summary_score(match, pair1_legs, pair2_legs):
    error = validate_star_score(
        pair1_legs,
        pair2_legs,
        match.match_games
    )

    if error:
        return error

    with transaction.atomic():
        error = save_round_robin_score(
            match,
            pair1_legs,
            pair2_legs
        )

        if error:
            return error

        match.legs.all().delete()

    return None


def is_internal_seed_match(match):
    return match.match_code.startswith("S")


def tournament_match_has_score(match):
    return (
        match.pair1_games is not None
        or match.pair2_games is not None
    )


def _advancement_target_stage(source):
    if source.target_league_entry_id:
        return source.target_league_entry.group.stage

    if source.target_tournament_entry_id:
        return source.target_tournament_entry.bracket.stage

    return None


def _advancement_impact_for_sources(sources):
    affected = {}

    for source in sources:
        target_stage = _advancement_target_stage(source)
        if not target_stage:
            continue

        data = affected.setdefault(
            target_stage.id,
            {"stage": target_stage, "count": 0},
        )
        data["count"] += 1

    return sorted(
        affected.values(),
        key=lambda data: (data["stage"].display_order, data["stage"].name),
    )


def _stage_has_results(stage):
    return stage_has_results(stage)


def stage_has_results(stage):
    """Stage編集と共通の、結果入力済み判定。"""
    if stage.stage_type == Stage.TYPE_LEAGUE:
        return RoundRobinMatch.objects.filter(
            group__stage=stage,
        ).filter(
            Q(completed=True)
            | Q(pair1_games__isnull=False)
            | Q(pair2_games__isnull=False)
        ).exists()

    return TournamentMatch.objects.filter(
        bracket__stage=stage,
    ).filter(
        Q(pair1_games__isnull=False)
        | Q(pair2_games__isnull=False)
    ).exists()


def _collect_downstream_stages(stage, collected=None):
    if collected is None:
        collected = []

    for downstream in stage.advancement_target_stages.all():
        if downstream not in collected:
            collected.append(downstream)
            _collect_downstream_stages(downstream, collected)

    return collected


def stage_deletion_impact(stage):
    downstream_stages = _collect_downstream_stages(stage)
    strong_set = [stage] + downstream_stages
    strong_set_ids = {item.id for item in strong_set}

    stages_with_results = [
        item for item in strong_set if _stage_has_results(item)
    ]

    sources = list(
        AdvancementSource.objects.filter(
            Q(source_stage_id__in=strong_set_ids)
            | Q(source_group__stage_id__in=strong_set_ids)
            | Q(source_match__bracket__stage_id__in=strong_set_ids)
        ).select_related(
            "target_league_entry__group__stage",
            "target_tournament_entry__bracket__stage",
        )
    )

    weak_sources = [
        source for source in sources
        if _advancement_target_stage(source)
        and _advancement_target_stage(source).id not in strong_set_ids
    ]

    downstream_has_results = any(
        _target_has_score(_advancement_target(source))
        for source in weak_sources
        if _advancement_target(source)
    )

    return {
        "downstream_stages": downstream_stages,
        "stages_with_results": stages_with_results,
        "affected_stages": _advancement_impact_for_sources(weak_sources),
        "downstream_has_results": downstream_has_results,
        "blocked": bool(stages_with_results) or downstream_has_results,
    }


def _collect_result_clear_stages(stage):
    """進出関係を幅優先でたどり、結果を消すStageを重複なく返す。"""
    stages = [stage]
    seen = {stage.pk}
    for current in stages:
        targets = list(current.advancement_target_stages.all())
        sources = AdvancementSource.objects.filter(
            Q(source_stage=current)
            | Q(source_group__stage=current)
            | Q(source_match__bracket__stage=current)
        ).select_related(
            "target_league_entry__group__stage",
            "target_tournament_entry__bracket__stage",
        )
        targets.extend(_advancement_target_stage(source) for source in sources)
        for target in targets:
            if target is not None and target.pk not in seen:
                seen.add(target.pk)
                stages.append(target)
    return stages


def stage_result_clear_impact(stage):
    stages = _collect_result_clear_stages(stage)
    rows = []
    for item in stages:
        if item.stage_type == Stage.TYPE_LEAGUE:
            count = RoundRobinMatch.objects.filter(group__stage=item).filter(
                Q(completed=True)
                | Q(pair1_games__isnull=False)
                | Q(pair2_games__isnull=False)
            ).count()
            retired_count = LeagueEntry.objects.filter(
                group__stage=item, retired=True,
            ).count()
        else:
            count = TournamentMatch.objects.filter(bracket__stage=item).filter(
                Q(pair1_games__isnull=False) | Q(pair2_games__isnull=False)
            ).count()
            retired_count = 0
        rows.append({
            "stage": item,
            "result_match_count": count,
            "retired_entry_count": retired_count,
        })
    active_replacements = list(ScheduleReplacementHistory.objects.filter(
        original_match__group__stage__in=stages,
        reverted_at__isnull=True,
    ).select_related(
        "original_match__group", "original_match__pair1", "original_match__pair2",
        "replacement_match__pair1", "replacement_match__pair2",
    ))
    return {
        "stages": stages,
        "rows": rows,
        "total_result_match_count": sum(row["result_match_count"] for row in rows),
        "active_replacements": active_replacements,
        "blocked": bool(active_replacements),
    }


def clear_stage_results(stage):
    """構造と組み合わせを残し、後続Stageを含めて結果を初期化する。"""
    with transaction.atomic():
        impact = stage_result_clear_impact(stage)
        if impact["blocked"]:
            raise ValidationError(
                "リタイアによる追加対戦への差し替えが残っています。"
                "先にリーグ表の「差し替えを取り消す」で戻してください。"
            )
        stages = impact["stages"]
        create_tournament_backup(
            stage.category.tournament,
            label=f"結果削除前自動: Stage「{stage.name}」",
            kind=TournamentBackup.KIND_AUTO_BEFORE_DELETE,
        )
        for item in stages:
            if item.stage_type == Stage.TYPE_LEAGUE:
                LeagueEntry.objects.filter(group__stage=item).update(
                    retired=False, retired_reason="",
                )
                matches = RoundRobinMatch.objects.filter(group__stage=item)
                RoundRobinMatchLeg.objects.filter(match__in=matches).delete()
                matches.update(
                    pair1_games=None, pair2_games=None, completed=False,
                    result_type=RoundRobinMatch.RESULT_NORMAL,
                )
                for group in Group.objects.filter(stage=item):
                    update_group_ranking(group, reset_rank=True)
            else:
                matches = TournamentMatch.objects.filter(bracket__stage=item)
                TournamentMatchLeg.objects.filter(match__in=matches).delete()
                matches.update(
                    pair1_games=None, pair2_games=None, winner=None,
                    result_type=TournamentMatch.RESULT_NORMAL,
                )
                for match in matches.exclude(next_match=None):
                    if match.next_slot in ("pair1", "pair2"):
                        TournamentMatch.objects.filter(pk=match.next_match_id).update(
                            **{match.next_slot: None},
                        )
                for bracket in TournamentBracket.objects.filter(stage=item):
                    advance_tournament_bye_winners(bracket)
            Schedule.objects.filter(
                Q(round_robin_match__group__stage=item)
                | Q(tournament_match__bracket__stage=item)
            ).update(called=False, started=False, finished=False)
        for item in stages:
            auto_apply_stage_advancements_if_ready(item)
        return len(stages)


def delete_stage(stage):
    with transaction.atomic():
        create_tournament_backup(
            stage.category.tournament,
            label=f"削除前自動: Stage「{stage.name}」",
            kind=TournamentBackup.KIND_AUTO_BEFORE_DELETE,
        )
        downstream_stages = _collect_downstream_stages(stage)
        strong_set_ids = {stage.id} | {item.id for item in downstream_stages}

        sources = AdvancementSource.objects.filter(
            Q(source_stage_id__in=strong_set_ids)
            | Q(source_group__stage_id__in=strong_set_ids)
            | Q(source_match__bracket__stage_id__in=strong_set_ids)
        )

        for source in sources:
            target = _advancement_target(source)

            if not target:
                continue

            target_stage = _advancement_target_stage(source)

            if target_stage and target_stage.id in strong_set_ids:
                continue

            target.participant = None
            update_fields = ["participant"]

            if isinstance(target, TournamentEntry):
                target.source_pair = None
                update_fields.append("source_pair")

            target.save(update_fields=update_fields)

        stage.delete()


def category_deletion_impact(category):
    stages = list(
        Stage.objects.filter(category=category).order_by("display_order", "name")
    )
    stages_with_results = [stage for stage in stages if _stage_has_results(stage)]

    return {
        "stages": stages,
        "participant_count": Participant.objects.filter(category=category).count(),
        "league_entry_count": LeagueEntry.objects.filter(category=category).count(),
        "tournament_entry_count": TournamentEntry.objects.filter(
            bracket__category=category,
        ).count(),
        "round_robin_match_count": RoundRobinMatch.objects.filter(
            group__category=category,
        ).count(),
        "tournament_match_count": TournamentMatch.objects.filter(
            bracket__category=category,
        ).count(),
        "stages_with_results": stages_with_results,
        "blocked": bool(stages_with_results),
    }


def delete_category(category):
    with transaction.atomic():
        create_tournament_backup(
            category.tournament,
            label=f"削除前自動: カテゴリ「{category.name}」",
            kind=TournamentBackup.KIND_AUTO_BEFORE_DELETE,
        )
        category.delete()


def group_deletion_impact(group):
    entries = LeagueEntry.objects.filter(group=group)
    matches = RoundRobinMatch.objects.filter(group=group).select_related(
        "pair1", "pair2",
    )
    completed_matches = [match for match in matches if match.completed]
    sources = list(
        AdvancementSource.objects.filter(source_group=group).select_related(
            "target_league_entry__group__stage",
            "target_tournament_entry__bracket__stage",
        )
    )
    downstream_has_results = any(
        _target_has_score(_advancement_target(source))
        for source in sources
        if _advancement_target(source)
    )
    return {
        "entry_count": entries.count(),
        "filled_entry_count": entries.filter(participant__isnull=False).count(),
        "match_count": matches.count(),
        "completed_matches": completed_matches,
        "affected_stages": _advancement_impact_for_sources(sources),
        "downstream_has_results": downstream_has_results,
        "blocked": bool(completed_matches) or downstream_has_results,
    }


def delete_group(group):
    with transaction.atomic():
        create_tournament_backup(
            group.category.tournament,
            label=f"削除前自動: グループ「{group.name}」",
            kind=TournamentBackup.KIND_AUTO_BEFORE_DELETE,
        )
        sources = AdvancementSource.objects.filter(source_group=group)

        for source in sources:
            target = _advancement_target(source)

            if not target:
                continue

            target.participant = None
            update_fields = ["participant"]

            if isinstance(target, TournamentEntry):
                target.source_pair = None
                update_fields.append("source_pair")

            target.save(update_fields=update_fields)

        group.delete()


def tournament_bracket_deletion_impact(bracket):
    entries = TournamentEntry.objects.filter(bracket=bracket)
    matches = TournamentMatch.objects.filter(bracket=bracket).select_related(
        "pair1", "pair2",
    )
    scored_matches = [match for match in matches if tournament_match_has_score(match)]
    sources = list(
        AdvancementSource.objects.filter(
            source_match__bracket=bracket,
        ).select_related(
            "target_league_entry__group__stage",
            "target_tournament_entry__bracket__stage",
        )
    )
    downstream_has_results = any(
        _target_has_score(_advancement_target(source))
        for source in sources
        if _advancement_target(source)
    )
    return {
        "entry_count": entries.count(),
        "filled_entry_count": entries.filter(participant__isnull=False).count(),
        "match_count": matches.count(),
        "scored_matches": scored_matches,
        "affected_stages": _advancement_impact_for_sources(sources),
        "downstream_has_results": downstream_has_results,
        "blocked": bool(scored_matches) or downstream_has_results,
    }


def delete_tournament_bracket(bracket):
    with transaction.atomic():
        create_tournament_backup(
            bracket.category.tournament,
            label=f"削除前自動: トーナメント表「{bracket.name}」",
            kind=TournamentBackup.KIND_AUTO_BEFORE_DELETE,
        )
        sources = AdvancementSource.objects.filter(source_match__bracket=bracket)

        for source in sources:
            target = _advancement_target(source)

            if not target:
                continue

            target.participant = None
            update_fields = ["participant"]

            if isinstance(target, TournamentEntry):
                target.source_pair = None
                update_fields.append("source_pair")

            target.save(update_fields=update_fields)

        bracket.delete()


def get_single_tournament_entry(match):
    if match.pair1 and not match.pair2:
        return match.pair1

    if match.pair2 and not match.pair1:
        return match.pair2

    return None


def clear_advanced_tournament_winner(match, winner):
    if not match.next_match or not winner:
        return

    if match.next_slot == "pair1":

        if match.next_match.pair1 == winner:
            match.next_match.pair1 = None
            match.next_match.save()

    elif match.next_slot == "pair2":

        if match.next_match.pair2 == winner:
            match.next_match.pair2 = None
            match.next_match.save()


def delete_tournament_score(match):

    with transaction.atomic():

        match = TournamentMatch.objects.select_for_update().get(
            id=match.id
        )

        # --------------------------------------
        # 次試合に結果が入っている場合は削除不可
        # --------------------------------------
        next_has_score = False

        if match.next_match:
            next_has_score = tournament_match_has_score(match.next_match)

        if next_has_score:
            return "次の試合に結果が入力されているため、この結果は削除できません。"

        # --------------------------------------
        # 次試合へ送った勝者を取り消す
        # --------------------------------------
        clear_advanced_tournament_winner(
            match,
            match.winner
        )

        # --------------------------------------
        # この試合の結果をリセット
        # --------------------------------------
        match.pair1_games = None
        match.pair2_games = None
        match.winner = None
        match.result_type = TournamentMatch.RESULT_NORMAL

        match.save()
        match.legs.all().delete()

        # --------------------------------------
        # 対応するSchedule状態を未着手へ戻す
        # --------------------------------------
        Schedule.objects.filter(
            tournament_match=match
        ).update(
            called=False,
            started=False,
            finished=False,
        )

        try:
            auto_apply_stage_advancements_if_ready(
                match.bracket.stage
            )
        except ValidationError as error:
            transaction.set_rollback(True)
            return " ".join(error.messages)

    return None


def advance_tournament_winner(
    match,
    winner
):

    if not match.next_match:
        return

    if match.next_slot == "pair1":
        match.next_match.pair1 = winner

    elif match.next_slot == "pair2":
        match.next_match.pair2 = winner

    match.next_match.save()


def mark_tournament_match_schedules_finished(match):
    """トーナメント試合が自動確定したとき、進行表も完了へ同期する。"""

    Schedule.objects.filter(
        tournament_match=match,
    ).update(
        called=True,
        started=True,
        finished=True,
    )


def advance_tournament_single_entry_winners(match):
    """片側だけが残った通常試合を不戦通過として後続へ流す。"""

    if not match:
        return

    match = TournamentMatch.objects.select_for_update().get(
        id=match.id
    )

    winner = get_single_tournament_entry(match)

    if not winner:
        return

    if tournament_match_has_score(match):
        return

    if match.winner != winner:
        clear_advanced_tournament_winner(
            match,
            match.winner,
        )

        match.winner = winner
        match.save(
            update_fields=["winner"]
        )

    mark_tournament_match_schedules_finished(match)

    advance_tournament_winner(
        match,
        winner,
    )

    if match.next_match_id:
        advance_tournament_single_entry_winners(
            match.next_match
        )


def advance_tournament_bye_winners(bracket):
    """S試合は表示用ではなく、bye通過を次試合へ流す内部試合として扱う。"""

    seed_matches = TournamentMatch.objects.filter(
        bracket=bracket,
        match_code__startswith="S",
    ).select_related(
        "pair1",
        "pair2",
        "winner",
        "next_match",
    ).order_by(
        "round_number",
        "match_number",
    )

    for match in seed_matches:
        # 前の回戦が更新したpairとnext_matchを、キャッシュからではなく読み直す。
        match.refresh_from_db()
        winner = get_single_tournament_entry(match)

        if not winner:
            continue

        if tournament_match_has_score(match):
            continue

        if match.winner != winner:
            clear_advanced_tournament_winner(
                match,
                match.winner
            )

            match.winner = winner
            match.save(
                update_fields=["winner"]
            )

        advance_tournament_winner(
            match,
            winner
        )


def save_tournament_score(
    match,
    pair1_games,
    pair2_games
):

    with transaction.atomic():

        match = TournamentMatch.objects.select_for_update().get(
            id=match.id
        )

        # --------------------------------------
        # 対戦未確定の試合は保存不可
        # --------------------------------------
        if not match.pair1 or not match.pair2:
            return "対戦ペアが未確定です。"

        error = validate_tournament_score_change(
            match,
            pair1_games,
            pair2_games
        )

        if error:
            return error

        old_winner = match.winner

        # --------------------------------------
        # スコア保存
        # --------------------------------------
        match.pair1_games = pair1_games
        match.pair2_games = pair2_games
        match.result_type = TournamentMatch.RESULT_NORMAL

        # --------------------------------------
        # 勝者決定
        # --------------------------------------
        if pair1_games > pair2_games:
            winner = match.pair1
        else:
            winner = match.pair2

        if old_winner and old_winner != winner:
            clear_advanced_tournament_winner(
                match,
                old_winner
        )

        match.winner = winner

        match.save()

        # --------------------------------------
        # Schedule状態更新
        # --------------------------------------
        Schedule.objects.filter(
            tournament_match=match
        ).update(
            called=True,
            started=True,
            finished=True,
        )

        try:
            auto_apply_stage_advancements_if_ready(
                match.bracket.stage
            )
        except ValidationError as error:
            transaction.set_rollback(True)
            return " ".join(error.messages)

        # --------------------------------------
        # 勝者を次試合へ反映
        # --------------------------------------
        advance_tournament_winner(
            match,
            winner
        )

    return None


def save_tournament_star_score(match, legs):
    pair1_legs = legs.count("pair1")
    pair2_legs = legs.count("pair2")

    error = validate_star_score(
        pair1_legs,
        pair2_legs,
        len(legs)
    )

    if error:
        return error

    with transaction.atomic():
        error = save_tournament_score(
            match,
            pair1_legs,
            pair2_legs
        )

        if error:
            return error

        match.legs.all().delete()

        TournamentMatchLeg.objects.bulk_create([
            TournamentMatchLeg(
                match=match,
                leg_number=index + 1,
                winner_side=side,
            )
            for index, side in enumerate(legs)
            if side
        ])

    return None


def save_tournament_star_summary_score(match, pair1_legs, pair2_legs):
    error = validate_star_score(
        pair1_legs,
        pair2_legs,
        match.match_games
    )

    if error:
        return error

    with transaction.atomic():
        error = save_tournament_score(
            match,
            pair1_legs,
            pair2_legs
        )

        if error:
            return error

        match.legs.all().delete()

    return None


def save_tournament_retirement(match, retired_side):
    """トーナメント試合をリタイア結果として保存する。"""

    with transaction.atomic():

        match = TournamentMatch.objects.select_for_update().get(
            id=match.id
        )

        if not match.pair1 or not match.pair2:
            return "対戦ペアが未確定です。"

        if retired_side not in ["pair1", "pair2", "both"]:
            return "リタイアする側を確認してください。"

        win_games = (match.match_games // 2) + 1

        if retired_side == "pair1":
            pair1_games = 0
            pair2_games = win_games
            winner = match.pair2
        elif retired_side == "pair2":
            pair1_games = win_games
            pair2_games = 0
            winner = match.pair1
        else:
            pair1_games = 0
            pair2_games = 0
            winner = None

        if retired_side == "both":
            error = None

            if (
                match.winner
                and match.next_match
                and tournament_match_has_score(match.next_match)
            ):
                error = (
                    "次の試合に結果が入力されているため、"
                    "勝者を取り消すことはできません。"
                )
        else:
            error = validate_tournament_score_change(
                match,
                pair1_games,
                pair2_games,
            )

        if error:
            return error

        old_winner = match.winner

        match.pair1_games = pair1_games
        match.pair2_games = pair2_games
        match.winner = winner
        match.result_type = TournamentMatch.RESULT_RETIREMENT

        if old_winner and old_winner != winner:
            clear_advanced_tournament_winner(
                match,
                old_winner,
            )

        match.save()
        match.legs.all().delete()

        Schedule.objects.filter(
            tournament_match=match
        ).update(
            called=True,
            started=True,
            finished=True,
        )

        if winner:
            advance_tournament_winner(
                match,
                winner,
            )
        elif retired_side == "both" and match.next_match_id:
            advance_tournament_single_entry_winners(
                match.next_match
            )

        auto_apply_stage_advancements_if_ready(
            match.bracket.stage
        )

    return None


def validate_tournament_score_change(
    match,
    pair1_games,
    pair2_games
):
    if is_internal_seed_match(match):
        return "内部通過試合には結果を入力できません。"

    # --------------------------------------
    # 次試合がなければ影響先がないのでOK
    # --------------------------------------
    if not match.next_match:
        return None

    # --------------------------------------
    # まだこの試合に勝者がいない場合は
    # 初回入力なのでOK
    # --------------------------------------
    old_winner = match.winner

    if not old_winner:
        return None

    # --------------------------------------
    # 次試合に結果が入っているか確認
    # --------------------------------------
    next_has_score = (
        match.next_match.pair1_games is not None
        or match.next_match.pair2_games is not None
    )

    if not next_has_score:
        return None

    # --------------------------------------
    # 新しい勝者を判定
    # --------------------------------------
    if pair1_games > pair2_games:
        new_winner = match.pair1
    else:
        new_winner = match.pair2

    # --------------------------------------
    # 次試合に結果がある場合、
    # 勝者が変わる修正は禁止
    # --------------------------------------
    if old_winner != new_winner:
        return "次の試合に結果が入力されているため、勝敗が変わる修正はできません。"

    return None


def tournament_deletion_impact(tournament):
    from ..models import OperationSnapshot

    league_matches = RoundRobinMatch.objects.filter(group__category__tournament=tournament)
    bracket_matches = TournamentMatch.objects.filter(bracket__category__tournament=tournament)
    return {
        "category_count": Category.objects.filter(tournament=tournament).count(),
        "participant_count": Participant.objects.filter(category__tournament=tournament).count(),
        "round_robin_match_count": league_matches.count(),
        "tournament_match_count": bracket_matches.count(),
        "result_match_count": league_matches.filter(completed=True).count() + bracket_matches.filter(
            Q(pair1_games__isnull=False) | Q(pair2_games__isnull=False)
        ).count(),
        "snapshot_count": OperationSnapshot.objects.filter(tournament=tournament).count(),
        "backup_count": TournamentBackup.objects.filter(tournament=tournament).count(),
    }


def delete_tournament(tournament):
    with transaction.atomic():
        create_tournament_backup(
            tournament, label=f"削除前自動: 大会「{tournament.name}」",
            kind=TournamentBackup.KIND_AUTO_BEFORE_DELETE,
        )
        tournament.delete()

"""大会のCASCADE配下を保存し、同じIDで大会全体を復元する。"""

from collections import Counter, defaultdict
from datetime import date, datetime, time
import json
import re

from django.apps import apps
from django.contrib.admin.utils import NestedObjects
from django.core import serializers
from django.core.exceptions import ValidationError
from django.core.serializers.json import DjangoJSONEncoder
from django.db import IntegrityError, connections, router, transaction
from django.db.migrations.recorder import MigrationRecorder
from django.utils import timezone

from ..helpers.tournament_codes import validate_tournament_code
from ..models import (DayChangeSession, HqWorker, OperationSnapshot, PublicAccessCount,
                      PublicAccessDevice, Tournament, TournamentBackup)


MODEL_DISPLAY_NAMES = {
    "core.tournament": "大会",
    "core.category": "カテゴリ",
    "core.tournamentcolor": "カテゴリの色",
    "core.stage": "Stage",
    "core.group": "リーグ(グループ)",
    "core.leagueentry": "リーグ枠",
    "core.roundrobinmatch": "リーグ試合",
    "core.roundrobinmatchleg": "リーグ試合の対戦明細",
    "core.groupranking": "リーグ順位",
    "core.tournamentbracket": "トーナメント表",
    "core.tournamententry": "トーナメント枠",
    "core.tournamentmatch": "トーナメント試合",
    "core.tournamentmatchleg": "トーナメント試合の対戦明細",
    "core.advancementsource": "進出元設定",
    "core.participant": "参加者",
    "core.participantorganizationvalue": "参加者の所属",
    "core.tournamentorganizationfield": "所属項目",
    "core.court": "コート",
    "core.scheduleblock": "日程区分",
    "core.schedule": "進行表の枠",
    "core.schedulemovehistory": "進行表の移動履歴",
    "core.schedulereplacementhistory": "進行表の差し替え履歴",
    "core.daychangesession": "当日の変更中の記録",
    "core.daychangerecord": "当日の変更の記録",
    "core.daychangeentry": "当日の変更の対象",
    "core.daychangediscardedmatch": "当日の変更で捨てる試合",
    "core.daychangenewmatch": "当日の変更でできた試合",
}


# この3項目だけは大会payload外を参照できる。処理方針も明示する。
EXTERNAL_REFERENCE_POLICIES = {
    ("core.tournament", "score_sheet_template"): "clear_missing_template_with_notice",
    ("core.tournament", "owner"): "ignore_payload_owner",
    ("core.schedulemovehistory", "created_by"): "clear_missing_user",
}

REFERENCE_FIELD_DISPLAY_NAMES = {
    "owner": "所有者",
    "score_sheet_template": "スコアシートの様式",
    "tournament": "大会",
    "color": "カテゴリの色",
    "category": "カテゴリ",
    "advancement_source_stage": "進出元Stage",
    "participant": "参加者",
    "field": "所属項目",
    "stage": "Stage",
    "added_on_day_participant": "当日追加の参加者",
    "group": "リーグ",
    "pair1": "対戦者1",
    "pair2": "対戦者2",
    "match": "試合",
    "pair": "参加者枠",
    "bracket": "トーナメント表",
    "source_pair": "進出元のリーグ枠",
    "winner": "勝者",
    "next_match": "次の試合",
    "target_league_entry": "進出先のリーグ枠",
    "target_tournament_entry": "進出先のトーナメント枠",
    "source_stage": "進出元Stage",
    "source_group": "進出元リーグ",
    "source_match": "進出元試合",
    "ghost_of": "移動元の進行表の枠",
    "schedule_block": "日程区分",
    "court": "コート",
    "round_robin_match": "リーグ試合",
    "tournament_match": "トーナメント試合",
    "referee_participant": "審判",
    "referee_source_stage": "審判の進出元Stage",
    "referee_source_group": "審判の進出元リーグ",
    "referee_source_match": "審判の進出元試合",
    "schedule": "進行表の枠",
    "ghost": "移動元の表示枠",
    "from_schedule_block": "移動前の日程区分",
    "from_court": "移動前のコート",
    "to_schedule_block": "移動先の日程区分",
    "to_court": "移動先のコート",
    "created_by": "操作したユーザー",
    "original_match": "差し替え前の試合",
    "replacement_match": "差し替え後の試合",
    "original_schedule_block": "差し替え前の日程区分",
    "original_court": "差し替え前のコート",
    "record": "当日の変更の記録",
    "entry": "参加者枠",
    "from_group": "変更前のリーグ",
    "to_group": "変更後のリーグ",
}


class BackupReferenceError(ValidationError):
    """ファイル取り込みでも参照箇所の説明をそのまま表示する。"""


def build_backup_count_rows(saved_counts, current_counts):
    """既知のデータは表示用の順序、未知のデータはラベル順で件数を比較する。"""
    labels = saved_counts.keys() | current_counts.keys()
    ordered_labels = [label for label in MODEL_DISPLAY_NAMES if label in labels]
    ordered_labels.extend(sorted(labels - MODEL_DISPLAY_NAMES.keys()))
    return [
        {
            "model": label,
            "display_name": MODEL_DISPLAY_NAMES.get(label, label),
            "backup_count": saved_counts.get(label, 0),
            "current_count": current_counts.get(label, 0),
            "changed": saved_counts.get(label, 0) != current_counts.get(label, 0),
        }
        for label in ordered_labels
    ]


def collect_tournament_objects(tournament):
    collector = NestedObjects(using=router.db_for_write(Tournament))
    collector.collect([tournament])
    return sorted(
        (
            obj
            for model, objects in collector.data.items()
            if model not in (OperationSnapshot, TournamentBackup, DayChangeSession, HqWorker,
                             PublicAccessCount, PublicAccessDevice)
            for obj in objects
        ),
        key=lambda obj: (
            2 if obj._meta.model_name == "schedulemovehistory" else
            1 if obj._meta.model_name == "schedule" and obj.is_ghost else 0,
            obj._meta.label_lower, obj.pk,
        ),
    )


def current_schema_version():
    return (
        MigrationRecorder.Migration.objects.filter(app="core")
        .order_by("-id")
        .values_list("name", flat=True)
        .first()
        or ""
    )


def _json_default(value):
    # Python serializerは日時をそのまま返す。マイクロ秒を落とさずJSON化する。
    if isinstance(value, (datetime, date, time)):
        return value.isoformat()
    return DjangoJSONEncoder().default(value)


def build_tournament_backup(
    tournament, *, label, note="", kind=TournamentBackup.KIND_MANUAL,
):
    """DBへ保存せず、その時点の大会バックアップを組み立てる。"""
    objects = collect_tournament_objects(tournament)
    payload = serializers.serialize("python", objects)
    for item in payload:
        if item["model"] == "core.tournament":
            item["fields"].pop("owner", None)
    payload = json.loads(json.dumps(payload, default=_json_default))
    return TournamentBackup(
        tournament=tournament,
        owner=tournament.owner,
        tournament_code=tournament.code,
        tournament_name=tournament.name,
        kind=kind,
        label=label,
        note=note,
        schema_version=current_schema_version(),
        object_count=len(objects),
        payload=payload,
        created_at=timezone.now(),
    )


def create_tournament_backup(
    tournament, *, label, note="", kind=TournamentBackup.KIND_MANUAL,
):
    backup = build_tournament_backup(tournament, label=label, note=note, kind=kind)
    backup.save()
    return backup


def backup_file_data(backup):
    """通常ダウンロードとアカウント削除ZIPで同じ取り込み形式を使う。"""
    return {
        "format": "iscony-tournament-backup",
        "format_version": 1,
        "tournament_code": backup.tournament_code,
        "tournament_name": backup.tournament_name,
        "label": backup.label,
        "kind": backup.kind,
        "created_at": backup.created_at,
        "schema_version": backup.schema_version,
        "object_count": backup.object_count,
        "objects": backup.payload,
    }


def backup_model_counts(backup):
    return dict(sorted(Counter(item["model"] for item in backup.payload).items()))


def current_model_counts(tournament):
    return dict(sorted(Counter(
        obj._meta.label_lower for obj in collect_tournament_objects(tournament)
    ).items()))


def _without_tournament_owner(payload):
    """所有者はファイルでは移さない。元の JSON は変更しない。"""
    clean = []
    for item in payload:
        if not isinstance(item, dict) or not isinstance(item.get("fields"), dict):
            raise ValidationError("バックアップのデータが壊れています。")
        if item.get("model") == "core.tournament":
            item = dict(item, fields={k: v for k, v in item["fields"].items() if k != "owner"})
        clean.append(item)
    return clean


def _deserialize_backup(backup, using, *, tournament_pk=None):
    """削除前に形式・対象大会・重複ID・参照先を確認する。"""
    if not isinstance(backup.payload, list):
        raise ValidationError("バックアップのデータが壊れています。")
    payload = _without_tournament_owner(backup.payload)
    objects = list(serializers.deserialize("python", payload, using=using))
    keys = set()
    tournament_count = 0
    for item in objects:
        obj = item.object
        key = (obj._meta.label_lower, obj.pk)
        if (
            obj.pk is None or key in keys
            or isinstance(obj, (OperationSnapshot, TournamentBackup, DayChangeSession,
                                  PublicAccessCount, PublicAccessDevice))
        ):
            raise ValidationError("バックアップのデータが壊れています。")
        keys.add(key)
        if isinstance(obj, Tournament):
            if obj.pk != (backup.tournament_id if tournament_pk is None else tournament_pk):
                raise ValidationError("バックアップの大会が一致しません。")
            tournament_count += 1
    if tournament_count != 1:
        raise ValidationError("バックアップに対象大会のデータがありません。")
    for item in objects:
        obj = item.object
        label = obj._meta.label_lower
        for field in obj._meta.concrete_fields:
            if not (field.many_to_one or field.one_to_one):
                continue
            value = getattr(obj, field.attname)
            if value is None:
                continue
            policy = EXTERNAL_REFERENCE_POLICIES.get((label, field.name))
            if policy:
                if policy == "clear_missing_user" and not (
                    field.related_model._base_manager.using(using).filter(pk=value).exists()
                ):
                    setattr(obj, field.attname, None)
                continue
            if (field.related_model._meta.label_lower, value) not in keys:
                model_name = MODEL_DISPLAY_NAMES[label]
                field_name = REFERENCE_FIELD_DISPLAY_NAMES[field.name]
                raise BackupReferenceError(
                    "バックアップに、この大会の外のデータを指す参照が含まれているため"
                    f"読み込めません（{model_name} ID {obj.pk} の{field_name}）"
                )
    _number_legacy_backup_entries(objects, backup.payload)
    _upgrade_legacy_champion_layouts(objects, backup.schema_version)
    objects.sort(key=lambda item: (
        2 if item.object._meta.model_name == "schedulemovehistory" else
        1 if item.object._meta.model_name == "schedule" and item.object.is_ghost else 0,
    ))
    return objects, keys


def restore_tournament_backup(backup):
    using = router.db_for_write(Tournament)
    try:
        with transaction.atomic(using=using):
            if backup.tournament_id is None:
                raise ValidationError("この大会は削除済みのため、段階1では復元できません。")
            tournament = Tournament.objects.using(using).select_for_update().get(
                pk=backup.tournament_id,
            )
            version = current_schema_version()
            if not _compatible_schema_version(backup.schema_version, version):
                raise ValidationError(
                    "バックアップ作成時とデータ構造のバージョンが異なるため復元できません"
                    f" (バックアップ: {backup.schema_version} / 現在: {version})"
                )
            objects, keys = _deserialize_backup(backup, using)
            for item in objects:
                if isinstance(item.object, Tournament):
                    item.object.owner_id = tournament.owner_id
                    item.object.code = tournament.code
            current = collect_tournament_objects(tournament)
            current_keys = {(obj._meta.label_lower, obj.pk) for obj in current}
            # 別大会などに使われているIDを上書きしない。
            outside_ids = defaultdict(list)
            for item in objects:
                obj = item.object
                if (obj._meta.label_lower, obj.pk) not in current_keys:
                    outside_ids[type(obj)].append(obj.pk)
            for model, pks in outside_ids.items():
                if model._base_manager.using(using).filter(pk__in=pks).exists():
                    raise ValidationError("復元対象のIDが大会外のデータと重複しています。")

            notices = []
            for item in objects:
                obj = item.object
                if isinstance(obj, Tournament) and obj.score_sheet_template_id:
                    template_model = Tournament._meta.get_field("score_sheet_template").remote_field.model
                    if not template_model.objects.using(using).filter(
                        pk=obj.score_sheet_template_id,
                    ).exists():
                        obj.score_sheet_template_id = None
                        notices.append("スコアシートテンプレートが見つからないため、未設定として復元しました。")

            pre_restore_backup = create_tournament_backup(
                tournament,
                label=f"復元前自動: {backup.label}"[:200],
                kind=TournamentBackup.KIND_AUTO_BEFORE_RESTORE,
            )
            by_model = defaultdict(list)
            for obj in current:
                if not isinstance(obj, (Tournament, OperationSnapshot, TournamentBackup, DayChangeSession)):
                    by_model[type(obj)].append(obj.pk)
            for model, pks in by_model.items():
                model._base_manager.using(using).filter(pk__in=pks).delete()
            for item in objects:
                item.save(using=using)
            connections[using].check_constraints()
            # 孤立した行や大会外のオブジェクトを混ぜたpayloadも全体ロールバックする。
            restored_keys = {
                (obj._meta.label_lower, obj.pk)
                for obj in collect_tournament_objects(
                    Tournament.objects.using(using).get(pk=tournament.pk)
                )
            }
            if restored_keys != keys:
                raise ValidationError("バックアップに大会外または不整合なデータが含まれています。")
            return {
                "restored_objects": len(objects),
                "pre_restore_backup": pre_restore_backup,
                "notices": notices,
            }
    except ValidationError:
        raise
    except Exception as error:
        # atomicを抜けてロールバックした後で画面向けのエラーに変換する。
        raise ValidationError(
            f"復元中にエラーが発生したため、何も変更していません: {error}"
        ) from error


def backup_tournament_identity(payload):
    """payloadの唯一の大会から元のID・コード・名前を取得する。"""
    try:
        tournaments = [item for item in payload if item["model"] == "core.tournament"]
        if len(tournaments) != 1:
            raise ValueError
        item = tournaments[0]
        pk = item["pk"]
        code, name = item["fields"]["code"], item["fields"]["name"]
        if (
            not isinstance(pk, int) or isinstance(pk, bool)
            or not isinstance(code, str) or not code or len(code) > 20
            or not isinstance(name, str) or not name or len(name) > 100
        ):
            raise ValueError
        return pk, code, name
    except (TypeError, KeyError, ValueError) as error:
        raise ValidationError("バックアップに対象大会のデータがありません。") from error


def _compatible_schema_version(saved, current):
    compatible = [
        "0063_tournamententry_added_on_day_and_more",
        "0064_tournament_leg_numbers",
        "0065_tournament_score_sheet_print_match_code",
        "0066_schedule_ghost_and_move_history",
        "0067_group_hq_comment_tournamentbracket_hq_comment",
        "0068_tournamentbackup_auto_before_day_addition",
        "0069_tournament_league_score_color_default_none",
        "0070_tournamentcolor_category_color",
        "0071_champion_text_formats",
        "0072_tournament_public_qr_comment",
        "0073_tournament_public_qr_show_url",
        "0074_alter_tournament_score_sheet_print_match_code",
        "0075_tournament_feedback_form_url",
        "0076_alter_participant_player2_name",
        "0077_tournament_default_match_games",
        "0078_tournament_public_notice",
        "0079_day_change_records",
        "0080_day_change_session",
        "0081_daychangenewmatch_tournament_match",
        "0082_seed_score_sheet_templates",
        "0083_tournament_score_sheet_print_match_key",
        "0084_tournament_ownership",
        "0085_hq_worker",
        "0086_category_print_settings",
        "0087_public_access_stats",
    ]
    return saved == current or (
        saved in compatible and current in compatible
        and compatible.index(saved) < compatible.index(current)
    )


def _upgrade_legacy_champion_layouts(objects, schema_version):
    """0070以前のバックアップの2段表示を、元payloadを変更せず引き継ぐ。"""
    if not _compatible_schema_version(
        schema_version, "0070_tournamentcolor_category_color",
    ):
        return
    fields_by_model = {
        "core.tournament": ("default_champion_text_layout", "default_single_champion_text_layout",
                            "default_split_champion_text_layout"),
        "core.tournamentbracket": ("champion_text_layout",),
    }
    for item in objects:
        obj = item.object
        for field in fields_by_model.get(obj._meta.label_lower, ()):
            if getattr(obj, field) == "name_org_2line":
                setattr(obj, field, "short_org_2line")


def _number_legacy_backup_entries(objects, payload):
    from ..models import Stage, TournamentBracket, TournamentEntry
    from .leg_numbers import number_ordered_entries

    missing = {item["pk"] for item in payload if item["model"] == "core.tournamententry"
               and "leg_number" not in item["fields"]}
    if not missing:
        return
    stages = {item.object.pk: item.object for item in objects if isinstance(item.object, Stage)}
    brackets = {item.object.pk: item.object for item in objects if isinstance(item.object, TournamentBracket)}
    entries = [item.object for item in objects if isinstance(item.object, TournamentEntry)]
    affected = {brackets[e.bracket_id].stage_id for e in entries if e.pk in missing}
    counters = {}
    for bracket in sorted(brackets.values(), key=lambda b: (b.display_order, b.name, b.pk)):
        if bracket.stage_id not in affected:
            continue
        key = ("stage", bracket.stage_id) if bracket.stage_id else ("bracket", bracket.pk)
        stage = stages.get(bracket.stage_id)
        group = sorted((e for e in entries if e.bracket_id == bracket.pk),
                       key=lambda e: (e.display_order, e.pk))
        if group:
            number_ordered_entries(group, counters.get(key, stage.leg_number_start if stage else 1),
                                   preserve_additions=True)
            counters[key] = max(e.leg_number for e in group) + 1


def _validate_schema_version(version):
    current = current_schema_version()
    if not _compatible_schema_version(version, current):
        raise ValidationError(
            "バックアップ作成時とデータ構造のバージョンが異なるため復元できません"
            f" (バックアップ: {version} / 現在: {current})"
        )


def _validate_payload_models(payload):
    allowed = {
        model._meta.label_lower for model in apps.get_app_config("core").get_models()
    } - {"core.operationsnapshot", "core.tournamentbackup", "core.scoresheettemplate", "core.daychangesession", "core.useraccountstate", "core.hqworker",
         "core.publicaccesscount", "core.publicaccessdevice"}
    if not isinstance(payload, list) or any(
        not isinstance(item, dict) or not isinstance(item.get("model"), str)
        or item["model"] not in allowed
        for item in payload
    ):
        raise ValidationError("大会のデータ以外が含まれているため読み込めません。")


def suggest_tournament_revive_code(code):
    """元コードを整え、必要なら接尾辞を付けて20文字以内の未使用候補を探す。"""
    base = re.sub(r"[^A-Z0-9_-]", "", code.upper())[:20]
    if not base:
        return ""
    try:
        validate_tournament_code(code)
    except ValidationError:
        if not Tournament.objects.filter(code=base).exists():
            return base
    for number in range(2, 1000):
        suffix = f"-{number}"
        candidate = base[:20 - len(suffix)] + suffix
        if not Tournament.objects.filter(code=candidate).exists():
            return candidate
    return ""


def revive_tournament_from_backup(backup, *, owner=None, new_code=None):
    using = router.db_for_write(Tournament)
    try:
        with transaction.atomic(using=using):
            if backup.tournament_id is not None:
                raise ValidationError("この大会は削除されていません。通常の復元を使ってください。")
            _validate_schema_version(backup.schema_version)
            _validate_payload_models(backup.payload)
            pk, code, name = backup_tournament_identity(backup.payload)
            if new_code is not None:
                code = new_code.strip().upper()
                if not code or len(code) > 20:
                    raise ValidationError("新しい大会コードは1文字以上20文字以内で入力してください。")
                validate_tournament_code(code)
            else:
                try:
                    validate_tournament_code(code)
                except ValidationError as error:
                    raise ValidationError(
                        f"元の大会コード({code})には使えない文字が含まれているため、"
                        "新しい大会コードを指定してください。"
                    ) from error
            objects, keys = _deserialize_backup(backup, using, tournament_pk=pk)
            for item in objects:
                if isinstance(item.object, Tournament):
                    item.object.owner_id = backup.owner_id or (owner.pk if owner else None)
                    item.object.code = code
            if Tournament.objects.using(using).filter(code=code).exists():
                raise ValidationError(f"同じ大会コード({code})の大会が既にあります。")
            by_model = defaultdict(list)
            for item in objects:
                by_model[type(item.object)].append(item.object.pk)
            for model, pks in by_model.items():
                if model._base_manager.using(using).filter(pk__in=pks).exists():
                    raise ValidationError("復元対象のIDが他の大会のデータと重複しています。")
            notices = []
            for item in objects:
                obj = item.object
                if isinstance(obj, Tournament) and obj.score_sheet_template_id:
                    model = Tournament._meta.get_field("score_sheet_template").remote_field.model
                    if not model.objects.using(using).filter(pk=obj.score_sheet_template_id).exists():
                        obj.score_sheet_template_id = None
                        notices.append("スコアシートテンプレートが見つからないため、未設定として復元しました。")
                item.save(using=using)
            connections[using].check_constraints()
            tournament = Tournament.objects.using(using).get(pk=pk)
            restored_keys = {
                (obj._meta.label_lower, obj.pk)
                for obj in collect_tournament_objects(tournament)
            }
            if restored_keys != keys:
                raise ValidationError("バックアップに大会外または不整合なデータが含まれています。")
            relinked = TournamentBackup.objects.using(using).filter(
                tournament__isnull=True, owner_id=backup.owner_id,
                payload__contains=[{"model": "core.tournament", "pk": pk}],
            ).update(tournament=tournament)
            return {
                "tournament": tournament, "restored_objects": len(objects),
                "relinked_backups": relinked, "notices": notices,
            }
    except ValidationError:
        raise
    except IntegrityError as error:
        # atomicを抜けてから調べ、同時取得による一意制約違反も画面へ返す。
        if Tournament.objects.using(using).filter(code=code).exists():
            raise ValidationError(f"同じ大会コード({code})の大会が既にあります。") from error
        raise ValidationError(
            f"復元中にエラーが発生したため、何も変更していません: {error}"
        ) from error
    except Exception as error:
        raise ValidationError(
            f"復元中にエラーが発生したため、何も変更していません: {error}"
        ) from error


def import_backup_file(uploaded_file, *, owner=None):
    limit = 20 * 1024 * 1024
    if uploaded_file.size > limit:
        raise ValidationError("バックアップファイルは20MB以内にしてください。")
    try:
        raw = uploaded_file.read(limit + 1)
        if len(raw) > limit:
            raise ValidationError("バックアップファイルは20MB以内にしてください。")
        data = json.loads(raw)
    except (ValueError, UnicodeError, RecursionError) as error:
        raise ValidationError("JSONファイルとして読み込めません。") from error
    if not isinstance(data, dict) or (
        data.get("format") != "iscony-tournament-backup" or data.get("format_version") != 1
    ):
        raise ValidationError("大会バックアップのファイル形式またはバージョンが異なります。")
    _validate_schema_version(data.get("schema_version"))
    payload = data.get("objects")
    _validate_payload_models(payload)
    payload = _without_tournament_owner(payload)
    pk, code, name = backup_tournament_identity(payload)
    # 表示用メタデータと実際の復元対象が異なるファイルを受け付けない。
    if data.get("tournament_code") != code or data.get("tournament_name") != name:
        raise ValidationError("バックアップの大会が一致しません。")
    candidate = TournamentBackup(payload=payload, tournament_id=pk)
    try:
        _deserialize_backup(candidate, router.db_for_write(Tournament))
    except BackupReferenceError:
        raise
    except Exception as error:
        raise ValidationError("バックアップのデータが壊れています。") from error
    tournament = Tournament.objects.filter(pk=pk).first()
    if tournament and owner and not owner.is_superuser and tournament.owner_id != owner.pk:
        raise ValidationError("この大会のバックアップは取り込めません。")
    if tournament and tournament.code != code:
        raise ValidationError(
            f"このファイルの大会IDは、別の大会(コード: {tournament.code})で使われているため読み込めません。"
        )
    return TournamentBackup.objects.create(
        owner=owner,
        tournament=tournament, tournament_code=code, tournament_name=name,
        schema_version=data["schema_version"], kind=TournamentBackup.KIND_MANUAL,
        label=f"ファイル読み込み: {data.get('label', '')}"[:200],
        object_count=len(payload), payload=payload,
    )

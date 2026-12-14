"""大会の進行を止めて当日の変更を行い、開始時点へ戻せるようにする。"""
from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from ..models import DayChangeSession, Tournament, TournamentBackup
from .backups import create_tournament_backup, restore_tournament_backup


SESSION_REQUIRED = "当日の変更を始めてから操作してください。"


def active_session(tournament):
    return DayChangeSession.objects.filter(tournament=tournament, ended_at__isnull=True).first()


def require_active_session(tournament):
    """呼び出し側のatomic内で大会をロックし、終了処理との競合を防ぐ。"""
    Tournament.objects.select_for_update().get(pk=tournament.pk)
    if active_session(tournament) is None:
        raise ValidationError(SESSION_REQUIRED)


def _actor(user):
    return user if user is not None and user.is_authenticated else None


@transaction.atomic
def start(tournament, user):
    tournament = Tournament.objects.select_for_update().get(pk=tournament.pk)
    if active_session(tournament):
        raise ValidationError("すでに当日の変更中です。")
    backup = create_tournament_backup(tournament, label="当日の変更開始前自動",
        kind=TournamentBackup.KIND_AUTO_BEFORE_DAY_CHANGE_SESSION)
    return DayChangeSession.objects.create(tournament=tournament, started_by=_actor(user), start_backup=backup)


def _locked_session(tournament):
    # 全サービスで大会→セッション→カテゴリの順にロックする。
    Tournament.objects.select_for_update().get(pk=tournament.pk)
    session = DayChangeSession.objects.select_for_update().filter(
        tournament=tournament, ended_at__isnull=True).first()
    if session is None:
        raise ValidationError("当日の変更中ではありません。")
    return session


def _end(session, user, outcome):
    session.ended_at = timezone.now()
    session.ended_by = _actor(user)
    session.outcome = outcome
    session.save(update_fields=["ended_at", "ended_by", "outcome"])
    return session


@transaction.atomic
def finish(tournament, user):
    return _end(_locked_session(tournament), user, "finished")


@transaction.atomic
def rollback(tournament, user):
    session = _locked_session(tournament)
    if session.start_backup_id is None:
        raise ValidationError("開始前のバックアップがありません。")
    restore_tournament_backup(session.start_backup)
    return _end(session, user, "rolled_back")

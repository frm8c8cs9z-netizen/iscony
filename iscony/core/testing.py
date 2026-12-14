"""テストで当日操作の前提を用意する。開始バックアップ自体はサービスのテストで検証。"""
from .models import DayChangeSession


def enable_day_changes(tournament):
    return DayChangeSession.objects.get_or_create(tournament=tournament, ended_at__isnull=True)[0]

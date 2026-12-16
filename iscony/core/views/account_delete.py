"""管理者による所有者アカウント・大会の一括削除。"""
from datetime import timedelta
from functools import wraps
from io import BytesIO
import json
import logging
from zipfile import ZipFile, ZIP_DEFLATED

from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.core.serializers.json import DjangoJSONEncoder
from django.db import transaction
from django.db.models import Count
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_GET, require_http_methods

from ..models import Tournament, TournamentBackup
from ..services.backups import build_tournament_backup, backup_file_data

DOWNLOAD_SESSION_KEY = "account_delete_download"
logger = logging.getLogger(__name__)


def _superuser_required(view):
    @login_required
    @wraps(view)
    def wrapped(request, *args, **kwargs):
        if not request.user.is_superuser or getattr(request, "hq_worker", None):
            raise Http404
        return view(request, *args, **kwargs)
    return wrapped


def _target(request, user_id, *, lock=False):
    users = get_user_model().objects
    if lock:
        users = users.select_for_update()
    return get_object_or_404(users, pk=user_id)


def _owned(target, *, lock=False):
    tournaments = Tournament.objects.filter(owner=target).order_by("pk")
    backups = TournamentBackup.objects.filter(owner=target).order_by("pk")
    if lock:
        tournaments = tournaments.select_for_update()
        backups = backups.select_for_update()
    return list(tournaments), list(backups.defer("payload"))


def _record(target, tournaments, backups):
    return {"user_id": target.pk, "tournament_ids": [t.pk for t in tournaments],
            "backup_ids": [b.pk for b in backups]}


def _block_reasons(request, target, tournaments):
    reasons = []
    if target.is_superuser:
        reasons.append("superuser のアカウントは削除できません。")
    if target.pk == request.user.pk:
        reasons.append("操作している管理者自身のアカウントは削除できません。")
    today = timezone.localdate()
    for tournament in tournaments:
        if (tournament.start_date is not None
                and today - timedelta(days=7) <= tournament.start_date <= today + timedelta(days=7)):
            reasons.append(f"開催日の前後7日に入る大会があるため削除できません: {tournament.name}（{tournament.code}、{tournament.start_date}）")
    return reasons


def _page(request, target, error=""):
    tournaments = list(Tournament.objects.filter(owner=target).annotate(
        worker_count=Count("hqworker")).order_by("pk"))
    return render(request, "core/account_delete.html", {
        "target": target, "tournaments": tournaments,
        "backup_count": TournamentBackup.objects.filter(owner=target).count(),
        "block_reasons": _block_reasons(request, target, tournaments), "error": error,
    })


@_superuser_required
@require_http_methods(["GET", "POST"])
def account_delete(request, user_id):
    target = _target(request, user_id)
    if request.method == "POST":
        try:
            with transaction.atomic():
                target = _target(request, user_id, lock=True)
                tournaments, backups = _owned(target, lock=True)
                reasons = _block_reasons(request, target, tournaments)
                if reasons:
                    return _page(request, target)
                if request.POST.get("account_name", "") != target.get_username():
                    return _page(request, target, "アカウント名が一致しません。")
                if request.session.get(DOWNLOAD_SESSION_KEY) != _record(target, tournaments, backups):
                    return _page(request, target, "もう一度ダウンロードしてください。")
                name, count = target.get_username(), len(tournaments)
                # 通常の大会削除ビューを通さず、自動バックアップを作らない。
                Tournament.objects.filter(pk__in=[t.pk for t in tournaments]).delete()
                TournamentBackup.objects.filter(pk__in=[b.pk for b in backups]).delete()
                target.delete()
        except Http404:
            raise
        except Exception:
            logger.exception("アカウント削除に失敗しました (user_id=%s)", user_id)
            target = _target(request, user_id)
            return _page(request, target, "削除中にエラーが発生したため、何も変更していません。")
        request.session.pop(DOWNLOAD_SESSION_KEY, None)
        messages.success(request, f"{name} のアカウントと大会 {count} 件を削除しました")
        return redirect(f"admin:{target._meta.app_label}_{target._meta.model_name}_changelist")
    return _page(request, target)


@_superuser_required
@require_GET
def account_delete_backup_zip(request, user_id):
    target = _target(request, user_id)
    request.session.pop(DOWNLOAD_SESSION_KEY, None)
    with transaction.atomic():
        target = _target(request, user_id, lock=True)
        tournaments, backups = _owned(target, lock=True)
        if _block_reasons(request, target, tournaments):
            return _page(request, target)
        output = BytesIO()
        with ZipFile(output, "w", compression=ZIP_DEFLATED) as archive:
            for tournament in tournaments:
                backup = build_tournament_backup(tournament, label="アカウント削除前")
                archive.writestr(f"tournament_{tournament.pk}.json", json.dumps(
                    backup_file_data(backup), cls=DjangoJSONEncoder, ensure_ascii=False))
            for backup in backups:
                if backup.tournament_id is None:
                    archive.writestr(f"saved_backup_{backup.pk}.json", json.dumps(
                        backup_file_data(backup), cls=DjangoJSONEncoder, ensure_ascii=False))
        record = _record(target, tournaments, backups)
    response = HttpResponse(output.getvalue(), content_type="application/zip")
    response["Content-Disposition"] = f'attachment; filename="iscony_account_{target.pk}_backup.zip"'
    request.session[DOWNLOAD_SESSION_KEY] = record
    return response

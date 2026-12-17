"""superuser向けのアカウント・大会管理。"""
from datetime import timedelta

from django.contrib import messages
from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models import Count, Exists, F, OuterRef, Q
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.debug import sensitive_post_parameters
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from ..form_defs.admin_portal import AccountAddForm, AccountPasswordForm, TournamentOwnerForm
from ..models import DayChangeSession, Tournament, TournamentBackup, UserAccountState
from .account_delete import _superuser_required, _target

ACCOUNT_STATUS_ACTIVE = "active"
ACCOUNT_STATUS_INACTIVE = "inactive"
ACCOUNT_STATUSES = {
    ACCOUNT_STATUS_ACTIVE: "有効",
    ACCOUNT_STATUS_INACTIVE: "無効",
}


def account_status(user):
    return ACCOUNT_STATUS_ACTIVE if user.is_active else ACCOUNT_STATUS_INACTIVE


def _editable_target(request, user_id, *, lock=False):
    target = _target(request, user_id, lock=lock)
    if target.pk == request.user.pk or target.is_superuser:
        raise Http404
    return target


def _portal_tournaments():
    return Tournament.objects.select_related("owner").annotate(
        day_change_active=Exists(DayChangeSession.objects.filter(
            tournament_id=OuterRef("pk"), outcome="",
        )),
    )


@_superuser_required
@require_GET
def admin_portal(request):
    status = request.GET.get("status", "")
    query = request.GET.get("q", "").strip()
    users = get_user_model().objects.annotate(tournament_count=Count("owned_tournaments")).order_by("username", "pk")
    if status in ACCOUNT_STATUSES:
        users = users.filter(is_active=status == ACCOUNT_STATUS_ACTIVE)
    if query:
        users = users.filter(username__icontains=query)
    rows = [{"account": user, "status_label": ACCOUNT_STATUSES[account_status(user)]} for user in users]
    today = timezone.localdate()
    today_tournaments = _portal_tournaments().filter(
        Q(start_date__range=(today, today + timedelta(days=7))) | Q(day_change_active=True),
    ).order_by(F("start_date").asc(nulls_last=True), "pk")
    return render(request, "core/admin_portal/list.html", {
        "rows": rows, "statuses": ACCOUNT_STATUSES, "status": status, "query": query,
        "today_tournaments": today_tournaments,
    })


@_superuser_required
@require_GET
def admin_portal_tournaments(request):
    query = request.GET.get("q", "").strip()
    tournaments = _portal_tournaments().order_by("-start_date", "pk")
    if query:
        tournaments = tournaments.filter(
            Q(owner__username__icontains=query) | Q(name__icontains=query) | Q(code__icontains=query),
        )
    return render(request, "core/admin_portal/tournaments.html", {
        "tournaments": tournaments, "query": query,
    })


@_superuser_required
@require_http_methods(["GET", "POST"])
def admin_portal_tournament_owner(request, tournament_id):
    with transaction.atomic():
        tournaments = Tournament.objects
        if request.method == "POST":
            tournaments = tournaments.select_for_update()
        tournament = get_object_or_404(tournaments, pk=tournament_id)
        form = TournamentOwnerForm(tournament, request.POST if request.method == "POST" else None)
        if request.method == "POST" and form.is_valid():
            old_name = tournament.owner.get_username() if tournament.owner_id else "なし"
            new_owner = form.cleaned_data["owner"]
            tournament.owner = new_owner
            tournament.save(update_fields=["owner"])
            TournamentBackup.objects.filter(tournament=tournament).update(owner=new_owner)
            messages.success(request, f"所有者を {old_name} から {new_owner.get_username()} に付け替えました")
            return redirect("admin_portal_tournaments")
    return render(request, "core/admin_portal/tournament_owner.html", {
        "tournament": tournament, "form": form,
        "has_choices": form.fields["owner"].queryset.exists(),
    })


@_superuser_required
@require_GET
def admin_portal_deleted_backups(request):
    query = request.GET.get("q", "").strip()
    backups = TournamentBackup.objects.filter(tournament__isnull=True).select_related("owner").defer(
        "payload",
    ).order_by("-created_at", "pk")
    if query:
        backups = backups.filter(
            Q(owner__username__icontains=query) | Q(tournament_name__icontains=query)
            | Q(tournament_code__icontains=query),
        )
    return render(request, "core/admin_portal/deleted_backups.html", {"backups": backups, "query": query})


@_superuser_required
@sensitive_post_parameters("password1", "password2")
@require_http_methods(["GET", "POST"])
def admin_portal_account_add(request):
    form = AccountAddForm(request.POST if request.method == "POST" else None)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            target = form.save(commit=False)
            target.is_superuser = target.is_staff = False
            target.is_active = True
            target.save()
            UserAccountState.objects.create(user=target, must_change_password=True)
        messages.success(request, "アカウントを追加しました。初回ログイン時にパスワードの変更が必要です。")
        return redirect("admin_portal_account_detail", user_id=target.pk)
    return render(request, "core/admin_portal/form.html", {"form": form, "heading": "アカウントを追加"})


@_superuser_required
@require_GET
def admin_portal_account_detail(request, user_id):
    target = _target(request, user_id)
    return render(request, "core/admin_portal/detail.html", {
        "target": target, "status_label": ACCOUNT_STATUSES[account_status(target)],
        "can_edit": target.pk != request.user.pk and not target.is_superuser,
        "must_change_password": UserAccountState.objects.filter(user=target, must_change_password=True).exists(),
        "tournaments": Tournament.objects.filter(owner=target).order_by("start_date", "pk"),
    })


@_superuser_required
@sensitive_post_parameters("new_password1", "new_password2")
@require_http_methods(["GET", "POST"])
def admin_portal_account_password(request, user_id):
    with transaction.atomic():
        target = _editable_target(request, user_id, lock=request.method == "POST")
        form = AccountPasswordForm(target, request.POST if request.method == "POST" else None)
        if request.method == "POST" and form.is_valid():
            form.save()
            UserAccountState.objects.update_or_create(user=target, defaults={"must_change_password": True})
            messages.success(request, "パスワードを再設定しました。次回ログイン時にパスワードの変更が必要です。")
            return redirect("admin_portal_account_detail", user_id=target.pk)
    return render(request, "core/admin_portal/form.html", {
        "form": form, "target": target, "heading": "パスワードの再設定",
    })


@_superuser_required
@require_http_methods(["GET", "POST"])
def admin_portal_account_deactivate(request, user_id):
    with transaction.atomic():
        target = _editable_target(request, user_id, lock=request.method == "POST")
        if request.method == "POST":
            target.is_active = False
            target.save(update_fields=["is_active"])
            Tournament.objects.filter(owner=target).update(is_public=False)
            messages.success(request, "アカウントを無効化し、所有大会をすべて非公開にしました。本部作業者も利用できません。")
            return redirect("admin_portal_account_detail", user_id=target.pk)
    return render(request, "core/admin_portal/deactivate.html", {
        "target": target, "tournaments": Tournament.objects.filter(owner=target, is_public=True).order_by("pk"),
    })


@_superuser_required
@require_POST
def admin_portal_account_activate(request, user_id):
    with transaction.atomic():
        target = _editable_target(request, user_id, lock=True)
        target.is_active = True
        target.save(update_fields=["is_active"])
    messages.success(request, "アカウントを有効化しました。大会の公開は戻していません。必要なら大会の画面で公開し直してください")
    return redirect("admin_portal_account_detail", user_id=target.pk)

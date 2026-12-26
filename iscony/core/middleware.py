"""Site-wide authentication with an explicit test opt-out."""

from django.conf import settings
from django.contrib.auth.middleware import LoginRequiredMiddleware
from django.core.exceptions import ObjectDoesNotExist
from django.http import Http404, JsonResponse
from django.shortcuts import redirect, render
from django.urls import Resolver404, resolve
from django.utils.deprecation import MiddlewareMixin

from .models import (Category, Court, Group, LeagueEntry, OperationSnapshot, RoundRobinMatch,
                     Schedule, ScheduleReplacementHistory, Stage, Tournament, TournamentBackup, TournamentEntry, UserAccountState)
from .selectors.tournament_leg_numbers import leg_number_display_request
from .services.day_change_session import active_session


class IsconyLoginRequiredMiddleware(LoginRequiredMiddleware):
    def __call__(self, request):
        if self.async_mode:
            return self._leg_number_acall(request)
        with leg_number_display_request():
            return super().__call__(request)

    async def _leg_number_acall(self, request):
        with leg_number_display_request():
            return await super().__acall__(request)

    def process_view(self, request, view_func, view_args, view_kwargs):
        if getattr(request, "hq_worker", None):
            return None
        if not settings.ISCONY_LOGIN_REQUIRED:
            return None
        return super().process_view(request, view_func, view_args, view_kwargs)


# url_name -> (model, URL kwarg, lookup field, tournament relation).
TOURNAMENT_URL_LOOKUPS = {
    'tournament_backup_revive': (TournamentBackup, 'backup_id', 'pk', 'tournament'),
    'category_detail': (Category, 'category_id', 'pk', 'tournament'),
    'category_print': (Category, 'category_id', 'pk', 'tournament'),
    'category_print_settings_api': (Category, 'category_id', 'pk', 'tournament'),
    'league_stage_print': (Category, 'category_id', 'pk', 'tournament'),
    'tournament_stage_print': (Category, 'category_id', 'pk', 'tournament'),
    'category_stage_overview': (Category, 'category_id', 'pk', 'tournament'),
    'restore_tournament_snapshot_category': (OperationSnapshot, 'snapshot_id', 'pk', 'tournament'),
    'restore_tournament_snapshot': (OperationSnapshot, 'snapshot_id', 'pk', 'tournament'),
    'restore_tournament_snapshot_category_block': (OperationSnapshot, 'snapshot_id', 'pk', 'tournament'),
    'add_extra_round_robin_match': (Group, 'group_id', 'pk', 'category__tournament'),
    'edit_extra_round_robin_match': (RoundRobinMatch, 'match_id', 'pk', 'group__category__tournament'),
    'input_match_score': (RoundRobinMatch, 'match_id', 'pk', 'group__category__tournament'),
    'edit_group_ranking': (Group, 'group_id', 'pk', 'category__tournament'),
    'league_entry_action': (LeagueEntry, 'pair_id', 'pk', 'group__category__tournament'),
    'retire_pair': (LeagueEntry, 'pair_id', 'pk', 'group__category__tournament'),
    'cancel_retire_pair': (LeagueEntry, 'pair_id', 'pk', 'group__category__tournament'),
    'undo_extra_match_replacement': (ScheduleReplacementHistory, 'history_id', 'pk', 'schedule__schedule_block__tournament'),
    'score_sheet_pdf': (Schedule, 'schedule_id', 'pk', 'schedule_block__tournament'),
    'court_score_sheets_pdf': (Court, 'court_id', 'pk', 'tournament'),
    'apply_stage_results': (Stage, 'stage_id', 'pk', 'category__tournament'),
    'pair_maintenance': (Category, 'category_id', 'pk', 'tournament'),
    'stage_pair_maintenance': (Category, 'category_id', 'pk', 'tournament'),
    'remove_league_entry_slot': (Group, 'group_id', 'pk', 'category__tournament'),
    'unassign_league_entry_participant': (LeagueEntry, 'entry_id', 'pk', 'group__category__tournament'),
    'unassign_league_entry_participant_api': (LeagueEntry, 'entry_id', 'pk', 'group__category__tournament'),
    'move_league_entry_participant_api': (LeagueEntry, 'entry_id', 'pk', 'group__category__tournament'),
    'assign_league_entry_participant': (LeagueEntry, 'entry_id', 'pk', 'group__category__tournament'),
    'assign_league_entry_advancement_piece_api': (LeagueEntry, 'entry_id', 'pk', 'group__category__tournament'),
    'assign_league_entry_advancement_piece_from_tournament_result_api': (LeagueEntry, 'entry_id', 'pk', 'group__category__tournament'),
    'unassign_league_entry_advancement_piece_api': (LeagueEntry, 'entry_id', 'pk', 'group__category__tournament'),
    'move_league_entry_advancement_piece_api': (LeagueEntry, 'entry_id', 'pk', 'group__category__tournament'),
    'edit_league_entry_api': (LeagueEntry, 'entry_id', 'pk', 'group__category__tournament'),
    'edit_pair': (LeagueEntry, 'pair_id', 'pk', 'group__category__tournament'),
    'delete_group': (Group, 'group_id', 'pk', 'category__tournament'),
    'assign_tournament_entry_participant': (TournamentEntry, 'entry_id', 'pk', 'bracket__category__tournament'),
    'unassign_tournament_entry_participant_api': (TournamentEntry, 'entry_id', 'pk', 'bracket__category__tournament'),
    'move_tournament_entry_participant_api': (TournamentEntry, 'entry_id', 'pk', 'bracket__category__tournament'),
    'assign_tournament_entry_advancement_piece_api': (TournamentEntry, 'entry_id', 'pk', 'bracket__category__tournament'),
    'assign_tournament_entry_advancement_piece_from_tournament_result_api': (TournamentEntry, 'entry_id', 'pk', 'bracket__category__tournament'),
    'unassign_tournament_entry_advancement_piece_api': (TournamentEntry, 'entry_id', 'pk', 'bracket__category__tournament'),
    'move_tournament_entry_advancement_piece_api': (TournamentEntry, 'entry_id', 'pk', 'bracket__category__tournament'),
    'update_schedule_status': (Schedule, 'schedule_id', 'pk', 'schedule_block__tournament'),
}

PUBLIC_URLS = frozenset({
    "public_tournament_detail",
    "public_category_results_id_token",
    "public_category_results_token",
    "public_schedule_view_token",
})

TOURNAMENT_UNRELATED_URLS = frozenset({
    "admin_portal_tournaments", "admin_portal_tournament_owner", "admin_portal_deleted_backups",
    "account_delete", "account_delete_backup_zip",
    "admin_portal", "admin_portal_account_add", "admin_portal_account_detail",
    "admin_portal_account_password", "admin_portal_account_deactivate", "admin_portal_account_activate",
    "login", "logout", "tournament_list", "tournament_create", "tournament_backup_import",
    "password_change", "password_change_done", "hq_worker_entry", "hq_worker_logout",
})
DAY_CHANGE_ALLOWED_URLS = frozenset({
    "day_addition_edit", "day_addition_change_confirm",
    "day_change_session_finish", "day_change_session_rollback",
    "assign_schedule_slot_api", "unassign_schedule_range_api", "move_schedule_range_api",
    "move_schedule_range_to_block_api", "auto_assign_tournament_range_api",
    "schedule_block_tournament_bracket_assign", "schedule_block_detail",
    "day_schedule_move_api", "undo_schedule_move_api", "set_schedule_referee_api",
})
DAY_CHANGE_BLOCKED_MESSAGE = "本部が当日の変更中のため、いまは入力できません。"


def resolve_request_tournament(url_name, kwargs):
    if url_name in TOURNAMENT_UNRELATED_URLS:
        return None
    code = kwargs.get("code", kwargs.get("tournament_code"))
    if code is not None:
        return Tournament.objects.filter(code=code).first()
    rule = TOURNAMENT_URL_LOOKUPS.get(url_name)
    if rule is None:
        return None
    model, key, lookup, relation = rule
    if key not in kwargs:
        return None
    try:
        queryset = model.objects.all()
        if relation:
            queryset = queryset.select_related(relation)
        obj = queryset.get(**{lookup: kwargs[key]})
        for part in relation.split("__") if relation else ():
            obj = getattr(obj, part)
        return obj
    except ObjectDoesNotExist:
        return None


class DayChangeSessionMiddleware(MiddlewareMixin):
    def process_view(self, request, view_func, view_args, view_kwargs):
        if request.method in {"GET", "HEAD", "OPTIONS"}:
            return None
        if request.path_info.lstrip("/").startswith("isconyadm/"):
            return None
        try:
            match = resolve(request.path_info)
        except Resolver404:
            return None
        if match.url_name in TOURNAMENT_UNRELATED_URLS or match.url_name in DAY_CHANGE_ALLOWED_URLS:
            return None
        tournament = resolve_request_tournament(match.url_name, match.kwargs)
        if tournament is None or active_session(tournament) is None:
            return None
        if ((match.url_name or "").endswith("_api")
                or "application/json" in request.headers.get("Accept", "")
                or request.headers.get("X-Requested-With") == "XMLHttpRequest"):
            return JsonResponse({"success": False, "error": DAY_CHANGE_BLOCKED_MESSAGE}, status=423)
        return render(request, "core/day_change_blocked.html",
                      {"tournament": tournament, "error": DAY_CHANGE_BLOCKED_MESSAGE}, status=423)


PASSWORD_CHANGE_ALLOWED_URLS = frozenset({"password_change", "password_change_done", "logout"})


class InitialPasswordChangeMiddleware(MiddlewareMixin):
    def process_request(self, request):
        # process_request also covers admin URLs and unresolved paths.
        if not request.user.is_authenticated:
            return None
        static_url = settings.STATIC_URL
        if static_url and request.path_info.startswith("/" + static_url.lstrip("/")):
            return None
        if not UserAccountState.objects.filter(user=request.user, must_change_password=True).exists():
            return None
        try:
            match = resolve(request.path_info)
        except Resolver404:
            match = None
        if match and (
            (not match.namespace and match.url_name in PASSWORD_CHANGE_ALLOWED_URLS)
            or match.view_name == "admin:logout"
        ):
            return None
        return redirect("password_change")


class HqWorkerMiddleware(MiddlewareMixin):
    def process_request(self, request):
        from .hq_worker_access import WORKER_SESSION_KEY, VERSION_SESSION_KEY, clear_worker_session
        from .models import HqWorker
        request.hq_worker = None
        if request.user.is_authenticated:
            return None
        worker_id = request.session.get(WORKER_SESSION_KEY)
        if worker_id is None:
            return None
        # Reject malformed session values as well as deleted/stopped credentials.
        if not isinstance(worker_id, int):
            clear_worker_session(request)
            return None
        worker = HqWorker.objects.select_related("tournament__owner").filter(pk=worker_id, is_active=True).first()
        if (worker is None or worker.session_version != request.session.get(VERSION_SESSION_KEY)
                or (worker.tournament.owner_id is not None and not worker.tournament.owner.is_active)):
            clear_worker_session(request)
        else:
            request.hq_worker = worker


class TournamentAccessMiddleware(MiddlewareMixin):
    def process_view(self, request, view_func, view_args, view_kwargs):
        worker = getattr(request, "hq_worker", None)
        if worker:
            from .hq_worker_access import MENU_URLS, OWNER_ONLY_URLS, worker_can_use
            name = request.resolver_match.url_name or ""
            if name in PUBLIC_URLS or name in {"hq_worker_entry", "hq_worker_logout"}:
                return None
            known = name in OWNER_ONLY_URLS or any(name in urls for urls in MENU_URLS.values())
            tournament = resolve_request_tournament(name, view_kwargs)
            if (request.resolver_match.namespace or not known or tournament is None
                    or tournament.pk != worker.tournament_id):
                raise Http404
            if not worker_can_use(worker, name, request.method):
                message = "この操作は許可されていません。本部の責任者に確認してください。"
                if (name.endswith("_api")
                        or "application/json" in request.headers.get("Accept", "")
                        or request.headers.get("X-Requested-With") == "XMLHttpRequest"):
                    return JsonResponse({"success": False, "error": message}, status=403)
                return render(request, "core/hq_worker_forbidden.html",
                              {"tournament": tournament, "error": message}, status=403)
            return None
        if not settings.ISCONY_TOURNAMENT_ACCESS_CHECK:
            return None
        if request.user.is_superuser:
            return None
        match = request.resolver_match
        name = match.url_name or ""
        if (request.path_info.startswith("/isconyadm/")
                or name in PUBLIC_URLS
                or name in TOURNAMENT_UNRELATED_URLS):
            return None
        if not request.user.is_authenticated:
            raise Http404
        if name == "tournament_backup_revive":
            if not TournamentBackup.objects.filter(
                pk=view_kwargs.get("backup_id"), owner=request.user,
            ).exists():
                raise Http404
            return None
        tournament = resolve_request_tournament(name, view_kwargs)
        if tournament is None or tournament.owner_id != request.user.pk:
            raise Http404
        return None

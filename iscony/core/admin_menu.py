"""所有者用の大会管理ツリー。URLの追加時は表示／非表示を明示して判断する。"""
from django.urls import reverse

from .models import Category, Stage, ScheduleBlock, Tournament
from .middleware import PUBLIC_URLS, TOURNAMENT_UNRELATED_URLS, resolve_request_tournament

# url_name -> current item. stage/category/block are resolved within the tournament.
MENU_TARGETS = {
    "tournament_access_stats": "access_stats",
    "maintenance_menu": "home",
    "day_player_change_category_select": "players",
    "day_player_change_list": "players",
    "edit_day_player_change": "players",
    "day_addition_category_select": "addition",
    "day_addition_stage_select": "addition",
    "day_addition_edit": "addition",
    "day_addition_change_confirm": "addition",
    "day_addition_discarded_all": "addition",
    "day_addition_record": "addition",
    "day_addition_done": "addition",
    "day_change_session_detail": "session",
    "category_stage_overview": "overview",
    "category_detail": "overview",
    "participant_list": "participants",
    "add_participant": "participants",
    "edit_participant": "participants",
    "league_entry_action": "participants",
    "retire_pair": "participants",
    "cancel_retire_pair": "participants",
    "category_management": "categories",
    "participant_category_select": "categories",
    "add_category": "categories",
    "edit_category": "categories",
    "delete_category": "categories",
    "category_order_maintenance": "categories",
    "order_maintenance": "categories",
    "category_stage_management": "stage",
    "add_stage": "stage",
    "edit_stage": "stage",
    "delete_stage": "stage",
    "clear_stage_results": "stage",
    "stage_pair_maintenance": "stage",
    "pair_maintenance": "stage",
    "apply_stage_results": "stage",
    "edit_pair": "stage",
    "edit_tournament_entry": "stage",
    "delete_group": "stage",
    "delete_tournament_bracket": "stage",
    "category_group_order_maintenance": "stage",
    "category_bracket_name_maintenance": "stage",
    "tournament_match_maintenance": "stage",
    "tournament_pair_maintenance": "stage",
    "edit_tournament_match": "stage",
    "add_extra_round_robin_match": "stage",
    "edit_extra_round_robin_match": "stage",
    "schedule_block_maintenance": "blocks",
    "schedule_block_detail": "block",
    "schedule_block_tournament_bracket_assign": "block",
    "court_order_maintenance": "courts",
    "schedule_referee_conflicts_view": "conflicts",
    "tournament_settings": "settings",
    "tournament_basic_info": "settings",
    "hq_worker_list": "workers",
    "hq_worker_edit": "workers",
    "import_participants": "csv_participants",
    "import_stage_slots": "csv_slots",
    "import_schedule": "csv_schedule",
    "advancement_source_list": "advancement",
    "bracket_list": "brackets",
    "bracket_name_maintenance": "brackets",
    "edit_tournament_bracket": "brackets",
    "tournament_bracket_detail": "brackets",
    "tournament_backup_list": "backup",
    "tournament_backup_restore": "backup",
    "tournament_snapshot_list": "snapshot",
    "clone_tournament": "clone",
    "delete_tournament": "delete",
}

# APIs, downloads, POST-only actions, result input and standalone print screens.
NO_MENU_URLS = frozenset({
    "bulk_score_sheet_select",
    "assign_league_entry_advancement_piece_api",
    "assign_league_entry_advancement_piece_from_tournament_result_api",
    "assign_league_entry_participant",
    "assign_schedule_slot_api",
    "assign_tournament_entry_advancement_piece_api",
    "assign_tournament_entry_advancement_piece_from_tournament_result_api",
    "assign_tournament_entry_participant",
    "auto_assign_tournament_range_api",
    "category_print",
    "category_print_settings_api",
    "court_score_sheets_pdf",
    "day_change_session_finish",
    "day_change_session_rollback",
    "day_change_session_start",
    "day_schedule_move_api",
    "download_csv_format",
    "edit_group_ranking",
    "edit_league_entry_api",
    "export_schedule",
    "export_stage_slots",
    "generate_tournament_matches",
    "hq_worker_action",
    "input_match_score",
    "input_tournament_match_score",
    "league_score_sheets_pdf",
    "league_stage_print",
    "move_league_entry_advancement_piece_api",
    "move_league_entry_participant_api",
    "move_schedule_range_api",
    "move_schedule_range_to_block_api",
    "move_tournament_entry_advancement_piece_api",
    "move_tournament_entry_participant_api",
    "palette_update",
    "reception_match_search",
    "remove_league_entry_slot",
    "restore_tournament_snapshot",
    "restore_tournament_snapshot_category",
    "restore_tournament_snapshot_category_block",
    "result_input_select",
    "save_hq_comment",
    "schedule_block_tournament_bracket_assign_fragment",
    "schedule_print",
    "schedule_progress_map",
    "schedule_referee_candidates_api",
    "schedule_referee_source_options_api",
    "schedule_view",
    "score_sheet_pdf",
    "set_schedule_referee_api",
    "set_stage_draw_confirmation",
    "stage_start_round_preview",
    "swap_advancement_source",
    "tournament_backup_delete",
    "tournament_backup_download",
    "tournament_backup_revive",
    "tournament_detail",
    "tournament_first_round_scheduled_score_sheets_pdf",
    "tournament_first_round_score_sheets_pdf",
    "tournament_list",
    "tournament_match_score_sheet",
    "tournament_match_score_sheet_pdf",
    "tournament_public_url_qr_pdf",
    "tournament_stage_print",
    "unassign_league_entry_advancement_piece_api",
    "unassign_league_entry_participant",
    "unassign_league_entry_participant_api",
    "unassign_schedule_range_api",
    "unassign_tournament_entry_advancement_piece_api",
    "unassign_tournament_entry_participant_api",
    "undo_extra_match_replacement",
    "undo_schedule_move_api",
    "update_schedule_status",
}) | PUBLIC_URLS | TOURNAMENT_UNRELATED_URLS


def owner_navigation(context):
    """Build at most four tree queries, independent of category/Stage/block counts.

    View objects supply the current location; the URL kwargs are a fallback for
    category/Stage forms. No menu queries run for workers or public pages.
    """
    request = context.get("request")
    match = getattr(request, "resolver_match", None)
    name = getattr(match, "url_name", None)
    user = getattr(request, "user", None)
    if (not request or not match or match.namespace or name in PUBLIC_URLS
            or name in TOURNAMENT_UNRELATED_URLS or getattr(request, "hq_worker", None)
            or user is None or not user.is_authenticated):
        return None
    tournament = context.get("tournament")
    if not isinstance(tournament, Tournament):
        tournament = resolve_request_tournament(name, match.kwargs)
    if tournament is None or not (user.is_superuser or tournament.owner_id == user.pk):
        return None
    result = {"code": tournament.code}
    if name not in MENU_TARGETS:
        return result

    categories = list(Category.objects.filter(tournament=tournament).order_by("display_order", "pk"))
    stages = list(Stage.objects.filter(category__tournament=tournament).order_by("display_order", "pk"))
    blocks = list(ScheduleBlock.objects.filter(tournament=tournament).order_by("display_order", "pk"))
    from .templatetags.core_extras import current_day_change_session
    session = current_day_change_session({"request": request, "tournament": tournament})
    category_id, stage_id = _location(context, match.kwargs)
    stage_categories = {s.pk: s.category_id for s in stages}
    if stage_id in stage_categories:
        category_id = stage_categories[stage_id]
    else:
        stage_id = None
    target = MENU_TARGETS[name]
    if target == "stage":
        active = f"stage-{stage_id}" if stage_id else f"structure-{category_id}"
    elif target in {"participants", "overview"}:
        active = f"{target}-{category_id}"
    elif target == "block":
        active = f"block-{match.kwargs.get('schedule_block_id')}"
    else:
        active = target

    def node(label, route=None, args=None, key=None, children=None, **extra):
        children = children or []
        return {"label": label, "url": reverse(route, args=args or [tournament.code]) if route else "",
                "active": key == active, "children": children,
                "open": any(c["active"] or c["open"] for c in children), **extra}

    def link(label, route, key):
        return node(label, route, key=key)

    from collections import defaultdict
    stages_by_category = defaultdict(list)
    for stage in stages:
        stages_by_category[stage.category_id].append(stage)
    category_nodes = []
    for category in categories:
        args = [tournament.code, category.pk]
        stage_nodes = []
        for stage in stages_by_category[category.pk]:
            item = node(stage.name, "category_stage_management", args, f"stage-{stage.pk}")
            item["url"] += f"#stage-{stage.pk}"
            stage_nodes.append(item)
        category_nodes.append(node(category.name, children=[
            node("横断表示", "category_stage_overview", [category.pk], f"overview-{category.pk}"),
            node("参加者名簿", "participant_list", args, f"participants-{category.pk}"),
            node("Stage構成", "category_stage_management", args, f"structure-{category.pk}", stage_nodes),
            node("まとめて印刷", "category_print", [category.pk]),
        ]))
    category_nodes.append(link("カテゴリの追加・並べ替え", "category_management", "categories"))
    section_nodes = [
        node("試合前の調整", children=[
            link("選手変更", "day_player_change_category_select", "players"),
            link("当日の追加・組み替え", "day_addition_category_select", "addition"),
            node("当日の変更中", "day_change_session_detail", key="session", changing=bool(session)),
        ]),
        node("カテゴリ", children=category_nodes),
        node("日程・コート", children=[
            node("日程区分", "schedule_block_maintenance", key="blocks", children=[
                node(f"配置:{b.name}", "schedule_block_detail", [tournament.code, b.pk], f"block-{b.pk}")
                for b in blocks]),
            link("コート管理", "court_order_maintenance", "courts"),
            link("審判重複チェック", "schedule_referee_conflicts_view", "conflicts"),
            link("採点票の印刷", "bulk_score_sheet_select", None),
        ]),
        node("大会の準備", children=[
            link("公開画面のアクセス", "tournament_access_stats", "access_stats"),
            link("大会設定", "tournament_settings", "settings"),
            link("本部作業者", "hq_worker_list", "workers"),
            node("CSV取込", children=[
                link("参加者", "import_participants", "csv_participants"),
                link("Stage枠", "import_stage_slots", "csv_slots"),
                link("試合進行", "import_schedule", "csv_schedule"),
            ], always_open=True),
            link("進出元一覧", "advancement_source_list", "advancement"),
            link("トーナメント一覧", "bracket_list", "brackets"),
        ]),
        node("保存と復元", children=[
            link("バックアップ", "tournament_backup_list", "backup"),
            link("スナップショット", "tournament_snapshot_list", "snapshot"),
        ]),
        node("危険な操作", children=[
            link("大会の複製", "clone_tournament", "clone"),
            link("大会の削除", "delete_tournament", "delete"),
        ]),
    ]
    result.update({"sections": section_nodes, "home_active": active == "home",
                   "public_token": tournament.public_token if tournament.is_public else ""})
    return result


def _location(context, kwargs):
    """Read only the current objects, never query once per tree item."""
    category_id = kwargs.get("category_id")
    stage_id = kwargs.get("stage_id")
    category = context.get("category")
    stage = context.get("stage")
    if isinstance(category, Category):
        category_id = category.pk
    if isinstance(stage, Stage):
        return stage.category_id, stage.pk
    group, bracket = context.get("group"), context.get("bracket")
    match = context.get("match")
    entry = context.get("entry") or context.get("pair")
    from .models import Group, LeagueEntry, RoundRobinMatch, TournamentBracket, TournamentEntry, TournamentMatch
    if isinstance(match, RoundRobinMatch):
        group = match.group
    elif isinstance(match, TournamentMatch):
        bracket = match.bracket
    if isinstance(entry, LeagueEntry):
        category_id, group = entry.category_id, entry.group
    elif isinstance(entry, TournamentEntry):
        bracket = entry.bracket
    if isinstance(group, Group):
        category_id, stage_id = group.category_id, group.stage_id
    if isinstance(bracket, TournamentBracket):
        category_id, stage_id = bracket.category_id, bracket.stage_id
    return category_id, stage_id

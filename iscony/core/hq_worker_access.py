"""本部作業者へ開くURLを明示する。新しいURLは分類テストで判断を求める。"""
from functools import wraps
from django.contrib.auth.decorators import login_required

WORKER_SESSION_KEY = "hq_worker_id"
VERSION_SESSION_KEY = "hq_worker_session_version"
MENU_LABELS = {
    "view": "見る", "result_input": "結果入力", "score_sheet": "採点票の印刷",
    "schedule_ops": "進行表の操作", "day_change": "当日の変更",
}
MENU_URLS = {
    "view": frozenset({
        "tournament_detail", "category_stage_overview", "schedule_view", "category_detail",
        "tournament_bracket_detail", "league_stage_print", "tournament_stage_print",
        "schedule_print", "schedule_progress_map", "category_print", "category_print_settings_api",
    }),
    "result_input": frozenset({
        "result_input_select", "reception_match_search", "input_match_score",
        "input_tournament_match_score", "edit_group_ranking", "update_schedule_status",
        "league_entry_action", "retire_pair", "cancel_retire_pair",
    }),
    "score_sheet": frozenset({
        "score_sheet_pdf", "court_score_sheets_pdf", "bulk_score_sheet_select",
        "league_score_sheets_pdf", "tournament_first_round_scheduled_score_sheets_pdf",
        "tournament_match_score_sheet", "tournament_match_score_sheet_pdf",
        "tournament_first_round_score_sheets_pdf",
    }),
    "schedule_ops": frozenset({
        "day_schedule_move_api", "undo_schedule_move_api", "set_schedule_referee_api",
        "schedule_referee_candidates_api", "schedule_referee_source_options_api",
        "schedule_referee_conflicts_view", "schedule_block_detail", "assign_schedule_slot_api",
        "unassign_schedule_range_api", "move_schedule_range_api", "move_schedule_range_to_block_api",
        "auto_assign_tournament_range_api", "schedule_block_tournament_bracket_assign",
        "schedule_block_tournament_bracket_assign_fragment",
    }),
    "day_change": frozenset({
        "day_player_change_category_select", "day_player_change_list", "edit_day_player_change",
        "day_addition_category_select", "day_addition_stage_select", "day_addition_edit",
        "day_addition_change_confirm", "day_addition_discarded_all", "day_addition_record", "day_addition_done",
    }),
}

# Explicit, not the complement of MENU_URLS: newly added routes must fail tests.
OWNER_ONLY_URLS = frozenset({
    "tournament_access_stats",
    "tournament_basic_info", "tournament_list", "day_change_session_detail", "day_change_session_start",
    "day_change_session_finish", "day_change_session_rollback", "palette_update", "save_hq_comment",
    "stage_start_round_preview", "delete_tournament", "tournament_backup_revive", "tournament_settings",
    "clone_tournament", "category_stage_management", "add_stage", "set_stage_draw_confirmation",
    "edit_stage", "delete_stage", "clear_stage_results", "tournament_backup_list",
    "tournament_backup_restore", "tournament_backup_download", "tournament_backup_delete",
    "tournament_snapshot_list", "restore_tournament_snapshot_category", "restore_tournament_snapshot",
    "restore_tournament_snapshot_category_block", "download_csv_format", "import_stage_slots",
    "export_stage_slots", "export_schedule", "import_schedule", "add_extra_round_robin_match",
    "edit_extra_round_robin_match",
    "undo_extra_match_replacement", "tournament_public_url_qr_pdf", "maintenance_menu",
    "category_management", "participant_category_select", "participant_list", "add_participant",
    "edit_participant", "advancement_source_list", "swap_advancement_source", "apply_stage_results",
    "pair_maintenance", "stage_pair_maintenance", "remove_league_entry_slot",
    "unassign_league_entry_participant", "unassign_league_entry_participant_api",
    "move_league_entry_participant_api", "assign_league_entry_participant",
    "assign_league_entry_advancement_piece_api", "assign_league_entry_advancement_piece_from_tournament_result_api",
    "unassign_league_entry_advancement_piece_api", "move_league_entry_advancement_piece_api", "edit_league_entry_api",
    "edit_pair", "edit_tournament_entry", "order_maintenance", "delete_group", "delete_tournament_bracket",
    "category_group_order_maintenance", "bracket_name_maintenance", "category_bracket_name_maintenance",
    "category_order_maintenance", "court_order_maintenance", "schedule_block_maintenance",
    "tournament_match_maintenance", "tournament_pair_maintenance", "edit_tournament_match",
    "assign_tournament_entry_participant", "unassign_tournament_entry_participant_api",
    "move_tournament_entry_participant_api", "assign_tournament_entry_advancement_piece_api",
    "assign_tournament_entry_advancement_piece_from_tournament_result_api",
    "unassign_tournament_entry_advancement_piece_api", "move_tournament_entry_advancement_piece_api",
    "generate_tournament_matches", "import_participants", "bracket_list", "edit_tournament_bracket",
    "add_category", "edit_category", "delete_category", "hq_worker_list", "hq_worker_edit", "hq_worker_action",
})


def worker_menus(worker):
    stored = worker.menus if isinstance(worker.menus, list) else []
    return {"view"} | {key for key in stored if isinstance(key, str) and key in MENU_URLS}


def allowed_urls(worker):
    return frozenset().union(*(MENU_URLS[key] for key in worker_menus(worker)))


def worker_can_use(worker, url_name, method="GET"):
    """URL・メソッドの許可判定。大会の一致は呼び出し側で確かめる。"""
    return (url_name in allowed_urls(worker)
            and (url_name not in MENU_URLS["view"] or method.upper() in {"GET", "HEAD"}
                 or (url_name == "category_print_settings_api" and method.upper() == "POST")))


def clear_worker_session(request):
    request.session.pop(WORKER_SESSION_KEY, None)
    request.session.pop(VERSION_SESSION_KEY, None)


def account_or_worker_required(view):
    """個別のlogin_requiredも作業者に対応。許可範囲はミドルウェアで確認する。"""
    account_view = login_required(view)
    @wraps(view)
    def wrapped(request, *args, **kwargs):
        if getattr(request, "hq_worker", None):
            return view(request, *args, **kwargs)
        return account_view(request, *args, **kwargs)
    return wrapped

from django.contrib.auth.views import LogoutView, PasswordChangeDoneView
from django.urls import path

from .views import access_stats, admin_portal, hq_worker
from .views.account_delete import account_delete, account_delete_backup_zip
from .views.account import AccountLoginView, InitialPasswordChangeView
from .helpers.cache import public_view_cache
from .views import (
    advancement,
    backup,
    csv,
    dashboard,
    day_addition,
    day_change_session,
    league,
    hq_comment,
    progress_map,
    pdf,
    snapshot,
    stage,
    tournament,
)


urlpatterns = [
    path("tournament/<str:code>/maintenance/access-stats/", access_stats.tournament_access_stats,
         name="tournament_access_stats"),
    path("category/<int:category_id>/print/", stage.category_print, name="category_print"),
    path("category/<int:category_id>/print/settings/", stage.category_print_settings_api, name="category_print_settings_api"),
    path("tournaments/new/", dashboard.tournament_create, name="tournament_create"),
    path("portal/", admin_portal.admin_portal, name="admin_portal"),
    path("portal/tournaments/", admin_portal.admin_portal_tournaments, name="admin_portal_tournaments"),
    path("portal/tournaments/<int:tournament_id>/owner/", admin_portal.admin_portal_tournament_owner, name="admin_portal_tournament_owner"),
    path("portal/backups/deleted/", admin_portal.admin_portal_deleted_backups, name="admin_portal_deleted_backups"),
    path("portal/accounts/new/", admin_portal.admin_portal_account_add, name="admin_portal_account_add"),
    path("portal/accounts/<int:user_id>/", admin_portal.admin_portal_account_detail, name="admin_portal_account_detail"),
    path("portal/accounts/<int:user_id>/password/", admin_portal.admin_portal_account_password, name="admin_portal_account_password"),
    path("portal/accounts/<int:user_id>/deactivate/", admin_portal.admin_portal_account_deactivate, name="admin_portal_account_deactivate"),
    path("portal/accounts/<int:user_id>/activate/", admin_portal.admin_portal_account_activate, name="admin_portal_account_activate"),
    path("accounts/<int:user_id>/delete/", account_delete, name="account_delete"),
    path("accounts/<int:user_id>/delete/backup.zip", account_delete_backup_zip, name="account_delete_backup_zip"),
    path("hq/logout/", hq_worker.logout, name="hq_worker_logout"),
    path("hq/<str:token>/", hq_worker.entry, name="hq_worker_entry"),
    path("tournament/<str:code>/hq-workers/", hq_worker.worker_list, name="hq_worker_list"),
    path("tournament/<str:code>/hq-workers/<int:worker_id>/", hq_worker.edit, name="hq_worker_edit"),
    path("tournament/<str:code>/hq-workers/<int:worker_id>/<str:action>/", hq_worker.action, name="hq_worker_action"),
    path("password/change/", InitialPasswordChangeView.as_view(), name="password_change"),
    path("password/change/done/", PasswordChangeDoneView.as_view(
        template_name="registration/password_change_done.html"), name="password_change_done"),
    path("tournament/<str:code>/day-change-session/", day_change_session.detail, name="day_change_session_detail"),
    path("tournament/<str:code>/day-change-session/start/", day_change_session.start, name="day_change_session_start"),
    path("tournament/<str:code>/day-change-session/finish/", day_change_session.finish, name="day_change_session_finish"),
    path("tournament/<str:code>/day-change-session/rollback/", day_change_session.rollback, name="day_change_session_rollback"),

    path("tournament/<str:tournament_code>/schedule/map/", progress_map.schedule_progress_map, name="schedule_progress_map"),
    path("tournament/<str:code>/colors/", progress_map.palette_update, name="palette_update"),
    path("tournament/<str:code>/day-addition/", day_addition.category_select, name="day_addition_category_select"),
    path("tournament/<str:code>/day-addition/<int:category_id>/", day_addition.stage_select, name="day_addition_stage_select"),
    path("tournament/<str:code>/day-addition/<int:category_id>/<int:stage_id>/", day_addition.edit, name="day_addition_edit"),
    path("tournament/<str:code>/day-addition/<int:category_id>/<int:stage_id>/change/", day_addition.change_confirm, name="day_addition_change_confirm"),
    path("tournament/<str:code>/day-addition/<int:category_id>/<int:stage_id>/records/discarded/", day_addition.discarded_all, name="day_addition_discarded_all"),
    path("tournament/<str:code>/day-addition/<int:category_id>/<int:stage_id>/records/<int:record_id>/", day_addition.record, name="day_addition_record"),
    path("tournament/<str:code>/day-addition/<int:category_id>/<int:stage_id>/done/", day_addition.done, name="day_addition_done"),
    path(
        "tournament/<str:code>/category/<int:category_id>/stage-start-round-preview/",
        stage.stage_start_round_preview,
        name="stage_start_round_preview",
    ),
    path(
        "tournament/<str:code>/hq-comment/<str:target_type>/<int:target_id>/",
        hq_comment.save_hq_comment,
        name="save_hq_comment",
    ),
    path("login/", AccountLoginView.as_view(), name="login"),
    path("logout/", LogoutView.as_view(), name="logout"),
    path("tournament/<str:code>/delete/", dashboard.delete_tournament_confirm, name="delete_tournament"),
    path("backups/<int:backup_id>/revive/", backup.tournament_backup_revive, name="tournament_backup_revive"),
    path("backups/import/", backup.tournament_backup_import, name="tournament_backup_import"),

    # =====================================================
    # 大会一覧
    # =====================================================
    path(
        '',
        dashboard.tournament_list,
        name='tournament_list'
    ),

    # =====================================================
    # 大会詳細
    # =====================================================
    path(
        'tournament/<str:code>/',
        dashboard.tournament_detail,
        name='tournament_detail'
    ),

    path(
        "tournament/<str:code>/basic-info/",
        dashboard.tournament_basic_info,
        name="tournament_basic_info",
    ),

    path(
        "tournament/<str:code>/settings/",
        dashboard.tournament_settings,
        name="tournament_settings",
    ),

    path(
        "tournament/<str:code>/result-input/select/",
        dashboard.result_input_select,
        name="result_input_select",
    ),

    path(
        "tournament/<str:code>/clone/",
        dashboard.clone_tournament_view,
        name="clone_tournament",
    ),

    # =====================================================
    # カテゴリ詳細
    # =====================================================
    path(
        'category/<int:category_id>/',
        league.category_detail,
        name='category_detail'
    ),

    path(
        "category/<int:category_id>/stages/<int:stage_id>/print/",
        stage.league_stage_print,
        name="league_stage_print",
    ),

    path(
        "category/<int:category_id>/stages/<int:stage_id>/print-tournament/",
        stage.tournament_stage_print,
        name="tournament_stage_print",
    ),

    path(
        "category/<int:category_id>/stages/",
        stage.category_stage_overview,
        name="category_stage_overview",
    ),

    path(
        "tournament/<str:code>/category/<int:category_id>/stage-management/",
        stage.category_stage_management,
        name="category_stage_management",
    ),

    path(
        "tournament/<str:code>/category/<int:category_id>/stage-management/add/",
        stage.add_stage,
        name="add_stage",
    ),

    path("tournament/<str:code>/category/<int:category_id>/stage/<int:stage_id>/draw-confirmation/", stage.set_stage_draw_confirmation, name="set_stage_draw_confirmation"),

    path(
        "tournament/<str:code>/category/<int:category_id>/stage/<int:stage_id>/edit/",
        stage.edit_stage,
        name="edit_stage",
    ),

    path(
        (
            "tournament/<str:code>/category/<int:category_id>/"
            "stage/<int:stage_id>/delete/"
        ),
        stage.delete_stage_confirm,
        name="delete_stage",
    ),

    path(
        "tournament/<str:code>/category/<int:category_id>/stage/<int:stage_id>/clear-results/",
        stage.clear_stage_results_confirm,
        name="clear_stage_results",
    ),



    path(
        "public/<str:public_token>/",
        public_view_cache(dashboard.public_tournament_detail),
        name="public_tournament_detail",
    ),

    path(
        "public/<str:public_token>/category/<int:category_id>/",
        public_view_cache(stage.public_category_results_by_token),
        name="public_category_results_id_token",
    ),

    path(
        "public/<str:public_token>/category/<str:category_public_token>/",
        public_view_cache(stage.public_category_results_by_public_tokens),
        name="public_category_results_token",
    ),


    path(
        "tournament/<str:code>/backups/",
        backup.tournament_backup_list,
        name="tournament_backup_list",
    ),

    path(
        "tournament/<str:code>/backups/<int:backup_id>/restore/",
        backup.tournament_backup_restore,
        name="tournament_backup_restore",
    ),

    path(
        "tournament/<str:code>/backups/<int:backup_id>/download/",
        backup.tournament_backup_download,
        name="tournament_backup_download",
    ),

    path(
        "tournament/<str:code>/backups/<int:backup_id>/delete/",
        backup.tournament_backup_delete,
        name="tournament_backup_delete",
    ),

    path(
        "tournament/<str:code>/snapshots/",
        snapshot.tournament_snapshot_list,
        name="tournament_snapshot_list",
    ),


    path(
        "snapshot/<int:snapshot_id>/restore/category/",
        snapshot.restore_tournament_snapshot_category_view,
        name="restore_tournament_snapshot_category",
    ),

    path(
        "snapshot/<int:snapshot_id>/restore/tournament/",
        snapshot.restore_tournament_snapshot_view,
        name="restore_tournament_snapshot",
    ),

    path(
        "snapshot/<int:snapshot_id>/restore/category-block/",
        snapshot.restore_tournament_snapshot_category_block_view,
        name="restore_tournament_snapshot_category_block",
    ),



    # =====================================================
    # CSVインポート
    # =====================================================

    # CSVフォーマット
    path(
        'tournament/<str:tournament_code>/import/format/<str:format_type>/',
        csv.download_csv_format,
        name='download_csv_format'
    ),

    # ステージ枠
    path(
        'tournament/<str:tournament_code>/import/stage-slots/',
        csv.import_stage_slots,
        name='import_stage_slots'
    ),

    path(
        'tournament/<str:tournament_code>/export/stage-slots/',
        csv.export_stage_slots,
        name='export_stage_slots'
    ),

    path(
        'tournament/<str:tournament_code>/export-schedule/',
        csv.export_schedule,
        name='export_schedule'
    ),

    # コート割
    path(
        'tournament/<str:tournament_code>/import/schedule/',
        csv.import_schedule,
        name='import_schedule'
    ),

    # =====================================================
    # リーグ組み合わせ
    # =====================================================

    path(
        'group/<int:group_id>/extra-match/',
        league.add_extra_round_robin_match,
        name='add_extra_round_robin_match'
    ),

    path(
        'round-robin-match/<int:match_id>/extra/edit/',
        league.edit_extra_round_robin_match,
        name='edit_extra_round_robin_match',
    ),
    
    path(
        "tournament/<str:tournament_code>/schedule/print/",
        dashboard.schedule_print,
        name="schedule_print",
    ),
    path(
        "tournament/<str:tournament_code>/schedule/",
        dashboard.schedule_view,
        name="schedule_view",
    ),


    path(
        "public/<str:public_token>/schedule/",
        public_view_cache(dashboard.public_schedule_view_by_token),
        name="public_schedule_view_token",
    ),

    path(
        "match/<int:match_id>/score/",
        league.input_match_score,
        name="input_match_score",
    ),
    
    path(
        "group/<int:group_id>/ranking/edit/",
        league.edit_group_ranking,
        name="edit_group_ranking",
    ),

    path(
        "pair/<int:pair_id>/action/",
        league.league_entry_action,
        name="league_entry_action",
    ),

    path(
        "pair/<int:pair_id>/retire/",
        league.retire_pair,
        name="retire_pair",
    ),

    path(
        "pair/<int:pair_id>/retire/cancel/",
        league.cancel_retire_pair,
        name="cancel_retire_pair",
    ),

    path(
        "schedule-replacement/<int:history_id>/undo/",
        league.undo_extra_match_replacement,
        name="undo_extra_match_replacement",
    ),

    path(
        "schedule/<int:schedule_id>/score-sheet/",
        pdf.score_sheet_pdf,
        name="score_sheet_pdf",
    ),

    path(
        "court/<int:court_id>/score-sheets/",
        pdf.court_score_sheets_pdf,
        name="court_score_sheets_pdf",
    ),

    path(
        "tournament/<str:code>/score-sheets/",
        pdf.bulk_score_sheet_select,
        name="bulk_score_sheet_select",
    ),

    path(
        "tournament/<str:code>/public-url-qr/",
        pdf.public_tournament_qr_pdf,
        name="tournament_public_url_qr_pdf",
    ),

    path(
        "tournament/<str:code>/score-sheets/league/",
        pdf.league_score_sheets_pdf,
        name="league_score_sheets_pdf",
    ),

    path(
        "tournament/<str:code>/score-sheets/tournament-first-round/",
        pdf.tournament_first_round_scheduled_score_sheets_pdf,
        name="tournament_first_round_scheduled_score_sheets_pdf",
    ),

    path(
        "tournament/<str:code>/maintenance/",
        dashboard.maintenance_menu,
        name="maintenance_menu",
    ),

    path(
        "tournament/<str:code>/categories/",
        dashboard.category_management,
        name="category_management",
    ),

    path(
        "tournament/<str:code>/participants/",
        dashboard.participant_category_select,
        name="participant_category_select",
    ),

    path(
        "tournament/<str:code>/day-player-changes/",
        dashboard.day_player_change_category_select,
        name="day_player_change_category_select",
    ),

    path(
        "tournament/<str:code>/category/<int:category_id>/participants/",
        dashboard.participant_list,
        name="participant_list",
    ),

    path(
        (
            "tournament/<str:code>/category/<int:category_id>/"
            "day-player-changes/"
        ),
        dashboard.day_player_change_list,
        name="day_player_change_list",
    ),

    path(
        (
            "tournament/<str:code>/category/<int:category_id>/"
            "day-player-changes/<int:participant_id>/edit/"
        ),
        dashboard.edit_day_player_change,
        name="edit_day_player_change",
    ),

    path(
        "tournament/<str:code>/category/<int:category_id>/participants/add/",
        dashboard.add_participant,
        name="add_participant",
    ),

    path(
        (
            "tournament/<str:code>/category/<int:category_id>/"
            "participants/<int:participant_id>/edit/"
        ),
        dashboard.edit_participant,
        name="edit_participant",
    ),

    path(
        "tournament/<str:code>/reception/search/",
        dashboard.reception_match_search,
        name="reception_match_search",
    ),

    path(
        "tournament/<str:code>/advancement-sources/",
        advancement.advancement_source_list,
        name="advancement_source_list",
    ),

    path(
        "tournament/<str:code>/advancement-sources/swap/",
        advancement.swap_advancement_source,
        name="swap_advancement_source",
    ),

    path(
        "stage/<int:stage_id>/apply-results/",
        advancement.apply_stage_results,
        name="apply_stage_results",
    ),

    path(
        "category/<int:category_id>/pairs/maintenance/",
        league.pair_maintenance,
        name="pair_maintenance",
    ),

    path(
        "category/<int:category_id>/stage/<int:stage_id>/pairs/maintenance/",
        league.pair_maintenance,
        name="stage_pair_maintenance",
    ),

    path(
        "group/<int:group_id>/remove-slot/",
        league.remove_league_entry_slot_view,
        name="remove_league_entry_slot",
    ),

    path(
        "pair/<int:entry_id>/unassign/",
        league.unassign_league_entry_participant_view,
        name="unassign_league_entry_participant",
    ),

    path(
        "pair/<int:entry_id>/unassign-api/",
        league.unassign_league_entry_participant_api,
        name="unassign_league_entry_participant_api",
    ),

    path(
        "pair/<int:entry_id>/move/",
        league.move_league_entry_participant_api,
        name="move_league_entry_participant_api",
    ),

    path(
        "pair/<int:entry_id>/assign/",
        league.assign_league_entry_participant_api,
        name="assign_league_entry_participant",
    ),

    path(
        "pair/<int:entry_id>/assign-advancement-piece/",
        league.assign_league_entry_advancement_piece_api,
        name="assign_league_entry_advancement_piece_api",
    ),

    path(
        (
            "pair/<int:entry_id>/"
            "assign-advancement-piece-from-tournament-result/"
        ),
        league.assign_league_entry_advancement_piece_from_tournament_result_api,
        name=(
            "assign_league_entry_advancement_piece_"
            "from_tournament_result_api"
        ),
    ),

    path(
        "pair/<int:entry_id>/unassign-advancement-piece/",
        league.unassign_league_entry_advancement_piece_api,
        name="unassign_league_entry_advancement_piece_api",
    ),

    path(
        "pair/<int:entry_id>/move-advancement-piece/",
        league.move_league_entry_advancement_piece_api,
        name="move_league_entry_advancement_piece_api",
    ),

    path(
        "pair/<int:entry_id>/edit-api/",
        league.edit_league_entry_api,
        name="edit_league_entry_api",
    ),


    path(
        "pair/<int:pair_id>/edit/",
        league.edit_pair,
        name="edit_pair",
    ),

    path(
        "tournament/<str:code>/entry/<int:entry_id>/edit/",
        tournament.edit_tournament_entry,
        name="edit_tournament_entry",
    ),



    path(
        "tournament/<str:code>/maintenance/order/",
        dashboard.order_maintenance,
        name="order_maintenance",
    ),
    path(
        "group/<int:group_id>/delete/",
        dashboard.delete_group_confirm,
        name="delete_group",
    ),
    path(
        "tournament/<str:code>/bracket/<int:bracket_id>/delete/",
        dashboard.delete_tournament_bracket_confirm,
        name="delete_tournament_bracket",
    ),

    path(
        "tournament/<str:code>/category/<int:category_id>/maintenance/order/",
        dashboard.order_maintenance,
        name="category_group_order_maintenance",
    ),

    path(
        "tournament/<str:code>/maintenance/bracket-name/",
        dashboard.bracket_name_maintenance,
        name="bracket_name_maintenance",
    ),

    path(
        "tournament/<str:code>/category/<int:category_id>/maintenance/bracket-name/",
        dashboard.bracket_name_maintenance,
        name="category_bracket_name_maintenance",
    ),


    path(
        "tournament/<str:code>/categories/order/",
        dashboard.category_order_maintenance,
        name="category_order_maintenance",
    ),

    path(
        "tournament/<str:code>/maintenance/court-order/",
        dashboard.court_order_maintenance,
        name="court_order_maintenance",
    ),

    path(
        "tournament/<str:code>/maintenance/schedule-block/",
        dashboard.schedule_block_maintenance,
        name="schedule_block_maintenance",
    ),

    path(
        "tournament/<str:code>/maintenance/schedule-block/<int:schedule_block_id>/",
        dashboard.schedule_block_detail,
        name="schedule_block_detail",
    ),

    path(
        (
            "tournament/<str:code>/maintenance/schedule-block/"
            "<int:schedule_block_id>/bracket/<int:bracket_id>/assign-range/"
        ),
        dashboard.schedule_block_tournament_bracket_assign,
        name="schedule_block_tournament_bracket_assign",
    ),

    path(
        (
            "tournament/<str:code>/schedule-block/<int:schedule_block_id>/"
            "tournament-bracket/<int:bracket_id>/fragment/"
        ),
        dashboard.schedule_block_tournament_bracket_assign_fragment,
        name="schedule_block_tournament_bracket_assign_fragment",
    ),

    path(
        (
            "tournament/<str:code>/schedule-block/<int:schedule_block_id>/"
            "tournament-bracket/<int:bracket_id>/auto-assign-range/"
        ),
        dashboard.auto_assign_tournament_range_api,
        name="auto_assign_tournament_range_api",
    ),

    path(
        (
            "tournament/<str:code>/schedule-block/<int:schedule_block_id>/"
            "court/<int:court_id>/assign/"
        ),
        dashboard.assign_schedule_slot_api,
        name="assign_schedule_slot_api",
    ),

    path(
        "tournament/<str:code>/schedule/<int:schedule_id>/referee-candidates/",
        dashboard.schedule_referee_candidates_api,
        name="schedule_referee_candidates_api",
    ),

    path(
        (
            "tournament/<str:code>/schedule/<int:schedule_id>/"
            "referee-source-options/<int:stage_id>/"
        ),
        dashboard.schedule_referee_source_options_api,
        name="schedule_referee_source_options_api",
    ),

    path(
        "tournament/<str:code>/schedule/<int:schedule_id>/referee/",
        dashboard.set_schedule_referee_api,
        name="set_schedule_referee_api",
    ),

    path(
        "tournament/<str:code>/maintenance/schedule/referee-conflicts/",
        dashboard.schedule_referee_conflicts_view,
        name="schedule_referee_conflicts_view",
    ),

    path(
        (
            "tournament/<str:code>/schedule-block/<int:schedule_block_id>/"
            "court/<int:court_id>/unassign-range/"
        ),
        dashboard.unassign_schedule_range_api,
        name="unassign_schedule_range_api",
    ),

    path(
        (
            "tournament/<str:code>/schedule-block/<int:schedule_block_id>/"
            "court/<int:court_id>/move-range/"
        ),
        dashboard.move_schedule_range_api,
        name="move_schedule_range_api",
    ),

    path(
        (
            "tournament/<str:code>/schedule-block/<int:schedule_block_id>/"
            "court/<int:court_id>/move-range-to-block/"
        ),
        dashboard.move_schedule_range_to_block_api,
        name="move_schedule_range_to_block_api",
    ),

    path(
        "tournament/<str:code>/bracket/<int:bracket_id>/",
        tournament.tournament_bracket_detail,
        name="tournament_bracket_detail",
    ),

    path(
        "tournament/<str:code>/tournament-match/<int:match_id>/score/",
        tournament.input_tournament_match_score,
        name="input_tournament_match_score",
    ),

    path(
        "tournament/<str:code>/bracket/<int:bracket_id>/maintenance/",
        tournament.tournament_match_maintenance,
        name="tournament_match_maintenance",
    ),

    path(
        "tournament/<str:code>/bracket/<int:bracket_id>/assign/",
        tournament.tournament_pair_maintenance,
        name="tournament_pair_maintenance",
    ),

    path(
        "tournament/<str:code>/tournament-match/<int:match_id>/edit/",
        tournament.edit_tournament_match,
        name="edit_tournament_match",
    ),

    path(
        "tournament-entry/<int:entry_id>/assign/",
        tournament.assign_tournament_entry_participant_api,
        name="assign_tournament_entry_participant",
    ),

    path(
        "tournament-entry/<int:entry_id>/unassign-api/",
        tournament.unassign_tournament_entry_participant_api,
        name="unassign_tournament_entry_participant_api",
    ),

    path(
        "tournament-entry/<int:entry_id>/move/",
        tournament.move_tournament_entry_participant_api,
        name="move_tournament_entry_participant_api",
    ),

    path(
        "tournament-entry/<int:entry_id>/assign-advancement-piece/",
        tournament.assign_tournament_entry_advancement_piece_api,
        name="assign_tournament_entry_advancement_piece_api",
    ),

    path(
        (
            "tournament-entry/<int:entry_id>/"
            "assign-advancement-piece-from-tournament-result/"
        ),
        tournament.assign_tournament_entry_advancement_piece_from_tournament_result_api,
        name=(
            "assign_tournament_entry_advancement_piece_"
            "from_tournament_result_api"
        ),
    ),

    path(
        "tournament-entry/<int:entry_id>/unassign-advancement-piece/",
        tournament.unassign_tournament_entry_advancement_piece_api,
        name="unassign_tournament_entry_advancement_piece_api",
    ),

    path(
        "tournament-entry/<int:entry_id>/move-advancement-piece/",
        tournament.move_tournament_entry_advancement_piece_api,
        name="move_tournament_entry_advancement_piece_api",
    ),

    path(
        "tournament/<str:code>/bracket/<int:bracket_id>/generate/",
        tournament.generate_tournament_matches,
        name="generate_tournament_matches",
    ),

    path(
        "tournament/<str:code>/tournament-match/<int:match_id>/score-sheet/",
        tournament.tournament_match_score_sheet,
        name="tournament_match_score_sheet",
    ),

    path(
        "tournament/<str:code>/tournament-match/<int:match_id>/score-sheet-pdf/",
        pdf.tournament_match_score_sheet_pdf,
        name="tournament_match_score_sheet_pdf",
    ),

    path(
        "tournament/<str:code>/bracket/<int:bracket_id>/first-round-score-sheets/",
        pdf.tournament_first_round_score_sheets_pdf,
        name="tournament_first_round_score_sheets_pdf",
    ),


    path(
        "tournament/<str:tournament_code>/import/participants/",
        csv.import_participants,
        name="import_participants",
    ),

    path(
        "tournament/<str:code>/brackets/",
        tournament.bracket_list,
        name="bracket_list",
    ),


    path(
        "tournament/<str:code>/bracket/<int:bracket_id>/edit/",
        tournament.edit_tournament_bracket,
        name="edit_tournament_bracket",
    ),

    path(
        "schedule/<int:schedule_id>/status/<str:status>/",
        dashboard.update_schedule_status,
        name="update_schedule_status",
    ),


    path(
        "tournament/<str:code>/schedule/move/",
        dashboard.day_schedule_move_api,
        name="day_schedule_move_api",
    ),
    path(
        "tournament/<str:code>/schedule/undo-move/",
        dashboard.undo_schedule_move_api,
        name="undo_schedule_move_api",
    ),


    path(
        "tournament/<str:code>/category/add/",
        dashboard.add_category,
        name="add_category",
    ),

    path(
        "tournament/<str:code>/category/<int:category_id>/edit/",
        dashboard.edit_category,
        name="edit_category",
    ),
    path(
        "tournament/<str:code>/category/<int:category_id>/delete/",
        dashboard.delete_category_confirm,
        name="delete_category",
    ),

]

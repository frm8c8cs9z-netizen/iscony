# 大会管理ツリーのURL対応表（2026-12-28）

正本は `iscony/core/admin_menu.py` の `MENU_TARGETS` / `NO_MENU_URLS`。以下は今回の実装時点の全対応。分類漏れは `core.test_admin_menu.AdminMenuTests.test_all_known_urls_are_classified_explicitly` で検出する。

## 現在位置の対応

ログインしている所有者またはsuperuserが表示対象のHTML画面をテンプレート描画するときに表示する。HTTPメソッドに関係なく、入力エラーによるPOSTの再表示でも現在位置を維持する。本部作業者は従来の上部ナビ・☰を維持する。現在項目は背景色・太字・`aria-current="page"`で表示し、そのカテゴリだけ初期展開する。Stageリンクは `category_stage_management#stage-<id>`。

| url_name | 印を付ける項目 |
|---|---|
| `maintenance_menu` | 大会管理（入口） |
| `tournament_access_stats` | 大会の準備 › 公開画面のアクセス |
| `day_player_change_category_select` | 試合前の調整 › 選手変更 |
| `day_player_change_list` | 試合前の調整 › 選手変更 |
| `edit_day_player_change` | 試合前の調整 › 選手変更 |
| `day_addition_category_select` | 試合前の調整 › 当日の追加・組み替え |
| `day_addition_stage_select` | 試合前の調整 › 当日の追加・組み替え |
| `day_addition_edit` | 試合前の調整 › 当日の追加・組み替え |
| `day_addition_change_confirm` | 試合前の調整 › 当日の追加・組み替え |
| `day_addition_discarded_all` | 試合前の調整 › 当日の追加・組み替え |
| `day_addition_record` | 試合前の調整 › 当日の追加・組み替え |
| `day_addition_done` | 試合前の調整 › 当日の追加・組み替え |
| `day_change_session_detail` | 試合前の調整 › 当日の変更中 |
| `category_stage_overview` | 対象カテゴリ › 横断表示 |
| `category_detail` | 対象カテゴリ › 横断表示 |
| `participant_list` | 対象カテゴリ › 参加者名簿 |
| `add_participant` | 対象カテゴリ › 参加者名簿 |
| `edit_participant` | 対象カテゴリ › 参加者名簿 |
| `league_entry_action` | 対象カテゴリ › 参加者名簿 |
| `retire_pair` | 対象カテゴリ › 参加者名簿 |
| `cancel_retire_pair` | 対象カテゴリ › 参加者名簿 |
| `category_management` | カテゴリの追加・並べ替え |
| `participant_category_select` | カテゴリの追加・並べ替え |
| `add_category` | カテゴリの追加・並べ替え |
| `edit_category` | カテゴリの追加・並べ替え |
| `delete_category` | カテゴリの追加・並べ替え |
| `category_order_maintenance` | カテゴリの追加・並べ替え |
| `order_maintenance` | カテゴリの追加・並べ替え |
| `category_stage_management` | 対象カテゴリ › Stage構成 › 対象Stage（特定できなければStage構成） |
| `add_stage` | 対象カテゴリ › Stage構成 › 対象Stage（特定できなければStage構成） |
| `edit_stage` | 対象カテゴリ › Stage構成 › 対象Stage（特定できなければStage構成） |
| `delete_stage` | 対象カテゴリ › Stage構成 › 対象Stage（特定できなければStage構成） |
| `clear_stage_results` | 対象カテゴリ › Stage構成 › 対象Stage（特定できなければStage構成） |
| `stage_pair_maintenance` | 対象カテゴリ › Stage構成 › 対象Stage（特定できなければStage構成） |
| `pair_maintenance` | 対象カテゴリ › Stage構成 › 対象Stage（特定できなければStage構成） |
| `apply_stage_results` | 対象カテゴリ › Stage構成 › 対象Stage（特定できなければStage構成） |
| `edit_pair` | 対象カテゴリ › Stage構成 › 対象Stage（特定できなければStage構成） |
| `edit_tournament_entry` | 対象カテゴリ › Stage構成 › 対象Stage（特定できなければStage構成） |
| `delete_group` | 対象カテゴリ › Stage構成 › 対象Stage（特定できなければStage構成） |
| `delete_tournament_bracket` | 対象カテゴリ › Stage構成 › 対象Stage（特定できなければStage構成） |
| `category_group_order_maintenance` | 対象カテゴリ › Stage構成 › 対象Stage（特定できなければStage構成） |
| `category_bracket_name_maintenance` | 対象カテゴリ › Stage構成 › 対象Stage（特定できなければStage構成） |
| `tournament_match_maintenance` | 対象カテゴリ › Stage構成 › 対象Stage（特定できなければStage構成） |
| `tournament_pair_maintenance` | 対象カテゴリ › Stage構成 › 対象Stage（特定できなければStage構成） |
| `edit_tournament_match` | 対象カテゴリ › Stage構成 › 対象Stage（特定できなければStage構成） |
| `add_extra_round_robin_match` | 対象カテゴリ › Stage構成 › 対象Stage（特定できなければStage構成） |
| `edit_extra_round_robin_match` | 対象カテゴリ › Stage構成 › 対象Stage（特定できなければStage構成） |
| `schedule_block_maintenance` | 日程・コート › 日程区分 |
| `schedule_block_detail` | 日程・コート › 日程区分 › 配置:対象区分名 |
| `schedule_block_tournament_bracket_assign` | 日程・コート › 日程区分 › 配置:対象区分名 |
| `court_order_maintenance` | 日程・コート › コート管理 |
| `schedule_referee_conflicts_view` | 日程・コート › 審判重複チェック |
| `tournament_settings` | 大会の準備 › 大会設定 |
| `tournament_basic_info` | 大会の準備 › 大会設定 |
| `hq_worker_list` | 大会の準備 › 本部作業者 |
| `hq_worker_edit` | 大会の準備 › 本部作業者 |
| `import_participants` | 大会の準備 › CSV取込 › 参加者 |
| `import_stage_slots` | 大会の準備 › CSV取込 › Stage枠 |
| `import_schedule` | 大会の準備 › CSV取込 › 試合進行 |
| `advancement_source_list` | 大会の準備 › 進出元一覧 |
| `bracket_list` | 大会の準備 › トーナメント一覧 |
| `bracket_name_maintenance` | 大会の準備 › トーナメント一覧 |
| `edit_tournament_bracket` | 大会の準備 › トーナメント一覧 |
| `tournament_bracket_detail` | 大会の準備 › トーナメント一覧 |
| `tournament_backup_list` | 保存と復元 › バックアップ |
| `tournament_backup_restore` | 保存と復元 › バックアップ |
| `tournament_snapshot_list` | 保存と復元 › スナップショット |
| `clone_tournament` | 危険な操作 › 大会の複製 |
| `delete_tournament` | 危険な操作 › 大会の削除 |

選手変更の各画面は「選手変更」に統一。大会全体のリーグ表示順は「カテゴリの追加・並べ替え」、大会全体のトーナメント名称・表の個別設定と表示は「トーナメント一覧」。カテゴリ版のリーグ名称・表示順とトーナメント名称は「Stage構成」。Stageが確定する編集・確認はそのStageを選択する。カテゴリ追加時はカテゴリ行を選択せず、共通の追加・並べ替えに印を付ける。

## ツリーを出さないURL

リダイレクトやJSON応答など、対象画面のテンプレートを描画しない応答には表示しない。未ログイン・所有者以外・本部作業者にはどのURLでも出さない。ツリーの印刷はCSSでも非表示にする。

### 大会内の運営・結果入力・印刷・非HTML・POST操作

- `assign_league_entry_advancement_piece_api`
- `assign_league_entry_advancement_piece_from_tournament_result_api`
- `assign_league_entry_participant`
- `assign_schedule_slot_api`
- `assign_tournament_entry_advancement_piece_api`
- `assign_tournament_entry_advancement_piece_from_tournament_result_api`
- `assign_tournament_entry_participant`
- `auto_assign_tournament_range_api`
- `bulk_score_sheet_select`
- `category_print`
- `category_print_settings_api`
- `court_score_sheets_pdf`
- `day_change_session_finish`
- `day_change_session_rollback`
- `day_change_session_start`
- `day_schedule_move_api`
- `download_csv_format`
- `edit_group_ranking`
- `edit_league_entry_api`
- `export_schedule`
- `export_stage_slots`
- `generate_tournament_matches`
- `hq_worker_action`
- `input_match_score`
- `input_tournament_match_score`
- `league_score_sheets_pdf`
- `league_stage_print`
- `move_league_entry_advancement_piece_api`
- `move_league_entry_participant_api`
- `move_schedule_range_api`
- `move_schedule_range_to_block_api`
- `move_tournament_entry_advancement_piece_api`
- `move_tournament_entry_participant_api`
- `palette_update`
- `reception_match_search`
- `remove_league_entry_slot`
- `restore_tournament_snapshot`
- `restore_tournament_snapshot_category`
- `restore_tournament_snapshot_category_block`
- `result_input_select`
- `save_hq_comment`
- `schedule_block_tournament_bracket_assign_fragment`
- `schedule_print`
- `schedule_progress_map`
- `schedule_referee_candidates_api`
- `schedule_referee_source_options_api`
- `schedule_view`
- `score_sheet_pdf`
- `set_schedule_referee_api`
- `set_stage_draw_confirmation`
- `stage_start_round_preview`
- `swap_advancement_source`
- `tournament_backup_delete`
- `tournament_backup_download`
- `tournament_backup_revive`
- `tournament_detail`
- `tournament_first_round_scheduled_score_sheets_pdf`
- `tournament_first_round_score_sheets_pdf`
- `tournament_match_score_sheet`
- `tournament_match_score_sheet_pdf`
- `tournament_public_url_qr_pdf`
- `tournament_stage_print`
- `unassign_league_entry_advancement_piece_api`
- `unassign_league_entry_participant`
- `unassign_league_entry_participant_api`
- `unassign_schedule_range_api`
- `unassign_tournament_entry_advancement_piece_api`
- `unassign_tournament_entry_participant_api`
- `undo_extra_match_replacement`
- `undo_schedule_move_api`
- `update_schedule_status`

### 公開画面（PUBLIC_URLS）

- `public_category_results_id_token`
- `public_category_results_token`
- `public_schedule_view_token`
- `public_tournament_detail`

### 大会外の画面（TOURNAMENT_UNRELATED_URLS）

- `account_delete`
- `account_delete_backup_zip`
- `admin_portal`
- `admin_portal_account_activate`
- `admin_portal_account_add`
- `admin_portal_account_deactivate`
- `admin_portal_account_detail`
- `admin_portal_account_password`
- `admin_portal_deleted_backups`
- `admin_portal_tournament_owner`
- `admin_portal_tournaments`
- `hq_worker_entry`
- `hq_worker_logout`
- `login`
- `logout`
- `password_change`
- `password_change_done`
- `tournament_backup_import`
- `tournament_create`
- `tournament_list`

`bulk_score_sheet_select` は印刷対象の選択画面として非表示。旧管理メニューからの入口は、ツリーの「日程・コート › 採点票の印刷」に残す。
CSVのフォーマットと書き出し（日英見出し）は既存の各取込画面にあるため、移設・削除していない。全体版のリーグ表示順のURLも維持する。

## 表示と確認

- ツリー幅280px、項目は最小36px。長いツリーは内部スクロールし、stickyの上端は既存の共通ヘッダーの高さに追従。
- レイアウト幅820px以下は本文上の「メニュー」ボタンで開閉。viewportは追加しないため、モバイル実機の既定レイアウト幅（約980 CSS pxになる場合がある）ではPC配置になる。物理画面幅ではなくCSS viewportで判定する。
- ツリー単体4クエリ（カテゴリ・Stage・日程区分・当日変更セッション）。既存の当日変更セッションのクエリを共有するため、大会管理入口の共通ベース描画時の増加は3クエリ。現在位置の関連オブジェクトが未取得の画面では、その解決に定数個のクエリが別途必要。件数増加によるクエリ増加がないことを単体・HTTP応答の両方で検証。
- `test_admin_menu.py` は権限・非表示・主要な編集画面の現在位置・公開表示・変更中表示・CSVリンク・クエリ数を検証。

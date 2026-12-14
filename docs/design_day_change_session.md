# 設計メモ: 当日の変更中(進行を止めて組み替え、取りやめで丸ごと戻す)

状態: **設計中(2026-12-14)**。I38(仕様書チームの指摘)から始まった話。

## 背景

- 当日の追加・組み替え(`docs/design_day_of_group_move.md`)では、移動のたびに試合を作り直す。進行表の配置・試合キーは作り直した時点で変わり、手で移し戻しても元には戻らない。
- 今は「当日の変更の記録が1件でもあるStageは、組み合わせ確定を解除できない」。作業の途中で「移動の前に先に整理が必要だった」と気づいても、元の状態に戻す道がない。
- 大会全体のバックアップに戻せば完全に戻るが、そのあとにほかのカテゴリで入れた結果も消える。
- 実際の運用では、進行表をはめ直すような変更をするときは、試合の進行そのものを止めていることが多い。進行を止めている間なら、大会全体を戻しても失うものはない。

## 決めたこと

### 1. 「当日の変更中」を大会単位で始めて、明示的に終える

- 当日の追加・組み替えの入口に「当日の変更を始める(進行を止める)」ボタンを置く。
- 始めると:
  - その時点の大会全体のバックアップを自動で取る(種類は新しく「当日の変更開始前自動」)。
  - 大会を「当日の変更中」にする。だれが・いつ始めたかを残す。
- 終わり方は2つ。どちらも、始めた人以外の本部の人も押せる。
  - **終える(進行を再開)**: 変更をそのまま残し、止めていた書き込みを戻す。
  - **すべて取りやめる**: 始めたときのバックアップに戻してから、止めていた書き込みを戻す。変更中はほかの書き込みを止めているので、失うものはない。進行表・試合キー・番号・確定の状態も、すべて始める前に戻る。
- 1つの「変更中」の間に、複数のカテゴリ・Stageを続けて組み替えてよい。

### 2. 当日の追加・組み替えは、必ず「始める」から入る

- リーグの追加・取り消し・移動・入れ替え、トーナメントの当日の追加は、「当日の変更中」のときだけ実行できる。
- 変更中でないときは、画面は見られるが、実行のボタンの代わりに「当日の変更を始める」を出す。
- 「始めずに、取りやめなしで変更する」今の使い方はなくす。

### 3. 変更中は、大会の書き込みをすべて止める

- 当日の追加・組み替えの画面、「終える」「すべて取りやめる」、**進行表の配置・移動と審判の割り当て**を通す。
  - 新しくできた試合を、進行を止めている間にはめ直すため(2026-12-14、モックを作っていて気づいた抜け)。審判は配置と一緒に直したい(ユーザー判断)。
  - 取りやめると、進行表の配置・移動・審判もバックアップで始める前に戻る。
- 結果入力(本部・コートとも)、試合の状態(呼出済・試合中など)、名簿・Stage・大会設定の編集、日程区分・コートの作り替え、進行表CSVの取り込みなど、ほかの書き込みはすべて止める。
- 「終える」の画面に、未配置の試合の数を出す(置き忘れに気づけるように)。
- 見るだけの画面(リーグ表・トーナメント表・進行表・印刷・公開ページ)はそのまま使える。変更はその場で本物のデータに入るので、どの表にもすぐ出る(公開ページにも途中の状態が見える)。
- 止めた書き込みには「本部が当日の変更中のため、いまは入力できません」と出す。JSONで返す入り口は、同じ文をエラーとして返す。
- 進出先のStageの変更(進出元の枠の置き方・進出元の変更)も、変更中は止まる。変更中でなければ、今までどおり進出先に結果がなければ変更できる。

### 4. 止め方: 1か所でまとめて止め、通すものを決めておく

- 入り口ごとに止めるのではなく、ミドルウェア1か所で、POST(書き込み)のリクエストを止める。
- URLの値から大会を割り出す: `code` / `tournament_code` はそのまま。`category_id`、`stage_id`、`group_id`、`entry_id`、`pair_id`、`match_id`、`schedule_id`、`history_id`、`snapshot_id`、`backup_id` などは、そのオブジェクトの大会をたどる。
- 割り出せないPOSTの入り口は、**止める側に倒す**(変更中の大会がひとつでもあれば止める)のではなく、テストで「すべてのURLが『大会を割り出せる』か『大会に関係ない(ログインなど)』のどちらかに分類されている」ことを確かめる。新しい入り口を足したときに分類を忘れるとテストが落ちる。
- 通す入り口は一覧で持つ(下の付録)。
- GETで書き込む古い入り口(`generate_group_matches`、`calculate_category_ranking`)は、この作業の前に消した(2026-12-14)。GETで書き込む入り口はもうない前提で、POSTだけを止める。
- 管理サイト(`isconyadm/`)は対象外(管理者だけが使う)。

### 5. 記録

- 当日の変更の記録(`DayChangeRecord`)に、次の種類を足す。
  - **確定**: Stageの組み合わせを確定したとき(手で確定したときと、当日の追加で自動で確定したとき)。
  - **解除**: 確定を解除したとき。
- 「当日の変更中」そのものの記録を大会単位で残す(新しいモデル `DayChangeSession`。始めた人・時刻、始めたときのバックアップ、終わった時刻・終えた人、結果=終えた/取りやめた)。
  - このモデルは大会のバックアップに入れない(`OperationSnapshot`・`TournamentBackup` と同じ扱い)。バックアップから戻しても消えず、取りやめの履歴として残る。
  - 当日の変更の記録(`DayChangeRecord`)からこのモデルへの参照は持たない(バックアップの取り込み先で参照先がなくなるのを避ける)。
- すべて取りやめると、バックアップに戻すので、変更中にできた `DayChangeRecord` はなくなる。取りやめたことは `DayChangeSession` の結果として残る。
- 「確定の解除ができないか」の判定(`stage_has_day_changes`)は、追加・取り消し・移動・入れ替えの記録だけを数える。確定・解除の記録は数えない。

### 6. 確定の解除

- 決まりは今のまま: **当日の追加・組み替えの記録があるStageは、確定を解除できない**。
- 戻したいときは「すべて取りやめる」で戻す。取りやめれば、その変更中にできた記録は消えるので、それより前に記録がなければ解除できる。
- 前に考えた「手で全部元に戻したら解除できる」という判定は作らない(取りやめに一本化)。
- 解除できないときの理由の文: 「当日の追加・組み替えをしたため、確定は解除できません。戻すときは、当日の変更中に『すべて取りやめる』を使います。」

### 7. 止め忘れへの備え

- 本部のすべての画面の上に「当日の変更中(○○さん・○時○分から)」の帯を出し、そこから「終える」「すべて取りやめる」の画面へ行ける。
- コートの結果入力の画面にも、止めている理由を出す。

### 8. I38 の直し(この作業に含める)

- リーグの当日の追加の完了画面(`day_addition_done.html`)の案内を、確定の解除を勧めない文にする。例: 「このStageは組み合わせ確定にしました。」だけにする(解除の決まりは6のとおり)。
- 戻るリンクを「当日の追加・組み替えへ」にする。
- トーナメントの完了画面の同じ文も、6に合わせて直す(トーナメントの当日の追加は記録を作らないが、変更中の外では実行できなくなるので、案内をそろえる)。

## 決めていないこと・気をつけること

- 変更中を始めた瞬間に、ほかの人の書き込みがちょうど処理の途中だと、バックアップを取ったあとに書き込まれることがある(数秒の幅)。取りやめるとその書き込みも消える。ふだんは「進行を止めてから始める」運用なので、ここまでは守らない。
- 公開ページに途中の状態が見えることを隠すかどうか。今は隠さない。
- トーナメントの当日の追加にも記録を作るかどうか。今回は作らない(確定の解除の決まりは今のまま、トーナメントは記録がないので解除できる)。

## 付録: 止める入り口の一覧(2026-12-14 時点、書き込みをするURL 84。GETで書き込む古い入り口2つは別に数えていて、すでに消した)

### 通すもの

| 入り口 | 理由 |
|---|---|
| 当日の追加・組み替えの実行(`day_addition_edit`、`day_addition_change_confirm` のPOST) | 変更中にする作業そのもの |
| 「終える」「すべて取りやめる」(新しく作る) | 変更中を終える |
| 進行表の配置・移動: `assign_schedule_slot_api`、`unassign_schedule_range_api`、`move_schedule_range_api`、`move_schedule_range_to_block_api`、`auto_assign_tournament_range_api`、`schedule_block_tournament_bracket_assign`、`schedule_block_detail`(リーグの自動割り付け)、`day_schedule_move_api`、`undo_schedule_move_api` | 新しい試合をはめ直す |
| 審判の割り当て: `set_schedule_referee_api` | 配置と一緒に直す |
| ログイン・ログアウト | 大会に関係ない |
| バックアップファイルの取り込み(`tournament_backup_import`) | バックアップの行を作るだけで大会のデータを変えない(戻すほうは止める) |

### 止めるもの(分類ごと)

| 分類 | 入り口 | 概要 |
|---|---|---|
| 結果入力 | `input_match_score`、`input_tournament_match_score`、`edit_tournament_match`、`edit_group_ranking`、`update_schedule_status`(試合の状態)、`apply_stage_results`、`clear_stage_results_confirm` | 試合のスコア・順位の手直し・試合の状態・進出の反映・結果の消去 |
| 棄権・追加試合 | `retire_pair`、`cancel_retire_pair`、`add_extra_round_robin_match`、`edit_extra_round_robin_match`、`undo_extra_match_replacement` | リタイア・追加試合 |
| 進行表(配置・移動・審判以外) | `schedule_block_maintenance`、`court_order_maintenance`、`import_schedule`、`palette_update` | 日程区分・コートの作り替え・進行表CSV・色 |
| 名簿・選手変更 | `add_participant`、`edit_participant`、`edit_day_player_change`、`import_participants`、`edit_pair`、`edit_league_entry_api`、`edit_tournament_entry` | 参加者の追加・編集・選手変更・名簿CSV |
| リーグの組み合わせ | `pair_maintenance` 系のAPI(`assign_/unassign_/move_league_entry_participant`、`add_league_entry_slot`、`group_add_league_entry_slot_and_assign`、`remove_league_entry_slot`、進出元の枠の `assign_/unassign_/move_league_entry_advancement_piece` 3つと結果から置く1つ)、`delete_group_confirm`、`order_maintenance`(2つ) | 枠への割り付け・+1枠・進出元の枠・グループの削除・表示順 |
| トーナメントの組み合わせ | `assign_/unassign_/move_tournament_entry_participant`、進出元の枠の4つ、`generate_tournament_matches`、`edit_tournament_bracket`、`delete_tournament_bracket_confirm`、`bracket_name_maintenance`(2つ) | 枠への割り付け・進出元の枠・表の作り直し・削除・名前 |
| Stage・カテゴリ | `add_stage`、`edit_stage`、`delete_stage_confirm`、`set_stage_draw_confirmation`、`swap_advancement_source`、`import_stage_slots`、`add_category`、`edit_category`、`delete_category_confirm`、`category_order_maintenance` | Stageの追加・編集・削除・確定と解除・進出元の入れ替え・カテゴリ |
| 大会 | `tournament_settings`、`save_hq_comment`、`delete_tournament_confirm`、`clone_tournament_view` | 大会設定・本部コメント・大会の削除・複製(複製は元の大会を変えないが、単純にするため止める) |
| 戻す・取り込む | バックアップの作成(`tournament_backup_list` のPOST。始めたときに自動で取るので要らない)、`tournament_backup_restore`、`tournament_backup_delete`、`tournament_backup_revive`、`tournament_backup_import`、スナップショットの戻し3つ(`restore_tournament_snapshot*`)、スナップショットの作成(`tournament_snapshot_list` のPOST) | 変更中の戻しは「すべて取りやめる」だけにする |

## 作業の分け方

- 1回目: モデル・マイグレーション、始める・終える・取りやめるの処理とURL(POSTだけ、画面なし)、書き込みを止めるミドルウェア、URLの分類とそのテスト、当日の追加・組み替えを変更中だけにする、確定・解除の記録。
- 2回目: 画面(入口の「始める」、終える・取りやめるの画面、本部の画面の帯、止めたときの画面の文、当日の追加・組み替えの画面の出し分け)と I38 の文言。

## 実装で触るところ(見込み)

- `iscony/core/models.py`: 当日の変更中のモデル、`DayChangeRecord.action` に確定・解除・取りやめ、`TournamentBackup` の種類に「当日の変更開始前自動」。マイグレーションが1つ増える(0080)。
- ミドルウェア(新規)と、URLの分類のテスト。
- `services/day_addition.py`・`services/tournament_day_addition.py`: 変更中でなければ実行しない。
- `views/stage.py` の `set_stage_draw_confirmation`: 確定・解除の記録、解除できない理由の文。
- 始める・終える・取りやめるの画面(当日の追加・組み替えの入口に置く)、本部の画面の帯。
- `day_addition_done.html`・`tournament_day_addition_done.html`(I38)。
- 仕様書: 05章は未コミットのため、README の「更新の記録」に1行。I38 は仕様書チームへ報告する。

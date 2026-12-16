# 他の大会の ID が通ってしまう箇所の点検(所有化 2回目)

- 点検日: 2026-12-16
- 対象: ブランチ `feature/tournament-ownership`、コミット `ffddfd8` 時点
- 点検者: Claude(コードを読んで確認。コードの変更はしていない)
- 目的: 大会の個人所有化(1回目 `925e480`)のあとも、ほかの所有者の大会のデータに手が届く入り口が残っていないかを洗い出す。直すのは次の回。

## 1. 前提: 1回目で守れているもの

`TournamentAccessMiddleware` は、URL から大会を1つ決めて「自分の大会か」を確かめる。superuser は確認しない。

- URL に大会コード(`code` / `tournament_code`)があるときは、そのコードの大会。
- コードがない URL は、`TOURNAMENT_URL_LOOKUPS` の表で、URL の ID から大会をたどる(例: `entry_id` → 組 → カテゴリ → 大会)。
- 名前が `public_` で始まる URL と、大会に関係しない URL は確かめない。

このため、次の2つは1回目の仕組みだけでは守れない。今回はこれを点検した。

- **URL の2つ目以降の ID**: 例 `tournament/<code>/category/<category_id>/stage/<stage_id>/edit/` で、`code` は自分の大会でも、`category_id` や `stage_id` がほかの大会のものだった場合。
- **リクエストの中身の ID**: フォームの値(POST)、URL の後ろの指定(GET の `?court=3` など)、JSON。

## 2. 点検の方法

1. URL の一覧(管理画面を除く)から、ID を2つ以上持つ URL、または表にない ID を持つ URL を抜き出した(56本)。それぞれのビューで、2つ目以降の ID が、1つ目(大会・カテゴリ)の範囲で絞り込まれているかを見た。
2. `core/views/` で `request.POST` / `request.GET` / `json.loads(request.body)` から値を受け取っている箇所を抜き出した(ID・コードを表すもの約90か所)。受け取った ID で取り出すときに、URL の大会・カテゴリ・Stage などで絞り込んでいるかを見た。
3. ビューの中の `get_object_or_404(...)` / `.objects.get(...)` / `.objects.filter(...)` のうち、ID だけで取り出していて大会などの絞り込みがないものを機械的に抜き出し、1件ずつ出どころを確かめた。
4. フォームの選択欄(`ModelChoiceField` など)が、どの範囲から選ばせているかと、ビューが範囲(大会・カテゴリ)を渡しているかを見た。
5. CSV 取り込みで、カテゴリ・Stage・参加者などを探すときに、大会の中で探しているかを見た。
6. 見つかったものは、stpro_shot で実際に確かめた。トランザクションの中で試して取り消したので、データは残っていない。

## 3. 要修正

どれも所有化の前からあるコードで、大会が1人のものだった間は問題にならなかった。所有者が複数になると問題になる。

### A1. 審判の指定で、ほかの大会の参加者を指定できる(優先度: 高)

- 対応: 修正済み(コミット前)。

- 対象: `core/views/dashboard.py` `set_schedule_referee_api`(URL 名 `set_schedule_referee_api`)
- 問題のコード:
  ```python
  participant_id = request.POST.get("referee_participant_id") or None
  ...
  participant = get_object_or_404(Participant, id=participant_id)
  schedule.referee_participant = participant
  ```
  参加者を ID だけで取り出していて、大会で絞り込んでいない。`Schedule.clean()` にも、審判が同じ大会の参加者かどうかの確認がない。
- 起こる条件: 自分の大会の試合に対して、`referee_participant_id` にほかの大会の参加者の ID を入れて送る。ID は連番なので推測できる。
- 影響:
  - 応答の `referee_label` に、ほかの大会の参加者の番号と氏名がそのまま返る。ID を順に変えて送れば、ほかの大会の選手名を集められる。
  - 指定した審判は、自分の大会の進行表、**公開の進行表**、印刷に出る。ほかの大会の選手名が、関係ない大会の公開画面に出る。
  - ほかの大会のデータを参照したまま保存されるので、バックアップや取り戻しのときに、参照先がない・別の大会を指すといった不整合の元になる。
- 確認: stpro_shot で、KENKOCUP_2026 の試合(Schedule 2982)に TEST_2026_2 の参加者(3030)を指定できた。応答は 200 で、`referee_label` に「1 上村・味村」が返った。
- 修正案: `get_object_or_404(Participant, id=participant_id, category__tournament=tournament)` にする。あわせて `Schedule.clean()` に「審判の参加者は、コートの大会と同じ大会」という確認を足し、画面以外の経路でも防ぐ。テストを足す。

### A2. 公開 URL の QR コード PDF を、ほかの大会の分も出せる(優先度: 中)

- 対応: 修正済み(コミット前)。

- 対象: `core/views/pdf.py` `public_tournament_qr_pdf`(URL `tournament/<code>/public-url-qr/`、URL 名 `public_tournament_qr_pdf`)
- 問題: 本部が印刷するための画面なのに、URL 名が `public_` で始まっている。このため、所有者の確認(1回目のミドルウェア)が飛ばされる。ビューも大会コードから大会を引くだけで、所有者も公開設定(`is_public`)も確かめていない。
  - `@login_not_required` は付いていないので、ログインしていなければログイン画面へ回される(stpro_shot で 302)。つまり「ログインは要るが、誰の大会の分でも出せる」状態。
- 起こる条件: ログインしている所有者が、ほかの大会のコードを URL に入れて開く。大会コードは「KENKOCUP_2026」のように推測しやすい。
- 影響: ほかの大会の名前、公開用 URL(公開トークン)、QR に添えるコメントが PDF で読める。まだ公開していない大会でも、公開トークンが先に知られる(公開した時点で、その URL から見られる)。
- 確認: stpro_shot で、owner1 が TEST_2026_2 の QR PDF を開けた(200、application/pdf)。
- 修正案: URL 名を `public_` で始まらない名前に変える(例: `tournament_public_url_qr_pdf`)。テンプレートの `{% url %}` も合わせて直す。こうすれば、ほかの本部画面と同じく所有者の確認がかかる。

### A3. スコアシート一括印刷の選択画面に、ほかの大会の Stage の試合数が出る(優先度: 低)

- 対応: 修正済み(コミット前)。

- 対象: `core/views/pdf.py` `bulk_score_sheet_select`(URL 名 `bulk_score_sheet_select`)
- 問題のコード:
  ```python
  if league_stage_id:
      all_league_count = RoundRobinMatch.objects.filter(
          group__stage_id=league_stage_id,
      ).count()
  ...
  if tournament_stage_id:
      first_round_count = TournamentMatch.objects.filter(
          bracket__stage_id=tournament_stage_id, round_number=1,
      ).count()
  ```
  `?league_stage=` / `?tournament_stage=` の Stage を、大会で絞り込まずに数えている。割り当て済みの数のほうは大会で絞り込んでいるので、「未割当」の欄に、ほかの大会の試合数がそのまま出る。
- 起こる条件: 自分の大会の画面で、URL の後ろにほかの大会の Stage の ID を付けて開く。
- 影響: ほかの大会の Stage の試合数(件数だけ)が見える。氏名などは出ない。
- 確認: stpro_shot で、TEST_1(リーグの試合 0件)の画面に `?league_stage=391`(TEST_2026_2 の Stage)を付けると、「80」が出た。
- 修正案: 2つの `filter` に `group__category__tournament=tournament` / `bracket__category__tournament=tournament` を足す。Stage が大会のものでなければ 404 にしてもよい。

## 4. 問題なし(確かめたもの)

### URL の2つ目以降の ID

次はどれも、2つ目以降の ID を1つ目(大会・カテゴリ・Stage)の範囲で絞り込んでから取り出している。

| 範囲 | URL 名 |
|---|---|
| 大会 → カテゴリ → Stage | `edit_stage`、`delete_stage`、`clear_stage_results`、`set_stage_draw_confirmation`、`category_group_order_maintenance`、`day_addition_*`(6本、`context_for`)、`stage_pair_maintenance`、`league_stage_print`、`tournament_stage_print` |
| 大会 → カテゴリ | `category_stage_management`、`add_stage`、`stage_start_round_preview`、`edit_category`、`delete_category`、`participant_list`、`add_participant`、`day_player_change_list`、`category_bracket_name_maintenance` |
| 大会 → カテゴリ → 参加者 | `edit_participant`、`edit_day_player_change` |
| 大会 → ブラケット・試合・組 | `tournament_bracket_detail`、`tournament_match_maintenance`、`tournament_pair_maintenance`、`edit_tournament_bracket`、`delete_tournament_bracket`、`generate_tournament_matches`、`tournament_first_round_score_sheets_pdf`、`input_tournament_match_score`、`edit_tournament_match`、`tournament_match_score_sheet`、`tournament_match_score_sheet_pdf`、`edit_tournament_entry` |
| 大会 → 日程区分・コート・ブラケット | `schedule_block_detail`、`schedule_block_tournament_bracket_assign`、`schedule_block_tournament_bracket_assign_fragment`、`auto_assign_tournament_range_api`、`assign_schedule_slot_api`、`unassign_schedule_range_api`、`move_schedule_range_api`、`move_schedule_range_to_block_api` |
| 大会 → 試合の枠 → Stage | `schedule_referee_candidates_api`、`schedule_referee_source_options_api`、`set_schedule_referee_api`(URL の部分。中身の参加者は A1) |
| 大会 → その他 | `save_hq_comment`(リーグ・ブラケット)、`tournament_backup_restore` / `_download` / `_delete`(`_get_backup`)、`download_csv_format` |
| URL の ID 1つで大会が決まるもの | `TOURNAMENT_URL_LOOKUPS` の表にある URL(ミドルウェアで確認済み) |

### リクエストの中身の ID

| 画面・処理 | 受け取る ID | 絞り込み |
|---|---|---|
| リーグの組の割り当て・移動・進出元(`*_league_entry_*` の API) | `participant_id`、`target_entry_id`、`source_group_id`、`source_match_id` | 同じカテゴリ |
| トーナメントの組の割り当て・移動・進出元(`*_tournament_entry_*` の API) | 同上 | 同じカテゴリ |
| 進出元の入れ替え `swap_advancement_source` | `source_a`、`source_b` | 取り出したあとに大会・カテゴリを確認 |
| コートの削除・並べ替え・名前の変更 | `court_id`、`court_order_<id>` など | 大会 |
| 日程区分の削除・統合・分割・並べ替え | `schedule_block_id`、`source_block_id`、`target_block_id`、`schedule_id`、`target_block_choice` | 大会(分割の試合の枠は日程区分) |
| リーグの自動割り当て | `group_ids` | 大会 |
| 試合の枠の割り当て・解除・移動 | `match_id`、`court_id`、`target_court_id`、`target_block_id` | 大会 |
| 当日の試合の移動(JSON) `day_schedule_move_api` | `schedule_id`、`target_block_id`、`target_court_id` | 大会 |
| 審判の進出元指定 | `referee_source_group_id`、`referee_source_match_id` | 試合のカテゴリ |
| 当日の追加の取り消し・組み替え(リーグ・トーナメント) | `entry_id`、`group_id`、`bracket` | URL の Stage |
| スナップショットからの取り戻し | `category_id`、`schedule_block_id` | スナップショットの大会 |
| 色の削除 `palette_update` | `color_id` | 大会の色の一覧 |
| スコアシートの PDF(リーグ・トーナメント・日程区分) | `group`、`bracket`、`court`、`schedule`、`schedule_block`、`league_stage`、`tournament_stage` | 大会で絞った一覧からさらに絞る、または大会で取り出す |
| 進行表・結果入力・受付の表示 | `schedule_block`、`court`、`block`、`from_schedule` | 大会 |
| 順位の手入力 | `rank_<id>` | 画面に出した一覧の ID だけを読む |

### フォームの選択欄

どれも空の一覧から始め、ビューから渡した大会・カテゴリ・リーグで選択肢を絞っている。ビューは必ず範囲を渡していた。

- `LeagueEntryEditForm` / `TournamentEntryEditForm` の参加者: カテゴリ
- `ExtraRoundRobinMatchForm` の組: リーグ。日程区分・コート: 大会
- `TournamentMatchEditForm` の組・勝者: カテゴリ
- `TournamentBracketForm` のカテゴリ: 大会
- `StageSlotSetupForm` の進出元 Stage: カテゴリ
- `CategoryForm` の色: 大会の色の一覧
- `ReceptionMatchSearchForm` のカテゴリ・コート: 大会
- 当日の追加のフォームのリーグ・相手の組: URL の Stage
- `TournamentSettingsForm` のスコアシートの様式: すべての大会で共通の様式なので、絞らなくてよい

### CSV 取り込み

参加者・Stage・試合の割り当ての取り込みは、カテゴリを大会の中で名前から探し、Stage・リーグ・ブラケット・試合・参加者(審判を含む)は、そのカテゴリの中で探している。取り込み中に ID だけで取り出している箇所(`Category.objects.get(id=...)`、`TournamentBracket.objects.get(id=...)`)は、どれもその取り込みの中で作った・探した ID で、リクエストから来たものではない。

## 5. ついでに見つけたこと(ID 以外)

### B1. 処理のあとの戻り先 `next` で、外部のサイトへ飛ばせる(優先度: 中)

- 対応: 修正済み(コミット前)。

- `core/views/tournament.py` の `edit_tournament_entry` と `generate_tournament_matches`:
  ```python
  next_url = request.GET.get("next") or request.POST.get("next") or ""
  ...
  if next_url.startswith("/"):
      return redirect(next_url)
  ```
  `//外部のサイト` も「/ で始まる」ので通る。保存のあと、外部のサイトへ飛ばされる。
- 共通の `core/helpers/view.py` `safe_next_url` は `//` を防いでいるが、`/\外部のサイト` は通る。ブラウザはこれを `//外部のサイト` と同じに扱う。Django 標準の `url_has_allowed_host_and_scheme` で確かめると、どちらも「だめ」と判定される。
- 影響: 本部の人に細工したリンクを踏ませると、保存のあとで偽のサイトへ移せる(偽のログイン画面などに使われうる)。
- 修正案: `safe_next_url` の中身を `url_has_allowed_host_and_scheme(next_url, allowed_hosts={request.get_host()}, require_https=request.is_secure())` に替え、上の2つのビューも `safe_next_url` を使う形にそろえる(POST の `next` も読めるように引数を足す)。

### B2. 数字でない ID を送ると、サーバー内部のエラー(500)になる箇所がある(優先度: 低)

- 対応: 審判の `int(participant_id)` は修正済み(コミット前)。その他は未対応(方針どおり)。

- 例: `set_schedule_referee_api` の `int(participant_id)`(`try` の外)。`referee_participant_id=abc` で 500 になることを stpro_shot で確かめた。
- ほかにも、GET の ID をそのまま `filter(court_id=...)` などに渡している箇所(スコアシートの PDF など)は、数字でない値で 500 になりうる。
- 影響: データには害がない。エラーのログが増え、画面には分かりにくいエラーが出る。
- 修正案: A1 を直すときに、この箇所も 400 を返すようにする。ほかは、気づいたときに直す程度でよい。

### B3. 所有者の確認を飛ばすかどうかを、URL 名の先頭(`public_`)で決めている(優先度: 中、A2 の原因)

- 対応: 修正済み(コミット前)。

- `TournamentAccessMiddleware` は、名前が `public_` で始まる URL を、所有者の確認なしで通す。名前を付けるときに間違えると、A2 のように本部の画面が守られなくなる。
- 修正案: 名前の先頭ではなく、公開する URL の名前を一覧(`PUBLIC_URLS` など)に明記して、そこにあるものだけを通す。あわせて「すべての URL が、所有者の確認・表での確認・公開・大会に関係ないのどれかに分類されている」ことを確かめるテストを置く。新しい URL を足したときに、分類し忘れていれば気づける。

### B4. 進出元の入れ替えで、ほかの大会の進出元があるかどうかが分かる(優先度: 低)

- 対応: 修正済み(コミット前)。

- `swap_advancement_source` は、ID だけで進出元を取り出してから、大会が違えば「別大会の進出元は入れ替えできません。」と出す。ないときは 404 になる。
- 影響: 文言の違いで、その ID の進出元がほかの大会にあることが分かる。中身は見えない。
- 修正案: 取り出すときに大会で絞り込み、ほかの大会のものも 404 にする。

### B5. 日程区分の画面に戻るときの `current_schedule_block_id`(問題なし、記録のみ)

- 対応: 未対応(方針どおり)。

- コート・日程区分の操作のあとの戻り先に、POST の `current_schedule_block_id` をそのまま使っている。ほかの大会の ID を入れても、戻った先の画面(`schedule_block_detail`)が大会で絞り込むので 404 になるだけで、害はない。

## 6. 3回目(本部作業者)への申し送り

- 本部作業者は「許可したメニューだけを使える」仕組みにする予定。そのため、**中身の ID で、許可していないメニューの対象に手が届かない**ことが前提になる。今回の点検で、中身の ID はほぼ同じ大会・カテゴリ・Stage の中に絞られていると分かったので、大会をまたぐ心配は A1〜A3 を直せばなくなる。
- ただし同じ大会の中では、たとえば結果入力だけを許可した作業者が、結果入力の URL からほかの操作を送れないかを、メニューと URL の対応を決めるときに別に確かめる必要がある(今回は点検していない)。
- B3 の「すべての URL を分類するテスト」を先に作っておくと、3回目でメニューと URL を対応させるときの土台になる。


## 7. 後から見つかったもの

### C1. 手で書き換えたバックアップで、ほかの大会への参照を持ち込める(優先度: 高)

- 対応: 修正済み。
- 対象: `core/services/backups.py` の `_deserialize_backup`（ファイル取り込み・復元・削除済み大会の復活で共通）。
- 問題: バックアップ JSON の `Schedule.referee_participant` や `LeagueEntry.participant` などをほかの大会の連番 ID に書き換えると、その参照を保存できる。
- 影響: 自分の大会の画面や公開進行表に、ほかの大会の選手名を表示できる。
- 修正: 全外部キーの参照先がpayload内にあることを保存前に確認する。大会の所有者・スコアシートの様式・移動履歴の操作ユーザーだけを許可一覧に明示し、操作ユーザーが存在しなければ未設定にする。拒否時は表・ID・項目を日本語で表示し、取り込み・復元・復活の無変更と外部キーの分類漏れをテストする。

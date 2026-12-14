# iscony 仕様書（再構築用）

この仕様書は、iscony を1から作り直せるように、今の実装（As-Is）と予定（To-Be）を章ごとにまとめたものです。
**コードを正**とします。既存の `docs/*.md` は設計の経緯を知る資料として扱い、コードと食い違う場合はコードの内容を書きます。

- 調査の基準: commit `2f7d8d9`（2026-12-03 時点の `master`）
  - 作業ツリーには CSV ヘッダまわりの未コミット変更があります（`iscony/core/csv_headers.py` ほか）。該当する章でその旨を書きます。
  - その後のコミットは、影響する箇所だけ反映しています（例: `46029c0` 順位の再計算のロック → 03章 3.7、improvements.md I26）。
- 行番号の基準: commit `22f1b73`（2026-12-06）。2026-12-06 に、01〜04章・improvements.md・open_questions.md・README の行番号を、このコミットのコードに合わせ直しました。review_codex.md は照合した時点の記録なので、行番号は当時のままです。
- 対象: `iscony/`（Django プロジェクト）、`docs/`、`TODO.md`

## 目次

| 章 | ファイル | 内容 | 状態 |
|---|---|---|---|
| 1 | [01_overview.md](01_overview.md) | 目的、利用者、用語集、設計原則 | Codex照合済み（レビュー待ち） |
| 2 | [02_data_model.md](02_data_model.md) | ER図（Mermaid）、全モデルの項目、制約、削除時の動き | Codex照合済み（レビュー待ち） |
| 3 | [03_architecture.md](03_architecture.md) | 技術スタック、層構成、設定、ミドルウェア、本番構成、テスト | Codex照合済み（レビュー待ち） |
| 4 | [04_participants.md](04_participants.md) | 参加者名簿、所属項目、当日の選手変更、所属表示 | 作成済み（Codex照合前） |
| 5 | [05_league.md](05_league.md) | リーグ: グループ生成、対戦順、順位計算、棄権、追加試合、当日の追加 | 未作成 |
| 6 | [06_tournament.md](06_tournament.md) | トーナメント: ブラケット生成、シード、不戦勝、勝者の送り、レッグ番号、当日の追加 | 未作成 |
| 7 | [07_advancement.md](07_advancement.md) | Stage 間の進出（進出元）、自動反映、手動操作 | 未作成 |
| 8 | [08_locks_and_integrity.md](08_locks_and_integrity.md) | 組み合わせ確定などのロック、整合性、トランザクション | 未作成 |
| 9 | [09_schedule.md](09_schedule.md) | コート、日程区分、試合の配置、進行状態、当日の移動、審判 | 未作成 |
| 10 | [10_match_entry.md](10_match_entry.md) | 試合選択、QR / キー検索、スコア入力 | 未作成 |
| 11 | [11_screens.md](11_screens.md) | 画面一覧、ナビゲーション、画面遷移、操作仕様 | 未作成 |
| 12 | [12_public.md](12_public.md) | 公開画面（トークン、キャッシュ、スマホ表示、QRシート） | 未作成 |
| 13 | [13_output.md](13_output.md) | トーナメント表のSVG描画、印刷、PDF | 未作成 |
| 14 | [14_csv.md](14_csv.md) | CSV 取込・出力 | 未作成 |
| 15 | [15_backup_snapshot.md](15_backup_snapshot.md) | バックアップ、スナップショット、大会複製 | 未作成 |
| 16 | [16_security.md](16_security.md) | 認証、権限、公開範囲 | 未作成 |
| 17 | [17_roadmap.md](17_roadmap.md) | 未実装・一部実装の機能の一覧と依存関係 | 未作成 |
| 付録 | [appendix_urls.md](appendix_urls.md) | URL 全一覧 | 未作成 |
| — | [open_questions.md](open_questions.md) | 判断できなかった点の質問リスト | 未回答 0件・回答済 10件 |
| — | [improvements.md](improvements.md) | 再構築するなら直したほうがよい点 | 32件 |
| — | [review_codex.md](review_codex.md) | Codex による仕様書とコードの照合結果と、その確認結果 | 01〜03章済み |

## 読み方

- 各章は、おおむね **概要 → As-Is（現状）→ To-Be（予定）** の順に書きます。
- 機能・項目ごとに、次のステータスを付けます。

### ステータス

| 表記 | 意味 | 書き方 |
|---|---|---|
| 【実装済】 | コードで動作を確認できるもの | 根拠となるコードの位置を `path:行` で付ける |
| 【一部実装】 | モデルだけある、画面が未完成、TODO コメントがある、など | **できていること / 足りないこと** を必ず並べて書く |
| 【未実装】 | コードには無いが、予定されているもの | 出典（`docs/design_*.md`、`TODO.md` など）を付ける |
| 【推測】 | コードから意図を推測しただけのもの | 推測の根拠を書く |

例:

```markdown
- 【実装済】リーグの順位は勝数で並べ、同率は同率どうしの得失ゲーム差で決める（`iscony/core/services/operations.py:2810`）
- 【一部実装】団体戦の星取スコア
  - できていること: 星取スコアの検証と保存
  - 足りないこと: チーム・所属・オーダー表の管理（出典: `docs/design_team_competition.md`）
- 【推測】ゴースト行は、移動した試合の元の位置を現場に知らせるために残している（根拠: …）
```

### As-Is は再構築の要件ではない

- As-Is は「今のコードがこう動いている」という記録です。そのまま再構築の要件になるわけではありません。
- 再構築の要件は、As-Is を基本にしたうえで、次のものだけを変えます。
  - [improvements.md](improvements.md) に挙げた改善点
  - [open_questions.md](open_questions.md) で回答をもらった点
- 偶然そうなっているように見える動き（不具合かもしれない動き）は、As-Is として【実装済】で書いたうえで、open_questions.md か improvements.md に回します。不具合が黙って要件にならないようにするためです。
- 【実装済】の根拠は **コードの位置** です。テストは根拠として並べません。テストは今の動きを固定しているだけで、偶然の動きまで守っていることがあるためです。動きがはっきりしないときに限り、テストを確認の手がかりに使います。
- コードの位置には、行番号だけでなく、関数・クラス・項目の名前を添えます（例: `effective_player1_short_name`、`models.py:768-810`）。コミットで行がずれても、名前で探せるようにするためです。

### 再構築で使う技術は決めない

[Q6](open_questions.md#q6-再構築で同じ技術を前提にするか) の回答（2026-12-04）により、再構築で使う技術（フレームワーク、DB、画面の作り方）は決めていません。

- **As-Is** は今のコードの事実なので、Django の名前（モデル、項目の型、ミドルウェア、`select_for_update` など）をそのまま書きます。02章の項目の型（`CharField` など）も、今の Django の型の記録です。
- **再構築の要件**（To-Be、improvements.md の改善案、各章の「再構築での要件」）は、特定の技術に頼らない言い方で書きます。
- 特定の技術の手段を書くときは、「Django で作る場合の例」のように、例であることを明記します。
- 本番環境の構成（Web サーバー、OS など）も固定しません（[Q5](open_questions.md#q5-本番環境の構成と仕様書に書く範囲)）。仕様書には、どの環境でも必要になることだけを書きます。

### 判断できない点・改善点の扱い

- コードや資料から判断できない点は、本文では埋めずに [open_questions.md](open_questions.md) に質問として追加し、本文には「→ Q番号 参照」と書きます。回答をもらったら本文に反映し、質問は「回答済」にします。
- 再構築するなら直したほうがよい点（設計の問題、重複コード、命名の不統一など）は、本文には1行だけ書き、詳細は [improvements.md](improvements.md) にまとめます。

### 書式

- 日本語、改行コードは LF。
- 図は Mermaid（` ```mermaid ` ブロック）で書きます。

## 仕様書の更新ルール

[CLAUDE.md](../../CLAUDE.md) にも書いてあるとおりです。

- モデル・URL・画面・業務ロジックを変更した場合は、この仕様書の該当箇所も更新する。
- コードレビュー時は、仕様書との食い違いがないかも確認する。

## 既存ドキュメントとの対応

既存の文書は消さずに残します。下の表は、各文書の内容がどの章に入るかの目安です。文書の状態表記が古いことがあるため、各章ではコードで確認した結果を優先します。

| 既存ドキュメント | 主な反映先 |
|---|---|
| `docs/spec.md`（仕様の下書き） | 01, 10, 12 |
| `docs/participant_db_design.md` | 02, 04 |
| `docs/design_organization_display.md` | 04, 13 |
| `docs/design_numbering.md` | 01, 04 |
| `docs/design_league_group_sizes.md` | 05 |
| `docs/retirement_and_extra_match.md` | 05, 09 |
| `docs/design_irregular_tournament.md` | 06 |
| `docs/design_tournament_day_addition.md` | 06 |
| `docs/design_tournament_bracket_rebuild.md` | 06, 17 |
| `docs/design_draw_confirmation.md` | 08 |
| `docs/design_day_of_schedule_move.md` | 09 |
| `docs/design_umpire_csv.md` | 09, 14 |
| `docs/design_hq_comment.md` | 05, 06, 13 |
| `docs/screen_inventory.md`, `docs/menu_inventory_2026-11-30.md`, `docs/admin_navigation_and_roles.md` | 11, appendix_urls |
| `docs/design_public_schedule_mobile.md` | 12 |
| `docs/design_print.md`, `docs/design_tournament_score_sheet_preprint.md` | 13 |
| `docs/design_csv_japanese_headers.md` | 14 |
| `docs/settings.md` | 03, 12 |
| `docs/design_tournament_access.md`, `docs/design_entry_system.md` | 16, 17 |
| `docs/design_team_competition.md`, `docs/design_unified_input_ui.md`, `docs/manual_tournament_setup_flow.md`, `TODO.md` | 17 |
| `docs/review_followups.md`, `docs/view_helper_refactor_plan.md` | 03, improvements |
| `docs/worklog.md` | 参照のみ（作業ログ） |

## 更新の記録

仕様書を直したときは、ここに1行追記します（新しいものを上）。仕様書に関係しない変更でも、モデル・URL・画面・業務ロジックに触れたときは「仕様書の変更なし」と残します。

- 2026-12-14 当日の変更中(始める・終える・すべて取りやめる)を追加。始めると大会全体のバックアップを取り、変更中は大会全体の書き込みを止める(当日の追加・組み替え、進行表の配置・移動、審判の割り当てだけ通す)。本部画面の赤い帯、終える・取りやめる画面(この変更中の記録と未配置の試合数)、確定・解除の記録、トーナメントの当日追加・取り消しも記録に残す(トーナメントも追加後は確定を解除できない)、I38 の文言を直す。マイグレーション 0080・0081 → 仕様書の変更なし（05章は未コミットのため。設計は docs/design_day_change_session.md）
- 2026-12-14 メニューから辿れない古い入り口(リーグ戦生成 `generate_group_matches`・順位計算 `calculate_category_ranking`)を削除し、進行枠の差し替えの一覧と取り消しを Stage進行・横断表示にも出す(取り消し後はそのリーグへ戻る) → 仕様書の変更なし（01・05章と I35 は仕様書チームの作業中のため、報告で伝える）
- 2026-12-12 当日の追加・組み替えの入口の画面と管理メニューの名前を「当日の追加・組み替え」にそろえ、Stageを選ぶ表の列・リンクの文言を直す。トーナメントの当日の追加の入力欄をリーグと同じ部品にし、選手2の所属のコピーも同じ規則に → 仕様書の変更なし（05章は未コミットのため、05章の作成時に反映する。設計は docs/design_day_of_group_move.md）
- 2026-12-12 当日の追加の画面を「追加」「移動」のタブに分け、右に当日の変更の記録・捨てるシートのまとめて一覧(URL 1つ)を追加。画面の呼び方を「リーグ」に統一、順位は「A－1位」。当日の追加で選手2の所属が空欄なら選手1をコピー。管理メニューの名前を「当日の追加・リーグ移動」に → 仕様書の変更なし（05章は未コミットのため、05章の作成時に反映する。設計は docs/design_day_of_group_move.md）
- 2026-12-11 リーグの当日のグループ移動を、元からいるペア・リタイアしたペアにも広げ、入れ替え・捨てるスコアシートの一覧・当日の変更の記録(記録があるStageは確定を解除できない)を追加(モデル DayChange* 4つ・マイグレーション 0079・URL 2つ・画面) → 仕様書の変更なし（05章は未コミットのため、05章の作成時に反映する。設計は docs/design_day_of_group_move.md）
- 2026-12-10 大会設定画面のトーナメントのスコア色の項目名を、英語の自動ラベルから「得失ゲーム数の色」に直す → 仕様書の変更なし（画面の章は未作成。項目の意味は02章 2.2節に記載済み）
- 2026-12-10 参加者CSV取込画面の選手2の説明を「列は必要・値は空欄可」に直す(動きの変更なし) → 仕様書の変更なし（14章（未作成））
- 2026-12-09 `aec80d2` docs/spec/ を git に登録。この日に直した次の内容も、このコミットにまとめて入っている → 下の各行
  - 進行マップの表記（ラベル優先）・「✓」をやめた・折り返し・列の幅のスライダー・印刷の文字の最小サイズ（`a5dc5c9` の分） → 01章 1.2節「想定する規模と端末」（スマホ・タブレットへの対応状況）、03章 3.6節「ファイルごとのテスト」（`test_schedule_progress_map.py` 30件、合計 1,407件）
  - 03章 3.6節の `PublicScheduleMapTests` の行番号（以前から食い違っていたもの）を直した → 03章 3.6節
  - 一般向けのお知らせ（`5dc8cc4` の分） → 02章 2.2節 Tournament の `public_notice` の行
  - 環境の表示（`e6d5eec` の分） → 03章 3.4節「iscony 独自の設定」の `ISCONY_ENVIRONMENT_LABEL` / `ISCONY_ENVIRONMENT_COLOR` の行、3.5節「環境ごとの設定（local_settings）」の説明
  - 進行表 CSV の見出し「対戦回」 → 02章 2.3節 RoundRobinMatch の `meeting_number` の行
  - `settings.py` と `tests.py` を指す行番号の直し、コード変更に合わせた各章の行番号の振り直し → 02章・03章・04章（直した箇所の一覧は内容不明）
- 2026-12-09 `a5dc5c9` 進行マップ: トーナメントの表記をマッチラベル優先に、「✓」をやめて斜線だけに、長い表記は折り返し、本部に列の幅のスライダー、印刷に文字の最小サイズ → 01章 1.2節、03章 3.6節（仕様書の変更は `aec80d2` に入っている）、9章（未作成）・12章（未作成）・13章（未作成）
- 2026-12-09 `5dc8cc4` 大会ごとの一般向けのお知らせ（`Tournament.public_notice`、マイグレーション 0078） → 02章 2.2節 Tournament（仕様書の変更は `aec80d2` に入っている）、12章（未作成）
- 2026-12-09 `e6d5eec` 環境の名前を設定したときの帯・枠・タブ名の表示（`ISCONY_ENVIRONMENT_LABEL` / `_COLOR`） → 03章 3.4節・3.5節（仕様書の変更は `aec80d2` に入っている）
- 2026-12-08 `d069da3` 大会の複製で、進行表の審判の指定も写す → 仕様書の変更なし（15章（未作成）に書く内容）
- 2026-12-08 `7c2839a` リーグの得点の空欄の列を、入力済みの列と同じ幅にする（表示だけ） → 仕様書の変更なし
- 2026-12-08 `a129d09` 大会の基本ゲーム数（`Tournament.default_match_games`、マイグレーション 0077）と、進行表 CSV のひな形の整理（見出し「対戦回」、通常 / 全列のひな形） → 02章 2.2節 Tournament の `default_match_games`、2.3節 RoundRobinMatch の `match_games`・`meeting_number`、14章（未作成）
- 2026-12-07 `4c600ff` 参加者 CSV の「選手1略称」「選手2略称」の列 → 04章 4.7節「CSV の取り込み直しで、枠の割り当てが外れる」の「今の動き」、14章（未作成）
- 2026-12-07 `475dfe6` 公開進行表の「コート別」タブ → 01章 1.2節「想定する規模と端末」、12章（未作成）

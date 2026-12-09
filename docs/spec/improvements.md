# 再構築するなら直したほうがよい点（Improvements）

今の実装を読んで見つけた、作り直すときに直したほうがよい点をまとめます。
今のコードを今すぐ直すためのリストではありません。現行コードの修正は `docs/review_followups.md` などで扱います。

## 分類

| 分類 | 例 |
|---|---|
| 設計 | 責務の置き場所、データの持ち方、整合性をDBで保証していない |
| 重複 | 同じ処理・同じ役割の画面が複数ある |
| 命名 | 名前と中身が合っていない、呼び方が揃っていない |
| レガシー | 使われていない列・画面・コード |
| セキュリティ | 認証・権限、GET での更新、入力の制限 |
| 性能 | クエリ数、ファイルサイズ、キャッシュ |

## 書き方

```markdown
### I1. （改善点の要約）

- 分類: 設計
- 関係する章: 02_data_model.md
- 現状: 何がどうなっているか（根拠 `path:行`）
- 問題・影響: 何が困るか
- 改善案: 再構築ではどうするか（案が複数あれば並べる。決められない場合は open_questions.md に質問を立てる）
```

## 一覧

### I1. リーグとトーナメントまわりの名前の揺れ（pair / roundrobin）

- 分類: 命名
- 関係する章: 01_overview.md「1.4 用語集」「呼び名の揺れ」、02_data_model.md
- 現状: 開発の初めの頃の呼び名が残っている（詳細は 01_overview.md「呼び名の揺れ」）。
  - リーグを roundrobin と呼んでいる: `RoundRobinMatch` / `RoundRobinMatchLeg`（`iscony/core/models.py:1367`, `:1529`）、`Schedule.round_robin_match`、テンプレート名、URL `/round-robin-match/…`、スナップショットの JSON のキー。
  - 枠・対戦する側を pair と呼んでいる: モデル名は `LeagueEntry` なのにテーブル名は `core_pair`（`:1170`）。`pair_code`、`pair1` / `pair2`（リーグ・トーナメントの両方の試合）、`pair1_games` / `pair2_games`、`GroupRanking.pair`、`TournamentEntry.source_pair`、`rr_pair1` / `rr_pair2`、URL `/pair/<id>/…`、CSV の英語の別名。
  - 画面では参加者（Participant）を「ペア」と呼ぶこともある。
- 問題・影響: 「pair」が出場枠（Participant）を指すのか、Stage の中の位置（枠）を指すのか、試合の片側を指すのかが、コードを読むだけでは分からない。リーグに league と roundrobin の2つの名前がある。
- 改善案（方針は決定済み、名前は未決定）:
  - **リーグは league に統一し、roundrobin は使わない。枠・対戦する側の名前に pair は使わない**（2026-12-03 の決定）。
  - 新しい名前は再構築の設計のときに決める。他の競技への拡張（open_questions.md Q1）と、リーグとトーナメントで試合を共通のテーブルにする案（I12）の影響を受けるため。いまの候補:

    | 今の名前 | 意味 | 候補 |
    |---|---|---|
    | `LeagueEntry`（`core_pair`）/ `TournamentEntry` | Stage の中の位置（枠） | `LeagueSlot` / `TournamentSlot`（CSV の「枠」の英語名はすでに `slot1_code`） |
    | `pair_code` | 枠コード | `slot_code` |
    | `pair1` / `pair2`、`pair1_games` / `pair2_games` | 試合の両側とそのスコア | `side1` / `side2`、`side1_score` / `side2_score` |
    | `RoundRobinMatch` / `RoundRobinMatchLeg` | リーグの試合・団体戦の各対戦 | `LeagueMatch` / `LeagueMatchBout`（leg の名前は I9 を参照） |
    | `round_robin_match`（Schedule） | 進行表に置いた試合 | `league_match`（I12 で共通の試合テーブルにするなら `match`） |
    | `GroupRanking.pair`、`source_pair` | 順位の対象の枠、リーグから来た元の枠 | `slot`、`source_slot` |

  - 出場枠（参加者）は `Participant`（または `Entry`）とし、「pair」とは呼ばない。画面の「ペア」という呼び方をどうするかは 11章で整理する。
  - 名前を変えると、古いバックアップ・スナップショットの JSON（モデル名・キー）と、CSV の英語の別名（`pair1` / `pair2`）の読み込みに変換が必要になる（15章・14章で扱う）。
  - 関連: [I9](#i9-legという名前が2つの別の意味で使われている)（leg の名前の二重の意味）

### I2. 審判を referee と呼んでいる

- 分類: 命名
- 関係する章: 01_overview.md「1.4 用語集」、09_schedule.md
- 現状: 各コートの審判を `Schedule.referee_participant`、`referee_source_*`、`referee_note` と呼んでいる（`iscony/core/models.py:2884-2908` 以下）。ソフトテニスでは、各コートの審判は umpire、referee は大会全体の審判長を指す（`docs/design_umpire_csv.md`）。新しく作った部分（CSV の `umpire_entry_code`）はすでに umpire を使っている。
- 問題・影響: 将来「審判長」を扱うときに名前がぶつかる。同じものに referee と umpire の2つの名前がある。
- 改善案: 再構築では、コートの審判は最初から `umpire_*` と呼ぶ。

### I3. 大会を新規作成する画面がない

- 分類: 設計
- 関係する章: 01_overview.md「1.3 運営の流れ」、11_screens.md
- 現状: アプリの画面には大会を新規作成するルートが無い。大会は Django 管理画面（`/isconyadm/`、`iscony/core/admin.py:70`）で作るか、既存の大会を複製する（`iscony/core/services/operations.py:131`）。
- 問題・影響: 大会を最初から作るには Django 管理画面を使う必要があり、運営者向けの導線になっていない。
- 改善案: 再構築では、大会の作成（コード・名前・日付・公開設定）をアプリの画面に入れ、画面だけで大会を作る流れ（`docs/manual_tournament_setup_flow.md`）の入口にする。

### I4. スコアシートと採点票の呼び名が混在

- 分類: 命名
- 関係する章: 01_overview.md「1.4 用語集」、13_output.md
- 現状: 画面の文言は「スコアシート」に揃っている（commit `4fc29c3`）。コードの docstring・コメントには「採点票」が残っている（例: `iscony/core/views/pdf.py:4`, `iscony/core/views/tournament.py:1388`）。コード上の名前は `score_sheet`、モデルは `ScoreSheetTemplate`。
- 問題・影響: 動作には影響しない。仕様書・コード・画面で呼び名が違うと、どの帳票の話かが読み手に伝わりにくい。
- 改善案: 再構築では、画面・仕様書・コメントの呼び名を「スコアシート」（コード上は `score_sheet`）に揃える。

### I5. Stage の方式とグループ・ブラケットの対応をDBで保証していない

- 分類: 設計
- 関係する章: 01_overview.md「1.5 設計原則」、02_data_model.md
- 現状: `Stage.stage_type` は league / tournament のどちらか（`iscony/core/models.py:491`）。しかし `Group.stage` と `TournamentBracket.stage` は、方式を問わずどの Stage も参照できる（`iscony/core/models.py:1086-1091`, `:1845-1850`）。アプリの Stage 追加画面は方式に合ったものだけを作る（`iscony/core/views/stage.py:1050`）が、Django 管理画面からは、リーグ Stage にブラケットを付けることもできる（TournamentBracketAdmin `iscony/core/admin.py:407-435`。GroupAdmin `:164-180` も同様にトーナメント Stage にリーグを付けられる。共通の確認 `iscony/core/draw_confirmation_admin.py:49-61` は組み合わせ確定だけを見る）。また `stage` は空（null）も許している。
- 問題・影響: 「1 Stage = 1競技方式」という原則が、画面の作り方だけで守られている。管理画面や将来の別経路でデータを作ると、リーグとトーナメントが混ざった Stage ができうる。
- 改善案: 再構築では、方式ごとの子テーブルの参照に、方式の一致を確かめる制約（モデルの `clean()` と保存時の確認、またはテーブル構造で表す）を入れる。`stage` を必須にする（open_questions.md Q3 の回答: Stage に属さないリーグ・ブラケットは扱わない）。

### I6. ソフトテニスに固定された前提がコードに散らばっている

- 分類: 設計
- 関係する章: 01_overview.md「1.1 システムの目的」、02_data_model.md、05_league.md、06_tournament.md、10_match_entry.md、13_output.md
- 現状: 他の競技への拡張を前提にする方針（open_questions.md Q1 の回答）に対して、次の箇所がソフトテニスを前提にしている。
  - スコアは「ゲーム数」の項目で持つ。`RoundRobinMatch` / `TournamentMatch` の `pair1_games` / `pair2_games`、`match_games`（既定値7、`iscony/core/models.py:1430`, `:2469`）。団体戦では同じ項目に星の数と総対戦数を入れて兼用している（02_data_model.md）
  - 勝ちに必要なゲーム数を `(match_games + 1) // 2` で決める（`winning_games`、`iscony/core/models.py:1491`）。スコアの検証もこれを前提にしている（`validate_game_score`、`iscony/core/validators.py:1`）
  - 参加者は選手2名を前提にした項目で持つ（`Participant.player1_name` / `player2_name`、`iscony/core/models.py:609`, `:613`）
  - スコアシートの背景PDFがソフトテニスの帳票（`iscony/core/static/core/pdf/gradingvote.pdf`, `gradingvote_2.pdf`）
  - 画面の名前（ロゴの代替テキスト「ソフトテニス大会管理」、`iscony/core/templates/core/base.html:2338`）
- 問題・影響: セット制・得点制・シングルス・3人以上の団体などの競技を扱うには、モデル・検証・画面・帳票をそれぞれ直す必要がある。
- 改善案: 再構築では、次のものを「競技ルール（スコア方式）」として切り出し、カテゴリ（または大会）ごとに選べるようにする。
  - スコアの持ち方（ゲーム数 / セットごとのゲーム数 / 得点）と勝敗の決め方
  - 1組の人数（1名 / 2名 / それ以上）
  - スコアシートの帳票
  - 具体的な対象競技と方式の範囲は 17_roadmap.md で整理する。2章以降で見つけた箇所はここに追記する。

### I7. スマホ・タブレット対応が画面ごとにばらばら

- 分類: 設計
- 関係する章: 01_overview.md「想定する規模と端末」、11_screens.md
- 現状: viewport の指定（`<meta name="viewport" …>`）を出しているのは、公開進行表・公開の大会トップ・進行マップだけ（`iscony/core/templates/core/public_schedule.html:4`, `tournament_detail.html:3`, `schedule_progress_map.html:2`）。管理側の画面は `base.html:5` の空のブロックのままで、スマホでは PC と同じ幅で縮小表示される。`base.html` には狭い画面向けのスタイル（`:1976`, `:2237`）があるが、viewport の指定がないためスマホでは効かない。ドラッグ&ドロップを使う画面は、どれもタップでの代わりの操作がある（01_overview.md 1.2節）。
- 問題・影響: 結果入力と本部の作業をスマホ・タブレットでも行いたい（open_questions.md Q2 の回答）のに、画面によって使える・使えないが分かれる。
- 改善案: 再構築では、全画面で viewport を指定し、レスポンシブを前提にする。今と同じく、ドラッグ&ドロップの操作には必ずタップでの代わりの操作を用意する。どの画面をスマホ・タブレットの対象にするか（結果入力・本部の当日操作など）は 11章で整理する。

### I8. 同点のときの勝者・敗者の扱いがモデルで決まっていない

- 分類: 設計
- 関係する章: 02_data_model.md「RoundRobinMatch」、05_league.md
- 現状: `RoundRobinMatch.winner()` / `loser()` は、同点のとき **どちらも** pair2 を返す（`iscony/core/models.py:1451-1475`）。同点のスコアは入力時の検証（`iscony/core/validators.py:34-35`）で登録できないので、通常は起きない。
- 問題・影響: 検証を通らない経路（管理画面、一括処理、将来の別の競技の方式）で同点が入ると、勝者と敗者が同じ枠になり、順位計算や進出が誤る。
- 改善案: 再構築では、勝敗はスコアから計算せず、トーナメントと同じく「勝者」を項目として持つか、同点のときは「勝者なし」を返すようにする。引き分けがある競技（Q1 の他競技への拡張）では、引き分けを正式な結果として扱う。

### I9. 「leg」という名前が2つの別の意味で使われている

- 分類: 命名
- 関係する章: 02_data_model.md「RoundRobinMatchLeg」「TournamentEntry」
- 現状: `RoundRobinMatchLeg` / `TournamentMatchLeg` の `leg_number` は「団体戦の中の何番目の対戦か」。`TournamentEntry.leg_number` / `Stage.leg_number_start` は「トーナメント表の通し番号（レッグ番号）」。
- 問題・影響: 同じ `leg_number` という名前で、まったく別のものを指している。
- 改善案: 再構築では、団体戦の各対戦は `bout`（または「第N戦」）、トーナメント表の通し番号は `line_number` などに分ける。

### I10. 一意であるべき値をDBの制約で守っていない

- 分類: 設計
- 関係する章: 02_data_model.md「2.9 保存時の副作用」「2.10 制約の一覧」
- 現状: 次の決まりは、保存処理や `clean()` だけで守っていて、DB の制約が無い。
  - `match_key` の大会内での一意（索引だけ。採番は既存のキーの最大値＋1で、同時に作ると重なりうる。`iscony/core/match_keys.py`）
  - LeagueEntry の `pair_code` の Stage 内での一意（`LeagueEntry.save()`、`iscony/core/models.py:1175-1194`）
  - `ScheduleBlock.result_input_default` が大会で1つ（`ScheduleBlock.save()`、`:1699-1710`）
  - AdvancementSource・Schedule の「どちらか一方」（`clean()` だけ。`save()` では確かめない）
- 問題・影響: 一括更新や同時操作、`clean()` を通らない保存で、決まりが破られたデータができうる。試合キーが重なると、QR / キー検索で試合を1つに決められない。`docs/review_followups.md` にも match_key の一意制約が未対応として挙がっている。
- 改善案: 再構築では、DB の一意制約・部分一意制約（例: `UNIQUE (tournament) WHERE result_input_default`）・CHECK 制約で守る。試合キーには大会ごとの採番用の行（またはシーケンス）を使う。

### I11. カテゴリへの参照を子のモデルが二重に持っている

- 分類: 設計
- 関係する章: 02_data_model.md「Group」「LeagueEntry」「TournamentBracket」
- 現状: `Group.category`、`TournamentBracket.category` は `stage.category` と、`LeagueEntry.category` は `group.category` と同じ値を持つ。
- 問題・影響: 値が食い違っても検出できない（例: グループを別のカテゴリの Stage に付け替えたとき）。
- 改善案: 再構築では、カテゴリは Stage からたどる。検索の速さのために残す場合は、整合を DB の制約か保存処理で保証する。

### I12. 「どちらか一方」の参照を null 可の外部キー2本で表している

- 分類: 設計
- 関係する章: 02_data_model.md「AdvancementSource」「Schedule」
- 現状: AdvancementSource の進出先（`target_league_entry` / `target_tournament_entry`）、Schedule の試合（`round_robin_match` / `tournament_match`）、団体戦の各対戦（`RoundRobinMatchLeg` / `TournamentMatchLeg`）が、リーグ用とトーナメント用の2本の参照、または2つのモデルに分かれている。
- 問題・影響: 「どちらか一方」を `clean()` だけで守っている（I10）。リーグとトーナメントで同じ処理を2回書くことになり、コードの重複が生まれやすい。
- 改善案: 再構築では、リーグの試合とトーナメントの試合に共通の「試合」（Match）テーブルを持ち、進行表・団体戦の各対戦・進出元はそれを参照する。または少なくとも CHECK 制約で「ちょうど一方」を保証する。

### I13. 使われていない、または役目を終えた項目が残っている

- 分類: レガシー
- 関係する章: 02_data_model.md
- 現状:
  - `Tournament.default_champion_display_mode` / `default_champion_text_layout`: 片山用・両山用に分ける前の旧項目。表示の決定には使っていない（`iscony/core/models.py:2033` 以下）。管理画面・複製・バックアップの変換だけが参照している。
  - `Participant.organization`: 旧来の所属。選手1に有効な所属の値（有効な項目の値）が無いときに、選手1の所属の代わりとしてだけ使う。選手2には使わない（`iscony/core/models.py:844-858`）。
  - `Participant.player1_name` / `player2_name`: 保存時に条件付きで `original_player*_name` に写していて、多くの場合は同じ値を二重に持つ（`:674-716`。当日の変更があるときは写さない）。
  - `MATCH_GAMES_CHOICES`（`:1354`）: どこからも使っていない。
  - `LeagueEntry.formal_organization`（`:1308-1312`）: 参加者がいればその所属を返すが、参加者がいないときの分岐は LeagueEntry に無い `source_pair` を探すので、常に空文字になる（使われない分岐）。
  - `Group.stage` / `TournamentBracket.stage` が null を許していること（`:1081-1086`, `:1844-1849`）と、null を扱うコード（`iscony/core/services/stage_setup.py:108`, `:138`, `:258`、`iscony/core/services/snapshots.py:561`）。Stage を導入したときの名残（open_questions.md Q3 の回答）。
- 問題・影響: どれが正しい項目かが読み手に分からない。
- 改善案: 再構築ではこれらを持たない。`stage` は必須にする。旧データの取り込み（バックアップの読み込み）で変換する。

### I14. 表示設定が大会とブラケットの列として並んでいる

- 分類: 設計
- 関係する章: 02_data_model.md「Tournament」「TournamentBracket」、13_output.md
- 現状: 表示の既定値が Tournament の列として17個（`default_*`）、ブラケットの上書きが TournamentBracket の列として9個、同じ選択肢を2か所で持っている。上書きの判定（`use_tournament_defaults` と `inherit`）は `effective_*` プロパティを1つずつ書いている（`iscony/core/models.py:1963` 以下）。
- 問題・影響: 表示設定を1つ増やすたびに、大会・ブラケット・プロパティ・ラベル・複製・バックアップのすべてに手を入れる必要がある。`use_tournament_defaults` と項目ごとの `inherit` の2つの仕組みで「継承」を表していて分かりにくい。
- 改善案: 再構築では、表示設定を「設定項目の定義」と「大会の値 / ブラケットの上書き値」に分け、継承は1つの仕組み（値が無ければ上の階層の値）にする。

### I15. 並び順の既定がないモデルがある

- 分類: 設計
- 関係する章: 02_data_model.md
- 現状: Category、Group、Court、TournamentBracket、TournamentEntry、TournamentMatch、RoundRobinMatch などに `Meta.ordering` が無く、画面ごとに `order_by` で並べている。`docs/review_followups.md` にも挙がっている。
- 問題・影響: 並べ方を指定し忘れると、DB の返す順（不定）で表示される。
- 改善案: 再構築では、表示順を持つモデルには既定の並び順を決める。

### I16. 進出元の指定と同じ形の項目を審判にも持っている

- 分類: 重複
- 関係する章: 02_data_model.md「Schedule」「AdvancementSource」、09_schedule.md
- 現状: Schedule の審判の進出元指定（`referee_source_type` / `_stage` / `_group` / `_rank` / `_match` / `_result`）は、AdvancementSource の `source_*` と同じ形の項目を別に持っている。削除時の扱いも、AdvancementSource は CASCADE、審判は SET_NULL と異なる。
- 問題・影響: 「Aリーグ1位」のような参照の解決やラベルの作り方が2か所に分かれる。
- 改善案: 再構築では、「順位 / 勝者・敗者への参照」を1つの共通の型（テーブル）にし、進出元と審判の両方から使う。

### I17. 抜け殻を本物の行と同じテーブルに持っている

- 分類: 設計
- 関係する章: 02_data_model.md「Schedule」、09_schedule.md
- 現状: 当日の移動で元の位置に残す「抜け殻」を、Schedule の行（`is_ghost=True`）として持っている。抜け殻を隠すために既定のマネージャーを差し替えている（`Schedule.objects` は抜け殻を除く、`all_objects` はすべて、`iscony/core/models.py:2830-2837`）。
- 問題・影響: `Schedule.objects` と `all_objects` の使い分けを誤ると、抜け殻が試合として数えられたり、逆に見えなくなったりする。抜け殻にも (schedule_block, court, order) の一意が効くため、移動の処理が複雑になる（`docs/design_day_of_schedule_move.md`）。
- 改善案: 再構築では、抜け殻は移動履歴（ScheduleMoveHistory）から表示時に作るか、別のテーブルに持つ。進行表の行と分ける。

### I18. 大会削除前の自動バックアップが、削除の経路によって効かない

- 分類: 設計
- 関係する章: 02_data_model.md「2.8 削除の連鎖」、15_backup_snapshot.md
- 現状: アプリの大会削除は `delete_tournament`（`iscony/core/services/operations.py:4189-4195`）の中でバックアップを取ってから消す。モデル（`Tournament`）やシグナルには同じ仕組みが無いので、Django 管理画面（`iscony/core/admin.py:70`）から大会を消すとバックアップは取られない。
- 問題・影響: 管理画面からの削除は元に戻せない。
- 改善案: 再構築では、削除を1つのサービスにまとめ、どの経路からでも必ずそこを通す（管理画面の削除もそのサービスを呼ぶ、または管理画面からの削除を禁止する）。

### I19. ファイルが大きすぎる

- 分類: 設計
- 関係する章: 03_architecture.md「3.2 層の構成と役割」「3.5 静的ファイルと本番への配置」
- 現状:
  - `iscony/core/tests.py` 40,851行、`iscony/core/views/dashboard.py` 4,604行、`iscony/core/services/operations.py` 4,165行、`iscony/core/models.py` 3,268行、`iscony/core/views/csv.py` 2,925行、`iscony/core/views/league.py` 2,386行。
  - `operations.py` には、リーグ・トーナメントの結果保存、順位計算、後続 Stage への反映、進行表、大会削除など、複数の領域が入っている。
  - 共通のスタイルの大部分（約2,300行）を `iscony/core/templates/core/base.html:15-2331` の `<style>` に直接書いている。画面ごとの JS も、多くはテンプレートに直接書いている。静的ファイルの置き方も揃っていない（JS の大半は `js/` の下だが、`day_addition.js` だけ外にある）。
- 問題・影響: 変更の影響範囲を追いにくい。同じ処理の重複に気づきにくい。CSS・JS がテンプレートに埋まっているので、ブラウザのキャッシュが効かず、ManifestStaticFilesStorage のハッシュによる更新管理の対象にもならない。
- 改善案: 再構築では、業務の領域（リーグ、トーナメント、進出、進行表、CSV、PDF、バックアップ）ごとにモジュールを分ける。テストも領域ごとのファイルにする。CSS・JS は静的ファイルにまとめる。

### I20. 業務処理と描画処理が views に残っている

- 分類: 設計
- 関係する章: 03_architecture.md「層の分け方の進み具合」
- 現状:
  - views の中で DB を直接更新している（`save` / `delete` / `create` / `update` などの呼び出しが `views/dashboard.py` に 39か所、`views/csv.py` に 33か所、`views/stage.py` に 24か所）。`transaction.atomic` を views で使っている箇所が 17、`select_for_update` が 2（`views/stage.py`）。CSV 取込の業務処理（`import_stage_slots` など）が `views/csv.py` にある。
  - PDF の生成（reportlab・pypdf）が `views/pdf.py` にある。
  - selectors が views を import している（`iscony/core/selectors/score_sheet_preprint.py:66` → `views/pdf.py` の `is_score_sheet_entry_printable`）。
  - `core.services` と `core.forms` は、古い import 先を残すため、中のモジュールを `*` で再公開している（`iscony/core/services/__init__.py:21-24`, `iscony/core/forms.py:8`）。どこで定義された関数かが import 文から分からない。
- 問題・影響: 同じ更新を画面以外（CSV、管理サイト、将来の API）から行うときに、ロックや検証を通し忘れる。[I18](#i18-大会削除前の自動バックアップが削除の経路によって効かない) も同じ種類の問題。
- 改善案: 再構築では、DB の更新はすべて業務処理の層（業務ごとのモジュール）を通す。画面の処理は、入力の受け取りと応答だけにする。PDF・CSV の生成は、画面の処理の外（出力用のモジュール）に置く。依存の向き（画面 → 業務処理・読み取り → データ）を守り、別の名前で再公開する入口は作らない。

### I21. 設定の既定値が開発向けで、本番向けの設定が揃っていない

- 分類: セキュリティ
- 関係する章: 03_architecture.md「3.4 設定値の一覧」、16_security.md
- 現状:
  - `settings.py` の既定値が開発向け（`SECRET_KEY` が固定値でリポジトリにある、`DEBUG = True`、`ALLOWED_HOSTS = []`、DB のパスワードなし。`iscony/config/settings.py:24-29`, `:87-97`）。本番は `local_settings.py` で上書きする前提。
  - HTTPS 向けの設定（Cookie の Secure、HSTS、`SECURE_PROXY_SSL_HEADER` など）は、見本にコメントで一部あるだけ（`iscony/config/local_settings.example.py:34-37`）。
  - `LOGGING` が未設定で、アプリもログを出していない。
  - 独自のエラー画面（404 / 500）がない。
  - `LANGUAGE_CODE = 'en-us'`（`iscony/config/settings.py:121`）なので、画面は日本語なのに、Django が出す文言（管理サイト、標準の入力エラーなど）は英語になる。
- 問題・影響: `local_settings.py` を置き忘れると、DEBUG が有効で秘密鍵が公開済みのまま動いてしまう。障害の調査に使えるログがない。
- 改善案: 再構築では、秘密鍵・デバッグ表示・ホスト名・DB の接続情報を環境変数などコードの外から読み、本番で必要な値が無ければ起動しないようにする（開発用の値は開発環境の設定にだけ置く）。HTTPS 向けのセキュリティ設定、ログ、日本語のエラー画面を最初から用意する。フレームワークが出す文言も日本語にする（Django で作る場合の例: `LANGUAGE_CODE = 'ja'`）。

### I22. テストのときだけログイン必須を切る判定を、コマンドライン引数で行っている

- 分類: 設計
- 関係する章: 03_architecture.md「ミドルウェア」「3.6 テストの構成」
- 現状: `ISCONY_LOGIN_REQUIRED = sys.argv[1:2] != ["test"]`（`iscony/config/settings.py:144`）。`manage.py test` で起動したときだけログイン必須が切れる。ほとんどのテストはログインせずに画面を開いている。
- 問題・影響: 設定がコマンドの名前に依存している（別の方法でテストを動かすと挙動が変わる）。テストの大半がログインなしの状態を前提にしているので、ログイン必須の状態での動きを確かめるテストが少ない。
- 改善案: 再構築では、ログイン必須は常に有効にし、テストはログインした利用者で画面を開く（テストの共通の準備でログインしておく）。

### I23. ログイン必須のミドルウェアが、足番号のキャッシュも受け持っている

- 分類: 設計
- 関係する章: 03_architecture.md「ミドルウェア」、06_tournament.md
- 現状: `IsconyLoginRequiredMiddleware` が、ログインの確認に加えて、足番号の判定キャッシュ（`ContextVar`）の範囲も作っている（`iscony/core/middleware.py:10-18`）。
- 問題・影響: 役割の違う2つの処理が1つのクラスにある。ログインの仕組みを差し替えると、足番号のキャッシュも消えてしまう。
- 改善案: 再構築では、リクエストの間だけ使うキャッシュは、認証とは別の仕組みにする（例: 画面の処理が使う集計オブジェクトに持たせる。Django で作る場合は別のミドルウェアにする）。

### I24. 役目を終えたファイルが残っている

- 分類: レガシー
- 関係する章: 03_architecture.md「3.2」「3.5」
- 現状:
  - `iscony/core/static/core/pdf/gradingvote_2.pdf` は、コードとテンプレートから参照されていない。ただし大会のスコアシート設定（`ScoreSheetTemplate.base_pdf_path`）で DB から指定されている可能性はある。
  - 管理コマンド `backfill_advancement_source_stage`（`iscony/core/management/commands/backfill_advancement_source_stage.py`）は、項目を追加したときの一度きりの移行用に見える（【推測】）。
  - `iscony/config/settings.py:79-86` に SQLite の設定がコメントで残っている。
- 問題・影響: 使っているかどうかを毎回調べる手間がかかる。
- 改善案: 再構築では持ち込まない。`gradingvote_2.pdf` は、本番の DB の `base_pdf_path` を確かめてから判断する。

### I25. 既定のテスト実行で動かないテストがある

- 分類: 設計
- 関係する章: 03_architecture.md「3.6 テストの構成」
- 現状: テストのファイル名が `*_tests.py` と `test_*.py` の2通りある。Django の既定は `test*.py` だけを見つけるので、`*_tests.py` は `iscony/core/tests.py` の末尾で import したものだけが動く。import し忘れた次の 55件は、`manage.py test core` では動かない。
  - `champion_svg_tests.py`（11件）、`public_feedback_link_tests.py`（14件）、`public_qr_pdf_tests.py`（19件）、`static_manifest_tests.py`（2件）
  - `schedule_move_tests.py` の `UnassignedPieceCodeTests`、`public_schedule_mobile_tests.py` の `PublicScheduleMapTests`
  - 調査時（2026-12-03）にモジュールを指定して動かすと、55件とも通った。
- 問題・影響: テストを書いても、壊れたことに気づけない。
- 改善案: 再構築では、テストのファイルの置き場所と名前の付け方を1つに揃え、既定の実行方法ですべてのテストが見つかるようにする（Django で作る場合の例: `tests/` パッケージにまとめ、ファイル名を `test_*.py` に揃える）。
- 補足: これは今のコードでも起きている問題です。現行コードを直す場合は `docs/review_followups.md` 側で扱います。

### I26. 行ロックとトランザクションの掛け方が、処理ごとにまちまち

- 分類: 設計
- 関係する章: 03_architecture.md「同時操作」、08_locks_and_integrity.md
- 現状: 多くの更新処理は `transaction.atomic` の中で `select_for_update` を使うが、そうでない処理もある。
  - 範囲移動（`move_schedule_range`、`move_schedule_range_to_block`）は、状態の確認（呼出済・試合中などなら移動できない）と移動先の最後の順番の読み取りを、トランザクションの前に行ロックなしで行う（`iscony/core/services/operations.py:2356-2371`, `:2480-2497`）。部品の `move_schedule` も、状態の確認はトランザクションの外（`:2049-2071`）。当日の試合移動（`move_schedule_with_ghost`）は、大会の行をロックしてから確認する。
  - 進行の状態を保存する `update_schedule_status`（`iscony/core/views/dashboard.py:2313-2365`）は、トランザクションも行ロックもなく、行の全部の項目を `save()` で書き戻す。移動と同時に動くと、古い位置を書き戻すか、一意の制約（`iscony/core/models.py:2941-2945`）に当たってエラーになる。
  - （2026-12-04 対応済、commit `46029c0`）順位の再計算（`update_group_ranking`、`iscony/core/services/operations.py:2861`）には、以前はトランザクションも行ロックもなかった。同じグループのスコアを同時に保存すると、集計から片方の結果が抜けたり、全試合が終わっても順位が空欄のままになったりすることがあった。今は関数の中でトランザクションを始め、集計の前にグループの行をロックする（`:2866-2868`）。
  - トランザクションを views で始めている箇所もある（[I20](#i20-業務処理と描画処理が-views-に残っている)）。
  - 同じ操作がロックを取る経路と取らない経路に分かれているので、どの操作が守られているかをコードを読まないと判断できない。
- 問題・影響: 確認してから更新するまでの間に、ほかの人が状態を変えられる（例: 範囲移動の確認の直後に試合が「呼出済」になる）。今のコードでは、確認と更新が同じリクエストの中で数ミリ秒の差なので起きる確率は低いが、同じ種類の隙間が今後の機能追加で広がりやすい。
- 改善案: 再構築では、更新の入口（業務処理の公開関数）ごとに「1つのトランザクションで、確認の前に対象の行をロックする」を決まりにする。順位の再計算のような内部の処理は、トランザクションの中でしか呼べないようにする。

### I27. 配置の例がリポジトリにない

- 分類: 設計
- 関係する章: 03_architecture.md「3.5 静的ファイルと本番への配置」
- 現状: 本番への配置の手順や設定の見本は、`iscony/config/local_settings.example.py` のコメント（秘密鍵、DEBUG、ホスト名、DB、静的ファイルの出力先、HTTPS のときの Cookie の設定）だけ。依存ライブラリを入れる、マイグレーションを流す、静的ファイルを集める、再起動する、という流れはどこにも書いていない。今の本番環境は、Claude Code と一緒に整えたときの作業記録があるだけ（リポジトリの外）。
- 問題・影響: 新しい環境に配置するとき、手順（特に静的ファイルを集める手順。忘れると 500 エラーになる）を作業記録から探す必要がある。
- 改善案: 本番環境は固定しない（[Q5](open_questions.md#q5-本番環境の構成と仕様書に書く範囲)）。そのうえで、配置の **例**（必要な手順の流れと、設定の見本）を README などに置く。特定の Web サーバーの設定は、例の1つとして書く。


### I28. 画面で番号の重複を確かめず、500 エラーになる

- 分類: 設計
- 関係する章: 04_participants.md「4.7 作る・変える・消す経路の比較」
- 現状: 参加者の追加・編集のフォーム（`ParticipantForm`、`iscony/core/form_defs/setup.py:290-`）は、項目に `category` を含まない。Django のフォームは、項目に無い列を含む一意の制約（`(category, entry_code)`、`iscony/core/models.py:953-956`）を確かめないので、同じカテゴリの既存の番号で追加・編集すると、保存のときに DB の一意の制約に当たって 500 エラーになる（2026-12-04 に動作確認済み）。当日の追加は、自分で重複を確かめている（`iscony/core/services/day_addition.py:69`）。
- 問題・影響: 入力ミスで、何が悪いかが分からないエラーの画面になる。これは今のコードでも起きている問題。
- 改善案: 再構築では、番号の重複を入力のチェックとして確かめ、入力欄のエラーとして知らせる。どの経路でも同じチェックを使う（[I30](#i30-参加者を作る変える経路ごとにチェックと保存のしかたが違う)）。

### I29. 参加者 CSV の取り込み直しが、参加者を消して作り直す

- 分類: 設計
- 関係する章: 04_participants.md「CSV の取り込み直しで、枠の割り当てが外れる」、14_csv.md
- 現状: 参加者 CSV の取込は、CSV に出てくるカテゴリの参加者を全部消して作り直す（`iscony/core/views/csv.py:1222`）。枠（LeagueEntry / TournamentEntry）と審判の直接指定の参加者への参照は SET_NULL なので、取り込み直すと枠の割り当てが全部外れる（後の Stage に反映済みの参加者も外れる）。止めるのは、組み合わせ確定をした Stage か、結果が入力された Stage に割り付けた参加者がいる場合（`:1167-1192`。結果入力のガードは 2026-12-04 に追加。それまでは結果が空の枠に付いたまま残っていた）。結果入力前・未確定の Stage では、取り込む前に外れる枠の数を確認として出す（2026-12-05 から。それまでは黙って外れていた）。名簿を CSV で書き出す機能も無いので、取り込み直すには手元の CSV を使うしかない。
- 問題・影響: 名前の誤字を CSV で直そうとして取り込み直すと、組み合わせが外れ、枠への割り当てをやり直す必要がある。今のコードでは、結果が入った Stage があれば止まり、結果が入る前なら外れる枠の数を確認として出すので、黙って失われることは無くなった（2026-12-04・05）。ただし、確認で「取り込む」を選べば組み合わせは外れる。参加者を作り直す仕組みそのものは残っている。
- 改善案: 再構築では、Q10 の回答（C）に従う。結果が入った Stage に割り付けた参加者がいれば取り込みを止め、結果が入る前なら外れる枠の数を示して確認してから取り込む。取り込み直しは組み合わせを作る前の名簿の入れ直しに使い、組み合わせを作った後の誤字の修正は名簿の画面で行う（[Q10](open_questions.md#q10-参加者-csv-を取り込み直したときに枠の割り当てをどうするか)）。名簿の CSV 書き出しも用意する。

### I30. 参加者を作る・変える経路ごとに、チェックと保存のしかたが違う

- 分類: 重複
- 関係する章: 04_participants.md「4.7 作る・変える・消す経路の比較」「4.8 整合性のまとめ」
- 現状: 参加者を作る・変える経路（画面の追加・編集、当日の選手変更、CSV 取込、大会の複製、当日の追加、管理サイト）が、それぞれ自分でチェックと保存をしている。
  - 選手2: どの経路も空を許す（画面の追加・編集は 2026-12-04 から）。ただし「選手2の氏名が空なのに選手2の所属がある」を止めるのは準備側の画面だけ（当日の追加（`iscony/core/views/day_addition.py:29`、`iscony/core/views/tournament_day_addition.py:24`）には無い）。「選手2の氏名が空なのに選手2の略称がある」を止めるのは CSV 取込だけ（2026-12-07 から。画面の追加・編集・当日の追加には無い）。
  - 番号の重複: 当日の追加だけ事前に確かめる（[I28](#i28-画面で番号の重複を確かめず500-エラーになる)）。
  - 空の値: CSV は番号・名前が空の行も作る。
  - 全角と半角: どの経路も揃えない（「１」と「1」は別の番号）。
  - トランザクション: CSV・複製・当日の追加は1つのトランザクションで保存する。画面の追加・編集・当日の選手変更は、参加者と所属の値を別々に保存する（`iscony/core/views/dashboard.py:727-733`, `:814-820`, `:934-954`）。
- 問題・影響: 経路によって通る値が違うので、データの質が経路に左右される。経路を足すたびに同じチェックを書き足す必要がある。
- 改善案: 再構築では、参加者の作成・変更を1つの業務処理にまとめ、すべての経路がそれを通す。チェック（必須、重複、空白・全角と半角の揃え方）とトランザクションをそこで決める。

### I31. 所属の値を保存する処理が、経路ごとに違う

- 分類: 重複
- 関係する章: 04_participants.md「所属の値の保存の違い」「4.4 当日の選手変更」
- 現状:
  - 画面（`iscony/core/services/participants.py:85-129`）と CSV（`iscony/core/views/csv.py:138-206`）で、別々の処理が所属の値を保存する。空の値の扱い、選手2が空のときに選手1の値を写すか、「・」「/」で分けるかが違う。項目を作る処理も2つある（`services/participants.py:42-53`, `views/csv.py:119-135`）。`docs/review_followups.md` にも挙がっている。
  - 当日の選手変更（`services/participants.py:170-195`）は、値の行が無いと `original_value` が空の行を作り、変更を解除しても残る。通常の編集で元の所属を空にしたときも、当日の所属がある行は `original_value` が空のまま残す（`services/participants.py:117-124`。2026-12-04 から。当日の変更を消さないため）。旧来の列にしか所属が無い参加者では、これで選手1の所属が表示されなくなる（2026-12-04 に動作確認済み）。
- 問題・影響: 同じ入力でも、画面と CSV で保存される所属が違う。空の行が残ると、「所属が無い」と「空の所属がある」の区別がつかなくなる。
- 改善案: 再構築では、所属の値の保存を1つにまとめる。「選手2の所属が空のとき」の決まり（選手1と同じとみなすか、空のままか）を1つに決める。当日の変更の値は、登録した値の行とは別に持つか、行が無いときは作らない。

### I32. 正式名と略称の決め方が揃っていない

- 分類: 設計
- 関係する章: 04_participants.md「4.3 所属」
- 現状: 正式な所属は「有効な項目のうち、並び順が先頭の値」（`iscony/core/models.py:812-850`）、略称は「コードが `org2` の値」（`:882-899`）で決まる。項目の有効・無効と並び順は管理サイトで変えられるので、`org1` を無効にすると、正式名として略称が出る（2026-12-04 に動作確認済み）。項目の見出し・並び順・有効と無効を変える画面はアプリに無い。
- 問題・影響: 項目の設定を変えると、意図しない値が正式名として出る。
- 改善案: 再構築では、所属の項目に「役割」（正式名、略称、その他）を持たせ、正式名も略称も役割で決める。項目の設定は大会の設定の画面で変えられるようにする。

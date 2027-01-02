# 2. データモデル

この章では、iscony のデータの持ち方を、ER図・項目・制約・削除時の動き・保存時の副作用に分けてまとめます。
業務ルール（順位の決め方、勝ち上がりなど）は 4〜10章に書き、この章では「どのデータがどこにあるか」に絞ります。

- 調査の基準: commit `2f7d8d9`。モデルはすべて `iscony/core/models.py` にあります。この章で行番号だけを書いたもの（例: `:593`）は、このファイルの行番号です。
- 項目の一覧は、Django のモデル定義（`_meta`）から取り出して確認しました（DB には接続していません）。
- マイグレーションは `0001`〜`0087` の87本（2027-01-02。0086はカテゴリ印刷設定、0087は公開アクセス統計。`iscony/core/migrations/`。0087の開発用DBへの適用は本作業の対象外）。

## 2.1 全体像

【実装済】モデルは34個（2027-01-02 に公開アクセス統計の2モデルを追加）。すべて `core` アプリにあり、ユーザーは Django 標準の `User` を使っています（独自のユーザーモデルは無い）。

大きく次の領域に分かれます。

| 領域 | モデル | 節 |
|---|---|---|
| 大会・カテゴリ・参加者 | Tournament, TournamentColor, ScoreSheetTemplate, Category, Participant, TournamentOrganizationField, ParticipantOrganizationValue | 2.2 |
| Stage・リーグ | Stage, Group, LeagueEntry, RoundRobinMatch, RoundRobinMatchLeg, GroupRanking | 2.3 |
| トーナメント | TournamentBracket, TournamentEntry, TournamentMatch, TournamentMatchLeg | 2.4 |
| 進出元 | AdvancementSource | 2.5 |
| 日程 | Court, ScheduleBlock, Schedule, ScheduleMoveHistory, ScheduleReplacementHistory | 2.6 |
| 利用者の状態 | UserAccountState, HqWorker | 2.7 |
| 運用（復元） | OperationSnapshot, TournamentBackup | 2.7 |
| 公開アクセス統計 | PublicAccessCount, PublicAccessDevice | 2.7 |
| 当日の変更の記録 | DayChangeSession, DayChangeRecord, DayChangeEntry, DayChangeDiscardedMatch, DayChangeNewMatch | 2.7 |

主なモデルの親子関係（項目は省略）:

```mermaid
erDiagram
    User |o--o{ Tournament : "所有 PROTECT"
    User |o--o{ TournamentBackup : "所有 PROTECT"
    User ||--o| UserAccountState : "初回パスワード変更 CASCADE"
    Tournament ||--o{ Category : "カテゴリ"
    Tournament ||--o{ Court : "コート"
    Tournament ||--o{ ScheduleBlock : "日程区分"
    Tournament ||--o{ TournamentColor : "色"
    Tournament ||--o{ TournamentOrganizationField : "所属の項目"
    Tournament ||--o{ OperationSnapshot : "スナップショット"
    Tournament |o--o{ TournamentBackup : "バックアップ"
    Tournament ||--o{ DayChangeSession : "当日の変更中"
    Tournament ||--o{ PublicAccessCount : "公開アクセス回数"
    Tournament ||--o{ PublicAccessDevice : "日別の端末の目安"
    Category ||--o{ Participant : "参加者"
    Category ||--o{ Stage : "Stage"
    Stage ||--o{ DayChangeRecord : "当日の変更の記録"
    Stage |o--o{ Group : "リーグ（stage は null可）"
    Stage |o--o{ TournamentBracket : "ブラケット（stage は null可）"
    Stage |o--o{ Stage : "進出元のStage"
    Group ||--o{ LeagueEntry : "枠"
    Group ||--o{ RoundRobinMatch : "対戦"
    TournamentBracket ||--o{ TournamentEntry : "枠"
    TournamentBracket ||--o{ TournamentMatch : "試合"
    Participant |o--o{ LeagueEntry : "入る"
    Participant |o--o{ TournamentEntry : "入る"
    LeagueEntry |o--o| AdvancementSource : "進出先"
    TournamentEntry |o--o| AdvancementSource : "進出先"
    ScheduleBlock ||--o{ Schedule : "試合の配置"
    Court ||--o{ Schedule : "試合の配置"
    RoundRobinMatch |o--o{ Schedule : "配置される"
    TournamentMatch |o--o{ Schedule : "配置される"
```

読み方:

- 【実装済】1つの大会の中で、カテゴリ → Stage → リーグ（Group）またはブラケット（TournamentBracket）→ 枠と試合、と下りていく木構造になっている。
- 【実装済】参加者（Participant）は枠（LeagueEntry / TournamentEntry）に「入る」だけで、枠とは別のデータ。枠には、参加者の代わりに進出元（AdvancementSource、例: 「Aリーグ1位」）を置ける。
- 【実装済】進行表（Schedule）は、日程区分・コート・試合順の組に、リーグかトーナメントの試合を1つ置いたもの。
- 【実装済】すべての主キーは自動採番の整数（`BigAutoField`）。

## 2.2 大会・カテゴリ・参加者

```mermaid
erDiagram
    ScoreSheetTemplate |o--o{ Tournament : "使う"
    Tournament ||--o{ TournamentColor : "colors"
    Tournament ||--o{ Category : ""
    TournamentColor |o--o{ Category : "色"
    Tournament ||--o{ TournamentOrganizationField : "organization_fields"
    Category ||--o{ Participant : ""
    Participant ||--o{ ParticipantOrganizationValue : "organization_values"
    TournamentOrganizationField ||--o{ ParticipantOrganizationValue : "participant_values"

    Tournament {
        string code UK "英大文字に変換"
        string name
        date start_date
        bool is_public
        string public_token UK
        string organization_display_mode
        string feedback_form_url
    }
    Category {
        string name "大会内で一意"
        string public_token UK
        string scoring_mode "individual / star"
        string star_entry_mode
    }
    Participant {
        string entry_code "カテゴリ内で一意"
        string player1_name
        string player2_name
        string current_player1_name "当日の変更"
        bool has_day_player_change
    }
    ParticipantOrganizationValue {
        int player_no "1 / 2"
        string original_value
        string current_value "当日の変更"
    }
```

### Tournament（大会、`:67`）

| 項目 | 型 | 説明 | 状態 |
|---|---|---|---|
| `owner` | → User（PROTECT）・null/blank可 | 所有者1人。0084。逆参照 owned_tournaments | 【実装済】 |
| `code` | 文字列(20)・一意 | 大会コード。URL に使う。保存時に英大文字にする（`:356-362`）。作成・複製・復活の新コードはフォームとサービスで英大文字・数字・_・- の1〜20文字に制限（strip().upper()後）。モデルのvalidatorsは変更しない | 【実装済】 |
| `name` | 文字列(100) | 大会名。作成・複製では同じ所有者内だけ重複確認（DBの一意制約はない） | 【実装済】 |
| `start_date` | 日付・空可 | 開始日 | 【実装済】 |
| `is_public` | 真偽（既定 true） | 一般公開中か。false の大会は公開画面に出ない。大会一覧からの新規作成では明示的にfalseを指定 | 【実装済】 |
| `public_token` | 文字列(32)・一意 | 公開URL用のトークン。空なら保存時に `secrets.token_urlsafe(16)` で作る（`:365-369`） | 【実装済】 |
| `public_qr_comment` | テキスト(500) | 公開QRシートに印刷するコメント | 【実装済】 |
| `public_qr_show_url` | 真偽（既定 true） | 公開QRシートにURLを印刷するか | 【実装済】 |
| `feedback_form_url` | URL(500) | 公開画面に出す意見フォームのURL | 【実装済】 |
| `organization_display_mode` | 選択（formal / abbreviation） | 所属を正式名で出すか略称で出すか | 【実装済】 |
| `score_sheet_template` | → ScoreSheetTemplate（SET_NULL） | 使うスコアシートの帳票 | 【実装済】 |
| `score_sheet_print_match_code` | 真偽（既定 true） | スコアシートに試合コードを印刷するか | 【実装済】 |
| `score_sheet_print_match_key` | 真偽（既定 true） | 大会設定「スコアシートにQRと検索キーを印字する」。外すと右上のQRコードと検索キーをまとめて印字しない（0083） | 【実装済】 |
| `default_match_games` | 整数（既定7） | 基本ゲーム数。新しく作る試合（Stage 作成画面・Stage 枠 CSV・当日の追加で既存の試合が無いとき）のゲーム数。3〜9 の奇数（大会の設定画面で確かめる）。変えても作成済みの試合は変わらない。星取方式（団体戦）のカテゴリには使わず、対戦数3を既定にする（`iscony/core/services/match_defaults.py`）。2026-12-08 追加（マイグレーション 0077）。→ `docs/design_default_match_games.md` | 【実装済】 |
| `public_notice` | 文字列（複数行、既定は空） | 一般向けのお知らせ（例「テスト運用中のシステムです。…必ず張り出しでご確認ください。」）。空でなければ、公開トップ・公開進行表・公開の結果画面の見出しの下に、赤系の注意書きとして出す（改行はそのまま。HTML は効かない。`iscony/core/templates/core/_public_notice.html`）。本部の画面と、専用の印刷画面・PDF には出さない（公開画面をブラウザで印刷すると出る。印刷で隠す指定は無い）。大会の設定画面で書く（前後の空白は取る）。複製で写し、バックアップに含む。2026-12-09 追加（マイグレーション 0078） | 【実装済】 |
| `default_*`（17項目） | 選択・文字列 | 表示の既定値。下の表を参照 | 【実装済】（一部はレガシー） |
| `created_at` | 日時 | 作成日時 | 【実装済】 |

【実装済】表示の既定値（`default_*`）。ブラケットごとの設定（2.4節）が「継承」のとき、この値が使われます。表の項目はすべてコードにあります（`:247-353`）。

| 項目 | 選択肢（既定値を太字） | 対象 |
|---|---|---|
| `default_league_entry_display_mode` | **short_org_2line**, one_line, name_org_2line, player_rows | リーグ表の参加者表示 |
| `default_tournament_entry_display_mode` | 同上 | トーナメント表の参加者表示 |
| `default_tournament_reflected_entry_code_mode` | **entry_code**, slot_label | 進出した枠に出す番号 |
| `default_tournament_layout_type` | **single**, split | 片山 / 両山 |
| `default_single_champion_display_mode` / `default_split_champion_display_mode` | **auto**, horizontal_1line, vertical_1line, none | 優勝者表示（片山用 / 両山用） |
| `default_single_champion_text_layout` / `default_split_champion_text_layout` | **auto**, short_org_2line, one_line, name_org_2line, player_rows | 優勝者の文字の組み方 |
| `default_champion_display_mode` / `default_champion_text_layout` | 上と同じ | 旧項目（下記） |
| `default_tournament_score_display_mode` | **loser**, both, none | スコアの表示 |
| `default_tournament_row_gap_density` | **standard**, compact, compact2, minimum | 行の詰め具合 |
| `default_tournament_score_anchor_clearance` | loose, **standard**, tight, none | スコアと線の間隔 |
| `default_tournament_match_code_clearance` | **standard**, tight, tighter, minimum | 試合コードの間隔 |
| `default_tournament_match_code_font_size` | **standard**, small, smaller, minimum | 試合コードの文字の大きさ |
| `default_tournament_score_color` | `#RRGGBB`（既定 `#D32F2F`） | トーナメントの勝者スコアの色 |
| `default_league_score_color_mode` | colored, **none** | リーグのスコアに色を付けるか |

- 【実装済】大会を作ると、`post_save` シグナルで色のパレット（TournamentColor）を作る（`iscony/core/color_signals.py`、`iscony/core/apps.py:8`）。fixture の読み込み（`raw=True`）のときは作らない。
- 【推測】`default_champion_display_mode` / `default_champion_text_layout` は、片山用・両山用に分ける前の旧項目。根拠: ブラケットの実際の表示を決める処理（`get_effective_champion_display_mode`、`:2033`）は `default_single_*` / `default_split_*` を読み、旧項目を読まない。旧項目を参照しているのは、Django 管理画面（`iscony/core/admin.py:82-97`）、大会の複製（`iscony/core/services/operations.py:145`, `:150`）、バックアップの旧形式からの変換（`iscony/core/services/backups.py:291`）だけ。→ [I13](improvements.md#i13-使われていないまたは役目を終えた項目が残っている)
- 表示の既定値が大会の列として17個並んでいることについて → [I14](improvements.md#i14-表示設定が大会とブラケットの列として並んでいる)

### TournamentColor（大会の色、`:382`）

| 項目 | 型 | 説明 | 状態 |
|---|---|---|---|
| `tournament` | → Tournament（CASCADE、`colors`） | | 【実装済】 |
| `color` | `#rrggbb`（正規表現で検証） | 色 | 【実装済】 |
| `display_order` | 整数 | 並び順。並びは `display_order`, `id` | 【実装済】 |

カテゴリの色分けに使います（進行マップなど、13章）。

### ScoreSheetTemplate（スコアシートの帳票、`:40`）

| 項目 | 型 | 説明 | 状態 |
|---|---|---|---|
| `name` | 文字列(100) | 帳票名 | 【実装済】 |
| `position_key` | 文字列(50、既定 `standard`) | 印字位置の定義を選ぶキー | 【実装済】 |
| `use_base_pdf` | 真偽（既定 true） | 背景PDFに重ねて印字するか | 【実装済】 |
| `base_pdf_path` | 文字列(255) | 背景PDFのパス | 【実装済】 |

- 【実装済】マイグレーション `0082_seed_score_sheet_templates` で、id 1「罫線あり（黒）」（`standard`、`gradingvote.pdf` を背景）と id 2「プレ印刷」（`ptrn2`、背景なし）を初期データとして入れる。既存の id は上書きしない。
- 【一部実装】帳票の管理
  - できていること: 帳票の登録は Django 管理画面（`iscony/core/admin.py:595`）、大会ごとの選択は大会設定画面（`iscony/core/templates/core/tournament_settings.html:478`）。PDF出力で `position_key` / `use_base_pdf` / `base_pdf_path` を読む（`iscony/core/views/pdf.py:549-579`）。
  - 足りないこと: 印字位置そのものはコード（`iscony/core/constants.py`）にあり、画面から変えられない。帳票のアップロード・項目の配置を画面で行う機能は未実装（出典: `TODO.md:139-150`）。

### Category（カテゴリ、`:395`）

| 項目 | 型 | 説明 | 状態 |
|---|---|---|---|
| `tournament` | → Tournament（CASCADE） | | 【実装済】 |
| `name` | 文字列(50) | カテゴリ名。大会内で一意（`unique_together`） | 【実装済】 |
| `public_token` | 文字列(32)・一意 | 公開URL用。空なら保存時に `"c_" + token_urlsafe(12)` で作る（`:463-474`） | 【実装済】 |
| `display_order` | 整数 | 並び順 | 【実装済】 |
| `color` | → TournamentColor（SET_NULL） | カテゴリの色。同じ大会の色でなければならない（`clean()`、`:456-461`） | 【実装済】 |
| `scoring_mode` | 選択（**individual** 個人戦 / star 団体戦(星取)） | スコアの付け方 | 【実装済】 |
| `print_paper` | 選択（A4 / A3、既定A4） | 印刷用紙。印刷画面で変更時に保存（0086） | 【実装済】 |
| `print_orientation` | 選択（portrait / landscape、既定portrait） | 印刷の向き。単独・まとめ印刷で共用（0086） | 【実装済】 |
| `star_entry_mode` | 選択（**summary** 集計のみ / detailed 各戦タップ） | 団体戦の入力方法 | 【実装済】 |

- 【実装済】並び順（`Meta.ordering`）は指定していない。画面ごとに `order_by` で並べている。→ 並び順の指定がないモデルについては [I15](improvements.md#i15-並び順の既定がないモデルがある)
- 【実装済】カテゴリの追加・編集の画面（`CategoryForm`、`iscony/core/form_defs/setup.py`）では、項目名を「カテゴリ名」「表示順」「スコアの付け方」「団体戦の入力方法」「色」と出す。「団体戦の入力方法」には「団体戦(星取)のときだけ使います。」の説明を付ける。モデルには日本語名（`verbose_name`）を付けていないので、フォーム側で指定している（2026-12-18。それまでは英語の自動名が出ていた）。

### Participant（参加者 = 出場枠、`:593`）

| 項目 | 型 | 説明 | 状態 |
|---|---|---|---|
| `category` | → Category（CASCADE） | | 【実装済】 |
| `entry_code` | 文字列(20) | 番号（抽選番号）。カテゴリ内で一意（`unique_together`、`:953-956`） | 【実装済】 |
| `player1_name` / `player2_name` | 文字列(100) | 選手名。`player1_name` は必須。`player2_name` は空可（シングルス。2026-12-04、マイグレーション 0076） | 【実装済】 |
| `original_player1_name` / `original_player2_name` | 文字列(100) | 当日の変更前の選手名 | 【実装済】 |
| `original_player1_short_name` / `original_player2_short_name` | 文字列(100) | 当日の変更前の略名 | 【実装済】 |
| `current_player1_name` / `current_player2_name` | 文字列(100)・null可 | 当日に変更した選手名。null は「変更なし」 | 【実装済】 |
| `current_player1_short_name` / `current_player2_short_name` | 文字列(100)・null可 | 当日に変更した略名 | 【実装済】 |
| `has_day_player_change` | 真偽 | 当日の選手変更があるか | 【実装済】 |
| `organization` | 文字列(100) | 旧来の所属（1つの文字列）。選手1に有効な所属の値（有効な項目の値）が1つも無いとき、選手1の所属の代わりに使う。選手2には使わない（`:845-858`） | 【実装済】（レガシー） |
| `display_order` | 整数 | 名簿の並び順。並びは `display_order`, `entry_code` | 【実装済】 |

- 【実装済】保存時に、`player*_name` を `original_player*_name` に写す。写すのは、`original_*` が空のとき、または当日の変更が無く、選手名を保存するとき（`save()`、`:679-721`）。当日の変更があり、`original_*` がすでにあるときは写さない。
- 【実装済】表示用の値は計算で出す（プロパティ）。
  - `effective_player*_name`: 当日の変更があれば `current_*`、なければ元の名前
  - `effective_player*_short_name`（`:768-810`）: 当日の変更があり `current_player*_short_name` が null でなければ、それを使う（空文字なら、変更後の名前の全文）。当日の変更があり、当日の名前だけを入れた（当日の略称は null）ときは、当日の名前の最初の語（元の略称は使わない。2026-12-06 から、Q7）。そうでなければ `original_player*_short_name`、それも空なら名前の最初の語（`_fallback_short_name`、`:723-728`）。詳細は 4章
  - 所属: `effective_organization_values`（`:812`）、`player_organization_display`（`:882`、正式名 / 略称の切り替え）など。詳細は 4章
- 【推測】`player*_name` と `original_player*_name` は、多くの場合同じ値を二重に持っている。根拠: `save()` で条件付きで写しているため（当日の変更があるときは写さない）。当日の変更を入れた後の互換のために残した、と読める。→ [I13](improvements.md#i13-使われていないまたは役目を終えた項目が残っている)
- 【実装済】選手は1名（シングルス、`player2_name` が空）か2名。3名以上は持てない。→ 他競技への拡張について [I6](improvements.md#i6-ソフトテニスに固定された前提がコードに散らばっている)

### TournamentOrganizationField / ParticipantOrganizationValue（所属の項目と値、`:971` / `:1010`）

所属を「所属1」「所属2（略称）」のように、大会ごとに項目を決めて持つ仕組みです。

| モデル | 項目 | 説明 | 状態 |
|---|---|---|---|
| TournamentOrganizationField | `tournament`（CASCADE、`organization_fields`）, `code`(20), `label`(100), `display_order`, `is_active` | 大会ごとの所属の項目。(tournament, code) で一意。既定の並びは `display_order`, `code`（`:1001-1004`） | 【実装済】 |
| ParticipantOrganizationValue | `participant`（CASCADE、`organization_values`）, `player_no`(1 / 2), `field`（CASCADE）, `original_value`(255), `current_value`(255・null可) | 参加者の選手ごと・項目ごとの所属の値。(participant, player_no, field) で一意。`current_value` が null なら変更なし。既定の並びは `participant_id`, `player_no`, 項目の `display_order`, 項目の `code`（`:1054-1059`） | 【実装済】 |

- 【実装済】略称の表示は、コードが `org2` の項目を略称として使う（`player_organization_display`、`:882`）。詳細は 4章。
- 【推測】項目のコード `org2` を略称として決め打ちしている。→ [I13](improvements.md#i13-使われていないまたは役目を終えた項目が残っている) ではなく 4章で詳しく確認する（open_questions は 4章で必要なら立てる）

## 2.3 Stage・リーグ

```mermaid
erDiagram
    Category ||--o{ Stage : ""
    Stage |o--o{ Stage : "advancement_source_stage"
    Stage |o--o{ Group : "stage（null可）"
    Category ||--o{ Group : ""
    Group ||--o{ LeagueEntry : ""
    Category ||--o{ LeagueEntry : "重複"
    Participant |o--o{ LeagueEntry : "participant"
    Group ||--o{ RoundRobinMatch : ""
    LeagueEntry ||--o{ RoundRobinMatch : "pair1 / pair2"
    RoundRobinMatch ||--o{ RoundRobinMatchLeg : "legs（団体戦）"
    Group ||--o{ GroupRanking : ""
    LeagueEntry ||--o{ GroupRanking : "pair"

    Stage {
        string stage_type "league / tournament"
        string code "空なら STG{n}"
        string name
        int leg_number_start
        datetime draw_confirmed_at "組み合わせ確定"
    }
    Group {
        string name
        int planned_slot_count
        text hq_comment
    }
    LeagueEntry {
        string pair_code "Stage内で一意"
        bool retired
        bool added_on_day
    }
    RoundRobinMatch {
        int meeting_number
        bool counts_for_ranking
        string result_type "normal / retirement"
        string match_key
        int pair1_games
        int pair2_games
        int match_games "既定7"
        bool completed
    }
    GroupRanking {
        int wins
        int losses
        int games_won
        int games_lost
        int game_diff
        int rank "null可"
    }
```

### Stage（`:484`）

| 項目 | 型 | 説明 | 状態 |
|---|---|---|---|
| `category` | → Category（CASCADE） | | 【実装済】 |
| `stage_type` | 選択（league / tournament） | 競技方式。必須 | 【実装済】 |
| `code` | 文字列(50) | Stage コード。空なら保存時に `STG1`, `STG2`… の空いている番号を付ける（`:558-568`） | 【実装済】 |
| `name` | 文字列(100) | Stage 名 | 【実装済】 |
| `display_order` | 整数 | 並び順。並びは `display_order`, `name` | 【実装済】 |
| `advancement_source_stage` | → Stage（自己参照、CASCADE、`advancement_target_stages`）・null可 | 進出元の Stage（この Stage の枠に、どの Stage の結果が入るか） | 【実装済】 |
| `leg_number_start` | 正の整数（既定1、1以上） | トーナメントのレッグ番号の開始値 | 【実装済】 |
| `show_leg_numbers` | 真偽（既定 true） | レッグ番号を表示するか | 【実装済】 |
| `print_columns` | PositiveSmallIntegerField（1〜6、既定3） | リーグ印刷で1行に並べる数。Min/MaxValueValidatorとAPIで範囲を確認（0086） | 【実装済】 |
| `print_continue` | 真偽（既定false） | 上のStageに続けて印刷。印刷対象の先頭では使わない（0086） | 【実装済】 |
| `draw_confirmed_at` | 日時・null可 | 組み合わせ確定の日時。null なら未確定 | 【実装済】 |

- 【実装済】(category, name) と (category, code) がそれぞれ一意。重複時のエラーメッセージを日本語にしている（`unique_error_message`、`:544-556`）。
- 【実装済】`leg_number_start` を変えて保存すると、行ロック（`select_for_update`）をかけたうえで、その Stage の全 TournamentEntry の `leg_number` を差分だけずらす（`:570-581`）。
- 【実装済】`advancement_source_stage` が CASCADE なので、**進出元の Stage を消すと、それを進出元にしている後の Stage も消える**。→ 削除の連鎖は 2.8節
- 【一部実装】1 Stage = 1競技方式（1章 1.5節を参照）。モデルでは保証していない。→ [I5](improvements.md#i5-stage-の方式とグループブラケットの対応をdbで保証していない)

### Group（リーグ、`:1075`）

| 項目 | 型 | 説明 | 状態 |
|---|---|---|---|
| `category` | → Category（CASCADE） | | 【実装済】 |
| `stage` | → Stage（CASCADE）・**null可** | 所属する Stage | 【実装済】 |
| `name` | 文字列(50) | リーグ名（例: A） | 【実装済】 |
| `display_order` | 整数 | 並び順 | 【実装済】 |
| `planned_slot_count` | 正の整数・null可 | 予定の枠数（グループごとのサイズ） | 【実装済】 |
| `hq_comment` | テキスト | 本部コメント（横断表示・公開結果・印刷に出す） | 【実装済】 |

- 【実装済】(category, stage, name) で一意。
- 【実装済】`stage` が null のグループを扱うコードが残っている（`iscony/core/services/stage_setup.py:106`, `:136`、`iscony/core/services/snapshots.py:561`（ブラケット側））。
- 【未実装】再構築では `stage` を必須にし、Stage に属さないリーグ・ブラケットは扱わない（[Q3](open_questions.md#q3-stage-に属さないリーグブラケットstage-が-nullを今も扱う必要があるか) の回答、2026-12-03。null を許しているのは Stage を導入したときの名残）。→ [I13](improvements.md#i13-使われていないまたは役目を終えた項目が残っている)
  - 古いバックアップに stage が null のデータがあった場合の読み込み時の扱いは、15章で確認する。
- 【実装済】`category` は `stage.category` と同じ値を二重に持っている。→ [I11](improvements.md#i11-カテゴリへの参照を子のモデルが二重に持っている)
- 【実装済】並び順（`Meta.ordering`）の指定がない。→ [I15](improvements.md#i15-並び順の既定がないモデルがある)

### LeagueEntry（リーグの枠、`:1119`、テーブル名 `core_pair`）

| 項目 | 型 | 説明 | 状態 |
|---|---|---|---|
| `group` | → Group（CASCADE） | | 【実装済】 |
| `category` | → Category（CASCADE） | `group.category` と同じ値 | 【実装済】 |
| `participant` | → Participant（SET_NULL）・null可 | 枠に入っている参加者。null なら空き、または進出元待ち | 【実装済】 |
| `pair_code` | 文字列(20) | 枠コード。保存時に英大文字にする | 【実装済】 |
| `display_order` | 整数 | リーグ内の並び順。並びは `display_order`, `pair_code` | 【実装済】 |
| `retired` / `retired_reason` | 真偽 / 文字列(200) | 棄権したか、その理由 | 【実装済】 |
| `added_on_day` | 真偽 | 当日の追加で作った枠か | 【実装済】 |
| `added_on_day_participant` | → Participant（SET_NULL、逆参照なし） | 当日の追加で入れた参加者（取り消し用） | 【実装済】 |

- 【実装済】(group, pair_code) で一意（DB の制約）。
- 【実装済】さらに、**同じ Stage の中で** `pair_code` が重ならないことを `save()` で確かめ、重なれば `ValidationError` を出す（`:1175-1194`）。これは DB の制約ではないので、`save()` を通らない一括更新（`update()` など）では守られない。→ [I10](improvements.md#i10-一意であるべき値をdbの制約で守っていない)
- 【実装済】表示名（`display_name`、`:1208-1223`）は、参加者 → 進出元のラベル → 「未定」の順に決める。所属（`display_organization`、`:1328-1333`）は、参加者がいなければ空文字。
- 【実装済】`formal_organization`（`:1321-1325`）は、参加者がいないとき `source_pair` を探すが、LeagueEntry には `source_pair` という項目が無いので常に空文字を返す。TournamentEntry の同名のプロパティ（`:2354-2358`）を写したものと読める。→ [I13](improvements.md#i13-使われていないまたは役目を終えた項目が残っている)
- 【実装済】`slot_label` は保存項目ではなく、`pair_code`（空なら `display_order`）を返すプロパティ（`:1202-1206`）。

### RoundRobinMatch（リーグの対戦、`:1367`）

| 項目 | 型 | 説明 | 状態 |
|---|---|---|---|
| `group` | → Group（CASCADE） | | 【実装済】 |
| `pair1` / `pair2` | → LeagueEntry（CASCADE、`rr_pair1` / `rr_pair2`） | 対戦する枠 | 【実装済】 |
| `meeting_number` | 正の整数（既定1、1以上） | 同じ組み合わせの何回目の対戦か。2以上は追加試合。進行表 CSV の見出しは「対戦回」（旧見出し「何回目」も読める）。取込画面の通常のひな形には無く、全列版のひな形（`?columns=full`）と進行表 CSV の書き出しにだけ出る（`iscony/core/csv_headers.py` の `template=False`、2026-12-08 から） | 【実装済】 |
| `counts_for_ranking` | 真偽（既定 true） | 順位計算に入れるか | 【実装済】 |
| `note` | 文字列(200) | メモ | 【実装済】 |
| `result_type` | 選択（**normal** / retirement） | 結果の種類（通常 / 棄権） | 【実装済】 |
| `match_key` | 文字列(20)・索引あり（一意ではない） | 試合キー | 【実装済】 |
| `pair1_games` / `pair2_games` | 整数・null可 | 取ったゲーム数。null は未入力。**団体戦では勝った対戦の数（星の数）を入れる** | 【実装済】 |
| `match_games` | 整数（既定7） | 試合のゲーム数（7ゲームマッチなど）。**団体戦では総対戦数**（Stage 作成画面では「対戦数」と表示、`iscony/core/form_defs/setup.py:267`）。新しい Stage・グループの試合を作るときの既定値は大会の基本ゲーム数（`Tournament.default_match_games`。Stage 作成画面では初期値で、変えられる。星取方式は3。`match_defaults.default_match_games`）。当日の追加と追加試合は、同じグループ・ブラケットの既存の試合の値を引き継ぐ（追加試合で既存の試合が無いときは、大会の値ではなく7。`iscony/core/services/operations.py:1785-1795`）。試合ごとに変えるのは進行表 CSV の「ゲーム数」（空欄なら今の値を残す。リーグも 2026-12-08 から）。2026-12-18 から、値があり今の値と違うときは、個人戦は3〜9の奇数、団体戦は1以上の奇数を確かめる。今の値と同じなら範囲・奇数は確かめず、古い値6なども再取込できる。正の整数の確認は従来どおり行い、エラーが1行でもあれば全件取り込まない（`import_schedule`、`iscony/core/views/csv.py:2676-2689`）。Stage 枠 CSV ではゲーム数を指定できない（値があるとエラー。2026-12-08 から。それまではトーナメントにだけ反映され、リーグには反映されていなかった） | 【実装済】 |
| `completed` | 真偽 | 結果が確定したか | 【実装済】 |
| `created_at` | 日時 | 作成日時 | 【実装済】 |

- 【実装済】(group, pair1, pair2, meeting_number) で一意。
- 【実装済】`winning_games()` は `(match_games + 1) // 2`（`:1491`）。7ゲームマッチなら4ゲーム先取。→ [I6](improvements.md#i6-ソフトテニスに固定された前提がコードに散らばっている)
- 【実装済】`winner()` / `loser()`（`:1451`, `:1464`）はスコアが未入力なら None。**同点のときは、どちらも pair2 を返す**。同点のスコアは入力時の検証（`validate_game_score`、`iscony/core/validators.py:34-35`）で登録できないので、通常は起きない。→ [I8](improvements.md#i8-同点のときの勝者敗者の扱いがモデルで決まっていない)
- 【実装済】モジュールの先頭に `MATCH_GAMES_CHOICES`（5 / 7 / 9 ゲーム、`:1357`）が定義されているが、どの項目でも使っていない。`match_games` は自由な整数。→ [I13](improvements.md#i13-使われていないまたは役目を終えた項目が残っている)
- 【実装済】試合キーは保存時に自動で付ける（2.9節）。

### RoundRobinMatchLeg（団体戦の各対戦、`:1529`）

| 項目 | 型 | 説明 | 状態 |
|---|---|---|---|
| `match` | → RoundRobinMatch（CASCADE、`legs`） | | 【一部実装】 |
| `leg_number` | 正の小整数 | 何番目の対戦か。(match, leg_number) で一意 | 【一部実装】 |
| `winner_side` | 選択（pair1 / pair2） | その対戦の勝者側 | 【一部実装】 |

- 【一部実装】団体戦（星取）の各対戦の勝敗を持つ。
  - できていること: 「詳細入力（各戦タップ）」のときに、各対戦の勝者側を保存する（10章）。
  - 足りないこと: 各対戦に出た選手・オーダーは持たない（出典: `docs/design_team_competition.md`）。
- 「leg」という名前が、トーナメントのレッグ番号（`TournamentEntry.leg_number`）と別の意味で使われている。→ [I9](improvements.md#i9-legという名前が2つの別の意味で使われている)

### GroupRanking（リーグの順位、`:1562`）

| 項目 | 型 | 説明 | 状態 |
|---|---|---|---|
| `group` | → Group（CASCADE） | | 【実装済】 |
| `pair` | → LeagueEntry（CASCADE） | (group, pair) で一意 | 【実装済】 |
| `wins` / `losses` | 整数 | 勝数・敗数 | 【実装済】 |
| `games_won` / `games_lost` / `game_diff` | 整数 | 取得ゲーム・失ゲーム・得失差（リーグ全体） | 【実装済】 |
| `rank` | 整数・null可 | 順位。決まらないときは null | 【実装済】 |

- 【実装済】順位計算（`update_group_ranking`、`iscony/core/services/operations.py:2861`）が結果を書き込む。`games_won` などもここで計算して保存し（`operations.py:2953-2964`）、リーグ表に表示している（`iscony/core/templates/core/_round_robin_tie_row.html:31-33`）。
- 【実装済】計算し直したときの `rank` の決まり方（`operations.py:2922-2951`）:
  - 計算で順位が決まらないとき（試合が残っている、または同率が解けない）は、手で入れた順位があっても `rank=None` で上書きする。
  - 計算で順位が決まったときは、`reset_rank=True` なら計算の順位、そうでなければ手で入れた順位があればそれを残す。
  - 同率が解けずに本部が手で入れた順位も、計算し直すと消える。これは意図どおりの動き。得失ゲーム数が変われば同率の判定も変わるので、結果が変わったら本部が決め直す（[Q4](open_questions.md#q4-同率で本部が手で入れた順位が計算し直しで消える) の回答）。再構築でも引き継ぐ。順位の決め方の詳細は 5章。
- 【推測】集計値を保存しているのは、表示のたびに計算しないため（キャッシュの役割）。根拠: 計算元の試合結果から毎回求められる値を、計算時に保存している。

## 2.4 トーナメント

```mermaid
erDiagram
    Stage |o--o{ TournamentBracket : "stage（null可）"
    Category ||--o{ TournamentBracket : ""
    TournamentBracket ||--o{ TournamentEntry : ""
    TournamentBracket ||--o{ TournamentMatch : ""
    Participant |o--o{ TournamentEntry : "participant"
    LeagueEntry |o--o{ TournamentEntry : "source_pair"
    TournamentEntry |o--o{ TournamentMatch : "pair1 / pair2 / winner"
    TournamentMatch |o--o{ TournamentMatch : "next_match"
    TournamentMatch ||--o{ TournamentMatchLeg : "legs（団体戦）"

    TournamentBracket {
        string name
        bool use_tournament_defaults
        string layout_type "inherit / single / split"
        int svg_split_count "1か2のべき乗"
        text hq_comment
    }
    TournamentEntry {
        string pair_code "ブラケット内で一意"
        int display_order "ブラケット内で一意"
        int leg_number
        int leg_branch "2以上"
        int start_round
        bool added_on_day
    }
    TournamentMatch {
        int round_number
        int match_number
        string match_code "M{n} / S{n}"
        string match_label
        int pair1_games
        int pair2_games
        int match_games "既定7"
        string result_type
        string match_key
        string next_slot "pair1 / pair2"
    }
```

### TournamentBracket（ブラケット、`:1729`）

| 項目 | 型 | 説明 | 状態 |
|---|---|---|---|
| `category` | → Category（CASCADE） | | 【実装済】 |
| `stage` | → Stage（CASCADE）・**null可** | 所属する Stage。null を許すのは Stage 導入前の名残で、再構築では必須にする（[Q3](open_questions.md#q3-stage-に属さないリーグブラケットstage-が-nullを今も扱う必要があるか) の回答） | 【実装済】 |
| `name` | 文字列(100) | ブラケット名。(category, stage, name) で一意 | 【実装済】 |
| `display_order` | 整数 | 並び順 | 【実装済】 |
| `hq_comment` | テキスト | 本部コメント | 【実装済】 |
| `use_tournament_defaults` | 真偽（既定 true） | 表示を大会の既定値に任せるか | 【実装済】 |
| 表示の上書き9項目 | 選択（既定 `inherit`） | `layout_type`, `score_display_mode`, `row_gap_density`, `score_anchor_clearance`, `match_code_clearance`, `match_code_font_size`, `champion_display_mode`, `champion_text_layout`, `entry_display_mode`。選択肢は大会の `default_*` に `inherit` を足したもの | 【実装済】 |
| `svg_split_count` | 正の整数（既定1） | トーナメント表のSVGを何枚に分けるか。1か2のべき乗（`validate_power_of_two`、`:29-34`） | 【実装済】 |

- 【実装済】`use_tournament_defaults` が true のまま保存すると、上書き9項目をすべて `inherit` に戻す（`save()`、`:1933-1948`）。
- 【実装済】実際に使う値は `effective_*` プロパティで決める。`use_tournament_defaults` が true か、項目が `inherit` なら大会の `default_*` を使う。優勝者表示は、実際の片山 / 両山に応じて `default_single_*` / `default_split_*` を選ぶ（`:2030-2043`）。
- 【実装済】`save()` は `layout_type` を `LAYOUT_INHERIT`、他の8項目を `ENTRY_DISPLAY_INHERIT` に戻している（`:1935-1943`）。どちらも文字列 `"inherit"` なので動作は同じ。
- 【実装済】`category` は `stage.category` と二重。→ [I11](improvements.md#i11-カテゴリへの参照を子のモデルが二重に持っている)

### TournamentEntry（トーナメントの枠、`:2138`）

| 項目 | 型 | 説明 | 状態 |
|---|---|---|---|
| `bracket` | → TournamentBracket（CASCADE） | | 【実装済】 |
| `participant` | → Participant（SET_NULL）・null可 | 枠に入っている参加者 | 【実装済】 |
| `source_pair` | → LeagueEntry（SET_NULL）・null可 | リーグの枠から来た場合のその枠 | 【実装済】 |
| `pair_code` | 文字列(20) | 枠コード。(bracket, pair_code) で一意 | 【実装済】 |
| `display_order` | 整数 | ブラケット内の位置。(bracket, display_order) で一意 | 【実装済】 |
| `start_round` | 正の整数・null可 | 何回戦から出るか（不規則なトーナメント用、6章） | 【実装済】 |
| `leg_number` | 正の整数（既定1） | レッグ番号（組み合わせ表の通し番号） | 【実装済】 |
| `leg_branch` | 正の整数・null可（2以上） | 当日の追加で付ける枝番（「12の2」の2） | 【実装済】 |
| `added_on_day` / `added_on_day_participant` | 真偽 / → Participant（SET_NULL） | 当日の追加で作った枠か、そのとき入れた参加者 | 【実装済】 |

- 【実装済】`leg_number` を指定せずに新しく作ると、保存時に Stage（Stage が無ければブラケット）に行ロックをかけ、`max(leg_number_start, 今の最大値 + 1)` を付ける（`__init__` と `save()`、`:2143-2165`）。指定した場合（当日の追加・複製・復元）はそのまま使う。
- 【実装済】`leg_number_label` は `"12"` または `"12の2"`（`:2168-2171`）。
- 【実装済】表示名は、参加者 → `source_pair` → 進出元のラベル → 「未定」の順に決める。所属（`display_organization`、`:2361-2368`）は、参加者 → `source_pair` の順で、どちらも無ければ空文字。
- 【実装済】`slot_label` は `pair_code`（空なら `display_order`）を返すプロパティ（`:2388-2392`）。

### TournamentMatch（トーナメントの試合、`:2401`）

| 項目 | 型 | 説明 | 状態 |
|---|---|---|---|
| `bracket` | → TournamentBracket（CASCADE） | | 【実装済】 |
| `round_number` / `match_number` | 整数 | 何回戦の何試合目か。(bracket, round_number, match_number) で一意 | 【実装済】 |
| `match_code` | 文字列(50) | 試合コード（`M{n}` / `S{n}`）。(bracket, match_code) で一意 | 【実装済】 |
| `match_label` | 文字列(50) | 表示用のラベル | 【実装済】 |
| `pair1` / `pair2` | → TournamentEntry（SET_NULL）・null可 | 対戦する枠。勝ち上がりで後から入る | 【実装済】 |
| `winner` | → TournamentEntry（SET_NULL）・null可 | 勝者 | 【実装済】 |
| `pair1_games` / `pair2_games` | 整数・null可 | 取ったゲーム数。団体戦では星の数 | 【実装済】 |
| `match_games` | 整数（既定7） | 試合のゲーム数。団体戦では総対戦数。作るときの値と CSV での変え方は RoundRobinMatch と同じ | 【実装済】 |
| `result_type` | 選択（**normal** / retirement） | 結果の種類 | 【実装済】 |
| `match_key` | 文字列(20)・索引あり（一意ではない） | 試合キー | 【実装済】 |
| `next_match` | → TournamentMatch（自己参照、SET_NULL）・null可 | 勝者が進む次の試合。null なら決勝 | 【実装済】 |
| `next_slot` | 選択（pair1 / pair2） | 次の試合のどちら側に入るか | 【実装済】 |

- 【実装済】`is_empty_seed_match`: 試合コードが `S` で始まり、両方の枠が空の試合（内部の通過用の試合）。
- 【実装済】`is_double_retirement_result`: 棄権・勝者なし・0-0 のとき（両者棄権）（`:2561-2571`）。
- 【実装済】`retired_entry`: 棄権の試合で、勝者でない側（`:2572-2588`）。
- 【実装済】RoundRobinMatch と違い、勝者を `winner` 項目として保存している（リーグは `winner()` で毎回計算）。勝ち上がりの処理は 6章。

### TournamentMatchLeg（団体戦の各対戦、`:2591`）

RoundRobinMatchLeg と同じ構造です（`match` → TournamentMatch、`leg_number`、`winner_side`）。状態も同じく【一部実装】。

## 2.5 進出元

```mermaid
erDiagram
    AdvancementSource |o--o| LeagueEntry : "target_league_entry"
    AdvancementSource |o--o| TournamentEntry : "target_tournament_entry"
    AdvancementSource }o--o| Stage : "source_stage"
    AdvancementSource }o--o| Group : "source_group（リーグ順位）"
    AdvancementSource }o--o| TournamentMatch : "source_match（勝者 / 敗者）"

    AdvancementSource {
        string source_type "league_rank / tournament_result"
        int source_rank
        string source_result "winner / loser"
    }
```

### AdvancementSource（進出元、`:2626`）

| 項目 | 型 | 説明 | 状態 |
|---|---|---|---|
| `target_league_entry` | 1対1 → LeagueEntry（CASCADE、`advancement_source`）・null可 | 進出先がリーグの枠のとき | 【実装済】 |
| `target_tournament_entry` | 1対1 → TournamentEntry（CASCADE、`advancement_source`）・null可 | 進出先がトーナメントの枠のとき | 【実装済】 |
| `source_type` | 選択（league_rank / tournament_result） | 進出元の種類 | 【実装済】 |
| `source_stage` | → Stage（CASCADE）・null可 | 進出元の Stage | 【実装済】 |
| `source_group` / `source_rank` | → Group（CASCADE）・null可 / 整数・null可 | 「どのリーグの何位」。リーグ順位のときに使う | 【実装済】 |
| `source_match` / `source_result` | → TournamentMatch（CASCADE）・null可 / 選択（winner / loser）・空文字可 | 「どの試合の勝者 / 敗者」。トーナメント結果のときに使う | 【実装済】 |

- 【実装済】`clean()`（`:2697-2729`）で確かめること:
  - 進出先はリーグの枠かトーナメントの枠の **どちらか一方**
  - リーグ順位なら `source_group` と `source_rank` が必要
  - トーナメント結果なら `source_match` と `source_result` が必要。内部の通過用の試合は指定できない
- 【実装済】`save()` は上書きしていないので、`clean()` はフォームや `full_clean()` を通したときだけ働く。→ [I10](improvements.md#i10-一意であるべき値をdbの制約で守っていない)
- 【実装済】`label`（`:2796`）: 「A－1位」や「[ブラケット名][試合ラベル]勝者」の形の表示名。ブラケット名は、決勝のとき、または Stage にブラケットが2つ以上あるときだけ付ける。
- 【実装済】進出元（source_*）を消すと、進出元の定義も消える（CASCADE）。進出先の枠そのものは残る。ただし、すでに反映済みの参加者（枠の `participant`、トーナメントなら `source_pair` も）は別の項目として保存されていて（`iscony/core/services/operations.py:1181-1200`）、CASCADE では消えない。消すかどうかは削除の処理側で決める（8章で確認する）。
- 2つの null 可の1対1で「どちらか一方」を表している点 → [I12](improvements.md#i12-どちらか一方の参照を-null-可の外部キー2本で表している)

## 2.6 日程

```mermaid
erDiagram
    Tournament ||--o{ Court : ""
    Tournament ||--o{ ScheduleBlock : ""
    ScheduleBlock ||--o{ Schedule : ""
    Court ||--o{ Schedule : ""
    RoundRobinMatch |o--o{ Schedule : "round_robin_match"
    TournamentMatch |o--o{ Schedule : "tournament_match"
    Schedule |o--o{ Schedule : "ghost_of（抜け殻）"
    Participant |o--o{ Schedule : "referee_participant"
    Schedule ||--o{ ScheduleMoveHistory : "move_histories"
    User |o--o{ ScheduleMoveHistory : "created_by"
    Schedule ||--o{ ScheduleReplacementHistory : "replacement_histories"
    RoundRobinMatch ||--o{ ScheduleReplacementHistory : "original_match（必須）"
    RoundRobinMatch |o--o{ ScheduleReplacementHistory : "replacement_match（null可）"

    Court {
        string name
        int display_order
    }
    ScheduleBlock {
        string name "大会内で一意"
        bool result_input_visible
        bool result_input_selectable
        bool result_input_default "大会で1つ"
    }
    Schedule {
        int order "区分・コート内で一意"
        bool is_ghost
        bool called
        bool started
        bool finished
        string referee_source_type
    }
```

### Court（コート、`:1617`）

| 項目 | 型 | 説明 | 状態 |
|---|---|---|---|
| `tournament` | → Tournament（CASCADE） | | 【実装済】 |
| `name` | 文字列(50) | コート名。**一意の制約は無い** | 【実装済】 |
| `display_order` | 整数 | 並び順 | 【実装済】 |

- 【実装済】`display_order_from_name`（`:1634-1648`）: 名前が数字だけ（全角可、NFKC で正規化）なら、その数を並び順として返す。
- 【実装済】並び順（`Meta.ordering`）の指定がない。→ [I15](improvements.md#i15-並び順の既定がないモデルがある)

### ScheduleBlock（日程区分、`:1658`）

| 項目 | 型 | 説明 | 状態 |
|---|---|---|---|
| `tournament` | → Tournament（CASCADE） | | 【実装済】 |
| `name` | 文字列(100) | 区分名。(tournament, name) で一意 | 【実装済】 |
| `display_order` | 整数 | 並び順。並びは `display_order`, `id` | 【実装済】 |
| `result_input_visible` | 真偽（既定 true） | 試合選択の画面に出すか | 【実装済】 |
| `result_input_selectable` | 真偽（既定 true） | 試合選択で選べるか | 【実装済】 |
| `result_input_default` | 真偽 | 試合選択で最初に選ばれている区分か | 【実装済】 |

- 【実装済】`get_default()`（`:1699-1710`）: 「本日程」という区分を探し、無ければ作る。
- 【実装済】`result_input_default` を true で保存すると、同じ大会の他の区分を false にする（`:1712-1723`）。DB の制約ではなく、保存処理で「大会に1つ」を保っている。

### Schedule（進行表の1試合、`:2880`）

| 項目 | 型 | 説明 | 状態 |
|---|---|---|---|
| `schedule_block` | → ScheduleBlock（CASCADE） | 日程区分 | 【実装済】 |
| `court` | → Court（CASCADE） | コート | 【実装済】 |
| `order` | 整数 | 第何試合か。(schedule_block, court, order) で一意。既定の並びは `court`, `order`（`:2992-2995`） | 【実装済】 |
| `round_robin_match` / `tournament_match` | → 各試合（CASCADE）・null可 | 置いた試合（どちらか一方） | 【実装済】 |
| `called` / `started` / `finished` | 真偽 | 呼出・開始・終了 | 【実装済】 |
| `is_ghost` / `ghost_of` | 真偽 / → Schedule（自己参照、CASCADE、`ghosts`） | 当日の移動で元の位置に残す「抜け殻」と、その移動先 | 【実装済】 |
| `referee_participant` | → Participant（SET_NULL、`refereed_schedules`） | 審判（参加者を直接指定） | 【実装済】 |
| `referee_source_type` / `_stage` / `_group` / `_rank` / `_match` / `_result` | 選択・→ 各モデル（SET_NULL） | 審判（「Aリーグ1位」のような進出元で指定） | 【実装済】 |
| `referee_note` | 文字列(100) | 審判のメモ | 【実装済】 |

- 【実装済】マネージャーが2つある（`:2875-2884`）。`Schedule.objects` は抜け殻（`is_ghost=True`）を除いた行だけを返す。`Schedule.all_objects` はすべて返す。関連からたどるときの既定（`base_manager_name`）は `all_objects`。
- 【実装済】`clean()`（`:2997-3041`）で確かめること:
  - 日程区分とコートが同じ大会のもの
  - 抜け殻は試合を持たず、`ghost_of` が必須で、進行状態・審判を持たない
  - 抜け殻でなければ、リーグかトーナメントの試合の **どちらか一方** を持つ
  - 審判は直接指定か進出元指定の一方だけ
  - 直接指定の `referee_participant` はコートと同じ大会の参加者でなければ `Schedule.clean()` が ValidationError を返す（マイグレーション不要）
- 【実装済】`save()` は日程区分が空なら「本日程」を入れる（`:3043-3051`）。`clean()` は呼ばない。
- 【実装済】`is_locked_for_move`（`:3085`）: 呼出・開始・終了のどれかが true か、スコアが入っていれば、移動できない。
- 【実装済】試合を消すと、その試合を置いた行も消える（CASCADE）。
- 審判を `referee` と呼んでいる → [I2](improvements.md#i2-審判を-referee-と呼んでいる)。進出元の指定が AdvancementSource と同じ形の項目を別に持っている → [I16](improvements.md#i16-進出元の指定と同じ形の項目を審判にも持っている)。抜け殻を同じテーブルに持っている → [I17](improvements.md#i17-抜け殻を本物の行と同じテーブルに持っている)

### ScheduleMoveHistory（当日の移動の履歴、`:3130`）

| 項目 | 型 | 説明 | 状態 |
|---|---|---|---|
| `tournament` | → Tournament（CASCADE） | | 【実装済】 |
| `schedule` | → Schedule（CASCADE、`move_histories`） | 移動した行 | 【実装済】 |
| `ghost` | → Schedule（SET_NULL）・null可 | 元の位置に残した抜け殻 | 【実装済】 |
| `from_schedule_block` / `from_court` / `from_order` | → 各モデル（CASCADE） / 整数 | 移動元 | 【実装済】 |
| `to_schedule_block` / `to_court` / `to_order` | → 各モデル（CASCADE） / 整数 | 移動先 | 【実装済】 |
| `created_at` / `created_by` | 日時 / → User（SET_NULL） | いつ・誰が。大会の所有者とは別に操作者を記録する | 【実装済】 |
| `created_by_worker_name` | CharField(50)、blank、既定空文字 | 操作時の本部作業者名。削除後も保持。アカウント操作時は空（0085） | 【実装済】 |
| `reverted_at` | 日時・null可 | 取り消した日時 | 【実装済】 |

並びは新しい順（`-created_at`, `-id`）。

- 【実装済】取り消しは `reverted_at` を記録する。上部の「元に戻す」ボタンは大会の最新1件を戻す。「移動を戻す」モードは、同じ試合の指定した履歴以降（`id` が指定以上）の未取消履歴を新しい順にまとめて戻す（2026-12-23 から。`undo_last_schedule_move` / `undo_schedule_move`、`iscony/core/services/schedule_moves.py`）。モデルの変更はない。

### ScheduleReplacementHistory（棄権枠の差し替えの履歴、`:3100`）

| 項目 | 型 | 説明 | 状態 |
|---|---|---|---|
| `schedule` | → Schedule（CASCADE、`replacement_histories`） | 差し替えた行 | 【実装済】 |
| `original_match` | → RoundRobinMatch（CASCADE） | 元の試合 | 【実装済】 |
| `replacement_match` | → RoundRobinMatch（SET_NULL）・null可 | 差し替えた試合（追加試合） | 【実装済】 |
| `replacement_label` | 文字列(200) | 表示用 | 【実装済】 |
| `original_schedule_block` / `original_court` / `original_order` | → 各モデル（CASCADE） / 整数 | 元の位置 | 【実装済】 |
| `original_called` / `original_started` / `original_finished` | 真偽 | 元の進行状態 | 【実装済】 |
| `created_at` / `reverted_at` | 日時 | 作成・取り消し。`is_active` は `reverted_at` が null のとき | 【実装済】 |

リーグの棄権で空いた枠に追加試合を入れる機能の履歴です（5章・9章）。

## 2.7 運用（復元）

```mermaid
erDiagram
    Tournament ||--o{ OperationSnapshot : ""
    Category |o--o{ OperationSnapshot : "範囲がカテゴリのとき"
    ScheduleBlock |o--o{ OperationSnapshot : "範囲が日程区分のとき"
    Tournament |o--o{ TournamentBackup : "backups（SET_NULL）"

    OperationSnapshot {
        string scope_type "tournament / category / schedule_block"
        string label
        json snapshot_json
    }
    TournamentBackup {
        string tournament_code "大会削除後も残す"
        string kind
        string schema_version
        json payload
    }
```

### OperationSnapshot（スナップショット、`:3155`）

| 項目 | 型 | 説明 | 状態 |
|---|---|---|---|
| `tournament` | → Tournament（CASCADE） | | 【実装済】 |
| `category` / `schedule_block` | → 各モデル（CASCADE）・null可 | 範囲がカテゴリ / 日程区分のときの対象 | 【実装済】 |
| `scope_type` | 選択（category / schedule_block / tournament） | 範囲 | 【実装済】 |
| `label` / `note` | 文字列(100) / テキスト | 名前・メモ | 【実装済】 |
| `snapshot_json` | JSON | 結果と進行状態の写し | 【実装済】 |
| `created_at` | 日時 | 並びは新しい順 | 【実装済】 |

- 【実装済】`clean()`（`:3212`）: 範囲に合った対象（カテゴリ / 日程区分）が必要。
- 【実装済】大会を消すとスナップショットも消える（CASCADE）。中身と復元の方法は 15章。

### HqWorker（本部作業者、0085）

| 項目 | 型 | 説明 |
|---|---|---|
| `tournament` | → Tournament（CASCADE） | 大会ごとに管理。バックアップ・複製・スナップショット対象外 |
| `name` | CharField(50) | 大会内で一意。重複エラーは日本語 |
| `entry_token` | CharField(64)、unique | secrets.token_urlsafe(24) で生成する入口 |
| `passcode` | CharField(8) | secrets で数字8桁を生成。平文保存し所有者が確認する |
| `menus` | JSONField、default=list | メニューキーの一覧。見るは常に許可。未知キーは無視 |
| `is_active` | BooleanField、default=True | 有効/停止 |
| `session_version` | PositiveIntegerField、default=1 | 作り直し・停止/再開で加算し既存端末を失効 |
| `failed_attempts` | PositiveIntegerField、default=0 | 10回で15分ロック。成功で0 |
| `locked_until` | DateTimeField、null/blank | ロック終了時刻 |
| `created_at` / `updated_at` | DateTimeField | 自動作成/更新日時 |

同じ大会へのバックアップ復元ではこの行を削除しない。大会自体の削除ではCASCADEで削除する。

許可メニューは「見る」（常に許可）、「結果入力」、「採点票の印刷」、「進行表の操作」、「当日の変更」の5つ。「結果入力」にはスコア入力・順位編集・進行状態の更新に加え、リーグ枠のリタイア操作画面・リタイア・取り消しを含む。「当日の変更」の開始・終了・取りやめは所有者だけが行い、許可された作業者は所有者が始めてから当日の追加・組み替えを行う。追加試合の追加・編集、差し替え取消、本部コメント保存、公開URLのQR PDFは所有者専用。

作業者として入っている端末では退出するまでログイン画面も404になる。所有者がその端末でログインするには、先に作業者として退出する。

### 所有者と初回パスワード変更（0084）

- `Tournament.owner` と `TournamentBackup.owner`: AUTH_USER_MODEL への ForeignKey、null/blank 許可、on_delete=PROTECT、表示名「所有者」。逆参照は `owned_tournaments` / `owned_tournament_backups`。大会・バックアップを持つアカウントは通常の管理画面の削除では消せない。superuser専用のアカウント削除画面ではZIP保存を必須とし、大会→保存済みバックアップ→アカウントの順にatomicで削除する（設計文書「アカウント削除」）。
- 管理者ポータルの所有者付け替えは、大会と新所有者をatomic内でロックし、有効・非superuser・現所有者以外を再確認してTournament.ownerとその大会のTournamentBackup.ownerを同時更新する。所有者なしからも割り当て可能。削除済み・他大会のバックアップ、本部作業者、公開状態は変えない。スキーマ変更なし。
- `UserAccountState.user`: AUTH_USER_MODEL への OneToOneField、on_delete=CASCADE。`must_change_password`: BooleanField、既定 False。行がなければ変更を要求しない。
- アカウント状態はモデルに項目を増やさず、`core/views/admin_portal.py` の `ACCOUNT_STATUSES` / `account_status` でUser.is_activeから「有効」「無効」を導く（将来の状態追加用）。ポータルでの作成・再設定ではmust_change_password=Trueにする。無効化ではUser.is_active=Falseと全所有大会のis_public=Falseを同じトランザクションで保存し、本部作業者の利用を止める。有効化で公開は戻さない。マイグレーション不要。
- 0084 の `seed_tournament_owners` は apps.get_model とマイグレーションの DB alias を使用。isconyadm がなければ active/staff/superuser、初期パスワード P@ssw0rd（ハッシュ）、変更必須の状態行を作る。既存ユーザーのパスワード・権限・状態は変えない。owner が空の大会・バックアップだけを割り当て、reverse は noop。
- 複製・管理画面での大会新規作成は操作した人を owner にする（管理画面では指定可能）。バックアップ作成は大会の owner、取り込みは取り込んだ人。復活はバックアップの owner（なければ操作した人）。
- バックアップの Tournament の fields から owner を除き、payload に指定されても無視する。復元は現在の owner を維持。大会スナップショットも owner を保存・復元しない。
- 根拠: `core/models.py` の各モデル、`core/migrations/0084_tournament_ownership.py`、`core/services/backups.py`、`operations.py` の `clone_tournament_without_results`。

### TournamentBackup（バックアップ、`core/models.py` の同名モデル）

| 項目 | 型 | 説明 | 状態 |
|---|---|---|---|
| `owner` | → User（PROTECT）・null/blank可 | バックアップの所有者。逆参照 owned_tournament_backups | 【実装済】 |
| `tournament` | → Tournament（**SET_NULL**、`backups`）・null可 | 大会を消してもバックアップは残る | 【実装済】 |
| `tournament_code` / `tournament_name` | 文字列 | 大会を消した後も分かるように写しておく | 【実装済】 |
| `kind` | 選択（**manual** / auto_before_delete / auto_before_restore / auto_before_day_addition / auto_before_day_change_session） | 手動か、どの操作の前の自動か。画面の名前は「手動」「削除前自動」「復元前自動」「当日追加前自動」「当日の変更開始前自動」 | 【実装済】 |
| `label` / `note` | 文字列(200) / テキスト | 名前・メモ | 【実装済】 |
| `schema_version` | 文字列(255) | 取ったときのデータ構造の版 | 【実装済】 |
| `object_count` | 正の整数 | 含まれるデータの件数 | 【実装済】 |
| `payload` | JSON | 大会の下の全データ | 【実装済】 |
| `created_at` | 日時 | 並びは新しい順 | 【実装済】 |

中身と復元の方法は 15章。

- 【実装済】`auto_before_day_addition` は、当日の追加に加えて、当日の移す・入れ替えるの前にも取る（2026-12-11 から。`iscony/core/services/day_addition.py:348-350`）。当日の追加の取り消しの前には取らない。
- 【実装済】`auto_before_day_change_session` は、当日の変更を始めるときに取る（2026-12-14 から。`iscony/core/services/day_change_session.py:28-35`）。「すべて取りやめる」は、このバックアップに戻す。

### DayChangeSession（当日の変更中、`:3283`）

大会の「当日の変更中」（05_league.md 5.9）の1回ごとに1行を残します（2026-12-14、マイグレーション `0080`）。終わっていない行（`ended_at` が空）があれば、その大会は変更中です。

| 項目 | 型 | 説明 | 状態 |
|---|---|---|---|
| `tournament` | → Tournament（CASCADE） | | 【実装済】 |
| `started_at` / `started_by` | 日時（作成時に自動） / → User（SET_NULL）・null可 | 始めた時刻・人 | 【実装済】 |
| `start_backup` | → TournamentBackup（SET_NULL）・null可 | 始めたときに取ったバックアップ。「すべて取りやめる」はここへ戻す | 【実装済】 |
| `ended_at` / `ended_by` | 日時・null可 / → User（SET_NULL）・null可 | 終えた・取りやめた時刻と人 | 【実装済】 |
| `outcome` | 選択（`""` 変更中 / finished 終えた / rolled_back 取りやめた） | 結果 | 【実装済】 |

- 【実装済】1つの大会に、終わっていない行は1つまで（`ended_at` が空の行の部分一意制約 `unique_active_day_change_session`）。
- 【実装済】大会のバックアップに **含めない**（OperationSnapshot・TournamentBackup と同じ扱い。`iscony/core/services/backups.py:73`, `:144`, `:207`, `:341`）。バックアップに戻しても消えず、取りやめた記録として残る。バックアップの中にこのモデルの行があれば、壊れたバックアップとして断る。
- 【実装済】DayChangeRecord からこの行への参照は持たない（バックアップの戻し先で参照先がなくなるのを避けるため。`docs/design_day_change_session.md`「5. 記録」）。どの回の記録かは、時刻（`created_at` が `started_at` 以降）で決める（`iscony/core/views/day_change_session.py:49-52`）。

### DayChangeRecord ほか（当日の変更の記録、`:3305` / `:3315` / `:3331` / `:3347`）

当日の追加・取り消し・移す・入れ替える（05_league.md 5.9）と、組み合わせの確定・解除のたびに、1件の記録と、その中身の行を残します（2026-12-11、マイグレーション `0079`。確定・解除とトーナメントの追加・取り消しは 2026-12-14、`0080`・`0081`）。中身は、操作した時点の文字（番号・名前・リーグ名・試合キー・進行表の位置）で写して持ちます。後で組や試合が消えても、記録は読めます。

```mermaid
erDiagram
    Stage ||--o{ DayChangeRecord : "day_changes（CASCADE）"
    DayChangeRecord ||--o{ DayChangeEntry : "entries"
    DayChangeRecord ||--o{ DayChangeDiscardedMatch : "discarded_matches"
    DayChangeRecord ||--o{ DayChangeNewMatch : "new_matches"
    LeagueEntry |o--o{ DayChangeEntry : "SET_NULL"
    RoundRobinMatch |o--o{ DayChangeNewMatch : "SET_NULL"
    TournamentMatch |o--o{ DayChangeNewMatch : "SET_NULL"
```

| モデル | 項目 | 型 | 説明 | 状態 |
|---|---|---|---|---|
| DayChangeRecord | `stage` | → Stage（CASCADE、`day_changes`） | 対象の Stage | 【実装済】 |
| | `action` | 選択（add / cancel / move / swap / confirm / release） | 追加・取り消し・移動・入れ替え・確定・解除 | 【実装済】 |
| | `created_at` | 日時 | いつ。誰がしたかは持たない | 【実装済】 |
| | `summary` | テキスト | 「5番 山田・佐藤 を A → B」のような説明 | 【実装済】 |
| DayChangeEntry | `record` | → DayChangeRecord（CASCADE、`entries`） | | 【実装済】 |
| | `entry` | → LeagueEntry（SET_NULL）・null可 | 対象の枠。取り消しで枠を消すと null。トーナメントの記録では使わない（null） | 【実装済】 |
| | `pair_code` / `pair_name` | 文字列(20) / 文字列(1000) | その時点の番号・名前 | 【実装済】 |
| | `from_group` / `to_group` | → Group（SET_NULL）・null可 | 移動元・移動先。追加では移動元が、取り消しでは移動先が null。トーナメントの記録では使わない | 【実装済】 |
| | `from_group_name` / `to_group_name` | 文字列(1000) | その時点のリーグ名。トーナメントでは表の名前（追加は `to_group_name`、取り消しは `from_group_name`） | 【実装済】 |
| | `display_order` | 正の整数 | 並び順 | 【実装済】 |
| DayChangeDiscardedMatch | `record` | → DayChangeRecord（CASCADE、`discarded_matches`） | 消した試合（捨てるスコアシート） | 【実装済】 |
| | `schedule_block_name` / `court_name` / `order` | 文字列(1000) / 文字列(1000) / 整数・null可 | 消す前の日程・コート・試合目。進行表に置いていなければ空と null | 【実装済】 |
| | `match_key` | 文字列(20) | 消した試合のキー | 【実装済】 |
| | `pair1_code` / `pair1_name` / `pair2_code` / `pair2_name` | 文字列 | 両側の番号・名前 | 【実装済】 |
| | `display_order` | 正の整数 | 並び順 | 【実装済】 |
| DayChangeNewMatch | `record` | → DayChangeRecord（CASCADE、`new_matches`） | 新しくできた試合 | 【実装済】 |
| | `round_robin_match` | → RoundRobinMatch（SET_NULL）・null可 | その試合（リーグ） | 【実装済】 |
| | `tournament_match` | → TournamentMatch（SET_NULL）・null可 | その試合（トーナメント。2026-12-14、`0081`） | 【実装済】 |
| | `match_key` / `pair1_code` / `pair1_name` / `pair2_code` / `pair2_name` | 文字列 | その時点のキー・両側の番号と名前 | 【実装済】 |
| | `filled_by_retirement` | 真偽 | リタイアの不戦で埋めたか | 【実装済】 |
| | `display_order` | 正の整数 | 並び順 | 【実装済】 |

- 【実装済】DayChangeEntry・DayChangeDiscardedMatch・DayChangeNewMatch の並びは `display_order`, `pk`。DayChangeRecord には並び順の既定が無く、画面で新しい順に並べる。
- 【実装済】追加・取り消し・移動・入れ替えの記録が1件でもある Stage は、組み合わせ確定を解除できない。確定・解除の記録は数えない（`stage_has_day_changes`、`iscony/core/services/day_addition.py:186-187`。05_league.md 5.9、8章）。
- 【実装済】確定・解除の記録は、中身の行を持たない（`summary` だけ）。
- 【実装済】大会のバックアップに含まれる（`iscony/core/services/backups.py:42-45`, `:275`）。

### 公開画面のアクセス統計（0087、2027-01-02）

`PublicAccessCount` と `PublicAccessDevice` は `Tournament` への CASCADE 外部キーを持つ。大会を削除すると統計も消える。Categoryへの外部キーは持たない。

| モデル | 主な項目 | 一意制約 |
|---|---|---|
| PublicAccessCount | page_type（top/category/schedule）、category_number（正の整数。カテゴリなしは0）、category_name（その時の名前、100文字）、date、hour（0〜23）、kind（human/preview）、count（回数） | tournament・page_type・category_number・category_name・date・hour・kind |
| PublicAccessDevice | date、device_hash（64文字。SECRET_KEYと大会IDを使うHMAC-SHA256） | tournament・date・device_hash |

カテゴリ名も回数の一意キーに含め、改名の前後は別の時間別記録として保持する。ページ表示ではカテゴリ番号で合算し、現存するカテゴリは現在名、消えたカテゴリは最後の記録の名前に「(削除したカテゴリ)」を付ける。同じ日・時に複数の名前が残る場合は名前順で最後を使う。カテゴリなしを0とするため、NULLの一意性に依存しない。hourにはDB上の上限チェック制約も付ける。Cookie原文、IPアドレス、User-Agentは保存しない。

バックアップの収集とpayloadの許可モデルから両モデルを明示的に除外する。復元・復活では統計を巻き戻さない。スナップショット・複製は対象モデルを列挙する既存方式で、統計は含めない。

## 2.8 削除の連鎖（on_delete）

【実装済】削除の扱いは次の方針になっています。

- **CASCADE（一緒に消す）**: 親子関係（大会 → カテゴリ → Stage → リーグ / ブラケット → 枠・試合）と、進行表の行（試合を消すと行も消える）、進出元の定義（進出元を消すと定義も消える）。
- **SET_NULL（参照だけ外す）**: 「入っているもの」への参照。参加者を消すと、枠は残って空きになる（`LeagueEntry.participant`、`TournamentEntry.participant`）。審判の指定、トーナメントの `pair1` / `pair2` / `winner` / `next_match`、バックアップの大会、移動履歴の記録者も同じ。

【実装済】注意が必要な連鎖（表の内容はすべてモデルの `on_delete` で確認）:

| 消すもの | 一緒に消えるもの | 根拠 |
|---|---|---|
| Stage | その Stage を `advancement_source_stage` にしている **後の Stage すべて**（さらにその後も） | `Stage.advancement_source_stage`（CASCADE） |
| Group / TournamentMatch | それを進出元にしている AdvancementSource（進出先の枠は残る） | `AdvancementSource.source_group` / `source_match`（CASCADE） |
| LeagueEntry | その枠の対戦（RoundRobinMatch）、順位（GroupRanking）、進出先の定義 | `pair1` / `pair2`、`GroupRanking.pair`、`target_league_entry`（CASCADE） |
| RoundRobinMatch / TournamentMatch | その試合を置いた進行表の行、差し替え履歴 | `Schedule.*_match`、`ScheduleReplacementHistory.original_match`（CASCADE） |
| Schedule（移動先の行） | その行の抜け殻 | `Schedule.ghost_of`（CASCADE） |
| Court / ScheduleBlock | そこに置いた進行表の行、移動・差し替え履歴 | 各 FK（CASCADE） |
| Tournament | 下のすべてと、スナップショット。バックアップは残る | `TournamentBackup.tournament`（SET_NULL） |
| Stage（当日の変更の記録） | その Stage の当日の変更の記録と、その中身 | `DayChangeRecord.stage`、各行の `record`（CASCADE） |
| LeagueEntry / Group / RoundRobinMatch / TournamentMatch（記録から見て） | 記録は残り、参照だけ外れる（文字で写してあるので読める） | `DayChangeEntry.entry` / `from_group` / `to_group`、`DayChangeNewMatch.round_robin_match` / `tournament_match`（SET_NULL） |
| Tournament（当日の変更中） | その大会の当日の変更中の行 | `DayChangeSession.tournament`（CASCADE） |
| TournamentBackup（当日の変更中から見て） | 行は残り、始めたときのバックアップへの参照だけ外れる | `DayChangeSession.start_backup`（SET_NULL） |

- 【推測】Stage を消したときに後の Stage まで消すのは、進出元を失った後の Stage が中途半端に残らないようにするため。根拠: `advancement_source_stage` を CASCADE にしている。画面での確認方法（削除の影響を見せる）は 8章で書く。
- 【実装済】アプリの大会削除（`delete_tournament`、`iscony/core/services/operations.py:4189-4195`）は、削除の前に自動でバックアップを取る（`kind=auto_before_delete`）。自動バックアップは通常の大会削除の処理の中で行っていて、モデルや Django 管理画面には同じ仕組みが無い。アカウント削除専用画面はZIPダウンロードを必須にし、自動バックアップを取らない。**Django 管理画面から大会を消すとバックアップは取られない**。→ [I18](improvements.md#i18-大会削除前の自動バックアップが削除の経路によって効かない)。詳細は 15章。

## 2.9 保存時の副作用

モデルの `save()` やシグナルで、値が自動で決まったり、他の行が変わったりするものの一覧です。

| モデル | 何が起きるか | 根拠 | 状態 |
|---|---|---|---|
| Tournament | `code` を英大文字にする。`public_token` が空なら作る | `:356-369` | 【実装済】 |
| Tournament（作成時） | 色のパレット（TournamentColor）を作る | `iscony/core/color_signals.py` | 【実装済】 |
| Category | `public_token` が空なら `c_…` で作る | `:463-474` | 【実装済】 |
| Stage | `code` が空なら `STG{n}` を付ける。`leg_number_start` が変わったら、その Stage の全レッグ番号をずらす | `:558-581` | 【実装済】 |
| Participant | 選手名を `original_*` に写す | `:679-721` | 【実装済】 |
| LeagueEntry | `pair_code` を英大文字にする。Stage 内の重複を検査する | `:1175-1194` | 【実装済】 |
| RoundRobinMatch / TournamentMatch | `match_key` が空なら付ける | `:1497-1516`, `:2515-2534` | 【実装済】 |
| TournamentBracket | `use_tournament_defaults` が true なら、上書き項目を `inherit` に戻す | `:1933-1948` | 【実装済】 |
| TournamentEntry（作成時） | `leg_number` を自動で付ける（Stage に行ロック） | `:2143-2165` | 【実装済】 |
| ScheduleBlock | `result_input_default` を大会で1つにする | `:1712-1723` | 【実装済】 |
| Schedule | 日程区分が空なら「本日程」を入れる | `:2990-2996` | 【実装済】 |

試合キー（`match_key`）の付け方:

- 【実装済】形: 種別1桁（1=リーグ、2=トーナメント）＋通し番号＋ Damm 法のチェックディジット1桁。例: 種別1・通し番号23 → `1238`（`build_match_key`、`iscony/core/match_keys.py`）。表示は `1-23-8`。
- 【実装済】通し番号は、同じ大会・同じ種別の既存のキーの最大値＋1。既存のキーを全部読んで最大値を求める（`next_match_key_sequence`、`iscony/core/match_keys.py`）。
- 【実装済】`match_key` は DB で一意になっていない（索引だけ）。同時に2つの試合を作ると、同じ番号になりうる。→ [I10](improvements.md#i10-一意であるべき値をdbの制約で守っていない)

## 2.10 制約の一覧

### DB で保証している一意性

【実装済】表の内容はすべて、モデルの `unique` / `unique_together` で確認しました（2.2〜2.7節の各表と同じ）。

| モデル | 一意 |
|---|---|
| Tournament | `code`、`public_token` |
| Category | `public_token`、(tournament, name) |
| Stage | (category, name)、(category, code) |
| Participant | (category, entry_code) |
| TournamentOrganizationField | (tournament, code) |
| ParticipantOrganizationValue | (participant, player_no, field) |
| Group | (category, stage, name) |
| LeagueEntry | (group, pair_code) |
| RoundRobinMatch | (group, pair1, pair2, meeting_number) |
| RoundRobinMatchLeg / TournamentMatchLeg | (match, leg_number) |
| GroupRanking | (group, pair) |
| ScheduleBlock | (tournament, name) |
| TournamentBracket | (category, stage, name) |
| TournamentEntry | (bracket, pair_code)、(bracket, display_order) |
| TournamentMatch | (bracket, match_code)、(bracket, round_number, match_number) |
| AdvancementSource | `target_league_entry`、`target_tournament_entry`（それぞれ1対1） |
| Schedule | (schedule_block, court, order) |

- 【実装済】Group / TournamentBracket の (category, stage, name) は、`stage` が null の行どうしでは重複を防げない（PostgreSQL では null は互いに等しくないため）。再構築では `stage` を必須にするので、この問題は無くなる（[Q3](open_questions.md#q3-stage-に属さないリーグブラケットstage-が-nullを今も扱う必要があるか) の回答）。

### アプリ側だけで守っている決まり（DB では保証していない）

【実装済】表の内容は、2.2〜2.7節の各モデルの説明に根拠を書いています。

| 決まり | どこで守っているか | 守られない経路 |
|---|---|---|
| `match_key` が大会内で一意 | 保存時の採番（`match_keys.py`） | 同時に作成したとき |
| LeagueEntry の `pair_code` が Stage 内で一意 | `LeagueEntry.save()` | `update()` などの一括更新 |
| `ScheduleBlock.result_input_default` が大会で1つ | `ScheduleBlock.save()` | `update()` などの一括更新 |
| Stage の方式と、グループ / ブラケットの対応 | Stage 追加画面 | Django 管理画面 |
| Category の色が同じ大会のもの | `Category.clean()` | `clean()` を通らない保存 |
| AdvancementSource の進出先がどちらか一方 | `AdvancementSource.clean()` | `clean()` を通らない保存 |
| Schedule の試合がどちらか一方、抜け殻の決まり | `Schedule.clean()` | `clean()` を通らない保存 |

→ [I10](improvements.md#i10-一意であるべき値をdbの制約で守っていない)、[I12](improvements.md#i12-どちらか一方の参照を-null-可の外部キー2本で表している)

## 2.11 To-Be（データモデルに関わる予定）

詳細は [17_roadmap.md](17_roadmap.md) で整理します。

| 予定 | 状態 | データモデルへの影響 | 出典 |
|---|---|---|---|
| 他の競技への拡張 | 【未実装】 | スコアの持ち方（ゲーム数 / セット / 得点）、1組の人数、勝敗の決め方を競技ごとに選べる構造にする。今の `pair1_games` / `match_games` / `player1_name` / `player2_name` が影響を受ける | open_questions.md Q1 の回答、[I6](improvements.md#i6-ソフトテニスに固定された前提がコードに散らばっている) |
| 大会の個人所有・本部作業者 | 【実装済】 | owner と初回パスワード変更は0084。本部作業者は0085で実装（画面内の表示制御と同一大会の許可外操作の403案内は3bで実装済み）、アカウント削除専用画面は4回目で実装済み。共同管理者は置かない | `docs/design_tournament_access.md`、Q2 の回答 |
| 参加申し込み | 【未実装】 | Participant とは別の「申込」を持ち、Participant から申込を参照する | `docs/design_entry_system.md`, `docs/design_numbering.md` |
| 団体戦（チーム・オーダー） | 【一部実装】 | できていること: 各対戦の勝者側（`*MatchLeg`）。足りないこと: チーム・所属・登録選手・オーダー表 | `docs/design_team_competition.md` |
| 参加者の変更履歴 | 【未実装】 | 選手変更・所属変更の履歴と取り消し | `docs/participant_db_design.md` |

# 1. 概要

この章では、iscony が何のためのシステムか、誰が使うか、どんな流れで使うかと、仕様書全体で使う用語をまとめます。
個々の機能の細かい仕様は2章以降に書きます。

- 調査の基準: commit `2f7d8d9`
- コードの位置はリポジトリのルートからのパスで書きます（例: `iscony/core/models.py:593`）。

## 1.1 システムの目的

- 【実装済】ソフトテニス大会の運営を支えるWebシステム。ロゴの代替テキストが「ソフトテニス大会管理」（`iscony/core/templates/core/base.html:2318-2319`）。
- 【実装済】1つの大会（`Tournament`）の中に複数のカテゴリ（種目、例: 男子個人戦）を持ち、カテゴリごとにリーグとトーナメントを組み合わせて試合を進める（`iscony/core/models.py:67`, `:395`, `:484`）。
- 主な機能は次のとおり。詳細は各章に書く。URL の行番号は `iscony/core/urls.py` のもの。

| 機能 | 状態 | 根拠 | 詳細 |
|---|---|---|---|
| 組み合わせの準備（CSV取込） | 【実装済】 | `import_participants`（`urls.py:801`）、`import_stage_slots`（`urls.py:237`） | 14章 |
| 組み合わせの準備（画面での枠割り当て） | 【実装済】 | `stage_pair_maintenance`（`urls.py:462`）、`tournament_pair_maintenance`（`urls.py:716`） | 5・6章 |
| 試合の配置（コート・試合順） | 【実装済】 | `schedule_block_detail`（`urls.py:602`） | 9章 |
| 当日の進行（呼出・開始・終了） | 【実装済】 | `Schedule.called` / `started` / `finished`（`iscony/core/models.py:2872-2882`） | 9章 |
| 当日の試合の移動 | 【実装済】 | `day_schedule_move_api`（`urls.py:827`） | 9章 |
| 結果入力 | 【実装済】 | `input_match_score`（`urls.py:297`）、`input_tournament_match_score`（`urls.py:704`） | 10章 |
| 順位・勝ち上がり・次の Stage への進出 | 【実装済】 | `_calculate_group_ranks`（`iscony/core/services/operations.py:2810`）、`advance_tournament_winner`（`:3764`）、`auto_apply_stage_advancements_if_ready`（`:1040`） | 5〜7章 |
| 公開画面のアクセス | 【実装済】 | 所有者・superuser向け `tournament_access_stats`（回数・端末の目安・共有プレビュー） | 2・3章 |
| 公開（大会トップ・進行表・カテゴリ別結果） | 【実装済】 | `public_tournament_detail`（`urls.py:156`）、`public_schedule_view_token`（`urls.py:291`）、`public_category_results_token`（`urls.py:168`） | 12章 |
| カテゴリ・Stage印刷・スコアシートPDF | 【実装済】 | `category_print`（`core/views/stage.py`）、 `schedule_print`（`urls.py:279`）、`league_stage_print`（`urls.py:101`）、`score_sheet_pdf`（`urls.py:333`） | 13章 |
| バックアップとスナップショット | 【実装済】 | `tournament_backup_list`（`urls.py:175`）、`tournament_snapshot_list`（`urls.py:199`） | 15章 |

- 【実装済】今のスコアの数え方はソフトテニスに合わせてある。試合はゲーム数で数え（`match_games` の既定値7、`iscony/core/models.py:1430`, `:2469`。新しい Stage・グループの試合を作るときの既定値は大会の基本ゲーム数 `Tournament.default_match_games`（既定7）。2026-12-08 から。詳しくは 02章 2.3 RoundRobinMatch の `match_games`）、参加者は選手2名（ダブルス）を前提にしている（`Participant.player1_name` / `player2_name`）。
- 【未実装】**他の競技への拡張を前提にする**（[Q1](open_questions.md#q1-対象とする競技の範囲) の回答）。再構築では、スコアの数え方や1組の人数を競技ごとに切り替えられる構造にする。どの競技・方式を対象にするかの具体的な範囲は [17_roadmap.md](17_roadmap.md) で整理する。ソフトテニスに固定されている箇所は [I6](improvements.md#i6-ソフトテニスに固定された前提がコードに散らばっている) にまとめる。

【実装済・2026-12-26】Stage進行/横断表示の「カテゴリをまとめて印刷」で、印刷対象を選び、表示順にリーグ・トーナメントをまとめます。続ける設定は新しい行の左端から配置し、オフなら改ページします。後続トーナメントは直前Stageの文字サイズにとどめ、用紙幅に合わせて拡大しません。その大きさでページの残りに収まらなければ次のページへ送り、1ページに収まらない図だけ縮小します。最初に印刷するStageがトーナメントのときだけ、ページ全体に合わせて拡大します。用紙・向き・列数・続ける設定は変更時に保存し、単独印刷も共用します。選択チェック・反復ヘッダー・枠・上位トーナメントの置き方は保存しません。カテゴリまとめ印刷・リーグStage印刷・トーナメントStage印刷の設定欄の先頭に「← 横断表示へ戻る」リンクを表示し、Stage印刷はそのStageの位置へ戻ります。横断表示を開けない係には表示せず、印刷結果にも出しません。詳細は [印刷設計](../design_print.md)。

## 1.2 利用者と役割

- 【実装済】アプリは大会の所有者・superuser・一般閲覧者を区別する。本部作業者（パスコードで入る係）も実装済み。共同管理者は置かない（将来変更の可能性あり）。

| 利用者 | 主な作業 | 主に使う画面 | コード上の区別 |
|---|---|---|---|
| 大会の所有者 | 自分の大会の準備・運営・結果入力 | 管理メニュー・当日運営画面 | Tournament.owner とログインユーザーの一致 |
| superuser | すべての大会の運営・所有者の指定・アカウント管理 | 全大会・管理者ポータル・管理画面 | is_superuser |
| 本部作業者 | 許可されたメニューでの当日作業 | 許可された当日運営画面 | request.hq_worker |
| 一般閲覧者（選手・保護者・観客） | 進行状況と結果を見る | 公開画面（大会トップ、進行表、カテゴリ別結果） | ログインしない |

- 【実装済】公開画面・ログイン画面・本部作業者の入口と退出以外は、アカウントのログインまたは有効な本部作業者のセッションが必要（`iscony/core/middleware.py` の `IsconyLoginRequiredMiddleware`）。ログインなしで開けるのは次のものだけ（詳細は [16_security.md](16_security.md)）。
  - 本部作業者の入口・退出: `hq_worker_entry` / `hq_worker_logout`
  - 公開画面: `@login_not_required` が付いた4つの view
  - ログイン画面 `/login/`（`iscony/core/urls.py:66` の `AccountLoginView`。継承元の Django `LoginView` に `login_not_required` が付いている）
- 【実装済】一般閲覧者が公開画面を見られるのは、大会が公開中（`Tournament.is_public=True`）のときだけ。公開トークンが正しくても、公開を止めている大会は表示しない（`iscony/core/views/dashboard.py:165-169`, `:1169-1173`, `iscony/core/views/stage.py:1989-1993`）。公開の停止・再開は大会設定画面で行う（`iscony/core/views/dashboard.py:1652-1653`, `iscony/core/templates/core/tournament_settings.html:282-297`）。
- 【実装済】大会は所有者と superuser だけが見て操作できる。他人の大会は URL の大会コード・番号の両方で404。GET・POSTとも確認し、大会を特定できない場合も404（`core/middleware.py` の `TournamentAccessMiddleware`）。大会一覧・削除済みバックアップ一覧も所有者で絞る。
- 【実装済】Django 管理画面（`/isconyadm/`、`iscony/config/urls.py:22`）だけは Django 標準の権限が効く。入れるのはスタッフ権限（`is_staff`）のある有効なユーザーだけで、各モデルの追加・変更もユーザーごとのモデル権限で制限される（Django 標準の `AdminSite.has_permission` / `ModelAdmin` の権限確認）。大会の新規作成はここで行うため、大会を作れるのはスタッフ権限のあるユーザーに限られる。
- 【実装済】本部作業者は許可メニューだけ利用できる。所有者が無効な大会では入口も既存セッションも使えない（所有者なしは従来どおり）。所有者1人・共同管理者なし（`docs/design_tournament_access.md`）。
- 【実装済】個人アカウントで大会を所有する。所有者には管理画面の権限を与えない運用。管理画面・管理者ポータルでのユーザー作成時に初回パスワード変更を必須にする。
- 【実装済】0084 で所有者が空の大会・バックアップを isconyadm に割り当てる。同名ユーザーがなければ superuser として作成し、初回パスワード変更を強制する。変更まで管理画面を含め利用できない。既存の同名ユーザーの設定は変えない。

- 【実装済】superuser専用の管理者ポータル `/portal/` でアカウントの一覧・絞り込み・追加・詳細・パスワード再設定・無効化/有効化を扱う。2回目では今日と近日の大会、大会一覧と検索、所有者の付け替え（紐づく保存済みバックアップも）、削除した大会の一覧と検索を追加。各画面に共通の切り替えを置く。自分自身・superuserの変更は不可。無効化では全所有大会を非公開にして本部作業者も止め、有効化で公開は戻さない。ログイン後は安全なnextを優先し、未指定ならsuperuserはポータル、一般は大会一覧へ。右上にポータルへのリンクを出す（[大会アクセス設計](../design_tournament_access.md)）。

### 想定する規模と端末

[Q2](open_questions.md#q2-想定する運用規模と端末) の回答による運用の前提です。非機能要件の詳細は [03_architecture.md](03_architecture.md) に書きます。

| 項目 | 想定 |
|---|---|
| 規模 | 1大会あたり、全カテゴリの合計で 500 ペア程度 |
| 同時に使う人数 | 本部 5 名程度。公開画面の閲覧者数は特に想定しない |
| 端末 | PC が基本。結果入力と本部の作業は、スマホ・タブレットでも使えるようにしたい |

スマホ・タブレットへの対応状況:

- 【実装済】公開画面はスマホ向けの表示がある。公開進行表・公開の大会トップ・進行マップは `<meta name="viewport" content="width=device-width…">` を出している（`iscony/core/templates/core/public_schedule.html:4`, `tournament_detail.html:3`（公開表示のときだけ）, `schedule_progress_map.html:2`）。公開進行表にはスマホ用の表示（今 / 次、検索）がある（`iscony/core/static/core/js/public_schedule_mobile.js`、詳細は 12章）。PC・タブレット向けには、「マップ」「詳細」に加えて「コート別」タブがあり、コートごとに今 / 次 / 次の次の3試合をカードで出す。並べ方は「折り返す」「横に並べる」を選べ、端末に記憶する（`iscony/core/templates/core/public_schedule.html:259-267`、`public_schedule_mobile.js:157-204`、判定は `iscony/core/selectors/public_schedule.py:35`。2026-12-07 追加）。
- 【実装済】進行マップ（本部の進行状況マップ・本部の進行表のマップタブ・公開マップ）のマスの表記と列の幅（2026-12-09 変更。12/19 の大会で試し、使い勝手を見て直す予定）:
  - 【実装済・2026-12-24】本部の進行表マップ（自動更新の fragment を含む）と印刷用の進行状況マップは、試合名の直後に審判（umpire）の参加者エントリーコードを半角かっこで表示する（例: `1-3(95)`、`M12(3A5)`）。直接指定された `referee_participant.entry_code`、または結果で決まった審判の参加者の `entry_code` を使い、リーグ・トーナメントの枠コードは使わない。結果未確定・参加者のない空き枠・コード空欄・自由記述のメモだけ・抜け殻には表示しない。かっこ内は分割せず、試合名との間で折り返せる。列幅は変えず、title と本部の読み上げ名には「審判 コード」を加える。不戦札・移動印・移動を戻す表示は維持する。一般公開と追加対戦のマップには現在表示しない（公開の詳細表の審判表示は維持）。共通生成処理の `show_map_umpire` フラグを `True` にすれば公開マップも同じ計算で表示できる。表示するマップだけ結果参照を解決し、本部では既に解決した値を再利用する。コード取得には先読み済みの参加者を使い、追加のSQLを発行しない。
  - 【実装済】共通マップセルは `is_replaceable_retirement_slot` の枠に「不戦」のオレンジ札を左上へ絶対配置する。終了斜線・本部72px/公開58pxの幅を保持し、印刷にも表示。既存の試合先読みを利用して札判定でSQLを追加しない（`_schedule_map_cell.html`、`schedule_map_layout.css`）。
  - 表記は、リーグはリーグの試合の表記、トーナメントは「マッチラベル優先、無ければマッチコード」（`iscony/core/views/progress_map.py:164`, `:168`）。終了は斜線の模様だけで示し、「✓」は付けない（`iscony/core/templates/core/_schedule_map_cell.html:14`）。
  - 全部のコートの列を同じ幅に揃え、入りきらない表記は折り返してその行だけ高くする。文字は 12.5px のまま縮めない（`iscony/core/static/core/schedule_map_layout.css:3-8`）。
  - 本部の2画面には「列の幅」のスライダー（58〜140px、初期値 72px）がある。値はブラウザの localStorage に大会ごとに記憶し、2画面で共有する。DB には保存しない（`iscony/core/templates/core/schedule_progress_map.html:15`, `schedule.html:55`, `iscony/core/static/core/js/schedule_map_width.js:4`）。公開マップにはスライダーがなく、58px 固定（`schedule_map_layout.css:12`）。
  - 進行状況マップの印刷設定には「文字の最小サイズ」（8・9・10・11・12.5px、初期値 10px、localStorage に記憶）がある。印刷時は、用紙に合わせた縮小で試合の表記（基準 12.5px）の文字がこれを下回るなら、列の幅を 2px ずつ 58px まで狭めて組み直す。画面の列の幅は変えない。結果（印刷時の文字の大きさ・列の幅・ページ数）を設定欄の下に1行で出し、守れないときは赤い知らせで「複数ページ」や A3・横向きを勧める。判定の対象は試合の表記だけで、移動の印（8〜9px）や日程名（自分で縮める）は対象外。印刷は止めない（`iscony/core/static/core/js/schedule_progress_map.js:65-68`, `:148-160`, `schedule_progress_map.html:16`, `:18`）。
- 【一部実装】本部・結果入力の画面のスマホ・タブレット対応
  - できていること:
    - スコア入力は、数字キーボードを出す入力欄（`inputmode="numeric"`、`iscony/core/templates/core/input_score.html:216`）と、画面上のボタンで入力できる。
    - ドラッグ&ドロップを使う画面は、どれも「タップで選んでから、置き先をタップ」でも操作できる。試合の配置画面（`iscony/core/templates/core/schedule_block_detail.html:215`）、本部の進行表マップ（`iscony/core/static/core/js/schedule_headquarters_map.js:124`）、リーグの枠の割り当て（`iscony/core/templates/core/pair_maintenance.html:1618-1663`, `:1751-1803`）、トーナメントの枠の割り当て（`tournament_pair_maintenance.html`）、参加者フォームの所属のセット（`participant_form.html` のボタンの click）。
  - 足りないこと:
    - 管理側の画面は viewport の指定をしていない（`base.html:5` の `viewport_meta` ブロックは既定で空）。そのためスマホでは PC と同じ幅で縮小表示される。`base.html` には幅 820px / 700px 以下向けのスタイル（`base.html:1955`, `:2216`）があるが、viewport の指定がないとスマホでは効かない。
    - → [I7](improvements.md#i7-スマホタブレット対応が画面ごとにばらばら)

## 1.3 運営の流れ

```mermaid
flowchart TD
    subgraph 準備
        A[大会を作る<br/>大会一覧の新規作成 または 大会複製] --> B[カテゴリを作る]
        B --> C[参加者名簿を登録<br/>CSV取込 / 画面で追加]
        C --> D[Stage を作る<br/>空の枠と試合も同時に生成]
        D --> E[組み合わせ: 枠に参加者を入れる<br/>CSV取込 / ドラッグ&ドロップ]
        E --> G[組み合わせ確定]
        G --> H[コート・日程区分を作り<br/>試合を配置する]
        H --> I[スコアシート・進行表を印刷]
    end
    subgraph 当日
        J[試合の呼出・開始] --> K[結果入力<br/>試合選択 / QR・キー検索]
        K --> L[順位計算・勝ち上がり]
        L --> M[次の Stage へ進出を反映]
        M --> J
        N[当日の変更<br/>選手変更・追加・リーグの組み替え・棄権・試合の移動] -.-> J
    end
    subgraph 公開
        P[公開進行表・結果]
    end
    I --> J
    K --> P
    L --> P
```

図の各段階の状態:

| 段階 | 状態 | 根拠 |
|---|---|---|
| 大会を作る | 【一部実装】 | 下の「大会の作成」を参照 |
| カテゴリを作る | 【実装済】 | `add_category`（`urls.py:839`） |
| 参加者名簿を登録 | 【実装済】 | `import_participants`（`urls.py:801`）、`add_participant`（`urls.py:417`） |
| Stage を作る（空の枠と試合も同時に生成） | 【実装済】 | `add_stage`（`urls.py:125`、`iscony/core/views/stage.py:1015`）。リーグは、グループ・空の枠・総当たりの試合を作る（`views/stage.py:1075-1083` → `create_league_stage_groups`、`iscony/core/services/stage_setup.py:48`, `:71-88`）。トーナメントは、ブラケットと試合を作る（`views/stage.py:1109-1120`, `:1137-1147`） |
| 組み合わせ（枠に参加者を入れる） | 【実装済】 | `import_stage_slots`（`urls.py:237`）、`stage_pair_maintenance`（`urls.py:462`）、`tournament_pair_maintenance`（`urls.py:716`） |
| 試合の再生成（手動） | 【実装済】（トーナメントだけ） | Stage 作成時に試合は自動で作られる。リーグには、後から作り直す手動の入り口は無い（メニューから辿れない古い入り口 `generate_group_matches` は 2026-12-14 `9f75f2b` で削除した）。トーナメント: `generate_tournament_matches`（`urls.py:776`、中身は `generate_tournament_bracket_matches`、`iscony/core/services/stage_setup.py`）。扱いは 6章で書く |
| 組み合わせ確定 | 【実装済】 | `set_stage_draw_confirmation`（`urls.py:128`） |
| コート・日程区分を作り、試合を配置する | 【実装済】 | `court_order_maintenance`（`urls.py:590`）、`schedule_block_maintenance`（`urls.py:596`）、`schedule_block_detail`（`urls.py:602`） |
| スコアシート・進行表を印刷 | 【実装済】 | `score_sheet_pdf`（`urls.py:333`）、`schedule_print`（`urls.py:279`） |
| 呼出・開始 → 結果入力 | 【実装済】 | `Schedule.called` / `started`（`models.py:2872-2878`）、`result_input_select`（`urls.py:80`）、`reception_match_search`（`urls.py:432`） |
| 順位計算・勝ち上がり・進出 | 【実装済】 | 順位はスコアの保存などのたびに自動で計算する（`update_group_ranking`、`iscony/core/services/operations.py:2861`。05_league.md 5.6）。手で直すのは `edit_group_ranking`（`urls.py:303`）。進出の反映は `apply_stage_results`（`urls.py:450`）、1.1節の表。カテゴリ単位の一括の「順位計算」の入り口は 2026-12-14 `9f75f2b` で削除した |
| 当日の変更 | 【実装済】 | 選手変更 `day_player_change_list`（`urls.py:402`）、追加・リーグの組み替え `day_addition_category_select`（`urls.py:30`。大会管理ツリーの「試合前の調整 › 当日の追加・組み替え」。「当日の変更を始める」で大会の書き込みを止めてから行う。終える・取りやめるは `day_change_session_detail`、`urls.py:23`）、棄権 `retire_pair`（`urls.py:315`）、試合の移動 `day_schedule_move_api`（`urls.py:827`） |
| 公開 | 【実装済】 | 1.1節の表 |
| 公開画面のアクセス | 【実装済】 | `tournament_access_stats`（`/tournament/<code>/maintenance/access-stats/`）。大会管理ツリーの「大会の準備」および管理者ポータルの大会一覧から開く。所有者・superuser専用。本部作業者は不可。人が見た回数、Cookieによる端末の目安、共有プレビューを表示 |

【実装済】大会設定の「スコアシートにQRと検索キーを印字する」（`score_sheet_print_match_key`、既定オン）で、スコアシート右上のQRコードと検索キーをまとめて切り替えます。外すと、1枚出力・日程区分ごとの出力・まとめ刷り・相手未定の事前印刷で両方を印字しません。欄外の「○コート第○試合」の位置、結果入力画面などの検索キー表示は変わりません（`iscony/core/form_defs/setup.py` の `TournamentSettingsForm`、`iscony/core/views/pdf.py` の `_score_sheet_match_key`）。

大会の作成と、画面だけでの準備:

- 【実装済】大会一覧の「新しい大会を作る」から `tournaments/new/`（`tournament_create`）で大会名・大会コード・任意の開催日を入力して作る。一般アカウントも最初の大会から作れる。作った人が所有者、非公開で作成し、管理メニューへ進む。Django 管理画面と既存大会の複製も利用可能（`core/views/dashboard.py` の `tournament_create` / `clone_tournament_view`）。
- 【実装済】作成・複製の大会名は同じ所有者の大会の中で重複を禁止し、他人の大会と同名なら許可する。大会コードは全体で一意。大会コードは英大文字・数字・_・- の1〜20文字に限る（作成・複製・復活の新コード）。入力は前後の空白を除いて大文字化してから検証する。新規作成フォームは大文字化後も20文字以内か検証する。複製の名前の初期候補も操作した人の大会だけで番号を決める。詳細は [大会アクセス設計「大会の作成・複製」](../design_tournament_access.md#大会の作成複製2026-12-17実装)。
- 【実装済】大会設定の先頭「大会の基本情報」または大会一覧の「名前・開催日を変更」から、所有者とsuperuserが大会名と開催日を変更できる。大会コードは表示のみで変更しない。開催日は空に戻せる。本部作業者には許可せず、当日の変更中も停止する（`core/views/dashboard.py:1565` の `tournament_basic_info`、`core/templates/core/tournament_settings.html:184`、`core/templates/core/tournament_list.html:33`）。
- 【一部実装】CSV を使わずに画面だけで大会を作ること
  - できていること: 大会・カテゴリ・Stage・参加者の追加画面と、枠へのドラッグ&ドロップでの割り当て（詳細は 4〜6章）。
  - 足りないこと: 最初から最後まで画面だけでたどれる案内付きの流れ（`docs/manual_tournament_setup_flow.md` の段階1〜5）。
- 各段階の詳細: 組み合わせは [05_league.md](05_league.md) / [06_tournament.md](06_tournament.md)、確定は [08_locks_and_integrity.md](08_locks_and_integrity.md)、配置と当日の進行は [09_schedule.md](09_schedule.md)、結果入力は [10_match_entry.md](10_match_entry.md)、進出は [07_advancement.md](07_advancement.md)。

## 1.4 用語集

「画面での呼び名」は運営者が目にする言葉、「コード上の名前」はモデル名・項目名です。行番号は `iscony/core/models.py` のものです。
「状態」は、その用語が指すものがコードに存在するかどうかです。

### 大会の構造

| 画面での呼び名 | コード上の名前 | 意味 | 状態 |
|---|---|---|---|
| 大会 | `Tournament`（`:67`） | 1回の大会。`code`（英大文字、一意）でURLを作る | 【実装済】 |
| カテゴリ | `Category`（`:395`） | 種目。例: 男子個人戦。個人戦 / 団体戦（星取）を持つ（`scoring_mode`、`:400-406`） | 【実装済】 |
| Stage（予選・決勝など） | `Stage`（`:484`） | カテゴリの中の1つの競技段階。**1 Stage = 1競技方式**（リーグかトーナメントのどちらか、`stage_type`、`:491`） | 【実装済】 |
| リーグ / グループ | `Group`（`:1075`） | リーグ Stage の中の1つの組（例: Aリーグ） | 【実装済】 |
| トーナメント / ブラケット | `TournamentBracket`（`:1729`） | トーナメント Stage の中の1つの山。1つの Stage に複数持てる | 【実装済】 |
| 参加者・ペア・組 | `Participant`（`:593`） | **出場枠**。選手個人ではない。選手1・選手2の2名を持つ（ダブルス） | 【実装済】 |
| 枠（リーグ） | `LeagueEntry`（`:1119`、テーブル名 `core_pair`） | グループの中の1つの位置。参加者が入るか、進出元（例: Aリーグ1位）が入る。テーブル名・項目名に旧い呼び名 pair が残る（下の「呼び名の揺れ」） | 【実装済】 |
| 枠（トーナメント） | `TournamentEntry`（`:2138`） | ブラケットの中の1つの位置。項目名に pair が残る（`pair_code`、`source_pair`） | 【実装済】 |
| 対戦（リーグ） | `RoundRobinMatch`（`:1367`） | リーグ内の1試合。roundrobin は旧い呼び名で、再構築では league の名前にする | 【実装済】 |
| 試合（トーナメント） | `TournamentMatch`（`:2401`） | トーナメントの1試合。勝者が次の試合（`next_match`）へ進む | 【実装済】 |
| 進出元 | `AdvancementSource`（`:2626`） | 後の Stage の枠に「どこの何位 / どの試合の勝者・敗者」が入るかの定義 | 【実装済】 |

### 日程・進行

| 画面での呼び名 | コード上の名前 | 意味 | 状態 |
|---|---|---|---|
| コート | `Court`（`:1617`） | 試合をするコート。大会ごと | 【実装済】 |
| 日程区分 | `ScheduleBlock`（`:1658`） | 日や時間帯で分けた進行表の単位。既定は「本日程」（`get_default`、`:1699`） | 【実装済】 |
| 進行表・試合順 | `Schedule`（`:2835`） | 1試合を「日程区分・コート・何試合目」に置いたもの。呼出・開始・終了の状態を持つ（`:2872-2882`） | 【実装済】 |
| 審判 | `Schedule.referee_*`（`:2884` 以下） | 各コートで試合を裁く審判（ソフトテニスでは umpire）。コード上は `referee` という名前 → [I2](improvements.md#i2-審判を-referee-と呼んでいる) | 【実装済】 |

### 番号・キー

| 呼び名 | コード上の名前 | 意味 | 状態 |
|---|---|---|---|
| 番号・抽選番号 | `Participant.entry_code`（`:600`） | 参加者を見分ける番号。カテゴリ内で一意（`Participant.Meta.unique_together`、`:953-956`） | 【実装済】 |
| 枠名 | `slot_label`（`:1202-1206`, `:2388-2392`） | Stage の中の位置を表す名前。保存項目ではなく、`pair_code`（空なら `display_order`）から作る読み取り専用のプロパティ | 【実装済】 |
| 枠コード | `LeagueEntry.pair_code`（`:1143`） / `TournamentEntry.pair_code`（`:2196`） | Stage / ブラケットの中で枠を見分けるコード。項目名の pair は旧い呼び名 | 【実装済】 |
| 試合コード | `TournamentMatch.match_code`（`:2433`） | ブラケット内の試合のコード。`M{n}` は通常の試合、`S{n}` は片側が空く試合（シードの通過用、`iscony/core/services/stage_setup.py`） | 【実装済】 |
| 試合キー | `match_key`（`:1414`, `:2479`、`iscony/core/match_keys.py`） | スコアシートや QR から試合を特定する数字。種別（1=リーグ、2=トーナメント）＋通し番号＋ Damm 法のチェックディジット。表示は `1-123-4` の形 | 【実装済】 |
| レッグ番号 | `TournamentEntry.leg_number`（`:2140`） | トーナメントの組み合わせ表に印刷する通し番号。当日の追加分は「12の2」のように枝番を付ける（`leg_number_label`、`:2168`） | 【実装済】 |
| 当日の変更中 | `DayChangeSession`（`:3283`） | 当日の追加・組み替えをするあいだ、大会の書き込み（結果入力・名簿・Stage など）を止めた状態。「当日の変更を始める」で始め、始めたときに大会全体のバックアップを自動で取る。本部の画面の上に赤い帯が出る（05_league.md 5.9） | 【実装済】 |
| 終える / すべて取りやめる | `day_change_session_finish` / `day_change_session_rollback` | 当日の変更中の終わり方。「終える」は変更を残して書き込みを再開する。「すべて取りやめる」は始めたときのバックアップに戻してから再開する | 【実装済】 |
| 当日の変更の記録 | `DayChangeRecord`（`:3305`） | 当日の追加・取り消し（リーグ・トーナメント）、リーグの移す・入れ替える、組み合わせの確定・解除の記録。捨てるスコアシート（消した試合）と新しくできた試合を、その時点の文字で残す。追加・取り消し・移す・入れ替えるの記録がある Stage は組み合わせ確定を解除できない（05_league.md 5.9） | 【実装済】 |
| 公開トークン | `Tournament.public_token`（`:219`） / `Category.public_token`（`:417`） | 公開URLに使う推測しにくい文字列 | 【実装済】 |
| 申込番号 | （無い） | 参加申し込みの受付番号。将来、申込の側に持たせる（出典: `docs/design_numbering.md`, `docs/design_entry_system.md`） | 【未実装】 |

番号の使い分けについて:

- 【実装済】entry_code はカテゴリ内で一意（上の表）。進行表CSVの審判の列（`umpire_entry_code`、見出し「審判番号」）は entry_code で参加者を探す（`iscony/core/csv_headers.py:76`, `iscony/core/views/csv.py:2690-2707`）。
- 【推測】entry_code は「現場で呼ぶ抽選番号」、slot_label は「Stage 内の位置で、人が呼ぶ番号には使わない」という使い分けは、コードで強制しているものではなく、運用と CSV の決まりとして決めたもの。根拠: `docs/design_numbering.md` に「方針決定(2026-11-15)。コードの変更はまだない」とある。コード上、entry_code は自由な文字列。slot_label は保存されている項目ではなく、枠コード（`pair_code`）を返し、空なら表示順（`display_order`）を返す読み取り専用のプロパティ（`iscony/core/models.py:1202-1206`, `:2388-2392`）。

### 呼び名の揺れ

- 【実装済】開発の初めの頃の呼び名が、コードに残っている。画面に出る文言はおもに「リーグ」「枠」で、「ラウンドロビン」は画面に出ない。「ペア（枠の意味）」も画面にはほぼ出ないが、例外がある（当日の追加・組み替えの画面の説明文「ペア割り付け画面で外しても枠と番号は残ります」、`iscony/core/templates/core/day_addition_form.html:35`）。
  - **roundrobin（リーグのこと）**: モデル `RoundRobinMatch` / `RoundRobinMatchLeg`（`models.py:1367`, `:1529`）、`Schedule.round_robin_match`（`:2858`）、テンプレート `_round_robin_*.html` など7つ、URL `/round-robin-match/…`（`iscony/core/urls.py:271`）、スナップショットの JSON のキー `round_robin_matches`（`iscony/core/services/snapshots.py:81`）。コード全体で `round_robin` / `RoundRobin` が約1,100か所（テストとマイグレーションを除く）。
  - **pair（枠・対戦する側のこと）**: リーグの枠のテーブル名 `core_pair`（`models.py:1173`）、`pair_code`（リーグ・トーナメントの両方、`:1143`, `:2196`）、試合の両側 `pair1` / `pair2`（`RoundRobinMatch`、`TournamentMatch`、逆参照名 `rr_pair1` / `rr_pair2`）、`pair1_games` / `pair2_games`、`GroupRanking.pair`、`TournamentEntry.source_pair`（`:2204`）、団体戦の勝者側の値 `"pair1"` / `"pair2"`（`:1534-1537`）、URL `/pair/<id>/…`（`urls.py` に13本）、CSV の英語の別名 `pair1` / `pair2`（`iscony/core/csv_headers.py:69-70`）。コード全体で約3,000か所（71ファイル）。
  - 画面では参加者（Participant）を「ペア」と呼ぶこともあり、「pair」が出場枠（参加者）と Stage の中の位置（枠）の両方の意味で使われている。
  - バックアップの JSON はモデルのラベル（`_meta.label_lower`。例: `core.roundrobinmatch`、`core.leagueentry`）を使って中身を持つ（`iscony/core/services/backups.py:25-26`, `:79`）。名前を変えると、古いバックアップ・スナップショットの読み込みに変換が要る。
- 【未実装】再構築では、**roundrobin という名前は使わず league に統一する**。**枠・対戦する側の名前に pair は使わない**（2026-12-03 の決定）。新しい名前は再構築の設計のときに決め、この仕様書では候補として [I1](improvements.md#i1-リーグとトーナメントまわりの名前の揺れpair--roundrobin) に挙げるだけにする。
- 【実装済】画面に出る文言は「スコアシート」に揃っている。根拠: `iscony/core/templates/` に「採点票」という文字列は無く、「スコアシート」は13ファイルにある（`grep` で確認）。
- 【実装済】一方、コードの中には「採点票」が残っている。画面には出ない部分なので、動作には影響しない。
  - views の docstring・コメント（例: `iscony/core/views/pdf.py:4`, `:404`, `iscony/core/views/tournament.py:1388`）
  - URL名・関数名は英語の `score_sheet`（例: `score_sheet_pdf`、`bulk_score_sheet_select`）
  - → 用語を揃えるかどうかは [I4](improvements.md#i4-スコアシートと採点票の呼び名が混在) に記載

## 1.5 設計原則

`AGENTS.md` の設計方針について、コードでの実装状況を付けます。

| 原則 | 状態 | 根拠・補足 |
|---|---|---|
| `Participant` は選手個人ではなく出場枠として扱う | 【実装済】 | 1件に選手1・選手2を持ち、選手の交代は `current_player*` で表す（`models.py:593` 以下）。選手個人のマスタはない |
| 1 Stage = 1競技方式。リーグとトーナメントを同じ Stage に混ぜない | 【一部実装】 | できていること: `Stage.stage_type` は league / tournament のどちらか一方（`models.py:491`）。アプリの Stage 追加画面は方式に応じてグループかブラケットの一方だけを作る（`views/stage.py:1058`）。足りないこと: モデルでは保証していない。`Group.stage` と `TournamentBracket.stage` は方式を問わずどの Stage も参照でき（`models.py:1086-1091`, `:1845-1850`）、Django 管理画面でも方式の一致を確かめていない（GroupAdmin `iscony/core/admin.py:164-180`、TournamentBracketAdmin `:407-435`、共通の確認 `iscony/core/draw_confirmation_admin.py:49-61`）。→ [I5](improvements.md#i5-stage-の方式とグループブラケットの対応をdbで保証していない) |
| DB上の Stage は分け、運営の流れは画面の導線と表示順でつなぐ | 【実装済】 | Stage の順は `display_order`。カテゴリの Stage を並べて見せる画面 `category_stage_overview`（`iscony/core/urls.py:113`）。Stage 間のつながりは `Stage.advancement_source_stage` と `AdvancementSource` |
| 管理メニューと当日運営の導線を分ける | 【実装済】 | ロゴ下は試合選択・QR/キー検索・進行表・カテゴリを維持し、所有者・superuserに「大会管理」を追加。大会管理のHTML GET画面には左のツリーを常設し、現在位置とカテゴリの枝を開く。`maintenance_menu` は短い案内の入口。管理者の☰は廃止、本部作業者の上部リンク・☰は維持（[URL対応表](admin_menu_urls.md)、`core/admin_menu.py`） |
| 結果入力係と、組み合わせや Stage を変更できる係を分ける | 【未実装】 | 本部作業者のメニュー別許可は3回目（1.2節）。出典: `docs/design_tournament_access.md`, `docs/manual_tournament_setup_flow.md` |
| CSV は初期投入、画面編集は確認・微修正・当日対応 | 【一部実装】 | できていること: 参加者・Stage枠・進行表の CSV 取込と、画面での微修正・当日対応（選手変更、当日の追加・組み替え、試合の移動）。足りないこと: 画面だけで最初から作る流れ（1.3節） |
| `Stage` は内部の概念で、運営者には前面に出しすぎない | 【一部実装】 | できていること: 公開画面のテンプレート（`templates/core/public*.html`）には Stage という言葉が出てこない（`grep` で確認）。足りないこと: 管理画面には「Stage管理」「Stage進行」など Stage という言葉がそのまま出ている（11章で詳しく書く） |
| トーナメント表の片山表示と両山表示の違いを無理に潰さず、部品単位で共通化する | 【実装済】 | `iscony/core/rendering/` を部品（ジオメトリ、ラベル、テキストブロック、決勝、優勝者表示、分割）に分けている（13章） |

## 1.6 To-Be（この章に関わる予定）

詳細と依存関係は [17_roadmap.md](17_roadmap.md) にまとめます。

- 【実装済】大会の所有者1人と superuser のアクセス制御。【実装済】本部作業者のメニュー別許可（3回目）。
- 【未実装】オンラインでの参加申し込み（`docs/design_entry_system.md`）
- 【一部実装】団体戦。詳細は [17_roadmap.md](17_roadmap.md) に書く。
  - できていること: カテゴリの星取スコアの設定（`scoring_mode` / `star_entry_mode`）と、星取スコアの検証・入力（`iscony/core/validators.py:58`, `iscony/core/views/tournament.py:249`）
  - 足りないこと: チーム・所属・オーダー表の管理（`docs/design_team_competition.md`）
- 【未実装】他の競技への拡張（[Q1](open_questions.md#q1-対象とする競技の範囲) の回答で、拡張を前提にすることが決まった）。関連する記述: `TODO.md:148`（スコアシートの帳票を他競技にも流用できる設計にしたい）。対象とする競技・方式（セット制、得点制、シングルスなど）の範囲は 17章で整理する。
- 【実装済】大会の個人所有（0084）。個人アカウントを使い、共有しない運用とする。
- 【一部実装】本部・結果入力の画面のスマホ・タブレット対応（1.2節「想定する規模と端末」を参照）
- 【一部実装】画面だけで大会を作る流れ（`docs/manual_tournament_setup_flow.md`）。1.3節「大会の作成と、画面だけでの準備」と同じ範囲。
  - できていること: 大会・カテゴリ・Stage・参加者の追加画面と、枠への割り当て
  - 足りないこと（【未実装】）: 大会の新規作成画面と、最初から最後まで案内する一連の導線

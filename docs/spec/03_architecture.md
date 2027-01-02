# 3. アーキテクチャ

この章では、iscony を動かす土台をまとめます。対象は、技術スタック、コードの層の分け方、1回のリクエストの流れ、設定値、静的ファイルと本番への配置、テストの構成、非機能要件です。
業務の中身（リーグ・トーナメント・進行表など）は 4章以降に書きます。認証と権限は、ここでは仕組みの位置だけを書き、詳しくは 16章に書きます。

- 調査の基準: commit `2f7d8d9`。
- この章のパスは、`config/` と `core/` で始まるものは `iscony/` からの相対パスです（例: `core/middleware.py` は `iscony/core/middleware.py`）。それ以外（`requirements.txt`、`requirements-dev.txt`、`THIRD_PARTY_NOTICES.md`、`.gitignore`、`docs/…`）はリポジトリのルートからのパスです。
- 行数は、調査時点のファイルの行数です（`wc -l`）。

## 3.1 技術スタック

| 種類 | 使っているもの | バージョン | 状態と根拠 |
|---|---|---|---|
| 言語 | Python | 3.12.13 と 3.14.8 で動作確認済み（開発環境の venv は 3.14.10） | 【実装済】`requirements.txt:2` のコメント |
| Web フレームワーク | Django | 6.1.2 | 【実装済】`requirements.txt:3` |
| DB | PostgreSQL（ドライバは psycopg 3） | psycopg 3.3.6 | 【実装済】`config/settings.py:88-98`, `requirements.txt:6-7`。`django.contrib.postgres` を使っている（`config/settings.py:42`） |
| PDF の生成 | reportlab（文字・QR コードの描画）と pypdf（台紙の PDF への重ね合わせ） | reportlab 5.1.0, pypdf 6.21.2 | 【実装済】`core/views/pdf.py:18-28`, `requirements.txt:8,11` |
| PDF の日本語フォント | Noto Sans JP（TTF をリポジトリに同梱） | — | 【実装済】`core/static/core/fonts/NotoSansJP-Regular.ttf`、読み込みは `core/views/pdf.py:82-87` |
| QR コードの読み取り（ブラウザ） | jsQR（min.js を同梱） | — | 【実装済】`core/static/core/js/jsQR.min.js`、使う画面は `core/templates/core/reception_match_search.html:64`。ブラウザの BarcodeDetector が使えないときの代わり（10章） |
| 画面 | サーバー側で HTML を作る（Django テンプレート）。JS は素の JavaScript だけで、フロントエンドのフレームワークやビルド工程はない | — | 【実装済】`core/templates/`, `core/static/core/js/` |
| 間接的な依存 | asgiref, sqlparse（Django）、pillow, charset-normalizer（reportlab）、tzdata | — | 【推測】コードから直接 import していないため、依存先のライブラリが必要とするものを固定していると判断した（`requirements.txt:4-5,9-10,12`） |
| 開発用 | Playwright（ブラウザでの表示確認） | 1.64.1 | 【実装済】`requirements-dev.txt:3`。テストからは使っていない |

- 【実装済】Django アプリは `core` の1つだけです（`config/settings.py:34-43`）。プロジェクト設定は `config/` にあります。
- 【実装済】ライセンス表記は `THIRD_PARTY_NOTICES.md` と `core/static/core/licenses/` にあります（jsQR、Noto Sans JP）。

## 3.2 層の構成と役割

### 層の図

```mermaid
flowchart TD
    URL["core/urls.py<br/>URL と view の対応・公開画面のキャッシュ"]
    MW["core/middleware.py<br/>初回パスワード変更・ログイン・所有者確認・足番号キャッシュ・当日の変更中の書き込み止め"]
    V["core/views/<br/>画面の処理"]
    F["core/form_defs/<br/>入力フォーム"]
    S["core/services/<br/>DB を更新する業務処理"]
    SEL["core/selectors/<br/>読み取り専用の集計"]
    H["core/helpers/<br/>表示整形・小さな計算"]
    R["core/rendering/<br/>トーナメント表の SVG"]
    T["core/templates/ + templatetags/<br/>HTML"]
    M["core/models.py<br/>モデル（保存時の採番などを含む）"]

    MW --> URL --> V
    V --> F
    V --> S
    V --> SEL
    V --> H
    V --> R
    V --> T
    V --> M
    T --> H
    T --> M
    F --> M
    F --> S
    S --> SEL
    S --> M
    SEL --> M
    SEL --> R
    R --> SEL
    R --> M
    R --> H
    H --> M
    M --> H
    SEL -. 逆向きの依存 .-> V
```

- 矢印は import の向きです。views はモデルも直接使います（例: `core/views/dashboard.py:37`）。
- form_defs は services の関数で入力を確かめることがあります（`core/form_defs/league.py:11`）。services は selectors を使います（`core/services/operations.py:55`）。
- rendering と selectors は互いに import しています。rendering の入口は selectors で DB から回戦のデータを集めてから描きます（`core/rendering/tournament_svg_builder.py:20`, `:340-344`）。selectors はスコアシートの事前印刷で rendering の文字の作り方を使います（`core/selectors/score_sheet_preprint.py:5`）。
- helpers と models も互いに import しています（`core/helpers/organization.py:2`、`core/models.py:14`）。templatetags はモデルを直接引きます（`core/templatetags/core_extras.py:13-25`）。
- 点線は、本来の向きと逆の依存です（`core/selectors/score_sheet_preprint.py:66` が `core/views/pdf.py` の関数を import している）。→ [I20](improvements.md#i20-業務処理と描画処理が-views-に残っている)

### 各層の役割

| 層 | 場所 | 役割（パッケージの説明文より） | 大きさ | 状態 |
|---|---|---|---|---|
| 設定 | `config/` | 設定、ルート URL（`''` → `core.urls`、`isconyadm/` → Django 管理サイト） | — | 【実装済】`config/urls.py:20-23` |
| URL | `core/urls.py` | URL と view の対応。公開画面4つにキャッシュを付ける | 853行、`path(` 141個（2026-12-14、`667f66a`。`e72bb29` で +1枠を足す URL 2本を消した） | 【実装済】 |
| ミドルウェア | `core/middleware.py` | ログイン必須と、足番号の判定キャッシュの範囲を決める（3.3）。当日の変更中は、その大会への書き込みを止める（2026-12-14、05章 5.9） | 141行 | 【実装済】 |
| views | `core/views/`（16ファイル（2026-12-14。`day_addition_forms.py` と `day_change_session.py` が増えた）、引数に `request` を取る関数 165個（うち名前が `_` で始まる内部用 26個。2026-12-14、`667f66a` で構文で数えた）） | 画面の処理。フォームを受け、services を呼び、テンプレートに渡す | 合計 約1.7万行。最大は `dashboard.py` 4,608行、`csv.py` 2,998行、`league.py` 2,145行（2026-12-14、`667f66a`） | 【一部実装】下の「層の分け方の進み具合」 |
| form_defs | `core/form_defs/`（`csv` / `fields` / `league` / `reception` / `schedule` / `setup` / `tournament`） | 画面の領域ごとの入力フォーム。`core/forms.py` は古い import 先を残すための入口で、中身は form_defs を再公開するだけ | 合計 約1,500行 | 【実装済】`core/form_defs/__init__.py:1-7`, `core/forms.py:1-8` |
| services | `core/services/`（15ファイル。2026-12-14 に `day_change_session.py` が増えた） | DB の状態を変える業務処理。`operations.py`（結果保存・順位計算・後続 Stage への反映・進行表）、`backups.py`、`snapshots.py` など | 合計 約7,900行（2026-12-14、`667f66a`）。`operations.py` が 4,195行 | 【実装済】`core/services/__init__.py:1-19`。`__init__` が `operations` などを `*` で再公開している（`:21-24`） |
| selectors | `core/selectors/`（6ファイル） | 読み取り専用の集計（足番号、公開進行表、移動履歴、スコアシートの事前印刷、ブラケット、進出元のラベル） | 合計 約350行 | 【一部実装】使い始めたところで、ほかの読み取り処理は views や services に残っている（`docs/review_followups.md`） |
| helpers | `core/helpers/` | DB を更新しない小さな共通処理（表示整形、URL・応答の補助、ブラケットの枠数やシード順の計算、キャッシュ）。業務の更新・CSV や PDF の画面処理・SVG 固有の処理は置かない | 合計 約870行 | 【実装済】`core/helpers/__init__.py:1-19` |
| rendering | `core/rendering/` | トーナメント表の SVG 生成。DB 更新やフォーム処理はしない。views からは `tournament_svg_builder` を呼ぶ。パッケージの説明は「受け取ったデータを変換するだけ」だが、実際は入口の関数が selectors で DB から回戦のデータを読んでから描く（`core/rendering/tournament_svg_builder.py:340-344`） | 合計 約3,300行 | 【実装済】`core/rendering/__init__.py:1-9`。詳細は 13章 |
| templates | `core/templates/core/`（112ファイル、2026-12-14）、`core/templates/registration/login.html` | HTML。`base.html`（2,443行）が全画面の共通レイアウトとメニューを持つ | — | 【実装済】 |
| templatetags | `core/templatetags/core_extras.py` | 表示用のフィルタ・タグ。共通メニューに出す大会（大会コードと公開トークン）を、テンプレートの変数や URL の引数から探す | 579行。当日の変更中の帯を出すかを決めるタグ（`current_day_change_session`）もある | 【実装済】`core/templatetags/core_extras.py:97`, `:408-469` |
| models | `core/models.py` | 30 モデル（2026-12-11 に当日の変更の記録の4つ、2026-12-14 に当日の変更中 `DayChangeSession` を足した）。11 モデルが `save()` を上書きし、採番などの副作用を持つ（2章 2.9） | 3,360行（2026-12-14、`2820ec8`） | 【実装済】 |
| シグナル | `core/color_signals.py` | 大会の新規作成時に、カテゴリ色のパレットを作る | 10行 | 【実装済】`core/color_signals.py:7-10`、登録は `core/apps.py:7-8` |
| 管理サイト | `core/admin.py`, `core/draw_confirmation_admin.py` | Django 管理サイトへの登録（20か所）。組み合わせ確定後に構造の項目を変えられないようにする仕組みを、管理サイトにも入れている | 598行 + 73行 | 【実装済】`core/draw_confirmation_admin.py:1`。詳細は 8章・16章 |
| 管理コマンド | `core/management/commands/backfill_advancement_source_stage.py` | `AdvancementSource` から `Stage.advancement_source_stage` を補完する（`--dry-run` あり） | 95行 | 【実装済】`:7-15`。【推測】項目を追加したときの一度きりの移行用（根拠: 名前が backfill で、ほかから呼ばれていない） |
| その他のモジュール | `core/constants.py`, `core/match_keys.py`, `core/validators.py`, `core/csv_headers.py` | 定数、試合キーの採番とチェック数字、入力チェック、CSV 見出しの日本語名 | 各 100行前後 | 【実装済】 |

### 層の分け方の進み具合

- 【一部実装】views / services / selectors / helpers / rendering への分け方
  - できていること:
    - 古い1ファイルの構成（`views.py`、`tournament_views.py`、`league_views.py`、`forms.py`、`services.py`）を、領域ごとのファイルに分けた（経緯は `docs/view_helper_refactor_plan.md`）。
    - DB を更新する処理の多くは services にあり、`transaction.atomic` と `select_for_update` も主に services で使っている（2026-12-14、`667f66a` で、services に `atomic` を含む行が 70、`select_for_update` を含む行が 49）。
    - SVG の描画は rendering に、フォームは form_defs に分かれている。
  - 足りないこと:
    - views にも DB の更新が残っている。`.save(` / `.delete(` / `.create(` / `.update(` の呼び出しが `views/dashboard.py` に 37か所、`views/csv.py` に 36か所、`views/stage.py` に 23か所ある（2026-12-09 時点。ほかに `get_or_create` / `update_or_create` などもある）。`views/stage.py` は `select_for_update`（2か所）、`views/csv.py`・`dashboard.py`・`league.py`・`stage.py` は `transaction.atomic`（合計 17か所）を自分で使っている。CSV 取込の業務処理（例: `import_stage_slots`）も views にある（`docs/review_followups.md`）。
    - PDF の生成処理（reportlab・pypdf を使う部分）が `views/pdf.py`（1,873行）にある。
    - selectors から views への逆向きの import がある（`core/selectors/score_sheet_preprint.py:66`）。
    - `services/operations.py`（4,165行）に複数の領域が混ざっている。
    - `docs/view_helper_refactor_plan.md` が目指す最終構成（`views/tournament_pages.py` など、services を `league_results.py` などに分ける）には、まだなっていない。
    - → [I19](improvements.md#i19-ファイルが大きすぎる)、[I20](improvements.md#i20-業務処理と描画処理が-views-に残っている)

## 3.3 リクエストの流れ

```mermaid
sequenceDiagram
    participant B as ブラウザ
    participant MW as ミドルウェア
    participant U as urls.py
    participant C as 公開画面のキャッシュ
    participant V as view
    participant S as services / selectors
    participant DB as PostgreSQL

    B->>MW: リクエスト
    Note over MW: セッション・CSRF・認証（Django 標準）
    MW->>MW: IsconyLoginRequiredMiddleware<br/>足番号の判定キャッシュを開始
    MW->>U: URL を解決
    U->>MW: 解決した view を渡す（process_view）
    Note over MW: IsconyLoginRequiredMiddleware<br/>未ログインならログイン画面へ<br/>（@login_not_required の view は除外）
    Note over MW: DayChangeSessionMiddleware<br/>当日の変更中の大会への書き込み（POST など）は<br/>通すもの以外 423 で止める
    alt 公開画面（4つ）
        U->>C: キャッシュがあれば返す（5秒）
        C->>V: なければ view を実行
    else それ以外
        U->>V: view を実行
    end
    V->>S: 業務処理・集計
    S->>DB: 読み書き（更新は transaction + 行ロック）
    V->>B: HTML / PDF / CSV / JSON
    Note over MW: 応答を返したら、足番号の判定キャッシュを捨てる
```

### 大会管理の左メニュー（2026-12-28）

- `core/admin_menu.py` の `MENU_TARGETS` に表示対象と現在項目、`NO_MENU_URLS` に非表示対象を明記する。`OWNER_ONLY_URLS`・`MENU_URLS` の全URLが片方だけに含まれることをテストし、新規画面の分類を必須にする。[対応表と非表示一覧](admin_menu_urls.md)。
- `owner_admin_navigation` タグはビューの大会とログインユーザーの所有権（またはsuperuser）を確認する。本部作業者、未ログイン、公開、大会外にはツリーを作らない。表示対象の画面をテンプレート描画するときはHTTPメソッドに関係なく表示し、入力エラーによるPOSTの再表示でも現在位置を維持する。カテゴリ・Stage・日程区分は各1クエリ、当日変更セッションは既存のリクエスト内キャッシュを共有する1クエリで、件数によらずツリー単体4クエリ。既存の変更中表示とセッション取得を共有するため、大会管理入口の共通ベース描画に対する増加は3クエリ。現在位置の関連オブジェクトが未取得の画面では、その解決に定数個のクエリが別途必要。カテゴリは選択項目の枝だけ初期展開し、カテゴリ名は開閉専用。
- `base.html` のロゴ下4リンクを維持し、所有者には右端に「大会管理」を追加する。所有者側の☰を廃止し、ログアウトは右上、公開表示と保存・復元はツリーへ。本部作業者の上部リンクと☰には変更なし。公開表示は公開中かつpublic_tokenありの場合だけ新しいタブで開く。
- `maintenance_menu` のURLを維持し、本文は大会名・短い案内・変更中の通知にする。旧3段一覧を廃止。CSV取込各画面にフォーマットとStage枠／進行表のCSV書き出し（日英の見出しを含む）が既存のまま残る。旧メニューだけに入口があった採点票の一括出力は「日程・コート › 採点票の印刷」に残す。印刷対象の選択画面にはツリーを出さない。
- 幅280pxのツリーと `minmax(0, 1fr)` の本文で構成。現在項目がツリー内の表示範囲外ならツリーだけスクロールして見せる。本文の横に長い表やドラッグの座標系を変えるoverflow・transformは設定しない。ツリーだけ縦スクロールでき、stickyの上端と高さは `--site-chrome-sticky-height` に追従。印刷では非表示。
- 日程区分の配置画面と進行表の詳細は、固定操作部の高さと最後の表の枠からページ末尾までの余白・ボタンの高さを測り、表の最大高さから差し引く。本文の最下部でも最後の表のコートヘッダを固定操作部の下に保つ。未配置の試合パネルにも同じ高さ補正を適用し、件数が多いときも表の下端を押し広げない。所有者の左メニュー有無に依存しない。load・resize・ResizeObserverに加え、モード切替・内容の開閉・表示切替でも測り直す。測定時は前回の高さ補正を外して循環を防ぎ、最大高さには240pxの下限を設ける（固定部分や末尾の内容が画面の大半を占める場合は、下限を優先する）。進行表マップの通常スクロールは維持する。
- CSSのレイアウト幅820px以下ではツリーを隠し、本文上の「メニュー」ボタンで開閉する。`aria-expanded` と現在項目の `aria-current="page"` を付ける。既存のviewport指定は追加しないため、viewport未指定の実機では約980 CSS pxのレイアウト幅になることがあり、端末の物理幅が820px以下でもPC配置になる。幅判定はCSS viewportが基準。
- 「続けて開く」の枠は今回の対象外。モデル・マイグレーションの変更なし。

### 日程区分の配置画面の範囲移動（2026-12-31）

- 【実装済】配置画面（`core/templates/core/schedule_block_detail.html`）の「移動」は `move_schedule_range_api` → `core/services/operations.py` の `move_schedule_range` を使います。同じコートで上へ動かすときは落とした試合の直前、下へ動かすときは直後に範囲を差し込みます。直下の試合に落とすと入れ替わり、範囲内に落とすと何もしません。試合のない位置（空きマス・末尾）や別コートへは、従来どおり指定位置へ差し込みます。
- 【実装済】同じコートで下の試合の直後に入れるときは、落とした試合の次の試合が呼出済・試合中・完了・結果入力済なら拒否します。次の試合がなければ確認しません。落とした試合自体のロックは拒否の理由にしません。移す範囲自体のロック確認は従来どおりです。それ以外の移動では、従来どおり差し込み先の試合のロックを確認します。
- 【実装済】ドラッグと「移動先を選ぶ」でのタップは同じ差し込み規則です。直後に入れる移動先はマスの下側の太線、それ以外は従来の枠で示します。進行表（`schedule.html` / `schedule_headquarters_map.js`、`move_schedule_with_ghost`）の当日の移動と、単独の `move_schedule` はこの変更の対象外です。

### ミドルウェア

- 【実装済】順番は Security、Session、Common、Csrf、Authentication、`HqWorkerMiddleware`、`InitialPasswordChangeMiddleware`、`IsconyLoginRequiredMiddleware`、`TournamentAccessMiddleware`、Messages、`DayChangeSessionMiddleware`、XFrameOptions（`config/settings.py` の `MIDDLEWARE`）。
- `HqWorkerMiddleware` は未ログインのときだけセッションの作業者ID・session_version と現在の有効状態を照合し、`request.hq_worker` を設定する。不一致、または大会の所有者が存在してis_active=Falseならclear_worker_sessionで作業者記録を消す。ownerがnullなら従来どおり。入口も無効な所有者の大会ではGET/POSTとも404。アカウント認証を優先する。
- 有効な作業者は `IsconyLoginRequiredMiddleware` のログイン要求を通過する。`TournamentAccessMiddleware` は設定のテスト用無効化より先に、作業者の許可URL集合・大会一致・見るのGET/HEAD制限（`category_print_settings_api` のPOSTだけは例外）を検証し、同じ大会の許可外を403にする（base.htmlの案内と本部へのリンク。_api末尾またはAccept/X-Requested-WithでJSONを要求するとsuccess=falseとerrorのJSON）。別大会・大会不明・未知URL・管理サイトは404のまま。公開URLと入口・退出だけは例外。大会一覧・管理画面も作業者には開かない。
- 印刷URL（2026-12-26）: `category/<int:category_id>/print/`（`category_print`、GET）と `category/<int:category_id>/print/settings/`（`category_print_settings_api`、POST JSON）を `TOURNAMENT_URL_LOOKUPS` と `MENU_URLS["view"]` に登録。所有者・superuser・同大会の有効な本部作業者が使える。APIはpaper/orientation/stage_id/columns/continueを受け付け、型・範囲・方式違いは400、他カテゴリのStageは404。全項目を検証してからまとめて保存する。見る権限のPOST例外はこの保存APIだけ。CSRFと大会境界・既存の当日変更中の書き込み制限は維持する。
- `core/hq_worker_access.py` に5メニューと `OWNER_ONLY_URLS` を明記。全大会URLをどちらか一方へ分類し、許可URLの実在をテストする。進行表印刷・進行マップの個別ログインデコレータも作業者を認め、権限はミドルウェアで検証する。
- 「結果入力」は試合選択・QR/キー検索・スコア入力・順位編集・進行状態の更新と、リーグ枠のリタイア操作画面（`league_entry_action`）・リタイア（`retire_pair`）・取り消し（`cancel_retire_pair`）を許可する。操作画面は表示とリタイア・取り消しへの入口だけで、ペア編集・削除・枠変更は扱わない。追加試合の追加・編集、差し替え取消、本部コメント保存、公開URLのQR PDFは所有者専用。
- 当日の変更を始める・終える・取りやめる（`day_change_session_*`）は所有者だけ。「当日の変更」を許可した作業者は、所有者が始めてから当日の追加・組み替えを行う。
- 作業者として入っている端末では、退出するまでログイン画面も404になる。所有者がその端末でログインするには、先に作業者として退出する。
- 入口POSTは行ロック内で失敗回数を更新し、10回で15分ロック。成功はセッションID更新・ブラウザを閉じるまでの有効期間。管理画面と入口はキャッシュしない。資格情報の作り直し・停止/再開はsession_versionを増やす。所有者の管理画面はビュー内でも所有者またはsuperuserを確認する。
- 共通context processorとbase.htmlで作業者の共通メニューを制限する。共有キャッシュを使う公開画面には作業者名や専用リンクを出さない。画面内のリンク・フォーム・操作用data属性も `can_use` タグで制限する。タグとミドルウェア・ナビゲーションは `worker_can_use(worker, url_name, method="GET")` を共用し、アカウント利用者はタグで常に許可。管理メニュー・名簿・当日の変更セッション・追加対戦・日程区分管理・Stageペア管理などの未許可操作は非表示。赤い帯は作業者には「本部が当日の変更中です」の説明だけ。進行表は結果入力=result_input、PDF=score_sheet、移動/審判=schedule_opsでボタンと操作先属性を制限し、結果表示は常に表示。JSは保存モードが非表示なら利用可能なモードへ戻す。`core/test_hq_worker_visibility.py` はメニュー単独・全部・見るだけと変更中のHTMLのURLを解決して検証し、所有者表示・403/404も検証する。DayChangeSessionMiddlewareの書き込み停止は作業者にも従来どおり効く。
- バックアップはHqWorkerを収集・取込許可から除外し、復元で現在の作業者を保持する。スナップショット・複製にも含めない。0085より前の移動履歴の作業者名は空文字で復元する。
- `InitialPasswordChangeMiddleware.process_request` は変更必須のログイン済みユーザーをパスワード変更へ移す。URL 未解決・管理画面・公開画面も対象。通すのは変更・完了・ログアウト・静的ファイルだけ。`core/views/account.py` の `InitialPasswordChangeView` は Django の PasswordChangeView を使い、変更成功時に印を外し、標準の update_session_auth_hash でログインを保つ。管理画面の `IsconyUserAdmin.save_model` と管理者ポータルの追加・再設定が変更必須の印を付ける。
- `TournamentAccessMiddleware.process_view` は GET/POST など全メソッドで所有者を確認する。superuser はすべて許可。`PUBLIC_URLS` に明記した公開4 URL（`public_tournament_detail`、`public_category_results_id_token`、`public_category_results_token`、`public_schedule_view_token`）、大会に関係しない URL（変更・完了含む）、isconyadm/ 以下は対象外。管理画面は Django 標準のスタッフ・モデル権限を使う。
- それ以外は `resolve_request_tournament` で大会を引き、owner_id が本人と違う場合・大会を引けない場合は404。削除済みバックアップの復活だけは TournamentBackup.owner_id で確かめる。管理画面以外の全 URL は、大会コード・`TOURNAMENT_URL_LOOKUPS`・`PUBLIC_URLS`・`TOURNAMENT_UNRELATED_URLS` のちょうど1つに分類され、名前なし・重複・漏れがないことを `core/test_tournament_ownership.py` の `TournamentURLClassificationTests` で検証する。
- 【実装済】管理者ポータルの9 URL（`admin_portal` / `admin_portal_account_add` / `admin_portal_account_detail` / `admin_portal_account_password` / `admin_portal_account_deactivate` / `admin_portal_account_activate` / `admin_portal_tournaments` / `admin_portal_tournament_owner` / `admin_portal_deleted_backups`）も`TOURNAMENT_UNRELATED_URLS`に分類する。superuser専用で、一般・staff・作業者は404。入口は右上と、nextなしでのsuperuserログイン後。LoginViewを継承した`AccountLoginView.get_default_redirect_url`で分岐し、安全なnextと初回変更の強制を保つ。LOGIN_REDIRECT_URLの値は変えない。
- 一覧は状態・ユーザー名部分一致で検索しCount(owned_tournaments)をannotate。追加・再設定はvalidate_passwordの既存日本語エラー変換を共用し、作成時は一般権限と変更必須の状態行を同じatomicで保存。再設定・無効化・有効化POSTは対象をselect_for_updateして自己/superuserを404で拒否する。再設定はset_passwordとmust_change_password=True、既存セッションは次回リクエストの認証ハッシュ照合で無効になる。無効化はUser.is_active=Falseと全所有大会の非公開化を同じatomicで保存。有効化は公開を戻さずメッセージで案内する。画面とURL・詳細仕様は[大会アクセス設計「管理者ポータル」](../design_tournament_access.md#管理者ポータル12回目2026-12-17実装)。
- 【実装済】ポータルの共通includeでアカウント・大会・削除した大会を切り替える。トップには開催日が今日〜7日後（両端含む）またはDayChangeSession.outcome=""の大会を表示し、開催日昇順・空は最後・同日pk順。大会一覧は全大会を-start_date・pk順、削除した大会はTournamentBackup.tournament=nullを-created_at・pk順で表示する。両一覧は所有者ユーザー名・大会名・コードへのq（icontains）検索と解除に対応。ownerはselect_related、当日変更中はExistsで取得し、バックアップのpayloadはdeferする。
- 【実装済】`admin_portal_tournament_owner`は大会情報と有効・非superuser・現所有者以外の候補（ユーザー名順）を表示。候補なしでは送信ボタンを出さない。POSTはatomic内で大会と新所有者をselect_for_updateで再取得し条件を再確認する。大会がなければ404、候補不正はフォームエラー。Tournament.ownerとその大会に紐づく保存済みバックアップのownerを一括更新し、成功メッセージを表示してポータルの大会一覧へ戻す。所有者なしからの割り当ても可能。削除済み・他大会のバックアップ、本部作業者、is_publicは変えない。当日変更中でもURL分類により通す。モデル変更・マイグレーションはない。既存tournament_listの一覧・検索と復活処理には影響しない（新規作成ボタンは別途追加済み）。
- 【実装済】管理者ポータルの詳細または管理サイトのユーザー変更画面から、superuser専用のアカウント削除画面（`accounts/<int:user_id>/delete/`、`account_delete`）へ進む。ZIPは同パスの`backup.zip`（`account_delete_backup_zip`）。両URLは`TOURNAMENT_UNRELATED_URLS`に分類し、ビューでsuperuserを確認する。一般アカウントは404、未ログインはログインへ。本部作業者は既存の分岐で404。
- 対象がsuperuser・管理者自身、または開催日が今日の前後7日（両端含む）の大会を持つ場合は止め、赤で理由を出す。開催日未設定・当日の変更中は止めない。対象の大会・作業者数・保存済みバックアップ件数を表示し、ZIPダウンロードとアカウント名の完全一致を必須にする（パスワード不要）。ダウンロード時の対象ID・大会ID集合・保存済みバックアップID集合をセッションに記録し、POST時に条件と集合を再確認する。増減・記録なしは再ダウンロードを求める。
- ZIPは現在の大会のその時点のバックアップと、所有者の削除済み大会の保存済みバックアップを格納する。`build_tournament_backup`でDB保存なしに組み立て、`backup_file_data`で通常ダウンロードと同じ取込可能なJSONへ変換する。削除は対象行をロックしたtransaction.atomicで、大会→対象所有者の保存済みバックアップ→アカウントの順。自動バックアップは取らず、例外時は全取消。他所有者のデータは残す。完了後はセッション記録を消して管理者ポータルへ戻す（キャンセルも同じ）（`core/views/account_delete.py`、`core/test_account_delete.py`）。詳細は[大会アクセス設計](../design_tournament_access.md)。
- バックアップの取り込み・復元・削除済み大会の復活では、全外部キーの参照先をpayload内または明示した許可一覧（大会の所有者・スコアシートの様式、移動履歴の操作ユーザー）に限定し、保存前に検証する。所有者と様式は既存の扱いを維持し、移動履歴の `created_by` はシステム内に存在すれば保持、存在しなければ保存前に未設定にする。
- 削除済み大会の復活は元コードが使用済み、または英大文字・数字・_・- の1〜20文字の決まりに合わない場合に新コード入力を表示し、未使用候補を初期値にする。同じ大会への復元は現在のコードを保持する。入口・所有者確認は既存のまま。詳細は [15章](15_backup_snapshot.md)。
- 公開URLのQR PDFは本部用のため所有者確認の対象。URL 名は `tournament_public_url_qr_pdf`、パスは `tournament/<code>/public-url-qr/`。
- `ISCONY_TOURNAMENT_ACCESS_CHECK` の既定は local_settings 適用後の `ISCONY_LOGIN_REQUIRED`。既存の匿名テストでは無効、新しい認可テストは override_settings で両方を有効にする。
- 【実装済】`IsconyLoginRequiredMiddleware` は Django の `LoginRequiredMiddleware` を継承しています（`core/middleware.py:17`）。
  - ログインしていないと、`LOGIN_URL`（`login`）へ飛ばします（`config/settings.py:146`）。
  - `@login_not_required` を付けた view は除外します。付いているのは、公開の大会トップ（`core/views/dashboard.py:170`）、公開進行表（`dashboard.py:1174`）、公開カテゴリ結果2つ（`core/views/stage.py:1968`, `:1981`）、ログイン画面（Django `LoginView` を継承した `AccountLoginView`、`core/urls.py:66`）、本部作業者の入口・退出（`hq_worker_entry`・`hq_worker_logout`）です。有効な作業者のログイン画面へのアクセスは `TournamentAccessMiddleware` が404にします。
  - 設定 `ISCONY_LOGIN_REQUIRED` が偽なら、ログインを求めません（`core/middleware.py:28-33`）。この設定は、`manage.py test` で起動したときだけ偽になります（`config/settings.py:145`）。→ [I22](improvements.md#i22-テストのときだけログイン必須を切る判定をコマンドライン引数で行っている)
- 【実装済】同じミドルウェアが、リクエストごとに「足番号の判定キャッシュ」の範囲を作ります（`core/middleware.py:18-26`）。
  - トーナメントの足番号を表示するかどうかの判定は、大会全体の TournamentEntry を1回読んで決めます。1回のリクエストの中では、その結果を `ContextVar` に置いて使い回します（`core/selectors/tournament_leg_numbers.py:8-17`, `:20-55`）。
  - リクエストが終わると捨てるので、ほかのリクエストに結果が漏れることはありません。
  - 同期と非同期（ASGI）の両方に対応しています（`core/middleware.py:19-26`）。
  - 足番号の判定の中身は 6章に書きます。
  - → [I23](improvements.md#i23-ログイン必須のミドルウェアが足番号のキャッシュも受け持っている)
- 【実装済】`DayChangeSessionMiddleware`（`core/middleware.py` の `DayChangeSessionMiddleware`、2026-12-14）は、大会が「当日の変更中」（05章 5.9）のあいだ、その大会への書き込みを止めます。
  - GET・HEAD・OPTIONS と、管理サイト（`isconyadm/`）は止めません（`core/middleware.py:132-135`）。
  - URL の名前で、大会に関係ない入り口（ログイン・ログアウト・大会一覧・大会作成・バックアップファイルの取り込み）と、変更中でも通す入り口（当日の追加・組み替えの実行、終える・取りやめる、進行表の配置・移動、審判の割り当て）を決めています（`TOURNAMENT_UNRELATED_URLS`・`DAY_CHANGE_ALLOWED_URLS`、`core/middleware.py` の同名定数）。
  - それ以外は、URL の `code` / `tournament_code` か、URL の名前ごとの表（`TOURNAMENT_URL_LOOKUPS`、`:35-83`）で ID からたどって大会を割り出します（`resolve_request_tournament`、`:99-120`）。割り出せないとき（ID のオブジェクトが無いなど）は止めません。
  - 止めるときは、状態コード 423 で「本部が当日の変更中のため、いまは入力できません。」を返します。URL の名前が `_api` で終わるか、`Accept` に `application/json` があるか、`X-Requested-With` が `XMLHttpRequest` なら JSON、それ以外は画面（`core/templates/core/day_change_blocked.html`）です（`core/middleware.py:145-150`）。そのため、画面の中の fetch の送信には `Accept: application/json` を付けています（`templates/core/pair_maintenance.html` など）。
  - URL を足したときに分け忘れないよう、テストで「すべての URL が、`code` / `tournament_code` を持つか、表にあるか、大会に関係ないか」を確かめています（`core/day_change_session_tests.py:391-410`）。

### 大会の作成・複製（2026-12-17）

- `tournaments/new/`（`tournament_create`、`core/urls.py`）は既存の `tournament/<str:code>/` と衝突しない。`new` / `NEW` を大会コードとして予約しない。`TOURNAMENT_UNRELATED_URLS` に分類し、全URL分類テストで確認する。
- 大会一覧（`core/templates/core/tournament_list.html`）はログインしたアカウント（superuser含む）にだけ「新しい大会を作る」を表示し、本部作業者には出さない。未ログインの作成GET/POSTはログイン画面、本部作業者は404。
- `core/form_defs/setup.py` の `TournamentCreateForm(owner=...)` は大会名（必須・100文字以内・strip）、大会コード（必須・strip().upper()・変換前後とも20文字以内）、開催日（任意）を日本語のエラーで検証する。大会名は同じ所有者だけ、大会コードは他所有者を含む全体で重複確認する。
- `core/views/dashboard.py` の `tournament_create` はatomic内でowner=request.user・is_public=Falseを指定し、他の項目はモデル既定値で保存する。同時作成でコードのIntegrityErrorが起きたらatomicを抜けてコード重複を確認し、フォームエラーへ戻す。他のIntegrityErrorは隠さない。成功時は「大会を作りました」を表示しmaintenance_menuへ進む。既存のパレット作成シグナルと、初回利用時のパレット補完・ScheduleBlock.get_defaultをそのまま使う。モデル変更なし。
- `TournamentCloneForm(owner=...)` と `clone_tournament_without_results(owner=...)` は複製先所有者（操作した人）の中だけで大会名を検証する。owner=Noneなら従来どおり全体で検証する。`clone_tournament_view` のunique_initial_nameも操作した人の中で番号を探し、unique_initial_codeは全体で探す。複製する構造・結果リセットの範囲は従来どおり。
- 大会コードは英大文字・数字・_・- の1〜20文字に限る（作成・複製・復活の新コード）。入力は前後の空白を除いて大文字化してから検証する。 `core/helpers/tournament_codes.py` の共通RegexValidatorを作成・複製・復活フォーム、および複製・復活のサービスで使う。復活はnew_code未指定時の元コードも検証し、決まりに合わなければ保存せず新コード指定を求める。文字種違反は「大会コードには英数字と _ - だけが使えます。」で拒否する。モデルのvalidators・マイグレーションは追加しない。
- テストは `core/test_tournament_create.py` と `core/test_tournament_codes.py`。新規作成、エラー、検証直後のコード競合、権限、一覧ボタン、初回利用、URL非衝突、複製先所有者による名前・初期候補を検証する。

### 大会名・開催日の変更（2026-12-18）

- 画面・URL: `tournament/<str:code>/basic-info/`（`tournament_basic_info`、GET/POST、`core/urls.py:94`）。見出しは「大会名・開催日の変更」。大会コードは「変更できません」と表示し、入力欄を置かない。
- 大会設定（`core/views/dashboard.py:1588` の `tournament_settings`）の先頭に「大会の基本情報」を置く。既存設定とは独立したフォーム・保存ボタンで専用URLへPOSTする。フォームのIDは `id_basic_*` として既存欄と分け、進行枠設定の入力エラー時にも初期値を渡す。大会一覧の対象範囲は変えず、ログイン中の所有者・superuserにだけ「名前・開催日を変更」を表示する。本部作業者・未ログインには出さない。
- アクセス権: 既存の `TournamentAccessMiddleware` で所有者・superuserに限定し、他所有者は404。本部作業者は `OWNER_ONLY_URLS`（`core/hq_worker_access.py:44`）に分類して403。`DAY_CHANGE_ALLOWED_URLS` には追加せず、当日の変更中は大会設定と同じくGETでの表示を許可し、POSTを423で止める。
- 検証: `TournamentBasicInfoForm`（`core/form_defs/setup.py:731`）。大会名は前後空白を除いて1〜100文字。空白だけは「大会名を入力してください。」、100文字超は「大会名は100文字以内で入力してください。」。編集対象の `tournament.owner` の他大会との同名は「この大会名は既に使われています。」。superuserも対象大会の所有者基準で検証し、自分自身は除外する。owner=Noneなら全大会を対象に確認する。作成・複製の挙動は変えない。開催日は任意で空に戻せ、widget・日付エラーは `TournamentCreateForm.start_date` と同じ。
- 保存: `tournament_basic_info`（`core/views/dashboard.py:1565`）でname/start_dateだけを `update_fields` 指定で保存し、`cache.clear()` を実行する。code/public_tokenや他設定は変更しない。モデル変更・マイグレーションなし。
- 戻り先: GET/POSTの `return_to` は `settings`（大会設定）/`list`（大会一覧）の2択。不正値・未指定は大会設定。保存時はPOSTの値のみで決め、「大会名と開催日を変更しました。」を表示して戻る。エラー時は専用画面に入力値・エラー・正規化した戻り先を引き継ぐ。戻るリンクも同じ行き先。
- テスト: `core/test_tournament_basic_info.py`。権限・当日変更停止、所有者基準の重複確認、開催日クリア、他項目の不変、キャッシュ破棄、戻り先の制限、設定・一覧の導線を検証する。

### 公開画面のキャッシュ

- 【実装済】次の4つの公開画面だけ、`public_view_cache` で短い時間キャッシュします（`core/helpers/cache.py:20-36`）。
  - 公開の大会トップ（`core/urls.py:172-176`）
  - 公開カテゴリ結果（カテゴリ ID 形式とトークン形式、`core/urls.py:178-188`）
  - 公開進行表（`core/urls.py:307-311`）
- 【実装済】秒数は `PUBLIC_VIEW_CACHE_SECONDS` です（既定 5、`config/settings.py:142`）。0 以下にするとキャッシュしません（`core/helpers/cache.py:25-28`）。
- 【実装済】中身は Django の `cache_page` です。`CACHES` を設定していないので、Django の既定のキャッシュ（ローカルメモリ）を使います。【推測】そのため、サーバーのプロセスが複数あると、キャッシュはプロセスごとに別々に持つことになります（根拠: `config/settings.py` に `CACHES` がない）。
- 【実装済】キャッシュされた公開画面に、ログイン中の人の名前やログアウトのボタンが残らないように、共通レイアウトは `@login_not_required` の画面でセッション操作の表示を消します（`core/templatetags/core_extras.py:512-519`）。
- 本部の画面と結果入力の画面はキャッシュしません。結果をすぐに見せる必要があるためです（`core/helpers/cache.py:9-11`, `docs/settings.md`）。

### 公開画面のアクセス統計（2027-01-02）

- `core/access_stats_middleware.py` の `PublicAccessStatsMiddleware` は認証・本部作業者の判定後に置く。公開画面のキャッシュより外側で、指定の公開4 URL名のGET・200・text/htmlだけを `core/services/access_stats.py` で数える。HEAD、API、404やリダイレクトは数えない。キャッシュに当たった閲覧も1回ずつ数える。
- ログイン中と本部作業者は除外する。`SHARED_PREVIEW_AGENTS` のUser-Agent部分一致（大文字小文字を無視）を先に判定し、共有プレビューとして別に数える。残りのbot/spider/crawl等は除外する。識別リストはサービスの定数にまとめる。
- 日本時間の `timezone.localtime()` で日付・時を求める。回数は PostgreSQL の `INSERT ... ON CONFLICT ... DO UPDATE SET count = count + 1` で加算し、端末は `ON CONFLICT DO NOTHING` で記録する。どちらも同じ独立した `transaction.atomic()` 内で処理し、例外はatomicを抜けてからlogger.exceptionに記録する。外側のトランザクションがある場合はsavepointで隔離し、公開画面の表示を止めない。
- 人として数えたときだけ、未発行なら `secrets.token_urlsafe(32)` によるCookie `iscony_vid` を付ける。有効期間365日、HttpOnly、SameSite=Lax、request.is_secure()ならSecure。Cookieは画面キャッシュの外で付ける。HMAC-SHA256の入力には用途・大会ID・Cookieを含める。共有プレビューは端末に含めずCookieを発行しない。
- 公開4画面の下に「アクセス数を数えるために Cookie を使っています(個人は特定しません)」と表示する。
- 集計画面は `tournament_access_stats`、`/tournament/<code>/maintenance/access-stats/`。GET専用。所有者・superuserのみをビューでも確認し、本部作業者はOWNER_ONLY_URLSで拒否する。大会管理ツリーの「大会の準備」と管理者ポータルの大会一覧に入口を置く。
- 表示用サービスは最大5 SELECT（回数の時間・ページ別集計、日別端末、全期間の端末の種類数、現存カテゴリ、8日前以前・11日後以降の端末の種類数を同時集計）。日数・カテゴリ数にかかわらず固定数。CookieやHMAC値を集計画面へ取り出さない。
- 合計3枠は全期間。ページごとの回数・割合は人の分。回数・台数はすべて3桁カンマ区切りにし、合計3枠には数字より小さく「回」「台」「回」を付ける（日別・ページ別のセルは単位なし、時間帯は「回」付き）。`core/templatetags/access_stats_extras.py` の専用フィルタを使い、設定は変更しない。日別表は8日前以前の記録がある場合だけ先頭に「8日前以前」（小文字で「まとめ」）を出し、7日前〜前日・当日〜10日後は1日ずつ、11日後以降は合算する。8日前以前の記録がなければ最初の記録の日と開始日の早い方から1日ずつ出す。端末は全期間・各まとめ列内で重複を除く。8日前以前と11日後以降の端末の数え方は表の下にも注記する。当日より前の割合は空欄、当日0回なら「—」、正の割合が0.1%未満なら「0.1%未満」。表だけ横スクロールする。時間帯は開始日の人の回数を0〜23時で表示し、棒と色の濃さで比較する。最初の1回以上の時間より前と最後の1回以上の時間より後の0時間はそれぞれ1行にまとめ、棒を描かず `.access-note` の薄い文字にする。間の0時間は1時間ずつ残す。当日の人の記録がなければ「0時〜24時 0回」の1行。23時台に記録があれば後ろのまとめ行はない。`hour_rows` の各要素に `collapsed`（まとめ行はTrue、通常行はFalse）を持つ。
- start_date未設定なら当日を決めず、記録のある日の回数だけを出し、当日比・当日の時間帯を出さない。記録なしはその旨を表示する。最初の記録日を数え始めとして表示し、導入前のログは取り込まない。
- 検証は `core/test_access_stats.py`。計数、Cookie、HMAC、権限、集計、クエリ数、キャッシュ、DBエラー時のsavepoint、同時加算、バックアップ/スナップショット復元・複製・削除の独立性をテストDBで確認する。

### 共通メニューの大会の決め方

- 【実装済】`base.html` の共通メニュー（ロゴの下の大会メニュー）は、表示中の画面の大会を、テンプレートの変数（`tournament` / `category` / `group` / `pair` / `match` / `bracket` / `schedule_block` / `court` / `stage`）から順に探します。見つからなければ URL の引数（`code`、`category_id`、`group_id`、`pair_id` など）から DB を引いて探します（`core/templatetags/core_extras.py:97`（`_tournament_code_from_request`）, `:408-437`）。公開トークンも同じやり方で探します（`:276`, `:440-469`）。
- 【実装済】名前が `public_` で始まる URL（公開画面）では、管理用のメニューを出しません（`core/templatetags/core_extras.py:411-415`）。
- 画面とメニューの構成は 11章に書きます。

### 応答の種類

- 【実装済】view は、HTML のほかに、PDF（スコアシート・QR シート、`core/views/pdf.py`）、CSV（`core/views/csv.py`）、JSON（進行表の操作など、9章）を返します。当日の変更中に止めた書き込みには、状態コード 423 を返します（3.3）。
- 【実装済】独自のエラー画面（`404.html` / `500.html`）はありません。Django の既定の画面が出ます（根拠: `core/templates/` にない）。→ [I21](improvements.md#i21-設定の既定値が開発向けで本番向けの設定が揃っていない)

## 3.4 設定値の一覧

`config/settings.py` の値です。本番では `config/local_settings.py`（Git 管理外）で上書きします（3.5）。

### Django 標準の設定

| 設定 | 値 | 状態と根拠 | メモ |
|---|---|---|---|
| `SECRET_KEY` | 開発用の固定値（`django-insecure-…`） | 【実装済】`config/settings.py:24` | 本番は local_settings で置き換える |
| `DEBUG` | `True` | 【実装済】`:27` | 本番は local_settings で `False` |
| `ALLOWED_HOSTS` | `[]` | 【実装済】`:29` | 本番は local_settings で設定 |
| `DATABASES` | PostgreSQL、DB 名 `stpro`、ユーザー `postgres`、パスワードなし、ホスト空（ソケット接続）、ポート 5432 | 【実装済】`:87-97` | SQLite の設定がコメントで残っている（`:78-85`）。テストの DB は Django の既定で `test_stpro` |
| `CONN_MAX_AGE` | 未設定（既定 0 = リクエストごとに接続し直す） | 【実装済】`config/settings.py` にない | |
| `CACHES` | 未設定（既定のローカルメモリ） | 【実装済】同上 | 3.3 |
| `LANGUAGE_CODE` | `en-us` | 【実装済】`:121` | 画面の文言はテンプレートに日本語で直接書いている。`base.html` は `<html lang="ja">`（`core/templates/core/base.html:2`）。Django が出すメッセージ（管理サイト、標準のエラー文など）は英語になる。→ [I21](improvements.md#i21-設定の既定値が開発向けで本番向けの設定が揃っていない) |
| `USE_I18N` | `True` | 【実装済】`:125` | 翻訳ファイル（`locale/`）はない |
| `TIME_ZONE` / `USE_TZ` | `Asia/Tokyo` / `True` | 【実装済】`:123`, `:126` | |
| `STATIC_URL` | `static/` | 【実装済】`:133` | |
| `STATIC_ROOT` | 未設定 | 【実装済】 | 本番は local_settings で設定（3.5） |
| `STORAGES` | `DEBUG=False` で、local_settings が `STORAGES` を決めていなければ、静的ファイルに `ManifestStaticFilesStorage` を使う | 【実装済】`:161-169` | 3.5 |
| `LOGIN_URL` / `LOGIN_REDIRECT_URL` / `LOGOUT_REDIRECT_URL` | `login` / `tournament_list` / `login` | 【実装済】`config/settings.py` の同名設定 | 安全なnextがなければAccountLoginViewでsuperuserだけadmin_portalへ |
| `TEMPLATES` | Django テンプレート。`DIRS=[]`、`APP_DIRS=True`（`core/templates/` を探す）。context processor は `request`・`auth`・`messages` | 【実装済】`:58-72` | `request` は共通メニューの大会の判定（3.3）、`auth` はログイン状態の表示に使う |
| `AUTH_PASSWORD_VALIDATORS` | Django 標準の4つ | 【実装済】`:102-115` | |
| `LOGGING` | 未設定（Django の既定） | 【実装済】`config/settings.py` にない | アプリのコードはログを出していない（`logging` / `getLogger` を使っていない） |
| HTTPS 関係（`SESSION_COOKIE_SECURE`、`CSRF_COOKIE_SECURE`、`CSRF_TRUSTED_ORIGINS`、HSTS など） | 未設定 | 【実装済】`config/settings.py` にない。`config/local_settings.example.py:41-44` にコメントで例があるだけで、HSTS の例はない | → [I21](improvements.md#i21-設定の既定値が開発向けで本番向けの設定が揃っていない)、16章 |

### iscony 独自の設定

| 設定 | 既定値 | 意味 | 状態と根拠 |
|---|---|---|---|
| `ENABLE_AUTO_OPERATION_SNAPSHOT` | `True` | 後続 Stage へ結果を反映する直前に、大会全体のスナップショットを自動で作る。増えすぎるなら `False` | 【実装済】`config/settings.py:136-138`、説明は `docs/settings.md`。動きは 7章・15章 |
| `PUBLIC_VIEW_CACHE_SECONDS` | `5` | 公開画面のキャッシュ秒数。0 でキャッシュしない。負荷が高ければ 10 | 【実装済】`config/settings.py:140-142`, `core/helpers/cache.py:25`、説明は `docs/settings.md` |
| `ISCONY_TOURNAMENT_ACCESS_CHECK` | `ISCONY_LOGIN_REQUIRED` と同じ | 大会の所有者確認。テストでは明示的に有効化 | 【実装済】`config/settings.py`、`TournamentAccessMiddleware` |
| `ISCONY_LOGIN_REQUIRED` | `manage.py test` のとき偽、それ以外は真 | ミドルウェアでログインを求めるか。偽にしても、個別の認証デコレータがある進行表印刷・進行マップはアカウントか有効な本部作業者を要求し、本部コメント保存・色設定はアカウントを要求する | 【実装済】`config/settings.py:144-145`, `core/middleware.py:28-33` |
| `ISCONY_ENVIRONMENT_LABEL` | `""`（空） | 環境の名前（例「検証環境」）。空でなければ、全画面（本部・ログイン・公開・進行マップ）の上に色付きの帯、画面のまわりに同じ色の枠、タブ名の頭に「[名前]」を出す。印刷では帯と枠を出さず、各ページの上の余白（`@page` の `@top-center`）に小さく名前を入れる。サーバ側で作る PDF（スコアシートなど）には出ない。2026-12-09 から | 【実装済】`config/settings.py:150-152`, `core/context_processors.py`, `core/templates/core/_environment_badge.html` |
| `ISCONY_ENVIRONMENT_COLOR` | `"#c0392b"`（赤系） | 帯・枠・印刷の名前の色。`#` と16進3桁か6桁だけを受け付け、それ以外は既定の色にする | 【実装済】`core/context_processors.py` |

- `docs/settings.md` は、キャッシュの対象を「公開カテゴリ結果」と「公開進行表」としていて、公開の大会トップ（`public_tournament_detail`）が抜けています。コードでは公開の大会トップもキャッシュしています（`core/urls.py:172-176`）。

## 3.5 静的ファイルと本番への配置

### 静的ファイル

- 【実装済】静的ファイルは `core/static/core/` に置いています。
  - JS: `js/` に 11 ファイル（jsQR を含む）と、`js/` の外に `day_addition.js`・`day_group_move.js`（当日の追加・組み替えの画面）
  - CSS: 直下に 10 ファイル（進行表マップ、公開進行表、印刷、当日の組み替え、当日の変更中の帯など）（2026-12-14、`2820ec8` で数え直した）
  - フォント: `fonts/NotoSansJP-Regular.ttf`（PDF 用）
  - 画像: `images/iscony_v001.png`, `iscony_v002.png`
  - PDF の台紙: `pdf/gradingvote.pdf`, `pdf/gradingvote_2.pdf`
  - ライセンス: `licenses/`
- 【実装済】共通のスタイルの大部分は、静的ファイルではなく `base.html` の `<style>` に直接書いています（`core/templates/core/base.html:15-2310`、約2,300行）。画面ごとの JS も、多くはテンプレートの `<script>` に直接書いています。→ [I19](improvements.md#i19-ファイルが大きすぎる)
- 【実装済】PDF 用のフォントと台紙は、静的ファイルの仕組み（`static` タグや collectstatic）を通さず、ソースのフォルダから直接読みます（`core/views/pdf.py:82-87`, `:568-575`）。大会ごとのスコアシート設定（`ScoreSheetTemplate.base_pdf_path`）で別の台紙を指定でき、相対パスはプロジェクトのフォルダ（`BASE_DIR`）からのパスとして読みます（`core/views/pdf.py:545-564`）。
- 【実装済】大会設定の「スコアシートにQRと検索キーを印字する」（`Tournament.score_sheet_print_match_key`、既定オン、0083）を外すと、スコアシートPDFに渡す検索キーとQRの値を空にします。1枚出力・日程区分ごと・トーナメントのまとめ刷り・事前印刷も同じ設定に従い、欄外メモの座標は変えません（`core/views/pdf.py` の `_score_sheet_match_key`）。設定は大会コピーと大会全体のスナップショット保存・復元に含め、古いスナップショットに項目がないときはオンで復元します。カテゴリだけの復元では大会設定を変えません。バックアップは0083を互換スキーマに含めます（`core/services/operations.py` の `clone_tournament_without_results`、`core/services/snapshots.py`、`core/services/backups.py` の `_compatible_schema_version`）。
- 【推測】`pdf/gradingvote_2.pdf` は使われていない（根拠: コードとテンプレートに参照がない。0082 の初期データ2件もこのファイルを指していない。ただし `ScoreSheetTemplate.base_pdf_path` で DB から指定されている可能性は、コードからは分からない）。→ [I24](improvements.md#i24-役目を終えたファイルが残っている)

### 本番での静的ファイル

- 【実装済】`DEBUG=False` のとき、静的ファイルは `ManifestStaticFilesStorage` で配ります。ファイル名に内容のハッシュが付くので、古いファイルがブラウザに残っていても取り違えません（`config/settings.py:162-170`）。
- 【実装済】そのため、本番では配置のたびに `collectstatic` が必要です。しないと、テンプレートの `{% static %}` がハッシュ付きの名前を見つけられず、画面が 500 エラーになります（`config/settings.py:163`, `config/local_settings.example.py:36-39`）。
- 【実装済】`collectstatic` の出力先（`STATIC_ROOT`）は local_settings で決めます。見本の値は `/var/www/stproject/staticfiles` で、Apache の `Alias /static/` と合わせる、と書いてあります（`config/local_settings.example.py:36-39`）。

### 環境ごとの設定（local_settings）

- 【実装済】`config/local_settings.py` があれば、`settings.py` の最後で読み込んで上書きします（`config/settings.py:154-160`）。ファイルは Git に入れません（`.gitignore`）。
- 【実装済】見本は `config/local_settings.example.py` です。`SECRET_KEY`、`DEBUG=False`、`ALLOWED_HOSTS`、`DATABASES`、`STATIC_ROOT` を置き換え、HTTPS のときだけ Cookie の Secure と `CSRF_TRUSTED_ORIGINS` を有効にする、という内容です。
- 【実装済】`local_settings.py` の中で別のモジュールが見つからない場合はエラーにします。`local_settings.py` そのものが無いときだけ、黙って読み飛ばします（`config/settings.py:158-160`）。
- 【実装済】本番・検証・開発の見分けは、それぞれの `local_settings.py` に `ISCONY_ENVIRONMENT_LABEL`（と必要なら `ISCONY_ENVIRONMENT_COLOR`）を書くかどうかで決めます。本番には書かない（今と同じ表示）、検証系には「検証環境」と書く、という使い方です。見本にコメントで例があります（`config/local_settings.example.py:16-21`）。

### 本番の構成

本番環境の構成（Web サーバー、OS、プロセスの数など）は、仕様書では固定しません（[Q5](open_questions.md#q5-本番環境の構成と仕様書に書く範囲) の回答）。ここには、コードから分かることと、どの環境でも必要になることだけを書きます。

- 【実装済】WSGI の入口は `config/wsgi.py`、ASGI の入口は `config/asgi.py` です（どちらも Django の生成したまま）。
- 【実装済】配置のときに、どの環境でも必要になること（根拠はこの節の上の各項目と、マイグレーション `core/migrations/`）:
  - 環境ごとの設定（秘密鍵、DEBUG、ホスト名、DB の接続情報、静的ファイルの出力先）を、コードの外（`config/local_settings.py`）に置く。
  - 依存ライブラリを入れる（`requirements.txt`）。
  - DB のマイグレーションを流す。
  - 静的ファイルを集める（`collectstatic`）。しないと画面が 500 エラーになる。
  - アプリを動かすサーバーを再起動する。
- 【未実装】配置の例（手順と設定の見本をまとめたもの）は、リポジトリにありません。今は `config/local_settings.example.py` のコメントだけです。→ [I27](improvements.md#i27-配置の例がリポジトリにない)
- DB 全体のバックアップ、監視、障害時の切り替えは、アプリではなく運用する環境の側で用意するものとします（リポジトリには仕組みがない）。アプリの中の大会バックアップ・スナップショットは 15章に書きます。

## 3.6 テストの構成

- 【実装済】テストは Django の `TestCase` / `SimpleTestCase` で書いていて、`manage.py test` で動かします。テストの DB は `test_stpro` です（Django の既定の名前）。
- 【実装済】`manage.py test` で動かすと、ログイン必須を切ります（3.4 の `ISCONY_LOGIN_REQUIRED`）。ログインまわりを確かめるテストだけ、`override_settings(ISCONY_LOGIN_REQUIRED=True)` で戻しています（例: `core/tests.py:38051`）。

### ファイルごとのテスト

`manage.py test core` で実際に見つかるテストは **1,575件** です（2026-12-14、`667f66a` で Django のテストランナーの `build_suite` で数えた。テストは動かしていない）。

| ファイル | 見つかる件数 | 見つけ方 |
|---|---|---|
| `core/tests.py` | 1,119 | 41,177行の1ファイル。ほかのファイルのクラスを末尾近くで import している（`core/tests.py:39605-40882`） |
| `core/test_schedule_print.py` | 14 | ファイル名が `test*.py` なので自動で見つかる |
| `core/test_schedule_progress_map.py` | 30 | 同上 |
| `core/test_stage_form_submission.py` | 3 | 同上 |
| `core/draw_confirmation_tests.py` | 88 | `tests.py` から import（`DayAdditionTests` を継承した `ConfirmedDayAdditionTests` の66件を含む） |
| `core/irregular_tournament_tests.py` | 51 | 同上 |
| `core/schedule_move_tests.py` | 47 | 同上（3クラスのうち2クラス） |
| `core/day_addition_tests.py` | 66 | 同上 |
| `core/tournament_day_addition_tests.py` | 34 | 同上 |
| `core/day_change_session_tests.py` | 23 | 同上（2026-12-14。すべての URL が「大会を割り出せる」か「大会に関係ない」に分けてあることも確かめる） |
| `core/leg_number_tests.py` | 21 | 同上 |
| `core/csv_header_tests.py` | 15 | 同上 |
| `core/organization_display_tests.py` | 11 | 同上 |
| `core/score_sheet_preprint_tests.py` | 11 | 同上 |
| `core/public_schedule_mobile_tests.py` | 11 | 同上（3クラスのうち2クラス） |
| `core/site_chrome_tests.py` | 3 | 同上 |
| `core/default_match_games_tests.py` | 11 | 同上 |
| `core/public_notice_tests.py` | 10 | 同上 |
| `core/environment_badge_tests.py` | 7 | 同上 |

- 【実装済】ただし、次のテストは `manage.py test core` では **動きません**。ファイル名が `test*.py` に合わず、`tests.py` からも import されていないためです。
  - `core/champion_svg_tests.py`（3クラス・11件）
  - `core/public_feedback_link_tests.py`（14件）
  - `core/public_qr_pdf_tests.py`（19件）
  - `core/static_manifest_tests.py`（2件）
  - `core/schedule_move_tests.py` の `UnassignedPieceCodeTests`（`:818`）
  - `core/public_schedule_mobile_tests.py` の `PublicScheduleMapTests`（`:539`）
  - 合わせて 55件です。調査時にモジュールを指定して動かしたところ、55件とも通りました。
  - → [I25](improvements.md#i25-既定のテスト実行で動かないテストがある)
- 【実装済】設定ファイルのテスト（`LocalSettingsTests`）は、`settings.py` と見本を一時フォルダに写し、別の Python プロセスで読み込んで、local_settings による上書きと、local_settings の中のエラーがそのまま出ることを確かめます（`core/tests.py:39559-39584`, `:39585-39596`）。
- 【実装済】静的ファイルのテスト（`StaticManifestTests`）は、一時の `STATIC_ROOT` に実際に `collectstatic` をかけ、manifest とハッシュ付きの URL を確かめます（`core/static_manifest_tests.py:37-65`）。ただし、このテストは既定の実行では動きません（上の一覧）。
- 【実装済】ブラウザでの表示確認（Playwright）はテストに入っていません。開発用の依存として入れてあるだけです（`requirements-dev.txt`）。

## 3.7 非機能要件

[Q2](open_questions.md#q2-想定する運用規模と端末) の回答（[01_overview.md「想定する規模と端末」](01_overview.md#想定する規模と端末)）を前提にします。

| 項目 | 前提・目標 | 今の状態 |
|---|---|---|
| 規模 | 1大会で 500 ペア程度（全カテゴリの合計） | 【推測】満たしている。ただし負荷の測定や負荷テストはリポジトリにない（根拠: 108 組を1つのブラケットで作った大会を、表示・印刷まで確かめている。`docs/design_irregular_tournament.md`） |
| 同時に使う人数 | 本部 5 名程度。公開画面の閲覧者数は特に想定しない | 下の「同時操作」と「公開画面の負荷」 |
| 端末 | PC が基本。結果入力と本部の作業はスマホ・タブレットでも | 【一部実装】01章「想定する規模と端末」と [I7](improvements.md#i7-スマホタブレット対応が画面ごとにばらばら) |
| アカウント | 個人アカウントで所有し、共有しない運用 | 【実装済】所有者・superuser の大会アクセス制御と初回パスワード変更（0084）。本部作業者は0085（画面内の表示制御と同一大会の許可外操作の403案内も3bで実装済み） |

### 同時操作

- 【一部実装】同時に同じデータを変えたときの保護
  - できていること:
    - 多くの更新処理は、`transaction.atomic` の中で対象の行を `select_for_update` で押さえてから変えます（services と一部の views、件数は 3.2）。その処理どうしなら、同じ行を2人が同時に変えても片方が終わるまで待たせます。
    - 順位の再計算（`update_group_ranking`、`core/services/operations.py:2861`）は、関数の中でトランザクションを始め、集計の前にグループの行を `select_for_update` で押さえます（`:2866-2868`、commit `46029c0`、2026-12-04）。同じグループのスコアが同時に保存されても、後の処理は前の処理が確定させた結果を読んで集計します。トランザクションの外から呼ばれても、そのグループの集計は1つのトランザクションで終わります。ロックは「試合や枠の行 → グループの行」の順に取ります。
    - 別々のグループの最後の試合が同時に確定した場合も、次の Stage への自動反映（`apply_ready_stage_advancements`）がその Stage の進出元（AdvancementSource）の行をまとめてロックするので（`core/services/operations.py:1215-1220`）、後の処理は前の処理の確定を待ってから判定します。
    - 進行表の行には (日程区分, コート, 順番) の一意の制約があります（`core/models.py:2941-2945`）。同時の移動で順番がぶつかった場合は、片方が DB のエラーになって取り消されます。順番が黙って重複することはありません。
  - 足りないこと:
    - 範囲移動（`move_schedule_range`、`move_schedule_range_to_block`）は、移動する試合と移動先の状態の確認（呼出済・試合中などなら移動できない）と、移動先の最後の順番の読み取りを、トランザクションの前に行ロックなしで行います（`core/services/operations.py:2356-2371`, `:2480-2497`）。部品の `move_schedule`（`:2038`）も、状態の確認はトランザクションの外です（`:2049-2071`）。当日の試合移動（`move_schedule_with_ghost`、`core/services/schedule_moves.py:34-`）は、大会の行と大会の全部の進行表の行をロックしてから確認するので、この問題はありません。
    - 進行の状態（呼出・試合中・完了・リセット）を保存する `update_schedule_status`（`core/views/dashboard.py:2318-2370`）は、トランザクションも行ロックもなく、`schedule.save()` で行の全部の項目（日程区分・コート・順番を含む）を書き戻します（`:2370`）。移動と同時に動くと、読み込んだ時点の古い位置を書き戻すか、一意の制約に当たってエラーになります。
    - どちらも、確認と更新は同じ1回のリクエストの中で続けて行われるので、問題が起きるのは2つの送信が数ミリ秒の差で重なったときだけです。【推測】当日の運用で起きる確率は低い（根拠: 範囲移動は本部が事前準備で使う画面で、本部 5 名程度の運用）。
    - どの処理がどこまで守られているかは 8章で整理します。→ [I26](improvements.md#i26-行ロックとトランザクションの掛け方が処理ごとにまちまち)
- 【実装済】画面を開いてから保存するまでの間に、ほかの人が同じデータを変えたかを確かめる仕組み（版番号や更新日時での比較）はありません。あとから保存した内容で上書きされます（根拠: モデルに版番号・更新日時の項目がない）。ただし、結果入力や進行の操作には、状態に応じたロック（組み合わせ確定、結果入力済みの Stage の変更禁止、進行表の再取込のロックなど）があります（8章・9章）。
- 【実装済】試合移動の履歴（`ScheduleMoveHistory`）は、操作した人（`created_by`、本部作業者の場合は `created_by_worker_name`）を記録します。共有した過去の履歴では実際の人までは分かりません（2章、16章）。
- 【実装済】「移動を戻す」の確認画面の材料は、`selectors/schedule_moves.py` の `schedule_move_candidates` が DB に書かずに計算し、本部進行表のマスに data 属性（`data-undo-move`）で渡します。権限のない作業者・一般公開・印刷・追加対戦画面のマップには付けません。API は既存の `undo_schedule_move_api` で、`history_id` の有無で上部ボタンの最新1件と試合ごとの取り消しを切り替えます（整数以外は400、他大会・存在しない履歴は404、取消済・戻せない履歴は400）。

### 公開画面の負荷

- 【実装済】公開画面は5秒キャッシュします（3.3）。キャッシュはプロセスごとのメモリです。
- 【実装済】応答の圧縮（GZip）や DB 接続の使い回し（`CONN_MAX_AGE`）は設定していません（`config/settings.py`）。

### 可用性と復旧

- 【実装済】アプリの中で、大会のバックアップ（通常の大会削除画面から消す前に自動。アカウント削除専用画面ではZIPを必須とし自動バックアップは取らない。管理サイトからの削除では取らない → [I18](improvements.md#i18-大会削除前の自動バックアップが削除の経路によって効かない)。当日の追加・組み替えの前と、当日の変更を始めるときにも自動。手動でも作れる）と、操作前のスナップショット（後続 Stage への反映の前に自動）を取れます。詳細は 15章です。
- DB 全体のバックアップ、障害時の切り替え、監視は、運用する環境の側で用意するものとします（3.5「本番の構成」）。

### ログと監視

- 【実装済】アプリはログを出していません。`LOGGING` も未設定です（3.4）。→ [I21](improvements.md#i21-設定の既定値が開発向けで本番向けの設定が揃っていない)

### 言語

- 【実装済】画面は日本語だけです。文言はテンプレートとコードに直接書いていて、翻訳の仕組み（gettext）は使っていません。
- 【実装済】初回パスワード変更画面は `core/form_defs/account.py` の `InitialPasswordChangeForm` を使い、項目名・説明・エラーを日本語で表示する（システムの言語設定 `LANGUAGE_CODE` は `en-us` のまま。Django 標準フォームの英語の文言を、この画面だけ置き換えている）。欄は縦に並べ、エラーは各欄の下に赤字、条件は欄の後ろにまとめて出す。説明は `AUTH_PASSWORD_VALIDATORS` に合わせ、最小文字数も設定値を使う。パスワード検証の既知のエラーはコードで日本語化し、未知のコードは元の文を表示する。

## 3.8 To-Be（この章に関わる予定）

- 【実装済】個人アカウントと大会の個人所有。初回パスワード変更と所有者確認のミドルウェアを追加（0084）。本部作業者の許可範囲は0085で実装。画面内の表示制御と同一大会の許可外操作の403案内も3bで実装済み。superuser専用の所有者アカウント削除画面も4回目で実装済み（ZIP必須、開催日前後7日・superuser・自分自身の削除を禁止）。出典: `docs/design_tournament_access.md`、[Q2](open_questions.md#q2-想定する運用規模と端末)。詳細は 16章・17章。
- 【未実装】ほかの競技への拡張（[Q1](open_questions.md#q1-対象とする競技の範囲)）。採点の方式を差し替えられる構成が必要になる。→ [I6](improvements.md#i6-ソフトテニスに固定された前提がコードに散らばっている)
- 【未実装】`docs/view_helper_refactor_plan.md` の最終構成（views を画面の領域ごとに、services を業務ごとに分ける）。今の構成から少しずつ寄せている途中（3.2）。
- 【未実装】配置の例を README などに置く（[I27](improvements.md#i27-配置の例がリポジトリにない)）。
- 再構築で使う技術は決めません（[Q6](open_questions.md#q6-再構築で同じ技術を前提にするか) の回答）。技術に依らない要件は 3.9 にまとめます。

## 3.9 再構築での要件

3.1〜3.7 の As-Is から、使う技術に依らずに守るべきことを抜き出したものです。根拠は各節を見てください。

| 分類 | 要件 | 元の節 |
|---|---|---|
| 認証 | ログインした人だけが使える。例外は公開画面（大会トップ、カテゴリ結果、進行表）とログイン画面だけ | 3.3 |
| 書き込みの止め方 | 大会を止める状態（当日の変更中）のときは、書き込みの入り口を1か所でまとめて止め、通す入り口を一覧で持つ。新しい入り口が分類から漏れないことを確かめる | 3.3, 05章 5.9 |
| 公開画面 | 公開画面は短い時間（今は5秒）だけキャッシュしてよい。秒数は設定で変えられ、0 でキャッシュしない。本部・結果入力の画面はキャッシュしない | 3.3, 3.4 |
| 公開画面 | キャッシュした公開画面に、ログイン中の人の情報を出さない | 3.3 |
| 同時操作 | 更新の操作は、確認から更新までを1つのまとまり（トランザクション）で行い、確認の前に対象をロックする。途中で失敗したら全部取り消す | 3.7, [I26](improvements.md#i26-行ロックとトランザクションの掛け方が処理ごとにまちまち) |
| 同時操作 | 本部 5 名程度が同時に操作しても、結果や進行表が壊れない | 3.7 |
| 規模 | 1大会 500 ペア程度（全カテゴリの合計）を扱える | 3.7 |
| 設定 | 環境ごとの値（秘密鍵、DB の接続情報、ホスト名など）はコードの外に置く。本番に必要な値が無いときは起動しない | 3.4, 3.5, [I21](improvements.md#i21-設定の既定値が開発向けで本番向けの設定が揃っていない) |
| 設定 | 後続 Stage への反映の前の自動スナップショットを、設定で止められる | 3.4 |
| 配置 | 静的ファイル（CSS・JS）が更新されたら、ブラウザが古いファイルを使わない（ファイル名に内容のハッシュを付けるなど） | 3.5 |
| 言語 | 画面は日本語。エラー画面や、フレームワークが出す文言も日本語にする | 3.4, 3.7 |
| PDF | 日本語フォントを使って PDF（スコアシート、QR シート）を作れる。台紙の PDF に文字を重ねられる | 3.1, 3.5 |
| QR | スマホ・タブレットのカメラで QR コードを読める。ブラウザに読み取りの機能が無いときの代わりの手段を持つ | 3.1 |
| 端末 | PC が基本。結果入力と本部の作業はスマホ・タブレットでも使える | 3.7 |
| ログ | 障害の調査に使えるログを残す | 3.7, [I21](improvements.md#i21-設定の既定値が開発向けで本番向けの設定が揃っていない) |
| テスト | 自動テストは、既定の実行方法ですべて動く | 3.6, [I25](improvements.md#i25-既定のテスト実行で動かないテストがある) |

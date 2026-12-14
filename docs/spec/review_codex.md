# Codex による照合レビュー

各章を書いたあと、Codex に「仕様書とコードの照合」を依頼した結果をここに残します。

- Codex は読み取り専用（`codex exec -s read-only`）で実行し、出力をそのままここに書き写しています。
- 各指摘は Claude Code がコードで確認し、下の「Claude確認」に結果を書きます。
  - **修正済**: 指摘は正しく、仕様書を直した
  - **誤り**: 指摘は誤り（理由を書く）
  - **質問へ**: 判断できないので [open_questions.md](open_questions.md) に回した

## 01章（README.md / 01_overview.md）のレビュー（2026-12-03）

| No | ファイル名 | 該当箇所（節・行） | 種別 | 指摘内容 | 根拠（コードの path:行） |
|---|---|---|---|---|---|
| R01-01 | 01_overview.md | 1.2節・32〜41行 | 動作の相違 | 「ログイン有無の2種類だけ」「ログインした利用者のあいだに権限の区別はない」は、Django管理画面を含めると成立しない。大会作成に使う管理画面は、有効なスタッフユーザーであることに加え、モデルの追加権限を確認する。権限差がないという説明は通常のアプリ画面に限定し、管理画面の利用条件を補足する必要がある。 | `iscony/config/urls.py:22`、`iscony/core/admin.py:70`、`venv/lib/python3.14/site-packages/django/contrib/admin/sites.py:209`、`venv/lib/python3.14/site-packages/django/contrib/admin/options.py:613-620` |
| R01-02 | 01_overview.md | 1.2節・40行 | 動作の相違 | 「公開画面以外は、すべてログインが必要」にはログイン画面自身の例外がある。`/login/` は公開用の4 viewとは別に、未認証でアクセスできる。公開用viewと認証用画面の例外を区別して記載する必要がある。 | `iscony/core/urls.py:38`、`venv/lib/python3.14/site-packages/django/contrib/auth/views.py:73-77` |
| R01-03 | 01_overview.md | 1.3節・52〜55行、81〜83行 | 動作の相違 | フローは「Stage作成 → 枠に参加者を割り当て → 試合生成」という順序だが、画面からのStage追加では、空枠と試合を作成時に自動生成する。手動の試合生成機能は存在するものの、画面作成時にも後から必ず生成操作を行うように読めるため、自動生成される経路を明記する必要がある。 | `iscony/core/views/stage.py:1072-1080`、`iscony/core/services/stage_setup.py:72-89`、`iscony/core/views/stage.py:1106-1117`、`iscony/core/views/stage.py:1134-1144` |
| R01-04 | 01_overview.md | 1.4節「番号の使い分け」・149行 | 動作の相違 | `entry_code` と `slot_label` を「どちらも自由な文字列として持っている」としているが、`slot_label` は保存項目ではなく、`pair_code`、空なら `display_order` から算出する読み取り専用プロパティ。枠コードとは別の文字列を保持できるような説明は実装と異なる。 | `iscony/core/models.py:1185-1189`、`iscony/core/models.py:2379-2383`、`iscony/core/views/csv.py:2009`、`iscony/core/views/csv.py:2044` |
| R01-05 | 01_overview.md | 1.5節・167行 | ステータス誤り | 「同じStageにリーグとトーナメントを混ぜない」を【実装済】とする根拠が不十分。通常のStage追加画面は方式別に作成するが、`stage_type` の選択肢だけでは関連データの混在を防げない。GroupとTournamentBracketのStage参照には方式制限がなく、未確定Stageへの管理画面登録でも方式一致を検証していない。通常画面での対応と、モデル・管理画面で不足する制約を分けて【一部実装】とするのが実態に合う。 | `iscony/core/views/stage.py:1055`、`iscony/core/models.py:1069-1074`、`iscony/core/models.py:1832-1837`、`iscony/core/admin.py:164-180`、`iscony/core/draw_confirmation_admin.py:49-61` |
| R01-06 | 01_overview.md | 1.2節・38〜40行、1.3節「公開」・66〜71行、90行 | 記載漏れ | 一般閲覧者が公開画面を見るための運用条件として、大会単位の公開・停止設定が抜けている。公開トークンが正しくても `is_public=False` なら表示されず、設定画面から公開を停止・再開できる。公開運用の概要として条件を補足するとよい。 | `iscony/core/views/dashboard.py:165-169`、`iscony/core/views/dashboard.py:1165-1169`、`iscony/core/views/stage.py:1971-1975`、`iscony/core/templates/core/tournament_settings.html:282-297` |
| R01-07 | 01_overview.md | 1.6節・185行 | ステータス誤り | 「画面だけで大会を作る流れ」が【未実装】になっているが、1.3節98〜100行では同じ範囲を【一部実装】としている。カテゴリ・参加者・Stage追加などの構成要素は実装済みなので、全体は【一部実装】とし、【未実装】は「大会新規作成画面と、一連の案内付き導線」に限定すると整合する。 | `iscony/core/urls.py:113-116`、`iscony/core/urls.py:416-419`、`iscony/core/urls.py:850-853`、`iscony/core/views/stage.py:1012-1013` |

> 注: Codex の出力では R01-05〜R01-07 の行が2回出ていたため、重複した行を1回分にしています。内容の変更はありません。

### Claude確認（2026-12-03）

| No | 結果 | 確認内容・対応 |
|---|---|---|
| R01-01 | 修正済 | Django 管理画面は `AdminSite.has_permission` で `is_active and is_staff` を確認している（`venv/.../django/contrib/admin/sites.py:209`）。1.2節を「アプリの画面では権限の区別がない」に限定し、管理画面にはスタッフ権限とモデル権限が効くことを追記した |
| R01-02 | 修正済 | `/login/`（`iscony/core/urls.py:38`）は Django の `LoginView` で、`login_not_required` が付いている（`venv/.../django/contrib/auth/views.py:73-77`）。ログインなしで開ける画面にログイン画面を追加した |
| R01-03 | 修正済 | Stage 追加時に、リーグはグループ・空の枠・総当たり試合（`iscony/core/services/stage_setup.py:72-89`）、トーナメントはブラケットと試合（`iscony/core/views/stage.py:1106-1117`, `:1134-1144`）を同時に作っている。流れ図と段階の表を「Stage作成時に空の枠と試合も生成」に直し、手動の生成は「再生成」として分けた |
| R01-04 | 修正済 | `slot_label` は `pair_code`（空なら `display_order`）を返すプロパティ（`iscony/core/models.py:1185-1189`, `:2379-2383`）。用語集と「番号の使い分け」を直した |
| R01-05 | 修正済 | `Group.stage` / `TournamentBracket.stage` に方式の確認は無く（`iscony/core/models.py:1069-1074`, `:1832-1837`）、両モデルに `clean()` も無い。設計原則の行を【一部実装】に直し、改善点 I5 を追加した |
| R01-06 | 修正済 | 公開 view は `is_public=True` で絞っている（`iscony/core/views/dashboard.py:165-169`, `:1165-1169`, `iscony/core/views/stage.py:1971-1975`）。切り替えは大会設定画面（`iscony/core/views/dashboard.py:1647-1648`）。1.2節に公開の条件を追記した |
| R01-07 | 修正済 | 1.3節（【一部実装】）と1.6節（【未実装】）で同じ範囲の状態が食い違っていた。1.6節を【一部実装】にし、足りない部分（大会新規作成画面と案内付きの導線）を分けて書いた |

## 02章（02_data_model.md / 01章の追記 / improvements.md I5〜I17）のレビュー（2026-12-03）

| No | ファイル名 | 該当箇所（節・行） | 種別 | 指摘内容 | 根拠（コードの path:行） |
|---|---|---|---|---|---|
| R02-01 | 01_overview.md / improvements.md | 1.2・70行 / I7・92行 | 動作の相違 | 「枠の割り当て画面にはタップ操作がない」は実装と異なる。参加者・進出元を選んで枠に割り当てる操作と、枠間の移動・交換がクリック／タップで実装されている。 | `iscony/core/templates/core/pair_maintenance.html:1704-1749`、`:1836-1888` |
| R02-02 | 02_data_model.md | 2.1 ER図・38〜39行 | 図の誤り | Group・TournamentBracket が必ず1つの Stage に属する関係になっているが、両方の `stage` は null 可。2.3・2.4の図と同様、Stage 側を0〜1にする必要がある。 | `iscony/core/models.py:1069-1074`、`:1832-1837` |
| R02-03 | 02_data_model.md | 2.3 ER図・232行 | 図の誤り | LeagueEntry に対する GroupRanking が0〜1件になっているが、`pair` は ForeignKey。一意制約も `(group, pair)` の組なので、モデル定義上は同じ枠を参照する順位行を複数持てる。 | `iscony/core/models.py:1556-1559`、`:1586-1591` |
| R02-04 | 02_data_model.md | 2.6 ER図・534行 | 図の誤り | `original_match / replacement_match` を必須参照1本としてまとめているが、前者は必須、後者は null 可の別々の外部キー。関係を分けないと削除後の状態も表せない。 | `iscony/core/models.py:3099-3110` |
| R02-05 | 02_data_model.md / improvements.md | Participant・202行 / I13・147行 | 動作の相違 | 「常に写していて同じ値を二重に持つ」は不正確。`original_*` が既にあり、当日変更フラグが true の場合などは同期しない。02章197行の条件付きの説明に合わせる必要がある。 | `iscony/core/models.py:682-711` |
| R02-06 | improvements.md | I13・149行 | 動作の相違 | `LeagueEntry.formal_organization` 全体が「常に空文字」になるわけではない。参加者がいればその所属を返す。空文字になるのは、参加者がいない場合の `source_pair` を探す分岐。 | `iscony/core/models.py:1308-1312` |
| R02-07 | 02_data_model.md / improvements.md | Participant・194行 / I13・146行 | 動作の相違 | 旧 `organization` へのフォールバック条件は「所属の項目がないとき」ではなく、「選手1に有効な所属値がないとき」。項目が存在していても、値が未登録・項目が非アクティブなら旧所属を返す。選手2には同じフォールバックがない。 | `iscony/core/models.py:795-817`、`:828-841` |
| R02-08 | 02_data_model.md | LeagueEntry・323行 / TournamentEntry・453行 | 動作の相違 | 表示名と所属の解決順が混同されている。進出元ラベルや「未定」へのフォールバックは表示名に対するもので、所属は LeagueEntry では参加者がいなければ空文字、TournamentEntry では参加者・`source_pair` がなければ空文字になる。 | `iscony/core/models.py:1192-1210`、`:1315-1320`、`:2352-2359` |
| R02-09 | 02_data_model.md | Participant・200行 | 動作の相違 | 略名が空の場合に常に「名前の最初の語」を返すわけではない。当日変更中に `current_player*_short_name` が空文字なら、有効な名前の全文を返す。最初の語を使うのは元の略名へのフォールバック側。 | `iscony/core/models.py:764-793` |
| R02-10 | 02_data_model.md / improvements.md | RoundRobinMatch・338〜339行、TournamentMatch・466〜467行 / I6・76行 | 動作の相違 | スコア項目をゲーム数専用として説明しているが、団体戦では同じ `pair1_games / pair2_games` に星の数を保存し、`match_games` を総対戦数として使う。この項目の兼用はデータの持ち方として明記が必要。 | `iscony/core/services/operations.py:3170-3188`、`:3208-3223`、`:3933-3951`、`:3971-3985` |
| R02-11 | 02_data_model.md | GroupRanking・373行 | 動作の相違 | 「`reset_rank=True` でない限り手入力順位が残る」には例外がある。計算結果が None の場合は、既存順位の保持より先に `rank=None` が選ばれ、保存される。未完了試合がある場合もこの経路になる。 | `iscony/core/services/operations.py:2892-2921`、`:2923-2933` |
| R02-12 | 02_data_model.md | AdvancementSource・516行 | 動作の相違 | 進出元の削除で定義が消えても、進出先の枠が必ず「空きになる」わけではない。反映済みの `participant` は別の参照として保存されており、モデルの CASCADE では消去されない。定義の削除と割当済み参加者の消去を分けて説明する必要がある。 | `iscony/core/models.py:2635-2679`、`iscony/core/services/operations.py:1155-1174` |
| R02-13 | 02_data_model.md | 2.8・705行 | 動作の相違 | 大会削除前の自動バックアップは、すべての削除経路に適用される仕組みではない。`delete_tournament()` 内で実行される処理であり、Tournament のモデルや管理画面には同等の削除フックがない。適用される経路の限定が必要。 | `iscony/core/services/operations.py:4159-4165`、`iscony/core/admin.py:70-107`、`iscony/core/models.py:353-370` |
| R02-14 | improvements.md | I5・67行 | 根拠の誤り | 「管理画面からリーグ Stage にブラケットを付けられる」の根拠として挙げた `admin.py:164-180` は GroupAdmin を指す。ブラケット側の登録・設定は TournamentBracketAdmin にある。 | `iscony/core/admin.py:164-180`、`:407-435`、`iscony/core/draw_confirmation_admin.py:49-61` |
| R02-15 | 02_data_model.md | AdvancementSource・507〜508行 | 記載漏れ | `source_group`・`source_rank`・`source_match` の null 可、および `source_result` の空文字可が省略されている。種類ごとに使わない側を空にできる構造なので、必須の `source_type` と区別して記載する必要がある。 | `iscony/core/models.py:2663-2686` |
| R02-16 | 02_data_model.md | 所属の項目と値・211〜212行 / Schedule・595行付近 | 記載漏れ | 既定の並び順として、TournamentOrganizationField の `display_order, code`、ParticipantOrganizationValue の `participant_id, player_no, field__display_order, field__code`、Schedule の `court, order` が記載されていない。 | `iscony/core/models.py:984-987`、`:1037-1042`、`:2938-2941` |

### Claude確認（2026-12-03）

16件すべてコードで確認し、正しい指摘でした。

| No | 結果 | 確認内容・対応 |
|---|---|---|
| R02-01 | 修正済 | `pair_maintenance.html:1704-1749`, `:1836-1888` にタップで選んで置く操作があった。`tournament_pair_maintenance.html`、`participant_form.html`（所属のセットのボタンの click）にもある。私が `dragstart` だけを探して見落としていた。01章 1.2節の「足りないこと」から削除し、「ドラッグ&ドロップの画面はどれもタップでも操作できる」に直した。I7 も同様に直した |
| R02-02 | 修正済 | 全体のER図で Stage と Group / TournamentBracket を「0か1」の関係に直した |
| R02-03 | 修正済 | `GroupRanking.pair` は ForeignKey（`models.py:1556-1559`）。ER図を「1対多」に直した |
| R02-04 | 修正済 | `original_match`（CASCADE・必須）と `replacement_match`（SET_NULL・null可）（`models.py:3099-3110`）を、ER図で別の関係に分けた |
| R02-05 | 修正済 | `save()` は条件付きで写す（`models.py:682-711`）。02章 Participant と I13 の「常に」を直した |
| R02-06 | 修正済 | I13 を「参加者がいないときの分岐が常に空文字になる」に直した |
| R02-07 | 修正済 | 旧 `organization` は、選手1に有効な所属の値が無いときだけ使い、選手2には使わない（`models.py:795-841`）。02章 Participant と I13 を直した |
| R02-08 | 修正済 | 表示名と所属で決め方が違う（`models.py:1190-1210`, `:1315-1320`, `:2352-2359`）。LeagueEntry・TournamentEntry の説明を分けて書いた |
| R02-09 | 修正済 | 当日の変更の略名が空文字なら、変更後の名前の全文を返す（`models.py:764-793`）。説明を直した |
| R02-10 | 修正済 | 団体戦では `pair1_games` / `pair2_games` に星の数、`match_games` に総対戦数を入れる（`operations.py:3168-3190` ほか、`form_defs/setup.py:255` で「対戦数」と表示）。02章の RoundRobinMatch・TournamentMatch と I6 に追記した |
| R02-11 | 修正済 | 計算で順位が決まらないときは、手で入れた順位も `rank=None` で上書きする（`operations.py:2892-2921`）。GroupRanking の説明を直した。同率で手で決めた順位が消えるのが意図どおりか判断できないので、Q4 に回した |
| R02-12 | 修正済 | 反映済みの参加者は `participant` / `source_pair` として別に保存している（`operations.py:1155-1174`）。「空きになる」を直し、削除の処理側の扱いは 8章で確認すると書いた |
| R02-13 | 修正済 | 自動バックアップは `delete_tournament`（`operations.py:4159-4165`）の中だけ。管理画面からの削除では取られないことを追記し、I18 を追加した |
| R02-14 | 修正済 | ブラケット側は TournamentBracketAdmin（`admin.py:407-435`）。01章 1.5節と I5 の根拠を直した |
| R02-15 | 修正済 | `source_group` / `source_rank` / `source_match` は null 可、`source_result` は空文字可（`models.py:2663-2686`）。AdvancementSource の表に追記した |
| R02-16 | 修正済 | TournamentOrganizationField・ParticipantOrganizationValue・Schedule の既定の並び順を追記した |

## 03章（03_architecture.md / 01章「呼び名の揺れ」/ improvements.md I1・I19〜I25 / Q5・Q6）のレビュー（2026-12-03）

| No | ファイル名 | 該当箇所（節・行） | 種別 | 指摘内容 | 根拠（コードの path:行） |
|---|---|---|---|---|---|
| R03-01 | 03_architecture.md | 3.7「同時操作」282行、3.3 図の121行 | 動作の相違 | 更新処理全般が `atomic` と `select_for_update` で保護され、同じ試合・Stage の操作を直列化するという説明は過大。例えば `move_schedule` は対象取得・状態確認をトランザクションの前に行い、明示的な行ロックを取らない。順位再計算も、呼び出し元を含め処理全体のトランザクション・事前の行ロックがない経路がある。保護される操作を限定して記述する必要がある。 | `iscony/core/services/operations.py:2023-2045`、`:2063-2105`、`:2835-2934`、`iscony/core/views/league.py:1024-1044` |
| R03-02 | 03_architecture.md | 3.3 リクエストの流れ・110〜118行 | 図の誤り | ログイン判定・リダイレクトが URL 解決より前に描かれている。キャッシュ範囲の開始は URL 解決前だが、ログイン判定は、URL 解決後に呼ばれる `process_view` で行う。図ではこの2段階を分ける必要がある。 | `iscony/core/middleware.py:10-23`、`venv/lib/python3.14/site-packages/django/core/handlers/base.py:183-189`、`venv/lib/python3.14/site-packages/django/contrib/auth/middleware.py:52-59` |
| R03-03 | 03_architecture.md | 3.2 層の図・44〜57行、rendering の説明・74行 | 図の誤り | 実在する層間依存が抜けている。`views → models`、`form_defs → services`、`services → selectors`、`rendering → selectors`、`selectors → rendering`、`helpers → models`、`templatetags → models` がある。特に rendering の公開関数は selector を呼んで DB から回戦データを取得するため、「受け取ったデータを変換するだけ」という説明も実際の責務より狭い。 | `iscony/core/views/dashboard.py:37`、`iscony/core/form_defs/league.py:11`、`iscony/core/services/operations.py:55`、`iscony/core/rendering/tournament_svg_builder.py:342-346`、`iscony/core/selectors/score_sheet_preprint.py:5`、`iscony/core/helpers/organization.py:2-11`、`iscony/core/templatetags/core_extras.py:13-25` |
| R03-04 | 03_architecture.md | 3.4 Django 標準の設定・168〜185行 | 記載漏れ | `TEMPLATES` の設定がない。DjangoTemplates を使用し、`DIRS=[]`、`APP_DIRS=True` でアプリ内のテンプレートを探索することと、`request`・`auth`・`messages` の context processor を有効にしていることが未記載。共通メニューやログイン状態表示に必要な構成でもある。 | `iscony/config/settings.py:58-71` |
| R03-05 | 03_architecture.md | 3.4 独自設定・193行 | 動作の相違 | `ISCONY_LOGIN_REQUIRED` は「全画面でログインを求めるか」を一括で切り替える設定ではない。偽にすると独自ミドルウェアの判定だけが無効になる。`@login_required` が付いた進行表印刷、進行マップ、色変更、本部コメント保存は、引き続きログインを要求する。 | `iscony/core/middleware.py:20-23`、`iscony/core/views/dashboard.py:395-396`、`iscony/core/views/progress_map.py:19-21`、`:111-113`、`iscony/core/views/hq_comment.py:12-14` |
| R03-06 | 03_architecture.md | 3.6 テストの構成・233〜267行 | 記載漏れ | 通常の Django テスト以外の検証の仕組みが未記載。設定テストは一時ディレクトリへ設定ファイルを複製し、別 Python プロセスで import して上書き・例外伝播を確認する。また、既定実行で見つからないものとして挙げた静的ファイルテストは、一時 `STATIC_ROOT` で実際に `collectstatic` を呼び、manifest とハッシュ付き URL を検証する。 | `iscony/core/tests.py:39484-39510`、`:39559-39569`、`iscony/core/static_manifest_tests.py:37-65` |
| R03-07 | 01_overview.md | 1.4「呼び名の揺れ」179行 | 動作の相違 | 「ペア（枠の意味）は画面に出ない」という断定には例外がある。当日追加画面の説明に「ペア割り付け画面で外しても枠と番号は残ります」と表示され、枠への割り付け操作を指す画面名に「ペア」が残っている。 | `iscony/core/templates/core/day_addition_form.html:27` |
| R03-08 | 03_architecture.md | 冒頭のパス規則・7行、および3.1等の参照パス | 根拠の誤り | 「特記がなければ `iscony/` 相対」という規則と、ルート直下のファイルへの参照が一致していない。`requirements.txt`、`requirements-dev.txt`、`THIRD_PARTY_NOTICES.md`、`.gitignore`、`docs/settings.md` 等は `iscony/` 配下にない。これらはリポジトリルート相対と明記するか、`../` を付ける必要がある。 | リポジトリルートの `requirements.txt:2-12`、`requirements-dev.txt:3`、`THIRD_PARTY_NOTICES.md:7-8`、`.gitignore:16`、`docs/settings.md:3-12` |

### Claude確認（2026-12-03）

| No | 結果 | 確認内容・対応 |
|---|---|---|
| R03-01 | 修正済 | `move_schedule` は状態の確認（`is_locked_for_move`）を `transaction.atomic()` の前に行い、`select_for_update` を使っていない（`iscony/core/services/operations.py:2023-2045`）。`update_group_ranking`（`:2835`）にもトランザクション・行ロックがなく、`calculate_category_ranking`（`iscony/core/views/league.py:1024-1044`）は外から呼ぶ。3.7「同時操作」を【一部実装】にして例を書き、[I26](improvements.md#i26-行ロックとトランザクションの掛け方が処理ごとにまちまち) を追加した。どこまで守られているかの整理は 8章で行う |
| R03-02 | 修正済 | `LoginRequiredMiddleware` のログイン判定は `process_view`（URL 解決の後）で行う。足番号のキャッシュの範囲は `__call__`（URL 解決の前）で作る。3.3 の図で2段階に分けた |
| R03-03 | 修正済 | `form_defs/league.py:11`（→ services）、`services/operations.py:55`（→ selectors）、`rendering/tournament_svg_builder.py:20`（→ selectors）、`selectors/score_sheet_preprint.py:5`（→ rendering）、`helpers/organization.py:2`（→ models）、`templatetags/core_extras.py:13-25`（→ models）を確認した。層の図に依存を足し、rendering の説明に「入口の関数は selectors で DB を読む」を追記した |
| R03-04 | 修正済 | `iscony/config/settings.py:58-71` を確認した。3.4 の表に `TEMPLATES` を追加した |
| R03-05 | 修正済 | `@login_required` が `views/dashboard.py:395`、`views/progress_map.py:19`, `:111`、`views/hq_comment.py:12` に付いている。3.4 の `ISCONY_LOGIN_REQUIRED` の説明を「ミドルウェアでログインを求めるか」に直し、例外を書いた |
| R03-06 | 修正済 | `LocalSettingsTests`（`iscony/core/tests.py:39484-39510`, `:39559-39569`）と `StaticManifestTests`（`iscony/core/static_manifest_tests.py:37-65`）を確認した。3.6 に追記した |
| R03-07 | 修正済 | `iscony/core/templates/core/day_addition_form.html:27` に「ペア割り付け画面」とある。01章 1.4「呼び名の揺れ」の断定を弱め、この例外を書いた。画面の「ペア」の文言の扱いは 11章で整理する |
| R03-08 | 修正済 | 03章の冒頭のパスの決まりを、「`config/`・`core/` で始まるものは `iscony/` から、それ以外はリポジトリのルートから」に直した |

## 04章（04_participants.md ほか）のレビュー（2026-12-09）

| No | ファイル名 | 該当箇所（節・行） | 種別 | 指摘内容 | 根拠（コードの path:行） |
|---|---|---|---|---|---|
| R04-01 | 04_participants.md | 4.7・156行 | 動作の相違 | 管理サイトの選手2は「必須」ではありません。現在のモデルは `blank=True` で、管理サイトにも必須へ変更する指定はありません。 | `iscony/core/models.py:613-617`、`iscony/core/admin.py:596-598` |
| R04-02 | 04_participants.md | 4.6・137行、4.9・259行 | 反例 | 「当日の変更を消すのは解除だけ」は成り立ちません。選手変更画面で当日の名前・略称・所属をすべて空欄にして通常の保存をすると、名前・略称・所属の変更値が null になり、変更フラグも偽になります。Q8の回答にある限定が、コードでは保証されていません。 | `iscony/core/views/dashboard.py:934-954`、`iscony/core/services/participants.py:178-195` |
| R04-03 | 04_participants.md | 4.7・144〜155行 | 記載漏れ | 参加者を消す経路に、カテゴリ削除（URL名 `delete_category`）と大会削除がありません。どちらも参加者を CASCADE で一括削除します。カテゴリ削除は結果ありで止まり、自動バックアップ後に削除します。大会削除は大会コードの確認後に自動バックアップを取って削除します。 | `iscony/core/models.py:595-598`、`iscony/core/urls.py:861-864`、`iscony/core/views/dashboard.py:543-554`、`:4551-4558`、`iscony/core/services/operations.py:3555-3562`、`:4189-4195` |
| R04-04 | 04_participants.md | 4.7・154行 | 反例 | 当日の追加の取り消しは、必ず参加者を「消す」わけではありません。追加時の参加者が別のリーグ枠・トーナメント枠にも割り当てられている場合、その参加者は残します。 | `iscony/core/services/day_addition.py:141-149`、`iscony/core/services/tournament_day_addition.py:281-299` |
| R04-05 | 04_participants.md、improvements.md | 4.8・238行、I30・331行 | 動作の相違 | 番号の重複を事前確認するのは「当日の追加だけ」ではありません。4.7の管理サイト行にもあるとおり、管理サイトでは `category` と `entry_code` を含む標準フォームの一意性検証が働きます。 | `iscony/core/admin.py:596-598`、`iscony/core/draw_confirmation_admin.py:39-63`、`iscony/core/models.py:953-956` |
| R04-06 | 04_participants.md | 所属の値の保存の違い・227行 | 反例 | 画面側の「空の値はその行を消す」には例外があります。通常編集で元の所属を空にしても、`current_value` が非 null の行は削除せず、`original_value` だけ空にします。この比較表には、4.6で説明済みの例外が反映されていません。 | `iscony/core/services/participants.py:117-124` |
| R04-07 | 04_participants.md | 4.3・95行 | 反例 | 「選手1に所属の値の行が1つでもあると、旧来の列は表示に使われない」は、有効な項目の行に限ります。行が存在していても、その項目がすべて無効なら一覧は空になり、旧来の `organization` を表示します。 | `iscony/core/models.py:812-834`、`:845-850` |
| R04-08 | 04_participants.md | 4.7・214行 | 反例 | 枠に参加者が入っていなくても、その参加者が審判として直接指定されていれば確認画面が出ます。「枠に参加者が1人も入っていなければ、確認なし」には、この例外が必要です。 | `iscony/core/views/csv.py:1020-1023`、`:1199-1212` |
| R04-09 | 04_participants.md | 4.4・108行 | 記載漏れ | 影響確認の進行表件数は、対戦する枠からたどったものだけです。`referee_participant` による審判の直接指定は数えません。審判としてだけ使用されている参加者なら、進行表が存在しても、その使用を理由とする確認は出ません。 | `iscony/core/services/participants.py:221-226`、`:267-272`、`:292-300`、`iscony/core/views/dashboard.py:914-918` |
| R04-10 | 04_participants.md | 所属の値の保存の違い・229行 | 反例 | 共通所属の分割は、単純に前後を保存するだけではありません。例えば `甲/` は選手1・2とも「甲」になります。また両方の区切りを含む場合は、文字列内で先に現れる区切りではなく「・」を優先します。`甲/乙・丙` は「甲/乙」「丙」になります。 | `iscony/core/views/csv.py:104-113` |
| R04-11 | 04_participants.md | 4.2・27行 | 根拠の誤り | `has_day_player_change` の根拠 `models.py:668-670` は、`current_player2_short_name` の末尾を指しています。変更フラグの定義は671〜673行です。 | `iscony/core/models.py:664-673` |
| R04-12 | 02_data_model.md、improvements.md | RoundRobinMatch・341行、TournamentMatch・472行、I6・94行 | 反例 | 「試合を作るときは大会の基本ゲーム数が入る」は全経路では成り立ちません。Stage作成画面では入力したゲーム数を優先し、当日追加では既存試合の値を引き継ぎます。リーグの追加対戦も既存値を優先し、既存試合がない場合のフォールバックは大会設定ではなく7です。星取方式の既定値3も、341行・I6の一般化には含まれていません。 | `iscony/core/views/stage.py:1052-1073`、`iscony/core/services/day_addition.py:95`、`iscony/core/services/tournament_day_addition.py:169-171`、`iscony/core/services/operations.py:1777-1794`、`iscony/core/services/match_defaults.py:5-10` |
| R04-13 | 02_data_model.md | Tournament・120行 | 反例 | `public_notice` が「印刷物には出ない」という記述は、公開画面をブラウザから印刷する経路には成り立ちません。公開画面にはお知らせを出力し、その要素を印刷時に隠す指定はありません。専用の印刷画面・PDFと、公開画面のブラウザ印刷を区別する必要があります。 | `iscony/core/templates/core/_public_notice.html:1-17`、`iscony/core/templates/core/public_category_results.html:225`、`iscony/core/templates/core/base.html:596-605` |
| R04-14 | 01_overview.md | 想定する規模と端末・68行 | 反例 | 「文字の最小サイズ」の判定対象は、基準サイズ12.5pxの試合表記です。例えば縮尺1・最小サイズ10pxでも、移動先の文字は8px、移動済みの印は9pxのままです。日程名も独自に縮小します。すべての文字が設定値以上になるという意味では成り立たず、対象文字の限定が必要です。 | `iscony/core/static/core/js/schedule_progress_map.js:15-28`、`:65-71`、`:147-157`、`iscony/core/static/core/schedule_progress_map.css:95-96` |
| R04-15 | 03_architecture.md | 3.6・263〜281行 | 動作の相違 | テスト件数と内訳が現在のコードに追従していません。静的集計では、表にない `DefaultMatchGamesTests` 11件、環境表示7件、公開お知らせ10件が `tests.py` から取り込まれています。既存行も、CSVヘッダーは13件ではなく15件、当日トーナメント追加は25件ではなく26件、公開進行表は8件ではなく11件です。`test_schedule_progress_map.py` の30件は一致します。 | `iscony/core/tests.py:41195-41205`、`:41804-41805`、`iscony/core/default_match_games_tests.py:23`、`iscony/core/environment_badge_tests.py:15`、`:36`、`iscony/core/public_notice_tests.py:18` |
| R04-16 | 03_architecture.md | 3.7「可用性と復旧」・330行 | 反例 | 大会削除前の自動バックアップは、アプリの削除サービスを通る場合に限ります。管理サイトの大会削除は標準処理で、自動バックアップを取りません。I18に記載済みの経路差が、この箇所では限定されていません。 | `iscony/core/services/operations.py:4189-4195`、`iscony/core/admin.py:70-107` |
| R04-17 | improvements.md | I19「現状」・217行 | 動作の相違 | ファイル行数が現在と異なります。現在は `tests.py` 41,805行、`dashboard.py` 4,603行、`operations.py` 4,195行、`models.py` 3,277行、`csv.py` 2,998行です。`league.py` の2,386行は一致します。 | `iscony/core/tests.py:41805`、`iscony/core/views/dashboard.py:4603`、`iscony/core/services/operations.py:4195`、`iscony/core/models.py:3277`、`iscony/core/views/csv.py:2998` |
| R04-18 | improvements.md | I20「現状」・228行 | 動作の相違 | `views/csv.py` の更新呼び出し「33か所」は現在と一致しません。構文を静的に数えると、`save` 9、`delete` 12、`create` 9、`update` 6の計36か所です。さらに `get_or_create` 4、`update_or_create` 2があります。 | `iscony/core/views/csv.py:119-206`、`:1214-1273`、`:2923-2945` |

### Claude確認（2026-12-09）

| No | 結果 | 確認内容・対応 |
|---|---|---|
| R04-01 | 修正済 | `player2_name` は `blank=True`（`iscony/core/models.py:613-617`）で、`ParticipantAdmin` は何も上書きしていない（`iscony/core/admin.py:596-598`）。4.7 の管理サイトの行を「空を許す」に直した |
| R04-02 | 修正済 | 選手変更の画面で当日の欄を全部空にして保存すると、空文字を null にし、`has_day_player_change` を偽にする（`iscony/core/views/dashboard.py:934-948`）。所属も `current_value` を null にする（`iscony/core/services/participants.py:170-195`）。4.6 と 4.9 を「通常の編集では消えない。消せるのは選手変更の画面だけ（解除か、全部空にして保存）」に直した。Q8 の回答の主旨（通常の編集で当日の変更を消さない）とは食い違わない |
| R04-03 | 修正済 | `Participant.category` は CASCADE（`iscony/core/models.py:595-598`）。カテゴリの削除（`iscony/core/views/dashboard.py:543-554` → `iscony/core/services/operations.py:3555-3562`、結果ありで止める・自動バックアップ）と大会の削除（`iscony/core/views/dashboard.py:4545-4558` → `iscony/core/services/operations.py:4189-4195`、大会コードの確認・自動バックアップ）を 4.7 の表に足した（9経路 → 11経路。表の前の「8つ」は元から数え違いだった） |
| R04-04 | 修正済 | 取り消しで参加者を消すのは、ほかのリーグ・トーナメントの枠に入っていないときだけ（`iscony/core/services/day_addition.py:148-149`、`iscony/core/services/tournament_day_addition.py:298-299`）。4.7 の行に書き足した |
| R04-05 | 修正済 | 管理サイトのフォームは `category` と `entry_code` を両方含むので、Django の一意の確かめが働く。4.8 と I30 を「当日の追加と管理サイトは事前に確かめる」に直した |
| R04-06 | 修正済 | `current_value` がある行は消さず、`original_value` だけ空にする（`iscony/core/services/participants.py:117-124`）。「所属の値の保存の違い」の表に例外を書いた |
| R04-07 | 修正済 | `effective_organization_values` は `field.is_active` の行だけを使う（`iscony/core/models.py:812-834`）。使っていない項目の行しか無ければ一覧が空になり、旧来の列を出す（`:845-850`）。4.3 に限定を書いた |
| R04-08 | 修正済 | 審判の直接指定の件数も確認の対象（`iscony/core/views/csv.py:1020-1023`）。4.7 の「確認なしで取り込む」条件に書き足した |
| R04-09 | 修正済 | `schedule_filter` は対戦する枠からだけたどり、`referee_participant` を見ない（`iscony/core/services/participants.py:221-226`）。4.4 に書き足した |
| R04-10 | 修正済 | `_split_common_organization_value` は「・」を先に探し、後ろが空なら前と同じ値を返す（`iscony/core/views/csv.py:90-113`）。表の説明を直した |
| R04-11 | 修正済 | `has_day_player_change` は `iscony/core/models.py:671-673`。根拠を直した |
| R04-12 | 修正済 | Stage 作成画面は入力値を優先し、基本ゲーム数は初期値（`iscony/core/views/stage.py:1052-1055`）。当日の追加は既存の試合の値を引き継ぐ（`iscony/core/services/day_addition.py:95`、`iscony/core/services/tournament_day_addition.py:169-171`）。追加試合は既存の値、無ければ7（`iscony/core/services/operations.py:1777-1787`）。02章 RoundRobinMatch の `match_games`、01章 1.1、I6 を直した。01章 1.1 と I6 の一般化は、この点検の直前に仕様書側で書き足したものだった |
| R04-13 | 修正済 | `_public_notice.html` に印刷で隠す指定は無い。02章の `public_notice` の行を「本部の画面と、専用の印刷画面・PDF には出さない（公開画面をブラウザで印刷すると出る）」に直した |
| R04-14 | 修正済 | 判定は `12.5 * scale` で、試合の表記だけを見る（`iscony/core/static/core/js/schedule_progress_map.js:65-71`）。移動の印は 8〜9px 固定（`iscony/core/static/core/schedule_progress_map.css:95-96`）、日程名は `fitDays` で自分で縮める（`schedule_progress_map.js:15-28`）。01章 1.2 に対象を書いた |
| R04-15 | 修正済 | Django のテストランナーの `build_suite` で数え直した（テストは動かしていない）。合計 1,476件、`tests.py` 1,119件。表の4行を直し、`default_match_games_tests.py`（11）・`public_notice_tests.py`（10）・`environment_badge_tests.py`（7）を足した。指摘に無かった合計と `tests.py` の件数も古かった |
| R04-16 | 修正済 | `TournamentAdmin` は削除を上書きしていない（`iscony/core/admin.py:70-107`）。3.7 に「アプリの画面から消すときだけ。管理サイトからの削除では取らない → I18」と書いた |
| R04-17 | 修正済 | `wc -l` で確かめた。I19 の行数を今の値にし、「2026-12-09 時点」と書いた |
| R04-18 | 修正済 | 数え方を「`.save(` / `.delete(` / `.create(` / `.update(` の呼び出し」と明記して数え直した（dashboard 37、csv 36、stage 23）。03章 3.2 と I20 の両方を直した |

## 05章（05_league.md ほか）のレビュー（2026-12-14）

| No | ファイル名 | 該当箇所（節・行） | 種別 | 指摘内容 | 根拠（コードの path:行） |
|---|---|---|---|---|---|
| R05-01 | 05_league.md、improvements.md | 5.3・100行、I34・370行 | 反例 | 玉突きで完了試合を確認するのは、最初に指定した枠だけ。途中で動かす枠は確認しない。例えば、1〜3枠が埋まり4枠が空、2対3だけ完了している状態で1枠へ割り当てると、結果がある2・3枠の参加者も変わる。この例外が記載されていない。 | `iscony/core/services/participants.py:389`、`:405`、`:421`、`:427` |
| R05-02 | 05_league.md | 5.3「+1枠」・109行 | 記載漏れ | +1枠は、枠と参加者の割り当てだけを作り、その枠と既存枠との試合を作らない。当日の追加とは異なり、追加した組の総当たり試合が不足することの説明がない。 | `iscony/core/services/stage_setup.py:222`、`:300`、`iscony/core/views/league.py:1601` |
| R05-03 | 05_league.md | 5.3「+1枠」・110行 | 動作の相違 | 番号をずらす対象は「後ろのグループ全部」ではなく、同じStageの数字の番号のうち、追加位置以上／削除番号より大きいもの。英字の番号は動かない。番号を編集済みの場合、後ろのグループでも動かなかったり、同じグループの別枠が動いたりする。 | `iscony/core/services/stage_setup.py:184`、`:196`、`iscony/core/services/participants.py:487` |
| R05-04 | 05_league.md | 5.6「手で入れた順位」・183行 | 記載漏れ | 順位入力欄は、既存の`GroupRanking`の行だけに出る。Stageを作った直後など、順位計算を一度もしていないグループでは入力欄がなく、先に「再計算」が必要。「各枠の順位を手で入れられる」ための前提が抜けている。 | `iscony/core/views/league.py:1001`、`:1060`、`iscony/core/templates/core/edit_group_ranking.html:24`、`iscony/core/services/stage_setup.py:49` |
| R05-05 | 05_league.md | 5.6・189、193行 | 記載漏れ | 「追加試合の削除」は経路によって違う。編集画面からの削除は表のとおり再計算するが、「差し替えを取り消す」からの削除は順位計算も進出反映もしない。追加試合が未入力のため順位を空にした後、差し替えを取り消しても、残り全試合が終了済みなのに順位が空のまま残る。直接の`update_group_ranking`呼び出し元の漏れではなく、再計算しない削除経路の記載漏れ。 | `iscony/core/services/operations.py:1949`、`:2001`、`iscony/core/views/league.py:824` |
| R05-06 | 05_league.md | 5.6「順位の表示」・200行 | 記載漏れ | 同率の補助表のスコア欄は1回目の対戦だけを表示する一方、得失ゲーム差は順位に含める追加試合も合算する。例えば4-2、2-4なら、セルには1回目の得ゲームだけが出て、得失差は0になる。この表示と集計範囲の違いが記載されていない。 | `iscony/core/views/league.py:150`、`:419`、`:517`、`:565` |
| R05-07 | 05_league.md | 5.7・207〜208行 | 反例 | 「スコアが入っていない試合だけ」「入力済みは残す」は、片側だけスコアがある状態では成り立たない。実装が残すのは両側とも非nullの試合だけで、片側だけ入力済みなら、その値も不戦結果で上書きする。 | `iscony/core/services/operations.py:3036`、`:3042` |
| R05-08 | 05_league.md | 5.7・216行 | 動作の相違 | `retired_reason`は「どこからも入力しない」わけではない。Django管理サイトの`LeagueEntryAdmin`では編集項目から除外・読み取り専用化していないため入力できる。通常の運営画面に入力欄がない、という範囲への限定が必要。 | `iscony/core/models.py:1153`、`iscony/core/admin.py:186`、`iscony/core/draw_confirmation_admin.py:16` |
| R05-09 | 05_league.md | 5.8・227行 | 動作の相違 | 対戦回は「対戦の数＋1」ではなく、既存の`meeting_number`の最大値＋1。1・2・3回目を作って2回目だけ削除した場合、次は3回目ではなく4回目になる。 | `iscony/core/services/operations.py:1771` |
| R05-10 | 05_league.md | 5.8・240行 | 反例 | 差し替え後に進行位置を変えても、同じSchedule行が追加試合を指していれば取り消せる。日程区分・コート・試合目が元の位置かは確認せず、取り消しも移動後の位置で元の不戦試合へ置き換える。「その進行枠が変わっていなければ」という条件より判定が狭い。 | `iscony/core/services/operations.py:1973`、`:1985`、`:2415`、`:2426` |
| R05-11 | 05_league.md、03_architecture.md | 5.9・264〜267行、3.3・154〜159行 | 反例 | GETによる書き込みの具体的な抜けがある。日程区分が一つもない大会で追加対戦画面をGETすると、変更中でも「本日程」を作成する。ミドルウェアはGETを無条件で通し、viewはHTTPメソッドの分岐前に作成する。I39の日程区分分割とは別の経路。 | `iscony/core/middleware.py:125`、`iscony/core/views/league.py:651`、`iscony/core/models.py:1699` |
| R05-12 | 05_league.md | 5.7・204行、5.12・380行 | 動作の相違 | 「リーグ枠棄権の画面へはリーグ枠編集からしか行けない」は現在のコードと異なる。Stage進行/横断表示のリーグ表でも、参加者名のリンクから同じ画面へ入れる。入口を移す予定と、すでに存在する入口を分けて記述する必要がある。 | `iscony/core/views/stage.py:491`、`iscony/core/views/league.py:279`、`iscony/core/templates/core/category_stage_overview.html:275`、`iscony/core/templates/core/_round_robin_main_row.html:18` |
| R05-13 | 03_architecture.md | 3.2・81行 | 動作の相違 | `request`を受ける関数「156個」は現在の定義数と合わない。Pythonの構文として`request`引数を持つ関数を数えると169個（非公開の補助関数28個を含む）。複数行に分けた関数定義も含め、集計条件と数値の見直しが必要。 | `iscony/core/views/dashboard.py:355`、`:3273`、`iscony/core/views/day_change_session.py:12` ほか、`iscony/core/views/`全16ファイルの関数定義 |
| R05-14 | 03_architecture.md | 3.2・83行 | 動作の相違 | `operations.py`は4,165行ではなく4,195行。services全15ファイルの合計も8,096行で、「約7,600行」から更新されていない。I19の4,195行という記載はコードと一致する。 | `iscony/core/services/operations.py:4195`、`iscony/core/services/day_addition.py:401`、`iscony/core/services/backups.py:438` ほかservices全15ファイル |
| R05-15 | improvements.md | I36「現状」・392行 | 動作の相違 | `reset_rank=False`でも、全試合終了後の同率が解けなければ、手入力順位は消える。「未終了なら空になる」という例外だけでは不足。例えば、解けない同率に手入力順位を付け、順位に含めない追加試合を削除すると、その順位も消える。05章189行とQ4には、この条件が正しく書かれている。 | `iscony/core/services/operations.py:1949`、`:2839`、`:2940` |

### Claude確認（2026-12-14）

| No | 結果 | 確認内容・対応 |
|---|---|---|
| R05-01 | 修正済 | `assign_participant_with_shift`（`iscony/core/services/participants.py:374-437`）は、指定した枠だけを `_entry_has_completed_match` で確かめ、後ろへ送る枠は確かめない。5.3 と I34 に書き足した |
| R05-02 | 修正済 | `add_league_entry_slot`（`iscony/core/services/stage_setup.py:231-300`）に試合を作る処理は無い。試合を作る経路を `RoundRobinMatch.objects.create` で全部探し、+1枠の足りない試合を作れたのは削除済みの `generate_group_matches` だけだったことを確かめた。5.3 に書き、新しく I40 を立てた |
| R05-03 | 修正済 | ずらす対象は、同じ Stage の数字の番号のうち、足した位置以上（消すときは消した番号より大きい）もの（`iscony/core/services/stage_setup.py:184-214`、`iscony/core/services/participants.py:487-`）。5.3 を直した |
| R05-04 | 修正済 | 順位入力の画面は既存の `GroupRanking` の行だけを並べ（`iscony/core/views/league.py:1001-1007`）、Stage の作成では順位の行を作らない。5.6 に前提を書いた |
| R05-05 | 修正済 | `undo_schedule_replacement`（`iscony/core/services/operations.py:1954-2001`）は追加試合を消すだけで、`update_group_ranking` を呼ばない（編集の画面からの削除は `:1949` で呼ぶ）。5.6 の表と注を直した |
| R05-06 | 修正済 | セルは `match_map`（1回目の対戦、`iscony/core/views/league.py:266-271`）から、得失差は順位に数える試合全部から数える（`:514-551`）。5.6「順位の表示」に書き足した |
| R05-07 | 修正済 | 残すのは両方のスコアがそろった試合だけ（`iscony/core/services/operations.py:3036-3040`）。5.7 を直した |
| R05-08 | 修正済 | `LeagueEntryAdmin`（`iscony/core/admin.py:186`）は `retired_reason` を外していない。5.7 を「運営の画面からは入力しない。管理サイトでは入力できる」に直した |
| R05-09 | 修正済 | `meeting_number` の最大＋1（`iscony/core/services/operations.py:1771-1776`）。5.8 を直した |
| R05-10 | 修正済 | 取り消しの条件は、進行表の行がまだ追加試合を指していること（`iscony/core/services/operations.py:1973-1974`）だけで、位置は見ない。5.8 を直した |
| R05-11 | 修正済 | `add_extra_round_robin_match` は、メソッドの分岐の前に `ScheduleBlock.get_default` を呼ぶ（`iscony/core/views/league.py:651-652`）。日程区分が無い大会でだけ起きる。5.9 と I39 に書き足した |
| R05-12 | 修正済 | `include_operations` のとき、リーグ表の行の参加者名を `league_entry_action` へのリンクにする（`iscony/core/views/league.py:276-283`、`iscony/core/templates/core/_round_robin_main_row.html:18`）。5.7 と 5.12 を直した |
| R05-13 | 修正済 | 構文（ast）で数え直した。引数に `request` を取る関数は 169個、うち内部用 28個。3.2 を直し、数え方を書いた |
| R05-14 | 修正済 | `wc -l` で確かめた。`operations.py` 4,195行、services の合計 8,096行。3.2 を直した |
| R05-15 | 修正済 | `calculated_rank` が None なら `reset_rank` に関わらず None にする（`iscony/core/services/operations.py:2922-2944`）。同率が解けないときも含む。I36 を直した |

- Claude からの補足: 戻り先が送られなかったときに「カテゴリ詳細」へ戻る画面は、差し替えの取り消しのほかに、追加対戦の追加・編集と順位入力もあった（`iscony/core/views/league.py:640-643`, `:760-763`, `:997-999`）。I35 に書き足した。

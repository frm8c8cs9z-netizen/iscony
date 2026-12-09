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

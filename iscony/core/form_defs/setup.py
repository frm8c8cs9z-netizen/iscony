"""Tournament setup and administration forms.

These forms manage tournament-level settings, category ordering, and cloning.
They are separate from day-of result input because many of these fields affect
the entire event and should eventually sit behind stronger permissions.
"""

from django import forms
from django.core.exceptions import ValidationError

from ..constants import PARTICIPANT_ORGANIZATION_INPUT_CODES
from ..helpers.tournament_codes import validate_tournament_code
from ..models import Category, Group, Participant, Stage, Tournament
from .tournament import (
    TOURNAMENT_SCORE_COLOR_DEFAULT,
    TOURNAMENT_SCORE_COLOR_PRESETS,
)


class CategoryOrderForm(forms.ModelForm):

    class Meta:
        model = Category
        fields = [
            "display_order",
        ]


class GroupOrderForm(forms.ModelForm):

    class Meta:
        model = Group
        fields = [
            "display_order",
        ]


class CategoryForm(forms.ModelForm):

    def __init__(self, *args, **kwargs):
        tournament = kwargs.pop("tournament", None)
        super().__init__(*args, **kwargs)
        from ..models import TournamentColor
        from ..services.category_colors import get_tournament_palette, category_color_rows
        from django.utils.html import format_html
        tournament = tournament or (self.instance.tournament if self.instance.tournament_id else None)
        self.fields["color"].queryset = TournamentColor.objects.none()
        if tournament:
            self.instance.tournament = tournament
            palette = get_tournament_palette(tournament)
            self.fields["color"].queryset = TournamentColor.objects.filter(pk__in=[c.pk for c in palette])
            rows = category_color_rows(tournament)
            try:
                order = int(self.data.get("display_order", self.instance.display_order))
            except (TypeError, ValueError):
                order = self.instance.display_order
            position = sum(c.display_order <= order for c in rows)
            auto = next((c.automatic_color for c in rows if c.pk == self.instance.pk),
                        palette[position % len(palette)].color)
            def swatch(color, label):
                return format_html(
                    '<span style="display:inline-block;width:18px;height:18px;'
                    'border:1px solid #888;background:{};vertical-align:middle"></span> {}',
                    color, label,
                )
            self.fields["color"].widget = forms.RadioSelect()
            self.fields["color"].choices = [("", swatch(auto, "自動"))] + [(c.pk, swatch(c.color, c.color)) for c in palette]
        self.fields["scoring_mode"].required = False
        self.fields["star_entry_mode"].required = False

    class Meta:

        model = Category

        fields = [
            "name",
            "display_order",
            "scoring_mode",
            "star_entry_mode",
            "color",
        ]

        labels = {
            "name": "カテゴリ名",
            "display_order": "表示順",
            "scoring_mode": "スコアの付け方",
            "star_entry_mode": "団体戦の入力方法",
        }

        help_texts = {
            "star_entry_mode": "団体戦(星取)のときだけ使います。",
        }

    def clean_scoring_mode(self):
        return (
            self.cleaned_data.get("scoring_mode")
            or Category.SCORING_MODE_INDIVIDUAL
        )

    def clean_star_entry_mode(self):
        return (
            self.cleaned_data.get("star_entry_mode")
            or Category.STAR_ENTRY_SUMMARY
        )


class StageUniqueFormMixin:

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.is_bound and "leg_number_start" not in self.data:
            self.data = self.data.copy()
            self.data["leg_number_start"] = self.instance.leg_number_start
        self.fields["show_leg_numbers"].help_text = (
            "大会内で足の番号を出す場合も、チェックを外すとこのStageには出しません。"
            "進出元のある表では、いつも出します。"
        )
        self.fields["leg_number_start"].help_text = (
            "Stage内の表の順に続き番号を振ります。"
            "変更すると、印刷済みのスコアシート・トーナメント表と足の番号が変わります。"
        )

    def validate_unique(self):
        exclude = self._get_validation_exclusions()

        if self.instance.category_id and "category" in exclude:
            exclude.remove("category")

        if self.instance.code and "code" in exclude:
            exclude.remove("code")

        try:
            self.instance.validate_unique(exclude=exclude)
        except ValidationError as error:
            self._update_errors(error)


class StageForm(StageUniqueFormMixin, forms.ModelForm):

    class Meta:

        model = Stage

        fields = [
            "name",
            "stage_type",
            "display_order",
            "leg_number_start",
            "show_leg_numbers",
        ]

        labels = {
            "name": "名前",
            "stage_type": "種別",
            "display_order": "表示順",
        }

        error_messages = {
            "name": {
                "required": "名前を入力してください。",
            },
            "stage_type": {
                "required": "種別を選択してください。",
            },
            "display_order": {
                "required": "表示順を入力してください。",
            },
        }


class StageEditForm(StageUniqueFormMixin, forms.ModelForm):

    class Meta:

        model = Stage

        fields = [
            "name",
            "display_order",
            "leg_number_start",
            "show_leg_numbers",
        ]

        labels = {
            "name": "名前",
            "display_order": "表示順",
        }

        error_messages = {
            "name": {
                "required": "名前を入力してください。",
            },
            "display_order": {
                "required": "表示順を入力してください。",
            },
        }


class StageSlotSetupForm(forms.Form):
    """Stage追加時の枠数決定を扱う補助フォーム。"""

    ADVANCEMENT_MODE_DIRECT = "direct"
    ADVANCEMENT_MODE_SOURCE = "source"

    ADVANCEMENT_MODE_CHOICES = [
        (ADVANCEMENT_MODE_DIRECT, "参加者を直接割り当てる"),
        (ADVANCEMENT_MODE_SOURCE, "他のStageの結果を使う"),
    ]

    pair_count = forms.IntegerField(
        min_value=1,
        label="参加ペア数",
        widget=forms.TextInput(
            attrs={
                "autocomplete": "off",
                "inputmode": "numeric",
                "pattern": "[0-9]*",
            },
        ),
    )
    group_count = forms.IntegerField(
        required=False,
        min_value=1,
        label="グループ数",
    )
    group_sizes = forms.CharField(
        required=False,
        label="グループごとの組数",
        help_text="上のグループから順に入力します(例: 4,3,3)。空欄なら若いグループから+1にします。",
        widget=forms.TextInput(attrs={"placeholder": "例: 4,3,3", "autocomplete": "off"}),
    )
    match_games = forms.IntegerField(
        required=False,
        label="ゲーム数",
    )
    use_multi_bracket = forms.BooleanField(
        required=False,
        label="複数のトーナメント表を作る",
    )
    start_rounds = forms.CharField(
        required=False, widget=forms.HiddenInput,
        label="開始回戦(上の組から順に)",
    )
    bracket_list = forms.CharField(
        required=False,
        widget=forms.HiddenInput,
    )
    advancement_mode = forms.ChoiceField(
        choices=ADVANCEMENT_MODE_CHOICES,
        required=False,
        initial=ADVANCEMENT_MODE_DIRECT,
        widget=forms.RadioSelect,
        label="枠の決め方",
    )
    advancement_source_stage = forms.ModelChoiceField(
        queryset=Stage.objects.none(),
        required=False,
        label="進出元Stage",
    )

    def __init__(self, *args, category=None, exclude_stage_id=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.category = category

        if category is not None:
            if category.scoring_mode == Category.SCORING_MODE_STAR:
                self.fields["match_games"].label = "対戦数"
                self.fields["match_games"].help_text = (
                    "星取方式の対戦数です。通常は3または5です。"
                )

            queryset = Stage.objects.filter(
                category=category,
                stage_type__in=[
                    Stage.TYPE_LEAGUE,
                    Stage.TYPE_TOURNAMENT,
                ],
            )

            if exclude_stage_id is not None:
                queryset = queryset.exclude(id=exclude_stage_id)

            self.fields["advancement_source_stage"].queryset = queryset.order_by(
                "display_order",
                "name",
            )

    def clean_match_games(self):
        match_games = self.cleaned_data.get("match_games")
        if (
            self.category is not None
            and self.category.scoring_mode == Category.SCORING_MODE_STAR
            and match_games is not None
            and (match_games < 1 or match_games % 2 == 0)
        ):
            raise forms.ValidationError(
                "対戦数は奇数で入力してください(過半数で勝敗が決まるため)。"
            )
        return match_games


class ParticipantForm(forms.ModelForm):
    """通常の参加者追加・編集フォーム。

    当日変更ではなく、名簿そのものを整えるためのフォーム。
    所属は第1段階ではペア共通入力として扱い、保存処理側で
    player1/player2 の両方へ同じ値を書き込む。
    """

    class Meta:
        model = Participant
        fields = [
            "entry_code",
            "display_order",
            "player1_name",
            "original_player1_short_name",
            "player2_name",
            "original_player2_short_name",
        ]
        labels = {
            "entry_code": "エントリーコード",
            "display_order": "表示順",
            "player1_name": "選手1氏名",
            "original_player1_short_name": "選手1短縮名",
            "player2_name": "選手2氏名",
            "original_player2_short_name": "選手2短縮名",
        }
        help_texts = {
            "player2_name": "シングルスの場合は空欄にしてください。",
            "original_player1_short_name": (
                "未入力の場合は氏名から自動的に短縮表示します。"
            ),
            "original_player2_short_name": (
                "未入力の場合は氏名から自動的に短縮表示します。"
            ),
        }

    def __init__(
            self,
            *args,
            tournament=None,
            organization_initials=None,
            **kwargs):
        self.tournament = tournament
        super().__init__(*args, **kwargs)

        self.fields["entry_code"].widget.attrs.update(
            {
                "autocomplete": "off",
                "autocapitalize": "characters",
                "spellcheck": "false",
                "inputmode": "text",
            }
        )
        self.fields["display_order"].widget.attrs.update(
            {
                "autocomplete": "off",
                "inputmode": "numeric",
                "pattern": "[0-9]*",
            }
        )
        for name_field in [
                "player1_name",
                "original_player1_short_name",
                "player2_name",
                "original_player2_short_name",
        ]:
            self.fields[name_field].widget.attrs.update(
                {
                    "autocomplete": "off",
                    "inputmode": "text",
                    "lang": "ja",
                    "spellcheck": "false",
                }
            )

        from ..services.draw_confirmation import participant_draw_confirmed, protect_form_fields
        if participant_draw_confirmed(self.instance):
            protect_form_fields(self, ["entry_code"])

        field_labels = {}
        if tournament:
            field_labels = {
                field.code: field.label
                for field in tournament.organization_fields.all()
            }

        initials = organization_initials or {"player1": {}, "player2": {}}
        for player_no in (1, 2):
            player_key = f"player{player_no}"
            for code in PARTICIPANT_ORGANIZATION_INPUT_CODES:
                field_name = f"{player_key}_{code}"
                default_label = f"所属{code.removeprefix('org')}"
                label = f"選手{player_no} {field_labels.get(code, default_label)}"
                self.fields[field_name] = forms.CharField(
                    label=label,
                    required=False,
                    initial=initials.get(player_key, {}).get(code, ""),
                    widget=forms.TextInput(
                        attrs={
                            "class": "participant-org-input",
                            "data-org-code": code,
                            "data-org-player": str(player_no),
                        }
                    ),
                )

    def clean_entry_code(self):
        from ..services.draw_confirmation import participant_draw_confirmed, DRAW_CONFIRMED_REASON
        value = self.cleaned_data["entry_code"].strip()
        if participant_draw_confirmed(self.instance) and value != self.instance.entry_code:
            raise forms.ValidationError(DRAW_CONFIRMED_REASON)
        return value

    def clean_player1_name(self):
        return self.cleaned_data["player1_name"].strip()

    def clean_player2_name(self):
        return self.cleaned_data["player2_name"].strip()

    def clean(self):
        cleaned_data = super().clean()
        # 当日追加の派生フォームはコード・表示順を持たず、既存の入力規則を使う。
        if (
            "entry_code" in self.fields
            and cleaned_data.get("player2_name") == ""
            and any(
                cleaned_data.get(f"player2_{code}")
                for code in PARTICIPANT_ORGANIZATION_INPUT_CODES
            )
        ):
            self.add_error(
                "player2_name",
                "選手2の氏名が空のときは、選手2の所属は入力できません。",
            )
        return cleaned_data

    def organization_values(self):
        result = {"player1": {}, "player2": {}}
        for player_no in (1, 2):
            player_key = f"player{player_no}"
            for code in PARTICIPANT_ORGANIZATION_INPUT_CODES:
                field_name = f"{player_key}_{code}"
                result[player_key][code] = (
                    self.cleaned_data.get(field_name, "") or ""
                ).strip()
        return result

    def save(self, commit=True):
        participant = super().save(commit=False)
        participant.original_player1_name = participant.player1_name
        participant.original_player2_name = participant.player2_name

        if commit:
            participant.save()

        return participant


class DayPlayerChangeForm(forms.ModelForm):
    """当日選手変更の入力フォーム。

    current_* フィールドだけを扱う。空欄のまま保存する場合は、
    呼び出し側(view)でNoneに正規化すること(このフォーム自体は
    空文字列をそのまま返す)。
    """

    class Meta:
        model = Participant
        fields = [
            "current_player1_name",
            "current_player1_short_name",
            "current_player2_name",
            "current_player2_short_name",
        ]
        labels = {
            "current_player1_name": "選手1 当日の氏名",
            "current_player1_short_name": "選手1 当日の短縮名",
            "current_player2_name": "選手2 当日の氏名",
            "current_player2_short_name": "選手2 当日の短縮名",
        }
        help_texts = {
            "current_player1_name": (
                "変更がない場合は空欄のままにしてください。"
            ),
            "current_player1_short_name": (
                "未入力の場合は氏名から自動的に短縮表示します。"
            ),
            "current_player2_name": (
                "変更がない場合は空欄のままにしてください。"
            ),
            "current_player2_short_name": (
                "未入力の場合は氏名から自動的に短縮表示します。"
            ),
        }

    def __init__(
            self,
            *args,
            tournament=None,
            organization_initials=None,
            **kwargs):
        super().__init__(*args, **kwargs)
        self.tournament = tournament

        field_labels = {}
        if tournament:
            field_labels = {
                field.code: field.label
                for field in tournament.organization_fields.all()
            }

        initials = organization_initials or {"player1": {}, "player2": {}}

        for player_no in (1, 2):
            player_key = f"player{player_no}"
            for code in PARTICIPANT_ORGANIZATION_INPUT_CODES:
                field_name = f"current_player{player_no}_{code}"
                default_label = f"所属{code.removeprefix('org')}"
                label = f"選手{player_no} 当日の{field_labels.get(code, default_label)}"
                self.fields[field_name] = forms.CharField(
                    label=label,
                    required=False,
                    initial=initials.get(player_key, {}).get(code, ""),
                )

    def clean(self):
        cleaned_data = super().clean()
        for player_no in (1, 2):
            name_field = f"current_player{player_no}_name"
            short_name_field = f"current_player{player_no}_short_name"
            if (
                (cleaned_data.get(short_name_field) or "").strip()
                and not (cleaned_data.get(name_field) or "").strip()
            ):
                self.add_error(
                    short_name_field,
                    "略称だけを直すときは、参加者編集で行ってください。",
                )
        return cleaned_data

    def organization_values(self):
        result = {"player1": {}, "player2": {}}
        for player_no in (1, 2):
            player_key = f"player{player_no}"
            for code in PARTICIPANT_ORGANIZATION_INPUT_CODES:
                field_name = f"current_player{player_no}_{code}"
                result[player_key][code] = (
                    self.cleaned_data.get(field_name, "") or ""
                ).strip()
        return result


class TournamentSettingsForm(forms.ModelForm):

    def clean_public_notice(self):
        return self.cleaned_data["public_notice"].strip()

    def clean_default_match_games(self):
        games = self.cleaned_data["default_match_games"]
        if games < 3 or games > 9 or games % 2 == 0:
            raise forms.ValidationError("基本ゲーム数は3〜9の奇数で入力してください。")
        return games

    def clean_organization_display_mode(self):
        return (self.cleaned_data.get("organization_display_mode")
                or self.instance.organization_display_mode
                or Tournament.ORGANIZATION_FORMAL)

    class Meta:

        model = Tournament

        fields = [
            "default_match_games",
            "public_notice",
            "score_sheet_template",
            "score_sheet_print_match_code",
            "score_sheet_print_match_key",
            "organization_display_mode",
            "default_league_entry_display_mode",
            "default_league_score_color_mode",
            "default_tournament_entry_display_mode",
            "default_tournament_reflected_entry_code_mode",
            "default_tournament_layout_type",
            "default_single_champion_display_mode",
            "default_single_champion_text_layout",
            "default_split_champion_display_mode",
            "default_split_champion_text_layout",
            "default_tournament_score_display_mode",
            "default_tournament_row_gap_density",
            "default_tournament_score_anchor_clearance",
            "default_tournament_match_code_clearance",
            "default_tournament_match_code_font_size",
            "default_tournament_score_color",
        ]

        labels = {
            "score_sheet_template": "スコアシートテンプレート",
            "default_league_entry_display_mode": "リーグ参加者表示",
            "default_league_score_color_mode": "リーグ表の色分け",
            "default_tournament_entry_display_mode": "トーナメント参加者表示",
            "default_tournament_reflected_entry_code_mode": "後続反映済みコード表示",
            "default_tournament_layout_type": "トーナメント表示方式",
            "default_single_champion_display_mode": "片側表示時の優勝者表示",
            "default_single_champion_text_layout": "片側表示時の優勝者文字組み",
            "default_split_champion_display_mode": "左右表示時の優勝者表示",
            "default_split_champion_text_layout": "左右表示時の優勝者文字組み",
            "default_tournament_score_display_mode": "トーナメントスコア表示",
            "default_tournament_row_gap_density": "トーナメント行間密度",
            "default_tournament_score_anchor_clearance": "得失ゲーム数のクリアランス",
            "default_tournament_match_code_clearance": "マッチコードのクリアランス",
            "default_tournament_match_code_font_size": "マッチコードのフォントサイズ",
            "default_tournament_score_color": "得失ゲーム数の色",
        }

        help_texts = {
            "public_notice": "空欄なら表示しません。公開トップ・公開進行表・公開の結果画面に表示されます。",
            "default_match_games": (
                "新しく作る試合のゲーム数です。作成済みの試合は変わりません。"
                "試合ごとに変えるときは進行表CSVの「ゲーム数」で指定します。"
                "団体戦(星取方式)のカテゴリには使いません。"
            ),
            "score_sheet_template": (
                "スコアシートPDFに使うテンプレートです。未選択の場合は標準テンプレートを使います。"
            ),
            "default_league_entry_display_mode": (
                "リーグ表、進行表、補助表などでリーグ枠を表示するときの標準形式です。"
            ),
            "default_league_score_color_mode": (
                "リーグ表の勝敗セルに色を付けるかどうかを指定します。"
            ),
            "default_tournament_entry_display_mode": (
                "トーナメント表に参加者名を表示するときの標準形式です。"
            ),
            "default_tournament_reflected_entry_code_mode": (
                "後続Stageのトーナメント枠に参加者が反映された後、"
                "枠コードとして表示する値を指定します。"
            ),
            "default_tournament_layout_type": (
                "新規トーナメントや大会デフォルト使用中のトーナメントに適用されます。"
            ),
            "default_single_champion_display_mode": (
                "片側表示のトーナメントで優勝者を表示するときの標準形式です。"
            ),
            "default_single_champion_text_layout": (
                "片側表示のトーナメントで優勝者名と所属をどう組むかを指定します。"
            ),
            "default_split_champion_display_mode": (
                "左右表示のトーナメントで優勝者を表示するときの標準形式です。"
            ),
            "default_split_champion_text_layout": (
                "左右表示のトーナメントで優勝者名と所属をどう組むかを指定します。"
            ),
            "default_tournament_score_display_mode": (
                "トーナメント表に勝敗ゲーム数を表示する範囲を指定します。"
            ),
            "default_tournament_row_gap_density": (
                "トーナメント表の参加者行の縦間隔を指定します。"
                "詰めるほど表全体の高さが低くなりますが、参加者名の行数によっては"
                "この設定より広くなることがあります。"
            ),
            "default_tournament_score_anchor_clearance": (
                "得失ゲーム数を、進出先へ向かう線からどれだけ離して表示するかを指定します。"
            ),
            "default_tournament_match_code_clearance": (
                "マッチコード(M1など)を、進出先へ向かう線からどれだけ離して"
                "表示するかを指定します。"
            ),
            "default_tournament_match_code_font_size": (
                "マッチコードの文字サイズを指定します。"
            ),
            "default_tournament_score_color": (
                "色をクリックして選ぶか、カスタム色を使ってください。"
            ),
        }

        widgets = {
            "public_notice": forms.Textarea(attrs={
                "rows": 4,
                "placeholder": "例: テスト運用中のシステムです。結果が実際と異なることがあります。必ず張り出しでご確認ください。",
                "style": "box-sizing: border-box; width: 100%; max-width: 680px;",
            }),
            "default_tournament_score_color": forms.HiddenInput(),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["organization_display_mode"].required = False
        self.score_color_presets = TOURNAMENT_SCORE_COLOR_PRESETS
        self.score_color_value = (
            self.instance.default_tournament_score_color
            or TOURNAMENT_SCORE_COLOR_DEFAULT
        )


class TournamentCreateForm(forms.Form):
    name = forms.CharField(
        max_length=100, label="大会名",
        error_messages={
            "required": "大会名を入力してください。",
            "max_length": "大会名は100文字以内で入力してください。",
        },
    )
    code = forms.CharField(
        max_length=20, label="大会コード",
        help_text="英大文字・数字・_・- の1〜20文字で入力します。小文字は大文字へ変換されます。",
        error_messages={
            "required": "大会コードを入力してください。",
            "max_length": "大会コードは20文字以内で入力してください。",
        },
    )
    start_date = forms.DateField(
        required=False, label="開催日",
        widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
        error_messages={"invalid": "開催日を正しい日付で入力してください。"},
    )

    def __init__(self, *args, owner=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.owner = owner

    def clean_name(self):
        name = self.cleaned_data["name"].strip()
        tournaments = Tournament.objects.filter(name=name)
        if self.owner is not None:
            tournaments = tournaments.filter(owner=self.owner)
        if tournaments.exists():
            raise forms.ValidationError("この大会名は既に使われています。")
        return name

    def clean_code(self):
        code = self.cleaned_data["code"].strip().upper()
        if len(code) > 20:
            raise forms.ValidationError("大会コードは20文字以内で入力してください。")
        validate_tournament_code(code)
        if Tournament.objects.filter(code=code).exists():
            raise forms.ValidationError("この大会コードは既に使われています。")
        return code


class TournamentBasicInfoForm(forms.Form):
    """大会コードを変えずに、大会名と開催日だけを編集する。"""

    name = forms.CharField(
        max_length=100, label="大会名",
        error_messages={
            "required": "大会名を入力してください。",
            "max_length": "大会名は100文字以内で入力してください。",
        },
    )
    start_date = forms.DateField(
        required=False, label="開催日",
        widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
        error_messages={"invalid": "開催日を正しい日付で入力してください。"},
    )

    def __init__(self, *args, tournament, **kwargs):
        self.tournament = tournament
        kwargs.setdefault("initial", {
            "name": tournament.name,
            "start_date": tournament.start_date,
        })
        kwargs.setdefault("auto_id", "id_basic_%s")
        super().__init__(*args, **kwargs)

    def clean_name(self):
        name = self.cleaned_data["name"].strip()
        tournaments = Tournament.objects.filter(name=name).exclude(pk=self.tournament.pk)
        if self.tournament.owner_id is not None:
            tournaments = tournaments.filter(owner=self.tournament.owner)
        if tournaments.exists():
            raise forms.ValidationError("この大会名は既に使われています。")
        return name


class TournamentCloneForm(forms.Form):

    name = forms.CharField(
        max_length=100,
        label="新しい大会名",
    )
    code = forms.CharField(
        max_length=20,
        label="新しい大会コード",
        help_text="英大文字・数字・_・- の1〜20文字で入力します。小文字は大文字へ変換されます。",
    )

    def __init__(self, *args, owner=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.owner = owner

    def clean_name(self):
        name = self.cleaned_data["name"].strip()

        tournaments = Tournament.objects.filter(name=name)
        if self.owner is not None:
            tournaments = tournaments.filter(owner=self.owner)
        if tournaments.exists():
            raise forms.ValidationError("この大会名は既に使われています。")

        return name

    def clean_code(self):
        code = self.cleaned_data["code"].strip().upper()

        validate_tournament_code(code)
        if Tournament.objects.filter(code=code).exists():
            raise forms.ValidationError("この大会コードは既に使われています。")

        return code


class TournamentReviveForm(forms.Form):
    new_code = forms.CharField(
        label="新しい大会コード", max_length=20,
        error_messages={
            "required": "新しい大会コードを入力してください。",
            "max_length": "新しい大会コードは20文字以内で入力してください。",
        },
    )

    def clean_new_code(self):
        code = self.cleaned_data["new_code"].strip().upper()
        # 大文字化で文字数が増える入力も保存前に検証する。
        if len(code) > 20:
            raise forms.ValidationError("新しい大会コードは20文字以内で入力してください。")
        validate_tournament_code(code)
        if Tournament.objects.filter(code=code).exists():
            raise forms.ValidationError("この大会コードは既に使われています。")
        return code

"""Tournament structure and maintenance forms.

Tournament forms are used for bracket generation, bracket display settings,
slot participant edits, and advanced match reference edits. Keep these forms
separate from result input so dangerous structure edits can later be protected
by stronger permissions.
"""

from django import forms

from ..models import Category, Participant, TournamentBracket, TournamentEntry, TournamentMatch
from ..services.participants import (
    find_conflicting_tournament_entry,
    tournament_entry_has_completed_match,
)
from .fields import TournamentEntryChoiceField


TOURNAMENT_SCORE_COLOR_PRESETS = [
    {"name": "赤", "value": "#D32F2F"},
    {"name": "青", "value": "#1B5FBF"},
    {"name": "緑", "value": "#2E7D32"},
    {"name": "オレンジ", "value": "#EF6C00"},
    {"name": "紫", "value": "#6A1B9A"},
    {"name": "黒", "value": "#222222"},
]

TOURNAMENT_SCORE_COLOR_DEFAULT = "#D32F2F"


class TournamentEntryEditForm(forms.ModelForm):

    class Meta:
        model = TournamentEntry
        fields = [
            "participant",
        ]
        labels = {
            "participant": "参加者",
        }
        help_texts = {
            "participant": (
                "このトーナメント枠に入れる参加者を選びます。"
                "枠番号や表示順は変更しません。"
            ),
        }

    def __init__(self, *args, category=None, **kwargs):
        super().__init__(*args, **kwargs)

        if category:
            self.fields["participant"].queryset = (
                Participant.objects.filter(
                    category=category,
                ).order_by(
                    "display_order",
                    "entry_code",
                )
            )

    def clean(self):
        cleaned_data = super().clean()
        participant = cleaned_data.get("participant")

        if tournament_entry_has_completed_match(self.instance):
            self.add_error(
                "participant",
                "結果入力済みの試合があるため、参加者を変更できません。",
            )
            return cleaned_data

        if hasattr(self.instance, "advancement_source"):
            self.add_error(
                "participant",
                "この枠には進出元ピースが割り当てられています。"
                "参加者を直接編集する前に、進出元ピースの割当を"
                "解除してください。",
            )
            return cleaned_data

        if participant:
            conflict = find_conflicting_tournament_entry(
                participant,
                self.instance.bracket.stage,
                exclude_id=self.instance.pk,
            )
            if conflict:
                self.add_error(
                    "participant",
                    f"この参加者は既に{conflict.bracket.name}に割り当てられています。",
                )

        return cleaned_data


class TournamentMatchEditForm(forms.ModelForm):

    pair1 = TournamentEntryChoiceField(
        queryset=TournamentEntry.objects.none(),
        required=False,
        label="参照枠1",
        help_text=(
            "この試合が参照する既存のトーナメント枠を選び替えます。"
            "勝者/敗者などの進出元条件そのものは変更できません。"
        ),
    )
    pair2 = TournamentEntryChoiceField(
        queryset=TournamentEntry.objects.none(),
        required=False,
        label="参照枠2",
        help_text=(
            "この試合が参照する既存のトーナメント枠を選び替えます。"
            "勝者/敗者などの進出元条件そのものは変更できません。"
        ),
    )
    winner = TournamentEntryChoiceField(
        queryset=TournamentEntry.objects.none(),
        required=False,
        label="勝者",
        help_text="勝者は対戦枠1または対戦枠2から選択してください。",
    )

    class Meta:

        model = TournamentMatch

        fields = [
            "match_label",
            "pair1",
            "pair2",
            "match_games",
            "winner",
        ]
        labels = {
            "match_label": "表示名",
            "match_games": "ゲーム数",
        }
        help_texts = {
            "match_label": "トーナメント表や管理画面に表示する試合名です。",
            "match_games": "この試合のゲーム数です。",
        }

    def __init__(self, *args, category=None, **kwargs):
        super().__init__(*args, **kwargs)
        from ..services.draw_confirmation import stage_draw_confirmed, protect_form_fields
        if self.instance.pk and stage_draw_confirmed(self.instance.bracket.stage):
            protect_form_fields(self, ['pair1', 'pair2'])

        match_category = category
        if self.instance.bracket_id:
            match_category = self.instance.bracket.category
        if (
            match_category is not None
            and match_category.scoring_mode == Category.SCORING_MODE_STAR
        ):
            self.fields["match_games"].label = "対戦数"
            self.fields["match_games"].help_text = "この試合の対戦数です(星取方式)。"

        entries = None
        if category:
            entries = TournamentEntry.objects.filter(
                bracket__category=category,
            ).select_related(
                "participant",
                "source_pair",
            ).order_by(
                "bracket__display_order",
                "bracket__name",
                "display_order",
                "pair_code",
            )
            self.fields["pair1"].queryset = entries
            self.fields["pair2"].queryset = entries

        self.fields["winner"].queryset = self._winner_queryset(
            entries=entries
        )
        self.match_category = match_category

    def clean_match_games(self):
        match_games = self.cleaned_data.get("match_games")
        if match_games is None:
            return match_games
        # 値を変えないときは確かめない(古いデータの値でも表示名などを直せるように)。
        if self.instance.pk and match_games == self.instance.match_games:
            return match_games
        # ModelFormは clean の後で instance に書き込むので、ここでは保存済みの値を見られる。
        match = self.instance
        has_result = match.pk and (
            match.pair1_games is not None
            or match.pair2_games is not None
            or match.winner_id is not None
            or match.result_type == TournamentMatch.RESULT_RETIREMENT
        )
        if has_result:
            raise forms.ValidationError("結果が入力済みのためゲーム数を変更できません。")
        if (
            self.match_category is not None
            and self.match_category.scoring_mode == Category.SCORING_MODE_STAR
        ):
            if match_games < 1 or match_games % 2 == 0:
                raise forms.ValidationError(
                    "対戦数は奇数で入力してください(過半数で勝敗が決まるため)。"
                )
        elif match_games < 3 or match_games > 9 or match_games % 2 == 0:
            raise forms.ValidationError("ゲーム数は3〜9の奇数で入力してください。")
        return match_games

    def _winner_queryset(self, *, entries=None):
        pair_ids = [
            pair_id
            for pair_id in [
                self.instance.pair1_id,
                self.instance.pair2_id,
            ]
            if pair_id
        ]

        if self.is_bound:
            for field_name in ["pair1", "pair2", "winner"]:
                pair_id = self.data.get(self.add_prefix(field_name))
                if pair_id:
                    pair_ids.append(pair_id)

        queryset = entries or TournamentEntry.objects.all()

        return queryset.filter(
            id__in=pair_ids,
        ).order_by(
            "display_order",
            "pair_code",
        )

    def clean(self):
        cleaned_data = super().clean()
        from ..services.draw_confirmation import stage_draw_confirmed, validate_protected_form_fields
        if self.instance.pk and stage_draw_confirmed(self.instance.bracket.stage):
            validate_protected_form_fields(self, cleaned_data, ['pair1', 'pair2'])
        pair1 = cleaned_data.get("pair1")
        pair2 = cleaned_data.get("pair2")
        winner = cleaned_data.get("winner")

        if winner and winner not in [pair1, pair2]:
            self.add_error(
                "winner",
                "勝者はpair1またはpair2から選択してください。",
            )

        return cleaned_data


class BracketGenerateForm(forms.Form):

    match_games = forms.IntegerField(
        initial=7,
        label="ゲーム数"
    )

    def clean_match_games(self):

        match_games = self.cleaned_data["match_games"]

        if (
            match_games < 3
            or match_games > 9
            or match_games % 2 == 0
        ):

            raise forms.ValidationError(
                "ゲーム数は3〜9の奇数で入力してください。"
            )

        return match_games

    def clean_size(self):

        size = self.cleaned_data["size"]

        # 2の累乗チェック
        if size & (size - 1) != 0:

            raise forms.ValidationError(
                "トーナメント枠数は 2,4,8,16... の形式で入力してください。"
            )

        return size


class TournamentBracketForm(forms.ModelForm):

    class Meta:

        model = TournamentBracket

        fields = [
            "category",
            "name",
            "use_tournament_defaults",
            "layout_type",
            "score_display_mode",
            "row_gap_density",
            "score_anchor_clearance",
            "match_code_clearance",
            "match_code_font_size",
            "entry_display_mode",
            "champion_display_mode",
            "champion_text_layout",
            "svg_split_count",
            "display_order",
        ]

        labels = {
            "category": "カテゴリ",
            "name": "トーナメント名",
            "use_tournament_defaults": "大会デフォルトを使う",
            "layout_type": "表示方式",
            "score_display_mode": "スコア表示",
            "row_gap_density": "行間密度",
            "score_anchor_clearance": "得失ゲーム数のクリアランス",
            "match_code_clearance": "マッチコードのクリアランス",
            "match_code_font_size": "マッチコードのフォントサイズ",
            "entry_display_mode": "参加者表示",
            "champion_display_mode": "優勝者表示",
            "champion_text_layout": "優勝者文字組み",
            "svg_split_count": "SVG分割数",
            "display_order": "表示順",
        }

        help_texts = {
            "use_tournament_defaults": (
                "ONの場合、このトーナメントの表示設定は大会デフォルトを使用します。"
                "保存時に下の個別表示設定は大会デフォルトへ戻ります。"
            ),
            "svg_split_count": (
                "1なら分割しません。"
                "2、4、8のような2のべき乗で指定すると、"
                "SVGを複数ブロックに分けて表示します。"
            ),
        }

    def __init__(
        self,
        *args,
        tournament=None,
        **kwargs
    ):

        super().__init__(
            *args,
            **kwargs
        )
        from ..services.draw_confirmation import stage_draw_confirmed, protect_form_fields
        if self.instance.pk and stage_draw_confirmed(self.instance.stage):
            protect_form_fields(self, ["category", "display_order"])


        if tournament:

            self.fields["category"].queryset = Category.objects.filter(
                tournament=tournament
            ).order_by(
                "display_order",
                "name"
            )

    def clean(self):
        cleaned_data = super().clean()
        from ..services.draw_confirmation import stage_draw_confirmed, validate_protected_form_fields
        if self.instance.pk and stage_draw_confirmed(self.instance.stage):
            validate_protected_form_fields(self, cleaned_data, ["category", "display_order"])
        return cleaned_data

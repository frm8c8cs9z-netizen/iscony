# core/models.py

import re
import secrets
import unicodedata

from django.conf import settings

from django.db import models, transaction
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator, MaxValueValidator
from django.core.validators import RegexValidator

from .helpers.display import (
    ENTRY_DISPLAY_INHERIT as DISPLAY_INHERIT,
    ENTRY_DISPLAY_NAME_ORG_2LINE as DISPLAY_NAME_ORG_2LINE,
    ENTRY_DISPLAY_ONE_LINE as DISPLAY_ONE_LINE,
    ENTRY_DISPLAY_PLAYER_ROWS as DISPLAY_PLAYER_ROWS,
    ENTRY_DISPLAY_SHORT_ORG_2LINE as DISPLAY_SHORT_ORG_2LINE,
)
from .match_keys import (
    MATCH_KEY_KIND_LEAGUE,
    MATCH_KEY_KIND_TOURNAMENT,
    build_match_key,
    next_match_key_sequence,
)


def validate_power_of_two(value):
    if value < 1:
        raise ValidationError("分割数は1以上で指定してください。")

    if value & (value - 1):
        raise ValidationError("分割数は1または2のべき乗で指定してください。")


# =========================================================
# スコアシート
# =========================================================
class ScoreSheetTemplate(models.Model):

    name = models.CharField(
        max_length=100
    )

    position_key = models.CharField(
        max_length=50,
        default="standard"
    )

    use_base_pdf = models.BooleanField(
        default=True
    )

    base_pdf_path = models.CharField(
        max_length=255,
        blank=True
    )

    def __str__(self):
        return self.name


# =========================================================
# 大会
# =========================================================
class Tournament(models.Model):
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT,
        related_name="owned_tournaments", verbose_name="所有者",
    )

    default_match_games = models.PositiveSmallIntegerField("基本ゲーム数", default=7)
    public_notice = models.TextField("一般向けのお知らせ", blank=True, default="")

    ORGANIZATION_FORMAL = "formal"
    ORGANIZATION_ABBREVIATION = "abbreviation"
    organization_display_mode = models.CharField(
        "所属の表示", max_length=16, default=ORGANIZATION_FORMAL,
        choices=[(ORGANIZATION_FORMAL, "正式名(所属1)"),
                 (ORGANIZATION_ABBREVIATION, "略称(所属2)")],
    )

    ENTRY_DISPLAY_SHORT_ORG_2LINE = DISPLAY_SHORT_ORG_2LINE
    ENTRY_DISPLAY_ONE_LINE = DISPLAY_ONE_LINE
    ENTRY_DISPLAY_NAME_ORG_2LINE = DISPLAY_NAME_ORG_2LINE
    ENTRY_DISPLAY_PLAYER_ROWS = DISPLAY_PLAYER_ROWS
    TOURNAMENT_LAYOUT_SINGLE = "single"
    TOURNAMENT_LAYOUT_SPLIT = "split"
    CHAMPION_DISPLAY_AUTO = "auto"
    CHAMPION_DISPLAY_HORIZONTAL_1LINE = "horizontal_1line"
    CHAMPION_DISPLAY_VERTICAL_1LINE = "vertical_1line"
    CHAMPION_DISPLAY_NONE = "none"
    CHAMPION_TEXT_AUTO = "auto"
    CHAMPION_TEXT_SHORT_ORG_2LINE = DISPLAY_SHORT_ORG_2LINE
    CHAMPION_TEXT_PLAYER_ROWS = DISPLAY_PLAYER_ROWS
    CHAMPION_TEXT_ONE_LINE = DISPLAY_ONE_LINE
    CHAMPION_TEXT_NAME_ORG_2LINE = DISPLAY_NAME_ORG_2LINE
    SCORE_DISPLAY_LOSER = "loser"
    SCORE_DISPLAY_BOTH = "both"
    SCORE_DISPLAY_NONE = "none"
    ROW_GAP_DENSITY_STANDARD = "standard"
    ROW_GAP_DENSITY_COMPACT = "compact"
    ROW_GAP_DENSITY_COMPACT2 = "compact2"
    ROW_GAP_DENSITY_MINIMUM = "minimum"
    SCORE_ANCHOR_CLEARANCE_LOOSE = "loose"
    SCORE_ANCHOR_CLEARANCE_STANDARD = "standard"
    SCORE_ANCHOR_CLEARANCE_TIGHT = "tight"
    SCORE_ANCHOR_CLEARANCE_NONE = "none"
    MATCH_CODE_CLEARANCE_STANDARD = "standard"
    MATCH_CODE_CLEARANCE_TIGHT = "tight"
    MATCH_CODE_CLEARANCE_TIGHTER = "tighter"
    MATCH_CODE_CLEARANCE_MINIMUM = "minimum"
    MATCH_CODE_FONT_SIZE_STANDARD = "standard"
    MATCH_CODE_FONT_SIZE_SMALL = "small"
    MATCH_CODE_FONT_SIZE_SMALLER = "smaller"
    MATCH_CODE_FONT_SIZE_MINIMUM = "minimum"
    LEAGUE_SCORE_COLOR_COLORED = "colored"
    LEAGUE_SCORE_COLOR_NONE = "none"
    REFLECTED_ENTRY_CODE_ENTRY_CODE = "entry_code"
    REFLECTED_ENTRY_CODE_SLOT_LABEL = "slot_label"

    ENTRY_DISPLAY_CHOICES = [
        (ENTRY_DISPLAY_SHORT_ORG_2LINE, "短い名前/所属2段"),
        (ENTRY_DISPLAY_ONE_LINE, "短い名前（所属）1行"),
        (ENTRY_DISPLAY_NAME_ORG_2LINE, "フル名前/所属2段"),
    ]

    TOURNAMENT_LAYOUT_CHOICES = [
        (TOURNAMENT_LAYOUT_SINGLE, "片側表示"),
        (TOURNAMENT_LAYOUT_SPLIT, "左右表示"),
    ]

    CHAMPION_DISPLAY_CHOICES = [
        (CHAMPION_DISPLAY_AUTO, "自動"),
        (CHAMPION_DISPLAY_HORIZONTAL_1LINE, "横書き"),
        (CHAMPION_DISPLAY_VERTICAL_1LINE, "縦書き"),
        (CHAMPION_DISPLAY_NONE, "表示しない"),
    ]

    SCORE_DISPLAY_CHOICES = [
        (SCORE_DISPLAY_LOSER, "負けのみ"),
        (SCORE_DISPLAY_BOTH, "勝ち負け両方"),
        (SCORE_DISPLAY_NONE, "表示しない"),
    ]

    ROW_GAP_DENSITY_CHOICES = [
        (ROW_GAP_DENSITY_STANDARD, "標準"),
        (ROW_GAP_DENSITY_COMPACT, "やや詰める"),
        (ROW_GAP_DENSITY_COMPACT2, "かなり詰める"),
        (ROW_GAP_DENSITY_MINIMUM, "最大限詰める"),
    ]

    SCORE_ANCHOR_CLEARANCE_CHOICES = [
        (SCORE_ANCHOR_CLEARANCE_LOOSE, "広め"),
        (SCORE_ANCHOR_CLEARANCE_STANDARD, "標準"),
        (SCORE_ANCHOR_CLEARANCE_TIGHT, "狭め"),
        (SCORE_ANCHOR_CLEARANCE_NONE, "密着"),
    ]

    MATCH_CODE_CLEARANCE_CHOICES = [
        (MATCH_CODE_CLEARANCE_STANDARD, "標準"),
        (MATCH_CODE_CLEARANCE_TIGHT, "狭め"),
        (MATCH_CODE_CLEARANCE_TIGHTER, "かなり狭め"),
        (MATCH_CODE_CLEARANCE_MINIMUM, "最小"),
    ]

    MATCH_CODE_FONT_SIZE_CHOICES = [
        (MATCH_CODE_FONT_SIZE_STANDARD, "標準"),
        (MATCH_CODE_FONT_SIZE_SMALL, "やや小さく"),
        (MATCH_CODE_FONT_SIZE_SMALLER, "小さく"),
        (MATCH_CODE_FONT_SIZE_MINIMUM, "最小"),
    ]

    LEAGUE_SCORE_COLOR_CHOICES = [
        (LEAGUE_SCORE_COLOR_COLORED, "あり"),
        (LEAGUE_SCORE_COLOR_NONE, "なし"),
    ]

    REFLECTED_ENTRY_CODE_CHOICES = [
        (REFLECTED_ENTRY_CODE_ENTRY_CODE, "参加者entry_code"),
        (REFLECTED_ENTRY_CODE_SLOT_LABEL, "後続枠slot_label"),
    ]

    CHAMPION_TEXT_CHOICES = [
        (CHAMPION_TEXT_AUTO, "自動"),
        (CHAMPION_TEXT_SHORT_ORG_2LINE, "短い名前/所属2段"),
        (CHAMPION_TEXT_ONE_LINE, "短い名前（所属）1行"),
        (CHAMPION_TEXT_NAME_ORG_2LINE, "フル名前/所属2段"),
        (CHAMPION_TEXT_PLAYER_ROWS, "選手ごと2段（名前｜所属）"),
    ]

    name = models.CharField(
        max_length=100
    )

    code = models.CharField(
        max_length=20,
        unique=True
    )

    start_date = models.DateField(
        null=True,
        blank=True
    )

    is_public = models.BooleanField(
        default=True
    )

    public_qr_comment = models.TextField(
        blank=True, default="", max_length=500, verbose_name="QR印刷用コメント",
    )

    feedback_form_url = models.URLField(
        blank=True, default="", max_length=500, verbose_name="ご意見・ご感想フォームのURL",
    )

    public_qr_show_url = models.BooleanField(
        default=True, verbose_name="QR印刷にURLを表示",
    )

    public_token = models.CharField(
        max_length=32,
        unique=True,
        blank=True,
        db_index=True,
    )

    created_at = models.DateTimeField(
        auto_now_add=True
    )

    score_sheet_print_match_code = models.BooleanField(
        default=True,
        verbose_name="試合名があるときにマッチコードも印字する",
        help_text="トーナメントスコアシートの欄外に、試合名とマッチコードを併記します。",
    )

    score_sheet_print_match_key = models.BooleanField(
        default=True,
        verbose_name="スコアシートにQRと検索キーを印字する",
        help_text="外すと、スコアシート右上のQRコードと検索キーを印字しません。",
    )

    score_sheet_template = models.ForeignKey(
        ScoreSheetTemplate,
        null=True,
        blank=True,
        on_delete=models.SET_NULL
    )

    LEAGUE_ENTRY_DISPLAY_CHOICES = ENTRY_DISPLAY_CHOICES + [
        (ENTRY_DISPLAY_PLAYER_ROWS, "選手ごと2段（名前｜所属）"),
    ]

    default_league_entry_display_mode = models.CharField(
        max_length=30,
        choices=LEAGUE_ENTRY_DISPLAY_CHOICES,
        default=ENTRY_DISPLAY_SHORT_ORG_2LINE
    )

    TOURNAMENT_ENTRY_DISPLAY_CHOICES = LEAGUE_ENTRY_DISPLAY_CHOICES

    default_tournament_entry_display_mode = models.CharField(
        max_length=30,
        choices=TOURNAMENT_ENTRY_DISPLAY_CHOICES,
        default=ENTRY_DISPLAY_SHORT_ORG_2LINE
    )

    default_tournament_reflected_entry_code_mode = models.CharField(
        max_length=20,
        choices=REFLECTED_ENTRY_CODE_CHOICES,
        default=REFLECTED_ENTRY_CODE_ENTRY_CODE
    )

    default_tournament_layout_type = models.CharField(
        max_length=20,
        choices=TOURNAMENT_LAYOUT_CHOICES,
        default=TOURNAMENT_LAYOUT_SINGLE
    )

    default_champion_display_mode = models.CharField(
        max_length=30,
        choices=CHAMPION_DISPLAY_CHOICES,
        default=CHAMPION_DISPLAY_AUTO
    )

    default_single_champion_display_mode = models.CharField(
        max_length=30,
        choices=CHAMPION_DISPLAY_CHOICES,
        default=CHAMPION_DISPLAY_AUTO
    )

    default_split_champion_display_mode = models.CharField(
        max_length=30,
        choices=CHAMPION_DISPLAY_CHOICES,
        default=CHAMPION_DISPLAY_AUTO
    )

    default_tournament_score_display_mode = models.CharField(
        max_length=20,
        choices=SCORE_DISPLAY_CHOICES,
        default=SCORE_DISPLAY_LOSER
    )

    default_tournament_row_gap_density = models.CharField(
        max_length=20,
        choices=ROW_GAP_DENSITY_CHOICES,
        default=ROW_GAP_DENSITY_STANDARD,
    )

    default_tournament_score_anchor_clearance = models.CharField(
        max_length=20,
        choices=SCORE_ANCHOR_CLEARANCE_CHOICES,
        default=SCORE_ANCHOR_CLEARANCE_STANDARD,
    )

    default_tournament_match_code_clearance = models.CharField(
        max_length=20,
        choices=MATCH_CODE_CLEARANCE_CHOICES,
        default=MATCH_CODE_CLEARANCE_STANDARD,
    )

    default_tournament_match_code_font_size = models.CharField(
        max_length=20,
        choices=MATCH_CODE_FONT_SIZE_CHOICES,
        default=MATCH_CODE_FONT_SIZE_STANDARD,
    )

    default_tournament_score_color = models.CharField(
        max_length=7,
        default="#D32F2F",
        validators=[
            RegexValidator(
                regex=r"^#[0-9A-Fa-f]{6}$",
                message="色は #RRGGBB 形式で指定してください。",
            )
        ],
    )

    default_league_score_color_mode = models.CharField(
        max_length=20,
        choices=LEAGUE_SCORE_COLOR_CHOICES,
        default=LEAGUE_SCORE_COLOR_NONE
    )

    default_champion_text_layout = models.CharField(
        max_length=30,
        choices=CHAMPION_TEXT_CHOICES,
        default=CHAMPION_TEXT_AUTO
    )

    default_single_champion_text_layout = models.CharField(
        max_length=30,
        choices=CHAMPION_TEXT_CHOICES,
        default=CHAMPION_TEXT_AUTO
    )

    default_split_champion_text_layout = models.CharField(
        max_length=30,
        choices=CHAMPION_TEXT_CHOICES,
        default=CHAMPION_TEXT_AUTO
    )

    def save(self, *args, **kwargs):

        self.code = self.code.upper()
        if not self.public_token:
            self.public_token = self.generate_public_token()

        super().save(*args, **kwargs)

    @classmethod
    def generate_public_token(cls):
        while True:
            token = secrets.token_urlsafe(16)
            if not cls.objects.filter(public_token=token).exists():
                return token

    def __str__(self):

        return self.name


# =========================================================
# 本部作業者
# =========================================================
def generate_hq_entry_token():
    return secrets.token_urlsafe(24)


def generate_hq_passcode():
    return f"{secrets.randbelow(100_000_000):08d}"


class HqWorker(models.Model):
    """大会ごとの本部作業者。アカウントとは別の入口を持つ。"""
    tournament = models.ForeignKey(Tournament, on_delete=models.CASCADE)
    name = models.CharField("名前", max_length=50)
    entry_token = models.CharField(max_length=64, unique=True, default=generate_hq_entry_token)
    passcode = models.CharField(max_length=8, default=generate_hq_passcode,
                               validators=[RegexValidator(r"^[0-9]{8}$", "数字8桁を指定してください。")])
    menus = models.JSONField(default=list, blank=True)
    is_active = models.BooleanField(default=True)
    session_version = models.PositiveIntegerField(default=1)
    failed_attempts = models.PositiveIntegerField(default=0)
    locked_until = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["tournament", "name"],
                       name="unique_hq_worker_name", violation_error_message="この大会には同じ名前の本部作業者が登録されています。")]
        ordering = ["id"]

    def __str__(self):
        return self.name


# =========================================================
# カテゴリ
# 例:
# 男子A
# 女子B
# =========================================================
class TournamentColor(models.Model):
    tournament = models.ForeignKey(Tournament, on_delete=models.CASCADE, related_name="colors")
    color = models.CharField("色", max_length=7, validators=[
        RegexValidator(r"\A#[0-9a-fA-F]{6}\Z", "#rrggbb 形式で色を指定してください。")])
    display_order = models.IntegerField(default=0)

    class Meta:
        ordering = ["display_order", "id"]

    def __str__(self):
        return self.color


class Category(models.Model):
    print_paper = models.CharField(max_length=2, choices=[("A4", "A4"), ("A3", "A3")], default="A4")
    print_orientation = models.CharField(max_length=9, choices=[("portrait", "縦"), ("landscape", "横")], default="portrait")

    color = models.ForeignKey(TournamentColor, verbose_name="色", null=True, blank=True,
                              on_delete=models.SET_NULL)


    SCORING_MODE_INDIVIDUAL = "individual"
    SCORING_MODE_STAR = "star"

    SCORING_MODE_CHOICES = [
        (SCORING_MODE_INDIVIDUAL, "個人戦"),
        (SCORING_MODE_STAR, "団体戦(星取)"),
    ]

    tournament = models.ForeignKey(
        Tournament,
        on_delete=models.CASCADE
    )

    name = models.CharField(
        max_length=50
    )

    public_token = models.CharField(
        max_length=32,
        unique=True,
        blank=True,
        db_index=True,
    )
    
    display_order = models.IntegerField(default=0)

    scoring_mode = models.CharField(
        max_length=20,
        choices=SCORING_MODE_CHOICES,
        default=SCORING_MODE_INDIVIDUAL,
    )

    STAR_ENTRY_SUMMARY = "summary"
    STAR_ENTRY_DETAILED = "detailed"

    STAR_ENTRY_MODE_CHOICES = [
        (STAR_ENTRY_SUMMARY, "簡易入力(集計のみ)"),
        (STAR_ENTRY_DETAILED, "詳細入力(各戦タップ)"),
    ]

    star_entry_mode = models.CharField(
        max_length=20,
        choices=STAR_ENTRY_MODE_CHOICES,
        default=STAR_ENTRY_SUMMARY,
    )

    class Meta:
        unique_together = (
            "tournament",
            "name",
        )

    def __str__(self):

        return f"{self.tournament.name} - {self.name}"

    def clean(self):
        super().clean()
        if self.color_id and not TournamentColor.objects.filter(
            pk=self.color_id, tournament_id=self.tournament_id,
        ).exists():
            raise ValidationError({"color": "この大会の色を選んでください。"})

    def save(self, *args, **kwargs):
        if not self.public_token:
            self.public_token = self.generate_public_token()

        super().save(*args, **kwargs)

    @classmethod
    def generate_public_token(cls):
        while True:
            token = f"c_{secrets.token_urlsafe(12)}"
            if not cls.objects.filter(public_token=token).exists():
                return token


# =========================================================
# ステージ
# 例:
# 予選リーグ
# 決勝トーナメント
# 順位リーグ
# =========================================================
class Stage(models.Model):
    print_columns = models.PositiveSmallIntegerField(default=3, validators=[MinValueValidator(1), MaxValueValidator(6)])
    print_continue = models.BooleanField(default=False)


    draw_confirmed_at = models.DateTimeField(null=True, blank=True)

    TYPE_LEAGUE = "league"
    TYPE_TOURNAMENT = "tournament"

    STAGE_TYPE_CHOICES = [
        (TYPE_LEAGUE, "リーグ"),
        (TYPE_TOURNAMENT, "トーナメント"),
    ]

    category = models.ForeignKey(
        Category,
        on_delete=models.CASCADE
    )

    code = models.CharField(
        max_length=50,
        blank=True,
    )

    name = models.CharField(
        max_length=100
    )

    stage_type = models.CharField(
        max_length=20,
        choices=STAGE_TYPE_CHOICES,
    )

    display_order = models.IntegerField(
        default=0
    )

    leg_number_start = models.PositiveIntegerField(
        default=1, validators=[MinValueValidator(1)], verbose_name="足の番号の振り始め",
    )
    show_leg_numbers = models.BooleanField(default=True, verbose_name="足の番号を出す")

    advancement_source_stage = models.ForeignKey(
        "self",
        null=True,
        blank=True,
        related_name="advancement_target_stages",
        on_delete=models.CASCADE,
    )

    class Meta:
        unique_together = (
            ("category", "name"),
            ("category", "code"),
        )

        ordering = [
            "display_order",
            "name",
        ]

    def unique_error_message(self, model_class, unique_check):
        if model_class is Stage and set(unique_check) == {"category", "name"}:
            return ValidationError(
                "同じカテゴリ内に、同じ名前のStageが既に存在します。",
                code="unique_together",
            )

        if model_class is Stage and set(unique_check) == {"category", "code"}:
            return ValidationError(
                "同じカテゴリ内に、同じコードのStageが既に存在します。",
                code="unique_together",
            )

        return super().unique_error_message(model_class, unique_check)

    def save(self, *args, **kwargs):
        if not self.code and self.category_id:
            number = 1

            while Stage.objects.filter(
                category_id=self.category_id,
                code=f"STG{number}",
            ).exclude(pk=self.pk).exists():
                number += 1

            self.code = f"STG{number}"

        with transaction.atomic():
            previous = None
            update_fields = kwargs.get("update_fields")
            if self.pk and (update_fields is None or "leg_number_start" in update_fields):
                previous = Stage.objects.select_for_update().filter(pk=self.pk).values_list(
                    "leg_number_start", flat=True,
                ).first()
            super().save(*args, **kwargs)
            if previous is not None and previous != self.leg_number_start:
                TournamentEntry.objects.filter(bracket__stage_id=self.pk).update(
                    leg_number=models.F("leg_number") + self.leg_number_start - previous,
                )

    def __str__(self):
        return (
            f"{self.category.name} "
            f"{self.name}"
        )


# =========================================================
# 参加者
# =========================================================
class Participant(models.Model):

    category = models.ForeignKey(
        Category,
        on_delete=models.CASCADE
    )

    entry_code = models.CharField(
        max_length=20
    )

    organization = models.CharField(
        max_length=100,
        blank=True
    )

    player1_name = models.CharField(
        max_length=100
    )

    player2_name = models.CharField(
        max_length=100,
        blank=True,
        default="",
    )

    original_player1_name = models.CharField(
        max_length=100,
        blank=True,
        default="",
    )

    original_player1_short_name = models.CharField(
        max_length=100,
        blank=True,
        default="",
    )

    original_player2_name = models.CharField(
        max_length=100,
        blank=True,
        default="",
    )

    original_player2_short_name = models.CharField(
        max_length=100,
        blank=True,
        default="",
    )

    current_player1_name = models.CharField(
        max_length=100,
        null=True,
        blank=True,
        default=None,
    )

    current_player1_short_name = models.CharField(
        max_length=100,
        null=True,
        blank=True,
        default=None,
    )

    current_player2_name = models.CharField(
        max_length=100,
        null=True,
        blank=True,
        default=None,
    )

    current_player2_short_name = models.CharField(
        max_length=100,
        null=True,
        blank=True,
        default=None,
    )

    has_day_player_change = models.BooleanField(
        default=False,
    )

    display_order = models.IntegerField(
        default=0
    )

    def save(self, *args, **kwargs):
        update_fields = kwargs.get("update_fields")
        update_fields_set = (
            set(update_fields)
            if update_fields is not None
            else None
        )

        sync_player1 = (
            not self.original_player1_name
            or (
                not self.has_day_player_change
                and (
                    update_fields_set is None
                    or "player1_name" in update_fields_set
                )
            )
        )
        sync_player2 = (
            not self.original_player2_name
            or (
                not self.has_day_player_change
                and (
                    update_fields_set is None
                    or "player2_name" in update_fields_set
                )
            )
        )

        if sync_player1:
            self.original_player1_name = self.player1_name
            if update_fields_set is not None:
                update_fields_set.add("original_player1_name")

        if sync_player2:
            self.original_player2_name = self.player2_name
            if update_fields_set is not None:
                update_fields_set.add("original_player2_name")

        if update_fields_set is not None:
            kwargs["update_fields"] = update_fields_set

        super().save(*args, **kwargs)

    @staticmethod
    def _fallback_short_name(name):
        parts = (name or "").split()
        if parts:
            return parts[0]
        return name or ""

    @property
    def code(self):
        return self.entry_code

    @property
    def effective_player1_name(self):
        if (
            self.has_day_player_change
            and self.current_player1_name is not None
        ):
            return self.current_player1_name

        return self.original_player1_name or self.player1_name

    @property
    def effective_player2_name(self):
        if (
            self.has_day_player_change
            and self.current_player2_name is not None
        ):
            return self.current_player2_name

        return self.original_player2_name or self.player2_name

    @property
    def player1_is_day_changed(self):
        return bool(
            self.has_day_player_change
            and self.current_player1_name is not None
        )

    @property
    def player2_is_day_changed(self):
        return bool(
            self.has_day_player_change
            and self.current_player2_name is not None
        )

    @property
    def effective_player1_short_name(self):
        if (
            self.has_day_player_change
            and self.current_player1_short_name is not None
        ):
            return (
                self.current_player1_short_name
                or self.effective_player1_name
            )

        if (
            self.has_day_player_change
            and self.current_player1_name is not None
        ):
            return self._fallback_short_name(self.effective_player1_name)

        return (
            self.original_player1_short_name
            or self._fallback_short_name(self.effective_player1_name)
        )

    @property
    def effective_player2_short_name(self):
        if (
            self.has_day_player_change
            and self.current_player2_short_name is not None
        ):
            return (
                self.current_player2_short_name
                or self.effective_player2_name
            )

        if (
            self.has_day_player_change
            and self.current_player2_name is not None
        ):
            return self._fallback_short_name(self.effective_player2_name)

        return (
            self.original_player2_short_name
            or self._fallback_short_name(self.effective_player2_name)
        )

    def effective_organization_values(self, player_no):
        matched = [
            value
            for value in self.organization_values.all()
            if value.player_no == player_no
            and value.field.is_active
        ]

        matched.sort(
            key=lambda value: (
                value.field.display_order,
                value.field.code,
            )
        )

        return [
            (
                value.current_value
                if self.has_day_player_change and value.current_value is not None
                else value.original_value
            )
            for value in matched
        ]

    @property
    def effective_player1_organizations(self):
        return self.effective_organization_values(1)

    @property
    def effective_player2_organizations(self):
        return self.effective_organization_values(2)

    @property
    def effective_player1_organization(self):
        values = self.effective_player1_organizations
        if values:
            return values[0]

        return self.organization

    @property
    def effective_player2_organization(self):
        values = self.effective_player2_organizations
        if values:
            return values[0]

        return ""

    @property
    def player1_organization_is_day_changed(self):
        if not self.has_day_player_change:
            return False

        return any(
            value.current_value is not None
            for value in self.organization_values.all()
            if value.player_no == ParticipantOrganizationValue.PLAYER_1
        )

    @property
    def player2_organization_is_day_changed(self):
        if not self.has_day_player_change:
            return False

        return any(
            value.current_value is not None
            for value in self.organization_values.all()
            if value.player_no == ParticipantOrganizationValue.PLAYER_2
        )

    def player_organization_display(self, player_no, *, tournament=None):
        """表示用所属。正式名のAPIは変更せず、当日変更後の所属2を選択する。"""
        tournament = (tournament or getattr(self, "_organization_display_tournament", None)
                      or self.category.tournament)
        formal = getattr(self, f"effective_player{player_no}_organization")
        changed = getattr(self, f"player{player_no}_organization_is_day_changed")
        mode = getattr(self, "_organization_display_mode_override", tournament.organization_display_mode)
        if mode != Tournament.ORGANIZATION_ABBREVIATION:
            return {"text": formal, "changed": changed, "abbreviation_missing": False}
        for value in self.organization_values.all():
            if value.player_no == player_no and value.field.code == "org2":
                day_changed = self.has_day_player_change and value.current_value is not None
                text = value.current_value if day_changed else value.original_value
                if text and text.strip():
                    return {"text": text, "changed": bool(day_changed),
                            "abbreviation_missing": False}
                break
        return {"text": formal, "changed": changed, "abbreviation_missing": True}

    @property
    def presentation_organization(self):
        return "".join(part["text"] for part in self.organization_display_parts)

    @property
    def organization_display_parts(self):
        """選手1・選手2の所属を、当日変更フラグ付きの部分リストで返す。"""

        def part(value):
            return {key: item for key, item in value.items()
                    if key != "abbreviation_missing" or item}

        first = self.player_organization_display(1)
        second = self.player_organization_display(2)
        org1, org2 = first["text"], second["text"]
        if org1 and org2 and org1 != org2:
            return [part(first), {"text": "・", "changed": False}, part(second)]
        if org1:
            return [part({**first, "changed": first["changed"] or second["changed"],
                     "abbreviation_missing": first["abbreviation_missing"] or (
                         bool(self.effective_player2_name) and second["abbreviation_missing"])})]
        return [part(second)] if org2 else []

    @property
    def effective_organization(self):
        org1 = self.effective_player1_organization
        org2 = self.effective_player2_organization

        if org1 and org2 and org1 != org2:
            return f"{org1}・{org2}"

        return org1 or org2

    @property
    def display_name(self):
        player1 = self.effective_player1_name
        player2 = self.effective_player2_name
        if player2:
            return f"{player1}・{player2}"
        return player1

    @property
    def short_name(self):
        player1 = self.effective_player1_short_name
        player2 = self.effective_player2_short_name

        if player1 and player2:
            return f"{player1}・{player2}"

        return player1 or player2

    class Meta:
        unique_together = (
            "category",
            "entry_code",
        )

        ordering = [
            "display_order",
            "entry_code",
        ]

    def __str__(self):
        return (
            f"{self.category.name} "
            f"{self.entry_code} "
            f"{self.display_name}"
        )


class TournamentOrganizationField(models.Model):

    tournament = models.ForeignKey(
        Tournament,
        related_name="organization_fields",
        on_delete=models.CASCADE,
    )

    code = models.CharField(
        max_length=20,
    )

    label = models.CharField(
        max_length=100,
    )

    display_order = models.PositiveSmallIntegerField(
        default=1,
    )

    is_active = models.BooleanField(
        default=True,
    )

    class Meta:
        unique_together = (
            "tournament",
            "code",
        )

        ordering = [
            "display_order",
            "code",
        ]

    def __str__(self):
        return f"{self.tournament.name} {self.code} {self.label}"


class ParticipantOrganizationValue(models.Model):

    PLAYER_1 = 1
    PLAYER_2 = 2

    PLAYER_CHOICES = [
        (PLAYER_1, "Player1"),
        (PLAYER_2, "Player2"),
    ]

    participant = models.ForeignKey(
        Participant,
        related_name="organization_values",
        on_delete=models.CASCADE,
    )

    player_no = models.PositiveSmallIntegerField(
        choices=PLAYER_CHOICES,
    )

    field = models.ForeignKey(
        TournamentOrganizationField,
        related_name="participant_values",
        on_delete=models.CASCADE,
    )

    original_value = models.CharField(
        max_length=255,
    )

    current_value = models.CharField(
        max_length=255,
        null=True,
        blank=True,
        default=None,
    )

    class Meta:
        unique_together = (
            "participant",
            "player_no",
            "field",
        )

        ordering = [
            "participant_id",
            "player_no",
            "field__display_order",
            "field__code",
        ]

    def __str__(self):
        return (
            f"{self.participant} "
            f"P{self.player_no} "
            f"{self.field.code}={self.original_value}"
        )


# =========================================================
# リーグ
# 例:
# Aリーグ
# Bリーグ
# =========================================================
class Group(models.Model):

    hq_comment = models.TextField(blank=True, default="")

    planned_slot_count = models.PositiveIntegerField(null=True, blank=True)

    category = models.ForeignKey(
        Category,
        on_delete=models.CASCADE
    )

    stage = models.ForeignKey(
        Stage,
        null=True,
        blank=True,
        on_delete=models.CASCADE
    )

    name = models.CharField(
        max_length=50
    )
    
    display_order = models.IntegerField(default=0)

    class Meta:
        unique_together = (
            "category",
            "stage",
            "name",
        )

    def __str__(self):

        return (
            f"{self.category.name} "
            f"{self.name}"
        )


# =========================================================
# リーグ枠
# DBテーブル名 core_pair は維持しつつ、Python上のモデル名を
# 実態に合わせて LeagueEntry に寄せる。
# =========================================================
class LeagueEntry(models.Model):

    added_on_day = models.BooleanField(default=False)
    added_on_day_participant = models.ForeignKey(
        Participant, null=True, blank=True, on_delete=models.SET_NULL, related_name="+",
    )

    category = models.ForeignKey(
        Category,
        on_delete=models.CASCADE
    )

    group = models.ForeignKey(
        Group,
        on_delete=models.CASCADE
    )

    participant = models.ForeignKey(
        Participant,
        null=True,
        blank=True,
        on_delete=models.SET_NULL
    )

    pair_code = models.CharField(
        max_length=20
    )

    display_order = models.IntegerField(
        default=0
    )

    retired = models.BooleanField(default=False)
    
    retired_reason = models.CharField(
        max_length=200,
        blank=True
    )
    

    class Meta:

        unique_together = (
            "group",
            "pair_code"
        )

        ordering = [
            "display_order",
            "pair_code",
        ]

        verbose_name = "リーグ枠"
        verbose_name_plural = "リーグ枠"
        db_table = "core_pair"

    def save(self, *args, **kwargs):

        self.pair_code = (
            self.pair_code.upper()
        )

        if self.group_id and self.group.stage_id:
            duplicate_exists = LeagueEntry.objects.filter(
                group__stage_id=self.group.stage_id,
                pair_code=self.pair_code,
            ).exclude(pk=self.pk).exists()

            if duplicate_exists:
                raise ValidationError(
                    {
                        "pair_code": (
                            "同じStage内でslot_codeを重複させることはできません。"
                        )
                    }
                )

        super().save(*args, **kwargs)

    @property
    def code(self):
        return self.pair_code

    @property
    def slot_label(self):
        if self.pair_code:
            return self.pair_code
        return str(self.display_order)

    @property
    def display_name(self):

        if self.participant:
            return self.participant.display_name

        source = getattr(
            self,
            "advancement_source",
            None
        )

        if source:
            return source.label

        return "未定"
    
    @property
    def display_player1_name(self):
        if self.participant:
            return self.participant.effective_player1_name

        source = getattr(
            self,
            "advancement_source",
            None
        )

        if source:
            return source.label

        return "未定"

    @property
    def display_player2_name(self):
        if self.participant:
            return self.participant.effective_player2_name

        source = getattr(
            self,
            "advancement_source",
            None
        )

        if source:
            return ""

        return ""

    @property
    def display_player1_is_day_changed(self):
        if self.participant:
            return self.participant.player1_is_day_changed

        return False

    @property
    def display_player2_is_day_changed(self):
        if self.participant:
            return self.participant.player2_is_day_changed

        return False

    @property
    def display_player1_short_name(self):
        if self.participant:
            return self.participant.effective_player1_short_name

        source = getattr(
            self,
            "advancement_source",
            None
        )

        if source:
            return source.label

        return "未定"

    @property
    def display_player2_short_name(self):
        if self.participant:
            return self.participant.effective_player2_short_name

        source = getattr(
            self,
            "advancement_source",
            None
        )

        if source:
            return ""

        return ""

    @property
    def short_name(self):

        if self.participant:
            return self.participant.short_name
        else:
            source = getattr(
                self,
                "advancement_source",
                None
            )

            if source:
                return source.label

            return "未定"

    @property
    def formal_organization(self):
        if self.participant:
            return self.participant.effective_organization
        source_pair = getattr(self, "source_pair", None)
        return source_pair.formal_organization if source_pair else ""

    @property
    def display_organization(self):

        if self.participant:
            return self.participant.presentation_organization

        return ""

    @property
    def display_organization_parts(self):
        if self.participant:
            return self.participant.organization_display_parts

        text = self.display_organization
        if text:
            return [{"text": text, "changed": False}]

        return []

    def __str__(self):
        return (
            f"{self.code} "
            f"{self.display_name}"
        )



# --------------------------------------
# ゲーム形式
# --------------------------------------
MATCH_GAMES_CHOICES = [
    (5, "5ゲームマッチ"),
    (7, "7ゲームマッチ"),
    (9, "9ゲームマッチ"),
]


# =========================================================
# ラウンドロビン試合
# =========================================================
class RoundRobinMatch(models.Model):

    RESULT_NORMAL = "normal"
    RESULT_RETIREMENT = "retirement"

    RESULT_TYPE_CHOICES = [
        (RESULT_NORMAL, "通常"),
        (RESULT_RETIREMENT, "リタイアによる不戦"),
    ]

    group = models.ForeignKey(
        Group,
        on_delete=models.CASCADE
    )

    pair1 = models.ForeignKey(
        LeagueEntry,
        related_name="rr_pair1",
        on_delete=models.CASCADE
    )

    pair2 = models.ForeignKey(
        LeagueEntry,
        related_name="rr_pair2",
        on_delete=models.CASCADE
    )

    meeting_number = models.PositiveSmallIntegerField(
        default=1,
        validators=[MinValueValidator(1)],
    )

    counts_for_ranking = models.BooleanField(
        default=True,
    )

    note = models.CharField(
        max_length=200,
        blank=True,
    )

    result_type = models.CharField(
        max_length=20,
        choices=RESULT_TYPE_CHOICES,
        default=RESULT_NORMAL,
    )

    match_key = models.CharField(
        max_length=20,
        blank=True,
        db_index=True,
    )

    pair1_games = models.IntegerField(
        null=True,
        blank=True
    )

    pair2_games = models.IntegerField(
        null=True,
        blank=True
    )

    match_games = models.IntegerField(
        default = 7
    )

    completed = models.BooleanField(
        default=False
    )

    created_at = models.DateTimeField(
        auto_now_add=True
    )

    class Meta:

        unique_together = (
            "group",
            "pair1",
            "pair2",
            "meeting_number",
        )

    def winner(self):

        if (
            self.pair1_games is None or
            self.pair2_games is None
        ):
            return None

        if self.pair1_games > self.pair2_games:
            return self.pair1

        return self.pair2

    def loser(self):

        if (
            self.pair1_games is None or
            self.pair2_games is None
        ):
            return None

        if self.pair1_games < self.pair2_games:
            return self.pair1

        return self.pair2

    def score_display(self):

        if (
            self.pair1_games is None or
            self.pair2_games is None
        ):
            return "-"

        return (
            f"{self.pair1_games}"
            f"-"
            f"{self.pair2_games}"
        )

    def winning_games(self):
        return (self.match_games +1) // 2

    def match_key_kind(self):
        return MATCH_KEY_KIND_LEAGUE

    def assign_match_key(self):
        if self.match_key:
            return

        tournament = self.group.category.tournament
        existing = RoundRobinMatch.objects.filter(
            group__category__tournament=tournament,
        )
        next_sequence = next_match_key_sequence(
            existing,
            self.match_key_kind(),
        )
        self.match_key = build_match_key(
            self.match_key_kind(),
            next_sequence,
        )

    def save(self, *args, **kwargs):
        self.assign_match_key()
        super().save(*args, **kwargs)

    def __str__(self):

        return (
            f"{self.group} : "
            f"{self.pair1.pair_code}"
            f" vs "
            f"{self.pair2.pair_code} "
            f"({self.meeting_number}回目)"
        )


class RoundRobinMatchLeg(models.Model):

    WINNER_PAIR1 = "pair1"
    WINNER_PAIR2 = "pair2"

    WINNER_SIDE_CHOICES = [
        (WINNER_PAIR1, "pair1"),
        (WINNER_PAIR2, "pair2"),
    ]

    match = models.ForeignKey(
        RoundRobinMatch,
        related_name="legs",
        on_delete=models.CASCADE,
    )

    leg_number = models.PositiveSmallIntegerField()

    winner_side = models.CharField(
        max_length=10,
        choices=WINNER_SIDE_CHOICES,
    )

    class Meta:
        unique_together = (
            "match",
            "leg_number",
        )


# =========================================================
# リーグ順位
# =========================================================
class GroupRanking(models.Model):

    group = models.ForeignKey(
        Group,
        on_delete=models.CASCADE
    )

    pair = models.ForeignKey(
        LeagueEntry,
        on_delete=models.CASCADE
    )

    wins = models.IntegerField(
        default=0
    )

    losses = models.IntegerField(
        default=0
    )

    games_won = models.IntegerField(
        default=0
    )

    games_lost = models.IntegerField(
        default=0
    )

    game_diff = models.IntegerField(
        default=0
    )

    rank = models.IntegerField(
        null=True,
        blank=True
    )

    class Meta:

        unique_together = (
            "group",
            "pair"
        )

    def __str__(self):

        return (
            f"{self.group} "
            f"{self.pair.pair_code}"
        )


# =========================================================
# コート
# =========================================================
class Court(models.Model):

    tournament = models.ForeignKey(
        Tournament,
        on_delete=models.CASCADE
    )

    name = models.CharField(
        max_length=50
    )
    
    display_order = models.IntegerField(
        default=0
    )

    MAX_NAME_DISPLAY_ORDER = 2147483647

    @classmethod
    def display_order_from_name(cls, name):
        """数字だけのコート名(全角可)なら、その数値を表示順として返す。"""

        normalized = unicodedata.normalize("NFKC", name or "").strip()

        if not re.fullmatch(r"[0-9]+", normalized):
            return None

        value = int(normalized)

        if value > cls.MAX_NAME_DISPLAY_ORDER:
            return None

        return value

    def __str__(self):

        return (
            f"{self.tournament.name} "
            f"{self.name}"
        )


class ScheduleBlock(models.Model):
    """同じ大会内の進行表を、開催日や時間帯ごとに分ける単位。"""

    DEFAULT_NAME = "本日程"

    tournament = models.ForeignKey(
        Tournament,
        on_delete=models.CASCADE,
    )

    name = models.CharField(
        max_length=100,
    )

    display_order = models.IntegerField(
        default=0,
    )

    result_input_visible = models.BooleanField(
        default=True,
    )

    result_input_selectable = models.BooleanField(
        default=True,
    )

    result_input_default = models.BooleanField(
        default=False,
    )

    class Meta:
        unique_together = (
            "tournament",
            "name",
        )
        ordering = [
            "display_order",
            "id",
        ]

    @classmethod
    def get_default(cls, tournament):
        block, _ = cls.objects.get_or_create(
            tournament=tournament,
            name=cls.DEFAULT_NAME,
            defaults={
                "display_order": 0,
                "result_input_visible": True,
                "result_input_selectable": True,
                "result_input_default": True,
            },
        )
        return block

    def save(self, *args, **kwargs):
        super().save(*args, **kwargs)

        if self.result_input_default and self.tournament_id:
            ScheduleBlock.objects.filter(
                tournament_id=self.tournament_id,
                result_input_default=True,
            ).exclude(
                pk=self.pk,
            ).update(
                result_input_default=False,
            )

    def __str__(self):
        return f"{self.tournament.name} {self.name}"


class TournamentBracket(models.Model):

    hq_comment = models.TextField(blank=True, default="")

    LAYOUT_INHERIT = "inherit"
    LAYOUT_SPLIT = "split"
    LAYOUT_SINGLE = "single"
    SCORE_DISPLAY_LOSER = "loser"
    SCORE_DISPLAY_BOTH = "both"
    SCORE_DISPLAY_NONE = "none"
    ROW_GAP_DENSITY_STANDARD = "standard"
    ROW_GAP_DENSITY_COMPACT = "compact"
    ROW_GAP_DENSITY_COMPACT2 = "compact2"
    ROW_GAP_DENSITY_MINIMUM = "minimum"
    SCORE_ANCHOR_CLEARANCE_LOOSE = "loose"
    SCORE_ANCHOR_CLEARANCE_STANDARD = "standard"
    SCORE_ANCHOR_CLEARANCE_TIGHT = "tight"
    SCORE_ANCHOR_CLEARANCE_NONE = "none"
    MATCH_CODE_CLEARANCE_STANDARD = "standard"
    MATCH_CODE_CLEARANCE_TIGHT = "tight"
    MATCH_CODE_CLEARANCE_TIGHTER = "tighter"
    MATCH_CODE_CLEARANCE_MINIMUM = "minimum"
    MATCH_CODE_FONT_SIZE_STANDARD = "standard"
    MATCH_CODE_FONT_SIZE_SMALL = "small"
    MATCH_CODE_FONT_SIZE_SMALLER = "smaller"
    MATCH_CODE_FONT_SIZE_MINIMUM = "minimum"
    CHAMPION_DISPLAY_AUTO = "auto"
    CHAMPION_DISPLAY_HORIZONTAL_1LINE = "horizontal_1line"
    CHAMPION_DISPLAY_VERTICAL_1LINE = "vertical_1line"
    CHAMPION_DISPLAY_NONE = "none"
    CHAMPION_TEXT_AUTO = "auto"
    CHAMPION_TEXT_SHORT_ORG_2LINE = DISPLAY_SHORT_ORG_2LINE
    CHAMPION_TEXT_PLAYER_ROWS = DISPLAY_PLAYER_ROWS
    CHAMPION_TEXT_ONE_LINE = DISPLAY_ONE_LINE
    CHAMPION_TEXT_NAME_ORG_2LINE = DISPLAY_NAME_ORG_2LINE
    ENTRY_DISPLAY_SHORT_ORG_2LINE = DISPLAY_SHORT_ORG_2LINE
    ENTRY_DISPLAY_ONE_LINE = DISPLAY_ONE_LINE
    ENTRY_DISPLAY_NAME_ORG_2LINE = DISPLAY_NAME_ORG_2LINE

    LAYOUT_CHOICES = [
        (LAYOUT_INHERIT, "大会デフォルトを使う"),
        (LAYOUT_SPLIT, "左右表示"),
        (LAYOUT_SINGLE, "片側表示"),
    ]

    SCORE_DISPLAY_CHOICES = [
        (DISPLAY_INHERIT, "大会デフォルトを使う"),
        (SCORE_DISPLAY_LOSER, "負けのみ"),
        (SCORE_DISPLAY_BOTH, "勝ち負け両方"),
        (SCORE_DISPLAY_NONE, "表示しない"),
    ]

    ROW_GAP_DENSITY_CHOICES = [
        (DISPLAY_INHERIT, "大会デフォルトを使う"),
        (ROW_GAP_DENSITY_STANDARD, "標準"),
        (ROW_GAP_DENSITY_COMPACT, "やや詰める"),
        (ROW_GAP_DENSITY_COMPACT2, "かなり詰める"),
        (ROW_GAP_DENSITY_MINIMUM, "最大限詰める"),
    ]

    SCORE_ANCHOR_CLEARANCE_CHOICES = [
        (DISPLAY_INHERIT, "大会デフォルトを使う"),
        (SCORE_ANCHOR_CLEARANCE_LOOSE, "広め"),
        (SCORE_ANCHOR_CLEARANCE_STANDARD, "標準"),
        (SCORE_ANCHOR_CLEARANCE_TIGHT, "狭め"),
        (SCORE_ANCHOR_CLEARANCE_NONE, "密着"),
    ]

    MATCH_CODE_CLEARANCE_CHOICES = [
        (DISPLAY_INHERIT, "大会デフォルトを使う"),
        (MATCH_CODE_CLEARANCE_STANDARD, "標準"),
        (MATCH_CODE_CLEARANCE_TIGHT, "狭め"),
        (MATCH_CODE_CLEARANCE_TIGHTER, "かなり狭め"),
        (MATCH_CODE_CLEARANCE_MINIMUM, "最小"),
    ]

    MATCH_CODE_FONT_SIZE_CHOICES = [
        (DISPLAY_INHERIT, "大会デフォルトを使う"),
        (MATCH_CODE_FONT_SIZE_STANDARD, "標準"),
        (MATCH_CODE_FONT_SIZE_SMALL, "やや小さく"),
        (MATCH_CODE_FONT_SIZE_SMALLER, "小さく"),
        (MATCH_CODE_FONT_SIZE_MINIMUM, "最小"),
    ]

    CHAMPION_DISPLAY_CHOICES = [
        (DISPLAY_INHERIT, "大会デフォルトを使う"),
        (CHAMPION_DISPLAY_AUTO, "自動"),
        (CHAMPION_DISPLAY_HORIZONTAL_1LINE, "横書き"),
        (CHAMPION_DISPLAY_VERTICAL_1LINE, "縦書き"),
        (CHAMPION_DISPLAY_NONE, "表示しない"),
    ]

    CHAMPION_TEXT_CHOICES = [
        (DISPLAY_INHERIT, "大会デフォルトを使う"),
        (CHAMPION_TEXT_AUTO, "自動"),
        (CHAMPION_TEXT_SHORT_ORG_2LINE, "短い名前/所属2段"),
        (CHAMPION_TEXT_ONE_LINE, "短い名前（所属）1行"),
        (CHAMPION_TEXT_NAME_ORG_2LINE, "フル名前/所属2段"),
        (CHAMPION_TEXT_PLAYER_ROWS, "選手ごと2段（名前｜所属）"),
    ]

    ENTRY_DISPLAY_INHERIT = DISPLAY_INHERIT
    ENTRY_DISPLAY_PLAYER_ROWS = DISPLAY_PLAYER_ROWS
    ENTRY_DISPLAY_CHOICES = [
        (ENTRY_DISPLAY_INHERIT, "大会デフォルトを使う"),
        (ENTRY_DISPLAY_SHORT_ORG_2LINE, "短い名前/所属2段"),
        (ENTRY_DISPLAY_ONE_LINE, "短い名前（所属）1行"),
        (ENTRY_DISPLAY_NAME_ORG_2LINE, "フル名前/所属2段"),
        (ENTRY_DISPLAY_PLAYER_ROWS, "選手ごと2段（名前｜所属）"),
    ]

    category = models.ForeignKey(
        Category,
        on_delete=models.CASCADE
    )

    stage = models.ForeignKey(
        Stage,
        null=True,
        blank=True,
        on_delete=models.CASCADE
    )

    name = models.CharField(
        max_length=100
    )

    display_order = models.IntegerField(
        default=0
    )

    use_tournament_defaults = models.BooleanField(
        default=True
    )

    layout_type = models.CharField(
        max_length=20,
        choices=LAYOUT_CHOICES,
        default=LAYOUT_INHERIT
    )

    score_display_mode = models.CharField(
        max_length=20,
        choices=SCORE_DISPLAY_CHOICES,
        default=DISPLAY_INHERIT
    )

    row_gap_density = models.CharField(
        max_length=20,
        choices=ROW_GAP_DENSITY_CHOICES,
        default=DISPLAY_INHERIT,
    )

    score_anchor_clearance = models.CharField(
        max_length=20,
        choices=SCORE_ANCHOR_CLEARANCE_CHOICES,
        default=DISPLAY_INHERIT,
    )

    match_code_clearance = models.CharField(
        max_length=20,
        choices=MATCH_CODE_CLEARANCE_CHOICES,
        default=DISPLAY_INHERIT,
    )

    match_code_font_size = models.CharField(
        max_length=20,
        choices=MATCH_CODE_FONT_SIZE_CHOICES,
        default=DISPLAY_INHERIT,
    )

    champion_display_mode = models.CharField(
        max_length=30,
        choices=CHAMPION_DISPLAY_CHOICES,
        default=DISPLAY_INHERIT
    )

    champion_text_layout = models.CharField(
        max_length=30,
        choices=CHAMPION_TEXT_CHOICES,
        default=DISPLAY_INHERIT
    )

    entry_display_mode = models.CharField(
        max_length=30,
        choices=ENTRY_DISPLAY_CHOICES,
        default=ENTRY_DISPLAY_INHERIT
    )

    svg_split_count = models.PositiveIntegerField(
        default=1,
        validators=[
            MinValueValidator(1),
            validate_power_of_two,
        ],
    )

    class Meta:
        unique_together = (
            "category",
            "stage",
            "name",
        )

    def save(self, *args, **kwargs):
        if self.use_tournament_defaults:
            self.layout_type = self.LAYOUT_INHERIT
            self.score_display_mode = self.ENTRY_DISPLAY_INHERIT
            self.row_gap_density = self.ENTRY_DISPLAY_INHERIT
            self.score_anchor_clearance = self.ENTRY_DISPLAY_INHERIT
            self.match_code_clearance = self.ENTRY_DISPLAY_INHERIT
            self.match_code_font_size = self.ENTRY_DISPLAY_INHERIT
            self.entry_display_mode = self.ENTRY_DISPLAY_INHERIT
            self.champion_display_mode = self.ENTRY_DISPLAY_INHERIT
            self.champion_text_layout = self.ENTRY_DISPLAY_INHERIT

            update_fields = kwargs.get("update_fields")

            if update_fields is not None:
                kwargs["update_fields"] = set(update_fields) | {
                    "layout_type",
                    "score_display_mode",
                    "row_gap_density",
                    "score_anchor_clearance",
                    "match_code_clearance",
                    "match_code_font_size",
                    "entry_display_mode",
                    "champion_display_mode",
                    "champion_text_layout",
                }

        super().save(*args, **kwargs)

    @property
    def effective_layout_type(self):
        if self.use_tournament_defaults or self.layout_type == self.LAYOUT_INHERIT:
            return self.category.tournament.default_tournament_layout_type

        return self.layout_type

    @property
    def effective_score_display_mode(self):
        if (
            self.use_tournament_defaults
            or self.score_display_mode == self.ENTRY_DISPLAY_INHERIT
        ):
            return self.category.tournament.default_tournament_score_display_mode

        return self.score_display_mode

    @property
    def effective_row_gap_density(self):
        if (
            self.use_tournament_defaults
            or self.row_gap_density == self.ENTRY_DISPLAY_INHERIT
        ):
            return self.category.tournament.default_tournament_row_gap_density

        return self.row_gap_density

    @property
    def effective_score_anchor_clearance(self):
        if (
            self.use_tournament_defaults
            or self.score_anchor_clearance == self.ENTRY_DISPLAY_INHERIT
        ):
            return self.category.tournament.default_tournament_score_anchor_clearance

        return self.score_anchor_clearance

    @property
    def effective_match_code_clearance(self):
        if (
            self.use_tournament_defaults
            or self.match_code_clearance == self.ENTRY_DISPLAY_INHERIT
        ):
            return self.category.tournament.default_tournament_match_code_clearance

        return self.match_code_clearance

    @property
    def effective_match_code_font_size(self):
        if (
            self.use_tournament_defaults
            or self.match_code_font_size == self.ENTRY_DISPLAY_INHERIT
        ):
            return self.category.tournament.default_tournament_match_code_font_size

        return self.match_code_font_size

    @property
    def effective_entry_display_mode(self):
        if (
            self.use_tournament_defaults
            or self.entry_display_mode == self.ENTRY_DISPLAY_INHERIT
        ):
            return self.category.tournament.default_tournament_entry_display_mode

        return self.entry_display_mode

    @property
    def effective_champion_display_mode(self):
        return self.get_effective_champion_display_mode()

    def get_effective_champion_display_mode(self, layout_type=None):
        if (
            self.use_tournament_defaults
            or self.champion_display_mode == self.ENTRY_DISPLAY_INHERIT
        ):
            if layout_type is None:
                layout_type = self.effective_layout_type

            if layout_type == self.LAYOUT_SPLIT:
                return self.category.tournament.default_split_champion_display_mode

            return self.category.tournament.default_single_champion_display_mode

        return self.champion_display_mode

    @property
    def effective_champion_text_layout(self):
        return self.get_effective_champion_text_layout()

    def get_effective_champion_text_layout(self, layout_type=None):
        if (
            self.use_tournament_defaults
            or self.champion_text_layout == self.ENTRY_DISPLAY_INHERIT
        ):
            if layout_type is None:
                layout_type = self.effective_layout_type

            if layout_type == self.LAYOUT_SPLIT:
                return self.category.tournament.default_split_champion_text_layout

            return self.category.tournament.default_single_champion_text_layout

        return self.champion_text_layout

    @property
    def effective_layout_type_label(self):
        return dict(Tournament.TOURNAMENT_LAYOUT_CHOICES).get(
            self.effective_layout_type,
            self.effective_layout_type,
        )

    @property
    def effective_score_display_mode_label(self):
        return dict(Tournament.SCORE_DISPLAY_CHOICES).get(
            self.effective_score_display_mode,
            self.effective_score_display_mode,
        )

    @property
    def effective_row_gap_density_label(self):
        return dict(Tournament.ROW_GAP_DENSITY_CHOICES).get(
            self.effective_row_gap_density,
            self.effective_row_gap_density,
        )

    @property
    def effective_score_anchor_clearance_label(self):
        return dict(Tournament.SCORE_ANCHOR_CLEARANCE_CHOICES).get(
            self.effective_score_anchor_clearance,
            self.effective_score_anchor_clearance,
        )

    @property
    def effective_match_code_clearance_label(self):
        return dict(Tournament.MATCH_CODE_CLEARANCE_CHOICES).get(
            self.effective_match_code_clearance,
            self.effective_match_code_clearance,
        )

    @property
    def effective_match_code_font_size_label(self):
        return dict(Tournament.MATCH_CODE_FONT_SIZE_CHOICES).get(
            self.effective_match_code_font_size,
            self.effective_match_code_font_size,
        )

    @property
    def effective_entry_display_mode_label(self):
        return dict(Tournament.TOURNAMENT_ENTRY_DISPLAY_CHOICES).get(
            self.effective_entry_display_mode,
            self.effective_entry_display_mode,
        )

    @property
    def effective_champion_display_mode_label(self):
        return dict(Tournament.CHAMPION_DISPLAY_CHOICES).get(
            self.effective_champion_display_mode,
            self.effective_champion_display_mode,
        )

    @property
    def effective_champion_text_layout_label(self):
        return dict(Tournament.CHAMPION_TEXT_CHOICES).get(
            self.effective_champion_text_layout,
            self.effective_champion_text_layout,
        )

    def __str__(self):
        return (
            f"{self.category.name} "
            f"{self.name}"
        )



class TournamentEntry(models.Model):

    leg_number = models.PositiveIntegerField(default=1, validators=[MinValueValidator(1)])
    leg_branch = models.PositiveIntegerField(null=True, blank=True, validators=[MinValueValidator(2)])

    def __init__(self, *args, **kwargs):
        self._automatic_leg_number = not args and "leg_number" not in kwargs
        super().__init__(*args, **kwargs)

    def save(self, *args, **kwargs):
        # Direct creation (including admin) also gets an unused address. Explicit
        # numbers from day addition/copy/restore are retained. Full draw generation
        # subsequently assigns the Stage's definitive display-order sequence.
        if self._state.adding and self._automatic_leg_number and self.leg_number == 1:
            with transaction.atomic():
                bracket = self.bracket
                if bracket.stage_id:
                    stage = Stage.objects.select_for_update().get(pk=bracket.stage_id)
                    entries = TournamentEntry.objects.filter(bracket__stage_id=stage.pk)
                    start = stage.leg_number_start
                else:
                    TournamentBracket.objects.select_for_update().get(pk=bracket.pk)
                    entries = TournamentEntry.objects.filter(bracket_id=bracket.pk)
                    start = 1
                last = entries.aggregate(value=models.Max("leg_number"))["value"]
                self.leg_number = max(start, last + 1 if last is not None else start)
                return super().save(*args, **kwargs)
        return super().save(*args, **kwargs)

    @property
    def leg_number_label(self):
        return (f"{self.leg_number}の{self.leg_branch}"
                if self.leg_branch is not None else str(self.leg_number))

    added_on_day = models.BooleanField(default=False)
    added_on_day_participant = models.ForeignKey(
        Participant, null=True, blank=True, on_delete=models.SET_NULL, related_name="+",
    )

    start_round = models.PositiveIntegerField(
        null=True,
        blank=True,
        validators=[MinValueValidator(1)],
        verbose_name="開始回戦",
    )

    bracket = models.ForeignKey(
        TournamentBracket,
        on_delete=models.CASCADE
    )

    participant = models.ForeignKey(
        Participant,
        null=True,
        blank=True,
        on_delete=models.SET_NULL
    )
    
    pair_code = models.CharField(
        max_length=20
    )

    display_order = models.IntegerField(
        default=0
    )

    source_pair = models.ForeignKey(
        LeagueEntry,
        null=True,
        blank=True,
        on_delete=models.SET_NULL
    )

    class Meta:
        unique_together = (
            ("bracket", "pair_code"),
            ("bracket", "display_order"),
        )
    
    @property
    def display_player1_name(self):
        if self.participant:
            return self.participant.effective_player1_name

        if self.source_pair:
            return self.source_pair.display_player1_name

        source = getattr(
            self,
            "advancement_source",
            None
        )

        if source:
            return source.label

        return "未定"
    
    @property
    def display_player2_name(self):
        if self.participant:
            return self.participant.effective_player2_name

        if self.source_pair:
            return self.source_pair.display_player2_name

        source = getattr(
            self,
            "advancement_source",
            None
        )

        if source:
            return ""

        return ""
    
    @property
    def display_player1_is_day_changed(self):
        if self.participant:
            return self.participant.player1_is_day_changed

        if self.source_pair:
            return self.source_pair.display_player1_is_day_changed

        return False

    @property
    def display_player2_is_day_changed(self):
        if self.participant:
            return self.participant.player2_is_day_changed

        if self.source_pair:
            return self.source_pair.display_player2_is_day_changed

        return False

    @property
    def display_player1_short_name(self):
        if self.participant:
            return self.participant.effective_player1_short_name

        if self.source_pair:
            return self.source_pair.display_player1_short_name

        source = getattr(
            self,
            "advancement_source",
            None
        )

        if source:
            return source.label

        return "未定"

    @property
    def display_player2_short_name(self):
        if self.participant:
            return self.participant.effective_player2_short_name

        if self.source_pair:
            return self.source_pair.display_player2_short_name

        source = getattr(
            self,
            "advancement_source",
            None
        )

        if source:
            return ""

        return ""

    @property
    def display_name(self):

        if self.participant:
            return self.participant.display_name

        if self.source_pair:
            return self.source_pair.display_name

        source = getattr(
            self,
            "advancement_source",
            None
        )

        if source:
            return source.label

        return "未定"
    
    @property
    def short_name(self):

        if self.participant:
            return self.participant.short_name

        if self.source_pair:
            return self.source_pair.short_name

        source = getattr(
            self,
            "advancement_source",
            None
        )

        if source:
            return source.label

        return "未定"
    
    @property
    def formal_organization(self):
        if self.participant:
            return self.participant.effective_organization
        source_pair = getattr(self, "source_pair", None)
        return source_pair.formal_organization if source_pair else ""

    @property
    def display_organization(self):
        if self.participant:
            return self.participant.presentation_organization

        if self.source_pair:
            return self.source_pair.display_organization

        return ""

    @property
    def display_organization_parts(self):
        if self.participant:
            return self.participant.organization_display_parts

        if self.source_pair:
            return self.source_pair.display_organization_parts

        text = self.display_organization
        if text:
            return [{"text": text, "changed": False}]

        return []
    
    @property
    def code(self):
        return self.pair_code

    @property
    def slot_label(self):
        if self.pair_code:
            return self.pair_code
        return str(self.display_order)

    def __str__(self):
        return (
            f"{self.pair_code} "
            f"{self.display_name}"
        )


class TournamentMatch(models.Model):

    @property
    def is_empty_seed_match(self):
        return (
            self.match_code.startswith("S")
            and self.pair1_id is None
            and self.pair2_id is None
        )

    NEXT_SLOT_CHOICES = [
        ("pair1", "上側 / pair1"),
        ("pair2", "下側 / pair2"),
    ]

    RESULT_NORMAL = "normal"
    RESULT_RETIREMENT = "retirement"

    RESULT_TYPE_CHOICES = [
        (RESULT_NORMAL, "通常"),
        (RESULT_RETIREMENT, "リタイアによる不戦"),
    ]
    
    bracket = models.ForeignKey(
        TournamentBracket,
        on_delete=models.CASCADE
    )

    round_number = models.IntegerField()

    match_number = models.IntegerField()

    match_code = models.CharField(
        max_length=50,
        blank=True
    )

    match_label = models.CharField(
        max_length=50,
        blank=True
    )
    
    pair1 = models.ForeignKey(
        TournamentEntry,
        null=True,
        blank=True,
        related_name="pair1_tournament_matches",
        on_delete=models.SET_NULL
    )

    pair2 = models.ForeignKey(
        TournamentEntry,
        null=True,
        blank=True,
        related_name="pair2_tournament_matches",
        on_delete=models.SET_NULL
    )

    pair1_games = models.IntegerField(
        null=True,
        blank=True
    )

    pair2_games = models.IntegerField(
        null=True,
        blank=True
    )

    match_games = models.IntegerField(
        default=7
    )

    result_type = models.CharField(
        max_length=20,
        choices=RESULT_TYPE_CHOICES,
        default=RESULT_NORMAL,
    )

    match_key = models.CharField(
        max_length=20,
        blank=True,
        db_index=True,
    )

    winner = models.ForeignKey(
        TournamentEntry,
        null=True,
        blank=True,
        related_name="won_tournament_matches",
        on_delete=models.SET_NULL
    )

    next_match = models.ForeignKey(
        "self",
        null=True,
        blank=True,
        on_delete=models.SET_NULL
    )

    next_slot = models.CharField(
        max_length=10,
        choices=NEXT_SLOT_CHOICES,
        blank=True
    )

    class Meta:
        unique_together = (
            ("bracket", "match_code"),
            ("bracket", "round_number", "match_number"),
        )

    def match_key_kind(self):
        return MATCH_KEY_KIND_TOURNAMENT

    def assign_match_key(self):
        if self.match_key:
            return

        tournament = self.bracket.category.tournament
        existing = TournamentMatch.objects.filter(
            bracket__category__tournament=tournament,
        )
        next_sequence = next_match_key_sequence(
            existing,
            self.match_key_kind(),
        )
        self.match_key = build_match_key(
            self.match_key_kind(),
            next_sequence,
        )

    def save(self, *args, **kwargs):
        self.assign_match_key()
        super().save(*args, **kwargs)

    def __str__(self):

        pair1_code = (
            self.pair1.code
            if self.pair1
            else "未定"
        )

        pair2_code = (
            self.pair2.code
            if self.pair2
            else "未定"
        )

        return (
            f"{self.bracket.name} "
            f"{self.round_number}回戦 "
            f"第{self.match_number}試合 "
            f"{pair1_code} vs {pair2_code}"
        )

    @property
    def is_retirement_result(self):
        return self.result_type == self.RESULT_RETIREMENT

    @property
    def is_double_retirement_result(self):
        return bool(
            self.is_retirement_result
            and self.pair1_id
            and self.pair2_id
            and not self.winner_id
            and self.pair1_games == 0
            and self.pair2_games == 0
        )

    @property
    def retired_entry(self):
        if (
            not self.is_retirement_result
            or not self.winner
            or not self.pair1
            or not self.pair2
        ):
            return None

        if self.winner_id == self.pair1_id:
            return self.pair2

        if self.winner_id == self.pair2_id:
            return self.pair1

        return None


class TournamentMatchLeg(models.Model):

    WINNER_PAIR1 = "pair1"
    WINNER_PAIR2 = "pair2"

    WINNER_SIDE_CHOICES = [
        (WINNER_PAIR1, "pair1"),
        (WINNER_PAIR2, "pair2"),
    ]

    match = models.ForeignKey(
        TournamentMatch,
        related_name="legs",
        on_delete=models.CASCADE,
    )

    leg_number = models.PositiveSmallIntegerField()

    winner_side = models.CharField(
        max_length=10,
        choices=WINNER_SIDE_CHOICES,
    )

    class Meta:
        unique_together = (
            "match",
            "leg_number",
        )


# =========================================================
# 進出元
# 後続ステージのリーグ枠・トーナメント枠が、
# どの前ステージの結果から埋まるかを表す。
# =========================================================
class AdvancementSource(models.Model):

    SOURCE_LEAGUE_RANK = "league_rank"
    SOURCE_TOURNAMENT_RESULT = "tournament_result"

    SOURCE_TYPE_CHOICES = [
        (SOURCE_LEAGUE_RANK, "リーグ順位"),
        (SOURCE_TOURNAMENT_RESULT, "トーナメント結果"),
    ]

    RESULT_WINNER = "winner"
    RESULT_LOSER = "loser"

    SOURCE_RESULT_CHOICES = [
        (RESULT_WINNER, "勝者"),
        (RESULT_LOSER, "敗者"),
    ]

    target_league_entry = models.OneToOneField(
        LeagueEntry,
        null=True,
        blank=True,
        related_name="advancement_source",
        on_delete=models.CASCADE
    )

    target_tournament_entry = models.OneToOneField(
        TournamentEntry,
        null=True,
        blank=True,
        related_name="advancement_source",
        on_delete=models.CASCADE
    )

    source_type = models.CharField(
        max_length=30,
        choices=SOURCE_TYPE_CHOICES,
    )

    source_stage = models.ForeignKey(
        Stage,
        null=True,
        blank=True,
        on_delete=models.CASCADE
    )

    source_group = models.ForeignKey(
        Group,
        null=True,
        blank=True,
        on_delete=models.CASCADE
    )

    source_rank = models.IntegerField(
        null=True,
        blank=True
    )

    source_match = models.ForeignKey(
        TournamentMatch,
        null=True,
        blank=True,
        on_delete=models.CASCADE
    )

    source_result = models.CharField(
        max_length=20,
        choices=SOURCE_RESULT_CHOICES,
        blank=True
    )

    def clean(self):

        if (
            self.target_league_entry
            and self.target_tournament_entry
        ):
            raise ValidationError(
                "進出先はリーグ枠またはトーナメント枠のどちらか一方を指定してください。"
            )

        if (
            not self.target_league_entry
            and not self.target_tournament_entry
        ):
            raise ValidationError(
                "進出先のリーグ枠またはトーナメント枠を指定してください。"
            )

        if self.source_type == self.SOURCE_LEAGUE_RANK:

            if not self.source_group or not self.source_rank:
                raise ValidationError(
                    "リーグ順位を進出元にする場合は、source_group と source_rank が必要です。"
                )

        if self.source_type == self.SOURCE_TOURNAMENT_RESULT:

            if self.source_match and self.source_match.is_empty_seed_match:
                raise ValidationError("内部通過試合は進出元に指定できません。")

            if not self.source_match or not self.source_result:
                raise ValidationError(
                    "トーナメント結果を進出元にする場合は、source_match と source_result が必要です。"
                )

    @property
    def target_entry(self):
        return (
            self.target_league_entry
            or self.target_tournament_entry
        )

    @staticmethod
    def prepare_tournament_result_labels(matches):
        """表示対象の表とStage別表数をまとめて読み込む。キャッシュは対象インスタンス限定。"""
        matches = list(matches)
        missing_ids = {
            match.bracket_id for match in matches
            if "bracket" not in match._state.fields_cache
        }
        if missing_ids:
            brackets = TournamentBracket.objects.in_bulk(missing_ids)
            for match in matches:
                if "bracket" not in match._state.fields_cache:
                    match.bracket = brackets[match.bracket_id]
        stage_ids = {
            match.bracket.stage_id for match in matches
            if match.bracket.stage_id and (
                match.next_match_id is not None
                or match.match_code.startswith("S")
            )
        }
        counts = dict(
            TournamentBracket.objects.filter(stage_id__in=stage_ids)
            .values("stage_id").annotate(total=models.Count("pk"))
            .values_list("stage_id", "total")
        ) if stage_ids else {}
        for match in matches:
            match._label_stage_bracket_counts = counts
        return counts

    @staticmethod
    def tournament_result_piece_label(match, result, stage_bracket_counts=None):
        match_label = (
            match.match_label
            or match.match_code
            or f"M{match.match_number}"
        )
        result_label = dict(
            AdvancementSource.SOURCE_RESULT_CHOICES
        ).get(result, result)

        # FKのIDだけで判定し、next_match自体は読み込まない。
        bracket = match.bracket
        if match.next_match_id is None and not match.match_code.startswith("S"):
            return f"{bracket.name}{result_label}"

        if bracket.stage_id:
            if stage_bracket_counts is None:
                stage_bracket_counts = getattr(match, "_label_stage_bracket_counts", None)
            if stage_bracket_counts is None:
                bracket_count = TournamentBracket.objects.filter(stage_id=bracket.stage_id).count()
            else:
                bracket_count = stage_bracket_counts.get(bracket.stage_id, 0)
            if bracket_count >= 2:
                return f"{bracket.name}{match_label}{result_label}"
        return f"{match_label}{result_label}"

    @property
    def label(self):
        if self.source_type == self.SOURCE_LEAGUE_RANK:
            if not self.source_group or not self.source_rank:
                return "未定"

            return (
                f"{self.source_group.name}"
                f"－{self.source_rank}位"
            )

        if self.source_type == self.SOURCE_TOURNAMENT_RESULT:
            if not self.source_match or not self.source_result:
                return "未定"

            return self.tournament_result_piece_label(
                self.source_match,
                self.source_result,
            )

        return "未定"

    def __str__(self):

        target = self.target_entry

        return (
            f"{target} <= "
            f"{self.label}"
        )


# =========================================================
# 新コート割・進行順
# =========================================================
class ScheduleManager(models.Manager):
    def get_queryset(self):
        return super().get_queryset().filter(is_ghost=False)


class Schedule(models.Model):
    objects = ScheduleManager()
    all_objects = models.Manager()

    is_ghost = models.BooleanField(default=False)
    ghost_of = models.ForeignKey(
        "self", null=True, blank=True, on_delete=models.CASCADE,
        related_name="ghosts",
    )


    schedule_block = models.ForeignKey(
        ScheduleBlock,
        on_delete=models.CASCADE,
    )

    court = models.ForeignKey(
        Court,
        on_delete=models.CASCADE
    )

    order = models.IntegerField()

    round_robin_match = models.ForeignKey(
        RoundRobinMatch,
        null=True,
        blank=True,
        on_delete=models.CASCADE
    )

    tournament_match = models.ForeignKey(
        TournamentMatch,
        null=True,
        blank=True,
        on_delete=models.CASCADE
    )

    called = models.BooleanField(
        default=False
    )

    started = models.BooleanField(
        default=False
    )

    finished = models.BooleanField(
        default=False
    )

    referee_participant = models.ForeignKey(
        Participant,
        null=True,
        blank=True,
        related_name="refereed_schedules",
        on_delete=models.SET_NULL,
    )

    referee_note = models.CharField(
        max_length=100,
        blank=True,
    )

    referee_source_type = models.CharField(
        max_length=30,
        choices=AdvancementSource.SOURCE_TYPE_CHOICES,
        blank=True,
    )

    referee_source_stage = models.ForeignKey(
        Stage,
        null=True,
        blank=True,
        related_name="+",
        on_delete=models.SET_NULL,
    )

    referee_source_group = models.ForeignKey(
        Group,
        null=True,
        blank=True,
        related_name="+",
        on_delete=models.SET_NULL,
    )

    referee_source_rank = models.IntegerField(
        null=True,
        blank=True,
    )

    referee_source_match = models.ForeignKey(
        TournamentMatch,
        null=True,
        blank=True,
        related_name="+",
        on_delete=models.SET_NULL,
    )

    referee_source_result = models.CharField(
        max_length=20,
        choices=AdvancementSource.SOURCE_RESULT_CHOICES,
        blank=True,
    )

    class Meta:
        base_manager_name = "all_objects"
        default_manager_name = "objects"
        unique_together = (
            "schedule_block",
            "court",
            "order",
        )

        ordering = [
            "court",
            "order",
        ]

    def clean(self):

        if (
            self.schedule_block_id
            and self.court_id
            and self.schedule_block.tournament_id != self.court.tournament_id
        ):
            raise ValidationError(
                "日程区分とコートは同じ大会に属している必要があります。"
            )

        if (
            self.referee_participant_id
            and self.court_id
            and self.referee_participant.category.tournament_id != self.court.tournament_id
        ):
            raise ValidationError("審判の参加者とコートは同じ大会に属している必要があります。")

        if self.is_ghost:
            if self.round_robin_match_id or self.tournament_match_id:
                raise ValidationError("抜け殻に試合は指定できません。")
            if not self.ghost_of_id:
                raise ValidationError("抜け殻には移動した試合の枠を指定してください。")
            if any((self.called, self.started, self.finished)) or any(
                getattr(self, field.attname)
                for field in self._meta.fields if field.name.startswith("referee_")
            ):
                raise ValidationError("抜け殻に進行状態や審判は指定できません。")
            return

        if self.round_robin_match and self.tournament_match:
            raise ValidationError(
                "リーグ試合とトーナメント試合を同時に指定することはできません。"
            )

        if not self.round_robin_match and not self.tournament_match:
            raise ValidationError(
                "リーグ試合またはトーナメント試合のどちらかを指定してください。"
            )

        if self.referee_participant_id and self.referee_source_type:
            raise ValidationError(
                "審判は参加者の直接指定と進出元参照のどちらか一方にしてください。"
            )

    def save(self, *args, **kwargs):
        # 既存の登録経路では日程区分を意識せず、標準ブロックを利用できる。
        if not self.schedule_block_id and self.court_id:
            self.schedule_block = ScheduleBlock.get_default(
                self.court.tournament
            )

        super().save(*args, **kwargs)

    @property
    def ghost_destination(self):
        """表示時点の行き先。番号の変更もそのまま反映する。"""
        if not self.is_ghost or not self.ghost_of_id:
            return None
        destination = self.ghost_of
        return (destination.schedule_block, destination.court, destination.order)

    @property
    def match(self):
        return self.round_robin_match or self.tournament_match

    @property
    def is_tournament(self):
        return self.tournament_match is not None

    @property
    def is_round_robin(self):
        return self.round_robin_match is not None

    @property
    def match_has_score(self):

        match = self.match

        if not match:
            return False

        return (
            match.pair1_games is not None
            or match.pair2_games is not None
        )

    @property
    def is_locked_for_move(self):
        return (
            self.called
            or self.started
            or self.finished
            or self.match_has_score
        )

    @property
    def is_replaceable_retirement_slot(self):
        return (
            self.is_round_robin
            and self.round_robin_match.result_type
            == RoundRobinMatch.RESULT_RETIREMENT
        )

    @property
    def referee_source_label(self):
        if self.referee_source_type == AdvancementSource.SOURCE_LEAGUE_RANK:
            if not self.referee_source_group_id or not self.referee_source_rank:
                return "未定"

            return (
                f"{self.referee_source_group.name}"
                f"－{self.referee_source_rank}位"
            )

        if self.referee_source_type == AdvancementSource.SOURCE_TOURNAMENT_RESULT:
            if not self.referee_source_match_id or not self.referee_source_result:
                return "未定"

            return AdvancementSource.tournament_result_piece_label(
                self.referee_source_match,
                self.referee_source_result,
            )

        return "未定"

    def __str__(self):
        return (
            f"{self.court.name} "
            f"第{self.order}試合"
        )


class ScheduleMoveHistory(models.Model):
    """当日の試合移動と、その取り消しの記録。"""

    tournament = models.ForeignKey(Tournament, on_delete=models.CASCADE)
    schedule = models.ForeignKey(Schedule, on_delete=models.CASCADE, related_name="move_histories")
    ghost = models.ForeignKey(Schedule, null=True, blank=True, on_delete=models.SET_NULL,
                              related_name="ghost_move_histories")
    from_schedule_block = models.ForeignKey(ScheduleBlock, on_delete=models.CASCADE, related_name="+")
    from_court = models.ForeignKey(Court, on_delete=models.CASCADE, related_name="+")
    from_order = models.IntegerField()
    to_schedule_block = models.ForeignKey(ScheduleBlock, on_delete=models.CASCADE, related_name="+")
    to_court = models.ForeignKey(Court, on_delete=models.CASCADE, related_name="+")
    to_order = models.IntegerField()
    created_at = models.DateTimeField(auto_now_add=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True,
                                   on_delete=models.SET_NULL)
    created_by_worker_name = models.CharField(max_length=50, blank=True, default="")
    reverted_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at", "-id"]


class ScheduleReplacementHistory(models.Model):
    """リタイア不戦の進行枠を追加対戦へ差し替えた履歴。"""

    schedule = models.ForeignKey(
        Schedule,
        related_name="replacement_histories",
        on_delete=models.CASCADE,
    )
    original_match = models.ForeignKey(
        RoundRobinMatch,
        related_name="replacement_original_histories",
        on_delete=models.CASCADE,
    )
    replacement_match = models.ForeignKey(
        RoundRobinMatch,
        null=True,
        blank=True,
        related_name="replacement_histories",
        on_delete=models.SET_NULL,
    )
    replacement_label = models.CharField(
        max_length=200,
        blank=True,
    )
    original_schedule_block = models.ForeignKey(
        ScheduleBlock,
        related_name="+",
        on_delete=models.CASCADE,
    )
    original_court = models.ForeignKey(
        Court,
        related_name="+",
        on_delete=models.CASCADE,
    )
    original_order = models.IntegerField()
    original_called = models.BooleanField(default=False)
    original_started = models.BooleanField(default=False)
    original_finished = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    reverted_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at", "-id"]

    @property
    def is_active(self):
        return self.reverted_at is None

    def __str__(self):
        return (
            f"{self.original_court.name} 第{self.original_order}試合 "
            f"差し替え履歴"
        )


class OperationSnapshot(models.Model):
    """進行・結果操作の前後で戻れるようにするスナップショット。"""

    SCOPE_CATEGORY = "category"
    SCOPE_SCHEDULE_BLOCK = "schedule_block"
    SCOPE_TOURNAMENT = "tournament"

    SCOPE_CHOICES = [
        (SCOPE_CATEGORY, "カテゴリ"),
        (SCOPE_SCHEDULE_BLOCK, "日程区分"),
        (SCOPE_TOURNAMENT, "大会"),
    ]

    tournament = models.ForeignKey(
        Tournament,
        on_delete=models.CASCADE,
    )

    category = models.ForeignKey(
        Category,
        null=True,
        blank=True,
        on_delete=models.CASCADE,
    )

    schedule_block = models.ForeignKey(
        ScheduleBlock,
        null=True,
        blank=True,
        on_delete=models.CASCADE,
    )

    scope_type = models.CharField(
        max_length=30,
        choices=SCOPE_CHOICES,
    )

    label = models.CharField(
        max_length=100,
    )

    note = models.TextField(
        blank=True,
    )

    snapshot_json = models.JSONField()

    created_at = models.DateTimeField(
        auto_now_add=True,
    )

    class Meta:
        ordering = [
            "-created_at",
            "-id",
        ]

    def clean(self):
        if (
            self.scope_type == self.SCOPE_CATEGORY
            and not self.category
        ):
            raise ValidationError(
                "カテゴリ単位のスナップショットにはcategoryが必要です。"
            )

        if (
            self.scope_type == self.SCOPE_SCHEDULE_BLOCK
            and not self.schedule_block
        ):
            raise ValidationError(
                "日程区分単位のスナップショットにはschedule_blockが必要です。"
            )

    def __str__(self):
        return (
            f"{self.tournament.name} "
            f"{self.get_scope_type_display()} "
            f"{self.label}"
        )


class TournamentBackup(models.Model):
    """大会に紐づく全データ(構造+結果)を丸ごと保存するバックアップ。"""

    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT,
        related_name="owned_tournament_backups", verbose_name="所有者",
    )

    KIND_MANUAL = "manual"
    KIND_AUTO_BEFORE_DELETE = "auto_before_delete"
    KIND_AUTO_BEFORE_RESTORE = "auto_before_restore"
    KIND_AUTO_BEFORE_DAY_ADDITION = "auto_before_day_addition"

    KIND_AUTO_BEFORE_DAY_CHANGE_SESSION = "auto_before_day_change_session"

    KIND_CHOICES = [
        (KIND_MANUAL, "手動"),
        (KIND_AUTO_BEFORE_DELETE, "削除前自動"),
        (KIND_AUTO_BEFORE_RESTORE, "復元前自動"),
        (KIND_AUTO_BEFORE_DAY_ADDITION, "当日追加前自動"),
        (KIND_AUTO_BEFORE_DAY_CHANGE_SESSION, "当日の変更開始前自動"),
    ]

    tournament = models.ForeignKey(
        Tournament,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="backups",
    )
    tournament_code = models.CharField(max_length=20)
    tournament_name = models.CharField(max_length=100)
    kind = models.CharField(
        max_length=30,
        choices=KIND_CHOICES,
        default=KIND_MANUAL,
    )
    label = models.CharField(max_length=200)
    note = models.TextField(blank=True)
    schema_version = models.CharField(max_length=255)
    object_count = models.PositiveIntegerField(default=0)
    payload = models.JSONField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-id"]

    def __str__(self):
        return f"{self.tournament_name} - {self.label}"


class DayChangeSession(models.Model):
    """バックアップの復元後も残す、大会単位の当日変更の履歴。"""

    tournament = models.ForeignKey(Tournament, on_delete=models.CASCADE)
    started_at = models.DateTimeField(auto_now_add=True)
    started_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True,
                                  on_delete=models.SET_NULL, related_name="day_change_sessions_started")
    start_backup = models.ForeignKey(TournamentBackup, null=True, blank=True, on_delete=models.SET_NULL)
    ended_at = models.DateTimeField(null=True, blank=True)
    ended_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True,
                                on_delete=models.SET_NULL, related_name="day_change_sessions_ended")
    outcome = models.CharField(max_length=20, blank=True, default="", choices=[
        ("", "変更中"), ("finished", "終えた"), ("rolled_back", "取りやめた"),
    ])

    class Meta:
        constraints = [models.UniqueConstraint(
            fields=["tournament"], condition=models.Q(ended_at__isnull=True),
            name="unique_active_day_change_session",
        )]


class DayChangeRecord(models.Model):
    stage = models.ForeignKey(Stage, on_delete=models.CASCADE, related_name="day_changes")
    action = models.CharField(max_length=10, choices=[
        ("add", "追加"), ("cancel", "取り消し"), ("move", "移動"), ("swap", "入れ替え"),
        ("confirm", "確定"), ("release", "解除"),
    ])
    created_at = models.DateTimeField(auto_now_add=True)
    summary = models.TextField()


class DayChangeEntry(models.Model):
    """操作対象。複数追加・入れ替えも、対象ごとの文字を保存する。"""
    record = models.ForeignKey(DayChangeRecord, on_delete=models.CASCADE, related_name="entries")
    entry = models.ForeignKey(LeagueEntry, null=True, on_delete=models.SET_NULL)
    pair_code = models.CharField(max_length=20)
    pair_name = models.CharField(max_length=1000)
    from_group = models.ForeignKey(Group, null=True, on_delete=models.SET_NULL, related_name="+")
    to_group = models.ForeignKey(Group, null=True, on_delete=models.SET_NULL, related_name="+")
    from_group_name = models.CharField(max_length=1000, blank=True)
    to_group_name = models.CharField(max_length=1000, blank=True)
    display_order = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["display_order", "pk"]


class DayChangeDiscardedMatch(models.Model):
    record = models.ForeignKey(DayChangeRecord, on_delete=models.CASCADE, related_name="discarded_matches")
    schedule_block_name = models.CharField(max_length=1000, blank=True)
    court_name = models.CharField(max_length=1000, blank=True)
    order = models.IntegerField(null=True, blank=True)
    match_key = models.CharField(max_length=20, blank=True)
    pair1_code = models.CharField(max_length=20)
    pair1_name = models.CharField(max_length=1000)
    pair2_code = models.CharField(max_length=20)
    pair2_name = models.CharField(max_length=1000)
    display_order = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["display_order", "pk"]


class DayChangeNewMatch(models.Model):
    record = models.ForeignKey(DayChangeRecord, on_delete=models.CASCADE, related_name="new_matches")
    round_robin_match = models.ForeignKey(RoundRobinMatch, null=True, on_delete=models.SET_NULL)
    tournament_match = models.ForeignKey(TournamentMatch, null=True, blank=True, on_delete=models.SET_NULL)
    match_key = models.CharField(max_length=20, blank=True)
    pair1_code = models.CharField(max_length=20)
    pair1_name = models.CharField(max_length=1000)
    pair2_code = models.CharField(max_length=20)
    pair2_name = models.CharField(max_length=1000)
    filled_by_retirement = models.BooleanField(default=False)
    display_order = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["display_order", "pk"]


class UserAccountState(models.Model):
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    must_change_password = models.BooleanField("パスワードの変更が必要", default=False)


class PublicAccessCount(models.Model):
    """公開HTMLの時間別回数。category_number=0 はカテゴリなし。"""

    tournament = models.ForeignKey(Tournament, on_delete=models.CASCADE)
    page_type = models.CharField(max_length=8, choices=[
        ("top", "トップ"), ("category", "カテゴリの結果"), ("schedule", "進行表"),
    ])
    category_number = models.PositiveBigIntegerField(default=0)
    category_name = models.CharField(max_length=100, blank=True, default="")
    date = models.DateField()
    hour = models.PositiveSmallIntegerField(validators=[MaxValueValidator(23)])
    kind = models.CharField(max_length=7, choices=[("human", "人"), ("preview", "共有プレビュー")])
    count = models.PositiveBigIntegerField(default=1)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["tournament", "page_type", "category_number",
                                            "category_name", "date", "hour", "kind"],
                                    name="public_access_count_bucket"),
            models.CheckConstraint(condition=models.Q(hour__lte=23), name="public_access_hour_0_23"),
        ]


class PublicAccessDevice(models.Model):
    """Cookieそのものは保持せず、大会ごとのHMACだけを保存する。"""

    tournament = models.ForeignKey(Tournament, on_delete=models.CASCADE)
    date = models.DateField()
    device_hash = models.CharField(max_length=64)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["tournament", "date", "device_hash"],
                                               name="public_access_device_day")]

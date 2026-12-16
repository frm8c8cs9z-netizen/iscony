
# core/admin.py

from django.contrib import admin
from django.contrib.auth import get_user_model
from django.contrib.auth.admin import UserAdmin
from .draw_confirmation_admin import DrawConfirmationAdminMixin

from .models import (
    Tournament,
    UserAccountState,
    Participant,
    Category,
    Stage,
    Group,
    LeagueEntry,
    RoundRobinMatch,
    GroupRanking,
    Court,
    ScheduleBlock,
    TournamentMatch,
    TournamentBracket,
    TournamentEntry,
    AdvancementSource,
    OperationSnapshot,
    ParticipantOrganizationValue,
    ScoreSheetTemplate,
    Schedule,
    ScheduleReplacementHistory,
    TournamentOrganizationField,
)


@admin.register(OperationSnapshot)
class OperationSnapshotAdmin(admin.ModelAdmin):
    list_display = (
        "label",
        "scope_type",
        "tournament",
        "category",
        "schedule_block",
        "created_at",
    )
    list_filter = (
        "scope_type",
        "tournament",
        "created_at",
    )
    search_fields = (
        "label",
        "note",
    )


@admin.register(ScheduleReplacementHistory)
class ScheduleReplacementHistoryAdmin(admin.ModelAdmin):
    list_display = (
        "schedule",
        "original_match",
        "replacement_match",
        "created_at",
        "reverted_at",
    )
    list_filter = (
        "created_at",
        "reverted_at",
    )


# =========================================================
# Tournament
# =========================================================
@admin.register(Tournament)
class TournamentAdmin(admin.ModelAdmin):
    def save_model(self, request, obj, form, change):
        if not change and obj.owner_id is None:
            obj.owner = request.user
        super().save_model(request, obj, form, change)

    list_display = (
        "name",
        "code",
        "public_token",
        "owner",
        "start_date",
        "is_public",
        "default_league_entry_display_mode",
        "default_tournament_entry_display_mode",
        "default_tournament_layout_type",
        "default_champion_display_mode",
        "default_champion_text_layout",
        "default_single_champion_display_mode",
        "default_single_champion_text_layout",
        "default_split_champion_display_mode",
        "default_split_champion_text_layout",
        "default_tournament_score_display_mode",
        "default_tournament_score_color",
    )

    list_filter = (
        "default_league_entry_display_mode",
        "default_tournament_entry_display_mode",
        "default_tournament_layout_type",
        "default_champion_display_mode",
        "default_champion_text_layout",
        "default_tournament_score_display_mode",
        "default_tournament_score_color",
        "is_public",
    )

    search_fields = (
        "name",
        "code",
        "public_token",
    )

# =========================================================
# Category
# =========================================================
@admin.register(Category)
class CategoryAdmin(admin.ModelAdmin):

    list_display = (
        "name",
        "tournament",
        "public_token",
    )

    search_fields = (
        "name",
        "public_token",
    )

    list_filter = (
        "tournament",
    )


# =========================================================
# Stage
# =========================================================
@admin.register(Stage)
class StageAdmin(DrawConfirmationAdminMixin, admin.ModelAdmin):

    list_display = (
        "code",
        "name",
        "category",
        "stage_type",
        "display_order",
    )

    search_fields = (
        "code",
        "name",
    )

    list_filter = (
        "category",
        "stage_type",
    )

    readonly_fields = (
        "code",
        "draw_confirmed_at",
    )


# =========================================================
# Group
# =========================================================
@admin.register(Group)
class GroupAdmin(DrawConfirmationAdminMixin, admin.ModelAdmin):

    list_display = (
        "name",
        "category",
        "stage",
    )

    search_fields = (
        "name",
    )

    list_filter = (
        "category",
        "stage",
    )


# =========================================================
# リーグ枠
# =========================================================
@admin.register(LeagueEntry)
class LeagueEntryAdmin(DrawConfirmationAdminMixin, admin.ModelAdmin):

    list_display = (
        "league_entry_code",
        "display_order",
        "advancement_label",
        "display_organization",
        "display_player1_name",
        "display_player2_name",
        "category",
        "group",
    )

    search_fields = (
        "pair_code",
        "participant__entry_code",
        "participant__organization",
        "participant__player1_name",
        "participant__player2_name",
        "advancement_source__source_group__name",
        "advancement_source__source_match__match_code",
    )

    list_filter = (
        "category",
        "group",
    )

    @admin.display(description="枠番号")
    def league_entry_code(self, obj):
        return obj.pair_code

    @admin.display(description="進出元")
    def advancement_label(self, obj):
        source = getattr(
            obj,
            "advancement_source",
            None
        )

        if not source:
            return ""

        return source.label

    @admin.display(description="所属")
    def display_organization(self, obj):
        return obj.formal_organization

    @admin.display(description="選手1")
    def display_player1_name(self, obj):
        return obj.display_player1_name

    @admin.display(description="選手2")
    def display_player2_name(self, obj):
        return obj.display_player2_name


# =========================================================
# RoundRobinMatch
# =========================================================
@admin.register(RoundRobinMatch)
class RoundRobinMatchAdmin(DrawConfirmationAdminMixin, admin.ModelAdmin):

    list_display = (
        "group",
        "pair1",
        "pair2",
        "match_games",
        "pair1_games",
        "pair2_games",
        "result_type",
        "completed",
    )

    search_fields = (
        "pair1__pair_code",
        "pair2__pair_code",
    )

    list_filter = (
        "group",
        "result_type",
        "completed",
    )


# =========================================================
# GroupRanking
# =========================================================
@admin.register(GroupRanking)
class GroupRankingAdmin(admin.ModelAdmin):

    list_display = (
        "group",
        "pair",
        "wins",
        "losses",
        "games_won",
        "games_lost",
        "game_diff",
        "rank",
    )

    list_filter = (
        "group",
    )

    search_fields = (
        "pair__pair_code",
    )


@admin.register(TournamentOrganizationField)
class TournamentOrganizationFieldAdmin(admin.ModelAdmin):

    list_display = (
        "tournament",
        "code",
        "label",
        "display_order",
        "is_active",
    )

    list_filter = (
        "tournament",
        "is_active",
    )

    search_fields = (
        "code",
        "label",
        "tournament__name",
        "tournament__code",
    )


@admin.register(ParticipantOrganizationValue)
class ParticipantOrganizationValueAdmin(admin.ModelAdmin):

    list_display = (
        "participant",
        "player_no",
        "field",
        "original_value",
    )

    list_filter = (
        "field__tournament",
        "field",
        "player_no",
    )

    search_fields = (
        "participant__entry_code",
        "participant__player1_name",
        "participant__player2_name",
        "field__code",
        "field__label",
        "original_value",
    )


# =========================================================
# Court
# =========================================================
@admin.register(Court)
class CourtAdmin(admin.ModelAdmin):

    list_display = (
        "name",
        "tournament",
    )

    search_fields = (
        "name",
    )

    list_filter = (
        "tournament",
    )

@admin.register(Schedule)
class ScheduleAdmin(admin.ModelAdmin):

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        if db_field.name == "tournament_match":
            kwargs["queryset"] = TournamentMatch.objects.exclude(
                match_code__startswith="S",
            )
        return super().formfield_for_foreignkey(db_field, request, **kwargs)

    list_display = (
        "schedule_block",
        "court",
        "order",
        "round_robin_match",
        "tournament_match",
        "called",
        "started",
        "finished",
    )

    list_filter = (
        "schedule_block",
        "court",
        "called",
        "started",
        "finished",
    )

    search_fields = (
        "round_robin_match__pair1__pair_code",
        "round_robin_match__pair2__pair_code",
        "tournament_match__pair1__pair_code",
        "tournament_match__pair2__pair_code",
    )



@admin.register(TournamentBracket)
class TournamentBracketAdmin(DrawConfirmationAdminMixin, admin.ModelAdmin):

    list_display = (
        "name",
        "category",
        "stage",
        "layout_type",
        "svg_split_count",
        "entry_display_mode",
        "champion_display_mode",
        "champion_text_layout",
        "display_order",
    )

    list_filter = (
        "category",
        "stage",
        "layout_type",
        "svg_split_count",
        "entry_display_mode",
        "champion_display_mode",
        "champion_text_layout",
    )

    search_fields = (
        "name",
        "category__name",
    )


@admin.register(ScheduleBlock)
class ScheduleBlockAdmin(admin.ModelAdmin):

    list_display = (
        "name",
        "tournament",
        "display_order",
        "result_input_visible",
        "result_input_selectable",
        "result_input_default",
    )

    list_filter = (
        "tournament",
        "result_input_visible",
        "result_input_selectable",
        "result_input_default",
    )


@admin.register(TournamentMatch)
class TournamentMatchAdmin(DrawConfirmationAdminMixin, admin.ModelAdmin):

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        if db_field.name == "next_match":
            kwargs["queryset"] = self.get_queryset(request)
        return super().formfield_for_foreignkey(db_field, request, **kwargs)

    def get_queryset(self, request):
        return super().get_queryset(request).exclude(
            match_code__startswith="S",
            pair1__isnull=True,
            pair2__isnull=True,
        )

    list_display = (
        "match_code",
        "match_label",
        "bracket",
        "round_number",
        "match_number",
        "pair1",
        "pair2",
        "winner",
    )

    list_filter = (
        "bracket",
        "round_number",
    )

    search_fields = (
        "match_code",
        "match_label",
        "bracket__name",
        "pair1__pair_code",
        "pair2__pair_code",
    )


@admin.register(TournamentEntry)
class TournamentEntryAdmin(DrawConfirmationAdminMixin, admin.ModelAdmin):

    # 開始回戦の入力は第2段階で扱う。
    exclude = ("start_round",)

    list_display = (
        "pair_code",
        "display_order",
        "advancement_label",
        "display_name",
        "display_organization",
        "bracket",
    )

    list_filter = (
        "bracket",
        "bracket__category",
    )

    search_fields = (
        "pair_code",
        "participant__entry_code",
        "participant__player1_name",
        "participant__player2_name",
    )

    @admin.display(description="進出元")
    def advancement_label(self, obj):
        source = getattr(
            obj,
            "advancement_source",
            None
        )

        if not source:
            return ""

        return source.label


    @admin.display(description="所属")
    def display_organization(self, obj):
        return obj.formal_organization


@admin.register(AdvancementSource)
class AdvancementSourceAdmin(admin.ModelAdmin):

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        if db_field.name == "source_match":
            kwargs["queryset"] = TournamentMatch.objects.exclude(
                match_code__startswith="S",
                pair1__isnull=True,
                pair2__isnull=True,
            )
        return super().formfield_for_foreignkey(db_field, request, **kwargs)

    list_display = (
        "label",
        "target_display",
        "source_type",
        "source_stage",
        "source_group",
        "source_rank",
        "source_match",
        "source_result",
    )

    list_filter = (
        "source_type",
        "source_stage",
        "source_group",
        "source_result",
    )

    search_fields = (
        "target_league_entry__pair_code",
        "target_tournament_entry__pair_code",
        "source_group__name",
        "source_match__match_code",
        "source_match__match_label",
    )

    autocomplete_fields = (
        "target_league_entry",
        "target_tournament_entry",
        "source_stage",
        "source_group",
        "source_match",
    )

    @admin.display(description="進出先")
    def target_display(self, obj):
        return obj.target_entry


admin.site.register(ScoreSheetTemplate)
@admin.register(Participant)
class ParticipantAdmin(DrawConfirmationAdminMixin, admin.ModelAdmin):
    pass


admin.site.unregister(get_user_model())


@admin.register(get_user_model())
class IsconyUserAdmin(UserAdmin):
    change_form_template = "admin/core/user/change_form.html"

    def save_model(self, request, obj, form, change):
        super().save_model(request, obj, form, change)
        if not change:
            UserAccountState.objects.update_or_create(
                user=obj, defaults={"must_change_password": True},
            )

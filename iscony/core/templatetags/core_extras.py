from django import template
from django.utils.html import escape
from django.utils.safestring import mark_safe

from core.helpers.display import (
    entry_name_parts, bind_entry_organization_tournament, schedule_league_match_label,
)
from core.helpers.view import (
    _round_robin_stage_overview_url,
    _tournament_stage_overview_url,
)

from core.models import (
    Category,
    Court,
    Group,
    LeagueEntry,
    RoundRobinMatch,
    Schedule,
    ScheduleBlock,
    Stage,
    Tournament,
    TournamentBracket,
    TournamentMatch,
)


register = template.Library()
register.filter("schedule_league_match_label", schedule_league_match_label)


@register.simple_tag(takes_context=True)
def can_use(context, url_name, method="GET"):
    from core.hq_worker_access import worker_can_use
    worker = getattr(context.get("request"), "hq_worker", None)
    return worker is None or worker_can_use(worker, url_name, method)


@register.filter
def court_label(court_name):
    """Add 「コート」 unless the court name already ends with it."""
    name = str(court_name or "")
    return name if name.endswith("コート") else f"{name}コート"


@register.filter
def round_robin_stage_overview_url(match):
    return _round_robin_stage_overview_url(match)


@register.filter
def tournament_stage_overview_url(match):
    return _tournament_stage_overview_url(match)


@register.filter
def dict_get(value, key):
    if not isinstance(value, dict):
        return ""

    return value.get(key, "")


def _tournament_code_from_value(value):
    if value is None:
        return ""

    if isinstance(value, Tournament):
        return value.code

    if isinstance(value, Category):
        return value.tournament.code

    if isinstance(value, Group):
        return value.category.tournament.code

    if isinstance(value, LeagueEntry):
        return value.category.tournament.code

    if isinstance(value, RoundRobinMatch):
        return value.group.category.tournament.code

    if isinstance(value, ScheduleBlock):
        return value.tournament.code

    if isinstance(value, TournamentBracket):
        return value.category.tournament.code

    if isinstance(value, TournamentMatch):
        return value.bracket.category.tournament.code

    if isinstance(value, Court):
        return value.tournament.code

    if isinstance(value, Stage):
        return value.category.tournament.code

    if isinstance(value, Schedule):
        return value.court.tournament.code

    return ""


def _tournament_code_from_request(request):
    resolver_match = getattr(request, "resolver_match", None)
    if not resolver_match:
        return ""

    kwargs = resolver_match.kwargs
    view_name = resolver_match.view_name or ""

    code = kwargs.get("code") or kwargs.get("tournament_code")
    if code:
        return code

    category_id = kwargs.get("category_id")
    if category_id:
        return (
            Category.objects.filter(
                id=category_id
            ).values_list(
                "tournament__code",
                flat=True
            ).first()
            or ""
        )

    group_id = kwargs.get("group_id")
    if group_id:
        return (
            Group.objects.filter(
                id=group_id
            ).values_list(
                "category__tournament__code",
                flat=True
            ).first()
            or ""
        )

    pair_id = kwargs.get("pair_id")
    if pair_id:
        return (
            LeagueEntry.objects.filter(
                id=pair_id
            ).values_list(
                "category__tournament__code",
                flat=True
            ).first()
            or ""
        )

    bracket_id = kwargs.get("bracket_id")
    if bracket_id:
        return (
            TournamentBracket.objects.filter(
                id=bracket_id
            ).values_list(
                "category__tournament__code",
                flat=True
            ).first()
            or ""
        )

    match_id = kwargs.get("match_id")
    if match_id:
        if view_name == "input_match_score":
            return (
                RoundRobinMatch.objects.filter(
                    id=match_id
                ).values_list(
                    "group__category__tournament__code",
                    flat=True
                ).first()
                or ""
            )

        if view_name in {
            "input_tournament_match_score",
            "edit_tournament_match",
            "tournament_match_maintenance",
            "tournament_first_round_score_sheets_pdf",
            "tournament_match_score_sheet",
        }:
            return (
                TournamentMatch.objects.filter(
                    id=match_id
                ).values_list(
                    "bracket__category__tournament__code",
                    flat=True
                ).first()
                or ""
            )

    schedule_id = kwargs.get("schedule_id")
    if schedule_id:
        return (
            Schedule.objects.filter(
                id=schedule_id
            ).values_list(
                "court__tournament__code",
                flat=True
            ).first()
            or ""
        )

    schedule_block_id = kwargs.get("schedule_block_id")
    if schedule_block_id:
        return (
            ScheduleBlock.objects.filter(
                id=schedule_block_id
            ).values_list(
                "tournament__code",
                flat=True
            ).first()
            or ""
        )

    court_id = kwargs.get("court_id")
    if court_id:
        return (
            Court.objects.filter(
                id=court_id
            ).values_list(
                "tournament__code",
                flat=True
            ).first()
            or ""
        )

    return ""


def _public_token_from_value(value):
    if value is None:
        return ""

    if isinstance(value, Tournament):
        return value.public_token if value.is_public else ""

    if isinstance(value, Category):
        tournament = value.tournament
        return tournament.public_token if tournament.is_public else ""

    if isinstance(value, Group):
        tournament = value.category.tournament
        return tournament.public_token if tournament.is_public else ""

    if isinstance(value, LeagueEntry):
        tournament = value.category.tournament
        return tournament.public_token if tournament.is_public else ""

    if isinstance(value, RoundRobinMatch):
        tournament = value.group.category.tournament
        return tournament.public_token if tournament.is_public else ""

    if isinstance(value, ScheduleBlock):
        tournament = value.tournament
        return tournament.public_token if tournament.is_public else ""

    if isinstance(value, TournamentBracket):
        tournament = value.category.tournament
        return tournament.public_token if tournament.is_public else ""

    if isinstance(value, TournamentMatch):
        tournament = value.bracket.category.tournament
        return tournament.public_token if tournament.is_public else ""

    if isinstance(value, Court):
        tournament = value.tournament
        return tournament.public_token if tournament.is_public else ""

    if isinstance(value, Stage):
        tournament = value.category.tournament
        return tournament.public_token if tournament.is_public else ""

    if isinstance(value, Schedule):
        tournament = value.court.tournament
        return tournament.public_token if tournament.is_public else ""

    return ""


def _public_token_from_request(request):
    resolver_match = getattr(request, "resolver_match", None)
    if not resolver_match:
        return ""

    kwargs = resolver_match.kwargs
    code = kwargs.get("code") or kwargs.get("tournament_code")
    if code:
        return (
            Tournament.objects.filter(
                code=code,
                is_public=True,
            ).values_list(
                "public_token",
                flat=True
            ).first()
            or ""
        )

    category_id = kwargs.get("category_id")
    if category_id:
        return (
            Category.objects.filter(
                id=category_id,
                tournament__is_public=True,
            ).values_list(
                "tournament__public_token",
                flat=True
            ).first()
            or ""
        )

    group_id = kwargs.get("group_id")
    if group_id:
        return (
            Group.objects.filter(
                id=group_id,
                category__tournament__is_public=True,
            ).values_list(
                "category__tournament__public_token",
                flat=True
            ).first()
            or ""
        )

    bracket_id = kwargs.get("bracket_id")
    if bracket_id:
        return (
            TournamentBracket.objects.filter(
                id=bracket_id,
                category__tournament__is_public=True,
            ).values_list(
                "category__tournament__public_token",
                flat=True
            ).first()
            or ""
        )

    match_id = kwargs.get("match_id")
    if match_id:
        if resolver_match.view_name == "input_match_score":
            return (
                RoundRobinMatch.objects.filter(
                    id=match_id,
                    group__category__tournament__is_public=True,
                ).values_list(
                    "group__category__tournament__public_token",
                    flat=True
                ).first()
                or ""
            )

        if resolver_match.view_name in {
            "input_tournament_match_score",
            "edit_tournament_match",
            "tournament_match_maintenance",
            "tournament_first_round_score_sheets_pdf",
            "tournament_match_score_sheet",
        }:
            return (
                TournamentMatch.objects.filter(
                    id=match_id,
                    bracket__category__tournament__is_public=True,
                ).values_list(
                    "bracket__category__tournament__public_token",
                    flat=True
                ).first()
                or ""
            )

    schedule_id = kwargs.get("schedule_id")
    if schedule_id:
        return (
            Schedule.objects.filter(
                id=schedule_id,
                court__tournament__is_public=True,
            ).values_list(
                "court__tournament__public_token",
                flat=True
            ).first()
            or ""
        )

    schedule_block_id = kwargs.get("schedule_block_id")
    if schedule_block_id:
        return (
            ScheduleBlock.objects.filter(
                id=schedule_block_id,
                tournament__is_public=True,
            ).values_list(
                "tournament__public_token",
                flat=True
            ).first()
            or ""
        )

    court_id = kwargs.get("court_id")
    if court_id:
        return (
            Court.objects.filter(
                id=court_id,
                tournament__is_public=True,
            ).values_list(
                "tournament__public_token",
                flat=True
            ).first()
            or ""
        )

    return ""


@register.simple_tag(takes_context=True)
def admin_menu_code(context):
    request = context.get("request")
    if request:
        resolver_match = getattr(request, "resolver_match", None)
        view_name = getattr(resolver_match, "view_name", "") or ""
        if view_name.startswith("public_"):
            return ""

    for key in (
        "tournament",
        "category",
        "group",
        "pair",
        "match",
        "bracket",
        "schedule_block",
        "court",
        "stage",
    ):
        code = _tournament_code_from_value(context.get(key))
        if code:
            return code

    if request and getattr(request, "resolver_match", None):
        code = _tournament_code_from_request(request)
        if code:
            return code

    return ""


@register.simple_tag(takes_context=True)
def admin_menu_public_token(context):
    request = context.get("request")
    if request:
        resolver_match = getattr(request, "resolver_match", None)
        view_name = getattr(resolver_match, "view_name", "") or ""
        if view_name.startswith("public_"):
            return ""

    for key in (
        "tournament",
        "category",
        "group",
        "pair",
        "match",
        "bracket",
        "schedule_block",
        "court",
        "stage",
    ):
        token = _public_token_from_value(context.get(key))
        if token:
            return token

    if request and getattr(request, "resolver_match", None):
        token = _public_token_from_request(request)
        if token:
            return token

    return ""


@register.simple_tag
def entry_short_name_html(entry):
    """参加枠の短縮表示名を、当日変更された選手部分だけ赤字にしたHTMLとして返す。"""

    if not entry:
        return ""

    parts = entry_name_parts(entry, use_short_name=True)
    html_parts = []

    for part in parts:
        text = escape(part["text"])
        if part["changed"]:
            html_parts.append(f'<span style="color:red;">{text}</span>')
        else:
            html_parts.append(text)

    return mark_safe("".join(html_parts))


_ENTRY_UNSET = object()


@register.simple_tag(takes_context=True)
def entry_organization_html(context, entry=_ENTRY_UNSET):
    """参加枠の所属を、当日変更された選手の所属部分だけ赤字にしたHTMLとして返す。"""

    if entry is _ENTRY_UNSET:
        entry, context = context, {}

    if not entry:
        return ""

    tournament = context.get("tournament") or getattr(context.get("category"), "tournament", None)
    bind_entry_organization_tournament(entry, tournament)
    parts = entry.display_organization_parts

    return mark_safe("".join(organization_part_html(context, part) for part in parts))


@register.simple_tag(takes_context=True)
def show_session_controls(context):
    """Keep operator identity and logout forms off publicly cached pages."""
    request = context.get("request")
    if not getattr(getattr(request, "user", None), "is_authenticated", False):
        return False
    match = getattr(request, "resolver_match", None)
    return getattr(getattr(match, "func", None), "login_required", True) is not False


@register.simple_tag(takes_context=True)
def organization_warnings_enabled(context):
    """未登録の注意はログイン済みの運営画面だけに出す。"""
    request = context.get("request")
    if not getattr(getattr(request, "user", None), "is_authenticated", False):
        return False
    match = getattr(request, "resolver_match", None)
    name = getattr(match, "url_name", "") or ""
    return not (name.startswith("public_") or "print" in name or "score_sheet" in name)


@register.simple_tag(takes_context=True)
def organization_part_html(context, part, svg=False):
    text = escape(part["text"])
    missing = part.get("abbreviation_missing") and organization_warnings_enabled(context)
    changed = part.get("changed", False)
    if svg:
        if missing:
            color = "red" if changed else "#996515"
            return mark_safe(f'<tspan fill="{color}" class="organization-abbreviation-missing">'
                             f'<title>略称登録がありません</title>{text}</tspan>')
        return mark_safe(f'<tspan fill="red">{text}</tspan>') if changed else text
    if missing:
        color = "red" if changed else "#996515"
        return mark_safe(f'<span class="organization-abbreviation-missing" style="color:{color};" '
                         f'title="略称登録がありません">{text}</span>')
    return mark_safe(f'<span style="color:red;">{text}</span>') if changed else text


@register.simple_tag(takes_context=True)
def player_organization_html(context, player):
    return organization_part_html(context, {
        "text": player["organization"],
        "changed": player["organization_changed"],
        "abbreviation_missing": player["organization_abbreviation_missing"],
    })


@register.simple_tag(takes_context=True)
def current_day_change_session(context):
    """Operator HTML only; standalone public/print templates need no extra context."""
    from core.services.day_change_session import active_session
    tournament = context.get("tournament")
    request = context.get("request")
    name = getattr(getattr(request, "resolver_match", None), "url_name", "") or ""
    if not tournament or name.startswith("public_") or "print" in name or "score_sheet" in name:
        return None
    cache = getattr(request, "_day_change_template_sessions", {})
    if tournament.pk not in cache:
        cache[tournament.pk] = active_session(tournament)
        if request is not None:
            request._day_change_template_sessions = cache
    return cache[tournament.pk]


@register.filter
def day_change_actor(user):
    return (user.get_full_name() or user.get_username()) if user else "担当者不明"


@register.simple_tag(takes_context=True)
def owner_admin_navigation(context):
    from core.admin_menu import owner_navigation
    return owner_navigation(context)

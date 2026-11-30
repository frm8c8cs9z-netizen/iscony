"""Tournament palette and category colors shared by administration and the map."""
from django.core.exceptions import ValidationError
from django.db import transaction
from ..models import Category, Tournament, TournamentColor

DEFAULT_COLORS = ("#f8c8c8", "#ffe0a8", "#fff3a0", "#c8ebc0", "#b8e4f0", "#c4d4f8", "#dccbf5", "#f5c8e6")


def get_tournament_palette(tournament):
    using = tournament._state.db or "default"
    with transaction.atomic(using=using):
        Tournament.objects.using(using).select_for_update().get(pk=tournament.pk)
        colors = list(TournamentColor.objects.using(using).filter(tournament=tournament))
        if not colors:
            colors = TournamentColor.objects.using(using).bulk_create([
                TournamentColor(tournament=tournament, color=color, display_order=i)
                for i, color in enumerate(DEFAULT_COLORS)])
        return colors


def category_color_rows(tournament, *, read_only=False):
    if read_only:
        palette = list(tournament.colors.all()) or [TournamentColor(color=color) for color in DEFAULT_COLORS]
    else:
        palette = get_tournament_palette(tournament)
    categories = Category.objects.filter(tournament=tournament).select_related("color").order_by("display_order", "id")
    for i, category in enumerate(categories):
        category.automatic_color = palette[i % len(palette)].color
        category.current_color = category.color.color if category.color_id else category.automatic_color
    return list(categories)


def delete_palette_color(tournament, color_id):
    using = tournament._state.db or "default"
    with transaction.atomic(using=using):
        palette = get_tournament_palette(tournament)
        color = next((c for c in palette if c.pk == color_id), None)
        if color is None:
            raise ValidationError("この大会の色を選んでください。")
        if len(palette) == 1:
            raise ValidationError("最後の1色は削除できません。先に別の色を追加してください。")
        color.delete()

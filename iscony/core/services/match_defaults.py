"""新規試合のゲーム数。星取方式では対戦数を使う。"""
from ..models import Category


def default_match_games(category):
    if category is None:
        return 7
    if category.scoring_mode == Category.SCORING_MODE_STAR:
        return 3
    return category.tournament.default_match_games

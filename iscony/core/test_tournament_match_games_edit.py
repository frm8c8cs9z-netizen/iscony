"""試合ごとの編集画面でのゲーム数(対戦数)の確認。"""
from django.test import TestCase

from .forms import TournamentMatchEditForm
from .models import Category, Stage, Tournament, TournamentMatch
from .services import create_tournament_stage_bracket, generate_tournament_bracket_matches


class TournamentMatchGamesEditTests(TestCase):
    def setUp(self):
        self.tournament = Tournament.objects.create(code="GAMES", name="ゲーム数テスト")
        self.category = Category.objects.create(tournament=self.tournament, name="一般")
        self.star = Category.objects.create(
            tournament=self.tournament, name="団体", scoring_mode=Category.SCORING_MODE_STAR,
        )

    def match_for(self, category):
        stage = Stage.objects.create(category=category, name="本戦", stage_type="tournament")
        bracket = create_tournament_stage_bracket(stage, 4)
        generate_tournament_bracket_matches(bracket, 7 if category == self.category else 3)
        return bracket.tournamentmatch_set.filter(pair1__isnull=False, pair2__isnull=False).first()

    def form(self, match, games, **extra):
        data = {"pair1": match.pair1_id, "pair2": match.pair2_id, "match_games": games}
        data.update(extra)
        return TournamentMatchEditForm(data, instance=match, category=match.bracket.category)

    def test_individual_accepts_odd_3_to_9(self):
        match = self.match_for(self.category)
        for games in [3, 5, 9]:
            form = self.form(match, games)
            self.assertTrue(form.is_valid(), (games, form.errors))

    def test_individual_rejects_out_of_range_or_even(self):
        match = self.match_for(self.category)
        for games in [0, -1, 1, 6, 11]:
            form = self.form(match, games)
            self.assertFalse(form.is_valid(), games)
            self.assertIn("ゲーム数は3〜9の奇数で入力してください。", form.errors["match_games"])

    def test_star_accepts_odd_and_rejects_even_or_zero(self):
        match = self.match_for(self.star)
        for games in [1, 5, 11]:
            form = self.form(match, games)
            self.assertTrue(form.is_valid(), (games, form.errors))
        for games in [0, 2, 4]:
            form = self.form(match, games)
            self.assertFalse(form.is_valid(), games)
            self.assertIn("対戦数は奇数で入力してください(過半数で勝敗が決まるため)。",
                          form.errors["match_games"])

    def test_match_with_result_cannot_change_games(self):
        match = self.match_for(self.category)
        TournamentMatch.objects.filter(pk=match.pk).update(pair1_games=4, pair2_games=2, winner=match.pair1)
        match.refresh_from_db()
        form = self.form(match, 5, winner=match.pair1_id)
        self.assertFalse(form.is_valid())
        self.assertIn("結果が入力済みのためゲーム数を変更できません。", form.errors["match_games"])

    def test_retired_match_cannot_change_games(self):
        match = self.match_for(self.category)
        TournamentMatch.objects.filter(pk=match.pk).update(result_type=TournamentMatch.RESULT_RETIREMENT)
        match.refresh_from_db()
        form = self.form(match, 5)
        self.assertFalse(form.is_valid())
        self.assertIn("結果が入力済みのためゲーム数を変更できません。", form.errors["match_games"])

    def test_match_with_result_can_edit_other_fields_when_games_unchanged(self):
        match = self.match_for(self.category)
        TournamentMatch.objects.filter(pk=match.pk).update(pair1_games=4, pair2_games=2, winner=match.pair1)
        match.refresh_from_db()
        form = self.form(match, 7, winner=match.pair1_id, match_label="決勝")
        self.assertTrue(form.is_valid(), form.errors)
        form.save()
        match.refresh_from_db()
        self.assertEqual((match.match_label, match.match_games), ("決勝", 7))

    def test_unchanged_legacy_value_is_not_rechecked(self):
        match = self.match_for(self.category)
        TournamentMatch.objects.filter(pk=match.pk).update(match_games=6)
        match.refresh_from_db()
        form = self.form(match, 6, match_label="旧データ")
        self.assertTrue(form.is_valid(), form.errors)

    def test_unplayed_match_can_change_games_and_saves(self):
        match = self.match_for(self.category)
        form = self.form(match, 5)
        self.assertTrue(form.is_valid(), form.errors)
        form.save()
        match.refresh_from_db()
        self.assertEqual(match.match_games, 5)

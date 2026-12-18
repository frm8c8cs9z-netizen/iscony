"""進行表CSVのゲーム数を、テストDBで両競技方式について検証する。"""
from django.test import TestCase

from . import default_match_games_tests as fixtures
from .models import Category, RoundRobinMatch, Schedule, Tournament, TournamentMatch


class ScheduleCsvMatchGamesTests(TestCase):
    # 既存のCSVテストと同じ初期データ・アップロード方法を使う。
    upload = fixtures.DefaultMatchGamesTests.upload
    slots = fixtures.DefaultMatchGamesTests.slots

    def setUp(self):
        self.tournament = Tournament.objects.create(code="SCHEDGAMES", name="ゲーム数")
        self.category = Category.objects.create(tournament=self.tournament, name="一般")
        self.assertEqual(self.slots().status_code, 302)

    def schedule(self, games):
        return self.upload("schedule", [
            "category", "stage", "stage_type", "group", "bracket", "court",
            "order", "slot1_code", "slot2_code", "match_code", "match_games",
        ], [
            ["一般", "予選", "L", "A", "", "A", 1, "1", "2", "", games[0]],
            ["一般", "本戦", "T", "", "本戦", "A", 2, "", "", "M1", games[1]],
        ])

    def assert_games(self, value):
        for model in (RoundRobinMatch, TournamentMatch):
            self.assertEqual(list(model.objects.values_list("match_games", flat=True)), [value])

    def state(self):
        return [list(model.objects.order_by("pk").values()) for model in (
            Schedule, RoundRobinMatch, TournamentMatch,
        )]

    def test_valid_values(self):
        for mode, values in ((self.category.scoring_mode, (3, 5, 7, 9)),
                             (Category.SCORING_MODE_STAR, (1, 3, 5, 11))):
            self.category.scoring_mode = mode
            self.category.save()
            for value in values:
                with self.subTest(mode=mode, value=value):
                    self.assertEqual(self.schedule([value, value]).status_code, 302)
                    self.assert_games(value)
                    self.assertEqual(Schedule.objects.count(), 2)

    def test_invalid_row_prevents_all_changes(self):
        for mode, invalid, message in (
            (self.category.scoring_mode, (1, 6, 11), "ゲーム数は3〜9の奇数で入力してください。"),
            (Category.SCORING_MODE_STAR, (2, 4),
             "対戦数は奇数で入力してください(過半数で勝敗が決まるため)。"),
        ):
            self.category.scoring_mode = mode
            self.category.save()
            for index in (0, 1):
                for value in invalid:
                    for existing in (False, True):
                        with self.subTest(mode=mode, index=index, value=value, existing=existing):
                            Schedule.objects.all().delete()
                            if existing:
                                self.assertEqual(self.schedule([7, 7]).status_code, 302)
                            before = self.state()
                            games = [3, 3]
                            games[index] = value
                            response = self.schedule(games)
                            self.assertContains(response, f"{index + 2}行目: {message}")
                            self.assertEqual(self.state(), before)

    def test_blank_and_unchanged_legacy_value(self):
        for mode in (self.category.scoring_mode, Category.SCORING_MODE_STAR):
            self.category.scoring_mode = mode
            self.category.save()
            for model in (RoundRobinMatch, TournamentMatch):
                model.objects.update(match_games=6)
            for value in ("", 6):
                with self.subTest(mode=mode, value=value):
                    self.assertEqual(self.schedule([value, value]).status_code, 302)
                    self.assert_games(6)

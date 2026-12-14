"""大会の基本ゲーム数とCSVの指定範囲をテストDBで検証する。"""
import csv
import io
from unittest.mock import patch

from django.apps import apps
from django.contrib import admin
from django.contrib.auth.models import AnonymousUser
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import RequestFactory, TestCase
from django.urls import reverse

from .form_defs.setup import TournamentSettingsForm
from .models import (
    Category, Group, LeagueEntry, RoundRobinMatch, Stage, Tournament,
    TournamentMatch,
)
from .services import day_addition
from .services.match_defaults import default_match_games
from .views.day_addition import AdditionForm


class DefaultMatchGamesTests(TestCase):
    def setUp(self):
        self.tournament = Tournament.objects.create(
            code="DEFAULTGAMES", name="基本ゲーム数", default_match_games=5,
        )
        self.category = Category.objects.create(
            tournament=self.tournament, name="一般",
        )

    def upload(self, kind, headers, rows):
        out = io.StringIO()
        writer = csv.writer(out)
        writer.writerow(headers)
        writer.writerows(rows)
        return self.client.post(
            reverse("import_" + kind, args=[self.tournament.code]),
            {"file": SimpleUploadedFile(
                "data.csv", out.getvalue().encode("utf-8-sig"),
                content_type="text/csv",
            )},
        )

    def slots(self, games_header=None, games=("", "", "", "")):
        headers = [
            "category", "stage", "stage_type", "group", "bracket",
            "slot_label", "display_order",
        ]
        rows = [
            ["一般", "予選", "L", "A", "", "1", 1],
            ["一般", "予選", "L", "A", "", "2", 2],
            ["一般", "本戦", "T", "", "本戦", "1", 1],
            ["一般", "本戦", "T", "", "本戦", "2", 2],
        ]
        if games_header:
            headers.append(games_header)
            rows = [row + [value] for row, value in zip(rows, games)]
        return self.upload("stage_slots", headers, rows)

    def assert_games(self, expected):
        for model in (RoundRobinMatch, TournamentMatch):
            with self.subTest(model=model.__name__):
                self.assertTrue(model.objects.exists())
                self.assertEqual(
                    set(model.objects.values_list("match_games", flat=True)),
                    {expected},
                )

    def db_state(self):
        return {
            model._meta.label: list(model.objects.order_by("pk").values())
            for model in apps.get_app_config("core").get_models()
        }

    def test_stage_slots_use_tournament_default_and_accept_blank_legacy_column(self):
        for header in (None, "match_games", "ゲーム数"):
            with self.subTest(header=header):
                self.assertEqual(self.slots(header).status_code, 302)
                self.assert_games(5)

    def test_stage_slots_star_categories_use_three(self):
        self.category.scoring_mode = Category.SCORING_MODE_STAR
        self.category.save()
        self.assertEqual(self.slots().status_code, 302)
        self.assert_games(3)

    def test_stage_slots_reject_each_supplied_value_before_any_database_change(self):
        self.assertEqual(self.slots().status_code, 302)
        before = self.db_state()
        for header in ("match_games", "ゲーム数"):
            with self.subTest(header=header):
                response = self.slots(header, ("", "5", "bad", "0"))
                self.assertEqual(response.status_code, 200)
                for row in (3, 4, 5):
                    self.assertContains(
                        response,
                        f"{row}行目: {header}はStage枠CSVでは指定できません。"
                        "試合ごとのゲーム数は進行表CSVで指定してください"
                        "(基本のゲーム数は大会の設定で変えられます)。",
                    )
                self.assertEqual(self.db_state(), before)

    def test_stage_form_defaults_and_blank_creation_for_both_formats(self):
        for mode, expected in (("games", 5), (Category.SCORING_MODE_STAR, 3)):
            if mode != "games":
                self.category.scoring_mode = mode
                self.category.save()
            for stage_type in (Stage.TYPE_LEAGUE, Stage.TYPE_TOURNAMENT):
                for supplied in ("", str(expected)):
                    with self.subTest(mode=mode, stage_type=stage_type, supplied=supplied):
                        url = reverse("add_stage", args=[
                            self.tournament.code, self.category.pk,
                        ])
                        page = self.client.get(url)
                        self.assertEqual(
                            page.context["slot_form"]["match_games"].value(), expected,
                        )
                        self.assertContains(page, f'name="match_games" value="{expected}"')
                        name = f"{mode}-{stage_type}-{supplied}"
                        response = self.client.post(url, {
                            "name": name, "stage_type": stage_type, "display_order": 1,
                            "pair_count": 4, "group_count": 1,
                            "match_games": supplied, "advancement_mode": "direct",
                        })
                        self.assertEqual(response.status_code, 302)
                        stage = Stage.objects.get(category=self.category, name=name)
                        matches = (
                            RoundRobinMatch.objects.filter(group__stage=stage)
                            if stage_type == Stage.TYPE_LEAGUE else
                            TournamentMatch.objects.filter(bracket__stage=stage)
                        )
                        self.assertTrue(matches.exists())
                        self.assertEqual(
                            set(matches.values_list("match_games", flat=True)), {expected},
                        )

    def test_empty_stage_edit_initial_uses_category_default(self):
        for mode, expected in (("games", 5), (Category.SCORING_MODE_STAR, 3)):
            if mode != "games":
                self.category.scoring_mode = mode
                self.category.save()
            for stage_type in (Stage.TYPE_LEAGUE, Stage.TYPE_TOURNAMENT):
                with self.subTest(mode=mode, stage_type=stage_type):
                    stage = Stage.objects.create(
                        category=self.category, name=mode + stage_type, stage_type=stage_type,
                    )
                    response = self.client.get(reverse("edit_stage", args=[
                        self.tournament.code, self.category.pk, stage.pk,
                    ]))
                    self.assertEqual(response.context["slot_form"]["match_games"].value(), expected)

    def test_schedule_blank_preserves_games_without_saving_matches(self):
        self.assertEqual(self.slots().status_code, 302)
        headers = [
            "category", "stage", "stage_type", "group", "bracket", "court",
            "order", "slot1_code", "slot2_code", "match_code", "match_games",
        ]
        rows = [
            ["一般", "予選", "L", "A", "", "A", 1, "1", "2", "", ""],
            ["一般", "本戦", "T", "", "本戦", "A", 2, "", "", "M1", ""],
        ]
        with patch.object(RoundRobinMatch, "save", autospec=True) as league_save, \
                patch.object(TournamentMatch, "save", autospec=True) as tournament_save:
            response = self.upload("schedule", headers, rows)
        self.assertEqual(response.status_code, 302)
        league_save.assert_not_called()
        tournament_save.assert_not_called()
        self.assert_games(5)
        # Explicit per-match values continue to override both formats.
        for games in (9, 5):
            rows[0][-1] = rows[1][-1] = games
            self.assertEqual(self.upload("schedule", headers, rows).status_code, 302)
            self.assert_games(games)

    def test_schedule_blank_retains_legacy_match_key_assignment(self):
        self.assertEqual(self.slots().status_code, 302)
        RoundRobinMatch.objects.update(match_key="")
        response = self.upload("schedule", [
            "category", "stage", "group", "court", "order",
            "slot1_code", "slot2_code", "match_games",
        ], [["一般", "予選", "A", "A", 1, "1", "2", ""]])
        self.assertEqual(response.status_code, 302)
        match = RoundRobinMatch.objects.get()
        self.assertTrue(match.match_key)
        self.assertEqual(match.match_games, 5)

    def test_settings_save_and_reject_even_or_out_of_range_games(self):
        url = reverse("tournament_settings", args=[self.tournament.code])
        page = self.client.get(url)
        self.assertContains(page, "基本ゲーム数")
        self.assertContains(page, TournamentSettingsForm._meta.help_texts["default_match_games"])
        data = {
            name: page.context["form"][name].value() or ""
            for name in page.context["form"].fields
        }
        self.assertEqual(self.slots().status_code, 302)
        for games in (3, 5, 7, 9):
            with self.subTest(games=games):
                data["default_match_games"] = games
                self.assertEqual(self.client.post(url, data).status_code, 302)
                self.tournament.refresh_from_db()
                self.assertEqual(self.tournament.default_match_games, games)
                self.assert_games(5)  # Settings never rewrite existing matches.
        for games in (0, 1, 2, 4, 6, 8, 10, 11, -1, "", "abc"):
            with self.subTest(games=games):
                data["default_match_games"] = games
                response = self.client.post(url, data)
                self.assertEqual(response.status_code, 200)
                self.assertIn("default_match_games", response.context["form"].errors)
                self.tournament.refresh_from_db()
                self.assertEqual(self.tournament.default_match_games, 9)

    def test_backup_restores_setting_and_legacy_backup_defaults_to_seven(self):
        from .services.backups import create_tournament_backup, restore_tournament_backup

        backup = create_tournament_backup(self.tournament, label="基本ゲーム数")
        Tournament.objects.filter(pk=self.tournament.pk).update(default_match_games=9)
        restore_tournament_backup(backup)
        self.tournament.refresh_from_db()
        self.assertEqual(self.tournament.default_match_games, 5)

        backup.schema_version = "0076_alter_participant_player2_name"
        for item in backup.payload:
            if item["model"] == "core.tournament":
                item["fields"].pop("default_match_games")
        backup.save()
        restore_tournament_backup(backup)
        self.tournament.refresh_from_db()
        self.assertEqual(self.tournament.default_match_games, 7)

    def test_admin_includes_setting_and_none_category_falls_back_to_seven(self):
        request = RequestFactory().get("/admin/")
        request.user = AnonymousUser()
        self.assertIn(
            "default_match_games", admin.site._registry[Tournament].get_form(request).base_fields,
        )
        self.assertEqual(default_match_games(None), 7)

    def test_day_addition_and_move_with_no_existing_matches_use_category_default(self):
        from .testing import enable_day_changes
        enable_day_changes(self.tournament)
        for mode, expected in (("games", 5), (Category.SCORING_MODE_STAR, 3)):
            if mode != "games":
                self.category.scoring_mode = mode
                self.category.save()
            stage = Stage.objects.create(
                category=self.category, name=mode, stage_type=Stage.TYPE_LEAGUE,
            )
            groups = [
                Group.objects.create(category=self.category, stage=stage, name=name)
                for name in ("A", "B")
            ]
            for group in groups:
                LeagueEntry.objects.create(
                    category=self.category, group=group, pair_code=group.name, display_order=1,
                )
            form = AdditionForm(
                {"player1_name": "追加", "group": groups[0].pk},
                stage=stage,
            )
            self.assertTrue(form.is_valid(), form.errors)
            expected_summary = day_addition.summary(day_addition.preview(stage, [form]))
            entries, _ = day_addition.add(stage, [form], expected_summary)
            matches = RoundRobinMatch.objects.filter(group__stage=stage)
            self.assertEqual(list(matches.values_list("match_games", flat=True)), [expected])
            # Recreate the no-match condition before moving to the other group.
            matches.delete()
            day_addition.move(stage, entries[0].pk, groups[1].pk)
            self.assertEqual(list(matches.values_list("match_games", flat=True)), [expected])

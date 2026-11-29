"""Palette ownership, backup compatibility and the headquarters overview."""
import importlib
from copy import deepcopy
from django.apps import apps
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import connection
from django.test import TestCase, override_settings
from django.urls import reverse
from .models import (
    Category, Court, Group, LeagueEntry, Participant, RoundRobinMatch, Schedule,
    ScheduleBlock, Stage, Tournament, TournamentBracket, TournamentColor,
    TournamentEntry, TournamentMatch,
)
from .services.category_colors import (DEFAULT_COLORS, category_color_rows,
                                       delete_palette_color, get_tournament_palette)
from .services.backups import create_tournament_backup, restore_tournament_backup, revive_tournament_from_backup
from .services.operations import clone_tournament_without_results


class PaletteTests(TestCase):
    def setUp(self):
        self.tournament = Tournament.objects.create(name="色管理大会", code="COLORS")
        self.user = get_user_model().objects.create_user(username="colors")
        self.client.force_login(self.user)

    @override_settings(ISCONY_LOGIN_REQUIRED=True)
    def test_category_management_uses_existing_login_policy(self):
        self.client.logout()
        response = self.client.get(reverse("category_management", args=[self.tournament.code]))
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("login"), response.url)

    def test_creation_fallback_and_data_migration(self):
        self.assertEqual([c.color for c in get_tournament_palette(self.tournament)], list(DEFAULT_COLORS))
        self.tournament.colors.all().delete()
        palette = get_tournament_palette(self.tournament)
        self.assertEqual([c.color for c in palette], list(DEFAULT_COLORS))
        self.assertEqual([c.pk for c in get_tournament_palette(self.tournament)], [c.pk for c in palette])
        self.tournament.colors.all().delete()
        migration = importlib.import_module("core.migrations.0070_tournamentcolor_category_color")
        with connection.schema_editor() as editor:
            migration.seed_existing_tournaments(apps, editor)
            migration.seed_existing_tournaments(apps, editor)
        self.assertEqual(list(self.tournament.colors.values_list("color", flat=True)), list(DEFAULT_COLORS))

    def test_position_wrap_explicit_delete_and_last_color(self):
        palette = get_tournament_palette(self.tournament)
        cats = [Category.objects.create(tournament=self.tournament, name=f"C{i}", display_order=i) for i in range(10)]
        cats[0].color = palette[4]
        cats[0].save()
        rows = category_color_rows(self.tournament)
        self.assertEqual(rows[0].current_color, DEFAULT_COLORS[4])
        self.assertEqual(rows[1].current_color, DEFAULT_COLORS[1])
        self.assertEqual(rows[8].current_color, DEFAULT_COLORS[0])
        delete_palette_color(self.tournament, palette[4].pk)
        cats[0].refresh_from_db()
        self.assertIsNone(cats[0].color_id)
        for color in get_tournament_palette(self.tournament)[1:]:
            delete_palette_color(self.tournament, color.pk)
        with self.assertRaises(ValidationError):
            delete_palette_color(self.tournament, get_tournament_palette(self.tournament)[0].pk)
        self.assertEqual(self.tournament.colors.count(), 1)
        response = self.client.post(reverse("palette_update", args=[self.tournament.code]),
                                    {"action": "delete", "color_id": self.tournament.colors.first().pk}, follow=True)
        self.assertContains(response, "最後の1色は削除できません。")
        self.assertEqual(self.tournament.colors.count(), 1)

    def test_form_and_palette_actions_are_scoped(self):
        category = Category.objects.create(tournament=self.tournament, name="一般")
        color = get_tournament_palette(self.tournament)[2]
        edit_url = reverse("edit_category", args=[self.tournament.code, category.pk])
        response = self.client.get(edit_url)
        self.assertContains(response, 'type="radio"')
        self.assertContains(response, "自動")
        self.assertContains(response, DEFAULT_COLORS[0])
        data = {"name": category.name, "display_order": 0, "color": color.pk}
        self.assertEqual(self.client.post(edit_url, data).status_code, 302)
        category.refresh_from_db()
        self.assertEqual(category.color_id, color.pk)
        foreign = Tournament.objects.create(name="別大会", code="OTHER-COLOR")
        category.color = foreign.colors.first()
        with self.assertRaises(ValidationError):
            category.full_clean()
        category.refresh_from_db()
        data["color"] = foreign.colors.first().pk
        self.assertEqual(self.client.post(edit_url, data).status_code, 200)
        category.refresh_from_db()
        self.assertEqual(category.color_id, color.pk)
        add = reverse("add_category", args=[self.tournament.code])
        self.assertEqual(self.client.post(add, {"name": "追加", "display_order": 1, "color": color.pk}).status_code, 302)
        self.assertEqual(Category.objects.get(tournament=self.tournament, name="追加").color_id, color.pk)
        url = reverse("palette_update", args=[self.tournament.code])
        self.assertEqual(self.client.get(url).status_code, 405)
        self.client.post(url, {"action": "add", "color": "#abc123"})
        added = self.tournament.colors.last()
        self.assertEqual(added.color, "#abc123")
        self.client.post(url, {"action": "add", "color": "red"})
        self.assertEqual(self.tournament.colors.count(), 9)
        self.client.post(url, {"action": "delete", "color_id": foreign.colors.first().pk})
        self.assertEqual(foreign.colors.count(), 8)
        self.client.post(url, {"action": "delete", "color_id": color.pk})
        category.refresh_from_db()
        self.assertIsNone(category.color_id)
        response = self.client.get(reverse("category_management", args=[self.tournament.code]))
        self.assertContains(response, "色の一覧")
        self.assertContains(response, "自動")
        self.client.logout()
        self.assertEqual(self.client.post(url, {"action": "delete", "color_id": added.pk}).status_code, 302)
        self.assertTrue(TournamentColor.objects.filter(pk=added.pk).exists())

    def test_clone_palette_and_explicit_color(self):
        palette = get_tournament_palette(self.tournament)
        palette[0].color = "#123456"
        palette[0].save()
        category = Category.objects.create(tournament=self.tournament, name="指定", color=palette[0])
        Category.objects.create(tournament=self.tournament, name="自動")
        clone = clone_tournament_without_results(self.tournament, name="色複製", code="COLORCOPY")
        self.assertEqual(list(clone.colors.values_list("color", "display_order")), list(self.tournament.colors.values_list("color", "display_order")))
        copied = Category.objects.get(tournament=clone, name=category.name)
        self.assertNotEqual(copied.color_id, category.color_id)
        self.assertEqual(copied.color.tournament_id, clone.pk)
        self.assertEqual(copied.color.color, "#123456")
        self.assertIsNone(Category.objects.get(tournament=clone, name="自動").color_id)

    def test_backup_restore_and_legacy_palette_fallback(self):
        color = get_tournament_palette(self.tournament)[3]
        category = Category.objects.create(tournament=self.tournament, name="復元", color=color)
        backup = create_tournament_backup(self.tournament, label="色保存")
        legacy_payload = deepcopy(backup.payload)
        category.color = None
        category.save()
        color.color = "#000000"
        color.save()
        restore_tournament_backup(backup)
        category.refresh_from_db()
        self.assertEqual(category.color.color, DEFAULT_COLORS[3])
        backup.payload = [item for item in legacy_payload if item["model"] != "core.tournamentcolor"]
        for item in backup.payload:
            if item["model"] == "core.category":
                item["fields"].pop("color", None)
        backup.schema_version = "0069_tournament_league_score_color_default_none"
        backup.save()
        restore_tournament_backup(backup)
        category.refresh_from_db()
        self.assertIsNone(category.color_id)
        self.assertEqual(self.tournament.colors.count(), 0)
        self.assertEqual(len(get_tournament_palette(self.tournament)), 8)

    def test_backup_revive(self):
        color = get_tournament_palette(self.tournament)[1]
        category = Category.objects.create(tournament=self.tournament, name="再作成", color=color)
        backup = create_tournament_backup(self.tournament, label="再作成")
        self.tournament.delete()
        backup.refresh_from_db()
        revive_tournament_from_backup(backup)
        category = Category.objects.get(pk=category.pk)
        self.assertEqual(category.color.color, DEFAULT_COLORS[1])
        self.assertEqual(category.tournament.colors.count(), 8)


class ProgressMapTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = get_user_model().objects.create_user(username="map-operator")
        cls.tournament = Tournament.objects.create(name="進行マップ大会", code="PROGRESSMAP")
        cls.category = Category.objects.create(tournament=cls.tournament, name="一般男子")
        league_stage = Stage.objects.create(category=cls.category, name="予選", stage_type="league")
        group = Group.objects.create(category=cls.category, stage=league_stage, name="Aリーグ")
        entries = []
        for i in range(1, 3):
            participant = Participant.objects.create(category=cls.category, entry_code=f"P{i}", player1_name=f"選手{i}")
            entries.append(LeagueEntry.objects.create(category=cls.category, group=group, participant=participant, pair_code=f"P{i}", display_order=i))
        cls.c3 = Court.objects.create(tournament=cls.tournament, name="3コート", display_order=2)
        cls.c2 = Court.objects.create(tournament=cls.tournament, name="2コート", display_order=1)
        cls.c1 = Court.objects.create(tournament=cls.tournament, name="1コート", display_order=1)
        cls.second = ScheduleBlock.objects.create(tournament=cls.tournament, name="2日目", display_order=20)
        cls.first = ScheduleBlock.objects.create(tournament=cls.tournament, name="1日目", display_order=10)
        league_match = RoundRobinMatch.objects.create(group=group, pair1=entries[0], pair2=entries[1])
        cls.current = Schedule.objects.create(court=cls.c2, schedule_block=cls.second, order=6, round_robin_match=league_match)
        Schedule.all_objects.create(court=cls.c1, schedule_block=cls.first, order=1, is_ghost=True, ghost_of=cls.current)
        final_stage = Stage.objects.create(category=cls.category, name="決勝", stage_type="tournament")
        bracket = TournamentBracket.objects.create(category=cls.category, stage=final_stage, name="本戦")
        final_entries = [TournamentEntry.objects.create(bracket=bracket, participant=e.participant, pair_code=f"T{i}", display_order=i) for i, e in enumerate(entries, 1)]
        final = TournamentMatch.objects.create(bracket=bracket, round_number=1, match_number=1, match_code="MAP-FINAL", pair1=final_entries[0], pair2=final_entries[1])
        Schedule.objects.create(court=cls.c2, schedule_block=cls.first, order=1, tournament_match=final, finished=True)
        cls.pending = TournamentMatch.objects.create(bracket=bracket, round_number=2, match_number=2, match_code="MAP-PENDING")
        Schedule.objects.create(court=cls.c2, schedule_block=cls.first, order=3, tournament_match=cls.pending)
        cls.url = reverse("schedule_progress_map", args=[cls.tournament.code])

    def setUp(self):
        self.client.force_login(self.user)

    def test_login_and_default_cells_and_counts(self):
        self.client.logout()
        self.assertEqual(self.client.get(self.url).status_code, 302)
        self.client.force_login(self.user)
        response = self.client.get(self.url)
        self.assertEqual(response.context["selected"]["block"], self.first)
        self.assertEqual(response.context["selected"]["courts"], [self.c1, self.c2])
        self.assertEqual(response.context["total"], 2)
        self.assertEqual(response.context["finished"], 1)
        self.assertContains(response, "MAP-FINAL")
        self.assertContains(response, "✓ ")
        self.assertContains(response, 'class="map-ghost">移動')
        self.assertContains(response, "--category-color:#f8c8c8")
        self.assertNotContains(response, 'data-order="4"')
        self.assertContains(self.client.get(reverse("schedule_view", args=[self.tournament.code])), self.url)

    def test_day_switch_league_label_and_finished_update(self):
        response = self.client.get(self.url, {"block": self.second.pk})
        self.assertContains(response, "P1-P2")
        self.assertNotContains(response, "MAP-FINAL")
        self.assertEqual(response.context["selected"]["courts"], [self.c2])
        self.assertEqual(response.context["total"], 1)
        self.assertEqual(response.context["finished"], 0)
        self.current.finished = True
        self.current.save(update_fields=["finished"])
        response = self.client.get(self.url, {"block": self.second.pk, "fragment": "1"})
        self.assertContains(response, "✓ P1-P2")
        self.assertEqual(response.context["finished"], 1)
        self.assertContains(response, 'class="map-summary"')
        self.assertContains(response, 'class="progress-map"')
        self.assertNotContains(response, "<html")
        self.assertNotContains(response, "map-controls")
        self.assertNotContains(response, "<script")
        self.assertIn("no-store", response.headers["Cache-Control"])

    def test_block_scope_empty_and_explicit_category_color(self):
        foreign = Tournament.objects.create(name="別大会", code="OTHERMAP")
        block = ScheduleBlock.objects.create(tournament=foreign, name="他日程")
        for invalid in (block.pk, "bad", "-1", ""):
            self.assertEqual(self.client.get(self.url, {"block": invalid}).status_code, 404)
        empty = ScheduleBlock.objects.create(tournament=self.tournament, name="未配置")
        self.assertEqual(self.client.get(self.url, {"block": empty.pk}).context["total"], 0)
        color = get_tournament_palette(self.tournament)[5]
        self.category.color = color
        self.category.save()
        self.assertContains(self.client.get(self.url, {"block": self.first.pk}), f"--category-color:{color.color}")
        self.pending.match_code = ""
        self.pending.save(update_fields=["match_code"])
        self.assertContains(self.client.get(self.url, {"block": self.first.pk}), self.pending.match_label)
        self.assertEqual(self.client.get(reverse("schedule_progress_map", args=[foreign.code])).status_code, 200)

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
        final = TournamentMatch.objects.create(bracket=bracket, round_number=1, match_number=1, match_code="MAP-FINAL", match_label="女子A①", pair1=final_entries[0], pair2=final_entries[1])
        Schedule.objects.create(court=cls.c2, schedule_block=cls.first, order=1, tournament_match=final, finished=True)
        cls.pending = TournamentMatch.objects.create(bracket=bracket, round_number=2, match_number=2, match_code="MAP-PENDING")
        Schedule.objects.create(court=cls.c2, schedule_block=cls.first, order=3, tournament_match=cls.pending)
        cls.url = reverse("schedule_progress_map", args=[cls.tournament.code])

    def setUp(self):
        self.client.force_login(self.user)

    def map_urls(self):
        self.tournament.is_public = True
        self.tournament.save(update_fields=["is_public"])
        return [self.url, reverse("schedule_view", args=[self.tournament.code]),
                reverse("public_schedule_view_token", args=[self.tournament.public_token])]

    @override_settings(PUBLIC_VIEW_CACHE_SECONDS=0)
    def test_label_priority_and_wrapping_in_all_maps(self):
        for label, code in [("女子A⑫", "CODE"),
                            ("男子Bブロック準決勝①", "CODE"),
                            ("長" * 50, "CODE"), ("2-3", "CODE"), ("", "T12")]:
            self.pending.match_label, self.pending.match_code = label, code
            self.pending.save(update_fields=["match_label", "match_code"])
            for url in self.map_urls():
                with self.subTest(label=label, url=url):
                    response = self.client.get(url)
                    self.assertContains(response,
                        f'class="map-label" title="{label or code}">{label or code}</span>')
                    self.assertContains(response,
                        'class="map-label" title="女子A①">女子A①</span>')
                    self.assertNotContains(response, "--map-label-size")
                    self.assertNotContains(response, "--map-label-units")
                    self.assertNotContains(response, "✓")

    @override_settings(PUBLIC_VIEW_CACHE_SECONDS=0)
    def test_short_league_label_in_all_maps(self):
        match = self.current.round_robin_match
        for entry, code in [(match.pair1, "22"), (match.pair2, "24")]:
            entry.participant.entry_code = code
            entry.participant.save(update_fields=["entry_code"])
        for url in self.map_urls():
            with self.subTest(url=url):
                self.assertContains(self.client.get(url),
                                    'class="map-label" title="22-24">22-24</span>')

    def operator_map_responses(self):
        for url in (self.url, reverse("schedule_view", args=[self.tournament.code])):
            for params in ({}, {"fragment": "1"}):
                yield self.client.get(url, params)

    def test_direct_umpire_code_in_operator_and_print_maps(self):
        participant = self.current.round_robin_match.pair1.participant
        participant.entry_code = "3A5"
        participant.save(update_fields=["entry_code"])
        self.current.referee_participant = participant
        self.current.save(update_fields=["referee_participant"])
        for response in self.operator_map_responses():
            self.assertTrue(response.context["show_map_umpire"])
            self.assertContains(response, '<wbr><span class="map-umpire-code">(3A5)</span>', count=1)
            self.assertContains(response, 'title="3A5-P2 審判 3A5"')
            if response.context["interactive_map"]:
                self.assertContains(response, 'data-map-umpire-code="3A5"', count=1)

    @override_settings(PUBLIC_VIEW_CACHE_SECONDS=0)
    def test_public_and_extra_picker_hide_umpire(self):
        from unittest.mock import patch
        participant = self.current.round_robin_match.pair1.participant
        self.current.referee_participant = participant
        self.current.save(update_fields=["referee_participant"])
        public_url = self.map_urls()[2]
        response = self.client.get(public_url)
        self.assertFalse(response.context["show_map_umpire"])
        self.assertNotContains(response, 'class="map-umpire-code"')
        self.assertContains(response, participant.short_name)
        group = self.current.round_robin_match.group
        with patch("core.views.dashboard._attach_resolved_referee_participants") as attach:
            response = self.client.get(reverse("add_extra_round_robin_match", args=[group.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, 'class="map-umpire-code"')
        attach.assert_not_called()

    def test_result_umpire_uses_participant_entry_code_and_waits_for_result(self):
        source = TournamentMatch.objects.get(match_code="MAP-FINAL")
        self.current.referee_source_type = "tournament_result"
        self.current.referee_source_match = source
        self.current.referee_source_result = "winner"
        self.current.save()
        for response in self.operator_map_responses():
            self.assertNotContains(response, 'class="map-umpire-code"')
        source.winner = source.pair1
        source.save(update_fields=["winner"])
        for response in self.operator_map_responses():
            self.assertContains(response, '<span class="map-umpire-code">(P1)</span>', count=1)
            self.assertNotContains(response, '(T1)</span>')
        self.current.referee_source_result = "loser"
        self.current.save(update_fields=["referee_source_result"])
        for response in self.operator_map_responses():
            self.assertContains(response, '<span class="map-umpire-code">(P2)</span>', count=1)

    def test_note_ghost_and_empty_entry_code_are_hidden(self):
        participant = self.current.round_robin_match.pair1.participant
        ghost = Schedule.all_objects.get(is_ghost=True)
        ghost.referee_participant = participant
        ghost.save(update_fields=["referee_participant"])
        self.current.referee_note = "本部担当"
        self.current.save(update_fields=["referee_note"])
        for response in self.operator_map_responses():
            self.assertNotContains(response, 'class="map-umpire-code"')
        participant.entry_code = ""
        participant.save(update_fields=["entry_code"])
        self.current.referee_participant = participant
        self.current.save(update_fields=["referee_participant"])
        for response in self.operator_map_responses():
            self.assertNotContains(response, 'class="map-umpire-code"')

    def test_code_preparation_adds_no_queries_and_public_flag_is_reusable(self):
        from django.test import RequestFactory
        from unittest.mock import patch
        from .views.dashboard import _schedule_block_tables, _attach_resolved_referee_participants
        from .views.progress_map import build_schedule_map_context
        from .services.category_colors import category_color_rows
        participant = self.current.round_robin_match.pair1.participant
        self.current.referee_participant = participant
        self.current.save(update_fields=["referee_participant"])
        source = TournamentMatch.objects.get(match_code="MAP-FINAL")
        source.winner = source.pair1
        source.save(update_fields=["winner"])
        Schedule.objects.filter(tournament_match=self.pending).update(
            referee_source_type="tournament_result", referee_source_match=source,
            referee_source_result="winner")
        tables = _schedule_block_tables(self.tournament, append_slots=True)
        with self.assertNumQueries(0):
            _attach_resolved_referee_participants(tables)
        categories = category_color_rows(self.tournament, read_only=True)
        with patch("core.views.progress_map.category_color_rows", return_value=categories):
            with self.assertNumQueries(0):
                context = build_schedule_map_context(RequestFactory().get("/"), self.tournament,
                    block_tables=tables, show_map_umpire=True)
        self.assertTrue(context["show_map_umpire"])
        self.assertEqual(self._map_schedule(context, self.current.pk).map_umpire_code, "P1")
        public_tables = _schedule_block_tables(self.tournament, append_slots=False)
        with patch("core.views.dashboard._attach_resolved_referee_participants") as attach:
            build_schedule_map_context(RequestFactory().get("/"), self.tournament,
                block_tables=public_tables, public_map=True)
        attach.assert_not_called()
        context = build_schedule_map_context(RequestFactory().get("/"), self.tournament,
            block_tables=public_tables, public_map=True, show_map_umpire=True)
        self.assertEqual(self._map_schedule(context, self.current.pk).map_umpire_code, "P1")

    @staticmethod
    def _map_schedule(context, pk):
        return next(cell["schedule"] for band in context["bands"] for row in band["rows"]
                    for cell in row["cells"] if cell["schedule"] and cell["schedule"].pk == pk)

    def test_league_rank_and_unassigned_result_slot(self):
        from .models import GroupRanking
        match = self.current.round_robin_match
        self.current.referee_source_type = "league_rank"
        self.current.referee_source_group = match.group
        self.current.referee_source_rank = 1
        self.current.save()
        GroupRanking.objects.create(group=match.group, pair=match.pair1, rank=1)
        for response in self.operator_map_responses():
            self.assertNotContains(response, 'class="map-umpire-code"')
        match.pair1_games, match.pair2_games = 4, 0
        match.save(update_fields=["pair1_games", "pair2_games"])
        for response in self.operator_map_responses():
            self.assertContains(response, '<span class="map-umpire-code">(P1)</span>', count=1)
        match.pair1.participant = None
        match.pair1.save(update_fields=["participant"])
        for response in self.operator_map_responses():
            self.assertNotContains(response, 'class="map-umpire-code"')

    def test_browser_umpire_wrap_and_headquarters_accessible_name(self):
        from pathlib import Path
        from urllib.parse import urlsplit
        from playwright.sync_api import sync_playwright
        schedule = Schedule.objects.get(tournament_match=self.pending)
        schedule.referee_participant = self.current.round_robin_match.pair1.participant
        schedule.save(update_fields=["referee_participant"])
        self.pending.match_label = "ABCDEFGHIJKLM" * 3
        self.pending.save(update_fields=["match_label"])
        static = Path(__file__).parent / "static"
        pages = [(url, self.client.get(url).content.decode()) for url in
                 (self.url, reverse("schedule_view", args=[self.tournament.code]))]
        with sync_playwright() as pw, pw.chromium.launch() as browser:
            for url, html in pages:
                page = browser.new_page()
                errors = []
                page.on("pageerror", lambda error: errors.append(str(error)))

                def serve(route):
                    path = urlsplit(route.request.url).path
                    if path.startswith("/static/"):
                        route.fulfill(path=str(static / path.removeprefix("/static/")))
                    else:
                        route.fulfill(body=html, content_type="text/html")

                page.route("**/*", serve)
                page.goto("http://map.test/")
                label = page.locator('.map-label').filter(has=page.locator('.map-umpire-code')).first
                label.wait_for(state="visible")
                dimensions = label.evaluate("""e => {
                    const code = e.querySelector('.map-umpire-code');
                    const range = document.createRange();
                    range.selectNodeContents(code);
                    return {rects: range.getClientRects().length,
                        codeTop:code.getBoundingClientRect().top, labelTop:e.getBoundingClientRect().top,
                        codeFont:getComputedStyle(code).fontSize, labelFont:getComputedStyle(e).fontSize,
                        width:e.closest('td').getBoundingClientRect().width};
                }""")
                self.assertEqual(dimensions["rects"], 1)
                self.assertGreater(dimensions["codeTop"], dimensions["labelTop"], (url, dimensions))
                self.assertEqual(dimensions["codeFont"], dimensions["labelFont"])
                if url == self.url:
                    self.assertAlmostEqual(dimensions["width"], 72, delta=0.1)
                if url != self.url:
                    cell = label.locator("xpath=ancestor::td")
                    self.assertIn("審判 P1", cell.get_attribute("aria-label"))
                baseline_width = label.evaluate("e => {e.querySelector('.map-umpire-code').remove(); return e.closest('td').getBoundingClientRect().width;}")
                self.assertAlmostEqual(dimensions["width"], baseline_width, delta=0.1)
                self.assertEqual(errors, [])
                page.close()

    def test_map_width_and_print_controls(self):
        urls = self.map_urls()
        for index, url in enumerate(urls):
            response = self.client.get(url)
            if index < 2:
                self.assertContains(response, 'id="map-col-width"')
                self.assertContains(response, f'data-tournament-id="{self.tournament.pk}"')
                self.assertContains(response, 'min="58" max="140" step="2" value="72"')
            else:
                self.assertNotContains(response, 'id="map-col-width"')
            if index == 0:
                self.assertContains(response, 'id="map-min-font"')
                self.assertContains(response, 'id="map-print-result"')
            else:
                self.assertNotContains(response, 'id="map-min-font"')

    def test_shared_layout_has_no_label_shrinking(self):
        from pathlib import Path
        root = Path(__file__).parent / "static/core"
        for name in ("schedule_progress_map", "schedule_headquarters_map", "public_schedule_map", "schedule_map_layout"):
            css = (root / f"{name}.css").read_text()
            for marker in ("--map-label-units", "container-type", "cqi"):
                self.assertNotIn(marker, css)
        css = (root / "schedule_map_layout.css").read_text()
        self.assertIn("overflow-wrap:anywhere", css)
        self.assertIn("font-size:12.5px", css)

    def test_browser_wrapping_storage_and_print_width(self):
        from pathlib import Path
        from urllib.parse import urlsplit
        from playwright.sync_api import sync_playwright

        self.pending.match_label = "男子Bブロック準決勝①"
        self.pending.save(update_fields=["match_label"])
        html = self.client.get(self.url, {"view": "block", "block": self.first.pk}).content.decode()
        static = Path(__file__).parent / "static"
        with sync_playwright() as pw, pw.chromium.launch() as browser:
            page = browser.new_page()
            errors = []
            page.on("pageerror", lambda error: errors.append(str(error)))

            def serve(route):
                path = urlsplit(route.request.url).path
                if path.startswith("/static/"):
                    route.fulfill(path=str(static / path.removeprefix("/static/")))
                else:
                    route.fulfill(body=html, content_type="text/html")

            page.route("**/*", serve)
            page.goto("http://map.test/")

            def width(value):
                page.locator("#map-col-width").evaluate(
                    "(e,v)=>{e.value=v;e.dispatchEvent(new Event('input'));}", value)

            heights = []
            for value in (58, 140):
                width(value)
                cells = page.locator("#map-content thead [data-court-name]")
                for actual in cells.evaluate_all("ns=>ns.map(e=>e.getBoundingClientRect().width)"):
                    self.assertAlmostEqual(actual, value, delta=0.1)
                label = page.locator('#map-content .map-label[title="男子Bブロック準決勝①"]')
                heights.append(label.evaluate("e=>e.closest('tr').offsetHeight"))
                self.assertEqual(label.evaluate("e=>getComputedStyle(e).fontSize"), "12.5px")
            self.assertGreater(heights[0], heights[1])
            page.reload()
            self.assertEqual(page.locator("#map-col-width").input_value(), "140")
            # Exercise width pressure without adding any database fixtures.
            page.evaluate("""() => {
                const t=document.querySelector('#map-content table');
                t.style.setProperty('--map-court-count',16);
                const cols=t.querySelector('colgroup');
                for(let i=2;i<16;i++) cols.append(cols.lastElementChild.cloneNode(true));
                for(const row of t.rows) {
                    if(row.classList.contains('map-band-label')) {row.cells[0].colSpan=17;continue;}
                    for(let i=2;i<16;i++) row.append(row.lastElementChild.cloneNode(true));
                }
            }""")
            width(120)
            page.select_option("#map-paper", "A4")
            page.select_option("#map-orientation", "portrait")
            page.select_option("#map-print-mode", "large")
            result = page.locator("#map-print-result")
            self.assertLess(int(result.get_attribute("data-col-width")), 120)
            self.assertLess(float(result.get_attribute("data-font")), 10)
            self.assertIn("warn", result.get_attribute("class"))
            page.select_option("#map-orientation", "landscape")
            self.assertGreaterEqual(float(result.get_attribute("data-font")), 10)
            self.assertNotIn("warn", result.get_attribute("class"))
            page.emulate_media(media="print")
            page.evaluate("window.dispatchEvent(new Event('beforeprint'))")
            bounds = page.locator(".map-print-page").evaluate_all("""ps=>ps.map(p=>{
                const t=p.querySelector('table').getBoundingClientRect(), b=p.querySelector('.map-print-body').getBoundingClientRect();
                return [t.right-b.right,t.bottom-b.bottom];
            })""")
            self.assertTrue(bounds)
            for x, y in bounds:
                self.assertLess(x, 1)
                self.assertLess(y, 1)
            self.assertEqual(page.locator("#map-col-width").input_value(), "120")
            self.assertEqual(errors, [])

    def test_print_header_and_default_fit_controls_in_both_modes(self):
        from pathlib import Path

        for mode, name, finished, total in [("all", "全日程", 1, 3), ("block", "1日目", 1, 2)]:
            with self.subTest(mode=mode):
                response = self.client.get(self.url, {"view": mode})
                html = response.content.decode()
                header = html.split('<header>', 1)[0]
                self.assertIn('class="map-print-header"', header)
                for cls, value in [("tournament", self.tournament.name), ("view", name), ("count", f"終了 {finished} / 全 {total}")]:
                    self.assertIn(f'<span class="map-print-{cls}">{value}</span>', header)
                self.assertIn('class="map-print-legend"', header)
                self.assertIn('一般男子', header)
                self.assertIn('></i>終了', header)
                self.assertIn('<i style="background-color:', header)
                self.assertIn('class="map-print-time"', header)
                self.assertIn('class="map-print-number"', header)
                if mode == 'block':
                    self.assertContains(response, 'class="map-band-label map-block-print-label"', count=1)
                self.assertContains(response, '<option value="fit" selected>1枚に収める</option>', html=True)
                self.assertContains(response, '<option value="large">複数ページ</option>', html=True)
                self.assertRegex(html, r'<nav class="map-controls">[\s\S]*id="map-print-mode"[\s\S]*ヘッダーとフッター[\s\S]*</nav>')
        css = (Path(__file__).parent / "static/core/schedule_progress_map.css").read_text()
        self.assertIn(".map-print-header { display:none; }", css)
        self.assertIn(".map-print-pages .map-print-header {", css)
        self.assertIn("body.map-printing-all .map-print-pages { display:block; }", css)
        # Printers cannot reach the paper edge, so keep the same margin on every side.
        js = (Path(__file__).parent / "static/core/js/schedule_progress_map.js").read_text()
        self.assertIn("margin: 8mm;", js)
        self.assertNotIn("margin: 0 ", js)
        self.assertContains(self.client.get(self.url), "@page { size: A3 landscape; margin: 8mm; }")

    def test_login_and_default_cells_and_counts(self):
        self.client.logout()
        self.assertEqual(self.client.get(self.url, {"view": "block"}).status_code, 302)
        self.client.force_login(self.user)
        response = self.client.get(self.url, {"view": "block"})
        self.assertEqual(response.context["selected"]["block"], self.first)
        self.assertEqual(response.context["selected"]["courts"], [self.c1, self.c2])
        self.assertEqual(response.context["total"], 2)
        self.assertEqual(response.context["finished"], 1)
        self.assertContains(response, "女子A①")
        self.assertNotContains(response, "✓")
        self.assertContains(response, 'class="map-ghost-badge">移動済')
        self.assertContains(response, "--category-color:#f8c8c8")
        self.assertNotContains(response, 'data-order="4"')
        self.assertContains(self.client.get(reverse("schedule_view", args=[self.tournament.code])), self.url)

    def test_day_switch_league_label_and_finished_update(self):
        response = self.client.get(self.url, {"view": "block", "block": self.second.pk})
        self.assertContains(response, "P1-P2")
        self.assertNotContains(response, "女子A①")
        self.assertEqual(response.context["selected"]["courts"], [self.c2])
        self.assertEqual(response.context["total"], 1)
        self.assertEqual(response.context["finished"], 0)
        self.current.finished = True
        self.current.save(update_fields=["finished"])
        response = self.client.get(self.url, {"view": "block", "block": self.second.pk, "fragment": "1"})
        self.assertContains(response, "P1-P2")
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
            self.assertEqual(self.client.get(self.url, {"view": "block", "block": invalid}).status_code, 404)
        empty = ScheduleBlock.objects.create(tournament=self.tournament, name="未配置")
        self.assertEqual(self.client.get(self.url, {"view": "block", "block": empty.pk}).context["total"], 0)
        color = get_tournament_palette(self.tournament)[5]
        self.category.color = color
        self.category.save()
        self.assertContains(self.client.get(self.url, {"view": "block", "block": self.first.pk}), f"--category-color:{color.color}")
        self.pending.match_code = ""
        self.pending.match_label = "2-3"
        self.pending.save(update_fields=["match_code", "match_label"])
        self.assertContains(self.client.get(self.url, {"view": "block", "block": self.first.pk}), self.pending.match_label)
        self.assertEqual(self.client.get(reverse("schedule_progress_map", args=[foreign.code])).status_code, 200)

    @staticmethod
    def operation_cells(response):
        from html.parser import HTMLParser

        class Cells(HTMLParser):
            def __init__(self):
                super().__init__()
                self.cells = []

            def handle_starttag(self, tag, attrs):
                if tag == "td":
                    self.cells.append(dict(attrs))
        parser = Cells()
        parser.feed(response.content.decode())
        return parser.cells

    def test_headquarters_tabs_share_operation_attributes_and_unique_ids(self):
        response = self.client.get(reverse("schedule_view", args=[self.tournament.code]))
        self.assertContains(response, 'data-schedule-tab="map" aria-pressed="true"')
        self.assertContains(response, 'id="scheduleDetailPanel" hidden')
        self.assertContains(response, 'マップを印刷')
        cells = self.operation_cells(response)
        maps = {c["data-schedule-id"]: c for c in cells if c.get("data-map-cell") and c.get("data-schedule-id")}
        details = [c for c in cells if c.get("data-schedule-id") and not c.get("data-map-cell")]
        for cell in details:
            mapped = maps[cell["data-schedule-id"]]
            for key, value in cell.items():
                if key.startswith("data-"):
                    self.assertEqual(mapped.get(key), value, key)
            self.assertEqual(mapped["id"], "map-" + cell["id"])
        for cell in cells:
            if cell.get("data-map-cell") and cell.get("data-block-id") and not cell.get("data-schedule-id"):
                self.assertTrue(cell["data-court-id"])
                self.assertGreater(int(cell["data-order"]), 0)
        self.assertContains(response, 'class="map-append-row"')

    def test_confirmation_contains_participants_organization_score_and_referee(self):
        match = self.current.round_robin_match
        Participant.objects.filter(pk=match.pair1.participant_id).update(organization="確認クラブ")
        match.pair1_games, match.pair2_games = 4, 2
        match.save()
        self.current.referee_note = "本部審判"
        self.current.save()
        response = self.client.get(reverse("schedule_view", args=[self.tournament.code]), {"fragment": "1"})
        for text in ("map-match-confirmation", "2コート 第6試合", "P1", "P2", "選手1", "選手2", "確認クラブ", "本部審判", "(未定)", "<strong>4</strong>", "<strong>2</strong>"):
            self.assertContains(response, text)
        self.assertContains(response, 'data-pdf-disabled-reason="結果入力済のためスコアシートは出力できません。"')
        self.assertContains(response, 'data-move-disabled-reason="結果入力済のため移動できません。"')

    def test_map_ghost_tracks_latest_position_and_moved_marker(self):
        from .services.schedule_moves import move_schedule_with_ghost
        move_schedule_with_ghost(self.current, self.first, self.c1, 2)
        url = reverse("schedule_view", args=[self.tournament.code])
        for path in (url, self.url):
            response = self.client.get(path)
            self.assertContains(response, 'class="map-ghost-badge">移動済')
            self.assertContains(response, '→1コート2')
            self.assertContains(response, 'class="map-moved-in" title="2コート第6試合から移動"')
            self.assertContains(response, '移動してきた試合')

    def test_headquarters_fragment_retains_view_and_action_urls(self):
        url = reverse("schedule_view", args=[self.tournament.code])
        for mode in ("all", "block"):
            response = self.client.get(url, {"fragment": "1", "view": mode, "block": self.second.pk})
            self.assertEqual(response.context["view_mode"], mode)
            self.assertEqual(response.context["selected"]["block"], self.second)
            self.assertNotContains(response, "<html")
            self.assertNotContains(response, "<script")
            self.assertContains(response, 'data-score-url=')
            self.assertContains(response, 'data-referee-candidates-url=')
            self.assertContains(response, 'data-block-id="' + str(self.second.pk) + '"')
            self.assertIn("no-store", response.headers["Cache-Control"])
        self.assertEqual(self.client.get(url, {"fragment": "1", "block": "bad"}).status_code, 404)

    def test_map_render_does_not_create_missing_palette(self):
        self.tournament.colors.all().delete()
        for path in (self.url, reverse("schedule_view", args=[self.tournament.code])):
            self.assertEqual(self.client.get(path).status_code, 200)
        self.assertFalse(self.tournament.colors.exists())

    def test_map_assembly_reuses_loaded_schedules_without_queries(self):
        from .views.dashboard import _schedule_block_tables
        from .views.progress_map import build_schedule_map_context
        from django.test import RequestFactory
        tables = _schedule_block_tables(self.tournament, append_slots=True)
        request = RequestFactory().get("/", {"view": "all"})
        # Only palette and category colors are added; matches and move history
        # are the same prepared objects as the detailed schedule.
        with self.assertNumQueries(2):
            context = build_schedule_map_context(request, self.tournament, block_tables=tables, interactive=True)
        self.assertEqual(context["total"], 3)
        cells = [cell for band in context["bands"] for row in band["rows"] for cell in row["cells"]]
        self.assertTrue(any(cell["schedule"] is self_schedule for cell in cells for table in tables for row in table["table"] for self_schedule in row["cells"] if self_schedule and not isinstance(self_schedule, dict)))


class AllProgressMapTests(TestCase):
    def setUp(self):
        self.tournament = Tournament.objects.create(name="全日程検証", code="ALLMAP")
        self.category = Category.objects.create(tournament=self.tournament, name="男子")
        self.stage = Stage.objects.create(category=self.category, name="本戦", stage_type="tournament")
        self.bracket = TournamentBracket.objects.create(category=self.category, stage=self.stage, name="本戦")
        self.courts = [Court.objects.create(tournament=self.tournament, name=f"{i}コート", display_order=i) for i in range(1, 4)]
        self.blocks = [ScheduleBlock.objects.create(tournament=self.tournament, name=name, display_order=i) for i, name in enumerate(["男子1日目", "女子1日目", "2日目"])]
        self.client.force_login(get_user_model().objects.create_user(username="all-map"))
        self.url = reverse("schedule_progress_map", args=[self.tournament.code])
        self.serial = 0

    def add(self, block, court, orders, finished=False, ghost=False):
        for order in orders:
            self.serial += 1
            match = TournamentMatch.objects.create(bracket=self.bracket, round_number=1, match_number=self.serial, match_code=f"M{self.serial}")
            Schedule.all_objects.create(schedule_block=self.blocks[block], court=self.courts[court], order=order,
                                        tournament_match=match, finished=finished, is_ghost=ghost)

    def response(self, **query):
        return self.client.get(self.url, query)

    def test_parallel_blocks_counts_legend_and_unused_court(self):
        self.add(0, 0, range(1, 5), finished=True)
        self.add(1, 1, range(1, 3))
        self.add(1, 1, [3], ghost=True)
        response = self.response()
        self.assertEqual(response.context["view_mode"], "all")
        self.assertEqual(response.context["courts"], self.courts[:2])
        band, = response.context["bands"]
        self.assertEqual((band["start"], band["end"], band["total"], band["finished"]), (1, 4, 6, 4))
        self.assertEqual((response.context["total"], response.context["finished"]), (6, 4))
        self.assertEqual([t["total"] for t in band["tables"]], [4, 2])
        self.assertEqual(len(band["labels"]), 2)
        self.assertEqual(response.context["legend"][0].pk, self.category.pk)
        self.assertNotContains(response, 'name="block"')
        self.assertContains(response, 'map-day-separator">／')
        self.assertContains(response, "移動")
        self.assertEqual(response.context["block_summaries"][0]["total"], 0)

    def test_continuous_numbering_staircase_and_day_column(self):
        self.add(0, 0, [1, 2])
        self.add(1, 1, [1, 2, 3])
        self.add(2, 0, [3, 4, 5])
        self.add(2, 1, [4, 5])
        response = self.response()
        band, = response.context["bands"]
        rows = band["rows"]
        self.assertEqual((band["start"], band["end"]), (1, 5))
        self.assertFalse(rows[1]["cells"][0]["top"])
        self.assertTrue(rows[2]["cells"][0]["top"])
        self.assertTrue(rows[2]["cells"][1]["left"])
        self.assertTrue(rows[3]["cells"][1]["top"])
        self.assertFalse(rows[3]["cells"][1]["left"])
        self.assertEqual(rows[0]["group"]["span"], 2)
        self.assertEqual(rows[0]["group"]["names"], ["男子1日目", "女子1日目"])
        self.assertEqual(rows[2]["group"]["span"], 3)
        self.assertEqual(rows[2]["group"]["names"], ["2日目"])
        self.assertEqual([t["block"] for t in response.context["block_summaries"]], [self.blocks[2]])
        self.assertContains(response, 'class="map-order map-border-top">3')

    def test_vertical_boundary_continues_beside_empty_cells(self):
        self.add(0, 0, [1, 2])
        self.add(1, 1, [1, 2, 3, 4, 5])
        band, = self.response().context["bands"]
        self.assertIsNone(band["rows"][-1]["cells"][0]["schedule"])
        self.assertEqual(band["rows"][-1]["cells"][0]["owner"], self.blocks[0])
        self.assertTrue(band["rows"][-1]["cells"][1]["left"])

    def test_restart_numbering_creates_straight_band_boundary(self):
        self.add(0, 0, [1, 2], finished=True)
        self.add(1, 1, [1])
        self.add(2, 0, [1, 2, 3])
        response = self.response()
        self.assertEqual([(b["start"], b["end"]) for b in response.context["bands"]], [(1, 2), (1, 3)])
        self.assertEqual([(b["total"], b["finished"]) for b in response.context["bands"]], [(3, 2), (3, 0)])
        self.assertEqual(response.context["total"], 6)
        self.assertContains(response, 'class="map-band-start"')
        # A later parallel band draws its full-width rule above the label row once.
        self.blocks.append(ScheduleBlock.objects.create(tournament=self.tournament, name="2日目女子", display_order=3))
        self.add(3, 1, [1, 2])
        response = self.response()
        self.assertContains(response, 'class="map-band-label map-band-start"', count=1)
        self.assertNotContains(response, 'class="map-band-start"')

    def test_no_backfilling_an_earlier_band(self):
        self.add(0, 0, [1])
        self.add(1, 0, [1])
        self.add(1, 1, [2])
        # This fits band 0, but collides with band 1, so must open band 2.
        self.add(2, 1, [2])
        self.assertEqual(len(self.response().context["bands"]), 3)

    def test_ghost_occupies_cell_and_range_uses_real_orders(self):
        self.add(0, 0, [6], ghost=True)
        self.add(1, 0, [6])
        response = self.response()
        self.assertEqual([(b["start"], b["end"]) for b in response.context["bands"]], [(6, 6), (6, 6)])
        self.assertEqual(response.context["total"], 1)
        self.assertNotContains(response, 'data-order="7"')

    def test_empty_above_inherits_below_and_empty_block_has_no_band(self):
        self.add(0, 0, [7])
        self.add(1, 1, [4])
        band, = self.response().context["bands"]
        self.assertEqual((band["start"], band["end"]), (4, 7))
        self.assertEqual(band["rows"][0]["cells"][0]["owner"], self.blocks[0])
        self.assertTrue(band["rows"][0]["cells"][1]["left"])

    def test_fragments_keep_both_modes_and_totals(self):
        self.add(0, 0, [1])
        self.add(1, 1, [1, 2], finished=True)
        for mode, total in [("all", 3), ("block", 1)]:
            with self.subTest(mode=mode):
                response = self.response(view=mode, block=self.blocks[0].pk, fragment="1")
                self.assertEqual(response.context["view_mode"], mode)
                self.assertEqual(response.context["total"], total)
                self.assertNotContains(response, "<html")
                self.assertContains(response, 'data-view="all"', count=1 if mode == "all" else 0)
                self.assertIn("no-store", response.headers["Cache-Control"])

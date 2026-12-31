"""Owner navigation contracts; all fixtures live only in Django's test database."""
import re
from pathlib import Path

from django.conf import settings
from django.contrib.auth import get_user_model
from django.test import RequestFactory, TestCase, override_settings
from django.urls import resolve, reverse

from .admin_menu import MENU_TARGETS, NO_MENU_URLS, owner_navigation
from .hq_worker_access import MENU_URLS, OWNER_ONLY_URLS, WORKER_SESSION_KEY, VERSION_SESSION_KEY
from .middleware import PUBLIC_URLS, TOURNAMENT_UNRELATED_URLS
from .models import (Category, DayChangeSession, Group, HqWorker, LeagueEntry, Participant,
                     RoundRobinMatch, ScheduleBlock, Stage, Tournament, TournamentBracket, TournamentEntry,
                     TournamentMatch)


@override_settings(ISCONY_LOGIN_REQUIRED=True, ISCONY_TOURNAMENT_ACCESS_CHECK=True,
                   PUBLIC_VIEW_CACHE_SECONDS=0)
class AdminMenuTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.owner = get_user_model().objects.create_user("tree-owner")
        cls.tournament = Tournament.objects.create(name="ツリー大会", code="TREE", owner=cls.owner, is_public=False)
        cls.category = Category.objects.create(tournament=cls.tournament, name="先頭カテゴリ", display_order=1)
        cls.other_category = Category.objects.create(tournament=cls.tournament, name="後のカテゴリ", display_order=2)
        cls.stage = Stage.objects.create(category=cls.category, name="予選", stage_type="league")
        cls.group = Group.objects.create(category=cls.category, stage=cls.stage, name="A")
        cls.entry = LeagueEntry.objects.create(category=cls.category, group=cls.group, pair_code="1")
        second_entry = LeagueEntry.objects.create(category=cls.category, group=cls.group, pair_code="2")
        cls.match = RoundRobinMatch.objects.create(group=cls.group, pair1=cls.entry, pair2=second_entry)
        cls.participant = Participant.objects.create(category=cls.category, entry_code="P1", player1_name="選手")
        cls.block = ScheduleBlock.objects.create(tournament=cls.tournament, name="午前")
        cls.final_stage = Stage.objects.create(category=cls.category, name="決勝", stage_type="tournament", display_order=2)
        cls.bracket = TournamentBracket.objects.create(category=cls.category, stage=cls.final_stage, name="決勝表")
        cls.tentry = TournamentEntry.objects.create(bracket=cls.bracket, pair_code="T1", display_order=1)
        cls.tmatch = TournamentMatch.objects.create(bracket=cls.bracket, round_number=1, match_number=1, pair1=cls.tentry)

    def setUp(self):
        self.client.force_login(self.owner)

    def url(self, name, *args):
        return reverse(name, args=args or [self.tournament.code])

    def response(self, name, *args):
        response = self.client.get(self.url(name, *args))
        self.assertEqual(response.status_code, 200)
        return response

    def tree(self, response):
        return response.content.decode().split('id="admin-menu-tree"', 1)[1].split('</nav>', 1)[0]

    def test_all_known_urls_are_classified_explicitly(self):
        known = OWNER_ONLY_URLS | frozenset().union(*MENU_URLS.values())
        self.assertEqual(known - (MENU_TARGETS.keys() | NO_MENU_URLS), set())
        self.assertFalse(MENU_TARGETS.keys() & NO_MENU_URLS)
        self.assertTrue(PUBLIC_URLS <= NO_MENU_URLS)
        self.assertTrue(TOURNAMENT_UNRELATED_URLS <= NO_MENU_URLS)

    def test_excluded_urls_never_build_a_tree(self):
        from types import SimpleNamespace
        for name in NO_MENU_URLS:
            request = RequestFactory().get("/")
            request.user = self.owner
            request.resolver_match = SimpleNamespace(url_name=name, namespace="", kwargs={})
            with self.subTest(name=name), self.assertNumQueries(0):
                navigation = owner_navigation({"request": request, "tournament": self.tournament})
                self.assertFalse(navigation and navigation.get("sections"))

    def test_owner_superuser_and_unrelated_user(self):
        self.assertContains(self.response("maintenance_menu"), 'id="admin-menu-tree"')
        root = get_user_model().objects.create_superuser("tree-root", password="test")
        self.client.force_login(root)
        self.assertContains(self.response("maintenance_menu"), 'id="admin-menu-tree"')
        self.client.force_login(get_user_model().objects.create_user("tree-other"))
        self.assertEqual(self.client.get(self.url("maintenance_menu")).status_code, 404)
        # Even with access checking disabled the menu checks ownership itself.
        with override_settings(ISCONY_TOURNAMENT_ACCESS_CHECK=False):
            self.assertNotContains(self.response("maintenance_menu"), 'id="admin-menu-tree"')
        self.client.logout()
        self.assertEqual(self.client.get(self.url("maintenance_menu")).status_code, 302)
        with override_settings(ISCONY_LOGIN_REQUIRED=False, ISCONY_TOURNAMENT_ACCESS_CHECK=False):
            self.assertNotContains(self.response("maintenance_menu"), 'id="admin-menu-tree"')

    def test_worker_keeps_existing_navigation(self):
        self.client.logout()
        worker = HqWorker.objects.create(tournament=self.tournament, name="本部", menus=["day_change", "schedule_ops"])
        session = self.client.session
        session[WORKER_SESSION_KEY] = worker.pk
        session[VERSION_SESSION_KEY] = worker.session_version
        session.save()
        for name, args in (("day_player_change_category_select", []),
                           ("schedule_block_detail", [self.tournament.code, self.block.pk])):
            response = self.response(name, *args)
            self.assertNotContains(response, 'id="admin-menu-tree"')
            self.assertContains(response, 'class="site-menu"')
            self.assertContains(response, "☰")
            self.assertNotContains(response, 'class="admin-management-button"')

    def test_operating_print_and_public_pages_do_not_show_tree(self):
        for name, args in (
            ("result_input_select", []), ("reception_match_search", []), ("schedule_view", []),
            ("tournament_detail", []), ("input_match_score", [self.match.pk]),
            ("input_tournament_match_score", [self.tournament.code, self.tmatch.pk]),
            ("category_print", [self.category.pk]),
            ("league_stage_print", [self.category.pk, self.stage.pk]),
            ("tournament_stage_print", [self.category.pk, self.final_stage.pk]),
            ("schedule_print", []), ("schedule_progress_map", []), ("tournament_list", []),
        ):
            with self.subTest(name=name):
                actual_args = args or ([] if name == "tournament_list" else [self.tournament.code])
                response = self.client.get(reverse(name, args=actual_args))
                self.assertEqual(response.status_code, 200)
                self.assertNotContains(response, 'id="admin-menu-tree"')
        self.tournament.is_public = True
        self.tournament.save()
        self.assertNotContains(self.response("public_tournament_detail", self.tournament.public_token), 'id="admin-menu-tree"')

    def test_current_item_and_open_category_in_rendered_views(self):
        code, cat, stage = self.tournament.code, self.category.pk, self.stage.pk
        cases = [
            ("edit_stage", [code, cat, stage], self.url("category_stage_management", code, cat) + f"#stage-{stage}"),
            ("stage_pair_maintenance", [cat, stage], self.url("category_stage_management", code, cat) + f"#stage-{stage}"),
            ("edit_pair", [self.entry.pk], self.url("category_stage_management", code, cat) + f"#stage-{stage}"),
            ("edit_tournament_entry", [code, self.tentry.pk], self.url("category_stage_management", code, cat) + f"#stage-{self.final_stage.pk}"),
            ("edit_tournament_match", [code, self.tmatch.pk], self.url("category_stage_management", code, cat) + f"#stage-{self.final_stage.pk}"),
            ("edit_participant", [code, cat, self.participant.pk], self.url("participant_list", code, cat)),
            ("category_group_order_maintenance", [code, cat], self.url("category_stage_management", code, cat)),
            ("schedule_block_detail", [code, self.block.pk], self.url("schedule_block_detail", code, self.block.pk)),
            ("tournament_basic_info", [code], self.url("tournament_settings")),
            ("order_maintenance", [code], self.url("category_management")),
            ("bracket_name_maintenance", [code], self.url("bracket_list")),
            ("day_player_change_list", [code, cat], self.url("day_player_change_category_select")),
        ]
        for name, args, expected in cases:
            with self.subTest(name=name):
                tree = self.tree(self.response(name, *args))
                current = re.findall(r'<a href="([^"]+)" aria-current="page">', tree)
                self.assertEqual(current, [expected])
                if name in {"edit_stage", "edit_pair", "edit_participant", "edit_tournament_entry", "edit_tournament_match"}:
                    self.assertIn('<details open>\n    <summary>先頭カテゴリ</summary>', tree)
                    self.assertIn('<details>\n    <summary>後のカテゴリ</summary>', tree)
        self.assertContains(self.response("category_stage_management", code, cat), f'id="stage-{stage}"')

    def test_invalid_stage_post_keeps_tree_and_current_item(self):
        code, cat, stage = self.tournament.code, self.category.pk, self.stage.pk
        response = self.client.post(self.url("edit_stage", code, cat, stage), {
            "name": "", "stage_type": "league", "display_order": "invalid",
        })
        self.assertEqual(response.status_code, 200)
        self.assertFormError(response.context["form"], "name", "名前を入力してください。")
        self.assertContains(response, 'id="admin-menu-tree"')
        current = re.findall(r'<a href="([^"]+)" aria-current="page">', self.tree(response))
        self.assertEqual(current, [self.url("category_stage_management", code, cat) + f"#stage-{stage}"])

    def test_change_badge_public_link_and_owner_button(self):
        response = self.response("maintenance_menu")
        self.assertNotContains(response, '<span class="admin-menu-changing">変更中</span>')
        self.assertNotContains(response, 'target="_blank"')
        self.assertNotContains(response, 'class="site-menu"')
        self.assertContains(response, 'class="admin-management-button"')
        self.assertContains(response, self.url("bulk_score_sheet_select"))
        DayChangeSession.objects.create(tournament=self.tournament)
        self.tournament.is_public = True
        self.tournament.save()
        response = self.response("maintenance_menu")
        self.assertContains(response, '<span class="admin-menu-changing">変更中</span>')
        self.assertContains(response, '当日の変更中です。変更を終えたら')
        self.assertIn('target="_blank" rel="noopener"', self.tree(response))
        self.tournament.public_token = ""
        request = RequestFactory().get(self.url("maintenance_menu"))
        request.resolver_match = resolve(request.path)
        request.user = self.owner
        self.assertEqual(owner_navigation({"request": request, "tournament": self.tournament})["public_token"], "")

    def test_tree_queries_stay_constant_as_categories_stages_blocks_grow(self):
        def build():
            request = RequestFactory().get(self.url("maintenance_menu"))
            request.resolver_match = resolve(request.path)
            request.user = self.owner
            return owner_navigation({"request": request, "tournament": self.tournament})
        with self.assertNumQueries(4):
            build()
        for number in range(15):
            category = Category.objects.create(tournament=self.tournament, name=f"追加{number}")
            Stage.objects.create(category=category, name="予選", stage_type="league")
            ScheduleBlock.objects.create(tournament=self.tournament, name=f"日程{number}")
        with self.assertNumQueries(4):
            build()

    def test_rendered_request_adds_three_queries_and_does_not_grow(self):
        from unittest.mock import patch
        from django.db import connection
        from django.test.utils import CaptureQueriesContext
        url = self.url("maintenance_menu")
        self.client.get(url)
        with patch("core.admin_menu.owner_navigation", return_value={"code": self.tournament.code}):
            with CaptureQueriesContext(connection) as without_tree:
                self.client.get(url)
        with CaptureQueriesContext(connection) as with_tree:
            self.client.get(url)
        self.assertEqual(len(with_tree) - len(without_tree), 3)
        for number in range(10):
            category = Category.objects.create(tournament=self.tournament, name=f"増加{number}")
            Stage.objects.create(category=category, name="予選", stage_type="league")
            ScheduleBlock.objects.create(tournament=self.tournament, name=f"日程追加{number}")
        with CaptureQueriesContext(connection) as larger_tree:
            self.client.get(url)
        self.assertEqual(len(larger_tree), len(with_tree))

    def test_csv_import_pages_keep_downloads(self):
        for name, format_type, export in (
            ("import_participants", "participants", None),
            ("import_stage_slots", "stage_slots", "export_stage_slots"),
            ("import_schedule", "schedule", "export_schedule"),
        ):
            response = self.response(name)
            url = self.url("download_csv_format", self.tournament.code, format_type)
            self.assertContains(response, url)
            self.assertContains(response, url + "?headers=en")
            if export:
                self.assertContains(response, self.url(export) + "?headers=en")

    def test_browser_responsive_tree_wide_tables_sticky_and_print(self):
        from playwright.sync_api import sync_playwright
        for number in range(25):
            Category.objects.create(tournament=self.tournament, name=f"長い名前カテゴリ{number}")
        screens = [
            ("schedule_block_detail", [self.tournament.code, self.block.pk]),
            ("stage_pair_maintenance", [self.category.pk, self.stage.pk]),
            ("tournament_pair_maintenance", [self.tournament.code, self.bracket.pk]),
        ]
        root = Path(settings.BASE_DIR) / "core/static/core"
        rendered = [(name, args, self.response(name, *args).content.decode()) for name, args in screens]
        with sync_playwright() as pw, pw.chromium.launch() as browser:
            page = browser.new_page(viewport={"width": 1280, "height": 800})
            errors = []
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.on("dialog", lambda dialog: dialog.dismiss())
            for name, args, html in rendered:
                page.unroute_all()
                posts = []
                def serve(route):
                    if route.request.method == "POST":
                        posts.append((route.request.url, route.request.post_data))
                        route.fulfill(json={"success": False, "error": "検証用の応答"})
                        return
                    asset_path = route.request.url.split("/static/core/", 1)
                    if len(asset_path) == 2:
                        route.fulfill(path=str(root / asset_path[1].split("?", 1)[0]))
                    else:
                        route.fulfill(body=html, content_type="text/html")
                page.route("**/*", serve)
                page.goto("http://tree.test" + self.url(name, *args))
                sidebar = page.locator(".admin-menu-tree")
                content = page.locator(".admin-content")
                self.assertTrue(sidebar.is_visible())
                self.assertEqual(sidebar.evaluate("e => Math.round(e.getBoundingClientRect().width)"), 280)
                self.assertGreaterEqual(content.bounding_box()["x"], sidebar.bounding_box()["x"] + 280)
                self.assertLessEqual(content.bounding_box()["width"], 936)
                self.assertGreater(sidebar.evaluate("e => e.scrollHeight"), sidebar.evaluate("e => e.clientHeight"))
                self.assertGreaterEqual(sidebar.bounding_box()["y"], page.locator(".site-chrome-sticky").bounding_box()["y"] + page.locator(".site-chrome-sticky").bounding_box()["height"])
                if name == "schedule_block_detail":
                    page.screenshot(path="/tmp/left-menu-placement.png")
                else:
                    source = page.locator("#unassigned-participant-list [data-participant-id]").first
                    destination = page.locator("[data-entry-id][data-assign-url]").first
                    expected_url = destination.get_attribute("data-assign-url")
                    source.drag_to(destination)
                    page.wait_for_function("document.querySelector('[data-entry-id]') !== null")
                    self.assertEqual(len(posts), 1)
                    self.assertTrue(posts[0][0].endswith(expected_url))
                    self.assertIn(f"participant_id={self.participant.pk}", posts[0][1])
                page.add_style_tag(content=".admin-content { min-height: 2600px; }")
                page.evaluate("window.scrollTo(0, 450)")
                page.wait_for_function("window.scrollY === 450")
                bounds = sidebar.bounding_box()
                chrome = page.locator(".site-chrome-sticky").bounding_box()
                self.assertGreaterEqual(bounds["y"], chrome["y"] + chrome["height"])
                page.evaluate("window.scrollTo(0, 0)")
                page.set_viewport_size({"width": 820, "height": 800})
                self.assertFalse(sidebar.is_visible())
                page.locator(".admin-menu-toggle").click()
                self.assertTrue(sidebar.is_visible())
                self.assertEqual(page.locator(".admin-menu-toggle").get_attribute("aria-expanded"), "true")
                page.locator(".admin-menu-toggle").click()
                self.assertFalse(sidebar.is_visible())
                page.set_viewport_size({"width": 1280, "height": 800})
                page.emulate_media(media="print")
                self.assertFalse(sidebar.is_visible())
                page.emulate_media(media="screen")
            self.assertEqual(errors, [])

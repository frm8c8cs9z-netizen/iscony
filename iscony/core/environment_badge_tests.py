"""Environment labels rendered exclusively with test-database fixtures."""
import io
import json
from pathlib import Path

from django.conf import settings
from django.contrib.auth import get_user_model
from django.template import RequestContext, Template
from django.test import RequestFactory, SimpleTestCase, TestCase, override_settings
from django.urls import reverse

from .context_processors import environment_badge


class EnvironmentBadgeSettingsTests(SimpleTestCase):
    @override_settings(ISCONY_ENVIRONMENT_LABEL="  開発環境 \n")
    def test_trim_and_color_validation(self):
        for color in ("red;}", "javascript:", "#123456\n", "#1234", None):
            with self.subTest(color=color), override_settings(ISCONY_ENVIRONMENT_COLOR=color):
                context = environment_badge(None)
                self.assertEqual(context["environment_label"], "開発環境")
                self.assertEqual(context["environment_color"], "#c0392b")
        for color in ("#AbC", "#2e7d32"):
            with self.subTest(color=color), override_settings(ISCONY_ENVIRONMENT_COLOR=color):
                self.assertEqual(environment_badge(None)["environment_color"], color)

    @override_settings(ISCONY_ENVIRONMENT_LABEL="検証環境")
    def test_prefix_survives_child_title_override(self):
        html = Template('{% extends "core/base.html" %}{% block title %}独自タイトル{% endblock %}').render(
            RequestContext(RequestFactory().get("/")))
        self.assertIn("[検証環境] 独自タイトル", html)


@override_settings(PUBLIC_VIEW_CACHE_SECONDS=0, ISCONY_LOGIN_REQUIRED=False,
                   ISCONY_ENVIRONMENT_LABEL="", ISCONY_ENVIRONMENT_COLOR="#c0392b")
class EnvironmentBadgeTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        from .tests import StagePrintPaginationTests, create_league_entry_with_participant
        from .models import Court, Group, RoundRobinMatch, Schedule, ScheduleBlock
        StagePrintPaginationTests.setUpTestData.__func__(cls)
        cls.user = get_user_model().objects.create_user(username="environment-operator")
        court = Court.objects.create(tournament=cls.tournament, name="1コート")
        block = ScheduleBlock.objects.create(tournament=cls.tournament, name="1日目")
        for n in range(12):
            group = Group.objects.create(category=cls.category, stage=cls.league_stage,
                                         name=f"リーグ{n + 1}", display_order=n)
            entries = [create_league_entry_with_participant(
                category=cls.category, group=group, pair_code=f"L{n}-{i}",
                player1_name=f"選手{n}-{i}甲", player2_name=f"選手{n}-{i}乙",
                display_order=i) for i in range(3)]
            match = RoundRobinMatch.objects.create(group=group, pair1=entries[0], pair2=entries[1])
            Schedule.objects.create(court=court, schedule_block=block, order=n + 1, round_robin_match=match)
        cls.urls = {
            "hq": reverse("schedule_view", args=[cls.tournament.code]),
            "login": reverse("login"),
            "public": reverse("public_schedule_view_token", args=[cls.tournament.public_token]),
            "results": reverse("public_category_results_id_token", args=[cls.tournament.public_token, cls.category.pk]),
            "map": reverse("schedule_progress_map", args=[cls.tournament.code]),
            "league": reverse("league_stage_print", args=[cls.category.pk, cls.league_stage.pk]),
            "tournament": cls.url,
            "schedule": reverse("schedule_print", args=[cls.tournament.code]),
        }

    def setUp(self):
        self.client.force_login(self.user)

    def test_empty_label_has_no_markup_styles_or_prefix(self):
        for label in ("", " \n\t"):
            with override_settings(ISCONY_ENVIRONMENT_LABEL=label):
                for name, url in self.urls.items():
                    with self.subTest(label=label, screen=name):
                        response = self.client.get(url)
                        self.assertEqual(response.status_code, 200)
                        self.assertNotContains(response, "iscony-environment-")
                        self.assertNotRegex(response.content.decode(), r"<title>\s*\[")

    @override_settings(ISCONY_ENVIRONMENT_LABEL="  検証環境  ")
    def test_all_html_entry_points_have_badge_and_prefix(self):
        for name, url in self.urls.items():
            with self.subTest(screen=name):
                response = self.client.get(url)
                self.assertEqual(response.status_code, 200)
                self.assertContains(response, 'id="iscony-environment-banner">検証環境</div>', count=1)
                self.assertContains(response, "@top-center", count=1)
                self.assertRegex(response.content.decode(), r"<title>\s*\[検証環境\] ")

    def test_label_is_escaped_and_invalid_color_never_enters_css(self):
        for color in ("red;}", "javascript:"):
            with override_settings(ISCONY_ENVIRONMENT_LABEL='<script>alert("x")</script>',
                                   ISCONY_ENVIRONMENT_COLOR=color):
                for name in ("hq", "map"):
                    response = self.client.get(self.urls[name])
                    self.assertContains(response, '&lt;script&gt;alert(&quot;x&quot;)&lt;/script&gt;')
                    self.assertNotContains(response, '<script>alert("x")</script>')
                    self.assertContains(response, "border: 6px solid #c0392b")
                    self.assertNotContains(response, color)

    @override_settings(ISCONY_LOGIN_REQUIRED=True, ISCONY_ENVIRONMENT_LABEL="検証環境")
    def test_login_and_public_pages_show_label_without_a_session(self):
        self.client.logout()
        for name in ("login", "public", "results"):
            with self.subTest(screen=name):
                response = self.client.get(self.urls[name])
                self.assertContains(response, 'id="iscony-environment-banner">検証環境</div>')
                self.assertRegex(response.content.decode(), r"<title>\s*\[検証環境\] ")

    def test_browser_screen_controls_and_print_pagination(self):
        """Serve captured test-DB responses/assets through Playwright routing.

        No HTTP application server or connection to the development DB is used.
        """
        from playwright.sync_api import sync_playwright
        from pypdf import PdfReader

        shots = Path('/tmp/claude-0/-root-stupro/835fe54b-bf26-4f5d-a384-8f86ea3de625/scratchpad/env_shots')
        shots.mkdir(parents=True, exist_ok=True)
        static = Path(settings.BASE_DIR) / "core/static/core"
        rendered = {}
        for enabled in (False, True):
            with override_settings(ISCONY_ENVIRONMENT_LABEL="検証環境" if enabled else ""):
                rendered[enabled] = {name: self.client.get(url).content.decode() for name, url in self.urls.items()}
        reports = {}
        errors = []
        with sync_playwright() as pw, pw.chromium.launch() as browser:
            page = browser.new_page(viewport={"width": 1200, "height": 800})
            page.set_default_timeout(5000)
            page.on("pageerror", lambda error: errors.append(str(error)))
            for enabled in (False, True):
                suffix = "on" if enabled else "off"
                for name in ("hq", "public", "map", "league", "tournament", "schedule"):
                    with self.subTest(enabled=enabled, screen=name):
                        page.emulate_media(media="screen")
                        page.unroute_all()

                        def respond(route):
                            path = route.request.url.split("/static/core/", 1)
                            if len(path) == 2:
                                route.fulfill(path=str(static / path[1].split("?", 1)[0]))
                            else:
                                route.fulfill(body=rendered[enabled][name], content_type="text/html")

                        page.route("**/*", respond)
                        page.set_viewport_size({"width": 390 if name == "public" else 1200, "height": 844})
                        page.goto("http://environment.test" + self.urls[name])
                        self.assertEqual(page.title().startswith("[検証環境] "), enabled)
                        self.assertEqual(page.locator("#iscony-environment-banner").count(), int(enabled))
                        if enabled:
                            self.assertEqual(page.locator("#iscony-environment-space").evaluate(
                                "e => getComputedStyle(e, '::after').pointerEvents"), "none")
                            self.assertEqual(page.locator("#iscony-environment-space").evaluate(
                                "e => getComputedStyle(e, '::after').borderTopWidth"), "6px")
                        if name == "hq":
                            page.add_style_tag(content="body { min-height: 2600px; }")
                            page.evaluate("window.scrollTo(0, 450)")
                            page.wait_for_function("window.scrollY === 450")
                            chrome = page.locator(".site-chrome-sticky").bounding_box()
                            self.assertAlmostEqual(chrome["y"], 30 if enabled else 0, delta=1)
                            controls = page.locator(".schedule-sticky-controls").bounding_box()
                            self.assertAlmostEqual(controls["y"], chrome["y"] + chrome["height"], delta=1)
                            page.locator(".site-menu > summary").click()
                            self.assertTrue(page.locator(".site-menu").evaluate("e => e.open"))
                            self.assertTrue(page.locator(".site-menu-panel a").first.is_visible())
                            page.screenshot(path=str(shots / f"hq-menu-{suffix}.png"))
                            page.locator(".site-menu > summary").click()
                            page.locator("#scheduleMapDialog").evaluate("e => e.showModal()")
                            self.assertGreaterEqual(page.locator("#scheduleMapDialog").bounding_box()["y"], 30 if enabled else 0)
                            page.screenshot(path=str(shots / f"hq-dialog-{suffix}.png"))
                            page.locator("#scheduleMapCancel").click()
                            self.assertFalse(page.locator("#scheduleMapDialog").is_visible())
                        elif name == "public":
                            self.assertTrue(page.locator("#public-schedule-mobile").is_visible())
                            page.locator("[data-court-target]").first.click()
                            page.locator("#public-schedule-show-table").click()
                            page.locator("#public-schedule-show-mobile").click()
                            page.evaluate("window.scrollTo(0, 220)")
                        if enabled:
                            self.assertAlmostEqual(page.locator("#iscony-environment-banner").bounding_box()["y"], 0)
                        page.screenshot(path=str(shots / f"{name}-{suffix}.png"))
                        if name in ("hq", "league", "tournament", "schedule", "map"):
                            # Chromium repeats @top-center inside the existing margin.
                            page.emulate_media(media="print")
                            if enabled:
                                self.assertFalse(page.locator("#iscony-environment-space").is_visible())
                            bounds = page.locator(".print-page").evaluate_all(
                                "es => es.map(e => [e.offsetWidth, e.offsetHeight])")
                            pdf = page.pdf(prefer_css_page_size=True, display_header_footer=False,
                                           margin={"top": "10mm", "bottom": "10mm", "left": "10mm", "right": "10mm"} if name == "hq" else {},
                                           path=str(shots / f"{name}-{suffix}.pdf"))
                            reader = PdfReader(io.BytesIO(pdf))
                            texts = [p.extract_text() for p in reader.pages]
                            for text in texts:
                                self.assertEqual("検証環境" in text, enabled)
                            for pdf_page in reader.pages:
                                margin_text = []

                                def in_margin(text, cm, tm, font, size):
                                    y = tm[4] * cm[1] + tm[5] * cm[3] + cm[5]
                                    top_margin = (10 if name == "hq" else 8) * 72 / 25.4
                                    if float(pdf_page.mediabox.height) - top_margin < y < float(pdf_page.mediabox.height):
                                        margin_text.append(text.strip())

                                pdf_page.extract_text(visitor_text=in_margin)
                                self.assertEqual("".join(margin_text), "検証環境" if enabled else "")
                            reports[f"{name}-{suffix}"] = {
                                "pages": len(reader.pages), "print_page_sizes": bounds,
                                "paper_sizes": [[float(p.mediabox.width), float(p.mediabox.height)] for p in reader.pages],
                            }
                            page.emulate_media(media="screen")
            self.assertEqual(errors, [])
        for name in ("hq", "league", "tournament", "schedule", "map"):
            self.assertEqual(reports[f"{name}-off"], reports[f"{name}-on"])
        self.assertGreater(reports["tournament-on"]["pages"], 1)
        (shots / "report.json").write_text(json.dumps(reports, ensure_ascii=False, indent=2), encoding="utf-8")

"""公開進行表のスマホ表示。すべてテストDBまたはメモリ上で検証する。"""
from types import SimpleNamespace

from django.contrib.auth import get_user_model
from django.test import SimpleTestCase, TestCase, override_settings

from .selectors.public_schedule import annotate_public_schedule


class PublicScheduleProgressTests(SimpleTestCase):
    def row(self, order, court=1, **kwargs):
        return SimpleNamespace(order=order, court_id=court, finished=False,
                               match_has_score=False, is_ghost=False, **kwargs)

    def block(self, schedules):
        return {"table": [{"order": s.order, "cells": [s]} for s in schedules]}

    def test_skip_scores_finished_and_ghosts_and_ignore_called_started(self):
        rows = [self.row(i) for i in range(1, 8)]
        rows[0].finished = True
        rows[1].match_has_score = True
        rows[2].is_ghost = True
        rows[3].called = rows[3].started = True
        annotate_public_schedule([self.block(list(reversed(rows)))])
        self.assertEqual([s.public_progress for s in rows], ["", "", "", "now", "next", "after_next", ""])
        self.assertEqual([s.public_ahead for s in rows], [None, None, None, 0, 1, 2, 3])
        self.assertTrue(rows[0].public_result_entered)
        self.assertTrue(rows[1].public_result_entered)

    def test_each_block_and_court_and_initial_open(self):
        done, a, b, later = [self.row(1, court=c) for c in (1, 1, 2, 1)]
        done.finished = True
        blocks = [self.block([done]), self.block([a, b]), self.block([later])]
        annotate_public_schedule(blocks)
        self.assertEqual([a.public_progress, b.public_progress, later.public_progress], ["now"] * 3)
        self.assertEqual([b["public_initial_open"] for b in blocks], [False, True, False])
        for s in (a, b, later):
            s.finished = True
        annotate_public_schedule(blocks)
        self.assertEqual([b["public_initial_open"] for b in blocks], [True, False, False])
        self.assertTrue(all(not s.public_progress for s in (done, a, b, later)))
        annotate_public_schedule([])


    def test_each_court_and_block_have_independent_now_and_next(self):
        a1, a2 = self.row(1), self.row(3)
        b1, b2 = self.row(2, court=2), self.row(4, court=2)
        later1, later2 = self.row(1), self.row(2)
        tables = [self.block([b2, a2, b1, a1]), self.block([later2, later1])]
        annotate_public_schedule(tables)
        self.assertEqual([s.public_progress for s in (a1, b1, later1)], ["now"] * 3)
        self.assertEqual([s.public_progress for s in (a2, b2, later2)], ["next"] * 3)

    def test_three_pending_matches_per_court_and_block(self):
        blocks = [self.block([self.row(order, court=court)
                             for order in reversed(range(1, 5)) for court in (1, 2)])
                  for _ in range(2)]
        annotate_public_schedule(blocks)
        for block in blocks:
            for court in (1, 2):
                rows = sorted((row["cells"][0] for row in block["table"]
                               if row["cells"][0].court_id == court), key=lambda row: row.order)
                self.assertEqual([s.public_progress for s in rows], ["now", "next", "after_next", ""])
                self.assertEqual([s.public_ahead for s in rows], [0, 1, 2, 3])


@override_settings(PUBLIC_VIEW_CACHE_SECONDS=0)
class PublicScheduleMobileTests(TestCase):
    def setUp(self):
        from .tests import OrganizationPrefetchQueryCountTests
        self._add_pairs_and_matches = lambda batch: OrganizationPrefetchQueryCountTests._add_pairs_and_matches(self, batch)
        OrganizationPrefetchQueryCountTests.setUp(self)

    def test_viewport_and_mobile_materials_only_on_public_schedule(self):
        response = self.client.get(self.urls["public_schedule"])
        self.assertContains(response, '<meta name="viewport" content="width=device-width, initial-scale=1">', count=1)
        self.assertNotContains(response, "--map-label-units:")
        self.assertNotContains(response, 'id="map-col-width"')
        self.assertNotContains(response, "✓")
        self.assertNotContains(response, "--map-label-size:")
        for marker in ('id="public-schedule-overview"', 'id="public-schedule-court"',
                       'id="public-schedule-show-table"', 'id="public-schedule-show-mobile"',
                       'id="public-schedule-zoom-out"', 'id="public-schedule-zoom-in"',
                       'id="public-schedule-zoom-fit"', 'id="public-schedule-zoom-value"',
                       'data-schedule-block=', 'data-progress="now"', 'data-result-entered=',
                       'public_schedule_mobile.js'):
            self.assertContains(response, marker)
        self.client.force_login(get_user_model().objects.create_user(username="mobile-operator"))
        self.assertNotContains(self.client.get(self.urls["schedule"]), 'name="viewport"')
        self.assertNotContains(self.client.get(self.urls["overview"]), 'name="viewport"')

    def test_courts_container_and_third_progress_in_html(self):
        self._add_pairs_and_matches(2)
        response = self.client.get(self.urls["public_schedule"])
        for marker in ('data-public-tab="courts"', 'id="public-schedule-courts-panel"',
                       'data-courts-layout="wrap"', 'data-courts-layout="scroll"',
                       'data-progress="after_next"'):
            self.assertContains(response, marker)

    def test_playwright_courts_layout_and_mobile_progress(self):
        import re
        from pathlib import Path
        from django.conf import settings
        from playwright.sync_api import sync_playwright
        from .models import Court, Schedule, ScheduleBlock
        self._add_pairs_and_matches(2)
        finished_match = Schedule.objects.filter(court=self.court).first().round_robin_match
        for index in range(6):
            court = Court.objects.create(tournament=self.tournament, name=f"終了{index}")
            Schedule.objects.create(schedule_block=self.block, court=court, order=1,
                                    round_robin_match=finished_match, finished=True)
        ScheduleBlock.objects.create(tournament=self.tournament, name="午後", display_order=2)
        html = re.sub(r'<script[^>]*src=[^>]*></script>', '',
                      self.client.get(self.urls["public_schedule"]).content.decode())
        root = Path(settings.BASE_DIR) / "core/static/core"
        with sync_playwright() as pw, pw.chromium.launch() as browser:
            page = browser.new_page(viewport={"width": 1200, "height": 900})
            errors = []
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.route("http://schedule.test/**", lambda route: route.fulfill(body=html, content_type="text/html"))

            def load():
                page.goto("http://schedule.test/")
                page.add_style_tag(path=str(root / "public_schedule_mobile.css"))
                page.add_style_tag(path=str(root / "public_schedule_map.css"))
                page.add_script_tag(path=str(root / "js/public_schedule_mobile.js"))

            load()
            page.locator('[data-public-tab="courts"]').click()
            panel = page.locator("#public-schedule-courts-panel")
            self.assertTrue(panel.is_visible())
            self.assertEqual(panel.locator("details[open]").count(), 1)
            self.assertEqual(panel.locator(".public-progress-badge").all_text_contents(), ["今", "次", "次の次"])
            self.assertEqual(panel.locator(".public-courts-pair").count(), 6)
            self.assertEqual(panel.locator("a").count(), 0)
            self.assertEqual(panel.locator(".public-courts-finished").count(), 6)
            cards = panel.locator(".public-courts-cards").first
            self.assertGreater(len(cards.evaluate("e => getComputedStyle(e).gridTemplateColumns").split()), 1)
            for note in ("map", "detail"):
                self.assertFalse(page.locator(f"#public-schedule-note-{note}").is_visible())
            page.locator('[data-courts-layout="scroll"]').click()
            self.assertEqual(panel.get_attribute("data-layout"), "scroll")
            self.assertEqual(page.locator('[data-courts-layout="scroll"]').get_attribute("aria-pressed"), "true")
            self.assertGreater(cards.evaluate("e => e.scrollWidth"), cards.evaluate("e => e.clientWidth"))
            self.assertTrue(page.evaluate("document.documentElement.scrollWidth <= innerWidth"))
            load()
            self.assertTrue(panel.is_visible())
            self.assertEqual(panel.get_attribute("data-layout"), "scroll")
            page.set_viewport_size({"width": 390, "height": 844})
            panel.wait_for(state="hidden")
            self.assertFalse(panel.is_visible())
            self.assertFalse(page.locator("#public-schedule-tabs").is_visible())
            page.locator("[data-court-target]").first.click()
            page.locator("#public-schedule-matches .public-progress-badge").first.wait_for(state="visible")
            self.assertEqual(page.locator("#public-schedule-matches .public-progress-badge").all_text_contents(), ["今", "次"])
            self.assertEqual(page.locator('#public-schedule-matches [data-progress="after_next"]').count(), 0)
            page.locator("#public-schedule-show-table").click()
            page.locator('[data-public-tab="courts"]').click()
            self.assertTrue(panel.is_visible())
            self.assertFalse(page.locator("#public-schedule-zoom").is_visible())
            page.add_init_script("""Storage.prototype.getItem = () => { throw new Error('blocked'); };
                Storage.prototype.setItem = () => { throw new Error('blocked'); };""")
            page.set_viewport_size({"width": 1200, "height": 900})
            load()
            self.assertTrue(page.locator("#public-schedule-map").is_visible())
            page.locator('[data-public-tab="courts"]').click()
            self.assertEqual(panel.get_attribute("data-layout"), "wrap")
            page.locator('[data-courts-layout="scroll"]').click()
            self.assertEqual(panel.get_attribute("data-layout"), "scroll")
            page.locator('[data-courts-layout="wrap"]').click()
            self.assertEqual(panel.get_attribute("data-layout"), "wrap")
            self.assertEqual(errors, [])

    def test_playwright_mobile_switching(self):
        import re
        from pathlib import Path
        from django.conf import settings
        from playwright.sync_api import sync_playwright
        from .models import Court, Schedule, ScheduleBlock
        # 終了カード・今・次を同じコートに揃える。
        self._add_pairs_and_matches(2)
        self._add_pairs_and_matches(3)
        schedules = list(Schedule.objects.filter(court=self.court).order_by("order"))
        schedules[0].finished = True
        schedules[0].save(update_fields=["finished"])
        later = ScheduleBlock.objects.create(tournament=self.tournament, name="午後", display_order=2)
        Schedule.objects.filter(pk__in=[s.pk for s in schedules[-3:]]).update(schedule_block=later)
        ended = Court.objects.create(tournament=self.tournament, name="A")
        Schedule.objects.create(schedule_block=self.block, court=ended, order=1,
                                round_robin_match=schedules[0].round_robin_match, finished=True)
        response = self.client.get(self.urls["public_schedule"])
        html = re.sub(r'<script[^>]*src=[^>]*></script>', '', response.content.decode())
        root = Path(settings.BASE_DIR) / "core/static/core"
        with sync_playwright() as pw, pw.chromium.launch() as browser:
            page = browser.new_page(viewport={"width": 390, "height": 844}, has_touch=True, is_mobile=True)
            errors = []
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.route("http://schedule.test/**", lambda route: route.fulfill(body=html, content_type="text/html"))
            page.route("**/iscony_v002.png", lambda route: route.fulfill(
                path=str(root / "images/iscony_v002.png"), content_type="image/png"))
            page.goto("http://schedule.test/")
            page.add_style_tag(path=str(root / "public_schedule_mobile.css"))
            page.add_script_tag(path=str(root / "js/public_schedule_mobile.js"))
            self.assertTrue(page.locator("#public-schedule-overview").is_visible())
            self.assertEqual(page.locator("[data-mobile-block][open]").count(), 1)
            target = f'#court-{self.block.pk}-{self.court.pk}'
            card = page.locator(f'[data-court-target="{target}"]')
            self.assertEqual(card.locator(".public-court-name").inner_text(), "1コート")
            self.assertEqual(card.locator(".public-progress-badge").all_text_contents(), ["今", "次"])
            self.assertIn("第2試合", card.locator(".public-court-match-heading").first.inner_text())
            self.assertEqual(card.locator(".public-court-pair").count(), 4)
            self.assertIn("L1", card.locator(".public-court-pair").first.inner_text())
            self.assertIn("当日選手", card.locator(".public-court-pair").first.inner_text())
            self.assertEqual(card.locator(".public-court-vs").all_text_contents(), ["vs", "vs"])
            self.assertEqual(card.locator(".public-court-chevron").get_attribute("aria-hidden"), "true")
            ended_card = page.locator(f'[data-court-target="#court-{self.block.pk}-{ended.pk}"]')
            self.assertEqual(ended_card.locator(".public-court-name").inner_text(), "Aコート")
            self.assertEqual(ended_card.locator(".public-court-finished").inner_text(), "全試合終了")
            self.assertEqual(ended_card.locator(".public-progress-badge").count(), 0)
            self.assertEqual(page.locator(".site-chrome").evaluate("e => getComputedStyle(e).position"), "static")
            self.assertEqual(page.locator(".site-brand img").bounding_box()["height"], 40)
            self.assertEqual(page.locator(".public-schedule-nav").first.evaluate("e => getComputedStyle(e).position"), "static")
            page.screenshot(path="/tmp/public-schedule-mobile-overview-390.png", full_page=True)
            card.click()
            page.wait_for_function("document.querySelector('#public-schedule-matches [data-progress=now]') !== null")
            self.assertTrue(page.locator("#public-schedule-court").is_visible())
            page.wait_for_function("""() => {
                const item = document.querySelector('#public-schedule-matches [data-progress=now]');
                return item && Math.abs(item.getBoundingClientRect().top - 16) < 1;
            }""")
            badge = page.locator("#public-schedule-matches [data-progress=now] .public-progress-badge")
            self.assertGreaterEqual(badge.bounding_box()["y"], 16)
            self.assertLess(badge.bounding_box()["y"] + badge.bounding_box()["height"], 844)
            page.screenshot(path="/tmp/public-schedule-mobile-court-390.png")
            self.assertEqual(page.locator("#public-schedule-matches [data-progress=now]").count(), 1)
            self.assertEqual(page.locator("#public-schedule-matches [data-progress=next]").count(), 1)
            self.assertFalse(page.locator("#public-schedule-matches details").first.get_attribute("open"))
            page.locator("#public-schedule-matches details > summary").first.click()
            self.assertTrue(page.locator("#public-schedule-matches details a").first.is_visible())
            href = page.locator("#public-schedule-matches a.public-schedule-card-link").first.get_attribute("href")
            self.assertIn("from_schedule=", href)
            page.locator("#public-schedule-show-table").click()
            self.assertTrue(page.locator("#public-schedule-map").is_visible())
            page.locator('[data-public-tab="detail"]').click()
            self.assertTrue(page.locator(".schedule-grid-table").first.is_visible())
            self.assertEqual(page.evaluate("localStorage.getItem('public-schedule-display')"), "table")
            self.assertEqual(page.locator("#public-schedule-matches a").count(), 0)
            zooms = lambda: page.locator(".schedule-grid-table").evaluate_all("tables => tables.map(t => t.style.zoom)")
            self.assertEqual(zooms(), ["1", "1"])
            page.locator("#public-schedule-zoom-in").click()
            self.assertEqual(zooms(), ["1.25", "1.25"])
            self.assertEqual(page.locator("#public-schedule-zoom-value").inner_text(), "125%")
            self.assertGreaterEqual(page.locator("#public-schedule-zoom-out").bounding_box()["width"], 44)
            # 合成touchイベントで2点だけを抑止し、倍率と上限、保存を検証する。
            prevented = page.locator(".schedule-table-wrapper").first.evaluate("""wrapper => {
                const rect = wrapper.getBoundingClientRect();
                const touch = (type, span, count = 2) => {
                    const event = new Event(type, {bubbles: true, cancelable: true});
                    const points = [
                        {clientX: rect.left + 40, clientY: rect.top + 60},
                        {clientX: rect.left + 40 + span, clientY: rect.top + 60}];
                    Object.defineProperty(event, 'touches', {value: points.slice(0, count)});
                    wrapper.dispatchEvent(event);
                    return event.defaultPrevented;
                };
                const single = touch('touchstart', 100, 1);
                const start = touch('touchstart', 100);
                const move = touch('touchmove', 200);
                touch('touchend', 0, 0);
                return [single, start, move];
            }""")
            self.assertEqual(prevented, [False, True, True])
            self.assertEqual(zooms(), ["1.5", "1.5"])
            self.assertEqual(page.evaluate("localStorage.getItem('public-schedule-table-zoom')"), "1.5")
            self.assertTrue(page.locator("#public-schedule-zoom-in").is_disabled())
            self.assertEqual(page.locator(".schedule-grid-table thead th").first.evaluate("e => getComputedStyle(e).position"), "sticky")
            wrappers = page.locator(".schedule-table-wrapper")
            self.assertEqual(wrappers.count(), 2)
            for wrapper in wrappers.all():
                self.assertEqual(wrapper.evaluate("e => getComputedStyle(e).maxHeight"), "764px")
                wrapper.scroll_into_view_if_needed()
                wrapper.evaluate("e => { e.scrollTop = 200; e.scrollLeft = 180; }")
                self.assertGreater(wrapper.evaluate("e => e.scrollTop"), 0)
                self.assertGreater(wrapper.evaluate("e => e.scrollLeft"), 0)
                header = wrapper.locator("thead th").first
                row_header = wrapper.locator("tbody th").first
                self.assertAlmostEqual(header.bounding_box()["y"], wrapper.bounding_box()["y"], delta=3)
                self.assertAlmostEqual(row_header.bounding_box()["x"], wrapper.bounding_box()["x"], delta=3)
            page.screenshot(path="/tmp/public-schedule-mobile-table-390.png")
            page.locator("#public-schedule-zoom-fit").click()
            for wrapper in wrappers.all():
                self.assertLessEqual(wrapper.locator("table").bounding_box()["width"],
                                     wrapper.evaluate("e => e.clientWidth") + 1)
            self.assertTrue(page.locator("#public-schedule-zoom-out").is_disabled())
            page.locator("#public-schedule-zoom-in").click()
            enlarged = float(zooms()[0])
            page.locator("#public-schedule-zoom-out").click()
            self.assertLess(float(zooms()[0]), enlarged)
            page.locator("#public-schedule-zoom-in").click()
            saved_zoom = zooms()
            page.reload()
            page.add_style_tag(path=str(root / "public_schedule_mobile.css"))
            page.add_script_tag(path=str(root / "js/public_schedule_mobile.js"))
            self.assertTrue(page.locator("#public-schedule-show-mobile").is_visible())
            self.assertEqual(zooms(), saved_zoom)
            page.set_viewport_size({"width": 1200, "height": 900})
            page.wait_for_function("!document.body.classList.contains('public-schedule-table-zoom')")
            self.assertEqual(zooms(), ["", ""])
            page.set_viewport_size({"width": 390, "height": 844})
            page.wait_for_function("document.body.classList.contains('public-schedule-table-zoom')")
            self.assertEqual(zooms(), saved_zoom)
            page.locator("#public-schedule-show-mobile").click()
            self.assertEqual(zooms(), ["", ""])
            self.assertFalse(page.locator("#public-schedule-zoom").is_visible())
            page.locator("#public-schedule-back").click()
            page.wait_for_function("!document.querySelector('#public-schedule-overview').hidden")
            page.evaluate("hash => { window.location.hash = hash; }", f"#schedule-{schedules[1].pk}")
            page.wait_for_function("!document.querySelector('#public-schedule-court').hidden")
            page.set_viewport_size({"width": 1200, "height": 900})
            page.locator(".schedule-grid-table").first.wait_for(state="visible")
            self.assertTrue(page.locator(".schedule-grid-table").first.is_visible())
            self.assertEqual(page.locator(".site-chrome").evaluate("e => getComputedStyle(e).position"), "static")
            self.assertEqual(page.locator(".site-chrome-sticky").evaluate("e => e.offsetHeight"), 0)
            self.assertEqual(page.locator(".public-schedule-nav").first.evaluate("e => getComputedStyle(e).position"), "sticky")
            self.assertGreater(page.locator(".site-brand img").bounding_box()["height"], 40)
            self.assertFalse(page.locator("#public-schedule-controls").is_visible())
            self.assertEqual(page.locator("#public-schedule-matches a").count(), 0)
            page.set_viewport_size({"width": 390, "height": 844})
            page.add_init_script("""for (const method of ['getItem', 'setItem']) {
                Storage.prototype[method] = () => { throw new Error('storage blocked'); };
            }""")
            page.reload()
            page.add_style_tag(path=str(root / "public_schedule_mobile.css"))
            page.add_script_tag(path=str(root / "js/public_schedule_mobile.js"))
            self.assertTrue(page.locator("#public-schedule-court").is_visible())
            page.locator("#public-schedule-show-table").click()
            self.assertTrue(page.locator("#public-schedule-court").is_visible())
            self.assertFalse(page.locator(".schedule-grid-table").first.is_visible())
            self.assertEqual(errors, [])

    def test_playwright_zoom_storage_failure_and_unsupported_browser(self):
        import re
        from pathlib import Path
        from django.conf import settings
        from playwright.sync_api import sync_playwright

        html = re.sub(r'<script[^>]*src=[^>]*></script>', '',
                      self.client.get(self.urls["public_schedule"]).content.decode())
        root = Path(settings.BASE_DIR) / "core/static/core"
        with sync_playwright() as pw, pw.chromium.launch() as browser:
            for supported in (True, False):
                with self.subTest(zoom_supported=supported):
                    page = browser.new_page(viewport={"width": 390, "height": 844},
                                            has_touch=True, is_mobile=True)
                    page.route("http://schedule.test/**", lambda route: route.fulfill(
                        body=html, content_type="text/html"))
                    page.add_init_script("""for (const method of ['getItem', 'setItem']) {
                        const original = Storage.prototype[method];
                        Storage.prototype[method] = function(key, ...args) {
                            if (key === 'public-schedule-table-zoom') throw new Error('zoom storage blocked');
                            return original.call(this, key, ...args);
                        };
                    }""")
                    if not supported:
                        page.add_init_script("CSS.supports = () => false;")
                    page.goto("http://schedule.test/")
                    page.add_style_tag(path=str(root / "public_schedule_mobile.css"))
                    page.add_script_tag(path=str(root / "js/public_schedule_mobile.js"))
                    page.locator("#public-schedule-show-table").click()
                    page.locator('[data-public-tab="detail"]').click()
                    table = page.locator(".schedule-grid-table").first
                    self.assertTrue(table.is_visible())
                    self.assertEqual(page.locator("#public-schedule-zoom").is_visible(), supported)
                    if supported:
                        self.assertEqual(table.evaluate("e => e.style.zoom"), "1")
                        page.locator("#public-schedule-zoom-in").click()
                        self.assertEqual(table.evaluate("e => e.style.zoom"), "1")
                    else:
                        self.assertEqual(table.evaluate("e => e.style.zoom"), "")
                        self.assertEqual(page.locator(".schedule-table-wrapper").first.evaluate(
                            "e => getComputedStyle(e).touchAction"), "auto")
                    page.close()

    def test_moved_cards_keep_ghost_and_origin_and_skip_ghost_for_now(self):
        from .schedule_move_tests import ScheduleMoveTests
        from .services.schedule_moves import move_schedule_with_ghost
        from .views.dashboard import _schedule_block_tables
        ScheduleMoveTests.setUp(self)
        self.tournament.is_public = True
        self.tournament.save(update_fields=["is_public"])
        move_schedule_with_ghost(self.rows[0], self.other_block, self.b, 1)
        tables = _schedule_block_tables(self.tournament)
        annotate_public_schedule(tables)
        schedules = [s for table in tables for row in table["table"] for s in row["cells"] if s]
        ghost = next(s for s in schedules if s.is_ghost)
        self.assertEqual(ghost.public_progress, "")
        self.assertEqual(next(s for s in schedules if s.pk == self.rows[1].pk).public_progress, "now")
        from django.urls import reverse
        response = self.client.get(reverse("public_schedule_view_token", args=[self.tournament.public_token]))
        self.assertContains(response, 'data-ghost="true"')
        self.assertContains(response, 'class="schedule-move-origin"')
        self.assertContains(response, f'data-schedule-block="{self.other_block.pk}"')

    def test_playwright_search_data_matching_navigation_and_storage(self):
        import json
        import re
        from pathlib import Path
        from django.conf import settings
        from playwright.sync_api import sync_playwright
        from .models import Category, LeagueEntry, ParticipantOrganizationValue, Schedule
        from .services.schedule_moves import move_schedule_with_ghost

        self._add_pairs_and_matches(2)
        self._add_pairs_and_matches(3)
        pairs = list(LeagueEntry.objects.filter(group=self.group).order_by("display_order"))
        pairs[0].pair_code = "5"
        pairs[0].save(update_fields=["pair_code"])
        pairs[2].pair_code = "15"
        pairs[2].save(update_fields=["pair_code"])
        participant = pairs[0].participant
        participant.current_player1_name = "ムラカミ"
        participant.current_player1_short_name = "ムラカミ"
        participant.save(update_fields=["current_player1_name", "current_player1_short_name"])
        ParticipantOrganizationValue.objects.filter(participant=participant, field__code="org1").update(
            current_value="正式クラブ")
        ParticipantOrganizationValue.objects.filter(participant=participant, field__code="org2").update(
            current_value="ABC・クラブ")
        other_category = Category.objects.create(tournament=self.tournament, name="別カテゴリ")
        self.bracket.category = other_category
        self.bracket.save(update_fields=["category"])
        rows = list(Schedule.objects.order_by("order"))
        rows[0].round_robin_match.pair1_games = 4
        rows[0].round_robin_match.pair2_games = 2
        rows[0].round_robin_match.save(update_fields=["pair1_games", "pair2_games"])
        move_schedule_with_ghost(rows[1], self.block, self.court, 12)
        response = self.client.get(self.urls["public_schedule"])
        html = re.sub(r'<script[^>]*src=[^>]*></script>', '', response.content.decode())
        payload = re.search(r'<script id="public-schedule-search-data"[^>]*>(.*?)</script>', html).group(1)
        data = json.loads(payload)
        entry = data["entries"][f"l{pairs[0].pk}"]
        self.assertEqual(entry[:2], [str(self.category.pk), "5"])
        self.assertTrue(any("正式クラブ" in text for text in entry[2]))
        self.assertTrue(any("ABC・クラブ" in text for text in entry[2]))
        self.assertContains(response, 'id="public-schedule-query"')
        self.assertEqual(len(data["entries"]), 12)  # repeated matches reuse entry records
        attributes = re.findall(r'\s*data-search-entries="[^"]*"', html)
        overhead = len(payload.encode()) + sum(len(value.encode()) for value in attributes)
        print(f"PUBLIC_SEARCH_HTML: {overhead} bytes for 9 matches / 12 unique entries; "
              f"2800-match linear projection: {round(overhead * 2800 / 9)} bytes (before compression, plus fixed controls)")
        root = Path(settings.BASE_DIR) / "core/static/core"
        with sync_playwright() as pw, pw.chromium.launch() as browser:
            page = browser.new_page(viewport={"width": 390, "height": 844}, has_touch=True, is_mobile=True)
            page.set_default_timeout(5000)
            errors = []
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.route("http://schedule.test/**", lambda route: route.fulfill(body=html, content_type="text/html"))

            def load():
                page.goto("http://schedule.test/")
                page.add_style_tag(path=str(root / "public_schedule_mobile.css"))
                page.add_script_tag(path=str(root / "js/public_schedule_mobile.js"))

            load()
            query = page.locator("#public-schedule-query")
            category = page.locator("#public-schedule-category")
            results = page.locator(".public-search-match")
            category.select_option(str(self.category.pk))
            self.assertTrue(page.locator("#public-schedule-overview").is_visible())
            self.assertFalse(page.locator("#public-schedule-search-results").is_visible())
            for value in ("むらかみ", "ﾑﾗｶﾐ", "ム ラ・カミ", "正式クラブ", "ａｂｃ ·くらぶ"):
                query.fill(value)
                page.wait_for_function("!document.querySelector('#public-schedule-search-results').hidden")
                self.assertEqual(results.count(), 2, value)
                self.assertFalse(page.locator("#public-schedule-overview").is_visible())
            query.fill("１５")
            self.assertEqual(results.count(), 2)
            query.fill("５")
            self.assertEqual(results.count(), 2)
            targets = results.evaluate_all("nodes => nodes.map(n => n.dataset.scheduleTarget)")
            self.assertEqual(set(targets), {f"schedule-{rows[0].pk}", f"schedule-{rows[1].pk}"})
            self.assertEqual(page.locator(".public-search-completed > summary").inner_text(), "終わった試合(1)")
            self.assertIn("4 - 2", page.locator(".public-search-completed").text_content())
            self.assertIn("あと7試合", results.first.inner_text())
            results.first.click()
            page.wait_for_function("document.querySelector('.public-search-highlight') !== null")
            self.assertEqual(page.locator("#public-schedule-matches .public-search-highlight").count(), 1)
            page.wait_for_function("""() => {
                const item = document.querySelector('.public-search-highlight');
                return item && item.getBoundingClientRect().top >= 0 && item.getBoundingClientRect().top < 844;
            }""")
            page.locator("#public-schedule-back").click()
            page.wait_for_function("!document.querySelector('#public-schedule-search-results').hidden")
            page.locator(".public-search-completed > summary").click()
            page.locator(".public-search-completed button").click()
            page.wait_for_function("document.querySelector('#public-schedule-matches details.public-search-highlight[open]') !== null")
            page.locator("#public-schedule-back").click()
            page.wait_for_function("!document.querySelector('#public-schedule-search-results').hidden")
            category.select_option(str(other_category.pk))
            self.assertEqual(results.count(), 0)
            self.assertIn("見つかりませんでした", page.locator("#public-schedule-search-results").inner_text())
            category.select_option("")
            query.fill("むらかみ")
            self.assertEqual(results.count(), 3)
            category.select_option(str(self.category.pk))
            load()
            self.assertEqual(query.input_value(), "むらかみ")
            self.assertEqual(category.input_value(), str(self.category.pk))
            self.assertEqual(results.count(), 2)
            page.locator("#public-schedule-show-table").click()
            self.assertFalse(query.is_visible())
            page.set_viewport_size({"width": 1200, "height": 900})
            self.assertFalse(query.is_visible())
            page.set_viewport_size({"width": 390, "height": 844})
            page.locator("#public-schedule-show-mobile").click()
            query.fill("")
            page.locator("#public-schedule-overview").wait_for(state="visible")
            page.add_init_script("""for (const method of ['getItem', 'setItem']) {
                const original = Storage.prototype[method];
                Storage.prototype[method] = function(key, ...args) {
                    if (key === 'public-schedule-search') throw new Error('blocked');
                    return original.call(this, key, ...args);
                };
            }""")
            load()
            self.assertEqual(query.input_value(), "")
            self.assertEqual(category.input_value(), "")
            query.fill("むらかみ")
            self.assertEqual(results.count(), 3)
            self.assertEqual(errors, [])
            page.close()
            page = browser.new_page(viewport={"width": 390, "height": 844}, java_script_enabled=False)
            page.route("**/*", lambda route: route.fulfill(body=""))
            nojs_html = html.replace("</head>", "<style>" + (root / "public_schedule_mobile.css").read_text() + "</style></head>")
            page.set_content(nojs_html, wait_until="domcontentloaded", timeout=5000)
            self.assertTrue(page.locator(".schedule-grid-table").is_visible())
            self.assertFalse(page.locator("#public-schedule-mobile").is_visible())

@override_settings(PUBLIC_VIEW_CACHE_SECONDS=0)
class PublicScheduleMapTests(TestCase):
    def setUp(self):
        from .tests import OrganizationPrefetchQueryCountTests
        self._add_pairs_and_matches = lambda batch: OrganizationPrefetchQueryCountTests._add_pairs_and_matches(self, batch)
        OrganizationPrefetchQueryCountTests.setUp(self)
        from .models import Schedule, ScheduleBlock, Court
        self.later = ScheduleBlock.objects.create(tournament=self.tournament, name="2日目", display_order=2)
        self.other_court = Court.objects.create(tournament=self.tournament, name="Bコート")
        self._add_pairs_and_matches(2)
        self.rows = list(Schedule.objects.filter(court=self.court).order_by("order"))
        match = self.rows[0].round_robin_match
        match.pair1_games, match.pair2_games = 4, 2
        match.save()
        self.rows[0].finished = True
        self.rows[0].save()
        moved = self.rows[-1]
        moved.schedule_block = self.later
        moved.court = self.other_court
        moved.order = 1
        moved.save()
        self.ghost = Schedule.all_objects.create(schedule_block=self.block, court=self.court,
                                                order=6, is_ghost=True, ghost_of=moved)
        from .models import ScheduleMoveHistory
        ScheduleMoveHistory.objects.create(
            tournament=self.tournament, schedule=moved, ghost=self.ghost,
            from_schedule_block=self.block, from_court=self.court, from_order=6,
            to_schedule_block=self.later, to_court=self.other_court, to_order=1)
        undecided = self.rows[2].tournament_match
        undecided.pair2 = None
        undecided.save()

    def map_html(self, response):
        return response.content.decode().split('<section id="public-schedule-map"', 1)[1].split('</section>', 1)[0]

    def test_public_all_map_tabs_and_read_only_no_operator_information(self):
        from django.db import connection
        from django.test.utils import CaptureQueriesContext
        from .models import TournamentColor
        # Even a tournament with no saved palette must remain read-only.
        TournamentColor.objects.filter(tournament=self.tournament).delete()
        with CaptureQueriesContext(connection) as captured:
            response = self.client.get(self.urls["public_schedule"], {"view": "block", "block": "invalid"})
        self.assertEqual(response.status_code, 200)
        markup = self.map_html(response)
        self.assertContains(response, 'data-public-tab="map"')
        self.assertContains(response, 'data-public-tab="detail"')
        self.assertContains(response, 'class="schedule-grid-table"')
        self.assertIn('data-view="all"', markup)
        self.assertIn('2日目', markup)
        self.assertNotIn('日程ごと', markup)
        self.assertIn('移動してきた試合', markup)
        self.assertIn('map-finished', markup)
        self.assertIn('class="map-moved-in"', markup)
        for forbidden in ('data-move-', 'data-score-', 'data-pdf-', 'data-referee-', 'data-map-cell=',
                          'map-match-confirmation', '/score/', '/pdf/', '/score-sheet/', '/referee/', '/move/', '審判:'):
            self.assertNotIn(forbidden, markup)
        # 公開表示は構成・進行データを書き換えない。アクセス統計の2表だけは記録する。
        allowed = (
            "SELECT", "SAVEPOINT ", "RELEASE SAVEPOINT ",
            'INSERT INTO "CORE_PUBLICACCESSCOUNT"', 'INSERT INTO "CORE_PUBLICACCESSDEVICE"',
        )
        self.assertTrue(all(q["sql"].lstrip().upper().startswith(allowed) for q in captured))
        self.assertFalse(TournamentColor.objects.filter(tournament=self.tournament).exists())
        self.assertEqual(response.content.count(b'id="public-schedule-search-data"'), 1)

    def test_dialog_contents_scores_pending_count_and_destination(self):
        import re
        response = self.client.get(self.urls["public_schedule"])
        markup = self.map_html(response)
        templates = re.findall(r'<template class="public-map-match">(.*?)</template>', markup, re.S)
        self.assertEqual(len(templates), 7)
        combined = ' '.join(templates)
        for expected in ('1 第2試合', 'L1', '当日選手', '当日所属1-org1', '元所属1-2-org1',
                         '(未定)', '4 - 2', 'このコートの今の試合です', 'このコートで、あと3試合',
                         '結果・組み合わせを見る', 'この試合は移動しました', '行き先: 2日目 Bコート 第1試合'):
            self.assertIn(expected, combined)
        # One bracket per stage: match/stage remain visible, bracket title is omitted.
        self.assertNotIn('本戦 /', combined)
        for row in self.rows:
            if row.is_round_robin:
                self.assertIn(f'?from_schedule={row.pk}#round-robin-match-{row.round_robin_match_id}', combined)
            else:
                self.assertIn(f'?from_schedule={row.pk}#tournament-match-{row.tournament_match_id}', combined)
        self.assertContains(response, 'id="public-map-dialog"')
        self.assertContains(response, 'inputmode="numeric"')
        self.assertIn('tabindex="0" role="button"', markup)

    def test_query_count_does_not_grow_per_match(self):
        from django.db import connection
        from django.test.utils import CaptureQueriesContext
        with CaptureQueriesContext(connection) as small:
            response = self.client.get(self.urls['public_schedule'])
        self._add_pairs_and_matches(3)
        with CaptureQueriesContext(connection) as large:
            larger = self.client.get(self.urls['public_schedule'])
        self.assertEqual(len(small), len(large))
        self.assertGreater(len(larger.content), len(response.content))

    def test_retirement_and_public_dialog_hide_referee(self):
        from .models import Schedule
        row = self.rows[-1]
        match = row.tournament_match
        match.pair1_games, match.pair2_games = 0, 4
        match.result_type = match.RESULT_RETIREMENT
        match.winner = match.pair2
        match.save()
        Schedule.objects.filter(pk=row.pk).update(referee_note="公開マップには出さない審判情報")
        response = self.client.get(self.urls['public_schedule'])
        markup = self.map_html(response)
        self.assertIn('R - 4', markup)
        self.assertNotIn('公開マップには出さない審判情報', markup)
        # The read-only dialog uses exactly the same public result destination.
        self.assertIn(f'?from_schedule={row.pk}#tournament-match-{match.pk}', markup)

    def test_playwright_map_search_dialog_and_zoom(self):
        import re
        from pathlib import Path
        from django.conf import settings
        from playwright.sync_api import sync_playwright
        from .models import LeagueEntry, TournamentEntry
        LeagueEntry.objects.filter(pk=self.rows[0].round_robin_match.pair1_id).update(pair_code="1")
        TournamentEntry.objects.filter(pk=self.rows[2].tournament_match.pair1_id).update(pair_code="1")
        html = re.sub(r'<script[^>]*src=[^>]*></script>', '',
                      self.client.get(self.urls['public_schedule']).content.decode())
        root = Path(settings.BASE_DIR) / 'core/static/core'
        with sync_playwright() as pw, pw.chromium.launch() as browser:
            for mobile in (False, True):
                page = browser.new_page(viewport={'width': 390 if mobile else 1600, 'height': 844 if mobile else 1000},
                                        has_touch=mobile, is_mobile=mobile)
                errors = []
                page.on('pageerror', lambda error: errors.append(str(error)))
                page.route('http://schedule.test/**', lambda route: route.fulfill(body=html, content_type='text/html'))
                def load():
                    page.add_style_tag(path=str(root / 'public_schedule_mobile.css'))
                    page.add_style_tag(path=str(root / 'public_schedule_map.css'))
                    page.add_script_tag(path=str(root / 'js/public_schedule_mobile.js'))
                page.goto('http://schedule.test/')
                load()
                if mobile:
                    self.assertTrue(page.locator('#public-schedule-overview').is_visible())
                    page.locator('#public-schedule-show-table').click()
                self.assertTrue(page.locator('#public-schedule-map').is_visible())
                self.assertTrue(page.locator('#public-schedule-note-map').is_visible())
                self.assertFalse(page.locator('#public-schedule-note-detail').is_visible())
                cell = page.locator('[data-public-map-cell].map-match').first
                cell.focus()
                page.keyboard.press('Space')
                self.assertTrue(page.locator('#public-map-dialog').is_visible())
                self.assertIn('4 - 2', page.locator('#public-map-dialog').inner_text())
                page.locator('#public-map-dialog button').click()
                page.locator('[data-public-map-cell].map-ghost').click()
                self.assertIn('行き先: 2日目 Bコート 第1試合', page.locator('#public-map-dialog').inner_text())
                page.keyboard.press('Escape')
                page.locator('#public-map-number').fill('１')
                self.assertGreater(page.locator('.public-map-highlight').count(), 0)
                self.assertIn('今の試合', page.locator('#public-map-search-results').inner_text())
                self.assertIn('あと1試合', page.locator('#public-map-search-results').inner_text())
                page.locator('#public-map-number').fill('999')
                self.assertEqual(page.locator('#public-map-search-results').inner_text(), 'これからの試合は見つかりません')
                for tab in ('map', 'detail'):
                    page.locator(f'[data-public-tab="{tab}"]').click()
                    self.assertEqual(page.locator('#public-schedule-note-map').is_visible(), tab == 'map')
                    self.assertEqual(page.locator('#public-schedule-note-detail').is_visible(), tab == 'detail')
                    if mobile:
                        table = page.locator('#public-schedule-map table' if tab == 'map' else '.schedule-grid-table').first
                        page.locator('#public-schedule-zoom-fit').click()
                        fit = float(table.evaluate('e => e.style.zoom'))
                        page.locator('#public-schedule-zoom-in').click()
                        plus = float(table.evaluate('e => e.style.zoom'))
                        self.assertGreater(plus, fit)
                        page.locator('#public-schedule-zoom-out').click()
                        self.assertLess(float(table.evaluate('e => e.style.zoom')), plus)
                page.reload()
                load()
                self.assertTrue(page.locator('#public-schedule-tables').is_visible())
                if mobile:
                    page.locator('#public-schedule-show-mobile').click()
                    self.assertTrue(page.locator('#public-schedule-overview').is_visible())
                    page.locator('#public-schedule-show-table').click()
                    self.assertTrue(page.locator('#public-schedule-map').is_visible())
                self.assertEqual(errors, [])
                page.close()

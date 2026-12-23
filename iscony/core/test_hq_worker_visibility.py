"""実際のHTMLに残る操作先をURL解決して、作業者の許可範囲と照合する。"""
from html.parser import HTMLParser
from types import SimpleNamespace
from urllib.parse import urljoin, urlsplit
from django.template import Context, Template
from django.test import TestCase, SimpleTestCase, override_settings
from django.urls import Resolver404, resolve, reverse
from .hq_worker_access import MENU_URLS, worker_can_use
from .middleware import PUBLIC_URLS
from .models import Participant, Stage, TournamentBracket, TournamentEntry, TournamentMatch, Schedule, RoundRobinMatch, ScheduleReplacementHistory
from .services.day_change_session import start
from . import test_hq_worker as worker_tests


class OperationURLs(HTMLParser):
    def __init__(self, current_path):
        super().__init__()
        self.current_path = current_path
        self.urls = []
        self.modes = set()
        self.form_method = "GET"

    def handle_starttag(self, tag, attributes):
        attrs = dict(attributes)
        if tag == "form":
            self.form_method = attrs.get("method", "GET").upper()
            self.urls.append((attrs.get("action") or self.current_path, self.form_method))
        if "data-mode" in attrs:
            self.modes.add(attrs["data-mode"])
        for key, value in attributes:
            if not value or key == "action":
                continue
            if key in {"href", "xlink:href", "formaction"} or key.startswith("data-"):
                if value.startswith("/") or value.startswith("http://testserver/"):
                    method = self.form_method if key == "formaction" else "GET"
                    self.urls.append((value, method))


@override_settings(ISCONY_LOGIN_REQUIRED=True, ISCONY_TOURNAMENT_ACCESS_CHECK=True)
class HqWorkerVisibilityTests(TestCase):
    setUpTestData = classmethod(worker_tests.HqWorkerTests.setUpTestData.__func__)
    url = worker_tests.HqWorkerTests.url
    enter = worker_tests.HqWorkerTests.enter
    menus = worker_tests.HqWorkerTests.menus

    def setUp(self):
        self.stage = self.group.stage
        self.participants = []
        for i, entry in enumerate(self.entries):
            participant = Participant.objects.create(category=self.category, entry_code=f"P{i}", player1_name=f"選手{i}")
            entry.participant = participant
            entry.save()
            self.participants.append(participant)
        self.tstage = Stage.objects.create(category=self.category, name="決勝", stage_type="tournament")
        self.bracket = TournamentBracket.objects.create(category=self.category, stage=self.tstage, name="決勝")
        entries = [TournamentEntry.objects.create(bracket=self.bracket, participant=p, pair_code=str(i+1), display_order=i+1)
                   for i, p in enumerate(self.participants)]
        self.tmatch = TournamentMatch.objects.create(bracket=self.bracket, round_number=1, match_number=1,
                                                     match_code="F1", pair1=entries[0], pair2=entries[1])
        Schedule.objects.create(schedule_block=self.block, court=self.court, order=2, tournament_match=self.tmatch)
        extra = RoundRobinMatch.objects.create(group=self.group, pair1=self.entries[0], pair2=self.entries[1],
                                                meeting_number=2, counts_for_ranking=False)
        ScheduleReplacementHistory.objects.create(
            schedule=self.schedule, original_match=self.match, replacement_match=extra,
            original_schedule_block=self.block, original_court=self.court, original_order=1)

    def pages(self):
        code, cat = self.tournament.code, self.category.pk
        return [
            ("tournament_detail", [code]), ("category_stage_overview", [cat]),
            ("category_detail", [cat]), ("tournament_bracket_detail", [code, self.bracket.pk]),
            ("schedule_view", [code]), ("schedule_progress_map", [code]),
            ("result_input_select", [code]), ("reception_match_search", [code]),
            ("bulk_score_sheet_select", [code]), ("schedule_block_detail", [code, self.block.pk]),
            ("day_player_change_category_select", [code]), ("day_player_change_list", [code, cat]),
            ("edit_day_player_change", [code, cat, self.participants[0].pk]),
            ("day_addition_category_select", [code]), ("day_addition_stage_select", [code, cat]),
            ("day_addition_edit", [code, cat, self.stage.pk]),
            ("day_addition_edit", [code, cat, self.tstage.pk]),
            ("day_addition_done", [code, cat, self.stage.pk]),
            ("day_addition_done", [code, cat, self.tstage.pk]),
            ("day_addition_discarded_all", [code, cat, self.stage.pk]),
            ("edit_group_ranking", [self.group.pk]),
            ("input_match_score", [self.match.pk]), ("input_tournament_match_score", [code, self.tmatch.pk]),
        ]

    def inspect(self, response, path):
        self.assertEqual(response.status_code, 200, path)
        path = response.request["PATH_INFO"]
        html = OperationURLs(path)
        html.feed(response.content.decode())
        forbidden = []
        for url, method in html.urls:
            try:
                match = resolve(urlsplit(urljoin("http://testserver" + path, url)).path)
            except Resolver404:
                continue  # static assets etc.
            if match.url_name in PUBLIC_URLS or match.url_name == "hq_worker_logout":
                continue
            if not worker_can_use(self.worker, match.url_name, method):
                forbidden.append((method, match.url_name, url))
        self.assertEqual(forbidden, [], response.request)
        return html

    def test_page_operation_urls_menu_matrix_and_active_day_change(self):
        self.enter()
        combinations = [[], *[[key] for key in MENU_URLS if key != "view"], list(MENU_URLS)]
        for active in (False, True):
            if active:
                start(self.tournament, self.owner)
            for menus in combinations:
                self.menus(*menus)
                for name, args in self.pages():
                    if not worker_can_use(self.worker, name):
                        continue
                    with self.subTest(active=active, menus=menus, name=name, args=args):
                        path = reverse(name, args=args)
                        response = self.client.get(path)
                        html = self.inspect(response, path)
                        if name == "schedule_view":
                            expected = {"overview"}
                            if "result_input" in menus:
                                expected.add("score")
                            if "score_sheet" in menus:
                                expected.add("pdf")
                            if "schedule_ops" in menus:
                                expected.update({"move", "undo", "referee"})
                            self.assertEqual(html.modes, expected)
                        if name == "schedule_view":
                            for query in ("?fragment=1&view=all", f"?fragment=1&view=block&block={self.block.pk}"):
                                self.inspect(self.client.get(path + query), path + query)
                        if name == "day_addition_edit" and args[-1] == self.stage.pk:
                            self.inspect(self.client.get(path + "?tab=move"), path + "?tab=move")
                        if name == "reception_match_search":
                            self.inspect(self.client.get(path, {"search_mode": "key", "match_key": self.match.match_key}, follow=True), path)
                        if active and 'class="day-change-band"' in response.content.decode():
                            self.assertContains(response, "本部が当日の変更中です")
                            self.assertNotContains(response, "終える・取りやめる →")

    def test_owner_keeps_operations_and_modes(self):
        for account in (self.owner, self.superuser):
            self.client.force_login(account)
            for name, args in self.pages():
                with self.subTest(account=account.username, name=name):
                    self.assertEqual(self.client.get(reverse(name, args=args)).status_code, 200)
        self.client.force_login(self.owner)
        code, cat = self.tournament.code, self.category.pk
        checks = [
            ("bulk_score_sheet_select", [code], "maintenance_menu"),
            ("day_addition_category_select", [code], "participant_category_select"),
            ("day_addition_category_select", [code], "day_change_session_start"),
            ("day_player_change_category_select", [code], "maintenance_menu"),
            ("category_stage_overview", [cat], "add_extra_round_robin_match"),
            ("schedule_block_detail", [code, self.block.pk], "schedule_block_maintenance"),
        ]
        for name, args, target in checks:
            response = self.client.get(reverse(name, args=args))
            self.assertEqual(response.status_code, 200)
            parser = OperationURLs(response.request["PATH_INFO"])
            parser.feed(response.content.decode())
            resolved = []
            for url, _ in parser.urls:
                try:
                    resolved.append(resolve(urlsplit(url).path).url_name)
                except Resolver404:
                    pass
            self.assertIn(target, resolved)
        response = self.client.get(self.url("schedule_view"))
        parser = OperationURLs(self.url("schedule_view"))
        parser.feed(response.content.decode())
        self.assertEqual(parser.modes, {"overview", "score", "pdf", "move", "undo", "referee"})
        start(self.tournament, self.owner)
        response = self.client.get(self.url("tournament_detail"))
        self.assertContains(response, reverse("day_change_session_detail", args=[code]))

    def test_forbidden_html_json_methods_and_tournament_boundary(self):
        self.enter()
        message = "この操作は許可されていません。本部の責任者に確認してください。"
        response = self.client.get(self.url("maintenance_menu"))
        self.assertContains(response, message, status_code=403)
        self.assertContains(response, self.url("tournament_detail"), status_code=403)
        for kwargs in ({"HTTP_ACCEPT": "application/json"}, {"HTTP_X_REQUESTED_WITH": "XMLHttpRequest"}):
            response = self.client.get(self.url("maintenance_menu"), **kwargs)
            self.assertEqual(response.status_code, 403)
            self.assertEqual(response.json(), {"success": False, "error": message})
        response = self.client.post(self.url("day_schedule_move_api"))
        self.assertEqual(response.status_code, 403)
        self.assertEqual(response.json(), {"success": False, "error": message})
        self.assertEqual(self.client.post(self.url("schedule_view")).status_code, 403)
        self.assertEqual(self.client.head(self.url("schedule_view")).status_code, 200)
        for path in [self.url("maintenance_menu", self.foreign.code), "/unknown-hq-path/", "/isconyadm/",
                     self.url("tournament_list"), reverse("login")]:
            self.assertEqual(self.client.get(path).status_code, 404, path)

    def test_tag_and_permission_contract(self):
        template = Template("{% load core_extras %}{% can_use 'schedule_view' method as ok %}{{ ok }}")
        for worker, method, expected in [(None, "POST", "True"), (self.worker, "POST", "False"),
                                         (self.worker, "HEAD", "True"), (self.worker, "GET", "True")]:
            self.assertEqual(template.render(Context({"request": SimpleNamespace(hq_worker=worker), "method": method})), expected)
        self.assertFalse(worker_can_use(self.worker, "unknown"))

    def test_blocked_write_page_has_only_permitted_links(self):
        self.menus("result_input")
        self.enter()
        start(self.tournament, self.owner)
        path = self.url("input_match_score", self.match.pk)
        response = self.client.post(path)
        self.assertEqual(response.status_code, 423)
        self.assertNotContains(response, "終える・取りやめる →", status_code=423)
        self.assertNotContains(response, self.url("day_addition_category_select"), status_code=423)


    def test_day_change_warning_links_follow_permissions(self):
        from django.contrib.messages import get_messages
        from django.contrib.messages.storage.fallback import FallbackStorage
        from django.test import RequestFactory
        from django.template.loader import render_to_string
        from .views.day_addition import add_rank_warning, rank_warnings
        impact = {
            "references": [{"stage": self.stage, "rank": 1},
                           {"stage": self.tstage, "bracket": self.bracket, "rank": 1},
                           {"block": self.block, "rank": 1}],
            "group_name": self.group.name, "after": 0,
        }
        for menus in (["day_change"], ["day_change", "schedule_ops"], list(MENU_URLS)):
            self.menus(*menus)
            request = RequestFactory().get("/")
            request.hq_worker = self.worker
            request.session = {}
            request._messages = FallbackStorage(request)
            warnings = rank_warnings(impact, "move")
            html = render_to_string("core/day_group_change_confirm.html", {
                "tournament": self.tournament, "category": self.category, "stage": self.stage,
                "plan": {"groups": []}, "warnings": warnings,
            }, request=request)
            for warning in warnings:
                allowed = worker_can_use(self.worker, warning["url_name"])
                self.assertEqual(f'href="{warning["url"]}"' in html, allowed)
                add_rank_warning(request, warning)
            messages = list(get_messages(request))
            for warning, message in zip(warnings, messages):
                self.assertEqual("<a " in str(message), worker_can_use(self.worker, warning["url_name"]))


class ScheduleModeFallbackTests(SimpleTestCase):
    def test_saved_default_and_unavailable_modes_in_actual_javascript(self):
        import shutil
        import subprocess
        from pathlib import Path
        from django.template.loader import get_template
        node = shutil.which("node")
        if node is None:
            self.skipTest("Node.js is needed to execute the schedule JavaScript")
        template = Path(get_template("core/schedule.html").origin.name).read_text()
        initialization = template.split('        const storageKey = "scheduleOperationMode";', 1)[1]
        initialization = initialization.split("        function canOperate", 1)[0]
        script = """
const assert = require("node:assert/strict");
function choose(modes, savedMode, fail) {
    const modeButtons = modes.map(mode => ({dataset: {mode}}));
    const localStorage = {getItem() { if (fail) throw Error("storage disabled"); return savedMode; }};
    const storageKey = "scheduleOperationMode";
    INITIALIZATION
    return selectedMode;
}
for (const modes of [
    ["overview"], ["score", "overview"], ["overview", "pdf"],
    ["overview", "move", "referee"], ["score", "overview", "pdf", "move", "referee"]
]) {
    const fallback = modes.includes("score") ? "score" : "overview";
    for (const saved of [null, "score", "overview", "pdf", "move", "referee", "unknown"]) {
        assert.equal(choose(modes, saved, false), modes.includes(saved) ? saved : fallback);
        assert.equal(choose(modes, saved, true), fallback);
    }
}
""".replace("INITIALIZATION", initialization)
        result = subprocess.run([node, "-e", script], text=True, capture_output=True, timeout=10)
        self.assertEqual(result.returncode, 0, result.stderr)

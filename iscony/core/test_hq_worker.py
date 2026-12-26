"""本部作業者の認証・許可範囲・履歴・保存対象の契約。"""
import json
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.http import Http404
from django.test import Client, RequestFactory, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from .hq_worker_access import (MENU_URLS, OWNER_ONLY_URLS, WORKER_SESSION_KEY,
                               VERSION_SESSION_KEY, allowed_urls, worker_can_use)
from .middleware import TournamentAccessMiddleware
from .models import (Category, Court, Group, HqWorker, LeagueEntry, RoundRobinMatch,
                     Schedule, ScheduleBlock, ScheduleMoveHistory, Stage, Tournament)
from .services import backups
from .services.operations import clone_tournament_without_results
from .services.snapshots import build_tournament_snapshot_payload


@override_settings(ISCONY_LOGIN_REQUIRED=True, ISCONY_TOURNAMENT_ACCESS_CHECK=True)
class HqWorkerTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.owner = get_user_model().objects.create_user("hq-owner")
        cls.other_owner = get_user_model().objects.create_user("hq-other")
        cls.superuser = get_user_model().objects.create_superuser("hq-root", password="secret")
        cls.tournament = Tournament.objects.create(name="本部大会", code="HQ", owner=cls.owner)
        cls.foreign = Tournament.objects.create(name="別大会", code="OTHER-HQ", owner=cls.other_owner)
        cls.category = Category.objects.create(tournament=cls.tournament, name="一般")
        stage = Stage.objects.create(category=cls.category, name="予選", stage_type="league")
        cls.group = Group.objects.create(category=cls.category, stage=stage, name="A")
        cls.entries = [LeagueEntry.objects.create(category=cls.category, group=cls.group, pair_code=str(i)) for i in range(2)]
        cls.match = RoundRobinMatch.objects.create(group=cls.group, pair1=cls.entries[0], pair2=cls.entries[1])
        cls.block = ScheduleBlock.get_default(cls.tournament)
        cls.court = Court.objects.create(tournament=cls.tournament, name="1")
        cls.other_court = Court.objects.create(tournament=cls.tournament, name="2")
        cls.schedule = Schedule.objects.create(schedule_block=cls.block, court=cls.court, order=1, round_robin_match=cls.match)
        cls.worker = HqWorker.objects.create(tournament=cls.tournament, name="受付係", passcode="01234567")

    def url(self, name, *args):
        return reverse(name, args=(() if name in {"hq_worker_logout", "tournament_list"} else args or [self.tournament.code]))

    def enter(self, client=None):
        return (client or self.client).post(self.url("hq_worker_entry", self.worker.entry_token), {"passcode": self.worker.passcode})

    def menus(self, *keys):
        self.worker.menus = list(keys)
        self.worker.save()

    def test_generated_secrets_and_unique_name(self):
        worker = HqWorker.objects.create(tournament=self.foreign, name=self.worker.name)
        self.assertRegex(worker.passcode, r"^[0-9]{8}$")
        self.assertGreaterEqual(len(worker.entry_token), 32)
        duplicate = HqWorker(tournament=self.tournament, name=self.worker.name)
        with self.assertRaisesMessage(ValidationError, "この大会には同じ名前の本部作業者"):
            duplicate.full_clean()

    def test_unknown_inactive_entry_and_wrong_code(self):
        self.assertEqual(self.client.get(self.url("hq_worker_entry", "unknown")).status_code, 404)
        url = self.url("hq_worker_entry", self.worker.entry_token)
        self.assertEqual(self.client.get(url).status_code, 200)
        self.assertContains(self.client.post(url, {"passcode": "wrong"}), "パスコードを確認")
        self.assertNotIn(WORKER_SESSION_KEY, self.client.session)
        self.worker.is_active = False
        self.worker.save()
        for method in (self.client.get, self.client.post):
            self.assertEqual(method(url).status_code, 404)

    def test_ten_failures_lock_and_expiry(self):
        url = self.url("hq_worker_entry", self.worker.entry_token)
        now = timezone.now()
        with patch("core.views.hq_worker.timezone.now", return_value=now):
            for _ in range(10):
                self.client.post(url, {"passcode": "wrong"})
            self.worker.refresh_from_db()
            self.assertEqual(self.worker.failed_attempts, 10)
            self.assertEqual(self.worker.locked_until, now + timedelta(minutes=15))
            self.assertContains(self.enter(), "しばらくしてからもう一度入力してください")
        with patch("core.views.hq_worker.timezone.now", return_value=now + timedelta(minutes=15, seconds=1)):
            self.assertEqual(self.enter().status_code, 302)
        self.worker.refresh_from_db()
        self.assertEqual(self.worker.failed_attempts, 0)
        self.assertIsNone(self.worker.locked_until)

    def test_success_cycles_session_browser_expiry_logout(self):
        session = self.client.session
        session["old"] = True
        session.save()
        old_key = session.session_key
        self.assertRedirects(self.enter(), self.url("tournament_detail"), fetch_redirect_response=False)
        session = self.client.session
        self.assertNotEqual(session.session_key, old_key)
        self.assertEqual(session[WORKER_SESSION_KEY], self.worker.pk)
        self.assertEqual(session[VERSION_SESSION_KEY], 1)
        self.assertTrue(session.get_expire_at_browser_close())
        self.assertEqual(self.client.get(self.url("hq_worker_logout")).status_code, 405)
        self.assertEqual(self.client.post(self.url("hq_worker_logout")).status_code, 200)
        self.assertNotIn(WORKER_SESSION_KEY, self.client.session)
        self.assertNotIn(VERSION_SESSION_KEY, self.client.session)

    def test_default_read_only_owner_foreign_and_unrelated_denied(self):
        self.enter()
        for name, args in (("tournament_detail", ()), ("category_stage_overview", (self.category.pk,)),
                           ("category_detail", (self.category.pk,)), ("schedule_view", ()),
                           ("schedule_print", ()), ("schedule_progress_map", ())):
            url = self.url(name, *args)
            self.assertEqual(self.client.get(url).status_code, 200, name)
            self.assertEqual(self.client.post(url).status_code, 403, name)
        for url in (self.url("tournament_settings"), self.url("tournament_list"), self.url("result_input_select"),
                    self.url("tournament_detail", self.foreign.code), "/isconyadm/", self.url("hq_worker_list")):
            self.assertEqual(self.client.get(url).status_code,
                             404 if url in (self.url("tournament_list"), self.url("tournament_detail", self.foreign.code), "/isconyadm/") else 403, url)

    def test_every_menu_boundary_all_methods_and_cross_tournament(self):
        middleware = TournamentAccessMiddleware(lambda r: None)
        for menu, names in MENU_URLS.items():
            self.worker.menus = [] if menu == "view" else [menu]
            for name in names:
                for method in ("GET", "HEAD", "POST"):
                    request = RequestFactory().generic(method, "/")
                    request.hq_worker = self.worker
                    request.resolver_match = SimpleNamespace(url_name=name, namespace="")
                    with patch("core.middleware.resolve_request_tournament", return_value=self.tournament):
                        if menu == "view" and method == "POST" and name != "category_print_settings_api":
                            self.assertEqual(middleware.process_view(request, None, (), {}).status_code, 403)
                        else:
                            self.assertIsNone(middleware.process_view(request, None, (), {}))
                    with patch("core.middleware.resolve_request_tournament", return_value=self.foreign):
                        with self.assertRaises(Http404):
                            middleware.process_view(request, None, (), {})
        self.worker.menus = list(MENU_URLS)
        for name in OWNER_ONLY_URLS:
            request = RequestFactory().get("/")
            request.hq_worker = self.worker
            request.resolver_match = SimpleNamespace(url_name=name, namespace="")
            with patch("core.middleware.resolve_request_tournament", return_value=self.tournament):
                self.assertEqual(middleware.process_view(request, None, (), {}).status_code, 403)

    def test_live_menu_changes_and_unknown_keys(self):
        self.enter()
        url = self.url("result_input_select")
        self.assertEqual(self.client.get(url).status_code, 403)
        self.menus("result_input", "unknown", {"bad": "value"})
        self.assertEqual(self.client.get(url).status_code, 200)
        self.menus()
        self.assertEqual(self.client.get(url).status_code, 403)

    def test_result_input_worker_can_retire_and_cancel_retirement(self):
        self.menus("result_input")
        self.enter()
        entry = self.entries[0]
        action_url = self.url("league_entry_action", entry.pk)
        retire_url = self.url("retire_pair", entry.pk)
        cancel_url = self.url("cancel_retire_pair", entry.pk)
        self.assertContains(self.client.get(action_url), f'action="{retire_url}"')
        self.assertRedirects(self.client.post(retire_url),
                             f'{self.url("category_detail", self.category.pk)}#group-{self.group.pk}',
                             fetch_redirect_response=False)
        entry.refresh_from_db()
        self.match.refresh_from_db()
        self.assertTrue(entry.retired)
        self.assertTrue(self.match.completed)
        self.assertEqual(self.match.result_type, RoundRobinMatch.RESULT_RETIREMENT)
        self.assertEqual((self.match.pair1_games, self.match.pair2_games),
                         (0, self.match.winning_games()))
        self.assertContains(self.client.get(action_url), f'action="{cancel_url}"')
        self.assertEqual(self.client.post(cancel_url).status_code, 302)
        entry.refresh_from_db()
        self.match.refresh_from_db()
        self.assertFalse(entry.retired)
        self.assertFalse(self.match.completed)
        self.assertEqual(self.match.result_type, RoundRobinMatch.RESULT_NORMAL)
        self.assertIsNone(self.match.pair1_games)
        self.assertIsNone(self.match.pair2_games)

    def test_worker_without_result_input_cannot_retire_or_cancel(self):
        self.menus("score_sheet", "schedule_ops", "day_change")
        self.enter()
        entry = self.entries[0]
        for retired in (False, True):
            LeagueEntry.objects.filter(pk=entry.pk).update(retired=retired)
            for name in ("league_entry_action", "retire_pair", "cancel_retire_pair"):
                for method in (self.client.get, self.client.post):
                    with self.subTest(retired=retired, name=name, method=method.__name__):
                        self.assertEqual(method(self.url(name, entry.pk)).status_code, 403)
            entry.refresh_from_db()
            self.assertEqual(entry.retired, retired)
        self.match.refresh_from_db()
        self.assertIsNone(self.match.pair1_games)
        self.assertIsNone(self.match.pair2_games)

    def test_each_menu_real_page_and_navigation(self):
        self.enter()
        self.menus("score_sheet", "schedule_ops", "day_change", "result_input")
        for name in ("bulk_score_sheet_select", "day_player_change_category_select", "day_addition_category_select"):
            self.assertEqual(self.client.get(self.url(name)).status_code, 200, name)
        self.assertEqual(self.client.get(self.url("schedule_block_detail", self.tournament.code, self.block.pk)).status_code, 200)
        response = self.client.get(self.url("tournament_detail"))
        self.assertContains(response, self.worker.name)
        self.assertContains(response, "退出")
        # Common chrome follows the same URL permission policy.
        chrome = response.content.decode().split('{% block content %}')[0].split('<h2')[0]
        for name in ("tournament_settings", "maintenance_menu", "tournament_snapshot_list"):
            self.assertNotIn('href="' + self.url(name) + '"', chrome)

    def test_account_session_takes_priority(self):
        self.enter()
        self.client.force_login(self.other_owner)
        self.assertEqual(self.client.get(self.url("tournament_detail")).status_code, 404)
        self.assertEqual(self.client.get(self.url("tournament_detail", self.foreign.code)).status_code, 200)
        self.assertIn(WORKER_SESSION_KEY, self.client.session)

    def test_manage_permissions_create_edit_duplicate_qr(self):
        self.client.force_login(self.other_owner)
        self.assertEqual(self.client.get(self.url("hq_worker_list")).status_code, 404)
        self.client.force_login(self.owner)
        response = self.client.get(self.url("hq_worker_list"))
        self.assertContains(response, "data:image/svg+xml;base64,")
        self.assertContains(response, "http://testserver" + self.url("hq_worker_entry", self.worker.entry_token))
        self.assertContains(response, self.worker.passcode)
        self.assertContains(self.client.post(self.url("hq_worker_list"), {"name": self.worker.name}), "この大会には同じ名前")
        self.assertEqual(self.client.post(self.url("hq_worker_list"), {"name": "記録係", "menus": ["result_input"]}).status_code, 302)
        self.assertTrue(HqWorker.objects.filter(name="記録係").exists())
        url = self.url("hq_worker_edit", self.tournament.code, self.worker.pk)
        self.assertEqual(self.client.post(url, {"name": "変更後", "menus": ["day_change"]}).status_code, 302)
        self.worker.refresh_from_db()
        self.assertEqual(self.worker.menus, ["day_change"])
        self.client.force_login(self.superuser)
        self.assertEqual(self.client.get(self.url("hq_worker_list")).status_code, 200)

    def test_rotation_and_stop_invalidate_next_request(self):
        owner_client = Client()
        owner_client.force_login(self.owner)
        for action in ("token", "passcode", "toggle"):
            self.worker.refresh_from_db()
            token, passcode, version = self.worker.entry_token, self.worker.passcode, self.worker.session_version
            self.enter()
            url = self.url("hq_worker_action", self.tournament.code, self.worker.pk, action)
            self.assertEqual(owner_client.get(url).status_code, 405)
            self.assertEqual(owner_client.post(url).status_code, 302)
            self.worker.refresh_from_db()
            self.assertEqual(self.worker.session_version, version + 1)
            self.assertEqual(self.client.get(self.url("tournament_detail")).status_code, 302)
            self.assertNotIn(WORKER_SESSION_KEY, self.client.session)
            if action == "token":
                self.assertNotEqual(self.worker.entry_token, token)
                self.assertEqual(self.client.get(self.url("hq_worker_entry", token)).status_code, 404)
            if action == "passcode":
                self.assertNotEqual(self.worker.passcode, passcode)
                self.assertContains(self.client.post(self.url("hq_worker_entry", self.worker.entry_token), {"passcode": passcode}), "パスコードを確認")
        owner_client.post(url)  # resume, still invalidated
        self.assertNotIn(WORKER_SESSION_KEY, self.client.session)

    def test_worker_cannot_change_self_or_other_worker(self):
        self.menus(*MENU_URLS)
        self.enter()
        for name, args in (("hq_worker_list", ()), ("hq_worker_edit", (self.tournament.code, self.worker.pk)),
                           ("hq_worker_action", (self.tournament.code, self.worker.pk, "delete"))):
            self.assertEqual(self.client.post(self.url(name, *args)).status_code, 403)

    def test_targeted_undo_permissions_and_data(self):
        from .services.schedule_moves import move_schedule_with_ghost
        history = move_schedule_with_ghost(self.schedule, self.block, self.other_court, 1)
        self.menus()
        self.enter()
        page = self.client.get(self.url("schedule_view"))
        self.assertNotContains(page, 'data-mode="undo"')
        self.assertNotContains(page, "data-undo-move")
        payload = json.dumps({"history_id": history.pk})
        self.assertEqual(self.client.post(self.url("undo_schedule_move_api"), payload,
                         content_type="application/json").status_code, 403)
        self.menus("schedule_ops")
        page = self.client.get(self.url("schedule_view"))
        self.assertContains(page, 'data-mode="undo"')
        self.assertContains(page, "data-undo-move")
        self.assertEqual(self.client.post(self.url("undo_schedule_move_api"), payload,
                         content_type="application/json").status_code, 200)

    def test_move_undo_audit_survives_worker_deletion(self):
        self.menus("schedule_ops")
        self.enter()
        response = self.client.post(self.url("day_schedule_move_api"), json.dumps({
            "schedule_id": self.schedule.pk, "target_block_id": self.block.pk,
            "target_court_id": self.other_court.pk, "target_order": 1,
        }), content_type="application/json")
        self.assertEqual(response.status_code, 200)
        history = ScheduleMoveHistory.objects.get()
        self.assertIsNone(history.created_by)
        self.assertEqual(history.created_by_worker_name, self.worker.name)
        self.assertEqual(self.client.post(self.url("undo_schedule_move_api")).status_code, 200)
        self.worker.delete()
        history.refresh_from_db()
        self.assertEqual(history.created_by_worker_name, "受付係")

    def test_day_change_session_still_blocks_worker_result_writes(self):
        from .services.day_change_session import start
        start(self.tournament, self.owner)
        self.menus("result_input", "day_change")
        self.enter()
        response = self.client.post(self.url("input_match_score", self.match.pk))
        self.assertEqual(response.status_code, 423)
        self.assertEqual(self.client.post(self.url("day_change_session_finish")).status_code, 403)

    def test_backup_file_restore_old_schema_clone_and_snapshot_exclusions(self):
        backup = backups.create_tournament_backup(self.tournament, label="保存")
        self.assertNotIn("core.hqworker", [obj["model"] for obj in backup.payload])
        with self.assertRaises(ValidationError):
            backups._validate_payload_models([{"model": "core.hqworker"}])
        self.client.force_login(self.owner)
        response = self.client.get(self.url("tournament_backup_download", self.tournament.code, backup.pk))
        self.assertEqual(response.status_code, 200)
        data = json.loads(response.content)
        self.assertNotIn("core.hqworker", [obj["model"] for obj in data["objects"]])
        self.assertNotIn(self.worker.entry_token, response.content.decode())
        before = HqWorker.objects.values().get(pk=self.worker.pk)
        backups.restore_tournament_backup(backup)
        self.assertEqual(HqWorker.objects.values().get(pk=self.worker.pk), before)
        # Older backup lacks the added non-null column; deserialization uses its default.
        from .services.schedule_moves import move_schedule_with_ghost
        self.schedule.refresh_from_db()
        history = move_schedule_with_ghost(self.schedule, self.block, self.other_court, 1, worker_name=self.worker.name)
        old = backups.create_tournament_backup(self.tournament, label="旧形式")
        old.schema_version = "0084_tournament_ownership"
        for obj in old.payload:
            if obj["model"] == "core.schedulemovehistory":
                obj["fields"].pop("created_by_worker_name")
        old.save()
        backups.restore_tournament_backup(old)
        history.refresh_from_db()
        self.assertEqual(history.created_by_worker_name, "")
        clone = clone_tournament_without_results(self.tournament, name="複製大会", code="HQ-COPY", owner=self.owner)
        self.assertFalse(HqWorker.objects.filter(tournament=clone).exists())
        self.assertNotIn("core.hqworker", json.dumps(build_tournament_snapshot_payload(self.tournament)))
        self.assertEqual(HqWorker.objects.values().get(pk=self.worker.pk), before)

    def test_invalid_deleted_and_stopped_worker_session_is_cleared(self):
        for worker_id, version in (("bad", 1), (9999999, 1), (self.worker.pk, 999)):
            session = self.client.session
            session[WORKER_SESSION_KEY] = worker_id
            session[VERSION_SESSION_KEY] = version
            session.save()
            self.assertEqual(self.client.get(self.url("tournament_detail")).status_code, 302)
            self.assertNotIn(WORKER_SESSION_KEY, self.client.session)
            self.assertNotIn(VERSION_SESSION_KEY, self.client.session)
        self.enter()
        HqWorker.objects.filter(pk=self.worker.pk).update(is_active=False)
        self.assertEqual(self.client.get(self.url("tournament_detail")).status_code, 302)
        self.assertNotIn(WORKER_SESSION_KEY, self.client.session)

    def test_success_before_lock_resets_failures_and_expired_lock_restarts_count(self):
        HqWorker.objects.filter(pk=self.worker.pk).update(failed_attempts=9)
        self.enter()
        self.worker.refresh_from_db()
        self.assertEqual(self.worker.failed_attempts, 0)
        HqWorker.objects.filter(pk=self.worker.pk).update(failed_attempts=10, locked_until=timezone.now()-timedelta(seconds=1))
        self.client.post(self.url("hq_worker_entry", self.worker.entry_token), {"passcode": "wrong"})
        self.worker.refresh_from_db()
        self.assertEqual(self.worker.failed_attempts, 1)
        self.assertIsNone(self.worker.locked_until)

    def test_csrf_required_for_entry_and_exit(self):
        client = Client(enforce_csrf_checks=True)
        url = self.url("hq_worker_entry", self.worker.entry_token)
        self.assertEqual(client.post(url, {"passcode": self.worker.passcode}).status_code, 403)
        client.get(url)
        token = client.cookies["csrftoken"].value
        self.assertEqual(client.post(url, {"passcode": self.worker.passcode, "csrfmiddlewaretoken": token}).status_code, 302)
        self.assertEqual(client.post(self.url("hq_worker_logout")).status_code, 403)
        self.assertEqual(client.post(self.url("hq_worker_logout"), {"csrfmiddlewaretoken": token}).status_code, 200)

    def test_result_save_and_referee_write_without_account(self):
        from .models import Participant
        for i, entry in enumerate(self.entries):
            entry.participant = Participant.objects.create(category=self.category, entry_code=str(i), player1_name=f"選手{i}")
            entry.save()
        self.menus("result_input", "schedule_ops")
        self.enter()
        response = self.client.post(self.url("input_match_score", self.match.pk),
                                    {"pair1_games": self.match.winning_games(), "pair2_games": 0})
        self.assertEqual(response.status_code, 302)
        self.match.refresh_from_db()
        self.assertEqual(self.match.pair1_games, self.match.winning_games())
        self.assertEqual(self.match.pair2_games, 0)
        self.assertEqual(self.client.post(self.url("update_schedule_status", self.schedule.pk, "called")).status_code, 302)
        self.schedule.refresh_from_db()
        self.assertTrue(self.schedule.called)
        self.assertEqual(self.client.post(self.url("set_schedule_referee_api", self.tournament.code, self.schedule.pk),
                                         {"referee_note": "記録係"}).status_code, 200)
        self.schedule.refresh_from_db()
        self.assertEqual(self.schedule.referee_note, "記録係")

    def test_worker_deleted_by_owner_invalidates_and_other_owner_actions_denied(self):
        self.enter()
        owner_client = Client()
        url = self.url("hq_worker_action", self.tournament.code, self.worker.pk, "delete")
        owner_client.force_login(self.other_owner)
        self.assertEqual(owner_client.post(url).status_code, 404)
        owner_client.force_login(self.owner)
        self.assertEqual(owner_client.post(url).status_code, 302)
        self.assertFalse(HqWorker.objects.filter(pk=self.worker.pk).exists())
        self.assertEqual(self.client.get(self.url("tournament_detail")).status_code, 302)
        self.assertNotIn(WORKER_SESSION_KEY, self.client.session)

    def test_owner_menu_edit_applies_to_existing_worker_session(self):
        self.enter()
        owner_client = Client()
        owner_client.force_login(self.owner)
        url = self.url("hq_worker_edit", self.tournament.code, self.worker.pk)
        self.assertEqual(owner_client.post(url, {"name": self.worker.name, "menus": ["score_sheet"]}).status_code, 302)
        self.assertEqual(self.client.get(self.url("bulk_score_sheet_select")).status_code, 200)
        self.assertEqual(owner_client.post(url, {"name": self.worker.name, "menus": []}).status_code, 302)
        self.assertEqual(self.client.get(self.url("bulk_score_sheet_select")).status_code, 403)

    @override_settings(PUBLIC_VIEW_CACHE_SECONDS=60)
    def test_public_cache_does_not_contain_worker_identity_or_private_navigation(self):
        from django.core.cache import cache
        cache.clear()
        self.tournament.is_public = True
        self.tournament.save()
        self.enter()
        url = self.url("public_tournament_detail", self.tournament.public_token)
        for client in (self.client, Client()):
            response = client.get(url)
            self.assertEqual(response.status_code, 200)
            self.assertNotContains(response, self.worker.name)
            self.assertNotContains(response, self.url("hq_worker_logout"))
            self.assertNotContains(response, self.url("result_input_select"))
        cache.clear()

"""当日の変更の境界、復元、および全URLの分類。"""
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.test import TestCase, override_settings
from django.urls import URLResolver, get_resolver, reverse
from django.utils import timezone

from . import day_addition_tests as day_tests
from .middleware import (DAY_CHANGE_BLOCKED_MESSAGE, PUBLIC_URLS, TOURNAMENT_UNRELATED_URLS,
                         TOURNAMENT_URL_LOOKUPS, resolve_request_tournament)
from .models import (Category, Court, DayChangeRecord, DayChangeSession, Group, LeagueEntry,
                     OperationSnapshot, RoundRobinMatch, Schedule, ScheduleReplacementHistory,
                     Stage, Tournament, TournamentBackup, TournamentBracket, TournamentEntry)
from .services import day_addition, day_change_session as service, tournament_day_addition
from .services.backups import (_deserialize_backup, _validate_payload_models,
                              collect_tournament_objects, create_tournament_backup)
from .services.snapshots import create_tournament_snapshot


@override_settings(ISCONY_LOGIN_REQUIRED=False)
class DayChangeSessionTests(TestCase):
    def setUp(self):
        day_tests.DayAdditionTests.setUp(self)
        DayChangeSession.objects.all().delete()
        self.user = get_user_model().objects.create_user(username="session-operator")

    url = day_tests.DayAdditionTests.url

    def session_url(self, operation):
        return reverse(f"day_change_session_{operation}", args=[self.tournament.code])

    def state(self):
        return {model.__name__: list(model.objects.order_by("pk").values()) for model in
                (Tournament, Category, Stage, Group, LeagueEntry, RoundRobinMatch, Schedule, DayChangeRecord)}

    def test_start_backup_duplicate_and_unique_constraint(self):
        session = service.start(self.tournament, self.user)
        self.assertEqual(service.active_session(self.tournament), session)
        self.assertEqual(session.started_by, self.user)
        self.assertEqual(session.start_backup.kind, TournamentBackup.KIND_AUTO_BEFORE_DAY_CHANGE_SESSION)
        self.assertEqual(session.start_backup.get_kind_display(), "当日の変更開始前自動")
        self.assertNotIn("core.daychangesession", [r["model"] for r in session.start_backup.payload])
        with self.assertRaises(ValidationError):
            service.start(self.tournament, self.user)
        self.assertEqual(TournamentBackup.objects.count(), 1)
        with self.assertRaises(IntegrityError), transaction.atomic():
            DayChangeSession.objects.create(tournament=self.tournament)

    def test_finish_and_rollback_require_active_session(self):
        for operation in (service.finish, service.rollback):
            with self.assertRaises(ValidationError):
                operation(self.tournament, self.user)

    def test_start_failure_is_atomic(self):
        with patch("core.services.day_change_session.DayChangeSession.objects.create", side_effect=ValidationError("失敗")):
            with self.assertRaises(ValidationError):
                service.start(self.tournament, self.user)
        self.assertFalse(TournamentBackup.objects.exists())
        self.assertIsNone(service.active_session(self.tournament))

    def test_rollback_missing_backup_and_failure_leave_session_active(self):
        session = service.start(self.tournament, self.user)
        before = self.state()
        with patch("core.services.day_change_session.restore_tournament_backup", side_effect=ValidationError("失敗")):
            with self.assertRaises(ValidationError):
                service.rollback(self.tournament, self.user)
        self.assertEqual(self.state(), before)
        self.assertEqual(service.active_session(self.tournament), session)
        session.start_backup.delete()
        with self.assertRaises(ValidationError):
            service.rollback(self.tournament, self.user)
        self.assertEqual(service.active_session(self.tournament), session)

    def test_failed_end_rolls_back_restore_and_keeps_changes_active(self):
        self.stage.draw_confirmed_at = timezone.now()
        self.stage.save(update_fields=["draw_confirmed_at"])
        session = service.start(self.tournament, self.user)
        entry = self.groups[0].leagueentry_set.first()
        day_addition.move(self.stage, entry.pk, self.groups[1].pk)
        changed = self.state()
        backups = list(TournamentBackup.objects.values_list("pk", flat=True))
        with patch("core.services.day_change_session._end", side_effect=ValidationError("終了失敗")):
            with self.assertRaises(ValidationError):
                service.rollback(self.tournament, self.user)
        self.assertEqual(self.state(), changed)
        self.assertEqual(list(TournamentBackup.objects.values_list("pk", flat=True)), backups)
        self.assertEqual(service.active_session(self.tournament), session)

    def test_backup_excludes_sessions_and_rejects_injected_session(self):
        session = service.start(self.tournament, self.user)
        self.assertNotIn(session, collect_tournament_objects(self.tournament))
        backup = create_tournament_backup(self.tournament, label="変更中")
        from django.core import serializers
        payload = serializers.serialize("python", [session])
        with self.assertRaises(ValidationError):
            _validate_payload_models(payload)
        backup.payload.extend(payload)
        with self.assertRaises(ValidationError):
            _deserialize_backup(backup, "default")

    def test_day_services_require_session_without_changing_data(self):
        entry = self.groups[0].leagueentry_set.first()
        bracket = TournamentBracket.objects.create(category=self.category, stage=self.stage, name="表")
        before = self.state()
        calls = [
            lambda: day_addition.add(self.stage, [], []),
            lambda: day_addition.cancel(self.stage, entry.pk),
            lambda: day_addition.move(self.stage, entry.pk, self.groups[1].pk),
            lambda: day_addition.swap(self.stage, entry.pk, self.groups[1].leagueentry_set.first().pk),
            lambda: day_addition.apply_changes(self.stage, [], "move"),
            lambda: tournament_day_addition.add(bracket, None, None, {}),
            lambda: tournament_day_addition.cancel(bracket, 0),
        ]
        for call in calls:
            with self.subTest(call=call), self.assertRaisesMessage(ValidationError, service.SESSION_REQUIRED):
                call()
            self.assertEqual(self.state(), before)
        self.assertFalse(TournamentBackup.objects.exists())

    def test_writes_blocked_then_finish_reopens_them(self):
        service.start(self.tournament, self.user)
        match = RoundRobinMatch.objects.first()
        urls = [
            (reverse("input_match_score", args=[match.pk]), {"pair1_games": "3", "pair2_games": "0"}),
            (reverse("update_schedule_status", args=[Schedule.objects.first().pk, "called"]), {}),
            (reverse("edit_stage", args=[self.tournament.code, self.category.pk, self.stage.pk]), {"name": "変更"}),
            (reverse("set_stage_draw_confirmation", args=[self.tournament.code, self.category.pk, self.stage.pk]), {"action": "release"}),
        ]
        before = self.state()
        for url, data in urls:
            with self.subTest(url=url):
                response = self.client.post(url, data, **({"HTTP_ACCEPT": "application/json"} if url == urls[1][0] else {}))
                self.assertEqual(response.status_code, 423)
                if url == urls[1][0]:
                    self.assertEqual(response.json(), {"success": False, "error": DAY_CHANGE_BLOCKED_MESSAGE})
                else:
                    self.assertContains(response, DAY_CHANGE_BLOCKED_MESSAGE, status_code=423)
                self.assertEqual(self.state(), before)
        session = service.finish(self.tournament, self.user)
        self.assertEqual(session.outcome, "finished")
        self.assertEqual(session.ended_by, self.user)
        self.assertIsNotNone(session.ended_at)
        self.assertIsNone(service.active_session(self.tournament))
        response = self.client.post(urls[-1][0], {"action": "confirm"})
        self.assertEqual(response.status_code, 302)
        self.stage.refresh_from_db()
        self.assertIsNotNone(self.stage.draw_confirmed_at)
        self.assertEqual(self.client.post(urls[0][0], urls[0][1]).status_code, 302)
        match.refresh_from_db()
        self.assertTrue(match.completed)
        self.assertEqual((match.pair1_games, match.pair2_games), (3, 0))
        service.start(self.tournament, self.user)

    def test_safe_methods_other_tournament_and_missing_objects(self):
        service.start(self.tournament, self.user)
        url = reverse("input_match_score", args=[RoundRobinMatch.objects.first().pk])
        for method in ("get", "head", "options"):
            self.assertNotEqual(getattr(self.client, method)(url).status_code, 423)
        self.assertEqual(self.client.post(reverse("input_match_score", args=[99999999])).status_code, 404)
        other = Tournament.objects.create(code="OTHERSESSION", name="別大会")
        response = self.client.post(reverse("tournament_settings", args=[other.code]), {})
        self.assertNotEqual(response.status_code, 423)
        self.assertNotEqual(self.client.post(reverse("tournament_backup_import")).status_code, 423)
        self.assertNotEqual(self.client.post("/isconyadm/").status_code, 423)

    def test_json_headers_on_html_entry(self):
        service.start(self.tournament, self.user)
        url = reverse("input_match_score", args=[RoundRobinMatch.objects.first().pk])
        for headers in ({"HTTP_ACCEPT": "application/json"}, {"HTTP_X_REQUESTED_WITH": "XMLHttpRequest"}):
            response = self.client.post(url, {}, **headers)
            self.assertEqual(response.status_code, 423)
            self.assertEqual(response.json()["error"], DAY_CHANGE_BLOCKED_MESSAGE)

    def test_rollback_restores_move_matches_schedules_keys_records(self):
        self.stage.draw_confirmed_at = timezone.now()
        self.stage.save(update_fields=["draw_confirmed_at"])
        before = self.state()
        session = service.start(self.tournament, self.user)
        entry = self.groups[0].leagueentry_set.first()
        moved = day_addition.move(self.stage, entry.pk, self.groups[1].pk)
        self.assertNotEqual(self.state(), before)
        self.assertTrue(DayChangeRecord.objects.filter(pk=moved.day_change_record.pk).exists())
        service.rollback(self.tournament, self.user)
        self.assertEqual(self.state(), before)
        session.refresh_from_db()
        self.assertEqual(session.outcome, "rolled_back")
        self.assertEqual(session.ended_by, self.user)
        self.assertIsNotNone(session.ended_at)
        self.assertIsNone(service.active_session(self.tournament))
        url = reverse("set_stage_draw_confirmation", args=[self.tournament.code, self.category.pk, self.stage.pk])
        self.assertEqual(self.client.post(url, {"action": "release"}).status_code, 302)
        self.stage.refresh_from_db()
        self.assertIsNone(self.stage.draw_confirmed_at)

    def test_allowed_day_addition_http_and_auto_confirmation_record(self):
        service.start(self.tournament, self.user)
        day_tests.DayAdditionTests.add(self)
        record = DayChangeRecord.objects.get(action="confirm")
        self.assertEqual(record.summary, "当日の追加で組み合わせを確定")
        self.assertTrue(day_addition.stage_has_day_changes(self.stage))

    # Existing HTTP helper methods keep the request payload realistic.
    data = day_tests.DayAdditionTests.data
    confirm = day_tests.DayAdditionTests.confirm

    def test_manual_confirm_release_records_do_not_block_release_or_show_empty_tables(self):
        url = reverse("set_stage_draw_confirmation", args=[self.tournament.code, self.category.pk, self.stage.pk])
        for action, summary in (("confirm", "組み合わせを確定"), ("release", "組み合わせの確定を解除")):
            self.assertEqual(self.client.post(url, {"action": action}).status_code, 302)
            record = DayChangeRecord.objects.get(action=action)
            self.assertEqual(record.summary, summary)
            self.assertFalse(day_addition.stage_has_day_changes(self.stage))
            management = self.client.get(reverse("category_stage_management", args=[self.tournament.code, self.category.pk]))
            self.assertFalse(management.context["stage_rows"][0]["has_day_changes"])
            page = self.client.get(reverse("day_addition_record", args=[self.tournament.code, self.category.pk, self.stage.pk, record.pk]))
            self.assertContains(page, record.get_action_display())
            self.assertNotContains(page, "捨てるスコアシート")
            self.assertNotContains(page, "新しくできた試合")
        page = self.client.get(reverse("day_addition_edit", args=[self.tournament.code, self.category.pk, self.stage.pk]))
        self.assertEqual(page.context["discarded_total"], 0)
        self.assertContains(page, "確定")
        self.assertContains(page, "解除")
        page = self.client.get(reverse("day_addition_discarded_all", args=[self.tournament.code, self.category.pk, self.stage.pk]))
        self.assertEqual(list(page.context["discarded"]), [])

    def test_endpoints_post_only_messages_and_next(self):
        for operation in ("start", "finish", "rollback"):
            self.assertEqual(self.client.get(self.session_url(operation)).status_code, 405)
        for operation in ("finish", "rollback"):
            page = self.client.post(self.session_url(operation), follow=True)
            self.assertContains(page, "当日の変更中ではありません。")
        page = self.client.post(self.session_url("start") + "?next=/", {"next": "//evil.example"})
        self.assertRedirects(page, "/", fetch_redirect_response=False)
        page = self.client.post(self.session_url("finish"), {"next": "/?ended=1"})
        self.assertRedirects(page, "/?ended=1", fetch_redirect_response=False)
        self.assertRedirects(self.client.post(self.session_url("start"), {"next": "https://evil.example"}),
            reverse("day_addition_category_select", args=[self.tournament.code]), fetch_redirect_response=False)
        self.assertEqual(self.client.post(self.session_url("rollback")).status_code, 302)
        self.assertIsNone(service.active_session(self.tournament))

    def test_schedule_placement_move_referee_and_rollback(self):
        before = self.state()
        service.start(self.tournament, self.user)
        schedule = Schedule.objects.order_by("order").first()
        referee_url = reverse("set_schedule_referee_api", args=[self.tournament.code, schedule.pk])
        response = self.client.post(referee_url, {"referee_note": "変更中の審判"})
        self.assertEqual(response.status_code, 200, response.content)
        schedule.refresh_from_db()
        self.assertEqual(schedule.referee_note, "変更中の審判")
        other_court = Court.objects.create(tournament=self.tournament, name="移動先")
        args = [self.tournament.code, self.block.pk, self.court.pk]
        response = self.client.post(reverse("move_schedule_range_api", args=args), {
            "start_order": schedule.order, "end_order": schedule.order,
            "target_court_id": other_court.pk, "target_order": 1,
        })
        self.assertEqual(response.status_code, 200, response.content)
        schedule.refresh_from_db()
        self.assertEqual(schedule.court, other_court)
        response = self.client.post(reverse("unassign_schedule_range_api", args=[
            self.tournament.code, self.block.pk, other_court.pk]), {"start_order": 1, "end_order": 1})
        self.assertEqual(response.status_code, 200, response.content)
        response = self.client.post(reverse("assign_schedule_slot_api", args=args), {
            "match_kind": "round_robin", "match_id": schedule.round_robin_match_id, "position": 1,
        })
        self.assertEqual(response.status_code, 200, response.content)
        self.assertNotEqual(self.state(), before)
        service.rollback(self.tournament, self.user)
        self.assertEqual(self.state(), before)
        self.assertFalse(Court.objects.filter(pk=other_court.pk).exists())

    def test_additional_blocked_routes_and_json_fetch_entry(self):
        service.start(self.tournament, self.user)
        for name in ("schedule_block_maintenance", "court_order_maintenance", "import_schedule", "palette_update"):
            response = self.client.post(reverse(name, args=[self.tournament.code]), {})
            self.assertEqual(response.status_code, 423, name)
        response = self.client.post(reverse("assign_league_entry_participant", args=[
            self.groups[0].leagueentry_set.first().pk]), {}, HTTP_ACCEPT="application/json")
        self.assertEqual(response.status_code, 423)
        self.assertEqual(response.json()["error"], DAY_CHANGE_BLOCKED_MESSAGE)
        response = self.client.post(reverse("input_match_score", args=[RoundRobinMatch.objects.first().pk]), {})
        self.assertContains(response, "入力した内容は保存されていません。変更が終わってから、もう一度入力してください。", status_code=423)
        self.assertContains(response, self.session_url("detail"), status_code=423)
        self.assertContains(response, 'class="day-change-band"', status_code=423)

    def test_entry_history_and_other_category_selects(self):
        url = reverse("day_addition_category_select", args=[self.tournament.code])
        page = self.client.get(url)
        self.assertContains(page, "当日の変更を始める(進行を止める)")
        self.assertContains(page, "進行表の配置・移動はできます")
        session = service.start(self.tournament, self.user)
        page = self.client.get(url)
        self.assertContains(page, "当日の変更中(session-operatorさん・")
        self.assertContains(page, "これまでの当日の変更", count=1)
        self.assertNotContains(page, "当日の変更を始める(進行を止める)")
        service.finish(self.tournament, self.user)
        page = self.client.get(url)
        self.assertContains(page, "終えた")
        self.assertContains(page, "session-operator")
        for name in ("participant_category_select", "day_player_change_category_select"):
            page = self.client.get(reverse(name, args=[self.tournament.code]))
            self.assertNotContains(page, "これまでの当日の変更")
            self.assertNotContains(page, "当日の変更を始める(進行を止める)")
        for _ in range(22):
            from .models import DayChangeSession
            DayChangeSession.objects.create(tournament=self.tournament, ended_at=timezone.now(), outcome="finished")
        page = self.client.get(url)
        self.assertEqual(len(page.context["day_change_history"]), 20)
        self.assertNotIn(session, page.context["day_change_history"])

    def test_session_detail_counts_live_unplaced_matches_and_records(self):
        page = self.client.get(self.session_url("detail"))
        self.assertContains(page, "当日の変更中ではありません")
        old_record = DayChangeRecord.objects.create(stage=self.stage, action="confirm", summary="開始前の記録")
        session = service.start(self.tournament, self.user)
        self.stage.draw_confirmed_at = timezone.now()
        self.stage.save(update_fields=["draw_confirmed_at"])
        moved = day_addition.move(self.stage, self.groups[0].leagueentry_set.first().pk, self.groups[1].pk)
        page = self.client.get(self.session_url("detail"))
        self.assertContains(page, moved.day_change_record.summary)
        self.assertNotContains(page, old_record.summary)
        self.assertContains(page, session.start_backup.label)
        self.assertContains(page, "すべて取りやめる")
        self.assertContains(page, "新しい試合のスコアシートを印刷して配っていたら、回収してください。")
        self.assertContains(page, 'onsubmit="return confirm(', count=2)
        self.assertGreater(page.context["unplaced_count"], 0)
        count = page.context["unplaced_count"]
        match = moved.day_change_record.new_matches.filter(round_robin_match__isnull=False).first().round_robin_match
        Schedule.objects.create(schedule_block=self.block, court=self.court, order=100, round_robin_match=match)
        self.assertEqual(self.client.get(self.session_url("detail")).context["unplaced_count"], count - 1)
        match.delete()
        self.assertEqual(self.client.get(self.session_url("detail")).context["unplaced_count"], count - 1)

    def test_band_uses_context_tournament_and_excludes_public_print(self):
        from django.template.loader import render_to_string
        from django.test import RequestFactory
        from django.urls import resolve
        service.start(self.tournament, self.user)
        factory = RequestFactory()
        for name, args in (("day_change_session_detail", [self.tournament.code]),
                           ("public_schedule_view_token", [self.tournament.public_token]),
                           ("schedule_print", [self.tournament.code])):
            request = factory.get(reverse(name, args=args))
            request.resolver_match = resolve(request.path)
            html = render_to_string("core/base.html", {"tournament": self.tournament}, request)
            self.assertEqual('class="day-change-band"' in html, name == "day_change_session_detail")
        request = factory.get(self.session_url("detail"))
        request.resolver_match = resolve(request.path)
        self.assertNotIn('class="day-change-band"', render_to_string("core/base.html", {}, request))
        other = Tournament.objects.create(code="BANDOTHER", name="別大会")
        self.assertNotIn('class="day-change-band"', render_to_string("core/base.html", {"tournament": other}, request))
        self.client.force_login(self.user)
        page = self.client.get(reverse("schedule_progress_map", args=[self.tournament.code]))
        self.assertContains(page, 'class="day-change-band"')

    def test_day_forms_disabled_until_session_starts(self):
        for tab in ("add", "move"):
            page = self.client.get(self.url(), {"tab": tab})
            self.assertContains(page, '<fieldset class="day-change-controls" disabled>', html=False)
            self.assertContains(page, "当日の追加・組み替えは、進行を止めてから行います。")
        service.start(self.tournament, self.user)
        page = self.client.get(self.url())
        self.assertNotContains(page, '<fieldset class="day-change-controls" disabled>')
        self.assertNotContains(page, "当日の変更を始める(進行を止める)")
        stage = Stage.objects.create(category=self.category, name="決勝", stage_type="tournament")
        TournamentBracket.objects.create(category=self.category, stage=stage, name="決勝表")
        service.finish(self.tournament, self.user)
        page = self.client.get(self.url(stage=stage))
        self.assertContains(page, '<fieldset class="day-change-controls" disabled>')
        service.start(self.tournament, self.user)
        self.assertNotContains(self.client.get(self.url(stage=stage)), '<fieldset class="day-change-controls" disabled>')

    def test_completion_and_release_copy(self):
        from django.template.loader import render_to_string
        context = {"tournament": self.tournament, "category": self.category, "stage": self.stage, "confirmed_now": True}
        for template in ("day_addition_done.html", "tournament_day_addition_done.html"):
            html = render_to_string("core/" + template, context)
            self.assertIn("このStageは組み合わせ確定にしました。</p>", html)
            self.assertNotIn("Stage管理で確定を解除", html)
        html = render_to_string("core/day_addition_done.html", context)
        self.assertIn("日程区分の「配置」画面で、「未配置の試合」から配置してください(当日の変更中も配置できます)。", html)
        self.assertIn("当日の追加・組み替えへ", html)
        self.stage.draw_confirmed_at = timezone.now()
        html = render_to_string("core/_draw_confirmation.html", {**context, "has_day_changes": True})
        self.assertIn("当日の追加・組み替えをしたため、確定は解除できません。戻すときは、当日の変更中に「すべて取りやめる」を使います。", html)


class DayChangeURLClassificationTests(TestCase):
    def test_every_url_has_explicit_tournament_classification(self):
        seen = set()

        def walk(patterns, prefix="", keys=frozenset()):
            for pattern in patterns:
                route = prefix + str(pattern.pattern)
                if route.startswith("isconyadm/"):
                    continue
                converters = keys | set(pattern.pattern.converters)
                if isinstance(pattern, URLResolver):
                    walk(pattern.url_patterns, route, converters)
                else:
                    seen.add(pattern.name)
                    with self.subTest(url=route, name=pattern.name):
                        self.assertTrue({"code", "tournament_code"} & converters
                            or pattern.name in TOURNAMENT_URL_LOOKUPS
                            or pattern.name in TOURNAMENT_UNRELATED_URLS
                            or pattern.name in PUBLIC_URLS)
        walk(get_resolver().url_patterns)
        self.assertFalse(set(TOURNAMENT_URL_LOOKUPS) - seen)
        self.assertFalse(TOURNAMENT_UNRELATED_URLS - seen)

    def test_lookup_table_resolves_real_objects_for_every_rule(self):
        day_tests.DayAdditionTests.setUp(self)
        match = RoundRobinMatch.objects.first()
        schedule = match.schedule_set.first()
        history = ScheduleReplacementHistory.objects.create(schedule=schedule, original_match=match,
            original_schedule_block=self.block, original_court=self.court, original_order=schedule.order)
        bracket = TournamentBracket.objects.create(category=self.category, stage=self.stage, name="表")
        entry = TournamentEntry.objects.create(bracket=bracket, pair_code="T", display_order=1)
        backup = create_tournament_backup(self.tournament, label="対象")
        snapshot = create_tournament_snapshot(self.tournament, label="対象")
        objects = {Category: self.category, Stage: self.stage, Group: self.groups[0],
                   LeagueEntry: match.pair1, RoundRobinMatch: match, Schedule: schedule,
                   ScheduleReplacementHistory: history, Court: self.court, TournamentEntry: entry,
                   TournamentBackup: backup, OperationSnapshot: snapshot, Tournament: self.tournament}
        for name, (model, kwarg, lookup, _) in TOURNAMENT_URL_LOOKUPS.items():
            with self.subTest(name=name):
                self.assertEqual(resolve_request_tournament(name, {kwarg: getattr(objects[model], lookup)}), self.tournament)
                missing = "missing-token" if lookup == "public_token" else 99999999
                self.assertIsNone(resolve_request_tournament(name, {kwarg: missing}))
        backup.tournament = None
        backup.save(update_fields=["tournament"])
        self.assertIsNone(resolve_request_tournament("tournament_backup_revive", {"backup_id": backup.pk}))
        for key in ("code", "tournament_code"):
            self.assertEqual(resolve_request_tournament("any", {key: self.tournament.code}), self.tournament)
            self.assertIsNone(resolve_request_tournament("any", {key: "missing"}))

"""公開HTMLの計数、独立保存、所有者向け集計の契約。実データは使わない。"""
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import patch
from zoneinfo import ZoneInfo

from django.contrib.auth import get_user_model
from django.contrib.auth.models import AnonymousUser
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.db import close_old_connections, connection, transaction
from django.http import HttpResponse, JsonResponse
from django.template.loader import render_to_string
from django.test import Client, RequestFactory, TestCase, TransactionTestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.urls import resolve, reverse

from .models import Category, HqWorker, PublicAccessCount, PublicAccessDevice, Tournament
from .services import access_stats as stats, backups
from .services.operations import clone_tournament_without_results
from .services.snapshots import create_tournament_snapshot, restore_tournament_snapshot

JST = ZoneInfo("Asia/Tokyo")
MOMENT = datetime(2026, 12, 19, 12, tzinfo=JST)


@override_settings(ISCONY_LOGIN_REQUIRED=True, ISCONY_TOURNAMENT_ACCESS_CHECK=True,
                   PUBLIC_VIEW_CACHE_SECONDS=0)
class AccessStatsTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.owner = get_user_model().objects.create_user("access-owner")
        cls.other = get_user_model().objects.create_user("access-other")
        cls.superuser = get_user_model().objects.create_superuser("access-root", password="secret")
        cls.tournament = Tournament.objects.create(name="アクセス大会", code="ACCESS", owner=cls.owner,
                                                   is_public=True, start_date=MOMENT.date())
        cls.category = Category.objects.create(tournament=cls.tournament, name="一般")
        cls.worker = HqWorker.objects.create(tournament=cls.tournament, name="受付")

    def setUp(self):
        cache.clear()

    def url(self, name="public_tournament_detail"):
        args = [self.tournament.public_token]
        if name == "public_category_results_id_token":
            args.append(self.category.pk)
        elif name == "public_category_results_token":
            args.append(self.category.public_token)
        return reverse(name, args=args)

    def record(self, *, name="public_tournament_detail", agent="Mozilla/5.0", value="same-browser",
               response=None, user=None, worker=None, secure=False, method="get"):
        request = getattr(RequestFactory(), method)(self.url(name), HTTP_USER_AGENT=agent, secure=secure)
        request.resolver_match = resolve(request.path)
        request.user = user or AnonymousUser()
        request.hq_worker = worker
        if value:
            request.COOKIES[stats.COOKIE_NAME] = value
        response = response if response is not None else HttpResponse("HTML")
        with patch.object(stats.timezone, "localtime", return_value=MOMENT):
            stats.record_response(request, response)
        return response

    def count(self, *, offset=0, count=1, kind="human", page_type="top", number=0, name="", hour=12):
        return PublicAccessCount.objects.create(tournament=self.tournament, page_type=page_type,
            category_number=number, category_name=name, date=MOMENT.date() + timedelta(days=offset),
            hour=hour, kind=kind, count=count)

    def test_four_public_routes_count_and_show_notice(self):
        for name in stats.PAGE_TYPES:
            response = self.client.get(self.url(name))
            self.assertContains(response, "アクセス数を数えるために Cookie を使っています(個人は特定しません)")
        self.assertEqual(sum(PublicAccessCount.objects.values_list("count", flat=True)), 4)
        self.assertEqual(PublicAccessCount.objects.get(page_type="category").count, 2)
        self.assertEqual(PublicAccessDevice.objects.count(), 1)

    def test_exclusions_and_preview_agents(self):
        for agent in ("Googlebot", "bingbot", "spider", "Crawler"):
            self.record(agent=agent, value=None)
        self.record(user=self.owner)
        self.record(worker=self.worker)
        for status in (301, 302, 404, 500):
            self.record(response=HttpResponse(status=status))
        self.record(response=JsonResponse({"ok": True}))
        self.record(method="head")
        self.assertFalse(PublicAccessCount.objects.exists())
        for agent in stats.SHARED_PREVIEW_AGENTS:
            response = self.record(agent=agent, value=None)
            self.assertNotIn(stats.COOKIE_NAME, response.cookies)
        self.assertEqual(PublicAccessCount.objects.get().count, len(stats.SHARED_PREVIEW_AGENTS))
        self.assertEqual(PublicAccessCount.objects.get().kind, "preview")
        self.assertFalse(PublicAccessDevice.objects.exists())

    def test_404_private_api_and_redirect_do_not_count(self):
        self.assertEqual(self.client.get("/public/missing/").status_code, 404)
        self.assertEqual(self.client.get(self.url().rstrip("/")).status_code, 301)
        self.tournament.is_public = False
        self.tournament.save(update_fields=["is_public"])
        self.assertEqual(self.client.get(self.url()).status_code, 404)
        request = RequestFactory().get("/api/")
        request.user = AnonymousUser()
        request.resolver_match = SimpleNamespace(url_name="update_schedule_status", kwargs={})
        stats.record_response(request, JsonResponse({}))
        self.assertFalse(PublicAccessCount.objects.exists())

    def test_cookie_properties_and_hmac(self):
        for secure in (False, True):
            response = self.record(value=None, secure=secure)
            cookie = response.cookies[stats.COOKIE_NAME]
            self.assertEqual(int(cookie["max-age"]), stats.COOKIE_MAX_AGE)
            self.assertTrue(cookie["httponly"])
            self.assertEqual(cookie["samesite"], "Lax")
            self.assertEqual(bool(cookie["secure"]), secure)
            self.assertFalse(PublicAccessDevice.objects.filter(device_hash=cookie.value).exists())
            self.assertTrue(PublicAccessDevice.objects.filter(
                device_hash=stats.device_hash(self.tournament.pk, cookie.value)).exists())
        self.assertNotEqual(stats.device_hash(1, "same"), stats.device_hash(2, "same"))
        self.assertNotIn(stats.COOKIE_NAME, self.record().cookies)

    def test_repeat_upsert_null_free_bucket_and_daily_device(self):
        self.record()
        self.record()
        self.assertEqual(PublicAccessCount.objects.get().count, 2)
        self.assertEqual(PublicAccessCount.objects.get().category_number, 0)
        self.assertEqual(PublicAccessDevice.objects.count(), 1)
        with patch(__name__ + ".MOMENT", MOMENT + timedelta(days=1)):
            self.record()
        self.assertEqual(PublicAccessDevice.objects.count(), 2)
        self.assertEqual(stats.build_access_stats(self.tournament)["device_total"], 1)

    def test_japan_date_and_hour(self):
        with patch.object(stats.timezone, "now", return_value=datetime(2026, 12, 18, 16, tzinfo=ZoneInfo("UTC"))):
            self.client.get(self.url())
        row = PublicAccessCount.objects.get()
        self.assertEqual((row.date, row.hour), (date(2026, 12, 19), 1))

    def test_db_failure_rolls_back_savepoint_and_response_stays_200(self):
        def fail(*args, **kwargs):
            # An actual DB constraint failure, rather than a synthetic exception.
            self.count(hour=24)
        with patch.object(stats, "increment_count", side_effect=fail), self.assertLogs(stats.logger, "ERROR"):
            response = self.client.get(self.url())
        self.assertEqual(response.status_code, 200)
        self.assertNotIn(stats.COOKIE_NAME, response.cookies)
        self.assertEqual(Tournament.objects.get(pk=self.tournament.pk).name, "アクセス大会")
        self.assertFalse(PublicAccessCount.objects.exists())

    def test_device_failure_also_rolls_back_count(self):
        with patch.object(stats, "device_hash", side_effect=ValueError("failure")), self.assertLogs(stats.logger, "ERROR"):
            self.assertEqual(self.client.get(self.url()).status_code, 200)
        self.assertFalse(PublicAccessCount.objects.exists())

    @override_settings(PUBLIC_VIEW_CACHE_SECONDS=30)
    def test_cache_hits_still_count_without_sharing_cookie(self):
        a, b = Client(), Client()
        first = a.get(self.url())
        second = b.get(self.url())
        self.assertNotEqual(first.cookies[stats.COOKIE_NAME].value, second.cookies[stats.COOKIE_NAME].value)
        a.get(self.url())
        self.assertEqual(PublicAccessCount.objects.get().count, 3)
        self.assertEqual(PublicAccessDevice.objects.count(), 2)

    def test_authenticated_and_worker_client_do_not_count(self):
        self.client.force_login(self.owner)
        self.assertEqual(self.client.get(self.url()).status_code, 200)
        self.client.logout()
        self.client.post(reverse("hq_worker_entry", args=[self.worker.entry_token]), {"passcode": self.worker.passcode})
        self.assertEqual(self.client.get(self.url()).status_code, 200)
        self.assertFalse(PublicAccessCount.objects.exists())
        self.assertFalse(PublicAccessDevice.objects.exists())

    def test_category_deleted_record_survives_and_label_is_escaped(self):
        self.record(name="public_category_results_token")
        self.category.delete()
        self.assertEqual(PublicAccessCount.objects.get().category_name, "一般")
        result = stats.build_access_stats(self.tournament)
        self.assertIn("(削除したカテゴリ)一般", [page["label"] for page in result["pages"]])

    def test_permissions_and_owner_menu_and_portal(self):
        url = reverse("tournament_access_stats", args=[self.tournament.code])
        self.assertEqual(self.client.get(url).status_code, 302)
        for user, status in ((self.owner, 200), (self.superuser, 200), (self.other, 404)):
            self.client.force_login(user)
            response = self.client.get(url)
            self.assertEqual(response.status_code, status)
            if status == 200:
                self.assertContains(response, "公開画面のアクセス")
                self.assertContains(response, 'aria-current="page"')
        self.client.force_login(self.superuser)
        self.assertContains(self.client.get(reverse("admin_portal_tournaments")), url)
        self.client.logout()
        self.client.post(reverse("hq_worker_entry", args=[self.worker.entry_token]), {"passcode": self.worker.passcode})
        self.assertEqual(self.client.get(url).status_code, 403)

    def test_calculations_tail_and_fixed_queries(self):
        self.count(offset=-2, count=2)
        self.count(count=10000)
        self.count(offset=1, count=3)
        self.count(offset=11, count=4)
        self.count(offset=12, count=6)
        self.count(kind="preview", count=5)
        for offset in (0, 11, 12):
            PublicAccessDevice.objects.create(tournament=self.tournament, date=MOMENT.date() + timedelta(days=offset), device_hash="same")
        with self.assertNumQueries(5):
            result = stats.build_access_stats(self.tournament)
        self.assertEqual(result["columns"][0]["ratio"], "")
        self.assertEqual(result["columns"][2]["ratio"], "100%")
        self.assertTrue(result["columns"][2]["is_event"])
        self.assertEqual(result["columns"][3]["ratio"], "0.1%未満")
        self.assertEqual(result["columns"][-1]["human"], 10)
        self.assertEqual(result["columns"][-1]["devices"], 1)
        self.assertEqual(result["human_total"], 10015)
        self.assertEqual(result["preview_total"], 5)
        self.assertEqual(next(row for row in result["hour_rows"]
                              if row["label"] == "12時〜13時")["count"], 10000)
        self.assertEqual(result["device_total"], 1)
        self.client.force_login(self.owner)
        url = reverse("tournament_access_stats", args=[self.tournament.code])
        with CaptureQueriesContext(connection) as queries:
            self.assertEqual(self.client.get(url).status_code, 200)
        original_queries = len(queries)
        for index in range(10):
            category = Category.objects.create(tournament=self.tournament, name=f"追加{index}")
            self.count(offset=-index-3, page_type="category", number=category.pk, name=category.name)
        with self.assertNumQueries(5):
            stats.build_access_stats(self.tournament)
        with self.assertNumQueries(original_queries):
            self.assertEqual(self.client.get(url).status_code, 200)

    def test_early_summary_totals_devices_and_seven_day_boundary(self):
        self.count(offset=-30, count=2000)
        self.count(offset=-8, count=3000)
        self.count(offset=-8, kind="preview", count=4000)
        self.count(offset=-7, count=5)
        self.count(offset=-7, kind="preview", count=6)
        for offset, value in ((-30, "same"), (-8, "same"), (-8, "other"), (-7, "boundary")):
            PublicAccessDevice.objects.create(tournament=self.tournament,
                date=MOMENT.date() + timedelta(days=offset), device_hash=value)
        with self.assertNumQueries(5):
            result = stats.build_access_stats(self.tournament)
        self.assertEqual(len(result["columns"]), 20)
        self.assertEqual(result["columns"][0], {
            "label": "8日前以前", "detail": "まとめ", "is_event": False,
            "human": 5000, "preview": 4000, "devices": 2, "ratio": ""})
        boundary = result["columns"][1]
        self.assertEqual(boundary["date"], MOMENT.date() - timedelta(days=7))
        self.assertEqual((boundary["human"], boundary["preview"], boundary["devices"]), (5, 6, 1))
        self.assertEqual(result["columns"][-1]["label"], "11日後以降")

    def test_no_early_summary_starts_at_first_record_or_event(self):
        for first_offset, expected_columns, expected_first_offset in (
                (-7, 19, -7), (-2, 14, -2), (3, 12, 0)):
            with self.subTest(first_offset=first_offset):
                row = self.count(offset=first_offset, kind="preview", count=7)
                result = stats.build_access_stats(self.tournament)
                self.assertEqual(len(result["columns"]), expected_columns)
                self.assertEqual(result["columns"][0]["date"],
                                 MOMENT.date() + timedelta(days=expected_first_offset))
                self.assertNotIn("8日前以前", [column["label"] for column in result["columns"]])
                self.assertEqual(result["columns"][0]["preview"], 7 if first_offset <= 0 else 0)
                row.delete()

    def test_hour_rows_collapse_only_leading_and_trailing_zeros(self):
        self.count(hour=8, count=10)
        self.count(hour=10, count=20)
        self.count(hour=22, kind="preview", count=30)
        rows = stats.build_access_stats(self.tournament)["hour_rows"]
        self.assertEqual([(row["label"], row["count"], row["collapsed"]) for row in rows], [
            ("0時〜8時", 0, True), ("8時〜9時", 10, False),
            ("9時〜10時", 0, False), ("10時〜11時", 20, False), ("11時〜24時", 0, True)])

    def test_hour_rows_no_event_human_records(self):
        self.count(offset=-1, hour=8)
        self.count(kind="preview", hour=12)
        self.assertEqual(stats.build_access_stats(self.tournament)["hour_rows"], [
            {"label": "0時〜24時", "count": 0, "collapsed": True}])

    def test_hour_rows_no_trailing_summary_after_23(self):
        self.count(hour=23)
        rows = stats.build_access_stats(self.tournament)["hour_rows"]
        self.assertEqual([(row["label"], row["collapsed"]) for row in rows], [
            ("0時〜23時", True), ("23時〜24時", False)])

    def test_hour_rows_no_leading_summary_at_midnight(self):
        self.count(hour=0)
        rows = stats.build_access_stats(self.tournament)["hour_rows"]
        self.assertEqual([(row["label"], row["collapsed"]) for row in rows], [
            ("0時〜1時", False), ("1時〜24時", True)])

    def test_rendered_counts_units_and_collapsed_hours(self):
        self.count(count=10000)
        self.count(kind="preview", count=20000)
        # Render with a synthetic device total; no need for 10,000 device rows.
        context = {"tournament": self.tournament, **stats.build_access_stats(self.tournament)}
        context["device_total"] = 30000
        context["columns"][0]["devices"] = 30000
        html = render_to_string("core/access_stats.html", context)
        self.assertIn('10,000<small class="access-unit">回</small>', html)
        self.assertIn('20,000<small class="access-unit">回</small>', html)
        self.assertIn('30,000<small class="access-unit">台</small>', html)
        self.assertIn('<td class="event">10,000</td>', html)
        self.assertIn('<td class="event">20,000</td>', html)
        self.assertIn('<td class="event">30,000</td>', html)
        self.assertIn('<td>10,000</td>', html)
        self.assertIn('<span>10,000回</span>', html)
        self.assertIn('<div class="access-hour access-note"><span>0時〜12時</span><span></span><span>0回</span></div>', html)
        self.assertIn('<div class="access-hour access-note"><span>13時〜24時</span><span></span><span>0回</span></div>', html)
        self.assertEqual(html.count('<span class="access-bar"'), 1)

    def test_no_start_date_empty_and_no_event_baseline(self):
        result = stats.build_access_stats(self.tournament)
        self.assertIsNone(result["first_date"])
        self.assertEqual(len(result["columns"]), 12)
        self.assertEqual(result["columns"][0]["ratio"], "—")
        self.assertEqual(result["hour_rows"], [{"label": "0時〜24時", "count": 0, "collapsed": True}])
        self.tournament.start_date = None
        result = stats.build_access_stats(self.tournament)
        self.assertEqual(result["columns"], [])
        self.count(offset=3)
        self.count(offset=-30)
        result = stats.build_access_stats(self.tournament)
        self.assertEqual(len(result["columns"]), 2)
        self.assertEqual(result["columns"][0]["label"], "11/19")
        self.assertEqual(result["columns"][0]["ratio"], "")
        self.tournament.save(update_fields=["start_date"])
        self.client.force_login(self.owner)
        self.assertContains(self.client.get(reverse("tournament_access_stats", args=[self.tournament.code])), "開始日が未設定")

    def test_backup_restore_snapshot_and_clone_exclude_stats(self):
        backup = backups.create_tournament_backup(self.tournament, label="before")
        snapshot = create_tournament_snapshot(self.tournament, "before")
        self.record(name="public_category_results_token")
        collected = backups.collect_tournament_objects(self.tournament)
        self.assertFalse(any(isinstance(obj, (PublicAccessCount, PublicAccessDevice)) for obj in collected))
        later = backups.create_tournament_backup(self.tournament, label="after")
        self.assertFalse(any(row["model"].startswith("core.publicaccess") for row in later.payload))
        backups.restore_tournament_backup(backup)
        restore_tournament_snapshot(snapshot)
        self.assertEqual(PublicAccessCount.objects.get().count, 1)
        self.assertEqual(PublicAccessDevice.objects.count(), 1)
        clone = clone_tournament_without_results(self.tournament, name="複製", code="ACCESS-COPY", owner=self.owner)
        self.assertFalse(PublicAccessCount.objects.filter(tournament=clone).exists())
        self.assertFalse(PublicAccessDevice.objects.filter(tournament=clone).exists())
        self.assertNotIn("publicaccess", str(snapshot.snapshot_json).lower())
        self.tournament.delete()
        self.assertFalse(PublicAccessCount.objects.exists())
        self.assertFalse(PublicAccessDevice.objects.exists())
        later.refresh_from_db()
        revived = backups.revive_tournament_from_backup(later, owner=self.owner)["tournament"]
        self.assertFalse(PublicAccessCount.objects.filter(tournament=revived).exists())
        self.assertFalse(PublicAccessDevice.objects.filter(tournament=revived).exists())

    def test_category_names_at_access_time_and_human_page_shares(self):
        self.record(name="public_category_results_id_token")
        self.category.name = "改名後"
        self.category.save(update_fields=["name"])
        self.record(name="public_category_results_token")
        self.record(agent="Twitterbot")
        self.record()
        self.assertEqual(set(PublicAccessCount.objects.filter(page_type="category")
                             .values_list("category_name", flat=True)), {"一般", "改名後"})
        result = stats.build_access_stats(self.tournament)
        category = next(page for page in result["pages"] if page["page_type"] == "category")
        self.assertEqual((category["label"], category["count"], category["share"]), ("改名後", 2, "66.7%"))
        self.assertEqual((result["human_total"], result["preview_total"]), (3, 1))

    def test_backup_import_rejects_statistics_payload(self):
        for model in ("core.publicaccesscount", "core.publicaccessdevice"):
            with self.assertRaises(ValidationError):
                backups._validate_payload_models([{"model": model}])


class ConcurrentAccessStatsTests(TransactionTestCase):
    def test_postgres_simultaneous_upsert(self):
        if connection.vendor != "postgresql":
            self.skipTest("PostgreSQL concurrency contract")
        tournament = Tournament.objects.create(name="同時", code="CONCURRENT")
        def increment(_):
            close_old_connections()
            try:
                with transaction.atomic():
                    stats.increment_count(tournament.pk, "top", 0, "", MOMENT, "human", using="default")
            finally:
                close_old_connections()
        with ThreadPoolExecutor(max_workers=4) as pool:
            list(pool.map(increment, range(24)))
        self.assertEqual(PublicAccessCount.objects.get().count, 24)

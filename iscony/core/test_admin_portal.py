"""管理者ポータルの権限、更新、セッション、所有大会の保護。"""
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.db import IntegrityError
from django.test import Client, TestCase, override_settings
from django.urls import reverse

from .hq_worker_access import WORKER_SESSION_KEY, VERSION_SESSION_KEY
from .models import HqWorker, Tournament, UserAccountState
from .views.admin_portal import ACCOUNT_STATUSES, account_status

User = get_user_model()
PASSWORD = "Secure-portal-739!"
NEW_PASSWORD = "Updated-password-284!"


@override_settings(ISCONY_LOGIN_REQUIRED=True, ISCONY_TOURNAMENT_ACCESS_CHECK=True)
class AdminPortalTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.seed_active_ids = set(User.objects.filter(is_active=True).values_list("pk", flat=True))
        cls.admin = User.objects.create_superuser("portal-root", password=PASSWORD)
        cls.other_admin = User.objects.create_superuser("portal-second", password=PASSWORD)
        cls.owner = User.objects.create_user("Alpha-owner", password=PASSWORD)
        cls.inactive = User.objects.create_user("inactive-owner", is_active=False)
        cls.public = Tournament.objects.create(name="公開大会", code="PORTAL-PUBLIC", owner=cls.owner, is_public=True)
        cls.private = Tournament.objects.create(name="非公開大会", code="PORTAL-PRIVATE", owner=cls.owner, is_public=False)
        cls.foreign = Tournament.objects.create(name="別所有者", code="PORTAL-OTHER", owner=cls.admin, is_public=True)
        cls.orphan = Tournament.objects.create(name="所有者なし", code="PORTAL-ORPHAN")
        cls.worker = HqWorker.objects.create(tournament=cls.public, name="受付")
        cls.orphan_worker = HqWorker.objects.create(tournament=cls.orphan, name="本部")

    def setUp(self):
        self.client.force_login(self.admin)

    def url(self, name, user=None):
        return reverse(name, args=[(user or self.owner).pk] if name not in {"admin_portal", "admin_portal_account_add"} else [])

    def worker_client(self, worker=None):
        worker = worker or self.worker
        client = Client()
        session = client.session
        session[WORKER_SESSION_KEY] = worker.pk
        session[VERSION_SESSION_KEY] = worker.session_version
        session.save()
        return client

    def test_permissions_all_urls_and_methods(self):
        urls = [self.url(name) for name in (
            "admin_portal", "admin_portal_account_add", "admin_portal_account_detail",
            "admin_portal_account_password", "admin_portal_account_deactivate", "admin_portal_account_activate",
        )]
        staff = User.objects.create_user("portal-staff", is_staff=True)
        for user in (self.owner, staff):
            client = Client()
            client.force_login(user)
            for url in urls:
                for method in (client.get, client.post):
                    with self.subTest(user=user.username, url=url, method=method.__name__):
                        self.assertEqual(method(url).status_code, 404)
        client = self.worker_client()
        for url in urls:
            for method in (client.get, client.post):
                self.assertEqual(method(url).status_code, 404)
        for url in urls:
            for method in (Client().get, Client().post):
                self.assertRedirects(method(url), reverse("login") + "?next=" + url, fetch_redirect_response=False)

    def test_list_filters_counts_and_no_n_plus_one(self):
        response = self.client.get(self.url("admin_portal"))
        rows = {row["account"].pk: row for row in response.context["rows"]}
        self.assertEqual(rows[self.owner.pk]["account"].tournament_count, 2)
        self.assertEqual(rows[self.admin.pk]["account"].tournament_count, 1)
        self.assertEqual(rows[self.inactive.pk]["account"].tournament_count, 0)
        self.assertEqual(rows[self.inactive.pk]["status_label"], "無効")
        self.assertEqual(ACCOUNT_STATUSES[account_status(self.owner)], "有効")
        self.assertContains(response, "なし")
        for status, expected in (("active", {self.owner.pk, self.admin.pk, self.other_admin.pk} | self.seed_active_ids), ("inactive", {self.inactive.pk})):
            response = self.client.get(self.url("admin_portal"), {"status": status})
            self.assertEqual({row["account"].pk for row in response.context["rows"]}, expected)
            self.assertContains(response, "絞り込みを解除")
        response = self.client.get(self.url("admin_portal"), {"q": "ALPHA"})
        self.assertEqual([row["account"].pk for row in response.context["rows"]], [self.owner.pk])
        self.assertFalse(self.client.get(self.url("admin_portal"), {"q": "ALPHA", "status": "inactive"}).context["rows"])
        # 一覧描画のクエリ数はアカウント数・所有大会数に比例しない。
        from django.db import connection
        from django.test.utils import CaptureQueriesContext
        with CaptureQueriesContext(connection) as before:
            self.client.get(self.url("admin_portal"))
        for i in range(4):
            user = User.objects.create_user(f"extra-{i}")
            Tournament.objects.create(owner=user, name="追加大会", code=f"PORTAL-EXTRA-{i}")
        with CaptureQueriesContext(connection) as after:
            self.client.get(self.url("admin_portal"))
        self.assertEqual(len(before), len(after))

    def test_add_general_account_and_initial_change(self):
        response = self.client.post(self.url("admin_portal_account_add"), {
            "username": "new-owner", "password1": PASSWORD, "password2": PASSWORD,
        })
        user = User.objects.get(username="new-owner")
        self.assertRedirects(response, self.url("admin_portal_account_detail", user))
        self.assertTrue(user.is_active)
        self.assertFalse(user.is_staff)
        self.assertFalse(user.is_superuser)
        self.assertTrue(user.check_password(PASSWORD))
        self.assertTrue(UserAccountState.objects.get(user=user).must_change_password)
        self.assertContains(self.client.get(self.url("admin_portal_account_detail", user)), "所有大会はありません")

    def test_add_validation_errors(self):
        for username, first, second, field, message in (
            ("", PASSWORD, PASSWORD, "username", "この項目を入力してください"),
            (self.owner.username, PASSWORD, PASSWORD, "username", "既に使われています"),
            ("ALPHA-OWNER", PASSWORD, PASSWORD, "username", "既に使われています"),
            ("new-owner", "123", "123", "password2", "短すぎます"),
            ("new-owner", PASSWORD, "different", "password2", "一致しません"),
        ):
            with self.subTest(username=username, first=first):
                response = self.client.post(self.url("admin_portal_account_add"), {
                    "username": username, "password1": first, "password2": second,
                })
                self.assertIn(field, response.context["form"].errors)
                self.assertContains(response, message)
                self.assertFalse(User.objects.filter(username="new-owner").exists())

    def test_creation_is_atomic_with_state(self):
        with patch("core.views.admin_portal.UserAccountState.objects.create", side_effect=IntegrityError):
            with self.assertRaises(IntegrityError):
                self.client.post(self.url("admin_portal_account_add"), {
                    "username": "rollback-owner", "password1": PASSWORD, "password2": PASSWORD,
                })
        self.assertFalse(User.objects.filter(username="rollback-owner").exists())

    def test_detail_and_protected_accounts_hide_operations(self):
        response = self.client.get(self.url("admin_portal_account_detail"))
        self.assertContains(response, self.public.name)
        self.assertContains(response, self.private.name)
        self.assertNotContains(response, self.foreign.name)
        self.assertContains(response, self.url("account_delete"))
        self.assertContains(response, self.url("admin_portal_account_deactivate"))
        for user in (self.admin, self.other_admin):
            response = self.client.get(self.url("admin_portal_account_detail", user))
            self.assertContains(response, "このアカウントはポータルでは操作できません")
            for name in ("admin_portal_account_password", "admin_portal_account_deactivate", "admin_portal_account_activate", "account_delete"):
                self.assertNotContains(response, self.url(name, user))
        self.assertContains(self.client.get(self.url("admin_portal_account_detail", self.inactive)),
                            self.url("admin_portal_account_activate", self.inactive))

    def test_password_reset_invalidates_session_and_requires_change(self):
        owner_client = Client()
        owner_client.force_login(self.owner)
        old_hash = self.owner.get_session_auth_hash()
        UserAccountState.objects.create(user=self.owner, must_change_password=False)
        response = self.client.post(self.url("admin_portal_account_password"), {
            "new_password1": NEW_PASSWORD, "new_password2": NEW_PASSWORD,
        })
        self.assertRedirects(response, self.url("admin_portal_account_detail"))
        self.owner.refresh_from_db()
        self.assertTrue(self.owner.check_password(NEW_PASSWORD))
        self.assertNotEqual(self.owner.get_session_auth_hash(), old_hash)
        self.assertTrue(UserAccountState.objects.get(user=self.owner).must_change_password)
        response = owner_client.get(reverse("tournament_list"))
        self.assertRedirects(response, reverse("login") + "?next=/", fetch_redirect_response=False)
        self.assertNotIn("_auth_user_id", owner_client.session)
        response = owner_client.post(reverse("login"), {"username": self.owner.username, "password": NEW_PASSWORD}, follow=True)
        self.assertEqual(response.resolver_match.url_name, "password_change")

    def test_reset_validates_against_target_and_can_create_state(self):
        for first, second, message in (("123", "123", "数字だけ"), (PASSWORD, "different", "一致しません"),
                                       ("Alpha-owner", "Alpha-owner", "似すぎています")):
            response = self.client.post(self.url("admin_portal_account_password"), {"new_password1": first, "new_password2": second})
            self.assertContains(response, message)
            self.owner.refresh_from_db()
            self.assertTrue(self.owner.check_password(PASSWORD))
        self.client.post(self.url("admin_portal_account_password"), {"new_password1": NEW_PASSWORD, "new_password2": NEW_PASSWORD})
        self.assertTrue(UserAccountState.objects.get(user=self.owner).must_change_password)

    def test_deactivate_confirmation_and_effects_then_activate(self):
        worker_client = self.worker_client()
        self.assertEqual(worker_client.get(reverse("tournament_detail", args=[self.public.code])).status_code, 200)
        url = self.url("admin_portal_account_deactivate")
        response = self.client.get(url)
        self.assertContains(response, self.public.name)
        self.assertNotContains(response, self.private.name)
        self.assertContains(response, "本部作業者もこの人の大会では使えなくなります")
        self.owner.refresh_from_db()
        self.assertTrue(self.owner.is_active)
        self.assertRedirects(self.client.post(url), self.url("admin_portal_account_detail"))
        self.owner.refresh_from_db()
        self.assertFalse(self.owner.is_active)
        self.assertFalse(Tournament.objects.filter(owner=self.owner, is_public=True).exists())
        self.foreign.refresh_from_db()
        self.assertTrue(self.foreign.is_public)
        entry = reverse("hq_worker_entry", args=[self.worker.entry_token])
        for method in (Client().get, Client().post):
            self.assertEqual(method(entry, {"passcode": self.worker.passcode}).status_code, 404)
        response = worker_client.get(reverse("tournament_detail", args=[self.public.code]))
        self.assertEqual(response.status_code, 302)
        self.assertNotIn(WORKER_SESSION_KEY, worker_client.session)
        self.assertNotIn(VERSION_SESSION_KEY, worker_client.session)
        self.assertEqual(self.client.get(self.url("admin_portal_account_activate")).status_code, 405)
        response = self.client.post(self.url("admin_portal_account_activate"), follow=True)
        self.assertContains(response, "大会の公開は戻していません。必要なら大会の画面で公開し直してください")
        self.owner.refresh_from_db()
        self.assertTrue(self.owner.is_active)
        self.assertFalse(Tournament.objects.filter(owner=self.owner, is_public=True).exists())

    def test_deactivate_is_atomic(self):
        with patch("core.views.admin_portal.Tournament.objects.filter", side_effect=IntegrityError):
            with self.assertRaises(IntegrityError):
                self.client.post(self.url("admin_portal_account_deactivate"))
        self.owner.refresh_from_db()
        self.assertTrue(self.owner.is_active)
        self.public.refresh_from_db()
        self.assertTrue(self.public.is_public)

    def test_ownerless_worker_still_works(self):
        entry = reverse("hq_worker_entry", args=[self.orphan_worker.entry_token])
        client = Client()
        self.assertEqual(client.get(entry).status_code, 200)
        self.assertRedirects(client.post(entry, {"passcode": self.orphan_worker.passcode}),
                             reverse("tournament_detail", args=[self.orphan.code]))
        self.assertEqual(client.session[WORKER_SESSION_KEY], self.orphan_worker.pk)

    def test_protected_mutations_rejected_on_direct_post(self):
        for user in (self.admin, self.other_admin):
            old_hash = user.get_session_auth_hash()
            for name in ("admin_portal_account_password", "admin_portal_account_deactivate", "admin_portal_account_activate"):
                response = self.client.post(self.url(name, user), {"new_password1": NEW_PASSWORD, "new_password2": NEW_PASSWORD})
                self.assertEqual(response.status_code, 404)
            user.refresh_from_db()
            self.assertTrue(user.is_active)
            self.assertEqual(user.get_session_auth_hash(), old_hash)

    def test_post_rechecks_target_after_confirmation(self):
        for name in ("admin_portal_account_password", "admin_portal_account_deactivate", "admin_portal_account_activate"):
            User.objects.filter(pk=self.owner.pk).update(is_superuser=False)
            if name != "admin_portal_account_activate":
                self.assertEqual(self.client.get(self.url(name)).status_code, 200)
            User.objects.filter(pk=self.owner.pk).update(is_superuser=True)
            self.assertEqual(self.client.post(self.url(name), {"new_password1": NEW_PASSWORD, "new_password2": NEW_PASSWORD}).status_code, 404)

    def test_login_destinations_and_safe_next(self):
        for user, expected in ((self.admin, "admin_portal"), (self.owner, "tournament_list")):
            for next_url, destination in (("", reverse(expected)), ("https://example.org/", reverse(expected)),
                                          (reverse("tournament_list") + "?from=login", "/?from=login")):
                client = Client()
                response = client.post(reverse("login"), {"username": user.username, "password": PASSWORD, "next": next_url})
                self.assertRedirects(response, destination)

    def test_initial_change_still_enforced_for_superuser(self):
        UserAccountState.objects.create(user=self.admin, must_change_password=True)
        client = Client()
        response = client.post(reverse("login"), {"username": self.admin.username, "password": PASSWORD}, follow=True)
        self.assertEqual(response.resolver_match.url_name, "password_change")
        response = client.post(reverse("password_change"), {"old_password": PASSWORD,
            "new_password1": NEW_PASSWORD, "new_password2": NEW_PASSWORD})
        self.assertRedirects(response, reverse("password_change_done"))
        self.assertFalse(UserAccountState.objects.get(user=self.admin).must_change_password)
        self.assertEqual(client.get(self.url("admin_portal")).status_code, 200)

    def test_header_link_and_delete_cancel(self):
        self.assertContains(self.client.get(reverse("tournament_list")), 'href="/portal/"')
        self.client.force_login(self.owner)
        self.assertNotContains(self.client.get(reverse("tournament_list")), 'href="/portal/"')
        self.client.force_login(self.admin)
        response = self.client.get(self.url("account_delete"))
        self.assertContains(response, 'href="/portal/">キャンセル')


@override_settings(ISCONY_LOGIN_REQUIRED=True, ISCONY_TOURNAMENT_ACCESS_CHECK=True)
class AdminPortalTournamentTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_superuser("tournament-root", password=PASSWORD)
        cls.owner = User.objects.create_user("Alpha-tournament-owner")
        cls.new_owner = User.objects.create_user("Beta-tournament-owner")
        cls.inactive = User.objects.create_user("inactive-tournament-owner", is_active=False)
        cls.tournament = Tournament.objects.create(
            name="検索対象大会", code="PORTAL-SEARCH", owner=cls.owner, is_public=True,
        )
        cls.worker = HqWorker.objects.create(tournament=cls.tournament, name="受付")
        cls.orphan = Tournament.objects.create(name="所有者なし大会", code="PORTAL-NO-OWNER", is_public=False)

    worker_client = AdminPortalTests.worker_client

    def setUp(self):
        self.client.force_login(self.admin)
        self.owner_url = reverse("admin_portal_tournament_owner", args=[self.tournament.pk])

    def backup(self, *, tournament=None, owner=None, name="削除済み検索大会", code="DELETED-SEARCH"):
        from .models import TournamentBackup
        return TournamentBackup.objects.create(
            tournament=tournament, owner=owner, tournament_name=name, tournament_code=code,
            label="保存したバックアップ", schema_version="test", payload={"test": "payload"}, object_count=42,
        )

    def test_new_url_permissions(self):
        staff = User.objects.create_user("tournament-staff", is_staff=True)
        clients = [self.worker_client()]
        for user in (self.owner, staff):
            client = Client()
            client.force_login(user)
            clients.append(client)
        urls = [reverse("admin_portal_tournaments"), self.owner_url, reverse("admin_portal_deleted_backups")]
        for url in urls:
            for client in clients:
                for method in (client.get, client.post):
                    with self.subTest(url=url, method=method.__name__):
                        self.assertEqual(method(url).status_code, 404)
            for method in (Client().get, Client().post):
                self.assertRedirects(method(url), reverse("login") + "?next=" + url, fetch_redirect_response=False)

    def test_tabs_on_all_portal_pages(self):
        pages = [(reverse(name), active) for name, active in (
            ("admin_portal", "admin_portal"), ("admin_portal_account_add", "admin_portal"),
            ("admin_portal_tournaments", "admin_portal_tournaments"),
            ("admin_portal_deleted_backups", "admin_portal_deleted_backups"),
        )]
        pages += [(reverse(name, args=[self.owner.pk]), "admin_portal") for name in (
            "admin_portal_account_detail", "admin_portal_account_password", "admin_portal_account_deactivate",
        )]
        pages.append((self.owner_url, "admin_portal_tournaments"))
        for url, active in pages:
            response = self.client.get(url)
            self.assertContains(response, f'href="{reverse(active)}" aria-current="page"')
            for name in ("admin_portal", "admin_portal_tournaments", "admin_portal_deleted_backups"):
                self.assertContains(response, f'href="{reverse(name)}"')

    def test_today_boundaries_sessions_order_and_no_duplicates(self):
        from datetime import date, timedelta
        from django.utils import timezone
        from .models import DayChangeSession
        today = date(2026, 12, 17)
        rows = {}
        for name, offset in (("yesterday", -1), ("today", 0), ("same-day", 0), ("seventh", 7),
                             ("eighth", 8), ("undated", None), ("finished", -3), ("rolled-back", 9)):
            rows[name] = Tournament.objects.create(
                name=name, code=name, start_date=today + timedelta(days=offset) if offset is not None else None,
                owner=self.owner,
            )
        # yesterday/eighth/undatedは範囲外でも変更中なので表示。
        for name in ("yesterday", "today", "eighth", "undated"):
            DayChangeSession.objects.create(tournament=rows[name])
        for name, outcome in (("finished", "finished"), ("rolled-back", "rolled_back")):
            DayChangeSession.objects.create(tournament=rows[name], outcome=outcome, ended_at=timezone.now())
        DayChangeSession.objects.create(tournament=rows["today"], ended_at=timezone.now())
        with patch("core.views.admin_portal.timezone.localdate", return_value=today):
            response = self.client.get(reverse("admin_portal"))
        actual = list(response.context["today_tournaments"])
        self.assertEqual([row.pk for row in actual], [rows[name].pk for name in (
            "yesterday", "today", "same-day", "seventh", "eighth", "undated",
        )])
        self.assertTrue(actual[0].day_change_active)
        self.assertFalse(actual[2].day_change_active)
        self.assertContains(response, reverse("tournament_detail", args=[rows["today"].code]))
        DayChangeSession.objects.filter(tournament__in=[rows[name] for name in ("yesterday", "eighth", "undated")]).delete()
        with patch("core.views.admin_portal.timezone.localdate", return_value=today):
            response = self.client.get(reverse("admin_portal"))
        self.assertEqual([t.pk for t in response.context["today_tournaments"]],
                         [rows[name].pk for name in ("today", "same-day", "seventh")])

    def test_today_empty(self):
        self.assertContains(self.client.get(reverse("admin_portal")), "該当する大会はありません")

    def test_tournament_search_and_ownerless_display(self):
        url = reverse("admin_portal_tournaments")
        for query in ("alpha-TOURNAMENT", "検索対象", "portal-search"):
            response = self.client.get(url, {"q": query})
            self.assertEqual([t.pk for t in response.context["tournaments"]], [self.tournament.pk])
            self.assertContains(response, "絞り込みを解除")
            self.assertContains(response, reverse("admin_portal_account_detail", args=[self.owner.pk]))
        response = self.client.get(url, {"q": "PORTAL-NO-OWNER"})
        self.assertContains(response, "<td>なし</td>", html=True)
        self.assertContains(response, reverse("admin_portal_tournament_owner", args=[self.orphan.pk]))
        self.assertFalse(self.client.get(url, {"q": "見つからない"}).context["tournaments"])

    def test_tournament_order_and_day_change_marker(self):
        from datetime import date
        from .models import DayChangeSession
        Tournament.objects.filter(pk=self.tournament.pk).update(start_date=date(2026, 12, 17))
        same = Tournament.objects.create(name="同日", code="SAME-DATE", start_date=date(2026, 12, 17))
        older = Tournament.objects.create(name="過去", code="OLDER", start_date=date(2026, 1, 1))
        DayChangeSession.objects.create(tournament=self.tournament)
        response = self.client.get(reverse("admin_portal_tournaments"))
        self.assertEqual([t.pk for t in response.context["tournaments"]],
                         [self.orphan.pk, self.tournament.pk, same.pk, older.pk])
        self.assertContains(response, "<td>当日変更中</td>", html=True)

    def test_deleted_backup_search_display_and_order(self):
        from .models import TournamentBackup
        owned = self.backup(owner=self.owner)
        orphan = self.backup(name="所有者なし保存", code="DELETED-NONE")
        self.backup(tournament=self.tournament, owner=self.owner)
        TournamentBackup.objects.filter(pk=orphan.pk).update(created_at=owned.created_at)
        url = reverse("admin_portal_deleted_backups")
        response = self.client.get(url)
        self.assertEqual([b.pk for b in response.context["backups"]], [owned.pk, orphan.pk])
        for query in ("alpha-TOURNAMENT", "削除済み検索", "deleted-search"):
            response = self.client.get(url, {"q": query})
            self.assertEqual([b.pk for b in response.context["backups"]], [owned.pk])
            self.assertContains(response, "絞り込みを解除")
            self.assertContains(response, reverse("admin_portal_account_detail", args=[self.owner.pk]))
            self.assertContains(response, reverse("tournament_backup_revive", args=[owned.pk]))
            self.assertContains(response, "保存したバックアップ")
            self.assertContains(response, "<td>42</td>", html=True)
            self.assertIn("payload", list(response.context["backups"])[0].get_deferred_fields())
        self.assertContains(self.client.get(url, {"q": "DELETED-NONE"}), "<td>なし</td>", html=True)
        self.assertFalse(self.client.get(url, {"q": "見つからない"}).context["backups"])
        newest = self.backup(name="最新保存", code="LATEST")
        self.assertEqual(self.client.get(url).context["backups"][0].pk, newest.pk)

    def test_list_queries_do_not_grow_and_payload_not_loaded(self):
        from django.db import connection
        from django.test.utils import CaptureQueriesContext
        from django.utils import timezone
        from .models import DayChangeSession
        self.backup(owner=self.owner)
        Tournament.objects.filter(pk=self.tournament.pk).update(start_date=timezone.localdate())
        urls = [reverse(name) for name in ("admin_portal", "admin_portal_tournaments", "admin_portal_deleted_backups")]
        counts = {}
        for url in urls:
            with CaptureQueriesContext(connection) as queries:
                self.client.get(url)
            counts[url] = len(queries)
        for i in range(5):
            user = User.objects.create_user(f"query-owner-{i}")
            tournament = Tournament.objects.create(name="追加", code=f"QUERY-{i}", owner=user,
                                                   start_date=timezone.localdate())
            DayChangeSession.objects.create(tournament=tournament)
            self.backup(owner=user, code=f"DELETED-{i}")
        for url in urls:
            with CaptureQueriesContext(connection) as queries:
                self.client.get(url)
            self.assertEqual(len(queries), counts[url], url)
            if url == reverse("admin_portal_deleted_backups"):
                backup_queries = [q["sql"] for q in queries if 'FROM "core_tournamentbackup"' in q["sql"]]
                self.assertEqual(len(backup_queries), 1)
                self.assertNotIn('"payload"', backup_queries[0])

    def test_owner_choices_and_no_choices(self):
        response = self.client.get(self.owner_url)
        expected = list(User.objects.filter(is_active=True, is_superuser=False).exclude(pk=self.owner.pk).order_by("username", "pk"))
        self.assertEqual(list(response.context["form"].fields["owner"].queryset), expected)
        self.assertContains(response, "その大会の保存済みバックアップの所有者も一緒に変わります。本部作業者と公開の状態は変わりません")
        for text in (self.tournament.name, self.tournament.code, self.owner.username):
            self.assertContains(response, text)
        User.objects.filter(is_superuser=False).exclude(pk=self.owner.pk).update(is_active=False)
        response = self.client.get(self.owner_url)
        self.assertContains(response, "選択できるアカウントはありません")
        self.assertNotContains(response, '<button type="submit">')

    def test_owner_transfer_preserves_worker_visibility_and_other_backups(self):
        attached = self.backup(tournament=self.tournament, owner=self.owner)
        inconsistent = self.backup(tournament=self.tournament)
        deleted = self.backup(owner=self.owner)
        other = self.backup(tournament=self.orphan, owner=self.owner)
        worker_client = self.worker_client()
        worker_state = (self.worker.is_active, self.worker.session_version, self.worker.passcode, self.worker.entry_token)
        response = self.client.post(self.owner_url, {"owner": self.new_owner.pk}, follow=True)
        self.assertRedirects(response, reverse("admin_portal_tournaments"))
        self.assertContains(response, f"所有者を {self.owner.username} から {self.new_owner.username} に付け替えました")
        self.tournament.refresh_from_db()
        self.assertEqual(self.tournament.owner_id, self.new_owner.pk)
        self.assertTrue(self.tournament.is_public)
        for backup in (attached, inconsistent):
            backup.refresh_from_db()
            self.assertEqual(backup.owner_id, self.new_owner.pk)
        for backup in (deleted, other):
            backup.refresh_from_db()
            self.assertEqual(backup.owner_id, self.owner.pk)
        self.worker.refresh_from_db()
        self.assertEqual(worker_state, (self.worker.is_active, self.worker.session_version,
                                       self.worker.passcode, self.worker.entry_token))
        self.assertEqual(worker_client.get(reverse("tournament_detail", args=[self.tournament.code])).status_code, 200)
        self.assertEqual(worker_client.session[WORKER_SESSION_KEY], self.worker.pk)

    def test_invalid_owner_direct_posts(self):
        for owner_id in (self.inactive.pk, self.admin.pk, self.owner.pk, 999999999, "", "invalid"):
            with self.subTest(owner_id=owner_id):
                response = self.client.post(self.owner_url, {"owner": owner_id})
                self.assertEqual(response.status_code, 200)
                self.assertIn("owner", response.context["form"].errors)
                self.tournament.refresh_from_db()
                self.assertEqual(self.tournament.owner_id, self.owner.pk)
        self.assertEqual(self.client.post(reverse("admin_portal_tournament_owner", args=[999999999]),
                                          {"owner": self.new_owner.pk}).status_code, 404)

    def test_ownerless_transfer_and_private_stays_private(self):
        url = reverse("admin_portal_tournament_owner", args=[self.orphan.pk])
        self.assertContains(self.client.get(url), "<dd>なし</dd>", html=True)
        response = self.client.post(url, {"owner": self.new_owner.pk}, follow=True)
        self.assertContains(response, f"所有者を なし から {self.new_owner.username} に付け替えました")
        self.orphan.refresh_from_db()
        self.assertEqual(self.orphan.owner_id, self.new_owner.pk)
        self.assertFalse(self.orphan.is_public)

    def test_transfer_during_day_change_is_not_blocked(self):
        from .models import DayChangeSession
        DayChangeSession.objects.create(tournament=self.tournament)
        response = self.client.post(self.owner_url, {"owner": self.new_owner.pk})
        self.assertRedirects(response, reverse("admin_portal_tournaments"))
        self.tournament.refresh_from_db()
        self.assertEqual(self.tournament.owner_id, self.new_owner.pk)
        self.assertTrue(DayChangeSession.objects.filter(tournament=self.tournament, outcome="").exists())

    def test_post_rechecks_owner_and_locks_rows(self):
        from django.db import connection
        from django.test.utils import CaptureQueriesContext
        from .form_defs.admin_portal import TournamentOwnerForm
        self.client.get(self.owner_url)
        Tournament.objects.filter(pk=self.tournament.pk).update(owner=self.new_owner)
        response = self.client.post(self.owner_url, {"owner": self.new_owner.pk})
        self.assertIn("owner", response.context["form"].errors)
        Tournament.objects.filter(pk=self.tournament.pk).update(owner=self.owner)
        original_clean = TournamentOwnerForm.clean_owner

        def disable_before_lock(form):
            User.objects.filter(pk=self.new_owner.pk).update(is_active=False)
            return original_clean(form)

        with patch.object(TournamentOwnerForm, "clean_owner", disable_before_lock):
            response = self.client.post(self.owner_url, {"owner": self.new_owner.pk})
        self.assertIn("owner", response.context["form"].errors)
        User.objects.filter(pk=self.new_owner.pk).update(is_active=True)
        with CaptureQueriesContext(connection) as queries:
            response = self.client.post(self.owner_url, {"owner": self.new_owner.pk})
        self.assertEqual(response.status_code, 302)
        locks = [q["sql"] for q in queries if "FOR UPDATE" in q["sql"]]
        self.assertTrue(any('"core_tournament"' in sql for sql in locks))
        self.assertTrue(any('"auth_user"' in sql for sql in locks))

    def test_transfer_is_atomic(self):
        with patch("core.views.admin_portal.TournamentBackup.objects.filter", side_effect=IntegrityError):
            with self.assertRaises(IntegrityError):
                self.client.post(self.owner_url, {"owner": self.new_owner.pk})
        self.tournament.refresh_from_db()
        self.assertEqual(self.tournament.owner_id, self.owner.pk)

    def test_existing_tournament_list_has_no_owner_or_transfer_controls(self):
        response = self.client.get(reverse("tournament_list"))
        self.assertContains(response, self.tournament.name)
        self.assertNotContains(response, self.owner.username)
        self.assertNotContains(response, "所有者の付け替え")
        self.assertNotContains(response, "<th>所有者</th>", html=True)

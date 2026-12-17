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

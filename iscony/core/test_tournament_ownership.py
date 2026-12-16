"""大会の所有者・初回パスワード変更・移行時の契約。"""
import importlib
import json
from datetime import date
from types import SimpleNamespace
from unittest.mock import patch

from django.contrib import admin
from django.contrib.auth import get_user_model
from django.contrib.auth.hashers import check_password
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connection
from django.db.models.deletion import ProtectedError
from django.test import RequestFactory, SimpleTestCase, TestCase, override_settings
from django.urls import URLResolver, get_resolver, reverse
from django.utils.html import format_html_join

from .middleware import PUBLIC_URLS, TOURNAMENT_UNRELATED_URLS, TOURNAMENT_URL_LOOKUPS
from .models import (Category, Group, LeagueEntry, RoundRobinMatch, Tournament,
                     TournamentBackup, UserAccountState)
from .services import backups
from .services.operations import clone_tournament_without_results
from .services.snapshots import build_tournament_snapshot_payload

User = get_user_model()


class TournamentURLClassificationTests(SimpleTestCase):
    def test_every_non_admin_url_has_exactly_one_classification(self):
        from .hq_worker_access import MENU_URLS, OWNER_ONLY_URLS
        tournament_names = set()
        def visit(patterns, prefix="", converters=frozenset()):
            for pattern in patterns:
                path = prefix + str(pattern.pattern)
                if path.startswith("isconyadm/"):
                    continue
                keys = converters | set(getattr(pattern.pattern, "converters", {}))
                if isinstance(pattern, URLResolver):
                    visit(pattern.url_patterns, path, keys)
                    continue
                with self.subTest(url=path, name=pattern.name):
                    self.assertTrue(pattern.name, f"名前のない URL: {path}")
                    classifications = {
                        "大会コード": bool({"code", "tournament_code"} & keys),
                        "ID参照": pattern.name in TOURNAMENT_URL_LOOKUPS,
                        "公開": pattern.name in PUBLIC_URLS,
                        "大会と無関係": pattern.name in TOURNAMENT_UNRELATED_URLS,
                    }
                    if classifications["大会コード"] or classifications["ID参照"]:
                        tournament_names.add(pattern.name)
                        self.assertEqual(int(any(pattern.name in urls for urls in MENU_URLS.values()))
                                         + int(pattern.name in OWNER_ONLY_URLS), 1,
                                         f"作業者/所有者の分類漏れ・重複: {pattern.name}")
                    self.assertEqual(
                        sum(classifications.values()), 1,
                        f"URL {path} ({pattern.name}): {classifications}",
                    )
        visit(get_resolver().url_patterns)
        for key, urls in MENU_URLS.items():
            self.assertLessEqual(urls, tournament_names, f"実在しない・大会につながらないメニュー: {key}")
        self.assertLessEqual(OWNER_ONLY_URLS - {"tournament_list"}, tournament_names)



@override_settings(ISCONY_LOGIN_REQUIRED=True, ISCONY_TOURNAMENT_ACCESS_CHECK=True,
                   PUBLIC_VIEW_CACHE_SECONDS=0)
class TournamentOwnershipTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.owner = User.objects.create_user("owner", password="existing-secret-123")
        cls.other = User.objects.create_user("other", password="existing-secret-123")
        cls.superuser = User.objects.create_superuser("root", password="existing-secret-123")
        cls.tournament = Tournament.objects.create(name="自分の大会", code="OWN", start_date=date(2026, 12, 15), owner=cls.owner)
        cls.foreign = Tournament.objects.create(name="他人の大会", code="OTHER", start_date=date(2026, 12, 15), owner=cls.other, is_public=True)
        cls.category = Category.objects.create(tournament=cls.foreign, name="一般")
        cls.group = Group.objects.create(category=cls.category, name="A")
        cls.pair1 = LeagueEntry.objects.create(category=cls.category, group=cls.group, pair_code="1")
        cls.pair2 = LeagueEntry.objects.create(category=cls.category, group=cls.group, pair_code="2")
        cls.match = RoundRobinMatch.objects.create(group=cls.group, pair1=cls.pair1, pair2=cls.pair2)

    def setUp(self):
        self.client.force_login(self.owner)

    def test_owner_and_other_code_and_id_get_post(self):
        self.assertEqual(self.client.get(reverse("tournament_detail", args=[self.tournament.code])).status_code, 200)
        targets = [reverse("tournament_detail", args=[self.foreign.code]),
                   reverse("input_match_score", args=[self.match.pk]),
                   reverse("pair_maintenance", args=[self.category.pk]),
                   reverse("tournament_detail", args=["MISSING"])]
        for url in targets:
            for method in (self.client.get, self.client.post):
                with self.subTest(url=url, method=method):
                    self.assertEqual(method(url).status_code, 404)

    def test_owner_without_staff_cannot_enter_admin(self):
        self.assertRedirects(self.client.get("/isconyadm/"), "/isconyadm/login/?next=/isconyadm/", fetch_redirect_response=False)

    def test_unowned_tournament_is_not_accessible_to_ordinary_users(self):
        self.tournament.owner = None
        self.tournament.save()
        self.assertEqual(self.client.get(reverse("tournament_detail", args=[self.tournament.code])).status_code, 404)

    def test_superuser_can_open_all(self):
        self.client.force_login(self.superuser)
        for t in (self.tournament, self.foreign):
            self.assertEqual(self.client.get(reverse("tournament_detail", args=[t.code])).status_code, 200)
        self.assertEqual(self.client.get(reverse("pair_maintenance", args=[self.category.pk])).status_code, 200)

    def deleted_backup(self, owner, code):
        t = Tournament.objects.create(name=code, code=code, start_date=date(2026, 12, 15), owner=owner)
        b = backups.create_tournament_backup(t, label="保存")
        t.delete()
        b.refresh_from_db()
        return b

    def test_listing_and_deleted_backup_access(self):
        own = self.deleted_backup(self.owner, "DELETED")
        foreign = self.deleted_backup(self.other, "HIDDEN")
        response = self.client.get(reverse("tournament_list"))
        self.assertEqual(list(response.context["tournaments"]), [self.tournament])
        self.assertEqual(list(response.context["deleted_backups"]), [own])
        self.assertEqual(self.client.get(reverse("tournament_backup_revive", args=[own.pk])).status_code, 200)
        for method in (self.client.get, self.client.post):
            self.assertEqual(method(reverse("tournament_backup_revive", args=[foreign.pk])).status_code, 404)
        self.client.force_login(self.superuser)
        response = self.client.get(reverse("tournament_list"))
        self.assertEqual(len(response.context["tournaments"]), 2)
        self.assertEqual(len(response.context["deleted_backups"]), 2)

    def test_public_is_anonymous(self):
        self.client.logout()
        self.assertEqual(self.client.get(reverse("public_tournament_detail", args=[self.foreign.public_token])).status_code, 200)
        self.assertEqual(self.client.get(reverse("public_schedule_view_token", args=[self.foreign.public_token])).status_code, 200)

    def test_unresolved_tournament_fails_closed(self):
        from .middleware import TournamentAccessMiddleware
        from django.http import Http404
        request = RequestFactory().get("/new-feature/")
        request.user = self.owner
        request.resolver_match = SimpleNamespace(url_name="unclassified")
        with self.assertRaises(Http404):
            TournamentAccessMiddleware(lambda r: None).process_view(request, lambda r: None, (), {})

    def test_clone_uses_actor_not_original_owner(self):
        self.client.force_login(self.superuser)
        response = self.client.post(reverse("clone_tournament", args=[self.tournament.code]), {"name": "複製", "code": "COPY"})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(Tournament.objects.get(code="COPY").owner, self.superuser)
        clone = clone_tournament_without_results(self.tournament, name="所有者なし", code="NOOWNER")
        self.assertIsNone(clone.owner)

    def test_manual_and_start_backup_inherit_owner(self):
        self.client.post(reverse("tournament_backup_list", args=[self.tournament.code]), {"label": "保存"})
        self.assertEqual(TournamentBackup.objects.get(tournament=self.tournament).owner, self.owner)
        self.client.post(reverse("day_change_session_start", args=[self.tournament.code]))
        self.assertTrue(TournamentBackup.objects.filter(tournament=self.tournament, kind=TournamentBackup.KIND_AUTO_BEFORE_DAY_CHANGE_SESSION, owner=self.owner).exists())

    def test_backup_restore_excludes_and_ignores_payload_owner(self):
        b = backups.create_tournament_backup(self.tournament, label="保存")
        item = next(i for i in b.payload if i["model"] == "core.tournament")
        self.assertNotIn("owner", item["fields"])
        self.assertNotIn("owner", build_tournament_snapshot_payload(self.tournament))
        item["fields"]["owner"] = self.other.pk
        self.tournament.owner = self.superuser
        self.tournament.save()
        backups.restore_tournament_backup(b)
        self.tournament.refresh_from_db()
        self.assertEqual(self.tournament.owner, self.superuser)
        self.assertEqual(TournamentBackup.objects.filter(kind=TournamentBackup.KIND_AUTO_BEFORE_RESTORE).get().owner, self.superuser)

    def test_import_and_revive_use_backup_owner(self):
        b = self.deleted_backup(self.other, "IMPORT")
        data = {"format": "iscony-tournament-backup", "format_version": 1,
                "schema_version": b.schema_version, "tournament_code": b.tournament_code,
                "tournament_name": b.tournament_name, "objects": b.payload}
        next(item for item in data["objects"] if item["model"] == "core.tournament")["fields"]["owner"] = self.superuser.pk
        response = self.client.post(reverse("tournament_backup_import"), {"backup_file": SimpleUploadedFile("backup.json", json.dumps(data).encode())})
        imported = TournamentBackup.objects.get(owner=self.owner)
        self.assertNotIn("owner", next(item for item in imported.payload if item["model"] == "core.tournament")["fields"])
        self.assertRedirects(response, reverse("tournament_backup_revive", args=[imported.pk]))
        self.client.post(reverse("tournament_backup_revive", args=[imported.pk]))
        revived = Tournament.objects.get(code="IMPORT")
        self.assertEqual(revived.owner, self.owner)
        b.refresh_from_db()
        self.assertIsNone(b.tournament_id)  # Other users' backups must not be relinked.

    def test_import_does_not_attach_to_someone_elses_existing_tournament(self):
        b = backups.create_tournament_backup(self.foreign, label="他人")
        data = {"format": "iscony-tournament-backup", "format_version": 1,
                "schema_version": b.schema_version, "tournament_code": b.tournament_code,
                "tournament_name": b.tournament_name, "objects": b.payload}
        response = self.client.post(reverse("tournament_backup_import"), {
            "backup_file": SimpleUploadedFile("backup.json", json.dumps(data).encode()),
        })
        self.assertRedirects(response, reverse("tournament_list"))
        self.assertEqual(TournamentBackup.objects.count(), 1)

    def test_revive_owner_fallback(self):
        b = self.deleted_backup(None, "FALLBACK")
        result = backups.revive_tournament_from_backup(b, owner=self.owner)
        self.assertEqual(result["tournament"].owner, self.owner)

    def test_protect_user_deletion(self):
        with self.assertRaises(ProtectedError):
            self.owner.delete()
        b = self.deleted_backup(self.other, "PROTECT")
        self.foreign.delete()
        with self.assertRaises(ProtectedError):
            self.other.delete()
        self.assertEqual(b.owner, self.other)


@override_settings(ISCONY_LOGIN_REQUIRED=True, ISCONY_TOURNAMENT_ACCESS_CHECK=True,
                   LANGUAGE_CODE="en-us")
class InitialPasswordChangeTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_superuser("initial", password="P@ssw0rd")
        self.state = UserAccountState.objects.create(user=self.user, must_change_password=True)
        self.client.force_login(self.user)

    def test_password_change_labels_and_help_are_japanese(self):
        response = self.client.get(reverse("password_change"))
        for text in (
            "今のパスワード", "新しいパスワード", "新しいパスワード(確認用)",
            "8文字以上にしてください。", "ユーザー名などと似たものは使えません。",
            "よく使われるパスワードは使えません。", "数字だけのパスワードは使えません。",
            "確認のため、同じパスワードをもう一度入力してください。",
        ):
            self.assertContains(response, text)
        self.assertNotContains(response, "Old password")
        self.assertNotContains(response, "New password")

    def assert_password_rejected(self, old_password, password, confirmation, message):
        response = self.client.post(reverse("password_change"), {
            "old_password": old_password,
            "new_password1": password,
            "new_password2": confirmation,
        })
        self.assertContains(response, message)
        for field in response.context["form"]:
            if field.errors:
                items = format_html_join("", "<li>{}</li>", ((error,) for error in field.errors))
                self.assertContains(
                    response,
                    f'<ul class="initial-password-change-error" id="{field.auto_id}_error" role="alert">{items}</ul>',
                    html=True,
                )
        self.assertContains(response, "initial-password-change-field--invalid")
        self.state.refresh_from_db()
        self.assertTrue(self.state.must_change_password)
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password("P@ssw0rd"))

    def test_password_confirmation_precedes_conditions(self):
        response = self.client.get(reverse("password_change"))
        html = response.content.decode()
        old = html.index('name="old_password"')
        new = html.index('name="new_password1"')
        confirmation = html.index('name="new_password2"')
        help_text = html.index("確認のため、同じパスワードをもう一度入力してください。")
        conditions = html.index("パスワードの条件")
        self.assertLess(old, new)
        self.assertLess(new, confirmation)
        self.assertLess(confirmation, help_text)
        self.assertLess(help_text, conditions)

    @override_settings(AUTH_PASSWORD_VALIDATORS=[])
    def test_empty_conditions_hide_heading(self):
        response = self.client.get(reverse("password_change"))
        self.assertNotContains(response, "パスワードの条件")

    def test_non_field_error_is_highlighted_before_fields(self):
        message = "フォーム全体のエラー"
        with patch("core.form_defs.account.InitialPasswordChangeForm.clean",
                   side_effect=ValidationError(message)):
            response = self.client.post(reverse("password_change"), {
                "old_password": "P@ssw0rd",
                "new_password1": "A-new-secure-pass-785!",
                "new_password2": "A-new-secure-pass-785!",
            })
        self.assertContains(
            response,
            f'<ul class="initial-password-change-error" role="alert"><li>{message}</li></ul>',
            html=True,
        )
        html = response.content.decode()
        self.assertLess(html.index(message), html.index('name="old_password"'))

    def test_password_validation_errors_are_japanese_and_keep_flag(self):
        for password, message in (
            ("xQ7!", "短すぎます。8文字以上にしてください。"),
            ("528391746205", "数字だけのパスワードは使えません。"),
            ("password", "よく使われるパスワードのため使えません。"),
            ("initial", "ユーザー名などと似すぎています。"),
        ):
            with self.subTest(password=password):
                self.assert_password_rejected("P@ssw0rd", password, password, message)

    def test_incorrect_old_password_is_japanese(self):
        password = "A-new-secure-pass-785!"
        self.assert_password_rejected("wrong", password, password,
                                      "今のパスワードが正しくありません。")

    def test_password_mismatch_is_japanese(self):
        self.assert_password_rejected("P@ssw0rd", "A-new-secure-pass-785!", "different",
                                      "新しいパスワードが一致しません。")

    def test_required_fields_are_japanese(self):
        self.assert_password_rejected("", "", "", "この項目を入力してください。")

    @override_settings(AUTH_PASSWORD_VALIDATORS=[{
        "NAME": "django.contrib.auth.password_validation.MinimumLengthValidator",
        "OPTIONS": {"min_length": 12},
    }])
    def test_help_and_error_follow_configured_validators(self):
        response = self.client.get(reverse("password_change"))
        self.assertContains(response, "<ul><li>12文字以上にしてください。</li></ul>", html=True)
        self.assertNotContains(response, "数字だけのパスワードは使えません。")
        self.assert_password_rejected("P@ssw0rd", "xQ7!abcDe", "xQ7!abcDe",
                                      "短すぎます。12文字以上にしてください。")

    def test_unknown_password_validation_error_is_preserved(self):
        with patch("core.form_defs.account.validate_password", side_effect=ValidationError(
            "Custom rule: %(detail)s", code="custom_rule", params={"detail": "unchanged"},
        )):
            self.assert_password_rejected("P@ssw0rd", "A-new-secure-pass-785!",
                                          "A-new-secure-pass-785!", "Custom rule: unchanged")

    def test_all_paths_including_admin_redirect_and_password_change_keeps_login(self):
        for path in ("/", "/isconyadm/", "/isconyadm/auth/user/add/", "/missing/", "/login/"):
            for method in (self.client.get, self.client.post):
                self.assertRedirects(method(path), reverse("password_change"), fetch_redirect_response=False)
        self.assertEqual(self.client.get(reverse("password_change")).status_code, 200)
        self.assertEqual(self.client.get(reverse("password_change_done")).status_code, 200)
        response = self.client.post(reverse("password_change"), {
            "old_password": "P@ssw0rd", "new_password1": "A-new-secure-pass-785!",
            "new_password2": "A-new-secure-pass-785!",
        })
        self.assertRedirects(response, reverse("password_change_done"))
        self.state.refresh_from_db()
        self.assertFalse(self.state.must_change_password)
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password("A-new-secure-pass-785!"))
        self.assertEqual(self.client.get("/isconyadm/").status_code, 200)
        self.assertEqual(self.client.get(reverse("tournament_list")).status_code, 200)

    def test_invalid_password_does_not_clear_flag(self):
        self.client.post(reverse("password_change"), {"old_password": "wrong"})
        self.state.refresh_from_db()
        self.assertTrue(self.state.must_change_password)

    def test_static_allowed_and_public_redirects(self):
        self.assertNotEqual(self.client.get("/static/core/example.css").status_code, 302)
        t = Tournament.objects.create(name="公開", code="PUBLIC", is_public=True)
        self.assertRedirects(self.client.get(reverse("public_tournament_detail", args=[t.public_token])),
                             reverse("password_change"), fetch_redirect_response=False)

    def test_logout_allowed(self):
        self.assertRedirects(self.client.post(reverse("logout")), reverse("login"))

    def test_admin_logout_allowed(self):
        self.assertRedirects(self.client.post(reverse("admin:logout")), reverse("login"))
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_admin_creation_marks_user_but_programmatic_creation_does_not(self):
        request = RequestFactory().get("/isconyadm/auth/user/add/")
        request.user = self.user
        added = User(username="from-admin")
        added.set_password("test-password")
        model_admin = admin.site._registry[User]
        model_admin.save_model(request, added, None, change=False)
        self.assertTrue(UserAccountState.objects.get(user=added).must_change_password)
        ordinary = User.objects.create_user("programmatic")
        self.assertFalse(UserAccountState.objects.filter(user=ordinary).exists())
        model_admin.save_model(request, ordinary, None, change=True)
        self.assertFalse(UserAccountState.objects.filter(user=ordinary).exists())

    def test_tournament_admin_assigns_owner_and_can_change(self):
        request = RequestFactory().get("/isconyadm/")
        request.user = self.user
        t = Tournament(name="管理画面", code="ADMIN", start_date=date(2026, 12, 15))
        model_admin = admin.site._registry[Tournament]
        model_admin.save_model(request, t, None, change=False)
        self.assertEqual(t.owner, self.user)
        other = User.objects.create_user("new-owner")
        t.owner = other
        model_admin.save_model(request, t, None, change=True)
        t.refresh_from_db()
        self.assertEqual(t.owner, other)


class OwnershipMigrationSeedTests(TestCase):
    def seed(self):
        migration = importlib.import_module("core.migrations.0084_tournament_ownership")
        # Historical model registry, as used by RunPython, rather than live models.
        from django.db.migrations.loader import MigrationLoader
        historical = MigrationLoader(connection).project_state([("core", "0084_tournament_ownership")]).apps
        migration.seed_tournament_owners(historical, SimpleNamespace(connection=connection))

    def test_absent_user_created_and_empty_owners_assigned(self):
        User.objects.filter(username="isconyadm").delete()
        t = Tournament.objects.create(name="移行", code="SEED", start_date=date(2026, 12, 15))
        b = backups.create_tournament_backup(t, label="移行前")
        self.seed()
        user = User.objects.get(username="isconyadm")
        self.assertTrue(user.is_superuser and user.is_staff and user.is_active)
        self.assertTrue(check_password("P@ssw0rd", user.password))
        self.assertTrue(UserAccountState.objects.get(user=user).must_change_password)
        t.refresh_from_db(); b.refresh_from_db()
        self.assertEqual(t.owner, user)
        self.assertEqual(b.owner, user)

    def test_existing_user_and_state_are_unchanged_and_owned_rows_retained(self):
        User.objects.filter(username="isconyadm").delete()
        user = User.objects.create_user("isconyadm", password="keep-this", is_staff=False, is_active=False)
        other = User.objects.create_user("original")
        t = Tournament.objects.create(name="既存", code="EXIST", start_date=date(2026, 12, 15), owner=other)
        self.seed()
        user.refresh_from_db(); t.refresh_from_db()
        self.assertFalse(user.is_staff or user.is_superuser or user.is_active)
        self.assertTrue(user.check_password("keep-this"))
        self.assertFalse(UserAccountState.objects.filter(user=user).exists())
        self.assertEqual(t.owner, other)
        state = UserAccountState.objects.create(user=user, must_change_password=False)
        self.seed()
        state.refresh_from_db()
        self.assertFalse(state.must_change_password)

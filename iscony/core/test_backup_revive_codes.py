"""削除済み大会のコード変更と、現在のコードを保持する復元。"""
import json
from unittest.mock import patch
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db.models.query import QuerySet
from django.test import TestCase, override_settings
from django.urls import reverse

from .forms import TournamentReviveForm
from .models import Category, Tournament, TournamentBackup
from .services import backups


class ReviveCodeSuggestionTests(TestCase):
    def test_invalid_code_uses_sanitized_base(self):
        for code in ("a/b", "A.B", "ab"):
            with self.subTest(code=code):
                self.assertEqual(backups.suggest_tournament_revive_code(code), "AB")
        self.assertEqual(backups.suggest_tournament_revive_code("日本"), "")
        self.assertEqual(backups.suggest_tournament_revive_code("a" * 21), "A" * 20)
        Tournament.objects.create(code="AB", name="使用済み")
        self.assertEqual(backups.suggest_tournament_revive_code("a/b"), "AB-2")

    def test_first_unused_suffix(self):
        self.assertEqual(backups.suggest_tournament_revive_code("X"), "X-2")
        Tournament.objects.create(code="X-2", name="使用済み")
        self.assertEqual(backups.suggest_tournament_revive_code("X"), "X-3")

    def test_twenty_characters_and_two_digit_suffix(self):
        code = "ABCDEFGHIJKLMNOPQRST"
        self.assertEqual(backups.suggest_tournament_revive_code(code), "ABCDEFGHIJKLMNOPQR-2")
        for number in range(2, 10):
            Tournament.objects.create(code=code[:18] + f"-{number}", name="使用済み")
        self.assertEqual(backups.suggest_tournament_revive_code(code), "ABCDEFGHIJKLMNOPQ-10")

    def test_exhausted_suggestions_are_empty_and_bounded(self):
        Tournament.objects.bulk_create([
            Tournament(code=f"X-{number}", name="使用済み", public_token=uuid4().hex)
            for number in range(2, 1000)
        ])
        self.assertEqual(backups.suggest_tournament_revive_code("X"), "")


@override_settings(ISCONY_LOGIN_REQUIRED=True, ISCONY_TOURNAMENT_ACCESS_CHECK=True)
class TournamentReviveCodeTests(TestCase):
    def setUp(self):
        self.owner = get_user_model().objects.create_user("reviver", password="test-password")
        self.client.force_login(self.owner)
        self.tournament = Tournament.objects.create(code="ORIGINAL", name="元大会", owner=self.owner)
        self.category = Category.objects.create(tournament=self.tournament, name="カテゴリ")
        self.backup = backups.create_tournament_backup(self.tournament, label="保存")
        self.older_backup = backups.create_tournament_backup(self.tournament, label="古い保存")
        self.pk = self.tournament.pk
        self.url = reverse("tournament_backup_revive", args=[self.backup.pk])

    def delete_tournament(self):
        self.tournament.delete()
        self.backup.refresh_from_db()

    def occupy_original_code(self):
        return Tournament.objects.create(code="ORIGINAL", name="別大会", owner=self.owner)

    def set_backup_code(self, code):
        for item in self.backup.payload:
            if item["model"] == "core.tournament":
                item["fields"]["code"] = code
        self.backup.save(update_fields=["payload"])

    def assert_nothing_revived(self):
        self.assertFalse(Tournament.objects.filter(pk=self.pk).exists())
        self.assertFalse(Category.objects.filter(pk=self.category.pk).exists())
        self.assertEqual(TournamentBackup.objects.filter(tournament__isnull=True).count(), 2)

    def test_invalid_original_code_requires_new_code(self):
        self.delete_tournament()
        for code, suggestion in (("a/b", "AB"), ("A.B", "AB"), ("日本", "")):
            with self.subTest(code=code):
                self.set_backup_code(code)
                response = self.client.get(self.url)
                self.assertContains(response, f"この大会コード({code})には使えない文字が含まれています。")
                self.assertContains(response, 'name="new_code"')
                self.assertEqual(response.context["form"]["new_code"].value(), suggestion)
                for posted in ({}, {"new_code": ""}, {"new_code": "A.B"}):
                    response = self.client.post(self.url, posted)
                    self.assertContains(response, "新しい大会コードを入力してください。" if not posted.get("new_code")
                                        else "大会コードには英数字と _ - だけが使えます。")
                    self.assert_nothing_revived()
                with self.assertRaisesMessage(ValidationError, f"元の大会コード({code})には使えない文字"):
                    backups.revive_tournament_from_backup(self.backup)
                self.assert_nothing_revived()
        self.set_backup_code("a/b")
        self.assertRedirects(self.client.post(self.url, {"new_code": "REVIVED"}),
                             reverse("maintenance_menu", args=["REVIVED"]))
        self.assertEqual(Tournament.objects.get(pk=self.pk).code, "REVIVED")
        self.assertTrue(Category.objects.filter(pk=self.category.pk).exists())

    def test_invalid_original_code_message_takes_priority_over_conflict(self):
        self.delete_tournament()
        self.set_backup_code("A.B")
        Tournament.objects.create(code="A.B", name="使用済み")
        response = self.client.get(self.url)
        self.assertTrue(response.context["code_conflict"])
        self.assertContains(response, "この大会コード(A.B)には使えない文字が含まれています。")
        self.assertNotContains(response, "は別の大会で使われています。")

    def test_invalid_code_service_error_keeps_bound_form(self):
        self.delete_tournament()
        self.set_backup_code("A.B")

        def conflict(*args, **kwargs):
            Tournament.objects.create(code="A.B", name="使用済み")
            raise ValidationError("復活できません。")

        with patch("core.views.backup.revive_tournament_from_backup", side_effect=conflict):
            response = self.client.post(self.url, {"new_code": "NEW"})
        self.assertContains(response, "復活できません。")
        self.assertEqual(response.context["form"]["new_code"].value(), "NEW")
        self.assert_nothing_revived()

    def test_without_conflict_has_no_input_and_ignores_posted_code(self):
        self.delete_tournament()
        self.assertNotContains(self.client.get(self.url), 'name="new_code"')
        self.assertRedirects(self.client.post(self.url, {"new_code": "IGNORE"}),
                             reverse("maintenance_menu", args=["ORIGINAL"]))
        self.assertEqual(Tournament.objects.get(pk=self.pk).code, "ORIGINAL")

    def test_conflict_revives_data_and_relinks_old_backups(self):
        public_token = self.tournament.public_token
        self.delete_tournament()
        other = self.occupy_original_code()
        self.backup.tournament_code = "STALE"
        self.backup.save(update_fields=["tournament_code"])
        response = self.client.get(self.url)
        self.assertContains(response, "この大会コード(ORIGINAL)は別の大会で使われています。")
        self.assertContains(response, 'name="new_code"')
        self.assertContains(response, 'maxlength="20"')
        self.assertEqual(response.context["form"]["new_code"].value(), "ORIGINAL-2")
        self.assertRedirects(self.client.post(self.url, {"new_code": "  revived  "}),
                             reverse("maintenance_menu", args=["REVIVED"]))
        restored = Tournament.objects.get(pk=self.pk)
        self.assertEqual(restored.code, "REVIVED")
        self.assertEqual(restored.owner, self.owner)
        self.assertEqual(restored.public_token, public_token)
        self.assertTrue(Category.objects.filter(pk=self.category.pk, tournament=restored).exists())
        self.assertEqual(TournamentBackup.objects.filter(tournament=restored).count(), 2)
        self.older_backup.refresh_from_db()
        backups.restore_tournament_backup(self.older_backup)
        restored.refresh_from_db()
        self.assertEqual(restored.code, "REVIVED")
        other.refresh_from_db()
        self.assertEqual(other.code, "ORIGINAL")

    def test_invalid_codes_redisplay_errors_without_writing(self):
        self.delete_tournament()
        self.occupy_original_code()
        for code, message in [
            ("", "新しい大会コードを入力してください。"),
            ("   ", "新しい大会コードを入力してください。"),
            ("X" * 21, "新しい大会コードは20文字以内で入力してください。"),
            (" original ", "この大会コードは既に使われています。"),
            ("ß" * 11, "新しい大会コードは20文字以内で入力してください。"),
        ]:
            with self.subTest(code=code):
                response = self.client.post(self.url, {"new_code": code})
                self.assertContains(response, message)
                self.assertFalse(Tournament.objects.filter(pk=self.pk).exists())
                self.assertFalse(Category.objects.filter(pk=self.category.pk).exists())
                self.assertEqual(TournamentBackup.objects.filter(tournament__isnull=True).count(), 2)

    def test_form_normalizes_lowercase(self):
        form = TournamentReviveForm({"new_code": "  new-code  "})
        self.assertTrue(form.is_valid())
        self.assertEqual(form.cleaned_data["new_code"], "NEW-CODE")

    def test_service_checks_actual_code(self):
        self.delete_tournament()
        self.occupy_original_code()
        Tournament.objects.create(code="TAKEN", name="使用済み")
        with self.assertRaisesMessage(ValidationError, "同じ大会コード(TAKEN)の大会が既にあります。"):
            backups.revive_tournament_from_backup(self.backup, new_code="TAKEN")
        self.assertFalse(Tournament.objects.filter(pk=self.pk).exists())

    def test_code_taken_after_precheck_rolls_back(self):
        self.delete_tournament()
        self.occupy_original_code()
        original_exists = QuerySet.exists
        skipped = False

        def exists(queryset):
            nonlocal skipped
            if not skipped and queryset.model is Tournament and "code" in str(queryset.query):
                skipped = True
                return False
            return original_exists(queryset)

        # 事前確認だけを通過させ、実際のDB一意制約違反を起こす。
        with patch.object(QuerySet, "exists", exists):
            with self.assertRaisesMessage(ValidationError, "同じ大会コード(ORIGINAL)の大会が既にあります。"):
                backups.revive_tournament_from_backup(self.backup)
        self.assertTrue(skipped)
        self.assertFalse(Tournament.objects.filter(pk=self.pk).exists())
        self.assertFalse(Category.objects.filter(pk=self.category.pk).exists())
        self.assertEqual(TournamentBackup.objects.filter(tournament__isnull=True).count(), 2)

    def test_service_error_keeps_bound_form_on_confirmation(self):
        self.delete_tournament()
        self.occupy_original_code()
        with patch("core.views.backup.revive_tournament_from_backup", side_effect=ValidationError(
            "同じ大会コード(NEW)の大会が既にあります。",
        )):
            response = self.client.post(self.url, {"new_code": "NEW"})
        self.assertContains(response, "同じ大会コード(NEW)の大会が既にあります。")
        self.assertEqual(response.context["form"]["new_code"].value(), "NEW")

    def test_original_code_taken_during_post_shows_new_code_form(self):
        self.delete_tournament()

        def conflict(*args, **kwargs):
            self.occupy_original_code()
            raise ValidationError("同じ大会コード(ORIGINAL)の大会が既にあります。")

        with patch("core.views.backup.revive_tournament_from_backup", side_effect=conflict):
            response = self.client.post(self.url)
        self.assertContains(response, "同じ大会コード(ORIGINAL)の大会が既にあります。")
        self.assertEqual(response.context["form"]["new_code"].value(), "ORIGINAL-2")

    def test_import_then_revive_with_new_code(self):
        data = backups.backup_file_data(self.backup)
        self.delete_tournament()
        self.occupy_original_code()
        response = self.client.post(reverse("tournament_backup_import"), {
            "backup_file": SimpleUploadedFile("backup.json", json.dumps(data, default=str).encode()),
        })
        imported = TournamentBackup.objects.get(label="ファイル読み込み: 保存")
        url = reverse("tournament_backup_revive", args=[imported.pk])
        self.assertRedirects(response, url)
        self.assertEqual(self.client.get(url).context["form"]["new_code"].value(), "ORIGINAL-2")
        self.assertRedirects(self.client.post(url, {"new_code": "IMPORTED"}),
                             reverse("maintenance_menu", args=["IMPORTED"]))
        self.assertEqual(Tournament.objects.get(pk=self.pk).code, "IMPORTED")
        self.assertTrue(Category.objects.filter(pk=self.category.pk).exists())

    def test_normal_restore_keeps_current_code_and_auto_backup(self):
        self.tournament.code = "CURRENT"
        self.tournament.save(update_fields=["code"])
        self.occupy_original_code()
        result = backups.restore_tournament_backup(self.backup)
        self.tournament.refresh_from_db()
        self.assertEqual(self.tournament.code, "CURRENT")
        self.assertEqual(result["pre_restore_backup"].tournament_code, "CURRENT")
        self.assertTrue(Category.objects.filter(pk=self.category.pk).exists())

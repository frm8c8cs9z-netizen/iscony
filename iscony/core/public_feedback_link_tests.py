"""大会ごとのご意見フォーム設定、公開表示、バックアップ互換性。"""
import json

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse

from .models import Category, Tournament
from .services import backups


@override_settings(ISCONY_LOGIN_REQUIRED=True, PUBLIC_VIEW_CACHE_SECONDS=0)
class PublicFeedbackLinkTests(TestCase):
    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)
        self.url = "https://forms.example.com/feedback?a=1&b=2"
        self.tournament = Tournament.objects.create(
            name="公開大会", code="FEEDBACK", is_public=True, feedback_form_url=self.url,
        )
        self.category = Category.objects.create(tournament=self.tournament, name="一般")
        self.user = get_user_model().objects.create_user(username="feedback-operator")
        self.client.force_login(self.user)
        self.settings_url = reverse("tournament_settings", args=[self.tournament.code])
        self.public_urls = [
            reverse("public_tournament_detail", args=[self.tournament.public_token]),
            reverse("public_schedule_view_token", args=[self.tournament.public_token]),
            reverse("public_category_results_id_token", args=[self.tournament.public_token, self.category.pk]),
            reverse("public_category_results_token", args=[self.tournament.public_token, self.category.public_token]),
        ]

    def save_url(self, url):
        return self.client.post(self.settings_url, {
            "action": "update_feedback_form_url", "feedback_form_url": url,
        }, follow=True)

    def assert_status(self, response, status):
        self.assertEqual(response.redirect_chain, [
            (self.settings_url + f"?feedback_url={status}#public-settings", 302),
        ])
        form = response.content.decode().split('value="update_feedback_form_url"')[1].split('</form>')[0]
        message = "保存しました" if status == "saved" else "https:// で始まるURLを入力してください。"
        style = "success" if status == "saved" else "error"
        self.assertInHTML(
            f'<span id="feedback-form-url-status" class="tournament-bracket-assign-status--{style}" '
            f'aria-live="polite">{message}</span>', form,
        )
        self.assertLess(form.index('type="submit"'), form.index('id="feedback-form-url-status"'))
        self.assertEqual(list(response.context["messages"]), [])

    def test_save_strips_and_clear_with_whitespace(self):
        for submitted, expected in ((" \n" + self.url + "\t ", self.url), (" \r\n\t", "")):
            with self.subTest(submitted=submitted):
                self.assert_status(self.save_url(submitted), "saved")
                self.tournament.refresh_from_db()
                self.assertEqual(self.tournament.feedback_form_url, expected)

    def test_invalid_urls_preserve_saved_value(self):
        for url in (
            "http://example.com/", "ftp://example.com/", "//example.com/", "javascript:alert(1)",
            "HTTPS://example.com/", "https://", "https://invalid", "https://exa mple.com/",
            "https://example.com/" + "a" * 481,
        ):
            with self.subTest(url=url):
                self.assert_status(self.save_url(url), "invalid")
                self.tournament.refresh_from_db()
                self.assertEqual(self.tournament.feedback_form_url, self.url)

    def test_limit_is_checked_after_stripping(self):
        url = "https://example.com/" + "a" * 480
        self.assertEqual(len(url), 500)
        self.assert_status(self.save_url(" " + url + "\n"), "saved")
        self.tournament.refresh_from_db()
        self.assertEqual(self.tournament.feedback_form_url, url)

    def test_form_label_help_and_input(self):
        response = self.client.get(self.settings_url)
        self.assertContains(response, '<label for="feedback-form-url">ご意見・ご感想フォームのURL</label>', html=True)
        self.assertContains(response, 'type="url" id="feedback-form-url" name="feedback_form_url"')
        form = response.content.decode().split('value="update_feedback_form_url"')[1].split('</form>')[0]
        self.assertIn('maxlength="500"', form)
        self.assertIn('設定すると、一般公開画面の下にリンクが表示されます。空欄にすると表示されません。', form)

    def test_unknown_status_is_ignored(self):
        response = self.client.get(self.settings_url, {"feedback_url": "unknown"})
        self.assertNotContains(response, 'id="feedback-form-url-status"')

    def test_anonymous_cannot_save(self):
        self.client.logout()
        response = self.save_url("")
        self.assertIn('/login/', response.redirect_chain[0][0])
        self.tournament.refresh_from_db()
        self.assertEqual(self.tournament.feedback_form_url, self.url)

    def test_all_public_routes_show_link_at_bottom_for_anonymous(self):
        self.client.logout()
        for url in self.public_urls:
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertContains(response, 'ご意見・ご感想はこちら', count=1)
                self.assertContains(response, f'<a href="{self.url}" target="_blank" rel="noopener noreferrer" '
                                    'style="display: inline-flex; align-items: center; justify-content: center; '
                                    'box-sizing: border-box; min-height: 48px; padding: 12px 20px;">ご意見・ご感想はこちら</a>', html=True)
                self.assertTemplateUsed(response, "core/_public_feedback_link.html")
                self.assertLess(response.content.decode().index('class="public-feedback"'),
                                response.content.decode().index('</body>'))

    def test_empty_or_unsafe_urls_never_show_on_public_pages(self):
        self.client.logout()
        for value in ("", "http://example.com/", "javascript:alert(1)", "//example.com/"):
            self.tournament.feedback_form_url = value
            self.tournament.save(update_fields=["feedback_form_url"])
            for url in self.public_urls:
                with self.subTest(value=value, url=url):
                    self.assertNotContains(self.client.get(url), "ご意見・ご感想はこちら")

    def test_operator_pages_do_not_show_link(self):
        for name, args in (
            ("tournament_detail", [self.tournament.code]),
            ("schedule_view", [self.tournament.code]),
            ("category_stage_overview", [self.category.pk]),
            ("tournament_settings", [self.tournament.code]),
        ):
            with self.subTest(name=name):
                self.assertNotContains(self.client.get(reverse(name, args=args)), "ご意見・ご感想はこちら")

    def test_other_tournament_does_not_inherit_link(self):
        other = Tournament.objects.create(name="別大会", code="NOFEEDBACK", is_public=True)
        self.assertNotContains(self.client.get(reverse("public_tournament_detail", args=[other.public_token])),
                              "ご意見・ご感想はこちら")

    def test_private_tournament_public_routes_are_unavailable(self):
        self.tournament.is_public = False
        self.tournament.save(update_fields=["is_public"])
        for url in self.public_urls:
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url).status_code, 404)

    @override_settings(PUBLIC_VIEW_CACHE_SECONDS=60)
    def test_saving_and_clearing_invalidates_public_cache(self):
        url = self.public_urls[0]
        self.assertContains(self.client.get(url), "ご意見・ご感想はこちら")
        self.save_url("")
        self.assertNotContains(self.client.get(url), "ご意見・ご感想はこちら")
        self.save_url(self.url)
        self.assertContains(self.client.get(url), "ご意見・ご感想はこちら")

    def download_and_import(self, backup, *, legacy_schema=None):
        response = self.client.get(reverse("tournament_backup_download", args=[self.tournament.code, backup.pk]))
        self.assertEqual(response.status_code, 200)
        data = response.json()
        if legacy_schema:
            data["schema_version"] = legacy_schema
            for item in data["objects"]:
                if item["model"] == "core.tournament":
                    item["fields"].pop("feedback_form_url")
        return backups.import_backup_file(SimpleUploadedFile("backup.json", json.dumps(data).encode()))

    def test_backup_download_import_restore_retains_url(self):
        backup = backups.create_tournament_backup(self.tournament, label="ご意見フォーム")
        self.assertEqual(backup.schema_version, backups.current_schema_version())
        imported = self.download_and_import(backup)
        self.tournament.feedback_form_url = ""
        self.tournament.save(update_fields=["feedback_form_url"])
        backups.restore_tournament_backup(imported)
        self.tournament.refresh_from_db()
        self.assertEqual(self.tournament.feedback_form_url, self.url)

    def test_legacy_backups_restore_missing_field_as_empty(self):
        backup = backups.create_tournament_backup(self.tournament, label="旧形式")
        for version in ("0074_alter_tournament_score_sheet_print_match_code",
                        "0072_tournament_public_qr_comment", "0063_tournamententry_added_on_day_and_more"):
            with self.subTest(version=version):
                imported = self.download_and_import(backup, legacy_schema=version)
                backups.restore_tournament_backup(imported)
                self.tournament.refresh_from_db()
                self.assertEqual(self.tournament.feedback_form_url, "")

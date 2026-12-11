"""一般向けのお知らせの設定、公開範囲、保存互換性をテストDBで検証する。"""
import json

from django.contrib import admin
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.template.loader import render_to_string
from django.test import RequestFactory, TestCase, override_settings
from django.urls import reverse

from .models import Category, Tournament
from .services import backups
from .services.operations import clone_tournament_without_results


@override_settings(ISCONY_LOGIN_REQUIRED=True, PUBLIC_VIEW_CACHE_SECONDS=0)
class PublicNoticeTests(TestCase):
    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)
        self.tournament = Tournament.objects.create(
            name="お知らせ大会", code="NOTICE", is_public=True,
        )
        self.category = Category.objects.create(tournament=self.tournament, name="一般")
        self.user = get_user_model().objects.create_user(username="notice-operator")
        self.public_urls = [
            reverse("public_tournament_detail", args=[self.tournament.public_token]),
            reverse("public_schedule_view_token", args=[self.tournament.public_token]),
            reverse("public_category_results_id_token", args=[self.tournament.public_token, self.category.pk]),
            reverse("public_category_results_token", args=[self.tournament.public_token, self.category.public_token]),
        ]
        self.notice = "テスト運用中のシステムです。結果が実際と異なることがあります。\n必ず張り出しでご確認ください。"

    def save_notice(self, value):
        self.tournament.public_notice = value
        self.tournament.save(update_fields=["public_notice"])

    def test_blank_notice_outputs_nothing_on_all_public_routes(self):
        self.assertEqual(render_to_string("core/_public_notice.html", {"tournament": self.tournament}), "")
        for url in self.public_urls:
            with self.subTest(url=url):
                self.assertNotContains(self.client.get(url), "public-notice")

    def test_notice_is_visible_with_line_breaks_on_all_public_routes(self):
        self.save_notice(self.notice)
        for url in self.public_urls:
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertContains(response, self.notice.replace("\n", "<br>"), count=1)
                self.assertContains(response, 'class="public-notice"', count=1)

    def test_script_is_escaped_on_all_public_routes(self):
        self.save_notice("<script>alert(1)</script>\n確認")
        for url in self.public_urls:
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertContains(response, "&lt;script&gt;alert(1)&lt;/script&gt;<br>確認")
                self.assertNotContains(response, "<script>alert(1)</script>")

    def test_operator_pages_do_not_show_notice(self):
        self.save_notice(self.notice)
        self.client.force_login(self.user)
        for name, args in (
            ("tournament_detail", [self.tournament.code]),
            ("schedule_view", [self.tournament.code]),
            ("category_stage_overview", [self.category.pk]),
        ):
            with self.subTest(name=name):
                response = self.client.get(reverse(name, args=args))
                self.assertNotContains(response, "public-notice")
                self.assertNotContains(response, "テスト運用中のシステムです。")

    def test_settings_save_strips_edges_and_retains_internal_newline(self):
        self.client.force_login(self.user)
        url = reverse("tournament_settings", args=[self.tournament.code])
        page = self.client.get(url)
        self.assertContains(page, 'name="public_notice"')
        self.assertContains(page, 'rows="4"')
        self.assertContains(page, "例: テスト運用中のシステムです。結果が実際と異なることがあります。必ず張り出しでご確認ください。")
        self.assertContains(page, "空欄なら表示しません。公開トップ・公開進行表・公開の結果画面に表示されます。")
        data = {name: page.context["form"][name].value() or "" for name in page.context["form"].fields}
        for submitted, expected in ((" \n\t" + self.notice + "\n ", self.notice), (" \n\t", "")):
            with self.subTest(submitted=submitted):
                data["public_notice"] = submitted
                self.assertEqual(self.client.post(url, data).status_code, 302)
                self.tournament.refresh_from_db()
                self.assertEqual(self.tournament.public_notice, expected)

    def test_admin_can_edit_notice(self):
        request = RequestFactory().get("/admin/")
        request.user = self.user
        self.assertIn("public_notice", admin.site._registry[Tournament].get_form(request).base_fields)

    def test_clone_copies_notice(self):
        self.save_notice(self.notice)
        clone = clone_tournament_without_results(self.tournament, name="複製大会", code="NOTICECOPY")
        self.assertEqual(clone.public_notice, self.notice)

    def download_and_import(self, backup, legacy_schema=None):
        self.client.force_login(self.user)
        response = self.client.get(reverse("tournament_backup_download", args=[self.tournament.code, backup.pk]))
        self.assertEqual(response.status_code, 200)
        data = response.json()
        if legacy_schema:
            data["schema_version"] = legacy_schema
            for item in data["objects"]:
                if item["model"] == "core.tournament":
                    item["fields"].pop("public_notice")
        return backups.import_backup_file(SimpleUploadedFile("backup.json", json.dumps(data).encode()))

    def test_backup_download_import_restore_retains_notice(self):
        self.save_notice(self.notice)
        backup = backups.create_tournament_backup(self.tournament, label="お知らせ")
        self.assertEqual(backup.schema_version, backups.current_schema_version())
        fields = next(item["fields"] for item in backup.payload if item["model"] == "core.tournament")
        self.assertEqual(fields["public_notice"], self.notice)
        imported = self.download_and_import(backup)
        self.save_notice("")
        backups.restore_tournament_backup(imported)
        self.tournament.refresh_from_db()
        self.assertEqual(self.tournament.public_notice, self.notice)

    def test_legacy_backup_without_notice_restores_empty(self):
        backup = backups.create_tournament_backup(self.tournament, label="旧形式")
        for version in ("0077_tournament_default_match_games", "0076_alter_participant_player2_name",
                        "0063_tournamententry_added_on_day_and_more"):
            with self.subTest(version=version):
                imported = self.download_and_import(backup, legacy_schema=version)
                self.save_notice(self.notice)
                backups.restore_tournament_backup(imported)
                self.tournament.refresh_from_db()
                self.assertEqual(self.tournament.public_notice, "")

    @override_settings(PUBLIC_VIEW_CACHE_SECONDS=60)
    def test_settings_save_invalidates_existing_public_cache(self):
        self.client.force_login(self.user)
        url = reverse("tournament_settings", args=[self.tournament.code])
        page = self.client.get(url)
        data = {name: page.context["form"][name].value() or "" for name in page.context["form"].fields}
        for value in (self.notice, ""):
            for public_url in self.public_urls:
                self.client.get(public_url)
            data["public_notice"] = value
            self.assertEqual(self.client.post(url, data).status_code, 302)
            for public_url in self.public_urls:
                response = self.client.get(public_url)
                if value:
                    self.assertContains(response, 'class="public-notice"')
                else:
                    self.assertNotContains(response, "public-notice")

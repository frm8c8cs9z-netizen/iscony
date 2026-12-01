"""公開URLのQR印刷とコメント保存・バックアップ互換性。"""
import copy
import io
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from pypdf import PdfReader
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfgen import canvas

from .models import Tournament
from .services import backups
from .views.pdf import _draw_public_tournament_qr_page, _register_japanese_pdf_font, _wrap_pdf_text


@override_settings(ISCONY_LOGIN_REQUIRED=True)
class PublicQrPdfTests(TestCase):
    def setUp(self):
        self.tournament = Tournament.objects.create(name="日本語大会", code="QR-ADMIN-CODE")
        self.user = get_user_model().objects.create_user(username="qr-operator")
        self.client.force_login(self.user)
        self.settings_url = reverse("tournament_settings", args=[self.tournament.code])
        self.pdf_url = reverse("public_tournament_qr_pdf", args=[self.tournament.code])

    def save_comment(self, text, *, show_url=True, **kwargs):
        data = {"action": "update_public_qr_comment", "public_qr_comment": text}
        if show_url:
            data["public_qr_show_url"] = "1"
        return self.client.post(self.settings_url, data, **kwargs)

    def test_show_url_defaults_to_true(self):
        self.tournament.refresh_from_db()
        self.assertIs(self.tournament.public_qr_show_url, True)

    def test_save_show_url_and_render_current_checkbox_state(self):
        for show_url in (False, True):
            with self.subTest(show_url=show_url):
                response = self.save_comment("印刷案内", show_url=show_url, follow=True)
                self.tournament.refresh_from_db()
                self.assertIs(self.tournament.public_qr_show_url, show_url)
                self.assertEqual(self.tournament.public_qr_comment, "印刷案内")
                self.assert_comment_status(response, "saved", "保存しました")
                checked = " checked" if show_url else ""
                self.assertContains(response, '<input type="checkbox" name="public_qr_show_url" '
                                    f'value="1" id="public-qr-show-url"{checked}>', html=True)
                self.assertContains(response, '<label for="public-qr-show-url">URLを印刷する</label>', html=True)

    def test_too_long_preserves_comment_and_show_url(self):
        for show_url in (True, False):
            with self.subTest(show_url=show_url):
                self.save_comment("保存済み", show_url=show_url)
                response = self.save_comment("あ" * 501, show_url=not show_url, follow=True)
                self.tournament.refresh_from_db()
                self.assertEqual(self.tournament.public_qr_comment, "保存済み")
                self.assertIs(self.tournament.public_qr_show_url, show_url)
                self.assert_comment_status(response, "too_long", "QR印刷用コメントは500文字以内で入力してください。")

    def test_url_drawing_follows_setting_but_qr_always_encodes_url(self):
        public_url = "https://example.com/public/tournament/"
        for show_url in (True, False):
            with self.subTest(show_url=show_url):
                self.tournament.public_qr_show_url = show_url
                pdf = canvas.Canvas(io.BytesIO(), pagesize=A4)
                with patch.object(pdf, "drawCentredString") as draw, patch("core.views.pdf._draw_qr") as qr:
                    _draw_public_tournament_qr_page(pdf, self.tournament, public_url)
                drawn_text = "".join(call.args[2] for call in draw.call_args_list)
                self.assertEqual(public_url in drawn_text, show_url)
                self.assertEqual(qr.call_args.args[1], public_url)

    def test_hidden_url_layout_has_equal_margins_and_fits_comments(self):
        self.tournament.public_qr_show_url = False
        for comment in ("", "短いコメント", "あ\n" * 249 + "あ"):
            with self.subTest(comment_length=len(comment)):
                self.tournament.public_qr_comment = comment
                pdf = canvas.Canvas(io.BytesIO(), pagesize=A4)
                with patch.object(pdf, "drawCentredString") as draw, patch.object(pdf, "setFont") as fonts, patch(
                    "core.views.pdf._draw_qr",
                ) as qr:
                    _draw_public_tournament_qr_page(pdf, self.tournament, "https://example.com/")
                top = draw.call_args_list[0].args[1] + 20
                if comment:
                    size = fonts.call_args.args[1]
                    leading = (draw.call_args_list[-2].args[1] - draw.call_args_list[-1].args[1]
                               if "\n" in comment else size * 1.3)
                    bottom = draw.call_args_list[-1].args[1] + size - leading
                else:
                    bottom = qr.call_args.args[3]
                    expected_height = 26 + 8 * mm + 110 * mm
                    self.assertAlmostEqual(top - bottom, expected_height)
                self.assertAlmostEqual(A4[1] - top, bottom)
                self.assertGreaterEqual(bottom, 20 * mm - 1e-8)
                if len(comment) > 100:
                    self.assertAlmostEqual(bottom, 20 * mm)

    def assert_comment_status(self, response, status, message):
        self.assertEqual(response.redirect_chain, [
            (self.settings_url + f"?qr_comment={status}#public-settings", 302),
        ])
        html = response.content.decode()
        comment_form = html.split('value="update_public_qr_comment"', 1)[1].split("</form>", 1)[0]
        status_class = "success" if status == "saved" else "error"
        self.assertInHTML(
            '<span id="public-qr-comment-status" '
            f'class="tournament-bracket-assign-status--{status_class}" '
            f'aria-live="polite">{message}</span>',
            comment_form,
        )
        self.assertLess(comment_form.index('type="submit"'), comment_form.index('id="public-qr-comment-status"'))
        self.assertEqual(list(response.context["messages"]), [])
        self.assertNotIn('<div class="messages">', html)

    def test_save_normalizes_and_returns_to_public_section(self):
        response = self.save_comment("  ご案内\r\n\r\nこちらから確認  \r\n", follow=True)
        self.tournament.refresh_from_db()
        self.assertEqual(self.tournament.public_qr_comment, "ご案内\n\nこちらから確認")
        self.assert_comment_status(response, "saved", "保存しました")
        self.assertContains(response, 'name="public_qr_comment"')
        self.assertContains(response, "改行はそのまま反映されます。")

    def test_limit_and_clear(self):
        self.save_comment("あ" * 500)
        response = self.save_comment("い" * 501, follow=True)
        self.tournament.refresh_from_db()
        self.assertEqual(self.tournament.public_qr_comment, "あ" * 500)
        self.assert_comment_status(response, "too_long", "QR印刷用コメントは500文字以内で入力してください。")
        self.save_comment(" \r\n ")
        self.tournament.refresh_from_db()
        self.assertEqual(self.tournament.public_qr_comment, "")

    def test_limit_is_checked_after_normalizing_and_stripping(self):
        comment = "あ" * 498 + "\r\nい"
        response = self.save_comment("  " + comment + "\r ", follow=True)
        self.assert_comment_status(response, "saved", "保存しました")
        self.tournament.refresh_from_db()
        self.assertEqual(self.tournament.public_qr_comment, "あ" * 498 + "\nい")
        self.save_comment("あ\rい")
        self.tournament.refresh_from_db()
        self.assertEqual(self.tournament.public_qr_comment, "あ\nい")

    def test_unknown_comment_status_is_ignored(self):
        for status in ("", "unknown", "<script>alert(1)</script>"):
            with self.subTest(status=status):
                response = self.client.get(self.settings_url, {"qr_comment": status})
                self.assertNotContains(response, 'id="public-qr-comment-status"')

    def test_other_actions_keep_global_messages(self):
        response = self.client.post(self.settings_url, {
            "action": "update_public_visibility", "is_public": "1",
        }, follow=True)
        self.assertContains(response, '<div class="messages">')
        self.assertContains(response, "一般公開を有効にしました。")
        self.assertNotContains(response, 'id="public-qr-comment-status"')

    def test_anonymous_cannot_update(self):
        self.client.logout()
        response = self.save_comment("変更不可")
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("login"), response.url)
        self.tournament.refresh_from_db()
        self.assertEqual(self.tournament.public_qr_comment, "")

    def test_pdf_contains_japanese_title_comment_and_public_url_only(self):
        self.save_comment("ご来場ありがとうございます\r\n結果はこちら")
        response = self.client.get(self.pdf_url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "application/pdf")
        reader = PdfReader(io.BytesIO(response.content))
        self.assertEqual(len(reader.pages), 1)
        text = reader.pages[0].extract_text()
        for expected in ("日本語大会", "ご来場ありがとうございます", "結果はこちら", self.tournament.public_token):
            self.assertIn(expected, text)
        for forbidden in ("Code:", "Public tournament URL", self.tournament.code):
            self.assertNotIn(forbidden, text)

    def test_empty_and_long_comment_remain_one_a4_page(self):
        for comment in ("", "長いコメント" * 100, "あ\n" * 249 + "あ"):
            with self.subTest(length=len(comment)):
                self.tournament.public_qr_comment = comment
                self.tournament.save(update_fields=["public_qr_comment"])
                reader = PdfReader(io.BytesIO(self.client.get(self.pdf_url).content))
                self.assertEqual(len(reader.pages), 1)
                self.assertAlmostEqual(float(reader.pages[0].mediabox.width), A4[0], places=3)
                self.assertAlmostEqual(float(reader.pages[0].mediabox.height), A4[1], places=3)
                self.assertIn("http://testserver/", reader.pages[0].extract_text())

    def test_width_wrapping_preserves_newlines_and_blank_lines(self):
        _register_japanese_pdf_font()
        lines = _wrap_pdf_text("あいうえお\n\nかきくけこ", "NotoSansJP", 14, 30)
        self.assertIn("", lines)
        self.assertEqual("".join(lines), "あいうえおかきくけこ")
        self.assertTrue(all(pdfmetrics.stringWidth(line, "NotoSansJP", 14) <= 30 for line in lines))

    def test_layout_is_centered_fits_and_shrinks_long_comments(self):
        self.tournament.name = "日本語大会" * 18
        self.tournament.public_qr_comment = "長いコメントです。" * 55
        pdf = canvas.Canvas(io.BytesIO(), pagesize=A4)
        with patch.object(pdf, "drawCentredString", wraps=pdf.drawCentredString) as draw, patch.object(
            pdf, "setFont", wraps=pdf.setFont,
        ) as fonts, patch("core.views.pdf._draw_qr") as qr:
            _draw_public_tournament_qr_page(pdf, self.tournament, "https://example.com/" + "x" * 200)
        for call in draw.call_args_list:
            x, y, _ = call.args
            self.assertEqual(x, A4[0] / 2)
            self.assertGreaterEqual(y, 20 * mm)
            self.assertLess(y, A4[1] - 20 * mm)
        self.assertEqual(qr.call_args.args[-1], 110 * mm)
        self.assertTrue(any(call.args[0] == "NotoSansJP" and 8 <= call.args[1] < 14
                            for call in fonts.call_args_list))

    def test_vertical_margins_are_equal_for_short_and_fitted_comments(self):
        for comment in ("", "短いコメント", "あ\n" * 249 + "あ"):
            with self.subTest(comment_length=len(comment)):
                self.tournament.public_qr_comment = comment
                pdf = canvas.Canvas(io.BytesIO(), pagesize=A4)
                with patch.object(pdf, "drawCentredString") as draw, patch("core.views.pdf._draw_qr"):
                    _draw_public_tournament_qr_page(pdf, self.tournament, "https://example.com/")
                # 各ブロックの高さは行送りを含む。先頭は20pt、末尾は12pt/16ptのURL行。
                top = draw.call_args_list[0].args[1] + 20
                bottom = draw.call_args_list[-1].args[1] + 12 - 16
                self.assertAlmostEqual(A4[1] - top, bottom)
                self.assertGreaterEqual(bottom, 20 * mm - 1e-8)
                if len(comment) > 100:
                    self.assertAlmostEqual(top, A4[1] - 20 * mm)
                    self.assertAlmostEqual(bottom, 20 * mm)
                else:
                    self.assertLess(top, A4[1] - 20 * mm)

    def download_and_import(self, backup):
        url = reverse("tournament_backup_download", args=[self.tournament.code, backup.pk])
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        return backups.import_backup_file(SimpleUploadedFile("backup.json", response.content))

    def test_backup_file_roundtrip_keeps_comment_and_current_champion_layout(self):
        self.tournament.public_qr_comment = "バックアップ\nコメント"
        self.tournament.default_champion_text_layout = "name_org_2line"
        self.tournament.save()
        backup = backups.create_tournament_backup(self.tournament, label="QR印刷")
        self.assertEqual(backup.schema_version, "0073_tournament_public_qr_show_url")
        imported = self.download_and_import(backup)
        Tournament.objects.filter(pk=self.tournament.pk).update(public_qr_comment="変更")
        backups.restore_tournament_backup(imported)
        self.tournament.refresh_from_db()
        self.assertEqual(self.tournament.public_qr_comment, "バックアップ\nコメント")
        self.assertEqual(self.tournament.default_champion_text_layout, "name_org_2line")

    def test_backup_file_roundtrip_preserves_show_url(self):
        for show_url in (False, True):
            with self.subTest(show_url=show_url):
                self.tournament.public_qr_show_url = show_url
                self.tournament.save(update_fields=["public_qr_show_url"])
                backup = backups.create_tournament_backup(self.tournament, label="URL設定")
                imported = self.download_and_import(backup)
                Tournament.objects.filter(pk=self.tournament.pk).update(public_qr_show_url=not show_url)
                backups.restore_tournament_backup(imported)
                self.tournament.refresh_from_db()
                self.assertIs(self.tournament.public_qr_show_url, show_url)

    def test_legacy_backup_defaults_comment_to_empty_without_mutating_payload(self):
        backup = backups.create_tournament_backup(self.tournament, label="旧形式")
        fields = next(item["fields"] for item in backup.payload if item["model"] == "core.tournament")
        del fields["public_qr_comment"]
        del fields["public_qr_show_url"]
        fields["default_champion_text_layout"] = "name_org_2line"
        for version, expected in (("0070_tournamentcolor_category_color", "short_org_2line"),
                                  ("0071_champion_text_formats", "name_org_2line"),
                                  ("0072_tournament_public_qr_comment", "name_org_2line")):
            with self.subTest(version=version):
                if version == "0072_tournament_public_qr_comment":
                    fields["public_qr_comment"] = "旧形式のコメント"
                backup.schema_version = version
                backup.save()
                original = copy.deepcopy(backup.payload)
                imported = self.download_and_import(backup)
                Tournament.objects.filter(pk=self.tournament.pk).update(
                    public_qr_comment="復元前", public_qr_show_url=False,
                )
                backups.restore_tournament_backup(imported)
                self.tournament.refresh_from_db()
                self.assertEqual(
                    self.tournament.public_qr_comment, fields.get("public_qr_comment", ""),
                )
                self.assertIs(self.tournament.public_qr_show_url, True)
                self.assertEqual(self.tournament.default_champion_text_layout, expected)
                self.assertEqual(backup.payload, original)

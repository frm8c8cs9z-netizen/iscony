"""大会の基本情報の編集・権限・導線。"""
from datetime import date
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.contrib.messages import get_messages
from django.template.loader import render_to_string
from django.test import RequestFactory, TestCase, override_settings
from django.urls import reverse

from .forms import TournamentBasicInfoForm, TournamentCreateForm
from .models import DayChangeSession, HqWorker, Tournament


@override_settings(ISCONY_LOGIN_REQUIRED=True, ISCONY_TOURNAMENT_ACCESS_CHECK=True)
class TournamentBasicInfoTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.owner = get_user_model().objects.create_user("basic-owner")
        cls.other = get_user_model().objects.create_user("basic-other")
        cls.admin = get_user_model().objects.create_superuser("basic-admin")
        cls.tournament = Tournament.objects.create(name="元の大会", code="BASIC", owner=cls.owner, start_date=date(2026, 12, 18))
        cls.sibling = Tournament.objects.create(name="所有者の別大会", code="SIBLING", owner=cls.owner)
        cls.foreign = Tournament.objects.create(name="他人の大会", code="OTHER", owner=cls.other)

    def setUp(self):
        self.client.force_login(self.owner)
        self.url = reverse("tournament_basic_info", args=[self.tournament.code])
        self.settings_url = reverse("tournament_settings", args=[self.tournament.code])

    def post(self, **overrides):
        return self.client.post(self.url, {"name": "変更後の大会", "start_date": "2026-12-20", **overrides})

    def test_owner_changes_only_basic_fields_and_clears_cache(self):
        before = Tournament.objects.values().get(pk=self.tournament.pk)
        with patch("core.views.dashboard.cache.clear") as clear:
            response = self.post(name="  変更後の大会  ", code="HACK", public_token="HACK", is_public="on")
        clear.assert_called_once_with()
        after = Tournament.objects.values().get(pk=self.tournament.pk)
        self.assertEqual(after.pop("name"), "変更後の大会")
        self.assertEqual(after.pop("start_date"), date(2026, 12, 20))
        before.pop("name")
        before.pop("start_date")
        self.assertEqual(before, after)
        self.assertRedirects(response, self.settings_url)
        self.assertEqual([str(m) for m in get_messages(response.wsgi_request)], ["大会名と開催日を変更しました。"])

    def test_superuser_uses_tournament_owner(self):
        self.client.force_login(self.admin)
        Tournament.objects.create(name="管理者の大会", code="ADMIN", owner=self.admin)
        response = self.post(name=self.sibling.name)
        self.assertFormError(response.context["form"], "name", "この大会名は既に使われています。")
        self.assertEqual(self.post(name="管理者の大会").status_code, 302)

    def test_invalid_input_preserved(self):
        for values, field, error in (
            ({"name": "  "}, "name", "大会名を入力してください。"),
            ({"name": self.sibling.name}, "name", "この大会名は既に使われています。"),
            ({"name": "a" * 101}, "name", "大会名は100文字以内で入力してください。"),
            ({"start_date": "bad-date"}, "start_date", "開催日を正しい日付で入力してください。"),
        ):
            with self.subTest(values=values):
                response = self.post(return_to="list", **values)
                self.assertTemplateUsed(response, "core/tournament_basic_info.html")
                self.assertFormError(response.context["form"], field, error)
                self.assertContains(response, 'name="return_to" value="list"')
                self.assertEqual(response.context["form"][field].value(), values[field])
                self.tournament.refresh_from_db()
                self.assertEqual(self.tournament.name, "元の大会")
                self.assertEqual(self.tournament.start_date, date(2026, 12, 18))

    def test_current_and_other_owner_names_allowed_and_date_clear(self):
        for name in (self.tournament.name, self.foreign.name, "a" * 100):
            self.assertEqual(self.post(name=name, start_date="").status_code, 302)
            self.tournament.refresh_from_db()
            self.assertEqual(self.tournament.name, name)
            self.assertIsNone(self.tournament.start_date)

    def test_ownerless_checks_all_owners(self):
        self.tournament.owner = None
        self.tournament.save(update_fields=["owner"])
        self.client.force_login(self.admin)
        self.assertContains(self.post(name=self.foreign.name), "この大会名は既に使われています。")
        self.assertEqual(self.post(name=self.tournament.name).status_code, 302)

    def test_other_owner_and_anonymous_denied(self):
        self.client.force_login(self.other)
        for method in (self.client.get, self.client.post):
            self.assertEqual(method(self.url).status_code, 404)
        self.client.logout()
        self.assertEqual(self.client.get(self.url).status_code, 302)

    def test_worker_denied_and_link_hidden(self):
        worker = HqWorker.objects.create(tournament=self.tournament, name="本部", menus=["view", "result_input", "score_sheet", "schedule_ops", "day_change"])
        self.client.logout()
        self.client.post(reverse("hq_worker_entry", args=[worker.entry_token]), {"passcode": worker.passcode})
        for method in (self.client.get, self.client.post):
            self.assertEqual(method(self.url).status_code, 403)
        # 一覧へのHTTPアクセス自体も既存どおり拒否されるため直接描画する。
        request = RequestFactory().get("/")
        request.user = self.owner
        request.hq_worker = worker
        html = render_to_string("core/tournament_list.html", {"tournaments": [self.tournament]}, request=request)
        self.assertNotIn("名前・開催日を変更", html)

    def test_day_change_allows_display_and_blocks_save_like_settings(self):
        DayChangeSession.objects.create(tournament=self.tournament)
        for user in (self.owner, self.admin):
            self.client.force_login(user)
            self.assertEqual(self.client.get(self.url).status_code, 200)
            self.assertEqual(self.post().status_code, 423)
            self.assertEqual(self.client.post(self.settings_url).status_code, 423)
        self.tournament.refresh_from_db()
        self.assertEqual(self.tournament.name, "元の大会")

    def test_return_targets(self):
        for value in ("settings", "list", "https://example.com/", "", None):
            with self.subTest(value=value):
                data = {} if value is None else {"return_to": value}
                expected = reverse("tournament_list") if value == "list" else self.settings_url
                normalized = "list" if value == "list" else "settings"
                response = self.client.get(self.url, data)
                self.assertEqual(response.context["return_url"], expected)
                self.assertEqual(response.context["return_to"], normalized)
                self.assertEqual(response.context["form"]["name"].value(), self.tournament.name)
                response = self.post(name="", **data)
                self.assertEqual(response.context["return_url"], expected)
                self.assertEqual(response.context["return_to"], normalized)
                self.assertRedirects(self.post(name=self.tournament.name, **data), expected)

    def test_settings_and_list_links(self):
        response = self.client.get(self.settings_url)
        self.assertContains(response, "大会の基本情報")
        self.assertContains(response, f'action="{self.url}"')
        self.assertContains(response, 'name="return_to" value="settings"')
        self.assertEqual(response.context["basic_info_form"]["name"].value(), self.tournament.name)
        self.assertContains(response, 'id="id_basic_name"')
        for user in (self.owner, self.admin):
            self.client.force_login(user)
            self.assertContains(self.client.get(reverse("tournament_list")), f'{self.url}?return_to=list')
        self.client.logout()
        with override_settings(ISCONY_LOGIN_REQUIRED=False, ISCONY_TOURNAMENT_ACCESS_CHECK=False):
            self.assertNotContains(self.client.get(reverse("tournament_list")), "名前・開催日を変更")

    def test_date_widget_matches_creation(self):
        basic = TournamentBasicInfoForm(tournament=self.tournament).fields["start_date"]
        create = TournamentCreateForm().fields["start_date"]
        self.assertEqual(basic.widget.attrs, create.widget.attrs)
        self.assertEqual(basic.widget.format, create.widget.format)
        self.assertEqual(basic.error_messages, create.error_messages)

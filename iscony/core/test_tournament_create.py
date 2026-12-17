"""大会の新規作成と所有者単位の大会名検証。"""
from datetime import date
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.contrib.messages import get_messages
from django.core.exceptions import ValidationError
from django.template.loader import render_to_string
from django.test import RequestFactory, TestCase, override_settings
from django.urls import resolve, reverse

from .forms import TournamentCloneForm, TournamentCreateForm
from .models import HqWorker, ScheduleBlock, Tournament
from .services.operations import clone_tournament_without_results


@override_settings(ISCONY_LOGIN_REQUIRED=True, ISCONY_TOURNAMENT_ACCESS_CHECK=True)
class TournamentCreateTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.owner = get_user_model().objects.create_user("creator")
        cls.other = get_user_model().objects.create_user("other-creator")
        cls.foreign = Tournament.objects.create(name="他人の大会", code="FOREIGN", owner=cls.other)

    def setUp(self):
        self.client.force_login(self.owner)
        self.url = reverse("tournament_create")

    def test_create_without_existing_tournament_and_lazy_defaults(self):
        response = self.client.post(self.url, {"name": "  初めての大会  ", "code": "  first  ", "start_date": ""})
        tournament = Tournament.objects.get(code="FIRST")
        self.assertEqual(tournament.name, "初めての大会")
        self.assertEqual(tournament.owner, self.owner)
        self.assertFalse(tournament.is_public)
        self.assertIsNone(tournament.start_date)
        self.assertEqual(tournament.default_match_games, Tournament._meta.get_field("default_match_games").default)
        self.assertEqual([str(m) for m in get_messages(response.wsgi_request)], ["大会を作りました"])
        self.assertRedirects(response, reverse("maintenance_menu", args=[tournament.code]))
        self.assertEqual(self.client.get(reverse("tournament_settings", args=[tournament.code])).status_code, 200)
        # 既存のpost_saveシグナルが作成時にパレットを用意する。
        self.assertTrue(tournament.colors.exists())
        # パレットがない大会でも初回表示で補完される。
        tournament.colors.all().delete()
        self.assertEqual(self.client.get(reverse("category_management", args=[tournament.code])).status_code, 200)
        self.assertTrue(tournament.colors.exists())
        count = tournament.colors.count()
        self.client.get(reverse("category_management", args=[tournament.code]))
        self.assertEqual(tournament.colors.count(), count)
        self.assertFalse(ScheduleBlock.objects.filter(tournament=tournament).exists())
        block = ScheduleBlock.get_default(tournament)
        self.assertEqual(ScheduleBlock.get_default(tournament), block)

    def test_date_and_other_owners_name_are_allowed(self):
        response = self.client.post(self.url, {"name": self.foreign.name, "code": "DATED", "start_date": "2026-12-20"})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(Tournament.objects.get(code="DATED").start_date, date(2026, 12, 20))

    def test_invalid_input(self):
        Tournament.objects.create(name="自分の大会", code="OWN", owner=self.owner)
        cases = [
            ({"name": "  "}, "name", "大会名を入力してください。"),
            ({"code": "  "}, "code", "大会コードを入力してください。"),
            ({"code": "a" * 21}, "code", "大会コードは20文字以内で入力してください。"),
            ({"code": "ß" * 11}, "code", "大会コードは20文字以内で入力してください。"),
            ({"code": " foreign "}, "code", "この大会コードは既に使われています。"),
            *[({"code": code}, "code", "大会コードには英数字と _ - だけが使えます。")
              for code in ("A/B", "..", "A B", "日本", "A.B")],
            ({"name": " 自分の大会 "}, "name", "この大会名は既に使われています。"),
            ({"start_date": "invalid"}, "start_date", "開催日を正しい日付で入力してください。"),
        ]
        count = Tournament.objects.count()
        for overrides, field, message in cases:
            with self.subTest(overrides=overrides):
                response = self.client.post(self.url, {"name": "新大会", "code": "VALID", **overrides})
                self.assertEqual(response.status_code, 200)
                self.assertFormError(response.context["form"], field, message)
                self.assertEqual(Tournament.objects.count(), count)

    def test_twenty_characters_after_uppercase_are_allowed(self):
        response = self.client.post(self.url, {"name": "20文字", "code": "ß" * 10})
        self.assertEqual(response.status_code, 302)
        self.assertTrue(Tournament.objects.filter(code="SS" * 10).exists())

    def test_code_inserted_after_validation_is_a_form_error(self):
        validate = TournamentCreateForm.is_valid

        def validate_then_compete(form):
            valid = validate(form)
            if valid:
                Tournament.objects.create(name="同時作成", code="RACE", owner=self.other)
            return valid

        with patch.object(TournamentCreateForm, "is_valid", validate_then_compete):
            response = self.client.post(self.url, {"name": "自分の新大会", "code": "race"})
        self.assertEqual(response.status_code, 200)
        self.assertFormError(response.context["form"], "code", "この大会コードは既に使われています。")
        self.assertEqual(Tournament.objects.get(code="RACE").owner, self.other)
        self.assertFalse(Tournament.objects.filter(owner=self.owner).exists())

    def test_login_is_required_even_when_global_check_is_disabled(self):
        self.client.logout()
        for required in (True, False):
            with self.subTest(required=required), override_settings(ISCONY_LOGIN_REQUIRED=required):
                for method in (self.client.get, self.client.post):
                    self.assertRedirects(method(self.url), reverse("login") + "?next=" + self.url,
                                         fetch_redirect_response=False)

    def test_worker_cannot_get_or_post(self):
        self.client.logout()
        worker = HqWorker.objects.create(tournament=self.foreign, name="作業者")
        self.client.post(reverse("hq_worker_entry", args=[worker.entry_token]), {"passcode": worker.passcode})
        for method in (self.client.get, self.client.post):
            self.assertEqual(method(self.url, {"name": "不可", "code": "NO"}).status_code, 404)
        self.assertEqual(self.client.get(reverse("tournament_list")).status_code, 404)
        self.assertFalse(Tournament.objects.filter(code="NO").exists())
        request = RequestFactory().get("/")
        request.user = self.owner
        request.hq_worker = worker
        self.assertNotIn("新しい大会を作る", render_to_string("core/tournament_list.html", request=request))

    def test_list_button_and_superuser_creation(self):
        self.assertContains(self.client.get(reverse("tournament_list")), f'href="{self.url}"')
        root = get_user_model().objects.create_superuser("create-root", password="secret")
        self.client.force_login(root)
        self.assertContains(self.client.get(reverse("tournament_list")), "新しい大会を作る")
        self.assertEqual(self.client.post(self.url, {"name": "管理者の大会", "code": "ROOT"}).status_code, 302)
        self.assertEqual(Tournament.objects.get(code="ROOT").owner, root)
        self.client.logout()
        with override_settings(ISCONY_LOGIN_REQUIRED=False):
            self.assertNotContains(self.client.get(reverse("tournament_list")), "新しい大会を作る")

    def test_creation_url_does_not_shadow_tournament_codes(self):
        self.assertEqual(self.url, "/tournaments/new/")
        self.assertEqual(resolve(self.url).url_name, "tournament_create")
        for code in ("new", "NEW"):
            tournament = Tournament.objects.create(name=code, code=code, owner=self.owner)
            Tournament.objects.filter(pk=tournament.pk).update(code=code)
            tournament.code = code
            url = reverse("tournament_detail", args=[code])
            self.assertEqual(resolve(url).url_name, "tournament_detail")
            self.assertEqual(self.client.get(url).context["tournament"], tournament)

    def test_clone_name_validation_is_scoped_to_destination_owner(self):
        source = Tournament.objects.create(name="元大会", code="SOURCE", owner=self.owner)
        form = TournamentCloneForm({"name": self.foreign.name, "code": "COPY"}, owner=self.owner)
        self.assertTrue(form.is_valid(), form.errors)
        clone = clone_tournament_without_results(source, name=self.foreign.name, code="COPY", owner=self.owner)
        self.assertEqual(clone.owner, self.owner)
        form = TournamentCloneForm({"name": clone.name, "code": "COPY2"}, owner=self.owner)
        self.assertFalse(form.is_valid())
        self.assertIn("name", form.errors)
        with self.assertRaises(ValidationError):
            clone_tournament_without_results(source, name=clone.name, code="COPY2", owner=self.owner)
        self.assertFalse(TournamentCloneForm({"name": self.foreign.name, "code": "COPY3"}).is_valid())
        with self.assertRaises(ValidationError):
            clone_tournament_without_results(source, name=self.foreign.name, code="COPY3")

    def test_clone_view_allows_other_name_and_rejects_own_name(self):
        source = Tournament.objects.create(name="元大会", code="SOURCE", owner=self.owner)
        url = reverse("clone_tournament", args=[source.code])
        response = self.client.post(url, {"name": self.foreign.name, "code": "VIEWCOPY"})
        self.assertRedirects(response, reverse("maintenance_menu", args=["VIEWCOPY"]))
        response = self.client.post(url, {"name": self.foreign.name, "code": "COPYAGAIN"})
        self.assertFormError(response.context["form"], "name", "この大会名は既に使われています。")
        self.assertFalse(Tournament.objects.filter(code="COPYAGAIN").exists())

    def test_clone_initial_name_uses_actor_and_code_uses_everyone(self):
        source = Tournament.objects.create(name="元大会", code="SOURCE", owner=self.other)
        Tournament.objects.create(name="元大会_1", code="SOURCE_1", owner=self.other)
        root = get_user_model().objects.create_superuser("clone-root", password="secret")
        Tournament.objects.create(name="元大会_1", code="ROOTCOPY", owner=root)
        Tournament.objects.create(name="元大会_2", code="FOREIGNCOPY", owner=self.other)
        self.client.force_login(root)
        response = self.client.get(reverse("clone_tournament", args=[source.code]))
        self.assertEqual(response.context["form"].initial["name"], "元大会_2")
        self.assertEqual(response.context["form"].initial["code"], "SOURCE_2")

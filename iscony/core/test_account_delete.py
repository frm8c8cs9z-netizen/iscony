"""所有者アカウント削除の権限・退避・原子性。"""
from datetime import timedelta
from io import BytesIO
from unittest.mock import patch
from zipfile import ZipFile

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from .hq_worker_access import WORKER_SESSION_KEY, VERSION_SESSION_KEY
from .models import (Category, DayChangeSession, HqWorker, Tournament,
                     TournamentBackup, UserAccountState)
from .services.backups import create_tournament_backup, import_backup_file, revive_tournament_from_backup
from .views.account_delete import DOWNLOAD_SESSION_KEY

User = get_user_model()


@override_settings(ISCONY_LOGIN_REQUIRED=True, ISCONY_TOURNAMENT_ACCESS_CHECK=True)
class AccountDeleteTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_superuser("delete-root", password="secret")
        cls.owner = User.objects.create_user("delete-owner")
        cls.other = User.objects.create_user("delete-other")
        cls.tournament = Tournament.objects.create(name="削除する大会", code="DELETE", owner=cls.owner)
        cls.category = Category.objects.create(tournament=cls.tournament, name="一般")
        cls.worker = HqWorker.objects.create(tournament=cls.tournament, name="受付")
        cls.backup = create_tournament_backup(cls.tournament, label="保存済み")
        old = Tournament.objects.create(name="削除済み大会", code="OLD", owner=cls.owner)
        cls.orphan = create_tournament_backup(old, label="古い大会")
        old.delete()
        cls.foreign = Tournament.objects.create(name="他人の大会", code="FOREIGN", owner=cls.other)
        cls.foreign_backup = create_tournament_backup(cls.foreign, label="他人の保存済み")
        UserAccountState.objects.create(user=cls.owner)

    def setUp(self):
        self.client.force_login(self.admin)
        self.url = reverse("account_delete", args=[self.owner.pk])
        self.zip_url = reverse("account_delete_backup_zip", args=[self.owner.pk])

    def download(self):
        response = self.client.get(self.zip_url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "application/zip")
        return response

    def delete(self, **data):
        return self.client.post(self.url, data or {"account_name": self.owner.username})

    def assert_owner_exists(self):
        self.assertTrue(User.objects.filter(pk=self.owner.pk).exists())
        self.assertTrue(Tournament.objects.filter(pk=self.tournament.pk).exists())

    def test_anonymous_redirects_to_login(self):
        self.client.logout()
        for url in (self.url, self.zip_url):
            self.assertRedirects(self.client.get(url), reverse("login") + "?next=" + url,
                                 fetch_redirect_response=False)

    def test_non_superusers_and_workers_are_404(self):
        for user in (self.owner, self.other):
            self.client.force_login(user)
            for url in (self.url, self.zip_url):
                for method in (self.client.get, self.client.post):
                    self.assertEqual(method(url).status_code, 404)
        self.other.is_staff = True
        self.other.save()
        self.client.force_login(self.other)
        self.assertEqual(self.client.get(self.url).status_code, 404)
        client = Client()
        session = client.session
        session[WORKER_SESSION_KEY] = self.worker.pk
        session[VERSION_SESSION_KEY] = self.worker.session_version
        session.save()
        for url in (self.url, self.zip_url):
            for method in (client.get, client.post):
                self.assertEqual(method(url).status_code, 404)

    def test_admin_link_only_for_non_superuser(self):
        self.assertContains(self.client.get(reverse("admin:auth_user_change", args=[self.owner.pk])), self.url)
        self.assertNotContains(self.client.get(reverse("admin:auth_user_change", args=[self.admin.pk])),
                               reverse("account_delete", args=[self.admin.pk]))

    def test_summary_includes_tournaments_workers_and_all_backups(self):
        response = self.client.get(self.url)
        for text in (self.owner.username, self.tournament.name, self.tournament.code):
            self.assertContains(response, text)
        self.assertEqual(response.context["backup_count"], 2)
        self.assertEqual(response.context["tournaments"][0].worker_count, 1)

    def test_dates_within_seven_days_including_boundaries_block(self):
        for offset in (-7, -1, 0, 1, 7):
            with self.subTest(offset=offset):
                Tournament.objects.filter(pk=self.tournament.pk).update(
                    start_date=timezone.localdate() + timedelta(days=offset))
                for response in (self.client.get(self.url), self.client.get(self.zip_url), self.delete()):
                    self.assertContains(response, "開催日の前後7日")
                    self.assertContains(response, self.tournament.name)
                    self.assertNotContains(response, 'type="submit">このアカウントと大会を削除')
                    self.assertNotContains(response, 'href="' + self.zip_url + '"')
                self.assert_owner_exists()

    def test_dates_eight_days_away_and_null_allow_download(self):
        for offset in (-8, 8, None):
            with self.subTest(offset=offset):
                Tournament.objects.filter(pk=self.tournament.pk).update(
                    start_date=None if offset is None else timezone.localdate() + timedelta(days=offset))
                self.download()

    def test_active_day_change_does_not_block_deletion(self):
        DayChangeSession.objects.create(tournament=self.tournament, started_by=self.owner)
        self.download()
        self.assertEqual(self.delete().status_code, 302)
        self.assertFalse(DayChangeSession.objects.filter(tournament_id=self.tournament.pk).exists())

    def test_superuser_and_self_block(self):
        for target in (self.admin, User.objects.create_superuser("second-root", password="secret")):
            url = reverse("account_delete", args=[target.pk])
            zip_url = reverse("account_delete_backup_zip", args=[target.pk])
            for response in (self.client.get(url), self.client.get(zip_url),
                             self.client.post(url, {"account_name": target.username})):
                self.assertContains(response, "superuser のアカウントは削除できません")
                self.assertNotContains(response, 'type="submit">このアカウントと大会を削除')
            self.assertTrue(User.objects.filter(pk=target.pk).exists())
        self.assertContains(self.client.get(reverse("account_delete", args=[self.admin.pk])), "管理者自身")

    def test_download_required(self):
        self.assertContains(self.delete(), "もう一度ダウンロードしてください")
        self.assert_owner_exists()

    def test_wrong_account_name(self):
        self.download()
        self.assertContains(self.delete(account_name="wrong"), "アカウント名が一致しません")
        self.assert_owner_exists()

    def test_added_tournament_requires_new_download(self):
        self.download()
        Tournament.objects.create(name="増えた大会", code="NEW", owner=self.owner)
        self.assertContains(self.delete(), "もう一度ダウンロードしてください")
        self.assert_owner_exists()
        self.download()
        self.assertEqual(self.delete().status_code, 302)

    def test_added_backup_requires_new_download(self):
        self.download()
        create_tournament_backup(self.tournament, label="増えた保存")
        self.assertContains(self.delete(), "もう一度ダウンロードしてください")
        self.assert_owner_exists()

    def test_removed_tournament_requires_new_download(self):
        extra = Tournament.objects.create(name="減る大会", code="EXTRA", owner=self.owner)
        self.download()
        extra.delete()
        self.assertContains(self.delete(), "もう一度ダウンロードしてください")
        self.assert_owner_exists()

    def test_removed_backup_requires_new_download(self):
        self.download()
        self.orphan.delete()
        self.assertContains(self.delete(), "もう一度ダウンロードしてください")
        self.assert_owner_exists()

    def test_other_target_download_does_not_authorize_deletion(self):
        self.client.get(reverse("account_delete_backup_zip", args=[self.other.pk]))
        self.assertContains(self.delete(), "もう一度ダウンロードしてください")
        self.assert_owner_exists()

    def test_conditions_rechecked_on_post(self):
        for change in ("date", "superuser"):
            with self.subTest(change=change):
                self.download()
                if change == "date":
                    Tournament.objects.filter(pk=self.tournament.pk).update(start_date=timezone.localdate())
                else:
                    User.objects.filter(pk=self.owner.pk).update(is_superuser=True)
                self.assertNotContains(self.delete(), 'type="submit">このアカウントと大会を削除')
                self.assert_owner_exists()
                Tournament.objects.filter(pk=self.tournament.pk).update(start_date=None)
                User.objects.filter(pk=self.owner.pk).update(is_superuser=False)

    def test_deletion_removes_only_target_and_never_creates_backup(self):
        self.download()
        with patch("core.services.backups.TournamentBackup.save", side_effect=AssertionError("自動保存禁止")):
            response = self.delete()
        self.assertRedirects(response, reverse("admin:auth_user_changelist"), fetch_redirect_response=False)
        self.assertEqual([str(m) for m in response.wsgi_request._messages],
                         [f"{self.owner.username} のアカウントと大会 1 件を削除しました"])
        for model, pk in ((User, self.owner.pk), (Tournament, self.tournament.pk),
                          (Category, self.category.pk), (HqWorker, self.worker.pk)):
            self.assertFalse(model.objects.filter(pk=pk).exists())
        self.assertFalse(UserAccountState.objects.filter(user_id=self.owner.pk).exists())
        self.assertFalse(TournamentBackup.objects.filter(owner_id=self.owner.pk).exists())
        self.assertTrue(Tournament.objects.filter(pk=self.foreign.pk).exists())
        self.assertEqual(list(TournamentBackup.objects.values_list("pk", flat=True)), [self.foreign_backup.pk])
        self.assertNotIn(DOWNLOAD_SESSION_KEY, self.client.session)

    def test_zip_all_files_import_and_restore_deleted_tournaments(self):
        count = TournamentBackup.objects.count()
        response = self.download()
        self.assertEqual(TournamentBackup.objects.count(), count)
        with ZipFile(BytesIO(response.content)) as archive:
            self.assertEqual(len(archive.namelist()), 2)
            self.assertEqual(len(set(archive.namelist())), 2)
            files = [(name, archive.read(name)) for name in archive.namelist()]
        self.delete()
        restored = []
        for name, content in files:
            backup = import_backup_file(SimpleUploadedFile(name, content), owner=self.other)
            restored.append(revive_tournament_from_backup(backup, owner=self.other)["tournament"])
        self.assertEqual({t.code for t in restored}, {"DELETE", "OLD"})
        self.assertTrue(Category.objects.filter(tournament__code="DELETE", name="一般").exists())

    def test_exception_halfway_rolls_back_everything(self):
        self.download()
        counts = {model: model.objects.count() for model in
                  (User, Tournament, TournamentBackup, Category, HqWorker, UserAccountState)}
        with patch.object(User, "delete", side_effect=RuntimeError("途中の失敗")):
            with self.assertLogs("core.views.account_delete", level="ERROR"):
                self.assertContains(self.delete(), "何も変更していません")
        for model, count in counts.items():
            self.assertEqual(model.objects.count(), count)
        self.assert_owner_exists()
        self.assertIn(DOWNLOAD_SESSION_KEY, self.client.session)

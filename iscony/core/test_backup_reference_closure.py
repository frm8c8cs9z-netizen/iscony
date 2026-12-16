"""大会バックアップの参照先をpayload内と明示した例外に限定する。"""
import json
from copy import deepcopy

from django.apps import apps
from django.contrib.auth import get_user_model
from django.core import serializers
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase, TestCase

from .models import (Category, Court, Group, LeagueEntry, Participant, Schedule,
                     ScheduleBlock, ScheduleMoveHistory, Tournament, TournamentBackup)
from .services import backups


class BackupReferenceClassificationTests(SimpleTestCase):
    def test_every_backup_foreign_key_is_classified_and_named(self):
        models = []
        for model in apps.get_app_config("core").get_models():
            try:
                backups._validate_payload_models([{"model": model._meta.label_lower}])
            except ValidationError:
                continue
            models.append(model)
        labels = {model._meta.label_lower for model in models}
        references = set()
        for model in models:
            self.assertIn(model._meta.label_lower, backups.MODEL_DISPLAY_NAMES)
            for field in model._meta.concrete_fields:
                if not (field.many_to_one or field.one_to_one):
                    continue
                key = (model._meta.label_lower, field.name)
                references.add(key)
                with self.subTest(reference=key):
                    self.assertTrue(backups.REFERENCE_FIELD_DISPLAY_NAMES[field.name])
                    internal = field.related_model._meta.label_lower in labels
                    external = key in backups.EXTERNAL_REFERENCE_POLICIES
                    self.assertEqual(int(internal) + int(external), 1)
        self.assertLessEqual(set(backups.EXTERNAL_REFERENCE_POLICIES), references)
        self.assertEqual(set(backups.EXTERNAL_REFERENCE_POLICIES), {
            ("core.tournament", "owner"),
            ("core.tournament", "score_sheet_template"),
            ("core.schedulemovehistory", "created_by"),
        })


class BackupReferenceClosureTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.owner = get_user_model().objects.create_user("backup-owner")
        cls.other_owner = get_user_model().objects.create_user("other-backup-owner")
        cls.tournament = Tournament.objects.create(code="CLOSURE", name="大会A", owner=cls.owner)
        cls.other = Tournament.objects.create(code="FOREIGN", name="大会B", owner=cls.other_owner)
        cls.category = Category.objects.create(tournament=cls.tournament, name="一般")
        other_category = Category.objects.create(tournament=cls.other, name="一般")
        cls.participant = Participant.objects.create(category=cls.category, player1_name="A選手")
        cls.foreign = Participant.objects.create(category=other_category, player1_name="B選手")
        group = Group.objects.create(category=cls.category, name="A")
        cls.entry = LeagueEntry.objects.create(category=cls.category, group=group,
                                              pair_code="1", participant=cls.participant)
        block = ScheduleBlock.objects.create(tournament=cls.tournament, name="午前")
        court = Court.objects.create(tournament=cls.tournament, name="1")
        cls.schedule = Schedule.objects.create(schedule_block=block, court=court, order=1,
                                              referee_participant=cls.participant)
        cls.history = ScheduleMoveHistory.objects.create(
            tournament=cls.tournament, schedule=cls.schedule,
            from_schedule_block=block, from_court=court, from_order=1,
            to_schedule_block=block, to_court=court, to_order=2, created_by=cls.owner,
        )
        cls.backup = backups.create_tournament_backup(cls.tournament, label="保存")

    def change_reference(self, model, field, value):
        item = next(item for item in self.backup.payload if item["model"] == model)
        item["fields"][field] = value
        self.backup.save(update_fields=["payload"])
        return item["pk"]

    def upload(self):
        data = {
            "format": "iscony-tournament-backup", "format_version": 1,
            "schema_version": self.backup.schema_version,
            "tournament_code": self.backup.tournament_code,
            "tournament_name": self.backup.tournament_name,
            "label": self.backup.label, "objects": self.backup.payload,
        }
        return SimpleUploadedFile("backup.json", json.dumps(data).encode())

    def state(self, tournament):
        return serializers.serialize("python", backups.collect_tournament_objects(tournament))

    def test_import_rejects_external_referee_and_participant_without_saving(self):
        original = deepcopy(self.backup.payload)
        for model, field, model_name, field_name in (
            ("core.schedule", "referee_participant", "進行表の枠", "審判"),
            ("core.leagueentry", "participant", "リーグ枠", "参加者"),
        ):
            with self.subTest(field=field):
                self.backup.payload = deepcopy(original)
                pk = self.change_reference(model, field, self.foreign.pk)
                count = TournamentBackup.objects.count()
                with self.assertRaisesMessage(
                    ValidationError,
                    "バックアップに、この大会の外のデータを指す参照が含まれているため"
                    f"読み込めません（{model_name} ID {pk} の{field_name}）",
                ):
                    backups.import_backup_file(self.upload(), owner=self.owner)
                self.assertEqual(TournamentBackup.objects.count(), count)

    def test_restore_rejects_external_references_without_changing_either_tournament(self):
        original = deepcopy(self.backup.payload)
        Category.objects.filter(pk=self.category.pk).update(name="現在の名前")
        before, other_before = self.state(self.tournament), self.state(self.other)
        for model, field in (("core.schedule", "referee_participant"),
                             ("core.leagueentry", "participant")):
            with self.subTest(field=field):
                self.backup.payload = deepcopy(original)
                self.change_reference(model, field, self.foreign.pk)
                count = TournamentBackup.objects.count()
                with self.assertRaisesMessage(ValidationError, "この大会の外のデータ"):
                    backups.restore_tournament_backup(self.backup)
                self.assertEqual(self.state(self.tournament), before)
                self.assertEqual(self.state(self.other), other_before)
                self.assertEqual(TournamentBackup.objects.count(), count)

    def test_revive_rejects_external_references_without_creating_tournament(self):
        pk = self.tournament.pk
        self.tournament.delete()
        self.backup.refresh_from_db()
        original = deepcopy(self.backup.payload)
        other_before = self.state(self.other)
        for model, field in (("core.schedule", "referee_participant"),
                             ("core.leagueentry", "participant")):
            with self.subTest(field=field):
                self.backup.payload = deepcopy(original)
                self.change_reference(model, field, self.foreign.pk)
                count = TournamentBackup.objects.count()
                with self.assertRaisesMessage(ValidationError, "この大会の外のデータ"):
                    backups.revive_tournament_from_backup(self.backup)
                self.assertFalse(Tournament.objects.filter(pk=pk).exists())
                self.assertEqual(self.state(self.other), other_before)
                self.assertEqual(TournamentBackup.objects.count(), count)
                self.backup.refresh_from_db()
                self.assertIsNone(self.backup.tournament_id)

    def test_restore_clears_missing_history_user_and_preserves_existing_user(self):
        missing = get_user_model().objects.order_by("-pk").first().pk + 1000
        for user_id, expected in ((missing, None), (self.other_owner.pk, self.other_owner.pk)):
            with self.subTest(user_id=user_id):
                self.change_reference("core.schedulemovehistory", "created_by", user_id)
                backups.restore_tournament_backup(self.backup)
                self.history.refresh_from_db()
                self.assertEqual(self.history.created_by_id, expected)

    def test_import_and_revive_clear_missing_history_user(self):
        missing = get_user_model().objects.order_by("-pk").first().pk + 1000
        self.change_reference("core.schedulemovehistory", "created_by", missing)
        self.tournament.delete()
        imported = backups.import_backup_file(self.upload(), owner=self.owner)
        backups.revive_tournament_from_backup(imported)
        self.history.refresh_from_db()
        self.assertIsNone(self.history.created_by_id)

    def test_revive_preserves_existing_history_user(self):
        self.tournament.delete()
        self.backup.refresh_from_db()
        backups.revive_tournament_from_backup(self.backup)
        self.history.refresh_from_db()
        self.assertEqual(self.history.created_by_id, self.owner.pk)

    def test_other_malformed_import_still_uses_generic_message(self):
        self.backup.payload.append(deepcopy(self.backup.payload[0]))
        with self.assertRaisesMessage(ValidationError, "バックアップのデータが壊れています。"):
            backups.import_backup_file(self.upload(), owner=self.owner)

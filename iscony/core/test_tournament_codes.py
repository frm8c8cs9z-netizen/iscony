"""新しく指定する大会コードは全入口で同じ文字種に制限する。"""
from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse

from .forms import TournamentCloneForm, TournamentCreateForm, TournamentReviveForm
from .models import Tournament
from .services.backups import create_tournament_backup, revive_tournament_from_backup
from .services.operations import clone_tournament_without_results


INVALID_CODES = ("A/B", "..", "A B", "日本", "A.B")
INVALID_MESSAGE = "大会コードには英数字と _ - だけが使えます。"


class TournamentCodeTests(TestCase):
    def test_forms_reject_invalid_codes(self):
        for form_class, field in (
            (TournamentCreateForm, "code"),
            (TournamentCloneForm, "code"),
            (TournamentReviveForm, "new_code"),
        ):
            for code in INVALID_CODES:
                with self.subTest(form=form_class.__name__, code=code):
                    form = form_class({"name": "新大会", field: code})
                    self.assertFalse(form.is_valid())
                    self.assertEqual(form.errors[field], [INVALID_MESSAGE])
        self.assertFalse(Tournament.objects.exists())

    def test_forms_normalize_valid_codes_and_check_uppercase_length(self):
        for form_class, field in (
            (TournamentCreateForm, "code"),
            (TournamentCloneForm, "code"),
            (TournamentReviveForm, "new_code"),
        ):
            for raw, normalized in (("  abc-1_2  ", "ABC-1_2"), ("a", "A"), ("a" * 20, "A" * 20)):
                with self.subTest(form=form_class.__name__, code=raw):
                    form = form_class({"name": "新大会", field: raw})
                    self.assertTrue(form.is_valid(), form.errors)
                    self.assertEqual(form.cleaned_data[field], normalized)
            for raw in ("", "a" * 21, "ß" * 11):
                with self.subTest(form=form_class.__name__, code=raw):
                    form = form_class({"name": "新大会", field: raw})
                    self.assertFalse(form.is_valid())
                    self.assertIn(field, form.errors)

    def test_clone_service_rejects_invalid_codes_without_writing(self):
        source = Tournament.objects.create(name="元大会", code="SOURCE")
        for code in (*INVALID_CODES, "A" * 21, "ß" * 11):
            with self.subTest(code=code):
                with self.assertRaisesMessage(ValidationError, INVALID_MESSAGE):
                    clone_tournament_without_results(source, name="複製先", code=code)
                self.assertEqual(Tournament.objects.count(), 1)
        clone = clone_tournament_without_results(source, name="複製先", code="  abc-1_2  ")
        self.assertEqual(clone.code, "ABC-1_2")
        self.assertIn("ABC-1_2", reverse("maintenance_menu", args=[clone.code]))

    def test_revive_service_rejects_invalid_codes_without_writing(self):
        source = Tournament.objects.create(name="元大会", code="SOURCE")
        backup = create_tournament_backup(source, label="検証用")
        source.delete()
        backup.refresh_from_db()
        for code in INVALID_CODES:
            with self.subTest(code=code):
                with self.assertRaisesMessage(ValidationError, INVALID_MESSAGE):
                    revive_tournament_from_backup(backup, new_code=code)
                self.assertFalse(Tournament.objects.exists())
                backup.refresh_from_db()
                self.assertIsNone(backup.tournament_id)
        result = revive_tournament_from_backup(backup, new_code="  abc-1_2  ")
        self.assertEqual(result["tournament"].code, "ABC-1_2")

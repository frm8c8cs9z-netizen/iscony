from importlib import import_module

from django.apps import apps
from django.db import connection
from django.test import TestCase

from .models import ScoreSheetTemplate


class ScoreSheetTemplateSeedTests(TestCase):
    def test_migrated_database_has_initial_templates(self):
        self.assertEqual(
            list(ScoreSheetTemplate.objects.filter(pk__in=[1, 2]).order_by("pk").values_list(
                "id", "name", "position_key", "use_base_pdf", "base_pdf_path",
            )),
            [
                (1, "罫線あり（黒）", "standard", True, "core/static/core/pdf/gradingvote.pdf"),
                (2, "プレ印刷", "ptrn2", False, ""),
            ],
        )

    def test_auto_id_does_not_collide_with_initial_templates(self):
        template = ScoreSheetTemplate.objects.create(name="x")
        self.assertGreater(template.pk, 2)

    def test_seed_preserves_existing_rows_and_adds_missing_template(self):
        customized = {
            "name": "変更済み",
            "position_key": "custom",
            "use_base_pdf": False,
            "base_pdf_path": "custom.pdf",
        }
        ScoreSheetTemplate.objects.filter(pk=1).update(**customized)
        ScoreSheetTemplate.objects.filter(pk=2).delete()
        migration = import_module("core.migrations.0082_seed_score_sheet_templates")
        migration.seed_score_sheet_templates(apps, connection.schema_editor())
        migration.seed_score_sheet_templates(apps, connection.schema_editor())
        self.assertEqual(
            ScoreSheetTemplate.objects.filter(pk=1).values(*customized).get(),
            customized,
        )
        self.assertEqual(ScoreSheetTemplate.objects.get(pk=2).name, "プレ印刷")
        self.assertEqual(ScoreSheetTemplate.objects.count(), 2)
        self.assertGreater(ScoreSheetTemplate.objects.create(name="x").pk, 2)

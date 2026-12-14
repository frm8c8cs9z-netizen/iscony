from django.core.management.color import no_style
from django.db import migrations


def seed_score_sheet_templates(apps, schema_editor):
    ScoreSheetTemplate = apps.get_model("core", "ScoreSheetTemplate")
    connection = schema_editor.connection
    templates = ScoreSheetTemplate.objects.using(connection.alias)
    templates.get_or_create(
        pk=1,
        defaults={
            "name": "罫線あり（黒）",
            "position_key": "standard",
            "use_base_pdf": True,
            "base_pdf_path": "core/static/core/pdf/gradingvote.pdf",
        },
    )
    templates.get_or_create(
        pk=2,
        defaults={
            "name": "プレ印刷",
            "position_key": "ptrn2",
            "use_base_pdf": False,
            "base_pdf_path": "",
        },
    )
    with connection.cursor() as cursor:
        for sql in connection.ops.sequence_reset_sql(no_style(), [ScoreSheetTemplate]):
            cursor.execute(sql)


class Migration(migrations.Migration):
    dependencies = [
        ("core", "0081_daychangenewmatch_tournament_match"),
    ]

    operations = [
        migrations.RunPython(seed_score_sheet_templates, migrations.RunPython.noop),
    ]

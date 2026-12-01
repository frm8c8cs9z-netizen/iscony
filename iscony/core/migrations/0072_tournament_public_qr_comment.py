from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("core", "0071_champion_text_formats")]

    operations = [
        migrations.AddField(
            model_name="tournament",
            name="public_qr_comment",
            field=models.TextField(
                blank=True, default="", max_length=500, verbose_name="QR印刷用コメント",
            ),
        ),
    ]

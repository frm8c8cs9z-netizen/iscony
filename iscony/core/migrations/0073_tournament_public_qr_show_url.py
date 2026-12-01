from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("core", "0072_tournament_public_qr_comment")]

    operations = [
        migrations.AddField(
            model_name="tournament",
            name="public_qr_show_url",
            field=models.BooleanField(default=True, verbose_name="QR印刷にURLを表示"),
        ),
    ]

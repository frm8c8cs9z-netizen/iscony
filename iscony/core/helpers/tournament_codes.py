"""作成・複製・復活で新しく指定する大会コードの共通検証。"""
from django.core.validators import RegexValidator


validate_tournament_code = RegexValidator(
    regex=r"\A[A-Z0-9_-]{1,20}\Z",
    message="大会コードには英数字と _ - だけが使えます。",
)

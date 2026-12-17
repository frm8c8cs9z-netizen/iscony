"""管理者ポータルのアカウント作成・パスワード再設定。"""
from django.contrib.auth import get_user_model
from django.contrib.auth.forms import SetPasswordForm, UserCreationForm

from .account import InitialPasswordChangeForm


class JapanesePasswordValidationMixin:
    # 初回変更と同じvalidate_password・日本語エラーを使う。
    password_validation_messages = InitialPasswordChangeForm.password_validation_messages
    validate_password_for_user = InitialPasswordChangeForm.validate_password_for_user
    error_messages = {"password_mismatch": "パスワードが一致しません。"}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.error_messages["required"] = "この項目を入力してください。"
        for name in ("password1", "new_password1"):
            if name in self.fields:
                self.fields[name].label = "新しいパスワード" if name.startswith("new_") else "パスワード"
                self.fields[name].help_text = "ユーザー名に似たもの、短いもの、よく使われるもの、数字だけのパスワードは使えません。"
        for name in ("password2", "new_password2"):
            if name in self.fields:
                self.fields[name].label = "パスワード(確認)"
                self.fields[name].help_text = "同じパスワードをもう一度入力してください。"


class AccountAddForm(JapanesePasswordValidationMixin, UserCreationForm):
    class Meta(UserCreationForm.Meta):
        model = get_user_model()
        labels = {"username": "ユーザー名"}
        help_texts = {"username": "150文字以下。文字、数字、@/./+/-/_ が使えます。"}
        error_messages = {"username": {
            "unique": "このユーザー名は既に使われています。",
            "invalid": "ユーザー名には文字、数字、@/./+/-/_ を使ってください。",
        }}


class AccountPasswordForm(JapanesePasswordValidationMixin, SetPasswordForm):
    pass

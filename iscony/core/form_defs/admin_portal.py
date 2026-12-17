"""管理者ポータルのアカウント操作・大会所有者の付け替え。"""
from django import forms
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


class TournamentOwnerForm(forms.Form):
    owner = forms.ModelChoiceField(
        label="新しい所有者", queryset=get_user_model().objects.none(),
        error_messages={"required": "新しい所有者を選んでください。", "invalid_choice": "選択できないアカウントです。"},
    )

    def __init__(self, tournament, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.tournament = tournament
        self.fields["owner"].queryset = get_user_model().objects.filter(
            is_active=True, is_superuser=False,
        ).exclude(pk=tournament.owner_id).order_by("username", "pk")

    def clean_owner(self):
        # ビューのatomic内で再取得し、選択肢を取得した後の状態変更も確認する。
        owner = get_user_model().objects.select_for_update().filter(pk=self.cleaned_data["owner"].pk).first()
        if owner is None or not owner.is_active or owner.is_superuser or owner.pk == self.tournament.owner_id:
            raise forms.ValidationError("選択できないアカウントです。")
        return owner

"""Forms for the initial password change screen."""

from django.contrib.auth.forms import PasswordChangeForm
from django.contrib.auth.password_validation import (
    CommonPasswordValidator,
    MinimumLengthValidator,
    NumericPasswordValidator,
    UserAttributeSimilarityValidator,
    get_default_password_validators,
    validate_password,
)
from django.core.exceptions import ValidationError
from django.utils.html import format_html, format_html_join
from django.views.decorators.debug import sensitive_variables


class InitialPasswordChangeForm(PasswordChangeForm):
    error_messages = {
        **PasswordChangeForm.error_messages,
        "password_incorrect": "今のパスワードが正しくありません。",
        "password_mismatch": "新しいパスワードが一致しません。",
    }
    password_validation_messages = {
        "password_too_short": "短すぎます。%(min_length)d文字以上にしてください。",
        "password_too_similar": "ユーザー名などと似すぎています。",
        "password_too_common": "よく使われるパスワードのため使えません。",
        "password_entirely_numeric": "数字だけのパスワードは使えません。",
    }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for name, label in (
            ("old_password", "今のパスワード"),
            ("new_password1", "新しいパスワード"),
            ("new_password2", "新しいパスワード(確認用)"),
        ):
            self.fields[name].label = label
            self.fields[name].error_messages["required"] = "この項目を入力してください。"
        help_texts = []
        for validator in get_default_password_validators():
            if isinstance(validator, MinimumLengthValidator):
                help_text = f"{validator.min_length}文字以上にしてください。"
            elif isinstance(validator, UserAttributeSimilarityValidator):
                help_text = "ユーザー名などと似たものは使えません。"
            elif isinstance(validator, CommonPasswordValidator):
                help_text = "よく使われるパスワードは使えません。"
            elif isinstance(validator, NumericPasswordValidator):
                help_text = "数字だけのパスワードは使えません。"
            else:
                help_text = validator.get_help_text()
            help_texts.append(help_text)
        self.fields["new_password1"].help_text = (
            format_html(
                "<ul>{}</ul>",
                format_html_join("", "<li>{}</li>", ((text,) for text in help_texts)),
            )
            if help_texts else ""
        )
        self.fields["new_password2"].help_text = "確認のため、同じパスワードをもう一度入力してください。"

    @sensitive_variables("password")
    def validate_password_for_user(self, user, password_field_name="password2"):
        password = self.cleaned_data.get(password_field_name)
        if password:
            try:
                validate_password(password, user)
            except ValidationError as error:
                errors = []
                for item in error.error_list:
                    if item.code in self.password_validation_messages:
                        item = ValidationError(
                            self.password_validation_messages[item.code],
                            code=item.code,
                            params=item.params,
                        )
                    errors.append(item)
                self.add_error(password_field_name, errors)

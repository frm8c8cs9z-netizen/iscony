from django.contrib.auth.views import LoginView, PasswordChangeView
from django.urls import reverse, reverse_lazy

from ..forms import InitialPasswordChangeForm
from ..models import UserAccountState


class InitialPasswordChangeView(PasswordChangeView):
    form_class = InitialPasswordChangeForm
    template_name = "registration/password_change_form.html"
    success_url = reverse_lazy("password_change_done")

    def form_valid(self, form):
        # PasswordChangeView saves the password and calls update_session_auth_hash.
        response = super().form_valid(form)
        UserAccountState.objects.filter(user=self.request.user).update(must_change_password=False)
        return response


class AccountLoginView(LoginView):
    def get_default_redirect_url(self):
        if self.request.user.is_superuser:
            return reverse("admin_portal")
        return super().get_default_redirect_url()

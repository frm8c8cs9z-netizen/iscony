from django.contrib.auth.views import PasswordChangeView
from django.urls import reverse_lazy

from ..models import UserAccountState


class InitialPasswordChangeView(PasswordChangeView):
    template_name = "registration/password_change_form.html"
    success_url = reverse_lazy("password_change_done")

    def form_valid(self, form):
        # PasswordChangeView saves the password and calls update_session_auth_hash.
        response = super().form_valid(form)
        UserAccountState.objects.filter(user=self.request.user).update(must_change_password=False)
        return response

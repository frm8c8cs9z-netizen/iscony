"""本部作業者の入口と、所有者による管理。"""
import base64
import secrets
from datetime import timedelta

from django import forms
from django.contrib.auth.decorators import login_not_required
from django.db import transaction
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods, require_POST
from reportlab.graphics import renderSVG
from reportlab.graphics.barcode.qr import QrCodeWidget
from reportlab.graphics.shapes import Drawing

from ..hq_worker_access import (MENU_LABELS, WORKER_SESSION_KEY, VERSION_SESSION_KEY,
                                clear_worker_session, worker_menus)
from ..models import HqWorker, Tournament, generate_hq_entry_token, generate_hq_passcode


class HqWorkerForm(forms.ModelForm):
    menus = forms.MultipleChoiceField(label="許可メニュー", required=False,
        choices=[(key, label) for key, label in MENU_LABELS.items() if key != "view"],
        widget=forms.CheckboxSelectMultiple)

    class Meta:
        model = HqWorker
        fields = ["name", "menus"]

    def clean_name(self):
        name = self.cleaned_data["name"]
        if HqWorker.objects.filter(tournament=self.instance.tournament, name=name).exclude(pk=self.instance.pk).exists():
            raise forms.ValidationError("この大会には同じ名前の本部作業者が登録されています。")
        return name


@login_not_required
@never_cache
@require_http_methods(["GET", "POST"])
def entry(request, token):
    error = ""
    with transaction.atomic():
        worker = get_object_or_404(HqWorker.objects.select_for_update(), entry_token=token, is_active=True)
        if worker.tournament.owner_id is not None and not worker.tournament.owner.is_active:
            raise Http404
        if request.method == "POST":
            now = timezone.now()
            if worker.locked_until and worker.locked_until > now:
                error = "しばらくしてからもう一度入力してください"
            elif secrets.compare_digest(request.POST.get("passcode", "").encode(), worker.passcode.encode()):
                worker.failed_attempts = 0
                worker.locked_until = None
                worker.save(update_fields=["failed_attempts", "locked_until", "updated_at"])
                request.session.cycle_key()
                request.session[WORKER_SESSION_KEY] = worker.pk
                request.session[VERSION_SESSION_KEY] = worker.session_version
                request.session.set_expiry(0)
                return redirect("tournament_detail", code=worker.tournament.code)
            else:
                if worker.locked_until:  # expired lock starts a new group of attempts
                    worker.failed_attempts = 0
                    worker.locked_until = None
                worker.failed_attempts += 1
                if worker.failed_attempts >= 10:
                    worker.locked_until = now + timedelta(minutes=15)
                    error = "しばらくしてからもう一度入力してください"
                else:
                    error = "パスコードを確認してください。"
                worker.save(update_fields=["failed_attempts", "locked_until", "updated_at"])
    return render(request, "core/hq_worker_entry.html", {"worker": worker, "error": error})


@login_not_required
@require_POST
def logout(request):
    clear_worker_session(request)
    request.session.cycle_key()
    return render(request, "core/hq_worker_logged_out.html")


def owned_tournament(request, code):
    tournament = get_object_or_404(Tournament, code=code)
    if not request.user.is_authenticated or not (request.user.is_superuser or tournament.owner_id == request.user.pk):
        raise Http404
    return tournament


def qr_data(url):
    widget = QrCodeWidget(url)
    x, y, right, top = widget.getBounds()
    drawing = Drawing(160, 160, transform=[160 / (right-x), 0, 0, 160 / (top-y), 0, 0])
    drawing.add(widget)
    return "data:image/svg+xml;base64," + base64.b64encode(renderSVG.drawToString(drawing).encode()).decode()


@never_cache
@require_http_methods(["GET", "POST"])
def worker_list(request, code):
    tournament = owned_tournament(request, code)
    form = HqWorkerForm(request.POST if request.method == "POST" else None, instance=HqWorker(tournament=tournament))
    if request.method == "POST" and form.is_valid():
        form.save()
        return redirect("hq_worker_list", code=code)
    rows = []
    for worker in HqWorker.objects.filter(tournament=tournament):
        url = request.build_absolute_uri(reverse("hq_worker_entry", args=[worker.entry_token]))
        rows.append({"worker": worker, "url": url, "qr": qr_data(url),
                     "labels": [label for key, label in MENU_LABELS.items() if key in worker_menus(worker)]})
    return render(request, "core/hq_worker_list.html", {"tournament": tournament, "rows": rows, "form": form})


@never_cache
@require_http_methods(["GET", "POST"])
def edit(request, code, worker_id):
    tournament = owned_tournament(request, code)
    worker = get_object_or_404(HqWorker, tournament=tournament, pk=worker_id)
    form = HqWorkerForm(request.POST if request.method == "POST" else None, instance=worker)
    if request.method == "POST" and form.is_valid():
        # Do not overwrite a concurrent stop or credential rotation with stale fields.
        changed = form.save(commit=False)
        changed.save(update_fields=["name", "menus", "updated_at"])
        return redirect("hq_worker_list", code=code)
    return render(request, "core/hq_worker_form.html", {"tournament": tournament, "form": form, "worker": worker})


@require_POST
def action(request, code, worker_id, action):
    tournament = owned_tournament(request, code)
    with transaction.atomic():
        worker = get_object_or_404(HqWorker.objects.select_for_update(), tournament=tournament, pk=worker_id)
        if action == "delete":
            worker.delete()
        elif action in {"toggle", "token", "passcode"}:
            if action == "toggle":
                worker.is_active = not worker.is_active
            elif action == "token":
                worker.entry_token = generate_hq_entry_token()
            else:
                previous = worker.passcode
                while worker.passcode == previous:
                    worker.passcode = generate_hq_passcode()
            # Stop/resume also invalidates credentials already in use.
            worker.session_version += 1
            worker.failed_attempts = 0
            worker.locked_until = None
            worker.save()
        else:
            raise Http404
    return redirect("hq_worker_list", code=code)

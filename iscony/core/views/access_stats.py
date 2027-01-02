from django.contrib.auth.decorators import login_required
from django.http import Http404
from django.shortcuts import get_object_or_404, render
from django.views.decorators.http import require_GET

from ..models import Tournament
from ..services.access_stats import build_access_stats


@login_required
@require_GET
def tournament_access_stats(request, code):
    tournament = get_object_or_404(Tournament, code=code)
    if (getattr(request, "hq_worker", None)
            or not (request.user.is_superuser or tournament.owner_id == request.user.pk)):
        raise Http404
    return render(request, "core/access_stats.html", {
        "tournament": tournament, **build_access_stats(tournament),
    })

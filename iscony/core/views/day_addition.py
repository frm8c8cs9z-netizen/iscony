"""当日のエントリー漏れ追加画面。"""
from django import forms
from django.contrib import messages
from django.core import signing
from django.core.exceptions import ValidationError
from django.db.models import Count, Q
from django.forms import formset_factory
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.html import format_html
from django.utils import timezone

from ..form_defs.setup import ParticipantForm
from ..constants import PARTICIPANT_ORGANIZATION_INPUT_CODES
from ..models import DayChangeDiscardedMatch, DayChangeRecord, Category, Group, LeagueEntry, Participant, RoundRobinMatch, Stage, Tournament
from ..services import day_addition as service
from ..services import tournament_day_addition as tournament_service
from . import tournament_day_addition as tournament_views
from ..services.draw_confirmation import stage_draw_confirmed
from .dashboard import _participant_category_select


class AdditionForm(ParticipantForm):
    group = forms.ModelChoiceField(queryset=Group.objects.none(), label="入れるリーグ",
                                   empty_label="リーグを選んでください")

    def __init__(self, *args, stage, **kwargs):
        super().__init__(*args, tournament=stage.category.tournament,
                         instance=Participant(category=stage.category), **kwargs)
        self.fields.pop("entry_code")
        self.fields.pop("display_order")
        self.fields["player2_name"].required = False
        self.fields["group"].queryset = stage.group_set.order_by("display_order", "pk")
        self.fields["group"].label_from_instance = lambda group: f"{group.name}(今{group.leagueentry_set.count()}組)"
        for player in (1, 2):
            self.fields[f"player{player}_name"].label = "氏名"
            self.fields[f"original_player{player}_short_name"].label = "短縮名"
            self.fields[f"player{player}_org1"].label = "所属"
            self.fields[f"player{player}_org2"].label = "所属の短縮名"
        # 空の先頭行も必須として検証する。
        self.empty_permitted = False

    @property
    def organization_display_fields(self):
        values = service.addition_organization_values(self)
        return [{"label": f"選手{player[-1]} {self.fields[f'{player}_{code}'].label}", "value": value}
                for player, codes in values.items() for code, value in codes.items() if value]

    @property
    def player_rows(self):
        return [[self[f"player{player}_name"], self[f"original_player{player}_short_name"],
                 *[self[f"player{player}_{code}"] for code in PARTICIPANT_ORGANIZATION_INPUT_CODES]]
                for player in (1, 2)]


AdditionFormSet = formset_factory(AdditionForm, extra=0, min_num=1, validate_min=True,
                                 max_num=100, validate_max=True, absolute_max=100)


def category_select(request, code):
    return _participant_category_select(request, code, page_title="当日の追加(エントリー漏れ)",
        lead_text="カテゴリを選んで、リーグやトーナメント表へ組を足します。ほかの番号は動きません。",
        category_link_url_name="day_addition_stage_select", action_label="Stageを選ぶ")


def context_for(code, category_id, stage_id=None):
    tournament = get_object_or_404(Tournament, code=code)
    category = get_object_or_404(Category, pk=category_id, tournament=tournament)
    context = {"tournament": tournament, "category": category}
    if stage_id is not None:
        context["stage"] = get_object_or_404(Stage, pk=stage_id, category=category)
    return context


def stage_select(request, code, category_id):
    context = context_for(code, category_id)
    context["choices"] = [(stage, (tournament_service if stage.stage_type == Stage.TYPE_TOURNAMENT else service).unavailable_reason(stage)) for stage in context["category"].stage_set.all()]
    return render(request, "core/day_addition_stages.html", context)


def rank_warnings(impact, action, *, completed=False):
    """確認文と操作後の警告で、同じ参照先・リンクを使う。"""
    if not impact["references"]:
        return []
    verb = {"move": "移す", "swap": "入れ替える"}.get(action, "取り消す")
    change = "なりました" if completed else "なります"
    prefix = f"この組を{verb}と、" if not completed else ""
    prefix += f"{impact['group_name']}の出場できる組は{impact['after']}組に{change}。"
    warnings = []
    seen = set()
    for reference in impact["references"]:
        stage, bracket, block = (reference.get(key) for key in ("stage", "bracket", "block"))
        if block:
            label = f"進行表の審判の指定（{block.name}）"
            url = reverse("schedule_block_detail", args=[block.tournament.code, block.pk])
            link_label = f"{block.name}の配置・審判の指定を見直す"
        elif bracket:
            label = stage.name
            url = reverse("tournament_pair_maintenance", args=[stage.category.tournament.code, bracket.pk])
            link_label = f"{stage.name}の割り当て・進出元を見直す"
        else:
            label = stage.name
            url = reverse("stage_pair_maintenance", args=[stage.category_id, stage.pk])
            link_label = f"{stage.name}の割り当て・進出元を見直す"
        rank_label = f"{impact['group_name']}－{reference['rank']}位"
        if (url, rank_label) in seen:
            continue
        seen.add((url, rank_label))
        text = f"{prefix}{label}が『{rank_label}』を使っていますが、この順位には出場できる組が入りません。{link_label}必要があります。"
        warnings.append({"text": text, "url": url, "link_label": link_label})
    return warnings


def edit(request, code, category_id, stage_id):
    context = context_for(code, category_id, stage_id)
    stage = context["stage"]
    if stage.stage_type == Stage.TYPE_TOURNAMENT:
        return tournament_views.edit(request, context)
    if request.method == "POST" and request.POST.get("action") in ("move", "swap"):
        return change_confirm(request, code, category_id, stage_id)
    tab = request.GET.get("tab", "add") if request.method == "GET" else "add"
    context["active_tab"] = tab if tab in ("add", "move") else "add"
    context["today"] = timezone.localdate()
    records = list(stage.day_changes.annotate(discarded_count=Count("discarded_matches"))
                   .order_by("-created_at", "-pk"))
    context.update(records=records, discarded_total=sum(r.discarded_count for r in records))
    reason = service.unavailable_reason(stage)
    context["reason"] = reason
    if request.method == "POST" and reason:
        context["error"] = reason
        return render(request, "core/day_addition_form.html", context, status=400)
    if request.method == "POST" and request.POST.get("action") == "cancel":
        try:
            impact = service.cancel(stage, int(request.POST.get("entry_id", "")))
        except (ValidationError, ValueError) as error:
            context["error"] = "; ".join(error.messages) if isinstance(error, ValidationError) else "組またはリーグの指定が不正です。"
        else:
            messages.success(request, "当日の追加を取り消しました。ほかの番号は変わりません。")
            for warning in rank_warnings(impact, "cancel", completed=True):
                messages.warning(request, format_html('{} <a href="{}">{}</a>',
                    warning["text"], warning["url"], warning["link_label"]))
            return redirect(reverse("day_addition_edit", args=[code, category_id, stage_id]) + "?tab=add")
    formset = AdditionFormSet(request.POST if request.method == "POST" and request.POST.get("action") not in ("cancel", "move") else None,
                              form_kwargs={"stage": stage}, prefix="rows")
    groups = list(stage.group_set.order_by("display_order", "pk").prefetch_related(
        "leagueentry_set__participant"))
    additions = []
    for group in groups:
        group.move_locked = service.group_has_real_results(group)
        group.day_entries = sorted(group.leagueentry_set.all(), key=lambda e: (e.display_order, e.pk))
        group.active_count = sum(not e.retired for e in group.day_entries)
        for entry in group.day_entries:
            if entry.added_on_day:
                impact = service.removal_rank_impact(group, entry=entry)
                entry.move_rank_warning = " ".join(item["text"] for item in rank_warnings(impact, "move"))
                entry.cancel_rank_warning = " ".join(item["text"] for item in rank_warnings(impact, "cancel"))
                additions.append(entry)
    context.update(groups=groups, additions=additions, formset=formset,
                   next_number=service.next_number(stage), draw_confirmed=stage_draw_confirmed(stage),
                   draw_required_reason=service.DRAW_REQUIRED_REASON)
    if formset.is_bound and formset.is_valid():
        try:
            rows = service.preview(stage, formset.forms)
            if request.POST.get("action") == "add":
                try:
                    expected = signing.loads(request.POST.get("confirmation", ""), salt="day-addition", max_age=3600)
                except signing.BadSignature:
                    raise ValidationError("確認の有効期限が切れました。もう一度確認してください。")
                entries, confirmed_now = service.add(stage, formset.forms, expected)
                request.session[f"day_addition_confirmed_{stage.pk}"] = confirmed_now
                request.session[f"day_addition_{stage.pk}"] = [entry.pk for entry in entries]
                return redirect("day_addition_done", code=code, category_id=category_id, stage_id=stage_id)
            if request.POST.get("action") != "back":
                context.update(rows=rows, confirmation=signing.dumps(service.summary(rows), salt="day-addition"))
                return render(request, "core/day_addition_confirm.html", context)
        except ValidationError as error:
            context["error"] = "; ".join(error.messages)
    return render(request, "core/day_addition_form.html", context, status=400 if context.get("error") or (formset.is_bound and not formset.is_valid()) else 200)


def done(request, code, category_id, stage_id):
    context = context_for(code, category_id, stage_id)
    if context["stage"].stage_type == Stage.TYPE_TOURNAMENT:
        return tournament_views.done(request, context)
    entries = LeagueEntry.objects.filter(group__stage=context["stage"], added_on_day=True,
        pk__in=request.session.get(f"day_addition_{stage_id}", [])).select_related("participant", "group")
    context.update(confirmed_now=request.session.get(f"day_addition_confirmed_{stage_id}", False),
                   entries=entries, matches=RoundRobinMatch.objects.filter(Q(pair1__in=entries) | Q(pair2__in=entries)).select_related("pair1", "pair2", "group"),
                   blocks=context["tournament"].scheduleblock_set.all())
    return render(request, "core/day_addition_done.html", context)


def change_confirm(request, code, category_id, stage_id):
    context = context_for(code, category_id, stage_id)
    stage = context["stage"]
    data = request.POST if request.method == "POST" else request.GET
    action = data.get("action", "move")
    plan = None
    first = second = None
    try:
        if action not in ("move", "swap"):
            raise ValidationError("操作の指定が不正です。")
        if action == "swap":
            ids = data.getlist("entry_id")
            if len(ids) != 2:
                raise ValidationError("違うリーグの2組を選んでください。")
            first, second = map(int, ids)
            plan = service.swap_preview(stage, first, second)
        else:
            first, second = int(data.get("entry_id", "")), int(data.get("group_id", ""))
            plan = service.move_preview(stage, first, second)
        if request.method == "POST" and data.get("execute") == "1":
            try:
                expected = signing.loads(data.get("confirmation", ""), salt="day-group-change", max_age=3600)
            except signing.BadSignature:
                raise ValidationError("内容が変わりました。もう一度確認してください。")
            # expected is compared again inside the service's locked transaction.
            if action == "swap":
                result = service.swap(stage, first, second, expected=expected)
                record, impacts = result["record"], result["warnings"]
            else:
                entry = service.move(stage, first, second, expected=expected)
                record, impacts = entry.day_change_record, entry.day_change_warnings
            messages.success(request, "入れ替えました。新しい試合は未配置です。" if action == "swap" else
                             "リーグへ移しました。番号は変わりません。移した先の試合の日程は未配置です。")
            for impact in impacts:
                for warning in rank_warnings(impact, action, completed=True):
                    messages.warning(request, format_html('{} <a href="{}">{}</a>',
                        warning["text"], warning["url"], warning["link_label"]))
            return redirect("day_addition_record", code=code, category_id=category_id,
                            stage_id=stage_id, record_id=record.pk)
    except (ValidationError, ValueError) as error:
        context["error"] = "; ".join(error.messages) if isinstance(error, ValidationError) else "組またはリーグの指定が不正です。"
        # Refresh the preview after stale POSTs; invalid targets show only the error and back link.
        stage.refresh_from_db()
        try:
            if first is not None and second is not None:
                plan = service.swap_preview(stage, first, second) if action == "swap" else service.move_preview(stage, first, second)
        except ValidationError:
            plan = None
    if plan is not None:
        context.update(plan=plan, confirmation=signing.dumps(plan["expected"], salt="day-group-change"),
                       warnings=[w for impact in plan["warnings"] for w in rank_warnings(impact, action)])
        context["changes"] = service.resolve_changes(stage, first, entry_id_b=second) if action == "swap" else service.resolve_changes(stage, first, destination_id=second)
    context.update(action=action, first=data.getlist("entry_id"), group_id=data.get("group_id", ""))
    return render(request, "core/day_group_change_confirm.html", context,
                  status=400 if context.get("error") else 200)


def record(request, code, category_id, stage_id, record_id):
    context = context_for(code, category_id, stage_id)
    context["record"] = get_object_or_404(DayChangeRecord.objects.prefetch_related(
        "discarded_matches", "new_matches"), pk=record_id, stage=context["stage"])
    return render(request, "core/day_change_record.html", context)


def discarded_all(request, code, category_id, stage_id):
    context = context_for(code, category_id, stage_id)
    context.update(
        discarded=DayChangeDiscardedMatch.objects.filter(record__stage=context["stage"])
            .select_related("record").order_by("record__created_at", "record__pk", "display_order", "pk"),
        printed_at=timezone.now(),
    )
    return render(request, "core/day_addition_discarded_all.html", context)

"""
core.views.pdf

採点票PDFの生成をまとめる。
リーグ戦・トーナメントのどちらからも呼ばれるため、
画面表示ロジックとは分け、PDFテンプレート合成と文字配置に集中させる。
"""

import io
import os
from urllib.parse import urlencode

from django.conf import settings
from django.http import FileResponse, Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse

from pypdf import PdfReader, PdfWriter
from reportlab.graphics import renderPDF
from reportlab.graphics.barcode import qr
from reportlab.graphics.shapes import Drawing
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas
from reportlab.platypus import Paragraph

from ..constants import SCORE_SHEET_POSITION_PATTERNS
from ..match_keys import format_match_key_display, normalize_match_key
from ..models import (
    Court,
    Group,
    RoundRobinMatch,
    Schedule,
    ScheduleBlock,
    Stage,
    Tournament,
    TournamentBracket,
    TournamentMatch,
    TournamentEntry,
)
from ..helpers.brackets import get_round_label
from ..selectors.score_sheet_preprint import ScoreSheetPreprint


SCORE_SHEET_BASE_FONT = "NotoSansJP"


def public_tournament_qr_pdf(request, code):
    """一般公開URLのQRコードを印刷用PDFとして出力する。"""

    tournament = get_object_or_404(
        Tournament,
        code=code,
    )
    public_url = request.build_absolute_uri(
        reverse(
            "public_tournament_detail",
            kwargs={"public_token": tournament.public_token},
        )
    )

    buffer = io.BytesIO()
    pdf = canvas.Canvas(buffer, pagesize=A4)
    _draw_public_tournament_qr_page(pdf, tournament, public_url)

    pdf.showPage()
    pdf.save()
    buffer.seek(0)

    response = HttpResponse(
        buffer.getvalue(),
        content_type="application/pdf",
    )
    response["Content-Disposition"] = (
        f'inline; filename="public_url_qr_{tournament.code}.pdf"'
    )
    return response


def _register_japanese_pdf_font():
    if SCORE_SHEET_BASE_FONT not in pdfmetrics.getRegisteredFontNames():
        font_path = os.path.join(
            settings.BASE_DIR, "core", "static", "core", "fonts", "NotoSansJP-Regular.ttf",
        )
        pdfmetrics.registerFont(TTFont(SCORE_SHEET_BASE_FONT, font_path))


def _wrap_pdf_text(value, font, size, width):
    """実際の文字幅で折り返し、明示的な改行と空行を保持する。"""
    lines = []
    for paragraph in value.replace("\r\n", "\n").split("\n"):
        line = ""
        for char in paragraph:
            if line and pdfmetrics.stringWidth(line + char, font, size) > width:
                lines.append(line)
                line = ""
            line += char
        lines.append(line)
    return lines


def _draw_public_tournament_qr_page(pdf, tournament, public_url):
    _register_japanese_pdf_font()
    page_width, page_height = A4
    margin = 20 * mm
    width = page_width - 2 * margin
    qr_size = 110 * mm
    gap = 8 * mm
    title_lines = _wrap_pdf_text(tournament.name, SCORE_SHEET_BASE_FONT, 20, width)
    url_lines = _wrap_pdf_text(public_url, "Helvetica", 12, width) if tournament.public_qr_show_url else []
    url_gap = gap if url_lines else 0
    title_height = len(title_lines) * 26
    url_height = len(url_lines) * 16
    comment = tournament.public_qr_comment
    comment_lines = []
    comment_size = 14
    comment_leading = 18
    if comment:
        available = page_height - 2 * margin - title_height - qr_size - url_height - 2 * gap - url_gap
        for comment_size in range(14, 7, -1):
            comment_lines = _wrap_pdf_text(comment, SCORE_SHEET_BASE_FONT, comment_size, width)
            comment_leading = comment_size * 1.3
            if len(comment_lines) * comment_leading <= available:
                break
        # 極端に改行の多い文章でも、末尾やURLをページ外へ出さない。
        comment_leading = min(comment_leading, available / len(comment_lines))

    content_height = title_height + qr_size + gap + url_height + url_gap
    if comment_lines:
        content_height += len(comment_lines) * comment_leading + gap
    y = page_height - margin - max(0, (page_height - 2 * margin - content_height) / 2)

    def draw_lines(lines, font, size, leading):
        nonlocal y
        pdf.setFont(font, size)
        for line in lines:
            pdf.drawCentredString(page_width / 2, y - size, line)
            y -= leading

    draw_lines(title_lines, SCORE_SHEET_BASE_FONT, 20, 26)
    y -= gap
    _draw_qr(pdf, public_url, (page_width - qr_size) / 2, y - qr_size, qr_size)
    y -= qr_size
    if comment_lines:
        y -= gap
        draw_lines(comment_lines, SCORE_SHEET_BASE_FONT, comment_size, comment_leading)
    if url_lines:
        y -= url_gap
        draw_lines(url_lines, "Helvetica", 12, 16)


def _draw_qr(pdf, data, x, y, size):
    qr_widget = qr.QrCodeWidget(data)
    bounds = qr_widget.getBounds()
    qr_width = bounds[2] - bounds[0]
    qr_height = bounds[3] - bounds[1]
    drawing = Drawing(
        size,
        size,
        transform=[
            size / qr_width,
            0,
            0,
            size / qr_height,
            0,
            0,
        ],
    )
    drawing.add(qr_widget)
    renderPDF.draw(
        drawing,
        pdf,
        x,
        y,
    )


def _match_key_qr_url(request, tournament_code, match_key):
    # 互換性のために残すが、採点票ではURLではなく数字列だけをQRに載せる。
    return normalize_match_key(match_key)


def _score_sheet_match_key(request, tournament, match):
    if not tournament.score_sheet_print_match_key:
        return "", ""
    return (
        format_match_key_display(match.match_key),
        _match_key_qr_url(request, tournament.code, match.match_key),
    )


def _scope_counts(schedules, total_matches, include_undecided=False):
    scheduled_count = schedules.count()
    printable_count = sum(
        1
        for schedule in schedules
        if is_match_score_sheet_printable(schedule.match, include_undecided=include_undecided)
    )

    return {
        "total_count": total_matches,
        "scheduled_count": scheduled_count,
        "printable_count": printable_count,
        "skipped_count": scheduled_count - printable_count,
        "unscheduled_count": max(total_matches - scheduled_count, 0),
    }


def _schedule_scope_counts(schedules, include_undecided=False):
    scheduled_count = schedules.count()
    printable_count = sum(
        1
        for schedule in schedules
        if is_match_score_sheet_printable(schedule.match, include_undecided=include_undecided)
    )

    return {
        "scheduled_count": scheduled_count,
        "printable_count": printable_count,
        "skipped_count": scheduled_count - printable_count,
        "unscheduled_count": None,
    }


def _query_suffix(params):
    filtered = {
        key: value
        for key, value in params.items()
        if value not in (None, "")
    }

    if not filtered:
        return ""

    return urlencode(filtered)


def _court_scope_rows(tournament, court_id=None, include_undecided=False):
    rows = []
    blocks = ScheduleBlock.objects.filter(
        tournament=tournament,
        schedule__isnull=False,
    ).distinct().order_by(
        "display_order",
        "id",
    )
    courts = Court.objects.filter(
        tournament=tournament,
        schedule__isnull=False,
    ).distinct().order_by(
        "display_order",
        "name",
    )

    if court_id:
        courts = courts.filter(id=court_id)

    for block in blocks:
        for court in courts:
            schedules = Schedule.objects.filter(
                schedule_block=block,
                court=court,
            )

            if not schedules.exists():
                continue

            rows.append({
                "block": block,
                "court": court,
                "label": f"{block.name} / {court.name}コート",
                "url": f"?schedule_block={block.id}",
                **_schedule_scope_counts(schedules, include_undecided),
            })

    return rows


def _league_scope_rows(tournament, stage_id=None, court_id=None):
    rows = []
    groups = Group.objects.filter(
        category__tournament=tournament,
    ).select_related(
        "category",
        "stage",
    ).order_by(
        "category__display_order",
        "category__name",
        "stage__display_order",
        "display_order",
        "name",
    )
    if stage_id:
        groups = groups.filter(stage_id=stage_id)

    for group in groups:
        matches = RoundRobinMatch.objects.filter(
            group=group,
        )
        schedules = Schedule.objects.filter(
            court__tournament=tournament,
            round_robin_match__group=group,
        )
        if court_id:
            schedules = schedules.filter(
                court_id=court_id,
            )
        total_matches = matches.count()

        if not total_matches and not schedules.exists():
            continue
        if court_id and not schedules.exists():
            continue

        rows.append({
            "label": f"{group.category.name} {group.name}",
            "stage_name": group.stage.name if group.stage else "",
            "url": (
                f"?group={group.id}"
            ),
            **_scope_counts(schedules, total_matches),
        })

    return rows


def _round_label_for_bracket(bracket, round_number):
    first_round_count = TournamentMatch.objects.filter(
        bracket=bracket,
        round_number=1,
    ).count()

    if not first_round_count:
        return f"{round_number}回戦"

    return get_round_label(
        round_number,
        first_round_count * 2,
    )


def _tournament_scope_rows(tournament, stage_id=None, court_id=None, include_undecided=False):
    rows = []
    brackets = TournamentBracket.objects.filter(
        category__tournament=tournament,
    ).select_related(
        "category",
        "stage",
    ).order_by(
        "category__display_order",
        "category__name",
        "stage__display_order",
        "display_order",
        "name",
    )
    if stage_id:
        brackets = brackets.filter(stage_id=stage_id)

    for bracket in brackets:
        round_numbers = (
            TournamentMatch.objects.filter(
                bracket=bracket,
            )
            .order_by("round_number")
            .values_list("round_number", flat=True)
            .distinct()
        )

        for round_number in round_numbers:
            matches = TournamentMatch.objects.filter(
                bracket=bracket,
                round_number=round_number,
            ).exclude(match_code__startswith="S")
            schedules = Schedule.objects.filter(
                court__tournament=tournament,
                tournament_match__bracket=bracket,
                tournament_match__round_number=round_number,
            )
            if court_id:
                schedules = schedules.filter(
                    court_id=court_id,
                )
            total_matches = matches.count()

            if not total_matches and not schedules.exists():
                continue
            if court_id and not schedules.exists():
                continue

            round_label = _round_label_for_bracket(
                bracket,
                round_number,
            )
            rows.append({
                "label": (
                    f"{bracket.category.name} "
                    f"{bracket.name} {round_label}"
                ),
                "stage_name": bracket.stage.name if bracket.stage else "",
                "url": (
                    f"?bracket={bracket.id}&round={round_number}"
                ),
                **_scope_counts(schedules, total_matches, include_undecided),
            })

    return rows


def bulk_score_sheet_select(request, code):
    """採点票を一括出力する範囲を選ぶ画面。"""

    tournament = get_object_or_404(
        Tournament,
        code=code,
    )

    include_undecided = request.GET.get("include_undecided") == "1"
    league_stage_id = request.GET.get("league_stage")
    tournament_stage_id = request.GET.get("tournament_stage")
    court_id = request.GET.get("court")

    for stage_id in (league_stage_id, tournament_stage_id):
        if stage_id:
            get_object_or_404(Stage, pk=stage_id, category__tournament=tournament)

    all_league_schedules = Schedule.objects.filter(
        court__tournament=tournament,
        round_robin_match__isnull=False,
    )
    if league_stage_id:
        all_league_schedules = all_league_schedules.filter(
            round_robin_match__group__stage_id=league_stage_id,
        )
    if court_id:
        all_league_schedules = all_league_schedules.filter(
            court_id=court_id,
        )
    all_league_count = RoundRobinMatch.objects.filter(
        group__category__tournament=tournament,
    ).count()
    if league_stage_id:
        all_league_count = RoundRobinMatch.objects.filter(
            group__stage_id=league_stage_id,
            group__category__tournament=tournament,
        ).count()
    first_round_schedules = Schedule.objects.filter(
        court__tournament=tournament,
        tournament_match__round_number=1,
    )
    if tournament_stage_id:
        first_round_schedules = first_round_schedules.filter(
            tournament_match__bracket__stage_id=tournament_stage_id,
        )
    if court_id:
        first_round_schedules = first_round_schedules.filter(
            court_id=court_id,
        )
    first_round_count = TournamentMatch.objects.filter(
        bracket__category__tournament=tournament,
        round_number=1,
    ).count()
    if tournament_stage_id:
        first_round_count = TournamentMatch.objects.filter(
            bracket__stage_id=tournament_stage_id,
            bracket__category__tournament=tournament,
            round_number=1,
        ).count()

    league_stages = Stage.objects.filter(
        category__tournament=tournament,
        stage_type=Stage.TYPE_LEAGUE,
    ).order_by(
        "category__display_order",
        "category__name",
        "display_order",
        "name",
    )
    tournament_stages = Stage.objects.filter(
        category__tournament=tournament,
        stage_type=Stage.TYPE_TOURNAMENT,
    ).order_by(
        "category__display_order",
        "category__name",
        "display_order",
        "name",
    )
    courts = Court.objects.filter(
        tournament=tournament,
    ).order_by(
        "display_order",
        "name",
    )

    all_tournament_schedules = Schedule.objects.filter(
        court__tournament=tournament, tournament_match__isnull=False,
    ).select_related("tournament_match")
    all_tournament_matches = TournamentMatch.objects.filter(bracket__category__tournament=tournament)
    if tournament_stage_id:
        all_tournament_schedules = all_tournament_schedules.filter(
            tournament_match__bracket__stage_id=tournament_stage_id)
        all_tournament_matches = all_tournament_matches.filter(bracket__stage_id=tournament_stage_id)
    if court_id:
        all_tournament_schedules = all_tournament_schedules.filter(court_id=court_id)

    active_query = _query_suffix({
        "include_undecided": "1" if include_undecided else None,
        "league_stage": league_stage_id,
        "tournament_stage": tournament_stage_id,
        "court": court_id,
    })

    return render(
        request,
        "core/bulk_score_sheet_select.html",
        {
            "tournament": tournament,
            "include_undecided": include_undecided,
            "tournament_all": _scope_counts(all_tournament_schedules, all_tournament_matches.count(), True),
            "league_all": _scope_counts(
                all_league_schedules,
                all_league_count,
            ),
            "tournament_first_round_all": _scope_counts(
                first_round_schedules,
                first_round_count,
                include_undecided,
            ),
            "court_rows": _court_scope_rows(tournament, court_id=court_id, include_undecided=include_undecided),
            "league_rows": _league_scope_rows(
                tournament,
                stage_id=league_stage_id,
                court_id=court_id,
            ),
            "tournament_rows": _tournament_scope_rows(
                tournament,
                include_undecided=include_undecided,
                stage_id=tournament_stage_id,
                court_id=court_id,
            ),
            "league_stages": league_stages,
            "tournament_stages": tournament_stages,
            "courts": courts,
            "selected_league_stage": int(league_stage_id)
            if league_stage_id and league_stage_id.isdigit()
            else None,
            "selected_tournament_stage": int(tournament_stage_id)
            if tournament_stage_id and tournament_stage_id.isdigit()
            else None,
            "selected_court": int(court_id)
            if court_id and court_id.isdigit()
            else None,
            "selected_query": active_query,
        },
    )


def get_score_sheet_template_settings(tournament):
    """
    大会に紐づく採点票テンプレート設定を取得する。

    base_pdf_path は管理画面で相対パスとして保存されることがあるため、
    相対パスなら BASE_DIR 起点の絶対パスへ解決する。
    """

    def resolve_pdf_path(path):

        if not path:
            return path

        if os.path.isabs(path):
            return path

        return os.path.join(
            settings.BASE_DIR,
            path
        )

    template = tournament.score_sheet_template

    default_pdf_path = os.path.join(
        settings.BASE_DIR,
        "core",
        "static",
        "core",
        "pdf",
        "gradingvote.pdf"
    )

    if template:
        position_key = template.position_key or "standard"
        use_base_pdf = template.use_base_pdf
        base_pdf_path = resolve_pdf_path(
            template.base_pdf_path
        ) or default_pdf_path
    else:
        position_key = "standard"
        use_base_pdf = True
        base_pdf_path = default_pdf_path

    return (
        position_key,
        use_base_pdf,
        base_pdf_path,
    )


def get_score_sheet_entry_data(entry, *, tournament=None):
    """
    採点票に印字する選手情報を取り出す。

    リーグ枠 LeagueEntry とトーナメント枠 TournamentEntry の両方が
    display_* / code を持つ前提で、PDF側は同じ辞書として扱う。
    """

    if not entry or (isinstance(entry, TournamentEntry) and not is_score_sheet_entry_printable(entry)):
        return {
            "code": "",
            "organization": "",
            "player1_name": "",
            "player2_name": "",
        }

    from ..helpers.display import bind_entry_organization_tournament
    bind_entry_organization_tournament(entry, tournament)

    return {
        "code": entry.code,
        "organization": entry.display_organization,
        "player1_name": entry.display_player1_name,
        "player2_name": entry.display_player2_name,
    }


def is_score_sheet_entry_printable(entry):
    if not entry:
        return False

    source = getattr(
        entry,
        "advancement_source",
        None,
    )

    return not (
        source
        and not entry.participant_id
    )


def is_match_score_sheet_printable(match, *, include_undecided=False):
    if not match:
        return False
    if isinstance(match, TournamentMatch) and match.match_code.startswith("S"):
        return False

    if include_undecided and isinstance(match, TournamentMatch):
        return True

    return (
        is_score_sheet_entry_printable(match.pair1)
        and is_score_sheet_entry_printable(match.pair2)
    )


def is_schedule_score_sheet_printable(schedule):
    return is_match_score_sheet_printable(
        schedule.match
    )


def _schedule_outside_text(schedule):
    block_name = ""

    if (
        schedule.schedule_block
        and schedule.schedule_block.name != ScheduleBlock.DEFAULT_NAME
    ):
        block_name = f"{schedule.schedule_block.name} "

    return (
        f"{block_name}"
        f"{schedule.court.name} "
        f"コート 第{schedule.order}試合"
    )


def _preprint_context(request, tournament):
    if not hasattr(request, "_score_sheet_preprints"):
        request._score_sheet_preprints = {}
    if tournament.pk not in request._score_sheet_preprints:
        request._score_sheet_preprints[tournament.pk] = ScoreSheetPreprint(tournament)
    return request._score_sheet_preprints[tournament.pk]


def _prepare_score_sheet_match(request, tournament, match):
    if isinstance(match, TournamentMatch):
        return _preprint_context(request, tournament).matches[match.pk]
    return match


def _preprint_details(request, tournament, match):
    if isinstance(match, TournamentMatch):
        return _preprint_context(request, tournament).details(match)
    return {}


def _add_schedule_score_sheet_page(writer, schedule, settings_tuple, request, *, include_undecided=False):
    match = schedule.match
    tournament = schedule.court.tournament

    match = _prepare_score_sheet_match(request, tournament, match)

    if not is_match_score_sheet_printable(match, include_undecided=include_undecided):
        return False

    (
        position_key,
        use_base_pdf,
        base_pdf_path,
    ) = settings_tuple

    pair1_data = get_score_sheet_entry_data(
        match.pair1, tournament=tournament
    )
    pair2_data = get_score_sheet_entry_data(
        match.pair2, tournament=tournament
    )
    match_key, qr_url = _score_sheet_match_key(request, tournament, match)

    if schedule.is_round_robin:
        category_name = match.group.category.name
        round_label = None
    else:
        category_name = match.bracket.category.name
        round_label = get_round_label(
            match.round_number,
            _preprint_context(request, tournament).first_round_counts[match.bracket_id] * 2,
        )

    page = create_score_sheet_page(
        **_preprint_details(request, tournament, match),
        category_name=category_name,
        court_name=schedule.court.name,
        round_label=round_label,
        pair1_data=pair1_data,
        pair2_data=pair2_data,
        match_key=match_key,
        qr_url=qr_url,
        outside_text=_schedule_outside_text(schedule),
        position_key=position_key,
        use_base_pdf=use_base_pdf,
        base_pdf_path=base_pdf_path,
    )
    writer.add_page(page)

    return True


def _scheduled_score_sheets_response(
    schedules, tournament, filename, request, *, include_undecided=False,
):
    settings_tuple = get_score_sheet_template_settings(
        tournament
    )
    writer = PdfWriter()

    for schedule in schedules:
        schedule.court.tournament = tournament
        _add_schedule_score_sheet_page(
            writer,
            schedule,
            settings_tuple,
            request,
            include_undecided=include_undecided or request.GET.get("include_undecided") == "1",
        )

    output = io.BytesIO()
    writer.write(output)
    output.seek(0)

    return FileResponse(
        output,
        as_attachment=False,
        filename=filename,
    )


def score_sheet_pdf(request, schedule_id):
    """
    進行表上の1試合分の採点票PDFを出力する。

    Schedule.match はリーグ戦・トーナメントのどちらかを返すため、
    ここでカテゴリ名や回戦表示を分岐してから共通描画へ渡す。
    """

    schedule = get_object_or_404(
        Schedule,
        id=schedule_id
    )

    match = schedule.match
    tournament = schedule.court.tournament

    if not match:

        return redirect(
            "schedule_view",
            tournament_code=schedule.court.tournament.code
        )

    match = _prepare_score_sheet_match(request, tournament, match)

    if not is_match_score_sheet_printable(match):

        return redirect(
            "schedule_view",
            tournament_code=schedule.court.tournament.code
        )

    tournament = schedule.court.tournament

    pair1_data = get_score_sheet_entry_data(
        match.pair1, tournament=tournament
    )

    pair2_data = get_score_sheet_entry_data(
        match.pair2, tournament=tournament
    )
    match_key, qr_url = _score_sheet_match_key(request, tournament, match)

    (
        position_key,
        use_base_pdf,
        base_pdf_path,
    ) = get_score_sheet_template_settings(
        tournament
    )

    if schedule.is_round_robin:

        category_name = (
            match.group.category.name
        )

        round_label = None

        outside_text = (
            f"{schedule.court.name} "
            f"コート 第{schedule.order}試合"
        )

    else:

        category_name = (
            match.bracket.category.name
        )

        round_label = (
            f"{match.round_number}"
        )

        outside_text = None

    writer = PdfWriter()

    page = create_score_sheet_page(
        **_preprint_details(request, tournament, match),
        category_name=category_name,
        court_name=schedule.court.name,
        round_label=round_label,
        pair1_data=pair1_data,
        pair2_data=pair2_data,
        match_key=match_key,
        qr_url=qr_url,
        outside_text=outside_text,
        position_key=position_key,
        use_base_pdf=use_base_pdf,
        base_pdf_path=base_pdf_path
    )

    writer.add_page(page)

    output = io.BytesIO()
    writer.write(output)
    output.seek(0)

    return FileResponse(
        output,
        as_attachment=False,
        filename=f"score_sheet_{schedule.id}.pdf"
    )


def court_score_sheets_pdf(request, court_id):
    """
    指定コートに割り当てられた試合の採点票を一括PDF出力する。

    チェック指定時は相手未定のトーナメント試合も含める。
    """

    court = get_object_or_404(
        Court,
        id=court_id
    )

    tournament = court.tournament

    (
        position_key,
        use_base_pdf,
        base_pdf_path,
    ) = get_score_sheet_template_settings(
        tournament
    )

    schedules = Schedule.objects.filter(
        court=court
    ).select_related(
        "schedule_block",
        "court",
        "round_robin_match",
        "round_robin_match__group",
        "round_robin_match__group__category",
        "round_robin_match__pair1",
        "round_robin_match__pair2",
        "tournament_match",
        "tournament_match__bracket",
        "tournament_match__bracket__category",
        "tournament_match__pair1",
        "tournament_match__pair2",
    ).order_by(
        "schedule_block__display_order",
        "schedule_block__id",
        "order",
    )

    schedule_block_id = request.GET.get("schedule_block")
    filename = f"score_sheets_court_{court.id}.pdf"

    if schedule_block_id:
        schedule_block = get_object_or_404(
            ScheduleBlock,
            id=schedule_block_id,
            tournament=tournament,
        )
        schedules = schedules.filter(
            schedule_block=schedule_block,
        )
        filename = (
            f"score_sheets_court_{court.id}_"
            f"block_{schedule_block.id}.pdf"
        )
    writer = PdfWriter()

    for schedule in schedules:

        match = schedule.match

        match = _prepare_score_sheet_match(request, tournament, match)

        if not is_match_score_sheet_printable(match, include_undecided=request.GET.get("include_undecided") == "1"):
            continue

        pair1_data = get_score_sheet_entry_data(
            match.pair1, tournament=tournament
        )

        pair2_data = get_score_sheet_entry_data(
            match.pair2, tournament=tournament
        )
        match_key, qr_url = _score_sheet_match_key(request, tournament, match)

        if schedule.is_round_robin:

            category_name = (
                match.group.category.name
            )

            round_label = None

            outside_text = (
                f"{schedule.court.name} "
                f"コート 第{schedule.order}試合"
            )

        else:

            category_name = (
                match.bracket.category.name
            )

            round_label = (
                f"{match.round_number}"
            )

            outside_text = None

        page = create_score_sheet_page(
            **_preprint_details(request, tournament, match),
            category_name=category_name,
            court_name=schedule.court.name,
            round_label=round_label,
            pair1_data=pair1_data,
            pair2_data=pair2_data,
            match_key=match_key,
            qr_url=qr_url,
            outside_text=outside_text,
            position_key=position_key,
            use_base_pdf=use_base_pdf,
            base_pdf_path=base_pdf_path,
        )

        writer.add_page(page)

    output = io.BytesIO()
    writer.write(output)
    output.seek(0)

    return FileResponse(
        output,
        as_attachment=False,
        filename=filename,
    )


def tournament_match_score_sheet_pdf(
    request,
    code,
    match_id
):
    """トーナメントの1試合分の採点票PDFを出力する。"""

    tournament = get_object_or_404(
        Tournament,
        code=code
    )

    match = get_object_or_404(
        TournamentMatch,
        id=match_id,
        bracket__category__tournament=tournament
    )

    match = _prepare_score_sheet_match(request, tournament, match)

    if not is_match_score_sheet_printable(match):
        return redirect(
            "tournament_bracket_detail",
            code=tournament.code,
            bracket_id=match.bracket_id,
        )

    first_round_count = TournamentMatch.objects.filter(
        bracket=match.bracket,
        round_number=1
    ).count()

    bracket_size = first_round_count * 2

    round_label = get_round_label(
        match.round_number,
        bracket_size
    )

    (
        position_key,
        use_base_pdf,
        base_pdf_path,
    ) = get_score_sheet_template_settings(
        tournament
    )

    pair1_data = get_score_sheet_entry_data(
        match.pair1, tournament=tournament
    )

    pair2_data = get_score_sheet_entry_data(
        match.pair2, tournament=tournament
    )
    match_key, qr_url = _score_sheet_match_key(request, tournament, match)

    writer = PdfWriter()

    page = create_score_sheet_page(
        **_preprint_details(request, tournament, match),
        category_name=match.bracket.category.name,
        court_name="",
        round_label=round_label,
        pair1_data=pair1_data,
        pair2_data=pair2_data,
        match_key=match_key,
        qr_url=qr_url,
        outside_text=None,
        position_key=position_key,
        use_base_pdf=use_base_pdf,
        base_pdf_path=base_pdf_path,
    )

    writer.add_page(page)

    output = io.BytesIO()
    writer.write(output)
    output.seek(0)

    return FileResponse(
        output,
        as_attachment=False,
        filename=f"tournament_score_sheet_{match.id}.pdf"
    )


def tournament_first_round_score_sheets_pdf(request, code, bracket_id):
    """
    トーナメント1回戦の採点票をまとめて出力する。

    bye やシード通過で相手が存在しない試合は、実試合ではないため出さない。
    """

    tournament = get_object_or_404(
        Tournament,
        code=code
    )

    bracket = get_object_or_404(
        TournamentBracket,
        id=bracket_id,
        category__tournament=tournament
    )

    (
        position_key,
        use_base_pdf,
        base_pdf_path,
    ) = get_score_sheet_template_settings(
        tournament
    )

    matches = TournamentMatch.objects.filter(
        bracket=bracket,
        round_number=1,
    ).select_related(
        "pair1",
        "pair2",
    ).order_by(
        "match_number"
    )

    writer = PdfWriter()

    for match in matches:

        match = _prepare_score_sheet_match(request, tournament, match)

        if not is_match_score_sheet_printable(match):
            continue

        pair1_data = get_score_sheet_entry_data(
            match.pair1, tournament=tournament
        )

        pair2_data = get_score_sheet_entry_data(
            match.pair2, tournament=tournament
        )
        match_key, qr_url = _score_sheet_match_key(request, tournament, match)

        page = create_score_sheet_page(
            **_preprint_details(request, tournament, match),
            category_name=match.bracket.category.name,
            court_name="",
            round_label="1回戦",
            pair1_data=pair1_data,
            pair2_data=pair2_data,
            match_key=match_key,
            qr_url=qr_url,
            outside_text=None,
            position_key=position_key,
            use_base_pdf=use_base_pdf,
            base_pdf_path=base_pdf_path,
        )

        writer.add_page(page)

    output = io.BytesIO()
    writer.write(output)
    output.seek(0)

    return FileResponse(
        output,
        as_attachment=False,
        filename=f"tournament_first_round_score_sheets_{bracket.id}.pdf"
    )


def league_score_sheets_pdf(request, code):
    """
    大会内のリーグ採点票を一括出力する。

    進行表に登録されたリーグ試合を、日程区分、コート、試合順で並べる。
    """

    tournament = get_object_or_404(
        Tournament,
        code=code,
    )
    group_id = request.GET.get("group")
    stage_id = request.GET.get("league_stage")
    court_id = request.GET.get("court")
    schedule_id = request.GET.get("schedule")
    schedules = (
        Schedule.objects.filter(
            court__tournament=tournament,
            round_robin_match__isnull=False,
        )
        .select_related(
            "schedule_block",
            "court",
            "round_robin_match",
            "round_robin_match__group",
            "round_robin_match__group__category",
            "round_robin_match__pair1",
            "round_robin_match__pair2",
        )
        .order_by(
            "schedule_block__display_order",
            "schedule_block__id",
            "court__display_order",
            "court__name",
            "order",
        )
    )
    filename = f"league_score_sheets_{tournament.code}.pdf"

    if stage_id:
        schedules = schedules.filter(
            round_robin_match__group__stage_id=stage_id,
        )
        filename = (
            f"league_score_sheets_{tournament.code}_"
            f"stage_{stage_id}.pdf"
        )

    if court_id:
        schedules = schedules.filter(
            court_id=court_id,
        )
        filename = (
            f"league_score_sheets_{tournament.code}_"
            f"court_{court_id}.pdf"
        )

    if group_id:
        group = get_object_or_404(
            Group,
            id=group_id,
            category__tournament=tournament,
        )
        schedules = schedules.filter(
            round_robin_match__group=group,
        )
        filename = (
            f"league_score_sheets_{tournament.code}_"
            f"group_{group.id}.pdf"
        )

    if schedule_id:
        schedules = schedules.filter(
            id=schedule_id,
        )
        filename = (
            f"league_score_sheets_{tournament.code}_"
            f"schedule_{schedule_id}.pdf"
        )

    return _scheduled_score_sheets_response(
        schedules,
        tournament,
        filename=filename,
        request=request,
    )


def tournament_first_round_scheduled_score_sheets_pdf(request, code):
    """
    大会内のトーナメント1回戦採点票を一括出力する。

    進行表に登録された1回戦を、日程区分、コート、試合順で並べる。
    """

    tournament = get_object_or_404(
        Tournament,
        code=code,
    )
    bracket_id = request.GET.get("bracket")
    stage_id = request.GET.get("tournament_stage")
    court_id = request.GET.get("court")
    schedule_id = request.GET.get("schedule")
    round_number = request.GET.get("round", "1")

    all_rounds = round_number == "all"
    try:
        round_number = 0 if all_rounds else int(round_number)
    except ValueError as exc:
        raise Http404("Invalid round number") from exc

    schedules = (
        Schedule.objects.filter(
            court__tournament=tournament,
            tournament_match__isnull=False,
        )
        .select_related(
            "schedule_block",
            "court",
            "tournament_match",
            "tournament_match__bracket",
            "tournament_match__bracket__category",
            "tournament_match__pair1",
            "tournament_match__pair2",
        )
        .order_by(
            "schedule_block__display_order",
            "schedule_block__id",
            "court__display_order",
            "court__name",
            "order",
        )
    )
    if not all_rounds:
        schedules = schedules.filter(tournament_match__round_number=round_number)
    if stage_id:
        schedules = schedules.filter(
            tournament_match__bracket__stage_id=stage_id,
        )
    if round_number == 1 and not bracket_id:
        filename = (
            f"tournament_first_round_score_sheets_"
            f"{tournament.code}.pdf"
        )
    else:
        filename = (
            f"tournament_round_{round_number}_"
            f"score_sheets_{tournament.code}.pdf"
        )

    if bracket_id:
        bracket = get_object_or_404(
            TournamentBracket,
            id=bracket_id,
            category__tournament=tournament,
        )
        schedules = schedules.filter(
            tournament_match__bracket=bracket,
        )
        filename = (
            f"tournament_round_{round_number}_"
            f"score_sheets_{tournament.code}_"
            f"bracket_{bracket.id}.pdf"
        )

    if court_id:
        schedules = schedules.filter(
            court_id=court_id,
        )
        filename = (
            f"tournament_round_{round_number}_"
            f"score_sheets_{tournament.code}_"
            f"court_{court_id}.pdf"
        )

    if schedule_id:
        schedules = schedules.filter(
            id=schedule_id,
        )
        filename = (
            f"tournament_round_{round_number}_"
            f"score_sheets_{tournament.code}_"
            f"schedule_{schedule_id}.pdf"
        )

    if all_rounds:
        filename = f"tournament_all_score_sheets_{tournament.code}.pdf"

    return _scheduled_score_sheets_response(
        schedules,
        tournament,
        filename=filename,
        request=request,
        include_undecided=all_rounds,
    )


def create_score_sheet_page(
    *,
    category_name,
    court_name,
    round_label,
    pair1_data,
    pair2_data,
    match_key="",
    qr_url="",
    outside_text=None,
    margin_match="",
    pair1_range="",
    pair2_range="",
    position_key="standard",
    use_base_pdf=True,
    base_pdf_path="",
):
    """
    採点票PDFの1ページを生成する。

    先に透明なオーバーレイPDFへ文字を書き、必要なら既存の
    採点票PDFテンプレートへ重ね合わせる。
    """

    _register_japanese_pdf_font()

    # position_key によって、印字位置のセットを切り替えられる。
    positions = SCORE_SHEET_POSITION_PATTERNS[
        position_key
    ]

    packet = io.BytesIO()

    c = canvas.Canvas(
        packet,
        pagesize=A4
    )

    c.setFont(
        SCORE_SHEET_BASE_FONT,
        12
    )

    jp_style = ParagraphStyle(
        name="Japanese",
        fontName=SCORE_SHEET_BASE_FONT,
        fontSize=10,
        leading=12,
    )

    draw_score_sheet_content(
        c,
        jp_style,
        positions,
        category_name=category_name,
        court_name=court_name,
        round_label=round_label,
        pair1_data=pair1_data,
        pair2_data=pair2_data,
        match_key=match_key,
        qr_url=qr_url,
        outside_text=outside_text,
        margin_match=margin_match,
        pair1_range=pair1_range,
        pair2_range=pair2_range,
    )

    c.save()

    packet.seek(0)

    overlay_pdf = PdfReader(packet)

    # 既存の採点票PDFを背景にし、その上へ文字だけを重ねる。
    if use_base_pdf and base_pdf_path:

        template_pdf = PdfReader(base_pdf_path)

        base_page = template_pdf.pages[0]
        overlay_page = overlay_pdf.pages[0]

        base_page.merge_page(overlay_page)

        return base_page

    return overlay_pdf.pages[0]


def draw_score_sheet_content(
    c,
    jp_style,
    positions,
    category_name,
    court_name,
    round_label,
    pair1_data,
    pair2_data,
    match_key="",
    qr_url="",
    outside_text=None,
    margin_match="",
    pair1_range="",
    pair2_range="",
):
    """
    採点票上の各項目を指定座標へ描画する。

    座標は constants.SCORE_SHEET_POSITION_PATTERNS に持たせ、
    テンプレート差し替え時は座標定義だけを調整できるようにしている。
    """

    c.setFont(SCORE_SHEET_BASE_FONT, 12)
    if margin_match:
        c.drawString(*positions["margin_match"], margin_match)
    for key, text in (("pair1_range", pair1_range), ("pair2_range", pair2_range)):
        if text:
            c.drawString(*positions[key], text)

    org_w = positions.get(
        "org_width",
        90
    )

    org_h = positions.get(
        "org_height",
        40
    )

    # 欄外の「何コート第何試合」は、QRの左に右端をそろえて印字する。
    if outside_text:

        x, y = positions[
            "margin_memo"
        ]

        c.drawRightString(
            x,
            y,
            outside_text
        )

    if match_key:
        x, y = positions[
            "match_key_value"
        ]
        c.setFont(
            SCORE_SHEET_BASE_FONT,
            10,
        )
        # 検索コードはQRの真下に、QRと中心をそろえて印字する。
        c.drawCentredString(
            x,
            y,
            match_key
        )
        c.setFont(
            SCORE_SHEET_BASE_FONT,
            12,
        )

    if qr_url:
        x, y = positions[
            "qr"
        ]
        qr_size = positions.get(
            "qr_size",
            18 * mm,
        )
        _draw_qr(
            c,
            qr_url,
            x,
            y,
            qr_size,
        )

    x, y = positions[
        "category"
    ]

    draw_fitted_category_name(
        c,
        category_name or "",
        x,
        y,
        positions.get("category_width", 25 * mm),
        positions.get("category_height", 9 * mm),
    )

    if court_name:

        x, y = positions[
            "court"
        ]

        c.drawCentredString(
            x,
            y,
            court_name
        )

    if round_label:

        x, y = positions[
            "round"
        ]

        c.drawCentredString(
            x,
            y,
            round_label
        )

    x, y = positions[
        "pair1_code"
    ]

    c.drawCentredString(
        x,
        y,
        str(pair1_data["code"] or "")
    )

    x, y = positions[
        "pair1_org"
    ]

    draw_centered_paragraph(
        c,
        pair1_data["organization"] or "",
        jp_style,
        x,
        y,
        org_w,
        org_h,
    )

    x, y = positions[
        "pair1_player1"
    ]

    c.drawCentredString(
        x,
        y,
        pair1_data["player1_name"] or ""
    )

    x, y = positions[
        "pair1_player2"
    ]

    c.drawCentredString(
        x,
        y,
        pair1_data["player2_name"] or ""
    )

    x, y = positions[
        "pair2_code"
    ]

    c.drawCentredString(
        x,
        y,
        str(pair2_data["code"] or "")
    )

    x, y = positions[
        "pair2_org"
    ]

    draw_centered_paragraph(
        c,
        pair2_data["organization"] or "",
        jp_style,
        x,
        y,
        org_w,
        org_h,
    )

    x, y = positions[
        "pair2_player1"
    ]

    c.drawCentredString(
        x,
        y,
        pair2_data["player1_name"] or ""
    )

    x, y = positions[
        "pair2_player2"
    ]

    c.drawCentredString(
        x,
        y,
        pair2_data["player2_name"] or ""
    )


def draw_centered_paragraph(
    canvas_obj,
    text,
    style,
    x,
    y,
    width,
    height,
):
    """長めの所属名を指定枠の中で縦方向中央に配置する。"""
    paragraph = Paragraph(
        text or "",
        style
    )

    _, paragraph_height = paragraph.wrap(
        width,
        height
    )

    adjusted_y = y + (
        height - paragraph_height
    ) / 2

    paragraph.drawOn(
        canvas_obj,
        x,
        adjusted_y
    )


def category_name_text_layout(
    text,
    width,
    *,
    font_name=SCORE_SHEET_BASE_FONT,
):
    """採点票のカテゴリ欄に収めるための行分割とフォントサイズを決める。"""

    text = text or ""

    single_font_size = _fit_font_size(
        [text],
        width,
        font_name=font_name,
        max_size=12,
        min_size=7,
    )

    if single_font_size:
        return {
            "lines": [text],
            "font_size": single_font_size,
        }

    lines = _split_category_name(text)
    font_size = _fit_font_size(
        lines,
        width,
        font_name=font_name,
        max_size=9,
        min_size=5,
    ) or 5

    return {
        "lines": lines,
        "font_size": font_size,
    }


def draw_fitted_category_name(
    canvas_obj,
    text,
    x,
    y,
    width,
    height,
):
    """カテゴリ名を25mm程度の枠に収めて中央描画する。"""

    layout = category_name_text_layout(
        text,
        width,
    )
    font_size = layout["font_size"]
    lines = layout["lines"]
    line_height = font_size + 1
    total_height = line_height * len(lines)
    start_y = y + ((total_height - line_height) / 2)

    canvas_obj.setFont(
        SCORE_SHEET_BASE_FONT,
        font_size,
    )

    for index, line in enumerate(lines):
        canvas_obj.drawCentredString(
            x,
            start_y - (index * line_height),
            line,
        )

    canvas_obj.setFont(
        SCORE_SHEET_BASE_FONT,
        12,
    )


def _fit_font_size(
    lines,
    width,
    *,
    font_name,
    max_size,
    min_size,
):
    size = max_size

    while size >= min_size:
        if all(
            pdfmetrics.stringWidth(
                line,
                font_name,
                size,
            ) <= width
            for line in lines
        ):
            return size

        size -= 0.5

    return None


def _split_category_name(text):
    if len(text) <= 1:
        return [text]

    midpoint = len(text) // 2
    split_at = midpoint

    separators = [
        " ",
        "　",
        "/",
        "／",
        "-",
        "_",
    ]

    for separator in separators:
        positions = [
            index
            for index, char in enumerate(text)
            if char == separator
        ]

        if positions:
            split_at = min(
                positions,
                key=lambda index: abs(index - midpoint),
            ) + 1
            break

    return [
        text[:split_at],
        text[split_at:],
    ]

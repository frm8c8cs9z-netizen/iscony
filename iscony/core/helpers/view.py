"""View helpers shared by multiple core screens.

結果入力後の戻り先処理、next URLの安全確認、共通テンプレートへの描画など、
複数のビューで使う小さな画面補助を集める。

このファイルの関心はHTTPリクエスト/レスポンスに近い部分。
たとえば、GETパラメタの next がアプリ内の相対URLか確認する、保存後に next へ戻す、
リーグ/トーナメント共通の結果入力テンプレートを描画する、といった処理を担当する。

ここでは、勝敗の保存、順位再計算、後続Stage反映、スナップショット作成などの
業務判断は行わない。それらは core.services に置く。

結果入力導線は現場運用でかなり重要なので、戻り先の仕様を変える場合は
横断表示、QR/キー検索、個別リーグ表、個別トーナメント表の流れを一緒に確認する。
"""

from urllib.parse import urlencode

from django.shortcuts import render, redirect
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme

from ..models import Category


def _tournament_stage_overview_url(match):
    """トーナメント試合から戻るStage進行URLを返す。"""

    url = reverse(
        "category_stage_overview",
        kwargs={
            "category_id": match.bracket.category_id,
        },
    )

    if match.bracket.stage_id:
        return f"{url}#tournament-match-{match.id}"

    return url


def _round_robin_stage_overview_url(match):
    """リーグ試合から戻るStage進行URLを返す。"""

    return (
        f"{reverse('category_stage_overview', kwargs={'category_id': match.group.category_id})}"
        f"#group-{match.group.id}"
    )


def safe_next_url(request, include_post=False):
    """アプリ内の相対パスだけ戻り先として扱う。GET を優先する。"""

    next_url = request.GET.get("next")
    if include_post:
        next_url = next_url or request.POST.get("next")

    if (next_url and next_url.startswith("/") and not next_url.startswith("//")
            and not next_url.startswith("/\\")
            and url_has_allowed_host_and_scheme(
                next_url, allowed_hosts={request.get_host()}, require_https=request.is_secure(),
            )):
        return next_url

    return None


def match_pair_is_determined(entry):
    """
    試合の片方の枠(LeagueEntryまたはTournamentEntry)について、
    対戦相手(参加者)が確定しているかどうかを返す。

    枠自体が存在しない(entryがNone、トーナメントの後続ラウンド未到達)
    場合も、枠は存在するが参加者未割当・進出元未確定で
    participantがNoneの場合も、どちらも「未確定」として扱う。
    """

    return getattr(entry, "participant_id", None) is not None


def render_score_input(
    request,
    match,
    winning_games,
    mode,
    back_url,
    tournament=None,
    error=None
):

    if mode == "round_robin":
        category = match.group.category
    else:
        category = match.bracket.category

    scoring_mode = category.scoring_mode
    star_entry_mode = category.star_entry_mode

    legs = []
    star_count_options = []

    if scoring_mode == Category.SCORING_MODE_STAR:
        if star_entry_mode == Category.STAR_ENTRY_DETAILED:
            existing_legs = {
                leg.leg_number: leg.winner_side
                for leg in match.legs.all()
            }

            legs = [
                {
                    "number": number,
                    "winner_side": existing_legs.get(number),
                }
                for number in range(1, match.match_games + 1)
            ]
        else:
            star_count_options = list(range(match.match_games + 1))

    context = {
        "match": match,
        "winning_games": winning_games,
        "loser_score_options": range(winning_games),
        "scoring_mode": scoring_mode,
        "star_entry_mode": star_entry_mode,
        "star_count_options": star_count_options,
        "legs": legs,
        "mode": mode,
        "back_url": back_url,
        "can_input_score": (
            match_pair_is_determined(match.pair1)
            and match_pair_is_determined(match.pair2)
        ),
    }

    if tournament:
        context["tournament"] = tournament

    if error:
        context["error"] = error

    return render(
        request,
        "core/input_score.html",
        context
    )


def redirect_next_or_default(
    request,
    default_view_name,
    **kwargs
):

    next_url = safe_next_url(request)

    if next_url:
        return redirect(next_url)

    return redirect(
        default_view_name,
        **kwargs
    )


def redirect_next_or_url(request, default_url):
    """next があればそこへ、なければ組み立て済みURLへ戻す。"""

    next_url = safe_next_url(request)

    if next_url:
        return redirect(next_url)

    return redirect(default_url)


def url_with_next(url, next_url):
    """クエリなしの結果入力URLへ戻り先を付ける。"""

    separator = "&" if "?" in url else "?"
    return f"{url}{separator}{urlencode({'next': next_url})}"

"""
core.helpers.display

リーグ枠とトーナメント枠に共通する「参加者をどういう文字列として出すか」を扱う。

LeagueEntry と TournamentEntry は別モデルだが、画面上ではどちらも
「参加枠」として氏名・所属・短縮名を表示する。このファイルでは、その表示モードを
大会設定・個別設定の上書き関係込みで解決し、1行表示/2行表示などの行データへ変換する。

ここでは、文字を置く座標、フォントサイズ、SVGのアンカー、HTMLテーブルの幅などは扱わない。
それらはテンプレートや core.rendering 側の責務。

将来的に、参加者ごとの短縮表示名、複数所属、当日変更表示などをDBに持たせる場合も、
まずはこの層で「表示に使う行データ」へ変換してから各画面へ渡す方針。
"""


ENTRY_DISPLAY_INHERIT = "inherit"
ENTRY_DISPLAY_SHORT_ORG_2LINE = "short_org_2line"
ENTRY_DISPLAY_ONE_LINE = "one_line"
ENTRY_DISPLAY_NAME_ORG_2LINE = "name_org_2line"
ENTRY_DISPLAY_PLAYER_ROWS = "player_rows"
SYSTEM_ENTRY_DISPLAY_MODE = ENTRY_DISPLAY_SHORT_ORG_2LINE
ENTRY_DISPLAY_TARGET_LEAGUE = "league"
ENTRY_DISPLAY_TARGET_TOURNAMENT = "tournament"


def to_vertical_fullwidth(text):
    """縦書き表示用にASCIIの印字可能文字だけを全角へ変換する。"""
    return "".join(
        "\u3000" if char == " " else chr(ord(char) + 0xFEE0)
        if "!" <= char <= "~" else char
        for char in text
    )


def _tournament_default_attrs(target):
    if target == ENTRY_DISPLAY_TARGET_LEAGUE:
        return (
            "default_league_entry_display_mode",
            "default_entry_display_mode",
        )

    if target == ENTRY_DISPLAY_TARGET_TOURNAMENT:
        return (
            "default_tournament_entry_display_mode",
            "default_entry_display_mode",
        )

    return (
        "default_entry_display_mode",
        "default_league_entry_display_mode",
    )


def resolve_entry_display_mode(*, explicit_mode=None, tournament=None, target=None):
    """参加者表示モードを上書き階層込みで解決する。"""

    if explicit_mode and explicit_mode != ENTRY_DISPLAY_INHERIT:
        return explicit_mode

    for attr in _tournament_default_attrs(target):
        tournament_default = getattr(
            tournament,
            attr,
            "",
        )

        if tournament_default and tournament_default != ENTRY_DISPLAY_INHERIT:
            return tournament_default

    return SYSTEM_ENTRY_DISPLAY_MODE


def format_entry_one_line(entry, *, use_short_name=True, with_organization=True):
    """参加枠を1行表示用の文字列にする。"""

    if not entry:
        return ""

    name = entry.short_name if use_short_name else entry.display_name
    organization = entry.display_organization

    if with_organization and organization:
        return f"{name}（{organization}）"

    return name


def entry_name_parts(entry, *, use_short_name):
    """選手1/選手2を独立した部分として返す。各部分に当日変更フラグを付ける。"""

    if not getattr(entry, "participant", None):
        text = entry.short_name if use_short_name else entry.display_name
        return [{"text": text, "changed": False}]

    if use_short_name:
        name1 = entry.display_player1_short_name
        name2 = entry.display_player2_short_name
    else:
        name1 = entry.display_player1_name
        name2 = entry.display_player2_name

    changed1 = entry.display_player1_is_day_changed
    changed2 = entry.display_player2_is_day_changed

    if name1 and name2:
        return [
            {"text": name1, "changed": changed1},
            {"text": "・", "changed": False},
            {"text": name2, "changed": changed2},
        ]

    if name1:
        return [{"text": name1, "changed": changed1}]

    if name2:
        return [{"text": name2, "changed": changed2}]

    return [{"text": "", "changed": False}]


def build_entry_display_lines(
        entry,
        *,
        mode=ENTRY_DISPLAY_SHORT_ORG_2LINE,
        name_class="entry-text",
        organization_class="entry-org-text"):
    """参加枠を表示行のリストへ変換する。"""

    if not entry:
        return []

    if mode == ENTRY_DISPLAY_ONE_LINE:
        parts = entry_name_parts(entry, use_short_name=True)
        organization = entry.display_organization
        if organization:
            parts = (
                parts
                + [{"text": "（", "changed": False}]
                + entry.display_organization_parts
                + [{"text": "）", "changed": False}]
            )

        return [
            {
                "text": format_entry_one_line(entry),
                "class": name_class,
                "parts": parts,
            }
        ]

    if mode in (ENTRY_DISPLAY_NAME_ORG_2LINE, ENTRY_DISPLAY_PLAYER_ROWS):
        organization = entry.display_organization

        lines = [
            {
                "text": entry.display_name,
                "class": name_class,
                "parts": entry_name_parts(entry, use_short_name=False),
            }
        ]

        if organization:
            lines.append({
                "text": organization,
                "class": organization_class,
                "parts": entry.display_organization_parts,
            })

        return lines

    lines = [
        {
            "text": entry.short_name,
            "class": name_class,
            "parts": entry_name_parts(entry, use_short_name=True),
        }
    ]

    if entry.display_organization:
        lines.append({
            "text": f"（{entry.display_organization}）",
            "class": organization_class,
            "parts": (
                [{"text": "（", "changed": False}]
                + entry.display_organization_parts
                + [{"text": "）", "changed": False}]
            ),
        })

    return lines


def build_entry_player_rows(entry):
    """リーグ選手欄の行と、共通所属の結合情報を返す。未定枠は従来表示。"""
    participant = getattr(entry, "participant", None)
    if not participant:
        return None
    first = participant.player_organization_display(1)
    second = participant.player_organization_display(2)
    org1, org2 = first["text"], second["text"]
    changed1, changed2 = first["changed"], second["changed"]
    has_second = bool(entry.display_player2_name)
    shared = not has_second or not org1 or not org2 or org1 == org2
    rows = [{
        "name": entry.display_player1_name,
        "changed": entry.display_player1_is_day_changed,
        "organization": org1 if not shared else org1 or org2,
        "organization_changed": changed1 if not shared else changed1 or changed2,
        "organization_abbreviation_missing": first["abbreviation_missing"] or (
            shared and has_second and second["abbreviation_missing"]),
    }]
    if has_second:
        rows.append({
            "name": entry.display_player2_name,
            "changed": entry.display_player2_is_day_changed,
            "organization": org2,
            "organization_changed": changed2,
            "organization_abbreviation_missing": second["abbreviation_missing"],
        })
    return {"rows": rows, "shared": shared}


def bind_entry_organization_tournament(entry, tournament):
    """Pass the request's tournament through to display properties without another read."""
    if not entry or tournament is None:
        return
    participant = getattr(entry, "participant", None)
    if participant:
        participant._organization_display_tournament = tournament
    else:
        source_pair = getattr(entry, "source_pair", None)
        if source_pair:
            bind_entry_organization_tournament(source_pair, tournament)


def schedule_pair_code(entry):
    """配置表示の番号。参加者があれば抽選番号、なければ枠の番号。"""
    if entry is None:
        return ""
    return entry.participant.entry_code if entry.participant_id else entry.pair_code


def schedule_league_match_label(match):
    """配置用の対戦番号。枠の並び順を保ち、確定した抽選番号を使う。"""
    entries = sorted((match.pair1, match.pair2), key=lambda entry: entry.display_order)
    return "-".join(
        schedule_pair_code(entry) for entry in entries
    )

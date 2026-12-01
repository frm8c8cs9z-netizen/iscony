"""優勝者ラベルと勝者表示ブロックを扱う。

トーナメントの最終勝者や、分割トーナメントごとの勝者表示を、横書き/縦書きの
テキストブロックとして配置する。ブロックの幅・高さ・アンカーは svg_text_blocks の
共通計算を利用し、片山/両山の違いは「どの基準座標にどのアンカーで置くか」に寄せる。

優勝者表示は、線の上に乗せる・線の先に置く・分割上位トーナメントへ渡すなど
見た目上の影響が大きい。数値補正を足す場合は、表示方向と layout_type のどちらに
効く値かを明確にして、参加者表示との共通化を崩さない。
"""

from ..helpers.display import (
    format_entry_one_line, build_entry_display_lines, build_entry_player_rows,
    ENTRY_DISPLAY_PLAYER_ROWS, ENTRY_DISPLAY_SHORT_ORG_2LINE,
    ENTRY_DISPLAY_NAME_ORG_2LINE,
    to_vertical_fullwidth,
)
from ..models import TournamentBracket
from .tournament_svg_labels import svg_player_rows_spec
from .svg_text_blocks import (
    CHAMPION_ORIENTATION_HORIZONTAL,
    CHAMPION_ORIENTATION_NONE,
    CHAMPION_ORIENTATION_VERTICAL,
    CHAMPION_SINGLE_HORIZONTAL_TEXT_BLOCK_LAYOUT,
    CHAMPION_SINGLE_VERTICAL_TEXT_BLOCK_LAYOUT,
    CHAMPION_SPLIT_HORIZONTAL_TEXT_BLOCK_LAYOUT,
    CHAMPION_SPLIT_VERTICAL_TEXT_BLOCK_LAYOUT,
    ENTRY_LINE_HEIGHT,
    ENTRY_TEXT_LINE_GAP,
    _svg_block_anchor_origin,
    _append_svg_text_block_label,
    _svg_text_block_spec,
)
from .tournament_svg_geometry import next_svg_line_start


CHAMPION_SPLIT_CONNECTOR_LINE_LENGTH = 34


def svg_entry_with_org(entry):
    """SVG内に表示する短い名前＋所属名を返す。"""

    return format_entry_one_line(entry)


def resolve_svg_champion_display_mode(bracket, layout_type):
    """優勝者表示モードを実効レイアウト込みで決める。"""

    mode = bracket.get_effective_champion_display_mode(layout_type)

    if mode == TournamentBracket.CHAMPION_DISPLAY_AUTO:
        if layout_type == TournamentBracket.LAYOUT_SPLIT:
            return TournamentBracket.CHAMPION_DISPLAY_VERTICAL_1LINE

        return TournamentBracket.CHAMPION_DISPLAY_HORIZONTAL_1LINE

    return mode


def resolve_svg_champion_orientation(bracket, layout_type):
    """保存値をSVG描画用の表示方向へ変換する。"""

    mode = resolve_svg_champion_display_mode(bracket, layout_type)

    if mode == TournamentBracket.CHAMPION_DISPLAY_NONE:
        return CHAMPION_ORIENTATION_NONE

    if mode == TournamentBracket.CHAMPION_DISPLAY_VERTICAL_1LINE:
        return CHAMPION_ORIENTATION_VERTICAL

    return CHAMPION_ORIENTATION_HORIZONTAL


def resolve_svg_champion_text_layout(bracket, layout_type=None):
    """優勝者名の文字組みを決める。"""

    text_layout = bracket.get_effective_champion_text_layout(layout_type)

    if text_layout == TournamentBracket.CHAMPION_TEXT_AUTO:
        return TournamentBracket.CHAMPION_TEXT_ONE_LINE

    return text_layout


def svg_champion_text_lines(entry, bracket, layout_type=None):
    """優勝者表示用のテキスト行を返す。"""

    text_layout = resolve_svg_champion_text_layout(bracket, layout_type)

    if text_layout == ENTRY_DISPLAY_PLAYER_ROWS:
        text_layout = ENTRY_DISPLAY_SHORT_ORG_2LINE
    return build_entry_display_lines(
        entry, mode=text_layout, name_class="", organization_class="champion-org-text",
    )


def svg_champion_line_text(lines):
    """複数行指定から1行表示用の文字列を返す。"""

    return lines[0]["text"] if lines else ""


def single_layout_champion_anchor_point(svg, final_match):
    """片山表示の優勝者ラベル基準位置を返す。"""

    position = svg["match_positions"].get(("left", final_match.id))

    if not position:
        return None

    join_x = (
        svg["side_margin"]
        + svg["number_width"]
        + svg["entry_gap"]
        + svg["name_width"]
        + ENTRY_TEXT_LINE_GAP
        + svg["shoulder"]
        + ((final_match.round_number - 1) * svg["round_gap"])
    )
    advance_x = next_svg_line_start(
        svg,
        final_match.round_number,
        "left",
        join_x,
    )

    return {
        "advance_x": advance_x,
        "center_y": position["center_y"],
    }


def single_layout_champion_bounds(
        svg,
        final_match,
        lines,
        champion_orientation):
    """片山表示の優勝者ブロックの配置と占有範囲を返す。"""

    anchor_point = single_layout_champion_anchor_point(
        svg,
        final_match,
    )

    if not anchor_point:
        return None

    layout = (
        CHAMPION_SINGLE_HORIZONTAL_TEXT_BLOCK_LAYOUT
        if champion_orientation == CHAMPION_ORIENTATION_HORIZONTAL
        else CHAMPION_SINGLE_VERTICAL_TEXT_BLOCK_LAYOUT
    )
    return _champion_text_spec(
        lines=lines, layout=layout, base_x=anchor_point["advance_x"],
        base_y=anchor_point["center_y"],
    )["bounds"]


def _champion_text_spec(*, lines, layout, base_x, base_y, player_spec=None, rows=None,
                        center_columns=False):
    """優勝者専用のセル配置。bounds は文字サイズを含めた描画範囲。

    縦書きは基本的に下端揃え。片山の2段形式は各列の中心を揃える。
    選手行の所属列は名前の下へ移す。
    足側の共通テキストブロックの挙動は変更しない。
    """
    x, y = base_x + layout.offset_x, base_y + layout.offset_y
    vertical = layout.orientation == CHAMPION_ORIENTATION_VERTICAL
    labels = []
    if vertical:
        # 元の表示データを保持し、高さの見積もりにも変換後の文字列を使う。
        lines = [{**line, "text": to_vertical_fullwidth(line["text"]),
                  "parts": [{**part, "text": to_vertical_fullwidth(part["text"])}
                            for part in line.get("parts", [])]}
                 for line in lines]
        if rows:
            rows = {**rows, "rows": [
                {**row, "name": to_vertical_fullwidth(row["name"]),
                 "organization": to_vertical_fullwidth(row["organization"])}
                for row in rows["rows"]
            ]}
        count = len(rows["rows"]) if rows else len(lines)
        # フォントの字面・ベースラインの差を含む列幅。列同士の重なりも避ける。
        gap = 24
        width = (count - 1) * gap + 24
        if layout == CHAMPION_SINGLE_VERTICAL_TEXT_BLOCK_LAYOUT:
            # 複数列でもブロック全体を決勝線の右に置く。
            x = max(x, base_x + width / 2 + 4)
        if rows:
            data = rows["rows"]
            name_height = max(len(row["name"]) * 14 for row in data)
            org_height = max(len(row["organization"]) * 12 for row in data)
            cell_gap = 16 if org_height else 0
            height = name_height + cell_gap + org_height
        else:
            height = max((len(line["text"]) * (12 if line["class"] else 14)
                          for line in lines), default=0)
        block_height = height + 12 + layout.padding_bottom
        left, top = _svg_block_anchor_origin(x, y, width, block_height, layout.block_anchor)
        bottom = top + 6 + height

        centered = (center_columns and not rows
                    and layout == CHAMPION_SINGLE_VERTICAL_TEXT_BLOCK_LAYOUT)

        def cell(text, parts, column, cell_y, organization=False):
            labels.append({"x": column, "y": cell_y, "text": text, "parts": parts,
                           "class": "champion-org-vertical-text" if organization else "champion-vertical-text",
                           "anchor": "middle" if centered else "end",
                           "baseline": "middle", "url": ""})

        for index in range(count):
            column = left + width - 12 - index * gap
            if not rows:
                line = lines[index]
                cell(line["text"], line.get("parts", []), column,
                     top + 6 + height / 2 if centered else bottom,
                     bool(line["class"]))
                continue
            row = data[index]
            cell(row["name"], [{"text": row["name"], "changed": row["changed"]}],
                 column, bottom - org_height - cell_gap)
            if row["organization"] and (not rows["shared"] or index == 0):
                org_x = left + width / 2 if rows["shared"] else column
                cell(row["organization"], [{"text": row["organization"],
                     "changed": row["organization_changed"],
                     "abbreviation_missing": row["organization_abbreviation_missing"]}],
                     org_x, bottom, True)
        bounds = {"x": x, "y": y, "left": left, "right": left + width,
                  "top": top, "bottom": top + block_height,
                  "width": width, "height": block_height}
        return {"player_rows_labels": labels, "bounds": bounds}

    if player_spec:
        # 足と同じ行間・列間・所属結合。文字の半分の高さも余白に含める。
        bounds = player_spec["bounds"]
        width, height = bounds["width"], (len(rows["rows"]) - 1) * ENTRY_LINE_HEIGHT + 24
        left, top = _svg_block_anchor_origin(x, y, width, height, layout.block_anchor)
        for label in player_spec["player_rows_labels"]:
            label = {**label}
            label["x"] += left - bounds["left"]
            label["y"] += top + 12 - bounds["top"]
            label["class"] = "champion-org-text" if label["class"] == "entry-org-text" else "champion-text"
            label["lines"] = [{**line, "y": label["y"], "class": label["class"]}
                              for line in label["lines"]]
            labels.append(label)
        return {"player_rows_labels": labels, "bounds": {
            "x": x, "y": y, "left": left, "top": top, "right": left + width,
            "bottom": top + height, "width": width, "height": height}}

    spec = _svg_text_block_spec(
        lines=lines, orientation=layout.orientation, base_x=base_x, base_y=base_y,
        offset_x=layout.offset_x, offset_y=layout.offset_y,
        block_anchor=layout.block_anchor, line_height=layout.line_height,
        padding_x=layout.padding_x, css_class="champion-text",
    )
    # 英数字も全角相当で見積もり、幅の広いWなどの連続でも余白を確保する。
    width = max((len(line["text"]) * (12 if line["class"] else 14)
                 for line in lines), default=0) + layout.padding_x * 2
    left, _ = _svg_block_anchor_origin(x, y, width, 0, layout.block_anchor)
    spec["bounds"].update(left=left, right=left + width, width=width)
    # dominant-baseline=middle の字面はフォントによって上下非対称になる。
    spec["bounds"]["top"] -= 12
    spec["bounds"]["bottom"] += 9
    spec["bounds"]["height"] += 21
    return spec


def svg_champion_block_spec(*, svg, bracket, final_match, final_y=None, center_x=None):
    """片山は決勝の右、両山は決勝の上を基準に実寸ブロックを配置する。"""
    winner = final_match.winner
    if not winner:
        return None
    orientation = resolve_svg_champion_orientation(bracket, svg["layout_type"])
    if orientation == CHAMPION_ORIENTATION_NONE:
        return None
    lines = svg_champion_text_lines(winner, bracket, svg["layout_type"])
    rows = None
    player_spec = None
    if resolve_svg_champion_text_layout(bracket, svg["layout_type"]) == ENTRY_DISPLAY_PLAYER_ROWS:
        rows = build_entry_player_rows(winner)
        if rows:
            columns = (
                max(len(row["name"]) * 14 for row in rows["rows"]),
                max(len(row["organization"]) * 12 for row in rows["rows"]),
            )
            player_spec = svg_player_rows_spec(
                winner, ENTRY_DISPLAY_PLAYER_ROWS, "right", 0, 0, columns)
    vertical = orientation == CHAMPION_ORIENTATION_VERTICAL
    line = None
    if svg["layout_type"] == TournamentBracket.LAYOUT_SINGLE:
        point = single_layout_champion_anchor_point(svg, final_match)
        if not point:
            return None
        base_x, base_y = point["advance_x"], point["center_y"]
        layout = (CHAMPION_SINGLE_VERTICAL_TEXT_BLOCK_LAYOUT if vertical
                  else CHAMPION_SINGLE_HORIZONTAL_TEXT_BLOCK_LAYOUT)
    else:
        if final_y is None or center_x is None:
            return None
        base_x, base_y = center_x, final_y - CHAMPION_SPLIT_CONNECTOR_LINE_LENGTH
        line = {"x1": center_x, "y1": final_y, "x2": center_x,
                "y2": base_y, "class": "winner-line"}
        layout = (CHAMPION_SPLIT_VERTICAL_TEXT_BLOCK_LAYOUT if vertical
                  else CHAMPION_SPLIT_HORIZONTAL_TEXT_BLOCK_LAYOUT)
    spec = _champion_text_spec(lines=lines, layout=layout, base_x=base_x, base_y=base_y,
                               player_spec=player_spec, rows=rows,
                               center_columns=resolve_svg_champion_text_layout(
                                   bracket, svg["layout_type"]) in (
                                       ENTRY_DISPLAY_SHORT_ORG_2LINE, ENTRY_DISPLAY_NAME_ORG_2LINE))
    spec["line"] = line
    return spec


def add_svg_champion_label(svg, bracket, final_match, final_y, center_x):
    """決勝入力後に優勝者名をSVGへ追加する。"""

    spec = svg_champion_block_spec(
        svg=svg,
        bracket=bracket,
        final_match=final_match,
        final_y=final_y,
        center_x=center_x,
    )

    if not spec:
        return

    if spec["line"]:
        svg["lines"].append(spec["line"])

    _append_svg_text_block_label(svg, spec)

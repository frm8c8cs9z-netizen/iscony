"""優勝者の表示形式・縦書きセル・余白と0071データ変換の回帰テスト。"""
import importlib
import uuid
from itertools import product
from types import SimpleNamespace
from xml.etree import ElementTree as ET

from django.db import connection
from django.db.migrations.loader import MigrationLoader
from django.template.loader import render_to_string
from django.test import SimpleTestCase, TestCase

from .helpers.display import build_entry_display_lines, to_vertical_fullwidth
from .models import (
    Category, ParticipantOrganizationValue, Tournament, TournamentBracket,
    TournamentMatch, TournamentOrganizationField,
)
from .rendering.tournament_svg_builder import build_tournament_bracket_display_data
from .rendering.tournament_svg_champion import (
    svg_champion_block_spec, svg_champion_text_lines, single_layout_champion_anchor_point,
    _champion_text_spec,
)
from .rendering.svg_text_blocks import CHAMPION_SINGLE_VERTICAL_TEXT_BLOCK_LAYOUT
from .rendering.tournament_svg_geometry import split_svg_final_y
from .services import generate_tournament_bracket_matches
from .tests import create_tournament_entry


class VerticalFullwidthTests(SimpleTestCase):
    def test_ascii_and_mixed_japanese(self):
        self.assertEqual(to_vertical_fullwidth("Az09 !~漢字かなＡ１"),
                         "Ａｚ０９　！～漢字かなＡ１")
        self.assertEqual(to_vertical_fullwidth(""), "")
        self.assertEqual(to_vertical_fullwidth("ｶﾀｶﾅ\t\n"), "ｶﾀｶﾅ\t\n")
        ascii_printable = "".join(chr(code) for code in range(0x21, 0x7F))
        self.assertEqual(to_vertical_fullwidth(ascii_printable),
                         "".join(chr(code) for code in range(0xFF01, 0xFF5F)))

    def test_vertical_parts_keep_flags_and_source_data(self):
        lines = [{"text": "A 12", "class": "", "parts": [
            {"text": "A 12", "changed": True, "abbreviation_missing": True}]}]
        spec = _champion_text_spec(
            lines=lines, layout=CHAMPION_SINGLE_VERTICAL_TEXT_BLOCK_LAYOUT,
            base_x=0, base_y=0)
        label = spec["player_rows_labels"][0]
        self.assertEqual(label["text"], "Ａ　１２")
        self.assertEqual(label["parts"], [
            {"text": "Ａ　１２", "changed": True, "abbreviation_missing": True}])
        self.assertEqual(lines[0]["text"], "A 12")
        self.assertEqual(lines[0]["parts"][0]["text"], "A 12")


class ChampionSvgTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.tournament = Tournament.objects.create(name="優勝者表示", code="CHAMPION4")
        cls.category = Category.objects.create(tournament=cls.tournament, name="一般")
        cls.bracket = TournamentBracket.objects.create(
            category=cls.category, name="決勝", use_tournament_defaults=False,
            entry_display_mode="one_line",
        )
        cls.field = TournamentOrganizationField.objects.create(
            tournament=cls.tournament, code="club", label="所属")
        cls.entries = []
        for i in range(4):
            entry = create_tournament_entry(
                bracket=cls.bracket, pair_code=str(i + 1), display_order=i + 1,
                player1_name=f"山田{i} 太郎", player2_name=f"佐藤{i} 花子")
            for number in (1, 2):
                ParticipantOrganizationValue.objects.create(
                    participant=entry.participant, field=cls.field,
                    player_no=number, original_value="共通クラブ")
            cls.entries.append(entry)
        generate_tournament_bracket_matches(cls.bracket, 2)
        cls.final = TournamentMatch.objects.get(bracket=cls.bracket, round_number=2)
        cls.final.winner = cls.entries[0]
        cls.final.save()

    def display(self, layout, orientation, mode):
        self.bracket.layout_type = layout
        self.bracket.champion_display_mode = orientation
        self.bracket.champion_text_layout = mode
        display = build_tournament_bracket_display_data(self.bracket)
        svg = display["svg_bracket"]
        final_y = split_svg_final_y(svg["match_positions"], display["round_data"], svg["top"])
        spec = svg_champion_block_spec(svg=svg, bracket=self.bracket,
                                      final_match=self.final, final_y=final_y,
                                      center_x=svg["width"] / 2)
        html = render_to_string("core/_svg_bracket.html", {"svg_bracket": svg})
        root = ET.fromstring(html)
        nodes = [node for node in root.iter("text")
                 if node.get("class", "").startswith("champion-")]
        return svg, spec, nodes

    def test_all_formats_layouts_and_directions_include_expected_content_and_bounds(self):
        for layout, orientation, mode in product(
            ("single", "split"), ("horizontal_1line", "vertical_1line"),
            ("short_org_2line", "one_line", "name_org_2line", "player_rows"),
        ):
            with self.subTest(layout=layout, orientation=orientation, mode=mode):
                svg, spec, nodes = self.display(layout, orientation, mode)
                text = "".join("".join(node.itertext()).strip() for node in nodes)
                expected_text = (to_vertical_fullwidth if orientation == "vertical_1line"
                                 else lambda value: value)
                expected_mode = "name_org_2line" if mode == "player_rows" else mode
                lines = build_entry_display_lines(self.entries[0], mode=expected_mode)
                if mode == "player_rows":
                    self.assertIn(expected_text("山田0 太郎"), text)
                    self.assertIn(expected_text("佐藤0 花子"), text)
                    self.assertEqual(text.count("共通クラブ"), 1)
                else:
                    # テンプレートの改行やtspan間の空白を除去して比較する。
                    compact = "".join(text.split())
                    for line in lines:
                        self.assertIn("".join(expected_text(line["text"]).split()), compact)
                bounds = spec["bounds"]
                self.assertGreaterEqual(bounds["left"], 0)
                self.assertGreaterEqual(bounds["top"], 16)
                if layout == "single":
                    anchor = single_layout_champion_anchor_point(svg, self.final)
                    self.assertGreaterEqual(bounds["left"], anchor["advance_x"] + 4)
                else:
                    self.assertLess(bounds["bottom"], spec["line"]["y2"])
                self.assertLessEqual(bounds["right"], svg["width"])
                self.assertLessEqual(bounds["bottom"], svg["height"])
                if orientation == "vertical_1line":
                    labels = spec["player_rows_labels"]
                    anchor = ("middle" if layout == "single" and mode in
                              ("short_org_2line", "name_org_2line") else "end")
                    self.assertTrue(all(label["anchor"] == anchor for label in labels))
                    if mode != "player_rows":
                        self.assertEqual(len({label["y"] for label in labels}), 1)
                        if len(labels) == 2:
                            self.assertGreater(labels[0]["x"], labels[1]["x"])
                    else:
                        names = [label for label in labels if label["class"] == "champion-vertical-text"]
                        orgs = [label for label in labels if label["class"] == "champion-org-vertical-text"]
                        self.assertEqual(names[0]["y"], names[1]["y"])
                        self.assertGreater(names[0]["x"], names[1]["x"])
                        self.assertEqual(orgs[0]["x"], sum(label["x"] for label in names) / 2)
                        self.assertGreater(orgs[0]["y"], names[0]["y"])

    def test_vertical_two_column_alignment_and_bounds_with_unequal_lengths(self):
        participant = self.entries[0].participant
        for long_name in (True, False):
            participant.player1_name = participant.original_player1_name = (
                "非常に長い選手名" * 8 if long_name else "甲")
            participant.player2_name = participant.original_player2_name = (
                "別の長い選手名" * 8 if long_name else "乙")
            participant.save()
            ParticipantOrganizationValue.objects.filter(participant=participant).update(
                original_value="所属" if long_name else "非常に長い所属名" * 16)
            for layout, mode in product(
                ("single", "split"), ("short_org_2line", "name_org_2line"),
            ):
                with self.subTest(long_name=long_name, layout=layout, mode=mode):
                    _, spec, nodes = self.display(layout, "vertical_1line", mode)
                    labels = spec["player_rows_labels"]
                    self.assertEqual(len(labels), 2)
                    self.assertEqual(len(nodes), 2)
                    anchor = "middle" if layout == "single" else "end"
                    self.assertEqual([node.get("text-anchor") for node in nodes],
                                     [anchor, anchor])
                    self.assertEqual(nodes[0].get("y"), nodes[1].get("y"))
                    self.assertEqual(labels[0]["y"], labels[1]["y"])
                    self.assertGreater(labels[0]["x"], labels[1]["x"])
                    heights = [len(label["text"]) * size
                               for label, size in zip(labels, (14, 12))]
                    self.assertGreater(abs(heights[0] - heights[1]), 100)
                    bounds = spec["bounds"]
                    expected_y = bounds["top"] + 6 + max(heights) * (
                        0.5 if layout == "single" else 1)
                    for label, height in zip(labels, heights):
                        self.assertEqual(label["anchor"], anchor)
                        self.assertAlmostEqual(label["y"], expected_y)
                        top = label["y"] - height * (0.5 if anchor == "middle" else 1)
                        bottom = top + height
                        self.assertGreaterEqual(top, bounds["top"] + 6)
                        self.assertLessEqual(bottom, bounds["bottom"] - 6)

    def test_ascii_names_and_organizations_only_change_in_vertical_champion(self):
        participant = self.entries[0].participant
        participant.player1_name = participant.original_player1_name = "Ace12 太郎"
        participant.player2_name = participant.original_player2_name = "Bee34 花子"
        participant.save()
        ParticipantOrganizationValue.objects.filter(participant=participant).update(
            original_value="Club56 !")
        for layout, orientation, mode in product(
            ("single", "split"), ("vertical_1line", "horizontal_1line"),
            ("player_rows", "short_org_2line", "one_line", "name_org_2line"),
        ):
            with self.subTest(layout=layout, orientation=orientation, mode=mode):
                svg, spec, nodes = self.display(layout, orientation, mode)
                text = "".join("".join(node.itertext()) for node in nodes)
                vertical = orientation == "vertical_1line"
                for value in ("Ace12", "Bee34", "Club56 !"):
                    self.assertIn(to_vertical_fullwidth(value) if vertical else value, text)
                    if vertical:
                        self.assertNotIn(value, text)
                if vertical:
                    for label in spec["player_rows_labels"]:
                        self.assertEqual(label["text"], to_vertical_fullwidth(label["text"]))
                        for part in label["parts"]:
                            self.assertEqual(part["text"], to_vertical_fullwidth(part["text"]))
                html = render_to_string("core/_svg_bracket.html", {"svg_bracket": svg})
                root = ET.fromstring(html)
                feet = "".join("".join(node.itertext()) for node in root.iter("text")
                               if node.get("class") == "entry-text")
                self.assertIn("Ace12", feet)
                self.assertIn("Club56 !", feet)
                self.assertNotIn("Ａｃｅ１２", feet)
        participant.refresh_from_db()
        self.assertEqual(participant.player1_name, "Ace12 太郎")
        self.assertEqual(set(ParticipantOrganizationValue.objects.filter(
            participant=participant).values_list("original_value", flat=True)), {"Club56 !"})

    def test_vertical_player_rows_different_organizations_align_line_side_endpoints(self):
        ParticipantOrganizationValue.objects.filter(
            participant=self.entries[0].participant, player_no=2,
        ).update(original_value="別所属")
        for layout in ("single", "split"):
            with self.subTest(layout=layout):
                svg, spec, nodes = self.display(layout, "vertical_1line", "player_rows")
                orgs = [label for label in spec["player_rows_labels"]
                        if label["class"] == "champion-org-vertical-text"]
                self.assertEqual([label["text"] for label in orgs], ["共通クラブ", "別所属"])
                self.assertEqual(orgs[0]["y"], orgs[1]["y"])
                org_nodes = [node for node in nodes if node.get("class") == "champion-org-vertical-text"]
                self.assertEqual(len(org_nodes), 2)
                self.assertEqual(org_nodes[0].get("y"), org_nodes[1].get("y"))
                for name, org in zip(spec["player_rows_labels"][::2], orgs):
                    self.assertEqual(name["x"], org["x"])
                    self.assertLess(name["y"], org["y"] - len(org["text"]) * 12)

    def test_long_blocks_fit_both_layouts_and_directions(self):
        participant = self.entries[0].participant
        participant.player1_name = "非常に長い選手名ABCDEFGHIJK" * 3
        participant.original_player1_name = participant.player1_name
        participant.player2_name = "別の選手名" * 8
        participant.original_player2_name = participant.player2_name
        participant.save()
        ParticipantOrganizationValue.objects.filter(participant=participant).update(
            original_value="非常に長い所属ABCDEFGHIJK" * 4)
        self.final.winner = self.entries[0]
        for layout, orientation, mode in product(
            ("single", "split"), ("horizontal_1line", "vertical_1line"),
            ("short_org_2line", "one_line", "name_org_2line", "player_rows"),
        ):
            with self.subTest(layout=layout, orientation=orientation, mode=mode):
                svg, spec, _ = self.display(layout, orientation, mode)
                self.assertGreaterEqual(spec["bounds"]["top"], 16)
                self.assertGreaterEqual(spec["bounds"]["left"], 0)
                self.assertLessEqual(spec["bounds"]["right"], svg["width"])
                self.assertLessEqual(spec["bounds"]["bottom"], svg["height"])

    def test_legacy_backup_layouts_are_upgraded_without_changing_payload(self):
        import copy
        from .services.backups import create_tournament_backup, _deserialize_backup
        fields = ("default_champion_text_layout", "default_single_champion_text_layout",
                  "default_split_champion_text_layout")
        for field in fields:
            setattr(self.tournament, field, "name_org_2line")
        self.tournament.save()
        self.bracket.champion_text_layout = "name_org_2line"
        self.bracket.save()
        backup = create_tournament_backup(self.tournament, label="旧設定")
        payload = copy.deepcopy(backup.payload)
        for schema, expected in (("0070_tournamentcolor_category_color", "short_org_2line"),
                                 ("0071_champion_text_formats", "name_org_2line")):
            with self.subTest(schema=schema):
                backup.schema_version = schema
                objects, _ = _deserialize_backup(backup, "default")
                for item in objects:
                    if isinstance(item.object, Tournament):
                        for field in fields:
                            self.assertEqual(getattr(item.object, field), expected)
                    elif isinstance(item.object, TournamentBracket):
                        self.assertEqual(item.object.champion_text_layout, expected)
                self.assertEqual(backup.payload, payload)

    def test_choice_values_and_direction_labels(self):
        expected = [("auto", "自動")] + list(Tournament.TOURNAMENT_ENTRY_DISPLAY_CHOICES)
        self.assertEqual(Tournament.CHAMPION_TEXT_CHOICES, expected)
        self.assertEqual(TournamentBracket.CHAMPION_TEXT_CHOICES,
                         [("inherit", "大会デフォルトを使う")] + expected)
        for model in (Tournament, TournamentBracket):
            choices = dict(model.CHAMPION_DISPLAY_CHOICES)
            self.assertEqual(choices["horizontal_1line"], "横書き")
            self.assertEqual(choices["vertical_1line"], "縦書き")

    def test_auto_and_placeholder_fallback(self):
        self.bracket.champion_text_layout = "auto"
        self.assertEqual(svg_champion_text_lines(self.entries[0], self.bracket),
                         build_entry_display_lines(self.entries[0], mode="one_line",
                                                   name_class="", organization_class="champion-org-text"))
        self.bracket.champion_text_layout = "player_rows"
        placeholder = SimpleNamespace(participant=None, short_name="A組勝者",
                                      display_name="A組勝者", display_organization="")
        self.assertEqual(svg_champion_text_lines(placeholder, self.bracket)[0]["text"], "A組勝者")


class ChampionTextMigrationTests(TestCase):
    def test_forward_and_reverse_preserve_old_meaning_for_all_fields(self):
        migration = importlib.import_module("core.migrations.0071_champion_text_formats")
        # データ変換関数を直接検証するため、INSERTは実際のテストDBのスキーマに合わせる。
        apps = MigrationLoader(connection).project_state().apps
        TournamentModel = apps.get_model("core", "Tournament")
        CategoryModel = apps.get_model("core", "Category")
        BracketModel = apps.get_model("core", "TournamentBracket")
        old = TournamentModel.objects.create(name="旧2段", code="OLDCHAMP", public_token=uuid.uuid4().hex,
            **{field: "name_org_2line" for field in migration.TEXT_FIELDS["Tournament"]})
        one = TournamentModel.objects.create(name="1行", code="ONECHAMP", public_token=uuid.uuid4().hex,
            **{field: "one_line" for field in migration.TEXT_FIELDS["Tournament"]})
        category = CategoryModel.objects.create(tournament=old, name="一般")
        brackets = [BracketModel.objects.create(category=category, name=value, champion_text_layout=value)
                    for value in ("name_org_2line", "one_line", "auto", "inherit")]
        schema = SimpleNamespace(connection=connection)
        migration.forwards(apps, schema)
        old.refresh_from_db()
        one.refresh_from_db()
        for field in migration.TEXT_FIELDS["Tournament"]:
            self.assertEqual(getattr(old, field), "short_org_2line")
            self.assertEqual(getattr(one, field), "one_line")
        for bracket, expected in zip(brackets, ("short_org_2line", "one_line", "auto", "inherit")):
            bracket.refresh_from_db()
            self.assertEqual(bracket.champion_text_layout, expected)
        new = [BracketModel.objects.create(category=category, name=value, champion_text_layout=value)
               for value in ("name_org_2line", "player_rows")]
        migration.backwards(apps, schema)
        old.refresh_from_db()
        for field in migration.TEXT_FIELDS["Tournament"]:
            self.assertEqual(getattr(old, field), "name_org_2line")
        brackets[0].refresh_from_db()
        self.assertEqual(brackets[0].champion_text_layout, "name_org_2line")
        for bracket in new:
            bracket.refresh_from_db()
            self.assertEqual(bracket.champion_text_layout, "one_line")

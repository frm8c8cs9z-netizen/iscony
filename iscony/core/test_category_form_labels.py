from django.test import SimpleTestCase

from .forms import CategoryForm


class CategoryFormLabelTests(SimpleTestCase):
    def test_labels_are_japanese(self):
        fields = CategoryForm.base_fields
        self.assertEqual(
            {name: str(fields[name].label) for name in
             ["name", "display_order", "scoring_mode", "star_entry_mode", "color"]},
            {
                "name": "カテゴリ名",
                "display_order": "表示順",
                "scoring_mode": "スコアの付け方",
                "star_entry_mode": "団体戦の入力方法",
                "color": "色",
            },
        )
        self.assertEqual(
            str(fields["star_entry_mode"].help_text),
            "団体戦(星取)のときだけ使います。",
        )

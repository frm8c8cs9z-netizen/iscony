"""Regression checks for deferred Stage form resubmission."""

import re
from pathlib import Path

from django.template.loader import get_template
from django.test import SimpleTestCase


class StageFormSubmissionTests(SimpleTestCase):
    def test_resubmission_runs_in_a_timer_with_approval_scoped_to_callback(self):
        template = Path(get_template("core/stage_form.html").origin.name).read_text()
        helper = template.split('function submit(mode = "rebuild") {', 1)[1]
        helper = helper.split("\n                    try {", 1)[0]
        timer = re.search(r"setTimeout\(function\(\) \{(.*?)\}, 0\);", helper, re.S)
        self.assertIsNotNone(timer)
        self.assertRegex(
            timer.group(1),
            r"(?s)approvedSubmission = true;\s*try \{\s*"
            r"if \(submitter\) regenerateForm.requestSubmit\(submitter\);\s*"
            r"else regenerateForm.requestSubmit\(\);\s*"
            r"\} finally \{\s*approvedSubmission = false;\s*\}",
        )
        outside_timer = helper[:timer.start()] + helper[timer.end():]
        self.assertNotIn("requestSubmit", outside_timer)
        self.assertNotIn("approvedSubmission", outside_timer)

    def test_league_keep_dialog_selection(self):
        """実際の送信分岐を実行し、総数変更と作り直し条件を検証する。"""
        import shutil
        import subprocess

        node = shutil.which("node")
        if node is None:
            self.skipTest("Node.js is needed to execute the form JavaScript")
        template_path = Path(get_template("core/stage_form.html").origin.name)
        template = template_path.read_text()
        compute = template.split("        function computeNeedsRebuild(", 1)[1]
        compute = "function computeNeedsRebuild(" + compute.split(
            '\n        document.addEventListener("DOMContentLoaded"', 1)[0]
        condition = template.split('if (document.getElementById("id_stage_type").value === "league"', 1)[1]
        condition = 'document.getElementById("id_stage_type").value === "league"' + condition.split(
            ') {\n                            const mode = await chooseLeagueGroupChange', 1)[0]
        helper = template_path.parents[2] / "static/core/js/stage_group_sizes.js"
        script = helper.read_text() + "\n" + compute + "\n" + r'''
const assert = require("node:assert/strict");
const initialValues = {
    stageType: "league", advancementMode: "direct", advancementSourceStage: "",
    pairCount: "16", groupCount: "4", groupSizes: [4, 4, 4, 4],
};
const fields = {};
const document = {
    getElementById: id => fields[id],
    querySelectorAll: () => [{checked: true, value: mode}],
};
let mode, sizes;
function currentGroupSizes() { return sizes; }
function eligible(options = {}) {
    fields.id_stage_type = {value: options.stageType || "league"};
    fields.id_pair_count = {value: String(options.count || 17)};
    fields.id_group_count = {value: String(options.groups || 4)};
    fields.id_advancement_source_stage = {value: options.source || ""};
    mode = options.mode || "direct";
    sizes = options.sizes || [4, 4, 4, 5];
    const pairCountInput = fields.id_pair_count;
    const groupCountSelect = fields.id_group_count;
    return DIALOG_CONDITION;
}
assert.equal(eligible(), true);
assert.equal(eligible({sizes: [4, 5, 4, 4]}), true);
assert.equal(eligible({count: 16, sizes: [4, 4, 4, 4]}), false);
assert.equal(eligible({count: 18}), false);
assert.equal(eligible({groups: 3, sizes: [6, 6, 5]}), false);
assert.equal(eligible({stageType: "tournament"}), false);
assert.equal(eligible({mode: "source", source: "1"}), false);
initialValues.advancementMode = "source";
initialValues.advancementSourceStage = "1";
assert.equal(eligible({mode: "source", source: "1"}), true);
assert.equal(eligible({mode: "source", source: "2"}), false);
initialValues.pairCount = "17";
initialValues.groupSizes = [4, 4, 4, 5];
assert.equal(eligible({mode: "source", source: "1", count: 16, sizes: [4, 4, 4, 4]}), true);
assert.equal(eligible({mode: "source", source: "1", count: 17, sizes: [5, 4, 4, 4]}), true);
'''.replace("DIALOG_CONDITION", "(" + condition + ")")
        result = subprocess.run([node, "-e", script], text=True, capture_output=True)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_roster_size_adjustment_and_submission_errors(self):
        import shutil
        import subprocess

        node = shutil.which("node")
        if node is None:
            self.skipTest("Node.js is needed to execute the form JavaScript")
        template_path = Path(get_template("core/stage_form.html").origin.name)
        helper = template_path.parents[2] / "static/core/js/stage_group_sizes.js"
        script = helper.read_text() + r'''
const assert = require("node:assert/strict");
const original = [4, 4, 4, 4];
assert.deepEqual(adjustLeagueGroupSizes(original, 17, 4).sizes, [4, 4, 4, 5]);
assert.deepEqual(adjustLeagueGroupSizes(original, 18, 4).sizes, [4, 4, 5, 5]);
assert.deepEqual(adjustLeagueGroupSizes(original, 14, 4).sizes, [4, 4, 3, 3]);
assert.deepEqual(adjustLeagueGroupSizes([4, 5, 4, 4], 18, 4).sizes, [4, 5, 4, 5]);
assert.deepEqual(adjustLeagueGroupSizes([4, 4, 5, 5], 16, 4).sizes, original);
assert.deepEqual(original, [4, 4, 4, 4]);
for (const [sizes, count, groups] of [
    [original, 11, 4], [original, 17, 3], [[2, 4, 4], 10, 3],
    [[3, 5, 4], 13, 3], [[NaN, 4, 4], 13, 3],
]) assert.ok(adjustLeagueGroupSizes(sizes, count, groups).error);
assert.equal(leagueGroupSizesSubmissionError(original, 17, 4),
    "組数の合計(16)が参加ペア数(17)と合いません。");
assert.equal(leagueGroupSizesSubmissionError(original, 16, 3),
    "組数の数(4)がグループ数(3)と合いません。");
assert.equal(leagueGroupSizesSubmissionError(original, 16, 4), "");
'''
        result = subprocess.run([node, "-e", script], text=True, capture_output=True)
        self.assertEqual(result.returncode, 0, result.stderr)

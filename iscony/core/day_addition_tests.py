from itertools import combinations
from unittest.mock import patch

from django.contrib.messages import WARNING, SUCCESS
from django.core.exceptions import ValidationError
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from .testing import enable_day_changes
from .models import (AdvancementSource, TournamentBracket, TournamentMatch, Category, Court, Group, LeagueEntry, Participant, RoundRobinMatch,
                     Schedule, ScheduleBlock, Stage, Tournament, TournamentEntry)
from .services import day_addition as service


class DayAdditionTests(TestCase):
    def setUp(self):
        self.tournament = Tournament.objects.create(code="DAYADD", name="当日追加")
        enable_day_changes(self.tournament)
        self.category = Category.objects.create(tournament=self.tournament, name="一般")
        self.stage = Stage.objects.create(category=self.category, name="予選", stage_type="league")
        self.block = ScheduleBlock.objects.create(tournament=self.tournament, name="午前")
        self.court = Court.objects.create(tournament=self.tournament, name="1")
        self.groups = []
        for index, name in enumerate("ABC"):
            group = Group.objects.create(category=self.category, stage=self.stage, name=name,
                                         display_order=index, planned_slot_count=3)
            self.groups.append(group)
            entries = []
            for pos in range(3):
                code = str(index * 3 + pos + 1)
                participant = Participant.objects.create(category=self.category, entry_code=code,
                    player1_name=f"選手{code}", display_order=int(code))
                entries.append(LeagueEntry.objects.create(category=self.category, group=group,
                    pair_code=code, display_order=pos + 1, participant=participant))
            for order, (pair1, pair2) in enumerate(combinations(entries, 2), start=index * 3 + 1):
                match = RoundRobinMatch.objects.create(group=group, pair1=pair1, pair2=pair2, match_games=5)
                Schedule.objects.create(schedule_block=self.block, court=self.court, order=order, round_robin_match=match)

    def url(self, name="day_addition_edit", stage=None):
        return reverse(name, args=[self.tournament.code, self.category.pk, (stage or self.stage).pk])

    def data(self, groups=None):
        groups = groups or [self.groups[1]]
        data = {"rows-TOTAL_FORMS": str(len(groups)), "rows-INITIAL_FORMS": "0", "action": "confirm"}
        for index, group in enumerate(groups):
            data.update({f"rows-{index}-player1_name": f"追加選手{index}",
                         f"rows-{index}-player2_name": "相方", f"rows-{index}-group": str(group.pk),
                         f"rows-{index}-original_player1_short_name": "追加",
                         f"rows-{index}-player1_org1": "所属A", f"rows-{index}-player2_org1": "所属B"})
        return data

    def confirm(self, data=None, stage=None):
        data = data or self.data()
        response = self.client.post(self.url(stage=stage), data)
        self.assertEqual(response.status_code, 200, response.content.decode()[:1200])
        self.assertTemplateUsed(response, "core/day_addition_confirm.html")
        data.update(action="add", confirmation=response.context["confirmation"])
        return data

    def add(self, groups=None):
        data = self.confirm(self.data(groups))
        response = self.client.post(self.url(), data)
        self.assertEqual(response.status_code, 302)
        return list(LeagueEntry.objects.filter(added_on_day=True).order_by("pk")), response

    def snapshot(self):
        return {model.__name__: list(model.objects.order_by("pk").values())
                for model in (Participant, LeagueEntry, RoundRobinMatch, Schedule)}

    def test_group_placeholder_is_japanese_in_initial_and_empty_rows(self):
        response = self.client.get(self.url())
        self.assertEqual(response.status_code, 200)
        formset = response.context["formset"]
        for form in (formset.forms[0], formset.empty_form):
            with self.subTest(prefix=form.prefix):
                self.assertInHTML(
                    '<option value="" selected>リーグを選んでください</option>',
                    str(form["group"]),
                )
        self.assertContains(response, "リーグを選んでください", count=2)
        response = self.client.get(self.url(), {'tab': 'move'})
        self.assertContains(response, '<h3>リーグの一覧</h3>', html=True)
        self.assertNotContains(response, '<h3>グループの一覧</h3>', html=True)
        for group in self.groups:
            self.assertContains(response, f'<h3>{group.name}</h3>', html=True)
            self.assertNotContains(response, f'{group.name}グループ')
            self.assertContains(self.client.get(self.url()), f'{group.name}(今3組)')
        self.assertNotContains(response, "- Select an option -")

    def test_organization_parentheses_on_confirmation_and_done(self):
        for organizations in ({}, {"player1_org1": "所属A", "player2_org1": "所属B"}):
            with self.subTest(organizations=organizations):
                data = self.data()
                data["rows-0-player1_org1"] = ""
                data["rows-0-player2_org1"] = ""
                data.update({f"rows-0-{name}": value for name, value in organizations.items()})
                confirmation = self.client.post(self.url(), data)
                self.assertEqual(confirmation.status_code, 200)
                self.assertTemplateUsed(confirmation, "core/day_addition_confirm.html")
                confirmation_list = confirmation.content.decode().split("<ul>", 1)[1].split("</ul>", 1)[0]
                self.assertNotIn("()", confirmation_list)
                for name, value in organizations.items():
                    player = name.split("_", 1)[0][-1]
                    self.assertContains(confirmation, f"選手{player} 所属: {value} / ")
                data.update(action="add", confirmation=confirmation.context["confirmation"])
                added = self.client.post(self.url(), data)
                self.assertEqual(added.status_code, 302)
                done = self.client.get(added.url)
                self.assertEqual(done.status_code, 200)
                self.assertTemplateUsed(done, "core/day_addition_done.html")
                self.assertNotContains(confirmation, "Bグループ")
                self.assertNotContains(done, "Bグループ")
                self.assertContains(done, "<li>B: ")
                done_list = done.content.decode().split("<ul>", 1)[1].split("</ul>", 1)[0]
                self.assertNotIn("()", done_list)
                if organizations:
                    self.assertContains(done, f'({next(iter(organizations.values()))}) → B')
                else:
                    self.assertContains(confirmation, "追加選手0・相方\n→ B")
                    self.assertContains(done, "追加選手0・相方 → B")

    def test_middle_group_preserves_existing_rows_and_schedule_and_is_not_extra_slot(self):
        before = self.snapshot()
        entries, response = self.add()
        entry = entries[0]
        self.assertEqual(list(self.groups[1].leagueentry_set.values_list("pair_code", flat=True)), ["4", "5", "6", "10"])
        self.assertEqual(entry.participant.entry_code, "10")
        self.assertEqual(entry.participant.display_order, 10)
        self.assertEqual(entry.participant.organization, "所属A")
        self.assertEqual(entry.participant.organization_values.filter(original_value="所属B").count(), 1)
        self.assertEqual(entry.participant.original_player1_short_name, "追加")
        self.assertFalse(entry.participant.has_day_player_change)
        for field in ("current_player1_name", "current_player1_short_name",
                      "current_player2_name", "current_player2_short_name"):
            self.assertIsNone(getattr(entry.participant, field))
        self.assertEqual([Group.objects.get(pk=g.pk).planned_slot_count for g in self.groups], [3, 4, 3])
        after = self.snapshot()
        for model, rows in before.items():
            self.assertEqual([row for row in after[model] if row["id"] in {r["id"] for r in rows}], rows)
        new_matches = RoundRobinMatch.objects.filter(pair2=entry)
        self.assertEqual(new_matches.count(), 3)
        self.assertEqual(set(new_matches.values_list("match_games", flat=True)), {5})
        self.assertEqual(Schedule.objects.count(), 9)
        done = self.client.get(response.url)
        self.assertContains(done, reverse("schedule_block_detail", args=[self.tournament.code, self.block.pk]))
        placement = self.client.get(reverse("schedule_block_detail", args=[self.tournament.code, self.block.pk]))
        self.assertEqual({m["match_id"] for m in placement.context["unassigned_matches"]}, set(new_matches.values_list("pk", flat=True)))
        page = self.client.get(reverse("stage_pair_maintenance", args=[self.category.pk, self.stage.pk]))
        self.assertNotContains(page, "枠を解除")

    def test_multiple_groups_use_row_order(self):
        entries, _ = self.add([self.groups[2], self.groups[0]])
        self.assertEqual([(e.pair_code, e.group_id) for e in entries], [("10", self.groups[2].pk), ("11", self.groups[0].pk)])

    def test_two_rows_in_same_group_create_mutual_match(self):
        entries, _ = self.add([self.groups[1], self.groups[1]])
        self.assertEqual(RoundRobinMatch.objects.count(), 16)
        self.assertTrue(RoundRobinMatch.objects.filter(pair1=entries[0], pair2=entries[1]).exists())
        self.assertEqual(Group.objects.get(pk=self.groups[1].pk).planned_slot_count, 5)

    def test_number_ignores_nonnumeric_and_uses_category_and_stage_maximum(self):
        Participant.objects.create(category=self.category, entry_code="Z999", player1_name="文字")
        Participant.objects.create(category=self.category, entry_code="14", player1_name="数字")
        LeagueEntry.objects.create(category=self.category, group=self.groups[0], pair_code="X999")
        LeagueEntry.objects.create(category=self.category, group=self.groups[0], pair_code="17")
        entries, _ = self.add()
        self.assertEqual(entries[0].pair_code, "18")

    def test_ineligible_stages_cannot_be_selected_or_posted(self):
        later = Stage.objects.create(category=self.category, name="進出", stage_type="league", advancement_source_stage=self.stage)
        tournament = Stage.objects.create(category=self.category, name="決勝", stage_type="tournament")
        RoundRobinMatch.objects.filter(group__stage=self.stage).update(pair1_games=0)
        select = self.client.get(reverse("day_addition_stage_select", args=[self.tournament.code, self.category.pk]))
        self.assertContains(select, self.url())
        for stage in (later, tournament):
            with self.subTest(stage=stage):
                self.assertNotContains(select, self.url(stage=stage))
                before = self.snapshot()
                for action in ("confirm", "add", "cancel"):
                    data = self.data(); data["action"] = action
                    self.assertEqual(self.client.post(self.url(stage=stage), data).status_code, 400)
                    self.assertEqual(self.snapshot(), before)

    def test_invalid_second_row_leaves_nothing(self):
        data = self.data([self.groups[0], self.groups[1]])
        data["rows-1-player1_name"] = ""
        before = self.snapshot()
        response = self.client.post(self.url(), data)
        self.assertEqual(response.status_code, 400)
        self.assertEqual(self.snapshot(), before)

    def test_database_failure_rolls_back_everything(self):
        before = self.snapshot()
        confirmed_before = Stage.objects.get(pk=self.stage.pk).draw_confirmed_at
        data = self.confirm(self.data([self.groups[0], self.groups[1]]))
        original = RoundRobinMatch.objects.create
        calls = 0
        def fail_later(**kwargs):
            nonlocal calls
            calls += 1
            if calls == 4:
                raise RuntimeError("途中の失敗")
            return original(**kwargs)
        with patch("core.services.day_addition.RoundRobinMatch.objects.create", side_effect=fail_later):
            with self.assertRaises(RuntimeError):
                self.client.post(self.url(), data)
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(Stage.objects.get(pk=self.stage.pk).draw_confirmed_at, confirmed_before)
        self.assertEqual(list(Group.objects.values_list("planned_slot_count", flat=True)), [3, 3, 3])

    def test_cancel_deletes_own_rows_and_schedules_without_renumbering(self):
        before = self.snapshot()
        entries, _ = self.add()
        entry = entries[0]
        participant_id = entry.participant_id
        match = RoundRobinMatch.objects.filter(pair2=entry).first()
        Schedule.objects.create(schedule_block=self.block, court=self.court, order=20, round_robin_match=match)
        response = self.client.post(self.url(), {"action": "cancel", "entry_id": entry.pk})
        self.assertRedirects(response, self.url() + "?tab=add", fetch_redirect_response=False)
        self.assertEqual(self.snapshot(), before)
        self.assertFalse(Participant.objects.filter(pk=participant_id).exists())
        self.assertEqual(Group.objects.get(pk=self.groups[1].pk).planned_slot_count, 3)
        entries, _ = self.add()
        self.assertEqual(entries[0].pair_code, "10")

    def test_cancel_rejects_scored_group_and_non_day_entry(self):
        entry = self.groups[0].leagueentry_set.first()
        self.assertEqual(self.client.post(self.url(), {"action": "cancel", "entry_id": entry.pk}).status_code, 400)
        entries, _ = self.add()
        RoundRobinMatch.objects.filter(group=self.groups[1]).update(completed=True)
        before = self.snapshot()
        self.assertEqual(self.client.post(self.url(), {"action": "cancel", "entry_id": entries[0].pk}).status_code, 400)
        self.assertEqual(self.snapshot(), before)

    def test_null_planned_count_and_empty_stage_game_default(self):
        self.groups[1].planned_slot_count = None
        self.groups[1].save()
        RoundRobinMatch.objects.all().delete()
        entries, _ = self.add()
        self.assertEqual(Group.objects.get(pk=self.groups[1].pk).planned_slot_count, 4)
        self.assertEqual(set(RoundRobinMatch.objects.values_list("match_games", flat=True)), {7})

    def test_confirmation_back_and_stale_confirmation(self):
        data = self.confirm()
        data["action"] = "back"
        page = self.client.post(self.url(), data)
        self.assertTemplateUsed(page, "core/day_addition_form.html")
        self.assertContains(page, 'value="追加選手0"')
        Participant.objects.create(category=self.category, entry_code="20", player1_name="後から追加")
        data["action"] = "add"
        response = self.client.post(self.url(), data)
        self.assertEqual(response.status_code, 400)
        self.assertContains(response, "もう一度確認", status_code=400)
        self.assertFalse(LeagueEntry.objects.filter(added_on_day=True).exists())

    def test_menu_and_login_required(self):
        from django.contrib.auth import get_user_model
        owner = get_user_model().objects.create_user("addition-menu-owner")
        self.tournament.owner = owner
        self.tournament.save(update_fields=["owner"])
        self.client.force_login(owner)
        menu = self.client.get(reverse("maintenance_menu", args=[self.tournament.code]))
        self.assertContains(menu, reverse("day_addition_category_select", args=[self.tournament.code]))
        self.assertContains(menu, "当日の追加・組み替え")
        self.assertContains(menu, 'aria-label="大会管理メニュー"')
        self.assertContains(menu, "左のメニューから作業を選んでください。")
        self.client.logout()
        with override_settings(ISCONY_LOGIN_REQUIRED=True):
            for name, args in [("day_addition_category_select", [self.tournament.code]),
                               ("day_addition_stage_select", [self.tournament.code, self.category.pk]),
                               ("day_addition_edit", [self.tournament.code, self.category.pk, self.stage.pk])]:
                self.assertEqual(self.client.get(reverse(name, args=args)).status_code, 302)

    def test_day_operation_titles_and_stage_links(self):
        category = self.client.get(reverse("day_addition_category_select", args=[self.tournament.code]))
        self.assertContains(category, f"<h2>{self.tournament.name} 当日の追加・組み替え</h2>", html=True)
        tournament_stage = Stage.objects.create(category=self.category, name="本戦", stage_type="tournament")
        TournamentBracket.objects.create(category=self.category, stage=tournament_stage, name="本戦表")
        response = self.client.get(reverse("day_addition_stage_select", args=[self.tournament.code, self.category.pk]))
        self.assertContains(response, f"<title>{self.category.name} 当日の追加・組み替え</title>", html=True)
        self.assertContains(response, f"<h2>{self.category.name} 当日の追加・組み替え</h2>", html=True)
        self.assertContains(response, "追加・組み替えをするStageを選びます。")
        self.assertContains(response, "<th>当日の操作</th>", html=True)
        for stage, label in ((self.stage, "追加・組み替えへ"), (tournament_stage, "組を追加する")):
            self.assertContains(response, f'<a href="{self.url(stage=stage)}">{label}</a>', html=True)
        response = self.client.get(self.url())
        self.assertContains(response, "<title>当日の追加・組み替え</title>", html=True)
        self.assertContains(response, f"<h2>{self.category.name} / {self.stage.name} 当日の追加・組み替え</h2>", html=True)
        self.assertContains(response, "<h3>当日の追加(エントリー漏れ)</h3>", html=True)

    def test_optional_second_player_and_tampered_group(self):
        data = self.data(); data["rows-0-player2_name"] = ""
        self.confirm(data)
        other = Stage.objects.create(category=self.category, name="別", stage_type="league")
        other_group = Group.objects.create(category=self.category, stage=other, name="別")
        data = self.data(); data["rows-0-group"] = str(other_group.pk)
        self.assertEqual(self.client.post(self.url(), data).status_code, 400)
        self.assertFalse(LeagueEntry.objects.filter(added_on_day=True).exists())

    def test_cancellation_keeps_participant_assigned_elsewhere(self):
        entries, _ = self.add()
        entry = entries[0]
        participant = entry.participant
        LeagueEntry.objects.create(category=self.category, group=self.groups[0], pair_code="99", participant=participant)
        self.assertEqual(self.client.post(self.url(), {"action": "cancel", "entry_id": entry.pk}).status_code, 302)
        self.assertTrue(Participant.objects.filter(pk=participant.pk).exists())

    def test_cancellation_only_deletes_originally_created_participant_after_reassignment(self):
        entries, _ = self.add()
        entry = entries[0]
        created_id = entry.participant_id
        original = Participant.objects.get(category=self.category, entry_code="1")
        entry.participant = original
        entry.save()
        self.assertEqual(self.client.post(self.url(), {"action": "cancel", "entry_id": entry.pk}).status_code, 302)
        self.assertTrue(Participant.objects.filter(pk=original.pk).exists())
        self.assertFalse(Participant.objects.filter(pk=created_id).exists())

    def test_cancel_failure_rolls_back_deleted_rows(self):
        entries, _ = self.add()
        before = self.snapshot()
        with patch("core.services.day_addition.Group.save", side_effect=RuntimeError("失敗")):
            with self.assertRaises(RuntimeError):
                self.client.post(self.url(), {"action": "cancel", "entry_id": entries[0].pk})
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(Group.objects.get(pk=self.groups[1].pk).planned_slot_count, 4)

    def test_add_revalidates_hidden_fields_and_confirmation(self):
        data = self.confirm(self.data([self.groups[0], self.groups[1]]))
        data["rows-1-player1_name"] = ""
        self.assertEqual(self.client.post(self.url(), data).status_code, 400)
        self.assertFalse(LeagueEntry.objects.filter(added_on_day=True).exists())
        data = self.data(); data["action"] = "add"
        self.assertEqual(self.client.post(self.url(), data).status_code, 400)
        self.assertFalse(LeagueEntry.objects.filter(added_on_day=True).exists())

    def test_cancel_leaves_gaps_and_rejects_another_stages_entry(self):
        entries, _ = self.add([self.groups[0], self.groups[1]])
        self.client.post(self.url(), {"action": "cancel", "entry_id": entries[0].pk})
        self.assertEqual(service.next_number(self.stage), 12)
        self.assertEqual(LeagueEntry.objects.get(pk=entries[1].pk).pair_code, "11")
        other = Stage.objects.create(category=self.category, name="別", stage_type="league")
        self.assertEqual(self.client.post(self.url(stage=other), {"action": "cancel", "entry_id": entries[1].pk}).status_code, 400)
        self.assertTrue(LeagueEntry.objects.filter(pk=entries[1].pk).exists())


    def test_add_confirms_once_and_cancel_keeps_confirmation(self):
        initial = Stage.objects.get(pk=self.stage.pk).draw_confirmed_at
        page = self.client.get(self.url())
        self.assertEqual("追加すると、このStageは組み合わせ確定になります。" in page.content.decode(), initial is None)
        data = self.confirm()
        page = self.client.post(self.url(), dict(data, action="back"))
        confirmation = self.client.post(self.url(), dict(data, action="confirm"))
        self.assertEqual("追加すると、このStageは組み合わせ確定になります。" in confirmation.content.decode(), initial is None)
        before = timezone.now()
        response = self.client.post(self.url(), data)
        confirmed = Stage.objects.get(pk=self.stage.pk).draw_confirmed_at
        self.assertIsNotNone(confirmed)
        if initial is None:
            self.assertGreaterEqual(confirmed, before)
            self.assertLessEqual(confirmed, timezone.now())
        else:
            self.assertEqual(confirmed, initial)
        done = self.client.get(response.url)
        self.assertEqual("このStageは組み合わせ確定にしました。" in done.content.decode(), initial is None)
        entries, response = self.add()
        self.assertEqual(Stage.objects.get(pk=self.stage.pk).draw_confirmed_at, confirmed)
        self.assertNotContains(self.client.get(response.url), "このStageは組み合わせ確定にしました。")
        service.cancel(self.stage, entries[-1].pk)
        self.assertEqual(Stage.objects.get(pk=self.stage.pk).draw_confirmed_at, confirmed)

    def test_move_preserves_other_rows_numbers_roster_and_allows_repeat_and_cancel(self):
        original = self.snapshot()
        entries, _ = self.add([self.groups[1], self.groups[1]])
        entry, remaining = entries
        created = list(RoundRobinMatch.objects.filter(pair1=entry).values_list("pk", flat=True)) + list(RoundRobinMatch.objects.filter(pair2=entry).values_list("pk", flat=True))
        for order, match_id in enumerate(created, 30):
            Schedule.objects.create(schedule_block=self.block, court=self.court, order=order, round_robin_match_id=match_id)
        before = self.snapshot()
        entry_before = LeagueEntry.objects.values().get(pk=entry.pk)
        page = self.client.get(self.url())
        page = self.client.get(self.url(), {"tab": "move"})
        self.assertContains(page, "移す先")
        self.assertEqual(list(page.context["groups"]), self.groups)
        response = self.execute_change({"action": "move", "entry_id": entry.pk, "group_id": self.groups[0].pk})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "移した先の試合の日程は未配置です。")
        entry.refresh_from_db()
        after_entry = LeagueEntry.objects.values().get(pk=entry.pk)
        for field, value in entry_before.items():
            if field not in ("group_id", "display_order"):
                self.assertEqual(after_entry[field], value, field)
        self.assertEqual(entry.group_id, self.groups[0].pk)
        self.assertEqual(entry.display_order, 4)
        self.assertEqual(self.snapshot()["Participant"], before["Participant"])
        self.assertFalse(RoundRobinMatch.objects.filter(pk__in=created).exists())
        self.assertFalse(Schedule.objects.filter(round_robin_match_id__in=created).exists())
        for model in (LeagueEntry, RoundRobinMatch, Schedule):
            expected = [row for row in before[model.__name__] if not (
                (model is LeagueEntry and row["id"] == entry.pk) or
                (model is RoundRobinMatch and row["id"] in created) or
                (model is Schedule and row["round_robin_match_id"] in created))]
            self.assertEqual(list(model.objects.filter(pk__in=[r["id"] for r in expected]).order_by("pk").values()), expected)
        matches = RoundRobinMatch.objects.filter(pair2=entry)
        self.assertEqual(matches.count(), 3)
        self.assertEqual(set(matches.values_list("match_games", flat=True)), {5})
        self.assertFalse(Schedule.objects.filter(round_robin_match__in=matches).exists())
        self.assertEqual(list(Group.objects.order_by("display_order").values_list("planned_slot_count", flat=True)), [4, 4, 3])
        remaining.refresh_from_db()
        self.assertEqual(remaining.display_order, 5)  # 元グループの隙間を詰めない。
        service.move(self.stage, entry.pk, self.groups[2].pk)
        service.cancel(self.stage, entry.pk)
        service.cancel(self.stage, remaining.pk)
        self.assertEqual(self.snapshot(), original)
        self.assertEqual(list(Group.objects.order_by("display_order").values_list("planned_slot_count", flat=True)), [3, 3, 3])

    def move_snapshot(self):
        return {**self.snapshot(), **{model.__name__: list(model.objects.order_by("pk").values()) for model in (Stage, Group)}}

    def test_invalid_moves_and_results_leave_everything_unchanged(self):
        entries, _ = self.add()
        entry = entries[0]
        other_stage = Stage.objects.create(category=self.category, name="別", stage_type="league")
        other_group = Group.objects.create(category=self.category, stage=other_stage, name="別")
        other_entry = LeagueEntry.objects.create(category=self.category, group=other_group, added_on_day=True)
        ordinary = self.groups[0].leagueentry_set.first()
        before = self.move_snapshot()
        for entry_id, group_id in ((ordinary.pk, self.groups[0].pk), (other_entry.pk, self.groups[0].pk),
                                   (entry.pk, other_group.pk), (entry.pk, entry.group_id),
                                   (entry.pk, 999999), (999999, self.groups[0].pk)):
            with self.subTest(entry=entry_id, group=group_id):
                with self.assertRaises(ValidationError):
                    service.move(self.stage, entry_id, group_id)
                self.assertEqual(self.move_snapshot(), before)
                self.assertEqual(self.client.post(self.url(), {"action": "move", "entry_id": entry_id, "group_id": group_id}).status_code, 400)
                self.assertEqual(self.move_snapshot(), before)
        self.assertEqual(self.client.post(self.url(), {"action": "move", "entry_id": "bad", "group_id": "bad"}).status_code, 400)
        self.assertEqual(self.move_snapshot(), before)
        RoundRobinMatch.objects.filter(group=self.groups[0]).update(pair1_games=0)
        before = self.move_snapshot()
        with self.assertRaises(ValidationError):
            service.move(self.stage, entry.pk, self.groups[0].pk)
        page = self.client.post(self.url(), {"action": "move", "entry_id": entry.pk, "group_id": self.groups[0].pk})
        self.assertEqual(page.status_code, 200)
        self.assertTrue(page.context["plan"]["blocking_reasons"])
        self.assertNotContains(page, '>実行する</button>')
        self.assertEqual(self.move_snapshot(), before)

    def test_move_null_counts_and_game_default_and_rollback(self):
        entries, _ = self.add()
        entry = entries[0]
        for group in self.groups[:2]:
            Group.objects.filter(pk=group.pk).update(planned_slot_count=None)
        before = self.move_snapshot()
        with patch("core.services.day_addition.RoundRobinMatch.objects.create", side_effect=RuntimeError("失敗")):
            with self.assertRaises(RuntimeError):
                service.move(self.stage, entry.pk, self.groups[0].pk)
        self.assertEqual(self.move_snapshot(), before)
        RoundRobinMatch.objects.all().delete()
        service.move(self.stage, entry.pk, self.groups[0].pk)
        self.assertEqual(list(Group.objects.order_by("display_order").values_list("planned_slot_count", flat=True)), [4, 3, 3])
        self.assertEqual(set(RoundRobinMatch.objects.values_list("match_games", flat=True)), {7})

    def test_move_can_leave_downstream_rank_reference_outside_group_size(self):
        from .models import AdvancementSource
        entries, _ = self.add()
        later = Stage.objects.create(category=self.category, name="後続", stage_type="league", advancement_source_stage=self.stage)
        group = Group.objects.create(category=self.category, stage=later, name="進出先")
        target = LeagueEntry.objects.create(category=self.category, group=group)
        source = AdvancementSource.objects.create(target_league_entry=target, source_type="league_rank",
            source_stage=self.stage, source_group=self.groups[1], source_rank=4)
        service.move(self.stage, entries[0].pk, self.groups[0].pk)
        source.refresh_from_db()
        self.assertEqual(source.source_rank, 4)
        self.assertEqual(source.source_group.leagueentry_set.count(), 3)


    def rank_reference(self, group, rank=4, kind="league"):
        later = Stage.objects.create(category=self.category, name=f"後続{kind}{Stage.objects.count()}",
            stage_type="tournament" if kind == "tournament" else "league",
            advancement_source_stage=self.stage)
        if kind == "tournament":
            bracket = TournamentBracket.objects.create(category=self.category, stage=later, name="決勝")
            target = TournamentEntry.objects.create(bracket=bracket, pair_code="1", display_order=1)
            opponent = TournamentEntry.objects.create(bracket=bracket, pair_code="2", display_order=2)
            TournamentMatch.objects.create(bracket=bracket, round_number=1, match_number=1,
                match_code="F1", pair1=target, pair2=opponent)
            target_field = {"target_tournament_entry": target}
            url = reverse("tournament_pair_maintenance", args=[self.tournament.code, bracket.pk])
        else:
            target_group = Group.objects.create(category=self.category, stage=later, name="決勝")
            target = LeagueEntry.objects.create(category=self.category, group=target_group, pair_code="1")
            target_field = {"target_league_entry": target}
            url = reverse("stage_pair_maintenance", args=[self.category.pk, later.pk])
        source = AdvancementSource.objects.create(**target_field, source_type="league_rank",
            source_stage=self.stage, source_group=group, source_rank=rank)
        return source, url

    def referee_reference(self, group, rank=4):
        schedule = Schedule.objects.order_by("pk").first()
        schedule.referee_source_type = "league_rank"
        schedule.referee_source_stage = self.stage
        schedule.referee_source_group = group
        schedule.referee_source_rank = rank
        schedule.save()
        return schedule, reverse("schedule_block_detail", args=[self.tournament.code, self.block.pk])

    def check_rank_warning(self, action):
        entries, _ = self.add()
        entry = entries[0]
        sources_and_urls = [self.rank_reference(entry.group, kind=kind) for kind in ("league", "tournament")]
        referee, referee_url = self.referee_reference(entry.group)
        page = self.client.get(self.url())
        row = list(page.context["additions"])[0]
        for text in (row.move_rank_warning, row.cancel_rank_warning):
            self.assertIn("Bの出場できる組は3組になります", text)
            self.assertIn("『B－4位』を使っていますが、この順位には出場できる組が入りません。", text)
            self.assertIn("後続league", text)
            self.assertIn("後続tournament", text)
            self.assertIn("進行表の審判の指定", text)
        move_page = self.client.get(self.url(), {'tab': 'move'})
        self.assertContains(move_page, 'data-rank-warning="この組を移すと、')
        self.assertContains(page, 'data-rank-warning="この組を取り消すと、')
        response = self.execute_or_cancel(action, entry.pk)
        self.assertEqual(response.status_code, 200)
        notices = list(response.context["messages"])
        self.assertEqual([m.level for m in notices], [SUCCESS, WARNING, WARNING, WARNING])
        for message, (_, url) in zip(notices[1:], sources_and_urls + [(referee, referee_url)]):
            self.assertIn("Bの出場できる組は3組になりました", str(message))
            self.assertIn("『B－4位』を使っていますが、この順位には出場できる組が入りません。", str(message))
            self.assertIn(f'href="{url}"', str(message))
            self.assertContains(response, f'href="{url}"')
            self.assertEqual(self.client.get(url).status_code, 200)
        for source, _ in sources_and_urls:
            source.refresh_from_db()
            self.assertEqual((source.source_group_id, source.source_rank), (self.groups[1].pk, 4))
            self.assertIsNone(source.target_entry.participant_id)
        referee.refresh_from_db()
        self.assertEqual((referee.referee_source_group_id, referee.referee_source_rank), (self.groups[1].pk, 4))
        self.assertEqual(Group.objects.get(pk=self.groups[1].pk).leagueentry_set.count(), 3)
        for name, args in [("category_stage_overview", [self.category.pk]),
                           ("schedule_view", [self.tournament.code]),
                           ("advancement_source_list", [self.tournament.code])]:
            with self.subTest(page=name):
                self.assertEqual(self.client.get(reverse(name, args=args)).status_code, 200)

    def test_first_place_warnings_match_advancement_source_label(self):
        from .views.day_addition import rank_warnings
        source, _ = self.rank_reference(self.groups[0], rank=1)
        self.referee_reference(self.groups[0], rank=1)
        impact = service.removal_rank_impact(self.groups[0], after=0)
        for completed in (False, True):
            warnings = rank_warnings(impact, "move", completed=completed)
            self.assertEqual(len(warnings), 2)
            for warning in warnings:
                self.assertIn('『A－1位』', warning["text"])
                self.assertIn(f'『{source.label}』', warning["text"])
                self.assertNotIn('Aグループ', warning["text"])

    def test_move_warns_before_and_after_and_keeps_all_rank_references(self):
        self.check_rank_warning("move")

    def test_cancel_warns_before_and_after_and_keeps_all_rank_references(self):
        self.check_rank_warning("cancel")

    def check_no_rank_warning(self, action, with_references=True):
        entries, _ = self.add()
        if with_references:
            # 元グループの残る順位と、増える移動先の範囲外順位は注意対象外。
            self.rank_reference(self.groups[1], rank=3)
            self.rank_reference(self.groups[0], rank=4, kind="tournament")
            self.referee_reference(self.groups[1], rank=3)
            Schedule.objects.filter(pk=Schedule.objects.order_by("pk").last().pk).update(
                referee_source_type="league_rank", referee_source_stage=self.stage,
                referee_source_group=self.groups[0], referee_source_rank=4)
        page = self.client.get(self.url())
        row = list(page.context["additions"])[0]
        self.assertEqual((row.move_rank_warning, row.cancel_rank_warning), ("", ""))
        response = self.execute_or_cancel(action, entries[0].pk)
        self.assertEqual(response.status_code, 200)
        self.assertEqual([m.level for m in response.context["messages"]], [SUCCESS])

    def test_move_ignores_references_within_active_count(self):
        self.check_no_rank_warning("move")

    def test_cancel_ignores_retained_rank_and_other_group_references(self):
        self.check_no_rank_warning("cancel")

    def test_move_without_references_has_no_warning(self):
        self.check_no_rank_warning("move", with_references=False)

    def test_cancel_without_references_has_no_warning(self):
        self.check_no_rank_warning("cancel", with_references=False)

    def test_warning_uses_actual_entry_count_when_planned_count_is_null(self):
        entries, _ = self.add()
        self.rank_reference(self.groups[1])
        Group.objects.filter(pk=self.groups[1].pk).update(planned_slot_count=None)
        entries[0].group.refresh_from_db()
        self.assertEqual(service.removal_rank_impact(entries[0].group)["after"], 3)

    def test_warning_text_and_link_escape_names(self):
        entries, _ = self.add()
        source, _ = self.rank_reference(self.groups[1])
        later = source.target_entry.group.stage
        later.name = '<script>alert("x")</script>'
        later.save()
        response = self.client.post(self.url(), {"action": "cancel", "entry_id": entries[0].pk}, follow=True)
        self.assertNotContains(response, '<script>alert("x")</script>')
        self.assertContains(response, '&lt;script&gt;')

    def test_original_entry_move_uses_new_keys_and_captures_deleted_schedule(self):
        self.confirm_draw()
        from .models import DayChangeRecord, GroupRanking
        from .match_keys import match_key_sequence
        entry = self.groups[2].leagueentry_set.last()
        old_matches = list(service.entry_matches([entry]))
        old_keys = {m.match_key for m in old_matches}
        maximum = max(match_key_sequence(m.match_key) for m in RoundRobinMatch.objects.all())
        expected = service.discarded_rows(old_matches)
        before = self.move_snapshot()
        plan = service.move_preview(self.stage, entry.pk, self.groups[0].pk)
        self.assertEqual(self.move_snapshot(), before)
        self.assertEqual((plan['discarded_match_count'], plan['new_match_count']), (2, 3))
        self.assertEqual(plan['discarded_matches'], expected)
        self.assertEqual([(r['before'], r['after']) for r in plan['groups']], [(3, 2), (3, 4)])
        moved = service.move(self.stage, entry.pk, self.groups[0].pk)
        self.assertEqual(moved.pair_code, entry.pair_code)
        self.assertFalse(moved.added_on_day)
        self.assertEqual(DayChangeRecord.objects.count(), 1)
        record = moved.day_change_record
        self.assertEqual(record.action, 'move')
        self.assertEqual(list(record.discarded_matches.values(*expected[0].keys())), expected)
        self.assertTrue(all(row['schedule_block_name'] == '午前' and row['court_name'] == '1' and row['order'] is not None for row in expected))
        new_matches = list(service.entry_matches([moved]))
        self.assertTrue(all(match_key_sequence(m.match_key) > maximum for m in new_matches))
        self.assertTrue(old_keys.isdisjoint(m.match_key for m in new_matches))
        self.assertEqual(record.new_matches.count(), 3)
        self.assertFalse(Schedule.objects.filter(round_robin_match__in=new_matches).exists())
        self.assertFalse(GroupRanking.objects.filter(group=self.groups[2], pair=moved).exists())
        text = record.summary
        entry.participant.player1_name = '変更後'
        entry.participant.save()
        self.groups[2].name = '変更後'
        self.groups[2].save()
        record.refresh_from_db()
        self.assertEqual(record.summary, text)
        self.assertNotIn('変更後', record.entries.first().pair_name)
        self.assertEqual(record.entries.first().from_group_name, 'C')
        service.move(self.stage, moved.pk, self.groups[1].pk)
        self.assertFalse(record.new_matches.exclude(round_robin_match=None).exists())
        self.assertTrue(all(row.match_key for row in record.new_matches.all()))

    def test_retired_incoming_loses_even_against_retired_opponent(self):
        self.confirm_draw()
        from .services.operations import retire_league_entry
        entry = self.groups[0].leagueentry_set.first()
        opponent = self.groups[1].leagueentry_set.first()
        retire_league_entry(entry)
        retire_league_entry(opponent)
        moved = service.move(self.stage, entry.pk, self.groups[1].pk)
        for match in service.entry_matches([moved]):
            self.assertEqual(match.result_type, RoundRobinMatch.RESULT_RETIREMENT)
            self.assertTrue(match.completed)
            self.assertEqual(match.loser().pk, entry.pk)
            self.assertEqual((match.pair1_games, match.pair2_games), (match.winning_games(), 0))
        self.assertTrue(all(row.filled_by_retirement for row in moved.day_change_record.new_matches.all()))

    def test_active_incoming_beats_retired_opponent_only(self):
        self.confirm_draw()
        from .services.operations import retire_league_entry
        entry = self.groups[0].leagueentry_set.first()
        opponent = self.groups[1].leagueentry_set.first()
        retire_league_entry(opponent)
        moved = service.move(self.stage, entry.pk, self.groups[1].pk)
        matches = list(service.entry_matches([moved]))
        self.assertEqual(sum(m.completed for m in matches), 1)
        match = next(m for m in matches if m.completed)
        self.assertEqual(match.loser().pk, opponent.pk)
        self.assertEqual((match.pair1_games, match.pair2_games), (0, match.winning_games()))

    def test_rankings_recomputed_in_both_groups_and_single_entry_ranked_first(self):
        self.confirm_draw()
        from .models import GroupRanking
        from .services.operations import retire_league_entry
        a = list(self.groups[0].leagueentry_set.all())
        b = list(self.groups[1].leagueentry_set.all())
        service.move(self.stage, a[0].pk, self.groups[2].pk)
        retire_league_entry(b[0])
        retire_league_entry(b[1])
        service.move(self.stage, a[1].pk, self.groups[1].pk)
        self.assertEqual(GroupRanking.objects.get(group=self.groups[0], pair=a[2]).rank, 1)
        # Bは未消化試合があるため、既存の確定順位も外れる。
        self.assertIsNone(GroupRanking.objects.get(group=self.groups[1], pair=b[2]).rank)

    def test_warnings_use_active_counts_in_both_groups_and_referees(self):
        self.confirm_draw()
        from .services.operations import retire_league_entry
        a = list(self.groups[0].leagueentry_set.all())
        retire_league_entry(a[0]); retire_league_entry(a[1])
        self.rank_reference(self.groups[0], rank=1)
        self.rank_reference(self.groups[0], rank=2, kind='tournament')
        self.referee_reference(self.groups[0], rank=1)
        plan = service.move_preview(self.stage, a[2].pk, self.groups[1].pk)
        impact = plan['warnings'][0]
        self.assertEqual(impact['after'], 0)
        self.assertEqual(sorted(ref['rank'] for ref in impact['references']), [1, 1, 2])
        moved = service.move(self.stage, a[2].pk, self.groups[1].pk)
        self.assertEqual(moved.day_change_warnings, plan['warnings'])
        # リタイアした組が入る先の、出場できる組数を超える参照も警告。
        self.rank_reference(self.groups[2], rank=4)
        destination_plan = service.move_preview(self.stage, a[0].pk, self.groups[2].pk)
        self.assertTrue(any(w['group_name'] == 'C' and w['after'] == 3 for w in destination_plan['warnings']))

    def test_other_group_results_allow_add_cancel_and_move(self):
        RoundRobinMatch.objects.filter(group=self.groups[2]).update(pair1_games=0)
        entries, _ = self.add()
        service.cancel(self.stage, entries[0].pk)
        entry = self.groups[0].leagueentry_set.first()
        service.move(self.stage, entry.pk, self.groups[1].pk)

    def test_real_results_block_source_destination_and_recheck_after_preview(self):
        self.confirm_draw()
        entry = self.groups[0].leagueentry_set.first()
        for group in self.groups[:2]:
            for field in ('completed', 'pair1_games', 'pair2_games'):
                with self.subTest(group=group, field=field):
                    match = RoundRobinMatch.objects.filter(group=group).first()
                    setattr(match, field, True if field == 'completed' else 0)
                    match.save()
                    plan = service.move_preview(self.stage, entry.pk, self.groups[1].pk)
                    self.assertIn(group.name, plan['blocking_reasons'][0])
                    with self.assertRaisesMessage(ValidationError, group.name):
                        service.move(self.stage, entry.pk, self.groups[1].pk)
                    setattr(match, field, False if field == 'completed' else None)
                    match.save()
        data = self.confirm()
        RoundRobinMatch.objects.filter(group=self.groups[1]).update(pair2_games=0)
        self.assertEqual(self.client.post(self.url(), data).status_code, 400)

    def test_retirement_only_results_allow_add_and_cancel(self):
        from .services.operations import retire_league_entry
        retire_league_entry(self.groups[1].leagueentry_set.first())
        self.assertFalse(service.group_has_real_results(self.groups[1]))
        entries, _ = self.add()
        service.cancel(self.stage, entries[0].pk)

    def test_swap_final_pairs_counts_record_backup_and_preview(self):
        self.confirm_draw()
        from .models import DayChangeRecord, TournamentBackup
        a = self.groups[0].leagueentry_set.first()
        b = self.groups[1].leagueentry_set.first()
        old_keys = {m.match_key for m in service.entry_matches([a, b])}
        self.rank_reference(self.groups[0], rank=4)
        self.rank_reference(self.groups[1], rank=4)
        plan = service.swap_preview(self.stage, a.pk, b.pk)
        self.assertEqual((plan['discarded_match_count'], plan['new_match_count']), (4, 4))
        self.assertEqual(len(plan['warnings']), 2)
        with patch('core.services.day_addition.auto_apply_stage_advancements_if_ready') as apply:
            result = service.swap(self.stage, a.pk, b.pk)
            apply.assert_called_once_with(self.stage)
        a.refresh_from_db(); b.refresh_from_db()
        self.assertEqual((a.group_id, b.group_id), (self.groups[1].pk, self.groups[0].pk))
        self.assertEqual(list(Group.objects.filter(stage=self.stage).order_by('pk').values_list('planned_slot_count', flat=True)), [3, 3, 3])
        self.assertEqual(DayChangeRecord.objects.count(), 1)
        self.assertEqual(TournamentBackup.objects.count(), 1)
        record = result['record']
        self.assertEqual((record.action, record.entries.count(), record.new_matches.count(), record.discarded_matches.count()), ('swap', 2, 4, 4))
        self.assertEqual(result['warnings'], plan['warnings'])
        for group in self.groups:
            entries = list(group.leagueentry_set.all())
            matches = list(RoundRobinMatch.objects.filter(group=group))
            self.assertEqual(len(matches), 3)
            self.assertEqual({frozenset((m.pair1_id, m.pair2_id)) for m in matches},
                             {frozenset((x.pk, y.pk)) for x, y in combinations(entries, 2)})
        self.assertTrue(old_keys.isdisjoint(row.match_key for row in record.new_matches.all()))

    def test_swap_validation_and_atomic_rollback(self):
        self.confirm_draw()
        from .models import DayChangeRecord, TournamentBackup
        a, same = list(self.groups[0].leagueentry_set.all())[:2]
        b = self.groups[1].leagueentry_set.first()
        with self.assertRaises(ValidationError):
            service.swap(self.stage, a.pk, same.pk)
        before = self.move_snapshot()
        original = service.create_match
        count = 0
        def fail_second(*args):
            nonlocal count
            count += 1
            if count == 2:
                raise RuntimeError('途中の失敗')
            return original(*args)
        with patch('core.services.day_addition.create_match', side_effect=fail_second):
            with self.assertRaises(RuntimeError):
                service.swap(self.stage, a.pk, b.pk)
        self.assertEqual(self.move_snapshot(), before)
        self.assertEqual((DayChangeRecord.objects.count(), TournamentBackup.objects.count()), (0, 0))

    def test_duplicate_codes_validated_in_final_state(self):
        self.confirm_draw()
        a = self.groups[0].leagueentry_set.first()
        b, other = list(self.groups[1].leagueentry_set.all())[:2]
        # 旧データ等でStage内の重複が存在する場合も、グループ単位で判定する。
        LeagueEntry.objects.filter(pk=other.pk).update(pair_code=a.pair_code)
        with self.assertRaises(ValidationError):
            service.move(self.stage, a.pk, self.groups[1].pk)
        with self.assertRaises(ValidationError):
            service.swap(self.stage, a.pk, b.pk)
        result = service.swap(self.stage, a.pk, other.pk)
        self.assertEqual([e.pair_code for e in result['entries']], [a.pair_code, a.pair_code])

    def test_add_cancel_records_unassigned_and_survive_target_deletion(self):
        from .models import DayChangeRecord
        entries, _ = self.add([self.groups[0], self.groups[0]])
        added = DayChangeRecord.objects.get(action='add')
        self.assertEqual((added.entries.count(), added.new_matches.count()), (2, 7))
        self.assertIn(' を Aに追加', added.summary)
        self.assertNotIn('グループ', added.summary)
        entry = entries[0]
        expected = service.discarded_rows(service.entry_matches([entry]))
        impact = service.cancel(self.stage, entry.pk)
        record = impact['record']
        self.assertEqual(record.action, 'cancel')
        self.assertIn(' を Aから取り消し', record.summary)
        self.assertEqual(list(record.discarded_matches.values(*expected[0].keys())), expected)
        self.assertTrue(all(row.order is None and row.court_name == '' and row.schedule_block_name == '' for row in record.discarded_matches.all()))
        self.assertIsNone(record.entries.first().entry_id)
        self.groups[0].delete()
        self.assertEqual(record.entries.first().from_group_name, 'A')
        self.assertIsNone(record.entries.first().from_group_id)
        self.assertEqual(record.discarded_matches.count(), len(expected))

    def test_release_confirmation_rejected_only_when_record_exists(self):
        from .services.day_change_session import finish
        finish(self.tournament, None)
        from .models import DayChangeRecord
        url = reverse('set_stage_draw_confirmation', args=[self.tournament.code, self.category.pk, self.stage.pk])
        self.stage.draw_confirmed_at = timezone.now()
        self.stage.save()
        confirmed = self.stage.draw_confirmed_at
        self.assertFalse(service.stage_has_day_changes(self.stage))
        self.assertEqual(self.client.post(url, {'action': 'release'}).status_code, 302)
        self.stage.refresh_from_db()
        self.assertIsNone(self.stage.draw_confirmed_at)
        self.stage.draw_confirmed_at = confirmed
        self.stage.save()
        DayChangeRecord.objects.create(stage=self.stage, action='move', summary='記録')
        response = self.client.post(url, {'action': 'release'}, follow=True)
        self.assertContains(response, '当日の変更をしたStageは、組み合わせの確定を解除できません。')
        self.stage.refresh_from_db()
        self.assertEqual(self.stage.draw_confirmed_at, confirmed)

    def test_swap_retired_pair_and_active_pair_fills_only_retirement_matches(self):
        self.confirm_draw()
        from .services.operations import retire_league_entry
        retired = self.groups[0].leagueentry_set.first()
        active, retired_opponent = list(self.groups[1].leagueentry_set.all())[:2]
        retire_league_entry(retired)
        retire_league_entry(retired_opponent)
        result = service.swap(self.stage, retired.pk, active.pk)
        for match in service.entry_matches([result['entries'][0]]):
            self.assertTrue(match.completed)
            self.assertEqual(match.loser().pk, retired.pk)
        for match in service.entry_matches([result['entries'][1]]):
            self.assertFalse(match.completed)
        self.assertEqual(result['record'].new_matches.filter(filled_by_retirement=True).count(), 2)

    def test_records_round_trip_through_tournament_backup(self):
        self.confirm_draw()
        from .models import DayChangeRecord, DayChangeEntry, DayChangeDiscardedMatch, DayChangeNewMatch
        from .services.backups import create_tournament_backup, restore_tournament_backup
        entry = self.groups[0].leagueentry_set.first()
        moved = service.move(self.stage, entry.pk, self.groups[1].pk)
        record_id = moved.day_change_record.pk
        models = (DayChangeRecord, DayChangeEntry, DayChangeDiscardedMatch, DayChangeNewMatch)
        before = {m: list(m.objects.order_by('pk').values()) for m in models}
        backup = create_tournament_backup(self.tournament, label='記録保存')
        service.move(self.stage, entry.pk, self.groups[2].pk)
        restore_tournament_backup(backup)
        self.assertTrue(DayChangeRecord.objects.filter(pk=record_id).exists())
        self.assertEqual({m: list(m.objects.order_by('pk').values()) for m in models}, before)


    def confirm_draw(self):
        self.stage.draw_confirmed_at = timezone.now()
        self.stage.save(update_fields=["draw_confirmed_at"])

    def execute_change(self, data):
        response = self.client.get(self.url("day_addition_change_confirm"), data)
        self.assertEqual(response.status_code, 200)
        return self.client.post(self.url("day_addition_change_confirm"),
            {**data, "execute": "1", "confirmation": response.context["confirmation"]}, follow=True)

    def execute_or_cancel(self, action, entry_id):
        data = {"action": action, "entry_id": entry_id, "group_id": self.groups[0].pk}
        return self.execute_change(data) if action == "move" else self.client.post(self.url(), data, follow=True)

    def test_unconfirmed_move_swap_and_previews_block_without_writes(self):
        self.stage.draw_confirmed_at = None
        self.stage.save(update_fields=["draw_confirmed_at"])
        a = self.groups[0].leagueentry_set.first()
        b = self.groups[1].leagueentry_set.first()
        before = self.move_snapshot()
        for plan in (service.move_preview(self.stage, a.pk, b.group_id), service.swap_preview(self.stage, a.pk, b.pk)):
            self.assertIn(service.DRAW_REQUIRED_REASON, plan["blocking_reasons"])
        for operation, args in ((service.move, (a.pk, b.group_id)), (service.swap, (a.pk, b.pk))):
            with self.assertRaisesMessage(ValidationError, service.DRAW_REQUIRED_REASON):
                operation(self.stage, *args)
        self.assertEqual(self.move_snapshot(), before)
        page = self.client.get(self.url())
        page = self.client.get(self.url(), {"tab": "move"})
        self.assertContains(page, service.DRAW_REQUIRED_REASON)
        self.assertContains(page, reverse("stage_pair_maintenance", args=[self.category.pk, self.stage.pk]))
        self.assertNotContains(page, 'class="day-swap-choice"')
        self.assertNotContains(page, '>移す</button>')
        page = self.client.get(self.url("day_addition_change_confirm"), {"entry_id": a.pk, "group_id": b.group_id})
        self.assertNotContains(page, '>実行する</button>')

    def test_group_list_original_retired_added_and_locked(self):
        from .services.operations import retire_league_entry
        entries, _ = self.add()
        retire_league_entry(self.groups[0].leagueentry_set.first())
        RoundRobinMatch.objects.filter(group=self.groups[2]).update(pair1_games=0)
        page = self.client.get(self.url())
        page = self.client.get(self.url(), {"tab": "move"})
        self.assertContains(page, f'<option value="{self.groups[1].pk}">B</option>', html=True)
        self.assertContains(page, "リタイア")
        self.assertContains(page, "当日追加")
        for entry in LeagueEntry.objects.filter(group__stage=self.stage):
            self.assertContains(page, entry.display_name)
        self.assertContains(page, "このリーグには結果が入っているため、移す・入れ替えはできません。")
        group = page.context["groups"][2]
        self.assertTrue(group.move_locked)
        for entry in group.day_entries:
            self.assertContains(page, f'data-number="{entry.pair_code}" aria-label="{entry.pair_code}番を入れ替えに選ぶ" disabled')

    def test_move_and_swap_confirm_execute_and_record(self):
        self.confirm_draw()
        for action in ("move", "swap"):
            a = self.groups[0].leagueentry_set.first()
            b = self.groups[1].leagueentry_set.first()
            data = {"action": action, "entry_id": [a.pk, b.pk]} if action == "swap" else {"action": action, "entry_id": a.pk, "group_id": b.group_id}
            page = self.client.get(self.url("day_addition_change_confirm"), data)
            self.assertContains(page, '<h3>A</h3>', html=True)
            self.assertContains(page, '<h3>B</h3>', html=True)
            self.assertContains(page, '<strong>A → B</strong> へ移します。')
            self.assertNotContains(page, 'Aグループ')
            self.assertNotContains(page, 'Bグループ')
            self.assertContains(page, "出場できる組")
            self.assertContains(page, "捨てるスコアシート")
            before = self.move_snapshot()
            # A legacy POST must show a confirmation without executing.
            self.client.post(self.url(), data)
            self.assertEqual(self.move_snapshot(), before)
            response = self.execute_change(data)
            self.assertTemplateUsed(response, "core/day_change_record.html")
            record = response.context["record"]
            self.assertEqual(record.action, action)
            self.assertIn(f'{a.pair_code}番 {a.display_name} を A → B', record.summary)
            self.assertNotIn('グループ', record.summary)
            for match in list(record.discarded_matches.all()) + list(record.new_matches.all()):
                self.assertContains(response, match.match_key)
            self.assertContains(response, "□")
            self.assertContains(response, "未配置")
            self.assertContains(response, "window.print()")

    def test_invalid_swap_selections_and_foreign_targets(self):
        self.confirm_draw()
        a, b, c = list(self.groups[0].leagueentry_set.all())
        before = self.move_snapshot()
        for ids in ([a.pk], [a.pk, b.pk], [a.pk, b.pk, c.pk]):
            page = self.client.post(self.url("day_addition_change_confirm"), {"action": "swap", "entry_id": ids, "execute": "1"})
            self.assertEqual(page.status_code, 400)
            self.assertNotContains(page, '>実行する</button>', status_code=400)
        self.assertEqual(self.move_snapshot(), before)

    def test_stale_move_and_swap_confirmation_rejected_and_refreshed(self):
        self.confirm_draw()
        a, other = list(self.groups[0].leagueentry_set.all())[:2]
        b = self.groups[1].leagueentry_set.first()
        for action in ("move", "swap"):
            data = {"action": action, "entry_id": [a.pk, b.pk]} if action == "swap" else {"action": action, "entry_id": a.pk, "group_id": b.group_id}
            page = self.client.get(self.url("day_addition_change_confirm"), data)
            token = page.context["confirmation"]
            other.refresh_from_db()
            destination = self.groups[2] if other.group_id != self.groups[2].pk else self.groups[0]
            service.move(self.stage, other.pk, destination.pk)
            before = self.move_snapshot()
            response = self.client.post(self.url("day_addition_change_confirm"), {**data, "execute": "1", "confirmation": token})
            self.assertContains(response, "内容が変わりました。もう一度確認してください。", status_code=400)
            self.assertEqual(self.move_snapshot(), before)
            self.assertNotEqual(token, response.context["confirmation"])

    def test_record_scope_unplaced_saved_text_and_add_cancel(self):
        from .models import DayChangeRecord
        entries, _ = self.add()
        record = entries[0].day_change_record if hasattr(entries[0], "day_change_record") else DayChangeRecord.objects.get(action="add")
        def record_url(record_id):
            return reverse("day_addition_record", args=[self.tournament.code, self.category.pk, self.stage.pk, record_id])
        page = self.client.get(record_url(record.pk))
        self.assertContains(page, "ありません")
        self.assertContains(page, "未配置")
        legacy_summary = "追加選手 を Bグループに追加"
        DayChangeRecord.objects.filter(pk=record.pk).update(summary=legacy_summary)
        self.assertContains(self.client.get(record_url(record.pk)), legacy_summary)
        self.assertContains(self.client.get(self.url()), legacy_summary)
        record.refresh_from_db()
        self.assertEqual(record.summary, legacy_summary)
        original_name = record.new_matches.first().pair2_name
        participant = entries[0].participant
        participant.player1_name = "変更した名前"
        participant.save()
        self.assertContains(self.client.get(record_url(record.pk)), original_name)
        canceled = service.cancel(self.stage, entries[0].pk)["record"]
        page = self.client.get(record_url(canceled.pk))
        self.assertContains(page, '<td colspan="3">未配置</td>', html=True)
        self.assertContains(page, "ありません")
        other_stage = Stage.objects.create(category=self.category, name="別Stage", stage_type="league")
        foreign = DayChangeRecord.objects.create(stage=other_stage, action="move", summary="別Stage")
        self.assertEqual(self.client.get(record_url(foreign.pk)).status_code, 404)
        foreign_tournament = Tournament.objects.create(code="FOREIGN", name="別大会")
        foreign_category = Category.objects.create(tournament=foreign_tournament, name="別")
        foreign_stage = Stage.objects.create(category=foreign_category, name="別", stage_type="league")
        foreign = DayChangeRecord.objects.create(stage=foreign_stage, action="add", summary="別大会")
        self.assertEqual(self.client.get(record_url(foreign.pk)).status_code, 404)

    def test_release_button_disabled_only_with_records_on_both_pages(self):
        from .models import DayChangeRecord
        self.confirm_draw()
        urls = [reverse("category_stage_management", args=[self.tournament.code, self.category.pk]),
                reverse("edit_stage", args=[self.tournament.code, self.category.pk, self.stage.pk])]
        for url in urls:
            page = self.client.get(url)
            self.assertContains(page, 'value="release" >')
            self.assertNotContains(page, "当日の追加・組み替えをしたため、確定は解除できません。戻すときは、当日の変更中に「すべて取りやめる」を使います。")
        DayChangeRecord.objects.create(stage=self.stage, action="move", summary="記録")
        for url in urls:
            page = self.client.get(url)
            self.assertContains(page, 'value="release" disabled>')
            self.assertContains(page, "当日の追加・組み替えをしたため、確定は解除できません。戻すときは、当日の変更中に「すべて取りやめる」を使います。")


    def test_tampered_confirmation_and_target_do_not_execute(self):
        self.confirm_draw()
        a = self.groups[0].leagueentry_set.first()
        data = {"action": "move", "entry_id": a.pk, "group_id": self.groups[1].pk}
        page = self.client.get(self.url("day_addition_change_confirm"), data)
        token = page.context["confirmation"]
        before = self.move_snapshot()
        for changed in ({"confirmation": "tampered"}, {"group_id": self.groups[2].pk}):
            response = self.client.post(self.url("day_addition_change_confirm"),
                {**data, "execute": "1", "confirmation": token, **changed})
            self.assertContains(response, "内容が変わりました。もう一度確認してください。", status_code=400)
            self.assertEqual(self.move_snapshot(), before)

    def test_confirmation_rechecks_schedule_retirement_and_real_results(self):
        self.confirm_draw()
        a = self.groups[0].leagueentry_set.first()
        data = {"action": "move", "entry_id": a.pk, "group_id": self.groups[1].pk}
        for change in ("schedule", "retirement", "result"):
            page = self.client.get(self.url("day_addition_change_confirm"), data)
            if change == "schedule":
                schedule = Schedule.objects.filter(round_robin_match__pair1=a).first()
                schedule.order = 90
                schedule.save(update_fields=["order"])
            elif change == "retirement":
                LeagueEntry.objects.filter(pk=a.pk).update(retired=True)
            else:
                RoundRobinMatch.objects.filter(group=self.groups[1]).update(pair1_games=0)
            before = self.move_snapshot()
            response = self.client.post(self.url("day_addition_change_confirm"),
                {**data, "execute": "1", "confirmation": page.context["confirmation"]})
            self.assertEqual(response.status_code, 400)
            self.assertEqual(self.move_snapshot(), before)
            if change == "result":
                self.assertNotContains(response, '>実行する</button>', status_code=400)


    def test_tabs_and_post_errors(self):
        for tab, active in ((None, "add"), ("invalid", "add"), ("add", "add"), ("move", "move")):
            page = self.client.get(self.url(), {} if tab is None else {"tab": tab})
            self.assertEqual(page.context["active_tab"], active)
            self.assertContains(page, f'href="?tab={active}" aria-current="page"')
            if active == "add":
                self.assertContains(page, 'id="day-addition-form"')
                self.assertNotContains(page, '<h3>リーグの一覧</h3>')
                self.assertNotContains(page, 'class="day-group-move-form"')
            else:
                self.assertNotContains(page, 'id="day-addition-form"')
                self.assertNotContains(page, 'class="day-addition-cancel-form"')
                self.assertContains(page, '<h3>リーグの一覧</h3>')
        for data in ({"action": "confirm"}, {"action": "cancel", "entry_id": "invalid"}):
            page = self.client.post(self.url() + "?tab=move", data)
            self.assertEqual(page.status_code, 400)
            self.assertEqual(page.context["active_tab"], "add")
            self.assertContains(page, 'id="pane-add"', status_code=400)

    def test_organization_copy_preview_and_save(self):
        from .constants import PARTICIPANT_ORGANIZATION_INPUT_CODES
        for name, explicit in (("相方", ""), ("相方", "別の所属"), ("", "")):
            with self.subTest(name=name, explicit=explicit):
                data = self.data()
                data["rows-0-player2_name"] = name
                for code in PARTICIPANT_ORGANIZATION_INPUT_CODES:
                    data[f"rows-0-player1_{code}"] = f"所属-{code}"
                    data[f"rows-0-player2_{code}"] = explicit
                page = self.client.post(self.url(), data)
                self.assertEqual(page.status_code, 200)
                values = service.addition_organization_values(page.context["formset"].forms[0])
                for code in PARTICIPANT_ORGANIZATION_INPUT_CODES:
                    expected = explicit or (f"所属-{code}" if name else "")
                    self.assertEqual(values["player2"][code], expected)
                    if expected:
                        label = "所属" if code == "org1" else "所属の短縮名"
                        self.assertContains(page, f"選手2 {label}: {expected}")
                data.update(action="add", confirmation=page.context["confirmation"])
                self.assertEqual(self.client.post(self.url(), data).status_code, 302)
                participant = Participant.objects.filter(category=self.category).order_by("-pk").first()
                from .services.participants import participant_organization_initials
                self.assertEqual(participant_organization_initials(participant)["player2"], values["player2"])

    def test_records_totals_order_and_empty(self):
        from datetime import timedelta
        from .models import DayChangeRecord, DayChangeDiscardedMatch
        page = self.client.get(self.url())
        self.assertContains(page, "記録はありません。")
        self.assertContains(page, "捨てるシートはありません。")
        self.assertNotContains(page, "まとめて一覧・印刷")
        zero = DayChangeRecord.objects.create(stage=self.stage, action="add", summary="枚数ゼロ")
        page = self.client.get(self.url())
        self.assertContains(page, "枚数ゼロ")
        self.assertNotContains(page, "この操作で捨てるシート:")
        self.assertNotContains(page, "記録はありません。")
        old = timezone.now() - timedelta(days=2)
        DayChangeRecord.objects.filter(pk=zero.pk).update(created_at=old)
        for action, count in (("move", 2), ("swap", 3)):
            rec = DayChangeRecord.objects.create(stage=self.stage, action=action, summary=f"記録-{action}")
            for index in range(count):
                DayChangeDiscardedMatch.objects.create(record=rec, match_key=f"{action}{index}",
                    pair1_code="1", pair1_name="甲", pair2_code="2", pair2_name="乙")
        page = self.client.get(self.url())
        self.assertContains(page, "捨てるシートは全部で 5 枚です。")
        for count in (2, 3):
            self.assertContains(page, f"この操作で捨てるシート: {count}枚")
        self.assertEqual([r.action for r in page.context["records"]], ["swap", "move", "add"])
        self.assertContains(page, timezone.localtime(old).strftime("%m/%d %H:%M"))
        self.assertContains(page, timezone.localtime(rec.created_at).strftime("%H:%M"))

    def test_return_links_for_all_actions_and_invalid_confirmation(self):
        from .models import DayChangeRecord
        for action in ("add", "cancel", "move", "swap"):
            rec = DayChangeRecord.objects.create(stage=self.stage, action=action, summary=action)
            page = self.client.get(reverse("day_addition_record", args=[self.tournament.code, self.category.pk, self.stage.pk, rec.pk]))
            tab = "move" if action in ("move", "swap") else "add"
            self.assertContains(page, f'href="{self.url()}?tab={tab}"')
        self.confirm_draw()
        a = self.groups[0].leagueentry_set.first()
        b = self.groups[1].leagueentry_set.first()
        for data in ({"action": "move", "entry_id": a.pk, "group_id": b.group_id},
                     {"action": "swap", "entry_id": [a.pk, b.pk]}, {"action": "swap", "entry_id": [a.pk]}):
            page = self.client.get(self.url("day_addition_change_confirm"), data)
            self.assertContains(page, f'href="{self.url()}?tab=move"', status_code=page.status_code)
        data = self.confirm()
        back = self.client.post(self.url() + "?tab=move", {**data, "action": "back"})
        self.assertEqual(back.context["active_tab"], "add")
        self.client.post(self.url(), data)
        self.assertContains(self.client.get(self.url("day_addition_done")), f'href="{self.url()}?tab=add"')

    def test_discarded_all_scope_order_unplaced_and_url(self):
        from django.urls import resolve
        from .models import DayChangeRecord, DayChangeDiscardedMatch
        from datetime import timedelta
        first = DayChangeRecord.objects.create(stage=self.stage, action="move", summary="最初")
        second = DayChangeRecord.objects.create(stage=self.stage, action="swap", summary="次")
        DayChangeRecord.objects.filter(pk=first.pk).update(created_at=timezone.now() - timedelta(hours=1))
        other = Stage.objects.create(category=self.category, name="別Stage", stage_type="league")
        foreign = DayChangeRecord.objects.create(stage=other, action="cancel", summary="別")
        for rec, key, order in ((second, "SECOND", 0), (first, "FIRST2", 2), (first, "FIRST1", 1), (foreign, "FOREIGN", 0)):
            DayChangeDiscardedMatch.objects.create(record=rec, match_key=key, display_order=order,
                pair1_code="1", pair1_name="甲", pair2_code="2", pair2_name="乙")
        url = self.url("day_addition_discarded_all")
        self.assertEqual(resolve(url).url_name, "day_addition_discarded_all")
        page = self.client.get(url)
        self.assertEqual([m.match_key for m in page.context["discarded"]], ["FIRST1", "FIRST2", "SECOND"])
        self.assertContains(page, '<td colspan="3">未配置</td>', count=3, html=True)
        self.assertContains(page, "□", count=3)
        self.assertContains(page, "移動")
        self.assertContains(page, "入れ替え")
        self.assertNotContains(page, "FOREIGN")
        self.assertContains(page, f'href="{self.url()}?tab=move"')
        self.assertContains(page, "印刷した時刻:")
        self.assertContains(page, "window.print()")
        self.assertEqual(self.client.get(reverse("day_addition_discarded_all", args=[self.tournament.code, self.category.pk + 1000, self.stage.pk])).status_code, 404)
        other_tournament = Tournament.objects.create(code="OTHERALL", name="別大会")
        self.assertEqual(self.client.get(reverse("day_addition_discarded_all", args=[other_tournament.code, self.category.pk, self.stage.pk])).status_code, 404)


    def test_record_sidebar_query_count_does_not_grow_with_records(self):
        from django.db import connection
        from django.test.utils import CaptureQueriesContext
        from .models import DayChangeRecord, DayChangeDiscardedMatch
        with CaptureQueriesContext(connection) as initial:
            self.client.get(self.url())
        for index in range(8):
            rec = DayChangeRecord.objects.create(stage=self.stage, action="move", summary=str(index))
            DayChangeDiscardedMatch.objects.create(record=rec, pair1_code="1", pair1_name="甲",
                pair2_code="2", pair2_name="乙")
        with CaptureQueriesContext(connection) as populated:
            self.client.get(self.url())
        self.assertEqual(len(initial), len(populated))

    def test_addition_field_order_in_initial_and_empty_form(self):
        page = self.client.get(self.url())
        for form in (page.context["formset"].forms[0], page.context["formset"].empty_form):
            self.assertEqual([[field.name for field in row] for row in form.player_rows], [
                ["player1_name", "original_player1_short_name", "player1_org1", "player1_org2"],
                ["player2_name", "original_player2_short_name", "player2_org1", "player2_org2"],
            ])
            self.assertEqual(form.fields["player1_org1"].label, "所属")
            self.assertEqual(form.fields["player2_org2"].label, "所属の短縮名")
        self.assertContains(page, "選手2の所属・所属の短縮名を空欄にすると、選手1と同じ値が入ります。", count=2)

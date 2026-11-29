"""Read-only schedule printing: selection, ordering and operator information."""
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from .models import (
    Tournament, Category, Stage, Group, LeagueEntry, Participant, Court,
    ScheduleBlock, Schedule, RoundRobinMatch, TournamentBracket,
    TournamentEntry, TournamentMatch, TournamentOrganizationField,
    ParticipantOrganizationValue,
)


class SchedulePrintTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = get_user_model().objects.create_user(username="schedule-printer")
        cls.tournament = Tournament.objects.create(name="進行表印刷大会", code="SCHEDULEPRINT")
        cls.category = Category.objects.create(tournament=cls.tournament, name="一般男子")
        cls.stage = Stage.objects.create(category=cls.category, name="予選", stage_type="league")
        cls.group = Group.objects.create(category=cls.category, stage=cls.stage, name="Aリーグ")
        cls.entries = []
        for i, name in enumerate(("田中", "鈴木", "佐藤"), 1):
            participant = Participant.objects.create(
                category=cls.category, entry_code=f"P{i}",
                player1_name=name, player2_name="高橋", display_order=i,
            )
            cls.entries.append(LeagueEntry.objects.create(
                category=cls.category, group=cls.group, participant=participant,
                pair_code=f"P{i}", display_order=i,
            ))
        # Creation order deliberately differs from display order; name breaks ties.
        cls.c3 = Court.objects.create(tournament=cls.tournament, name="3コート", display_order=2)
        cls.c2 = Court.objects.create(tournament=cls.tournament, name="2コート", display_order=1)
        cls.c1 = Court.objects.create(tournament=cls.tournament, name="1コート", display_order=1)
        cls.second = ScheduleBlock.objects.create(tournament=cls.tournament, name="2日目", display_order=20)
        cls.first = ScheduleBlock.objects.create(tournament=cls.tournament, name="1日目", display_order=10)
        cls.rr = RoundRobinMatch.objects.create(
            group=cls.group, pair1=cls.entries[0], pair2=cls.entries[1],
            pair1_games=4, pair2_games=2,
        )
        cls.current = Schedule.objects.create(
            court=cls.c2, schedule_block=cls.second, order=6, round_robin_match=cls.rr,
        )
        cls.ghost = Schedule.all_objects.create(
            court=cls.c1, schedule_block=cls.first, order=1,
            is_ghost=True, ghost_of=cls.current,
        )
        cls.final = Stage.objects.create(category=cls.category, name="決勝", stage_type="tournament")
        cls.bracket = TournamentBracket.objects.create(category=cls.category, stage=cls.final, name="本戦")
        cls.te = [TournamentEntry.objects.create(
            bracket=cls.bracket, participant=entry.participant, pair_code=f"T{i}", display_order=i,
        ) for i, entry in enumerate(cls.entries[:2], 1)]
        cls.tm = TournamentMatch.objects.create(
            bracket=cls.bracket, round_number=1, match_number=1, match_code="PRINT-FINAL",
            pair1=cls.te[0], pair2=cls.te[1], pair1_games=4, pair2_games=0,
            winner=cls.te[0], result_type=TournamentMatch.RESULT_RETIREMENT,
        )
        Schedule.objects.create(
            court=cls.c2, schedule_block=cls.first, order=1, tournament_match=cls.tm,
            finished=True, referee_participant=cls.entries[2].participant,
        )
        cls.pending = TournamentMatch.objects.create(
            bracket=cls.bracket, round_number=2, match_number=2, match_code="PRINT-PENDING",
        )
        Schedule.objects.create(
            court=cls.c2, schedule_block=cls.first, order=3, tournament_match=cls.pending,
            referee_source_type="league_rank", referee_source_group=cls.group,
            referee_source_rank=1,
        )
        cls.url = reverse("schedule_print", args=[cls.tournament.code])

    def setUp(self):
        self.client.force_login(self.user)

    def test_login_required(self):
        self.client.logout()
        response = self.client.get(self.url)
        self.assertRedirects(response, reverse("login") + "?next=" + self.url)

    def test_default_is_first_block_and_used_courts_in_screen_order(self):
        response = self.client.get(self.url)
        self.assertEqual(response.context["selected"]["block"], self.first)
        self.assertEqual(response.context["selected"]["courts"], [self.c1, self.c2])
        html = response.content.decode()
        self.assertLess(html.index('data-court-name="1コート"'), html.index('data-court-name="2コート"'))
        self.assertNotContains(response, 'data-court-name="3コート"')
        self.assertEqual([r["order"] for r in response.context["selected"]["table"]], [1, 2, 3])
        self.assertNotContains(response, "data-order=\"4\"")

    def test_block_selection_is_scoped_and_has_no_foreign_matches(self):
        response = self.client.get(self.url, {"block": self.second.pk})
        self.assertContains(response, "Aリーグ")
        self.assertNotContains(response, "PRINT-FINAL")
        self.assertNotContains(response, "PRINT-PENDING")
        other = Tournament.objects.create(name="別大会", code="OTHERPRINT")
        foreign = ScheduleBlock.objects.create(tournament=other, name="別日程")
        for invalid in (foreign.pk, "invalid", "-1"):
            self.assertEqual(self.client.get(self.url, {"block": invalid}).status_code, 404)

    def test_print_link_on_schedule(self):
        self.assertContains(self.client.get(reverse("schedule_view", args=[self.tournament.code])), self.url)

    def test_finished_scores_retirement_and_referee(self):
        response = self.client.get(self.url)
        self.assertContains(response, 'class="finished-cell"')
        self.assertContains(response, '<strong class="schedule-print-score">4</strong>', html=True)
        self.assertContains(response, '<strong class="schedule-print-score">R</strong>', html=True)
        self.assertContains(response, self.entries[2].participant.short_name)
        self.assertNotContains(response, "data-move-cell")
        self.assertNotContains(response, "data-score-url")

    def test_ghost_and_pending_entries_and_referee_source(self):
        response = self.client.get(self.url)
        self.assertContains(response, 'class="ghost-cell"')
        self.assertContains(response, "移動済み")
        self.assertContains(response, "→2日目 2コート第6")
        self.assertContains(response, "未確定")
        self.assertContains(response, "(未確定)")

    def test_empty_tournament_and_empty_block(self):
        other = Tournament.objects.create(name="空大会", code="EMPTYPRINT")
        url = reverse("schedule_print", args=[other.code])
        self.assertEqual(self.client.get(url).status_code, 200)
        block = ScheduleBlock.objects.create(tournament=other, name="空日程")
        response = self.client.get(url)
        self.assertEqual(response.context["selected"]["block"], block)
        self.assertEqual(response.context["selected"]["table"], [])

    def test_partial_scores_are_not_printed(self):
        self.tm.pair2_games = None
        self.tm.save(update_fields=["pair2_games"])
        self.assertNotContains(self.client.get(self.url), '<strong class="schedule-print-score">')

    def test_league_scores_and_same_day_ghost_destination(self):
        self.current.finished = True
        self.current.save(update_fields=["finished"])
        response = self.client.get(self.url, {"block": self.second.pk})
        self.assertContains(response, 'class="finished-cell"')
        self.assertContains(response, '<strong class="schedule-print-score">4</strong>', html=True)
        self.assertContains(response, '<strong class="schedule-print-score">2</strong>', html=True)
        self.current.schedule_block = self.first
        self.current.save(update_fields=["schedule_block"])
        self.assertContains(self.client.get(self.url), "→2コート第6")

    def test_double_retirement_marks_both_sides(self):
        self.tm.winner = None
        self.tm.pair1_games = self.tm.pair2_games = 0
        self.tm.save(update_fields=["winner", "pair1_games", "pair2_games"])
        self.assertContains(self.client.get(self.url), '<strong class="schedule-print-score">R</strong>', count=2, html=True)

    def test_organizations_for_both_sides_and_both_formats(self):
        field = TournamentOrganizationField.objects.create(
            tournament=self.tournament, code="org1", label="所属")
        for entry, names in zip(self.entries, [
            ("あさひ小", "あさひ小"), ("あさひ小", "ひかりSC"),
            ("審判専用所属", "審判専用所属"),
        ]):
            for player, name in enumerate(names, 1):
                ParticipantOrganizationValue.objects.create(
                    participant=entry.participant, field=field,
                    player_no=player, original_value=name)
        for block in (self.first, self.second):
            response = self.client.get(self.url, {"block": block.pk})
            self.assertContains(response, '<div class="schedule-print-organization">（あさひ小）</div>', count=1, html=True)
            self.assertContains(response, '<div class="schedule-print-organization">（あさひ小・ひかりSC）</div>', count=1, html=True)
            self.assertNotContains(response, "審判専用所属")

    def test_pending_and_empty_organizations_have_no_lines(self):
        response = self.client.get(self.url)
        self.assertContains(response, "未確定")
        self.assertNotContains(response, 'class="schedule-print-organization"')
        # A pending match must not reuse the previous match's organization.
        self.entries[0].participant.organization = "あさひ小"
        self.entries[0].participant.save(update_fields=["organization"])
        self.assertContains(self.client.get(self.url), 'class="schedule-print-organization"', count=1)

    def test_court_used_only_on_another_day_is_excluded(self):
        response = self.client.get(self.url, {"block": self.second.pk})
        self.assertEqual(response.context["selected"]["courts"], [self.c2])
        self.assertNotContains(response, 'data-court-name="1コート"')
        screen = self.client.get(reverse("schedule_view", args=[self.tournament.code]))
        screen_table = next(t for t in screen.context["block_tables"] if t["block"] == self.second)
        self.assertEqual(response.context["selected"]["courts"], screen_table["courts"])

    def test_empty_day_uses_all_courts(self):
        block = ScheduleBlock.objects.create(tournament=self.tournament, name="未割当")
        response = self.client.get(self.url, {"block": block.pk})
        self.assertEqual(response.context["selected"]["courts"], [self.c1, self.c2, self.c3])
        self.assertEqual(response.context["selected"]["table"], [])

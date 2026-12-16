"""所有化2回目: リクエスト内のIDと戻り先の回帰テスト。"""
from types import SimpleNamespace
from urllib.parse import urlencode

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.http import Http404
from django.test import RequestFactory, SimpleTestCase, TestCase, override_settings
from django.urls import reverse

from .helpers.view import safe_next_url
from .middleware import TournamentAccessMiddleware
from .models import (
    AdvancementSource, Category, Court, Group, LeagueEntry, Participant,
    RoundRobinMatch, Schedule, Stage, Tournament, TournamentBracket,
    TournamentEntry, TournamentMatch,
)


class SafeNextURLTests(SimpleTestCase):
    def test_only_internal_paths_are_allowed(self):
        factory = RequestFactory()
        for value in ("//evil.example/", "/\\evil.example/", "https://testserver/ok/",
                      "https://evil.example/", "relative/path", "", "///evil.example/"):
            with self.subTest(value=value):
                self.assertIsNone(safe_next_url(factory.get("/", {"next": value})))
                self.assertIsNone(safe_next_url(factory.post("/", {"next": value}), include_post=True))
        internal = "/tournament/OWN/?tab=1#results"
        self.assertEqual(safe_next_url(factory.get("/", {"next": internal})), internal)
        post = factory.post("/", {"next": internal})
        self.assertIsNone(safe_next_url(post))
        self.assertEqual(safe_next_url(post, include_post=True), internal)
        both = factory.post("/?next=/get/", {"next": "/post/"})
        self.assertEqual(safe_next_url(both, include_post=True), "/get/")


@override_settings(ISCONY_LOGIN_REQUIRED=True, ISCONY_TOURNAMENT_ACCESS_CHECK=True,
                   PUBLIC_VIEW_CACHE_SECONDS=0)
class RequestBodyOwnershipTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.owner = get_user_model().objects.create_user("body-owner")
        other = get_user_model().objects.create_user("body-other")
        cls.tournament = Tournament.objects.create(code="BODY-OWN", name="自分", owner=cls.owner)
        cls.foreign = Tournament.objects.create(code="BODY-OTHER", name="他人", owner=other)
        datasets = []
        for tournament in (cls.tournament, cls.foreign):
            category = Category.objects.create(tournament=tournament, name="一般")
            league = Stage.objects.create(category=category, name="予選", code="L", stage_type=Stage.TYPE_LEAGUE)
            final = Stage.objects.create(category=category, name="決勝", code="T", stage_type=Stage.TYPE_TOURNAMENT)
            group = Group.objects.create(category=category, stage=league, name="A")
            participants = [Participant.objects.create(category=category, entry_code=str(i), player1_name=f"選手{i}")
                            for i in range(3)]
            pairs = [LeagueEntry.objects.create(category=category, group=group, pair_code=str(i), participant=participants[i])
                     for i in range(2)]
            match = RoundRobinMatch.objects.create(group=group, pair1=pairs[0], pair2=pairs[1])
            court = Court.objects.create(tournament=tournament, name="1")
            schedule = Schedule.objects.create(court=court, order=1, round_robin_match=match)
            bracket = TournamentBracket.objects.create(category=category, stage=final, name="決勝")
            entries = [TournamentEntry.objects.create(bracket=bracket, pair_code=str(i), display_order=i) for i in range(2)]
            TournamentMatch.objects.create(bracket=bracket, round_number=1, match_number=1,
                                           pair1=entries[0], pair2=entries[1])
            datasets.append(SimpleNamespace(category=category, league=league, final=final, group=group,
                                             participants=participants, pairs=pairs, schedule=schedule,
                                             bracket=bracket, entries=entries))
        cls.own, cls.hidden = datasets

    def setUp(self):
        self.client.force_login(self.owner)

    def test_referee_foreign_and_missing_ids_are_404(self):
        url = reverse("set_schedule_referee_api", args=[self.tournament.code, self.own.schedule.pk])
        for participant_id in (self.hidden.participants[2].pk, 99999999):
            self.assertEqual(self.client.post(url, {"referee_participant_id": participant_id}).status_code, 404)
        self.own.schedule.refresh_from_db()
        self.assertIsNone(self.own.schedule.referee_participant_id)

    def test_referee_invalid_id_and_valid_assignment(self):
        url = reverse("set_schedule_referee_api", args=[self.tournament.code, self.own.schedule.pk])
        response = self.client.post(url, {"referee_participant_id": "abc"})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json(), {"success": False, "error": "審判の参加者IDは数字で指定してください。"})
        self.assertEqual(self.client.post(url, {"referee_participant_id": self.own.participants[2].pk}).status_code, 200)
        self.own.schedule.refresh_from_db()
        self.assertEqual(self.own.schedule.referee_participant, self.own.participants[2])
        self.assertEqual(self.client.post(url, {"referee_participant_id": self.own.participants[0].pk}).status_code, 400)

    def test_schedule_clean_checks_referee_tournament(self):
        schedule = self.own.schedule
        schedule.referee_participant = self.hidden.participants[2]
        with self.assertRaisesMessage(ValidationError, "審判の参加者とコートは同じ大会"):
            schedule.full_clean()
        schedule.referee_participant = self.own.participants[2]
        schedule.full_clean()
        schedule.referee_participant = None
        schedule.full_clean()

    def test_qr_pdf_requires_tournament_owner(self):
        self.assertEqual(self.client.get(reverse("tournament_public_url_qr_pdf", args=[self.foreign.code])).status_code, 404)
        response = self.client.get(reverse("tournament_public_url_qr_pdf", args=[self.tournament.code]))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "application/pdf")

    def test_bulk_selection_checks_both_stages_and_preserves_counts(self):
        url = reverse("bulk_score_sheet_select", args=[self.tournament.code])
        for key, stage in (("league_stage", self.hidden.league), ("tournament_stage", self.hidden.final)):
            for stage_id in (stage.pk, 99999999):
                with self.subTest(key=key, stage_id=stage_id):
                    self.assertEqual(self.client.get(url, {key: stage_id}).status_code, 404)
        response = self.client.get(url, {"league_stage": self.own.league.pk, "tournament_stage": self.own.final.pk})
        self.assertEqual(response.status_code, 200)
        for key in ("league_all", "tournament_first_round_all", "tournament_all"):
            self.assertEqual(response.context[key]["total_count"], 1)
        self.assertEqual(response.context["league_all"]["scheduled_count"], 1)
        self.assertEqual(response.context["tournament_first_round_all"]["unscheduled_count"], 1)

    def test_swap_foreign_sources_is_404_for_both_target_types_and_positions(self):
        own = AdvancementSource.objects.create(target_league_entry=self.own.pairs[0],
                                               source_type=AdvancementSource.SOURCE_LEAGUE_RANK)
        url = reverse("swap_advancement_source", args=[self.tournament.code])
        for target in ({"target_league_entry": self.hidden.pairs[0]},
                       {"target_tournament_entry": self.hidden.entries[0]}):
            foreign = AdvancementSource.objects.create(**target, source_type=AdvancementSource.SOURCE_LEAGUE_RANK)
            for a, b in ((own.pk, foreign.pk), (foreign.pk, own.pk)):
                self.assertEqual(self.client.post(url, {"source_a": a, "source_b": b}).status_code, 404)
        own.refresh_from_db()
        self.assertEqual(own.target_league_entry_id, self.own.pairs[0].pk)

    def test_public_prefix_and_token_do_not_bypass_access_checks(self):
        request = RequestFactory().get("/unclassified/")
        request.user = self.owner
        for name, kwargs in (("public_unclassified", {}), ("unclassified", {"public_token": "secret"})):
            request.resolver_match = SimpleNamespace(url_name=name)
            with self.subTest(name=name), self.assertRaises(Http404):
                TournamentAccessMiddleware(lambda r: None).process_view(request, lambda r: None, (), kwargs)

    def test_entry_and_generation_return_only_to_safe_paths(self):
        default = reverse("tournament_match_maintenance", args=[self.tournament.code, self.own.bracket.pk])
        for name, object_id, data in (
            ("edit_tournament_entry", self.own.entries[0].pk, {"participant": ""}),
            ("generate_tournament_matches", self.own.bracket.pk, {"match_games": "7"}),
        ):
            url = reverse(name, args=[self.tournament.code, object_id])
            for via in ("get", "post"):
                for value in ("//evil.example/", "/\\evil.example/", "/tournament/BODY-OWN/"):
                    with self.subTest(view=name, via=via, value=value):
                        payload = dict(data)
                        target_url = url
                        if via == "post":
                            payload["next"] = value
                        else:
                            target_url += "?" + urlencode({"next": value})
                        response = self.client.post(target_url, payload)
                        self.assertRedirects(response, value if value.startswith("/tournament/") else default,
                                             fetch_redirect_response=False)
            self.assertEqual(self.client.get(url, {"next": "//evil.example/"}).context["next_url"], "")
            self.assertEqual(self.client.get(url, {"next": default}).context["next_url"], default)

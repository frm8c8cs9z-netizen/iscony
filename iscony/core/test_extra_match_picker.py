"""Map picker uses the same insertion suffix rule as the service."""
from django.test import TestCase, RequestFactory
from django.contrib.auth import get_user_model
from django.urls import reverse
from django.core.exceptions import ValidationError
from .models import Tournament, Category, Group, LeagueEntry, RoundRobinMatch, Court, ScheduleBlock, Schedule
from .views.progress_map import build_extra_match_picker
from .services.operations import insert_round_robin_schedule


class ExtraMatchPickerTests(TestCase):
    def setUp(self):
        self.t = Tournament.objects.create(name='大会', code='PICKER')
        self.cat = Category.objects.create(tournament=self.t, name='カテゴリ')
        self.group = Group.objects.create(category=self.cat, name='リーグ')
        self.court = Court.objects.create(tournament=self.t, name='Bコート')
        self.block = ScheduleBlock.objects.create(tournament=self.t, name='本日程')
        self.client.force_login(get_user_model().objects.create_user(username='picker'))

    def match(self, group=None, retirement=False):
        group = group or self.group
        serial = LeagueEntry.objects.filter(group=group).count()
        entries = [LeagueEntry.objects.create(category=group.category, group=group, pair_code=f'{serial}-{i}') for i in range(2)]
        return RoundRobinMatch.objects.create(group=group, pair1=entries[0], pair2=entries[1], result_type=RoundRobinMatch.RESULT_RETIREMENT if retirement else RoundRobinMatch.RESULT_NORMAL, completed=retirement)

    def context(self):
        return build_extra_match_picker(RequestFactory().get('/'), self.t, self.group)

    def test_list_priority_and_initial_and_bound_values(self):
        other_cat = Category.objects.create(tournament=self.t, name='別カテゴリ')
        groups = [Group.objects.create(category=other_cat, name='別'), Group.objects.create(category=self.cat, name='同カテゴリ'), self.group]
        for order, group in enumerate(groups, 1):
            Schedule.objects.create(court=self.court, schedule_block=self.block, order=order, round_robin_match=self.match(group, True), finished=True)
        self.assertEqual([t['section'] for t in self.context()['replacement_slots']], ['このリーグ', '同じカテゴリ', 'ほかのカテゴリ'])
        url = reverse('add_extra_round_robin_match', args=[self.group.pk])
        response = self.client.get(url)
        self.assertContains(response, 'extra-match-picker')
        self.assertContains(response, '差し替えできる不戦の枠')
        self.assertContains(response, 'id_schedule_block')
        self.assertEqual(response.context['form'].initial['order'], 3)
        response = self.client.post(url, {'add_to_schedule':'on', 'schedule_block':self.block.pk, 'court':self.court.pk, 'order':1})
        self.assertEqual(str(response.context['form']['order'].value()), '1')

    def test_initial_selects_first_replacement_in_this_league(self):
        other = Group.objects.create(category=self.cat, name='別リーグ')
        for order, group in ((1, other), (2, self.group), (3, self.group)):
            Schedule.objects.create(
                court=self.court, schedule_block=self.block, order=order,
                round_robin_match=self.match(group, retirement=True), finished=True,
            )
        response = self.client.get(reverse('add_extra_round_robin_match', args=[self.group.pk]))
        form = response.context['form']
        self.assertEqual(str(form['schedule_block'].value()), str(self.block.pk))
        self.assertEqual(str(form['court'].value()), str(self.court.pk))
        self.assertEqual(form['order'].value(), 2)

    def test_foreign_replacements_do_not_override_initial_court_end(self):
        other_cat = Category.objects.create(tournament=self.t, name='別カテゴリ')
        groups = [Group.objects.create(category=self.cat, name='同カテゴリ'),
                  Group.objects.create(category=other_cat, name='別カテゴリ')]
        other_court = Court.objects.create(tournament=self.t, name='別コート')
        for order, group in enumerate(groups, 1):
            Schedule.objects.create(
                court=other_court, schedule_block=self.block, order=order,
                round_robin_match=self.match(group, retirement=True), finished=True,
            )
        for order, group in ((3, self.group), (4, groups[0])):
            Schedule.objects.create(
                court=self.court, schedule_block=self.block, order=order,
                round_robin_match=self.match(group),
            )
        response = self.client.get(reverse('add_extra_round_robin_match', args=[self.group.pk]))
        form = response.context['form']
        self.assertEqual(str(form['schedule_block'].value()), str(self.block.pk))
        self.assertEqual(str(form['court'].value()), str(self.court.pk))
        self.assertEqual(form['order'].value(), 5)
        slots = response.context['replacement_slots']
        self.assertEqual([slot['rank'] for slot in slots], [1, 2])
        for slot in slots:
            self.assertContains(response, slot['aria'])
            self.assertNotEqual(
                (slot['court_id'], slot['order']),
                (int(form['court'].value()), form['order'].value()),
            )

    def test_suffix_lock_and_service_agree(self):
        for order in range(1, 4):
            Schedule.objects.create(court=self.court, schedule_block=self.block, order=order, round_robin_match=self.match(retirement=order == 2), finished=order == 2)
        cells = [cell for b in self.context()['bands'] for row in b['rows'] for cell in row['cells']]
        self.assertNotIn('picker', cells[0])
        self.assertEqual(cells[1]['picker']['mode'], 'replace')
        self.assertEqual(cells[2]['picker']['mode'], 'insert')
        self.assertEqual(self.context()['picker_append_tables'][0]['append_cells'][0]['picker']['mode'], 'append')
        with self.assertRaises(ValidationError):
            insert_round_robin_schedule(self.match(), self.block, self.court, 1)
        insert_round_robin_schedule(self.match(), self.block, self.court, 3)

    def test_all_lock_states_and_ghosts(self):
        first = Schedule.objects.create(court=self.court, schedule_block=self.block,
                                        order=1, round_robin_match=self.match())
        locked = Schedule.objects.create(court=self.court, schedule_block=self.block,
                                         order=2, round_robin_match=self.match())
        Schedule.objects.create(court=self.court, schedule_block=self.block,
                                order=3, round_robin_match=self.match())
        Schedule.all_objects.create(court=self.court, schedule_block=self.block,
                                    order=4, is_ghost=True, ghost_of=first)
        for state in ('called', 'started', 'finished', 'score'):
            with self.subTest(state=state):
                locked.called = state == 'called'
                locked.started = state == 'started'
                locked.finished = state == 'finished'
                locked.save()
                match = locked.round_robin_match
                match.pair1_games = 1 if state == 'score' else None
                match.save()
                context = self.context()
                cells = [cell for b in context['bands'] for row in b['rows'] for cell in row['cells']]
                self.assertNotIn('picker', cells[0])
                self.assertNotIn('picker', cells[1])
                self.assertEqual(cells[2]['picker']['mode'], 'insert')
                self.assertNotIn('picker', cells[3])
                self.assertEqual(context['picker_append_tables'][0]['append_cells'][0]['picker']['order'], 5)
                with self.assertRaises(ValidationError):
                    insert_round_robin_schedule(self.match(), self.block, self.court, 1)
        insert_round_robin_schedule(self.match(), self.block, self.court, 5)

    def test_no_replacements_and_empty_append(self):
        response = self.client.get(reverse('add_extra_round_robin_match', args=[self.group.pk]))
        self.assertContains(response, '最後に入れる')
        self.assertNotContains(response, '差し替えできる不戦の枠')

    def test_badge_shared_cell(self):
        from django.template.loader import render_to_string
        self.t.is_public = True
        self.t.save(update_fields=['is_public'])
        retired = Schedule.objects.create(court=self.court, schedule_block=self.block, order=1, round_robin_match=self.match(retirement=True), finished=True)
        normal = Schedule.objects.create(court=self.court, schedule_block=self.block, order=2, round_robin_match=self.match(), finished=True)
        for public in (False, True):
            for schedule in (retired, normal):
                html = render_to_string('core/_schedule_map_cell.html', {'cell': {'schedule':schedule}, 'public_map':public, 'tournament':self.t})
                self.assertEqual('map-retirement-badge' in html, schedule == retired)

        for url in (reverse('schedule_progress_map', args=[self.t.code]),
                    reverse('public_schedule_view_token', args=[self.t.public_token])):
            response = self.client.get(url)
            self.assertContains(response, 'class="map-retirement-badge"', count=1)

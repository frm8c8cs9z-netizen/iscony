"""Print contracts; all fixtures and writes stay in Django's test database."""
import json
import os
from unittest.mock import patch
import re
from pathlib import Path
from django.conf import settings
from django.test import TestCase
from django.urls import reverse
from .models import Stage, TournamentBracket


class PrintRegressionTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        from . import tests as fixtures
        fixtures.LeagueStagePrintAndNameTests.setUpTestData.__func__(cls)
        cls.league_url = cls.url
        # The second fixture uses a different tournament and category.
        fixtures.StagePrintPaginationTests.setUpTestData.__func__(cls)

    def test_browser_single_stage_metrics(self):
        from playwright.sync_api import sync_playwright
        scripts = Path(settings.BASE_DIR) / 'core/static/core/js'
        snapshots = {}
        documents = {}
        for kind in ('league', 'split', 'whole'):
            if kind == 'whole':
                self.bracket.layout_type = TournamentBracket.LAYOUT_SINGLE
                self.bracket.svg_split_count = 1
                self.bracket.save()
            response = self.client.get(self.league_url if kind == 'league' else self.url,
                {'paper': 'A4', 'orientation': 'landscape', 'columns': '3'})
            self.assertEqual(response.status_code, 200)
            documents[kind] = re.sub(r'<script[^>]*src=[^>]*></script>', '', response.content.decode())
        with patch.dict(os.environ, {"DJANGO_ALLOW_ASYNC_UNSAFE": "true"}), sync_playwright() as pw, pw.chromium.launch() as browser:
            page = browser.new_page(viewport={"width": 1600, "height": 1200})
            page.route('**/*', lambda route: route.abort())
            for kind, html in documents.items():
                page.set_content(html)
                page.add_script_tag(path=str(scripts / 'round_robin_rows.js'))
                page.add_script_tag(path=str(scripts / 'stage_print.js'))
                page.evaluate('document.fonts.ready')
                snapshots[kind] = page.evaluate('''() => ({pages: document.querySelector('#print-pages').children.length,
                    fonts: [...document.querySelectorAll('#print-pages .league-print-group')].map(n => parseFloat(getComputedStyle(n).fontSize)),
                    svgs: [...document.querySelectorAll('#print-pages svg')].map(n => [n.getBoundingClientRect().width, n.getBoundingClientRect().height])})''')
        baseline = Path(__file__).with_name('fixtures') / 'stage_print_baseline.json'
        expected = json.loads(baseline.read_text())
        for kind, actual in snapshots.items():
            self.assertEqual(actual['pages'], expected[kind]['pages'], kind)
            for key in ('fonts', 'svgs'):
                self.assertEqual(len(actual[key]), len(expected[kind][key]))
                for a, b in zip(actual[key], expected[kind][key]):
                    for x, y in zip(a if isinstance(a, list) else [a], b if isinstance(b, list) else [b]):
                        self.assertAlmostEqual(x, y, delta=0.1, msg=f'{kind}/{key}')


class CategoryPrintTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        from . import tests as fixtures
        fixtures.LeagueStagePrintAndNameTests.setUpTestData.__func__(cls)
        cls.stage.display_order = 1
        cls.stage.print_columns = 2
        cls.stage.save()
        cls.other_stage.display_order = 2
        cls.other_stage.print_continue = True
        cls.other_stage.save()
        cls.final_stage.display_order = 3
        cls.final_stage.print_continue = True
        cls.final_stage.save()
        cls.bracket = TournamentBracket.objects.create(
            category=cls.category, stage=cls.final_stage, name='小さい決勝',
            use_tournament_defaults=False, layout_type=TournamentBracket.LAYOUT_SINGLE,
        )
        from .tests import create_tournament_entry
        from .services import generate_tournament_bracket_matches
        for i in range(4):
            create_tournament_entry(bracket=cls.bracket, pair_code=str(i + 1), display_order=i + 1,
                                    player1_name=f'決勝選手{i}', player2_name='相方')
        generate_tournament_bracket_matches(cls.bracket, 3)
        cls.print_url = reverse('category_print', args=[cls.category.pk])
        cls.api_url = reverse('category_print_settings_api', args=[cls.category.pk])

    def post(self, data):
        return self.client.post(self.api_url, data=json.dumps(data), content_type='application/json')

    def test_return_links_and_print_layout(self):
        from playwright.sync_api import sync_playwright
        scripts = Path(settings.BASE_DIR) / 'core/static/core/js'
        overview = reverse('category_stage_overview', args=[self.category.pk])
        cases = [(self.print_url, overview),
                 (reverse('league_stage_print', args=[self.category.pk, self.stage.pk]),
                  f'{overview}#stage-{self.stage.pk}'),
                 (reverse('tournament_stage_print', args=[self.category.pk, self.final_stage.pk]),
                  f'{overview}#stage-{self.final_stage.pk}')]
        documents = []
        for url, href in cases:
            response = self.client.get(url)
            self.assertContains(response, f'<a href="{href}">← 横断表示へ戻る</a>', html=True)
            documents.append((url, re.sub(r'<script[^>]*src=[^>]*></script>', '', response.content.decode())))
        with sync_playwright() as pw, pw.chromium.launch() as browser:
            page = browser.new_page()
            page.route('**/*', lambda route: route.abort())
            for url, html in documents:
                with self.subTest(url=url):
                    page.emulate_media(media='screen')
                    page.set_content(html)
                    link = page.get_by_role('link', name='← 横断表示へ戻る')
                    self.assertTrue(link.is_visible())
                    self.assertTrue(link.evaluate('n => n.parentElement.firstElementChild === n'))
                    page.add_script_tag(path=str(scripts / 'round_robin_rows.js'))
                    page.add_script_tag(path=str(scripts / 'stage_print.js'))
                    page.evaluate('document.fonts.ready')
                    measure = '''() => [...document.querySelectorAll('#print-pages .print-page, #print-pages .league-print-group, #print-pages svg')].map(n => {
                        const a=n.getBoundingClientRect(), b=n.closest('.print-page').getBoundingClientRect();
                        return [a.left-b.left, a.top-b.top, a.width, a.height];
                    })'''
                    before = page.evaluate(measure)
                    self.assertTrue(before)
                    page.emulate_media(media='print')
                    self.assertTrue(link.is_hidden())
                    page.emulate_media(media='screen')
                    link.evaluate('n => n.remove()')
                    page.locator('#print-paper').dispatch_event('change')
                    self.assertEqual(page.evaluate(measure), before)

    def test_initial_values_and_entry(self):
        self.category.print_paper, self.category.print_orientation = 'A3', 'landscape'
        self.category.save()
        response = self.client.get(self.print_url)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'value="A3" selected')
        self.assertContains(response, 'value="landscape" selected')
        self.assertContains(response, 'value="2" selected')
        self.assertContains(response, 'data-setting="continue" checked')
        self.assertEqual([r['stage'].pk for r in response.context['print_stages']],
                         [self.stage.pk, self.other_stage.pk, self.final_stage.pk])
        self.assertContains(self.client.get(reverse('category_stage_overview', args=[self.category.pk])), self.print_url)
        for name, stage in [('league_stage_print', self.stage), ('tournament_stage_print', self.final_stage)]:
            response = self.client.get(reverse(name, args=[self.category.pk, stage.pk]))
            self.assertEqual(response.context['print_options']['paper'], 'A3')
            self.assertEqual(response.context['print_options']['orientation'], 'landscape')
        response = self.client.get(self.url)
        self.assertEqual(response.context['print_options']['columns'], '2')
        response = self.client.get(self.url, {'paper': 'A4', 'orientation': 'portrait', 'columns': '6'})
        self.assertEqual(response.context['print_options']['columns'], '6')
        self.assertEqual(response.context['print_options']['paper'], 'A4')

    def test_api_atomic_validation_and_types(self):
        for data in ([], {}, {'unknown': 1}, {'paper': []}, {'paper': 'A5'}, {'orientation': 'sideways'},
                     {'columns': 3}, {'continue': True}, {'stage_id': True}, {'stage_id': '1'},
                     {'stage_id': self.stage.pk},
                     *({'stage_id': self.stage.pk, 'columns': n} for n in (0, 7, True, '2', 1.5, None)),
                     *({'stage_id': self.stage.pk, 'continue': n} for n in (0, 1, 'true', None)),
                     {'stage_id': self.final_stage.pk, 'columns': 2}):
            with self.subTest(data=data):
                self.assertEqual(self.post(data).status_code, 400)
        from .models import Category
        foreign_stage = Stage.objects.create(category=self.other_category, name='別', stage_type='league')
        self.assertEqual(self.post({'stage_id': foreign_stage.pk, 'columns': 2}).status_code, 404)
        self.assertEqual(self.post({'paper': 'A3', 'stage_id': self.stage.pk, 'columns': 9}).status_code, 400)
        self.category.refresh_from_db()
        self.assertEqual(self.category.print_paper, 'A4')
        self.assertEqual(self.client.get(self.api_url).status_code, 405)
        self.assertEqual(self.client.post(self.api_url, data='[', content_type='application/json').status_code, 400)
        self.assertEqual(self.post({'paper': 'A3', 'orientation': 'landscape', 'stage_id': self.stage.pk,
                                    'columns': 6, 'continue': True}).status_code, 200)
        self.category.refresh_from_db()
        self.stage.refresh_from_db()
        self.assertEqual((self.category.print_paper, self.category.print_orientation, self.stage.print_columns,
                          self.stage.print_continue), ('A3', 'landscape', 6, True))
        self.assertEqual(self.post({'stage_id': self.final_stage.pk, 'continue': True}).status_code, 200)

    def test_backup_clone_snapshot_and_legacy(self):
        from .services.operations import clone_tournament_without_results
        from .services.backups import create_tournament_backup, restore_tournament_backup
        from .services.snapshots import create_tournament_snapshot, restore_category_from_tournament_snapshot
        self.post({'paper': 'A3', 'orientation': 'landscape', 'stage_id': self.stage.pk, 'columns': 6, 'continue': True})
        self.category.refresh_from_db()
        backup = create_tournament_backup(self.tournament, label='印刷')
        snapshot = create_tournament_snapshot(self.tournament, label='印刷')
        clone = clone_tournament_without_results(self.tournament, name='複製', code='PRINTCLONE')
        category = clone.category_set.get(name=self.category.name)
        stage = category.stage_set.get(name=self.stage.name)
        self.assertEqual((category.print_paper, category.print_orientation, stage.print_columns, stage.print_continue),
                         ('A3', 'landscape', 6, True))
        for restore in (lambda: restore_tournament_backup(backup),
                        lambda: restore_category_from_tournament_snapshot(snapshot, self.category)):
            self.post({'paper': 'A4', 'stage_id': self.stage.pk, 'columns': 1, 'continue': False})
            restore()
            self.category.refresh_from_db(); self.stage.refresh_from_db()
            self.assertEqual((self.category.print_paper, self.category.print_orientation, self.stage.print_columns,
                              self.stage.print_continue), ('A3', 'landscape', 6, True))
        for payload in snapshot.snapshot_json['categories']:
            payload.pop('print_settings', None)
        restore_category_from_tournament_snapshot(snapshot, self.category)
        self.category.refresh_from_db(); self.stage.refresh_from_db()
        self.assertEqual((self.category.print_paper, self.category.print_orientation, self.stage.print_columns,
                          self.stage.print_continue), ('A3', 'landscape', 6, True))

    def test_legacy_snapshot_preserves_current_print_settings_for_all_stages(self):
        from .services.snapshots import create_tournament_snapshot, restore_category_from_tournament_snapshot
        snapshot = create_tournament_snapshot(self.tournament, label='旧形式')
        for payload in snapshot.snapshot_json['categories']:
            payload.pop('print_settings', None)
        self.post({'paper': 'A3', 'orientation': 'landscape'})
        stages = list(self.category.stage_set.order_by('pk'))
        for columns, stage in enumerate(stages, start=4):
            stage.print_columns = columns
            stage.print_continue = True
            stage.save(update_fields=['print_columns', 'print_continue'])
        expected = [(stage.pk, stage.print_columns, stage.print_continue) for stage in stages]

        restore_category_from_tournament_snapshot(snapshot, self.category)

        self.category.refresh_from_db()
        self.assertEqual((self.category.print_paper, self.category.print_orientation), ('A3', 'landscape'))
        self.assertEqual(list(self.category.stage_set.order_by('pk').values_list(
            'pk', 'print_columns', 'print_continue')), expected)

    def test_snapshot_with_empty_print_settings_resets_defaults(self):
        from .services.snapshots import create_tournament_snapshot, restore_category_from_tournament_snapshot
        snapshot = create_tournament_snapshot(self.tournament, label='印刷設定あり')
        for payload in snapshot.snapshot_json['categories']:
            payload['print_settings'] = {}
        self.post({'paper': 'A3', 'orientation': 'landscape'})
        self.category.stage_set.update(print_columns=6, print_continue=True)

        restore_category_from_tournament_snapshot(snapshot, self.category)

        self.category.refresh_from_db()
        self.assertEqual((self.category.print_paper, self.category.print_orientation), ('A4', 'portrait'))
        self.assertEqual(list(self.category.stage_set.values_list('print_columns', 'print_continue')),
                         [(3, False)] * self.category.stage_set.count())

    def test_browser_cursor_and_font_limit(self):
        from playwright.sync_api import sync_playwright
        html = re.sub(r'<script[^>]*src=[^>]*></script>', '', self.client.get(self.print_url).content.decode())
        scripts = Path(settings.BASE_DIR) / 'core/static/core/js'
        with sync_playwright() as pw, pw.chromium.launch() as browser:
            page = browser.new_page(viewport={'width': 1600, 'height': 1200})
            page.route('**/*', lambda route: route.abort())
            errors = []
            page.on('pageerror', lambda error: errors.append(str(error)))
            page.set_content(html)
            page.add_script_tag(path=str(scripts / 'round_robin_rows.js'))
            page.add_script_tag(path=str(scripts / 'stage_print.js'))
            page.evaluate('document.fonts.ready')
            def metrics():
                return page.evaluate('''() => {
                    const pages = [...document.querySelectorAll('#print-pages .print-page')];
                    return {pages: pages.length, numbers: pages.map(p => p.querySelector('.print-page-number').textContent),
                        heads: [...document.querySelectorAll('#print-pages .print-stage-heading')].map(h => ({
                            text: h.textContent, page: pages.indexOf(h.closest('.print-page')),
                            x: h.getBoundingClientRect().left - h.closest('.print-page-body').getBoundingClientRect().left})),
                        fonts: [...document.querySelectorAll('#print-pages .league-print-group')].map(g => parseFloat(getComputedStyle(g).fontSize)),
                        names: [...document.querySelectorAll('#print-pages svg .entry-text')].map(n =>
                            parseFloat(getComputedStyle(n).fontSize) * n.closest('svg').getBoundingClientRect().width / n.closest('svg').viewBox.baseVal.width),
                        overflow: [...document.querySelectorAll('#print-pages .league-print-group, #print-pages .print-diagrams')].some(n => {
                            const a=n.getBoundingClientRect(), b=n.closest('.print-page-body').getBoundingClientRect();
                            return a.bottom>b.bottom+1 || a.right>b.right+1;
                        })}; }''')
            initial = metrics()
            self.assertFalse(errors, errors)
            self.assertFalse(initial['overflow'], initial)
            self.assertEqual([h['page'] for h in initial['heads']], [0, 0, 1], initial)
            self.assertTrue(all(abs(h['x']) < .1 for h in initial['heads']), initial)
            self.assertTrue(initial['names'])
            self.assertLessEqual(max(initial['names']), initial['fonts'][-1] + .1)
            self.assertAlmostEqual(max(initial['names']), initial['fonts'][-1], delta=.1)
            # A new Stage always starts a new row, even when the previous row has space.
            groups = page.locator('#print-pages .league-print-group').evaluate_all('nodes => nodes.map(n => ({x:n.getBoundingClientRect().left, y:n.getBoundingClientRect().top}))')
            self.assertAlmostEqual(groups[0]['x'], groups[-1]['x'], delta=.1)
            self.assertGreater(groups[-1]['y'], groups[0]['y'])
            other = page.locator(f'[data-stage-control="{self.other_stage.pk}"] [data-setting="continue"]')
            other.uncheck()
            separate = metrics()
            self.assertEqual([h['page'] for h in separate['heads']], [0, 1, 1])
            # Filling the first Stage with large rows forces whole rows/diagrams to later sheets.
            page.evaluate('''() => {
                const grid = document.querySelector('#print-sources [data-print-stage] [data-content="league"]');
                const original = grid.firstElementChild;
                for(let i=0;i<18;i++) grid.append(original.cloneNode(true));
                document.querySelector('#print-paper').dispatchEvent(new Event('change'));
            }''')
            filled = metrics()
            self.assertGreater(filled['pages'], separate['pages'])
            self.assertFalse(filled['overflow'], filled)
            self.assertEqual(filled['numbers'], [f'{i+1}/{filled["pages"]}' for i in range(filled['pages'])])
            page.locator(f'[data-stage-control="{self.stage.pk}"] [data-setting="selected"]').uncheck()
            self.assertTrue(other.is_disabled())
            self.assertFalse(errors, errors)


    def test_migration_defaults_and_range_validators(self):
        from django.db import connection
        from django.db.migrations.loader import MigrationLoader
        from django.core.exceptions import ValidationError
        state = MigrationLoader(connection).project_state([('core', '0086_category_print_settings')])
        category_model = state.apps.get_model('core', 'Category')
        stage_model = state.apps.get_model('core', 'Stage')
        self.assertEqual(category_model._meta.get_field('print_paper').get_default(), 'A4')
        self.assertEqual(category_model._meta.get_field('print_orientation').get_default(), 'portrait')
        self.assertEqual(stage_model._meta.get_field('print_columns').get_default(), 3)
        self.assertIs(stage_model._meta.get_field('print_continue').get_default(), False)
        field = Stage._meta.get_field('print_columns')
        for value in (0, 7):
            with self.assertRaises(ValidationError):
                field.clean(value, self.stage)

    def test_whole_snapshot_schedule_only_and_legacy_backup(self):
        from .services.backups import create_tournament_backup, restore_tournament_backup
        from .services.snapshots import (create_tournament_snapshot, restore_tournament_snapshot,
            restore_category_schedule_block_from_tournament_snapshot)
        from .models import ScheduleBlock
        block = ScheduleBlock.get_default(self.tournament)
        snapshot = create_tournament_snapshot(self.tournament, label='印刷')
        self.post({'paper': 'A3', 'stage_id': self.stage.pk, 'columns': 5})
        restore_category_schedule_block_from_tournament_snapshot(snapshot, self.category, block)
        self.category.refresh_from_db(); self.stage.refresh_from_db()
        self.assertEqual((self.category.print_paper, self.stage.print_columns), ('A3', 5))
        restore_tournament_snapshot(snapshot)
        self.category.refresh_from_db(); self.stage.refresh_from_db()
        self.assertEqual((self.category.print_paper, self.stage.print_columns), ('A4', 2))
        backup = create_tournament_backup(self.tournament, label='旧形式')
        backup.schema_version = '0085_hq_worker'
        for item in backup.payload:
            for key in ('print_paper', 'print_orientation', 'print_columns', 'print_continue'):
                item['fields'].pop(key, None)
        backup.save()
        self.post({'paper': 'A3', 'stage_id': self.stage.pk, 'columns': 5, 'continue': True})
        restore_tournament_backup(backup)
        self.category.refresh_from_db(); self.stage.refresh_from_db()
        self.assertEqual((self.category.print_paper, self.category.print_orientation,
                          self.stage.print_columns, self.stage.print_continue), ('A4', 'portrait', 3, False))

    def test_browser_auto_save_success_failure_and_transient_settings(self):
        from playwright.sync_api import sync_playwright
        from playwright.sync_api import expect
        html = re.sub(r'<script[^>]*src=[^>]*></script>', '', self.client.get(self.print_url).content.decode())
        scripts = Path(settings.BASE_DIR) / 'core/static/core/js'
        with sync_playwright() as pw, pw.chromium.launch() as browser:
            page = browser.new_page()
            requests = []
            def serve(route):
                if route.request.method == 'POST':
                    data = json.loads(route.request.post_data)
                    requests.append(data)
                    route.fulfill(status=500 if data.get('paper') == 'A4' else 200, body='{}', content_type='application/json')
                elif route.request.url.endswith(self.print_url):
                    route.fulfill(body=html, content_type='text/html')
                else:
                    route.abort()
            page.route('**/*', serve)
            page.goto('http://testserver' + self.print_url)
            page.add_script_tag(path=str(scripts / 'round_robin_rows.js'))
            page.add_script_tag(path=str(scripts / 'stage_print.js'))
            page.select_option('#print-paper', 'A3')
            expect(page.locator('#print-save-status')).to_have_text('用紙を保存しました。')
            columns = page.locator(f'[data-stage-control="{self.stage.pk}"] [data-setting="columns"]')
            columns.select_option('4')
            expect(page.locator('#print-save-status')).to_have_text('1行に並べる数を保存しました。')
            page.locator(f'[data-stage-control="{self.other_stage.pk}"] [data-setting="continue"]').uncheck()
            expect(page.locator('#print-save-status')).to_have_text('続けて印刷する設定を保存しました。')
            self.assertEqual(requests, [{'paper': 'A3'}, {'stage_id': self.stage.pk, 'columns': 4},
                                        {'stage_id': self.other_stage.pk, 'continue': False}])
            page.locator('#print-frame').check()
            page.locator('#print-repeat-header').uncheck()
            self.assertTrue(page.locator('#print-pages .print-header').first.is_visible())
            self.assertTrue(all(page.locator('#print-pages .print-header').nth(i).is_hidden() for i in range(1, page.locator('#print-pages .print-header').count())))
            self.assertEqual(len(requests), 3)
            page.select_option('#print-paper', 'A4')
            expect(page.locator('#print-save-status')).to_contain_text('保存できませんでした。印刷は続けられます。')
            self.assertGreater(page.locator('#print-pages .print-page').count(), 0)

    def test_browser_tournament_follows_tournament_and_split_rules(self):
        from playwright.sync_api import sync_playwright
        from .tests import create_tournament_entry
        from .services import generate_tournament_bracket_matches
        following = Stage.objects.create(category=self.category, name='次の決勝', stage_type='tournament', display_order=4)
        bracket = TournamentBracket.objects.create(category=self.category, stage=following, name='次の表',
            use_tournament_defaults=False, layout_type=TournamentBracket.LAYOUT_SINGLE)
        for i in range(4):
            create_tournament_entry(bracket=bracket, pair_code=str(i), display_order=i, player1_name=f'選手{i}')
        generate_tournament_bracket_matches(bracket, 3)
        documents = {}
        for split in (False, True):
            if split:
                bracket.svg_split_count = 2
                bracket.save()
            documents[split] = re.sub(r'<script[^>]*src=[^>]*></script>', '', self.client.get(self.print_url).content.decode())
        scripts = Path(settings.BASE_DIR) / 'core/static/core/js'
        with sync_playwright() as pw, pw.chromium.launch() as browser:
            page = browser.new_page()
            page.route('**/*', lambda route: route.abort())
            for split, html in documents.items():
                page.set_content(html)
                page.add_script_tag(path=str(scripts / 'round_robin_rows.js'))
                page.add_script_tag(path=str(scripts / 'stage_print.js'))
                # Test the first printed tournament's fit decision and its successor independently of leagues.
                for stage in (self.stage, self.other_stage):
                    page.locator(f'[data-stage-control="{stage.pk}"] [data-setting="selected"]').uncheck()
                metrics = page.evaluate('''() => [...document.querySelectorAll('#print-pages svg')].map(svg => ({
                    font: svg.querySelector('.entry-text') ? parseFloat(getComputedStyle(svg.querySelector('.entry-text')).fontSize) * svg.getBoundingClientRect().width / svg.viewBox.baseVal.width : null,
                    page: [...document.querySelector('#print-pages').children].indexOf(svg.closest('.print-page')),
                    role: svg.closest('.print-diagram').dataset.splitRole,
                }))''')
                self.assertTrue(metrics)
                self.assertTrue(all(m['font'] <= metrics[0]['font'] + .1 for m in metrics[1:] if m['font'] is not None), metrics)
                self.assertGreater(metrics[1]['page'], metrics[0]['page'], metrics)
                if not split:
                    self.assertAlmostEqual(metrics[1]['font'], metrics[0]['font'], delta=.1)
                    page.locator(f'[data-stage-control="{following.pk}"] [data-setting="continue"]').check()
                    self.assertTrue(page.locator('#print-pages .print-stage-heading').count() == 2)
                else:
                    blocks = [m for m in metrics if m['role'] == 'block']
                    self.assertEqual(len(blocks), 2)
                    self.assertNotEqual(blocks[0]['page'], blocks[1]['page'])
                    page.locator(f'[data-stage-control="{following.pk}"] [data-setting="winner-placement"]').select_option('together')
                    pages = page.locator('#print-pages .print-page').evaluate_all("nodes => nodes.map(n => [...n.querySelectorAll('.print-diagram')].map(d=>d.dataset.splitRole))")
                    self.assertIn(['block', 'winner'], pages)


from django.test import override_settings


@override_settings(ISCONY_LOGIN_REQUIRED=True, ISCONY_TOURNAMENT_ACCESS_CHECK=True)
class CategoryPrintPermissionTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        from .test_hq_worker import HqWorkerTests
        HqWorkerTests.setUpTestData.__func__(cls)

    def test_view_worker_and_cross_tournament(self):
        from .hq_worker_access import worker_can_use
        self.client.post(reverse('hq_worker_entry', args=[self.worker.entry_token]), {'passcode': self.worker.passcode})
        self.assertEqual(self.client.get(reverse('category_print', args=[self.category.pk])).status_code, 200)
        url = reverse('category_print_settings_api', args=[self.category.pk])
        self.assertEqual(self.client.post(url, data='{"paper":"A3"}', content_type='application/json').status_code, 200)
        self.assertEqual(self.client.put(url, data='{}', content_type='application/json').status_code, 403)
        from .models import Category
        other = Category.objects.create(tournament=self.foreign, name='別部門')
        for name in ('category_print', 'category_print_settings_api'):
            self.assertEqual(self.client.get(reverse(name, args=[other.pk])).status_code, 404)
        self.assertTrue(worker_can_use(self.worker, 'category_print_settings_api', 'POST'))
        self.assertFalse(worker_can_use(self.worker, 'category_print', 'POST'))
        self.assertFalse(worker_can_use(self.worker, 'category_print_settings_api', 'DELETE'))

    def test_worker_return_link_permissions(self):
        from .hq_worker_access import MENU_URLS
        self.client.post(reverse('hq_worker_entry', args=[self.worker.entry_token]),
                         {'passcode': self.worker.passcode})
        final_stage = Stage.objects.create(category=self.category, name='決勝', stage_type='tournament')
        urls = [reverse('category_print', args=[self.category.pk]),
                reverse('league_stage_print', args=[self.category.pk, self.group.stage_id]),
                reverse('tournament_stage_print', args=[self.category.pk, final_stage.pk])]
        for url in urls:
            self.assertContains(self.client.get(url), '← 横断表示へ戻る')
        # All current HQ workers have overview access. Simulate its removal only
        # within this test, retaining actual middleware and template checks.
        with patch.dict(MENU_URLS, {'view': MENU_URLS['view'] - {'category_stage_overview'}}):
            self.assertEqual(self.client.get(reverse('category_stage_overview', args=[self.category.pk])).status_code, 404)
            for url in urls:
                with self.subTest(url=url):
                    self.assertNotContains(self.client.get(url), '← 横断表示へ戻る', status_code=200)

    def test_login_and_owner_boundary(self):
        url = reverse('category_print', args=[self.category.pk])
        api = reverse('category_print_settings_api', args=[self.category.pk])
        self.assertEqual(self.client.get(url).status_code, 302)
        self.assertEqual(self.client.post(api, data='{"paper":"A3"}', content_type='application/json').status_code, 302)
        self.client.force_login(self.other_owner)
        self.assertEqual(self.client.get(url).status_code, 404)
        self.assertEqual(self.client.post(api, data='{"paper":"A3"}', content_type='application/json').status_code, 404)
        self.client.force_login(self.owner)
        self.assertEqual(self.client.get(url).status_code, 200)
        self.assertEqual(self.client.post(api, data='{"paper":"A3"}', content_type='application/json').status_code, 200)

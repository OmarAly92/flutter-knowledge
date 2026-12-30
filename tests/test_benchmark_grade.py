import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from itertools import product
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


class BenchmarkPackageTests(unittest.TestCase):
    def test_mocking_imports_respect_selection_and_dependencies(self):
        with tempfile.TemporaryDirectory() as directory:
            out = Path(directory)
            fixture = out / 'fixture-app'
            fixture.mkdir()
            translations = fixture / 'assets/translations'
            translations.mkdir(parents=True)
            for locale in ['en', 'ar']:
                (translations / f'{locale}.json').write_text('{}')
            cases = [(package, package, declared) for package in ['mockito', 'mocktail']
                     for declared in [True, False]] + [('mockito', 'mocktail', True), ('mockito', None, True)]
            for place, (package, selected, declared) in product(['.flutter-knowledge/config.yaml', 'flutter-knowledge.yaml'], cases):
                with self.subTest(place=place, package=package, selected=selected, declared=declared):
                    run = out / 'runs' / 'branch-forced-t1-r1'
                    if run.exists():
                        shutil.rmtree(run)
                    run.mkdir(parents=True)
                    (fixture / 'pubspec.yaml').write_text('name: app\n')
                    dependencies = f'  {package}: any\n' if declared else ''
                    (run / 'pubspec.yaml').write_text(
                        'name: app\ndev_dependencies:\n  flutter_test:\n    sdk: flutter\n'
                        '  bloc_test: any\n' + dependencies)
                    if selected is not None:
                        config = run / place
                        config.parent.mkdir(exist_ok=True)
                        config.write_text(
                            f'schema_version: 1\npackages:\n  mocking: {selected}\n')
                    (run / 'SKILLS_READ.txt').write_text('flutter-testing/SKILL.md\n')
                    test = run / 'test/feature/trips/data/repository/trips_repository_test.dart'
                    test.parent.mkdir(parents=True)
                    test.write_text(f"import 'package:{package}/{package}.dart';\n"
                                    "import 'package:flutter_test/flutter_test.dart';\n"
                                    'class MockRepository extends Mock {}\nvoid main() {}\n')
                    result = subprocess.run(
                        [sys.executable, str(ROOT / 'benchmark/grade.py'), str(out)],
                        capture_output=True, text=True)
                    self.assertEqual(result.returncode, 0, result.stderr)
                    violations = json.loads((out / 'grades.json').read_text())[
                        'branch-forced-t1-r1']['violations']
                    self.assertNotIn('tests_use_mockito', violations)
                    self.assertEqual(violations.get('test_mocking_package_mismatch', 0),
                                     int(selected is not None and selected != package))
                    self.assertEqual(violations.get('test_deps_missing', 0), int(not declared))

    def grade_translations(self, fixture_en, run_en, run_ar, usage, extra_feature=None, task='t1'):
        with tempfile.TemporaryDirectory() as directory:
            out = Path(directory)
            fixture = out / 'fixture-app'
            run = out / 'runs' / f'branch-forced-{task}-r1'
            for root, en, ar in ((fixture, fixture_en, fixture_en), (run, run_en, run_ar)):
                translations = root / 'assets/translations'
                translations.mkdir(parents=True)
                (translations / 'en.json').write_text(json.dumps(en))
                (translations / 'ar.json').write_text(json.dumps(ar, ensure_ascii=False))
                (root / 'pubspec.yaml').write_text('name: app\n')
            (run / 'SKILLS_READ.txt').write_text('flutter-testing/SKILL.md\n')
            screen = run / 'lib/feature/trips/presentation/trip_details_screen/ui/trip_details_screen.dart'
            screen.parent.mkdir(parents=True)
            screen.write_text(f"Widget build(BuildContext context) => AppText({usage}.tr());\n")
            if extra_feature:
                other = run / f'lib/feature/{extra_feature}/presentation/{extra_feature}_screen/ui/{extra_feature}_screen.dart'
                other.parent.mkdir(parents=True)
                other.write_text("Widget build(BuildContext context) => const SizedBox();\n")
            result = subprocess.run([sys.executable, str(ROOT / 'benchmark/grade.py'), str(out)],
                                    capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            return json.loads((out / 'grades.json').read_text())[f'branch-forced-{task}-r1']

    def grade_files(self, task, files, before=None):
        with tempfile.TemporaryDirectory() as directory:
            out = Path(directory)
            fixture = out / f"fixture-{'skin' if task == 's2' else 'app'}"
            run = out / 'runs' / f'branch-forced-{task}-r1'
            for root in (fixture, run):
                translations = root / 'assets/translations'
                translations.mkdir(parents=True)
                for locale in ['en', 'ar']:
                    (translations / f'{locale}.json').write_text('{}')
                (root / 'pubspec.yaml').write_text('name: app\n')
            (run / 'SKILLS_READ.txt').write_text('flutter-knowledge/SKILL.md\n')
            for rel, source, root in [*((*item, fixture) for item in (before or {}).items()), *((*item, run) for item in files.items())]:
                path = root / rel
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(source)
            result = subprocess.run([sys.executable, str(ROOT / 'benchmark/grade.py'), str(out)],
                                    capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            return json.loads((out / 'grades.json').read_text())[f'branch-forced-{task}-r1']['violations']

    def test_presentation_placement_rules(self):
        violations = self.grade_files('f1', {
            'lib/feature/trips/presentation/widgets/trip_avatar.dart': 'class TripAvatar extends StatelessWidget {}\n',
            'lib/feature/trips/presentation/widget/trip_row.dart': 'class TripRow extends StatelessWidget {}\n',
            'lib/feature/trips/presentation/x_screen/logic/x_board.dart': 'class XBoard {\n  final String name;\n}\n',
            'lib/feature/trips/presentation/x_screen/logic/helpers/x_inputs.dart': 'class XInputs {\n  final String name;\n}\n',
            'lib/feature/trips/presentation/x_screen/logic/helpers/x_tab.dart': "enum XTab {\n  a('a');\n\n  const XTab(this.label);\n\n  final String label;\n}\n",
        })
        self.assertEqual(violations.get('presentation_extra_dir'), 1)
        self.assertEqual(violations.get('logic_loose_file'), 1)
        self.assertEqual(violations.get('data_class_in_logic'), 2)

    def test_only_a_flow_gets_its_stories_unasked(self):
        story = {'test/stories/trips_test.dart': 'void main() {}\n', 'test/support/server.dart': 'class FakeServer {}\n'}
        unit = {'test/feature/trips/logic/trips_cubit_test.dart': 'void main() {}\n'}
        self.assertNotIn('tests_unprompted', self.grade_files('f1', story))
        self.assertIn('tests_unprompted', self.grade_files('f1', story | unit))
        self.assertIn('tests_unprompted', self.grade_files('k1', story))

    def test_design_only_screen_keeps_samples_in_widgets(self):
        base = 'lib/feature/notifications/presentation/notifications_screen/'
        rows = ''.join(f"      NotificationRow(title: '{t}', message: '{m}', time: '{h}'),\n" for t, m, h in [
            ('Trip confirmed', 'Your trip to Cairo is confirmed', '2h ago'),
            ('Price drop', 'Dubai trip is now \\$420', '5h ago'),
            ('Reminder', 'Pack for your Rome trip tomorrow', 'Yesterday'),
            ('Trip completed', 'Rate your trip to Paris', '3 days ago')])
        clean = {
            base + 'ui/notifications_screen.dart':
                'class NotificationsScreen extends StatelessWidget {\n  Widget build(BuildContext context) => '
                'AppScaffold(appBar: GlobalAppbar(titleText: LocaleKeys.notifications.tr()), body: const NotificationsBody());\n}\n',
            base + 'ui/widgets/notifications_body.dart':
                'class NotificationsBody extends StatelessWidget {\n  Widget build(BuildContext context) => Column(children: [\n'
                + rows + '    ]);\n}\n',
        }
        violations = self.grade_files('u1', clean)
        self.assertFalse({k for k in violations if k.startswith('u1_') or k in ('hardcoded_ui_string', 'screen_body_split')})
        faked = dict(clean)
        faked['lib/feature/notifications/data/model/notification_model.dart'] = 'class NotificationModel {\n  final String? title;\n}\n'
        faked[base + 'ui/widgets/notifications_list.dart'] = (
            'class NotificationsList extends StatelessWidget {\n  static const List<String> items = [];\n'
            '  Widget build(BuildContext context) => ListView.builder(itemBuilder: (_, i) => AppText(items[i]));\n}\n')
        violations = self.grade_files('u1', faked)
        self.assertEqual(violations.get('u1_fake_data_layer'), 1)
        self.assertGreaterEqual(violations.get('u1_sample_data_object', 0), 2)

    def test_nested_translation_keys_resolve_through_generated_accessors(self):
        fixture = {'common': {'save': 'Save'}, 'trips': {'title': 'Trips'}}
        grade = self.grade_translations(
            fixture,
            {**fixture, 'trips': {'title': 'Trips', 'delete': 'Delete'}, 'stray': 'Stray'},
            {**fixture, 'trips': {'title': 'رحلات', 'delete': 'حذف'}, 'stray': 'شارد'},
            'LocaleKeys.trips_delete')
        violations = grade['violations']
        self.assertNotIn('locale_key_missing_from_json', violations)
        self.assertNotIn('en_ar_key_mismatch', violations)
        self.assertEqual(violations['translation_key_outside_feature_group'], 1)
        self.assertEqual(grade['info']['ar_real'], 2)
        missing = self.grade_translations(fixture, fixture, fixture, 'LocaleKeys.trips_delete')
        self.assertEqual(missing['violations']['locale_key_missing_from_json'], 1)

    def test_keys_in_another_feature_group_are_flagged(self):
        fixture = {'common': {'save': 'Save'}, 'trips': {'title': 'Trips'}, 'orders': {'title': 'Orders'}}
        grade = self.grade_translations(
            fixture,
            {**fixture, 'tripDetails': {'delete': 'Delete'}, 'orders': {'title': 'Orders', 'x': 'X'},
             'common': {'save': 'Save', 'cancel': 'Cancel'}},
            {**fixture, 'tripDetails': {'delete': 'حذف'}, 'orders': {'title': 'Orders', 'x': 'س'},
             'common': {'save': 'Save', 'cancel': 'إلغاء'}},
            'LocaleKeys.tripDetails_delete', extra_feature='orders')
        self.assertEqual(grade['violations']['translation_key_outside_feature_group'], 2)

    def test_a_key_belongs_to_the_feature_whose_screen_shows_it(self):
        fixture = {'common': {'save': 'Save'}, 'trips': {'title': 'Trips'}}
        en = {**fixture, 'trips': {'title': 'Trips', 'openNotifications': 'Open notifications'}}
        ar = {**fixture, 'trips': {'title': 'Trips', 'openNotifications': 'فتح الإشعارات'}}
        shown = self.grade_translations(fixture, en, ar, 'LocaleKeys.trips_openNotifications', task='u1')
        self.assertNotIn('translation_key_outside_feature_group', shown['violations'])
        unused = self.grade_translations(fixture, en, ar, 'LocaleKeys.trips_title', task='u1')
        self.assertEqual(unused['violations']['translation_key_outside_feature_group'], 1)

    def test_only_the_success_state_itself_is_checked_for_data(self):
        path = 'lib/feature/notes/presentation/notes_screen/logic/notes_state.dart'
        failure = 'final class GetNotesFailureState extends NotesState {\n  final Failure failure;\n}\n'
        for body, hits in (('{}', None), ('{\n}', None), ('{\n  final List<NoteModel> notes;\n}', 1)):
            source = f"part of 'notes_cubit.dart';\n\nfinal class GetNotesSuccessState extends NotesState {body}\n\n{failure}"
            self.assertEqual(self.grade_files('u1', {path: source}).get('data_in_success_state'), hits, body)

    def test_a_state_added_to_an_existing_file_is_still_a_part_of_its_cubit(self):
        path = 'lib/feature/trips/presentation/trips_screen/logic/trips_state.dart'
        added = '\nfinal class RemoveTripLoadingState extends TripsState {\n  const RemoveTripLoadingState();\n}\n'
        for first, hits in (("part of 'trips_cubit.dart';\n\nsealed class TripsState {}\n", None), ('sealed class TripsState {}\n', 1)):
            self.assertEqual(self.grade_files('u1', {path: first + added}, {path: first}).get('state_not_part_of_cubit'), hits, first)

    def test_a_slot_is_explained_beside_it_or_in_the_readme_of_the_skins(self):
        skin, readme = 'lib/core/theme/skin/app_skin.dart', 'assets/skins/README.md'
        before = {skin: 'abstract class AppSkin {\n  Color get accent;\n}\n', readme: '`accent`\n'}
        for note, listed, hits in (('', '`accent`, `premium`\n', None), ('  /// Labels of premium trips.\n', '`accent`\n', None), ('', '`accent`\n', 1)):
            after = {skin: f'abstract class AppSkin {{\n  Color get accent;\n{note}  Color get premium;\n}}\n', readme: listed}
            self.assertEqual(self.grade_files('s2', after, before).get('skin_slot_without_doc'), hits, (note, listed))

    def test_a_failed_fetch_in_a_snackbar_is_counted(self):
        path = 'lib/feature/notes/presentation/notes_screen/ui/notes_screen.dart'
        for state, hits in (('GetNotesFailureState', 1), ('DeleteNoteFailureState', None)):
            for block in ('{{\n            context.showErrorSnackBar(state.failure.message);\n          }}', 'context.showErrorSnackBar(state.failure.message);'):
                source = f'final listener = (context, state) {{\n          if (state is {state}) {block.format()}\n        }};\n'
                self.assertEqual(self.grade_files('u1', {path: source}).get('failed_fetch_in_snackbar'), hits, source)

    def test_a_repeated_update_must_reach_the_screen(self):
        logic = 'lib/feature/trip_filters/presentation/trip_filters_screen/logic/'
        plain = '{\n  const SelectPeriodSuccessState();\n}'
        carrying = '{\n  const SelectPeriodSuccessState(this.period);\n\n  final TripPeriod period;\n}'
        success = '    emit(const SelectPeriodSuccessState());\n'
        loading = '    emit(const SelectPeriodLoadingState());\n'
        for method, body, state, expected in (
            ('selectPeriod(TripPeriod value)', success, plain, {'repeated_update_dropped': 1}),
            ('toggleNotifyMe()', success, plain, {'repeated_update_dropped': 1}),
            ('selectPeriod(TripPeriod value)', loading + success, plain, {}),
            ('resetFilters()', success, plain, {}),
            ('selectPeriod(TripPeriod value)', '    emit(SelectPeriodSuccessState(value));\n', carrying,
             {'data_in_success_state': 1}),
        ):
            hits = self.grade_files('k1', {
                logic + 'trip_filters_cubit.dart': "part 'trip_filters_state.dart';\n\nclass TripFiltersCubit extends "
                                                   f'Cubit<TripFiltersState> {{\n  void {method} {{\n{body}  }}\n}}\n',
                logic + 'trip_filters_state.dart': "part of 'trip_filters_cubit.dart';\n\nfinal class "
                                                   f'SelectPeriodSuccessState extends TripFiltersState {state}\n',
            })
            self.assertEqual({k: hits[k] for k in ('repeated_update_dropped', 'data_in_success_state') if k in hits},
                             expected, (method, body))

    def test_arabic_extra_plural_forms_are_one_key(self):
        fixture = {'common': {'save': 'Save'}, 'trips': {'title': 'Trips'}}
        en_count = {'one': '{} trip', 'other': '{} trips'}
        ar_count = {'zero': 'لا رحلات', 'one': 'رحلة', 'two': 'رحلتان', 'few': '{} رحلات',
                    'many': '{} رحلة', 'other': '{} رحلة'}
        grade = self.grade_translations(
            fixture,
            {**fixture, 'trips': {'title': 'Trips', 'count': en_count}},
            {**fixture, 'trips': {'title': 'رحلات', 'count': ar_count}},
            'LocaleKeys.trips_count')
        violations = grade['violations']
        self.assertNotIn('locale_key_missing_from_json', violations)
        self.assertNotIn('en_ar_key_mismatch', violations)
        self.assertNotIn('translation_key_outside_feature_group', violations)
        self.assertEqual(grade['info']['new_keys'], 1)

    def test_mixed_catalog_is_grouped(self):
        fixture = {'save': 'Save', 'trips': {'title': 'Trips'}}
        grade = self.grade_translations(
            fixture,
            {**fixture, 'deleteTrip': 'Delete', 'trips': {'title': 'Trips', 'price': 'Price'}},
            {**fixture, 'deleteTrip': 'حذف', 'trips': {'title': 'رحلات', 'price': 'السعر'}},
            'LocaleKeys.trips_price')
        violations = grade['violations']
        self.assertEqual(violations['translation_key_outside_feature_group'], 1)
        self.assertNotIn('translation_key_nested_in_flat_catalog', violations)

    def test_flat_catalog_new_keys_stay_flat(self):
        fixture = {'save': 'Save', 'trips': 'Trips', 'tripCount': {'one': '{} trip', 'other': '{} trips'}}
        grade = self.grade_translations(
            fixture,
            {**fixture, 'deleteTrip': 'Delete', 'tripDetails': {'title': 'Trip'}},
            {**fixture, 'deleteTrip': 'حذف', 'tripDetails': {'title': 'رحلة'}},
            'LocaleKeys.deleteTrip')
        violations = grade['violations']
        self.assertNotIn('locale_key_missing_from_json', violations)
        self.assertEqual(violations['translation_key_nested_in_flat_catalog'], 1)
        self.assertNotIn('translation_key_outside_feature_group', violations)


if __name__ == '__main__':
    unittest.main()

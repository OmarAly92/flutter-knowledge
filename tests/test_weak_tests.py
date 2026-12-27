import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest


SCRIPT = Path(__file__).resolve().parents[1] / 'plugins/flutter-knowledge/skills/flutter-testing/scripts/weak_tests.py'
SPEC = importlib.util.spec_from_file_location('weak_tests', SCRIPT)
WEAK = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(WEAK)

CUBIT = '''part 'loan_state.dart';

class LoanCubit extends Cubit<LoanState> {
  Future<void> extend(int weeks) async {
    if (weeks == this.weeks) return;
    emit(const ExtendLoading State());
    final result = await _repository.extend(ExtendParams(id: loan.id, weeks: weeks));
    if (isClosed || !_calls.isLatest(call)) return;
    result.when(
      onSuccess: (response) {
        dueOn = response.data.dueOn;
        emit(const ExtendSuccessState());
      },
      onFailure: (error) => emit(ExtendFailureState(error)),
    );
  }
}
'''.replace('Loading State', 'LoadingState')
SCREEN = '''class LoanBody extends StatelessWidget {
  Widget build(BuildContext context) => BlocBuilder<LoanCubit, LoanState>(
    buildWhen: (_, state) => state is ExtendLoadingState || state is ExtendSuccessState,
    builder: (context, state) => Column(
      children: [
        if (loan.isLate) const LateBadge(),
        PrimaryButton(text: 'a, b)', onPressed: () => cubit.extend(2)),
        BackLink(onTap: () => context.pushReplacementNamed(AppRoutes.loans)),
      ],
    ),
  );
}
'''
MODEL = '''class ExtendParams {
  const ExtendParams({this.id, this.weeks});

  final int? id;
  final int? weeks;

  Map<String, dynamic> toJson() => {'weeks': weeks};
}

class LoanModel {
  factory LoanModel.fromJson(Map<String, dynamic> json) => LoanModel(dueOn: json['due_on']);
}
'''
FOLDER = 'lib/feature/loans/'
SOURCES = {
    FOLDER + 'presentation/loan_screen/logic/loan_cubit.dart': CUBIT,
    FOLDER + 'presentation/loan_screen/ui/widgets/loan_body.dart': SCREEN,
    FOLDER + 'data/model/loan_model.dart': MODEL,
}
FLUTTER = r'''#!PYTHON
import json, os, re, sys, time
wrapper = open('test/weak_test.dart').read()
ids = json.loads(re.search(r'final id in const (\[.*?\])', wrapper)[1])
plan = json.loads(os.environ['PLAN'])
number = 0
def say(**event):
    print(json.dumps(event), flush=True)
for id in ids:
    for name in ('loans: someone extends a loan', 'loans: someone goes back'):
        number += 1
        say(type='testStart', test={'id': number, 'name': f'fault:{id}: {name}'})
        if id in plan['endless']:
            time.sleep(60)
        failed = [id, name] in plan['noticed']
        if failed:
            say(type='error', testID=number, error='reads differently')
        say(type='testDone', testID=number, result='failure' if failed else 'success', hidden=False)
    if id == 0:
        say(type='print', testID=number, message=f"REACHED {plan['reached']}")
'''


class WeakTestsTests(unittest.TestCase):
    def found(self):
        types = WEAK.fields(SOURCES)
        return [{'path': path, 'start': start, 'end': end, 'new': new, 'what': what, 'line': text.count('\n', 0, start) + 1}
                for path, text in SOURCES.items() for start, end, new, what in WEAK.breaks(path, text, types)]

    def test_each_break_keeps_the_code_as_it_was_beside_the_broken_one(self):
        planted = {item['what']: item['new'] for item in self.found()}
        self.assertEqual(planted, {
            'Extend: nothing shows that it is working': 'if (!broken(@)) emit(const ExtendLoadingState())',
            'Extend: a failure is not shown': '(broken(@) ? null : emit(ExtendFailureState(error)))',
            'it goes on although weeks == this.weeks': 'if (!broken(@) && (weeks == this.weeks)) return;',
            'an older reply replaces a newer one': 'if (broken(@) ? isClosed : (isClosed || !_calls.isLatest(call))) return;',
            'dueOn keeps its old value': 'if (!broken(@)) dueOn = response.data.dueOn;',
            'ExtendParams does not get `id`': 'broken(@) ? null : (loan.id)',
            'ExtendParams does not get `weeks`': 'broken(@) ? null : (weeks)',
            'pushReplacementNamed leads nowhere': '(broken(@) ? null : context.pushReplacementNamed(AppRoutes.loans))',
            'going back returns to a screen that is done': '(broken(@) ? context.pushNamed(AppRoutes.loans) : context.pushReplacementNamed(AppRoutes.loans))',
            '`onPressed: () => cubit.extend(2)` does nothing': 'broken(@) ? () {} : (() => cubit.extend(2))',
            '`onTap: () => context.pushReplacementNamed(AppRoutes.loans)` does nothing': 'broken(@) ? () {} : (() => context.pushReplacementNamed(AppRoutes.loans))',
            'the other way round: if (loan.isLate)': '(broken(@)) != (loan.isLate)',
            'the screen does not follow ExtendSuccessState': '|| (!broken(@) && state is ExtendSuccessState)',
            'the server is not told `weeks`': "(broken(@) ? 'weeks_' : 'weeks')",
            '`due_on` of the reply is lost': "[broken(@) ? 'due_on_' : 'due_on']",
        })

    def test_the_chosen_breaks_do_not_overlap_and_a_part_file_gets_its_import_in_its_library(self):
        picked = WEAK.chosen(self.found(), 100)
        for one in picked:
            others = [other for other in picked if other is not one and other['path'] == one['path']]
            self.assertFalse([other for other in others if one['start'] < other['end'] and other['start'] < one['end']])
        self.assertEqual(len(WEAK.chosen(self.found(), 3)), 3)
        state = FOLDER + 'presentation/loan_screen/logic/loan_state.dart'
        sources = {**SOURCES, state: "part of 'loan_cubit.dart';\n\nfinal next = context.pop();\n"}
        [(start, end, new, what)] = WEAK.breaks(state, sources[state], {})
        with tempfile.TemporaryDirectory() as folder:
            copy = Path(folder)
            for path, text in sources.items():
                (copy / path).parent.mkdir(parents=True, exist_ok=True)
                (copy / path).write_text(text)
            WEAK.plant(copy, sources, [{'id': 7, 'path': state, 'start': start, 'end': end, 'new': new, 'what': what}], 'library')
            self.assertIn('if (!broken(7)) context.pop()', (copy / state).read_text())
            self.assertNotIn('fault.dart', (copy / state).read_text())
            self.assertEqual((copy / state).with_name('loan_cubit.dart').read_text(), "import 'package:library/fault.dart';\n" + CUBIT)

    def run_script(self, *arguments, **plan):
        with tempfile.TemporaryDirectory() as folder:
            app, tools = Path(folder) / 'app', Path(folder) / 'tools'
            tools.mkdir()
            for name, text in (('flutter', FLUTTER.replace('PYTHON', sys.executable)), ('dart', '#!/bin/sh\n')):
                (tools / name).write_text(text)
                (tools / name).chmod(0o755)
            for path, text in {**SOURCES, 'pubspec.yaml': 'name: library\n', 'test/stories/loans_test.dart': 'void main() {}\n', '.dart_tool/package_config.json': '{"packages": []}'}.items():
                (app / path).parent.mkdir(parents=True, exist_ok=True)
                (app / path).write_text(text)
            before = {path: path.read_bytes() for path in app.rglob('*') if path.is_file()}
            report = Path(folder) / 'report.json'
            environment = {**os.environ, 'PATH': f'{tools}{os.pathsep}{os.environ["PATH"]}', 'PLAN': json.dumps({'noticed': [], 'endless': [], 'reached': [1, 2], **plan})}
            run = subprocess.run([sys.executable, str(SCRIPT), '--project', str(app), '--code', FOLDER, '--tests', 'test/stories/loans_test.dart', '--parts', '1',
                                  '--json', str(report), *arguments], env=environment, capture_output=True, text=True, timeout=60)
            self.assertEqual({path: path.read_bytes() for path in app.rglob('*') if path.is_file()}, before)
            return run, json.loads(report.read_text()) if report.is_file() else None

    def test_a_copy_keeps_the_code_and_finds_the_packages_beside_the_app(self):
        with tempfile.TemporaryDirectory() as folder:
            top = Path(folder).resolve() / 'whole repo'
            app, copy = top / 'apps/loans', Path(folder).resolve() / 'copy'
            for path in ('pubspec.yaml', 'build/app.dill', 'web/index.html', 'lib/build/house.dart', 'assets/web/globe.svg',
                         'packages/own/pubspec.yaml', 'packages/own/build/own.dill', 'packages/own/lib/own.dart'):
                (app / path).parent.mkdir(parents=True, exist_ok=True)
                (app / path).write_text('')
            shutil.copytree(app, copy, ignore=WEAK.left_out)
            kept = {path.relative_to(copy).as_posix() for path in copy.rglob('*') if path.is_file()}
            self.assertEqual(kept, {'pubspec.yaml', 'lib/build/house.dart', 'assets/web/globe.svg', 'packages/own/pubspec.yaml', 'packages/own/lib/own.dart'})
            with self.assertRaisesRegex(SystemExit, 'flutter pub get'):
                WEAK.take_packages(app, copy)
            places = {'loans': '../apps/loans', 'own': '../apps/loans/packages/own', 'shared': '../packages/shared%20things', 'dio': 'file:///cache/dio-5.0.0'}
            (top / '.dart_tool').mkdir()
            (top / '.dart_tool/package_config.json').write_text(json.dumps({'packages': [{'name': name, 'rootUri': place} for name, place in places.items()]}))
            (top / '.dart_tool/package_graph.json').write_text('{}')
            WEAK.take_packages(app, copy)
            found = json.loads((copy / '.dart_tool/package_config.json').read_text())['packages']
            self.assertEqual({one['name']: one['rootUri'] for one in found},
                             {**places, 'loans': '../.', 'own': '../packages/own', 'shared': (top / 'packages/shared things').as_uri()})
            self.assertTrue((copy / '.dart_tool/package_graph.json').is_file())

    def test_the_report_says_which_breaks_and_which_tests_were_worth_nothing(self):
        run, report = self.run_script('--most', '3', '--each', noticed=[[1, 'loans: someone extends a loan']])
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertRegex(run.stdout, r'^3 breaks in \d files, 1 noticed by 2 tests')
        titles = {1: None, 2: 'A test was there and did not notice:', 3: 'No test went there:'}
        for item in report['breaks']:
            line = f'- {item["path"]}:{item["line"]} {item["what"]}'
            self.assertEqual(line in run.stdout, titles[item['id']] is not None)
            if titles[item['id']]:
                self.assertIn(line, run.stdout.split(titles[item['id']])[1].split('\n\n')[0])
        self.assertIn('-   1   1  loans: someone extends a loan\n-   0   0  loans: someone goes back', run.stdout)
        run, report = self.run_script(noticed=[[0, 'loans: someone goes back']])
        self.assertEqual((run.returncode, report), (1, None))
        self.assertIn('These tests fail without any break: loans: someone goes back', run.stderr)


if __name__ == '__main__':
    unittest.main()

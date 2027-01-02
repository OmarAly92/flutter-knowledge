import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / 'plugins/flutter-knowledge/skills/flutter-review/scripts'
sys.path.insert(0, str(SCRIPTS))

from conventions import text_findings
from new_findings import new_findings

GIT = shutil.which('git')
CARD = 'lib/feature/trips/presentation/trips_screen/ui/widgets/trip_card.dart'


def built(body, before='', after=''):
    return f'class TripCard extends StatelessWidget {{\n{before}  @override\n  Widget build(BuildContext context) {{\n{body}\n    return const AppText();\n  }}\n{after}}}\n'


def widgets(*names):
    return [*names, 'StatelessWidget', 'Widget', 'DiagnosticableTree']


def member(name, returns, above, line, kind='METHOD', **more):
    return {'name': name, 'kind': kind, 'returns': returns, 'above': above, 'line': line, 'isOverride': False, **more}


class DartStructureTests(unittest.TestCase):
    def effects(self, text):
        return [(hit['line'], hit['message'].split(' while ')[0]) for hit in sorted(text_findings(CARD, text), key=lambda one: one['line']) if hit['rule'] == 'build_effect']

    def test_what_a_build_sets_off_is_named_at_its_line(self):
        for body, told in (
            ('    context.read<TripsCubit>().load();', 'load calls the state owner'),
            ('    final cubit = context.read<TripsCubit>();\n    cubit.load();', 'load calls the state owner'),
            ('    final cubit = context.read<TripsCubit>();\n    if (cubit.trips.isEmpty) cubit.load();', 'load calls the state owner'),
            ('    if (isLate) {\n      unawaited(context.read<TripsCubit>().load());\n    }', 'load calls the state owner'),
            ('    for (final trip in trips) {\n      context.read<TripsCubit>().select(trip);\n    }', 'select calls the state owner'),
            ('    setState(() => count = 1);', 'setState changes the state'),
            ('    if (isLate) {\n    } else {\n      showDialog<void>(context: context, builder: (_) => const Late());\n    }', 'showDialog opens something'),
            ('    if (failure != null) ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: text));', 'showSnackBar opens something'),
            ('    if (failure != null) context.showErrorSnackBar(failure);', None),
            ('    if (isDone) Navigator.of(context).pop();', 'pop leaves the screen'),
            ('    if (isDone) context.pushNamed(Routes.home);', 'pushNamed leaves the screen'),
            ('    final cubit = context.read<TripsCubit>();\n    switch (state) {\n      case TripsLoading():\n      case TripsLoaded(count: 1):\n        cubit.load();\n    }', 'load calls the state owner'),
            ('    nameController.text = name;', 'nameController changes a controller'),
            ('    _controller.addListener(update);', '_controller changes a controller'),
            ('    final list = ListView.builder(itemBuilder: (context, index) {\n      if (index == trips.length) context.read<TripsCubit>().loadMore();\n      return const Trip();\n    });', 'loadMore calls the state owner'),
            ('    final view = BlocBuilder<TripsCubit, TripsState>(buildWhen: wanted, builder: (context, state) {\n      if (state is BookSuccessState) Navigator.pop(context);\n      return const Trip();\n    });', 'pop leaves the screen'),
            ('    final view = LayoutBuilder(\n      builder: (context, constraints) {\n        switch (state) {\n          case Late():\n            context.read<TripsCubit>().refresh();\n        }\n        return const Trip();\n      },\n    );', 'refresh calls the state owner'),
        ):
            with self.subTest(body):
                found = self.effects(built(body))
                self.assertEqual([what for _, what in found], [told] if told else [])
                if told:
                    line, = [line for line, _ in found]
                    self.assertIn(told.split()[0], built(body).splitlines()[line - 1])

    def test_what_only_looks_like_it_is_left_alone(self):
        for body in (
            '    final cubit = context.read<TripsCubit>();\n    final trips = cubit.tripsOf(day);\n    final count = context.read<TripsCubit>().countOf(day);',
            '    WidgetsBinding.instance.addPostFrameCallback((_) {\n      context.read<TripsCubit>().load();\n      Navigator.pop(context);\n    });',
            '    Future<void> open() async {\n      await showDialog<void>(context: context, builder: (_) => const Late());\n      context.read<TripsCubit>().load();\n    }',
            '    final button = PrimaryButton(onPressed: () {\n      setState(() {});\n      context.read<TripsCubit>().book();\n      Navigator.pop(context);\n    });',
            '    final button = PrimaryButton(onPressed: () => context.read<TripsCubit>().book(), onLongPress: cubit.hold);',
            '    final view = BlocConsumer<TripsCubit, TripsState>(buildWhen: wanted, listener: (context, state) {\n      if (state is Booked) Navigator.pop(context);\n      nameController.clear();\n    }, builder: (context, state) => const Trip());',
            '    final view = BlocListener<TripsCubit, TripsState>(\n      listenWhen: (_, state) => state is Booked,\n      listener: (context, state) => context.read<TripsCubit>().load(),\n      child: const Trip(),\n    );',
            "    // context.read<TripsCubit>().load();\n    final hint = 'setState(() {}); Navigator.pop(context);';",
            '    final cubit = context.read<TripsCubit>();\n    return cubit.isBusy ? const AppLoader() : TripList(onEnd: cubit.loadMore, onTap: (trip) => cubit.select(trip));',
            '    super.build(context);\n    assert(debugCheckHasMaterial(context));\n    final canPop = Navigator.canPop(context);\n    final navigator = Navigator.of(context);',
            '    final text = controller.text;\n    final isSame = nameController.text == name;',
            '    final sorted = [...trips]..sort((one, other) => one.at.compareTo(other.at));\n    for (final trip in sorted) {\n      rows.add(TripRow(trip: trip));\n    }',
            '    final view = PopScope(canPop: false, onPopInvokedWithResult: (didPop, _) {\n      if (!didPop) Navigator.pop(context);\n    }, child: const Trip());',
            '    final field = ValueListenableBuilder(valueListenable: controller, builder: (context, value, _) => AppText(value.text));',
            '    final cubit = context.read<TripsCubit>();\n    switch (state) {\n      case TripsLoading():\n        return const AppLoader();\n      case TripsLoaded(count: 1):\n      default:\n        final price = isFree ? 0 : cubit.priceOf(trip);\n        return TripTile(trip: cubit.tripAt(index), price: price);\n    }',
            '    final search = Autocomplete<String>(optionsBuilder: (typed) {\n      context.read<TripsCubit>().search(typed.text);\n      return const [];\n    });\n    final cities = SearchAnchor(suggestionsBuilder: (context, controller) {\n      context.read<TripsCubit>().search(controller.text);\n      return const [];\n    }, builder: (context, controller) => const AppText());',
            '    final cubit = context.read<TripsCubit>();\n    final menu = PopupMenuButton<int>(itemBuilder: (context) {\n      cubit.noteMenu();\n      return const [];\n    });',
            '    final cubit = context.read<TripsCubit>();\n    return Column(children: [if (cubit.hasRoom) cubit.rowOf(day), for (final trip in trips) cubit.rowOf(trip), const Text(\'\')]);',
        ):
            with self.subTest(body):
                self.assertEqual(self.effects(built(body)), [])
        outside = built('', before='  void open(BuildContext context) {\n    context.read<TripsCubit>().load();\n    Navigator.pop(context);\n  }\n\n', after='\n  Future<void> load(BuildContext context) async {\n    await context.read<TripsCubit>().load();\n  }\n')
        self.assertEqual(self.effects(outside), [])
        self.assertEqual(self.effects('class TripsCubit extends Cubit<TripsState> {\n  void load() {\n    emit(TripsLoadingState());\n  }\n}\n'), [])

    def test_the_analyzer_says_what_a_member_returns_and_what_a_class_is(self):
        text = """class TripCard extends AppBase {
  Widget _one() => const SizedBox();
  TripRow _two() => const TripRow();
  _three() => const Padding(padding: none);
  String _four() => 'Widget';
  Padding build(BuildContext context) => const Padding(padding: none);
  Widget get shown => const SizedBox();
  Icon get icon => const Icon(add);
}

class TripRow extends AppBase {}

class _Owner extends InheritedWidget {}

class TripOwner extends BaseOwner<TripState> {
  Future<void> load() async {
    await get();
  }
}
"""
        facts = {
            'classes': [{'name': 'TripCard', 'line': 1, 'above': widgets('AppBase')}, {'name': 'TripRow', 'line': 11, 'above': widgets('AppBase')}, {'name': '_Owner', 'line': 13, 'above': ['InheritedWidget', 'ProxyWidget', 'Widget']}, {'name': 'TripOwner', 'line': 15, 'above': ['BaseOwner', 'Cubit', 'BlocBase']}],
            'members': [member('_one', 'Widget', ['Widget'], 2), member('_two', 'TripRow', widgets('TripRow'), 3), member('_three', '', widgets('Padding'), 4), member('_four', 'String', ['String'], 5),
                        member('build', 'Padding', widgets('Padding'), 6), member('shown', 'Widget', ['Widget'], 7, 'GETTER', isOverride=True), member('icon', 'Icon', widgets('Icon'), 8, 'GETTER')],
        }
        told = lambda known: [(hit['rule'], hit['line']) for hit in sorted(text_findings(CARD, text, facts=known), key=lambda one: one['line']) if hit['rule'] in ('widget_method', 'widget_per_file', 'state_naming', 'async_lifecycle')]
        self.assertEqual(told(None), [('widget_method', 2)], 'a pattern knows only what is written there')
        self.assertEqual(told(facts), [('widget_method', 2), ('widget_method', 3), ('widget_method', 4), ('widget_method', 8), ('widget_per_file', 11), ('state_naming', 15), ('async_lifecycle', 15)], 'a helper that builds nothing may stay')
        self.assertEqual(told({'classes': [], 'members': []}), [('widget_method', 2)], 'an analyzer that saw nothing takes nothing away')
        field = 'class AmountController extends TextEditingController {}\n\nclass Kinds {\n  List<DropdownMenuItem<int>> _items() => [];\n}\n'
        facts = {'classes': [{'name': 'AmountController', 'line': 1, 'above': ['TextEditingController', 'ValueNotifier', 'ChangeNotifier']}], 'members': [member('_items', 'List<DropdownMenuItem<int>>', widgets('DropdownMenuItem'), 4)]}
        self.assertEqual([hit for hit in text_findings(CARD, field, facts=facts) if hit['rule'] in ('widget_method', 'state_naming')], [], 'a field has a controller, and a menu takes its items as they are')

    @unittest.skipUnless(GIT, 'git is required')
    def test_what_only_the_analyzer_sees_is_no_news_when_the_last_commit_had_it(self):
        with tempfile.TemporaryDirectory() as folder:
            project = Path(folder)
            path = project / CARD
            path.parent.mkdir(parents=True)
            (project / 'pubspec.yaml').write_text('name: app\n')
            old = 'class TripCard extends AppBase {\n  TripRow _two() => const TripRow();\n\n  int count = 0;\n}\n'
            path.write_text(old)
            git = lambda *args: subprocess.run(['git', '-c', 'user.name=t', '-c', 'user.email=t@example.invalid', *args], cwd=project, check=True, capture_output=True)
            git('init', '-q')
            git('add', '-A')
            git('commit', '-qm', 'base')
            path.write_text(old.replace('  TripRow _two() => const TripRow();\n', '  TripRow _two() => const TripRow(isNew: true);\n\n  TripRow _three() => const TripRow();\n'))
            facts = {CARD: {'classes': [{'name': 'TripCard', 'line': 1, 'above': widgets('AppBase')}], 'members': [member('_two', 'TripRow', widgets('TripRow'), 2), member('_three', 'TripRow', widgets('TripRow'), 4)]}}
            found = new_findings(project, [CARD], facts)
            self.assertEqual([(hit['rule'], hit['line']) for hit in found], [('widget_method', 4)])
            self.assertNotIn('declared', found[0])
            told = subprocess.run([sys.executable, str(SCRIPTS / 'new_findings.py'), '--project', str(project), '--facts', '-', CARD], input=json.dumps(facts), capture_output=True, text=True)
            self.assertEqual(json.loads(told.stdout), found)
            self.assertEqual(new_findings(project, [CARD]), [], 'without the analyzer nothing is guessed')


if __name__ == '__main__':
    unittest.main()

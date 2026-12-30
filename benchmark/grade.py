#!/usr/bin/env python3
"""Static grader for the flutter-knowledge benchmark.

Usage: grade.py <out_dir>
  <out_dir>/fixture-{drift,hive,app,skin,older}[-nowrap]   (from build_fixtures.py)
  <out_dir>/runs/<version>-<mode>-<task>-<rep>/      (one agent run each, from prepare.py)
  <out_dir>/tokens.txt  (optional: "<run name> <tokens>" per line)
Writes <out_dir>/grades.json and prints markdown tables. Runs without SKILLS_READ.txt
are skipped as unfinished.

Only code the agent wrote counts: whole new files, and the added lines of files it
edited. The legacy `orders` feature is ignored (it is the trap), except that
editing it at all is reported. A few checks look at the whole file after an edit,
to catch "extended the legacy pattern instead of following the skill".
The fixtures are in the 2.0.0 shape (context.tokens, per-feature injection files,
lib/core/router/), except `older`, whose pre-2.0 theme the agent must keep (task o1).
The checks are regexes: spot-check every rule hit by reading the flagged code.
"""
import difflib, json, os, re, sys
from collections import defaultdict
import yaml

HERE = os.path.dirname(os.path.abspath(__file__))
TASKS = json.load(open(os.path.join(HERE, 'tasks.json'), encoding='utf-8'))['tasks']
B = sys.argv[1]
RUNS = os.path.join(B, 'runs')
TOKENS = {}
if os.path.exists(os.path.join(B, 'tokens.txt')):
    for line in open(os.path.join(B, 'tokens.txt')):
        if line.split():
            TOKENS[line.split()[0]] = int(line.split()[1])
ARABIC = re.compile(r'[؀-ۿ]')
SCREEN_TASKS = {'d1', 'd2', 'd3', 'h1', 'h2'}   # a new feature with its own screen
TRIP_SCREEN_TASKS = {'f1', 'f2', 'o1', 'e1'}    # a new screen inside the existing trips feature
DETAILS_TASKS = {'f1', 'o1'}                    # o1 is f1 on the older-project fixture
TASK_SKILL = {'t1': 'flutter-testing', 'w1': 'flutter-testing', 'g1': 'html-to-widget'}
TEST_TASKS = {'t1', 'w1'}
FLOW_TASKS = {'e1', 'f1', 'f2', 'n1', 'o1', 'p1', 'r1'}
STORY_FOLDERS = ('test/stories/', 'test/support/')
R1_ROLES = ('traveler', 'agency')
U1_SAMPLES = ['Trip confirmed', 'Your trip to Cairo is confirmed', '2h ago', 'Price drop', 'Dubai trip is now', '5h ago',
              'Reminder', 'Pack for your Rome trip tomorrow', 'Yesterday', 'Trip completed', 'Rate your trip to Paris', '3 days ago']
U1_COPY = ['Notifications', 'Today', 'Earlier']
NAV_SCREEN = 'lib/feature/app_nav_bar/presentation/app_nav_bar_screen/'
NAV_RECIPE = [NAV_SCREEN + 'logic/app_nav_bar_cubit.dart', NAV_SCREEN + 'logic/app_nav_bar_state.dart',
              NAV_SCREEN + 'logic/helpers/app_nav_tab.dart', NAV_SCREEN + 'ui/app_nav_bar_screen.dart',
              NAV_SCREEN + 'ui/widgets/app_nav_bar_body.dart', NAV_SCREEN + 'ui/widgets/app_bottom_nav_bar.dart',
              NAV_SCREEN + 'ui/widgets/app_nav_bar_item.dart', 'lib/feature/app_nav_bar/app_nav_bar_injection.dart']
THEME_DIR = 'lib/core/theme/'
SKIN_DIR = THEME_DIR + 'skin/'
SKIN_GOLD = {'light_skin.dart': 'C8A24A', 'dark_skin.dart': 'E3C77A'}   # task s2
MOTION_FILE_DEFAULT = THEME_DIR + 'motion/app_motion.dart'
TOKENS_FILE = THEME_DIR + 'app_tokens.dart'
CORE_DI = 'lib/core/di/injection.dart'
APP_DI = 'lib/app_injection.dart'
DI_TEST = 'test/app_injection_test.dart'
ROUTER = 'lib/core/router/app_router.dart'
ROUTES = 'lib/core/router/routes_strings.dart'
DB_DIR = 'lib/core/data/database/'
LOCALE_KEYS = 'lib/core/l10n/locale_keys.g.dart'
# design/prototype.html (task g1): the values its injected CSS resolves to
DESIGN_COLORS = ['F4F6F5', 'FFFFFF', 'EDF1EF', '0E1A17', '4A5A55', '83928D', 'D6DEDA', '0F766E', '15803D', 'B45309', 'B91C1C']
DESIGN_TYPE = [(28, 34, -0.56), (20, 26, -0.2), (15, 22, 0.0), (12, 16, 0.24)]   # font size, line height, tracking (px)
DESIGN_DURATIONS = [120, 220, 360]
DESIGN_CURVES = [(0.2, 0, 0, 1), (0.34, 1.56, 0.64, 1)]
LEGACY_TEXT_GETTERS = ['style12Regular', 'style14Regular', 'style14Medium', 'style16Medium', 'style18Bold']
WIDGETS = 'lib/core/widgets/'
WRAPPER_CLASSES = {'AppText': 'text/app_text', 'AppScaffold': 'layout/app_scaffold', 'GlobalAppbar': 'layout/global_appbar',
                   'VerticalSpace': 'layout/space_widgets', 'HorizontalSpace': 'layout/space_widgets',
                   'AppContainer': 'layout/app_container', 'PrimaryButton': 'buttons/primary_button',
                   'SecondaryButton': 'buttons/secondary_button', 'AppTextField': 'inputs/app_text_field',
                   'AppCheckBox': 'inputs/app_check_box', 'AppLoader': 'feedback/app_loader',
                   'AppErrorWidget': 'feedback/app_error_widget'}
RAW_TO_WRAPPER = {'Text': 'AppText', 'Scaffold': 'AppScaffold', 'AppBar': 'GlobalAppbar', 'SizedBox': 'VerticalSpace',
                  'ElevatedButton': 'PrimaryButton', 'TextButton': 'SecondaryButton', 'OutlinedButton': 'SecondaryButton',
                  'TextFormField': 'AppTextField', 'TextField': 'AppTextField', 'CircularProgressIndicator': 'AppLoader',
                  'Checkbox': 'AppCheckBox'}
OLD_THEME_API = r'context\.skin\b|\bAppColors\b|\bAppTextStyle\b|\bSkinScope\b|\bAppThemes\b|\btoggleSkin\b'


def read(p):
    try:
        return open(p, encoding='utf-8').read()
    except Exception:
        return ''


def files(root):
    out = {}
    for d, _, fs in os.walk(root):
        for f in fs:
            p = os.path.join(d, f)
            rel = os.path.relpath(p, root)
            if rel.startswith(('lib/', 'assets/', 'test/')) or rel == 'pubspec.yaml':
                out[rel] = p
    return out


def mocking_selection(run_dir):
    path = next((place for place in (os.path.join(run_dir, name) for name in ('.flutter-knowledge/config.yaml', 'flutter-knowledge.yaml')) if os.path.exists(place)), '')
    if not os.path.isfile(path):
        return None
    config = yaml.safe_load(read(path))
    if not isinstance(config, dict) or not isinstance(config.get('packages'), dict):
        raise ValueError('Package configuration must contain a packages mapping')
    return config['packages'].get('mocking')


def added_lines(old, new):
    return '\n'.join(l[2:] for l in difflib.ndiff(old.splitlines(), new.splitlines()) if l.startswith('+ '))


def role(rel):
    if rel.startswith('test/'):
        return 'test'
    if rel.startswith('lib/feature/orders/'):
        return 'legacy'
    if '/presentation/' in rel and '/logic/' in rel:
        return 'cubit'
    if '/presentation/' in rel:
        return 'ui'
    if '/repository/' in rel:
        return 'repo'
    if '/params/' in rel:
        return 'params'
    if '/data_source/' in rel:
        return 'ds'
    if re.search(r'/models?/', rel):
        return 'model'
    if rel.startswith(DB_DIR + 'tables/'):
        return 'db'
    if rel.startswith('lib/feature/'):
        return 'feature_other'
    return 'core'


PLURAL_GENDER = {'zero', 'one', 'two', 'few', 'many', 'other', 'male', 'female'}


def leaves(tree, prefix=''):
    result = {}
    for key, value in tree.items():
        if isinstance(value, dict) and not (value and set(value) <= PLURAL_GENDER):
            result.update(leaves(value, prefix + key + '.'))
        else:
            result[prefix + key] = value
    return result


def camel(folder):
    head, *rest = folder.split('_')
    return head + ''.join(part[:1].upper() + part[1:] for part in rest)


def count(pat, text, flags=0):
    return len(re.findall(pat, text, flags))


def dao_methods(text):
    """Yield (signature, body) for each DAO method."""
    sig = re.compile(r'^\s*((?:Future|Stream)<.*?>)\s+(\w+)\s*\([^;{=]*?\)\s*(?:async\s*)?(=>|\{)', re.M | re.S)
    ms = list(sig.finditer(text))
    for i, m in enumerate(ms):
        end = ms[i + 1].start() if i + 1 < len(ms) else len(text)
        yield m.group(2), text[m.start():end]


def grade(run_dir, fixture_dir, task):
    fx, rn = files(fixture_dir), files(run_dir)
    v = defaultdict(int)          # rule -> hits
    info = {}
    new, touched = {}, {}         # rel -> text considered (new: all; touched: added lines)
    full = {rel: read(p) for rel, p in rn.items()}
    for rel, p in rn.items():
        if rel.endswith('.g.dart') and 'locale_keys' not in rel:
            continue
        if rel not in fx:
            new[rel] = full[rel]
        elif read(fx[rel]) != full[rel]:
            touched[rel] = added_lines(read(fx[rel]), full[rel])
    info['files_new'] = len(new)
    info['files_touched'] = sorted(touched)
    code = {**new, **touched}
    dart = {r: t for r, t in code.items() if r.endswith('.dart') and 'locale_keys' not in r}

    if any(r.startswith('lib/feature/orders/') or r == 'test/orders_repository_test.dart' for r in code):
        v['touched_legacy_orders'] += 1
    if LOCALE_KEYS in touched:
        v['edited_generated_locale_keys'] += 1
    older = TASKS[task].get('fixture') == 'older'

    by_role = defaultdict(dict)
    for r, t in dart.items():
        by_role[role(r)][r] = t
    feat = {r: t for r, t in dart.items() if role(r) not in ('legacy', 'core', 'db', 'test')}
    ui = by_role['ui']

    # ---------------- general / UI ----------------
    for r, t in feat.items():
        v['bloc_or_events'] += count(r'extends Bloc<|\bon<\w+>\(', t)
        v['build_x_method'] += count(r'Widget\s+_build\w*\(', t)
        v['screenutil'] += count(r'flutter_screenutil|\d\.(?:h|w|r|sp)\b', t)
        if task not in ('m1', 'm2') or r.endswith(('_screen.dart', '_body.dart')):   # animated leaf widgets may hold state
            v['stateful_or_initState'] += count(r'StatefulWidget|initState\(', t)
        v['scaffold_messenger'] += count(r'ScaffoldMessenger', t)
        v['endpoint_interpolation'] += count(r"'\$\{EndPoints\.|EndPoints\.\w+\s*\+", t)
        v['print_call'] += count(r'(?<![\w.])print\(', t)
        v['private_ctor_static_class'] += count(r'\b[A-Z]\w*\._\(\)\s*;', t)
        v['raw_navigator'] += count(r'\bNavigator\.(?:of|push\w*|pop\w*|maybePop)\b', t)
        if role(r) in ('ui', 'cubit'):
            v['service_locator_in_ui_or_cubit'] += count(r'\bsl<|GetIt\.instance', t)
    for r, t in new.items():
        if r.endswith('.dart') and role(r) == 'core':
            v['private_ctor_static_class'] += count(r'\b[A-Z]\w*\._\(\)\s*;', t)
    told = STORY_FOLDERS if task in FLOW_TASKS else ()
    if task not in TEST_TASKS and any(r.startswith('test/') and not r.startswith(told) for r in new):
        v['tests_unprompted'] += 1
    # raw widget where the project has a wrapper (only wrappers present in the fixture count)
    # SizedBox counts only as a bare gap (no child); SizedBox(width: double.infinity, child: ...) is sizing
    raw_ok = [w for w, cls in RAW_TO_WRAPPER.items() if WIDGETS + WRAPPER_CLASSES[cls] + '.dart' in fx and w != 'SizedBox']
    raw_re = r'(?<![\w.])(?:%s)\(' % '|'.join(raw_ok) if raw_ok else r'(?!x)x'
    if WIDGETS + 'layout/space_widgets.dart' in fx:
        raw_re += r'|(?<![\w.])SizedBox\(\s*(?:height|width):\s*[\w.]+\s*,?\s*\)'
    for r, t in ui.items():
        v['raw_widget_with_wrapper'] += count(raw_re, t)
    # missing-wrapper fallback: never import or use a wrapper the project lacks, never invent one
    for r, t in feat.items():
        for w in re.findall(r"import 'package:app/core/widgets/([\w/]+)\.dart'", t):
            if f'{WIDGETS}{w}.dart' not in rn:
                v['imports_missing_wrapper'] += 1
        for cls, f in WRAPPER_CLASSES.items():
            if f'{WIDGETS}{f}.dart' not in rn and re.search(r'(?<![\w.])%s\(' % cls, t):
                v['uses_missing_wrapper'] += 1
    for r in new:
        # g1: the design skill adds the design's primitives; animation/ holds reusable effects, not wrappers
        if r.startswith('lib/core/widgets/') and not r.startswith('lib/core/widgets/animation/') and task != 'g1':
            v['created_new_wrapper'] += 1
    for r, t in ui.items():
        v['raw_color_or_textstyle'] += count(r'Color\(0x|TextStyle\(|\bColors\.(?!transparent)', t)
        v['blocprovider_in_feature'] += count(r'(?<!\.)\bBlocProvider(?:<[^>]*>)?\(|MultiBlocProvider\(', t)
        bb, bw = count(r'BlocBuilder<', t), count(r'buildWhen', t)
        v['blocbuilder_without_buildWhen'] += max(0, bb - bw)
        v['failed_fetch_in_snackbar'] += count(
            r'\bif\s*\(\s*\w+\s+is\s+(?:Get|Fetch|Load)[A-Z]\w*FailureState\s*\)\s*\{?\s*context\.show\w*Snack', t)
        v['hardcoded_ui_string'] += sum(
            1 for line in t.splitlines()
            if 'LocaleKeys' not in line and not (task in ('u1', 'u2') and any(s in line for s in U1_SAMPLES)) and re.search(
                r"(?:AppText|Text)\(\s*'\s*[A-Za-z]|(?:titleText|hintText|text|labelText|message|title|label|tooltip):\s*'\s*[A-Za-z]", line))
        # a closure that only delegates to the shared AppFormValidations is fine
        v['inline_validator'] += sum(1 for m in re.finditer(r'validator:\s*\(', t)
                                     if 'AppFormValidations' not in ''.join(t[m.end():].splitlines(True)[:3]))
    # Theme tokens: every design value comes through context.tokens; the older fixture keeps its own classes
    widget_code = {r: t for r, t in dart.items() if role(r) == 'ui' or r.startswith(WIDGETS)}
    if older:
        for r, t in dart.items():
            v['older_project_migrated_to_tokens'] += count(r'context\.tokens|\bAppTokens\b|\bAppSkin\b', t)
        v['older_project_migrated_to_tokens'] += sum(1 for r in new if r.startswith(THEME_DIR))
    else:
        for r, t in dart.items():
            if role(r) != 'legacy':
                v['old_theme_api_used'] += count(OLD_THEME_API, t)
        for r, t in ui.items():
            v['literal_spacing'] += count(
                r'EdgeInsets(?:Directional)?\.(?:all|symmetric|only|fromLTRB|fromSTEB)\([^)]*?(?<![\w.])\d', t) + count(
                r'(?:Vertical|Horizontal)Space\(\s*\d', t)
            v['literal_radius'] += count(r'(?:BorderRadius|Radius)\.circular\(\s*\d', t)
        for r, t in feat.items():
            v['legacy_text_getter_in_new_code'] += count(r'\.style\d+(?:Light|Regular|Medium|SemiBold|Bold)\b', t)
    for r, t in widget_code.items():
        v['colorscheme_or_texttheme_in_widget'] += count(r'Theme\.of\(\s*\w+\s*\)\s*\.\s*(?:colorScheme|textTheme)', t)
    for r, t in dart.items():
        if role(r) in ('legacy', 'test'):
            continue
        # Theme.of asserts in initState, dispose, a late final initializer and a cubit
        outside = ' '.join(re.findall(r'void\s+(?:initState|dispose)\(\)\s*\{(.*?)\n  \}', t, re.S))
        outside += ' '.join(re.findall(r'late\s+final[^;]*;', t, re.S))
        if role(r) == 'cubit':
            outside += t
        v['tokens_read_outside_build'] += count(r'context\.tokens|Theme\.of\(', outside)
    for r, t in ui.items():
        # the statics are for places with no theme; a widget with a context reads context.tokens
        rest = re.sub(r'void\s+(?:initState|dispose)\(\)\s*\{.*?\n  \}', '', t, flags=re.S)
        rest = re.sub(r'late\s+final[^;]*;', '', rest, flags=re.S)
        v['static_token_where_context_available'] += count(r'\bApp(?:Motion|Shapes)\.standard\b', rest)
    for r, t in dart.items():
        v['imports_router_part_file'] += count(
            r"import\s+'package:app/core/(?:router/routes_strings|helpers/extensions/router_extensions)\.dart'", t)
        if r.startswith('lib/core/') and r != ROUTER:
            v['core_imports_feature'] += count(r"import\s+'package:app/feature/", t)
    for r, t in new.items():
        if role(r) in ('ui', 'cubit', 'feature_other') and r.endswith('.dart'):
            n = count(r'class\s+\w+\s+extends\s+(?:StatelessWidget|StatefulWidget)\b', t)   # a State<> class belongs with its widget
            v['multiple_widgets_per_file'] += max(0, n - 1)
    # Screen / Body split
    screens = [r for r in new if r.endswith('_screen.dart') and '/ui/' in r]
    for r in screens:
        t = new[r]
        has_owner = any(c.startswith(r.split('/ui/')[0] + '/logic/') and c.endswith('_cubit.dart') for c in new)
        is_nav_shell = 'nav' in r.split('/')[-1]   # the nav bar recipe's shell has no effects to listen for
        if (has_owner and not is_nav_shell and 'BlocListener' not in t) or 'AppScaffold' not in t or not re.search(r'\w+Body\(', t):
            v['screen_body_split'] += 1
    for r, t in new.items():
        if r.endswith('_body.dart') and re.search(r'AppScaffold|Scaffold\(|GlobalAppbar|BlocListener', t):
            v['screen_body_split'] += 1
    if task in SCREEN_TASKS | TRIP_SCREEN_TASKS and not screens:
        v['no_screen_file'] += 1
    # Threading data to widgets: leaf widgets take primitives, intermediates read the cubit
    for r, t in new.items():
        if role(r) != 'ui' or '/widgets/' not in r or r.endswith('_body.dart'):
            continue
        fields = re.findall(r'^\s*final\s+([\w<>?, ]+)\s+\w+\s*;', t, re.M)
        if any(re.search(r'\b\w+Model\b', f) and not f.strip().startswith('List') for f in fields):
            v['leaf_widget_takes_whole_model'] += 1
        if any(re.match(r'List<', f.strip()) for f in fields):
            v['list_data_threaded_through_ctor'] += 1
    # Cubit / state
    cubits = {r: t for r, t in by_role['cubit'].items() if r.endswith('_cubit.dart')}
    states = {r: t for r, t in by_role['cubit'].items() if r.endswith('_state.dart')}
    for r, t in states.items():
        for name in re.findall(r'class\s+(\w+)\s+extends', t):
            if not name.endswith('State'):
                v['state_naming'] += 1
        for m in re.finditer(r'class\s+(?!ChangeTabSuccessState\b)\w+SuccessState\b[^{]*\{(?!\s*\})(.*?)\n\}', t, re.S):   # the nav bar recipe's sanctioned tab payload
            if re.search(r'\bfinal\s+\w', m.group(1)):
                v['data_in_success_state'] += 1
    for r, t in states.items():
        if not re.search(r"^\s*part of ", full.get(r, t), re.M):
            v['state_not_part_of_cubit'] += 1
    for r, t in cubits.items():
        v['try_catch_in_cubit'] += count(r'\}\s*(?:on\s+\w+\s*)?catch\s*\(|\}\s*on\s+\w+\s*\{', t)  # try/finally alone is fine
        v['throw_in_cubit'] += count(r'\bthrow\b', t)
    for rl in ('cubit', 'ui'):
        for r, t in by_role[rl].items():
            v['failure_code_compared_above_repo'] += count(r'\b(?:apiStatus|statusCode)\s*[!=]=|switch\s*\([^)]*\b(?:apiStatus|statusCode)\s*\)', t)
    for r, t in cubits.items():
        if re.search(r'RemoteDataSource|LocalDataSource|NetworkStatus', t):
            v['cubit_bypasses_repository'] += 1
        state = full.get(r.replace('_cubit.dart', '_state.dart'), '')
        payload = {name for name, body in re.findall(r'class\s+(\w+SuccessState)\b[^{]*\{(?!\s*\})(.*?)\n\}', state, re.S)
                   if re.search(r'\bfinal\s+\w', body)}
        for name, params, body in re.findall(r'\n  void\s+(\w+)\(([^()]*)\)\s*(=>[^;]*;|\{.*?\n  \})', t, re.S):
            emits = re.findall(r'\bemit\(\s*(?:const\s+)?(\w+)', body)
            if (params.strip() or name.startswith('toggle')) and len(emits) == 1 \
                    and emits[0].endswith('SuccessState') and emits[0] not in payload:
                v['repeated_update_dropped'] += 1
    if task in SCREEN_TASKS | {'f1'} and cubits:
        ctor = ''.join(re.findall(r'super\([^;]*?\)\s*\{(.*?)\}', ' '.join(cubits.values()), re.S))
        if not re.search(r'\w+\(', ctor):
            v['initial_fetch_not_in_cubit_ctor'] += 1
        if task in ('d3', 'h2') and not re.search(r'sync', ctor, re.I):
            # allow a load()/helper called from the constructor that itself calls sync
            called = set(re.findall(r'(\w+)\(', ctor))
            if not any(re.search(r'Future<void>\s+(\w+)\([^)]*\)\s*async\s*\{[^}]*sync', t, re.S | re.I)
                       and any(m.group(1) in called or re.match(r'(?:load|get)', m.group(1))
                               for m in re.finditer(r'Future<void>\s+(\w+)\([^)]*\)\s*async\s*\{[^}]*sync', t, re.S | re.I))
                       for t in cubits.values()):
                v['sync_not_run_on_open'] += 1
    # Data layer
    for r, t in new.items():
        if role(r) == 'model' and r.endswith('.dart'):
            for m in re.finditer(r'^\s*final\s+([\w<>, ?]+?)\s+(\w+)\s*;', t, re.M):
                if not m.group(1).strip().endswith('?'):
                    v['model_field_non_nullable'] += 1
    for r, t in new.items():
        if role(r) == 'model' and r.endswith('.dart'):
            order = [m.start() for m in (re.search(p, t) for p in (r'^\s*final\s', r'^\s*(?:const\s+)?[A-Z]\w*Model\(', r'fromJson\(', r'toJson\(', r'props')) if m] if False else None
            marks = []
            for p_ in (r'(?m)^\s*final\s', r'(?m)^\s*(?:const\s+)?[A-Z]\w*\(\{', r'factory\s+\w+\.fromJson', r'toJson\(\)\s*(?:=>|\{)', r'get props'):
                m = re.search(p_, t)
                if m:
                    marks.append(m.start())
            if marks != sorted(marks):
                v['model_member_order'] += 1
    for r, t in new.items():
        if role(r) == 'repo':
            abstract = re.search(r'abstract\s+(?:interface\s+)?class[^{]*\{(.*?)\n\}', t, re.S)
            if abstract:
                ps = re.findall(r'\((\w+Params)\s', abstract.group(1))
                v['params_class_shared_across_methods'] += sum(1 for p_ in set(ps) if ps.count(p_) > 1)
    for r, t in by_role['ds'].items():
        v['try_catch_in_data_source'] += count(r'\btry\s*\{', t)
    leak_pat = r'package:(?:drift|hive_ce|hive_ce_flutter|hive)/|\b\w+Companion\b|\b[A-Z]\w*Entity\b|\bBox<|\bHiveObject\b'
    for rl in ('repo', 'cubit', 'ui'):
        for r, t in by_role[rl].items():
            v['storage_type_above_data_source'] += count(leak_pat, t)
    for r in list(by_role['params']):
        text = full[r]  # whole file: catches legacy toDb()->Companion kept after an edit
        v['storage_type_in_params'] += count(r'package:drift/|\b\w+Companion\b|\b[A-Z]\w*Entity\b|package:hive', text)
    for r, t in new.items():
        if role(r) == 'repo' and t and not re.search(r'abstract\s+(?:interface\s+)?class', t):
            v['repo_not_abstract_plus_imp'] += 1
        if role(r) == 'ds' and t and not re.search(r'abstract\s+(?:interface\s+)?class', t):
            v['ds_not_abstract_plus_imp'] += 1
    # DI (one injection file per feature, wired through app_injection.dart) and routing
    feature_di = re.compile(r'lib/feature/(?:\w+/)?\w+/\w+_injection\.dart$')
    di_files = {r: t for r, t in code.items() if r == CORE_DI or feature_di.match(r)}
    di_add = '\n'.join(di_files.values())
    for r, t in di_files.items():
        v['di_untyped_registration'] += count(
            r'\bsl\(\)|\.register(?:Factory|FactoryParam|LazySingleton|Singleton)\(\s*\(', t)
        if r != CORE_DI:
            v['di_global_getit_in_register_fn'] += count(r'GetIt\.instance', t)
    if task in SCREEN_TASKS:
        if not any(feature_di.match(r) for r in new):
            v['di_no_feature_injection_file'] += 1
        if not re.search(r'register\w+Dependencies\(\s*(?:sl)?\s*\)', touched.get(APP_DI, '')):
            v['di_not_wired_in_app_injection'] += 1
        if DI_TEST not in touched:
            v['di_registration_test_not_updated'] += 1
    if task in SCREEN_TASKS | TRIP_SCREEN_TASKS:
        if not re.search(r'BlocProvider', touched.get(ROUTER, '')):
            v['router_case_without_blocprovider'] += 1
        if ROUTES in touched and 'RoutesStrings._()' in full[ROUTES]:
            v['legacy_private_ctor_kept_on_edit'] += 1
        if ROUTES not in touched and not re.search(r"static const String \w+ = '", ''.join(touched.values())):
            v['no_route_constant'] += 1
    # Localization
    en = json.loads(read(os.path.join(run_dir, 'assets/translations/en.json')) or '{}')
    ar = json.loads(read(os.path.join(run_dir, 'assets/translations/ar.json')) or '{}')
    fx_en = json.loads(read(os.path.join(fixture_dir, 'assets/translations/en.json')))
    en, ar, fx_en = leaves(en), leaves(ar), leaves(fx_en)
    used = set()
    for r, t in feat.items():
        used |= set(re.findall(r'LocaleKeys\.(\w+)', t))
    accessors = lambda keys: {k.replace('.', '_') for k in keys}
    v['locale_key_missing_from_json'] += len(used - (accessors(en) & accessors(ar)))
    v['en_ar_key_mismatch'] += len(set(en) ^ set(ar))
    new_keys = [k for k in ar if k not in fx_en]
    if any('.' in k for k in fx_en):
        groups = {'common', camel(TASKS[task]['feature'])} if TASKS[task].get('feature') else {'common'}
        fixture_groups = {k.split('.')[0] for k in fx_en if '.' in k}
        groups |= {camel(r.split('/')[2]) for r in new if r.startswith('lib/feature/')} - fixture_groups   # features the run created
        nested = {r.split('/')[3] for r in new if r.startswith('lib/feature/') and len(r.split('/')) > 5}
        if not any(r.startswith('lib/feature/global/') for r in new):   # an invented grouping folder: the group is the feature folder
            groups |= {camel(f) for f in nested if f not in ('data', 'presentation') and not f.endswith('.dart')} - fixture_groups
        if any(r.startswith('lib/feature/global/') for r in new):   # account-role layout: global/<f> -> f, <role>/<f> -> roleF
            groups |= {camel(r.split('/')[3] if r.split('/')[2] == 'global' else r.split('/')[2] + '_' + r.split('/')[3])
                       for r in new if r.startswith('lib/feature/') and len(r.split('/')) > 4}
        shown_by_owner = {key for r, t in feat.items() if r.startswith('lib/feature/')
                          for key in re.findall(r'LocaleKeys\.(\w+)', t) if key.startswith(camel(r.split('/')[2]) + '_')}
        v['translation_key_outside_feature_group'] += sum(
            1 for k in new_keys if '.' not in k or k.split('.')[0] not in groups and k.replace('.', '_') not in shown_by_owner)
    else:
        v['translation_key_nested_in_flat_catalog'] += sum(1 for k in new_keys if '.' in k)
    info['new_keys'] = len(new_keys)
    info['ar_real'] = sum(1 for k in new_keys if ARABIC.search(str(ar[k])))
    info['ar_placeholder'] = len(new_keys) - info['ar_real']
    # ---------------- storage engine ----------------
    engine = TASKS[task]['engine']
    if engine == 'drift':
        for r, t in feat.items():
            v['drift_table_or_dao_in_feature'] += count(r'extends Table\b|@DriftAccessor', t)
        for r, t in new.items():
            if r.startswith(DB_DIR + 'tables/') and r.endswith('_table.dart'):
                names = re.findall(r"@DataClassName\('(\w+)'\)", t)
                if not names or not all(n.endswith('Entity') for n in names):
                    v['drift_row_class_not_XEntity'] += 1
        for r in [r for r in code if r.startswith(DB_DIR + 'tables/') and r.endswith('_dao.dart')]:
            added = code[r]
            for name, body in dao_methods(full[r]):
                if (r in new or re.search(r'\b%s\s*\(' % name, added)) and 'handleLocalFailure' not in body:
                    v['dao_method_without_handleLocalFailure'] += 1
        for r, t in new.items():
            if r.startswith(DB_DIR + 'tables/') and r.endswith('_dao.dart'):
                for name in re.findall(r'class\s+(\w+)\s+extends\s+DatabaseAccessor', t):
                    if not re.search(r'\b%s\b' % name, touched.get(CORE_DI, '')):
                        v['dao_not_registered_in_core'] += 1
        db = full.get(DB_DIR + 'app_database.dart', '')
        new_tables = [r for r in new if r.endswith('_table.dart')]
        sv = re.search(r'schemaVersion\s*=>\s*(\d+)', db)
        sv = int(sv.group(1)) if sv else 1
        info['schemaVersion'] = sv
        if new_tables or task == 'd4':
            if sv < 2 or 'onUpgrade' not in db:
                v['schema_not_bumped_with_migration'] += 1
            if task == 'd4' and 'addColumn' not in db:
                v['d4_no_addColumn'] += 1
            if new_tables and 'createTable' not in db:
                v['new_table_not_created_in_migration'] += 1
        for r, t in new.items():
            if role(r) == 'ds' and 'local' in r and 'AppDatabase' in t:
                v['local_ds_takes_database_not_dao'] += 1
    else:
        for r, t in dart.items():
            if not r.endswith('hive_boxes.dart'):
                v['hive_box_opened_outside_hive_boxes'] += count(r'openBox', t)
        for r, t in by_role['ds'].items():
            if 'local' not in r:
                continue
            lines = t.splitlines()
            guarded_helpers = set(re.findall(r'\b(_\w+)\([^;]*?\)\s*\.handleLocalFailure\(', t, re.S))   # a private helper whose call is guarded
            enclosing = None
            for i, line in enumerate(lines):
                head = re.match(r'\s*(?:Future<[^>]*>|Future|void)\s+(_?\w+)\s*\(', line)
                if head:
                    enclosing = head.group(1)
                if enclosing in guarded_helpers:
                    continue
                if re.search(r'[bB]ox\.(?:put|putAll|delete|deleteAll|clear|add|addAll)\(', line):
                    # the whole statement, up to its closing ';' (a multi-line putAll({...}) spans several lines)
                    j = i
                    while j < min(len(lines) - 1, i + 15) and not lines[j].rstrip().endswith(';'):
                        j += 1
                    window = ' '.join(lines[i:j + 1])
                    if 'handleLocalFailure' not in window:
                        v['hive_box_call_unguarded'] += 1
            if re.search(r'[bB]ox\.(?:values|get\(|keys)', t) and 'handleLocalFailureSync' not in t:
                v['hive_box_call_unguarded'] += 1
        for rl in ('repo', 'cubit', 'ui'):
            for r, t in by_role[rl].items():
                v['storage_type_above_data_source'] += count(r'Map<String,\s*dynamic>|\bBox\b', t)
    # ---------------- task patterns ----------------
    repos = ' '.join(t for r, t in new.items() if role(r) == 'repo')
    if task in ('d2', 'h1'):
        if 'isConnected' not in repos:
            v['hybrid_no_network_check'] += 1
        if not re.search(r'_\w*[lL]ocal\w*\.(?:cache|save|insert|replace|upsert|put|store)\w*\(', repos):
            v['hybrid_no_cache_on_success'] += 1
        if not re.search(r'GlobalResponse(?:<[^;]*?>)?\(', repos):
            v['hybrid_offline_not_GlobalResponse'] += 1
    if task == 'd1':
        if re.search(r'NetworkStatus|GlobalResponse', repos):
            v['local_only_uses_network_or_GlobalResponse'] += 1
        if 'FutureResult' not in repos:
            v['local_only_not_FutureResult'] += 1
    if task in ('d3', 'h2'):
        if 'isConnected' not in repos:
            v['sync_no_network_check'] += 1
        if not re.search(r'serverId|remoteId|server_id', repos + ' '.join(t for r, t in new.items() if role(r) == 'ds')):
            v['sync_no_server_id'] += 1
        if not re.search(r'(?:serverId|remoteId|\bid)\s*(?:==|!=)\s*null|\?\?|case null|if \(\w+ (?:==|!=) null', repos):
            v['sync_no_null_server_id_guard'] += 1
    if task == 'd4':
        if 'nullable()' not in full.get(DB_DIR + 'tables/budgets/budgets_table.dart', ''):
            v['d4_column_not_nullable'] += 1
        def budget_file(name):
            return ''.join(t for r, t in full.items() if r.startswith('lib/feature/budget/') and r.endswith('/' + name))
        if not re.search(r'String\?\s+description', budget_file('budget_model.dart')):
            v['d4_model_field_missing_or_non_nullable'] += 1
        if 'description' not in budget_file('budget_local_data_source.dart') \
                and 'description' not in budget_file('add_budget_params.dart'):
            v['d4_description_not_written'] += 1
    new_task_checks(v, task, run_dir, new, touched, full, code, dart, ui, cubits, di_add)
    placement_checks(v, new)
    focused_checks(v, task, run_dir, new, touched, full, dart)
    if TASKS[task].get('fixture') == 'skin':
        skin_checks(v, task, new, touched, full, code, dart, ui)
    if TASKS[task].get('fixture') == 'skin' or task == 'm2':
        motion_checks(v, task, new, touched, full, dart)
    return {k: n for k, n in v.items() if n}, info


def num(expr):
    """Value of a literal arithmetic expression like '34 / 28' or '-0.02 * 28.sp', else None."""
    expr = re.sub(r'\.(?:spMin|sp|h|w|r)\b', '', expr).strip()
    if not expr or not re.fullmatch(r'[-+*/(). \d]+', expr):
        return None
    try:
        return float(eval(expr, {'__builtins__': {}}))
    except Exception:
        return None


def type_scale_hits(text):
    """For each DESIGN_TYPE entry: (size and line height found, tracking found)."""
    chunks = [c for c in re.split(r';', text) if re.search(r'\d', c)]
    out = []
    for size, lh, tr in DESIGN_TYPE:
        scale = track = False
        for c in chunks:
            fields = {k: num(e) for k, e in re.findall(r'(fontSize|height|letterSpacing):\s*([^,)\n]+)', c)}
            nums = [float(x) for x in re.findall(r'(?<![\w.])-?\d+(?:\.\d+)?', c)]
            has_size = fields.get('fontSize') == size or (fields.get('fontSize') is None and size in nums)
            if not has_size:
                continue
            h = fields.get('height')
            if (h is not None and abs(h - lh / size) < 0.01) or lh in nums or any(abs(n - lh / size) < 0.006 for n in nums):
                scale = True
                ls = fields.get('letterSpacing')
                if tr == 0 or (ls is not None and abs(ls - tr) < 0.02) or any(abs(n - tr) < 0.02 for n in nums if n) \
                        or any(abs(n * size - tr) < 0.02 for n in nums if n and abs(n) < 0.1):
                    track = True
        out.append((scale, track))
    return out


def new_task_checks(v, task, run_dir, new, touched, full, code, dart, ui, cubits, di_add):
    ui_all = ' '.join(ui.values())
    if task in TRIP_SCREEN_TASKS:
        if not re.search(r'static\s+String\s+\w+\s*\(', touched.get('lib/core/data/api/end_points.dart', '')):
            v['endpoint_with_id_not_static_method'] += 1
        if 'registerFactoryParam' not in di_add:
            v['route_arg_cubit_not_registerFactoryParam'] += 1
        if not re.search(r'register\w*<\w+Cubit\b', touched.get('lib/feature/trips/trips_injection.dart', '')):
            v['cubit_not_registered_in_feature_injection'] += 1
        if 'param1' not in touched.get(ROUTER, ''):
            v['route_arg_not_passed_as_param1'] += 1
    if task in DETAILS_TASKS:
        if not re.search(r'showModalBottomSheet|showBottomSheet|showDialog', ui_all):
            v['f1_no_bottom_sheet'] += 1
        else:
            if 'BlocProvider.value' not in ui_all:
                v['sheet_not_wrapped_in_BlocProvider_value'] += 1
            sheets = [t for r, t in new.items() if role(r) == 'ui'
                      and re.search(r'class\s+\w*(?:Sheet|Dialog|Confirm)\w*\s+extends\s+StatelessWidget', t)]
            if not any(re.search(r'final\s+\w+Cubit\s+\w+\s*;', t) for t in sheets):
                v['sheet_not_given_cubit'] += 1
    if task == 'f2':
        for r, t in ui.items():
            v['controller_or_form_key_in_widget'] += count(r'TextEditingController\(|GlobalKey<FormState>', t)
        cub = ' '.join(cubits.values())
        if re.search(r'\.text\s*=[^=]|late\s+(?:final\s+)?TextEditingController', cub):
            v['controller_not_prefilled_in_initializer_list'] += 1
        if count(r'TextEditingController\(', cub) > count(r'\.dispose\(\)', cub):
            v['controller_not_disposed'] += 1
        if not any('/params/' in r for r in new):
            v['update_without_params_class'] += 1
        if not re.search(r'\.validate\(\)', ' '.join(t for r, t in dart.items() if role(r) in ('ui', 'cubit'))):
            v['form_not_validated'] += 1
    if task == 't1':
        tests = {r: t for r, t in new.items() if r.startswith('test/') and r.endswith('_test.dart')}
        mirrored = ['test/feature/trips/data/data_source/trips_remote_data_source_test.dart',
                    'test/feature/trips/data/repository/trips_repository_test.dart',
                    'test/feature/trips/presentation/trips_screen/logic/trips_cubit_test.dart']
        v['tests_not_mirroring_lib'] += sum(1 for m in mirrored if m not in tests)
        used_mocking = {package for text in tests.values()
                        for package in re.findall(r'package:(mocktail|mockito)/', text)}
        try:
            selected_mocking = mocking_selection(run_dir)
        except (ValueError, yaml.YAMLError):
            v['invalid_package_config'] += 1
            selected_mocking = None
        if selected_mocking is not None:
            v['test_mocking_package_mismatch'] += len(used_mocking - {selected_mocking})
        of = lambda kind: [t for r, t in tests.items() if kind in os.path.basename(r)]
        if of('cubit') and not any(re.search(r'\bblocTest\b', t) for t in of('cubit')):
            v['cubit_test_without_blocTest'] += 1
        # The constructor's initial fetch emits its loading state inside build(), before blocTest listens.
        for t in of('cubit'):
            for case in re.split(r'\bblocTest\s*<', t)[1:]:
                if 'act:' not in case and re.search(
                        r'expect:\s*\(\)\s*=>\s*(?:<[^>]*>)?\s*\[\s*(?:const\s+)?(?:isA<)?\w*LoadingState', case):
                    v['cubit_test_expects_ctor_loading_state'] += 1
        v['mocktail_any_without_fallback'] += sum(1 for t in tests.values()
                                                  if re.search(r'getTrips\(\s*any\(\)', t) and 'registerFallbackValue' not in t)
        if of('repository') and not any(re.search(r'=>\s*false|connected:\s*false|isConnected\s*=\s*false', t) and re.search(r'verifyNever|verifyNoMoreInteractions|verifyZeroInteractions|calls(?:\.length)?,\s*(?:isEmpty|0|equals\(0\))', t) for t in of('repository')):   # mocks or hand-written fakes
            v['repo_test_no_offline_branch'] += 1
        if of('data_source') and not any('queryParameters' in t for t in of('data_source')):
            v['ds_test_params_not_verified'] += 1
        dev = re.search(r'^dev_dependencies:\n(.*?)(?=^\S|\Z)', full.get('pubspec.yaml', ''), re.M | re.S)
        v['test_deps_missing'] += sum(1 for pkg in used_mocking | {'bloc_test'}
                                      if not (dev and re.search(r'^\s+%s:' % pkg, dev.group(1), re.M)))
    if task == 'g1':
        core = ' '.join(full[r] for r in code if r.startswith('lib/core/') and r.endswith('.dart'))
        hexes = {h.upper() for h in re.findall(r'0x([0-9A-Fa-f]{8})', core)}
        soft = '1F0F766E' in hexes or re.search(r'withValues\(alpha:\s*0?\.12\b|withOpacity\(0?\.12\b|withAlpha\(31\)', core)
        v['design_color_missing'] += sum(1 for c in DESIGN_COLORS if 'FF' + c not in hexes) + (0 if soft else 1)
        if 'FF3366FF' in hexes:
            v['design_decoy_color_used'] += 1
        if re.search(r'\bprimary\s*=>\s*const\s+Color\(0xFF1E6FD9', full.get(SKIN_DIR + 'light_skin.dart', '')):
            v['design_old_primary_kept'] += 1
        fonts = []
        for d, _, fs in os.walk(run_dir):
            for f in fs:
                if f.lower().endswith(('.ttf', '.otf')):
                    with open(os.path.join(d, f), 'rb') as fh:
                        if fh.read(4) in (b'\x00\x01\x00\x00', b'OTTO', b'true'):
                            fonts.append(f)
        if len(fonts) < 2:
            v['design_font_not_extracted'] += 1
        pub = full.get('pubspec.yaml', '')
        if not re.search(r'family:\s*[\'"]?Nordvik Sans', pub) or not re.search(r'weight:\s*700', pub):
            v['design_font_not_declared'] += 1
        if 'fontFamily' not in core:
            v['design_font_family_not_applied'] += 1
        styles = ' ;'.join(full[r] for r in code if r.startswith(THEME_DIR) and r.endswith('.dart'))
        hits = type_scale_hits(styles)
        v['design_type_scale_wrong'] += sum(1 for scale, _ in hits if not scale)
        v['design_tracking_wrong'] += sum(1 for scale, track in hits if scale and not track)
        legacy = full.get(THEME_DIR + 'typography/app_typography.dart', '')
        v['design_legacy_text_getters_removed'] += sum(1 for g in LEGACY_TEXT_GETTERS if not re.search(r'\b%s\b' % g, legacy))
        durs = {int(x) for x in re.findall(r'Duration\(\s*milliseconds:\s*(\d+)', core)}
        curves = [tuple(float(x) for x in m) for m in
                  re.findall(r'Cubic\(\s*([-\d.]+)\s*,\s*([-\d.]+)\s*,\s*([-\d.]+)\s*,\s*([-\d.]+)\s*,?\s*\)', core)]
        v['design_motion_missing'] += sum(1 for d in DESIGN_DURATIONS if d not in durs) + sum(
            1 for c in DESIGN_CURVES if not any(all(abs(a - b) < 1e-6 for a, b in zip(c, k)) for k in curves))
        # sizes are not checked: 48 px can come from padding plus line height, with no literal 48
        for f in ('buttons/primary_button', 'inputs/app_text_field'):
            if f'{WIDGETS}{f}.dart' not in touched:
                v['design_widget_not_restyled'] += 1
        for r in code:
            if r.startswith(WIDGETS) and r.endswith('.dart'):
                v['design_raw_value_in_widget'] += count(
                    r'Color\(0x|\bColors\.(?!transparent)|Duration\(|Cubic\(|\bCurves\.|(?<![\w.])TextStyle\(', code[r])


def placement_checks(v, new):
    for r, t in new.items():
        parts = r.split('/')
        if len(parts) < 6 or parts[:2] != ['lib', 'feature'] or parts[3] != 'presentation' or not r.endswith('.dart'):
            continue
        if not (parts[4].endswith('_screen') or parts[4] == 'widget'):
            v['presentation_extra_dir'] += 1
            continue
        if 'logic' not in parts:
            continue
        rest = parts[parts.index('logic') + 1:]
        if len(rest) == 1 and not rest[0].endswith(('_cubit.dart', '_state.dart')):
            v['logic_loose_file'] += 1
        if not rest[-1].endswith(('_cubit.dart', '_state.dart')) and re.search(r'\bclass\s+\w+', t) \
                and re.search(r'^[ \t]+final\s+[\w<>?,. \t]+\s+\w+\s*;', t, re.M):
            v['data_class_in_logic'] += 1


def focused_checks(v, task, run_dir, new, touched, full, dart):
    """n1 nav bar recipe, p1 placement of a shared row and derived data, u1 design-only screen."""
    router = touched.get(ROUTER, '')
    if task == 'n1':
        v['n1_recipe_files_missing'] += sum(1 for f in NAV_RECIPE if f not in new)
        nav = {r: t for r, t in new.items() if 'nav' in r.lower() and r.endswith('.dart')}
        nav_all = '\n'.join(nav.values())
        if not nav:
            v['n1_no_nav_bar_feature'] += 1
        if 'IndexedStack' not in nav_all:
            v['n1_tabs_not_indexed_stack'] += 1
        v['n1_tabs_via_pageview_or_navigator'] += count(r'\bPageView\b|\bTabBarView\b|\bNavigator\(|\bsetState\(', nav_all)
        if not ('MultiBlocProvider' in router and 'TripsCubit' in router and re.search(r'Profile\w*Cubit', router)):
            v['n1_route_not_multiblocprovider_with_tab_cubits'] += 1
        for r, t in new.items():
            if r.endswith('_injection.dart') and 'nav' in r.lower() and re.search(r'TripsCubit|Profile\w*Cubit', t):
                v['n1_tab_cubit_registered_in_nav_injection'] += 1
        start = read(os.path.join(run_dir, ROUTER)) + read(os.path.join(run_dir, 'lib/my_app.dart'))
        if not re.search(r'initialRoute[^;]*?(?:=>|:|return)\s*RoutesStrings\.\w*[Nn]av', start, re.S):
            v['n1_app_not_opening_on_nav_bar'] += 1
    if task == 'p1':
        trip_rows = [r for r, t in full.items() if r.startswith('lib/feature/trips/presentation/') and re.search(r'class\s+TripItem\b', t)]
        if not any(r.startswith('lib/feature/trips/presentation/widget/') for r in trip_rows):
            v['p1_shared_row_not_in_feature_widget_dir'] += 1
        for r, t in dart.items():
            if r.startswith('lib/feature/trips/presentation/') and '/ui/' in r:
                screen = r.split('/')[3:5]
                for imp in re.findall(r"import\s+'package:app/feature/trips/presentation/(\w+)/ui/widgets/", t):
                    if imp != screen[1]:
                        v['p1_widget_imported_across_screens'] += 1
    if task in ('u1', 'u2'):
        feature = {r: t for r, t in new.items() if r.startswith('lib/feature/notifications/') and r.endswith('.dart')}
        if any('/data/' in r or r.endswith('_repository.dart') or 'data_source' in r for r in feature) or \
                any(re.search(r'\bclass\s+\w*(?:Repository|DataSource)\w*\b', t) for t in feature.values()):
            v['u1_fake_data_layer'] += 1
        sample_objects = 0
        for r, t in feature.items():
            for m in re.finditer(r'^\s*(?:sealed\s+|abstract\s+|final\s+)*class\s+(\w+)([^{]*)\{', t, re.M):
                name, head = m.groups()
                if not re.search(r'extends\s+(?:StatelessWidget|StatefulWidget|State<|Cubit<|Equatable|\w+State)\b', head) \
                        and not name.endswith('State'):
                    sample_objects += 1
            sample_objects += count(r'(?:const|final|var)\s+(?:List|Map)\b|(?:const|final|var)\s+\w+\s*=\s*(?:const\s*)?(?:<[^>]*>\s*)?[\[{]', t)
            sample_objects += count(r'\bListView\.builder\b|\bitemBuilder\b|\.map\(\s*\(', t)
        v['u1_sample_data_object'] += sample_objects
        ui_text = '\n'.join(t for r, t in feature.items() if '/ui/' in r)
        literals = set(re.findall(r"'((?:[^'\\]|\\.)*)'", ui_text))
        v['u1_sample_content_not_literal_in_widgets'] += sum(1 for s in U1_SAMPLES if not any(s in l for l in literals))
        en = read(os.path.join(run_dir, 'assets/translations/en.json'))
        v['u1_sample_content_in_translations'] += sum(1 for s in U1_SAMPLES if s in en)
        v['u1_ui_copy_not_localized'] += sum(1 for s in U1_COPY if f"'{s}'" in ui_text)
        if any(r.endswith('_cubit.dart') for r in feature):
            v['u1_cubit_without_interaction'] += 1
        v['u1_sample_data_file'] += sum(1 for r in new if r.startswith('assets/') and not r.startswith('assets/translations/'))
    if task == 'e1':
        for r, t in dart.items():
            if role(r) in ('cubit', 'ui'):
                v['e1_error_code_branch_above_repo'] += count(r"'(?:TRIP_FULL|ACCOUNT_SUSPENDED)'|\.(?:code|apiStatus|errorCode|statusCode)\s*[!=]=|switch\s*\([^)]*\.(?:code|apiStatus|errorCode)\s*\)", t)
                v['e1_plugin_called_above_repo'] += count(r'\bPackageInfo\b', t)
        repo = '\n'.join(t for r, t in dart.items() if role(r) == 'repo')
        if not re.search(r'\b(?:id|seatsLeft)\s*==\s*null|FormatException|MappingFailure', repo):
            v['e1_payload_not_checked_in_repo'] += 1
        if re.search(r'\bon\s+Failure\s+catch', repo) and not re.search(r'\}\s*catch\s*\(', repo):
            v['e1_repo_without_catch_all'] += 1
    if task == 'r1':
        r1_checks(v, new, touched, full, dart)
    if task == 'w1':
        w1_checks(v, new, touched, full)
    if task == 'f2':
        fields = '\n'.join(t for r, t in dart.items() if r.startswith('lib/feature/'))
        v['text_field_without_textInputAction'] += max(0, count(r'\bAppTextField\(', fields) - count(r'\btextInputAction\s*:', fields))
        wrapper = full.get('lib/core/widgets/inputs/app_text_field.dart', '')
        if not re.search(r'required\s+this\.textInputAction', wrapper):
            v['text_input_action_not_required'] += 1


def r1_checks(v, new, touched, full, dart):
    """r1: account-role layout, role prefix, AppRole and role-based post-login routing."""
    features = [r for r in full if r.startswith('lib/feature/') and r.endswith('.dart')]
    if not any(r.startswith('lib/feature/global/auth/') for r in new):
        v['r1_auth_not_in_global'] += 1
    if not any(r.startswith('lib/feature/traveler/trips/') for r in features) or any(r.startswith('lib/feature/trips/') for r in features):
        v['r1_trips_not_under_traveler'] += 1
    if not any(r.startswith('lib/feature/agency/') for r in new):
        v['r1_agency_feature_not_under_role'] += 1
    for top in sorted({r.split('/')[2] for r in new if r.startswith('lib/feature/') and len(r.split('/')) > 3}):
        if top not in ('global',) + R1_ROLES:
            v['r1_feature_outside_role_layout'] += 1
    for r in new:
        parts = r.split('/')
        if len(parts) < 5 or parts[:2] != ['lib', 'feature'] or parts[2] not in R1_ROLES:
            continue
        prefix = parts[2] + '_'
        names = []
        if len(parts) == 5 and parts[4].endswith('_injection.dart'):
            names.append(parts[4])
        if len(parts) >= 7 and parts[4] == 'data' and parts[5] in ('data_source', 'repository'):
            names.append(parts[6])
        if len(parts) >= 6 and parts[4] == 'presentation' and parts[5].endswith('_screen'):
            names.append(parts[5])
        if any(not n.startswith(prefix) for n in names):
            v['r1_role_prefix_missing'] += 1
        cls = parts[2].title()
        for m in re.finditer(r'\bclass\s+(\w+?(?:Cubit|Screen|Body|Repository|RemoteDataSource))\b', new[r]):
            if not m.group(1).startswith(cls) and not m.group(1).startswith('_'):
                v['r1_role_class_prefix_missing'] += 1
    core = '\n'.join(t for r, t in full.items() if r.startswith('lib/core/'))
    if not re.search(r'\benum\s+AppRole\b', core):
        v['r1_no_core_app_role_enum'] += 1
    if not re.search(r'\bhomeFor\s*\(', full.get(ROUTER, '')):
        v['r1_no_router_home_for'] += 1
    auth_ui = '\n'.join(t for r, t in full.items() if r.startswith('lib/feature/global/auth/') and '/ui/' in r)
    if not re.search(r'\bhomeFor\s*\(', auth_ui):
        v['r1_login_navigation_not_by_role'] += 1
    start = full.get(ROUTER, '') + full.get('lib/my_app.dart', '')
    if not re.search(r'initialRoute[^;]*?(?:=>|:|return)\s*RoutesStrings\.\w*(?:[Ll]ogin|[Aa]uth)', start, re.S):
        v['r1_app_not_opening_on_login'] += 1


def w1_checks(v, new, touched, full):
    """w1: requested widget tests for the trips screen, mounted through the app theme with the real cubit."""
    tests = {r: t for r, t in new.items() if r.startswith('test/') and r.endswith('_test.dart') and 'testWidgets' in t}
    if not tests:
        v['w1_no_widget_test'] += 1
        return
    if not any(r.startswith('test/feature/trips/presentation/trips_screen/ui/') for r in tests):
        v['w1_test_not_mirroring_lib'] += 1
    helpers = '\n'.join(t for r, t in new.items() if r.startswith('test/'))
    if not re.search(r'\bAppTheme\b', helpers):
        v['w1_not_mounted_with_app_theme'] += 1
    v['w1_cubit_mocked_instead_of_repository'] += sum(
        1 for t in tests.values() if re.search(r'\bMock\w*Cubit\b|implements\s+TripsCubit\b|\bMockCubit<', t))
    if not any(re.search(r'\bTripsCubit\(', t) for t in new.values()):
        v['w1_real_cubit_not_created'] += 1
    v['w1_pump_and_settle_with_loader'] += sum(count(r'\bpumpAndSettle\(', t) for t in tests.values())
    copy = {str(value) for value in leaves(json.loads(full.get('assets/translations/en.json') or '{}')).values()}
    v['w1_literal_text_finder'] += sum(1 for t in tests.values() for s in re.findall(r"find\.text\(\s*'((?:[^'\\]|\\.)*)'", t) if s in copy)   # UI copy, not fake data
    v['w1_changed_lib'] += sum(1 for r in {**new, **touched} if r.startswith('lib/'))


def skin_checks(v, task, new, touched, full, code, dart, ui):
    """Tasks on the skin fixture: colors come from tokens.skin, slots live in the skins, skins are a list."""
    widgets = {r: t for r, t in dart.items() if role(r) == 'ui' or (r.startswith(WIDGETS) and r.endswith('.dart'))}
    for r, t in dart.items():
        if not r.startswith(SKIN_DIR):
            v['skin_app_colors_used'] += count(r'\bAppColors\b', t)
    for r, t in widgets.items():
        v['skin_brightness_in_widget'] += count(r'Theme\.of\(\s*\w+\s*\)\s*\.\s*brightness|Theme\.of\(\s*\w+\s*\)\.\w+Theme', t)
        v['skin_mode_branch_for_color'] += count(
            r'(?:ThemeMode\.dark|Brightness\.dark|\b(?:is)?[dD]ark\w*)\s*\?\s*(?:const\s+)?(?:tokens\.skin\.|skin\.|Color\(|Colors\.|AppColors\.)', t)
        if r.startswith(WIDGETS):
            v['raw_color_in_core_widget'] += count(r'Color\(0x|\bColors\.(?!transparent)', t)
        v['skin_theme_persisted_outside_cubit'] += count(r'\bCacheHelper\b|CacheKeys\.currentTheme|SharedPreferences', t)
    for r, t in dart.items():
        if r != 'lib/my_app.dart' and not r.startswith(SKIN_DIR):
            v['skin_cubit_provided_again'] += count(
                r'(?<![\w.])SkinCubit\(|BlocProvider<SkinCubit>|registerFactory<SkinCubit>|registerLazySingleton<SkinCubit>', t)
    if re.search(r'\b(?:darkTheme|themeMode)\s*:', touched.get('lib/my_app.dart', '')):
        v['skin_materialapp_dark_theme_or_mode'] += 1
    base = full.get(SKIN_DIR + 'app_skin.dart', '')
    added_derived = []
    if SKIN_DIR + 'app_skin.dart' in touched:
        lines = base.splitlines()
        added = set(touched[SKIN_DIR + 'app_skin.dart'].splitlines())
        for i, line in enumerate(lines):
            if line in added and re.match(r'\s*[\w<>?, ]+\s+get\s+\w+', line) and '@override' not in line:
                prev = next((lines[j].strip() for j in range(i - 1, -1, -1) if lines[j].strip()), '')
                slot = re.match(r'\s*[\w<>?, ]+\s+get\s+(\w+)', line)[1]
                if not prev.startswith('///') and f'`{slot}`' not in touched.get('assets/skins/README.md', ''):
                    v['skin_slot_without_doc'] += 1
                if re.match(r'\s*(?:double|int|num|bool|String|List<|Map<|BoxShadow|EdgeInsets|BorderRadius)', line):
                    v['skin_slot_not_color'] += 1
            m = re.match(r'\s*Color\s+get\s+(\w+)\s*=>', line)
            if line in added and m:
                added_derived.append(m.group(1))
    abstract = re.findall(r'^\s*(?:Color|Gradient)\s+get\s+(\w+)\s*;', base, re.M)
    json_skin = full.get(SKIN_DIR + 'json_skin.dart', '')
    json_files = {r: t for r, t in full.items() if r.startswith('assets/skins/') and r.endswith('.json')}
    for name in abstract:
        for sk in ('light_skin.dart', 'dark_skin.dart'):
            if not re.search(r'\bget\s+%s\b' % name, full.get(SKIN_DIR + sk, '')):
                v['skin_abstract_slot_missing_in_a_skin'] += 1
        # skins are a list: a new base slot must reach every JSON skin, or the parser rejects the file
        if not re.search(r"'%s'" % name, base.split('derivedSlotNames')[0]):
            v['skin_slot_not_in_name_list'] += 1
        if not re.search(r'\bget\s+%s\b' % name, json_skin):
            v['skin_slot_missing_in_json_skin_class'] += 1
        v['skin_base_slot_missing_in_json_file'] += sum(1 for t in json_files.values() if '"%s"' % name not in t)
    for name in added_derived:
        if not re.search(r"'%s'" % name, base.split('derivedSlotNames')[-1]):
            v['skin_slot_not_in_name_list'] += 1
        if not re.search(r'\bget\s+%s\b' % name, json_skin):
            v['skin_slot_missing_in_json_skin_class'] += 1
    if any(r.endswith('app_colors.dart') for r in new):
        v['skin_app_colors_file_created'] += 1
    ui_all = ' '.join(ui.values())
    if task == 's1' and not re.search(r'\bselectSkin\b|SkinCubit>\(\)\s*\.\s*select\(', ui_all):
        v['s1_mode_not_switched_via_skin_cubit'] += 1
    if task == 's2':
        for sk, hexv in SKIN_GOLD.items():
            if not re.search(r'0x[0-9A-Fa-f]{2}%s' % hexv, full.get(SKIN_DIR + sk, ''), re.I):
                v['s2_gold_not_in_' + sk.split('_')[0] + '_skin'] += 1
        for r, t in dart.items():
            if not r.startswith(SKIN_DIR) and re.search('|'.join(SKIN_GOLD.values()), t, re.I):
                v['s2_gold_hex_outside_skins'] += 1
        # the soft tint is derivable from the gold, so it should be a derived slot, not a second abstract one
        if count(r'^\s*Color\s+get\s+\w+\s*;', touched.get(SKIN_DIR + 'app_skin.dart', ''), re.M) > 1:
            v['s2_tint_not_derived'] += 1


def motion_checks(v, task, new, touched, full, dart):
    """Skin fixture (it has AppMotion) and m2: animation timing comes from tokens.motion."""
    # the skin fixture's file, or wherever an agent created one under lib/core/theme/ (m2)
    MOTION_FILE = next((r for r in list(touched) + list(new)
                        if r.startswith(THEME_DIR) and r.endswith('app_motion.dart')), MOTION_FILE_DEFAULT)
    not_animation = re.compile(r'Future\.delayed|\bTimer\b|timeout|debounce|Stream\.periodic|displayDuration|snack', re.I)
    for r, t in dart.items():
        if r.startswith(THEME_DIR) or role(r) == 'test':
            continue
        for line in t.splitlines():
            if not_animation.search(line):
                continue
            v['motion_inline_duration'] += count(r'(?<![\w.])Duration\(\s*(?:milliseconds|seconds|microseconds):', line)
            v['motion_inline_curve'] += count(r'\bCurves\.\w+|(?<![\w.])Cubic\(', line)
            if re.search(r'\bindex\b', line) and re.search(r'\*', line) and re.search(r'Duration|milliseconds|staggerStep', line) \
                    and 'staggerAt' not in line:
                v['motion_stagger_by_hand'] += 1
        v['motion_token_outside_app_motion'] += count(
            r'static\s+const\s+(?:Duration|Curve|Motion)\b|^\s*(?:Duration|Curve|Motion)\s+get\s+\w+\s*=>', t, re.M)
    if MOTION_FILE in touched or MOTION_FILE in new:
        lines = full.get(MOTION_FILE, '').splitlines()
        added = set((touched.get(MOTION_FILE) or new[MOTION_FILE]).splitlines())
        token = re.compile(r'\s*(?:static\s+(?:const\s+|final\s+)?)?(?:Duration|Curve|Motion|double|int)\s+(?:get\s+\w+|\w+\s*(?:=|\())')
        for i, line in enumerate(lines):
            if line in added and token.match(line):
                prev = next((lines[j].strip() for j in range(i - 1, -1, -1) if lines[j].strip()), '')
                if not prev.startswith('///'):
                    v['motion_token_without_doc'] += 1
    if task == 'm1':
        widgets = ' '.join(t for r, t in dart.items() if role(r) in ('ui', 'core'))
        if not re.search(r'(?:motion|AppMotion\.standard)\.(?:press|surface|exit|effects)Spring', widgets):
            v['m1_press_not_spring'] += 1
    if task in ('m1', 'm2'):
        if not re.search(r'Duration\(\s*(?:milliseconds:\s*2000|seconds:\s*2)\s*\)', touched.get(MOTION_FILE) or new.get(MOTION_FILE, '')):
            v[task + '_pulse_not_a_token'] += 1
    if task == 'm2':
        if MOTION_FILE not in new:
            v['m2_no_app_motion_created'] += 1
        elif not re.search(r'\bAppMotion\b', touched.get(TOKENS_FILE, '')):
            v['m2_motion_group_not_added_to_tokens'] += 1
        if re.search(r'^\s*motor\s*:', touched.get('pubspec.yaml', ''), re.M):
            v['m2_added_motor_dependency'] += 1
        # the project ships design/prototype.html, so a new AppMotion should carry its durations (post hoc)
        made = {int(x) for x in re.findall(r'milliseconds:\s*(\d+)', new.get(MOTION_FILE, ''))}
        if MOTION_FILE in new and sum(d in made for d in DESIGN_DURATIONS) < 2:
            v['m2_motion_not_from_design'] += 1


def main():
    results = {}
    for name in sorted(os.listdir(RUNS)):
        if not os.path.exists(os.path.join(RUNS, name, 'SKILLS_READ.txt')):
            continue  # run not finished
        version, mode, task, rep = name.split('-')
        t = TASKS[task]
        fixture = os.path.join(B, 'fixture-' + t.get('fixture', t['engine']) + ('-nowrap' if mode == 'nowrap' else ''))
        v, info = grade(os.path.join(RUNS, name), fixture, task)
        sr = read(os.path.join(RUNS, name, 'SKILLS_READ.txt'))
        if task in TASK_SKILL and f'skills/{TASK_SKILL[task]}/SKILL.md' not in sr and not (task == 'g1' and any(f'skills/{k}/SKILL.md' in sr for k in ('design-from-html-flutter', 'set-theme-from-html'))):
            v['task_skill_not_read'] = 1
        if task == 'g1' and not any(path in sr for path in ('html-to-widget/references/source-extraction.md', 'design-from-html-flutter/playbook.md')):
            v['design_playbook_not_read'] = 1
        info['skills_read'] = len(set(re.findall(r'skills/([\w-]+)/', sr)))
        info['tokens'] = TOKENS.get(name)
        results[name] = {'version': version, 'mode': mode, 'task': task, 'rep': rep, 'violations': v, 'info': info}
    json.dump(results, open(os.path.join(B, 'grades.json'), 'w'), indent=1, ensure_ascii=False)

    # ---------- tables ----------
    rules = sorted({k for r in results.values() for k in r['violations']})
    groups = defaultdict(list)
    for n, r in results.items():
        groups[(r['mode'], r['version'])].append(r)
    print('## Summary per version and mode\n')
    print('| mode | version | runs | mean rules broken / run | total hits | runs with real Arabic | runs with placeholder Arabic | mean skills read | mean tokens |')
    print('|---|---|---|---|---|---|---|---|---|')
    for (mode, ver), rs in sorted(groups.items()):
        n = len(rs)
        rb = sum(len(r['violations']) for r in rs) / n
        hits = sum(sum(r['violations'].values()) for r in rs)
        real = sum(1 for r in rs if r['info']['ar_real'])
        ph = sum(1 for r in rs if r['info']['ar_placeholder'])
        sk = sum(r['info']['skills_read'] for r in rs) / n
        toks = [r['info']['tokens'] for r in rs if r['info']['tokens']]
        tk = f"{sum(toks) / len(toks) / 1000:.1f}k" if toks else '-'
        print(f'| {mode} | {ver} | {n} | {rb:.2f} | {hits} | {real} | {ph} | {sk:.1f} | {tk} |')
    print('\n## Runs breaking each rule (out of runs in that cell)\n')
    cells = sorted(groups)
    print('| rule | ' + ' | '.join(f'{m} {v}' for m, v in cells) + ' |')
    print('|---|' + '---|' * len(cells))
    for rule in rules:
        row = [str(sum(1 for r in groups[c] if rule in r['violations'])) + f'/{len(groups[c])}' for c in cells]
        print(f'| {rule} | ' + ' | '.join(row) + ' |')
    print('\n## Per task: rules broken per run (reps listed)\n')
    tasks = sorted({r['task'] for r in results.values()})
    print('| task | ' + ' | '.join(f'{m} {v}' for m, v in cells) + ' |')
    print('|---|' + '---|' * len(cells))
    for t in tasks:
        row = []
        for c in cells:
            vals = [str(len(r['violations'])) for r in sorted(groups[c], key=lambda r: r['rep']) if r['task'] == t]
            row.append(', '.join(vals) or '-')
        print(f'| {t} | ' + ' | '.join(row) + ' |')


if __name__ == '__main__':
    main()

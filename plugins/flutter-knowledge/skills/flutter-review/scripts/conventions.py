import json
import re
from functools import lru_cache
from pathlib import Path

from checks import finding
from build_effects import build_effects
from dart_source import expression_end, read_source, scan_dart
from token_audit import arguments, closing


FEATURE_ROOT_ENTRIES = ('data', 'presentation')


def role_findings(parts, relative):
    if len(parts) < 4 or parts[:2] != ['lib', 'feature']:
        return [], None
    if parts[3] in FEATURE_ROOT_ENTRIES or parts[3].endswith('_injection.dart'):
        return [finding('role_layout', 'review', 'This app uses the account-role layout: features live in lib/feature/global/<feature>/ or lib/feature/<role>/<feature>/, never directly under lib/feature/.', relative)], None
    role, feature = parts[2], parts[3]
    if role == 'global' or len(parts) < 5:
        return [], parts[:4]
    prefix = role + '_'
    names = []
    if len(parts) == 5 and parts[4].endswith('_injection.dart'):
        names.append(parts[4])
    if len(parts) >= 7 and parts[4] == 'data' and parts[5] in ('data_source', 'repository'):
        names.append(parts[6])
    if len(parts) >= 6 and parts[4] == 'presentation' and parts[5].endswith('_screen'):
        names.append(parts[5])
    if any(not name.startswith(prefix) for name in names):
        return [finding('role_prefix', 'review', f'Names derived from a role feature start with its role: lib/feature/{role}/{feature}/ uses {prefix}{feature}_injection.dart, {prefix}{feature}_repository.dart and {prefix}<screen>_screen/ with {role.title().replace("_", "")}-prefixed classes.', relative)], parts[:4]
    return [], parts[:4]


def placement_findings(relative, code, role_layout=False):
    parts = relative.split('/')
    hits = []
    if role_layout:
        hits, root = role_findings(parts, relative)
        if root is None:
            return hits
        parts = ['lib', 'feature'] + parts[3:]
    return hits + feature_placement(parts, relative, code)


def feature_placement(parts, relative, code):
    if len(parts) < 6 or parts[:2] != ['lib', 'feature'] or parts[3] != 'presentation':
        return []
    top = parts[4]
    if not (top.endswith('_screen') or top == 'widget'):
        return [finding('file_placement', 'review', 'presentation/ holds only <screen>_screen/ dirs and widget/ for widgets shared by screens of this feature; cross-feature widgets go in lib/core/widgets/<role>/.', relative)]
    if 'logic' not in parts:
        return []
    rest = parts[parts.index('logic') + 1:]
    if len(rest) == 1 and not rest[0].endswith(('_cubit.dart', '_state.dart')):
        return [finding('file_placement', 'review', 'logic/ holds only the cubit, its state and helpers/; move builders, formatters and constants to logic/helpers/ and data classes to data/model/.', relative)]
    if rest and rest[0] == 'helpers' and re.search(r'\bclass\s+\w+', code):
        match = re.search(r'^[ \t]+final\s+[\w<>?,. \t]+\s+\w+\s*;', code, re.MULTILINE)
        if match:
            return [finding('file_placement', 'review', 'A class with fields is an XModel in data/model/ or an XParams in data/model/params/, not a logic helper.', relative, code.count('\n', 0, match.start()) + 1)]
    return []


NEW_CODE_RULES = frozenset({
    'widget_method', 'builder_filter', 'text_input_action', 'screenutil_import', 'static_constructor', 'untyped_locator',
    'fetch_failure_snackbar', 'joined_text', 'stale_const', 'typed_digits', 'material_ui_texts', 'raw_navigator', 'widget_per_file',
    'build_effect',
})
BUILDS = {'StatelessWidget', 'StatefulWidget', 'ConsumerWidget', 'ConsumerStatefulWidget', 'HookWidget'}
STATE_OWNERS = {'Cubit', 'Bloc', 'Notifier', 'AutoDisposeNotifier', 'ChangeNotifier'}
OWNERS_THROUGH_OTHERS = STATE_OWNERS - {'ChangeNotifier'}
PARTS_OF_A_MENU = {'DropdownMenuItem', 'PopupMenuEntry', 'PopupMenuItem', 'PopupMenuDivider', 'CheckedPopupMenuItem'}
SDK_DELEGATES = re.compile(r'\blocalizationsDelegates\s*:\s*(?:context\s*\.\s*localizationDelegates\b|\w+\s*\.\s*localizationsDelegates\b|\[)')
STATE_BUILDER = re.compile(r'\bBloc(?:Builder|Consumer|Selector)\s*<[^;{}]*?>\s*\(')
UNSEEN_STRING = re.compile(r'''(?:[=!]=\s*|\w\[)(['"])(?:(?!\1).)*\1|(['"])(?:(?!\2).)*\2(?=\s*(?:\.\s*tr\b|[=!]=))''')
CONSTANT = re.compile(r'\bconst\s+(?:<\w+>\s*)?(?:[A-Z][\w.]*\s*\(|\[)')
WIDGET_FUNCTION = re.compile(
    r'^[ \t]*(?:static[ \t]+)?(?:Widget|PreferredSizeWidget|List<Widget>)\??[ \t]+'
    r'(?:get[ \t]+(_\w+)|(_\w+)[ \t]*(?:<[^>(]*>)?\(|(\w+)[ \t]*(?:<[^>(]*>)?\((?:[^()]|\([^()]*\))*\)\s*(?:=>|\{))', re.MULTILINE)
WIDGET_CLASS = re.compile(r'^class\s+(\w+)(?:<[^{]*?>)?\s+extends\s+(?:StatelessWidget|StatefulWidget|ConsumerWidget|ConsumerStatefulWidget|HookWidget)\b', re.MULTILINE)
NAVIGATOR = re.compile(r'(?<![\w.])Navigator\s*\.\s*(?:of\s*\((?:[^()]|\([^()]*\))*\)\s*\.\s*)?(\w+)\s*(?:<[^>(]*>)?\(')
STATE_TEST = r'\w+\s+(?:is|case)\s+\w+\s*(?:\([^()]*\))?'


def named_arguments(code, open_at):
    return {name for name, _ in arguments(code[open_at + 1:closing(code, open_at)]) if name}


def only_static_members(body, name):
    depth, member, static = 0, '', False
    for char in body:
        depth += (char in '([{') - (char in ')]}')
        if depth:
            continue
        member += char
        if char in ';}':
            member = re.sub(r'^\s*(?:@[\w.]+\)?\s*)*', '', member)
            if member.startswith('static'):
                static = True
            elif not re.fullmatch(r'(?:const\s+)?' + name + r'\._\)\s*;|;', member):
                return False
            member = ''
    return static


def static_only_constructors(code):
    split_library = re.search(r'^[ \t]*part\b', code, re.MULTILINE)
    for match in re.finditer(r'^[ \t]*(?:const[ \t]+)?(\w+)\._\(\s*\)\s*;', code, re.MULTILINE):
        name = match[1]
        declaration = re.search(r'((?:\b(?:abstract|base|final|interface|mixin|sealed)\s+)*)\bclass\s+' + name + r'\b([^{;]*)\{', code)
        if not declaration or re.search(r'\b(?:extends|with|implements)\b', declaration[2]) or split_library and declaration[1]:
            continue
        body = code[declaration.end():closing(code, declaration.end() - 1)]
        mentions = re.findall(r'\b' + name + r'\b(?!\s*\.\s*(?!_\b)\w)', code)
        if len(mentions) == 2 and only_static_members(body, name):
            yield match.start(), name


def branch(code, start):
    depth = 0
    for index in range(start, len(code)):
        depth += (code[index] in '([{') - (code[index] in ')]}')
        if depth < 0 or depth == 0 and code[index] in ';,}':
            return code[start:index]
    return code[start:]


def fetch_failure_snackbars(code):
    guards = [(match.start(), match[0], match.end()) for match in re.finditer(r'\b\w+FailureState\s*(?:\([^()]*\)\s*)?(?::|=>)', code)]
    for match in re.finditer(r'\bif\s*\(', code):
        end = closing(code, match.end() - 1)
        condition = code[match.end():end].strip()
        if re.fullmatch(rf'{STATE_TEST}(?:\s*\|\|\s*{STATE_TEST})*', condition):
            guards.append((match.start(), condition, end + 1))
    for start, condition, shown in guards:
        fetch = re.search(r'\b(?:Get|Fetch|Load)[A-Z]\w*FailureState\b', condition)
        if fetch and re.search(r'\bshow\w*Snack\w*\s*\(', branch(code, shown)):
            yield start, fetch[0]


def class_file(project, path, text, name):
    imports = re.findall(r"""^import\s+['"]([^'"]+\.dart)['"]""", text, re.MULTILINE)
    for place in (path, *(project / 'lib' / uri.partition('/')[2] if uri.startswith('package:') else path.parent / uri for uri in imports)):
        source = text if place == path else read_source(place) if place.is_file() else ''
        code, _ = scan_dart(source)
        if re.search(rf'\bclass\s+{name}\b', code):
            return place, source, code
    return None


def without_callbacks(code):
    kept, cursor = '', 0
    for match in re.finditer(r'\b(?:on[A-Z]\w*|listener|listenWhen|buildWhen|create)\s*:|\bTextEditingController\s*\((?=\s*text\s*:)', code):
        if match.start() >= cursor:
            kept += code[cursor:match.start()]
            cursor = match.end() + len(branch(code, match.end()))
    return kept + code[cursor:]


def changing_data(project, path, text, code):
    shown = without_callbacks(code)
    uses = re.findall(r'\bcontext\.read<(\w+)>\(\)\s*\.\s*(\w+)', shown)
    for name, owner in re.findall(r'\b(\w+)\s*=\s*context\.read<(\w+)>\(\)\s*;', shown):
        uses += [(owner, member) for member in re.findall(rf'\b{name}\s*\.\s*(\w+)', shown)]
    for owner, member in dict.fromkeys(uses):
        found = class_file(project, path, text, owner)
        declared = rf'^  (?:late )?(?!(?:late|final|static|const)\b)[\w<>?,.() ]+ {member}(?: =|;)|^  [\w<>?,.() ]+ get {member}\b'
        if found and (member == 'state' or re.search(declared, found[2], re.MULTILINE)):
            return f'{owner}.{member}'
    return None


def stale_constants(project, relative, text, code):
    seen = set()
    for builder in STATE_BUILDER.finditer(code):
        for constant in CONSTANT.finditer(code, builder.end(), closing(code, builder.end() - 1)):
            for child in re.compile(r'\b([A-Z]\w*)\s*\(').finditer(code, constant.start(), closing(code, constant.end() - 1)):
                found = child.start() not in seen and class_file(project, project / relative, text, child[1])
                seen.add(child.start())
                if found and not re.search(rf'{STATE_BUILDER.pattern}|\bcontext\.(?:watch|select)\b', found[2]):
                    data = changing_data(project, *found)
                    if data:
                        yield child.start(), child[1], data


def has_words(literal):
    kept, cursor = '', 0
    while literal.interpolated and (value := re.compile(r'(?<!\\)\$(?:\{|\w+)').search(literal.text, cursor)):
        kept += literal.text[cursor:value.start()] + ' '
        cursor = expression_end(literal.text, value.end()) + 1 if value[0] == '${' else value.end()
        if value[0] == '${':
            inside = UNSEEN_STRING.sub('', literal.text[value.end():cursor - 1])
            kept += ' '.join(re.sub(r'\$(?:\{[^}]*\}|\w+)', '', found[1]) for found in re.findall(r'''(['"])((?:(?!\1).)*)\1''', inside))
    return bool(re.search(r'[^\W\d_]', re.sub(r'\\[nrtu]', ' ', kept + literal.text[cursor:])))


def joins_values(literal):
    kept, cursor = '', 0
    while literal.interpolated and (value := re.compile(r'(?<!\\)\$(?:\{|\w+)').search(literal.text, cursor)):
        kept += literal.text[cursor:value.start()] + '$'
        cursor = expression_end(literal.text, value.end()) + 1 if value[0] == '${' else value.end()
    return cursor > 0 and bool(re.search(r'[·•→←–—]| - ', kept + literal.text[cursor:]))


@lru_cache(maxsize=None)
def navigation_methods(project):
    for path in sorted((project / 'lib/core').rglob('*.dart')):
        code = read_source(path)
        match = re.search(r'\bextension\s+\w*Navigation\w*\s+on\s+BuildContext\s*\{', code)
        if match:
            body = code[match.end():closing(code, match.end() - 1)]
            return frozenset(re.findall(r'^  (?:[\w<>?, ]+\s)?(\w+)\s*(?:<[^>(]*>)?\(', body, re.MULTILINE))
    return frozenset()


def widget_members(code, is_shown, facts):
    found = {}
    for match in WIDGET_FUNCTION.finditer(code):
        if match[3] and (not is_shown or match[3] == 'build' or re.search(r'@override\s*$', code[:match.start()])):
            continue
        found[code.count('\n', 0, match.start()) + 1] = (match[1] or match[2] or match[3], None)
    for member in facts['members'] if facts else []:
        name = member['name']
        if 'Widget' not in member['above'] or member['above'][0] in PARTS_OF_A_MENU or member['isOverride'] or name == 'build' or not (name.startswith('_') or is_shown):
            continue
        if name not in [known for known, _ in found.values()]:
            found[member['line']] = name, f"{member.get('returns', '')} {'get ' if member['kind'] == 'GETTER' else ''}{name}"
    return sorted((line, name, declared) for line, (name, declared) in found.items())


def widget_classes(code, facts):
    found = {match[1]: (code.count('\n', 0, match.start()) + 1, None) for match in WIDGET_CLASS.finditer(code)}
    for one in facts['classes'] if facts else []:
        if BUILDS & set(one['above']) and re.search(rf"\bclass\s+{re.escape(one['name'])}\b", code):
            found.setdefault(one['name'], (one['line'], f"class {one['name']}"))
    return sorted((line, name, declared) for name, (line, declared) in found.items())


def hard_rule_findings(relative, code, strings, facts=None):
    hits = []

    def add(rule, message, start):
        hits.append(finding(rule, 'review', message, relative, code.count('\n', 0, start) + 1))

    def add_at(rule, message, line, declared):
        hits.append({**finding(rule, 'review', message, relative, line), **({'declared': declared} if declared else {})})

    is_shown = relative.startswith(('lib/feature/', 'lib/core/widgets/'))
    for line, name, declared in widget_members(code, is_shown, facts):
        add_at('widget_method', f'Extract {name} into a StatelessWidget class in its own file instead of a method or getter that returns a widget.', line, declared)
    if is_shown and not relative.endswith('/space_widgets.dart'):
        classes = widget_classes(code, facts)
        own = Path(relative).stem.replace('_', '')
        first = next((one for one in classes if one[1].lower() == own), classes[0] if classes else None)
        for line, name, declared in classes:
            if (line, name, declared) != first:
                add_at('widget_per_file', f'Give {name} a file of its own: one widget class per file.', line, declared)
    for start, name, what in build_effects(code):
        add('build_effect', f'{name} {what} while the widget is being built, and a build comes at any time and many times. Do it where its cause is: in the tap, a listener, or where the owner is made.', start)
    for start, name in static_only_constructors(code):
        add('static_constructor', f'{name} has only static members: declare it as sealed class {name} without a private constructor.', start)
    for match in re.finditer(r'(?<![\w.])sl\s*\(\s*\)', code):
        add('untyped_locator', 'Resolve with an explicit type: sl<XRepository>().', match.start())
    if not relative.startswith('lib/feature/'):
        return hits
    for literal in strings:
        if literal.text.startswith('package:flutter_screenutil/') and re.search(r'\bimport\s*$', code[max(0, literal.start - 20):literal.start]):
            add('screenutil_import', 'Feature code does not import flutter_screenutil: spacing, radii and text sizes come from the theme, through context.tokens where the project has it.', literal.start)
    for match in re.finditer(r'(?<![\w.])AppTextField\s*\(', code):
        if 'textInputAction' not in named_arguments(code, match.end() - 1):
            add('text_input_action', 'Pass textInputAction: next between fields, done on the last one, newline in a multi-line field.', match.start())
    if '/presentation/' in relative:
        for match in re.finditer(r'\b(?:BlocBuilder|BlocConsumer)\s*(?:<\s*(\w+)[^;{}]*?>)?\s*\(', code):
            if match[1] != 'SkinCubit' and 'buildWhen' not in named_arguments(code, match.end() - 1):
                add('builder_filter', 'Add buildWhen with the exact state types this builder rebuilds on.', match.start())
        for start, name in fetch_failure_snackbars(code):
            add('fetch_failure_snackbar', f'{name} is a failed fetch: show it only in the Body, as AppErrorWidget with a retry. A snackbar is for a failed action.', start)
        for literal in strings:
            if '/logic/' not in relative and joins_values(literal):
                add('joined_text', f'`{literal.text[:60]}` joins values in Dart: make the line one translation key with a placeholder for each, and put a name in it between \\u2068 and \\u2069, so that Arabic keeps them in order.', literal.start)
    return hits


def source_findings(project, scope, facts=None):
    facts = facts or {}
    role_layout = (project / 'lib/feature/global').is_dir()
    sources = {relative: read_source(project / relative) for relative in scope if relative.startswith('lib/')}
    return [hit for relative, text in sources.items() for hit in text_findings(relative, text, role_layout, facts.get(relative)) + linked_findings(project, relative, text)]


def linked_findings(project, relative, text):
    code, _ = scan_dart(text)
    hits = [finding('stale_const', 'review', f'{name} shows {data}, and Flutter does not rebuild a child that is the same const widget as before, so the old data stays. '
                    'Write it without const here, or give it its own BlocBuilder.', relative, code.count('\n', 0, start) + 1)
            for start, name, data in stale_constants(project, relative, text, code)]
    if relative.startswith('lib/feature/'):
        methods = navigation_methods(project)
        hits.extend(finding('raw_navigator', 'review', f'Navigate with context.{match[1]}(…), from the Navigation extension of the project, instead of Navigator.', relative, code.count('\n', 0, match.start()) + 1)
                    for match in NAVIGATOR.finditer(code) if match[1] in methods and 'rootNavigator' not in match[0])
    if (project / 'assets/translations/ar.json').is_file():
        hits.extend(finding('typed_digits', 'review', 'digitsOnly drops the ٠١٢ of an Arabic keyboard: put the formatter that turns them into 0-9 before it.',
                            relative, code.count('\n', 0, match.start()) + 1)
                    for match in re.finditer(r'\[\s*FilteringTextInputFormatter\s*\.\s*digitsOnly\b', code))
    if 'GlobalMaterialLocalizations' not in code and re.search(r'^\s+material_ui\s*:', read_source(project / 'pubspec.yaml'), re.MULTILINE):
        hits.extend(finding('material_ui_texts', 'review', 'The widgets of material_ui do not read these delegates, so in Arabic a back button or a date picker shows an error: '
                            'write [...context.localizationDelegates, ...GlobalMaterialLocalizations.delegates], with the second one from material_ui.',
                            relative, code.count('\n', 0, match.start()) + 1)
                    for match in SDK_DELEGATES.finditer(code))
    return hits


def text_findings(relative, text, role_layout=False, facts=None):
    hits = []
    code, strings = scan_dart(text)
    hits.extend(placement_findings(relative, code, role_layout))
    hits.extend(hard_rule_findings(relative, code, strings, facts))
    if relative.endswith('_state.dart'):
        for getter in re.finditer(r'\bget\s+(?:props|hashCode)\s*(?:=>[^;]+;|\{[^}]*\})', code):
            for match in re.finditer(r'\bidentityHashCode\s*\(\s*this\s*\)', getter.group()):
                hits.append(finding('state_identity_equality', 'blocking',
                                    'State equality must compare fields, not the state instance. Keep payload-free success variants value-equal and use operation-state transitions for repeated updates.',
                                    relative, code.count('\n', 0, getter.start() + match.start()) + 1))
    patterns = [
        ('directional_layout', r'\b(?:EdgeInsets|Alignment|Positioned|BorderRadius)\.(?:only|fromLTRB)\s*\([^;]*?\b(?:left|right|topLeft|topRight)\s*:', 'Check whether this physical coordinate should be directional; measured geometry/artwork may be intentional.'),
        ('success_payload', r'\bclass\s+\w+SuccessState\b[^{}]*\{[^{}]*\b(?:final|late|var)\s+\w+', 'Keep the value on the owner and this success state payload-free; a repeatable update emits the method loading state before it.'),
    ]
    if '/presentation/' in relative:
        patterns.extend([
            ('screen_provider', r'\b(?:BlocProvider|ChangeNotifierProvider|ProviderScope)(?:\s*<[^;{}]+?>)?\s*\(', 'Check provisioning ownership; screens consume route-owned state. Sharing an existing owner with .value is distinct.'),
            ('builder_effect', r'\bbuilder\s*:[^;]*\b(?:Navigator\s*\.(?!\s*maybePop\b)|showDialog\s*\(|showModalBottomSheet\s*\(|showSnackBar\s*\()', 'Possible effect inside a render builder; verify callback nesting and move render-triggered effects to the Screen listener.'),
        ])
    for rule, pattern, message in patterns:
        for match in re.finditer(pattern, code):
            if rule == 'screen_provider' and not re.search(r'\bclass\s+\w+Screen\b', code):
                continue
            if rule == 'success_payload' and re.match(r'class\s+ChangeTabSuccessState\b', match.group()):
                continue
            hits.append(finding(rule, 'review', message, relative, code.count('\n', 0, match.start()) + 1))
    if '/presentation/' in relative:
        severity = 'blocking' if '/logic/' in relative else 'review'
        for match in re.finditer(r'\bcatch\s*\(|\bthrow\b|(?<=\})\s*on\s+\w[\w.]*(?:<[^{}()]*>)?\s*\{', code):
            hits.append(finding('error_boundary', severity,
                                'Presentation code does not catch or throw; the repository checks the payload and returns every error as a Failure through Result.',
                                relative, code.count('\n', 0, match.start()) + 1))
        for match in re.finditer(r'\b(?:apiStatus|statusCode)\s*[!=]=|==\s*[\w?.!]*\b(?:apiStatus|statusCode)\b|\bswitch\s*\([^()]*\b(?:apiStatus|statusCode)\s*\)', code):
            hits.append(finding('failure_code_branch', 'blocking',
                                'Branch on a named Failure getter from core/data/error_handling/failure_extensions.dart instead of comparing apiStatus or statusCode.',
                                relative, code.count('\n', 0, match.start()) + 1))
    owners = {one['name']: next(name for name in one['above'] if name in OWNERS_THROUGH_OTHERS) for one in (facts['classes'] if facts else []) if OWNERS_THROUGH_OTHERS & set(one['above'])}
    for match in re.finditer(r'\bclass\s+(\w+)(?:<[^{]*?>)?\s+extends\s+(\w+)\b', code):
        name, base = match[1], match[2] if match[2] in STATE_OWNERS else owners.get(match[1])
        if not base or name.startswith('Base') or re.search(r'\babstract\s+(?:\w+\s+)*$', code[:match.start()]):
            continue
        expected_file = re.sub(r'(?<!^)(?=[A-Z])', '_', name).lower() + '.dart'
        if not name.endswith('Cubit') or Path(relative).name != expected_file or base == 'Bloc':
            hits.append(finding('state_naming', 'review', 'Keep XCubit and x_cubit.dart naming for state owners; configured Bloc mechanics use Cubit, never event-based Bloc.', relative, code.count('\n', 0, match.start()) + 1))
        if 'await ' in code:
            hits.append(finding('async_lifecycle', 'review', 'Inspect every post-await update for disposal and stale-request protection; text scanning cannot prove control flow.', relative, code.count('\n', 0, match.start()) + 1))
    if re.search(r'\bclass\s+\w+Screen\b', code) and re.search(r'\bWidget\s+build\s*\(', code):
        if not re.search(r'\b\w+Body\s*\(', code):
            hits.append(finding('screen_body', 'review', 'Confirm a separate content-only ScreenBody; aliases or helper composition require manual inspection.', relative))
    if re.search(r'\b(?:TextEditingController|ScrollController|AnimationController|TabController)\s*\(', code):
        hits.append(finding('controller_lifecycle', 'review', 'Confirm controller ownership, prefill and cleanup; controllers must not be recreated in build.', relative))
    outer = 0
    for literal in strings:
        is_inside, outer = literal.start < outer, max(outer, literal.end)
        if is_inside or not has_words(literal) or re.match(r'\s*\.\s*(?:tr|plural)\b', code[literal.end:literal.end + 40]):
            continue
        prefix = code[max(0, literal.start - 160):literal.start]
        if re.search(r'\b(?:AppText|Text)\s*\(\s*$', prefix) or re.search(r'\b(?:text|labelText|hintText|tooltip|semanticLabel)\s*:\s*$', prefix):
            hits.append(finding('localized_text', 'review', 'Possible user-facing literal; use the configured localization accessor. Confirm the receiving API and whether this is a translation key.', relative, text.count('\n', 0, literal.start) + 1))
    return hits


PLURAL_FORMS = ('zero', 'one', 'two', 'few', 'many', 'other')


def catalog_keys(value, plurals, prefix=''):
    if not isinstance(value, dict):
        raise ValueError('Translation catalog must be a JSON object')
    result = set()
    for key, item in value.items():
        name = prefix + key
        if isinstance(item, dict) and 'other' in item and set(item) <= set(PLURAL_FORMS):
            plurals[name] = set(item)
            result.add(name + '.other')
        elif isinstance(item, dict):
            result |= catalog_keys(item, plurals, name + '.')
        else:
            result.add(name)
    return result


def translation_findings(project, config, changes, all_files):
    if config['packages'].get('localization') != 'easy_localization':
        return [], 'manual: configured localization requires accessor/catalog inspection'
    paths = [project / 'assets/translations' / (locale + '.json') for locale in ('en', 'ar')]
    if not all_files and not any(path.relative_to(project).as_posix() in changes for path in paths):
        return [], 'skipped: translation catalogs unchanged'
    if not any(path.exists() for path in paths):
        return [], 'manual: default catalogs absent; inspect project localization locations'
    english, arabic = {}, {}
    try:
        sets = [catalog_keys(json.loads(path.read_text(encoding='utf-8')), plurals) for path, plurals in zip(paths, (english, arabic))]
    except (OSError, ValueError) as error:
        return [finding('translation_keys', 'blocking', str(error), 'assets/translations')], 'failed'
    missing = sets[0] ^ sets[1]
    if missing:
        return [finding('translation_keys', 'blocking', 'English/Arabic key mismatch: ' + ', '.join(sorted(missing)), 'assets/translations')], 'failed'
    short = []
    for name, forms in sorted(arabic.items()):
        left_out = ({'one', 'two', 'few', 'many'} | english.get(name, set())) - forms
        if left_out:
            short.append(f"{name} ({', '.join(form for form in PLURAL_FORMS if form in left_out)})")
    hits = [finding('translation_plurals', 'review', 'Arabic texts without a form that Arabic or the English text has: ' + '; '.join(short), 'assets/translations/ar.json')] if short else []
    return hits, 'passed: English/Arabic leaf keys match'


def package_findings(pubspec, config):
    catalog = json.loads((Path(__file__).resolve().parents[2] / 'flutter-init/package-catalog.json').read_text())
    declared = set(pubspec.get('dependencies') or {}) | set(pubspec.get('dev_dependencies') or {})
    hits = []
    for category, spec in catalog.items():
        selected = config['packages'].get(category)
        families = spec['families'] + spec.get('fallback_families', [])
        selected_family = next((set(family) for family in families if selected in family), {selected})
        other = sorted({name for family in families for name in family if name in declared and name not in selected_family})
        if other:
            hits.append(finding('package_selection', 'review', f'{category} selects {selected}; also declared: {", ".join(other)}. Inspect active imports and migration intent; do not change the selection automatically.', 'pubspec.yaml'))
    return hits

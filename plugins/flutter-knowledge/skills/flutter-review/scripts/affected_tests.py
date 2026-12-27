import re
from collections import defaultdict
from pathlib import PurePosixPath

LINK = re.compile(r'^[ \t]*(?:import|export|part)\s+(?!of\b)([^;]+);', re.MULTILINE)
DART_FILE = re.compile(r'''['"]([^'"\n]+\.dart)['"]''')
READS_FILES = re.compile(r'''['"]dart:io['"]''')
SOURCES = {'lib', 'test', 'integration_test', 'test_driver', 'bin', 'tool'}
NOT_FOR_TESTS = {'android', 'ios', 'macos', 'linux', 'windows', 'web', 'design', 'docs', 'doc'}
NO_TEST_READS = {'flutter-knowledge.yaml', 'analysis_options.yaml'}
TEST_CONFIG = 'flutter_test_config.dart'
STORY_SUPPORT = 'test/support/story.dart'


def linked_files(path, source, package, project):
    for clause in LINK.findall(source):
        for target in DART_FILE.findall(clause):
            if target.startswith(f'package:{package}/'):
                yield (project / 'lib' / target.split('/', 1)[1]).resolve()
            elif ':' not in target:
                yield (path.parent / target).resolve()


def reaching(starts, importers):
    found, waiting = set(), list(starts)
    while waiting:
        path = waiting.pop()
        if path not in found:
            found.add(path)
            waiting.extend(importers[path])
    return found


def can_reach_every_test(change):
    parts = PurePosixPath(change).parts
    if change.endswith('.dart'):
        return parts[0] not in SOURCES
    in_other_folder = len(parts) > 1 and (parts[0].startswith('.') or parts[0] in NOT_FOR_TESTS)
    return not (in_other_folder or change in NO_TEST_READS or change.endswith('.md'))


def reader_of_story_text(change):
    path = PurePosixPath(change)
    if path.parts[0] != 'test' or path.suffix != '.txt':
        return None
    if path.parent.name == 'written':
        return path.parent.parent
    return path.with_name(path.name.replace('_cases.txt', '_test.dart')) if path.name.endswith('_cases.txt') else None


def affected_tests(project, package, changes):
    test = project / 'test'
    files = {path.resolve() for folder in ('lib', 'test') for path in (project / folder).rglob('*.dart')}
    tests = sorted(path for path in files if path.name.endswith('_test.dart') and test in path.parents)
    if not changes or any(can_reach_every_test(change) for change in changes if not reader_of_story_text(change)):
        return tests, len(tests)
    told = {(project / reader).resolve() for reader in map(reader_of_story_text, changes) if reader}
    story_support = (project / STORY_SUPPORT).resolve()
    importers = defaultdict(set)
    starts = {(project / change).resolve() for change in changes}
    for path in files:
        source = path.read_text(encoding='utf-8', errors='replace')
        if test in path.parents and path != story_support and READS_FILES.search(source):
            starts.add(path)
        for target in linked_files(path, source, package, project):
            importers[target].add(path)
            if target not in files and not target.is_file():
                starts.add(target)
    reached = reaching(starts, importers)
    configured = {path.parent for path in reached if path.name == TEST_CONFIG}
    return [path for path in tests if path in reached or {path, path.parent} & told or configured & set(path.parents)], len(tests)

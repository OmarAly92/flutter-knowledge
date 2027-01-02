import re

from token_audit import closing

BUILD = re.compile(r'\bWidget\s+build\s*\(\s*(?:covariant\s+)?BuildContext\b')
BUILDER = re.compile(r'\b(?!(?:options|suggestions)Builder)(?:builder|\w*Builder|selector)\s*:\s*(?:\w+\s*)?$')
LATER = {'PopupMenuButton'}
CLOSURE = re.compile(r'\s*(?:async\*?|sync\*)?\s*(\{|=>)')
LABEL = re.compile(r'\s*(?:case\b|default\b)')
CONTROL = re.compile(r'\b(if|for|while|switch|catch|assert)\s*$')
OWNER = r'(?:context|ctx)\s*\.\s*read\s*<[^()]*?>\s*\(\s*\)'
OWNER_NAME = re.compile(rf'\b(\w+)\s*=\s*{OWNER}\s*;')
EFFECT = (
    (r'(emit)\s*\(', 'changes the state'),
    (r'(setState)\s*\(', 'changes the state'),
    (rf'(?:await\s+|unawaited\s*\(\s*)?{OWNER}\s*\.\s*(\w+)\s*(?:<[^()]*>)?\(', 'calls the state owner'),
    (r'(?:await\s+)?(show(?:Dialog|General\w*|Modal\w*|Cupertino\w*|Adaptive\w*|Menu|\w*SnackBar|\w*Sheet))\s*(?:<[^()]*>)?\(', 'opens something'),
    (r'ScaffoldMessenger\s*\.\s*(?:maybe)?[oO]f\s*\([^()]*\)\s*[?!]?\s*(?:\.\.?\s*\w+\s*\([^()]*\)\s*)*\.\.?\s*(showSnackBar|showMaterialBanner)\s*\(', 'opens something'),
    (r'(?:await\s+)?Navigator\s*\.\s*(?:of\s*\((?:[^()]|\([^()]*\))*\)\s*\.\s*)?(?!maybeOf|canPop)(\w+)\s*(?:<[^()]*>)?\(', 'leaves the screen'),
    (r'(?:await\s+)?context\s*\.\s*(go|goNamed|push\w*|pop\w*|replace\w*)\s*(?:<[^()]*>)?\(', 'leaves the screen'),
    (r'(\w*[cC]ontroller)\s*\.\s*(?:text|value|selection|index)\s*=(?!=)', 'changes a controller'),
    (r'(\w*[cC]ontroller)\s*\.\s*(?:addListener|jumpTo|jumpToPage|animateTo|animateToPage|forward|reverse|repeat|reset|clear|dispose)\s*\(', 'changes a controller'),
)


def skip_closures(code, start, end):
    kept, cursor = list(code[start:end]), start
    while cursor < end:
        opened = code.find('(', cursor, end)
        if opened < 0:
            break
        shut = closing(code, opened)
        body = CLOSURE.match(code, shut + 1)
        before = code[start:opened]
        if not body or CONTROL.search(before) or BUILDER.search(before) and called_around(before) not in LATER:
            cursor = opened + 1
            continue
        if body[1] == '{':
            finish = closing(code, body.end() - 1) + 1
        else:
            finish = expression_after(code, body.end(), end)
        for index in range(opened, min(finish, end)):
            if kept[index - start] not in '\r\n':
                kept[index - start] = ' '
        cursor = finish
    return ''.join(kept)


def called_around(before):
    depth = 0
    for index in range(len(before) - 1, -1, -1):
        depth += (before[index] in ')]}') - (before[index] in '([{')
        if depth < 0:
            return (re.findall(r'(\w+)\s*(?:<[^()]*>)?\s*$', before[:index]) or [''])[0]
    return ''


def expression_after(code, start, end):
    depth = 0
    for index in range(start, end):
        char = code[index]
        if char in '([{':
            depth += 1
        elif char in ')]}':
            depth -= 1
            if depth < 0:
                return index
        elif char in ',;' and depth == 0:
            return index
    return end


def bodies(code):
    for match in BUILD.finditer(code):
        shut = closing(code, code.index('(', match.start()))
        body = CLOSURE.match(code, shut + 1)
        if body and body[1] == '{':
            yield body.end(), closing(code, body.end() - 1)


def build_effects(code):
    for start, end in bodies(code):
        shown = skip_closures(code, start, end)
        names = {name for name in OWNER_NAME.findall(shown)}
        effects = [*EFFECT, *((rf'(?:await\s+)?{name}\s*\.\s*(\w+)\s*(?:<[^()]*>)?\(', 'calls the state owner') for name in sorted(names))]
        for pattern, what in effects:
            for match in re.finditer(rf'(?:^|(?<=[;:{{}}])|(?<=\)))\s*(?:else\s+)?{pattern}', shown):
                head = shown[:match.start()].rstrip()
                if head.endswith(')') and not ends_condition(shown, len(head) - 1) or head.endswith(':') and not ends_label(re.split(r'[;{}]', head)[-1]):
                    continue
                if not is_statement(shown, match.end() - 1):
                    continue
                yield start + match.start(1), match[1], what


def ends_label(text):
    while LABEL.match(text):
        depth = 0
        for index, char in enumerate(text):
            depth += (char in '([') - (char in ')]')
            if char == ':' and depth == 0:
                break
        else:
            return False
        text = text[index + 1:]
        if not text.strip():
            return True
    return False


def ends_condition(code, shut):
    depth = 0
    for index in range(shut, -1, -1):
        depth += (code[index] in ')]}') - (code[index] in '([{')
        if depth == 0:
            return bool(CONTROL.search(code[:index]))
    return False


def is_statement(code, opened):
    if code[opened] != '(':
        return True
    after = code[closing(code, opened) + 1:].lstrip()
    return after.startswith((';', ')', '.', '?')) or not after

import json
import shutil
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
NODE = shutil.which('node')
SCRIPT = f'''
import {{ readFileSync }} from 'node:fs';
import {{ AppExplore }} from '{(ROOT / 'plugins/flutter-knowledge/mcp/app-explore.mjs').as_uri()}';

const {{ step = 'explore', screens, faults = {{}}, errors = {{}}, sends = {{}}, leaks, late = [], cancelAfter = Infinity }} = JSON.parse(readFileSync(0, 'utf8'));
const taken = [];
const stack = ['home'];
const thrown = [];
const turned = new Set();
const held = [];
let [count, leaked] = [0, ''];
const shown = () => screens[stack.at(-1)];
const marksOf = (text, kind) => (kind === 'switch' ? [turned.has(text) ? 'off' : 'on'] : kind === 'text' || kind === 'field' ? [] : [kind]);
const look = async () => ({{ at: 1, behind: shown().filter(([, , , , more]) => more?.behind).length, further: '', width: 390, height: 844, items: shown().map(([text, kind = 'text', to, path = text, {{ value = '', web }} = {{}}], index) => ({{
  index, kind: ['field', 'switch'].includes(kind) ? kind : 'text', text: text.replace('%', count), place: '', marks: marksOf(text, kind), value, x: 20, y: index * 60, look: {{ path }}, web }})) }});
const hands = {{
  look,
  take: async (one) => {{
    taken.push(one);
    if (one === 'back') return stack.length > 1 ? void stack.pop() : 'this is the first screen';
    if (one.startsWith('enter ')) return undefined;
    const name = one.replace(/^tap | #\\d+$/g, '');
    const [text, kind, to] = shown().find(([text]) => text.replace('%', count) === name);
    if (errors[text]) thrown.push({{ key: text, line: errors[text] }});
    if (late.includes(text)) held.push({{ request: 'DIO /late', isChange: false, isLate: true }}) && late.splice(late.indexOf(text), 1);
    else if (sends[text]) held.push({{ request: sends[text], isChange: !sends[text].startsWith('?') }});
    if (text === leaks) leaked = 'POST /sent';
    if (text.includes('%')) count += 1;
    if (kind === 'switch' && !turned.delete(text)) turned.add(text);
    if (to === 'back') stack.pop();
    else if (to) stack.push(to);
    return undefined;
  }},
  fit: async () => (faults[stack.at(-1)] ?? []).map(([view, text]) => ({{ view, screen: {{ items: [{{ index: 0, kind: 'text', text, place: '', marks: ['cut off'], value: '', x: 0, y: 0 }}] }} }})),
  errors: async () => thrown,
  held: async () => held.splice(0),
  asked: () => false,
  leaked: async () => leaked,
  isCancelled: () => taken.length >= cancelAfter,
}};
const {{ verdict, lines }} = await new AppExplore(step, hands).run();
console.log(JSON.stringify({{ verdict: verdict.replace(/in \\d+ s/, 'in N s'), lines, taken, turned: [...turned] }}));
'''
HOME = [['Trips'], ['Cairo', 'button', 'trip', 'row'], ['Giza', 'button', 'trip', 'row'], ['Luxor', 'button', 'trip', 'row'], ['Profile', 'button', 'profile'], ['Count %', 'button'], ['Dead', 'button'], ['Sign out', 'button', 'gone'], ['Off', 'disabled']]
TRIP = [['Back', 'button', 'back'], ['Your trip'], ['Seats'], ['Book', 'button'], ['Share', 'button']]
PROFILE = [['Edit profile'], ['Name', 'field'], ['Save', 'button']]


ALONE = f'''
import {{ readFileSync }} from 'node:fs';
import {{ AppAlone }} from '{(ROOT / 'plugins/flutter-knowledge/mcp/app-alone.mjs').as_uri()}';
import {{ renews }} from '{(ROOT / 'plugins/flutter-knowledge/mcp/app-fakes.mjs').as_uri()}';

const {{ paths, before = [], held = [], elsewhere = [], tried = [], later = [], canHold = true, refuses = '', closes = '', fields = [[], []] }} = JSON.parse(readFileSync(0, 'utf8'));
if (paths) {{
  console.log(JSON.stringify(paths.map(([path, wasRefused]) => renews(path, wasRefused))));
  process.exit(0);
}}
const sent = (all, at) => all.map(([request, status], index) => ({{ id: `${{at}}-${{index}}`, method: request.split(' ')[0], uri: `http://server${{request.split(' ')[1]}}`, startTime: at * 1000, response: status && {{ statusCode: status }} }}));
const starts = [];
let known = sent(before, 1500);
let since = [];
let fieldsNow = fields[0];
const allowed = [];
const app = {{ started: 1000 }};
const screen = () => ({{ behind: 0, further: '', width: 390, height: 844, items: [{{ index: 0, kind: 'text', text: 'Trips', place: '', marks: [], value: '', x: 20, y: 0 }}, {{ index: 1, kind: 'text', text: 'Book', place: '', marks: ['button'], value: '', x: 20, y: 60 }},
  ...fieldsNow.map((text, index) => ({{ index: index + 2, kind: 'field', text, place: '', marks: ['read-only'], value: 'x', x: 20, y: 120 }}))] }});
const live = {{ holding: async (_, reads, passes, work) => {{
  if (!canHold) return undefined;
  allowed.push(reads);
  const isWalk = allowed.length === 1;
  const given = isWalk ? elsewhere : [];
  return work(() => given.splice(0).map((request) => ({{ method: request.split(' ')[0], uri: `http://server${{request.split(' ')[1]}}` }})));
}} }};
const requests = {{ since: async () => since, recorded: async () => known }};
const fakes = {{ holdBack: async () => {{}}, heldBack: async () => held.splice(0).map((request) => ({{ request, isChange: true }})), isRenewal: ({{ uri }}) => uri.includes('/auth/refresh') }};
const hands = {{
  screen, look: async () => screen(), fit: async () => [], errors: async () => [], asked: () => false, isCancelled: () => false,
  take: async () => {{ if (closes === 'walk') throw Object.assign(new Error('the app is gone'), {{ gone: true }}); }},
  startAnew: async () => {{
    if (closes === 'end') throw Object.assign(new Error('the app is gone'), {{ gone: true }});
    if (refuses) throw new Error(refuses);
    starts.push('anew');
    since = sent(starts.length === 1 && canHold && allowed.length > 1 ? tried : later, 9000);
    fieldsNow = fields[1];
  }},
  settle: async () => {{}},
}};
const alone = new AppAlone({{ live, app, requests, fakes, watches: 100 }}, hands);
try {{
  const {{ lines }} = await alone.walk('explore 2 s');
  console.log(JSON.stringify({{ lines, kept: alone.kept ?? null, starts: starts.length, allowed, cutOff: app.known?.cutOff ?? false }}));
}} catch (error) {{
  console.log(JSON.stringify({{ found: error.found, message: error.message }}));
}}
'''


@unittest.skipUnless(NODE, 'node is required')
class AppAloneTests(unittest.TestCase):
    def told(self, **given):
        done = subprocess.run([NODE, '--input-type=module', '-e', ALONE], input=json.dumps(given), capture_output=True, text=True, timeout=60)
        self.assertEqual((done.returncode, done.stderr), (0, ''))
        return json.loads(done.stdout)

    def test_only_a_renewal_of_the_session_passes(self):
        always = ['/auth/refresh', '/auth/refresh-token', '/refreshToken', '/api/v1/refresh', '/auth/renew', '/session/refresh', '/oauth/token', '/token', '/v1/auth/driver/refresh', '/refresh/token', '/realms/x/protocol/openid-connect/token']
        after_a_refusal = ['/driver/refresh', '/session/extend', '/users/exchange']
        never = ['/trips/7', '/auth/logout', '/auth/sign_out', '/auth/refresh-token/revoke', '/auth/login', '/devices/7']
        not_by_itself = ['/parking/sessions/7/extend', '/devices/token', '/trips/refresh', '/subscriptions/renew']
        self.assertEqual(self.told(paths=[[path, False] for path in always]), [True] * len(always))
        self.assertEqual(self.told(paths=[[path, False] for path in after_a_refusal + never + not_by_itself]), [False] * 13)
        self.assertEqual(self.told(paths=[[path, was] for was, paths in ((True, after_a_refusal + never),) for path in paths]), [True] * 3 + [False] * 6)

    def test_an_app_that_keeps_what_it_could_not_send_is_found_out_before_it_sends_it(self):
        trips = [['GET /trips', 200], ['POST /auth/login', 200], ['PUT /me/language', 200], ['POST /sync', 200]]
        for title, tried, kept in (
            ('the same request again', [['POST /trips/7/book', None]], ['POST /trips/7/book']),
            ('all of it in one', [['POST /sync', None]], ['POST /sync']),
            ('one that nobody knows', [['PUT /drafts', None]], ['PUT /drafts']),
            ('what it does at each start', [['PUT /me/language', None], ['POST /analytics', None], ['POST /auth/refresh', 200], ['GET /trips', 200]], None),
        ):
            with self.subTest(title):
                found = self.told(before=trips, held=['POST /trips/7/book'], tried=tried)
                self.assertEqual((found['kept'], found['starts']), (kept, 1 if kept else 2))
                self.assertIn('Nothing of that reached the server' if kept else 'it started the app anew at the end', found['lines'][-1])
        self.assertEqual(found['allowed'], [['server/trips'], ['server/trips']], 'only what it has read before may pass')

    def test_it_says_what_it_could_not_prevent_and_loses_nothing_it_found(self):
        got_through = self.told(held=['POST /visits'], tried=[['POST /visits', 201]])
        self.assertIn('`POST /visits` reached the server when the app started anew.', got_through['lines'][-1])
        self.assertIn('`POST /visits` reached the server', self.told(held=['POST /visits'], later=[['POST /visits', 201]], canHold=False)['lines'][-1])
        self.assertEqual(self.told(held=[], elsewhere=['POST /shares'], tried=[['POST /shares', None]])['kept'], ['POST /shares'])
        broken = self.told(held=['POST /visits'], refuses='it refused that because the project does not compile.')
        self.assertEqual((broken['cutOff'], 'seen: "Trips"' in broken['lines']), (True, True))
        self.assertIn('it could not start the app anew: it refused that because the project does not compile. Until then the app is cut off from its server', broken['lines'][-1])
        for closes, known in (('walk', '- the app closed after `tap Book` on "Trips"'), ('end', '- seen: "Trips"')):
            with self.subTest(closes=closes):
                self.assertIn(known, self.told(closes=closes)['found'])

    def test_a_page_that_asks_to_sign_in_is_named_only_when_it_is_one(self):
        self.assertIn('it asks to sign in now', self.told(held=['POST /driver/refresh'], fields=[[], ['Password']])['lines'][-1])
        for fields in ([[], ['Passengers']], [['Password'], ['Password']]):
            with self.subTest(fields=fields):
                self.assertNotIn('sign in', ' '.join(self.told(held=['POST /visits'], fields=fields)['lines']))


@unittest.skipUnless(NODE, 'node is required')
class AppExploreTests(unittest.TestCase):
    def told(self, **given):
        given = {'screens': {'home': HOME, 'trip': TRIP, 'profile': PROFILE, 'gone': [['Sign in']]}, **given}
        done = subprocess.run([NODE, '--input-type=module', '-e', SCRIPT], input=json.dumps(given), capture_output=True, text=True, timeout=30)
        self.assertEqual((done.returncode, done.stderr), (0, ''))
        return json.loads(done.stdout)

    def test_it_sees_every_screen_and_names_each_fault_with_the_way_there(self):
        found = self.told(errors={'Share': 'Bad state: No link (lib/trip.dart:7:3)'}, sends={'Book': 'POST /trips/7/book', 'Save': 'PATCH /me'},
                          faults={'trip': [['On a small phone', 'Book now'], ['In Arabic', 'Book now']], 'home': []})
        self.assertEqual(found['verdict'], '3 screens and 10 taps in N s; 3 changes were held back with a made-up refusal')
        self.assertEqual(found['lines'], [
            'error after `tap Share` on "Your trip": Bad state: No link (lib/trip.dart:7:3)',
            '"Your trip" (`tap Cairo`), on a small phone: "Book now", cut off',
            'says nothing when a change is refused: `tap Book` on "Your trip", which sends `POST /trips/7/book`, `tap Save` on "Edit profile", which sends `PATCH /me`',
            'nothing happened after `tap Share` on "Your trip", `tap Dead` on "Trips"',
            'left alone: "Sign out"',
            'filled in with samples: "Edit profile". What the app keeps of them on the phone itself stays',
            'seen: "Trips", "Your trip", "Edit profile"'])
        self.assertEqual([step for step in found['taken'] if 'Luxor' in step or 'Off' in step or 'Sign out' in step], [], 'two alike lead to the same screen, so the third is left out')
        self.assertLess(found['taken'].index('tap Book'), found['taken'].index('tap Back'))
        self.assertEqual(found['taken'].count('enter Name: Mona'), 1)
        self.assertEqual(sum(step.startswith('tap Count') for step in found['taken']), 1)

    def test_buttons_that_are_built_alike_and_lead_elsewhere_are_all_tried(self):
        menu = [['Menu'], *[[name, 'button', name, 'tile'] for name in ('one', 'two', 'three', 'four')]]
        pages = {name: [[f'Page {name}', 'text', None, f'{name} title'], [f'Only {name}', 'text', None, f'{name} body']] for name in ('one', 'two', 'three', 'four')}
        self.assertIn('5 screens and 4 taps', self.told(screens={'home': menu, **pages})['verdict'])

    def test_it_leaves_alone_what_would_lose_something_pay_or_change_the_language(self):
        losing = ['Delete', 'delete_outline_rounded', 'ic_trash.svg', 'Clear all', 'logout_rounded', 'Se déconnecter', 'Konto löschen', 'Hesabı sil', 'حذف الملاحظة', 'تسجيل الخروج', 'ادفع الآن', '删除', 'Pay now', 'العربية', 'English (US)', 'Log me out', 'Sign out of this phone', 'Recycle bin', 'Empty trash', 'Empty the cart']
        harmless = ['Payment methods', 'طرق الدفع', 'Outlogged trips', '2 empty seats', 'Khalid bin Saad']
        found = self.told(screens={'home': [['Settings'], *[[name, 'button'] for name in losing + harmless]]})
        self.assertEqual(found['taken'], [f'tap {name}' for name in harmless])
        tile = [['Settings'], ['Help', 'button', 'help', 'tile', {'value': '1'}], ['Questions', 'button', None, 'line', {'value': '1'}], ['Log out', 'button', None, 'tile', {'value': '2'}], ['mona@example.com', 'button', None, 'line', {'value': '2'}]]
        self.assertEqual(self.told(screens={'home': tile, 'help': [['How to book']]})['taken'], ['tap Help', 'back'], 'the second text of a tile is no button of its own')
        card = [['Trips'], ['With Khalid bin Saad', 'button', None, 'tile', {'value': '1'}], ['You pay the driver when you arrive', 'button', None, 'line', {'value': '1'}], ['Nour Adel', 'button', None, 'tile', {'value': '2'}], ['Remove', 'button', None, 'line', {'value': '2'}]]
        self.assertEqual(self.told(screens={'home': card})['taken'], ['tap With Khalid bin Saad'], 'a sentence on a card is no button that pays')
        tile = [['Account'], ['Sign out of this phone', 'button', None, 'tile', {'value': '1'}], ['The others stay as they are', 'button', None, 'line', {'value': '1'}]]
        self.assertEqual(self.told(screens={'home': tile})['taken'], [])
        asked = [['Remove this note?', 'text', None, 'title', {'behind': True}], ['Yes', 'button'], ['Cancel', 'button', 'back']]
        self.assertEqual(self.told(screens={'home': [['Notes'], ['unnamed.svg', 'button', 'asked']], 'asked': asked})['taken'], ['tap unnamed.svg', 'tap Cancel'])

    def test_it_leaves_what_the_user_wrote_and_chose_as_it_was(self):
        form = [['Edit note'], ['Title', 'field', None, 'title', {'value': 'Buy milk'}], ['Text', 'field'], ['Comment', 'field', None, 'web', {'web': True}], ['Read more', 'button', None, 'web', {'web': True}], ['Tell me', 'switch']]
        found = self.told(screens={'home': form})
        self.assertEqual((found['taken'], found['turned']), (['tap Tell me', 'tap Tell me', 'enter Text: Mona'], []))

    def test_what_only_counts_or_cannot_be_told_apart_blames_no_button(self):
        found = self.told(screens={'home': [['Help'], ['Not built', 'button'], ['Load', 'button'], ['Later', 'button']]}, sends={'Not built': 'POST /events', 'Load': '? /trips', 'Later': 'POST /visits'}, late=['Later'])
        self.assertEqual(found['taken'], ['tap Not built', 'tap Load', 'tap Later', 'tap Later'], 'a client that was not known yet gets a second try')
        self.assertEqual(found['lines'][:2], ['nothing happened after `tap Not built` on "Help"', '1 request was held back too, since nothing told whether they change something, so some screens may have looked offline'])

    def test_it_ends_with_its_time_when_it_is_cancelled_and_at_once_when_a_change_gets_through(self):
        endless = {'home': [['Start'], ['Next', 'button', 'home']]}
        self.assertLess(len(self.told(screens=endless)['taken']), 20)
        late = self.told(step='explore 0 s')
        self.assertEqual((late['taken'], late['lines'][-1].split(':')[0]), ([], 'the time was over before everything was tried'))
        self.assertEqual(len(self.told(cancelAfter=3)['taken']), 3)
        found = self.told(leaks='Cairo')
        self.assertEqual((found['taken'], found['lines'][0]), (['tap Cairo'], 'stopped, because `POST /sent` reached the server: this app sends it past everything that could hold it back'))


if __name__ == '__main__':
    unittest.main()

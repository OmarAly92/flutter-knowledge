import json
import shutil
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
NODE = shutil.which('node')
SCRIPT = f'''
import {{ createServer }} from 'node:http';
import {{ readFileSync }} from 'node:fs';
import {{ AppTruth }} from '{(ROOT / 'plugins/flutter-knowledge/mcp/app-truth.mjs').as_uri()}';

const {{ steps = [], sent = [], madeUp = [], looks = [], server = {{}}, elsewhere }} = JSON.parse(readFileSync(0, 'utf8'));
const asked = [];
const here = createServer((request, reply) => {{
  asked.push([request.url, request.headers.authorization, request.headers.host]);
  const found = server[request.url];
  reply.writeHead(found === undefined ? 500 : 200, {{ 'content-type': 'application/json' }}).end(JSON.stringify(found ?? {{}}));
}});
await new Promise((done) => here.listen(0, '127.0.0.1', done));
const base = `http://127.0.0.1:${{here.address().port}}`;
const bytes = (value) => [...Buffer.from(typeof value === 'string' ? value : JSON.stringify(value))];
const all = sent.map(([at, method, path, status, reply, body, type = 'application/json'], index) => ({{
  id: `${{index}}`, method, uri: base + path, startTime: at * 1000, response: {{ statusCode: status, startTime: at * 1000 + 100, endTime: at * 1000 + 200, headers: {{ 'content-type': ['application/json'] }} }},
  whole: {{ uri: base + path, request: {{ headers: {{ authorization: ['Bearer own-token'], host: ['other'], 'content-type': [type] }} }}, requestBody: body && bytes(body), responseBody: bytes(reply ?? {{}}) }},
}}));
const requests = {{ recorded: async () => all, since: async () => all, whole: async ({{ id }}) => all[Number(id)].whole }};
const item = (text, index) => ({{ index, kind: 'text', text, place: '', marks: [], value: '', x: 20, y: index * 60 }});
const screen = ([at, texts, further = '']) => ({{ at, items: texts.map(item), further, behind: 0, width: 390, height: 844 }});
const truth = new AppTruth({{}}, {{ known: {{}} }}, requests);
const other = elsewhere && {{ method: 'POST', uri: `${{base}}${{elsewhere[1]}}`, startTime: elsewhere[0] * 1000, response: {{ endTime: elsewhere[0] * 1000 + 200 }}, by: 'seller' }};
truth.remember(looks.slice(0, -1).map(screen));
const lines = [...(await truth.strayed(steps, madeUp.map((one) => ({{ ...one, uri: base + one.uri }})))), ...(looks.length > 0 ? await truth.old(screen(looks.at(-1)), other) : [])];
const again = looks.length > 0 ? await truth.old(screen(looks.at(-1)), other) : [];
here.close();
console.log(JSON.stringify({{ lines: lines.map((line) => line.replaceAll(base.slice(7), 'server')), again, asked }}));
'''


@unittest.skipUnless(NODE, 'node is required')
class AppTruthTests(unittest.TestCase):
    def told(self, **given):
        done = subprocess.run([NODE, '--input-type=module', '-e', SCRIPT], input=json.dumps(given), capture_output=True, text=True, timeout=30)
        self.assertEqual((done.returncode, done.stderr), (0, ''))
        return json.loads(done.stdout)

    def test_a_value_that_reaches_the_server_as_another_is_named(self):
        for text, body, expected in (
            ('80.4', {'weight': 804}, 'Typed "80.4" into "Weight", and POST server/meals sent `weight: 804`.'),
            ('80,4', {'body': {'weight': '804'}}, 'Typed "80,4" into "Weight", and POST server/meals sent `weight: "804"`.'),
            ('٨٠٫٥', {'weight': 805}, 'Typed "٨٠٫٥" into "Weight", and POST server/meals sent `weight: 805`.'),
            ('0.50', {'weight': 5}, 'Typed "0.50" into "Weight", and POST server/meals sent `weight: 5`.'),
            ('A long name that goes on', {'name': 'A long name'}, 'Typed "A long name that goes on" into "Weight", and POST server/meals sent `name: "A long name"`.'),
            ('80.4', {'weight': 80.4}, None),
            ('80,4', {'weight': 80.4}, None),
            ('80.40', {'weight': '80.4'}, None),
            ('1,200', {'price': 1200}, None),
            ('٨٠', {'weight': 80}, None),
            ('01001234567', {'phone': '+201001234567'}, None),
            ('80.4', {'note': 'none', 'city': 7}, None),
            ('80.4', {'password': 804}, None),
            ('Cairo', {'city': 'Cai'}, None),
            ('12.50', {'amount': 1250}, 'Typed "12.50" into "Weight", and POST server/meals sent `amount: 1250`, which is right only where the server counts in hundredths.'),
            ('12.50', {'amount_cents': 1250}, None),
            ('0.5', {'grams': 500}, None),
            ('Mona Ali Hassan', {'first_name': 'Mona', 'last_name': 'Ali Hassan'}, None),
            ('+966512345678', {'dial_code': '+966', 'number': '512345678'}, None),
            ('2.5', {'step': 'weight', 'progress': 25}, None),
            ('2.5', {'weight_kg': 25}, 'Typed "2.5" into "Weight", and POST server/meals sent `weight_kg: 25`.'),
            ('80.4', {'weight': 80400}, None),
            ('50.000', {'price': 50000}, None),
        ):
            with self.subTest(text=text, body=body):
                found = self.told(steps=[f'enter Weight: {text}', 'tap Save'], sent=[[1, 'POST', '/meals', 200, {}, body]])
                self.assertEqual(found['lines'], [expected] if expected else [])
        for step, body in (('enter Where to: Cairo Festival City', {'place_id': 'x7', 'city': 'Cairo'}), ('enter Where to: Cairo Festival City', {'place_id': 'x7', 'city_name': 'Cairo'}), ('enter E-mail: mona@example.com', {'login': 'MONA@EXAMPLE.COM', 'name': 'mona'}),
                           ('enter Name: Mona Ali Hassan', {'first_name': 'Mona', 'last_name': 'Ali Hassan'}), ('enter Search: Pizza Margherita', {'category': 'Pizza', 'item_id': 4}), ('enter Height: 1.75', {'height': 175})):
            with self.subTest(step=step):
                self.assertEqual(self.told(steps=[step, 'tap Save'], sent=[[1, 'POST', '/meals', 200, {}, body]])['lines'], [], 'the server gets this too, but not in its place')

    def test_a_password_is_never_shown_as_a_value_that_went_astray(self):
        for password in ('Mona-secret-77', 'Mona-secret'):
            found = self.told(steps=['enter Name: Mona', 'enter #3: Mona-secret-77'], sent=[[1, 'POST', '/sign-up', 200, {}, {'name': 'Mona', 'password': password}]])
            self.assertEqual(found['lines'], [])

    def test_forms_and_made_up_replies_count_as_sent_too(self):
        form = '--x\r\ncontent-disposition: form-data; name="weight"\r\n\r\n804\r\n--x\r\ncontent-disposition: form-data; name="photo"; filename="a.png"\r\n\r\n..\r\n--x--'
        told = ['Typed "80.4" into "Weight", and POST server/meals sent `weight: "804"`.']
        for sent, type in ((form, 'multipart/form-data; boundary=x'), ('weight=804&city=1', 'application/x-www-form-urlencoded')):
            self.assertEqual(self.told(steps=['enter Weight: 80.4'], sent=[[1, 'POST', '/meals', 200, {}, sent, type]])['lines'], told)
        self.assertEqual(self.told(steps=['enter Weight: 80.4'], madeUp=[{'method': 'POST', 'uri': '/meals', 'body': '{"weight": "804"}'}])['lines'], told)

    trips = {'data': [{'id': 7, 'name': 'Cairo to Giza', 'seats': 3, 'status': 'pending', 'updated_at': '1', 'seller': {'name': 'Nour'}}, {'id': 8, 'name': 'Cairo to Maadi', 'seats': 3, 'status': 'pending'}]}

    def after(self, looks, now=None, asked_again=None, server=None, **more):
        sent = [[1, 'GET', '/trips?page=1', 200, self.trips], [5, 'POST', '/trips/7/book', 201, {}, {}]]
        sent += [[6, 'GET', '/trips?page=1', 200, asked_again]] if asked_again else []
        return self.told(sent=sent, looks=looks, server={'/trips?page=1': now or self.trips} if server is None else server, **more)

    def changed(self, **fields):
        return {'data': [{**self.trips['data'][0], **fields}, self.trips['data'][1]]}

    def test_a_screen_that_shows_what_was_true_before_the_change_is_named_once(self):
        cards = ['Cairo to Giza, 3 seats, Waiting', 'Cairo to Maadi, 3 seats, Waiting']
        before = [[2, cards], [9, cards]]
        start = 'This screen is older than `POST server/trips/7/book`: `GET server/trips?page=1` '
        found = self.after(before, self.changed(seats=2, updated_at='9'))
        self.assertEqual(found['lines'], [f'{start}has `seats` 2 instead of 3 for "Cairo to Giza", and the app has not asked again.'])
        self.assertEqual(found['again'], [])
        self.assertEqual([one[:2] for one in found['asked']], [['/trips?page=1', 'Bearer own-token']])
        for now, expected in (
            (self.changed(status='accepted'), 'has `status` "accepted" instead of "pending" for "Cairo to Giza"'),
            ({'data': self.trips['data'][1:]}, 'no longer has "Cairo to Giza"'),
            ({'data': [*self.trips['data'], {'id': 9, 'name': 'Cairo to Luxor'}]}, 'also has "Cairo to Luxor"'),
        ):
            with self.subTest(expected=expected):
                self.assertEqual(self.after(before, now)['lines'], [f'{start}{expected}, and the app has not asked again.'])
        for written in ('1,250 EGP', '١٬٢٥٠ ج.م'):
            with self.subTest(written=written):
                price = lambda now: [{'id': 7, 'name': 'Cairo to Giza', 'price': now}]
                found = self.told(sent=[[1, 'GET', '/trips', 200, price(1250)], [5, 'POST', '/trips/7/book', 201, {}, {}]], looks=[[2, ['Cairo to Giza', written]], [9, ['Cairo to Giza', written]]], server={'/trips': price(1300)})
                self.assertIn('has `price` 1300 instead of 1250 for "Cairo to Giza"', found['lines'][0])
        apart = ['Cairo to Giza', '3 seats', 'Cairo to Maadi', '3 seats']
        self.assertEqual(len(self.after([[2, apart], [9, apart]], self.changed(seats=2))['lines']), 1)
        found = self.after(before, asked_again=self.changed(seats=2))
        self.assertEqual((found['lines'], found['asked']), ([f'{start}has `seats` 2 instead of 3 for "Cairo to Giza", which the app has received already.'], []))

    def test_what_is_right_or_cannot_be_known_is_left_alone(self):
        cards = ['Cairo to Giza, 3 seats, Waiting', 'Cairo to Maadi, 3 seats, Waiting']
        for title, looks, given in (
            ('nothing changed', [[2, cards], [9, cards]], {}),
            ('the screen shows the new number', [[2, cards], [9, ['Cairo to Giza, 2 seats, Waiting', cards[1]]]], {'now': self.changed(seats=2)}),
            ('the look of the card changed with it', [[2, cards], [9, ['Cairo to Giza, 3 seats, Accepted', cards[1]]]], {'now': self.changed(status='accepted')}),
            ('only a clock moved on', [[2, cards], [9, cards]], {'now': self.changed(updated_at='9')}),
            ('the list goes on below', [[2, cards], [9, cards, 'down']], {'now': {'data': [*self.trips['data'], {'id': 9, 'name': 'Cairo to Luxor'}]}}),
            ('its new number stands before the name', [[2, cards], [9, ['2 seats', 'Cairo to Giza', '3 seats', 'Cairo to Maadi']]], {'now': self.changed(seats=2)}),
            ('its neighbor has the old number', [[2, cards], [9, ['Cairo to Maadi', '3 seats', 'Cairo to Giza']]], {'now': self.changed(seats=2)}),
            ('another screen', [[2, cards], [9, ['Profile', '3 seats']]], {'now': self.changed(seats=2)}),
            ('the server fails', [[2, cards], [9, cards]], {'server': {}}),
        ):
            with self.subTest(title):
                self.assertEqual(self.after(looks, **given)['lines'], [])
        self.assertEqual(self.told(sent=[[1, 'GET', '/trips?page=1', 200, self.trips]], looks=[[9, cards]], server={'/trips?page=1': self.changed(seats=2)})['asked'], [], 'nobody changed anything')
        self.assertEqual(self.told(sent=[[1, 'GET', '/trips?page=1', 200, self.trips], [5, 'POST', '/trips/7/book', 422, {}, {}]], looks=[[9, cards]], server={'/trips?page=1': self.changed(seats=2)})['asked'], [], 'a refused change')

    def test_a_screen_that_is_right_is_never_called_old(self):
        me = {'id': 5, 'name': 'Mona Ali', 'phone': '01001234567', 'jwt': 'first.of.all', 'access': 'KeyOne', 'verification_code': '482913'}
        trip = {'id': 7, 'name': 'Cairo to Giza', 'seats': 4, 'distance_km': 4, 'image': '/7.jpg?signed=1', 'seller': {'name': 'Nour Adel', 'lng': 31.2351}}
        other = {'id': 6, 'name': 'Luxor to Aswan'}
        saved = [5, 'POST', '/trips/7/done', 200, {}, {}]
        accepted, added, new = [5, 'POST', '/trips/7/accept', 200, {}, {}], [5, 'POST', '/trips', 201, {}, {}], {'id': 9, 'name': 'Cairo to Siwa'}
        for title, sent, looks, server in (
            ('a value that this screen never shows', [[1, 'GET', '/me', 200, me], [5, 'PATCH', '/me', 200, {}, {}]], [[2, ['Mona Ali']], [9, ['Mona Ali']]], {'/me': {**me, 'phone': '01119876543'}}),
            ('keys and codes that are new each time', [[1, 'GET', '/me', 200, me], saved], [[2, ['Mona Ali']], [9, ['Mona Ali']]], {'/me': {**me, 'jwt': 'second.of.all', 'access': 'KeyTwo', 'verification_code': '771204'}}),
            ('a signed address and a place that moves', [[1, 'GET', '/trips', 200, [trip]], saved], [[2, ['Cairo to Giza']], [9, ['Cairo to Giza']]], {'/trips': [{**trip, 'image': '/7.jpg?signed=2', 'seller': {'name': 'Nour Adel', 'lng': 31.236}}]}),
            ('a word that it does not show', [[1, 'GET', '/trips', 200, [{**trip, 'color': 'red'}]], saved], [[2, ['Cairo to Giza']], [9, ['Cairo to Giza']]], {'/trips': [{**trip, 'color': 'blue'}]}),
            ('a word that it does not show, beside others', [[1, 'GET', '/trips', 200, [{**trip, 'color': 'red'}]], saved], [[2, ['Cairo to Giza', 'Waiting']], [9, ['Cairo to Giza', 'Waiting']]], {'/trips': [{**trip, 'color': 'blue'}]}),
            ('4 km are not 4 seats', [[1, 'GET', '/trips', 200, [trip]], saved], [[2, ['Trips']], [9, ['Cairo to Giza', '4 km']]], {'/trips': [{**trip, 'seats': 3}]}),
            ('it moved to the other tab', [[1, 'GET', '/trips?tab=active', 200, [other, trip]], saved, [6, 'GET', '/trips?tab=done', 200, [trip]]], [[2, ['Luxor to Aswan', 'Cairo to Giza']], [9, ['Cairo to Giza']]], {'/trips?tab=active': [other]}),
            ('it moved to the next page', [[1, 'GET', '/trips?page=1', 200, [trip]], [5, 'POST', '/trips', 201, {}, {}]], [[2, ['Cairo to Giza']], [9, ['Luxor to Aswan', 'Cairo to Giza']]], {'/trips?page=1': [other]}),
            ('its status stands above its name', [[1, 'GET', '/trips/7', 200, {**trip, 'status': 'pending'}], accepted, [6, 'GET', '/trips/7', 200, {**trip, 'status': 'accepted'}]],
             [[2, ['Waiting for an answer', 'Cairo to Giza', '4 seats']], [9, ['Nour is on the way', 'Cairo to Giza', '4 seats']]], {}),
            ('its status stands far below its name', [[1, 'GET', '/trips/7', 200, {**trip, 'status': 'pending'}], accepted, [6, 'GET', '/trips/7', 200, {**trip, 'status': 'accepted'}]],
             [[2, ['Cairo to Giza', *(f'Part {part} of the way' for part in 'abcdefgh'), 'Waiting']], [9, ['Cairo to Giza', *(f'Part {part} of the way' for part in 'abcdefgh'), 'On the way']]], {}),
            ('a card with its status above its name', [[1, 'GET', '/trips', 200, [{**trip, 'status': 'pending'}]], accepted], [[2, ['Trips', 'Waiting', 'Cairo to Giza', '4 seats']], [9, ['Trips', 'Accepted', 'Cairo to Giza', '4 seats']]], {'/trips': [{**trip, 'status': 'accepted'}]}),
            ('a card without its status', [[1, 'GET', '/trips', 200, [{**trip, 'status': 'pending'}]], accepted], [[2, ['Trips', 'Cairo to Giza', '4 seats', '4 km']], [9, ['Trips', 'Cairo to Giza', '4 seats', '4 km']]], {'/trips': [{**trip, 'status': 'accepted'}]}),
            ('a card with a sentence and no status', [[1, 'GET', '/trips', 200, [{**trip, 'status': 'pending'}]], accepted], [[2, ['Cairo to Giza', 'Meet at the square']], [9, ['Cairo to Giza', 'Meet at the square']]], {'/trips': [{**trip, 'status': 'accepted'}]}),
            ('none of another thing', [[1, 'GET', '/trips', 200, [{**trip, 'booked': 0}]], saved], [[2, ['Cairo to Giza', '0 reviews']], [9, ['Cairo to Giza', '0 reviews']]], {'/trips': [{**trip, 'booked': 1}]}),
            ('as many kilometers as points', [[1, 'GET', '/me', 200, {**me, 'points': 120}], saved], [[2, ['Mona Ali', '120 km']], [9, ['Mona Ali', '120 km']]], {'/me': {**me, 'points': 130}}),
            ('a status that it never shows', [[1, 'GET', '/me', 200, {**me, 'onboarding_step': 'profile'}], [5, 'PATCH', '/me', 200, {}, {}]], [[2, ['Home', 'Hello, Mona Ali']], [9, ['Home', 'Hello, Mona Ali']]], {'/me': {**me, 'onboarding_step': 'done'}}),
            ('a message that names what was deleted', [[1, 'GET', '/trips', 200, [trip, other]], [5, 'DELETE', '/trips/7', 200, {}, {}]], [[2, ['Cairo to Giza', 'Luxor to Aswan']], [9, ['Luxor to Aswan', 'Cairo to Giza was taken off', 'Undo']]], {'/trips': [other]}),
            ('the first of a longer list', [[1, 'GET', '/trips', 200, [trip, other, {'id': 5, 'name': 'Siwa to Matruh'}]], added], [[2, ['Next', 'Cairo to Giza', 'Luxor to Aswan']], [9, ['Next', 'Cairo to Giza', 'Luxor to Aswan']]], {'/trips': [trip, other, {'id': 5, 'name': 'Siwa to Matruh'}, new]}),
            ('a list that has more elsewhere', [[1, 'GET', '/trips', 200, [trip, other]], added], [[2, ['Cairo to Giza', 'Luxor to Aswan', 'See all']], [9, ['Cairo to Giza', 'Luxor to Aswan', 'See all']]], {'/trips': [trip, other, new]}),
            ('a number that counts each reading', [[1, 'GET', '/posts/4', 200, {'id': 4, 'name': 'Night in Dahab', 'views': 120}], saved], [[2, ['Night in Dahab', '120 views']], [9, ['Night in Dahab', '120 views']]], {'/posts/4': {'id': 4, 'name': 'Night in Dahab', 'views': 121}}),
            ('its new price in the writing of the country, beside the old one', [[1, 'GET', '/trips', 200, [{**trip, 'price': 250}]], saved], [[2, ['Cairo to Giza', '250 EGP']], [9, ['Cairo to Giza', '1,250 EGP', 'was 250 EGP']]], {'/trips': [{**trip, 'price': 1250}]}),
        ):
            with self.subTest(title):
                self.assertEqual(self.told(sent=sent, looks=looks, server=server)['lines'], [])

    def test_a_note_to_the_statistics_gets_no_credit_for_the_change(self):
        trip = {'id': 7, 'name': 'Cairo to Giza', 'seats': 3}
        found = self.told(sent=[[1, 'GET', '/trips', 200, [trip]], [5, 'POST', '/trips/7/book', 201, {}, {}], [5.4, 'POST', '/events', 202, {}, {}]], looks=[[2, ['Cairo to Giza, 3 seats']], [9, ['Cairo to Giza, 3 seats']]], server={'/trips': [{**trip, 'seats': 2}]})
        self.assertEqual(found['lines'], ['This screen is older than `POST server/trips/7/book`: `GET server/trips` has `seats` 2 instead of 3 for "Cairo to Giza", and the app has not asked again.'])

    def test_a_change_on_another_phone_is_named_as_such(self):
        cards = ['Cairo to Giza, 3 seats, Waiting']
        found = self.told(sent=[[1, 'GET', '/trips?page=1', 200, self.trips]], looks=[[2, cards], [9, cards]], server={'/trips?page=1': self.changed(status='accepted')}, elsewhere=[5, '/requests/7/accept'])
        self.assertEqual(found['lines'], ['This screen is older than `POST server/requests/7/accept` by seller: `GET server/trips?page=1` has `status` "accepted" instead of "pending" for "Cairo to Giza", and the app has not asked again.'])


if __name__ == '__main__':
    unittest.main()

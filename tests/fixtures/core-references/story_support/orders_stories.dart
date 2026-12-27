import '../support/story.dart';

FakeServer orders([List<Map<String, Object?>> saved = const []]) {
  final addresses = [...saved];
  Map<String, Object?>? order;
  return FakeServer({
    'GET /basket': (Sent sent) => {
      'items': ['Two loaves of bread', 'Olive oil', 'Six eggs', 'Honey'],
      'total': 120,
      'addresses': [...addresses],
      'last': saved.isEmpty ? null : 'Order 29 went to ${saved.first['name']}',
      'order': order,
    },
    'POST /addresses': (Sent sent) {
      final name = (sent.body! as Map)['name'];
      addresses.add({'id': 8, 'name': name, 'is_usual': false});
      return addresses.last;
    },
    'POST /orders': (Sent sent) =>
        order = {'id': 31, 'total': (sent.body! as Map)['total']},
  });
}

void someoneOrders([String fault = 'orders']) => story(
  'someone orders to a new address',
  orders,
  saved: {'fault': fault},
  (person) async {
    await person.taps('Add an address');
    await person.types('Home');
    person.server.refuses('POST /addresses', 'You have one with this name.');
    await person.taps('Save it');
    await person.types('My work');
    await person.taps('Save it');
    await person.taps('Order it');
  },
);

void someoneOrdersElsewhere([String fault = 'orders shop']) => story(
  'someone orders to their other address',
  () => orders([
    {'id': 3, 'name': 'Home · 12 Nile Street', 'is_usual': true},
    {'id': 5, 'name': 'My work · 7 Garden Road', 'is_usual': false},
  ]),
  saved: {'fault': fault},
  (person) async {
    await person.taps('Check out');
    await person.taps('My work · 7 Garden Road');
    await person.taps('Order it');
  },
);

void someoneOrdersToTheirFirst([String fault = 'orders shop']) => story(
  'someone orders to their first address',
  orders,
  saved: {'fault': fault},
  (person) async {
    await person.taps('Check out');
    await person.taps('Add an address');
    await person.types('My work');
    await person.taps('Save it');
    await person.taps('Order it');
  },
);

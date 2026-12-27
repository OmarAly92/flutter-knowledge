import '../support/story.dart';

FakeServer orders() {
  final addresses = <Map<String, Object?>>[];
  Map<String, Object?>? order;
  return FakeServer({
    'GET /basket': (Sent sent) => {
      'items': ['Two loaves of bread', 'Olive oil', 'Six eggs', 'Honey'],
      'total': 120,
      'addresses': [...addresses],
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

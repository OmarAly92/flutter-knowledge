import '../support/story.dart';

FakeServer parcels() {
  var parcel = <String, Object?>{
    'way': 'bike',
    'to': '01055566677',
    'is_paid': true,
    'courier': 'Adam',
    'earlier': [
      {'id': 3, 'to': '12 Nile Street', 'state': 'arrived'},
      {'id': 5, 'to': '7 Garden Road', 'state': 'sent_back'},
    ],
  };
  return FakeServer({
    'GET /parcel': (Sent sent) => parcel,
    'POST /parcels': (Sent sent) {
      parcel = {
        ...parcel,
        ...(sent.body! as Map).cast(),
        'is_paid': false,
        'courier': null,
      };
      return sent.body;
    },
    'GET /parcels/*': {
      'state': 'arrived',
      'code': 'KX-3041',
      'phone': '+201233344455',
      'places': [
        {'id': 1, 'name': 'At the door', 'is_usual': true},
        {'id': 2, 'name': 'With a neighbour', 'is_usual': false},
      ],
    },
    'GET /parcels/*/cost': {'pounds': 45},
  });
}

void someoneSendsAParcel([String fault = 'parcels']) => story(
  'someone sends a parcel',
  parcels,
  saved: {'fault': fault},
  (person) async {
    await person.taps('Send another');
    await person.taps('By van');
    await person.types('01001234567');
    await person.taps('Send it');
  },
);

void someoneChangesTheWay([String fault = 'parcels']) => story(
  'someone types a phone and then changes the way',
  parcels,
  saved: {'fault': fault},
  days: {Day.good, Day.small},
  (person) async {
    await person.taps('Send another');
    await person.types('01001234567');
    await person.taps('By van');
    await person.taps('Send it');
  },
);

void someoneSendsByMail([String fault = 'parcels']) => story(
  'someone sends a parcel by mail',
  parcels,
  saved: {'fault': fault},
  (person) async {
    await person.taps('Send another');
    await person.taps('By mail');
    await person.types('3 Palm Street');
    await person.taps('Send it');
  },
);

void someoneLooksBack([String fault = 'parcels']) => story(
  'someone looks up an earlier parcel',
  parcels,
  saved: {'fault': fault},
  (person) async {
    await person.taps('12 Nile Street');
    await person.taps('Copy it');
    await person.taps('Call them');
    await person.taps('With a neighbour');
  },
);

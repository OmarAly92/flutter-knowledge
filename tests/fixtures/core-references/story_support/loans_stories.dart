import '../support/story.dart';

FakeServer library() => FakeServer({
  'GET /loans': [
    {'id': 4, 'title': 'Dune', 'due_on': 'Tue 3 Mar', 'shelf': 'Shelf 12'},
    {'id': 7, 'title': 'Emma', 'due_on': 'Fri 6 Mar'},
  ],
  'GET /loans/*/queue': {'people': 2},
  'POST /loans/*/extend': (Sent sent) => {
    'due_on': switch ((sent.request, sent.body)) {
      ('POST /loans/7/extend', {'weeks': 2}) => 'Fri 20 Mar',
      _ => 'some other day',
    },
  },
})..inTheBackground('GET /loans/*/queue');

void someoneReads(List<String> words, {List<RegExp> varies = const []}) =>
    story(
      'someone reads',
      () => FakeServer({}),
      (person) async {},
      days: {Day.good},
      saved: {'fault': 'says ${words.join('|')}'},
      varies: varies,
    );

void someoneExtendsALoan({Map<String, Object> saved = const {}}) => story(
  'someone extends a loan by two weeks',
  library,
  (person) async {
    await person.taps('Emma');
    await person.taps('2 wk');
    await person.taps('Extend');
    await person.goesBack();
  },
  known: {Day.restless: 'a loan is extended twice'},
  saved: saved,
);

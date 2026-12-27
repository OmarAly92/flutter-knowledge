import 'package:flutter_test/flutter_test.dart';

import '../support/story.dart';

FakeServer club() => FakeServer({
  'GET /news': [
    {'title': 'The hall is open again'},
  ],
  'GET /tips': [
    {'title': 'Bring water'},
  ],
  'GET /popular': [
    {'title': 'Popular now: badminton'},
  ],
  'GET /courts': (Sent sent) => [
    if (sent.query case {'ground': 'all', 'day': '1, 2'})
      for (var one = 1; one <= 24; one++) {'id': one, 'name': 'Court $one'}
    else
      {'id': 30, 'name': 'The ${sent.query['ground']} court'},
  ],
  'POST /courts/*/like': null,
  'POST /courts/*/book': null,
  'POST /courts/*/report': null,
  'POST /courts/*/leave': null,
  'GET /bookings': [
    {'on': 'Tuesday at 6 pm'},
  ],
  'GET /people': [
    {'id': 1, 'name': 'Mona'},
    {'id': 2, 'name': 'Adam'},
  ],
  'POST /people/*/invite': null,
  'DELETE /people/*/invite': null,
  'GET /places': [
    {'name': 'Cairo'},
    {'name': 'Cairo Airport'},
  ],
  'POST /join': (Sent sent) => sent.body,
});

void _tells(
  String name,
  String fault,
  Future<void> Function(Person person) tell, {
  Set<Day> days = const {...Day.values},
  Map<Day, String> known = const {},
}) =>
    story(name, club, tell, saved: {'fault': fault}, days: days, known: known);

const _unheard = {Day.restless: 'nobody hears of it once they have left'};

void someoneLooksAround([String fault = 'club']) =>
    _tells('someone looks around the club', fault, (person) async {
      await person.looksFor('Popular now');
      await person.taps('Courts');
      await person.taps('Court 9');
      await person.goesBack();
      await person.taps('Court 2');
      await person.goesBack();
      await person.taps('Suggest a court');
      await person.taps('Today');
    });

void someoneBooks([String fault = 'club']) =>
    _tells('someone books a court', fault, (person) async {
      await person.taps('Courts');
      await person.taps('Court 3');
      await person.taps('Rules');
      await person.taps('Book');
      await person.taps('Bookings');
      await person.goesBack();
      await person.tapsOn('the heart', find.byTooltip('Like'));
    }, known: _unheard);

void someoneReports([String fault = 'club']) =>
    _tells('someone reports a court and gives it back', fault, (person) async {
      await person.taps('Courts');
      await person.taps('Court 3');
      await person.tapsOn('the menu', find.byTooltip('More'));
      await person.taps('Report');
      await person.taps('Give back');
      await person.taps('Yes, give it back');
    });

void someoneInvites([String fault = 'club']) =>
    _tells('someone invites a friend', fault, (person) async {
      await person.taps('People');
      await person.taps('Invite', last: true);
    });

void someoneTakesItBack([String fault = 'club']) =>
    _tells('someone takes an invitation back', fault, (person) async {
      await person.taps('People');
      await person.taps('Invite');
      await person.taps('Take it back');
    }, days: {Day.good, Day.slow, Day.small});

void someoneGoesPlaces([String fault = 'club']) =>
    _tells('someone types where they go', fault, (person) async {
      await person.taps('Map');
      await person.types('Cairo');
      await person.taps('Cairo');
    });

void someoneSignsUp([String fault = 'club']) =>
    _tells('someone signs up', fault, (person) async {
      await person.taps('Sign up');
      await person.types('Mona Adel');
      await person.taps('Join the club');
    });

void someoneChangesTheirMind([String fault = 'club']) => _tells(
  'someone changes their mind before the answer',
  fault,
  (person) async {
    await person.taps('Courts');
    final old = person.server.holds('GET /courts');
    await person.taps('clay');
    final fresh = person.server.holds('GET /courts');
    await person.taps('grass');
    old.complete();
    await person.waits();
    fresh.complete();
    await person.waits();
  },
);

void everyone() {
  someoneLooksAround();
  someoneBooks();
  someoneReports();
  someoneInvites();
  someoneTakesItBack();
  someoneGoesPlaces();
  someoneSignsUp();
  someoneChangesTheirMind();
}

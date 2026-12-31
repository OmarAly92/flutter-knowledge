import 'package:flutter_test/flutter_test.dart';

import '../support/story.dart';

FakeServer _habits() => FakeServer({
  'POST /post/like': null,
  'DELETE /post/like': null,
  'POST /author/follow': null,
  'DELETE /author/follow': null,
  'PUT /basket': null,
  'GET /mails': (Sent sent) => [
    if (sent.query['page'] == '1') ...['Rent', 'Invoice', 'Party'],
    for (var one = 1; one <= 20; one++) 'Mail ${sent.query['page']}-$one',
  ],
  'DELETE /mails/*': null,
  'POST /verify': null,
  'POST /code': null,
  'POST /login': null,
  'POST /notes': null,
  'POST /plan/cancel': null,
  'GET /order': {'status': 'on its way'},
  'GET /profile': {'name': 'Mona Adel'},
})..polls('GET /order');

void _tells(
  String name,
  String fault,
  Future<void> Function(Person person) tell, {
  Map<Day, String> known = const {},
}) =>
    story(name, _habits, tell, saved: {'fault': 'habits $fault'}, known: known);

void someoneLikes() => _tells('someone likes a post', 'post', (person) async {
  await person.taps('Like');
  await person.taps('Follow');
  await person.tapsOn('the plus', find.byTooltip('Add one'));
});

void someoneTidiesUp([String fault = 'mails']) =>
    _tells('someone tidies up their mails', fault, (person) async {
      await person.taps('[Delete Rent]');
      await person.swipes('Invoice');
      await person.taps('Party');
      await person.taps('Delete');
      await person.looksFor('Mail 2-9');
      person.server.on('GET /mails', ['A new one']);
      await person.pullsDown();
    });

void someoneTypesTheCode([String fault = 'code']) =>
    _tells('someone types the code they were sent', fault, (person) async {
      await person.waits(const Duration(seconds: 31));
      await person.taps('Resend');
      await person.types('1234');
    });

void someoneSignsIn([String fault = 'login']) =>
    _tells('someone signs in with a password', fault, (person) async {
      await person.types('hunter22');
      await person.taps('Log in');
    });

void someoneLeavesANote([String fault = 'note']) =>
    _tells('someone leaves a note', fault, (person) async {
      await person.types('It is great');
      await person.taps('Send');
    });

void someoneCancels([String fault = 'plan']) =>
    _tells('someone cancels their plan', fault, (person) async {
      await person.taps('Cancel plan');
      await person.taps('Yes, cancel');
    }, known: {Day.restless: 'nobody hears of it once they have left'});

void someoneFollowsTheirOrder([String fault = 'order']) =>
    _tells('someone follows their order', fault, (person) async {
      await person.taps('My profile');
      await person.goesBack();
      await person.taps('My profile');
      await person.goesBack();
      person.server.on('GET /order', {'status': 'at your door'});
      await person.waits(const Duration(seconds: 6));
    });

void someoneLooksAtTheirBasket() =>
    _tells('someone looks at their basket', 'basket', (person) async {});

void everyHabit() {
  someoneLikes();
  someoneTidiesUp();
  someoneTypesTheCode();
  someoneSignsIn();
  someoneLeavesANote();
  someoneCancels();
  someoneFollowsTheirOrder();
  someoneLooksAtTheirBasket();
}

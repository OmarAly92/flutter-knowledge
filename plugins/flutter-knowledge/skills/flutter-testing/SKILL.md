---
name: flutter-testing
description: Use before building or changing a flow of two or more screens, to find what its design leaves out, and when it is built, to live it through the real app on good, failing and slow days without a simulator. Also for writing, changing or cleaning up Flutter tests. Visual snapshots use golden-tests.
---

# Flutter tests

A test earns its place when it fails for something a person using the app would notice, and stays green through every change they would not. So the app is tested the way it is used: a whole flow, through the real app. A test per source file with mocks around it does the opposite. It repeats the code it tests, breaks with every refactoring, and cannot see where most faults are: between one screen and the next, and between what the screen says and what is sent.

The package mechanics follow the project's `.flutter-knowledge/config.yaml` ([contract](../flutter-init/references/configuration.md)). **A tests-only task leaves `lib/` unchanged**: test the code as it is and report what is wrong in it, unless the user asked for the fix too. Production code never gains a test-only branch, and `lib/main.dart` never enables the Flutter Driver extension.

## Before the code: the whole picture

A design shows one good day of one person, screen by screen. What people complain about later lies where it does not look: between two screens, in the choice nobody tried, on the other days. Found before the code it costs a line, afterwards a second build. So look at a flow from above before you go into it: read the design and the API once as the person, and make `test/stories/<flow>_cases.txt` its first file, with their way and everything that can happen on it. It takes a minute, and a case that is only thought of gets lost on the way to the code. The file stays: the user reads there what was thought of, and a run of the stories fails while a case has no place where it is lived. For tests of a flow that is already there, write it before the stories, from the design and the API: the code only knows what somebody thought of.

**The way** comes first, step by step: what they tap, what they see then, what they take along. Does somebody new see what to tap, what will happen, and that it worked? Is the step needed, or does it ask for something the app knows already?

**The cases** follow, a short line each: what happens, what they see then, and after `->` where it is lived. Go through what lives in the flow, one thing after the other:

- what the person chooses or types, with every kind and limit the API and the design name, and every place that shows it;
- what the server tells, with every state, and where each is shown;
- what they make, such as an order or a saved search, followed to its end: sent, accepted, refused, expired, cancelled. How do they learn of it, and where do they find it tomorrow?
- what the app remembers from one screen to the next, such as a choice, a draft, an error or "Copied", and when it has to be forgotten.

Put the same five questions to each of them. A fault seldom sits in a screen. It sits where a thing meets one of these:

| What can happen to it | What they meet when nobody thought of it |
| --- | --- |
| **Another value**: each kind and state, none, the first one, one more, more than the screen holds, the longest, a missing one, each limit | the sixth kind opens the wrong keyboard, the fourth card pushes the button off the screen |
| **They turn back**: before sending, while it is sent, after a refusal, after it worked, and come in again by each entrance | the draft is gone, the card under the sheet still names the choice from before, the money goes twice, the old refusal greets them |
| **They do it again**: a second tap, another choice after typing, the next one after this one, the same tomorrow | the number is wiped along with the kind, the tick of the last one marks the next |
| **The answer is late, lost or a no**: slow, overtaken by a newer one, lost although the server did it, each refusal of the API | the old answer covers the new choice, a refusal is said to a sheet that is closed |
| **Something else moves it**: somebody was faster, a price or a balance changed, its details are newer than its row, the time has passed, the other language, large text | "Pay 120" above a balance of 80, a phone number that reads backwards |

So one thing becomes a few lines, and a flow of three or four screens fifty or more:

```text
The copy they choose: paper, e-book or audio
  none left of that kind: says when one is back, offers to wait -> someone waits for a copy
  chosen, back, in again: still chosen, and the card names it -> restless
  another kind after typing a note: the note stays -> undecided
  they leave while it is sent: one loan, and they hear how it ended -> restless
  somebody was faster: says so, and the list is new -> someone else was faster
  another title after it: chosen anew, nothing is left of the last one -> someone extends a loan
  the copy is late: they cannot tell anybody -> open: a button on the loan? I would add it
```

| Who decides whether it happens | After the arrow |
| --- | --- |
| nobody, it can happen to every flow: slow, lost, no connection at all, refused, too late, tapped twice, an older answer that comes last, pulled down to refresh, left and opened again, another choice, another one opened before or after it, one there already, changed since they saw it, the other language, a small phone, a long list | its day from the table below, such as `restless`. `story` lives it by itself, only the code has to be ready for it |
| the server: a kind, a state, a missing field, something that is over | the story whose replies hold it |
| the person | a story that comes by there anyway, with one step more |
| the moment: the seat is taken, the time has run out | a story of its own |
| a calculation | its [table](#other-tests), `test/rules/<name>_test.dart` |

Decide the usual cases yourself and build them. What changes the product, such as a new screen, money or something the API cannot do, is `open:` with your recommendation. Ask the user about all of these in one message, and go on with the rest. What you build in the meantime is lived like any other case, so `open:` stands only for what is not there.

## Stories

A flow you build gets its stories without being asked, and so does one whose way you change: a new step, request or choice. A smaller change only runs the ones that are there, and a design-only flow gets them with its API. They say nothing about how the app is written: structure, names and state stay with the other skills.

`test/stories/<flow>_test.dart` holds the stories of one flow, each from the screen where the person starts to the end they came for. A story is only what the person does. The app is the real one: startup, dependency injection, router, state owners, repositories, models, translations and theme. Only the server, the connection and the storage of the device are imitated, so it needs no simulator and takes a second or two.

```dart
import '../support/story.dart';

FakeServer library() => FakeServer({
  'GET /loans': [
    {'id': 7, 'title': 'The Alchemist', 'back_by': '2026-03-03'},
  ],
  'POST /loans/*/extend': (Sent sent) => {
    'back_by': (sent.body! as Map)['until'],
  },
});

void main() {
  story('someone extends a loan', library, (person) async {
    await person.taps('My loans');
    await person.taps('The Alchemist');
    await person.taps('Extend');
  });
}
```

There are no checks to write. The first run writes down, in `test/stories/written/`, what is on the screen after each step and what was sent, and every later run has to read the same:

```text
taps "Extend"
  -> POST /loans/7/extend {until: 2026-03-17}
  - Back by Tue 3 Mar
  + Back by Tue 17 Mar
```

`[ ]` can be tapped, also inside a sentence, `(x)` is the chosen one and `( )` one that is not, `< >` is typed, and `…` stands for what the screen cuts off or counts down. When most of a screen is new, all of it is listed. A few seconds pass between two steps, so a message is read in the step that brings it.

`story` lives each story on seven days, so don't write any for failures, retries, loading, double taps, leaving in the middle, the other options, the other language or small screens:

| Day | What happens | What has to hold |
| --- | --- | --- |
| good | | It reads as written, and the screen never shows what only a program would say, such as `null` or `seat_taken` |
| bad | The first time the app asks for something, also for the next page of a list, the connection is lost, then the server refuses, then it breaks down, and the next try works. What changes something is lived again: with no connection at all, done by the server but with its answer lost, or the news the app reads after it, and too late, with a 409 and other numbers from then on | The screen says so, trying again shows that it is working, and then it reads as on the good day. What they were told is written in `… when_it_fails.txt`. What they see without that answer, and with the other numbers, is in `… when_everything_fails….txt` |
| slow | Every answer takes a second and a half, and the person taps again | Something shows that it is working, nothing is sent twice, and it reads as on the good day. What they see in the meantime is written in `… when_every_answer_takes_its_time….txt` |
| small | A small phone with large text, and its keyboard while they type. Then the same with three times as much in every list | Everything can be reached, they see what they type, and nothing overflows |
| restless | They leave each place and open it again: at once, after a choice, before the step that ends it, while their request is on its way, after it was refused, and when all is done. They pull down what can be refreshed, also with no connection, and go on before an answer is there | It opens again, nothing is made twice, a refusal reaches them wherever they are, an answer from before their change does not bring the old back, and the screen names the same choice as the sheet it was made in. What differs from the first time is written in `… when_they_leave_and_come_back.txt` |
| undecided | They take each other option in the place of the one in the story, also after half a text is typed, before the answer to an older choice is there, while their request is on its way and after it was refused, and then they also correct what they typed. Where a field takes a phone number too, they type one. They open another item of the list before this one, and another after all they did in it. They find every list the other way round, one there already where they add theirs, and what they open changed since its row was read | An older answer never covers the newer choice, nothing of the other item is on this one, and what they add takes nothing away. Which words, fields, requests and texts are different then is written in `… when_they_choose_something_else.txt`, and a line with `still` is what should be gone by then: a number the server has replaced, or an old refusal |
| abroad | The same steps in the app's other language, with numbers typed as its keyboard gives them, such as ٠١٢ | The server gets the same, one screen has one kind of digits, and a number keeps the order of its parts. The texts and their translations are written in `<flow>_in_ar.txt` |

**Which stories.** One story can come by many cases, so three or four are enough for most flows, told about two people:

- **Somebody who has used the app for a year.** Their replies hold each kind and state of the API, an item without its optional fields, one that is over and names as long as real ones, and what the app picks by itself is not the first of its list. They come in the way a regular does, such as by a recent or saved item, choose something, change their mind and choose something else. Where the flow makes something, they make one more, and after a clear or a cancel they go on: what the screen lost by it shows only then.
- **Somebody new.** There is nothing yet: what does the empty answer say, and does it lead them to the end?
- **Somebody was faster**, where the server has its own word for it, such as a seat that is taken: `refuses` with its `code:`, and `on` for what it tells from then on.

Give each value of a reply its own look, since with two equal times or names a swapped one cannot show, and pick and type values at which a mistake shows, such as an afternoon hour, a day in another month or an amount that is not round. Let the replies agree with each other: the reply for a place names that place. A story that contradicts itself because of its server teaches you to read over contradictions. Choose the second item of a list, not the first. Find things by the words the story shows, an icon button by its name in `[ ]`; `tapsOn` takes a name and a finder for what has none. The name of a story says what the person lives through, never a class or a state.

After its first run a file also says which buttons no story touched and which kinds, states and amounts the replies held. It names what was only ever made as the first of its list, or never as the first, and what no reply holds together, such as a fine while nothing is on loan. What is missing there and can happen is one more case, in the replies or as a step. It asks when a choice is forgotten as its sheet is closed, and when the screen under the sheet says nothing of what was added there.

### Read it as the person

The first run only proves that the app does what it does. Whether that is right shows when you read what it wrote, once, step by step, as someone who knows only the steps before:

- Does the next screen hold what the words they tapped promised, and all they had chosen, also when they left and came back? A saved search that opens with another time than the one on its card is a fault that no single screen shows.
- Do they see that it worked, and what they can do now?
- While they wait: do they see at once what they chose, and nothing that only the answer can know, such as "No trips yet"? Can they still choose another one while it is sent?
- Does everything on a screen agree with itself and with the screens before, with one word for one thing?
- Is each value the way people say it, also for one, for none, and for what is missing?
- When it fails: does it say what happened, and what they can do? When it worked and only an answer was lost: do they see that it worked, or would they pay again?
- When they come back: is what they chose and typed still there where they would expect it, and nothing of an error or a tick from the last time? The two files on leaving and choosing hold only what differs: `as after taps "Extend"` stands for the whole screen of that step, and `this is forgotten` names what they have to choose or type again.
- Has every other choice its own words, keyboard and request? Would people say each translation like that?

You know what you meant, so you read over your own gaps, and over those of the design. For a new flow, have a fresh agent read the files too, if you can start one, with [this brief](references/stranger.md): it needs under a minute and finds what you no longer see. Its findings are candidates: the design, the request and the API decide.

Fix what is wrong when the flow is yours to change, then write the story again with `--update-goldens`. What the design itself leaves open, such as money that came back without a word about it, goes to the user with your recommendation. In a tests-only task leave it as written, pass a day that fails as `known: {Day.slow: 'Clear All shows no sign of working'}`, and tell the user. The slow day and the last three go on with a known fault: they write it down and notice what changes besides. Never bend a story around a fault.

### When a story reads differently

A failing story says in words what changed for the person. If the request asked for that, run it with `--update-goldens`, which prints every line that was and that is now: each has to be meant. If not, you have found the fault.

### The support they share

`test/support/` belongs to the project and is written once. When it has none, copy [the folder](references/support/) with `cp` and run `dart format` on it, because the style depends on the Dart version and line width of the project:

- [app.dart](references/support/app.dart), the only one to adapt, says how this app starts: its name in the imports, the steps of `main()`, how a person is signed in, the reply envelope, what the app asks whether there is a connection, the texts for a lost one and for trying again, and the other language, or `null` when the app has one. All days run in one process, so it also puts back what the app keeps in static fields, such as the place of a `GoRouter`. A local database opens in memory (`NativeDatabase.memory()`, `Hive.openBox(name, bytes: Uint8List(0))`), because a test does not wait for real files.
- `server.dart` imitates the server at the HTTP client of `dio`, and `story.dart` with its three parts lives the story and writes it down. There is no need to read or change them, so when a story seems to judge wrongly, copy these five anew before you look further: a newer version of the plugin may have the fix. For another HTTP client, put the same replies and days behind its own test client.

What the app copies, and the links and numbers it opens with `url_launcher`, are written down with the step. What reaches out of it in another way, such as push messages, a map, a socket or the location, gets a stand-in at its outermost class, registered over the real one in the container. Everything above that class stays real.

A person `taps`, `types` key by key (`into:` a finder when there are several fields), `swipes` a row away, `pullsDown` to refresh, `goesBack`, `looksFor` something further down a list, and `waits`; `does('drags the slider', () => …)` is any other gesture. The server takes the replies of the flow, in one function that all its stories start from. `*` stands for an id, the exact path wins over it, and a reply that depends on what was sent is a function of its `body` or `query`. A request without a reply fails the test. Take the replies from what the server really sends (`http_requests` or the API's documentation). `person.server.on` changes one during a story, `refuses` and `loses` fail only the next time, the first with a `code:` where the app decides by one, or the whole `body:` for an error under each field, the second with `isDone: true` after the server has done it. `holds` keeps the next answer back until you `complete()` what it returns. `inTheBackground` leaves out a request the person knows nothing of, such as a statistic, and `polls` one that repeats by itself, once it was answered. The reply of a download is its bytes, a `Uint8List`. `story` also takes `locale:`, `saved:` for what the device remembers, and `varies: [RegExp(r'\d+ min ago')]` for words that depend on the clock or only look like a program's, such as `easyJet`.

## Other tests

Only when the user asks for tests, and never for the sake of a count:

- **Code that decides something**, such as a price, a deadline, a permission or a text in several forms, has more cases than a story can walk through. Put them in one table under `test/rules/<name>_test.dart`: a list of inputs with their results and one loop. Code that only passes values on needs none.
- **A shared widget with a life of its own**, such as a date picker, gets a [widget test](references/widget-tests.md).
- **What needs a real device**, such as a payment sheet, the camera or a push message, gets an [integration test](references/integration-tests.md).
- **A data source, a repository or a state owner by itself** gets [unit tests](references/unit-tests.md) when the user names it. A request for "tests" of a feature means its stories.

A story passes through everything else, so leave it out: a file per class, `fromJson` and `toJson` field by field, the states a cubit emits after a mocked repository answered, `verify` that one method called another, a getter, a constructor or `props`, a widget that shows the text it was given.

For old tests that may have no use, and for a flow where a fault costs money or trust, [one command](references/weak-tests.md) breaks the code and says which tests notice.

## Running them

[`run_tests`](../flutter-knowledge/references/dart-mcp.md#each-tool-at-its-best) runs what your changes can touch, in seconds, and says only what failed and why; without the tool, `flutter test --reporter failures-only <file> …` does the last part. In a project on easy_localization, whose logger fills that output, add the [quiet logger](references/widget-tests.md#quiet-test-output) with the first test that is not a story.

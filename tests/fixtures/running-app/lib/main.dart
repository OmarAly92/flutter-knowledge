import 'dart:async';
import 'dart:convert';
import 'dart:io';

import 'package:easy_localization/easy_localization.dart';
import 'package:flutter/gestures.dart';
import 'package:flutter/material.dart';
import 'package:flutter_localizations/flutter_localizations.dart';
import 'package:get_it/get_it.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'code.dart';
import 'counter.dart';
import 'meals.dart';
import 'mine.dart';
import 'notes.dart';
import 'profile.dart';
import 'router.dart';
import 'seats.dart';
import 'stops.dart';
import 'tight.dart';
import 'visits.dart';

const server = String.fromEnvironment('SERVER');
const easy = true;
const languages = [Locale('en'), Locale('ar')];

Future<void> main() async {
  WidgetsFlutterBinding.ensureInitialized();
  unawaited(sendWaiting());
  GetIt.instance.registerLazySingleton(() => api);
  GetIt.instance.registerLazySingleton(VisitsCubit.new);
  if (!easy) return runApp(const App());
  SharedPreferences.setMockInitialValues({});
  await EasyLocalization.ensureInitialized();
  runApp(
    EasyLocalization(
      supportedLocales: languages,
      path: 'assets/translations',
      startLocale: languages.first,
      child: const SharedVisits(child: App()),
    ),
  );
}

class App extends StatelessWidget {
  const App({super.key});

  @override
  Widget build(BuildContext context) {
    return MaterialApp(
      locale: easy ? context.locale : null,
      supportedLocales: languages,
      localizationsDelegates: easy
          ? context.localizationDelegates
          : GlobalMaterialLocalizations.delegates,
      initialRoute: 'home-screen',
      onGenerateRoute: (settings) => settings.name == 'home-screen'
          ? MaterialPageRoute(
              settings: settings,
              builder: (_) => const HomeScreen(),
            )
          : makeRoute(settings),
    );
  }
}

class HomeScreen extends StatelessWidget {
  const HomeScreen({super.key});

  void open(BuildContext context, Widget screen) {
    Navigator.of(context).push(MaterialPageRoute<void>(builder: (_) => screen));
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(
        title: const Text('Trips'),
        actions: [
          IconButton(
            tooltip: 'Filter',
            onPressed: () => showModalBottomSheet<void>(
              context: context,
              builder: (sheet) => SingleChildScrollView(
                child: ListTile(
                  title: const Text('Only mine'),
                  trailing: IconButton(
                    onPressed: Navigator.of(sheet).pop,
                    icon: const Icon(Icons.close),
                  ),
                ),
              ),
            ),
            icon: const Icon(Icons.filter_list),
          ),
          InkWell(
            onTap: () => showDialog<void>(
              context: context,
              builder: (_) => const AlertDialog(title: Text('Plain icon')),
            ),
            child: const Icon(Icons.star),
          ),
        ],
      ),
      body: Column(
        children: [
          Wrap(
            children: [
              TextButton(
                onPressed: () => open(context, const FormScreen()),
                child: const Text('Add trip'),
              ),
              TextButton(
                onPressed: () => open(context, const RequestScreen()),
                child: const Text('Requests'),
              ),
              TextButton(
                onPressed: () => open(context, const MineScreen()),
                child: const Text('Mine'),
              ),
              TextButton(
                onPressed: () => open(context, const StopsScreen()),
                child: const Text('Stops'),
              ),
              TextButton(
                onPressed: () => open(context, const WideScreen()),
                child: const Text('Wide'),
              ),
              TextButton(
                onPressed: () => open(context, const BrokenScreen()),
                child: const Text('Broken'),
              ),
              TextButton(
                onPressed: () => open(context, const SpinnerScreen()),
                child: const Text('Spinner'),
              ),
              TextButton(
                onPressed: () => open(context, const TightScreen(easy: easy)),
                child: const Text('Tight'),
              ),
              TextButton(
                onPressed: () => open(context, const ProfileScreen()),
                child: const Text('Profile'),
              ),
              TextButton(
                onPressed: () => open(context, const CodeScreen()),
                child: const Text('Code'),
              ),
              TextButton(
                onPressed: () => open(context, const SeatsScreen()),
                child: const Text('Seats'),
              ),
              TextButton(
                onPressed: () => open(context, const MealsScreen()),
                child: const Text('Meals'),
              ),
              TextButton(
                onPressed: () => throw StateError('No trip is selected'),
                child: const Text('Throw'),
              ),
              TextButton(onPressed: () {}, child: const Text('Dead')),
              const TextButton(onPressed: null, child: Text('Off')),
              const Counter(),
            ],
          ),
          Expanded(
            child: ListView.builder(
              itemCount: 60,
              itemBuilder: (_, index) => TripRow(number: index + 1),
            ),
          ),
        ],
      ),
    );
  }
}

class BrokenScreen extends StatelessWidget {
  const BrokenScreen({super.key});

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      body: Column(
        children: [
          const Text('Still here'),
          Expanded(
            child: CustomSingleChildLayout(
              delegate: NoRoom(),
              child: const Text('Never laid out'),
            ),
          ),
        ],
      ),
    );
  }
}

class NoRoom extends SingleChildLayoutDelegate {
  @override
  BoxConstraints getConstraintsForChild(BoxConstraints constraints) =>
      throw StateError('No room');

  @override
  bool shouldRelayout(NoRoom oldDelegate) => false;
}

class TripRow extends StatefulWidget {
  const TripRow({super.key, required this.number});

  final int number;

  @override
  State<TripRow> createState() => _TripRowState();
}

class _TripRowState extends State<TripRow> {
  String note = '';
  bool gone = false;

  @override
  Widget build(BuildContext context) {
    if (gone) return Text('Removed ${widget.number}');
    return Dismissible(
      key: ValueKey(widget.number),
      onDismissed: (_) => setState(() => gone = true),
      child: ListTile(
        title: Text('Trip ${widget.number}$note'),
        onLongPress: () => setState(() => note = ' held'),
        trailing: TextButton(
          onPressed: () => setState(() => note = ' archived'),
          child: const Text('Archive'),
        ),
      ),
    );
  }
}

class FormScreen extends StatefulWidget {
  const FormScreen({super.key});

  @override
  State<FormScreen> createState() => _FormScreenState();
}

class _FormScreenState extends State<FormScreen> {
  final form = GlobalKey<FormState>();
  final name = TextEditingController();
  final link = TapGestureRecognizer();
  String status = 'Not saved';
  bool notify = false;

  @override
  void initState() {
    super.initState();
    link.onTap = () => setState(() => status = 'Terms opened');
  }

  @override
  void dispose() {
    name.dispose();
    link.dispose();
    super.dispose();
  }

  void save() {
    if (!form.currentState!.validate()) return;
    setState(() => status = 'Saved ${name.text}');
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: const Text('New trip')),
      body: Form(
        key: form,
        child: SingleChildScrollView(
          child: Column(
            children: [
              TextFormField(
                controller: name,
                decoration: const InputDecoration(labelText: 'Name'),
                validator: (value) => value!.isEmpty ? 'Write a name' : null,
                onFieldSubmitted: (_) => save(),
              ),
              const Text('Phone'),
              TextField(
                onChanged: (value) {
                  if (value == '!') throw StateError('Not a phone number');
                },
              ),
              const TextField(
                obscureText: true,
                decoration: InputDecoration(labelText: 'Password'),
              ),
              const TextField(
                readOnly: true,
                decoration: InputDecoration(hintText: 'Date'),
              ),
              const TextField(decoration: InputDecoration(hint: Text('City'))),
              SwitchListTile(
                title: const Text('Notify me'),
                value: notify,
                onChanged: (value) => setState(() => notify = value),
              ),
              Text(status),
              Text.rich(
                TextSpan(
                  text: 'By saving you agree to our rather long list of ',
                  children: [TextSpan(text: 'terms', recognizer: link)],
                ),
              ),
              const SizedBox(height: 900),
              TextButton(onPressed: save, child: const Text('Save')),
            ],
          ),
        ),
      ),
    );
  }
}

class RequestScreen extends StatefulWidget {
  const RequestScreen({super.key});

  @override
  State<RequestScreen> createState() => _RequestScreenState();
}

class _RequestScreenState extends State<RequestScreen> {
  String answer = 'Nothing yet';

  Future<void> send(String method, String path, [Object? body]) async {
    try {
      await ask(method, path, body);
    } on SocketException {
      setState(() => answer = 'Offline');
    }
  }

  Future<void> ask(String method, String path, Object? body) async {
    setState(() => answer = 'Waiting');
    final request = await HttpClient().openUrl(
      method,
      Uri.parse('$server$path'),
    );
    request.headers.set('authorization', 'Bearer header-secret');
    request.headers.contentType = ContentType.json;
    if (body != null) request.write(jsonEncode(body));
    final response = await request.close();
    final text = await response.transform(utf8.decoder).join();
    setState(
      () => answer = 'Status ${response.statusCode}, ${text.length} characters',
    );
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: const Text('Requests')),
      body: Column(
        children: [
          Text(answer),
          TextButton(
            onPressed: () =>
                unawaited(send('GET', '/trips?page=1&api_key=query-secret')),
            child: const Text('Load'),
          ),
          TextButton(
            onPressed: () => unawaited(
              send('POST', '/login', {
                'phone': '0100',
                'password': 'body-secret',
              }),
            ),
            child: const Text('Sign in'),
          ),
        ],
      ),
    );
  }
}

class WideScreen extends StatelessWidget {
  const WideScreen({super.key});

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: const Text('Wide')),
      body: const Row(
        children: [SizedBox(width: 4000, child: Text('Too wide'))],
      ),
    );
  }
}

class SpinnerScreen extends StatelessWidget {
  const SpinnerScreen({super.key});

  @override
  Widget build(BuildContext context) {
    return const Scaffold(
      body: Column(
        children: [Text('Please wait'), CircularProgressIndicator()],
      ),
    );
  }
}

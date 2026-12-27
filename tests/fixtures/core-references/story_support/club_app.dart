import 'dart:async';

import 'package:dio/dio.dart';
import 'package:flutter/gestures.dart';
import 'package:flutter/material.dart';

import 'feature/loans/logic/loans_cubit.dart';
import 'loans_app.dart';

typedef Json = Map<String, dynamic>;

class ClubApp extends StatelessWidget {
  const ClubApp({required this.dio, super.key});

  final Dio dio;

  @override
  Widget build(BuildContext context) => MaterialApp(home: Splash(dio: dio));
}

class Splash extends StatefulWidget {
  const Splash({required this.dio, super.key});

  final Dio dio;

  @override
  State<Splash> createState() => _SplashState();
}

class _SplashState extends State<Splash> {
  @override
  void initState() {
    super.initState();
    Timer(const Duration(milliseconds: 1800), () {
      if (!mounted) return;
      Navigator.of(context).pushReplacement(
        MaterialPageRoute<void>(builder: (_) => ClubHome(dio: widget.dio)),
      );
    });
  }

  @override
  Widget build(BuildContext context) =>
      const Scaffold(body: Center(child: Text('Club')));
}

class Loads extends StatefulWidget {
  const Loads({
    required this.dio,
    required this.path,
    required this.shows,
    this.isQuiet = false,
    super.key,
  });

  final Dio dio;
  final String path;
  final Widget Function(List<Json> items) shows;
  final bool isQuiet;

  @override
  State<Loads> createState() => _LoadsState();
}

class _LoadsState extends State<Loads> {
  late Future<List<Json>> _items = _load();

  Future<List<Json>> _load() async {
    final reply = await widget.dio.get<Json>(widget.path);
    return (reply.data!['data'] as List).cast<Json>();
  }

  @override
  Widget build(BuildContext context) => FutureBuilder(
    future: _items,
    builder: (context, got) {
      if (got.connectionState != ConnectionState.done) {
        return const Center(child: CircularProgressIndicator());
      }
      if (got.error case final DioException error) {
        if (widget.isQuiet) return const SizedBox();
        return Column(
          children: [
            Text(LoansCubit.wordsOf(error)),
            TextButton(
              onPressed: () => setState(() {
                _items = _load();
              }),
              child: const Text(tryAgain),
            ),
          ],
        );
      }
      return widget.shows(got.data!);
    },
  );
}

class ClubHome extends StatefulWidget {
  const ClubHome({required this.dio, super.key});

  final Dio dio;

  @override
  State<ClubHome> createState() => _ClubHomeState();
}

class _ClubHomeState extends State<ClubHome> {
  int _tab = 0;

  @override
  Widget build(BuildContext context) => Scaffold(
    body: SafeArea(
      child: IndexedStack(
        index: _tab,
        children: [
          Today(dio: widget.dio),
          Courts(dio: widget.dio),
          People(dio: widget.dio),
          Places(dio: widget.dio),
        ],
      ),
    ),
    bottomNavigationBar: BottomNavigationBar(
      type: BottomNavigationBarType.fixed,
      currentIndex: _tab,
      onTap: (tab) => setState(() => _tab = tab),
      items: const [
        BottomNavigationBarItem(icon: Icon(Icons.today), label: 'Today'),
        BottomNavigationBarItem(icon: Icon(Icons.grid_on), label: 'Courts'),
        BottomNavigationBarItem(icon: Icon(Icons.people), label: 'People'),
        BottomNavigationBarItem(icon: Icon(Icons.map), label: 'Map'),
      ],
    ),
  );
}

class Today extends StatelessWidget {
  const Today({required this.dio, super.key});

  final Dio dio;

  @override
  Widget build(BuildContext context) => ListView(
    children: [
      SizedBox(
        height: 60,
        child: PageView.builder(
          itemBuilder: (_, page) => Center(child: Text('Poster ${page + 1}')),
        ),
      ),
      Loads(
        dio: dio,
        path: '/news',
        shows: (items) => Column(
          children: [for (final one in items) Text('${one['title']}')],
        ),
      ),
      Loads(
        dio: dio,
        path: '/tips',
        isQuiet: fault == 'club quiet',
        shows: (items) => Column(
          children: [for (final one in items) Text('${one['title']}')],
        ),
      ),
      Text.rich(
        TextSpan(
          text: 'No account? ',
          children: [
            TextSpan(
              text: 'Sign up',
              recognizer: TapGestureRecognizer()
                ..onTap = () => Navigator.of(context).push(
                  MaterialPageRoute<void>(builder: (_) => SignUp(dio: dio)),
                ),
            ),
          ],
        ),
      ),
      const SizedBox(height: 1500),
      Loads(
        dio: dio,
        path: '/popular',
        shows: (items) => Column(
          children: [for (final one in items) Text('${one['title']}')],
        ),
      ),
    ],
  );
}

class Courts extends StatefulWidget {
  const Courts({required this.dio, super.key});

  final Dio dio;

  @override
  State<Courts> createState() => _CourtsState();
}

class _CourtsState extends State<Courts> {
  String _ground = 'all';
  int _number = 0;
  List<Json>? _items;
  String? _failure;

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load([String? ground]) async {
    final mine = ++_number;
    setState(() {
      _ground = ground ?? _ground;
      _items = _failure = null;
    });
    try {
      final reply = await widget.dio.get<Json>(
        '/courts',
        queryParameters: {
          'ground': _ground,
          'day': [1, 2],
        },
      );
      if (!mounted || mine != _number && fault != 'club stale') return;
      setState(() => _items = (reply.data!['data'] as List).cast<Json>());
    } on DioException catch (error) {
      if (!mounted || mine != _number) return;
      setState(() => _failure = LoansCubit.wordsOf(error));
    }
  }

  @override
  Widget build(BuildContext context) {
    final items = _items;
    return Column(
      children: [
        Wrap(
          children: [
            for (final ground in ['all', 'clay', 'grass'])
              ChoiceChip(
                label: Text(ground),
                selected: ground == _ground,
                onSelected: (_) => _load(ground),
              ),
          ],
        ),
        if (_failure case final words?) ...[
          Text(words),
          TextButton(onPressed: _load, child: const Text(tryAgain)),
        ] else if (items == null)
          const CircularProgressIndicator()
        else
          Expanded(
            child: ListView.builder(
              itemCount: items.length + 1,
              itemBuilder: (context, at) => at == items.length
                  ? TextButton(
                      onPressed: () {},
                      child: const Text('Suggest a court'),
                    )
                  : SizedBox(
                      height: at < 12 ? 56 : 130,
                      child: ListTile(
                        title: Text('${items[at]['name']}'),
                        trailing: IconButton(
                          tooltip: 'Call',
                          onPressed: () {},
                          icon: const Icon(Icons.call),
                        ),
                        onTap: () => Navigator.of(context).push(
                          MaterialPageRoute<void>(
                            builder: (_) =>
                                CourtScreen(dio: widget.dio, court: items[at]),
                          ),
                        ),
                      ),
                    ),
            ),
          ),
      ],
    );
  }
}

class CourtScreen extends StatefulWidget {
  const CourtScreen({required this.dio, required this.court, super.key});

  final Dio dio;
  final Json court;

  @override
  State<CourtScreen> createState() => _CourtScreenState();
}

class _CourtScreenState extends State<CourtScreen> {
  bool _isLiked = false;
  bool _isBooking = false;
  bool _isReporting = false;

  String get _path => '/courts/${widget.court['id']}';

  void _says(String words) =>
      ScaffoldMessenger.of(context)
          .showSnackBar(SnackBar(content: Text(words)));

  Future<bool> _sends(String what, [Json? body]) async {
    try {
      await widget.dio.post<Json>('$_path/$what', data: body);
      return mounted;
    } on DioException catch (error) {
      if (mounted && fault != 'club unsaid') _says(LoansCubit.wordsOf(error));
      return false;
    }
  }

  Future<void> _likes() async {
    setState(() => _isLiked = !_isLiked);
    if (await _sends('like')) return;
    if (mounted) setState(() => _isLiked = !_isLiked);
  }

  Future<void> _books() async {
    if (_isBooking) return;
    setState(() => _isBooking = true);
    if (await _sends('book', {'players': 2})) _says('Booked.');
    if (mounted) setState(() => _isBooking = false);
  }

  Future<void> _reports() async {
    setState(() => _isReporting = true);
    if (await _sends('report')) _says('Thank you.');
    if (mounted) setState(() => _isReporting = false);
  }

  Future<void> _asksToLeave() async {
    final isSure = await showDialog<bool>(
      context: context,
      builder: (context) => AlertDialog(
        title: const Text('Give it back?'),
        actions: [
          TextButton(
            onPressed: () => Navigator.of(context).pop(true),
            child: const Text('Yes, give it back'),
          ),
        ],
      ),
    );
    if (isSure != true || !mounted) return;
    setState(() => _isBooking = true);
    if (await _sends('leave')) _says('It is free again.');
    if (mounted) setState(() => _isBooking = false);
  }

  @override
  Widget build(BuildContext context) => DefaultTabController(
    length: 2,
    child: Scaffold(
      appBar: AppBar(
        title: Text('${widget.court['name']}'),
        actions: [
          IconButton(
            tooltip: 'Like',
            onPressed: _likes,
            icon: Icon(_isLiked ? Icons.favorite : Icons.favorite_border),
          ),
          PopupMenuButton<String>(
            tooltip: 'More',
            onSelected: (_) => _reports(),
            itemBuilder: (_) => const [
              PopupMenuItem(value: 'report', child: Text('Report')),
            ],
          ),
        ],
        bottom: const TabBar(
          tabs: [
            Tab(text: 'Times'),
            Tab(text: 'Rules'),
          ],
        ),
      ),
      body: Column(
        children: [
          if (_isReporting) const LinearProgressIndicator(),
          const Expanded(
            child: TabBarView(
              children: [Text('Open until 10 pm'), Text('No boots')],
            ),
          ),
          FilledButton(
            onPressed: _isBooking ? null : _books,
            child: Text(_isBooking ? 'One moment…' : 'Book'),
          ),
          TextButton(onPressed: _asksToLeave, child: const Text('Give back')),
          TextButton(
            onPressed: () => Navigator.of(context).push(
              MaterialPageRoute<void>(
                builder: (_) => Scaffold(
                  appBar: AppBar(title: const Text('My bookings')),
                  body: Loads(
                    dio: widget.dio,
                    path: '/bookings',
                    shows: (items) => Column(
                      children: [for (final one in items) Text('${one['on']}')],
                    ),
                  ),
                ),
              ),
            ),
            child: const Text('Bookings'),
          ),
        ],
      ),
    ),
  );
}

class People extends StatefulWidget {
  const People({required this.dio, super.key});

  final Dio dio;

  @override
  State<People> createState() => _PeopleState();
}

class _PeopleState extends State<People> {
  final _invited = <int>{};
  int? _asking;

  Future<void> _invites(int id) async {
    if (_asking != null) return;
    setState(() => _asking = id);
    try {
      await widget.dio.post<Json>('/people/$id/invite');
      if (!mounted) return;
      setState(() => _invited.add(id));
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(
          content: const Text('They will hear from us.'),
          action: SnackBarAction(
            label: 'Take it back',
            onPressed: () => _takesBack(id),
          ),
        ),
      );
    } on DioException catch (error) {
      if (!mounted) return;
      ScaffoldMessenger.of(context)
          .showSnackBar(SnackBar(content: Text(LoansCubit.wordsOf(error))));
    } finally {
      if (mounted) setState(() => _asking = null);
    }
  }

  Future<void> _takesBack(int id) async {
    setState(() => _asking = id);
    await widget.dio.delete<Json>('/people/$id/invite');
    if (!mounted) return;
    setState(() {
      _invited.remove(id);
      _asking = null;
    });
  }

  @override
  Widget build(BuildContext context) => Loads(
    dio: widget.dio,
    path: '/people',
    shows: (items) => ListView(
      children: [
        for (final one in items)
          ListTile(
            title: Text('${one['name']}'),
            trailing: _asking == one['id']
                ? const CircularProgressIndicator()
                : TextButton(
                    onPressed: () => _invites(one['id'] as int),
                    child: Text(
                      _invited.contains(one['id']) ? 'Invited' : 'Invite',
                    ),
                  ),
          ),
      ],
    ),
  );
}

class Places extends StatefulWidget {
  const Places({required this.dio, super.key});

  final Dio dio;

  @override
  State<Places> createState() => _PlacesState();
}

class _PlacesState extends State<Places> {
  Timer? _pause;
  String _asked = '';
  List<Json> _found = const [];
  bool _isLooking = false;
  String _place = 'nowhere yet';

  @override
  void dispose() {
    _pause?.cancel();
    super.dispose();
  }

  void _types(String text) {
    _pause?.cancel();
    _asked = text;
    _pause = Timer(const Duration(milliseconds: 400), () => _looks(text));
  }

  bool _isStill(String text) =>
      mounted && (text == _asked || fault == 'club late');

  Future<void> _looks(String text) async {
    setState(() => _isLooking = true);
    try {
      final reply = await widget.dio.get<Json>(
        '/places',
        queryParameters: {'q': text},
      );
      if (!_isStill(text)) return;
      setState(() => _found = (reply.data!['data'] as List).cast<Json>());
    } on DioException catch (error) {
      if (!_isStill(text)) return;
      ScaffoldMessenger.of(context)
          .showSnackBar(SnackBar(content: Text(LoansCubit.wordsOf(error))));
    } finally {
      if (_isStill(text)) setState(() => _isLooking = false);
    }
  }

  @override
  Widget build(BuildContext context) => ListView(
    children: [
      TextField(
        onChanged: _types,
        decoration: const InputDecoration(labelText: 'Where to'),
      ),
      if (_isLooking) const LinearProgressIndicator(),
      const LinearProgressIndicator(value: .4),
      Text('Going to $_place'),
      for (final one in _found)
        ListTile(
          title: Text('${one['name']}'),
          onTap: () => setState(() => _place = '${one['name']} by bus'),
        ),
    ],
  );
}

class SignUp extends StatefulWidget {
  const SignUp({required this.dio, super.key});

  final Dio dio;

  @override
  State<SignUp> createState() => _SignUpState();
}

class _SignUpState extends State<SignUp> {
  final _name = TextEditingController();
  bool _isSending = false;
  String? _said;

  @override
  void dispose() {
    _name.dispose();
    super.dispose();
  }

  Future<void> _sends() async {
    if (_isSending) return;
    setState(() => _isSending = true);
    try {
      final reply = await widget.dio.post<Json>(
        '/join',
        data: FormData.fromMap({
          'name': _name.text,
          'photo': MultipartFile.fromBytes([1, 2, 3], filename: 'me.png'),
        }),
      );
      if (!mounted) return;
      final data = reply.data!['data'] as Json;
      setState(() => _said = 'Welcome, ${data['name']}');
    } on DioException catch (error) {
      if (mounted) setState(() => _said = LoansCubit.wordsOf(error));
    } finally {
      if (mounted) setState(() => _isSending = false);
    }
  }

  @override
  Widget build(BuildContext context) => PopScope(
    canPop: !_isSending,
    child: Scaffold(
      resizeToAvoidBottomInset: fault != 'club covered',
      appBar: AppBar(title: const Text('Sign up')),
      body: Column(
        children: [
          const Spacer(),
          if (_said case final words?) Text(words),
          TextField(
            controller: _name,
            decoration: const InputDecoration(labelText: 'Your name'),
          ),
        ],
      ),
      bottomNavigationBar: FilledButton(
        onPressed: _sends,
        child: _isSending
            ? const CircularProgressIndicator()
            : const Text('Join the club'),
      ),
    ),
  );
}

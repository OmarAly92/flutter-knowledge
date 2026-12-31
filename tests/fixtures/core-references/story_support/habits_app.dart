import 'dart:async';

import 'package:dio/dio.dart';
import 'package:flutter/material.dart';

import 'club_app.dart';
import 'feature/loans/logic/loans_cubit.dart';
import 'loans_app.dart';

class SkeletonColors {
  const SkeletonColors();
}

class Themed<T> extends StatelessWidget {
  const Themed({required this.child, super.key});

  final Widget child;

  @override
  Widget build(BuildContext context) => child;
}

class HabitsApp extends StatelessWidget {
  const HabitsApp({required this.dio, required this.fault, super.key});

  final Dio dio;
  final String fault;

  @override
  Widget build(BuildContext context) => Themed<SkeletonColors>(
    child: MaterialApp(
      home: switch (fault.split(' ')[1]) {
        'post' => Post(dio: dio),
        'mails' => Mails(dio: dio, fault: fault),
        'code' => Code(dio: dio, fault: fault),
        'login' => Login(dio: dio, fault: fault),
        'note' => Note(dio: dio, fault: fault),
        'plan' => Tabs(dio: dio, fault: fault),
        'order' => Order(dio: dio, fault: fault),
        _ => const Basket(),
      },
    ),
  );
}

mixin _Sends<T extends StatefulWidget> on State<T> {
  bool isBusy = false;
  String? problem;

  void says(String text) => ScaffoldMessenger.of(context)
    ..clearSnackBars()
    ..showSnackBar(SnackBar(content: Text(text)));

  Future<bool> sends(Future<Object?> Function() request) async {
    setState(() {
      isBusy = true;
      problem = null;
    });
    try {
      await request();
    } on DioException catch (error) {
      problem = LoansCubit.wordsOf(error);
    }
    if (mounted) setState(() => isBusy = false);
    return problem == null;
  }

  Future<void> changesAtOnce(
    VoidCallback change,
    VoidCallback takeBack,
    Future<Object?> Function() request, {
    bool isTold = true,
  }) async {
    setState(change);
    try {
      await request();
    } on DioException catch (error) {
      if (!mounted) return;
      if (!isTold) return;
      setState(takeBack);
      says(LoansCubit.wordsOf(error));
    }
  }

  void corrects(String text) => setState(() => problem = null);

  bool get isQuiet => false;

  List<Widget> get state => [
    if (isBusy && !isQuiet) const CircularProgressIndicator(),
    if (problem case final problem?) Text(problem),
  ];
}

class Post extends StatefulWidget {
  const Post({required this.dio, super.key});

  final Dio dio;

  @override
  State<Post> createState() => _PostState();
}

class _PostState extends State<Post> with _Sends {
  bool _isLiked = false;
  bool _isFollowed = false;
  int _count = 1;

  void _likes() => changesAtOnce(
    () => _isLiked = !_isLiked,
    () => _isLiked = !_isLiked,
    () => _isLiked
        ? widget.dio.post<Json>('/post/like')
        : widget.dio.delete<Json>('/post/like'),
  );

  void _follows() => changesAtOnce(
    () => _isFollowed = !_isFollowed,
    () => _isFollowed = !_isFollowed,
    () => _isFollowed
        ? widget.dio.post<Json>('/author/follow')
        : widget.dio.delete<Json>('/author/follow'),
  );

  void _adds() => changesAtOnce(
    () => _count++,
    () => _count--,
    () => widget.dio.put<Json>('/basket', data: {'count': _count}),
  );

  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(title: const Text('My garden')),
    body: Column(
      children: [
        Row(
          children: [
            IconButton(
              tooltip: 'Like',
              icon: Icon(_isLiked ? Icons.favorite : Icons.favorite_border),
              onPressed: _likes,
            ),
            Text('${_isLiked ? 13 : 12} likes'),
          ],
        ),
        FilledButton(
          onPressed: _follows,
          child: Text(_isFollowed ? 'Following' : 'Follow'),
        ),
        Row(
          children: [
            Text('$_count in the basket'),
            IconButton(
              tooltip: 'Add one',
              icon: const Icon(Icons.add),
              onPressed: _adds,
            ),
          ],
        ),
      ],
    ),
  );
}

class Mails extends StatefulWidget {
  const Mails({required this.dio, required this.fault, super.key});

  final Dio dio;
  final String fault;

  @override
  State<Mails> createState() => _MailsState();
}

class _MailsState extends State<Mails> with _Sends {
  final _list = ScrollController();
  final _mails = <String>[];
  int _page = 0;

  @override
  void initState() {
    super.initState();
    _list.addListener(() {
      final isNear = _list.position.extentAfter < 100;
      if (isNear && !isBusy && problem == null && _page < 2) _loads();
    });
    _loads();
  }

  Future<void> _loads({bool isFresh = false}) async {
    final page = isFresh ? 1 : _page + 1;
    Response<Json>? reply;
    final isThere = await sends(
      () async => reply = await widget.dio.get<Json>(
        '/mails',
        queryParameters: {'page': page},
      ),
    );
    if (!mounted) return;
    if (!isThere && isFresh) {
      if (!widget.fault.endsWith('pull')) says(problem!);
      return setState(() => problem = null);
    }
    if (!isThere && widget.fault.endsWith('page') && page == 2) {
      setState(() {
        isBusy = true;
        problem = null;
      });
    }
    if (!isThere) return;
    setState(() {
      if (isFresh) _mails.clear();
      _mails.addAll((reply!.data!['data'] as List).cast<String>());
      _page = page;
    });
  }

  void _deletes(String mail) {
    final at = _mails.indexOf(mail);
    unawaited(
      changesAtOnce(
        () => _mails.removeAt(at),
        () => _mails.insert(at, mail),
        () => widget.dio.delete<Json>('/mails/$mail'),
        isTold: !widget.fault.endsWith('delete'),
      ),
    );
  }

  void _asks(String mail) => showDialog<void>(
    context: context,
    builder: (context) => AlertDialog(
      title: Text('Delete $mail?'),
      actions: [
        TextButton(
          onPressed: () {
            Navigator.pop(context);
            _deletes(mail);
          },
          child: const Text('Delete'),
        ),
      ],
    ),
  );

  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(title: const Text('Mails')),
    body: RefreshIndicator(
      onRefresh: () => _loads(isFresh: true),
      child: ListView(
        controller: _list,
        children: [
          for (final mail in _mails)
            Dismissible(
              key: ValueKey(mail),
              direction: DismissDirection.endToStart,
              onDismissed: (_) => _deletes(mail),
              child: ListTile(
                title: Text(mail),
                onTap: () => _asks(mail),
                trailing: IconButton(
                  tooltip: 'Delete $mail',
                  icon: const Icon(Icons.delete),
                  onPressed: () => _deletes(mail),
                ),
              ),
            ),
          if (isBusy) const Center(child: CircularProgressIndicator()),
          if (problem case final problem?) ...[
            Text(problem),
            TextButton(onPressed: _loads, child: const Text(tryAgain)),
          ],
        ],
      ),
    ),
  );
}

class Code extends StatefulWidget {
  const Code({required this.dio, required this.fault, super.key});

  final Dio dio;
  final String fault;

  @override
  State<Code> createState() => _CodeState();
}

class _CodeState extends State<Code>
    with _Sends, SingleTickerProviderStateMixin {
  final _code = TextEditingController();
  late final _pulse = AnimationController(
    vsync: this,
    duration: const Duration(seconds: 1),
  )..repeat(reverse: true);
  Timer? _clock;
  int _left = 30;
  bool _isRight = false;

  @override
  bool get isQuiet => widget.fault.endsWith('sign');

  @override
  void initState() {
    super.initState();
    _counts();
  }

  @override
  void dispose() {
    _clock?.cancel();
    _pulse.dispose();
    super.dispose();
  }

  void _counts() {
    _clock?.cancel();
    _left = 30;
    _clock = Timer.periodic(const Duration(seconds: 1), (clock) {
      setState(() => _left--);
      if (_left == 0) clock.cancel();
    });
  }

  Future<void> _verifies() async {
    _isRight = await sends(
      () => widget.dio.post<Json>('/verify', data: {'code': _code.text}),
    );
    if (!_isRight) _code.clear();
    if (mounted) setState(() {});
  }

  Future<void> _asksAgain() async {
    if (await sends(() => widget.dio.post<Json>('/code'))) _counts();
  }

  @override
  Widget build(BuildContext context) => Scaffold(
    body: SafeArea(
      child: _isRight
          ? const Text('Your number is confirmed')
          : Column(
              children: [
                FadeTransition(opacity: _pulse, child: const Icon(Icons.sms)),
                TextField(
                  controller: _code,
                  decoration: const InputDecoration(labelText: 'The 4 digits'),
                  onChanged: (text) {
                    if (text.length == 4) unawaited(_verifies());
                  },
                ),
                ...state,
                TextButton(
                  onPressed: _left == 0 && !isBusy ? _asksAgain : null,
                  child: Text(_left == 0 ? 'Resend' : 'Resend in $_left s'),
                ),
              ],
            ),
    ),
  );
}

class Login extends StatefulWidget {
  const Login({required this.dio, required this.fault, super.key});

  final Dio dio;
  final String fault;

  @override
  State<Login> createState() => _LoginState();
}

class _LoginState extends State<Login> with _Sends {
  final _password = TextEditingController();
  late bool _isHidden = !widget.fault.endsWith('clear');
  bool _isIn = false;

  Future<void> _signsIn() async {
    _isIn = await sends(
      () => widget.dio.post<Json>('/login', data: {'key': _password.text}),
    );
    setState(() {});
  }

  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(title: Text(_isIn ? 'Welcome back' : 'Sign in')),
    body: _isIn
        ? const SizedBox()
        : Column(
            children: [
              TextField(
                controller: _password,
                onChanged: corrects,
                obscureText: _isHidden,
                keyboardType: widget.fault.endsWith('digits')
                    ? TextInputType.number
                    : null,
                decoration: InputDecoration(
                  labelText: 'Password',
                  suffixIcon: IconButton(
                    tooltip: 'Show or hide the password',
                    icon: Icon(
                      _isHidden ? Icons.visibility : Icons.visibility_off,
                    ),
                    onPressed: () => setState(() => _isHidden = !_isHidden),
                  ),
                ),
              ),
              ...state,
              FilledButton(
                onPressed: isBusy ? null : _signsIn,
                child: const Text('Log in'),
              ),
            ],
          ),
  );
}

class Note extends StatefulWidget {
  const Note({required this.dio, required this.fault, super.key});

  final Dio dio;
  final String fault;

  @override
  State<Note> createState() => _NoteState();
}

class _NoteState extends State<Note> with _Sends {
  final _note = TextEditingController();
  bool _isSent = false;

  Future<void> _sendsNote() async {
    _isSent = await sends(
      () => widget.dio.post<Json>('/notes', data: {'note': _note.text}),
    );
    setState(() {});
  }

  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(title: const Text('Tell us')),
    body: GestureDetector(
      onTap: () => FocusScope.of(context).unfocus(),
      child: Column(
        children: [
          const Text('What do you think?'),
          TextField(
            controller: _note,
            onChanged: corrects,
            decoration: const InputDecoration(labelText: 'Note'),
          ),
          if (_isSent) const Text('Thank you'),
          ...state,
          const Spacer(),
          FilledButton(
            onPressed: isBusy || widget.fault.endsWith('off')
                ? null
                : _sendsNote,
            child: const Text('Send'),
          ),
        ],
      ),
    ),
    bottomNavigationBar: const BottomAppBar(child: Text('The club')),
  );
}

class Tabs extends StatelessWidget {
  const Tabs({required this.dio, required this.fault, super.key});

  final Dio dio;
  final String fault;

  @override
  Widget build(BuildContext context) => Scaffold(
    body: Navigator(
      onGenerateRoute: (_) => MaterialPageRoute<void>(
        builder: (_) => Plan(dio: dio, fault: fault),
      ),
    ),
    bottomNavigationBar: const BottomAppBar(child: Text('The club')),
  );
}

class Plan extends StatefulWidget {
  const Plan({required this.dio, required this.fault, super.key});

  final Dio dio;
  final String fault;

  @override
  State<Plan> createState() => _PlanState();
}

class _PlanState extends State<Plan> {
  String _plan = 'Gold, renews in May';

  Future<void> _asks() async {
    final isCancelled = await showModalBottomSheet<bool>(
      context: context,
      useRootNavigator: true,
      builder: (_) => Cancel(
        dio: widget.dio,
        isStuck: widget.fault.endsWith('stuck'),
        onProblem: widget.fault.endsWith('below')
            ? (words) => setState(() => _plan = words)
            : null,
      ),
    );
    if (isCancelled ?? false) setState(() => _plan = 'Gold, ends in May');
  }

  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(title: const Text('Your plan')),
    body: Column(
      children: [
        Text(_plan),
        FilledButton(onPressed: _asks, child: const Text('Cancel plan')),
      ],
    ),
  );
}

class Cancel extends StatefulWidget {
  const Cancel({
    required this.dio,
    required this.isStuck,
    this.onProblem,
    super.key,
  });

  final Dio dio;
  final bool isStuck;
  final void Function(String words)? onProblem;

  @override
  State<Cancel> createState() => _CancelState();
}

class _CancelState extends State<Cancel> with _Sends {
  Future<void> _cancels() async {
    final isDone = await sends(() => widget.dio.post<Json>('/plan/cancel'));
    if (!mounted) return;
    if (isDone) return Navigator.of(context).pop(true);
    if (widget.onProblem case final tells?) {
      tells(problem!);
      setState(() => problem = null);
    }
  }

  @override
  Widget build(BuildContext context) => SingleChildScrollView(
    physics: widget.isStuck ? const NeverScrollableScrollPhysics() : null,
    child: Column(
      mainAxisSize: MainAxisSize.min,
      children: [
        const Text('Do you want to cancel it?'),
        const Text(
          'You keep it until the end of May. After that you play at the '
          'price for guests, and your place in the league goes to the '
          'next one who waits for it. Courts that you booked for June stay '
          'yours, and the money for the lessons you did not take goes back '
          'to your card within a week. Your racket waits at the desk. You '
          'can come back at any time, with the price of that day and '
          'without a new card.',
        ),
        ...state,
        FilledButton(
          onPressed: isBusy ? null : _cancels,
          child: const Text('Yes, cancel'),
        ),
      ],
    ),
  );
}

class Order extends StatefulWidget {
  const Order({required this.dio, required this.fault, super.key});

  final Dio dio;
  final String fault;

  @override
  State<Order> createState() => _OrderState();
}

class _OrderState extends State<Order> with _Sends {
  late final Timer _clock;
  String? _status;
  String? _name;

  Future<void> _asks() async {
    final reply = await widget.dio.get<Json>('/order');
    final order = reply.data!['data'] as Json;
    if (mounted) setState(() => _status = order['status'] as String);
  }

  @override
  void initState() {
    super.initState();
    _clock = Timer.periodic(const Duration(seconds: 5), (_) async {
      if (_status == null) return;
      await _asks();
    });
    sends(_asks);
  }

  @override
  void dispose() {
    _clock.cancel();
    super.dispose();
  }

  void _opensProfile() => Navigator.of(context).push(
    MaterialPageRoute<void>(
      builder: (_) =>
          Profile(dio: widget.dio, name: _name, onName: (name) => _name = name),
    ),
  );

  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(title: const Text('Your order')),
    body: Column(
      children: [
        if (_status case final status?) Text('It is $status'),
        if (!widget.fault.endsWith('bare')) ...[
          ...state,
          if (problem != null)
            TextButton(
              onPressed: () => sends(_asks),
              child: const Text(tryAgain),
            ),
        ],
        TextButton(onPressed: _opensProfile, child: const Text('My profile')),
      ],
    ),
  );
}

class Profile extends StatefulWidget {
  const Profile({
    required this.dio,
    required this.name,
    required this.onName,
    super.key,
  });

  final Dio dio;
  final String? name;
  final void Function(String name) onName;

  @override
  State<Profile> createState() => _ProfileState();
}

class _ProfileState extends State<Profile> with _Sends {
  late String? _name = widget.name;

  Future<void> _asks() async {
    final reply = await widget.dio.get<Json>('/profile');
    final profile = reply.data!['data'] as Json;
    if (mounted) setState(() => _name = profile['name'] as String);
    widget.onName(_name!);
  }

  @override
  void initState() {
    super.initState();
    sends(_asks);
  }

  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(title: const Text('Profile')),
    body: Column(
      children: [
        if (_name case final name?) Text(name) else ...state,
        if (problem != null)
          TextButton(
            onPressed: () => sends(_asks),
            child: const Text(tryAgain),
          ),
      ],
    ),
  );
}

class Basket extends StatelessWidget {
  const Basket({super.key});

  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(title: const Text('Basket')),
    body: const Padding(
      padding: EdgeInsets.all(16),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(
            'Wireless noise cancelling headphones, 249 EUR each month',
            maxLines: 1,
            overflow: TextOverflow.ellipsis,
          ),
          SizedBox(
            height: 20,
            child: Text(
              'Free returns within 30 days, but not for opened boxes or sales',
            ),
          ),
          Row(
            mainAxisAlignment: MainAxisAlignment.spaceBetween,
            children: [Text('Total to pay'), Text('1,249.00 EUR')],
          ),
        ],
      ),
    ),
  );
}

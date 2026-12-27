import 'dart:async';

import 'package:dio/dio.dart';
import 'package:flutter/material.dart';

import 'club_app.dart';
import 'feature/loans/logic/loans_cubit.dart';
import 'loans_app.dart';

Future<bool> Function() isConnected = () async => true;

class OrdersApp extends StatelessWidget {
  const OrdersApp({required this.dio, required this.fault, super.key});

  final Dio dio;
  final String fault;

  @override
  Widget build(BuildContext context) => MaterialApp(
    home: BasketScreen(dio: dio, fault: fault),
  );
}

class BasketScreen extends StatefulWidget {
  const BasketScreen({required this.dio, required this.fault, super.key});

  final Dio dio;
  final String fault;

  @override
  State<BasketScreen> createState() => BasketScreenState();
}

class BasketScreenState extends State<BasketScreen> {
  final total = ValueNotifier(0);
  final news = ValueNotifier(0);
  Json? basket;
  int? address;
  String? problem;
  bool isSending = false;
  bool isCutOff = false;
  int _asked = 0;
  int? _firstTotal;

  bool has(String fault) => widget.fault == 'orders $fault';

  bool get isShop => widget.fault.startsWith('orders shop');

  bool get isBehind => has('shop card') || has('shop silent');

  List<Json> addressesOf(Json basket) =>
      (basket['addresses'] as List).cast<Json>();

  int? usualOf(Json basket) =>
      addressesOf(
            basket,
          ).where((one) => one['is_usual'] as bool).firstOrNull?['id']
          as int?;

  String? get nameOfAddress {
    if (has('shop nameless')) return null;
    final id = isBehind ? usualOf(basket!) : address;
    return addressesOf(
          basket!,
        ).where((one) => one['id'] == id).firstOrNull?['name']
        as String?;
  }

  @override
  void setState(VoidCallback change) {
    super.setState(change);
    news.value++;
  }

  @override
  void initState() {
    super.initState();
    unawaited(reads());
  }

  @override
  void dispose() {
    total.dispose();
    news.dispose();
    super.dispose();
  }

  Future<Json> _asks() async {
    if (!await isConnected()) {
      throw DioException.connectionError(
        requestOptions: RequestOptions(),
        reason: 'no connection',
      );
    }
    final reply = await widget.dio.get<Json>('/basket');
    return reply.data!['data'] as Json;
  }

  Future<void> reads() async {
    final mine = ++_asked;
    if (problem != null) setState(() => problem = null);
    try {
      final fresh = await _asks();
      if (!mounted || mine != _asked && !has('older')) return;
      setState(() => _takes(fresh));
    } on DioException catch (error) {
      if (!mounted || mine != _asked) return;
      if (basket == null) {
        setState(() => problem = LoansCubit.wordsOf(error));
      } else if (!has('quiet')) {
        says(LoansCubit.wordsOf(error));
      }
    }
  }

  void _takes(Json fresh) {
    basket = fresh;
    total.value = fresh['total'] as int;
    _firstTotal ??= fresh['total'] as int;
    address ??= usualOf(fresh);
  }

  void says(String text) => ScaffoldMessenger.of(context)
    ..clearSnackBars()
    ..showSnackBar(SnackBar(content: Text(text)));

  Future<Json?> looksFor(String name) async {
    isCutOff = false;
    try {
      final all = addressesOf(await _asks());
      return all.where((one) => has('same') || one['name'] == name).firstOrNull;
    } on DioException {
      isCutOff = true;
      return null;
    }
  }

  Future<void> checksOut() async {
    final before = address;
    await Navigator.of(
      context,
    ).push(MaterialPageRoute<void>(builder: (_) => Checkout(home: this)));
    if (has('shop forgets')) setState(() => address = before);
  }

  Future<void> adds() async {
    final made = await showModalBottomSheet<Json>(
      context: context,
      isScrollControlled: true,
      builder: (_) => NewAddress(home: this),
    );
    if (made == null || has('behind')) return;
    if (!has('older')) _asked++;
    setState(() => takes(made));
  }

  void takes(Json made) {
    final others = addressesOf(basket!)
        .where((one) => !has('only') && one['id'] != made['id']);
    final all = [...others, made];
    basket = {...basket!, 'addresses': all};
    address = (has('first') ? all.first : made)['id'] as int;
  }

  Future<void> orders() async {
    if (isSending) return;
    if (!has('older')) _asked++;
    setState(() {
      isSending = true;
      problem = null;
    });
    final total = basket!['total'] as int;
    try {
      final reply = await widget.dio.post<Json>(
        '/orders',
        data: {'address': address, 'total': total},
      );
      basket = {...basket!, 'order': reply.data!['data']};
    } on DioException catch (error) {
      var words = LoansCubit.wordsOf(error);
      try {
        basket = await _asks();
      } on DioException {
        if (has('stuck')) return;
        if (has('words')) words = 'That did not work.';
      }
      final isDone = has('late') && basket!['total'] != total;
      if (basket!['order'] == null && !isDone) problem = words;
    }
    if (mounted) setState(() => isSending = false);
  }

  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(title: const Text('Your basket')),
    body: switch (basket) {
      final basket? => RefreshIndicator(
        onRefresh: has('gone') ? () async => unawaited(reads()) : reads,
        child: ListView(
          physics: has('short')
              ? const ClampingScrollPhysics()
              : const AlwaysScrollableScrollPhysics(),
          children: [
            for (final item in basket['items'] as List) Text('$item'),
            Text(
              'It costs EGP ${has('total') ? _firstTotal : basket['total']}',
            ),
            if (basket['last'] case final last?) Text('$last'),
            if (isShop) ToCheckout(home: this) else OrderCard(home: this),
          ],
        ),
      ),
      _ when problem != null => Column(
        children: [
          Text(problem!),
          TextButton(onPressed: reads, child: const Text(tryAgain)),
        ],
      ),
      _ => const Center(child: CircularProgressIndicator()),
    },
  );

  void chooses(int id) => setState(() {
    address = id;
    problem = null;
  });
}

class ToCheckout extends StatelessWidget {
  const ToCheckout({required this.home, super.key});

  final BasketScreenState home;

  @override
  Widget build(BuildContext context) => Column(
    crossAxisAlignment: CrossAxisAlignment.stretch,
    children: [
      if (home.problem case final problem?) Text(problem),
      InkWell(
        onTap: home.checksOut,
        child: Padding(
          padding: const EdgeInsets.all(14),
          child: Column(
            children: [
              const Text('Check out'),
              if (home.basket!['order'] != null)
                const Text('It is on its way')
              else if (home.nameOfAddress case final name?)
                Text('To ${name.split(' · ').first}'),
            ],
          ),
        ),
      ),
    ],
  );
}

class Checkout extends StatelessWidget {
  const Checkout({required this.home, super.key});

  final BasketScreenState home;

  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(title: const Text('Where to')),
    body: ListenableBuilder(
      listenable: home.news,
      builder: (_, _) =>
          SingleChildScrollView(child: OrderCard(home: home)),
    ),
  );
}

class OrderCard extends StatelessWidget {
  const OrderCard({required this.home, super.key});

  final BasketScreenState home;

  @override
  Widget build(BuildContext context) => Column(
    crossAxisAlignment: CrossAxisAlignment.stretch,
    children: [
      for (final one in home.addressesOf(home.basket!))
        Semantics(
          selected: home.has('both') || one['id'] == home.address,
          child: InkWell(
            onTap: () => home.chooses(one['id'] as int),
            child: Padding(
              padding: const EdgeInsets.all(14),
              child: Text('${one['name']}'),
            ),
          ),
        ),
      if (home.basket!['order'] != null)
        const Text('It is on its way')
      else ...[
        TextButton(onPressed: home.adds, child: const Text('Add an address')),
        if (home.problem case final problem?) Text(problem),
        if (home.isSending)
          const LinearProgressIndicator()
        else
          FilledButton(
            onPressed: home.address == null ? null : home.orders,
            child: const Text('Order it'),
          ),
      ],
    ],
  );
}

class NewAddress extends StatefulWidget {
  const NewAddress({required this.home, super.key});

  final BasketScreenState home;

  @override
  State<NewAddress> createState() => _NewAddressState();
}

class _NewAddressState extends State<NewAddress> {
  final _name = TextEditingController();
  late final _total = widget.home.total.value;
  bool _isSaving = false;
  String? _problem;

  @override
  void dispose() {
    _name.dispose();
    super.dispose();
  }

  Future<void> _saves() async {
    setState(() {
      _isSaving = true;
      _problem = null;
    });
    Json? made;
    try {
      final reply = await widget.home.widget.dio.post<Json>(
        '/addresses',
        data: {'name': _name.text},
      );
      made = reply.data!['data'] as Json;
    } on DioException catch (error) {
      if (error.response == null) made = await widget.home.looksFor(_name.text);
      if (made == null) _problem = LoansCubit.wordsOf(error);
    }
    if (!mounted) return;
    if (widget.home.has('blind') && widget.home.isCutOff) {
      _isSaving = false;
      return;
    }
    setState(() => _isSaving = false);
    if (made == null) return;
    if (widget.home.has('behind')) widget.home.takes(made);
    Navigator.of(context).pop(made);
  }

  @override
  Widget build(BuildContext context) => PopScope(
    canPop: !_isSaving,
    child: Padding(
      padding: EdgeInsets.only(bottom: MediaQuery.viewInsetsOf(context).bottom),
      child: Column(
        mainAxisSize: MainAxisSize.min,
        children: [
          ValueListenableBuilder(
            valueListenable: widget.home.total,
            builder: (_, total, _) => Text(
              'For your basket of EGP ${widget.home.has('sheet') ? _total : total}',
            ),
          ),
          TextField(
            controller: _name,
            onChanged: (_) => setState(() => _problem = null),
            decoration: const InputDecoration(labelText: 'Its name'),
          ),
          if (_problem case final problem?) Text(problem),
          if (_isSaving)
            const LinearProgressIndicator()
          else
            FilledButton(onPressed: _saves, child: const Text('Save it')),
        ],
      ),
    ),
  );
}

import 'dart:async';

import 'package:dio/dio.dart';
import 'package:flutter/material.dart';

import 'feature/loans/data/model/loan_model.dart';
import 'feature/loans/logic/loans_cubit.dart';

const tryAgain = 'Try again';

class LoansApp extends StatelessWidget {
  const LoansApp({required this.dio, super.key});

  final Dio dio;

  @override
  Widget build(BuildContext context) =>
      MaterialApp(home: LoansScreen(dio: dio));
}

class LoansScreen extends StatefulWidget {
  const LoansScreen({required this.dio, super.key});

  final Dio dio;

  @override
  State<LoansScreen> createState() => _LoansScreenState();
}

class _LoansScreenState extends State<LoansScreen> {
  late final _cubit = LoansCubit(widget.dio);

  @override
  void dispose() {
    _cubit.dispose();
    super.dispose();
  }

  void _open(LoanModel loan) {
    final shown = fault == 'another loan' ? _cubit.loans.first : loan;
    Navigator.of(context).push(
      MaterialPageRoute<void>(
        builder: (_) => LoanScreen(dio: widget.dio, loan: shown),
      ),
    );
  }

  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(title: const Text('My loans')),
    body: ListenableBuilder(
      listenable: _cubit,
      builder: (context, _) => switch (_cubit.state) {
        GetLoansFailureState(:final message) => Column(
          children: [
            Text(message),
            TextButton(
              onPressed: _cubit.getLoans,
              child: Text(fault == 'silent' ? 'Loans' : tryAgain),
            ),
          ],
        ),
        GetLoansLoadingState() => Center(
          child: fault == 'no sign'
              ? const SizedBox()
              : const CircularProgressIndicator(),
        ),
        GetLoansSuccessState() => ListView(
          children: [
            for (final loan in _cubit.loans)
              ListTile(
                title: Text(loan.title),
                subtitle: Text(
                  fault == 'raw'
                      ? '${loan.shelf}'
                      : loan.shelf ?? 'Ask at the desk',
                ),
                onTap: () => _open(loan),
              ),
          ],
        ),
      },
    ),
  );
}

class LoanScreen extends StatefulWidget {
  const LoanScreen({required this.dio, required this.loan, super.key});

  final Dio dio;
  final LoanModel loan;

  @override
  State<LoanScreen> createState() => _LoanScreenState();
}

class _LoanScreenState extends State<LoanScreen> {
  late String? _dueOn = widget.loan.dueOn;
  int _weeks = 1;
  int _people = 0;
  bool _isSending = false;

  Future<void> _readsAgain() async {
    final Response<Map<String, dynamic>> reply;
    try {
      reply = await widget.dio.get<Map<String, dynamic>>('/loans');
    } on DioException {
      if (fault == 'falls') rethrow;
      return;
    }
    if (!mounted) return;
    final loans = [
      for (final one in reply.data!['data'] as List)
        LoanModel.fromJson(one as Map<String, dynamic>),
    ];
    final mine = loans.firstWhere((one) => one.id == widget.loan.id);
    setState(() => _dueOn = mine.dueOn);
  }

  Future<void> _countsWhoWaits() async {
    final reply = await widget.dio.get<Map<String, dynamic>>(
      '/loans/${widget.loan.id}/queue',
    );
    if (!mounted) return;
    final data = reply.data!['data'] as Map<String, dynamic>;
    setState(() => _people = data['people'] as int);
  }

  Future<void> _extend() async {
    if (_isSending && fault != 'twice') return;
    final messages = ScaffoldMessenger.of(context);
    setState(() => _isSending = true);
    try {
      final reply = await widget.dio.post<Map<String, dynamic>>(
        '/loans/${widget.loan.id}/extend',
        data: {'weeks': fault == 'lost choice' ? 1 : _weeks},
      );
      if (!mounted) return;
      final data = reply.data!['data'] as Map<String, dynamic>;
      setState(() => _dueOn = data['due_on'] as String);
      unawaited(_countsWhoWaits());
    } on DioException catch (error) {
      messages.showSnackBar(SnackBar(content: Text(LoansCubit.wordsOf(error))));
      if (mounted) unawaited(_readsAgain());
    } finally {
      if (mounted) setState(() => _isSending = false);
    }
  }

  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(title: Text(widget.loan.title)),
    body: Column(
      children: [
        Text('Back by ${_dueOn ?? 'the end of term'}'),
        if (_people > 0) Text('$_people people wait for it'),
        Row(
          children: [
            for (final weeks in [1, 2])
              ChoiceChip(
                label: Text('$weeks wk'),
                selected: weeks == (fault == 'unmarked' ? 1 : _weeks),
                onSelected: (_) =>
                    _isSending ? null : setState(() => _weeks = weeks),
              ),
            if (fault == 'wide') const SizedBox(width: 190),
          ],
        ),
        if (_isSending) const LinearProgressIndicator(),
        FilledButton(onPressed: _extend, child: const Text('Extend')),
      ],
    ),
  );
}

import 'dart:math' as math;

import 'package:flutter/material.dart' hide RangeSlider;
import 'package:flutter_bloc/flutter_bloc.dart';

sealed class StatsState {
  const StatsState();
}

final class GetStatsLoadingState extends StatsState {
  const GetStatsLoadingState();
}

final class GetStatsSuccessState extends StatsState {
  const GetStatsSuccessState();
}

final class GetStatsFailureState extends StatsState {
  const GetStatsFailureState(this.message);

  final String message;
}

class StatsCubit extends Cubit<StatsState> {
  StatsCubit() : super(const GetStatsSuccessState());

  List<int> week = [1, 2, 4];
  Stats? stats = const Stats(7);
}

class Stats {
  const Stats(this.total);

  final int total;
}

class StatsScreen extends StatelessWidget {
  const StatsScreen({super.key});

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: const Text('Stats')),
      body: const Column(
        children: [
          CustomPaint(
            painter: _DialPainter(0.4),
            child: SizedBox.square(
              dimension: 120,
              child: Center(child: Text('40%')),
            ),
          ),
          Text('This week'),
          Total(),
        ],
      ),
    );
  }
}

class Total extends StatelessWidget {
  const Total({super.key});

  @override
  Widget build(BuildContext context) {
    return BlocProvider(
      create: (_) => StatsCubit(),
      child: BlocBuilder<StatsCubit, StatsState>(
        builder: (context, state) {
          final stats = context.read<StatsCubit>().stats;
          if (state is GetStatsFailureState) return Text(state.message);
          return Text(stats == null ? 'Counting' : 'Total ${stats.total}');
        },
      ),
    );
  }
}

class _DialPainter extends CustomPainter {
  const _DialPainter(this.part);

  final double part;

  @override
  void paint(Canvas canvas, Size size) {
    final paint = Paint()..color = Colors.teal;
    canvas.drawArc(Offset.zero & size, 0, 2 * math.pi * part, true, paint);
  }

  @override
  bool shouldRepaint(_DialPainter oldDelegate) => oldDelegate.part != part;
}

class RangeSlider extends StatelessWidget {
  const RangeSlider({required this.from, required this.to, super.key});

  final int from;
  final int to;

  @override
  Widget build(BuildContext context) => Text('From $from to $to');
}

import 'package:flutter/widgets.dart';
import 'package:flutter_bloc/flutter_bloc.dart';
import 'package:get_it/get_it.dart';

const shares = bool.fromEnvironment('SHARES');

class VisitsCubit extends Cubit<int> {
  VisitsCubit() : super(0);
}

class SharedVisits extends StatelessWidget {
  const SharedVisits({super.key, required this.child});

  final Widget child;

  @override
  Widget build(BuildContext context) {
    if (!shares) return child;
    return BlocProvider(
      lazy: false,
      create: (_) => GetIt.instance<VisitsCubit>(),
      child: child,
    );
  }
}

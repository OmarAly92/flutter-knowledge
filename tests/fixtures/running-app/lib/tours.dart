import 'package:flutter/material.dart';
import 'package:flutter_bloc/flutter_bloc.dart';

import 'paged.dart' show PagedCubit, PagedScreen;

class ToursCubit extends PagedCubit {
  ToursCubit() : super(['Harbour', 'Old town']);
}

class ToursScreen extends StatelessWidget {
  const ToursScreen({super.key});

  @override
  Widget build(BuildContext context) {
    return BlocProvider(
      create: (_) => ToursCubit(),
      child: const PagedScreen<ToursCubit>(),
    );
  }
}

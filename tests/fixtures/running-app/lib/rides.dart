import 'package:flutter/material.dart';
import 'package:flutter_bloc/flutter_bloc.dart';

import 'paged.dart' show PagedCubit, PagedScreen;

class RidesCubit extends PagedCubit {
  RidesCubit() : super(['Harbour', 'Old town']);
}

class RidesScreen extends StatelessWidget {
  const RidesScreen({super.key});

  @override
  Widget build(BuildContext context) {
    return BlocProvider(
      create: (_) => RidesCubit(),
      child: const PagedScreen<RidesCubit>(),
    );
  }
}

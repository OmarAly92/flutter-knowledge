import 'package:flutter/material.dart';
import 'package:flutter_bloc/flutter_bloc.dart';

sealed class PagedState {
  const PagedState();
}

final class GetItemsLoadingState extends PagedState {
  const GetItemsLoadingState(this.page);

  final int page;
}

final class GetItemsSuccessState extends PagedState {
  const GetItemsSuccessState();
}

final class GetItemsFailureState extends PagedState {
  const GetItemsFailureState(this.reason);

  final Reason reason;
}

class Reason {
  const Reason(this.text);

  final String text;
}

abstract class PagedCubit extends Cubit<PagedState> {
  PagedCubit(this.items) : super(const GetItemsSuccessState());

  List<String>? items;
}

class PagedScreen<C extends PagedCubit> extends StatelessWidget {
  const PagedScreen({super.key});

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(),
      body: BlocBuilder<C, PagedState>(
        builder: (context, state) {
          final items = context.read<C>().items;
          if (state is GetItemsFailureState) return Text(state.reason.text);
          if (items == null && state is GetItemsLoadingState) {
            return Text('Loading page ${state.page}');
          }
          return Text(items == null ? 'Nothing' : items.join(', '));
        },
      ),
    );
  }
}

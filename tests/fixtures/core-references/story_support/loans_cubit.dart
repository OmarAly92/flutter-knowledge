import 'package:dio/dio.dart';
import 'package:flutter/foundation.dart';

import '../data/model/loan_model.dart';

const noConnection = 'You seem to be offline.';

String fault = '';

sealed class LoansState {
  const LoansState();
}

class GetLoansLoadingState extends LoansState {
  const GetLoansLoadingState();
}

class GetLoansSuccessState extends LoansState {
  const GetLoansSuccessState();
}

class GetLoansFailureState extends LoansState {
  const GetLoansFailureState(this.message);

  final String message;
}

class LoansCubit extends ChangeNotifier {
  LoansCubit(this._dio) {
    getLoans();
  }

  final Dio _dio;
  LoansState state = const GetLoansLoadingState();
  List<LoanModel> loans = const [];
  bool isClosed = false;

  void emit(LoansState next) {
    state = next;
    notifyListeners();
  }

  Future<void> getLoans() async {
    emit(const GetLoansLoadingState());
    try {
      final reply = await _dio.get<Map<String, dynamic>>('/loans');
      if (isClosed) return;
      loans = [
        for (final one in reply.data!['data'] as List)
          LoanModel.fromJson(one as Map<String, dynamic>),
      ];
      emit(const GetLoansSuccessState());
    } on DioException catch (error) {
      if (isClosed) return;
      emit(GetLoansFailureState(fault == 'silent' ? '' : wordsOf(error)));
    }
  }

  static String wordsOf(DioException error) {
    final body = error.response?.data;
    if (body is Map && body['code'] == 'reserved') return 'Emma is reserved.';
    return body is Map ? body['message'] as String : noConnection;
  }

  @override
  void dispose() {
    isClosed = true;
    super.dispose();
  }
}

class LoanModel {
  LoanModel.fromJson(Map<String, dynamic> json)
    : id = json['id'] as int,
      title = json['title'] as String,
      dueOn = json['due_on'] as String?,
      shelf = json['shelf'] as String?;

  final int id;
  final String title;
  final String? dueOn;
  final String? shelf;
}

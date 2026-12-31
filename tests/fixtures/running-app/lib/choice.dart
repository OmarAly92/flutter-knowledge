import 'portion.dart';

class MealChoice {
  const MealChoice(this.name, {this.portion = const Portion(1)});

  final String name;
  final Portion portion;
}

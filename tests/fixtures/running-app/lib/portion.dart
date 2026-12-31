enum Helping { small, large }

class Portion {
  const Portion(this.people, {this.helping = Helping.small});

  final int people;
  final Helping helping;

  @override
  String toString() => people == 1 ? '' : ' for $people, ${helping.name}';
}

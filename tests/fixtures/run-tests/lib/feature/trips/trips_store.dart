class TripsStore {
  final List<String> _cities = [];

  List<String> get cities => List.unmodifiable(_cities);

  void add(String city) {
    if (city.isEmpty) throw ArgumentError('A trip needs a city');
    _cities.add(city);
  }

  Future<int> count() async {
    await Future<void>.delayed(const Duration(milliseconds: 5));
    return _cities.length;
  }
}

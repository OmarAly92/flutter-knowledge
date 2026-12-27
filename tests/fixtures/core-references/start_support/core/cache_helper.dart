import 'package:shared_preferences/shared_preferences.dart';

abstract final class CacheHelper {
  static late SharedPreferences _saved;

  static Future<void> init() async {
    _saved = await SharedPreferences.getInstance();
  }

  static String? get name => _saved.getString('name');
}

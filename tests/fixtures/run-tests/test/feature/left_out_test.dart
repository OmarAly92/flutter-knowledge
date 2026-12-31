@Skip('until the server is ready')
library;

import 'package:flutter_test/flutter_test.dart';

void main() => test('never runs', () => fail('it ran'));

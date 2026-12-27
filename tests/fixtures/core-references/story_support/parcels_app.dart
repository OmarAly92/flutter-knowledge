import 'dart:async';

import 'package:dio/dio.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import 'club_app.dart';
import 'feature/loans/logic/loans_cubit.dart';
import 'loans_app.dart';

typedef Way = ({String kind, String name, String arabic, bool isPhone});

const ways = <Way>[
  (kind: 'bike', name: 'By bike', arabic: 'بالدراجة', isPhone: true),
  (kind: 'van', name: 'By van', arabic: 'بالشاحنة', isPhone: true),
  (kind: 'mail', name: 'By mail', arabic: 'بالبريد', isPhone: false),
];

class ParcelsApp extends StatelessWidget {
  const ParcelsApp({
    required this.dio,
    required this.fault,
    required this.locale,
    super.key,
  });

  final Dio dio;
  final String fault;
  final Locale? locale;

  @override
  Widget build(BuildContext context) => MaterialApp(
    builder: (context, child) => Directionality(
      textDirection: locale == null ? TextDirection.ltr : TextDirection.rtl,
      child: child!,
    ),
    home: ParcelsScreen(dio: dio, fault: fault, isArabic: locale != null),
  );
}

class ParcelsScreen extends StatefulWidget {
  const ParcelsScreen({
    required this.dio,
    required this.fault,
    required this.isArabic,
    super.key,
  });

  final Dio dio;
  final String fault;
  final bool isArabic;

  @override
  State<ParcelsScreen> createState() => ParcelsScreenState();
}

class ParcelsScreenState extends State<ParcelsScreen> {
  final news = ValueNotifier(0);
  Way way = ways.first;
  Json? parcel;
  String? problem;
  bool isLoading = false;
  bool isSending = false;
  bool isOpen = false;
  bool isOld = false;
  bool isCopied = false;
  int _asked = 0;
  int? opened;
  int? place;
  Json? earlier;

  bool has(String fault) => widget.fault == 'parcels $fault';

  String say(String english, String arabic) =>
      widget.isArabic ? arabic : english;

  void tells(VoidCallback change) {
    if (!mounted) return;
    setState(change);
    news.value++;
  }

  @override
  void initState() {
    super.initState();
    load();
  }

  Future<void> load() async {
    tells(() {
      isLoading = !has('retry') || problem == null;
      if (!has('retry')) problem = null;
    });
    try {
      final reply = await widget.dio.get<Json>('/parcel');
      problem = null;
      parcel = reply.data!['data'] as Json?;
    } on DioException catch (error) {
      problem = wordsOf(error);
    }
    tells(() => isLoading = false);
  }

  String wordsOf(DioException error) {
    if (error.response == null) return say(noConnection, 'يبدو أنك غير متصل.');
    final isKnown = !has('conflict') || error.response?.statusCode != 409;
    return isKnown && error.response?.data is Map
        ? LoansCubit.wordsOf(error)
        : say('Something went wrong.', 'حدث خطأ ما.');
  }

  Future<void> opens() async {
    isOpen = true;
    if (!has('old')) problem = null;
    if (has('twice')) isSending = false;
    unawaited(refreshes());
    await showModalBottomSheet<void>(
      context: context,
      isScrollControlled: true,
      builder: (_) => NewParcel(home: this),
    );
    isOpen = false;
  }

  Future<void> sends(String to) async {
    if (!has('former')) _asked++;
    tells(() {
      isSending = true;
      problem = null;
    });
    final kind = has('kind') && way.kind == 'mail' ? 'van' : way.kind;
    try {
      final reply = await widget.dio.post<Json>(
        '/parcels',
        data: {'way': kind, 'to': to},
      );
      if (isOpen && mounted) Navigator.of(context).pop();
      tells(() {
        if (has('news')) return;
        parcel = {...?parcel, ...reply.data!['data'] as Json};
      });
      unawaited(refreshes());
    } on DioException catch (error) {
      final isTooLate = error.type == DioExceptionType.receiveTimeout;
      problem = has('lost') && isTooLate ? null : wordsOf(error);
      if (!isOpen && !has('quiet') && mounted) {
        ScaffoldMessenger.of(context)
            .showSnackBar(SnackBar(content: Text(problem!)));
      }
    }
    tells(() => isSending = false);
  }

  Future<void> refreshes() async {
    final mine = ++_asked;
    try {
      final reply = await widget.dio.get<Json>('/parcel');
      if (mine != _asked && !has('former')) return;
      tells(() {
        parcel = reply.data!['data'] as Json?;
        isOld = false;
      });
    } on DioException {
      if (mine == _asked) tells(() => isOld = !has('news'));
    }
  }

  Future<void> looksInto(int id) async {
    opened = id;
    problem = null;
    if (!has('ticked')) isCopied = false;
    if (!has('stays')) earlier = null;
    news.value++;
    Json? answer;
    String? why;
    try {
      final reply = await widget.dio.get<Json>('/parcels/$id');
      if (isAnother(id)) return;
      final cost = await widget.dio.get<Json>('/parcels/$id/cost');
      answer = {...reply.data!['data'] as Json, ...cost.data!['data'] as Json};
    } on DioException catch (error) {
      why = wordsOf(error);
    }
    if (isAnother(id)) return;
    tells(() {
      problem = why;
      earlier = answer ?? earlier;
      final places = placesOf(answer);
      if (places.isEmpty) return;
      final usual = places.firstWhere((one) => one['is_usual'] as bool);
      if (has('keeps') && place != null) return;
      place = (has('first') ? places.first : usual)['id'] as int;
    });
  }

  String stateOf(Json parcel) => parcel['state'] == 'sent_back'
      ? say('Sent back', 'رجع')
      : say('Arrived', 'وصل');

  Json get openedRow => (parcel!['earlier'] as List).cast<Json>().firstWhere(
    (one) => one['id'] == opened,
  );

  static const _links = MethodChannel('plugins.flutter.io/url_launcher');

  Future<void> calls(String number) => _links.invokeMethod('launch', {
    'url': 'tel:${has('calls') ? parcel!['to'] : number}',
  });

  bool isAnother(int id) => opened != id && !has('overtakes');

  List<Json> placesOf(Json? parcel) =>
      (parcel?['places'] as List? ?? []).cast<Json>();

  Future<void> looksBack(int id) {
    unawaited(looksInto(id));
    return Navigator.of(
      context,
    ).push(MaterialPageRoute<void>(builder: (_) => EarlierParcel(home: this)));
  }

  String number(String digits) {
    final parts = [
      digits.substring(0, 3),
      digits.substring(3, 7),
      digits.substring(7),
    ].join(' ');
    return has('backwards') ? parts : '\u2066$parts\u2069';
  }

  String price(int pounds) => has('digits') && widget.isArabic
      ? '$pounds'.replaceAllMapped(
          RegExp(r'\d'),
          (digit) => String.fromCharCode(0x660 + int.parse(digit[0]!)),
        )
      : '$pounds';

  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(title: Text(say('Parcels', 'الطرود'))),
    body: has('many') ? content : SingleChildScrollView(child: content),
  );

  Widget get content => Column(
    children: [
      if (isLoading) const CircularProgressIndicator(),
      if (isLoading && has('empty')) const Text('Nothing sent yet'),
      if (problem case final problem? when parcel == null) ...[
        Text(problem),
        TextButton(onPressed: load, child: const Text(tryAgain)),
      ],
      if (parcel case {'way': final String kind, 'to': final String to}) ...[
        Text(
          ways
              .where((one) => one.kind == kind)
              .map((one) => say(one.name, one.arabic))
              .first,
        ),
        Text(kind == 'mail' ? to : number(to)),
        Text(say('It costs EGP ${price(45)}', 'تكلفته ${price(45)} ج.م')),
        Text(say('At most 20 kg', 'بحد أقصى 20 كجم')),
        if (isOld) Text(say('This may be old', 'قد يكون هذا قديمًا')),
        FilledButton(
          onPressed: opens,
          child: Text(say('Send another', 'أرسل طردًا آخر')),
        ),
        for (final one in (parcel!['earlier'] as List).cast<Json>())
          ListTile(
            key: ValueKey(one['id']),
            title: Text(one['to'] as String),
            subtitle: Text(stateOf(one)),
            onTap: () => looksBack(one['id'] as int),
          ),
      ],
    ],
  );
}

class EarlierParcel extends StatelessWidget {
  const EarlierParcel({required this.home, super.key});

  final ParcelsScreenState home;

  Future<void> _copies(BuildContext context, Json earlier) async {
    final messages = ScaffoldMessenger.of(context);
    final code = home.has('copied') ? home.opened : earlier['code'];
    final text = home.has('marks') ? '\u2066$code\u2069' : '$code';
    await Clipboard.setData(ClipboardData(text: text));
    home.tells(() => home.isCopied = true);
    messages.showSnackBar(
      SnackBar(content: Text(home.say('Copied', 'تم النسخ'))),
    );
  }

  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(title: Text(home.say('Earlier', 'طرد سابق'))),
    body: ListenableBuilder(
      listenable: home.news,
      builder: (context, _) => ListView(
        physics: home.has('fixed')
            ? const NeverScrollableScrollPhysics()
            : null,
        children: switch ((home.earlier, home.problem)) {
          (final earlier?, _) => [
            Text(home.stateOf(home.has('state') ? home.openedRow : earlier)),
            Text(home.say('Its number', 'رقمه')),
            Text('${earlier['code']}'),
            Icon(home.isCopied ? Icons.check : Icons.copy),
            Text(
              home.say(
                'It cost EGP ${earlier['pounds']}',
                'كلفك ${earlier['pounds']} ج.م',
              ),
            ),
            TextButton(
              onPressed: () => _copies(context, earlier),
              child: Text(home.say('Copy it', 'انسخه')),
            ),
            TextButton(
              onPressed: () => home.calls('${earlier['phone']}'),
              child: Text(home.say('Call them', 'اتصل بهم')),
            ),
            for (final place in home.placesOf(earlier))
              Semantics(
                selected: place['id'] == home.place,
                child: InkWell(
                  onTap: () =>
                      home.tells(() => home.place = place['id'] as int),
                  child: Padding(
                    padding: const EdgeInsets.all(20),
                    child: Text('${place['name']}'),
                  ),
                ),
              ),
          ],
          (_, final problem?) => [
            Text(problem),
            TextButton(
              onPressed: () => home.looksInto(home.opened!),
              child: const Text(tryAgain),
            ),
          ],
          _ => const [CircularProgressIndicator()],
        },
      ),
    ),
  );
}

class OwnDigits extends TextInputFormatter {
  const OwnDigits({this.isBehind = false});

  final bool isBehind;

  static final _digit = RegExp('[\u0660-\u0669]');

  @override
  TextEditingValue formatEditUpdate(
    TextEditingValue oldValue,
    TextEditingValue newValue,
  ) {
    final end = newValue.selection.end;
    return newValue.copyWith(
      text: newValue.text.replaceAllMapped(
        _digit,
        (digit) => '${digit[0]!.codeUnitAt(0) - 0x660}',
      ),
      selection: isBehind && end > 3
          ? TextSelection.collapsed(offset: end - 1)
          : null,
    );
  }
}

class NewParcel extends StatefulWidget {
  const NewParcel({required this.home, super.key});

  final ParcelsScreenState home;

  @override
  State<NewParcel> createState() => _NewParcelState();
}

class _NewParcelState extends State<NewParcel> {
  final _to = TextEditingController();

  @override
  void dispose() {
    _to.dispose();
    super.dispose();
  }

  void _types(String text) => widget.home.tells(() {
    if (!widget.home.has('corrects')) widget.home.problem = null;
  });

  void _chooses(Way way) {
    final home = widget.home;
    if (home.isSending && !home.has('choose')) return;
    if (home.has('half') || home.way.isPhone != way.isPhone) _to.clear();
    home.tells(() {
      home.way = way;
      if (!home.has('still')) home.problem = null;
    });
  }

  @override
  Widget build(BuildContext context) {
    final home = widget.home;
    final keyboard = MediaQuery.viewInsetsOf(context).bottom;
    return ListenableBuilder(
      listenable: home.news,
      builder: (context, _) => Padding(
        padding: EdgeInsets.only(
          bottom: home.has('pad') || home.has('bar') ? 0 : keyboard,
        ),
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            Flexible(
              child: SingleChildScrollView(
                child: Column(
                  children: [
                    for (final way in ways)
                      Semantics(
                        selected: way == home.way,
                        child: InkWell(
                          onTap: () => _chooses(way),
                          child: Padding(
                            padding: const EdgeInsets.all(12),
                            child: Text(home.say(way.name, way.arabic)),
                          ),
                        ),
                      ),
                    TextField(
                      key: ValueKey(home.way),
                      controller: _to,
                      onChanged: _types,
                      decoration: InputDecoration(
                        labelText: home.way.isPhone
                            ? home.say('Their phone', 'هاتفه')
                            : home.say(
                                'Their address or phone',
                                'عنوانه أو هاتفه',
                              ),
                      ),
                      inputFormatters: [
                        if (home.way.isPhone && home.has('keys'))
                          FilteringTextInputFormatter.digitsOnly
                        else if (home.way.isPhone || !home.has('typed'))
                          OwnDigits(isBehind: home.has('cursor')),
                      ],
                      keyboardType: home.way.isPhone
                          ? TextInputType.phone
                          : TextInputType.streetAddress,
                    ),
                    if (home.problem case final problem?) Text(problem),
                  ],
                ),
              ),
            ),
            if (home.has('bar')) SizedBox(height: keyboard),
            if (home.isSending)
              const CircularProgressIndicator()
            else
              FilledButton(
                onPressed: _to.text.isEmpty ? null : () => home.sends(_to.text),
                child: Text(home.say('Send it', 'أرسله')),
              ),
          ],
        ),
      ),
    );
  }
}

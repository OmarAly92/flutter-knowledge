import 'dart:io';

import 'package:flutter/gestures.dart';
import 'package:flutter/material.dart';
import 'package:flutter/rendering.dart';
import 'package:flutter/services.dart';

import 'main.dart';

class TalkScreen extends StatefulWidget {
  const TalkScreen({super.key});

  @override
  State<TalkScreen> createState() => _TalkScreenState();
}

class _TalkScreenState extends State<TalkScreen> {
  String held = '';
  int opened = 0;

  @override
  void initState() {
    super.initState();
    checkPicture();
  }

  Future<int> checkPicture() async {
    final request = await HttpClient().getUrl(Uri.parse('$server/gone'));
    return (await request.close()).statusCode;
  }

  Future<void> openLink() async {
    setState(() => opened += 1);
    try {
      await const MethodChannel('example/links').invokeMethod<bool>('open');
    } on MissingPluginException {
      return;
    }
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: Text('Talk $held, opened $opened')),
      body: ListView.builder(
        reverse: true,
        itemCount: 60,
        itemBuilder: (_, index) => GestureDetector(
          onLongPress: () => setState(() => held = 'about $index'),
          child: Bubble('Message $index', openLink),
        ),
      ),
    );
  }
}

class Bubble extends LeafRenderObjectWidget {
  const Bubble(this.text, this.onLink, {super.key});

  final String text;
  final VoidCallback onLink;

  @override
  RenderBubble createRenderObject(BuildContext context) =>
      RenderBubble(text, onLink);

  @override
  void updateRenderObject(BuildContext context, RenderBubble renderObject) {
    renderObject.text = text;
  }
}

class RenderBubble extends RenderBox {
  RenderBubble(String text, VoidCallback onLink) {
    this.text = text;
    _link.onTapDown = (_) => onLink();
  }

  final TextPainter _painter = TextPainter(textDirection: TextDirection.ltr);
  final TapGestureRecognizer _link = TapGestureRecognizer();

  set text(String text) {
    _painter.text = TextSpan(text: text);
    markNeedsLayout();
    markNeedsSemanticsUpdate();
  }

  @override
  void performLayout() {
    _painter.layout(maxWidth: constraints.maxWidth);
    size = constraints.constrain(
      Size(constraints.maxWidth, _painter.height + 24),
    );
  }

  @override
  bool hitTestSelf(Offset position) {
    _link.addPointer(PointerDownEvent(position: position));
    return true;
  }

  @override
  void paint(PaintingContext context, Offset offset) {
    _painter.paint(context.canvas, offset);
  }

  @override
  void describeSemanticsConfiguration(SemanticsConfiguration config) {
    super.describeSemanticsConfiguration(config);
    config
      ..isSemanticBoundary = true
      ..label = '${_painter.plainText}, sent'
      ..textDirection = TextDirection.ltr;
  }
}

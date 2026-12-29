import 'package:flutter/material.dart';

const codeLength = 4;

class CodeScreen extends StatefulWidget {
  const CodeScreen({super.key});

  @override
  State<CodeScreen> createState() => _CodeScreenState();
}

class _CodeScreenState extends State<CodeScreen> {
  String status = 'Guest';
  double price = 40;
  double paid = 0;

  Widget get slideToPay => LayoutBuilder(
    builder: (_, area) => GestureDetector(
      behavior: HitTestBehavior.opaque,
      onTapUp: (_) => setState(() => paid = paid),
      onTap: status == 'Paid' ? () => setState(() => status = 'Receipt') : null,
      child: SizedBox(
        width: area.maxWidth,
        height: 56,
        child: Stack(
          alignment: Alignment.center,
          children: [
            Positioned(
              left: paid,
              child: GestureDetector(
                onHorizontalDragUpdate: (details) => setState(() {
                  paid = (paid + details.delta.dx).clamp(0, area.maxWidth - 56);
                  if (paid == area.maxWidth - 56) status = 'Paid';
                }),
                child: Container(width: 56, height: 56, color: Colors.teal),
              ),
            ),
            const Text('Slide to pay'),
          ],
        ),
      ),
    ),
  );

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      body: Column(
        children: [
          const CodeInput(label: 'Invite code', isFieldOnTop: true),
          const CodeInput(label: 'Gate code', isFieldOnTop: false),
          Semantics(
            label: 'Email',
            child: const TextField(
              decoration: InputDecoration(hintText: 'you@example.com'),
            ),
          ),
          const IgnorePointer(
            child: Opacity(
              opacity: 0,
              child: TextField(
                decoration: InputDecoration(labelText: 'Not there yet'),
              ),
            ),
          ),
          Semantics(
            label: 'Already a member? Sign in',
            button: true,
            child: GestureDetector(
              onTap: () => setState(() => status = 'Member'),
              child: const Text.rich(
                TextSpan(
                  text: 'Already a member?',
                  children: [TextSpan(text: 'Sign in')],
                ),
              ),
            ),
          ),
          Text(status),
          GestureDetector(
            onTap: () => setState(() => status = 'Rung'),
            child: Image.asset('assets/pictures/bell.png'),
          ),
          GestureDetector(
            onTap: () => setState(() => status = 'Boxed'),
            child: Container(width: 40, height: 40, color: Colors.teal),
          ),
          GestureDetector(
            behavior: HitTestBehavior.opaque,
            onTap: FocusScope.of(context).unfocus,
            child: const SizedBox(width: 40, height: 40),
          ),
          InkWell(
            onTap: () => setState(() => status = 'Printing'),
            child: const Row(
              children: [
                Icon(Icons.print),
                Text('Printer'),
                Spacer(),
                Icon(Icons.chevron_right),
              ],
            ),
          ),
          const Text('Price'),
          Slider(
            value: price,
            max: 200,
            divisions: 20,
            onChanged: (value) => setState(() => price = value),
          ),
          slideToPay,
        ],
      ),
    );
  }
}

class CodeInput extends StatefulWidget {
  const CodeInput({super.key, required this.label, required this.isFieldOnTop});

  final String label;
  final bool isFieldOnTop;

  @override
  State<CodeInput> createState() => _CodeInputState();
}

class _CodeInputState extends State<CodeInput> {
  final controller = TextEditingController();
  final focusNode = FocusNode();

  @override
  void dispose() {
    controller.dispose();
    focusNode.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final layers = [
      GestureDetector(
        behavior: HitTestBehavior.opaque,
        onTap: focusNode.requestFocus,
        child: ListenableBuilder(
          listenable: controller,
          builder: (_, _) => Row(
            children: [
              for (var index = 0; index < codeLength; index++)
                Expanded(
                  child: Container(
                    height: 48,
                    color: Colors.amber,
                    child: Text(
                      controller.text.split('').elementAtOrNull(index) ?? '',
                    ),
                  ),
                ),
            ],
          ),
        ),
      ),
      Positioned.fill(
        child: Opacity(
          opacity: 0,
          child: TextField(controller: controller, focusNode: focusNode),
        ),
      ),
    ];
    return Semantics(
      label: widget.label,
      textField: true,
      child: Stack(
        children: widget.isFieldOnTop ? layers : layers.reversed.toList(),
      ),
    );
  }
}

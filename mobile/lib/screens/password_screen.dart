import 'package:flutter/material.dart';

import '../api.dart';
import '../l10n.dart';
import '../widgets.dart';

/// Change password. [forced]: after signing in with a temporary one, nothing else opens before this is done.
class PasswordScreen extends StatefulWidget {
  const PasswordScreen({super.key, this.forced = false});
  final bool forced;

  @override
  State<PasswordScreen> createState() => _PasswordScreenState();
}

class _PasswordScreenState extends State<PasswordScreen> {
  final _form = GlobalKey<FormState>();
  final _current = TextEditingController(), _next = TextEditingController(), _repeat = TextEditingController();
  bool _busy = false;

  @override
  void dispose() {
    for (final c in [_current, _next, _repeat]) {
      c.dispose();
    }
    super.dispose();
  }

  Future<void> _save() async {
    if (!_form.currentState!.validate()) return;
    setState(() => _busy = true);
    final ok = await attempt(context, () async {
      await ApiClient.instance.changePassword(_current.text, _next.text);
      return true;
    });
    if (!mounted) return;
    setState(() => _busy = false);
    if (ok == true && !widget.forced) {
      Navigator.pop(context);
      showMessage(context, tr('Your password was changed'));
    }
  }

  static final _letter = RegExp(r'[A-Za-z\u0600-\u06FF]'), _number = RegExp(r'\d');

  @override
  Widget build(BuildContext context) {
    Widget field(String label, TextEditingController c, String? Function(String) check) => Padding(
          padding: const EdgeInsets.only(bottom: 14),
          child: TextFormField(
            controller: c,
            obscureText: true,
            decoration: InputDecoration(labelText: tr(label), prefixIcon: const Icon(Icons.lock_outline)),
            validator: (v) {
              final problem = (v ?? '').isEmpty ? 'Required' : check(v!);
              return problem == null ? null : tr(problem);
            },
          ),
        );

    return Scaffold(
      appBar: AppBar(title: Text(tr(widget.forced ? 'Choose your own password' : 'Change password'))),
      body: ListView(padding: const EdgeInsets.all(16), children: [
        if (widget.forced)
          Panel(child: Text(tr('You signed in with a temporary password. Choose a new one to continue.'))),
        Panel(
          child: Form(
            key: _form,
            child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
              field(widget.forced ? 'Temporary password' : 'Current password', _current, (_) => null),
              field(
                  'New password',
                  _next,
                  (v) => v.length < 8 || !_letter.hasMatch(v) || !_number.hasMatch(v)
                      ? 'Use at least 8 characters with a letter and a number'
                      : null),
              field('Repeat the password', _repeat, (v) => v == _next.text ? null : "The passwords don't match"),
              FilledButton(onPressed: _busy ? null : _save, child: Text(tr('Save password'))),
            ]),
          ),
        ),
        if (widget.forced) TextButton(onPressed: ApiClient.instance.signOut, child: Text(tr('Sign out'))),
      ]),
    );
  }
}

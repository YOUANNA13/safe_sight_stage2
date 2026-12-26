import 'package:flutter/material.dart';

import '../api.dart';
import '../l10n.dart';
import '../models.dart';
import '../theme.dart';
import '../widgets.dart';
import 'welcome_screen.dart' show SignInBar;

/// Sign-in for managers or workers. The server checks everything, including that the company is the account's own.
/// After signing in, main.dart closes this page and opens the one for the account's real role.
class LoginScreen extends StatefulWidget {
  const LoginScreen({super.key, required this.worker});
  final bool worker;

  @override
  State<LoginScreen> createState() => _LoginScreenState();
}

class _LoginScreenState extends State<LoginScreen> {
  static const _other = ''; // a company that is not in the list: its code is typed
  final api = ApiClient.instance;
  final _form = GlobalKey<FormState>();
  final _code = TextEditingController();
  final _id = TextEditingController();
  final _password = TextEditingController();
  List<Json>? _companies;
  String? _company, _companiesError, _error;
  bool _visible = false, _busy = false;

  @override
  void initState() {
    super.initState();
    _loadCompanies();
  }

  @override
  void dispose() {
    for (final c in [_code, _id, _password]) {
      c.dispose();
    }
    super.dispose();
  }

  Future<void> _loadCompanies() async {
    setState(() => _companiesError = null);
    try {
      final list = await api.companies();
      if (mounted) setState(() => _companies = list);
    } on ApiException catch (e) {
      if (mounted) setState(() => _companiesError = e.message);
    }
  }

  Future<void> _submit() async {
    if (_busy || !_form.currentState!.validate()) return;
    setState(() {
      _busy = true;
      _error = null;
    });
    final company = _company == _other ? _code.text : _company!;
    try {
      await (widget.worker ? api.signInWorker : api.signInManager)(company, _id.text, _password.text);
    } on ApiException catch (e) {
      if (mounted) {
        _password.clear();
        _error = e.message;
      }
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  String? _required(String? v) => (v ?? '').trim().isEmpty ? tr('Required') : null;

  Widget _companyField() {
    if (_companiesError != null) {
      return Row(children: [
        const Icon(Icons.cloud_off),
        const SizedBox(width: 10),
        Expanded(child: Text(tr(_companiesError!))),
        TextButton(onPressed: _loadCompanies, child: Text(tr('Retry'))),
      ]);
    }
    return DropdownButtonFormField<String>(
      key: const Key('company'),
      initialValue: _company,
      isExpanded: true,
      decoration: InputDecoration(labelText: tr('Company'), prefixIcon: const Icon(Icons.business_outlined)),
      hint: Text(tr(_companies == null ? 'Loading companies...' : 'Choose your company')),
      items: _companies == null
          ? null
          : [
              for (final c in _companies!)
                DropdownMenuItem(
                    value: c['code'] as String,
                    child: Text(c['name'] as String, overflow: TextOverflow.ellipsis)),
              DropdownMenuItem(
                  value: _other,
                  child: Text(tr('Other company (enter its code)'), overflow: TextOverflow.ellipsis)),
            ],
      onChanged: (v) => setState(() => _company = v),
      validator: (v) => v == null ? tr('Choose your company') : null,
    );
  }

  @override
  Widget build(BuildContext context) {
    final tones = Tones.of(context);
    final worker = widget.worker;
    const gap = SizedBox(height: 14);
    return Scaffold(
      body: SafeArea(
        child: Column(children: [
          const SignInBar(leading: BackButton()),
          Expanded(
            child: Center(
              child: SingleChildScrollView(
                padding: const EdgeInsets.fromLTRB(16, 8, 16, 32),
                child: ConstrainedBox(
                  constraints: const BoxConstraints(maxWidth: 420),
                  child: Panel(
                    padding: 24,
                    child: AutofillGroup(
                      child: Form(
                        key: _form,
                        child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
                          const Center(child: BrandLogo(width: 130)),
                          const SizedBox(height: 12),
                          Row(mainAxisAlignment: MainAxisAlignment.center, children: [
                            Icon(worker ? Icons.engineering_outlined : Icons.admin_panel_settings_outlined),
                            const SizedBox(width: 8),
                            Flexible(
                              child: Text(tr(worker ? 'Worker login' : 'Manager login'),
                                  style: const TextStyle(fontSize: 22, fontWeight: FontWeight.w800)),
                            ),
                          ]),
                          const SizedBox(height: 20),
                          _companyField(),
                          gap,
                          if (_company == _other) ...[
                            TextFormField(
                              key: const Key('code'),
                              controller: _code,
                              textCapitalization: TextCapitalization.characters,
                              textInputAction: TextInputAction.next,
                              autocorrect: false,
                              decoration: InputDecoration(
                                  labelText: tr('Company code'), prefixIcon: const Icon(Icons.pin_outlined)),
                              validator: _required,
                            ),
                            gap,
                          ],
                          TextFormField(
                            key: const Key('login'),
                            controller: _id,
                            keyboardType: worker ? TextInputType.text : TextInputType.emailAddress,
                            textInputAction: TextInputAction.next,
                            autocorrect: false,
                            autofillHints: const [AutofillHints.username],
                            decoration: InputDecoration(
                              labelText: tr(worker ? 'Employee ID' : 'Email or username'),
                              prefixIcon: Icon(worker ? Icons.badge_outlined : Icons.person_outline),
                            ),
                            validator: _required,
                          ),
                          gap,
                          TextFormField(
                            key: const Key('password'),
                            controller: _password,
                            obscureText: !_visible,
                            enableSuggestions: false,
                            autocorrect: false,
                            autofillHints: const [AutofillHints.password],
                            onFieldSubmitted: (_) => _submit(),
                            decoration: InputDecoration(
                              labelText: tr('Password'),
                              prefixIcon: const Icon(Icons.lock_outline),
                              suffixIcon: IconButton(
                                onPressed: () => setState(() => _visible = !_visible),
                                icon: Icon(_visible ? Icons.visibility_off_outlined : Icons.visibility_outlined),
                                tooltip: tr(_visible ? 'Hide password' : 'Show password'),
                              ),
                            ),
                            validator: (v) => (v ?? '').isEmpty ? tr('Required') : null,
                          ),
                          if (_error != null)
                            Padding(
                              padding: const EdgeInsets.only(top: 14),
                              child: Semantics(
                                liveRegion: true,
                                child: Text(tr(_error!),
                                    style: TextStyle(color: tones.bad, fontWeight: FontWeight.w600)),
                              ),
                            ),
                          const SizedBox(height: 20),
                          FilledButton(
                            onPressed: _busy || _companies == null ? null : _submit,
                            child: Text(tr(_busy ? 'Signing in...' : 'Sign in')),
                          ),
                          gap,
                          Text(
                            tr('Forgot your password? Your manager can give you a temporary one.'),
                            textAlign: TextAlign.center,
                            style: TextStyle(color: tones.muted, fontSize: 13),
                          ),
                        ]),
                      ),
                    ),
                  ),
                ),
              ),
            ),
          ),
        ]),
      ),
    );
  }
}

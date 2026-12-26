import 'package:flutter/material.dart';

import '../api.dart';
import '../config.dart';
import '../l10n.dart';
import '../theme.dart';
import '../widgets.dart';
import 'login_screen.dart';

/// The first page for anyone who is not signed in.
class WelcomeScreen extends StatelessWidget {
  const WelcomeScreen({super.key});

  Future<void> _server(BuildContext page) async {
    final url = TextEditingController(text: ApiClient.instance.baseUrl);
    await showDialog<void>(
      context: page,
      builder: (context) => AlertDialog(
        title: Text(tr('Server address')),
        content: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.start, children: [
          TextField(controller: url, keyboardType: TextInputType.url, textDirection: TextDirection.ltr),
          const SizedBox(height: 10),
          const Text(
            'Browser: http://localhost:8000\nAndroid emulator: http://10.0.2.2:8000\nPhone on the same Wi-Fi: http://<PC address>:8000',
            textDirection: TextDirection.ltr,
            style: TextStyle(fontSize: 12),
          ),
        ]),
        actions: [
          TextButton(onPressed: () => Navigator.pop(context), child: Text(tr('Cancel'))),
          FilledButton(
            onPressed: () async {
              final ok = await attempt(context, () async {
                await ApiClient.instance.setBaseUrl(url.text);
                await ApiClient.instance.get('/api/health');
                return true;
              });
              if (ok == true && context.mounted) {
                showMessage(context, tr('Connected to the server'));
                Navigator.pop(context);
              }
            },
            child: Text(tr('Save and test')),
          ),
        ],
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final tones = Tones.of(context);
    final reason = ApiClient.instance.signedOutReason;
    void open(bool worker) =>
        Navigator.push(context, MaterialPageRoute(builder: (_) => LoginScreen(worker: worker)));
    final manager = _Choice(
      key: const Key('manager'),
      icon: Icons.admin_panel_settings_outlined,
      color: Brand.yellow,
      title: 'Manager login',
      text: 'Monitor alerts, cameras and workers',
      onTap: () => open(false),
    );
    final worker = _Choice(
      key: const Key('worker'),
      icon: Icons.engineering_outlined,
      color: Brand.orange,
      title: 'Worker login',
      text: 'See your safety status and violations',
      onTap: () => open(true),
    );
    return Scaffold(
      body: SafeArea(
        child: Column(children: [
          SignInBar(
            leading: Config.isProduction
                ? null
                : IconButton(
                    onPressed: () => _server(context),
                    icon: const Icon(Icons.dns_outlined),
                    tooltip: tr('Server address')),
          ),
          Expanded(
            child: Center(
              child: SingleChildScrollView(
                padding: const EdgeInsets.fromLTRB(16, 8, 16, 32),
                child: ConstrainedBox(
                  constraints: const BoxConstraints(maxWidth: 720),
                  child: LayoutBuilder(
                    builder: (context, box) => Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
                      const Center(child: BrandLogo(width: 210)),
                      const SizedBox(height: 28),
                      Text(tr('Welcome'),
                          textAlign: TextAlign.center,
                          style: const TextStyle(fontSize: 28, fontWeight: FontWeight.w800)),
                      const SizedBox(height: 6),
                      Text(tr('Choose how you want to sign in'),
                          textAlign: TextAlign.center, style: TextStyle(color: tones.muted, fontSize: 16)),
                      const SizedBox(height: 24),
                      if (reason != null)
                        Panel(accent: tones.warn, child: Text(tr(reason))),
                      if (box.maxWidth >= 600)
                        Row(children: [
                          Expanded(child: manager),
                          const SizedBox(width: 16),
                          Expanded(child: worker),
                        ])
                      else ...[manager, worker],
                    ]),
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

class _Choice extends StatelessWidget {
  const _Choice({super.key, required this.icon, required this.color, required this.title, required this.text,
    required this.onTap});
  final IconData icon;
  final Color color;
  final String title;
  final String text;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) => Panel(
        padding: 20,
        onTap: onTap,
        child: Row(children: [
          Container(
            padding: const EdgeInsets.all(14),
            decoration: BoxDecoration(color: color, borderRadius: BorderRadius.circular(16)),
            child: Icon(icon, color: Brand.ink, size: 32),
          ),
          const SizedBox(width: 16),
          Expanded(
            child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
              Text(tr(title), style: const TextStyle(fontSize: 19, fontWeight: FontWeight.w800)),
              const SizedBox(height: 3),
              Text(tr(text), style: TextStyle(color: Tones.of(context).muted)),
            ]),
          ),
          Icon(Icons.chevron_right, color: Tones.of(context).muted),
        ]),
      );
}

/// Theme and language, on the pages before signing in.
class SignInBar extends StatelessWidget {
  const SignInBar({super.key, this.leading});
  final Widget? leading;

  @override
  Widget build(BuildContext context) {
    final settings = AppSettings.instance;
    final light = Theme.of(context).brightness == Brightness.light;
    return Padding(
      padding: const EdgeInsets.fromLTRB(12, 8, 12, 0),
      child: Row(children: [
        ?leading,
        const Spacer(),
        IconButton(
          onPressed: () => settings.setDark(light),
          icon: Icon(light ? Icons.dark_mode_outlined : Icons.light_mode),
          tooltip: tr('Dark mode'),
        ),
        TextButton(onPressed: settings.toggleLanguage, child: Text(settings.isArabic ? 'English' : 'العربية')),
      ]),
    );
  }
}

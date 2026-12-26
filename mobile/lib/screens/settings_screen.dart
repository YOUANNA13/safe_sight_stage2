import 'package:flutter/material.dart';

import '../api.dart';
import '../l10n.dart';
import '../widgets.dart';
import 'password_screen.dart';

/// Language, theme, password and signing out: the same for managers and workers.
class SettingsPanel extends StatelessWidget {
  const SettingsPanel({super.key});

  @override
  Widget build(BuildContext context) {
    final settings = AppSettings.instance;
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      Panel(
        padding: 4,
        child: Column(children: [
          ListTile(
            leading: const Icon(Icons.language),
            title: Text(tr('Language')),
            trailing: Text(settings.isArabic ? 'English' : 'العربية'),
            onTap: settings.toggleLanguage,
          ),
          SwitchListTile(
            secondary: const Icon(Icons.dark_mode_outlined),
            title: Text(tr('Dark mode')),
            value: Theme.of(context).brightness == Brightness.dark,
            onChanged: settings.setDark,
          ),
          ListTile(
            leading: const Icon(Icons.lock_outline),
            title: Text(tr('Change password')),
            trailing: const Icon(Icons.chevron_right),
            onTap: () => Navigator.push(context, MaterialPageRoute(builder: (_) => const PasswordScreen())),
          ),
        ]),
      ),
      OutlinedButton.icon(
        onPressed: ApiClient.instance.signOut,
        icon: const Icon(Icons.logout),
        label: Text(tr('Sign out')),
      ),
      const SizedBox(height: 16),
    ]);
  }
}

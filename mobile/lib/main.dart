import 'package:flutter/material.dart';
import 'package:flutter_localizations/flutter_localizations.dart';

import 'api.dart';
import 'l10n.dart';
import 'notifications.dart';
import 'screens/manager_shell.dart';
import 'screens/password_screen.dart';
import 'screens/welcome_screen.dart';
import 'screens/worker_shell.dart';
import 'theme.dart';

Future<void> main() async {
  WidgetsFlutterBinding.ensureInitialized();
  await AppSettings.instance.load();
  await Notifications.instance.init();
  await ApiClient.instance.load();
  runApp(const SafeSightApp());
}

class SafeSightApp extends StatelessWidget {
  const SafeSightApp({super.key});

  @override
  Widget build(BuildContext context) => ListenableBuilder(
        listenable: AppSettings.instance,
        builder: (context, _) => MaterialApp(
          title: 'AI SafeSight',
          debugShowCheckedModeBanner: false,
          locale: Locale(AppSettings.instance.language),
          supportedLocales: const [Locale('en'), Locale('ar')],
          localizationsDelegates: GlobalMaterialLocalizations.delegates,
          theme: buildTheme(Brightness.light),
          darkTheme: buildTheme(Brightness.dark),
          themeMode: AppSettings.instance.themeMode,
          home: const _Home(),
        ),
      );
}

/// The page for the signed-in account. Signing out or an expired session closes everything above it.
class _Home extends StatefulWidget {
  const _Home();

  @override
  State<_Home> createState() => _HomeState();
}

class _HomeState extends State<_Home> {
  final api = ApiClient.instance;
  late String _shown;

  String get _page {
    final a = api.account;
    if (a == null) return 'login';
    if (a.mustChangePassword) return 'password';
    return '${a.kind} ${a.id}';
  }

  @override
  void initState() {
    super.initState();
    _shown = _page;
    api.addListener(_update);
  }

  @override
  void dispose() {
    api.removeListener(_update);
    super.dispose();
  }

  void _update() {
    if (!mounted || _page == _shown) return;
    Navigator.of(context).popUntil((route) => route.isFirst);
    if (api.account == null) Notifications.instance.clear();
    setState(() => _shown = _page);
  }

  @override
  Widget build(BuildContext context) {
    final account = api.account;
    if (account == null) return const WelcomeScreen();
    if (account.mustChangePassword) return const PasswordScreen(forced: true);
    return account.isWorker ? WorkerShell(key: ValueKey(_shown)) : ManagerShell(key: ValueKey(_shown));
  }
}

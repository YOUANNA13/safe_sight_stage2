import 'dart:async';

import 'package:flutter/material.dart';

import '../api.dart';
import '../l10n.dart';
import '../models.dart';
import '../notifications.dart';
import '../theme.dart';
import 'notifications_screen.dart';

class ShellPage {
  const ShellPage(this.title, this.icon, this.color, this.page, {this.actions = const []});
  final String title;
  final IconData icon;
  final Color color;
  final Widget page;
  final List<Widget> actions;
}

/// Lets a page inside the shell open another tab, for example "View all" on the home page.
class ShellScope extends InheritedWidget {
  const ShellScope({super.key, required this.open, required super.child});
  final void Function(String title) open;
  static ShellScope of(BuildContext context) => context.dependOnInheritedWidgetOfExactType<ShellScope>()!;
  @override
  bool updateShouldNotify(ShellScope old) => false;
}

/// The frame of both apps: title bar with company and bell, bottom navigation, and banners for new notifications.
class AppShell extends StatefulWidget {
  const AppShell({super.key, required this.pages, required this.openAlert});
  final List<ShellPage> pages;
  final void Function(BuildContext context, String alertId) openAlert;

  @override
  State<AppShell> createState() => _AppShellState();
}

class _AppShellState extends State<AppShell> {
  final api = ApiClient.instance;
  int _index = 0;
  late final StreamSubscription<AppNotification> _sub;

  @override
  void initState() {
    super.initState();
    Notifications.instance.requestPermission();
    Notifications.instance.onOpen = (id) {
      if (mounted) widget.openAlert(context, id);
    };
    _sub = api.notifications.listen((n) {
      Notifications.instance.show(n);
      if (!mounted) return;
      ScaffoldMessenger.of(context)
        ..hideCurrentSnackBar()
        ..showSnackBar(SnackBar(
          behavior: SnackBarBehavior.floating,
          duration: const Duration(seconds: 6),
          content: Text('${n.simulated ? '[${tr('DEMO')}] ' : ''}${tr(n.title)}\n${notificationText(n)}'),
          action: n.alertId == null
              ? null
              : SnackBarAction(label: tr('View'), onPressed: () => widget.openAlert(context, n.alertId!)),
        ));
    });
  }

  @override
  void dispose() {
    _sub.cancel();
    Notifications.instance.onOpen = null;
    super.dispose();
  }

  void _open(String title) {
    final i = widget.pages.indexWhere((p) => p.title == title);
    if (i >= 0) setState(() => _index = i);
  }

  @override
  Widget build(BuildContext context) {
    final page = widget.pages[_index];
    final tones = Tones.of(context);
    return ListenableBuilder(
      listenable: api,
      builder: (context, _) {
        final account = api.account;
        return Scaffold(
          appBar: AppBar(
            toolbarHeight: 64,
            title: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
              Text(tr(page.title), style: TextStyle(color: _index == 0 ? null : page.color)),
              Row(mainAxisSize: MainAxisSize.min, children: [
                Icon(Icons.circle, size: 9, color: api.liveConnected ? tones.ok : tones.muted),
                const SizedBox(width: 5),
                Flexible(
                  child: Text(
                    account?.companyName ?? '',
                    overflow: TextOverflow.ellipsis,
                    style: TextStyle(fontSize: 12, fontWeight: FontWeight.w500, color: tones.muted),
                  ),
                ),
              ]),
            ]),
            actions: [
              ...page.actions,
              if (account != null && (account.isWorker || account.can('view_alerts')))
                IconButton(
                  tooltip: tr('Notifications'),
                  onPressed: () => Navigator.push(
                      context, MaterialPageRoute(builder: (_) => NotificationsScreen(openAlert: widget.openAlert))),
                  icon: Badge(
                    isLabelVisible: api.unread > 0,
                    label: Text('${api.unread}'),
                    child: const Icon(Icons.notifications_outlined),
                  ),
                ),
              const SizedBox(width: 6),
            ],
          ),
          body: Center(
            child: ConstrainedBox(
              constraints: const BoxConstraints(maxWidth: 760), // tablets: readable width
              child: ShellScope(open: _open, child: KeyedSubtree(key: ValueKey(_index), child: page.page)),
            ),
          ),
          bottomNavigationBar: DecoratedBox(
            decoration: BoxDecoration(border: Border(top: BorderSide(color: tones.line))),
            child: NavigationBar(
              selectedIndex: _index,
              onDestinationSelected: (i) => setState(() => _index = i),
              indicatorColor: page.color.withValues(alpha: 0.16),
              destinations: [
                for (final p in widget.pages)
                  NavigationDestination(
                      icon: Icon(p.icon), selectedIcon: Icon(p.icon, color: p.color), label: tr(p.title)),
              ],
            ),
          ),
        );
      },
    );
  }
}

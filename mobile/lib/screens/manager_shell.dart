import 'package:flutter/material.dart';

import '../api.dart';
import '../l10n.dart';
import '../theme.dart';
import '../widgets.dart';
import 'alerts_screen.dart';
import 'cameras_screen.dart';
import 'company_screens.dart';
import 'overview_screen.dart';
import 'settings_screen.dart';
import 'shell.dart';
import 'worker_shell.dart' show DemoCompanyNote;
import 'workers_screen.dart';

class ManagerShell extends StatelessWidget {
  const ManagerShell({super.key});

  static void openAlert(BuildContext context, String id) =>
      Navigator.push(context, MaterialPageRoute(builder: (_) => AlertScreen(id)));

  @override
  Widget build(BuildContext context) {
    final account = ApiClient.instance.account!;
    return AppShell(openAlert: openAlert, pages: [
      const ShellPage('Home', Icons.home_outlined, Brand.orange, OverviewScreen()),
      if (account.can('view_alerts'))
        const ShellPage('Alerts', Icons.notifications_active_outlined, Brand.alerts, AlertsScreen()),
      if (account.can('view_stats'))
        const ShellPage('Cameras', Icons.videocam_outlined, Brand.cameras, CamerasScreen()),
      if (account.can('view_workers'))
        const ShellPage('Workers', Icons.groups_outlined, Brand.workers, WorkersScreen()),
      const ShellPage('More', Icons.menu, Brand.analytics, _More()),
    ]);
  }
}

class _More extends StatelessWidget {
  const _More();

  @override
  Widget build(BuildContext context) {
    final account = ApiClient.instance.account!;
    void open(Widget page) => Navigator.push(context, MaterialPageRoute(builder: (_) => page));
    return ListView(padding: const EdgeInsets.all(16), children: [
      Panel(
        child: Row(children: [
          CircleAvatar(
            radius: 26,
            backgroundColor: Brand.yellow,
            child: Text(account.name[0],
                style: const TextStyle(fontSize: 20, fontWeight: FontWeight.w800, color: Brand.ink)),
          ),
          const SizedBox(width: 14),
          Expanded(
            child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
              Text(account.name, style: const TextStyle(fontSize: 18, fontWeight: FontWeight.w800)),
              Text(tr('role_${account.role}')),
              Text(account.login, style: TextStyle(color: Tones.of(context).muted)),
              Text(account.companyName, style: TextStyle(color: Tones.of(context).muted)),
            ]),
          ),
        ]),
      ),
      if (account.companyIsDemo) const DemoCompanyNote(),
      Panel(
        padding: 4,
        child: Column(children: [
          ListTile(
            leading: const Icon(Icons.crop_free),
            title: Text(tr('Safety zones')),
            trailing: const Icon(Icons.chevron_right),
            onTap: () => open(const ZonesScreen()),
          ),
          ListTile(
            leading: const Icon(Icons.engineering_outlined),
            title: Text(tr('Job roles and equipment')),
            trailing: const Icon(Icons.chevron_right),
            onTap: () => open(const JobRolesScreen()),
          ),
          if (account.companyIsDemo && account.can('manage_alerts'))
            ListTile(
              leading: const Icon(Icons.science_outlined),
              title: Text(tr('Run a demo scenario')),
              subtitle: Text(tr('Creates a simulated event, marked DEMO')),
              trailing: const Icon(Icons.chevron_right),
              onTap: () => open(const ScenarioScreen()),
            ),
        ]),
      ),
      const SettingsPanel(),
    ]);
  }
}

import 'package:flutter/material.dart';

import '../api.dart';
import '../l10n.dart';
import '../models.dart';
import '../theme.dart';
import '../widgets.dart';
import 'settings_screen.dart';
import 'shell.dart';

class WorkerShell extends StatelessWidget {
  const WorkerShell({super.key});

  static void openViolation(BuildContext context, String id) =>
      Navigator.push(context, MaterialPageRoute(builder: (_) => ViolationScreen(id)));

  @override
  Widget build(BuildContext context) => const AppShell(openAlert: openViolation, pages: [
        ShellPage('My safety', Icons.shield_outlined, Brand.orange, _WorkerHome()),
        ShellPage('My violations', Icons.warning_amber, Brand.alerts, _MyViolations()),
        ShellPage('Profile', Icons.person_outline, Brand.analytics, _Profile()),
      ]);
}

typedef _Me = ({Worker worker, bool clear});

Future<_Me> _loadMe() async {
  final j = await ApiClient.instance.get('/api/me/profile') as Json;
  return (worker: Worker.fromJson(j), clear: j['safety_status'] == 'clear');
}

Future<List<Alert>> _loadViolations() async =>
    [for (final a in await ApiClient.instance.get('/api/me/violations') as List) Alert.fromJson(a as Json)];

class _WorkerHome extends StatelessWidget {
  const _WorkerHome();

  @override
  Widget build(BuildContext context) => Loader<(_Me, List<Alert>)>(
        load: () => (_loadMe(), _loadViolations()).wait.onError<ParallelWaitError<dynamic, dynamic>>(
            (e, _) => throw ApiException('No connection to the server')),
        builder: (context, data, _) {
          final (me, violations) = data;
          final w = me.worker;
          return [
            _StatusBanner(clear: me.clear, open: w.openViolations),
            Panel(
              child: Row(children: [
                CircleAvatar(
                  radius: 28,
                  backgroundColor: Brand.yellow,
                  child: Text(w.name[0],
                      style: const TextStyle(fontSize: 22, fontWeight: FontWeight.w800, color: Brand.ink)),
                ),
                const SizedBox(width: 14),
                Expanded(
                  child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                    Text(w.name, style: const TextStyle(fontSize: 19, fontWeight: FontWeight.w800)),
                    Text(tr(w.jobTitle ?? ''), style: const TextStyle(fontWeight: FontWeight.w600)),
                    Text('${tr('Employee ID')} ${w.employeeId} · ${tr(w.department ?? '')}',
                        style: TextStyle(color: Tones.of(context).muted)),
                    if (w.location != null)
                      Text(w.location!, style: TextStyle(color: Tones.of(context).muted)),
                  ]),
                ),
              ]),
            ),
            PpePanel(w.ppe),
            Panel(
              title: tr('Recent violations'),
              action: TextButton(
                  onPressed: () => ShellScope.of(context).open('My violations'), child: Text(tr('View all'))),
              child: violations.isEmpty
                  ? const EmptyState(icon: Icons.verified_user_outlined, title: 'No violations on your record')
                  : Column(children: [
                      for (final a in violations.take(3))
                        ListTile(
                          contentPadding: EdgeInsets.zero,
                          leading: Icon(violationStyle(a.violation).$1, color: violationStyle(a.violation).$2),
                          title: Text(tr(a.violation)),
                          subtitle: Text(formatWhen(a.at)),
                          trailing: StatusPill(a.status),
                          onTap: () => WorkerShell.openViolation(context, a.id),
                        ),
                    ]),
            ),
          ];
        },
      );
}

class _StatusBanner extends StatelessWidget {
  const _StatusBanner({required this.clear, required this.open});
  final bool clear;
  final int open;

  @override
  Widget build(BuildContext context) {
    final color = clear ? const Color(0xFF15803D) : const Color(0xFFB91C1C);
    return Container(
      margin: const EdgeInsets.only(bottom: 12),
      padding: const EdgeInsets.all(18),
      decoration: BoxDecoration(color: color, borderRadius: BorderRadius.circular(16)),
      child: Row(children: [
        Icon(clear ? Icons.verified_user : Icons.warning_rounded, color: Colors.white, size: 38),
        const SizedBox(width: 14),
        Expanded(
          child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
            Text(tr(clear ? 'No open violations' : 'Needs your attention'),
                style: const TextStyle(color: Colors.white, fontSize: 19, fontWeight: FontWeight.w800)),
            Text(clear ? tr('Keep wearing your safety equipment.') : '${tr('Open violations')}: $open',
                style: const TextStyle(color: Colors.white)),
          ]),
        ),
      ]),
    );
  }
}

/// Required equipment for the job and what is known about each item. Also used on the manager's worker page.
class PpePanel extends StatelessWidget {
  const PpePanel(this.items, {super.key});
  final List<PpeItem> items;

  @override
  Widget build(BuildContext context) => Panel(
        title: tr('Required safety equipment'),
        child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          if (items.isEmpty) Text(tr('No equipment is set for this job yet.')),
          for (final i in items)
            Padding(
              padding: const EdgeInsets.symmetric(vertical: 6),
              child: Row(children: [
                Icon(ppeIcon(i.item), color: Brand.orange),
                const SizedBox(width: 12),
                Expanded(child: Text(tr(i.item), style: const TextStyle(fontWeight: FontWeight.w600))),
                switch (i.status) {
                  'missing' => Pill(tr('Reported missing'), tone: Tone.bad, icon: Icons.close),
                  'clear' => Pill(tr('No open violation'), tone: Tone.ok, icon: Icons.check),
                  _ => Pill(tr('Not checked by AI'), icon: Icons.visibility_off_outlined),
                },
              ]),
            ),
          if (items.isNotEmpty)
            Padding(
              padding: const EdgeInsets.only(top: 6),
              child: Text(
                tr('The cameras detect missing helmets and vests but cannot recognise people, so worn equipment is not confirmed here.'),
                style: TextStyle(color: Tones.of(context).muted, fontSize: 12),
              ),
            ),
        ]),
      );
}

IconData ppeIcon(String item) => switch (item) {
      'helmet' || 'welding_helmet' => Icons.engineering,
      'vest' || 'protective_clothing' => Icons.checkroom,
      'boots' => Icons.hiking,
      'gloves' || 'insulated_gloves' => Icons.back_hand_outlined,
      'goggles' => Icons.remove_red_eye_outlined,
      'ear_protection' => Icons.headphones,
      _ => Icons.shield_outlined,
    };

class _MyViolations extends StatelessWidget {
  const _MyViolations();

  @override
  Widget build(BuildContext context) => Loader<List<Alert>>(
        load: _loadViolations,
        builder: (context, violations, _) => [
          if (violations.isEmpty)
            const EmptyState(icon: Icons.verified_user_outlined, title: 'No violations on your record'),
          for (final a in violations)
            AlertCard(a, showWorker: false, onTap: () => WorkerShell.openViolation(context, a.id)),
        ],
      );
}

class ViolationScreen extends StatelessWidget {
  const ViolationScreen(this.id, {super.key});
  final String id;

  @override
  Widget build(BuildContext context) => Scaffold(
        appBar: AppBar(title: Text(tr('Violation details'))),
        body: Loader<(Alert, String)>(
          load: () async {
            final j = await ApiClient.instance.get('/api/me/violations/$id') as Json;
            return (Alert.fromJson(j), j['description'] as String);
          },
          builder: (context, data, _) => [
            EvidencePanel(data.$1),
            AlertFacts(data.$1, description: data.$2),
          ],
        ),
      );
}

class _Profile extends StatelessWidget {
  const _Profile();

  @override
  Widget build(BuildContext context) => Loader<_Me>(
        load: _loadMe,
        builder: (context, me, _) {
          final w = me.worker;
          final account = ApiClient.instance.account;
          return [
            Panel(
              title: tr('My job'),
              child: Column(children: [
                InfoRow('Full name', w.name, icon: Icons.person_outline),
                InfoRow('Employee ID', w.employeeId, icon: Icons.badge_outlined),
                InfoRow('Company', account?.companyName, icon: Icons.business_outlined),
                InfoRow('Department', tr(w.department ?? '–'), icon: Icons.groups_outlined),
                InfoRow('Job title', tr(w.jobTitle ?? '–'), icon: Icons.work_outline),
                InfoRow('Work location', w.location, icon: Icons.place_outlined),
                InfoRow('Violations on record', '${w.violations}', icon: Icons.warning_amber),
              ]),
            ),
            if (account?.companyIsDemo ?? false) const DemoCompanyNote(),
            const SettingsPanel(),
          ];
        },
      );
}

class DemoCompanyNote extends StatelessWidget {
  const DemoCompanyNote({super.key});
  @override
  Widget build(BuildContext context) => Panel(
        child: Row(children: [
          const DemoTag(),
          const SizedBox(width: 10),
          Expanded(child: Text(tr('Demo company: its people and the events marked DEMO are simulated.'))),
        ]),
      );
}

/// The picture of an alert; tap to zoom.
class EvidencePanel extends StatelessWidget {
  const EvidencePanel(this.alert, {super.key});
  final Alert alert;

  @override
  Widget build(BuildContext context) => Panel(
        padding: 0,
        onTap: alert.snapshotUrl == null
            ? null
            : () => Navigator.push(
                context,
                MaterialPageRoute(
                  builder: (_) => Scaffold(
                    backgroundColor: Colors.black,
                    appBar: AppBar(backgroundColor: Colors.black, foregroundColor: Colors.white),
                    body: InteractiveViewer(
                        maxScale: 5,
                        child: SizedBox.expand(child: EvidenceImage(alert.snapshotUrl, fit: BoxFit.contain))),
                  ),
                )),
        child: Column(children: [
          AspectRatio(aspectRatio: 16 / 9, child: EvidenceImage(alert.snapshotUrl, fit: BoxFit.contain)),
          Padding(
            padding: const EdgeInsets.all(10),
            child: Text(
              tr(alert.simulated
                  ? 'Simulated event with a drawn picture. It is not a real camera detection.'
                  : alert.snapshotUrl == null
                      ? 'No picture was saved for this event'
                      : 'Tap the picture to zoom'),
              textAlign: TextAlign.center,
              style: TextStyle(color: Tones.of(context).muted, fontSize: 12),
            ),
          ),
        ]),
      );
}

class AlertFacts extends StatelessWidget {
  const AlertFacts(this.alert, {super.key, this.description});
  final Alert alert;
  final String? description;

  @override
  Widget build(BuildContext context) => Panel(
        child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Wrap(spacing: 6, runSpacing: 6, children: [
            StatusPill(alert.status),
            Pill(tr('severity_${alert.severity}'), tone: alert.severity == 'high' ? Tone.bad : Tone.warn),
            if (alert.simulated) const DemoTag() else Pill(tr('source_${alert.source}'), tone: Tone.info),
          ]),
          const SizedBox(height: 8),
          Text(tr(alert.violation), style: const TextStyle(fontSize: 20, fontWeight: FontWeight.w800)),
          if (description != null) Text(tr(description!)),
          const SizedBox(height: 6),
          InfoRow('Date', formatDate(alert.at)),
          InfoRow('Time', formatTime(alert.at)),
          InfoRow('Camera', '${alert.cameraName} (${alert.cameraId})'),
          InfoRow('Location', alert.location),
          InfoRow('Department', tr(alert.department ?? '–')),
          if (alert.zone != null) InfoRow('Safety zone', alert.zone),
          if (alert.confidence != null) InfoRow('AI confidence', '${(alert.confidence! * 100).round()}%'),
        ]),
      );
}

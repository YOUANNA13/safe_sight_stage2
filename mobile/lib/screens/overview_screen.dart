import 'package:fl_chart/fl_chart.dart';
import 'package:flutter/material.dart';

import '../api.dart';
import '../l10n.dart';
import '../models.dart';
import '../theme.dart';
import '../widgets.dart';
import 'manager_shell.dart';
import 'shell.dart';

class OverviewScreen extends StatelessWidget {
  const OverviewScreen({super.key});

  @override
  Widget build(BuildContext context) {
    final api = ApiClient.instance;
    final canSeeAlerts = api.account!.can('view_alerts');
    return Loader<List<dynamic>>(
      load: () => Future.wait([
        api.get('/api/company'),
        api.get('/api/statistics'),
        api.get('/api/analytics', {'days': '7'}),
        api.get('/api/activity'),
        if (canSeeAlerts) api.alerts({'limit': '4'}),
      ]),
      builder: (context, data, _) {
        final company = data[0] as Json, stats = data[1] as Json, week = data[2] as Json, activity = data[3] as Json;
        final recent = canSeeAlerts ? data[4] as List<Alert> : const <Alert>[];
        final active = stats['active_alerts'] as int;
        final index = stats['safety_index'] as num?;
        final types = (stats['by_violation'] as Json).entries.where((e) => (e.value as int) > 0).toList();
        return [
          Material(
            color: active == 0 ? const Color(0xFF15803D) : const Color(0xFFB91C1C),
            borderRadius: BorderRadius.circular(16),
            clipBehavior: Clip.antiAlias,
            child: ListTile(
              contentPadding: const EdgeInsets.symmetric(horizontal: 18, vertical: 8),
              leading: Icon(active == 0 ? Icons.verified_user : Icons.warning_rounded, color: Colors.white, size: 36),
              title: Text(active == 0 ? tr('Site is safe') : '${tr('New safety alerts')}: $active',
                  style: const TextStyle(color: Colors.white, fontSize: 19, fontWeight: FontWeight.w800)),
              subtitle: active == 0 || !canSeeAlerts
                  ? null
                  : Text(tr('Tap to view'), style: const TextStyle(color: Colors.white)),
              onTap: canSeeAlerts ? () => ShellScope.of(context).open('Alerts') : null,
            ),
          ),
          const SizedBox(height: 12),
          LayoutBuilder(builder: (context, box) {
            final columns = box.maxWidth > 560 ? 3 : 2;
            final width = (box.maxWidth - 10 * (columns - 1)) / columns;
            Widget tile(IconData icon, Color color, String value, String label) =>
                SizedBox(width: width, child: _Kpi(icon, color, value, label));
            return Wrap(spacing: 10, runSpacing: 10, children: [
              tile(Icons.shield_outlined, const Color(0xFF16A34A),
                  index == null ? '–' : '${(index * 100).round()}%', 'PPE compliance today'),
              tile(Icons.warning_amber, Brand.alerts, '${stats['violations']}', 'Violations today'),
              tile(Icons.groups_outlined, Brand.workers, '${company['workers']}', 'Workers'),
              tile(Icons.videocam_outlined, Brand.cameras, '${company['cameras']}', 'Cameras'),
              tile(Icons.history, Brand.analytics, '${company['total_violations']}', 'Total violations'),
              tile(Icons.crop_free, Brand.orange, '${company['zones']}', 'Safety zones'),
            ]);
          }),
          const SizedBox(height: 12),
          if (canSeeAlerts)
            Panel(
              title: tr('Recent incidents'),
              action:
                  TextButton(onPressed: () => ShellScope.of(context).open('Alerts'), child: Text(tr('View all'))),
              child: recent.isEmpty
                  ? const EmptyState(icon: Icons.verified_user_outlined, title: 'No violations')
                  : Column(children: [
                      for (final a in recent)
                        ListTile(
                          contentPadding: EdgeInsets.zero,
                          leading: Icon(violationStyle(a.violation).$1, color: violationStyle(a.violation).$2),
                          title: Text(tr(a.violation)),
                          subtitle: Text('${a.workerName ?? tr('Worker not identified')} · ${formatWhen(a.at)}'),
                          trailing: a.simulated ? const DemoTag() : StatusPill(a.status),
                          onTap: () => ManagerShell.openAlert(context, a.id),
                        ),
                    ]),
            ),
          Panel(title: tr('Violations, last 7 days'), child: SizedBox(height: 180, child: _WeekChart(week))),
          Panel(
            title: tr('Today by type'),
            child: Column(children: [
              if (types.isEmpty) Text(tr('No violations')),
              for (final e in types) _count(violationStyle(e.key).$1, e.key, e.value as int),
            ]),
          ),
          Panel(
            title: tr('Site activity today'),
            child: Column(children: [
              _count(Icons.local_shipping_outlined, 'mixer_truck', activity['mixer_truck'] as int),
              _count(Icons.directions_car_outlined, 'vehicle_other', activity['vehicle_other'] as int),
              _count(Icons.shopping_cart_outlined, 'wheelbarrow', activity['wheelbarrow'] as int),
            ]),
          ),
        ];
      },
    );
  }

  Widget _count(IconData icon, String label, int n) => Padding(
        padding: const EdgeInsets.symmetric(vertical: 6),
        child: Row(children: [
          Icon(icon, size: 20),
          const SizedBox(width: 12),
          Expanded(child: Text(tr(label))),
          Text('$n', style: const TextStyle(fontWeight: FontWeight.w800)),
        ]),
      );
}

class _Kpi extends StatelessWidget {
  const _Kpi(this.icon, this.color, this.value, this.label);
  final IconData icon;
  final Color color;
  final String value;
  final String label;

  @override
  Widget build(BuildContext context) => Container(
        padding: const EdgeInsets.all(14),
        decoration: BoxDecoration(
          color: Tones.of(context).panel,
          borderRadius: BorderRadius.circular(16),
          border: Border.all(color: Tones.of(context).line),
        ),
        child: Row(children: [
          Container(
            padding: const EdgeInsets.all(8),
            decoration:
                BoxDecoration(color: color.withValues(alpha: 0.13), borderRadius: BorderRadius.circular(11)),
            child: Icon(icon, color: color, size: 22),
          ),
          const SizedBox(width: 10),
          Expanded(
            child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
              Text(value, style: const TextStyle(fontSize: 22, fontWeight: FontWeight.w800)),
              Text(tr(label), style: TextStyle(color: Tones.of(context).muted, fontSize: 12)),
            ]),
          ),
        ]),
      );
}

class _WeekChart extends StatelessWidget {
  const _WeekChart(this.week);
  final Json week;

  @override
  Widget build(BuildContext context) {
    final days = [for (final d in week['days'] as List) DateTime.parse(d as String)];
    final counts = (week['violationsByDay'] as List).cast<int>();
    const hidden = AxisTitles(sideTitles: SideTitles(showTitles: false));
    return BarChart(BarChartData(
      maxY: counts.fold(0, (a, b) => a > b ? a : b) + 2,
      gridData: const FlGridData(show: false),
      borderData: FlBorderData(show: false),
      barTouchData: BarTouchData(
        enabled: false,
        touchTooltipData: BarTouchTooltipData(
          getTooltipColor: (_) => Colors.transparent,
          tooltipPadding: EdgeInsets.zero,
          tooltipMargin: 2,
          getTooltipItem: (_, _, rod, _) => BarTooltipItem('${rod.toY.toInt()}',
              TextStyle(color: Theme.of(context).colorScheme.onSurface, fontWeight: FontWeight.w700)),
        ),
      ),
      titlesData: FlTitlesData(
        topTitles: hidden,
        rightTitles: hidden,
        leftTitles: hidden,
        bottomTitles: AxisTitles(
          sideTitles: SideTitles(
            showTitles: true,
            reservedSize: 26,
            getTitlesWidget: (v, meta) => SideTitleWidget(
                meta: meta, child: Text(formatWeekday(days[v.toInt()]), style: const TextStyle(fontSize: 11))),
          ),
        ),
      ),
      barGroups: [
        for (var i = 0; i < days.length; i++)
          BarChartGroupData(x: i, showingTooltipIndicators: [0], barRods: [
            BarChartRodData(
              toY: counts[i].toDouble(),
              width: 22,
              color: i == days.length - 1 ? Brand.analytics : Brand.analytics.withValues(alpha: 0.45),
              borderRadius: const BorderRadius.vertical(top: Radius.circular(4)),
            ),
          ]),
      ],
    ));
  }
}

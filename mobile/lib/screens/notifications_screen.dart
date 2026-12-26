import 'package:flutter/material.dart';

import '../api.dart';
import '../l10n.dart';
import '../models.dart';
import '../theme.dart';
import '../widgets.dart';

class NotificationsScreen extends StatefulWidget {
  const NotificationsScreen({super.key, required this.openAlert});
  final void Function(BuildContext context, String alertId) openAlert;

  @override
  State<NotificationsScreen> createState() => _NotificationsScreenState();
}

class _NotificationsScreenState extends State<NotificationsScreen> {
  final api = ApiClient.instance;
  final _loader = GlobalKey<LoaderState<List<AppNotification>>>();
  String? _category;

  static const _categories = {'ppe': 'PPE', 'zone': 'Zones', 'barrier': 'Barriers'};

  @override
  Widget build(BuildContext context) => Scaffold(
        appBar: AppBar(title: Text(tr('Notifications')), actions: [
          TextButton(
            onPressed: () async {
              await attempt(context, api.markAllRead);
              _loader.currentState?.reload();
            },
            child: Text(tr('Mark all read')),
          ),
        ]),
        body: Loader<List<AppNotification>>(
          key: _loader,
          load: api.loadNotifications,
          builder: (context, all, reload) {
            final shown = all.where((n) => _category == null || n.category == _category).toList();
            return [
              Wrap(spacing: 8, children: [
                for (final c in [null, ..._categories.keys])
                  ChoiceChip(
                    label: Text(tr(c == null ? 'All' : _categories[c]!)),
                    selected: _category == c,
                    onSelected: (_) => setState(() => _category = c),
                  ),
              ]),
              const SizedBox(height: 10),
              Text(tr('In-app notifications: they arrive while the app is running.'),
                  style: TextStyle(color: Tones.of(context).muted, fontSize: 12)),
              const SizedBox(height: 10),
              if (shown.isEmpty) const EmptyState(icon: Icons.notifications_none, title: 'No notifications yet'),
              for (final n in shown) _card(context, n, reload),
            ];
          },
        ),
      );

  Widget _card(BuildContext context, AppNotification n, Future<void> Function() reload) {
    final (icon, color) = violationStyle(n.violation);
    return Panel(
      accent: n.read ? null : color,
      onTap: () async {
        await attempt(context, () => api.markRead(n));
        reload();
        if (n.alertId != null && context.mounted) widget.openAlert(context, n.alertId!);
      },
      child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
        Icon(icon, color: color),
        const SizedBox(width: 12),
        Expanded(
          child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
            Text(tr(n.title), style: TextStyle(fontWeight: n.read ? FontWeight.w500 : FontWeight.w800)),
            const SizedBox(height: 3),
            Text(notificationText(n)),
            const SizedBox(height: 6),
            Wrap(spacing: 6, runSpacing: 4, crossAxisAlignment: WrapCrossAlignment.center, children: [
              Text(formatWhen(n.at), style: TextStyle(color: Tones.of(context).muted, fontSize: 12)),
              Pill(tr(_categories[n.category] ?? n.category)),
              if (!n.read) Pill(tr('Unread'), tone: Tone.info),
              if (n.simulated) const DemoTag(),
            ]),
          ]),
        ),
      ]),
    );
  }
}

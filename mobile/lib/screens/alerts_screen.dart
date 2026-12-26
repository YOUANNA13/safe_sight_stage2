import 'package:flutter/material.dart';

import '../api.dart';
import '../l10n.dart';
import '../models.dart';
import '../theme.dart';
import '../widgets.dart';
import 'manager_shell.dart';
import 'worker_shell.dart' show AlertFacts, EvidencePanel;
import 'workers_screen.dart';

const alertStatuses = ['new', 'acknowledged', 'investigating', 'resolved'];
const violationTypes = ['no_helmet', 'no_vest', 'no_helmet_no_vest', 'restricted_zone', 'danger_zone', 'chain_open'];

class AlertsScreen extends StatefulWidget {
  const AlertsScreen({super.key});

  @override
  State<AlertsScreen> createState() => _AlertsScreenState();
}

class _AlertsScreenState extends State<AlertsScreen> {
  final _loader = GlobalKey<LoaderState<List<Alert>>>();
  Map<String, String> _filters = {};
  int _limit = 50;

  void _apply(Map<String, String> filters) {
    setState(() {
      _filters = filters;
      _limit = 50;
    });
    _loader.currentState?.reload();
  }

  Future<void> _openFilters() async {
    final options = await attempt(context, () async {
      final api = ApiClient.instance;
      return (await Future.wait([api.get('/api/company'), api.get('/api/cameras'), api.workers()]));
    });
    if (options == null || !mounted) return;
    final chosen = await showModalBottomSheet<Map<String, String>>(
      context: context,
      isScrollControlled: true,
      showDragHandle: true,
      builder: (_) => _FilterSheet(
        filters: _filters,
        company: options[0] as Json,
        cameras: (options[1] as List).cast<Json>(),
        workers: options[2] as List<Worker>,
      ),
    );
    if (chosen != null) _apply(chosen);
  }

  @override
  Widget build(BuildContext context) => Column(children: [
        SizedBox(
          height: 60,
          child: ListView(
            scrollDirection: Axis.horizontal,
            padding: const EdgeInsets.fromLTRB(16, 10, 16, 6),
            children: [
              ActionChip(
                avatar: const Icon(Icons.tune, size: 18),
                label: Text('${tr('Filters')}${_filters.isEmpty ? '' : ' (${_filters.length})'}'),
                onPressed: _openFilters,
              ),
              const SizedBox(width: 8),
              for (final s in [null, ...alertStatuses]) ...[
                ChoiceChip(
                  label: Text(tr(s == null ? 'All' : 'status_$s')),
                  selected: _filters['status'] == s,
                  onSelected: (_) => _apply({..._filters}
                    ..remove('status')
                    ..addAll({'status': ?s})),
                ),
                const SizedBox(width: 8),
              ],
            ],
          ),
        ),
        Expanded(
          child: Loader<List<Alert>>(
            key: _loader,
            padding: const EdgeInsets.fromLTRB(16, 6, 16, 16),
            load: () => ApiClient.instance.alerts({..._filters, 'limit': '$_limit'}),
            builder: (context, alerts, reload) => [
              if (alerts.isEmpty)
                EmptyState(
                  icon: Icons.verified_user_outlined,
                  title: _filters.isEmpty ? 'No violations' : 'Nothing matches these filters',
                ),
              for (final a in alerts) AlertCard(a, onTap: () => ManagerShell.openAlert(context, a.id)),
              if (alerts.length == _limit)
                OutlinedButton(
                  onPressed: () {
                    _limit += 50;
                    reload();
                  },
                  child: Text(tr('Show more')),
                ),
            ],
          ),
        ),
      ]);
}

class _FilterSheet extends StatefulWidget {
  const _FilterSheet({required this.filters, required this.company, required this.cameras, required this.workers});
  final Map<String, String> filters;
  final Json company;
  final List<Json> cameras;
  final List<Worker> workers;

  @override
  State<_FilterSheet> createState() => _FilterSheetState();
}

class _FilterSheetState extends State<_FilterSheet> {
  late final Map<String, String> f = {...widget.filters};

  void _set(String key, String? value) => setState(() => value == null ? f.remove(key) : f[key] = value);

  Widget _pick(String label, String key, Map<String, String> options) => Padding(
        padding: const EdgeInsets.only(bottom: 12),
        child: DropdownButtonFormField<String?>(
          initialValue: options.containsKey(f[key]) ? f[key] : null,
          isExpanded: true,
          decoration: InputDecoration(labelText: tr(label), isDense: true),
          items: [
            DropdownMenuItem(value: null, child: Text(tr('All'))),
            for (final e in options.entries) DropdownMenuItem(value: e.key, child: Text(e.value)),
          ],
          onChanged: (v) => _set(key, v),
        ),
      );

  Future<void> _dates() async {
    final now = DateTime.now();
    final range = await showDateRangePicker(
      context: context,
      firstDate: DateTime(now.year - 2),
      lastDate: now,
      initialDateRange: f['from'] == null
          ? null
          : DateTimeRange(start: DateTime.parse(f['from']!), end: DateTime.parse(f['to']!)),
    );
    if (range == null) return;
    String day(DateTime d) => d.toIso8601String().substring(0, 10);
    setState(() => f.addAll({'from': day(range.start), 'to': day(range.end)}));
  }

  @override
  Widget build(BuildContext context) {
    final hours = {for (var h = 0; h < 24; h++) '$h': '${'$h'.padLeft(2, '0')}:00'};
    final lastHours = {for (var h = 0; h < 24; h++) '$h': '${'$h'.padLeft(2, '0')}:59'};
    final locations = {for (final c in widget.cameras) if (c['location'] != null) c['location'] as String};
    return SafeArea(
      child: Padding(
        padding: EdgeInsets.fromLTRB(16, 0, 16, 16 + MediaQuery.viewInsetsOf(context).bottom),
        child: SingleChildScrollView(
          child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            Text(tr('Filters'), style: const TextStyle(fontSize: 19, fontWeight: FontWeight.w800)),
            const SizedBox(height: 12),
            OutlinedButton.icon(
              onPressed: _dates,
              icon: const Icon(Icons.date_range),
              label: Text(f['from'] == null ? tr('Any date') : '${f['from']}  –  ${f['to']}'),
            ),
            const SizedBox(height: 12),
            Row(children: [
              Expanded(child: _pick('From time', 'hour_from', hours)),
              const SizedBox(width: 10),
              Expanded(child: _pick('To time', 'hour_to', lastHours)),
            ]),
            _pick('Worker', 'worker_id', {for (final w in widget.workers) '${w.id}': '${w.name} · #${w.employeeId}'}),
            _pick('Violation type', 'violation', {for (final v in violationTypes) v: tr(v)}),
            _pick('Camera', 'camera', {for (final c in widget.cameras) c['id'] as String: c['name'] as String}),
            _pick('Location', 'location', {for (final l in locations) l: l}),
            _pick('Department', 'department',
                {for (final d in widget.company['departments'] as List) d['name'] as String: tr(d['name'] as String)}),
            _pick('Status', 'status', {for (final s in alertStatuses) s: tr('status_$s')}),
            _pick('Source', 'source', {for (final s in ['ai', 'manual', 'demo']) s: tr('source_$s')}),
            Row(children: [
              Expanded(
                  child: OutlinedButton(
                      onPressed: () => Navigator.pop(context, <String, String>{}), child: Text(tr('Clear')))),
              const SizedBox(width: 10),
              Expanded(child: FilledButton(onPressed: () => Navigator.pop(context, f), child: Text(tr('Apply')))),
            ]),
          ]),
        ),
      ),
    );
  }
}

class AlertScreen extends StatefulWidget {
  const AlertScreen(this.id, {super.key});
  final String id;

  @override
  State<AlertScreen> createState() => _AlertScreenState();
}

class _AlertScreenState extends State<AlertScreen> {
  final api = ApiClient.instance;
  bool _busy = false;

  Future<void> _run(Future<Object?> Function() action, [String? done]) async {
    setState(() => _busy = true);
    final result = await attempt(context, action);
    if (!mounted) return;
    setState(() => _busy = false);
    if (result != null && done != null) showMessage(context, tr(done));
  }

  Future<void> _assign(Alert a) async {
    final choice = await showModalBottomSheet<WorkerChoice>(
      context: context,
      isScrollControlled: true,
      showDragHandle: true,
      builder: (_) => WorkerPicker(currentId: a.workerId, allowNone: a.workerId != null),
    );
    if (choice == null) return;
    await _run(() => api.assign(a.id, choice.id),
        choice.id == null ? 'Worker removed from this violation' : 'Saved in the worker\'s record and notifications');
  }

  Future<void> _note(Alert a) async {
    final text = TextEditingController(text: a.note);
    final note = await showDialog<String>(
      context: context,
      builder: (context) => AlertDialog(
        title: Text(tr('Note')),
        content: TextField(controller: text, maxLines: 4, maxLength: 1000, autofocus: true),
        actions: [
          TextButton(onPressed: () => Navigator.pop(context), child: Text(tr('Cancel'))),
          FilledButton(onPressed: () => Navigator.pop(context, text.text.trim()), child: Text(tr('Save'))),
        ],
      ),
    );
    if (note != null) await _run(() => api.setStatus(a.id, a.status, note: note));
  }

  @override
  Widget build(BuildContext context) => Scaffold(
        appBar: AppBar(title: Text(tr('Alert details'))),
        body: Loader<Alert>(
          load: () => api.alert(widget.id),
          builder: (context, a, _) {
            final canManage = api.account?.can('manage_alerts') ?? false;
            return [
              EvidencePanel(a),
              AlertFacts(a),
              Panel(
                title: tr('Worker'),
                action: canManage && a.violation != 'chain_open'
                    ? TextButton(
                        onPressed: _busy ? null : () => _assign(a),
                        child: Text(tr(a.workerId == null ? 'Identify' : 'Change')))
                    : null,
                child: a.workerId == null
                    ? Text(tr('The cameras cannot recognise people. Look at the picture and choose who it is.'))
                    : Column(children: [
                        InfoRow('Worker name', a.workerName),
                        InfoRow('Worker ID', a.employeeId),
                      ]),
              ),
              Panel(
                title: tr('Status'),
                child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                  Wrap(spacing: 8, runSpacing: 4, children: [
                    for (final s in alertStatuses)
                      ChoiceChip(
                        label: Text(tr('status_$s')),
                        selected: a.status == s,
                        onSelected:
                            _busy || !canManage || a.status == s ? null : (_) => _run(() => api.setStatus(a.id, s)),
                      ),
                  ]),
                  if (a.statusBy != null)
                    Padding(
                      padding: const EdgeInsets.only(top: 8),
                      child: Text('${tr('Updated by')} ${a.statusBy} · ${formatWhen(a.statusAt!)}',
                          style: TextStyle(color: Tones.of(context).muted, fontSize: 13)),
                    ),
                  if (a.note?.isNotEmpty ?? false) Padding(padding: const EdgeInsets.only(top: 8), child: Text(a.note!)),
                  if (canManage)
                    TextButton.icon(
                      onPressed: _busy ? null : () => _note(a),
                      icon: const Icon(Icons.edit_note),
                      label: Text(tr('Note')),
                    ),
                ]),
              ),
            ];
          },
        ),
      );
}

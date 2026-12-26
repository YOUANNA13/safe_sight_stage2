import 'package:flutter/material.dart';

import '../api.dart';
import '../l10n.dart';
import '../models.dart';
import '../theme.dart';
import '../widgets.dart';
import 'manager_shell.dart';
import 'workers_screen.dart';

bool get _canEdit => ApiClient.instance.account?.can('manage_company') ?? false;

// ---------------------------------------------------------------- zones

const zoneKinds = ['restricted', 'machinery', 'electrical', 'authorized_only', 'special_ppe'];

class ZonesScreen extends StatefulWidget {
  const ZonesScreen({super.key});

  @override
  State<ZonesScreen> createState() => _ZonesScreenState();
}

class _ZonesScreenState extends State<ZonesScreen> {
  final _loader = GlobalKey<LoaderState<List<Json>>>();

  Future<void> _edit([Json? zone]) async {
    final cameras = await attempt(context, () => ApiClient.instance.get('/api/cameras'));
    if (cameras == null || !mounted) return;
    await Navigator.push(
        context, MaterialPageRoute(builder: (_) => _ZoneEditor(cameras: (cameras as List).cast<Json>(), zone: zone)));
    _loader.currentState?.reload();
  }

  @override
  Widget build(BuildContext context) => Scaffold(
        appBar: AppBar(title: Text(tr('Safety zones'))),
        floatingActionButton: _canEdit
            ? FloatingActionButton.extended(
                onPressed: _edit, icon: const Icon(Icons.add), label: Text(tr('Add zone')))
            : null,
        body: Loader<List<Json>>(
          key: _loader,
          padding: const EdgeInsets.fromLTRB(16, 16, 16, 90),
          load: () async => (await ApiClient.instance.get('/api/zones') as List).cast<Json>(),
          builder: (context, zones, _) => [
            Panel(
              child: Text(tr(
                  'The server raises an alert when the camera tracks a person standing inside a zone. It cannot tell who is authorised, so every entry is reported.')),
            ),
            for (final z in zones)
              Panel(
                title: z['name'] as String,
                action: !(z['active'] as bool)
                    ? Pill(tr('Turned off'))
                    : z['safe'] as bool
                        ? Pill(tr('Safe'), tone: Tone.ok, icon: Icons.check)
                        : Pill('${tr('Unsafe')} · ${z['open_alerts']}', tone: Tone.bad, icon: Icons.warning_amber),
                onTap: _canEdit ? () => _edit(z) : null,
                child: Column(children: [
                  InfoRow('Type', tr('zone_${z['kind']}')),
                  InfoRow('Camera', '${z['camera_name']} (${z['camera_id']})'),
                  InfoRow('Location', z['location'] as String?),
                ]),
              ),
          ],
        ),
      );
}

class _ZoneEditor extends StatefulWidget {
  const _ZoneEditor({required this.cameras, this.zone});
  final List<Json> cameras;
  final Json? zone;

  @override
  State<_ZoneEditor> createState() => _ZoneEditorState();
}

class _ZoneEditorState extends State<_ZoneEditor> {
  late final _name = TextEditingController(text: widget.zone?['name'] as String?);
  late String? _camera = (widget.zone?['camera_id'] ?? widget.cameras.firstOrNull?['id']) as String?;
  late String _kind = widget.zone?['kind'] as String? ?? 'restricted';
  late bool _active = widget.zone?['active'] as bool? ?? true;
  late List<Offset> _points = [
    for (final p in widget.zone?['polygon'] as List? ?? []) Offset((p[0] as num).toDouble(), (p[1] as num).toDouble()),
  ];

  @override
  void dispose() {
    _name.dispose();
    super.dispose();
  }

  Future<void> _save() async {
    if (_name.text.trim().isEmpty || _camera == null || _points.length < 3) {
      return showMessage(context, tr('Enter a name and tap at least 3 corners on the picture'));
    }
    final saved = await attempt(
        context,
        () => ApiClient.instance.send(widget.zone == null ? 'POST' : 'PUT',
                widget.zone == null ? '/api/zones' : '/api/zones/${widget.zone!['id']}', {
              'camera_id': _camera,
              'name': _name.text.trim(),
              'kind': _kind,
              'active': _active,
              'polygon': [
                for (final p in _points) [p.dx, p.dy]
              ],
            }));
    if (saved != null && mounted) Navigator.pop(context);
  }

  @override
  Widget build(BuildContext context) {
    final camera = widget.cameras.where((c) => c['id'] == _camera).firstOrNull;
    return Scaffold(
      appBar: AppBar(title: Text(tr(widget.zone == null ? 'Add zone' : 'Edit zone'))),
      body: ListView(padding: const EdgeInsets.all(16), children: [
        TextField(controller: _name, decoration: InputDecoration(labelText: tr('Zone name'))),
        const SizedBox(height: 12),
        DropdownButtonFormField<String>(
          initialValue: _camera,
          decoration: InputDecoration(labelText: tr('Camera')),
          items: [
            for (final c in widget.cameras)
              DropdownMenuItem(value: c['id'] as String, child: Text(c['name'] as String)),
          ],
          onChanged: (v) => setState(() => _camera = v),
        ),
        const SizedBox(height: 12),
        DropdownButtonFormField<String>(
          initialValue: _kind,
          decoration: InputDecoration(labelText: tr('Type')),
          items: [for (final k in zoneKinds) DropdownMenuItem(value: k, child: Text(tr('zone_$k')))],
          onChanged: (v) => _kind = v!,
        ),
        SwitchListTile(
          contentPadding: EdgeInsets.zero,
          title: Text(tr('Zone is active')),
          value: _active,
          onChanged: (v) => setState(() => _active = v),
        ),
        Row(children: [
          Expanded(child: Text(tr('Tap the corners of the zone on the picture'))),
          TextButton(onPressed: () => setState(() => _points = []), child: Text(tr('Clear'))),
        ]),
        ClipRRect(
          borderRadius: BorderRadius.circular(12),
          child: AspectRatio(
            aspectRatio: 16 / 9,
            // Positions are fractions of the picture, so they stay left-to-right in Arabic too.
            child: LayoutBuilder(
              builder: (context, box) => GestureDetector(
                onTapUp: (d) => setState(() => _points = [
                      ..._points,
                      Offset((d.localPosition.dx / box.maxWidth).clamp(0, 1),
                          (d.localPosition.dy / box.maxHeight).clamp(0, 1)),
                    ]),
                child: Stack(fit: StackFit.expand, children: [
                  EvidenceImage(camera?['last_snapshot_url'] as String?, fit: BoxFit.fill),
                  CustomPaint(painter: _ZonePainter(_points)),
                ]),
              ),
            ),
          ),
        ),
        const SizedBox(height: 20),
        FilledButton(onPressed: _save, child: Text(tr('Save'))),
      ]),
    );
  }
}

class _ZonePainter extends CustomPainter {
  _ZonePainter(this.points);
  final List<Offset> points;

  @override
  void paint(Canvas canvas, Size size) {
    if (points.isEmpty) return;
    final at = [for (final p in points) Offset(p.dx * size.width, p.dy * size.height)];
    final shape = Path()..addPolygon(at, true);
    canvas.drawPath(shape, Paint()..color = Brand.alerts.withValues(alpha: 0.28));
    canvas.drawPath(
        shape,
        Paint()
          ..color = Brand.alerts
          ..style = PaintingStyle.stroke
          ..strokeWidth = 3);
    for (final p in at) {
      canvas.drawCircle(p, 6, Paint()..color = Brand.yellow);
    }
  }

  @override
  bool shouldRepaint(_ZonePainter old) => old.points != points;
}

// ---------------------------------------------------------------- job roles

class JobRolesScreen extends StatefulWidget {
  const JobRolesScreen({super.key});

  @override
  State<JobRolesScreen> createState() => _JobRolesScreenState();
}

class _JobRolesScreenState extends State<JobRolesScreen> {
  final _loader = GlobalKey<LoaderState<Json>>();

  Future<void> _edit(List<Json> items, [Json? role]) async {
    final body = await showDialog<Json>(context: context, builder: (_) => _JobRoleDialog(items: items, role: role));
    if (body == null || !mounted) return;
    await attempt(
        context,
        () => ApiClient.instance
            .send(role == null ? 'POST' : 'PUT', '/api/job-roles${role == null ? '' : '/${role['id']}'}', body));
    _loader.currentState?.reload();
  }

  @override
  Widget build(BuildContext context) => Scaffold(
        appBar: AppBar(title: Text(tr('Job roles and equipment'))),
        body: Loader<Json>(
          key: _loader,
          load: () async => await ApiClient.instance.get('/api/company') as Json,
          builder: (context, company, _) {
            final items = (company['ppe_items'] as List).cast<Json>();
            return [
              for (final r in (company['job_roles'] as List).cast<Json>())
                Panel(
                  title: tr(r['title'] as String),
                  action: _canEdit
                      ? TextButton(onPressed: () => _edit(items, r), child: Text(tr('Edit')))
                      : null,
                  child: Wrap(spacing: 6, runSpacing: 6, children: [
                    for (final p in r['ppe'] as List) Pill(tr(p as String), tone: Tone.info),
                  ]),
                ),
              if (_canEdit)
                OutlinedButton.icon(
                    onPressed: () => _edit(items), icon: const Icon(Icons.add), label: Text(tr('Add job role'))),
            ];
          },
        ),
      );
}

class _JobRoleDialog extends StatefulWidget {
  const _JobRoleDialog({required this.items, this.role});
  final List<Json> items;
  final Json? role;

  @override
  State<_JobRoleDialog> createState() => _JobRoleDialogState();
}

class _JobRoleDialogState extends State<_JobRoleDialog> {
  late final _title = TextEditingController(text: widget.role?['title'] as String?);
  late final Set<String> _ppe = {...(widget.role?['ppe'] as List? ?? []).cast<String>()};

  @override
  void dispose() {
    _title.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => AlertDialog(
        title: Text(tr('Required safety equipment')),
        content: SingleChildScrollView(
          child: Column(mainAxisSize: MainAxisSize.min, children: [
            TextField(controller: _title, decoration: InputDecoration(labelText: tr('Job title'))),
            for (final i in widget.items)
              CheckboxListTile(
                contentPadding: EdgeInsets.zero,
                title: Text(tr(i['item'] as String)),
                subtitle: i['ai'] as bool ? null : Text(tr('Not checked by AI')),
                value: _ppe.contains(i['item']),
                onChanged: (v) => setState(() => v! ? _ppe.add(i['item'] as String) : _ppe.remove(i['item'])),
              ),
          ]),
        ),
        actions: [
          TextButton(onPressed: () => Navigator.pop(context), child: Text(tr('Cancel'))),
          FilledButton(
            onPressed: () {
              if (_title.text.trim().isEmpty) return;
              Navigator.pop(context, {'title': _title.text.trim(), 'ppe': _ppe.toList()});
            },
            child: Text(tr('Save')),
          ),
        ],
      );
}

// ---------------------------------------------------------------- demo scenarios

class ScenarioScreen extends StatefulWidget {
  const ScenarioScreen({super.key});

  @override
  State<ScenarioScreen> createState() => _ScenarioScreenState();
}

class _ScenarioScreenState extends State<ScenarioScreen> {
  static const _scenarios = {
    'missing_helmet': 'no_helmet',
    'missing_vest': 'no_vest',
    'restricted_zone': 'restricted_zone',
    'danger_zone': 'danger_zone',
    'open_chain': 'chain_open',
  };
  Worker? _worker;
  bool _busy = false;

  Future<void> _run(String scenario) async {
    setState(() => _busy = true);
    final made = await attempt(context,
        () => ApiClient.instance.send('POST', '/api/demo/scenarios', {'scenario': scenario, 'worker_id': _worker?.id}));
    if (!mounted) return;
    setState(() => _busy = false);
    if (made != null) ManagerShell.openAlert(context, (made as Json)['alert_id'] as String);
  }

  @override
  Widget build(BuildContext context) => Scaffold(
        appBar: AppBar(title: Text(tr('Run a demo scenario'))),
        body: ListView(padding: const EdgeInsets.all(16), children: [
          Panel(
            child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
              const DemoTag(),
              const SizedBox(height: 8),
              Text(tr(
                  'These events are simulated. No camera or AI is used, the picture is a drawing, and everything stays marked DEMO.')),
            ]),
          ),
          Panel(
            title: tr('Worker'),
            action: TextButton(
              child: Text(tr(_worker == null ? 'Choose' : 'Change')),
              onPressed: () async {
                final choice = await showModalBottomSheet<WorkerChoice>(
                  context: context,
                  isScrollControlled: true,
                  showDragHandle: true,
                  builder: (_) => WorkerPicker(currentId: _worker?.id),
                );
                if (choice == null || !context.mounted) return;
                final w = await attempt(context, () => ApiClient.instance.get('/api/workers/${choice.id}'));
                if (w != null && mounted) setState(() => _worker = Worker.fromJson(w as Json));
              },
            ),
            child: Text(_worker == null
                ? tr('Nobody chosen: the alert will say the worker is not identified.')
                : '${_worker!.name} · #${_worker!.employeeId}'),
          ),
          for (final s in _scenarios.entries)
            Panel(
              padding: 4,
              onTap: _busy ? null : () => _run(s.key),
              child: ListTile(
                leading: Icon(violationStyle(s.value).$1, color: violationStyle(s.value).$2),
                title: Text(tr(s.value), style: const TextStyle(fontWeight: FontWeight.w700)),
                trailing: const Icon(Icons.play_arrow),
              ),
            ),
        ]),
      );
}

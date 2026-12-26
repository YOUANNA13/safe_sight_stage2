import 'package:flutter/material.dart';

import '../api.dart';
import '../l10n.dart';
import '../models.dart';
import '../theme.dart';
import '../widgets.dart';
import 'manager_shell.dart';
import 'worker_shell.dart' show PpePanel;

class WorkersScreen extends StatefulWidget {
  const WorkersScreen({super.key});

  @override
  State<WorkersScreen> createState() => _WorkersScreenState();
}

class _WorkersScreenState extends State<WorkersScreen> {
  String _query = '';

  @override
  Widget build(BuildContext context) {
    final api = ApiClient.instance;
    return Loader<List<Worker>>(
      load: api.workers,
      builder: (context, workers, reload) => [
        Row(children: [
          Expanded(child: _SearchField(onChanged: (v) => setState(() => _query = v))),
          if (api.account?.can('manage_workers') ?? false) ...[
            const SizedBox(width: 10),
            FilledButton.icon(
              onPressed: () async {
                if (await addWorker(context) != null) reload();
              },
              icon: const Icon(Icons.person_add_alt),
              label: Text(tr('Add')),
            ),
          ],
        ]),
        const SizedBox(height: 12),
        for (final w in workers.where((w) => _matches(w, _query)))
          Panel(
            padding: 4,
            onTap: () => Navigator.push(context, MaterialPageRoute(builder: (_) => WorkerScreen(w.id))),
            child: WorkerTile(w),
          ),
      ],
    );
  }
}

bool _matches(Worker w, String query) {
  final q = query.trim().toLowerCase();
  return q.isEmpty || w.name.toLowerCase().contains(q) || w.employeeId.toLowerCase().contains(q);
}

class _SearchField extends StatelessWidget {
  const _SearchField({required this.onChanged});
  final ValueChanged<String> onChanged;
  @override
  Widget build(BuildContext context) => TextField(
        onChanged: onChanged,
        decoration: InputDecoration(
            prefixIcon: const Icon(Icons.search), hintText: tr('Search by name or ID'), isDense: true),
      );
}

class WorkerTile extends StatelessWidget {
  const WorkerTile(this.worker, {super.key, this.onTap, this.selected = false});
  final Worker worker;
  final VoidCallback? onTap;
  final bool selected;

  @override
  Widget build(BuildContext context) => ListTile(
        onTap: onTap,
        leading: CircleAvatar(
          backgroundColor: Brand.workers.withValues(alpha: 0.14),
          foregroundColor: Brand.workers,
          child: Text(worker.name[0], style: const TextStyle(fontWeight: FontWeight.w800)),
        ),
        title: Text(worker.name, style: const TextStyle(fontWeight: FontWeight.w700)),
        subtitle: Text('#${worker.employeeId} · ${tr(worker.jobTitle ?? '')}\n${tr(worker.department ?? '')}'),
        trailing: selected
            ? const Icon(Icons.check_circle, color: Color(0xFF16A34A))
            : worker.disabled
                ? Pill(tr('Turned off'))
                : Pill('${worker.openViolations} ${tr('open')}', tone: worker.openViolations > 0 ? Tone.bad : Tone.ok),
      );
}

class WorkerScreen extends StatelessWidget {
  const WorkerScreen(this.id, {super.key});
  final int id;

  @override
  Widget build(BuildContext context) {
    final api = ApiClient.instance;
    final account = api.account!;
    return Scaffold(
      appBar: AppBar(title: Text(tr('Worker'))),
      body: Loader<(Worker, List<Alert>)>(
        load: () async => (
          Worker.fromJson(await api.get('/api/workers/$id') as Json),
          account.can('view_alerts') ? await api.alerts({'worker_id': '$id', 'limit': '100'}) : <Alert>[],
        ),
        builder: (context, data, reload) {
          final (w, alerts) = data;
          return [
            Panel(
              title: w.name,
              action: w.disabled ? Pill(tr('Turned off')) : null,
              child: Column(children: [
                InfoRow('Employee ID', w.employeeId),
                InfoRow('Department', tr(w.department ?? '–')),
                InfoRow('Job title', tr(w.jobTitle ?? '–')),
                InfoRow('Work location', w.location),
                InfoRow('Violations on record', '${w.violations}'),
              ]),
            ),
            PpePanel(w.ppe),
            if (account.can('manage_workers'))
              Panel(
                title: tr('Account'),
                child: Wrap(spacing: 10, runSpacing: 10, children: [
                  OutlinedButton.icon(
                    icon: const Icon(Icons.key_outlined),
                    label: Text(tr('Temporary password')),
                    onPressed: () async {
                      if (!await confirm(context, 'Make a new temporary password? The current one will stop working.')) {
                        return;
                      }
                      if (!context.mounted) return;
                      final r = await attempt(context, () => api.send('POST', '/api/workers/$id/temporary-password'));
                      if (r != null && context.mounted) {
                        await showTemporaryPassword(
                            context, '${w.name} · #${w.employeeId}', (r as Json)['temporary_password'] as String);
                      }
                    },
                  ),
                  OutlinedButton.icon(
                    icon: Icon(w.disabled ? Icons.lock_open : Icons.block),
                    label: Text(tr(w.disabled ? 'Turn on' : 'Turn off')),
                    onPressed: () async {
                      if (!w.disabled &&
                          !await confirm(context, 'Turn off this account? The person is signed out at once.')) {
                        return;
                      }
                      if (!context.mounted) return;
                      await attempt(context, () => api.send('PATCH', '/api/workers/$id', {'disabled': !w.disabled}));
                      reload();
                    },
                  ),
                ]),
              ),
            for (final a in alerts)
              AlertCard(a, showWorker: false, onTap: () => ManagerShell.openAlert(context, a.id)),
          ];
        },
      ),
    );
  }
}

Future<bool> confirm(BuildContext context, String question) async =>
    await showDialog<bool>(
      context: context,
      builder: (context) => AlertDialog(
        content: Text(tr(question)),
        actions: [
          TextButton(onPressed: () => Navigator.pop(context, false), child: Text(tr('Cancel'))),
          FilledButton(onPressed: () => Navigator.pop(context, true), child: Text(tr('Continue'))),
        ],
      ),
    ) ??
    false;

/// Result of the picker: a worker, or a null id for "nobody".
class WorkerChoice {
  const WorkerChoice(this.id);
  final int? id;
}

class WorkerPicker extends StatefulWidget {
  const WorkerPicker({super.key, this.currentId, this.allowNone = false});
  final int? currentId;
  final bool allowNone;

  @override
  State<WorkerPicker> createState() => _WorkerPickerState();
}

class _WorkerPickerState extends State<WorkerPicker> {
  final api = ApiClient.instance;
  String _query = '';

  @override
  Widget build(BuildContext context) => SizedBox(
        height: MediaQuery.sizeOf(context).height * 0.75,
        child: Loader<List<Worker>>(
          load: api.workers,
          padding: const EdgeInsets.fromLTRB(16, 0, 16, 16),
          builder: (context, workers, _) => [
            Text(tr('Who is in the picture?'), style: const TextStyle(fontSize: 18, fontWeight: FontWeight.w800)),
            const SizedBox(height: 10),
            _SearchField(onChanged: (v) => setState(() => _query = v)),
            for (final w in workers.where((w) => !w.disabled && _matches(w, _query)))
              WorkerTile(w,
                  selected: w.id == widget.currentId, onTap: () => Navigator.pop(context, WorkerChoice(w.id))),
            if (api.account?.can('manage_workers') ?? false)
              ListTile(
                leading: const CircleAvatar(child: Icon(Icons.person_add_alt)),
                title: Text(tr('Add new worker')),
                onTap: () async {
                  final id = await addWorker(context);
                  if (id != null && context.mounted) Navigator.pop(context, WorkerChoice(id));
                },
              ),
            if (widget.allowNone)
              ListTile(
                leading: const CircleAvatar(child: Icon(Icons.person_remove_alt_1)),
                title: Text(tr('Remove worker from this violation')),
                onTap: () => Navigator.pop(context, const WorkerChoice(null)),
              ),
          ],
        ),
      );
}

/// Adds a worker and shows the temporary password once. Returns the new worker's id.
Future<int?> addWorker(BuildContext context) async {
  final company = await attempt(context, () => ApiClient.instance.get('/api/company'));
  if (company == null || !context.mounted) return null;
  final made = await showDialog<Json>(context: context, builder: (_) => _AddWorker(company as Json));
  if (made == null) return null;
  final w = made['worker'] as Json;
  if (context.mounted) {
    await showTemporaryPassword(context, '${w['name']} · #${w['employee_id']}', made['temporary_password'] as String);
  }
  return w['id'] as int;
}

class _AddWorker extends StatefulWidget {
  const _AddWorker(this.company);
  final Json company;

  @override
  State<_AddWorker> createState() => _AddWorkerState();
}

class _AddWorkerState extends State<_AddWorker> {
  final _form = GlobalKey<FormState>();
  final _id = TextEditingController(), _name = TextEditingController(), _location = TextEditingController();
  int? _department, _role;

  @override
  void dispose() {
    for (final c in [_id, _name, _location]) {
      c.dispose();
    }
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    String? required(Object? v) => v == null || v == '' ? tr('Required') : null;
    Widget gap(Widget child) => Padding(padding: const EdgeInsets.only(bottom: 12), child: child);
    return AlertDialog(
      title: Text(tr('Add new worker')),
      content: SingleChildScrollView(
        child: Form(
          key: _form,
          child: Column(mainAxisSize: MainAxisSize.min, children: [
            gap(TextFormField(
                controller: _id, decoration: InputDecoration(labelText: tr('Employee ID')), validator: required)),
            gap(TextFormField(
                controller: _name, decoration: InputDecoration(labelText: tr('Full name')), validator: required)),
            gap(DropdownButtonFormField<int>(
              isExpanded: true,
              decoration: InputDecoration(labelText: tr('Department')),
              items: [
                for (final d in widget.company['departments'] as List)
                  DropdownMenuItem(value: d['id'] as int, child: Text(tr(d['name'] as String))),
              ],
              onChanged: (v) => _department = v,
              validator: required,
            )),
            gap(DropdownButtonFormField<int>(
              isExpanded: true,
              decoration: InputDecoration(labelText: tr('Job title')),
              items: [
                for (final r in widget.company['job_roles'] as List)
                  DropdownMenuItem(value: r['id'] as int, child: Text(tr(r['title'] as String))),
              ],
              onChanged: (v) => _role = v,
              validator: required,
            )),
            TextFormField(controller: _location, decoration: InputDecoration(labelText: tr('Work location'))),
          ]),
        ),
      ),
      actions: [
        TextButton(onPressed: () => Navigator.pop(context), child: Text(tr('Cancel'))),
        FilledButton(
          onPressed: () async {
            if (!_form.currentState!.validate()) return;
            final made = await attempt(
                context,
                () => ApiClient.instance.send('POST', '/api/workers', {
                      'employee_id': _id.text.trim(),
                      'name': _name.text.trim(),
                      'department_id': _department,
                      'job_role_id': _role,
                      if (_location.text.trim().isNotEmpty) 'location': _location.text.trim(),
                    }));
            if (made != null && context.mounted) Navigator.pop(context, made as Json);
          },
          child: Text(tr('Add')),
        ),
      ],
    );
  }
}

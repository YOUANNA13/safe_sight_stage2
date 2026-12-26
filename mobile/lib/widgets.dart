import 'dart:typed_data';

import 'package:flutter/material.dart';

import 'api.dart';
import 'l10n.dart';
import 'models.dart';
import 'theme.dart';

class BrandLogo extends StatelessWidget {
  const BrandLogo({super.key, this.width = 150});
  final double width;

  @override
  Widget build(BuildContext context) => Container(
        // The logo has navy letters: a white card keeps it readable on the dark theme.
        padding: const EdgeInsets.all(10),
        decoration: BoxDecoration(color: Colors.white, borderRadius: BorderRadius.circular(18)),
        child: Image.asset('assets/logo.png', width: width, semanticLabel: 'AI SafeSight'),
      );
}

/// A white card, as on the website. [accent] draws the coloured edge of alert cards.
class Panel extends StatelessWidget {
  const Panel({super.key, required this.child, this.title, this.action, this.accent, this.onTap, this.padding = 14});
  final Widget child;
  final String? title;
  final Widget? action;
  final Color? accent;
  final VoidCallback? onTap;
  final double padding;

  @override
  Widget build(BuildContext context) {
    final tones = Tones.of(context);
    return Padding(
      padding: const EdgeInsets.only(bottom: 12),
      child: Material(
        color: tones.panel,
        clipBehavior: Clip.antiAlias,
        shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(16), side: BorderSide(color: tones.line)),
        child: InkWell(
          onTap: onTap,
          child: Container(
            decoration: accent == null
                ? null
                : BoxDecoration(border: BorderDirectional(start: BorderSide(color: accent!, width: 5))),
            padding: EdgeInsets.all(padding),
            child: title == null
                ? child
                : Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
                    Row(children: [
                      Expanded(
                          child: Text(title!, style: const TextStyle(fontSize: 17, fontWeight: FontWeight.w800))),
                      ?action,
                    ]),
                    const SizedBox(height: 10),
                    child,
                  ]),
          ),
        ),
      ),
    );
  }
}

enum Tone { ok, bad, warn, info, plain }

class Pill extends StatelessWidget {
  const Pill(this.text, {super.key, this.tone = Tone.plain, this.icon});
  final String text;
  final Tone tone;
  final IconData? icon;

  @override
  Widget build(BuildContext context) {
    final t = Tones.of(context);
    final (fg, bg) = switch (tone) {
      Tone.ok => (t.ok, t.okBg),
      Tone.bad => (t.bad, t.badBg),
      Tone.warn => (t.warn, t.warnBg),
      Tone.info => (t.info, t.infoBg),
      Tone.plain => (t.muted, t.line),
    };
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 9, vertical: 3),
      decoration: BoxDecoration(color: bg, borderRadius: BorderRadius.circular(99)),
      child: Row(mainAxisSize: MainAxisSize.min, children: [
        if (icon != null) ...[Icon(icon, size: 14, color: fg), const SizedBox(width: 4)],
        Flexible(child: Text(text, style: TextStyle(color: fg, fontSize: 12, fontWeight: FontWeight.w700))),
      ]),
    );
  }
}

/// Marks simulated data wherever it appears.
class DemoTag extends StatelessWidget {
  const DemoTag({super.key});
  @override
  Widget build(BuildContext context) => Pill(tr('DEMO'), tone: Tone.warn, icon: Icons.science_outlined);
}

class StatusPill extends StatelessWidget {
  const StatusPill(this.status, {super.key});
  final String status;

  @override
  Widget build(BuildContext context) => Pill(
        tr('status_$status'),
        tone: switch (status) {
          'new' => Tone.bad,
          'acknowledged' => Tone.info,
          'investigating' => Tone.warn,
          _ => Tone.ok,
        },
      );
}

(IconData, Color) violationStyle(String violation) => switch (violation) {
      'no_helmet' => (Icons.engineering, Brand.alerts),
      'no_vest' => (Icons.checkroom, Brand.orange),
      'no_helmet_no_vest' => (Icons.engineering, Brand.alerts),
      'restricted_zone' => (Icons.do_not_disturb_on, Brand.alerts),
      'danger_zone' => (Icons.dangerous, Brand.alerts),
      'chain_open' => (Icons.link_off, Brand.orange),
      _ => (Icons.warning_amber, Brand.orange),
    };

/// An evidence picture loaded with the signed-in account's token.
class EvidenceImage extends StatelessWidget {
  const EvidenceImage(this.url, {super.key, this.thumbnail = false, this.fit = BoxFit.cover});
  final String? url;
  final bool thumbnail;
  final BoxFit fit;

  @override
  Widget build(BuildContext context) {
    Widget empty(IconData icon) => ColoredBox(
          color: Tones.of(context).line,
          child: Center(child: Icon(icon, color: Tones.of(context).muted)),
        );
    if (url == null) return empty(Icons.image_not_supported_outlined);
    return FutureBuilder<Uint8List>(
      future: ApiClient.instance.image(thumbnail ? '$url?w=160' : url!),
      builder: (_, s) => s.hasData
          ? Image.memory(s.data!, fit: fit, gaplessPlayback: true, semanticLabel: tr('Evidence image'))
          : empty(s.hasError ? Icons.broken_image_outlined : Icons.image_outlined),
    );
  }
}

class AlertCard extends StatelessWidget {
  const AlertCard(this.alert, {super.key, required this.onTap, this.showWorker = true});
  final Alert alert;
  final VoidCallback onTap;
  final bool showWorker;

  @override
  Widget build(BuildContext context) {
    final muted = TextStyle(color: Tones.of(context).muted, fontSize: 13);
    final (icon, color) = violationStyle(alert.violation);
    return Panel(
      accent: alert.severity == 'high' ? Brand.alerts : Brand.orange,
      padding: 12,
      onTap: onTap,
      child: Row(children: [
        ClipRRect(
          borderRadius: BorderRadius.circular(12),
          child: SizedBox(
            width: 72,
            height: 72,
            child: alert.snapshotUrl == null
                ? ColoredBox(color: color.withValues(alpha: 0.12), child: Icon(icon, color: color, size: 32))
                : EvidenceImage(alert.snapshotUrl, thumbnail: true),
          ),
        ),
        const SizedBox(width: 12),
        Expanded(
          child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
            Wrap(spacing: 6, runSpacing: 4, children: [
              StatusPill(alert.status),
              if (alert.simulated) const DemoTag(),
            ]),
            const SizedBox(height: 5),
            Text(tr(alert.violation), style: const TextStyle(fontSize: 16, fontWeight: FontWeight.w700)),
            if (showWorker)
              Text(alert.workerName == null
                  ? tr('Worker not identified')
                  : '${alert.workerName} · #${alert.employeeId}'),
            Text('${alert.cameraName}${alert.zone == null ? '' : ' · ${alert.zone}'}', style: muted),
            Text(formatWhen(alert.at), style: muted),
          ]),
        ),
        Icon(Icons.chevron_right, color: Tones.of(context).muted),
      ]),
    );
  }
}

class InfoRow extends StatelessWidget {
  const InfoRow(this.label, this.value, {super.key, this.icon});
  final String label;
  final String? value;
  final IconData? icon;

  @override
  Widget build(BuildContext context) => Padding(
        padding: const EdgeInsets.symmetric(vertical: 7),
        child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
          if (icon != null) ...[Icon(icon, size: 20, color: Tones.of(context).muted), const SizedBox(width: 10)],
          Expanded(flex: 2, child: Text(tr(label), style: TextStyle(color: Tones.of(context).muted))),
          Expanded(
            flex: 3,
            child: Text(value ?? '–', textAlign: TextAlign.end, style: const TextStyle(fontWeight: FontWeight.w600)),
          ),
        ]),
      );
}

class EmptyState extends StatelessWidget {
  const EmptyState({super.key, required this.icon, required this.title, this.text, this.tone = Tone.ok});
  final IconData icon;
  final String title;
  final String? text;
  final Tone tone;

  @override
  Widget build(BuildContext context) {
    final t = Tones.of(context);
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: 40, horizontal: 24),
      child: Column(children: [
        Icon(icon, size: 52, color: tone == Tone.ok ? t.ok : t.muted),
        const SizedBox(height: 12),
        Text(tr(title),
            textAlign: TextAlign.center, style: const TextStyle(fontSize: 17, fontWeight: FontWeight.w700)),
        if (text != null)
          Padding(
            padding: const EdgeInsets.only(top: 6),
            child: Text(tr(text!), textAlign: TextAlign.center, style: TextStyle(color: t.muted)),
          ),
      ]),
    );
  }
}

/// Loads data for a page: shows progress, errors with a retry button, and reloads when alerts change.
class Loader<T> extends StatefulWidget {
  const Loader({super.key, required this.load, required this.builder, this.padding = const EdgeInsets.all(16)});
  final Future<T> Function() load;
  final List<Widget> Function(BuildContext context, T data, Future<void> Function() reload) builder;
  final EdgeInsets padding;

  @override
  State<Loader<T>> createState() => LoaderState<T>();
}

class LoaderState<T> extends State<Loader<T>> with WidgetsBindingObserver {
  T? _data;
  Object? _error;
  int _request = 0;
  late final _changes = ApiClient.instance.dataChanged.listen((_) => reload());

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
    _changes;
    reload();
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    if (state == AppLifecycleState.resumed) reload();
  }

  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    _changes.cancel();
    super.dispose();
  }

  Future<void> reload() async {
    final request = ++_request;
    try {
      final data = await widget.load();
      if (mounted && request == _request) {
        setState(() {
          _data = data;
          _error = null;
        });
      }
    } on ApiException catch (e) {
      if (mounted && request == _request) setState(() => _error = e);
    }
  }

  @override
  Widget build(BuildContext context) => RefreshIndicator(
        onRefresh: reload,
        child: ListView(
          physics: const AlwaysScrollableScrollPhysics(),
          padding: widget.padding,
          children: [
            if (_error != null)
              Panel(
                accent: Brand.alerts,
                child: Row(children: [
                  const Icon(Icons.cloud_off),
                  const SizedBox(width: 10),
                  Expanded(child: Text(tr('$_error'))),
                  TextButton(onPressed: reload, child: Text(tr('Retry'))),
                ]),
              ),
            if (_data == null && _error == null)
              const Padding(padding: EdgeInsets.all(60), child: Center(child: CircularProgressIndicator())),
            if (_data != null) ...widget.builder(context, _data as T, reload),
          ],
        ),
      );
}

void showMessage(BuildContext context, String text) => ScaffoldMessenger.of(context)
  ..hideCurrentSnackBar()
  ..showSnackBar(SnackBar(content: Text(text), behavior: SnackBarBehavior.floating));

/// Runs an action and shows its error, if any. Returns null after an error.
Future<T?> attempt<T>(BuildContext context, Future<T> Function() action) async {
  try {
    return await action();
  } on ApiException catch (e) {
    if (context.mounted) showMessage(context, tr(e.message));
    return null;
  }
}

/// Shows a temporary password once.
Future<void> showTemporaryPassword(BuildContext context, String who, String password) => showDialog<void>(
      context: context,
      builder: (context) => AlertDialog(
        title: Text(tr('Give this password to the person')),
        content: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.start, children: [
          Text(who),
          const SizedBox(height: 12),
          SelectableText(password,
              textDirection: TextDirection.ltr, style: const TextStyle(fontSize: 20, fontWeight: FontWeight.w800)),
          const SizedBox(height: 12),
          Text(tr('They will choose their own password the first time they sign in. It will not be shown again.')),
        ]),
        actions: [FilledButton(onPressed: () => Navigator.pop(context), child: Text(tr('Done')))],
      ),
    );

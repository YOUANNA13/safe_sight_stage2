import 'dart:async';
import 'dart:convert';
import 'dart:typed_data';

import 'package:flutter/material.dart';
import 'package:web_socket_channel/web_socket_channel.dart';

import '../api.dart';
import '../l10n.dart';
import '../models.dart';
import '../theme.dart';
import '../widgets.dart';

class CamerasScreen extends StatelessWidget {
  const CamerasScreen({super.key});

  @override
  Widget build(BuildContext context) {
    final api = ApiClient.instance;
    final canWatch = api.account?.can('view_alerts') ?? false;
    return Loader<List<Json>>(
      load: () async => (await api.get('/api/cameras') as List).cast<Json>(),
      builder: (context, cameras, _) => [
        if (cameras.isEmpty)
          const EmptyState(
              icon: Icons.videocam_off_outlined,
              title: 'No cameras yet',
              text: 'Cameras show up here once the system on site starts sending.',
              tone: Tone.plain),
        for (final c in cameras)
          Panel(
            onTap: canWatch
                ? () => Navigator.push(context, MaterialPageRoute(builder: (_) => LiveScreen(camera: c)))
                : null,
            title: c['name'] as String,
            action: _Connection(c['connection'] as String),
            child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
              InfoRow('Camera ID', c['id'] as String),
              InfoRow('Location', c['location'] as String?),
              InfoRow('Department', tr(c['department'] as String? ?? '–')),
              InfoRow('Safety zone', (c['zones'] as List).map((z) => z['name']).join(', ')),
              if (c['last_seen'] != null) InfoRow('Last signal', formatWhen(parseTime(c['last_seen'])!)),
              const Divider(height: 16),
              Text(tr('Latest events'), style: TextStyle(color: Tones.of(context).muted, fontSize: 13)),
              for (final e in (c['latest_events'] as List).cast<Json>())
                Padding(
                  padding: const EdgeInsets.only(top: 6),
                  child: Row(children: [
                    Icon(violationStyle(e['violation'] as String).$1,
                        size: 18, color: violationStyle(e['violation'] as String).$2),
                    const SizedBox(width: 8),
                    Expanded(child: Text('${tr(e['violation'] as String)} · ${formatWhen(parseTime(e['ts'])!)}')),
                    if (e['source'] == 'demo') const DemoTag(),
                  ]),
                ),
              if (canWatch)
                Align(
                  alignment: AlignmentDirectional.centerEnd,
                  child: Text(tr('Open live view'),
                      style:
                          TextStyle(color: Theme.of(context).colorScheme.primary, fontWeight: FontWeight.w700)),
                ),
            ]),
          ),
      ],
    );
  }
}

class _Connection extends StatelessWidget {
  const _Connection(this.state);
  final String state;
  @override
  Widget build(BuildContext context) => switch (state) {
        'online' => Pill(tr('Live'), tone: Tone.ok, icon: Icons.circle),
        'demo' => Pill(tr('Demo camera'), tone: Tone.warn, icon: Icons.science_outlined),
        _ => Pill(tr('No signal'), icon: Icons.videocam_off_outlined),
      };
}

/// The camera's live video with the AI's boxes, sent by the detection program on site.
class LiveScreen extends StatefulWidget {
  const LiveScreen({super.key, required this.camera});
  final Json camera;

  @override
  State<LiveScreen> createState() => _LiveScreenState();
}

class _LiveScreenState extends State<LiveScreen> {
  final api = ApiClient.instance;
  WebSocketChannel? _ws;
  Timer? _retry, _stale;
  Uint8List? _frame;

  @override
  void initState() {
    super.initState();
    _connect();
  }

  @override
  void dispose() {
    _retry?.cancel();
    _stale?.cancel();
    final ws = _ws;
    _ws = null;
    ws?.sink.close().ignore();
    super.dispose();
  }

  void _connect() {
    final ws = _ws = api.openSocket('/ws/live');
    ws.ready
        .then((_) => ws.sink.add(jsonEncode(api.liveHello({'camera': widget.camera['id']}))))
        .catchError((Object _) {});
    ws.stream.listen((data) {
      if (data is String || !mounted) return; // {"type": "ready"}
      setState(() => _frame = Uint8List.fromList(data as List<int>));
      // A picture that stopped moving must not look live.
      _stale?.cancel();
      _stale = Timer(const Duration(seconds: 3), () => setState(() => _frame = null));
    }, onError: (Object _) {}, onDone: () async {
      if (ws != _ws) return;
      try {
        if (!await api.mayReconnect(ws.closeCode)) return;
      } on ApiException {
        // No connection: try again below.
      }
      if (ws == _ws) _retry = Timer(const Duration(seconds: 3), _connect);
    });
  }

  @override
  Widget build(BuildContext context) {
    final snapshot = widget.camera['last_snapshot_url'] as String?;
    final live = _frame != null;
    return Scaffold(
      appBar: AppBar(title: Text(widget.camera['name'] as String)),
      body: ListView(padding: const EdgeInsets.all(16), children: [
        Panel(
          padding: 0,
          child: Column(children: [
            AspectRatio(
              aspectRatio: 16 / 9,
              child: live
                  ? Image.memory(_frame!, fit: BoxFit.contain, gaplessPlayback: true)
                  : EvidenceImage(snapshot, fit: BoxFit.contain),
            ),
            Padding(
              padding: const EdgeInsets.all(12),
              child: Row(children: [
                Icon(Icons.circle, size: 12, color: live ? Brand.alerts : Tones.of(context).muted),
                const SizedBox(width: 8),
                Expanded(
                  child: Text(tr(live
                      ? 'Live video. The boxes are drawn by the AI program on site.'
                      : widget.camera['connection'] == 'demo'
                          ? 'This is a demo camera with no real video. The picture is from its last simulated event.'
                          : snapshot == null
                              ? 'No live video right now.'
                              : 'No live video right now. The picture is from the last event.')),
                ),
              ]),
            ),
          ]),
        ),
      ]),
    );
  }
}

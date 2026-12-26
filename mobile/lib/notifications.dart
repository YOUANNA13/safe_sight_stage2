import 'package:flutter/foundation.dart';
import 'package:flutter_local_notifications/flutter_local_notifications.dart';

import 'l10n.dart';
import 'models.dart';

/// Banners the phone shows when the running app receives a notification over its live connection.
///
/// These are local notifications, not push: nothing arrives while the app is closed. Push needs Firebase and, for
/// iPhones, an Apple developer account (see README).
class Notifications {
  Notifications._();
  static final instance = Notifications._();

  final _plugin = FlutterLocalNotificationsPlugin();
  bool _ready = false;

  /// Called with the alert id when somebody taps a banner.
  void Function(String alertId)? onOpen;

  Future<void> init() async {
    if (kIsWeb || _ready) return;
    await _plugin.initialize(
      settings: const InitializationSettings(
        android: AndroidInitializationSettings('@mipmap/ic_launcher'),
        // Permission is asked after signing in, not when the app starts.
        iOS: DarwinInitializationSettings(
          requestAlertPermission: false,
          requestBadgePermission: false,
          requestSoundPermission: false,
        ),
      ),
      onDidReceiveNotificationResponse: (r) {
        if (r.payload?.isNotEmpty ?? false) onOpen?.call(r.payload!);
      },
    );
    _ready = true;
  }

  /// Asks for permission (Android 13+ / iOS). Call when the user signs in.
  Future<void> requestPermission() async {
    if (kIsWeb) return;
    await init();
    await _plugin
        .resolvePlatformSpecificImplementation<AndroidFlutterLocalNotificationsPlugin>()
        ?.requestNotificationsPermission();
    await _plugin
        .resolvePlatformSpecificImplementation<IOSFlutterLocalNotificationsPlugin>()
        ?.requestPermissions(alert: true, sound: true, badge: true);
  }

  Future<void> show(AppNotification n) async {
    if (kIsWeb) return;
    await init();
    await _plugin.show(
      id: n.id,
      title: '${n.simulated ? '[${tr('DEMO')}] ' : ''}${tr(n.title)}',
      body: notificationText(n),
      notificationDetails: NotificationDetails(
        android: AndroidNotificationDetails('safety_violations', tr('Safety alerts'),
            importance: Importance.max, priority: Priority.high),
        iOS: const DarwinNotificationDetails(),
      ),
      payload: n.alertId ?? '',
    );
  }

  Future<void> clear() async {
    if (!kIsWeb && _ready) await _plugin.cancelAll();
  }
}

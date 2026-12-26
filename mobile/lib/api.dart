import 'dart:async';
import 'dart:convert';

import 'package:flutter/foundation.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:http/http.dart' as http;
import 'package:shared_preferences/shared_preferences.dart';
import 'package:web_socket_channel/web_socket_channel.dart';

import 'config.dart';
import 'models.dart';

class ApiException implements Exception {
  /// An English text that is also the key of its Arabic translation (l10n.dart).
  final String message;
  final int status;
  ApiException(this.message, [this.status = 0]);
  @override
  String toString() => message;
}

/// Talks to the AI SafeSight platform: signing in, requests, and the live connection.
///
/// The access token stays in memory and lasts 15 minutes. The refresh token is kept in the iOS Keychain / Android
/// Keystore and is replaced each time it is used. In a browser nothing is stored: closing the tab signs out.
class ApiClient extends ChangeNotifier {
  ApiClient._();
  static final ApiClient instance = ApiClient._();

  @visibleForTesting
  http.Client http_ = http.Client();
  static const _storage = FlutterSecureStorage(
    iOptions: IOSOptions(accessibility: KeychainAccessibility.first_unlock_this_device),
  );
  static const _kRefresh = 'refresh_token';
  static const _kBaseUrl = 'base_url';
  static const _timeout = Duration(seconds: 20);

  String baseUrl = Config.defaultBaseUrl;
  Account? account;
  String? _access;
  String? _refresh;
  Future<bool>? _refreshing;

  /// Why the sign-in page is showing again (a translation key), for example an expired session.
  String? signedOutReason;

  int unread = 0;
  bool liveConnected = false;
  final _changes = StreamController<void>.broadcast();
  final _notifications = StreamController<AppNotification>.broadcast();

  /// Fires when alerts may have changed, so screens can reload.
  Stream<void> get dataChanged => _changes.stream;
  Stream<AppNotification> get notifications => _notifications.stream;

  // ---------------------------------------------------------------- session

  Future<void> load() async {
    final prefs = await SharedPreferences.getInstance();
    if (!Config.isProduction) baseUrl = prefs.getString(_kBaseUrl) ?? Config.defaultBaseUrl;
    await prefs.remove('api_key'); // the old app kept the shared server key here
    if (kIsWeb) return;
    try {
      // The iOS Keychain outlives the app: a fresh install must not find the last owner's session.
      if (prefs.getBool('installed') != true) {
        await _storage.deleteAll();
        await prefs.setBool('installed', true);
      }
      _refresh = await _storage.read(key: _kRefresh);
      if (_refresh != null && await _renew()) connectLive();
    } on ApiException {
      // No connection at start: the sign-in page shows, and the saved session stays for next time.
    } catch (e) {
      debugPrint('Secure storage could not be read: ${e.runtimeType}');
    }
  }

  Future<void> setBaseUrl(String url) async {
    url = url.trim().replaceAll(RegExp(r'/+$'), '');
    if (Config.isProduction || !Config.allowed(url)) throw ApiException('This address is not valid');
    baseUrl = url;
    await (await SharedPreferences.getInstance()).setString(_kBaseUrl, url);
  }

  /// The companies to choose from when signing in: {code, name}.
  Future<List<Json>> companies() async {
    final res = await _raw('GET', '/api/auth/companies');
    if (res.statusCode != 200) throw ApiException('The company list could not be loaded', res.statusCode);
    return (_decode(res) as List).cast<Json>();
  }

  Future<void> signInManager(String company, String login, String password) =>
      _signIn('/api/auth/login', {'company': company.trim(), 'email': login.trim(), 'password': password});

  Future<void> signInWorker(String company, String employeeId, String password) => _signIn('/api/auth/worker/login',
      {'company': company.trim(), 'employee_id': employeeId.trim(), 'password': password});

  Future<void> _signIn(String path, Json body) async {
    if (!Config.allowed(baseUrl)) throw ApiException('This address is not valid');
    final res = await _raw('POST', path, body: {...body, 'client': kIsWeb ? 'web' : 'mobile'}, token: null);
    if (res.statusCode == 401) throw ApiException('Sign-in failed. Check the company, your details and the password.', 401);
    if (res.statusCode == 403) throw ApiException('This account is turned off. Ask your manager.', 403);
    await _keep(_decode(res) as Json);
    signedOutReason = null;
    connectLive();
    notifyListeners();
  }

  Future<void> _keep(Json session) async {
    _access = session['token'] as String;
    _refresh = session['refresh_token'] as String;
    account = Account.fromJson(session['user'] as Json);
    if (!kIsWeb) await _storage.write(key: _kRefresh, value: _refresh);
  }

  /// Gets a new pair of tokens. One request at a time: a refresh token works only once.
  Future<bool> _renew() => _refreshing ??= () async {
        final res = await _raw('POST', '/api/auth/refresh', body: {'refresh_token': _refresh ?? ''}, token: null);
        if (res.statusCode == 401 || res.statusCode == 422) {
          await _forget('Your session has expired. Please sign in again.');
          return false;
        }
        await _keep(_decode(res) as Json);
        return true;
      }()
          .whenComplete(() => _refreshing = null);

  Future<void> signOut() async {
    final access = _access, refresh = _refresh;
    await _forget(null);
    try {
      await _raw('POST', '/api/auth/logout', body: {'refresh_token': refresh ?? ''}, token: access);
    } on ApiException {
      // No connection: the tokens are gone from this device and expire on the server.
    }
  }

  Future<void> _forget(String? reason) async {
    _access = _refresh = null;
    account = null;
    unread = 0;
    signedOutReason = reason;
    _images.clear();
    _closeLive();
    if (!kIsWeb) await _storage.delete(key: _kRefresh);
    notifyListeners();
  }

  Future<void> changePassword(String current, String next) async {
    account = Account.fromJson(
        await send('POST', '/api/auth/change-password', {'current_password': current, 'new_password': next}) as Json);
    connectLive();
    notifyListeners();
  }

  // ---------------------------------------------------------------- requests

  Future<http.Response> _raw(String method, String path, {Json? body, String? token}) async {
    final req = http.Request(method, Uri.parse('$baseUrl$path'));
    if (token != null) req.headers['Authorization'] = 'Bearer $token';
    if (body != null) {
      req.headers['Content-Type'] = 'application/json';
      req.body = jsonEncode(body);
    }
    try {
      return await http.Response.fromStream(await http_.send(req).timeout(_timeout)).timeout(_timeout);
    } on TimeoutException {
      throw ApiException('The server did not answer. Try again in a minute.');
    } catch (_) {
      throw ApiException('No connection to the server');
    }
  }

  Future<http.Response> _authorized(String method, String path, [Json? body]) async {
    var res = await _raw(method, path, body: body, token: _access);
    if (res.statusCode == 401 && _refresh != null && await _renew()) {
      res = await _raw(method, path, body: body, token: _access);
    }
    return res;
  }

  dynamic _decode(http.Response res) {
    if (res.statusCode < 400) return res.bodyBytes.isEmpty ? null : jsonDecode(utf8.decode(res.bodyBytes));
    Object? detail;
    try {
      detail = (jsonDecode(utf8.decode(res.bodyBytes)) as Json)['detail'];
    } catch (_) {}
    throw ApiException(
        switch (res.statusCode) {
          401 => 'Your session has expired. Please sign in again.',
          403 => 'Your account is not allowed to do this',
          404 => 'This is no longer available',
          429 => 'Too many attempts. Wait 5 minutes and try again.',
          400 || 409 || 422 => detail is String ? detail : 'Check the values you entered',
          _ => 'The server has a problem. Try again later.',
        },
        res.statusCode);
  }

  Future<dynamic> get(String path, [Map<String, String?>? query]) async {
    final q = {for (final e in (query ?? const {}).entries) if (e.value != null) e.key: e.value!};
    return _decode(await _authorized('GET', q.isEmpty ? path : '$path?${Uri(queryParameters: q).query}'));
  }

  Future<dynamic> send(String method, String path, [Json? body]) async =>
      _decode(await _authorized(method, path, body));

  final _images = <String, Future<Uint8List>>{};

  /// An evidence picture. It needs the token, so it cannot be a plain image address.
  Future<Uint8List> image(String path) => _images[path] ??= _authorized('GET', path).then((res) {
        if (res.statusCode != 200) _decode(res);
        return res.bodyBytes;
      })
        ..ignore();

  Future<List<Alert>> alerts([Map<String, String?>? filters]) async =>
      [for (final a in await get('/api/alerts', filters) as List) Alert.fromJson(a as Json)];

  Future<Alert> alert(String id) async => Alert.fromJson(await get('/api/alerts/$id') as Json);

  Future<Alert> setStatus(String id, String status, {String? note}) async => _changed(Alert.fromJson(
      await send('PATCH', '/api/alerts/$id', {'status': status, if (note != null) 'note': note}) as Json));

  /// The manager says who is in the picture (null = nobody known).
  Future<Alert> assign(String id, int? workerId) async =>
      _changed(Alert.fromJson(await send('PUT', '/api/alerts/$id/worker', {'worker_id': workerId}) as Json));

  Alert _changed(Alert a) {
    _changes.add(null);
    return a;
  }

  Future<List<Worker>> workers() async =>
      [for (final w in await get('/api/workers') as List) Worker.fromJson(w as Json)];

  Future<List<AppNotification>> loadNotifications() async {
    final data = await get('/api/notifications') as Json;
    _setUnread(data['unread'] as int);
    return [for (final n in data['items'] as List) AppNotification.fromJson(n as Json)];
  }

  Future<void> markRead(AppNotification n) async {
    if (n.read) return;
    await send('POST', '/api/notifications/${n.id}/read');
    _setUnread(unread > 0 ? unread - 1 : 0);
  }

  Future<void> markAllRead() async {
    await send('POST', '/api/notifications/read-all');
    _setUnread(0);
  }

  void _setUnread(int value) {
    unread = value;
    notifyListeners();
  }

  // ---------------------------------------------------------------- live connection

  WebSocketChannel? _ws;
  Timer? _retry;

  WebSocketChannel openSocket(String path) =>
      WebSocketChannel.connect(Uri.parse('${baseUrl.replaceFirst('http', 'ws')}$path'));

  Json liveHello([Json extra = const {}]) => {'token': _access, ...extra};

  /// True when a closed connection may be opened again (gets a new token first if that was the reason).
  Future<bool> mayReconnect(int? closeCode) async {
    if (closeCode == 4403 || account == null) return false;
    return closeCode != 4401 || await _renew();
  }

  void connectLive() {
    _closeLive();
    final a = account;
    if (a == null || a.mustChangePassword || !(a.can('view_alerts') || a.can('view_own'))) return;
    loadNotifications().ignore(); // the number on the bell
    final ws = _ws = openSocket('/ws/alerts');
    ws.ready.then((_) => ws.sink.add(jsonEncode(liveHello()))).catchError((Object _) {});
    ws.stream.listen((raw) {
      if (ws != _ws) return;
      final msg = jsonDecode(raw as String) as Json;
      switch (msg['type']) {
        case 'ready':
          _setLive(true);
        case 'notification':
          _setUnread(unread + 1);
          _notifications.add(AppNotification.fromJson(msg));
          _changes.add(null);
        default:
          _changes.add(null);
      }
    }, onError: (Object _) {}, onDone: () async {
      if (ws != _ws) return;
      _setLive(false);
      try {
        if (!await mayReconnect(ws.closeCode)) return;
      } on ApiException {
        // No connection: keep trying below.
      }
      if (ws == _ws) _retry = Timer(const Duration(seconds: 5), connectLive);
    });
  }

  void _closeLive() {
    _retry?.cancel();
    final ws = _ws;
    _ws = null;
    ws?.sink.close().ignore();
    _setLive(false);
  }

  void _setLive(bool value) {
    if (liveConnected == value) return;
    liveConnected = value;
    notifyListeners();
  }
}

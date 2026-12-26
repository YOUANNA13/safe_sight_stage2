import 'dart:convert';
import 'dart:io';

import 'package:flutter/material.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:safesight_mobile/api.dart';
import 'package:safesight_mobile/config.dart';
import 'package:safesight_mobile/l10n.dart';
import 'package:safesight_mobile/main.dart';
import 'package:safesight_mobile/models.dart';
import 'package:shared_preferences/shared_preferences.dart';

Json session(String token, {String kind = 'worker', bool temporary = false}) => {
      'token': token,
      'refresh_token': 'refresh-$token',
      'user': {
        'kind': kind,
        'id': 1,
        'name': 'Test Person',
        'role': kind == 'worker' ? 'worker' : 'project_manager',
        'permissions': <String>[], // none: no live connection and no lists in these tests
        'must_change_password': temporary,
        'company': {'id': 1, 'code': 'NILE', 'name': 'Nile', 'is_demo': true},
        if (kind == 'worker') 'employee_id': '1025' else 'email': 'm@nile.test',
      },
    };

void main() {
  final api = ApiClient.instance;
  http.Response json(Object body, [int status = 200]) => http.Response.bytes(utf8.encode(jsonEncode(body)), status);

  setUp(() {
    SharedPreferences.setMockInitialValues({});
    FlutterSecureStorage.setMockInitialValues({});
  });
  tearDown(() async {
    api.http_ = MockClient((_) async => json({'ok': true}));
    await api.signOut();
  });

  test('an expired access token is renewed once, even with several requests waiting', () async {
    var renewals = 0;
    api.http_ = MockClient((r) async {
      if (r.url.path.endsWith('/login')) return json(session('old'));
      if (r.url.path.endsWith('/refresh')) {
        renewals++;
        expect(jsonDecode(r.body), {'refresh_token': 'refresh-old'});
        return json(session('new'));
      }
      return r.headers['Authorization'] == 'Bearer new' ? json({'ok': 1}) : json({'detail': 'x'}, 401);
    });
    await api.signInWorker('NILE', '1025', 'secret');
    await Future.wait([api.get('/api/a'), api.get('/api/b'), api.get('/api/c')]);
    expect(renewals, 1);
    expect(await const FlutterSecureStorage().read(key: 'refresh_token'), 'refresh-new');
  });

  test('an ended session signs out and clears the stored token', () async {
    api.http_ = MockClient((r) async =>
        r.url.path.endsWith('/login') ? json(session('t')) : json({'detail': 'Session expired'}, 401));
    await api.signInWorker('NILE', '1025', 'secret');
    await expectLater(api.get('/api/me/profile'), throwsA(isA<ApiException>()));
    expect(api.account, isNull);
    expect(await const FlutterSecureStorage().read(key: 'refresh_token'), isNull);
  });

  test('nothing secret goes to shared preferences', () async {
    api.http_ = MockClient((_) async => json(session('topsecret')));
    await api.signInWorker('NILE', '1025', 'my-password');
    final prefs = await SharedPreferences.getInstance();
    final all = prefs.getKeys().map((k) => '${prefs.get(k)}').join();
    expect(all, isNot(anyOf(contains('topsecret'), contains('my-password'))));
  });

  test('server addresses', () {
    expect(Config.allowed('https://example.com'), isTrue);
    expect(Config.allowed('http://10.0.2.2:8000'), isTrue); // development only
    expect(Config.allowed('javascript:alert(1)'), isFalse);
    expect(Config.allowed('example'), isFalse);
  });

  test('every text on the screens has an Arabic translation', () {
    final used = <String>{...codes.keys};
    final call = RegExp(r'''tr\(\s*(?:'((?:[^'\\]|\\.)*)'|"([^"]*)")\s*\)''');
    final row = RegExp(r"InfoRow\('([^']+)'");
    for (final f in Directory('lib').listSync(recursive: true).whereType<File>()) {
      final code = f.readAsStringSync();
      used.addAll(call.allMatches(code).map((m) => (m[1] ?? m[2]!).replaceAll(r"\'", "'")).where((s) => !s.contains(r'$')));
      used.addAll(row.allMatches(code).map((m) => m[1]!));
    }
    used.addAll(['Manager login', 'Worker login', 'Monitor alerts, cameras and workers', 'See your safety status and violations']);
    used.removeAll(['–', '']);
    expect(used.where((s) => !arabic.containsKey(s)).toList(), isEmpty);
  });

  Future<void> openApp(WidgetTester tester, Size size) async {
    tester.view.physicalSize = size;
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    await tester.pumpWidget(const SafeSightApp());
    await tester.pumpAndSettle();
  }

  final companies = [
    {'code': 'NILE', 'name': 'Nile Build'},
    {'code': 'DELTA', 'name': 'Delta Steel'},
  ];

  for (final size in const [Size(320, 568), Size(390, 844), Size(1024, 1366)]) {
    testWidgets('welcome and sign-in pages fit ${size.width.toInt()} px in both languages', (tester) async {
      api.http_ = MockClient((_) async => json(companies));
      await openApp(tester, size);
      for (final kind in ['manager', 'worker']) {
        expect(find.byKey(const Key('password')), findsNothing);
        await tester.ensureVisible(find.byKey(Key(kind)));
        await tester.tap(find.byKey(Key(kind)));
        await tester.pumpAndSettle();
        expect(find.byKey(const Key('company')), findsOneWidget);
        expect(find.text(kind == 'worker' ? 'Employee ID' : 'Email or username'), findsOneWidget);
        await tester.tap(find.text('العربية'));
        await tester.pumpAndSettle();
        expect(Directionality.of(tester.element(find.byKey(const Key('company')))), TextDirection.rtl);
        await tester.tap(find.text('English'));
        await tester.pumpAndSettle();
        await tester.tap(find.byType(BackButton));
        await tester.pumpAndSettle();
      }
    });
  }

  testWidgets('company comes from the server and is sent; signing out returns to the welcome page', (tester) async {
    final sent = <Json>[];
    var accept = false;
    api.http_ = MockClient((r) async {
      if (r.url.path.endsWith('/companies')) return json(companies);
      if (r.url.path.endsWith('/login')) {
        sent.add(jsonDecode(r.body) as Json);
        return accept ? json(session('t', temporary: true)) : json({'detail': 'Wrong sign-in details'}, 401);
      }
      return json({'ok': true});
    });
    await openApp(tester, const Size(390, 844));
    await tester.tap(find.byKey(const Key('worker')));
    await tester.pumpAndSettle();
    await tester.enterText(find.byKey(const Key('login')), '2001');
    await tester.tap(find.text('Sign in'));
    await tester.pumpAndSettle();
    expect(sent, isEmpty); // no company and no password yet
    await tester.tap(find.byKey(const Key('company')));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Delta Steel').last);
    await tester.pumpAndSettle();
    await tester.enterText(find.byKey(const Key('password')), 'wrong');
    await tester.tap(find.text('Sign in'));
    await tester.pumpAndSettle();
    expect(sent.single['company'], 'DELTA');
    expect(find.text('Sign-in failed. Check the company, your details and the password.'), findsOneWidget);
    accept = true;
    await tester.enterText(find.byKey(const Key('password')), 'right');
    await tester.tap(find.text('Sign in'));
    await tester.pumpAndSettle();
    expect(find.text('Choose your own password'), findsOneWidget);
    await tester.tap(find.text('Sign out'));
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('manager')), findsOneWidget);
    expect(api.account, isNull);
  });

  testWidgets('a temporary password must be replaced first', (tester) async {
    await openApp(tester, const Size(390, 844));
    api.http_ = MockClient((_) async => json(session('t', temporary: true)));
    await tester.runAsync(() => api.signInWorker('NILE', '1025', 'temp'));
    await tester.pumpAndSettle();
    expect(find.text('Choose your own password'), findsOneWidget);
    await tester.runAsync(AppSettings.instance.toggleLanguage);
    await tester.pumpAndSettle();
    expect(find.text('Choose your own password'), findsNothing);
    expect(find.text(arabic['Choose your own password']!), findsOneWidget);
    await tester.runAsync(AppSettings.instance.toggleLanguage);
  });
}

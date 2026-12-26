import 'package:flutter/foundation.dart';

/// Build settings, given with --dart-define (see README). Nothing secret belongs here: anyone can read an app's code.
class Config {
  static const _apiUrl = String.fromEnvironment('API_URL');

  /// `development` (default) or `production`.
  static const environment = String.fromEnvironment('APP_ENV', defaultValue: 'development');
  static const isProduction = environment == 'production';

  /// The server address: fixed in production, changeable on the sign-in page during development.
  static String get defaultBaseUrl {
    if (_apiUrl.isNotEmpty) return _apiUrl;
    if (isProduction) return 'https://ai-safesight-m4jg.onrender.com';
    if (kIsWeb) return kReleaseMode ? Uri.base.origin : 'http://localhost:8000';
    // The Android emulator reaches the PC's localhost through 10.0.2.2.
    return defaultTargetPlatform == TargetPlatform.android ? 'http://10.0.2.2:8000' : 'http://localhost:8000';
  }

  /// Passwords and tokens only travel encrypted in production.
  static bool allowed(String url) {
    final uri = Uri.tryParse(url);
    if (uri == null || uri.host.isEmpty) return false;
    return uri.scheme == 'https' || (!isProduction && uri.scheme == 'http');
  }
}

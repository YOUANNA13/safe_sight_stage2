# AI SafeSight mobile app (Flutter)

One app with two sides, on the same backend and database as the website (`api/`):

- **Manager:** home, alerts with filters, alert details (status, note, who is in the picture), cameras with live video, workers, safety zones, job roles and equipment.
- **Worker:** own job, required equipment, own violations, notifications.

English and Arabic (right-to-left), light and dark. The app shows what the server detected; it does no AI detection itself.

## Try it on this computer

1. Start `run_demo.bat` in the repository folder. It creates two demo companies with simulated, marked data.
2. Sign-ins are in `demo_data/demo_accounts.local.json` (made on this computer, never committed).
   Choose Manager or Worker, then the company. Manager: email or username + password. Worker: employee ID + password.
3. Open <http://127.0.0.1:8000/app/>. The website is at <http://127.0.0.1:8000>.

The browser version is a preview. Rebuild it after changing the app:

```powershell
flutter build web --release --base-href /app/ --no-web-resources-cdn
```

### Installable web app (PWA)

The online server shows the copy in `deploy/web_app` at `/app/`. After changing the app, build it again and replace that folder:

```powershell
flutter build web --release --base-href /app/ --no-web-resources-cdn --dart-define-from-file=config/production.json
```

Copy `build/web` to `deploy/web_app` without `*.symbols`, `skwasm*`, `flutter_service_worker.js` and
`.last_build_id`: they are not used. `web/sw.js` lets the app open offline.
Install it from the browser: Android Chrome, menu, Install app; iPhone Safari, Share, Add to Home Screen.

On a phone or emulator: `flutter run`. Set the server with the button at the top left of the sign-in page:
`http://10.0.2.2:8000` for the Android emulator, `http://<PC address>:8000` for a phone on the same Wi-Fi
(start the server with `--host 0.0.0.0`). Plain `http` works in development builds only.

## Development and production

| | File | Server |
|---|---|---|
| Development | `config/development.json` | chosen on the sign-in page |
| Production | `config/production.json` | fixed, `https` only, no server button |

```powershell
flutter build appbundle --release --dart-define-from-file=config/production.json
```

The production server must run this version of the backend first: the older one has no worker accounts.
Android release builds still use the debug signing key. Create your own key before publishing.

## Security in the app

- The access token lasts 15 minutes and stays in memory. The refresh token is kept in the iOS Keychain or Android Keystore, works once, and is replaced each time. In the browser preview both stay in memory, so a page reload signs you out.
- Signing out, turning an account off or changing its password ends the session on the server.
- The company list comes from the server and holds demo companies only; people of a real company choose "Other company" and type its code. The chosen company must match the account, but it never decides what someone may see: that comes from the account.
- Every rule is enforced by the server. Hiding a button in the app is only for convenience.

## Notifications

Notifications are in-app: they arrive while the app is running, and the history is on the bell page.
Push to a closed app is **not** built. It needs Firebase (free) and, for iPhones, a paid Apple account for the push key.

## Tests

`flutter test` and `flutter analyze` here; `python -m pytest tests` in the repository folder.

## iOS release: see [docs/ios_release.md](../docs/ios_release.md)

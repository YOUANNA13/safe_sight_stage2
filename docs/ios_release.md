# iPhone release

**Status:** the project is configured, but it has never been built for iPhone, signed or published. iPhone apps can only be built on a Mac.

## Already set

| Item | Value |
|---|---|
| Name on the phone | AI SafeSight |
| Bundle identifier | `com.safesight.safesightMobile` (choose the final one before the first upload; it cannot change later) |
| Version | `version:` in `mobile/pubspec.yaml` |
| Icon and launch screen | the SafeSight logo |
| Languages | English, Arabic |
| Token storage | iOS Keychain (`Runner.entitlements`) |
| Network | HTTPS only; plain http is allowed only for a development server on the local network |
| Permission texts | none needed: no camera, photos, location or microphone. Notifications use the system question |
| Privacy manifest | `ios/Runner/PrivacyInfo.xcprivacy`: name, email, employee ID, pictures and safety records, for app functions only, no tracking |
| Encryption question | answered: standard HTTPS only |

## Check that it builds, for free

`.github/workflows/ios.yml` builds the app without signing on a GitHub Mac. It is free while the repository is public.
After this code is pushed: Actions > iOS build > Run workflow. It starts only by hand and has not been run yet.

## To publish

1. **Apple Developer Program: 99 USD a year.** Apple waives the fee for eligible non-profits, accredited schools and government bodies in some countries. Check whether your university and country qualify. A free Apple ID can only install the app on your own iPhone from a Mac, for 7 days at a time.
2. A Mac (or a Mac build service) with Xcode 26 or later. Apple says the iOS 27 SDK is required from April 2027.
3. In Xcode, open `mobile/ios/Runner.xcworkspace` and choose your team under Signing & Capabilities.
4. `flutter build ipa --release --dart-define-from-file=config/production.json`, then upload with Xcode or Transporter.
5. In App Store Connect: screenshots, description, a public address for the privacy policy ([draft](privacy_policy.md)), the App Privacy answers, and a demo sign-in for the reviewer.
6. TestFlight first, then review.

Apple can reject an app that is only for one company's staff. Unlisted distribution or TestFlight usually suits a graduation project better.

## Push notifications (not built)

Needs the paid account: an APNs key, the Push Notifications capability (`aps-environment` in `Runner.entitlements`), Firebase Messaging in the app, and sending from the server. Test it on a real iPhone.

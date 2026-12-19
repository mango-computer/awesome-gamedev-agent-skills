# Privacy, consent and remote backends

Contents: [Decide where data goes](#decide-where-data-goes) · [Consent and opt-out](#consent-and-opt-out) ·
[Never collect](#never-collect) · [Identifiers](#identifiers) · [App store declarations](#app-store-declarations) ·
[Uploading batches](#uploading-batches) · [Services with Godot 4 SDKs](#services-with-godot-4-sdks) ·
[Sources](#sources)

Facts checked 2026-12-19. This page is engineering guidance, not legal advice: when a game
ships to the public, have the privacy text and the consent flow reviewed for the markets it
ships to.

## Decide where data goes

| Setup | Who | What leaves the device | Consent |
|---|---|---|---|
| Local only, developer runs and bot playtests | the team, agents | nothing | not a player question; use `require_consent.editor=false` |
| Local files, playtesters send them | recruited testers | files the tester chooses to send | written agreement before the test, plus the in-game toggle |
| Upload to your own server | players | batches of events | ask first (opt-in), keep the toggle |
| Third-party SDK | players | whatever the SDK sends, often more than you record | ask first, and declare the SDK in store forms |

Start local. The analyzer reads folders, so a playtest round is "collect the `.jsonl` files,
run the script". Add an upload only when there are more sessions than people can collect.

## Consent and opt-out

- **EU (GDPR + ePrivacy).** A random session id that can be tied to a player's events is still
  pseudonymous personal data for the developer (GDPR Recital 26 and 30, Art. 4(1) and 4(5)).
  The ePrivacy Directive Art. 5(3) needs consent to store or read information on the player's
  device unless it is strictly necessary for the service the player asked for; the EDPB
  (Guidelines 2/2023, v2.0, October 2024) confirms apps and SDKs are in scope, that data used
  only on the device is not "access" until it or something derived from it is sent, and that
  sending device data to a server is. The old Article 29 Working Party view is that first-party
  analytics is not strictly necessary. France's CNIL exempts audience measurement from consent
  only when it produces anonymous statistics for the publisher alone, with no cross-referencing
  and no third-party sharing. Safe default: opt-in before recording in public builds, which is
  what `telemetry/require_consent` does.
- **Children.** GDPR Art. 8 sets 16 as the age for consent to online services, which member
  states may lower to 13. Legitimate interest weighs heavily against processing children's data.
- **UK.** The Data (Use and Access) Act 2025 added a statistical-purposes exception to PECR (in
  force 5 February 2026): no consent when the sole purpose is statistics to improve the service,
  data goes only to those helping with that, the player is clearly informed and has a simple,
  free way to object. Apps count as websites there. The opt-out toggle is that way to object.
- **US, under 13 (COPPA).** Persistent identifiers count as personal information. One collected
  only to support internal operations (analytics, debugging, optimisation) needs no parental
  consent when no other personal information is collected and it is never used to contact,
  profile or advertise. The 2025 amendments (compliance from 22 April 2026) add biometric and
  government identifiers.
- **Opt-out must erase.** `set_consent(false)` stops recording and deletes the local files. If
  data was uploaded, also delete it on the server under the session ids the device sent.
- **Say what is recorded** in the consent dialog and the privacy policy: gameplay events, crash
  and performance data, kept on the device unless shared, and how to turn it off.

## Never collect

| Data | Why |
|---|---|
| Real names, emails, phone numbers, addresses, account names or gamer tags | direct identifiers (GDPR Art. 4(1)); COPPA personal information |
| Chat or any text the player typed, including bug-report text sent automatically | can contain anything, including a child's contact details or special-category data |
| IP addresses stored with events | personal data (CJEU Breyer, C-582/14); drop them at the server edge |
| Precise location (GPS, fine geo-IP) | location data is personal data; COPPA covers street-level precision |
| `OS.get_unique_id()`, hardware serials, IMEI, MAC | permanent device ids; Godot documents that `get_unique_id()` can change and fails on the Web |
| Advertising ids (IDFA, GAID) | need Apple ATT or consent; never for analytics |
| Voice, camera, photos, biometrics, government ids, payment data | special categories and COPPA 2025 additions |
| Absolute file paths in error messages | contain account names; the autoload rewrites them to `user://` and `~` |

Usually acceptable under data minimisation (still pseudonymous data in the EU): the random
session and run ids, build, platform name, language code, settings, gameplay events with
in-game positions, frame-time aggregates and error locations inside `res://`.

## Identifiers

- `session` and `run` are random per launch and per run and never stored between launches, so
  one player's sessions cannot be linked. That keeps funnels and per-session rates, and loses
  retention across days.
- If retention matters, add a random install id kept in `user://` (Android's guidance: a
  privately stored GUID, not a hardware id). Treat it as personal data: only with consent,
  deleted on opt-out, never derived from the device.
- Never key events on an account or platform user id in the same records; link them, if ever,
  on the server under a documented purpose.

## App store declarations

- **Apple.** App Tracking Transparency is needed only to track (linking your data with other
  companies' apps, sites or data for ads or ad measurement, or sharing with data brokers) or to
  read the IDFA; first-party analytics is not tracking. Data that never leaves the device is not
  "collected" for the privacy label; once uploaded, declare Usage Data (product interaction),
  Diagnostics (crash, performance) and any identifier, including what third-party SDKs send.
- **Google Play.** The Data safety form covers data sent off the device; data processed only on
  the device need not be declared. Once uploaded, declare app interactions, crash logs,
  diagnostics and device or other ids (an installation id counts); pseudonymous data is still
  declared. Say how players request deletion.

## Uploading batches

When files must reach a server, keep the local JSONL as the spool and upload it, rather than
sending events one by one:

1. On launch (and every few minutes), pick closed session files (any file but the current
   one), send each as one HTTPS request body (`application/jsonl` is not standardised yet; use
   `application/x-ndjson` or `text/plain`), and delete the file only after a 2xx response.
2. Use one `HTTPRequest` node per request: it refuses a second request while busy, and its
   `timeout` defaults to 0 (never), so set 5 to 10 seconds. Web exports also need the server to
   send CORS headers.
3. Retry later on 408, 429, 502, 503 and 504 with growing delays and honour `Retry-After`;
   never retry a 400. A retry can deliver a batch twice, so the server drops duplicates by
   `(session, seq)`.
4. The server never stores the client IP with events and corrects nothing from `ts`: it orders
   by `seq` and can estimate real time from its own receive time if needed.
5. Upload only after consent, and never from a session the player opted out of.

## Services with Godot 4 SDKs

Checked 2026-12-19 on each project's repository and docs. None of these is required: the
autoload and the analyzer work without a service.

| Service | What it does | Godot SDK | Licence | Self-host | State |
|---|---|---|---|---|---|
| Sentry (`getsentry/sentry-godot`) | crash and error reporting, logs | GDExtension 2.6.1 (2026-12-17), Godot 4.5+, Windows, Linux, macOS, Android, iOS, Web; C# from SDK 2.0 (not on Web) | MIT SDK | backend is source-available (FSL), self-hostable | very active |
| GameAnalytics (`GameAnalytics/GA-SDK-GODOT`) | product analytics, progression and resource events | GDExtension 3.2.0 (2026-10-21), Godot 4.5+, support stated up to 4.7; desktop x86_64 and Android arm64 binaries; no documented C# API | MIT SDK | no, hosted service | active |
| Talo (`TaloDev/godot`, `TaloDev/backend`) | events, stats, saves, leaderboards; queues failed requests on disk | pure GDScript 1.4.0 (2026-12-14), Asset Store lists 4.8 | MIT plugin and backend | yes | very active |
| PostHog (`PostHog/posthog-godot`) | product analytics, flags, errors; opt-in and opt-out calls | pure GDScript 0.1.4, pre-release, Godot 4.5+ | MIT | yes (hobby deployment, unsupported) | experimental |
| Aptabase (`aptabase/aptabase-godot`) | privacy-first event counts | GDScript, Godot 4.2+, no release yet | MIT SDK, AGPL-3.0 server | yes | very early |
| Nakama (`heroiclabs/nakama-godot`) | game backend with an event API; analytics is your server code | GDScript 3.4.0, C# via nakama-dotnet | Apache-2.0 | yes | maintained, old releases |

Not usable: Quiver Analytics (service suspended); Firebase Analytics has no official Godot SDK,
only community Android plugins. Godot itself sends no gameplay telemetry; the editor only
checks for updates, which can be turned off.

How they fit with this skill: keep the autoload as the source of truth and add a forwarder for
one service (call its SDK from `Telemetry.track`, or upload the JSONL to your own backend). An
error service such as Sentry adds native crash dumps and stack traces the autoload cannot
capture. Each SDK sends its own identifiers (GameAnalytics uses IDFV on iOS and advertising ids
unless configured otherwise; Sentry sends a random installation id): read its privacy settings
before enabling it, and gate its initialisation behind the same consent.

## Sources

- GDPR: <https://eur-lex.europa.eu/legal-content/EN/TXT/HTML/?uri=CELEX:32016R0679>
- CJEU Breyer C-582/14: <https://eur-lex.europa.eu/legal-content/EN/TXT/HTML/?uri=CELEX:62014CJ0582>
- ePrivacy Directive (consolidated 2009): <https://eur-lex.europa.eu/legal-content/EN/TXT/HTML/?uri=CELEX:02002L0058-20091219>
- EDPB Guidelines 2/2023 v2.0: <https://www.edpb.europa.eu/system/files/2024-10/edpb_guidelines_202302_technical_scope_art_53_eprivacydirective_v2_en_0.pdf>
- Article 29 WP Opinion 04/2012 (WP194): <https://ec.europa.eu/justice/article-29/documentation/opinion-recommendation/files/2012/wp194_en.pdf>
- UK statistical-purposes exception commencement: <https://www.legislation.gov.uk/uksi/2026/82/regulation/2/made>
- FTC COPPA FAQ: <https://www.ftc.gov/business-guidance/resources/complying-coppa-frequently-asked-questions>
- Apple user privacy and data use: <https://developer.apple.com/app-store/user-privacy-and-data-use/>; privacy details: <https://developer.apple.com/app-store/app-privacy-details/>
- Google Play Data safety: <https://support.google.com/googleplay/android-developer/answer/10787469>; Android identifiers: <https://developer.android.com/identity/user-data-ids>
- OTLP retry rules: <https://opentelemetry.io/docs/specs/otlp/>
- Godot `HTTPRequest`: <https://docs.godotengine.org/en/stable/classes/class_httprequest.html>; `OS`: <https://docs.godotengine.org/en/stable/classes/class_os.html>
- SDK repositories: <https://github.com/getsentry/sentry-godot>, <https://github.com/GameAnalytics/GA-SDK-GODOT>,
  <https://github.com/TaloDev/godot>, <https://github.com/TaloDev/backend>, <https://github.com/PostHog/posthog-godot>,
  <https://github.com/aptabase/aptabase-godot>, <https://github.com/heroiclabs/nakama-godot>

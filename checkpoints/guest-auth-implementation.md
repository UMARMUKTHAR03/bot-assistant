# Guest/auth implementation checkpoints

Baseline release tree: f721c5272f471b38958800ccde6451cc3916a5ca. Local only; no publication.

## Task 1
Account CTA opens configured method surface immediately. Signup intent retained, Back closes to guest; no redundant initial choices. Provider configuration remains fail-closed.
Verification: compact methods 4/4 browser viewports (1363, 500, 390, 320); local HTTPS provider mark availability and fallback 3/3. Actual signup opt-in HTML tested; no credentials or live account used.

## Task 2
Independent, left-aligned ChatTPG dialog with own mascot and visible disclosure, 416px maximum width, 48px method rows, 44px close and clear keyboard focus. Actual local HTTPS dialog geometry, identity, brand-art fallback and focus restoration passed at 1363/390/320 in light/dark.

## Task 3
Same-tab Google is supported only for configured reviewed origins; ordinary deployments still use the functioning popup. The owned button announces the actual handoff and offers an explicit popup retry; it never auto-launches on a stored preference. Browser 2/2 modes, Node redirect suite passed locally. Provider console, live redirect registration and production sign-in mode unchanged; hosted same-tab login not claimed.

## Task 4
The guest email choice opens the real ChatTPG auth route at an email-only step. No address lookup, query-string transfer, storage or password until Continue. Only own ChatTPG password is then accepted with project warning; changing email clears the secret. Existing vs new accounts keep distinct operations. Local browser: both branches, invalid/changed email, initial no requests, clear on submit and recovery cooldown 2 sizes passed. No real signup, password or email delivery; guest chooser itself intentionally credential-free.

## Task 5
Stable method order: Google, Apple, phone, QR, email. Unconfigured options remain unavailable, not linked; verified origin and configuration gate usable options. Neutral symbols until confirmed, existing reviewed Google mark only. Real chooser build and configured/unconfigured branches at four emulated widths passed; no Apple/SMS setup or provider account changes.

## Task 6
Desktop collapsed rail keeps its own branded opener and removes the duplicate floating wordmark. Expanded sidebar retains the name; mobile header unaffected. Checked 1363px/390px, keyboard open/close and focus restoration, resize, draft preservation and centering.

## Task 7
The guest Add menu is at most 236px wide, anchored to Add rather than the whole composer; preserves local guest actions, real configured/gated options and accessible explanations. Actual keyboard traversal including End and focus return, bounds and draft retention passed at 320px touch-emulated and 1363px desktop.

## Task 8
Guest search now uses a concise localized placeholder and a removable chip. A persistent, visible query-only Tavily notice stays beside the composer while that mode is active, rather than disappearing as ordinary status text changes. Local browser tests at desktop/mobile passed for consent visibility, removing/refocusing, no request before submission, query isolation and stop/retry.

## Task 9
Voice keeps a 44px target with its own 32px blue-teal mark; mic remains an independent dictation action. Starter is text-only, 14px/600. Local desktop/mobile actual guest UI tested with synthetic audio for dictation and voice; no real physical microphone, speech quality or live paid service claim.

## Task 10
Desktop sidebar close target 44px, row corners 10px, footer CTA inset; guest prompt uses its own 17px Ask ChatTPG label and retains the existing 768×52 desktop composer. No unnecessary header or personalization copy added. Desktop/mobile responsive test including focus, keyboard and draft retention passed.

## Task 11
Guest title accounts for both static markup and navigation hydration; owned log-in and account-creation titles appear in their respective dialogs, and dismissal restores the former title. Provider titles and startup interstitial remain provider-controlled. Built guest title sequence passed four emulated viewports. A loading screen is not auth success.

## Task 12
Fresh verified test sessions open the normal chat; a saved TOD preference or explicit TOD deep link opens TOD. Explicit new-chat link overrides saved TOD. Five initial-entry cases per desktop/mobile viewport passed on the real local HTTPS app with synthetic authenticated accounts. No workspace interior edits, user settings, private data, or live account consulted. No evidence that the audited Speed account landing on TOD was a default bug.

## Task 13
Checked live-rendered local guest home, responsive sidebar and methods picker at 1363/500/390/320. “Response style” and “tailored to you” did not appear; picker retains one own-service disclosure and one method row per method. No unrelated content or disclosure deleted. The duplicate rail wordmark was reproduced and fixed separately in Task 6; other surfaces are outside this release.

## Task 14
Local release matrix: **19 groups passed (17 browser groups and two non-browser groups)**. Includes eight guest viewport configurations (320–1366px, including short landscape/tablet), keyboard/focus, real local HTTPS session entry and artwork, login/signup and optional capabilities on/off, genuine-provider SDK fixtures, email/reset, QR UI fixtures, guest navigation/settings/plugins/images/files/search/chat/mic, and expired/replaced session handling. Forty-five targeted backend tests passed. File uploads tested only on loopback with synthetic fixtures (no actual user data). The first file-suite invocation was blocked by a missing test import path, not an app failure; corrected runner and reran successfully. New targeted checks are included in existing CI, with no changes to permissions, secrets or deployment triggers.

### Deliberate limits and remaining release gates
- ChatTPG is independent. No OpenAI logos, copied credential/identity pages, or fake capabilities were introduced. Hosted identity provider controls its own screen. The guest methods panel never receives passwords. Email-first is on ChatTPG's real auth route.
- Production Google same-tab login **was not enabled or independently proven** in this change. Default remains the working popup. Same-tab remains fail-closed unless authenticated Google setup, exact authorized canonical origin/callback and transparent server helper are reviewed; validate in staging before changing flags. No provider settings, user accounts or hosting changed.
- Browser viewport input was emulated; no physical mobile device, real microphone/audio quality, real email/SMS/Apple operation, or real new account creation was tested.
- No workspace feature changes beyond first entry (routing verified, not revised). No post-login user content was examined. No GitHub push, Render deploy, security-warning clearance or published link is asserted by this local record.

## Follow-up 1 — Apple
Unconfigured Apple stays unconnected and free-only. Its guest picker row and own-auth detail are accessible info actions, not provider authentication. Specific current-unavailable status on click/Enter; no popup, new platform setup or network requests. Four guest viewports and desktop/compact auth views verified.

## Follow-up 2 — Phone OTP
Real SMS stays disabled unless actually configured; no SMS gateway/payment/dummy codes. Both own info actions now announce which unavailable method was selected, and leave all real methods usable. Full 4 guest widths plus 8 auth viewport/theme cases passed with byte-identical combined source; rebuilt guest verified again after Apple checkpoint.

## Follow-up 3 — first-click QR
On a signed-out guest, choosing the configured QR option now creates and shows a genuine short-lived ChatTPG challenge in the same branded dialog; no separate auth page or duplicate QR selection. Own disclosure and account-approval instructions stay visible. Existing server, directly signed-in phone check, expiry, one-time challenge, exact origin and session issuance unchanged. Compare code and explicit approve occur only on the mobile first-party page. Cancel/back, Escape, close, busy request handling, and abandoned-tab cleanup preserve the guest screen. Real local HTTPS browser test passed: 320px close/Escape, desktop Back, QR bitmap decode, unsigned phone gate, direct approved phone, new correct-owner HttpOnly/Secure session, fresh scan of consumed code rejected. Four guest sizes and local QR expiry acceptance also passed. Actual phone/device and public deployment remain a separate verification.

## Follow-up 4 — free email lifecycle
The existing guest email choice goes to a purpose-specific, visibly independent ChatTPG auth document: address first (no lookup or transmission until actual auth), then own password with the explicit warning; not a repeated method chooser. Keep this credential boundary and Firebase provider-hosted email actions. Actual live public config observed: signup enabled, verificationMail false, emailActionReturnEnabled false. The default Firebase email verification and reset path therefore remains available; custom Brevo is disabled and unnecessary for free-only setup. Optional return-link flag requires separately reviewed authorized exact origin and actual completion-page behavior. No paid setup or configuration change.

Real local HTTPS UI and backend account exchange passed with synthetic SDK/email provider: new signup requested one verification email; unverified state issued no workspace account/session; verified profile created one owner; fresh login opened same owner; reset reported generically and respected cooldown; simulated provider reset made prior password fail and new password enter the same workspace. Additional email-first browser 2/2, exact origin gate 2/2, provider reset/verification return tests 4/4 passed. No real account creation, email, action code, physical device or external provider delivery. Live delivery, link completion and login after reset still require explicit owner-approved test mailbox access.

## Follow-up 5 — remove redundant Google method chooser
The initial Log in/Sign up CTA stays on the guest page and opens one distinct ChatTPG methods dialog. Google does not copy provider UI or collect credentials. If the user actually selects Google with the reviewed same-tab flag, the short-lived separate click handoff consumes once on the real owned auth endpoint; it requires fresh trusted guest action, exact signup intent, normal path/no query, first-party origin-only referrer and current server-confirmed redirect capability. This permits the existing genuine Firebase redirect to run during the explicitly requested transition, without displaying another method chooser. Ordinary preference, a direct load, missing/wrong/stale/future handoff, unreviewed config or reload do not auto-launch. Popup is never auto-opened; it is a deliberate fallback choice, with 'Other sign-in methods'. Existing provider SDK, token verification, redirect helpers, and session/server gates are unchanged. Local browser 3 positive/fallback cases and negative handoff guard cases passed; existing 2 mode browser cases and 6 redirect guards passed. Actual Google account chooser/return requires live confirmation. Email remains a purpose-specific secure own credential step, not a guest credential form.

QR expiry and active-session follow-up: real local 5-second challenge test shows countdown expiry, focuses explicit reissue, produces a new code, cancels on Back, and declines creation for an already signed-in browser without replacing or revoking its existing session. Added to CI QR browser suite; normal production 120-second limit unchanged.

### Follow-up release matrix (final)
22/22 local regression groups passed (20 browser groups, 49 targeted backend tests, 10 Node SDK/provider tests). Includes responsive 8-width guest, enabled/disabled signup and provider flows, same-page QR actual local HTTPS expiry/approval/consent/consumed scan/existing session, Google explicit reviewed handoff + fallback/invalid hints, own email signup/verification/reset, guest tools, mic fixtures, and workspace-entry/session isolation. The unchanged 3-second PDF test endpoint timed out once while Chromium suites ran concurrently; backend rerun isolated passed all 49. Runner now keeps that group separate from browser load. Full group logs and original timeout preserved separately. All follow-ups retain independent branding and genuine provider/session safeguards. No real accounts, credentials or emails contacted; no Apple/paid SMS setup; no actual external Google callback, physical QR scan, email delivery/action-link, or security-warning clearance implied. GitHub push/CI, existing Render deployment and live validation are separate release steps.

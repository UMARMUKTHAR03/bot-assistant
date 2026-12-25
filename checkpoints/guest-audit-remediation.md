# Guest audit remediation
Baseline equivalent to production c704ac4 (source tree 62368042561464242b8485a12b3b002ba1499476). Scope: guest, intermediate auth, first workspace entry; no signed-in interior change, external credentials, new providers, paid tier, or third-party auth imitation.

## Phases / report tasks
1. P0 F01 — existing same-tab Google explicit click, proper Back/fallback, security guards re-tested; no duplicate change.
2. P0 F02 — owned route login/signup mode transitions, fresh safe form rather than reusing handlers closed over old mode; direct invalid/reset-like fragment cannot trigger reset, provider, or password bypass. c434a5c + 72358df. Actual mode Back/Forward, clean secrets, pending marker invalidation, seven redirect unit guards, trust and handoff fixtures.
3. P0 F03 — constrained DOM-node-only formatting and plaintext share, raw bounded context preserved. 9d515a3; two-width lifecycle/malformed HTML and link tests.
4. P0 F04 — branded 404 on specifically eligible simple unknown HTML document navigation; never route around auth, callbacks, protected assets or internal headers. 34932ca + f5451c0; actual isolated HTTP status matrix.
5. P0 F05/F25 — correct Tamil visible legacy brand, accurate localized legal footer and larger touch links. ded6292; four-width Settings, six trust contexts.
6. P0 F11 — search mode announcement remains accessible, no duplicate visible label. 569ff7a; real consent UI, synthetic query/retry lifecycle.
7. P1 F24 — meaningful interactive borders >=3:1 tested, decorative separators untouched. 0d5bd32; F08/F23 deliberate independent semantic colors and owner requested System Light + manual Dark/Black.
8. P1 F09/F10/F37 — intentional distinct independently branded address-only dialog, protected credentials, provider-specific and legal surfaces; not a reason to make them identical or remove secure boundaries. F36 external Google/browser early-paint remains unverified; own theme first-paint tested locally.
9. P1 F07/F19 — intrinsic padded translated account pills, mobile centered hero. b6620be. F20 remains signed-out auth-gated search without exposing private chats.
10. P1 F06 — own Appearance/Dictation row feedback. ba42570. Existing grouped Settings and heading hierarchy F21/F22 verified.
11. P1 F16/F17/F18 — one primary real guest research action, + opens same opt-in brief, dark Run visually clear. c4f3412. F12 intentionally preserves transparently labeled saved directory and separately supported tools.
12. P2 F13/F14/F15 — conversation topic available to accessibility without duplicate first raw prompt, sensible heading hierarchy, accurate text-only assistant capabilities, persistent independent/legal footer. 6bec109.
13. P2 F27/F28/F29/F30/F31/F33 — 89824d5; truthful automatic/manual Voice processing and cancel, distinguish Privacy and Data use, correct Help privacy route/disabled affordance, guest capacity feedback/radius, unknown panel normalization, active-panel keyboard skip. Already fixed F26/F32/F34 tested in lifecycle/visual/Share/directory suites. F38 mobile font-size measured in Chromium emulation; physical iOS autofocus zoom unverified.
14. P3 F35 — free Render idle cold-start remains the known infrastructure tradeoff. A prior read observed cold-start 503 then warm response; no measured multi-sample timing SLA and no paid/keepalive change.
15. P3 — exact-source integrated regression with new hash and DPR1 audit suites. 1440/768/390/320 CSS pixel widths, desktop/tablet/mobile Chromium emulation, English/Tamil, Light/Dark/Black, owner System Light despite OS-dark. No physical devices, real account login, provider credentials, email delivery, search, microphone capture or connector request performed in these fixtures. Prior owner manual QR/email pass remains separate evidence.

Status classifications: six existing fixed F01,F21,F22,F26,F32,F34; 22 remediated scoped findings F02,F03,F04,F05,F06,F07,F11,F13,F14,F15,F16,F17,F18,F19,F24,F25,F27,F28,F29,F30,F31,F33; eight deliberate differences F08,F09,F10,F12,F20,F23,F35,F37; two physical/external limitations F36,F38. Section 9 real-provider/device/after-login scope remains separate.

Final narrow visual refinement (F07): use the concise natural Tamil Login label, preserve whole-word wrapping in the header and keep both accessible account controls. Confirm actual single-line Login text in 1440/768/390/320 DPR1, English/Tamil with Light/Dark/System OS-dark matrix; 320 screenshot shows both account labels on one line after the row reflow. No auth/provider logic changed.

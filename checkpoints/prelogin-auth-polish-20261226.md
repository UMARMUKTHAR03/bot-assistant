# Pre-login & Auth Polish Checkpoint (2026-12-26)

Baseline: GitHub `main` commit `65c79e81e5d9ca036a00e1e5ad6933f305dd8d0e`.
Branch: `audit/prelogin-auth-polish-20261226` (LOCAL ONLY — not pushed, not merged, not deployed).
Scope: Signed-out guest homepage through first workspace entry, guest Settings, Plugins default view, Privacy/Data use separation, auth modal, dedicated `/auth/firebase/login` intermediate pages, mobile/tablet/desktop parity, and branded 404. No interior signed-in workspace redesign, no fake providers, no real credentials, no new external hosts, no paid resources, no folder restructuring.

## Resolved Design & Auth Boundaries
- Preserved visibly independent ChatTPG branding and `"not an OpenAI service"` disclosure on guest, modal, dedicated auth, and 404 surfaces.
- Preserved `System = Light` (even under OS dark preference) and separate `Black` (`#000000` / `#0d0d0e`); synced `/auth/firebase/login` Dark (`#212123` / `#18181a`) and Black (`#000000` / `#0d0d0e`) tokens with the guest app.
- Unified primary brand accent to one slate-teal token (`#246368` Light / `#7ec7c1` Dark & Black), with `6.84:1` (Light) and `9.21:1` (Dark/Black) foreground contrast.
- Kept Apple and Phone sign-in visible as separate, clearly labeled unavailable informational controls (never initiating Apple/Phone auth, OTP, or credential collection).
- Kept `googleRedirectEnabled` fail-closed origin/referrer/marker guards, `validModeHashes` allowlist, zero-script CSP on `web/public-not-found.html`, and strict `default-src 'self'` CSP intact.

## Local Commit Checkpoints (vs `65c79e8`)
1. `cd2c7bf` — Guest IA defaults (`Plugins` -> 10 supported tools, archive secondary tab `"Reference directory archive"`), Settings `Data controls` shield icon, missing Tamil translations, differentiated `Privacy` vs `Data use`.
2. `22cc5c0` — (Auth-flow) Modal `Create account` / `Already have an account? Log in` mode switch, UI-only `method:"reset"` `"Forgot password?"` handoff hint, `#auth-modal-footer` (Firebase note + `Terms`/`Privacy`/`Data use`), `placeholder="you@example.com"`, matching `20x20px` lock/phone icons on `/auth/firebase/login` unavailable rows.
3. `08e26e0` — Keep dynamic research flag truthfulness on differentiated Guest privacy page.
4. `cff8787` — Keep concise voice pause disclosure on differentiated Guest privacy page.
5. `721a582` — (Visual) Unified `#246368`/`#7ec7c1` accent, synced Dark/Black tokens, shared `442px` rounded Auth Card, `16px` Settings cards & `h2>h3`, centered destination intros, uniform `13px` footer, `320px ta` starter wrap fix, `<=767px` 2-line hamburger & hidden `#iphone-sidebar-search`, `<=420px` hide header Signup (reachable via `#mobile-home-signup` in drawer), Voice `20px`/`#0007`, dark-mode 404 card & pill.
6. `d69d81a` — Update 7 browser tests for approved `<=420px` signup placement and guest drawer search parity.
7. `6db7e0e` — Restore `12px` border-radius on `#auth-project` disclosure.
8. `5655991` — Guard `#mobile-home-signup` CSS rule against `[hidden]` and close drawer in compact auth test.
9. `c124c71` — (Auth focus) Restore focus to a visible control when closing the modal after mobile `<=420px` `#signup` return.
10. `4b0355f` — Fix loop variable and mobile signup return focus check in `tests/browser_auth_return_state.py`.
11. `fdedc7d` — Restore `26px` pill border-radius on `52px` `#composer`.
12. `4993f80` — Update `browser_auth_return_state`, `browser_guest_navigation`, `browser_protected_auth`, and `browser_guest_auth_startup` for approved IA and mobile parity.
13. `8397b29` — Compact guest auth modal vertical rhythm (`444x595.4px` desktop, within `620px` budget; `>=48px` auth method rows preserved).
14. `5d5e6c6` — Guard `#mobile-home-signup` visibility check by `data-guest-auth` in `tests/browser_guest_responsive.py`.
15. `853edf0` — Fix `body.oxygen-auth` `--action` override so Dark/Black `Continue with email` uses exact `#7ec7c1`/`#0d2221`, fix `#auth-form[data-protected-choices]` specificity so `Apple sign-in`/`Phone sign-in` labels align start at `0.93rem`, replace rounded corner border horns with flat inset box-shadow strips.

## Verification Summary (Synthetic Local Fixtures Only)
- JS syntax (`node --check`): 7/7 modified JS files PASS.
- Node unit tests (`node --test`): 24/24 PASS (`test_drive_picker`, `test_email_action_return`, `test_google_redirect_guard`).
- Browser suites PASS: `browser_auth_layout` (8/8), `browser_auth_trust` (6/6), `browser_compact_auth_art` (3/3), `browser_compact_auth_methods` (4/4), `browser_auth_return_state` (2/2), `browser_guest_email_handoff` (4/4), `browser_guest_navigation` (5/5), `browser_guest_responsive` (8/8 default-off build), `browser_guest_settings_layout` (4/4), `browser_guest_visual_destinations` (16/16), `browser_guest_logos` (2/2), `browser_guest_gallery_catalog_actions` (4/4), `browser_qr_handoff` (PASS with Git `openssl.exe`), `browser_google_handoff` (4/4), `browser_auth_hash_modes` (2/2), `browser_guest_chat` (2/2), `browser_guest_search` (2/2), `browser_guest_research_preview` (3/3 default-off build), `browser_guest_research` (2/2), `browser_guest_auth_startup` (2/2), `browser_guest_audit_ui` (4/4 DPR 1.0), `browser_protected_auth` (5/5), `browser_email_steps` (2/2), `browser_auth_reset` (2/2), `browser_google_mode` (2/2), `browser_guest_mic` (2/2), `browser_guest_images` (2/2), `browser_guest_plugin_search` (2/2), `browser_guest_locale_placeholder` (2/2).
- Environment-limited / host-specific (not regressions from this branch):
  - `test_guest_files` (3 tests) & `browser_guest_files`: host lacks bounded PDF parser binary (`503 Bounded PDF parser unavailable on this host.`).
  - `browser_email_journey`, `browser_appearance_bridge` (all first-paint theme checks PASSED beforehand), `browser_workspace_boot_navigation`: Playwright Python `wait_for_function("() => ...")` string eval blocked by strict `default-src 'self'` CSP (`EvalError`).
  - 16 Python unit test teardown errors (`PermissionError: [WinError 32]` on `accounts.sqlite3` inside `TemporaryDirectory.cleanup()` on Windows; functional assertions passed).
  - `docker compose config -q`: skipped (`docker` CLI not installed on this Windows host).
- Evidence: 35 AFTER DPR 1.0 screenshots (`Denied/external requests: []`) and 8 before/after comparison sheets stored outside repo in conversation artifacts directory.

## Security Review (Diff `65c79e8..853edf0`)
- Zero new external URLs/hosts/CDNs/scripts/fetch calls.
- Zero `innerHTML`, `outerHTML`, `document.write`, `eval`, or `new Function` additions.
- Zero CSP, framing, referrer, cookie, or server route changes.
- `method:"reset"` is UI-only (shows polite hint on login mode only, never triggers reset email automatically, never writes credentials to URL/storage).
- Zero fake Apple/Phone auth requests or OTP collection.

## Unverified / Manual Checks Before Publication
- Real Google OAuth popup & redirect flows with live Firebase account.
- Real email/password signup, email verification, and password reset inbox delivery.
- Physical second-device QR scan and approval handoff.
- Physical iOS Safari autofocus zoom, soft-keyboard viewport behavior, and Android touch scrolling.
- Render free-tier cold-start timing and live production headers.
- Interior signed-in workspace UI (explicitly out of scope for this phase).
- Re-run full Linux CI (including bounded PDF parser and `wait_for_function` tests) after review approval before merging/deploying.

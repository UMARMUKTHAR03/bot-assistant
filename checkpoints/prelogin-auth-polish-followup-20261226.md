# Pre-login & Auth Polish Follow-up Checkpoint (2026-12-26)

Continuation of `audit/prelogin-auth-polish-20261226` from `8d6fc5d7fe6ab901932fec48ceba3853232fcda8` (Dot independently verified matching trees against `main` `65c79e81e5d9ca036a00e1e5ad6933f305dd8d0e`).
LOCAL ONLY — not pushed, not merged, not deployed.

## Follow-up Commits (above `8d6fc5d`)
1. `0387c3f` — Fix legal-link (`Terms`, `Privacy`, `Data use`) focus & `document.title` restoration when closing the guest auth modal (`skipAuthFocusRestore` flag in `guest/public-preview/unified-guest-router.js`; normal `Escape`/`Back`/`×` close still restores focus to `Log in`). Added persistent regression suite `tests/browser_auth_modal_links.py` at `1440×900`, `390×844`, and `320×568` covering normal close focus, legal-link focus + title past queued close event (`120ms`), in-modal login↔signup switching from both fresh `/` and `#home`, and `Forgot password?` reset handoff (stale email handoff cleared, email-only step shown, zero automatic email sends or POST/external requests).
2. `c600172` — Remove contradictory `@media (prefers-color-scheme: dark)` override on `.oxygen-404` in `web/css/login.css`. The zero-script `404` page stays intentionally light (`color-scheme: light`, `rgb(255, 255, 255)` background, `rgb(24, 24, 27)` text) under both OS Light and OS Dark, consistent with `System = Light` and the strict zero-script CSP (`default-src 'none'; style-src 'self'; frame-ancestors 'none'; form-action 'none'; base-uri 'none'`).
3. `fa05a95` — Refine `Privacy` and `Data use` wording in `guest/before-login/scripts/navigation.js` to accurately cover optional live dictation clips, Voice pause/resume/stop lifecycle, and ChatTPG-owned same-origin QR ticket handoff backed by verified Firebase authentication, without inventing retention guarantees.
4. `2de0338` — Serve local `provider-art/*` assets cleanly and assert `signupEnabled=false` hides in-modal `Create account` (while retaining `Forgot password?`) in `tests/browser_auth_modal_links.py`.

## Verification Summary (Synthetic Local Fixtures Only)
- JS syntax (`node --check`): `unified-guest-router.js` and `navigation.js` PASS.
- Node unit tests (`node --test`): 24/24 PASS (`test_drive_picker.mjs`, `test_email_action_return.mjs`, `test_google_redirect_guard.mjs`).
- Contract unit tests: 4/4 PASS (`test_guest_frame_headers`, `test_guest_text_contract`).
- No-script 404 check: OS Light and OS Dark both compute `rootScheme: "light"`, `bodyScheme: "light"`, `bodyBg: "rgb(255, 255, 255)"`, `bodyColor: "rgb(24, 24, 27)"`, `scripts: 0`.
- Browser regression suite (16/16 PASS): `browser_auth_modal_links` (3/3: `1440×900`, `390×844`, `320×568`), `browser_guest_navigation` (5/5), `browser_compact_auth_methods` (4/4), `browser_compact_auth_art` (3/3), `browser_auth_return_state` (2/2), `browser_guest_email_handoff` (4/4), `browser_auth_layout` (8/8), `browser_auth_trust` (6/6), `browser_guest_audit_ui` (4/4 DPR 1.0), `browser_guest_auth_startup` (2/2), `browser_guest_settings_layout` (4/4), `browser_guest_visual_destinations` (16/16), `browser_protected_auth` (5/5), `browser_auth_hash_modes` (2/2), `browser_google_handoff` (4/4), `browser_qr_handoff` (PASS with Git `openssl.exe`).

## Preserved Guardrails & Scope
- Independent ChatTPG branding and disclosures preserved; zero cloned credential wording/logos.
- `System = Light` and separate `Black` preserved; zero JS added to 404; zero CSP/header/cookie/route/provider weakening.
- Zero external hosts, zero real credentials/OTPs/approvals, zero paid resources, zero push/deploy.

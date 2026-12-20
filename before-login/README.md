# Oxygen before-login preview

Oxygen’s signed-out interface is isolated from the existing signed-in app. This directory does not install a server route or replace the production entry point.

## Run the UI

From this directory, run `python -m http.server --bind 127.0.0.1 8000` and open **http://127.0.0.1:8000/index.html**. Serve the whole directory, not just the HTML. No compile step, credentials, API key, or remote assets are required.

- **`index.html`**: page markup, dialogs, controls, and the ordered script entry points.
- **`styles/oxygen.css`, `assets/`**: layout, breakpoints, colors and original Oxygen/GitHub/Drive artwork. Provider marks identify their named services, not a live integration.
- **`scripts/`**: separate implementations for navigation, sidebar, menus/dialogs, composer, Images, guest Settings, Plugins, sign-in preview and reply actions. The classic scripts execute in the order shown in the page.
- **`data/plugin-catalog.js`**: 1,316 unique recovered plugin records and 21 category overviews. It is a partial reference catalog, not evidence of 1,316 live integrations or the later larger catalog.
- **`data/ui-text.js`**: guest-interface translations. Catalog names are preserved as recorded.
- **`phone-check.html`, `phone-check.js`**: repeatable, same-origin phone UI checks. Open the page on a portrait phone at its own trusted test URL. The result stays on-device until copied.
- **[UI checklist](UI-CHECKS.md)**: scope and interactions.

## Repeat the browser checks

With Node.js, Playwright and its Chromium browser installed, run `node tests/ui-smoke.cjs`. The script serves the real files on a temporary loopback port, tests the desktop entry point and both phone viewport profiles, and fails on JS/CSP/HTTP errors or unexpected network requests. If using an existing Playwright module or Chromium binary, set `PLAYWRIGHT_MODULE` and/or `CHROMIUM_PATH`. Chromium phone emulation is **not** a fresh physical-device or Safari engine test.

**Scope:** Local preview behavior is interactive; replies, web search, plugin connections, dictation and authentication are demonstrations rather than live services. Nothing here collects credentials or mic audio. Real Mic, Chat/Search and Sign-up/Login have separate integration and end-to-end checks before final release.

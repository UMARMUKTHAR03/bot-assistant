# Oxygen screenshot gallery

The README screenshots demonstrate the rendered Oxygen web interface, not a native iPhone app. The sample response is deliberately deterministic. Current public gallery files named `native-*` use isolated local accounts and fixtures; the prefix denotes the scope of a mobile/native-reference comparison, **not** a native binary. The current `release-*` guest/authentication, `plugins.webp`, `space.webp` and `skydive.webp` examples are local fixture captures refreshed with the integrated UI. Other historical workspace examples may represent an older interface. None should be interpreted as today's live provider output.

| Capture | Recorded viewport |
| --- | --- |
| `native-desktop-*` | 1363 × 936, Chromium |
| `native-phone-*` | 390 × 844, Chromium mobile and touch emulation |

The screenshots are reproducible from the repository root. Guest and auth sources live under [guest/](../../guest/), while the screenshot harness drives the signed-in [web/](../../web/) UI. The root-level capture command has not changed:

```sh
python -m pip install -r requirements.txt
python -m playwright install chromium
python -m scripts.readme_screens
```

Guest and authentication examples use built guest assets and the synthetic auth fixture; the displayed QR is an intentionally non-transferable fixture code. Plugin, Space and Skydive fixture journeys verify actual rendered controls with synthetic records and no provider traffic.

If using a locally installed Chromium executable, set `OXYGEN_TEST_CHROMIUM` to its path. This script starts a local-only server on an ephemeral port with a temporary account database and synthetic model/microphone fixtures. Outbound browser requests are blocked. It does not sign in to the hosted service, use an operator key, or record physical audio.

An existing historical screenshot such as `weather.webp` may display a dated response. That is an illustrative output, not a current forecast or proof of production capability. Any screenshot update should avoid personal data, passwords, tokens, or private conversations, and must label provider/hardware simulation clearly.

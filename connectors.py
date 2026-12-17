"""Real integrations and honest plugin status for Dot connectors."""

import httpx


def send_slack_message(webhook_url, text, title=None):
    url = (webhook_url or "").strip()
    if not url.startswith("https://hooks.slack.com/"):
        raise ValueError("Configure a valid Slack Incoming Webhook URL (https://hooks.slack.com/...) first.")
    clean = " ".join((text or "").split())
    if not clean:
        raise ValueError("Enter a message to send to Slack.")
    payload = {"text": f"*{title}*\n{clean}" if title else clean}
    try:
        resp = httpx.post(url, json=payload, timeout=12.0)
    except httpx.HTTPError as exc:
        raise RuntimeError(f"Could not reach Slack webhook: {exc}") from exc
    if resp.status_code != 200:
        raise RuntimeError(f"Slack webhook returned HTTP {resp.status_code}.")
    return True


def plugin_catalog(config, *, scheduler_count=0, browser_active=False, tts_caps=None):
    cfg = config or {}
    tts_caps = tts_caps or {}
    search_provider = cfg.get("search_provider", "builtin")
    search_key_ok = bool(cfg.get("search_api_key"))
    search_ready = search_provider == "builtin" or search_key_ok
    return [
        {
            "id": "web_search",
            "name": "Web Search",
            "description": (
                f"Using {search_provider.title()} API"
                if search_provider != "builtin" and search_key_ok
                else "Built-in BBC News/Cricket & Wikipedia; add Brave/Tavily/Serper key for full web"
            ),
            "connected": search_ready,
            "kind": "configurable",
        },
        {
            "id": "browser",
            "name": "Your dot's browser",
            "description": "Live Chromium browser session with Take over control",
            "connected": True,
            "active": browser_active,
            "kind": "local",
        },
        {
            "id": "slack",
            "name": "Slack Webhook",
            "description": "Send Dot summaries or alerts directly to a Slack channel",
            "connected": bool(cfg.get("slack_webhook_url")),
            "kind": "configurable",
        },
        {
            "id": "scheduler",
            "name": "Reminders & Background Tasks",
            "description": f"{scheduler_count} scheduled task(s) stored in local SQLite",
            "connected": True,
            "kind": "local",
        },
        {
            "id": "voice_tts",
            "name": "Multilingual Voice (TTS)",
            "description": (
                "Edge/OpenAI neural voice active"
                if tts_caps.get("openaiTtsReady") or tts_caps.get("edgeTtsInstalled")
                else f"Local speech synthesis ({', '.join(tts_caps.get('localLanguages', ['en']))})"
            ),
            "connected": True,
            "kind": "local",
        },
    ]

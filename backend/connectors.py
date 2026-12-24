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
    local_voices = sorted(tts_caps.get("localLanguages") or [])
    voice_mode = cfg.get("tts_mode", "auto")
    openai_configured = bool(tts_caps.get("openaiTtsReady"))
    edge_installed = bool(tts_caps.get("edgeTtsInstalled"))
    voice_ready = (
        openai_configured if voice_mode == "openai" else
        edge_installed if voice_mode == "edge" else
        bool(local_voices) if voice_mode == "local" else
        bool(local_voices or openai_configured or (edge_installed and cfg.get("allow_cloud_tts")))
    )
    if voice_mode == "openai":
        voice_description = "OpenAI voice configured; actual response depends on provider" if voice_ready else "OpenAI voice is not configured"
    elif voice_mode == "edge":
        voice_description = "Edge speech engine installed; actual response depends on provider" if voice_ready else "Edge speech engine is not installed"
    elif local_voices:
        voice_description = f"Local speech synthesis ({', '.join(local_voices)})"
    elif voice_ready:
        voice_description = "Cloud speech configured; availability depends on provider"
    else:
        voice_description = "No speech engine available in this installation"
    return [
        {
            "id": "web_search",
            "name": "Web Search",
            "description": (
                f"Using {search_provider.title()} API"
                if search_provider != "builtin" and search_key_ok
                else "Built-in BBC News/Cricket & Wikipedia"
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
            "description": f"{scheduler_count} scheduled task(s) saved in your ChatTPG workspace",
            "connected": True,
            "kind": "local",
        },
        {
            "id": "voice_tts",
            "name": "Multilingual Voice (TTS)",
            "description": voice_description,
            "connected": voice_ready,
            "kind": "local",
        },
    ]

"""Opt-in, single-destination Workers AI adapter. No account/session access."""
import base64
import io
import json
import re
from time import monotonic

import httpx

from guest_features import GuestFeatureError, validate_image_request

MAX_IMAGE = 3 * 1024 * 1024
MAX_JSON = 4 * ((MAX_IMAGE + 2) // 3) + 16384
MODEL = "@cf/black-forest-labs/flux-1-schnell"


def configured_images(env):
    mode = env.get("OXYGEN_GUEST_IMAGES", "")
    if not mode:
        return None
    account = env.get("OXYGEN_CF_ACCOUNT_ID", "")
    token = env.get("OXYGEN_CF_AI_TOKEN", "")
    if (mode != "cloudflare-free" or env.get("OXYGEN_CF_FREE_PLAN_REVIEWED") != "1"
            or not re.fullmatch("[a-f0-9]{32}", account)
            or not re.fullmatch(r"[A-Za-z0-9_.-]{16,256}", token)):
        raise ValueError("Image generation requires a reviewed Free account and complete server configuration.")
    return CloudflareImages(account, token)


def image_prompt(data):
    req = validate_image_request(data)
    if (set(data) - {"prompt", "aspectRatio"} or req["aspectRatio"] != "auto"
            or any((ord(c) < 32 and c not in "\t\r\n") or 0xD800 <= ord(c) <= 0xDFFF for c in req["prompt"])):
        raise GuestFeatureError("Supply only an image description; custom sizes and reference photos are unsupported.")
    return req["prompt"]


def validated_result(encoded):
    from PIL import Image, UnidentifiedImageError

    try:
        if not isinstance(encoded, str) or len(encoded) > 4 * ((MAX_IMAGE + 2) // 3):
            raise ValueError
        raw = base64.b64decode(encoded, validate=True)
        if not (0 < len(raw) <= MAX_IMAGE):
            raise ValueError
        # Never serve the opaque provider body: only one bounded decoded raster.
        with Image.open(io.BytesIO(raw), formats=("JPEG", "PNG")) as im:
            if max(im.size) > 2048 or min(im.size) < 1 or im.width * im.height > 2048**2 or im.n_frames != 1:
                raise ValueError
            rgb = im.convert("RGB")
            rgb.info.clear()
            out = io.BytesIO()
            rgb.save(out, format="JPEG", quality=90)
        raw = out.getvalue()
        if len(raw) > MAX_IMAGE:
            raise ValueError
        return {"mimeType":"image/jpeg", "dataBase64":base64.b64encode(raw).decode("ascii"),
                "bytes":len(raw), "isFixture":False}
    except (ValueError, TypeError, OSError, SyntaxError, Image.DecompressionBombError, UnidentifiedImageError):
        raise GuestFeatureError("Provider returned an unsupported image.", 502) from None


class CloudflareImages:
    def __init__(self, account, token, *, transport=None):
        self.url = f"https://api.cloudflare.com/client/v4/accounts/{account}/ai/run/{MODEL}"
        self._token = token
        self._transport = transport  # Injectable offline transport; never supplied by the browser.

    def generate_image(self, data):
        prompt = image_prompt(data)
        deadline = monotonic() + 45
        try:
            with httpx.Client(transport=self._transport, follow_redirects=False,
                              trust_env=False, timeout=httpx.Timeout(35, connect=5)) as client:
                with client.stream("POST", self.url, headers={"Authorization":"Bearer " + self._token,
                        "Accept":"application/json", "Accept-Encoding":"identity"},
                        json={"prompt":prompt, "steps":4}) as res:
                    if res.status_code == 429:
                        # Workers AI 429 covers both rate/allocation limits and transient
                        # capacity; the status alone does not identify which.
                        raise GuestFeatureError("Image provider is limiting requests.", 429,
                            reason="provider_limited", retry_after=res.headers.get("Retry-After"))
                    if res.status_code in (408, 504):
                        raise GuestFeatureError("Image provider timed out.", 504, reason="provider_timeout")
                    if res.status_code != 200:
                        raise GuestFeatureError("Image generation unavailable.", 503)
                    length = res.headers.get("Content-Length")
                    if (res.headers.get("Content-Type","").split(";")[0].lower().strip() != "application/json"
                            or res.headers.get("Content-Encoding","identity").lower() != "identity"
                            or length is not None and (not re.fullmatch("[0-9]{1,8}",length) or int(length)>MAX_JSON)):
                        raise ValueError
                    buf = bytearray()
                    for chunk in res.iter_bytes():
                        if monotonic() > deadline or len(buf) + len(chunk) > MAX_JSON:
                            raise ValueError
                        buf.extend(chunk)
            payload = json.loads(buf)
            # Run-model's HTTP 200 schema permits a result without the common
            # success flag. Explicit errors/failure are never a valid image.
            if (not isinstance(payload, dict) or payload.get("success", True) is not True
                    or payload.get("errors", []) != [] or not isinstance(payload.get("result"), dict)):
                raise ValueError
            return validated_result(payload["result"].get("image"))
        except GuestFeatureError:
            raise
        except httpx.TimeoutException:
            raise GuestFeatureError("Image generation timed out.", 504, reason="provider_timeout") from None
        except (httpx.HTTPError, ValueError, TypeError, RecursionError, OSError):
            raise GuestFeatureError("Image generation unavailable.", 502) from None

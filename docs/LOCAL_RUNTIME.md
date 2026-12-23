# Run Oxygen on your computer

Use the [hosted demo](https://bot-assistant-umarmukthar03.onrender.com/) with no installation, **or** clone the repo and run your own Oxygen workspace. The local workspace has its own sign-in and storage. It does not require the hosted service, its Firebase/Turso settings, or the maintainer's API keys. It is not the public guest interface. Do not expose a development copy or the Ollama port to the Internet.

| On your computer | Where the work happens | What you need |
| --- | --- | --- |
| Chat and dictation | Ollama and multilingual Whisper run on your machine. No per-request provider quota. | Initial downloads; CPU, memory, disk, power. Keep online research off for local use. |
| Local workspace + your API key | Your local backend sends the selected context to OpenAI or Google Gemini. **Not offline**; your provider's quota, rates and retention policies apply. | A local account and your own supported key. Never paste a key in chat. |
| Images | Text posters are available offline. Generating a scene requires an explicit image backend; understanding an uploaded photo uses a separate vision model. | Optional native SD 1.5 setup below for scene generation. No weights ship in Git. |

## Start here

1. `git clone https://github.com/UMARMUKTHAR03/bot-assistant.git`, then `cd bot-assistant`.
2. **Windows/macOS/Linux via Docker Compose:** in a clean checkout with no env overrides run `docker compose config -q`, then `docker compose up -d --build`. Allow time for first-time image and model downloads. Open `http://127.0.0.1:3000` and create your own local account. `docker compose exec ollama ollama list` shows installed tags. `docker compose down` stops the stack and keeps the volumes. Do **not** add `-v` unless you mean to erase the local accounts and models. The pull step can need Internet on later starts; this is not an air-gapped installation guarantee.
3. **Windows native:** install Git, Python 3.12 and [Ollama](https://ollama.com/download/windows); start Ollama. In PowerShell run `.\scripts\windows\setup.ps1`, then `.\scripts\windows\start.ps1 -Accounts`. Open `http://127.0.0.1:8000`. **Native Linux:** follow the [Python setup](../README.md#linux-with-python), and start with `python app.py --accounts --host 127.0.0.1`. On macOS we recommend the Compose instructions; native Mac qualification is pending.
4. **Native readiness:** from the repo root run `python scripts/local_readiness.py --probe-ollama` in the app's active venv (Windows: `.\.venv\Scripts\python.exe scripts\local_readiness.py --probe-ollama`). It checks for local Whisper assets, lists the configured Ollama model through loopback only, and reports `off` / `unavailable` / `configured` for local image generation. Omit `--probe-ollama` for a no-network inspection. Exit 1 means a required or explicitly enabled capability did not pass its preflight. This does not send prompts, record audio, read keys or prove real inference. For your first hands-on check, send a short chat, then dictate and review a non-sensitive phrase before sending.

CPU chat targets `qwen3:1.7b` (about [1.4 GB](https://ollama.com/library/qwen3:1.7b)); Compose also includes `qwen3:0.6b`. The local [Whisper Base](https://github.com/ggml-org/whisper.cpp#memory-usage) model is 142 MiB. The repo suggests 8 GB or more system RAM for the basic CPU setup, not for diffusion; actual speed depends on hardware. Browser/system speech playback can use a remote voice; choose an installed local voice for on-device playback. Web search requires the Internet.

### Connect your own key (optional)

**The public hosted site does not accept personal model API keys or manual connector access tokens.** Hosted chat uses the operator-configured provider. The controls below are for your local installation, including Compose with its loopback-only port publication. Do not publish that local port through a reverse proxy or tunnel. A provider key is not your account password.

Sign in to your **localhost** account. Open **Settings → General → Model & API**, choose OpenAI or Google Gemini, enter your own restricted key and select **Get models**. Fetching the list contacts that provider. Choose a model and search setting; only enable cloud speech if you want recordings sent separately. Select **Connect**. A selected key is kept in the local server's memory for this login for up to six hours and is not saved in the browser, Git or SQLite. **Disconnect**, logout and restart clear the connection; chat returns to the local default. No provider account or card is needed for local chat. Personal chat keys do not authorize image generation. In the local account workspace, inherited generic cloud keys are ignored for image creation: choose the local diffusion adapter or explicitly request an offline text poster. A separately configured nonlocal host keeps its operator-managed image policy. Legacy `python app.py` without `--accounts` is a different single-user mode with a different settings store.

## Optional native image generation (experimental)

This adapter uses an **open-source local pipeline with separately licensed open weights**. [Stable Diffusion v1.5](https://huggingface.co/stable-diffusion-v1-5/stable-diffusion-v1-5) is governed by CreativeML Open RAIL-M, not the application's MIT license. Review the model card, limitations and license before obtaining it. No download, cloud API, sign-in or payment is performed by the adapter. The normal installation, Docker Compose and Render build do not install the diffusion stack. Real-model speed, output quality and compatibility have not been verified on a physical GPU in this release.

1. Start with a native Python 3.12 virtual environment as above. Install matching `torch` **and `torchvision`** using the [official device-specific selector](https://pytorch.org/get-started/locally/), then `python -m pip install -r requirements-local-images.txt` in that environment. Do not install these packages on the hosted demo.
2. Explicitly obtain a trusted, licensed SD 1.5 Diffusers snapshot at a reviewed immutable revision on **your** machine. Materialize ordinary files in a folder outside Git; no symlinked cache snapshot or cloned custom scripts. Keep only these files in the component folders (unsharded, standard full-precision file names):

   | Folder | Files |
   | --- | --- |
   | `unet`, `vae` | `config.json`, `diffusion_pytorch_model.safetensors` in each |
   | `text_encoder`, `safety_checker` | `config.json`, `model.safetensors` in each |
   | `scheduler` | `scheduler_config.json` |
   | `tokenizer` | `vocab.json`, `merges.txt`, `tokenizer_config.json`, `special_tokens_map.json` if provided |
   | `feature_extractor` | `preprocessor_config.json` |

   Do not supply `.ckpt`, `.bin` or pickle files; don't stage somebody else's custom model code. The worker instantiates only built-in [Diffusers](https://huggingface.co/docs/diffusers/en/api/pipelines/stable_diffusion/text2img) and Transformers classes, requires all weights locally, and retains the bundled safety checker. Allow multiple GB for weights plus working memory. CPU mode can time out; CUDA or MPS needs a matching PyTorch build, hardware and enough memory. There is no silent switch to another device or provider.
3. Before starting Oxygen, set the environment in the same terminal. Replace the sample directory with the absolute path to **your** materialized model. Native PowerShell:

   ```powershell
   $env:BOT_ORIGIN='http://127.0.0.1:8000'
   $env:OXYGEN_LOCAL_IMAGES='sd15'
   $env:OXYGEN_LOCAL_IMAGE_MODEL_DIR='C:\Models\sd15-local'
   $env:OXYGEN_LOCAL_IMAGE_DEVICE='cpu'
   .\.venv\Scripts\python.exe scripts\local_readiness.py --probe-ollama
   .\scripts\windows\start.ps1 -Accounts
   ```

   Native Linux with the venv active:

   ```sh
   export BOT_ORIGIN=http://127.0.0.1:8000 OXYGEN_LOCAL_IMAGES=sd15
   export OXYGEN_LOCAL_IMAGE_MODEL_DIR=/absolute/path/to/sd15-local OXYGEN_LOCAL_IMAGE_DEVICE=cpu
   python scripts/local_readiness.py --probe-ollama
   python app.py --accounts --host 127.0.0.1
   ```

4. In a saved local chat ask **“Generate an image of a green hill.”** Success returns one downloadable 512 × 512 PNG. The fixed-size worker accepts at most 1,000 characters and one image job at a time per app process. Stop cancels the job; it also terminates after five minutes. Missing weights/dependencies, a safety refusal or insufficient memory gives a message, **not** an external API call or a pretend-success poster. To opt out, stop the local app, set `OXYGEN_LOCAL_IMAGES=off` and restart. The hosted guest interface is not changed.

"""Default-off SD 1.5 local workspace adapter. No heavyweight import on server startup."""
import io
import os
import subprocess
import sys
import tempfile
import time
from importlib.util import find_spec
from pathlib import Path
from threading import BoundedSemaphore
from urllib.parse import urlsplit

SIDE = 512
MAX_PROMPT = 1000
MAX_PNG = 1024 * 1024
SECONDS = 300
SLOT = BoundedSemaphore(1)
PACKAGES = ('torch', 'torchvision', 'diffusers', 'transformers', 'accelerate', 'safetensors')
FILES = {
    'scheduler': ('scheduler_config.json',), 'tokenizer': ('vocab.json', 'merges.txt', 'tokenizer_config.json'),
    'feature_extractor': ('preprocessor_config.json',),
    'safety_checker': ('config.json', 'model.safetensors'), 'text_encoder': ('config.json', 'model.safetensors'),
    'unet': ('config.json', 'diffusion_pytorch_model.safetensors'), 'vae': ('config.json', 'diffusion_pytorch_model.safetensors'),
}


class LocalImageError(Exception):
    pass


def selected(env=None):
    return (os.environ if env is None else env).get('OXYGEN_LOCAL_IMAGES', 'off') not in ('', 'off')


def loopback_origin(origin):
    try:
        o = urlsplit(origin)
        return (o.scheme in ('http', 'https') and o.hostname in ('127.0.0.1', 'localhost', '::1')
                and not (o.username or o.password or o.query or o.fragment) and o.path in ('', '/')
                and (o.port is None or 0 < o.port < 65536))
    except ValueError:
        return False


def visitor_workspace(bind_host, configured_origin):
    """Trusted process configuration only; never use browser-supplied Host or Origin."""
    return (loopback_origin(configured_origin) if configured_origin
            else bind_host in ('127.0.0.1', '::1', 'localhost'))


def valid_layout(root):
    # Fixed built-in classes below never import Python from the model directory.
    # Require ordinary files rather than following user-supplied links to other locations.
    if not root.is_absolute() or root.resolve() != root or not root.is_dir():
        return False
    for component, names in FILES.items():
        folder = root / component
        if folder.is_symlink() or not folder.is_dir():
            return False
        for name in names:
            path = folder / name
            if path.is_symlink() or not path.is_file() or path.stat().st_size == 0:
                return False
        # Include the tokenizer's optional metadata in the same file boundary.
        allowed = set(names) | ({'special_tokens_map.json'} if component == 'tokenizer' else set())
        if any(p.is_symlink() or not p.is_file() or p.name not in allowed for p in folder.iterdir()):
            return False
    return True


def status(env=None):
    env = os.environ if env is None else env
    if not selected(env):
        return 'off', 'Optional local AI images are off. No image model is loaded.'
    if (env.get('OXYGEN_LOCAL_IMAGES') != 'sd15' or env.get('RENDER') or env.get('OXYGEN_UNIFIED_ENTRY')
            or not loopback_origin(env.get('BOT_ORIGIN', ''))):
        return 'unavailable', 'Local images require sd15 mode and an explicit loopback BOT_ORIGIN outside the hosted guest service.'
    if env.get('OXYGEN_LOCAL_IMAGE_DEVICE', 'cpu') not in ('cpu', 'cuda', 'mps'):
        return 'unavailable', 'Choose cpu, cuda, or mps for local images.'
    try:
        valid = valid_layout(Path(env.get('OXYGEN_LOCAL_IMAGE_MODEL_DIR', '')))
    except (OSError, RuntimeError, ValueError):
        valid = False
    if not valid:
        return 'unavailable', 'Stage the documented SD 1.5 safetensors layout, including its safety checker, in an absolute local directory.'
    if any(find_spec(p) is None for p in PACKAGES):
        return 'unavailable', 'Optional local image dependencies are missing from this Python environment.'
    return 'configured', 'SD 1.5 local files and packages found; real inference and device memory are not verified.'


def worker_env(folder):
    # No API keys, cloud profiles, tokens, proxies or project-provided Python paths.
    env = {k:v for k,v in os.environ.items() if k.upper() in ('PATH','SYSTEMROOT','WINDIR','LD_LIBRARY_PATH','CUDA_VISIBLE_DEVICES')}
    env.update(HF_HUB_OFFLINE='1', TRANSFORMERS_OFFLINE='1', HF_HUB_DISABLE_TELEMETRY='1',
               HF_HUB_DISABLE_IMPLICIT_TOKEN='1', DO_NOT_TRACK='1', HF_HOME=folder, TORCH_HOME=folder,
               HOME=folder, USERPROFILE=folder, TEMP=folder, TMP=folder, TMPDIR=folder,
               TOKENIZERS_PARALLELISM='false', OMP_NUM_THREADS='2', MKL_NUM_THREADS='2')
    return env


def generate(prompt, cancelled=None):
    if not isinstance(prompt, str) or not 0 < len(prompt.strip()) <= MAX_PROMPT:
        raise LocalImageError('Enter a local image description of 1–1,000 characters.')
    state, note = status()
    if state != 'configured':
        raise LocalImageError(note)
    if cancelled and cancelled():
        raise LocalImageError('Local image generation cancelled.')
    if not SLOT.acquire(blocking=False):
        raise LocalImageError('A local image is already generating. Wait for it to finish.')
    try:
        model = os.environ['OXYGEN_LOCAL_IMAGE_MODEL_DIR']
        device = os.getenv('OXYGEN_LOCAL_IMAGE_DEVICE', 'cpu')
        with tempfile.TemporaryDirectory(prefix='oxygen-image-') as tmp:
            dst = Path(tmp) / 'result.png'
            args = [sys.executable, '-I', str(Path(__file__).resolve()), '--worker', model, device]
            with subprocess.Popen(args, cwd=tmp, env=worker_env(tmp), stdin=subprocess.PIPE,
                                  stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) as proc:
                deadline = time.monotonic() + SECONDS
                data = prompt.strip().encode('utf-8')
                try:
                    while True:
                        if cancelled and cancelled():
                            raise LocalImageError('Local image generation cancelled.')
                        remaining = deadline - time.monotonic()
                        if remaining <= 0:
                            raise LocalImageError('Local image timed out; no cloud request was made.')
                        try:
                            proc.communicate(data, timeout=min(0.25,remaining))
                            break
                        except subprocess.TimeoutExpired:
                            data = None
                finally:
                    if proc.poll() is None:
                        proc.kill()
                    proc.wait()
            if proc.returncode == 3:
                raise LocalImageError('The local image safety check withheld this result.')
            if proc.returncode or not dst.is_file() or dst.stat().st_size > MAX_PNG:
                raise LocalImageError('Local image generation failed. Check model files, device and memory; no cloud request was made.')
            from PIL import Image
            png = dst.read_bytes()
            with Image.open(io.BytesIO(png), formats=['PNG']) as image:
                if image.size != (SIDE, SIDE):
                    raise LocalImageError('Invalid local image dimensions.')
                image.verify()
            return png
    except (OSError, ValueError, SyntaxError) as exc:
        raise LocalImageError('The local image worker could not return a valid PNG. No cloud request was made.') from exc
    finally:
        SLOT.release()


def run_worker(root, device, prompt):
    # The local operator must own and trust the model files. No auto pipeline,
    # dynamic modules, arbitrary models, network lookup, pickle or safety-checker opt-out.
    import torch
    from diffusers import AutoencoderKL, PNDMScheduler, StableDiffusionPipeline, UNet2DConditionModel
    from diffusers.pipelines.stable_diffusion.safety_checker import StableDiffusionSafetyChecker
    from transformers import CLIPImageProcessor, CLIPTextModel, CLIPTokenizer

    if not valid_layout(root) or device not in ('cpu', 'cuda', 'mps') or not 0 < len(prompt.strip()) <= MAX_PROMPT:
        return 2
    local = {'local_files_only': True}
    weights = dict(local, use_safetensors=True, torch_dtype=torch.float32 if device == 'cpu' else torch.float16)
    pipe = StableDiffusionPipeline(
        vae=AutoencoderKL.from_pretrained(root / 'vae', **weights),
        unet=UNet2DConditionModel.from_pretrained(root / 'unet', **weights),
        scheduler=PNDMScheduler.from_pretrained(root / 'scheduler', **local),
        text_encoder=CLIPTextModel.from_pretrained(root / 'text_encoder', **weights),
        tokenizer=CLIPTokenizer.from_pretrained(root / 'tokenizer', **local),
        feature_extractor=CLIPImageProcessor.from_pretrained(root / 'feature_extractor', **local),
        safety_checker=StableDiffusionSafetyChecker.from_pretrained(root / 'safety_checker', **weights),
        requires_safety_checker=True,
    ).to(device)
    with torch.inference_mode():
        result = pipe(prompt, height=SIDE, width=SIDE, num_inference_steps=16, num_images_per_prompt=1)
    if result.nsfw_content_detected != [False] or len(result.images) != 1:
        return 3
    result.images[0].convert('RGB').save('result.png', format='PNG')
    return 0


if __name__ == '__main__':
    if len(sys.argv) != 4 or sys.argv[1] != '--worker':
        raise SystemExit(2)
    # Defense in depth for the Python HTTP/network stacks used by the libraries.
    def no_outbound(event, args):
        if event in ('socket.connect', 'socket.getaddrinfo', 'socket.sendto'):
            raise PermissionError('This image worker is offline.')
    sys.addaudithook(no_outbound)
    raise SystemExit(run_worker(Path(sys.argv[2]), sys.argv[3], sys.stdin.buffer.read(MAX_PROMPT * 4 + 1).decode('utf-8')))

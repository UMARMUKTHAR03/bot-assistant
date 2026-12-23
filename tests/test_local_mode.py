"""Local visitor profile: generated fixtures only; never fetch weights or contact a real provider."""
from argparse import Namespace
from contextlib import contextmanager, nullcontext
import json
import os
from pathlib import Path
import tempfile
import time
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import MagicMock, patch

from backend import local_images as li
from backend.files_gen import build_generated_image, FileGenerationBlocked
from scripts import local_readiness as ready


# Executed by the real isolated Python subprocess. No AI library or real inference.
GOOD_WORKER = '''import sys, os, struct, zlib
assert sys.stdin.read() == 'a green hill'
assert not any(x in os.environ for x in ('OPENAI_API_KEY','GEMINI_API_KEY','HF_TOKEN','PYTHONPATH','HTTPS_PROXY','BOT_CONFIG_KEY'))
assert os.environ['HF_HUB_OFFLINE'] == '1' and os.environ['TRANSFORMERS_OFFLINE'] == '1'
def chunk(id, data):
    return struct.pack('>I',len(data))+id+data+struct.pack('>I',zlib.crc32(id+data))
h=struct.pack('>IIBBBBB',512,512,8,2,0,0,0)
open('result.png','wb').write(b'\\x89PNG\\r\\n\\x1a\\n'+chunk(b'IHDR',h)+chunk(b'IDAT',zlib.compress(bytes((512*3+1)*512)))+chunk(b'IEND',b''))
'''


class LocalModeTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.weights = self.root/'model'
        for part, names in li.FILES.items():
            dest=self.weights/part
            dest.mkdir(parents=True)
            for name in names:
                (dest/name).write_bytes(b'fixture only')
        self.env = {'BOT_ORIGIN':'http://127.0.0.1:8000', 'OXYGEN_LOCAL_IMAGES':'sd15',
                    'OXYGEN_LOCAL_IMAGE_MODEL_DIR':str(self.weights)}

    @contextmanager
    def worker(self, code):
        prog=self.root/'fixture.py'
        prog.write_text(code)
        with patch.dict(os.environ, self.env), patch.object(li, 'find_spec', return_value=True), patch.object(li,'__file__',str(prog)):
            yield

    def test_default_off_and_hosted_unchanged(self):
        self.assertFalse(li.selected({})); self.assertEqual(li.status({})[0], 'off')
        with patch.dict(os.environ, {'BOT_HOSTED':'1','OXYGEN_LOCAL_IMAGES':'off','OPENAI_API_KEY':'', 'GEMINI_API_KEY':''}), patch.object(li,'generate',side_effect=AssertionError):
            with self.assertRaisesRegex(FileGenerationBlocked, 'Configure'):
                build_generated_image('draw an image of a green hill')
            self.assertIn('local text poster', build_generated_image('Create a poster about trees')[3])

    def test_visitor_image_policy_uses_server_config_not_request_headers(self):
        self.assertTrue(li.visitor_workspace('127.0.0.1', ''))
        self.assertTrue(li.visitor_workspace('0.0.0.0', 'http://127.0.0.1:3000'))  # Compose
        self.assertFalse(li.visitor_workspace('0.0.0.0', 'https://oxygen.example'))
        self.assertFalse(li.visitor_workspace('127.0.0.1', 'https://oxygen.example'))  # reverse proxy
        cfg={'openai_api_key':'unused-dummy-key'}
        with patch.dict(os.environ,{'BOT_HOSTED':'1','OPENAI_API_KEY':'inherited-dummy-key','OXYGEN_LOCAL_IMAGES':'off'}), patch('backend.files_gen.httpx.post') as call:
            with self.assertRaisesRegex(FileGenerationBlocked,'no cloud request'):
                build_generated_image('draw a green hill',cfg,local_visitor=True)
            self.assertIn('offline text poster',build_generated_image('create a text poster of trees',cfg,local_visitor=True)[3])
            call.assert_not_called()
            # Same inherited operator key on an explicitly remote host still takes the established route.
            call.return_value.status_code=200
            call.return_value.json.return_value={'data':[{'b64_json':'UE5H'}]}
            self.assertEqual(build_generated_image('draw a green hill',cfg)[2],b'PNG')
            self.assertEqual(call.call_args.args[0], 'https://api.openai.com/v1/images/generations')

    def test_configuration_failures_stay_local(self):
        for opts in ({'RENDER':'true'}, {'OXYGEN_UNIFIED_ENTRY':'pilot'}, {'BOT_ORIGIN':'https://example.org'},
                     {'OXYGEN_LOCAL_IMAGES':'typo'}, {'OXYGEN_LOCAL_IMAGE_DEVICE':'other'}, {'OXYGEN_LOCAL_IMAGE_MODEL_DIR':'https://example.org/model'}):
            with self.subTest(opts=opts), patch.dict(os.environ, {**self.env, **opts, 'OPENAI_API_KEY':'example-test-only'}), patch('backend.files_gen.httpx.post',side_effect=AssertionError('unexpected cloud call')):
                self.assertEqual(li.status()[0], 'unavailable')
                with self.assertRaises(FileGenerationBlocked): build_generated_image('draw a picture of a green hill')
        unsafe=self.weights/'text_encoder'/'custom.py'
        unsafe.write_text('fixture only')
        self.assertFalse(li.valid_layout(self.weights))
        unsafe.unlink(); (self.weights/'safety_checker'/'model.safetensors').unlink()
        self.assertFalse(li.valid_layout(self.weights))

    def test_origin_and_model_preflight(self):
        for value in ('https://example.org','http://user@127.0.0.1','http://127.0.0.1:99999','http://localhost/elsewhere','https://localhost?q=1'):
            self.assertFalse(li.loopback_origin(value), value)
        self.assertTrue(li.loopback_origin('http://[::1]:8000'))
        with patch.object(li,'find_spec',return_value=None):
            self.assertEqual(li.status(self.env)[0],'unavailable')
        with patch.object(li,'find_spec',return_value=True):
            self.assertEqual(li.status(self.env)[0],'configured')

    def test_worker_uses_fixed_local_component_classes_and_enforces_filter(self):
        tokenizer, processor, encoder, checker = (MagicMock() for _ in range(4))
        unet, vae, scheduler, pipe = (MagicMock() for _ in range(4))
        torch=SimpleNamespace(float32='float32',float16='float16',inference_mode=nullcontext)
        result=SimpleNamespace(nsfw_content_detected=[False],images=[MagicMock()])
        pipe.return_value.to.return_value.return_value=result
        modules={'torch':torch,'transformers':SimpleNamespace(CLIPTokenizer=tokenizer,CLIPImageProcessor=processor,CLIPTextModel=encoder),
                 'diffusers.pipelines.stable_diffusion.safety_checker':SimpleNamespace(StableDiffusionSafetyChecker=checker),
                 'diffusers':SimpleNamespace(UNet2DConditionModel=unet,AutoencoderKL=vae,PNDMScheduler=scheduler,StableDiffusionPipeline=pipe)}
        with patch.dict(sys.modules,modules):
            self.assertEqual(li.run_worker(self.weights,'cpu','green hill'),0)
            for cls, folder in ((unet,'unet'),(vae,'vae'),(checker,'safety_checker'),(encoder,'text_encoder')):
                cls.from_pretrained.assert_called_once_with(self.weights/folder,local_files_only=True,use_safetensors=True,torch_dtype='float32')
            for cls, folder in ((tokenizer,'tokenizer'),(processor,'feature_extractor'),(scheduler,'scheduler')):
                cls.from_pretrained.assert_called_once_with(self.weights/folder,local_files_only=True)
            self.assertTrue(pipe.call_args.kwargs['requires_safety_checker'])
            pipe.return_value.to.return_value.assert_called_once_with('green hill',height=512,width=512,num_inference_steps=16,num_images_per_prompt=1)
            result.images[0].convert.return_value.save.assert_called_once_with('result.png',format='PNG')
            result.images[0].reset_mock(); result.nsfw_content_detected=[True]
            self.assertEqual(li.run_worker(self.weights,'cpu','green hill'),3)
            result.images[0].convert.assert_not_called()

    def test_local_output_and_secret_isolation(self):
        secrets={'OPENAI_API_KEY':'dummy','HF_TOKEN':'dummy','GEMINI_API_KEY':'dummy','BOT_CONFIG_KEY':'dummy','HTTPS_PROXY':'dummy'}
        with self.worker(GOOD_WORKER), patch.dict(os.environ, secrets), patch('backend.files_gen.httpx.post',side_effect=AssertionError):
            name,mime,png,note=build_generated_image('a green hill',{'openai_api_key':'dummy'})
            self.assertEqual((name,mime),('oxygen-local-image.png','image/png'))
            self.assertTrue(png.startswith(b'\x89PNG')); self.assertIn('local',note)

    def test_worker_failure_filter_time_cancel_always_release_slot(self):
        cases=[('import sys; sys.exit(3)','safety'),('raise SystemExit(2)','failed'),("open('result.png','wb').write(b'bad')",'valid PNG'),
               ("open('result.png','wb').write(b'x'*1048577)",'failed')]
        for code,match in cases:
            with self.subTest(match=match), self.worker(code), self.assertRaisesRegex(FileGenerationBlocked,match):
                build_generated_image('a green hill')
        with self.worker('import time; time.sleep(5)'), patch.object(li,'SECONDS',0.05), self.assertRaisesRegex(FileGenerationBlocked,'timed out'):
            build_generated_image('a green hill')
        start=time.monotonic()
        with self.worker('import time; time.sleep(5)'), self.assertRaisesRegex(FileGenerationBlocked,'cancelled'):
            build_generated_image('a green hill',cancelled=lambda:time.monotonic()-start > 0.07)
        self.assertLess(time.monotonic()-start,4)
        with self.worker(GOOD_WORKER):
            self.assertTrue(li.SLOT.acquire(blocking=False))
            try:
                with self.assertRaisesRegex(FileGenerationBlocked,'already generating'):
                    build_generated_image('a green hill')
            finally: li.SLOT.release()
            with self.assertRaisesRegex(FileGenerationBlocked,'1,000'): build_generated_image('a'*1001)
            self.assertTrue(li.generate('a green hill'))

    def test_readiness_never_queries_nonlocal_model_hosts_or_reflects_keys(self):
        opts=Namespace(whisper_model=str(self.root/'missing.bin'),probe_ollama=False,model='qwen3:1.7b')
        with patch.object(ready.http.client,'HTTPConnection',side_effect=AssertionError):
            rows=ready.inspect(opts, {'HF_TOKEN':'sample-secret','BOT_OLLAMA_HOST':'remote.invalid'})
            self.assertNotIn('sample-secret',json.dumps(rows))
            self.assertIn('not probed',[r['state'] for r in rows]); self.assertIn('off',[r['state'] for r in rows])
            opts.probe_ollama=True
            self.assertIn('unavailable',[r['state'] for r in ready.inspect(opts,{'BOT_OLLAMA_HOST':'remote.invalid'})])
        with patch.object(ready.http.client,'HTTPConnection') as conn:
            response=conn.return_value.getresponse.return_value
            response.status=200; response.read.return_value=b'{"models":[{"name":"qwen3:1.7b"}]}'
            self.assertTrue(ready.ollama_tag('qwen3:1.7b','127.0.0.1','11434')[0])
            conn.return_value.request.assert_called_once_with('GET','/api/tags')
            response.status=302
            self.assertFalse(ready.ollama_tag('qwen3:1.7b','127.0.0.1','11434')[0])

class WorkspaceImageDelivery(unittest.TestCase):
    from tests.test_accounts import HostedTests as _Fixture
    setUp = _Fixture.setUp
    client = _Fixture.client
    signup = _Fixture.signup

    def test_local_png_download_is_private_in_a_real_workspace_flow(self):
        prompt='Generate an image of a green hill'
        # Worker success is synthetic, but routing, session, DB, download and access isolation are real.
        self.signup(self.a, 'localvisitor'); self.signup(self.b, 'secondvisitor')
        worker=self.root/'fixture.py'; worker.write_text(GOOD_WORKER.replace("'a green hill'",repr(prompt)))
        env={'OXYGEN_LOCAL_IMAGES':'sd15','BOT_ORIGIN':self.origin,'OXYGEN_LOCAL_IMAGE_MODEL_DIR':str(self.root)}
        with patch.dict(os.environ,env), patch.object(li, 'status',return_value=('configured','fixture')), patch.object(li,'__file__',str(worker)), patch('backend.files_gen.httpx.post',side_effect=AssertionError):
            answer=self.a.post('/api/chat', json={'message':prompt})
            self.assertEqual(answer.status_code,200)
            file=answer.json()['messages'][-1]['files'][0]
            route='/api/files/'+file['id']
            self.assertEqual(self.a.get(route).headers['content-type'],'image/png')
            self.assertTrue(self.a.get(route).content.startswith(b'\x89PNG'))
            self.assertEqual(self.b.get(route).status_code,404)

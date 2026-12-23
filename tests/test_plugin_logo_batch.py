"""Offline publisher-directory audit. No network or personal account required."""
import hashlib
import io
import json
import re
import subprocess
import unittest
from collections import Counter
from pathlib import Path
from xml.etree import ElementTree as ET
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT/"guest/before-login"
APPROVED = {
    "plugin_asdk_app_6a5fa5e2392c8191824fb0340191afba": ("MongoDB Atlas", "https://www.mongodb.com/atlas"),
    "plugin_asdk_app_6ac3c5787b388191a9fad3e356d1bd3f": ("Framer", "https://www.framer.com/"),
    "plugins_6ab1957381a88191b41034b7a47dc51f": ("Pinecone", "https://www.pinecone.io/"),
    "plugin_asdk_app_69431e6d26b88191b4029488aeb42f5b": ("ClickUp", "https://clickup.com/"),
    "plugin_asdk_app_6a20b18a639081918c1b438f8381b27e": ("Trello", "https://trello.com/"),
    "plugin_asdk_app_693ca6ce2db08191bb52d66743c65184": ("Airtable", "https://www.airtable.com/"),
}
def registry():
    script = (SRC/"data/plugin-logo-registry.js").read_text() + '\nconsole.log(JSON.stringify(oxygenPluginLogoRecords));'
    return json.loads(subprocess.run(["node","-"],input=script,text=True,check=True,capture_output=True).stdout)
def records():
    source=(SRC/"data/plugin-catalog.js").read_text()
    return json.JSONDecoder().raw_decode(source.split("const referenceManifest = ",1)[1])[0]["records"]

class PluginLogoBatch(unittest.TestCase):
    def test_exact_catalog_ids_and_hold_partition(self):
        source=records()
        ids={r['id']:r['name'] for r in source}
        self.assertEqual(len(ids),6900)
        self.assertEqual(len(ids),len(source))
        self.assertTrue(any(v>1 for v in Counter(ids.values()).values()))  # names are not keys
        rows=registry()
        mapped={r['id'] for r in rows}
        self.assertEqual(len(rows),21)
        self.assertEqual(len(rows),len(mapped))
        self.assertTrue(mapped<=ids.keys())
        self.assertEqual(set(APPROVED),{r['id'] for r in rows if r.get('publisherSite')})
        for r in rows:
            if r['id'] in APPROVED:
                self.assertEqual((ids[r['id']],r['publisherSite']),APPROVED[r['id']])
                self.assertEqual(r['publisher'],"https://chatgpt.com/plugins/"+r['id'])
                self.assertTrue(r['rights'].startswith("https://") and r['source'].startswith("https://"))
        holds=json.loads((ROOT/"docs/reference/plugin-logo-holds.json").read_text())['holds']
        held={r['id'] for r in holds}
        self.assertEqual(len(held),len(holds))
        self.assertEqual(Counter(r['status'] for r in holds),{'rights_restricted':38,'rights_unclear':3})
        self.assertFalse(held & mapped)
        self.assertTrue(all(ids.get(r['id'])==r['name'] and r['reason'] and r['rightsUrl'].startswith('https://') for r in holds))
        self.assertEqual(len(ids.keys()-held-mapped),6838)

    def test_original_category_pngs_exact_bounded_assets(self):
        source=(SRC/"data/plugin-catalog.js").read_text()
        manifest=json.JSONDecoder().raw_decode(source.split("const referenceManifest = ",1)[1])[0]
        categories={c['slug'] for c in manifest['categories']}
        icons=SRC/"assets/plugin-category-icons"
        workspace=ROOT/"web/icons/plugin-category-icons"
        self.assertEqual({p.stem for p in icons.glob('*.png')},categories)
        self.assertEqual({p.stem for p in workspace.glob('*.png')},categories)
        mapped={row['id'] for row in registry()}
        self.assertEqual(len({r['id'] for r in manifest['records']}-mapped),6879)
        for name in categories:
            path=icons/(name+'.png')
            self.assertTrue(path.is_file() and not path.is_symlink())
            self.assertEqual(path.read_bytes(),(workspace/path.name).read_bytes())
            self.assertLess(path.stat().st_size,16*1024)
            with Image.open(path) as image:
                self.assertEqual((image.format,image.size,image.n_frames),('PNG',(64,64),1))
                image.verify()

    def test_local_bounded_pinned_artwork(self):
        rows=registry()
        self.assertLessEqual(len(rows),64)
        total=0
        for row in rows:
            with self.subTest(id=row['id']):
                self.assertRegex(row['path'],r'^\./assets/(plugin-logos/)?[a-z0-9-]+\.(svg|png)$')
                p=SRC/row['path'];self.assertTrue(p.is_file() and not p.is_symlink())
                data=p.read_bytes()
                self.assertLessEqual(len(data),256*1024)
                total+=len(data)
                if row['status']=='verified':
                    self.assertEqual(hashlib.sha256(data).hexdigest(),row['sha256'])
                if p.suffix=='.png':
                    with Image.open(io.BytesIO(data)) as im:
                        self.assertEqual(im.format,"PNG")
                        self.assertEqual(im.n_frames,1)
                        self.assertTrue(min(im.size)>0 and max(im.size)<=4096)
                        im.verify()
                    continue
                self.assertNotIn(b'<!DOCTYPE',data.upper());self.assertNotIn(b'<!ENTITY',data.upper())
                root=ET.fromstring(data)
                self.assertEqual(root.tag,'{http://www.w3.org/2000/svg}svg')
                ids={e.get('id') for e in root.iter() if e.get('id')}
                tags={'svg','path','defs','linearGradient','stop','rect','circle','g','clipPath'}
                attrs=set('width height viewBox fill d fill-rule clip-rule fill-opacity id gradientUnits x1 x2 y1 y2 offset stop-color stop-opacity cx cy r rx clip-path'.split())
                for node in root.iter():
                    self.assertIn(node.tag,{'{http://www.w3.org/2000/svg}'+n for n in tags})
                    self.assertFalse((node.text or '').strip())
                    for k,v in node.attrib.items():
                        if k=='style' and p.name=='vercel.svg':
                            self.assertEqual(v,'fill:black;fill-opacity:1;'); continue
                        self.assertIn(k,attrs)
                        if v.startswith('url('):
                            target=re.fullmatch(r'url\(#([A-Za-z0-9_-]+)\)',v)
                            self.assertIsNotNone(target);self.assertIn(target[1],ids)
                        else:
                            self.assertRegex(v,r'^[A-Za-z0-9_\s.%#,+-]+$')
        self.assertLessEqual(total,4*1024*1024)
if __name__=='__main__':
    unittest.main()

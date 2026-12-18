"""Run from repo root with the path to the private recording as the first argument."""
import cv2
import json
import numpy as np
from pathlib import Path
import sys
from PIL import Image
root=Path("artifacts")
refs=root/"reference-frames"
shots=root/"implementation-screenshots"
comparisons=root/"comparisons"
for directory in (refs,comparisons):
    directory.mkdir(parents=True,exist_ok=True)
v=cv2.VideoCapture(sys.argv[1])
fps=v.get(cv2.CAP_PROP_FPS)
assert fps==30
previous=None
changes=[]
i=0
while True:
    ok, frame=v.read()
    if not ok: break
    crop=frame[46:336,:640]
    small=cv2.resize(cv2.cvtColor(crop,cv2.COLOR_BGR2GRAY),(160,72),interpolation=cv2.INTER_AREA)
    if previous is not None:
        changes.append(float(np.mean(cv2.absdiff(small,previous)>20)))
    previous=small
    if i%6==0:
        cv2.imwrite(str(refs/f"{i//6:04}.jpg"),crop,[cv2.IMWRITE_JPEG_QUALITY,93])
    i+=1
v.release()
assert i>20000
events=[]
for n in np.argsort(changes)[::-1]:
    t=round((int(n)+1)/fps,3)
    if changes[n]<.015:break
    if all(abs(t-old)>0.45 for old in events): events.append(t)
inventory=dict(frames=i,fps=fps,change_times=sorted(events),crop=[0,46,640,290],sample_interval_seconds=.2,screens=[])
rows="""4|home-1366|New chat, Chat and Work|shell|conversations|conversations|Unified by default, separate Chat and Work tabs available
20|coding|Coding workspace|space|workspace|code_tasks|Local Git repositories and isolated JS tests
63|tools|Add photos and files|shell|attachments|attachment_blobs|Image generation requires provider credentials
100|conversation-menu|Rename, pin, share and archive|chat|conversations|conversations|Export and system share
130|work|Work|shell|chat|messages|Chat, files and task history, limited automation
140|temporary|Temporary chat|chat|chat|none|In-tab until saved explicitly, text only
160|dot|Dot|call|profile|assistant_profile|Private history excluded
180|browser|Browser and takeover|browser|browser|in memory|Selected public HTTPS domains in account mode
210|profile|Activity and profile|profile|profile|assistant_activity|Activity is based on new account data
225|customize|Customize|profile|profile|assistant_profile|Subset of reference controls
313|avatar|Character picker|profile|profile|assistant_avatar|Preset and custom image
340|chat|Messages|chat|chat|messages|Responses vary by provider
360|space|Space and files|space|workspace|generated_files|Empty until files are added
380|sheet|Sheets|space|workspace|space_meta|CSV-based editing and XLSX export
400|plugins|Plugins and skills|profile|settings|assistant_config|Read-only token connections require user authorization
450|settings|General settings|profile|settings|assistant_config|Subset of account controls
490|appearance|Appearance|profile|settings|assistant_config|Theme, contrast, accent, foreground and background
500|voice|Voice|mic|mic|assistant_config|Installed voices depend on device
560|account|Account and logout|profile|auth/logout|sessions|Local identity, no subscription or billing
590|dictate|Dictation|mic|transcribe|none|Synthesized microphone input
610|mobile-call|Voice call|call|chat|messages|Mobile adaptation of desktop reference
640|transcript|Call transcript|call|calls|messages|Captured on desktop after mobile call
665|completed|Call ended|call|call-end|call_ends|Interrupted speech stored separately"""
matrix=['# Reference and feature audit','', 'The reference images stay local. Rows identify representative moments, not exact transition boundaries. The comparisons normalize viewport dimensions and keep live content differences. A captured screen verifies rendering only. See [verification](../TEST_REPORT.md) for interaction tests.', '', '| Time | Feature | Frontend | Endpoint | Storage | Evidence | Scope |','| --- | --- | --- | --- | --- | --- | --- |']
for line in rows.splitlines():
    t,name,label,component,endpoint,entity,scope=line.split('|')
    ref=refs/f'{int(t)*5:04}.jpg'
    shot=shots/(name+'.png')
    record=dict(second=int(t),screen=label,reference=str(ref),implementation=str(shot) if shot.exists() else None,component='web/js/'+component+'.js',scope=scope,confidence='estimated')
    if shot.exists():
        left=Image.open(ref).convert('RGB')
        right=Image.open(shot).convert('RGB')
        if right.width>right.height:
            joined=Image.new('RGB',(1280,290))
            joined.paste(left,(0,0));joined.paste(right.resize(left.size),(640,0))
            joined.save(comparisons/(name+'.jpg'),quality=92)
    inventory["screens"].append(record)
    matrix.append(f'| {int(t)//60}:{int(t)%60:02} | {label} | {component}.js | {"/" if endpoint.startswith("auth") else "/api/"}{endpoint} | {entity} | {shot.name if shot.exists() else "Not captured"} | {scope} |')
(Path('docs/reference')/'reference-inventory.json').write_text(json.dumps(inventory,indent=2))
(Path('docs/reference')/'feature-matrix.md').write_text('\n'.join(matrix)+'\n')
print(i,len(events),len(inventory["screens"]))

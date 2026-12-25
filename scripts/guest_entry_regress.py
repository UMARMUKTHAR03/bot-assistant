"""Run the local guest-to-workspace-entry release matrix; does not access production.
Build public-preview-dist with scripts/build_unified_guest.mjs first. Uses the
Playwright browser or OXYGEN_TEST_CHROMIUM, and the existing test dependencies.
Usage: python scripts/guest_entry_regress.py /path/to/new-evidence-folder [suite ...]
"""
import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor,as_completed
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
BROWSER=("appearance_bridge","guest_auth_startup","guest_settings_layout","guest_locale_placeholder","guest_navigation","guest_responsive","auth_layout","auth_trust","compact_auth_art","compact_auth_methods","qr_handoff","google_mode","google_handoff","auth_return_state","auth_hash_modes","protected_auth","email_steps","guest_email_handoff","email_journey","auth_reset","guest_search","guest_chat","guest_files","guest_images","guest_plugin_search","guest_mic","workspace_session","workspace_boot_navigation","guest_visual_destinations","guest_audit_ui","guest_research_preview","guest_research","guest_gallery_catalog_actions","guest_logos")
SUITES={name:[sys.executable,"-m","tests.browser_"+name] for name in BROWSER}
SUITES["backend"]=[sys.executable,"-m","unittest","tests.test_unified_entry","tests.test_unified_runtime","tests.test_firebase_native","tests.test_guest_features","tests.test_guest_files","tests.test_guest_images","tests.test_guest_search","tests.test_guest_research","tests.test_guest_frame_headers","tests.test_guest_provider_status","tests.test_guest_text_contract","tests.test_release_acceptance_local","tests.test_email_action_gate"]
SUITES["provider-flow"]=["node","--test","tests/test_google_redirect_guard.mjs","tests/test_email_action_return.mjs"]
def main():
    dst=Path(sys.argv[1]);dst.mkdir(parents=True,exist_ok=True)
    wanted=sys.argv[2:] or list(SUITES)
    if any(k not in SUITES for k in wanted):raise SystemExit("Unknown suite")
    def run(k):
        env={**os.environ,"PYTHONUNBUFFERED":"1","OXYGEN_QA_ENTRY_ONLY":"1",
             "PYTHONPATH":os.pathsep.join((str(ROOT),str(ROOT/"tests"),os.environ.get("PYTHONPATH","")))}
        with (dst/(k+".log")).open("w") as f:
            p=subprocess.run(SUITES[k],cwd=ROOT,env=env,stdout=f,stderr=subprocess.STDOUT)
        return k,p.returncode
    bad=[]
    # Run fixed-timeout backend fixtures and synthetic PCM browser tests in
    # isolation on small machines; competing Chromium processes previously
    # stalled the otherwise passing desktop/mobile microphone fixture.
    for serial in ("backend","guest_mic"):
        if serial not in wanted:continue
        k,rc=run(serial)
        print(("PASS" if rc==0 else "FAIL")+" "+k,flush=True)
        if rc:bad.append(k)
        wanted=[k for k in wanted if k!=serial]
    with ThreadPoolExecutor(max_workers=3) as pool:
        for future in as_completed([pool.submit(run,k) for k in wanted]):
            k,rc=future.result()
            print(("PASS" if rc==0 else "FAIL")+" "+k,flush=True)
            if rc:bad.append(k)
    return bool(bad)
if __name__=="__main__":sys.exit(main())

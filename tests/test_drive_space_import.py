"""Private Drive import boundary test, using synthetic authenticated accounts."""
import base64
import unittest
from unittest.mock import patch
from backend import storage
from backend.hosted_oauth import DRIVE_IMPORT_MAX
from tests import test_hosted_oauth

class DriveSpaceImportTests(unittest.TestCase):
    setUp = test_hosted_oauth.OAuthFixture.setUp
    client = test_hosted_oauth.OAuthFixture.client
    signup = test_hosted_oauth.OAuthFixture.signup
    configured = test_hosted_oauth.OAuthFixture.configured
    start = test_hosted_oauth.OAuthFixture.start
    callback = test_hosted_oauth.OAuthFixture.callback

    def test_state_is_scoped_and_storage_cap_is_truthful(self):
        self.configured()
        self.assertEqual(self.a.get("/provider-auth/drive/state").json(),{"connected":False,"maxBytes":DRIVE_IMPORT_MAX})
        self.assertEqual(self.callback(self.a,self.start()).status_code,303)
        self.assertEqual(self.a.get("/provider-auth/drive/state").json(),{"connected":True,"maxBytes":DRIVE_IMPORT_MAX})
        self.assertEqual(self.b.get("/provider-auth/drive/state").json(),{"connected":False,"maxBytes":DRIVE_IMPORT_MAX})
        with patch.object(storage,"remote_enabled",return_value=True):
            state=self.a.get("/provider-auth/drive/state",headers={"X-Oxygen-Workspace-Context":self.session})
            self.assertEqual(state.json(),{"connected":True,"maxBytes":1024*1024})
            self.assertEqual(storage.REMOTE_BLOB_TOTAL,64*1024*1024)
            result=self.a.post("/provider-auth/drive/token",json={},headers={"X-Oxygen-Workspace-Context":self.session})
            self.assertEqual(result.status_code,200)
            self.assertEqual(result.json()["maxBytes"],storage.REMOTE_BLOB_MAX)
        self.assertEqual(self.a.post("/provider-auth/drive/disconnect",json={}).status_code,200)
        self.assertEqual(self.a.get("/provider-auth/drive/state").json(),{"connected":False,"maxBytes":DRIVE_IMPORT_MAX})

    def test_notebook_and_20_mib_file_stored_owner_only(self):
        self.configured()
        self.assertEqual(self.callback(self.a,self.start()).status_code,303)
        headers={"X-Oxygen-Workspace-Context":self.session}
        candidates=(
            ("sample.ipynb",b'{"cells":[],"metadata":{},"nbformat":4,"nbformat_minor":5}'),
            ("large.txt", b"a" * DRIVE_IMPORT_MAX),
        )
        for name,raw in candidates:
            response=self.a.post("/api/workspace",json={"action":"upload","name":name,"data":base64.b64encode(raw).decode()},headers=headers,timeout=30)
            self.assertEqual(response.status_code,200,response.text[:300])
            fileid=response.json()["id"]
            own=self.a.get("/api/files/"+fileid,timeout=30)
            self.assertEqual(own.status_code,200)
            self.assertEqual(own.content,raw)
            self.assertEqual(self.b.get("/api/files/"+fileid,timeout=30).status_code,404)

if __name__=="__main__":unittest.main()

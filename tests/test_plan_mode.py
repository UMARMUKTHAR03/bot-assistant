"""Plan-only path: real signed-in HTTP boundary, synthetic model, no tool side effects."""
from unittest import TestCase
from unittest.mock import patch
from tests import test_accounts
from tests.test_study_mode import Capture
from app import PLAN_GUIDANCE

class PlanMode(TestCase):
    setUp=test_accounts.HostedTests.setUp
    client=test_accounts.HostedTests.client
    signup=test_accounts.HostedTests.signup

    def send(self,who,tid,text,**options):
        return who.post('/api/chat',json={'threadId':tid,'message':text,**options})

    def test_plan_only_no_file_search_or_memory_then_normal_turn(self):
        self.signup(self.a,'PlanOwner');self.signup(self.b,'OtherOwner')
        self.a.get('/api/conversations')
        ws=next(iter(self.accounts.workspaces.values()));adapter=Capture();ws.adapter=adapter
        with patch.object(ws.browser,'evidence',side_effect=AssertionError('Plan must not read browser')), \
             patch('app.find_sources',side_effect=AssertionError('Plan must not search')), \
             patch.object(ws,'_run_file_action',side_effect=AssertionError('Plan must not create a file')):
            r=self.send(self.a,'__draft__','Create a PDF comparing search results',planOnly=True)
            self.assertEqual(r.status_code,200,r.text);cid=r.json()['threadId']
            self.assertIn(PLAN_GUIDANCE,adapter.last[1]['instructions'])
            self.assertIn('Plan only',r.json()['messages'][-1]['content'])
            self.assertFalse(r.json()['messages'][-1].get('files'))
            self.assertFalse(r.json()['messages'][-1].get('sources'))
            r=self.send(self.a,cid,'Remember that my favorite language is Tamil',planOnly=True)
            self.assertEqual(r.status_code,200,r.text)
            self.assertFalse(ws.state.memories())
        self.send(self.a,cid,'Ordinary next turn').raise_for_status()
        self.assertNotIn(PLAN_GUIDANCE,adapter.last[1]['instructions'])
        self.assertEqual(self.send(self.a,cid,'bad',planOnly='true').status_code,400)
        self.assertEqual(self.send(self.a,'dot','Plan',planOnly=True).status_code,409)
        self.assertEqual(self.send(self.a,'__temp__','Plan',planOnly=True).status_code,409)
        self.assertEqual(self.send(self.b,cid,'Other plan',planOnly=True).status_code,409)
        self.a.post('/api/conversations',json={'action':'study','id':cid,'enabled':True}).raise_for_status()
        self.assertEqual(self.send(self.a,cid,'Study plan',planOnly=True).status_code,409)

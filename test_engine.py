import unittest,tempfile
from pathlib import Path
from unittest.mock import patch
import engine
class Test(unittest.TestCase):
 def test_workflow(self):
  with tempfile.TemporaryDirectory() as d, patch.object(engine,'DB',Path(d)/'test.db'):
   j=dict(url='https://example.com/job',title='Data Analyst',company='Example',location='Dubai',description='SQL Python reporting')
   engine.save(j); engine.save(j); self.assertEqual(len(engine.jobs()),1); self.assertTrue(engine.is_uae(j['location'])); self.assertFalse(engine.is_uae('London')); self.assertGreater(engine.match('SQL Python reporting','Data Analyst',j)[0],0); engine.update(j['url'],'Applied','confirmed'); engine.save(j); self.assertEqual(engine.jobs()[0]['status'],'Applied')
 def test_discovery(self):
  with patch.object(engine,'fetch',return_value={'jobs':[{'absolute_url':'https://example.com/a','title':'Analyst','location':{'name':'Dubai'},'content':'<p>SQL</p>'}]}):
   self.assertEqual(engine.discover('Greenhouse','example','Example')[0]['description'],'SQL')
  with patch.object(engine,'fetch',return_value=[{'hostedUrl':'https://example.com/b','text':'Analyst','categories':{'location':'Dubai'},'descriptionPlain':'Python'}]):
   self.assertEqual(engine.discover('Lever','example','Example')[0]['description'],'Python')
if __name__=='__main__': unittest.main()

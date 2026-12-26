import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import app


class CursorTests(unittest.TestCase):
    def setUp(self):
        folder=tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        home=Path(folder.name)
        change=patch.object(app,'HOME',home)
        change.start()
        self.addCleanup(change.stop)
        (home/'sessions').mkdir()
        self.path=home/'sessions/rollout-demo.jsonl'
        self.path.write_text(json.dumps(dict(type='session_meta',payload=dict(cwd='demo')))+'\n')
        self.row=json.dumps(dict(type='event_msg',payload=dict(type='user_message',message='same'))).encode()+b'\n'

    def test_partial_and_repeated(self):
        self.assertEqual(app.sessions()[0]['cwd'],'demo')
        with self.path.open('ab') as log:
            log.write(self.row+self.row[:20])
        first=app.sessions(self.path.stem)
        self.assertEqual(len(first['messages']),1)
        with self.path.open('ab') as log:
            log.write(self.row[20:])
        second=app.sessions(self.path.stem,first['cursor'])
        self.assertEqual(first['messages'],second['messages'])
        self.assertEqual(app.sessions(self.path.stem,second['cursor'])['messages'],[])

    def test_truncation(self):
        cursor=app.sessions(self.path.stem)['cursor']
        self.path.write_bytes(b'')
        with self.assertRaises(ValueError):
            app.sessions(self.path.stem,cursor)


if __name__=='__main__':
    unittest.main()

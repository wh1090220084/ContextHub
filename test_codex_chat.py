"""Exercise Codex notifications without opening a real account."""
from contextlib import nullcontext
import unittest
from unittest.mock import patch, Mock
import codex_chat as chat


def message(text, phase='final_answer', turn='t', thread='a'):
    return dict(method='item/completed', params=dict(threadId=thread, turnId=turn,
                item=dict(type='agentMessage', phase=phase, text=text)))


def end(status='completed'):
    return dict(method='turn/completed',params=dict(threadId='a',turn=dict(id='t',status=status)))


class Chat(unittest.TestCase):
    def test_routing(self):
        for resume in (None, 'a'):
            calls = []
            def rpc(method, **args):
                calls.append(method)
                if method in ('thread/start','thread/resume'):
                    self.assertEqual(args['sandbox'],'read-only')
                    self.assertEqual(args['approvalPolicy'],'never')
                    self.assertEqual(args.get('threadId') if resume else args['projectId'],resume or 'p')
                return dict(thread=dict(id='a',projectId='p'),turn=dict(id='t'))
            def events():
                yield message('progress','commentary')
                self.assertEqual(chat.status('r')['latest'],'progress')
                yield message('ok')
                yield message('wrong',thread='b')
                yield message('wrong',turn='old')
                yield end()
            rpc.events=events
            with patch.object(chat.codex_projects,'server',return_value=nullcontext(rpc)):
                self.assertEqual(chat.run('q',None,resume,'p','r','title'),('a','ok'))
            self.assertEqual('thread/name/set' in calls,not resume)
            self.assertEqual(chat.status('r'),{})

    def test_no_partial_success(self):
        for events in ([message('half')],[message('half'),end('failed')],[message('notes','commentary'),end()]):
            with self.assertRaises(ValueError):
                chat.consume(events,'a','t',Mock())

    def test_no_duplicate(self):
        with chat.reserve('r','a'),self.assertRaises(ValueError):
            chat.run('q',None,'a',request='other')

    def test_hidden(self):
        rpc=Mock(return_value=dict(data=[]))
        self.assertFalse(chat.codex_projects.listing(rpc,'p','a'))
        rpc.assert_called_once_with('thread/list',projectId='p',includedThreadIds=['a'],limit=100)


if __name__=='__main__':
    unittest.main()

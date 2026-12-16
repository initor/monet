"""Tests for skills/pr/scripts/pr.mjs, the script that owns the review state of a PR.

Every test puts the fake gh (fakegh.py) first on PATH and works in temp dirs, so no test reaches the
real gh or a real PR. The suite skips when node is not on PATH.
"""
import datetime
import hashlib
import json
import os
import shutil
import subprocess
import tempfile
import threading
import unittest
from pathlib import Path

import fakegh

SKILL = Path(__file__).resolve().parent.parent
SCRIPT = SKILL / 'scripts' / 'pr.mjs'
NODE = shutil.which('node')
URL = 'https://github.com/o/r/pull/12'
NOW = '2026-12-05T10:00:00Z'
STAMP = '20261205T100000Z'
GH_ROUTES = [
    {'match': 'api user', 'stdout': 'reviewer\n'},
    {'match': 'pr view 12', 'stdout': json.dumps({'author': {'login': 'builder'}})},
]


@unittest.skipUnless(NODE, 'node is not on PATH')
class StateCommands(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.dir = self.tmp / 'state'
        self.state_file = self.dir / 'state.json'
        self.gh_env = fakegh.install(self.tmp, GH_ROUTES)

    def run_pr(self, *args, code=0, now=NOW, drop=(), sid='sess-1'):
        env = {k: v for k, v in os.environ.items() if k not in ('CLAUDE_CODE_SESSION_ID', 'MONET_PR_NOW')}
        env.update(self.gh_env)
        env.update({'CLAUDE_CODE_SESSION_ID': sid, 'MONET_PR_NOW': now})
        for name in drop:
            env.pop(name, None)
        proc = subprocess.run([NODE, str(SCRIPT), *args], capture_output=True, text=True, env=env,
                              timeout=30, check=False)
        self.assertEqual(proc.returncode, code, proc.stdout + proc.stderr)
        return proc

    def init(self, *extra, now=NOW):
        return self.run_pr('init', '--dir', str(self.dir), '--url', URL, '--skill-dir', '/skills/pr',
                           *extra, now=now)

    def state(self):
        return json.loads(self.state_file.read_text(encoding='utf-8'))

    def write_state(self, state):
        self.state_file.write_text(json.dumps(state), encoding='utf-8')

    def finish(self):
        """Mark the state done, so that the next init replaces it."""
        state = self.state()
        state['status'] = 'done'
        self.write_state(state)

    def with_threads(self):
        if not self.state_file.exists():
            self.init()
        state = self.state()
        state['threads'] = [
            {'id': 101, 'path': 'a.go', 'line': 7, 'severity': 'blocker', 'round': 1, 'status': 'open',
             'last_reply_seen': 0, 'pushbacks': 0},
            {'id': 102, 'path': 'b.go', 'line': 9, 'severity': 'nit', 'round': 1, 'status': 'fixed',
             'last_reply_seen': 0, 'pushbacks': 0},
        ]
        self.write_state(state)

    def test_dir_from_url(self):
        for url in (URL, URL + '/files', 'http://github.com/o/r/pull/12#issuecomment-5'):
            with self.subTest(url=url):
                proc = self.run_pr('dir', '--url', url, '--data-dir', '/x/data')
                self.assertEqual(proc.stdout, '/x/data/pr/o/r/12\n')

    def test_dir_keeps_two_prs_apart(self):
        # Both names gave pr/a-b-c-1 before: the owner, the repo, and the number are three folders now.
        one = self.run_pr('dir', '--url', 'https://github.com/a-b/c/pull/1', '--data-dir', '/x/data').stdout
        two = self.run_pr('dir', '--url', 'https://github.com/a/b-c/pull/1', '--data-dir', '/x/data').stdout
        self.assertEqual((one, two), ('/x/data/pr/a-b/c/1\n', '/x/data/pr/a/b-c/1\n'))

    def test_dir_is_absolute(self):
        home = os.path.expanduser('~')
        cases = {
            '~': os.path.join(home, 'pr', 'o', 'r', '12'),
            '~/x': os.path.join(home, 'x', 'pr', 'o', 'r', '12'),
            'rel/data': os.path.join(os.getcwd(), 'rel', 'data', 'pr', 'o', 'r', '12'),
            '/x/./data/': '/x/data/pr/o/r/12',
        }
        for data_dir, want in cases.items():
            with self.subTest(data_dir=data_dir):
                proc = self.run_pr('dir', '--url', URL, '--data-dir', data_dir)
                self.assertEqual(proc.stdout, want + '\n')

    def test_url_names_stay_in_the_pr_folder(self):
        for url in ('https://github.com/../r/pull/12', 'https://github.com/o/../pull/12',
                    'https://github.com/./r/pull/12', 'https://github.com/o/./pull/12',
                    'https://github.com/o/r%2F..%2Fx/pull/12', 'https://github.com/o/r x/pull/12',
                    'https://github.com/o\\x/r/pull/12'):
            with self.subTest(url=url):
                proc = self.run_pr('dir', '--url', url, '--data-dir', '/x/data', code=2)
                self.assertEqual(proc.stdout, '')
        self.run_pr('init', '--dir', str(self.dir), '--url', 'https://github.com/o/../pull/12',
                    '--skill-dir', '/skills/pr', code=2)
        self.assertFalse(self.dir.exists())
        # Dots, dashes, and underscores inside a name are fine.
        proc = self.run_pr('dir', '--url', 'https://github.com/my_org.x/re-po.js/pull/3', '--data-dir', '/x/data')
        self.assertEqual(proc.stdout, '/x/data/pr/my_org.x/re-po.js/3\n')

    def test_init_makes_the_nested_dir(self):
        nested = self.tmp / 'data' / 'pr' / 'o' / 'r' / '12'
        self.run_pr('init', '--dir', str(nested), '--url', URL, '--skill-dir', '/skills/pr')
        self.assertTrue((nested / 'state.json').is_file())

    def test_dir_rejects_a_non_pr_url(self):
        for url in ('https://github.com/o/r/issues/12', 'https://github.com/o/r/pull/x', 'o/r#12', ''):
            with self.subTest(url=url):
                proc = self.run_pr('dir', '--url', url, '--data-dir', '/x/data', code=2)
                self.assertEqual(proc.stdout, '')
        self.run_pr('dir', '--url', URL, code=2)
        self.run_pr('dir', '--data-dir', '/x/data', code=2)

    def test_init_writes_the_state(self):
        proc = self.init()
        self.assertEqual(proc.stdout, f'state {self.state_file}\n')
        driver = {'session': 'sess-1', 'name': '', 'at': NOW}
        self.assertEqual(self.state(), {
            'version': 1,
            'pr': {'owner': 'o', 'repo': 'r', 'number': 12, 'url': URL, 'author': 'builder'},
            'me': 'reviewer',
            'mode': {'follow': False, 'confirm': False, 'html': False},
            'config': {'domain': '', 'agents': 3, 'model': 'opus'},
            'skill_dir': '/skills/pr',
            'driver': driver,
            'origin_session': 'sess-1',
            'status': 'reviewing',
            'reason': '',
            'sampled': False,
            'reviewed_head': '',
            'last_event_at': NOW,
            'rounds': [],
            'threads': [],
            'replies': [],
            'decisions': [],
        })
        self.assertEqual(fakegh.calls(self.tmp), [
            ['api', 'user', '--jq', '.login'],
            ['pr', 'view', '12', '--repo', 'o/r', '--json', 'author'],
        ])
        self.assertEqual(self.state_file.stat().st_mode & 0o077, 0)
        # The flags set the mode and the config.
        self.finish()
        self.init('--follow', '--confirm', '--html', '--domain', 'go services', '--agents', '5', '--model', 'sonnet',
                  now='2026-12-05T11:00:00Z')
        state = self.state()
        self.assertEqual(state['mode'], {'follow': True, 'confirm': True, 'html': True})
        self.assertEqual(state['config'], {'domain': 'go services', 'agents': 5, 'model': 'sonnet'})
        self.assertEqual(state['driver']['at'], '2026-12-05T11:00:00Z')

    def test_init_moves_an_old_state_aside(self):
        self.init()
        self.finish()
        first = self.state()
        self.init(now='2026-12-05T10:00:05Z')
        aside = Path(f'{self.dir}.20261205T100005Z')
        self.assertEqual(json.loads((aside / 'state.json').read_text(encoding='utf-8')), first)
        self.assertEqual(self.state()['driver']['at'], '2026-12-05T10:00:05Z')
        # A second move in the same second does not overwrite the first.
        self.finish()
        self.init(now='2026-12-05T10:00:05Z')
        self.assertTrue(aside.is_dir())
        self.assertTrue(Path(f'{aside}-1').is_dir())
        self.assertEqual(sorted(p.name for p in self.tmp.glob('state*')),
                         ['state', 'state.20261205T100005Z', 'state.20261205T100005Z-1'])

    def test_init_needs_a_session_id(self):
        self.run_pr('init', '--dir', str(self.dir), '--url', URL, '--skill-dir', '/skills/pr',
                    code=2, drop=('CLAUDE_CODE_SESSION_ID',))
        self.assertFalse(self.dir.exists())
        self.assertEqual(fakegh.calls(self.tmp), [])
        # A bad input also stops before the state is written.
        self.run_pr('init', '--dir', str(self.dir), '--url', 'nope', '--skill-dir', '/skills/pr', code=2)
        self.run_pr('init', '--dir', str(self.dir), '--url', URL, code=2)
        self.run_pr('init', '--dir', str(self.dir), '--url', URL, '--skill-dir', '/s', '--agents', '0', code=2)
        self.assertFalse(self.dir.exists())

    def test_init_fails_when_gh_fails(self):
        self.gh_env = fakegh.install(self.tmp, [{'match': 'api user', 'stdout': '', 'code': 1}])
        self.run_pr('init', '--dir', str(self.dir), '--url', URL, '--skill-dir', '/skills/pr', code=3)
        self.assertFalse(self.dir.exists())

    def test_status_lines(self):
        self.init()
        self.assertEqual(self.run_pr('status', '--dir', str(self.dir)).stdout, '\n'.join([
            f'pr o/r#12 {URL}',
            'status reviewing',
            'driver sess-1',
            'mode confirm=false html=false follow=false',
            'head none',
            'rounds 0',
            'threads open=0 fixed=0 accepted=0 pushed-back=0 escalated=0',
        ]) + '\n')
        self.with_threads()
        state = self.state()
        state['status'] = 'waiting-owner'
        state['reason'] = 'escalated thread'
        state['reviewed_head'] = 'abc123'
        state['driver'] = {'session': 'sess-2', 'name': 'second', 'at': NOW}
        state['mode'] = {'confirm': True, 'html': True}
        state['rounds'] = [{'n': 1}, {'n': 2}]
        state['threads'][0]['status'] = 'escalated'
        self.write_state(state)
        self.assertEqual(self.run_pr('status', '--dir', str(self.dir)).stdout, '\n'.join([
            f'pr o/r#12 {URL}',
            'status waiting-owner (escalated thread)',
            'driver sess-2 second',
            'mode confirm=true html=true follow=true',
            'head abc123',
            'rounds 2',
            'threads open=0 fixed=1 accepted=0 pushed-back=0 escalated=1',
        ]) + '\n')
        state['driver'] = None
        self.write_state(state)
        self.assertIn('\ndriver none\n', self.run_pr('status', '--dir', str(self.dir)).stdout)

    def test_status_refuses_a_missing_or_broken_state(self):
        self.run_pr('status', '--dir', str(self.dir), code=2)
        self.dir.mkdir()
        for text in ('[]', '5', 'null', '"x"', '{}', '{not json', '{"version": 2}'):
            with self.subTest(text=text):
                self.state_file.write_text(text, encoding='utf-8')
                self.run_pr('status', '--dir', str(self.dir), code=3)

    def test_set_status_and_reason(self):
        self.init()
        self.run_pr('set', '--dir', str(self.dir), '--status', 'watching', '--reason', 'waiting for CI')
        state = self.state()
        self.assertEqual((state['status'], state['reason']), ('watching', 'waiting for CI'))
        self.assertIn('\nstatus watching (waiting for CI)\n',
                      self.run_pr('status', '--dir', str(self.dir)).stdout)
        # A new status without a reason clears the old reason.
        self.run_pr('set', '--dir', str(self.dir), '--status', 'reviewing')
        state = self.state()
        self.assertEqual((state['status'], state['reason']), ('reviewing', ''))
        self.run_pr('set', '--dir', str(self.dir), '--sampled', 'true', '--domain', 'sql',
                    '--skill-dir', '/other')
        state = self.state()
        self.assertEqual((state['sampled'], state['config']['domain'], state['skill_dir']),
                         (True, 'sql', '/other'))
        self.assertEqual(state['status'], 'reviewing')
        self.run_pr('set', '--dir', str(self.dir), '--sampled', 'false')
        self.assertFalse(self.state()['sampled'])
        before = self.state()
        for args in (['--status', 'bogus'], ['--sampled', 'yes'], ['--reason', 'x'], []):
            with self.subTest(args=args):
                self.run_pr('set', '--dir', str(self.dir), *args, code=2)
                self.assertEqual(self.state(), before)

    def test_set_reviewed_head(self):
        self.init()
        before = self.state()
        sha = 'a' * 20 + '0123456789abcdef0123'
        proc = self.run_pr('set', '--dir', str(self.dir), '--reviewed-head', sha)
        self.assertEqual(proc.stdout, '')
        before['reviewed_head'] = sha
        self.assertEqual(self.state(), before)
        self.assertIn(f'\nhead {sha}\n', self.run_pr('status', '--dir', str(self.dir)).stdout)
        # Beside another flag in one call, both are written.
        other = 'f' * 40
        self.run_pr('set', '--dir', str(self.dir), '--reviewed-head', other, '--sampled', 'true')
        state = self.state()
        self.assertEqual((state['reviewed_head'], state['sampled']), (other, True))

    def test_set_reviewed_head_refuses_a_bad_sha(self):
        self.init()
        before = self.state_file.read_bytes()
        for value in ('abc1234', 'A' * 40, 'not-a-sha', 'a' * 41, 'g' * 40, ''):
            for extra in ([], ['--sampled', 'true']):
                with self.subTest(value=value, extra=extra):
                    self.run_pr('set', '--dir', str(self.dir), '--reviewed-head', value, *extra, code=2)
                    self.assertEqual(self.state_file.read_bytes(), before)

    def test_set_origin(self):
        # A resume by the owner's command moves origin_session to this session, and changes nothing else.
        self.init()
        before = self.state()
        self.assertEqual(before['origin_session'], 'sess-1')
        proc = self.run_pr('set', '--dir', str(self.dir), '--origin', sid='sess-9')
        self.assertEqual(proc.stdout, '')
        before['origin_session'] = 'sess-9'
        self.assertEqual(self.state(), before)
        # Beside another flag in one call, both are written. The driver does not move.
        self.run_pr('set', '--dir', str(self.dir), '--skill-dir', '/new', '--origin', sid='sess-7')
        state = self.state()
        self.assertEqual((state['origin_session'], state['skill_dir']), ('sess-7', '/new'))
        self.assertEqual(state['driver']['session'], 'sess-1')
        # --origin is a switch: it takes no value.
        self.run_pr('set', '--dir', str(self.dir), '--origin', 'sess-5', code=2)
        self.assertEqual(self.state()['origin_session'], 'sess-7')

    def test_set_origin_needs_a_session(self):
        self.init()
        before = self.state_file.read_bytes()
        for extra in ([], ['--sampled', 'true'], ['--skill-dir', '/new']):
            with self.subTest(extra=extra):
                self.run_pr('set', '--dir', str(self.dir), *extra, '--origin', code=2,
                            drop=('CLAUDE_CODE_SESSION_ID',))
                self.assertEqual(self.state_file.read_bytes(), before)

    def test_set_origin_with_a_bad_flag_writes_nothing(self):
        self.init()
        before = self.state_file.read_bytes()
        for bad in (['--status', 'bogus'], ['--sampled', 'yes'], ['--reviewed-head', 'abc'], ['--reason', 'x']):
            with self.subTest(bad=bad):
                self.run_pr('set', '--dir', str(self.dir), '--origin', *bad, code=2, sid='sess-9')
                self.assertEqual(self.state_file.read_bytes(), before)

    def test_usage_names_set_origin(self):
        proc = self.run_pr(code=2)
        self.assertIn('[--reviewed-head <sha>] [--origin]', proc.stdout + proc.stderr)

    def test_thread_set_and_seen(self):
        self.with_threads()
        self.run_pr('thread', 'set', '--dir', str(self.dir), '--thread', '101', '--status', 'pushed-back')
        thread = self.state()['threads'][0]
        self.assertEqual((thread['status'], thread['last_reply_seen']), ('pushed-back', 0))
        self.run_pr('thread', 'set', '--dir', str(self.dir), '--thread', '101', '--status', 'accepted',
                    '--seen', '555')
        threads = self.state()['threads']
        self.assertEqual((threads[0]['status'], threads[0]['last_reply_seen']), ('accepted', 555))
        self.assertEqual((threads[1]['status'], threads[1]['last_reply_seen']), ('fixed', 0))
        self.assertIn('threads open=0 fixed=1 accepted=1 pushed-back=0 escalated=0',
                      self.run_pr('status', '--dir', str(self.dir)).stdout)

    def test_thread_set_rejects_unknowns(self):
        self.with_threads()
        before = self.state()
        base = ['thread', 'set', '--dir', str(self.dir)]
        cases = [
            ['--thread', '999', '--status', 'fixed'],
            ['--thread', '101', '--status', 'done'],
            ['--thread', 'x', '--status', 'fixed'],
            ['--thread', '101'],
            ['--thread', '101', '--status', 'fixed', '--seen', 'x'],
            ['--status', 'fixed'],
        ]
        for args in cases:
            with self.subTest(args=args):
                self.run_pr(*base, *args, code=2)
                self.assertEqual(self.state(), before)
        self.run_pr('thread', 'bogus', '--dir', str(self.dir), code=2)
        self.run_pr('bogus', '--dir', str(self.dir), code=2)
        self.run_pr(code=2)

    def test_decide_keeps_the_bytes(self):
        self.with_threads()
        # Built from code points, so that this file stays ASCII.
        text = ('Do not approve before Friday.\n\n`code` ' + chr(0xe9) + chr(0x4e2d) + chr(0x1f600)
                + ' \t\n')
        text_file = self.tmp / 'decision.txt'
        text_file.write_bytes(text.encode('utf-8'))
        self.run_pr('decide', '--dir', str(self.dir), '--text-file', str(text_file))
        self.run_pr('decide', '--dir', str(self.dir), '--text-file', str(text_file), '--thread', '101',
                    now='2026-12-05T12:00:00Z')
        decisions = self.state()['decisions']
        self.assertEqual(decisions, [
            {'at': NOW, 'thread': None, 'text': text},
            {'at': '2026-12-05T12:00:00Z', 'thread': 101, 'text': text},
        ])
        before = self.state()
        self.run_pr('decide', '--dir', str(self.dir), '--text-file', str(text_file), '--thread', '999', code=2)
        self.run_pr('decide', '--dir', str(self.dir), '--text-file', str(self.tmp / 'none.txt'), code=2)
        self.run_pr('decide', '--dir', str(self.dir), code=2)
        bad = self.tmp / 'bad.txt'
        bad.write_bytes(b'\xff\xfe')
        self.run_pr('decide', '--dir', str(self.dir), '--text-file', str(bad), code=2)
        self.assertEqual(self.state(), before)

    def test_writes_are_renames(self):
        text_file = self.tmp / 'decision.txt'
        text_file.write_text('ok', encoding='utf-8')
        d = str(self.dir)
        self.init()
        self.assertEqual(sorted(p.name for p in self.dir.iterdir()), ['state.json'])
        self.with_threads()
        steps = [
            ['set', '--dir', d, '--status', 'watching'],
            ['thread', 'set', '--dir', d, '--thread', '101', '--status', 'fixed', '--seen', '3'],
            ['decide', '--dir', d, '--text-file', str(text_file)],
            ['status', '--dir', d],
        ]
        for args in steps:
            with self.subTest(args=args):
                self.run_pr(*args)
                self.assertEqual(sorted(p.name for p in self.dir.iterdir()), ['state.json'])
        self.assertEqual([p for p in self.tmp.rglob('*.tmp')], [])


HEAD = 'c0ffee1234'
REVIEW_URL = URL + '#pullrequestreview-900'
POSTED = json.dumps({'id': 900, 'html_url': REVIEW_URL, 'state': 'COMMENTED'})
BLOCKER = {'path': 'a.go', 'line': 7, 'side': 'RIGHT', 'body': 'This drops the error.'}
NIT = {'path': 'b.go', 'line': 9, 'side': 'RIGHT', 'body': 'nit: a shorter name reads better.'}


def thread(tid, severity, status):
    return {'id': tid, 'path': 'x.go', 'line': tid, 'severity': severity, 'round': 1, 'status': status,
            'last_reply_seen': 0, 'pushbacks': 0}


@unittest.skipUnless(NODE, 'node is not on PATH')
class PostCommand(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.dir = self.tmp / 'state'
        self.dir.mkdir()
        self.state_file = self.dir / 'state.json'
        self.payload_file = self.tmp / 'payload.json'
        self.write_state(self.base_state())
        self.routes()

    def base_state(self):
        return {
            'version': 1,
            'pr': {'owner': 'o', 'repo': 'r', 'number': 12, 'url': URL, 'author': 'builder'},
            'me': 'reviewer',
            'mode': {'confirm': False, 'html': False},
            'config': {'domain': '', 'agents': 3, 'model': 'opus'},
            'skill_dir': '/skills/pr',
            'driver': {'session': 'sess-1', 'name': '', 'at': NOW},
            'origin_session': 'sess-1',
            'status': 'reviewing',
            'reason': '',
            'sampled': False,
            'reviewed_head': '',
            'last_event_at': '2026-12-05T09:00:00Z',
            'rounds': [], 'threads': [], 'replies': [], 'decisions': [],
        }

    def routes(self, view=None, login='reviewer', reviews='[]', comments='[]', first=()):
        """Install the fake gh. `first` routes come before the default ones."""
        pr = {'state': 'OPEN', 'isDraft': False, 'headRefOid': HEAD, 'author': {'login': 'builder'}}
        pr.update(view or {})
        self.gh_env = fakegh.install(self.tmp, [
            *first,
            {'match': 'reviews/900/comments', 'stdout': comments},
            {'match': '--method POST', 'stdout': POSTED},
            {'match': 'pulls/12/reviews --paginate', 'stdout': reviews},
            {'match': 'api user', 'stdout': login + '\n'},
            {'match': 'pr view 12', 'stdout': json.dumps(pr)},
        ])

    def run_pr(self, *args, code=0, now=NOW):
        env = {k: v for k, v in os.environ.items() if k not in ('CLAUDE_CODE_SESSION_ID', 'MONET_PR_NOW')}
        env.update(self.gh_env)
        env.update({'CLAUDE_CODE_SESSION_ID': 'sess-1', 'MONET_PR_NOW': now})
        proc = subprocess.run([NODE, str(SCRIPT), *args], capture_output=True, text=True, env=env,
                              timeout=30, check=False)
        self.assertEqual(proc.returncode, code, proc.stdout + proc.stderr)
        return proc

    def state(self):
        return json.loads(self.state_file.read_text(encoding='utf-8'))

    def write_state(self, state):
        self.state_file.write_text(json.dumps(state), encoding='utf-8')

    def edit_state(self, **fields):
        state = self.state()
        state.update(fields)
        self.write_state(state)

    def payload(self, event='COMMENT', comments=(BLOCKER, NIT), severities=('blocker', 'nit'), body='Two notes.'):
        payload = {'review': {'commit_id': HEAD, 'event': event, 'body': body, 'comments': list(comments)},
                   'meta': [{'severity': s, 'category': 'correctness'} for s in severities]}
        self.payload_file.write_text(json.dumps(payload), encoding='utf-8')
        return payload

    def post(self, *extra, code=0, now=NOW):
        return self.run_pr('post', '--dir', str(self.dir), '--payload', str(self.payload_file), *extra,
                           code=code, now=now)

    def posts(self):
        return [c for c in fakegh.calls(self.tmp) if '--method' in c]

    def posted_comments(self):
        """The comments GitHub returns for review 900, as two pages."""
        return (json.dumps([{'id': 5001, 'path': 'a.go', 'line': 7, 'body': BLOCKER['body']}])
                + json.dumps([{'id': 5002, 'path': 'b.go', 'line': 9, 'body': NIT['body']}]))

    def assert_refused(self, proc, before, reason):
        self.assertEqual(proc.stdout, f'refused: {reason}\n')
        self.assertEqual(self.posts(), [])
        self.assertEqual(self.state(), before)

    def test_single_review_with_and_without_html(self):
        for html in (False, True):
            for auto in (False, True):
                with self.subTest(html=html, auto=auto):
                    self.write_state(self.base_state())
                    self.edit_state(status='done')
                    # A single review needs no follow-up comment IDs.
                    self.routes()
                    self.run_pr('init', '--dir', str(self.dir), '--url', URL, '--skill-dir', '/skills/pr',
                                *(['--html'] if html else []))
                    mode = self.state()['mode']
                    self.assertEqual(mode, {'follow': False, 'confirm': False, 'html': html})
                    self.payload()
                    before = len(self.posts())
                    if not auto:
                        self.post(code=7)
                        self.assertEqual(len(self.posts()), before)
                    self.post('--post' if auto else '--confirmed')
                    self.assertEqual(self.state()['status'], 'done')
                    self.assertEqual(self.state()['rounds'][0]['event'], 'COMMENT')
                    self.post('--post', code=7)
                    self.assertEqual(len(self.posts()), before + 1)

    def test_single_review_rejects_unsafe_posts(self):
        self.edit_state(mode={'follow': False, 'confirm': False, 'html': False})
        self.payload(event='APPROVE', comments=(), severities=())
        self.post('--post', code=7)
        self.payload(comments=(), severities=())
        self.post('--confirmed', code=7)
        self.payload()
        self.post('--post', '--confirmed', code=7)
        self.routes(view={'headRefOid': 'moved'})
        self.post('--post', code=6)
        for follow, confirm in ((True, False), (False, True)):
            self.edit_state(mode={'follow': follow, 'confirm': confirm, 'html': False})
            self.post('--post', code=7)
        self.assertEqual(self.posts(), [])

    def test_single_review_does_not_retry_an_uncertain_send(self):
        self.edit_state(mode={'follow': False, 'confirm': False, 'html': False})
        self.payload()
        self.routes(first=[{'match': '--method POST', 'stdout': '{}'}])
        self.post('--post', code=3)
        self.post('--post', code=7)
        self.assertEqual(len(self.posts()), 1)

    def test_post_refuses_another_driver(self):
        self.payload()
        for driver in ({'session': 'sess-2', 'name': '', 'at': NOW}, None):
            with self.subTest(driver=driver):
                self.edit_state(driver=driver)
                before = self.state()
                self.post(code=4)
                self.assertEqual(fakegh.calls(self.tmp), [])
                self.assertEqual(self.state(), before)

    def test_post_needs_confirmed_under_confirm(self):
        self.payload()
        self.edit_state(mode={'confirm': True, 'html': False})
        before = self.state()
        proc = self.post(code=7)
        self.assert_refused(proc, before, '--confirmed is missing under --confirm')
        self.assertEqual(fakegh.calls(self.tmp), [])
        self.routes(comments=self.posted_comments())
        self.post('--confirmed')
        self.assertEqual(len(self.posts()), 1)

    def test_post_refuses_another_account(self):
        self.payload()
        self.routes(login='someone')
        before = self.state()
        self.post(code=5)
        self.assertEqual(fakegh.calls(self.tmp), [['api', 'user', '--jq', '.login']])
        self.assertEqual(self.state(), before)

    def test_post_refuses_a_moved_head(self):
        self.payload()
        self.routes(view={'headRefOid': 'beef99'})
        before = self.state()
        proc = self.post(code=6)
        self.assertEqual(proc.stdout, 'moved OPEN beef99\n')
        self.assertEqual(self.posts(), [])
        self.assertEqual(self.state(), before)

    def test_post_refuses_a_closed_pr(self):
        self.payload()
        for pr_state in ('CLOSED', 'MERGED'):
            with self.subTest(state=pr_state):
                self.routes(view={'state': pr_state})
                before = self.state()
                proc = self.post(code=6)
                self.assertEqual(proc.stdout, f'moved {pr_state} {HEAD}\n')
                self.assertEqual(self.posts(), [])
                self.assertEqual(self.state(), before)

    def test_approve_refused_when(self):
        cases = {
            'diff sampled': ({'sampled': True}, {}, [], ('nit',)),
            'delta sampled': ({}, {}, ['--delta-sampled'], ('nit',)),
            'delta blockers 1': ({}, {}, ['--delta-blockers', '1'], ('nit',)),
            'draft': ({}, {'isDraft': True}, [], ('nit',)),
            'author is me': ({}, {'author': {'login': 'reviewer'}}, [], ('nit',)),
            'thread 101 blocker open': ({'threads': [thread(101, 'blocker', 'open')]}, {}, [], ('nit',)),
            'thread 102 suggestion pushed-back': ({'threads': [thread(102, 'suggestion', 'pushed-back')]}, {},
                                                  [], ('nit',)),
            'thread 103 escalated': ({'threads': [thread(103, 'nit', 'escalated')]}, {}, [], ('nit',)),
            'a blocker in the review': ({}, {}, [], ('blocker',)),
            'a suggestion in round 1': ({}, {}, [], ('suggestion',)),
        }
        for name, (fields, view, flags, severities) in cases.items():
            with self.subTest(reason=name):
                self.write_state(self.base_state())
                self.edit_state(**fields)
                self.routes(view=view)
                self.payload(event='APPROVE', comments=(NIT,), severities=severities)
                before = self.state()
                self.assert_refused(self.post(*flags, code=7), before, f'approval held by {name}')

    def test_approve_with_nits_only_posts(self):
        self.payload(event='APPROVE', comments=(NIT,), severities=('nit',), body='The retry loop is clear.')
        self.routes(comments=json.dumps([{'id': 5002, 'path': 'b.go', 'line': 9, 'body': NIT['body']}]))
        proc = self.post()
        self.assertEqual(proc.stdout, f'posted {REVIEW_URL} 900 APPROVE 1\n')
        sent = json.loads((self.dir / 'round-1.review.json').read_text(encoding='utf-8'))
        self.assertEqual(sent['event'], 'APPROVE')
        self.assertEqual([t['severity'] for t in self.state()['threads']], ['nit'])

    def test_approve_round_one_refuses_a_suggestion(self):
        self.payload(event='APPROVE', comments=(NIT,), severities=('suggestion',))
        before = self.state()
        proc = self.post(code=7)
        self.assert_refused(proc, before, 'approval held by a suggestion in round 1')

    def test_comment_review_posts_and_records_threads(self):
        payload = self.payload()
        self.routes(comments=self.posted_comments())
        proc = self.post()
        self.assertEqual(proc.stdout, f'posted {REVIEW_URL} 900 COMMENT 2\n')
        review_file = self.dir / 'round-1.review.json'
        self.assertEqual(fakegh.calls(self.tmp), [
            ['api', 'user', '--jq', '.login'],
            ['pr', 'view', '12', '--repo', 'o/r', '--json', 'state,isDraft,headRefOid,author'],
            ['api', '--method', 'POST', 'repos/o/r/pulls/12/reviews', '--input', str(review_file)],
            ['api', 'repos/o/r/pulls/12/reviews/900/comments', '--paginate'],
        ])
        self.assertEqual(json.loads((self.dir / 'round-1.json').read_text(encoding='utf-8')), payload)
        self.assertEqual(json.loads(review_file.read_text(encoding='utf-8')), payload['review'])
        state = self.state()
        self.assertEqual(state['rounds'], [{
            'n': 1, 'head': HEAD, 'started_at': NOW, 'delta_blockers': 0, 'delta_sampled': False,
            'review_id': 900, 'event': 'COMMENT', 'posted_at': NOW,
        }])
        self.assertEqual(state['threads'], [
            {'id': 5001, 'path': 'a.go', 'line': 7, 'severity': 'blocker', 'round': 1, 'status': 'open',
             'last_reply_seen': 0, 'pushbacks': 0},
            {'id': 5002, 'path': 'b.go', 'line': 9, 'severity': 'nit', 'round': 1, 'status': 'open',
             'last_reply_seen': 0, 'pushbacks': 0},
        ])
        self.assertEqual((state['status'], state['reviewed_head'], state['last_event_at']),
                         ('watching', HEAD, NOW))
        self.assertEqual(sorted(p.name for p in self.dir.iterdir()),
                         ['round-1.json', 'round-1.review.json', 'state.json'])

    def test_approve_sets_approved(self):
        # Round 2: the blocker of round 1 is fixed, and a new suggestion rides in the approval.
        self.edit_state(rounds=[{'n': 1, 'head': 'old1', 'started_at': '2026-12-05T08:00:00Z',
                                 'delta_blockers': 0, 'delta_sampled': False, 'review_id': 800,
                                 'event': 'COMMENT', 'posted_at': '2026-12-05T08:01:00Z'}],
                        threads=[thread(101, 'blocker', 'fixed')])
        self.payload(event='APPROVE', comments=(NIT,), severities=('suggestion',))
        self.routes(comments=json.dumps([{'id': 5002, 'path': 'b.go', 'line': 9, 'body': NIT['body']}]))
        proc = self.post('--delta-blockers', '0')
        self.assertEqual(proc.stdout, f'posted {REVIEW_URL} 900 APPROVE 1\n')
        state = self.state()
        self.assertEqual(state['status'], 'approved')
        self.assertEqual([(r['n'], r['review_id'], r['event']) for r in state['rounds']],
                         [(1, 800, 'COMMENT'), (2, 900, 'APPROVE')])
        self.assertEqual([(t['id'], t['severity'], t['round']) for t in state['threads']],
                         [(101, 'blocker', 1), (5002, 'suggestion', 2)])
        self.assertTrue((self.dir / 'round-2.review.json').exists())

    def test_github_422_records_nothing(self):
        self.payload()
        rejected = '{"message":"Validation Failed","errors":["Line could not be resolved"]}'
        other = [{'id': 7, 'user': {'login': 'reviewer'}, 'commit_id': 'old1', 'body': 'Two notes.',
                  'state': 'COMMENTED', 'submitted_at': '2026-12-05T10:05:00Z', 'html_url': URL + '#pullrequestreview-7'}]
        self.routes(reviews=json.dumps(other), comments=self.posted_comments(),
                    first=[{'match': '--method POST', 'stdout': rejected, 'code': 1, 'once': True}])
        before = self.state()
        proc = self.post(code=8)
        self.assertIn('Validation Failed', proc.stdout)
        state = self.state()
        self.assertEqual(state['rounds'], [{
            'n': 1, 'head': HEAD, 'started_at': NOW, 'delta_blockers': 0, 'delta_sampled': False,
            'review_id': None, 'event': None, 'posted_at': None,
        }])
        del state['rounds']
        del before['rounds']
        self.assertEqual(state, before)
        # The next post finds no review of this round on GitHub, so it posts again.
        proc = self.post(now='2026-12-05T10:10:00Z')
        self.assertEqual(proc.stdout, f'posted {REVIEW_URL} 900 COMMENT 2\n')
        self.assertEqual(len(self.posts()), 2)
        self.assertIn(['api', 'repos/o/r/pulls/12/reviews', '--paginate'], fakegh.calls(self.tmp))
        state = self.state()
        self.assertEqual([(r['n'], r['review_id'], r['started_at']) for r in state['rounds']],
                         [(1, 900, NOW)])

    def started_round(self):
        self.edit_state(rounds=[{'n': 1, 'head': HEAD, 'started_at': '2026-12-05T09:30:00Z',
                                 'delta_blockers': 0, 'delta_sampled': False, 'review_id': None,
                                 'event': None, 'posted_at': None}])

    def test_crashed_round_adopts_its_review(self):
        self.payload()
        self.started_round()
        reviews = [
            [{'id': 899, 'user': {'login': 'reviewer'}, 'commit_id': HEAD, 'body': 'other',
              'state': 'COMMENTED', 'submitted_at': '2026-12-05T09:40:00Z', 'html_url': URL + '#pullrequestreview-899'}],
            [{'id': 900, 'user': {'login': 'reviewer'}, 'commit_id': HEAD, 'body': 'Two notes.',
              'state': 'COMMENTED', 'submitted_at': '2026-12-05T09:31:00Z', 'html_url': REVIEW_URL}],
        ]
        self.routes(reviews=''.join(json.dumps(page) for page in reviews), comments=self.posted_comments())
        proc = self.post()
        self.assertEqual(proc.stdout, f'posted {REVIEW_URL} 900 COMMENT 2\n')
        self.assertEqual(self.posts(), [])
        state = self.state()
        self.assertEqual((state['rounds'][0]['review_id'], state['rounds'][0]['event']), (900, 'COMMENT'))
        self.assertEqual([t['id'] for t in state['threads']], [5001, 5002])
        self.assertEqual(state['status'], 'watching')

    def test_hand_written_review_is_not_adopted(self):
        self.payload()
        self.started_round()
        reviews = [
            # The owner's own review in the GitHub UI, at the same commit, with another body.
            {'id': 801, 'user': {'login': 'reviewer'}, 'commit_id': HEAD, 'body': 'Looks fine to me.',
             'state': 'COMMENTED', 'submitted_at': '2026-12-05T09:45:00Z'},
            # The same body, but submitted before the round began.
            {'id': 802, 'user': {'login': 'reviewer'}, 'commit_id': HEAD, 'body': 'Two notes.',
             'state': 'COMMENTED', 'submitted_at': '2026-12-05T09:00:00Z'},
            # The same body and commit, by another user.
            {'id': 803, 'user': {'login': 'builder'}, 'commit_id': HEAD, 'body': 'Two notes.',
             'state': 'COMMENTED', 'submitted_at': '2026-12-05T09:45:00Z'},
        ]
        self.routes(reviews=json.dumps(reviews), comments=self.posted_comments())
        self.post()
        self.assertEqual(len(self.posts()), 1)
        self.assertEqual(self.state()['rounds'][0]['review_id'], 900)
        self.assertEqual(len(self.state()['rounds']), 1)

    def test_crash_in_the_same_second_adopts_its_review(self):
        # The round began at .700 of a second, and GitHub keeps whole seconds only.
        self.payload()
        self.started_round()
        self.state_file.write_text(self.state_file.read_text(encoding='utf-8').replace(
            '2026-12-05T09:30:00Z', '2026-12-05T09:30:00.700Z'), encoding='utf-8')
        mine = [{'id': 900, 'user': {'login': 'reviewer'}, 'commit_id': HEAD, 'body': 'Two notes.',
                 'state': 'COMMENTED', 'submitted_at': '2026-12-05T09:30:00Z', 'html_url': REVIEW_URL}]
        self.routes(reviews=json.dumps(mine), comments=self.posted_comments())
        self.post()
        self.assertEqual(self.posts(), [])
        self.assertEqual(self.state()['rounds'][0]['review_id'], 900)

    def test_meta_severity_must_be_known(self):
        metas = ([{'severity': 'Blocker', 'category': 'x'}], [{'category': 'x'}], [None], ['blocker'])
        for meta in metas:
            with self.subTest(meta=meta):
                self.payload_file.write_text(json.dumps({
                    'review': {'commit_id': HEAD, 'event': 'APPROVE', 'body': 'b', 'comments': [NIT]},
                    'meta': meta}), encoding='utf-8')
                self.post(code=2)
        self.assertEqual(fakegh.calls(self.tmp), [])

    def test_failed_thread_fetch_retry_posts_once(self):
        self.payload()
        mine = [{'id': 900, 'user': {'login': 'reviewer'}, 'commit_id': HEAD, 'body': 'Two notes.',
                 'state': 'COMMENTED', 'submitted_at': NOW, 'html_url': REVIEW_URL}]
        self.routes(reviews=json.dumps(mine), comments=self.posted_comments(),
                    first=[{'match': 'reviews/900/comments', 'stdout': '', 'code': 1, 'once': True}])
        self.post(code=3)
        state = self.state()
        self.assertEqual([(r['n'], r['review_id']) for r in state['rounds']], [(1, None)])
        self.assertEqual((state['threads'], state['status']), ([], 'reviewing'))
        proc = self.post(now='2026-12-05T10:02:00Z')
        self.assertEqual(proc.stdout, f'posted {REVIEW_URL} 900 COMMENT 2\n')
        self.assertEqual(len(self.posts()), 1)
        state = self.state()
        self.assertEqual([(r['n'], r['review_id'], r['event']) for r in state['rounds']], [(1, 900, 'COMMENT')])
        self.assertEqual([t['id'] for t in state['threads']], [5001, 5002])

    def test_short_thread_read_records_nothing(self):
        # A stale read after the POST gives no comment, or fewer than the payload sent.
        short = {
            'empty': '[]',
            'short': json.dumps([{'id': 5002, 'path': 'b.go', 'line': 9, 'body': NIT['body']}]),
        }
        mine = [{'id': 900, 'user': {'login': 'reviewer'}, 'commit_id': HEAD, 'body': 'Two notes.',
                 'state': 'COMMENTED', 'submitted_at': NOW, 'html_url': REVIEW_URL}]
        for name, first_read in short.items():
            with self.subTest(read=name):
                self.write_state(self.base_state())
                for f in self.dir.glob('round-*'):
                    f.unlink()
                self.payload()
                self.routes(reviews=json.dumps(mine), comments=self.posted_comments(),
                            first=[{'match': 'reviews/900/comments', 'stdout': first_read, 'once': True}])
                proc = self.post(code=3)
                n = 0 if name == 'empty' else 1
                self.assertIn(f'GitHub gave {n} comments of review 900, and the payload has 2', proc.stderr)
                state = self.state()
                self.assertEqual([(r['n'], r['review_id']) for r in state['rounds']], [(1, None)])
                self.assertEqual((state['threads'], state['status'], state['reviewed_head']), ([], 'reviewing', ''))
                # The next post adopts the review and reads its comments again.
                proc = self.post(now='2026-12-05T10:02:00Z')
                self.assertEqual(proc.stdout, f'posted {REVIEW_URL} 900 COMMENT 2\n')
                self.assertEqual(len(self.posts()), 1)
                state = self.state()
                self.assertEqual([(r['n'], r['review_id']) for r in state['rounds']], [(1, 900)])
                self.assertEqual([(t['id'], t['severity']) for t in state['threads']],
                                 [(5001, 'blocker'), (5002, 'nit')])

    def test_approve_with_no_comment_posts(self):
        self.payload(event='APPROVE', comments=(), severities=(), body='The retry loop is clear.')
        proc = self.post()
        self.assertEqual(proc.stdout, f'posted {REVIEW_URL} 900 APPROVE 0\n')
        self.assertEqual(self.state()['threads'], [])

    def test_comment_body_with_crlf_keeps_its_severity(self):
        body = 'this drops the error.\n\n```suggestion\nreturn err\n```\n'
        self.payload(comments=({'path': 'a.go', 'line': 7, 'side': 'RIGHT', 'body': body}, NIT))
        back = body.replace('\n', '\r\n').rstrip()
        self.routes(comments=json.dumps([{'id': 5001, 'path': 'a.go', 'line': 7, 'body': back},
                                         {'id': 5002, 'path': 'b.go', 'line': 9, 'body': NIT['body'] + '\n'}]))
        self.post()
        self.assertEqual([(t['id'], t['severity']) for t in self.state()['threads']],
                         [(5001, 'blocker'), (5002, 'nit')])

    def test_crashed_round_adopts_a_body_with_crlf(self):
        self.payload(body='Two notes.\nOne blocks.\n')
        self.started_round()
        mine = [{'id': 900, 'user': {'login': 'reviewer'}, 'commit_id': HEAD, 'body': 'Two notes.\r\nOne blocks.',
                 'state': 'COMMENTED', 'submitted_at': '2026-12-05T09:31:00Z', 'html_url': REVIEW_URL}]
        self.routes(reviews=json.dumps(mine), comments=self.posted_comments())
        proc = self.post()
        self.assertEqual(proc.stdout, f'posted {REVIEW_URL} 900 COMMENT 2\n')
        self.assertEqual(self.posts(), [])
        self.assertEqual(self.state()['rounds'][0]['review_id'], 900)

    def test_thread_of_unknown_severity_holds(self):
        no_key = thread(102, 'blocker', 'pushed-back')
        del no_key['severity']
        self.edit_state(threads=[thread(101, None, 'open'), no_key, thread(103, 'Blocker', 'open'),
                                 thread(104, None, 'fixed'), thread(105, None, 'accepted')])
        self.assertEqual(self.ready(), 'hold: thread 101 unknown severity; thread 102 unknown severity; '
                         'thread 103 unknown severity\n')
        self.payload(event='APPROVE', comments=(NIT,), severities=('nit',))
        before = self.state()
        self.assert_refused(self.post(code=7), before, 'approval held by thread 101 unknown severity; '
                            'thread 102 unknown severity; thread 103 unknown severity')

    def test_retry_with_a_new_body_adopts_the_sent_review(self):
        sent = self.payload()
        self.started_round()
        (self.dir / 'round-1.json').write_text(json.dumps(sent), encoding='utf-8')
        (self.dir / 'round-1.review.json').write_text(json.dumps(sent['review']), encoding='utf-8')
        self.payload(body='Two short notes.')
        mine = [{'id': 900, 'user': {'login': 'reviewer'}, 'commit_id': HEAD, 'body': 'Two notes.',
                 'state': 'COMMENTED', 'submitted_at': '2026-12-05T09:31:00Z', 'html_url': REVIEW_URL}]
        self.routes(reviews=json.dumps(mine), comments=self.posted_comments())
        proc = self.post()
        self.assertEqual(proc.stdout, f'posted {REVIEW_URL} 900 COMMENT 2\n')
        self.assertEqual(self.posts(), [])
        self.assertEqual(json.loads((self.dir / 'round-1.json').read_text(encoding='utf-8')), sent)
        self.assertEqual(json.loads((self.dir / 'round-1.review.json').read_text(encoding='utf-8')),
                         sent['review'])
        state = self.state()
        self.assertEqual(state['rounds'][0]['review_id'], 900)
        self.assertEqual([(t['id'], t['severity']) for t in state['threads']], [(5001, 'blocker'), (5002, 'nit')])

    def test_post_needs_a_review_id(self):
        self.payload()
        for answer in ({'html_url': REVIEW_URL}, {'id': 'x', 'html_url': REVIEW_URL}, {'id': 0}):
            with self.subTest(answer=answer):
                self.write_state(self.base_state())
                self.routes(first=[{'match': '--method POST', 'stdout': json.dumps(answer)}])
                self.post(code=3)
                state = self.state()
                self.assertEqual(state['rounds'][0]['review_id'], None)
                self.assertEqual((state['threads'], state['status']), ([], 'reviewing'))
        # A review id with no html_url prints the review URL built from the PR URL.
        self.write_state(self.base_state())
        self.routes(comments=self.posted_comments(), first=[{'match': '--method POST', 'stdout': '{"id": 900}'}])
        self.assertEqual(self.post().stdout, f'posted {REVIEW_URL} 900 COMMENT 2\n')

    def test_approve_resuming_round_one_refuses_a_suggestion(self):
        self.started_round()
        self.payload(event='APPROVE', comments=(NIT,), severities=('suggestion',))
        before = self.state()
        proc = self.post(code=7)
        self.assert_refused(proc, before, 'approval held by a suggestion in round 1')

    def test_never_adopts_a_review_an_earlier_round_recorded(self):
        # Round 1 posted review 900 at this head with an empty body. Round 2, at the same head and
        # body, began 3 minutes later and has no review id after a failed post.
        round1 = [{'id': 900, 'user': {'login': 'reviewer'}, 'commit_id': HEAD, 'body': '',
                   'state': 'COMMENTED', 'submitted_at': '2026-12-05T10:00:00Z', 'html_url': REVIEW_URL}]
        for event in ('APPROVE', 'COMMENT'):
            with self.subTest(event=event):
                self.write_state(self.base_state())
                self.edit_state(rounds=[
                    {'n': 1, 'head': HEAD, 'started_at': '2026-12-05T09:59:00Z', 'delta_blockers': 0,
                     'delta_sampled': False, 'review_id': 900, 'event': 'COMMENT',
                     'posted_at': '2026-12-05T10:00:00Z'},
                    {'n': 2, 'head': HEAD, 'started_at': '2026-12-05T10:03:00Z', 'delta_blockers': 0,
                     'delta_sampled': False, 'review_id': None, 'event': None, 'posted_at': None}],
                    threads=[thread(5001, 'nit', 'open')])
                self.payload(event=event, comments=(), severities=(), body='')
                self.routes(reviews=json.dumps(round1), first=[
                    {'match': 'reviews/901/comments', 'stdout': '[]'},
                    {'match': '--method POST', 'stdout': json.dumps({'id': 901, 'html_url': URL + '#r901'})}])
                proc = self.post(now='2026-12-05T10:04:00Z')
                self.assertEqual(proc.stdout, f'posted {URL}#r901 901 {event} 0\n')
                self.assertEqual(len(self.posts()), 1)
                state = self.state()
                self.assertEqual([(r['n'], r['review_id']) for r in state['rounds']], [(1, 900), (2, 901)])
                ids = [t['id'] for t in state['threads']]
                self.assertEqual(len(ids), len(set(ids)))

    def test_payload_lengths_must_match(self):
        self.payload(severities=('blocker',))
        before = self.state()
        self.post(code=2)
        self.assertEqual(fakegh.calls(self.tmp), [])
        for text in ('{not json', '[]', '{"review": {}, "meta": []}'):
            with self.subTest(text=text):
                self.payload_file.write_text(text, encoding='utf-8')
                self.post(code=2)
        self.assertEqual(fakegh.calls(self.tmp), [])
        # An event other than APPROVE or COMMENT is a usage error, and nothing is posted.
        self.payload(event='REQUEST_CHANGES')
        self.post(code=2)
        self.assertEqual(self.posts(), [])
        self.assertEqual(self.state(), before)

    def test_ready_lists_every_reason(self):
        self.edit_state(sampled=True, threads=[thread(101, 'blocker', 'open'),
                                               thread(102, 'suggestion', 'pushed-back'),
                                               thread(103, 'nit', 'escalated'),
                                               thread(104, 'nit', 'open')])
        self.routes(view={'isDraft': True, 'author': {'login': 'reviewer'}})
        before = self.state()
        proc = self.run_pr('ready', '--dir', str(self.dir), '--delta-blockers', '2', '--delta-sampled')
        self.assertEqual(proc.stdout, 'hold: diff sampled; delta sampled; delta blockers 2; draft; author is me; '
                         'thread 101 blocker open; thread 102 suggestion pushed-back; thread 103 escalated\n')
        self.assertEqual(fakegh.calls(self.tmp),
                         [['pr', 'view', '12', '--repo', 'o/r', '--json', 'state,isDraft,headRefOid,author']])
        self.assertEqual(self.state(), before)

    def test_ready_when_clear(self):
        self.edit_state(threads=[thread(101, 'blocker', 'fixed'), thread(102, 'suggestion', 'accepted'),
                                 thread(103, 'nit', 'open'), thread(104, 'nit', 'pushed-back')])
        proc = self.run_pr('ready', '--dir', str(self.dir), '--delta-blockers', '0')
        self.assertEqual(proc.stdout, 'ready\n')
        self.run_pr('ready', '--dir', str(self.dir), '--delta-blockers', 'x', code=2)

    def ready(self):
        return self.run_pr('ready', '--dir', str(self.dir)).stdout

    def round_threads(self, event, *threads):
        """Set threads of round 2, and rounds 1 and 2, round 2 with `event` (no event key when it is 'none')."""
        rounds = [{'n': 1, 'head': HEAD, 'event': 'COMMENT', 'review_id': 898},
                  {'n': 2, 'head': HEAD, 'event': event, 'review_id': 899}]
        if event == 'none':
            del rounds[1]['event']
        self.edit_state(rounds=rounds, threads=[dict(t, round=2) for t in threads])

    def write_held(self, entries):
        text = entries if isinstance(entries, str) else json.dumps(entries)
        (self.dir / 'held.json').write_text(text, encoding='utf-8')

    def held(self, status, kind='repeat', path='a.go', line=7):
        return {'round': 2, 'kind': kind, 'severity': 'suggestion', 'path': path, 'line': line,
                'where': '', 'note': 'n', 'status': status}

    def test_ready_skips_a_suggestion_of_an_approve_round(self):
        self.round_threads('APPROVE', thread(101, 'suggestion', 'open'))
        self.assertEqual(self.ready(), 'ready\n')
        # An APPROVE is not refused for it.
        self.payload(event='APPROVE', comments=(NIT,), severities=('nit',))
        self.routes(comments=json.dumps([{'id': 5002, 'path': 'b.go', 'line': 9, 'body': NIT['body']}]))
        self.assertEqual(self.post().stdout, f'posted {REVIEW_URL} 900 APPROVE 1\n')
        # The skip is for an open or pushed-back suggestion only: a blocker or an escalated thread still holds.
        cases = {
            'thread 102 blocker open': thread(102, 'blocker', 'open'),
            'thread 103 blocker pushed-back': thread(103, 'blocker', 'pushed-back'),
            'thread 104 escalated': thread(104, 'suggestion', 'escalated'),
        }
        for reason, t in cases.items():
            with self.subTest(reason=reason):
                self.write_state(self.base_state())
                self.round_threads('APPROVE', thread(101, 'suggestion', 'open'), t)
                self.assertEqual(self.ready(), f'hold: {reason}\n')

    def test_pushed_back_rider_holds_no_later_approval(self):
        # The rider got one pushback, and then a push dismissed the approval that carried it.
        self.round_threads('APPROVE', thread(101, 'suggestion', 'pushed-back'))
        events = self.dir / 'events.log'
        events.write_text('DISMISSED 899\n', encoding='utf-8')
        self.assertEqual(self.ready(), 'ready\n')
        self.payload(event='APPROVE', comments=(NIT,), severities=('nit',))
        self.routes(comments=json.dumps([{'id': 5002, 'path': 'b.go', 'line': 9, 'body': NIT['body']}]))
        self.assertEqual(self.post().stdout, f'posted {REVIEW_URL} 900 APPROVE 1\n')
        # A pushed-back suggestion of a COMMENT round still holds.
        self.write_state(self.base_state())
        self.round_threads('COMMENT', thread(101, 'suggestion', 'pushed-back'))
        self.assertEqual(self.ready(), 'hold: thread 101 suggestion pushed-back\n')

    def test_ready_holds_a_suggestion_of_a_comment_round(self):
        self.round_threads('COMMENT', thread(101, 'suggestion', 'open'))
        self.assertEqual(self.ready(), 'hold: thread 101 suggestion open\n')

    def test_ready_holds_a_suggestion_whose_round_has_no_event(self):
        for event in (None, 'none'):
            with self.subTest(event=event):
                self.round_threads(event, thread(101, 'suggestion', 'open'))
                self.assertEqual(self.ready(), 'hold: thread 101 suggestion open\n')
        # A round that is not in the state holds too.
        self.edit_state(rounds=[{'n': 1, 'head': HEAD, 'event': 'APPROVE', 'review_id': 898}])
        self.assertEqual(self.ready(), 'hold: thread 101 suggestion open\n')

    def test_ready_holds_an_open_held_entry(self):
        self.write_held([self.held('open')])
        self.assertEqual(self.ready(), 'hold: held repeat a.go:7\n')
        # Thread reasons first, then the held reasons in file order. An entry that is not an object, or
        # has no string status, counts as open.
        self.edit_state(threads=[thread(101, 'blocker', 'open')])
        no_status = self.held('open', kind='unverified', path='c.go', line=3)
        del no_status['status']
        self.write_held([self.held('open', path='z.go', line=1), self.held('fixed'), 'x',
                         dict(self.held('open'), status=5), no_status, {}, self.held('open', path='b.go', line=2)])
        self.assertEqual(self.ready(), 'hold: thread 101 blocker open; held repeat z.go:1; held entry 3 unreadable; '
                         'held repeat a.go:7; held unverified c.go:3; held ? ?:?; held repeat b.go:2\n')

    def test_ready_ignores_a_closed_held_entry(self):
        self.write_held([self.held('fixed'), self.held('accepted', kind='unverified')])
        self.assertEqual(self.ready(), 'ready\n')
        self.write_held([])
        self.assertEqual(self.ready(), 'ready\n')

    def test_ready_holds_on_an_unreadable_held_file(self):
        for text in ('[{not json', json.dumps({'status': 'fixed'})):
            with self.subTest(text=text):
                self.write_held(text)
                self.assertEqual(self.ready(), 'hold: held.json unreadable\n')

    def test_ready_holds_on_a_dangling_held_link(self):
        (self.dir / 'held.json').symlink_to(self.tmp / 'missing.json')
        self.assertEqual(self.ready(), 'hold: held.json unreadable\n')
        self.payload(event='APPROVE', comments=(NIT,), severities=('nit',))
        before = self.state()
        self.assert_refused(self.post(code=7), before, 'approval held by held.json unreadable')

    def test_ready_holds_an_entry_of_an_unknown_status(self):
        # Only `fixed` and `accepted` free an entry.
        self.write_held([self.held('Open'), self.held('done', path='b.go', line=2)])
        self.assertEqual(self.ready(), 'hold: held repeat a.go:7; held repeat b.go:2\n')

    def test_ready_prints_a_held_entry_on_one_line(self):
        self.write_held([self.held('open', path='a\nready', line='7\r\x7f')])
        out = self.ready()
        self.assertEqual(out, 'hold: held repeat a?ready:7??\n')
        self.assertNotIn('ready', out.splitlines())

    def test_post_refuses_an_approve_with_an_open_held_entry(self):
        self.write_held([self.held('open')])
        self.payload(event='APPROVE', comments=(NIT,), severities=('nit',))
        before = self.state()
        self.assert_refused(self.post(code=7), before, 'approval held by held repeat a.go:7')
        # A COMMENT review is not refused for it.
        self.payload()
        self.routes(comments=self.posted_comments())
        self.assertEqual(self.post().stdout, f'posted {REVIEW_URL} 900 COMMENT 2\n')


def at(seconds):
    """The ISO time `seconds` after NOW."""
    base = datetime.datetime(2026, 12, 5, 10, 0, 0, tzinfo=datetime.timezone.utc)
    return (base + datetime.timedelta(seconds=seconds)).strftime('%Y-%m-%dT%H:%M:%SZ')


# The review threads of the PR: (isResolved, [(comment databaseId, author login), ...]). Threads 101 and
# 102 are in the state; thread 300 is another reviewer's.
MINE = [(False, [(101, 'reviewer')]), (False, [(102, 'reviewer')])]
FOREIGN = (False, [(300, 'other'), (301, 'builder')])


def gql_thread(resolved, comments, root=None):
    """One review thread: `comments` are the newest comments that GitHub returns, and `root` is the
    databaseId of its first comment (by default the first of `comments`)."""
    return {'isResolved': resolved,
            'root': {'nodes': [{'databaseId': comments[0][0] if root is None else root}]},
            'comments': {'nodes': [{'databaseId': cid, 'author': {'login': login}} for cid, login in comments]}}


def gql(state='OPEN', draft=False, head=HEAD, requested=(), reviews=(), threads=None, cursor=None):
    """One graphql answer for the PR. `cursor` set means another page of threads follows."""
    threads = MINE + [FOREIGN] if threads is None else threads
    return json.dumps({'data': {'repository': {'pullRequest': {
        'state': state, 'isDraft': draft, 'headRefOid': head,
        'reviewRequests': {'nodes': [{'requestedReviewer': {'login': login}} for login in requested]},
        'reviews': {'nodes': [{'databaseId': rid, 'state': s} for rid, s in reviews]},
        'reviewThreads': {
            'pageInfo': {'hasNextPage': cursor is not None, 'endCursor': cursor},
            'nodes': [gql_thread(*t) for t in threads]},
    }}}})


@unittest.skipUnless(NODE, 'node is not on PATH')
class WatchCommand(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.dir = self.tmp / 'state'
        self.dir.mkdir()
        self.state_file = self.dir / 'state.json'
        self.watch_file = self.dir / 'watch.json'
        self.log_file = self.dir / 'events.log'
        self.write_state(self.base_state())
        self.answer()

    def base_state(self):
        return {
            'version': 1,
            'pr': {'owner': 'o', 'repo': 'r', 'number': 12, 'url': URL, 'author': 'builder'},
            'me': 'reviewer',
            'mode': {'confirm': False, 'html': False},
            'config': {'domain': '', 'agents': 3, 'model': 'opus'},
            'skill_dir': '/skills/pr',
            'driver': {'session': 'sess-1', 'name': '', 'at': NOW},
            'origin_session': 'sess-1',
            'status': 'watching',
            'reason': '',
            'sampled': False,
            'reviewed_head': HEAD,
            'last_event_at': NOW,
            'rounds': [{'n': 1, 'head': HEAD, 'started_at': NOW, 'delta_blockers': 0, 'delta_sampled': False,
                        'review_id': 900, 'event': 'COMMENT', 'posted_at': NOW}],
            'threads': [thread(101, 'blocker', 'open'), thread(102, 'nit', 'open')],
            'replies': [], 'decisions': [],
        }

    def answer(self, *routes, **pr):
        """Install the fake gh. With no routes, every graphql call gets gql(**pr)."""
        self.gh_env = fakegh.install(self.tmp, list(routes) or [{'match': 'api graphql', 'stdout': gql(**pr)}])

    def env(self, poll=None):
        drop = ('CLAUDE_CODE_SESSION_ID', 'MONET_PR_NOW', 'MONET_PR_POLL_SECONDS')
        env = {k: v for k, v in os.environ.items() if k not in drop}
        env.update(self.gh_env)
        env.update({'CLAUDE_CODE_SESSION_ID': 'sess-1'})
        if poll is not None:
            env['MONET_PR_POLL_SECONDS'] = poll
        return env

    def watch(self, seconds=0, *extra, code=0, once=True, poll=None):
        env = self.env(poll)
        env['MONET_PR_NOW'] = at(seconds)
        args = [NODE, str(SCRIPT), 'watch', '--dir', str(self.dir), *(['--once'] if once else []), *extra]
        proc = subprocess.run(args, capture_output=True, text=True, env=env, timeout=30, check=False)
        self.assertEqual(proc.returncode, code, proc.stdout + proc.stderr)
        return proc.stdout

    def state(self):
        return json.loads(self.state_file.read_text(encoding='utf-8'))

    def write_state(self, state):
        self.state_file.write_text(json.dumps(state), encoding='utf-8')

    def edit_state(self, **fields):
        state = self.state()
        state.update(fields)
        self.write_state(state)

    def graphql_calls(self):
        return [c for c in fakegh.calls(self.tmp) if c[:2] == ['api', 'graphql']]

    def baseline(self):
        """The first poll, on the default PR."""
        self.assertEqual(self.watch(0), 'PENDING\n')

    def test_first_poll_sets_the_baseline_and_prints_pending(self):
        before = self.state()
        self.assertEqual(self.watch(0), 'PENDING\n')
        watch = json.loads(self.watch_file.read_text(encoding='utf-8'))
        self.assertEqual((watch['pending'], watch['last_change_at']), ([], None))
        self.assertIsInstance(watch['baseline'], dict)
        self.assertEqual(self.state(), before)
        self.assertFalse(self.log_file.exists())
        self.assertEqual(self.watch_file.stat().st_mode & 0o077, 0)
        (call,) = fakegh.calls(self.tmp)
        self.assertEqual(call[:2], ['api', 'graphql'])
        for pair in (['-f', 'owner=o'], ['-f', 'repo=r'], ['-F', 'number=12'], ['-f', 'me=reviewer']):
            self.assertIn(' '.join(pair), ' '.join(call))
        self.assertNotIn('after=', ' '.join(call))
        # A second quiet poll changes nothing.
        text = self.watch_file.read_bytes()
        self.assertEqual(self.watch(60), 'PENDING\n')
        self.assertEqual(self.watch_file.read_bytes(), text)

    def test_first_poll_catches_up_from_the_state(self):
        # The head moved and the author replied between the post and the first poll.
        self.edit_state(reviewed_head='old1')
        self.answer(threads=[(False, [(101, 'reviewer'), (110, 'builder')]), (False, [(102, 'reviewer')])])
        self.assertEqual(self.watch(0), 'PENDING\n')
        self.assertEqual(json.loads(self.watch_file.read_text(encoding='utf-8'))['pending'],
                         [f'HEAD old1 {HEAD}', 'REPLY 101 110 builder'])
        self.assertEqual(self.watch(600), f'HEAD old1 {HEAD}\nREPLY 101 110 builder\n')

    def test_head_change_settles_after_the_quiet_time(self):
        self.baseline()
        self.answer(head='beef99')
        self.assertEqual(self.watch(1000), 'PENDING\n')
        self.assertEqual(self.state()['last_event_at'], at(1000))
        self.assertEqual(self.watch(1599), 'PENDING\n')
        self.assertEqual(self.watch(1600), f'HEAD {HEAD} beef99\n')
        watch = json.loads(self.watch_file.read_text(encoding='utf-8'))
        self.assertEqual(watch['pending'], [])
        # The lines were printed once: the next poll is quiet again.
        self.assertEqual(self.watch(1700), 'PENDING\n')

    def test_quiet_flag_sets_the_wait(self):
        self.baseline()
        self.answer(head='beef99')
        self.assertEqual(self.watch(100, '--quiet', '30'), 'PENDING\n')
        self.assertEqual(self.watch(129, '--quiet', '30'), 'PENDING\n')
        self.assertEqual(self.watch(130, '--quiet', '30'), f'HEAD {HEAD} beef99\n')

    def test_a_burst_is_one_exit(self):
        self.baseline()
        self.answer(head='beef99')
        self.assertEqual(self.watch(1000), 'PENDING\n')
        self.answer(head='beef99', draft=True)
        self.assertEqual(self.watch(1300), 'PENDING\n')
        self.assertEqual(self.watch(1600), 'PENDING\n')
        self.assertEqual(self.watch(1899), 'PENDING\n')
        self.assertEqual(self.watch(1900), f'HEAD {HEAD} beef99\nDRAFT true\n')

    def test_review_request_skips_the_wait(self):
        self.baseline()
        self.answer(head='beef99')
        self.assertEqual(self.watch(1000), 'PENDING\n')
        self.answer(head='beef99', requested=('reviewer',))
        self.assertEqual(self.watch(1010), f'HEAD {HEAD} beef99\nREVIEW_REQUESTED\n')
        # A request for another user is no event, and the same request is not reported twice.
        self.answer(head='beef99', requested=('reviewer', 'someone'))
        self.assertEqual(self.watch(1020), 'PENDING\n')

    def test_merged_and_closed_exit_at_once(self):
        for pr_state in ('MERGED', 'CLOSED'):
            with self.subTest(state=pr_state):
                self.watch_file.unlink(missing_ok=True)
                self.answer()
                self.baseline()
                self.answer(state=pr_state)
                self.assertEqual(self.watch(5), f'{pr_state}\n')
        # A PR that was merged before the first poll is reported too.
        self.watch_file.unlink()
        self.answer(state='MERGED')
        self.assertEqual(self.watch(0), 'MERGED\n')

    def test_reply_by_the_author_is_an_event(self):
        self.baseline()
        self.answer(threads=[(False, [(101, 'reviewer'), (110, 'builder')]), (False, [(102, 'reviewer')])])
        self.assertEqual(self.watch(10), 'PENDING\n')
        self.assertEqual(self.watch(610), 'REPLY 101 110 builder\n')
        # A reply that the session already saw is no event.
        self.watch_file.unlink()
        state = self.state()
        state['threads'][0]['last_reply_seen'] = 110
        self.write_state(state)
        self.assertEqual(self.watch(700), 'PENDING\n')
        self.assertEqual(json.loads(self.watch_file.read_text(encoding='utf-8'))['pending'], [])

    def test_reply_by_me_is_not_an_event(self):
        # Review Focus 4: the owner answers on the thread by hand in the GitHub UI.
        self.baseline()
        before = self.state()
        self.answer(threads=[(False, [(101, 'reviewer'), (111, 'reviewer')]), (False, [(102, 'reviewer')])])
        self.assertEqual(self.watch(10), 'PENDING\n')
        self.assertEqual(self.watch(700), 'PENDING\n')
        self.assertEqual(json.loads(self.watch_file.read_text(encoding='utf-8'))['pending'], [])
        self.assertEqual(self.state(), before)

    def test_reply_on_a_foreign_thread_is_ignored(self):
        self.baseline()
        self.answer(threads=MINE + [(False, [(300, 'other'), (301, 'builder'), (302, 'builder')])])
        self.assertEqual(self.watch(10), 'PENDING\n')
        self.assertEqual(self.watch(700), 'PENDING\n')
        self.answer(threads=MINE + [(True, [(300, 'other'), (301, 'builder'), (302, 'builder')])])
        self.assertEqual(self.watch(710), 'PENDING\n')
        self.assertEqual(json.loads(self.watch_file.read_text(encoding='utf-8'))['pending'], [])

    def test_resolved_and_reopened(self):
        self.baseline()
        self.answer(threads=[(True, [(101, 'reviewer')]), (False, [(102, 'reviewer')])])
        self.assertEqual(self.watch(10), 'PENDING\n')
        self.assertEqual(self.watch(610), 'RESOLVED 101\n')
        self.answer(threads=[(False, [(101, 'reviewer')]), (False, [(102, 'reviewer')])])
        self.assertEqual(self.watch(620), 'PENDING\n')
        self.assertEqual(self.watch(1220), 'REOPENED 101\n')

    def test_dismissed_approval(self):
        self.edit_state(rounds=self.state()['rounds'] + [{
            'n': 2, 'head': HEAD, 'started_at': at(5), 'delta_blockers': 0, 'delta_sampled': False,
            'review_id': 901, 'event': 'APPROVE', 'posted_at': at(5)}])
        self.answer(reviews=[(900, 'COMMENTED'), (901, 'APPROVED')])
        self.baseline()
        self.answer(reviews=[(900, 'COMMENTED'), (901, 'DISMISSED')])
        self.assertEqual(self.watch(10), 'PENDING\n')
        self.assertEqual(self.watch(610), 'DISMISSED 901\n')
        self.assertEqual(self.watch(1300), 'PENDING\n')

    def test_dismissed_before_the_first_poll(self):
        # The approval of a round was dismissed before the watch saw it as approved.
        self.edit_state(rounds=self.state()['rounds'] + [{
            'n': 2, 'head': HEAD, 'started_at': at(5), 'delta_blockers': 0, 'delta_sampled': False,
            'review_id': 901, 'event': 'APPROVE', 'posted_at': at(5)}])
        self.answer(reviews=[(900, 'DISMISSED'), (901, 'DISMISSED')])
        self.assertEqual(self.watch(10), 'PENDING\n')
        self.assertEqual(json.loads(self.watch_file.read_text(encoding='utf-8'))['pending'], ['DISMISSED 901'])

    def test_draft_toggle(self):
        self.baseline()
        self.answer(draft=True)
        self.assertEqual(self.watch(10), 'PENDING\n')
        self.assertEqual(self.watch(610), 'DRAFT true\n')
        self.answer(draft=False)
        self.assertEqual(self.watch(620), 'PENDING\n')
        self.assertEqual(self.watch(1220), 'DRAFT false\n')

    def test_failed_fetch_changes_nothing(self):
        # Review Focus 5: gh fails in the middle of a watch.
        self.baseline()
        self.answer(head='beef99')
        self.assertEqual(self.watch(10), 'PENDING\n')
        failures = [
            # A body that parses as a good answer: only the exit code tells that the call failed.
            {'match': 'api graphql', 'stdout': gql(head='cafe77'), 'code': 1},
            {'match': 'api graphql', 'stdout': ''},
            {'match': 'api graphql', 'stdout': json.dumps({'errors': [{'message': 'API rate limit exceeded'}],
                                                           'data': json.loads(gql(head='cafe77'))['data']})},
            {'match': 'api graphql', 'stdout': json.dumps({'data': {'repository': {'pullRequest': None}}})},
            {'match': 'api graphql', 'stdout': gql(head='')},
            {'match': 'api graphql', 'stdout': '{not json'},
        ]
        for route in failures:
            with self.subTest(route=route):
                watch = self.watch_file.read_bytes()
                state = self.state_file.read_bytes()
                self.answer(route)
                # Past the quiet time, but a failed poll settles nothing.
                self.assertEqual(self.watch(700), 'PENDING\n')
                self.assertEqual(self.watch_file.read_bytes(), watch)
                self.assertEqual(self.state_file.read_bytes(), state)
                self.assertFalse(self.log_file.exists())
        self.answer(head='beef99')
        self.assertEqual(self.watch(700), f'HEAD {HEAD} beef99\n')

    def test_pages_past_one_hundred_threads(self):
        # Review Focus 1: 100 foreign threads on page one, and thread 101 of the state on page two.
        many = [(False, [(1000 + i, 'other')]) for i in range(100)]
        later = [(False, [(101, 'reviewer'), (120, 'builder')]), (False, [(102, 'reviewer')])]
        self.answer({'match': 'after=CUR1', 'stdout': gql(threads=MINE)},
                    {'match': 'api graphql', 'stdout': gql(threads=many, cursor='CUR1')})
        self.baseline()
        self.assertEqual(len(self.graphql_calls()), 2)
        self.answer({'match': 'after=CUR1', 'stdout': gql(threads=later)},
                    {'match': 'api graphql', 'stdout': gql(threads=many, cursor='CUR1')})
        self.assertEqual(self.watch(10), 'PENDING\n')
        calls = self.graphql_calls()
        self.assertEqual(len(calls), 2)
        self.assertNotIn('after=', ' '.join(calls[0]))
        self.assertIn('-f after=CUR1', ' '.join(calls[1]))
        self.assertEqual(json.loads(self.watch_file.read_text(encoding='utf-8'))['pending'],
                         ['REPLY 101 120 builder'])

    def test_failed_second_page_changes_nothing(self):
        many = [(False, [(1000 + i, 'other')]) for i in range(100)]
        self.answer({'match': 'after=CUR1', 'stdout': gql(threads=MINE)},
                    {'match': 'api graphql', 'stdout': gql(threads=many, cursor='CUR1')})
        self.baseline()
        watch = self.watch_file.read_bytes()
        self.answer({'match': 'after=CUR1', 'stdout': '', 'code': 1},
                    {'match': 'api graphql', 'stdout': gql(head='beef99', threads=many, cursor='CUR1')})
        self.assertEqual(self.watch(10), 'PENDING\n')
        self.assertEqual(self.watch_file.read_bytes(), watch)

    def test_reply_is_seen_on_a_long_thread(self):
        # Thread 101 has more than 100 comments: GitHub returns its newest 100, and the root apart.
        self.edit_state(threads=[dict(thread(101, 'blocker', 'open'), last_reply_seen=5098)])
        newest = [(5000 + i, 'builder' if i % 2 else 'reviewer') for i in range(99)] + [(9999, 'builder')]
        self.answer(threads=[(False, newest, 101)])
        self.assertEqual(self.watch(0), 'PENDING\n')
        self.assertEqual(json.loads(self.watch_file.read_text(encoding='utf-8'))['pending'],
                         ['REPLY 101 9999 builder'])
        (call,) = self.graphql_calls()
        query = ' '.join(call)
        self.assertIn('root: comments(first: 1)', query)
        self.assertIn('comments(last: 100)', query)
        self.assertNotIn('comments(first: 100)', query)

    def test_deadline_fires_when_gh_keeps_failing(self):
        week = 7 * 24 * 3600
        self.answer({'match': 'api graphql', 'stdout': '', 'code': 1})
        # No watch file yet: it stays absent.
        self.assertEqual(self.watch(week - 1), 'PENDING\n')
        self.assertEqual(self.watch(week), 'DEADLINE\n')
        self.assertFalse(self.watch_file.exists())
        # With a baseline, the file stays byte-equal, and the loop ends too.
        self.answer()
        self.baseline()
        before = (self.watch_file.read_bytes(), self.state_file.read_bytes())
        self.answer({'match': 'api graphql', 'stdout': '', 'code': 1})
        self.assertEqual(self.watch(week), 'DEADLINE\n')
        self.assertEqual(self.watch(week, once=False, poll='0.05'), 'DEADLINE\n')
        self.assertEqual((self.watch_file.read_bytes(), self.state_file.read_bytes()), before)

    def test_deadline_ends_a_watch_with_pending_lines_when_gh_fails(self):
        week = 7 * 24 * 3600
        self.baseline()
        self.answer(head='beef99')
        self.assertEqual(self.watch(10), 'PENDING\n')
        self.assertEqual(self.state()['last_event_at'], at(10))
        self.answer({'match': 'api graphql', 'stdout': '', 'code': 1})
        before = (self.watch_file.read_bytes(), self.state_file.read_bytes())
        self.assertEqual(self.watch(week + 9), 'PENDING\n')
        self.assertFalse(self.log_file.exists())
        # 7 days after the last event, the pending lines come out with DEADLINE, and the log gets them.
        self.assertEqual(self.watch(week + 10), f'HEAD {HEAD} beef99\nDEADLINE\n')
        self.assertEqual(self.log_file.read_text(encoding='utf-8'), f'{at(week + 10)} HEAD {HEAD} beef99\n')
        # A failed poll changes nothing in watch.json or state.json.
        self.assertEqual((self.watch_file.read_bytes(), self.state_file.read_bytes()), before)
        # Without --once the run ends the same way, so --max-seconds 0 does not run for ever.
        self.log_file.unlink()
        self.assertEqual(self.watch(week + 10, once=False, poll='0.05'), f'HEAD {HEAD} beef99\nDEADLINE\n')
        # With a working poll, the pending lines settle after the quiet time, as before.
        self.answer(head='beef99')
        self.assertEqual(self.watch(week + 10), f'HEAD {HEAD} beef99\n')

    def test_bad_last_event_at_exits_3(self):
        self.baseline()
        before = self.watch_file.read_bytes()
        for value in ('soon', '', None, 5, ['2026-12-05T10:00:00Z']):
            with self.subTest(value=value):
                self.edit_state(last_event_at=value)
                state = self.state_file.read_bytes()
                proc = subprocess.run([NODE, str(SCRIPT), 'watch', '--dir', str(self.dir), '--max-seconds', '0'],
                                      capture_output=True, text=True, env=dict(self.env(), MONET_PR_NOW=at(10)),
                                      timeout=30, check=False)
                self.assertEqual((proc.returncode, proc.stdout), (3, ''))
                self.assertIn('last_event_at', proc.stderr)
                self.assertEqual((self.watch_file.read_bytes(), self.state_file.read_bytes()), (before, state))
        state = self.state()
        del state['last_event_at']
        self.write_state(state)
        self.watch(10, code=3)
        self.assertEqual(len(self.graphql_calls()), 1)

    def test_deadline_after_seven_days(self):
        week = 7 * 24 * 3600
        self.baseline()
        self.assertEqual(self.watch(week - 1), 'PENDING\n')
        self.assertEqual(self.watch(week), 'DEADLINE\n')
        # An event resets the deadline, and pending lines hold it off.
        self.answer(head='beef99')
        self.assertEqual(self.watch(week + 10), 'PENDING\n')
        self.assertEqual(self.state()['last_event_at'], at(week + 10))
        self.assertEqual(self.watch(2 * week), f'HEAD {HEAD} beef99\n')
        self.assertEqual(self.watch(2 * week + 10), 'DEADLINE\n')

    def test_pending_survives_a_restart(self):
        self.baseline()
        self.answer(head='beef99')
        self.assertEqual(self.watch(10), 'PENDING\n')
        watch = json.loads(self.watch_file.read_text(encoding='utf-8'))
        self.assertEqual((watch['pending'], watch['last_change_at']), ([f'HEAD {HEAD} beef99'], at(10)))
        # A new process, with no change since, prints the line once the quiet time passed.
        self.assertEqual(self.watch(300), 'PENDING\n')
        self.assertEqual(self.watch(610), f'HEAD {HEAD} beef99\n')

    def test_broken_watch_file_is_no_file(self):
        for text in ('[]', '5', '"x"', 'null', '{not json', '{"baseline": 3, "pending": "x"}'):
            with self.subTest(text=text):
                self.watch_file.write_text(text, encoding='utf-8')
                self.assertEqual(self.watch(0), 'PENDING\n')
                watch = json.loads(self.watch_file.read_text(encoding='utf-8'))
                self.assertEqual((watch['pending'], watch['last_change_at']), ([], None))
                self.assertIsInstance(watch['baseline'], dict)

    def test_events_log_gets_each_line(self):
        self.baseline()
        self.answer(head='beef99', threads=[(True, [(101, 'reviewer'), (110, 'builder')]),
                                            (False, [(102, 'reviewer')])])
        self.assertEqual(self.watch(10), 'PENDING\n')
        self.assertFalse(self.log_file.exists())
        self.assertEqual(self.watch(610), f'HEAD {HEAD} beef99\nRESOLVED 101\nREPLY 101 110 builder\n')
        self.answer(head='beef99', state='MERGED',
                    threads=[(True, [(101, 'reviewer'), (110, 'builder')]), (False, [(102, 'reviewer')])])
        self.assertEqual(self.watch(620), 'MERGED\n')
        self.assertEqual(self.log_file.read_text(encoding='utf-8'), ''.join([
            f'{at(610)} HEAD {HEAD} beef99\n',
            f'{at(610)} RESOLVED 101\n',
            f'{at(610)} REPLY 101 110 builder\n',
            f'{at(620)} MERGED\n',
        ]))
        self.assertEqual(self.log_file.stat().st_mode & 0o077, 0)
        self.assertEqual([p.name for p in self.dir.iterdir() if p.name.endswith('.tmp')], [])

    def test_max_seconds_prints_expired(self):
        self.baseline()
        self.answer(head='beef99')
        # The next sleep of 30 s would pass --max-seconds 20, so the run ends after one poll, with no sleep.
        env = dict(self.env(poll='30'), MONET_PR_NOW=at(10), MONET_PR_TRACE_SLEEP='1')
        proc = subprocess.run([NODE, str(SCRIPT), 'watch', '--dir', str(self.dir), '--max-seconds', '20'],
                              capture_output=True, text=True, env=env, timeout=30, check=False)
        self.assertEqual((proc.returncode, proc.stdout, proc.stderr), (0, 'EXPIRED\n', ''))
        self.assertEqual(len(self.graphql_calls()), 1)
        # The pending line stays for the next run.
        self.assertEqual(json.loads(self.watch_file.read_text(encoding='utf-8'))['pending'],
                         [f'HEAD {HEAD} beef99'])
        # Without --once, a settled event is printed the same way.
        self.assertEqual(self.watch(700, '--max-seconds', '5', once=False, poll='0.05'), f'HEAD {HEAD} beef99\n')

    def test_poll_interval_follows_the_last_event(self):
        # With MONET_PR_TRACE_SLEEP set, the run writes the sleep it chose to stderr before it sleeps. A
        # run whose next sleep would pass --max-seconds ends with EXPIRED instead, and sleeps not at all.
        def chosen_sleep(seconds, max_seconds):
            env = dict(self.env(), MONET_PR_NOW=at(seconds), MONET_PR_TRACE_SLEEP='1')
            proc = subprocess.Popen([NODE, str(SCRIPT), 'watch', '--dir', str(self.dir), '--max-seconds',
                                     max_seconds], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                                    env=env)
            # A run that hangs is killed, so that a fault fails the test and never stalls it.
            guard = threading.Timer(25, proc.kill)
            guard.start()
            try:
                line = proc.stderr.readline()
                if line:
                    return line
                out, err = proc.communicate()
                self.assertEqual((proc.returncode, out, err), (0, 'EXPIRED\n', ''))
                return 'EXPIRED'
            finally:
                guard.cancel()
                proc.kill()
                proc.communicate()

        self.baseline()
        day = 24 * 3600
        # Under 24 hours after the last event, the sleep is 120 s.
        self.assertEqual(chosen_sleep(day - 1, '119'), 'EXPIRED')
        self.assertEqual(chosen_sleep(day - 1, '121'), 'sleep 120\n')
        # After that, it is 600 s.
        self.assertEqual(chosen_sleep(day, '599'), 'EXPIRED')
        self.assertEqual(chosen_sleep(day, '601'), 'sleep 600\n')
        # MONET_PR_POLL_SECONDS only replaces the sleep.
        self.gh_env['MONET_PR_POLL_SECONDS'] = '7'
        self.assertEqual(chosen_sleep(day, '601'), 'sleep 7\n')

    def test_watch_refuses_bad_input(self):
        self.baseline()
        before = self.watch_file.read_bytes()
        for args in (['--quiet', 'x'], ['--quiet', '-1'], ['--max-seconds', 'soon'], ['--bogus']):
            with self.subTest(args=args):
                self.watch(10, *args, code=2)
        self.watch(10, once=False, poll='fast', code=2)
        self.watch(10, once=False, poll='0', code=2)
        self.assertEqual(self.watch_file.read_bytes(), before)
        self.state_file.unlink()
        self.watch(10, code=2)
        for text in ('[]', '{not json', '{"version": 2}'):
            with self.subTest(text=text):
                self.state_file.write_text(text, encoding='utf-8')
                self.watch(10, code=3)
        self.assertEqual(self.watch_file.read_bytes(), before)


def base_state(**fields):
    """A state after round 1, with blocker thread 101 and nit thread 102 open."""
    state = {
        'version': 1,
        'pr': {'owner': 'o', 'repo': 'r', 'number': 12, 'url': URL, 'author': 'builder'},
        'me': 'reviewer',
        'mode': {'confirm': False, 'html': False},
        'config': {'domain': '', 'agents': 3, 'model': 'opus'},
        'skill_dir': '/skills/pr',
        'driver': {'session': 'sess-1', 'name': '', 'at': NOW},
        'origin_session': 'sess-1',
        'status': 'watching',
        'reason': '',
        'sampled': False,
        'reviewed_head': HEAD,
        'last_event_at': '2026-12-05T09:00:00Z',
        'rounds': [{'n': 1, 'head': HEAD, 'started_at': '2026-12-05T08:00:00Z', 'delta_blockers': 0,
                    'delta_sampled': False, 'review_id': 900, 'event': 'COMMENT',
                    'posted_at': '2026-12-05T08:01:00Z'}],
        'threads': [thread(101, 'blocker', 'open'), thread(102, 'nit', 'open')],
        'replies': [], 'decisions': [],
    }
    state.update(fields)
    return state


def sha256(text):
    return hashlib.sha256(text.encode('utf-8')).hexdigest()


REPLY_URL = URL + '#discussion_r7001'
# Built from code points, so that this file stays ASCII. The text holds what a shell or a gh -f field
# would change: a leading @, quotes, $( ), a backslash, and non-ASCII letters.
REPLY_TEXT = ('@builder the error is still dropped on the retry path.\n\n"$(rm -rf x)" `code` \\n '
              + chr(0xe9) + chr(0x4e2d) + chr(0x1f600) + '\n')
OTHER_TEXT = 'On second thought: the retry path also needs a test.\n'


@unittest.skipUnless(NODE, 'node is not on PATH')
class ReplyCommand(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.dir = self.tmp / 'state'
        self.dir.mkdir()
        self.state_file = self.dir / 'state.json'
        self.body_file = self.tmp / 'reply.txt'
        self.body_file.write_bytes(REPLY_TEXT.encode('utf-8'))
        self.write_state(base_state())
        self.routes()

    def routes(self, login='reviewer', comments='[]', first=()):
        """Install the fake gh. `first` routes come before the default ones."""
        answer = {'id': 7001, 'html_url': REPLY_URL, 'in_reply_to_id': 101, 'body': REPLY_TEXT}
        self.gh_env = fakegh.install(self.tmp, [
            *first,
            {'match': '--method POST', 'stdout': json.dumps(answer)},
            {'match': 'pulls/12/comments --paginate', 'stdout': comments},
            {'match': 'api user', 'stdout': login + '\n'},
        ])

    def run_pr(self, *args, code=0, now=NOW):
        env = {k: v for k, v in os.environ.items() if k not in ('CLAUDE_CODE_SESSION_ID', 'MONET_PR_NOW')}
        env.update(self.gh_env)
        env.update({'CLAUDE_CODE_SESSION_ID': 'sess-1', 'MONET_PR_NOW': now})
        proc = subprocess.run([NODE, str(SCRIPT), *args], capture_output=True, text=True, env=env,
                              timeout=30, check=False)
        self.assertEqual(proc.returncode, code, proc.stdout + proc.stderr)
        return proc

    def reply(self, *extra, thread_id='101', code=0, now=NOW):
        return self.run_pr('reply', '--dir', str(self.dir), '--thread', thread_id, '--body-file',
                           str(self.body_file), *extra, code=code, now=now)

    def state(self):
        return json.loads(self.state_file.read_text(encoding='utf-8'))

    def write_state(self, state):
        self.state_file.write_text(json.dumps(state), encoding='utf-8')

    def edit_state(self, **fields):
        state = self.state()
        state.update(fields)
        self.write_state(state)

    def posts(self):
        return [c for c in fakegh.calls(self.tmp) if '--method' in c]

    def pending(self, at='2026-12-05T09:30:00Z', text=REPLY_TEXT, tid=101):
        return {'thread': tid, 'sha256': sha256(text), 'pending_at': at, 'id': None}

    def comment(self, cid, body=REPLY_TEXT, login='reviewer', to=101, created='2026-12-05T09:31:00Z'):
        return {'id': cid, 'user': {'login': login}, 'in_reply_to_id': to, 'body': body, 'created_at': created,
                'html_url': f'{URL}#discussion_r{cid}'}

    def test_reply_posts_the_file_bytes(self):
        proc = self.reply()
        self.assertEqual(proc.stdout, f'replied {REPLY_URL} 7001\n')
        calls = fakegh.calls(self.tmp)
        self.assertEqual(calls[0], ['api', 'user', '--jq', '.login'])
        self.assertEqual(len(calls), 2)
        self.assertEqual(calls[1][:4], ['api', '--method', 'POST', 'repos/o/r/pulls/12/comments/101/replies'])
        self.assertEqual(calls[1][4], '--input')
        self.assertEqual(len(calls[1]), 6)
        # The JSON file that gh sends lives in the state dir, readable by its owner only.
        sent = Path(calls[1][5])
        self.assertEqual(sent.parent.resolve(), self.dir.resolve())
        self.assertEqual(sent.stat().st_mode & 0o077, 0)
        self.assertEqual(json.loads(sent.read_text(encoding='utf-8')), {'body': REPLY_TEXT})
        state = self.state()
        self.assertEqual(state['replies'], [{'thread': 101, 'sha256': sha256(REPLY_TEXT), 'pending_at': NOW,
                                             'id': 7001}])
        self.assertEqual(state['threads'], base_state()['threads'])
        del state['replies']
        expected = base_state()
        del expected['replies']
        self.assertEqual(state, expected)
        self.assertEqual([p for p in self.dir.iterdir() if p.name.endswith('.tmp')], [])

    def test_reply_checks_driver_confirm_and_identity(self):
        cases = {
            'another driver': ({'driver': {'session': 'sess-2', 'name': '', 'at': NOW}}, 'reviewer', 4, []),
            'no driver': ({'driver': None}, 'reviewer', 4, []),
            'no --confirmed under --confirm': ({'mode': {'confirm': True, 'html': False}}, 'reviewer', 7, []),
            'another account': ({}, 'someone', 5, [['api', 'user', '--jq', '.login']]),
        }
        for name, (fields, login, code, calls) in cases.items():
            with self.subTest(case=name):
                self.write_state(base_state(**fields))
                self.routes(login=login)
                before = self.state()
                proc = self.reply('--pushback', code=code)
                if code == 7:
                    self.assertEqual(proc.stdout, 'refused: --confirmed is missing under --confirm\n')
                self.assertEqual(fakegh.calls(self.tmp), calls)
                self.assertEqual(self.state(), before)
        # Under --confirm, --confirmed lets the reply through.
        self.write_state(base_state(mode={'confirm': True, 'html': False}))
        self.routes()
        self.reply('--confirmed')
        self.assertEqual(len(self.posts()), 1)

    def test_second_pushback_is_refused(self):
        threads = [dict(thread(101, 'blocker', 'pushed-back'), pushbacks=1), thread(102, 'nit', 'open')]
        self.edit_state(threads=threads)
        before = self.state()
        proc = self.reply('--pushback', code=7)
        self.assertEqual(proc.stdout, 'refused: pushback limit on thread 101\n')
        self.assertEqual(self.posts(), [])
        self.assertEqual(self.state(), before)
        # A reply that is no pushback, such as an answer to a direct question, still goes out.
        self.reply()
        self.assertEqual(len(self.posts()), 1)
        thread_101 = self.state()['threads'][0]
        self.assertEqual((thread_101['status'], thread_101['pushbacks']), ('pushed-back', 1))

    def test_pushback_sets_the_thread(self):
        proc = self.reply('--pushback')
        self.assertEqual(proc.stdout, f'replied {REPLY_URL} 7001\n')
        state = self.state()
        self.assertEqual(state['threads'], [dict(thread(101, 'blocker', 'pushed-back'), pushbacks=1),
                                            thread(102, 'nit', 'open')])
        self.assertEqual([r['id'] for r in state['replies']], [7001])

    def test_github_rejects_a_reply(self):
        rejected = '{"message":"Validation Failed","errors":["parent comment not found"]}'
        self.routes(first=[{'match': '--method POST', 'stdout': rejected, 'code': 1, 'once': True}])
        proc = self.reply('--pushback', code=8)
        self.assertIn('Validation Failed', proc.stdout)
        state = self.state()
        # The pending entry stays, and nothing is recorded as posted: no id, no pushback.
        self.assertEqual(state['replies'], [self.pending(at=NOW)])
        self.assertEqual(state['threads'], base_state()['threads'])
        # The retry finds no such reply on GitHub, so it posts again, once.
        proc = self.reply('--pushback', now='2026-12-05T10:05:00Z')
        self.assertEqual(proc.stdout, f'replied {REPLY_URL} 7001\n')
        self.assertEqual(len(self.posts()), 2)
        self.assertIn(['api', 'repos/o/r/pulls/12/comments', '--paginate'], fakegh.calls(self.tmp))
        state = self.state()
        self.assertEqual(state['replies'], [dict(self.pending(at=NOW), id=7001)])
        self.assertEqual(state['threads'][0]['pushbacks'], 1)

    def test_reply_needs_a_comment_id(self):
        for answer in ({'html_url': REPLY_URL}, {'id': 'x'}, {'id': 0}):
            with self.subTest(answer=answer):
                self.write_state(base_state())
                self.routes(first=[{'match': '--method POST', 'stdout': json.dumps(answer)}])
                self.reply('--pushback', code=3)
                state = self.state()
                self.assertEqual(state['replies'], [self.pending(at=NOW)])
                self.assertEqual(state['threads'], base_state()['threads'])
        # An id with no html_url prints the URL of the comment built from the PR URL.
        self.write_state(base_state())
        self.routes(first=[{'match': '--method POST', 'stdout': '{"id": 7001}'}])
        self.assertEqual(self.reply().stdout, f'replied {REPLY_URL} 7001\n')

    def test_crashed_reply_is_adopted(self):
        # The reply was sent at .700 of a second, and GitHub keeps whole seconds only. GitHub gives the
        # body back with CRLF line ends and without the last newline.
        self.edit_state(replies=[self.pending(at='2026-12-05T09:30:00.700Z')])
        returned = REPLY_TEXT.rstrip('\n').replace('\n', '\r\n')
        pages = [
            [self.comment(6990, login='builder')],
            [self.comment(6991, created='2026-12-05T09:30:00Z', body=returned)],
        ]
        self.routes(comments=''.join(json.dumps(page) for page in pages))
        proc = self.reply('--pushback')
        self.assertEqual(proc.stdout, f'replied {URL}#discussion_r6991 6991\n')
        self.assertEqual(self.posts(), [])
        self.assertEqual(fakegh.calls(self.tmp), [['api', 'user', '--jq', '.login'],
                                                  ['api', 'repos/o/r/pulls/12/comments', '--paginate']])
        state = self.state()
        self.assertEqual(state['replies'], [dict(self.pending(at='2026-12-05T09:30:00.700Z'), id=6991)])
        # The entry has no sidecar (it is from before the sidecar), so it reads as no pushback, whatever
        # the flag of this run.
        self.assertEqual(state['threads'], base_state()['threads'])

    def test_hand_written_reply_is_not_adopted(self):
        # Review Focus 4: the owner answers on the thread by hand in the GitHub UI, with other text.
        recorded = {'thread': 101, 'sha256': sha256(REPLY_TEXT), 'pending_at': '2026-12-05T09:00:00Z', 'id': 6000}
        self.edit_state(replies=[recorded, self.pending()])
        comments = [
            self.comment(6000),  # an earlier reply with the same text, which the state records
            self.comment(6001, body='Fine by me, ship it.'),  # the owner's own words
            self.comment(6002, to=102),  # the same text on another thread
            self.comment(6003, login='builder'),  # the same text by another user
            self.comment(6004, created='2026-12-05T09:20:00Z'),  # the same text, long before the send
            self.comment(6005, body=REPLY_TEXT + 'And one more thing.'),
        ]
        self.routes(comments=json.dumps(comments))
        proc = self.reply()
        self.assertEqual(proc.stdout, f'replied {REPLY_URL} 7001\n')
        self.assertEqual(len(self.posts()), 1)
        self.assertEqual(self.state()['replies'], [recorded, dict(self.pending(), id=7001)])

    def first_send_fails(self, *extra):
        """Send REPLY_TEXT on thread 101 at NOW, with a POST that fails, so that its entry stays pending.
        Then the body file holds OTHER_TEXT, the text of the retry."""
        self.routes(first=[{'match': '--method POST', 'stdout': '{"message":"Bad Gateway"}', 'code': 1}])
        self.reply(*extra, code=8)
        self.assertEqual(self.state()['replies'], [self.pending(at=NOW)])
        self.body_file.write_bytes(OTHER_TEXT.encode('utf-8'))

    def test_changed_retry_adopts_the_reply_that_arrived(self):
        self.first_send_fails()
        # The first send did reach GitHub, which gives the body back with CRLF and no last newline. It is
        # the newest comment of the thread.
        returned = REPLY_TEXT.rstrip('\n').replace('\n', '\r\n')
        self.routes(comments=json.dumps([self.comment(5900, login='builder', created='2026-12-05T09:50:00Z'),
                                         self.comment(6991, body=returned, created=NOW),
                                         self.comment(6999, to=102, login='builder', created=NOW)]))
        proc = self.reply('--pushback', now='2026-12-05T10:05:00Z')
        self.assertEqual(proc.stdout, f'replied {URL}#discussion_r6991 6991\n')
        self.assertEqual(self.posts(), [])
        state = self.state()
        self.assertEqual(state['replies'], [dict(self.pending(at=NOW), id=6991)])
        # The reply that was sent was no pushback, so the --pushback of this run counts nothing.
        self.assertEqual(state['threads'], base_state()['threads'])

    def test_changed_retry_posts_when_the_first_send_never_arrived(self):
        self.first_send_fails()
        self.routes(comments=json.dumps([self.comment(5900, login='builder', created='2026-12-05T09:50:00Z')]))
        proc = self.reply(now='2026-12-05T10:05:00Z')
        self.assertEqual(proc.stdout, f'replied {REPLY_URL} 7001\n')
        (post,) = self.posts()
        self.assertEqual(json.loads(Path(post[5]).read_text(encoding='utf-8')), {'body': OTHER_TEXT})
        self.assertEqual(self.state()['replies'], [
            {'thread': 101, 'sha256': sha256(OTHER_TEXT), 'pending_at': '2026-12-05T10:05:00Z', 'id': 7001}])

    def test_new_reply_after_a_newer_comment_is_posted(self):
        self.first_send_fails()
        # The author answered the first reply, so the new text answers a new state of the thread.
        self.routes(comments=json.dumps([self.comment(6991, created=NOW),
                                         self.comment(6995, login='builder', created='2026-12-05T10:02:00Z')]))
        proc = self.reply(now='2026-12-05T10:05:00Z')
        self.assertEqual(proc.stdout, f'replied {REPLY_URL} 7001\n')
        (post,) = self.posts()
        self.assertEqual(json.loads(Path(post[5]).read_text(encoding='utf-8')), {'body': OTHER_TEXT})
        self.assertEqual(self.state()['replies'], [
            dict(self.pending(at=NOW), id=6991),
            {'thread': 101, 'sha256': sha256(OTHER_TEXT), 'pending_at': '2026-12-05T10:05:00Z', 'id': 7001}])

    def test_same_text_retry_adopts_after_a_newer_comment(self):
        # A retry with the text that was sent keeps its behavior: it adopts, and never posts that text twice.
        self.first_send_fails()
        self.body_file.write_bytes(REPLY_TEXT.encode('utf-8'))
        self.routes(comments=json.dumps([self.comment(6991, created=NOW),
                                         self.comment(6995, login='builder', created='2026-12-05T10:02:00Z')]))
        proc = self.reply(now='2026-12-05T10:05:00Z')
        self.assertEqual(proc.stdout, f'replied {URL}#discussion_r6991 6991\n')
        self.assertEqual(self.posts(), [])
        self.assertEqual(self.state()['replies'], [dict(self.pending(at=NOW), id=6991)])

    def reply_files(self):
        return sorted(p.name for p in self.dir.iterdir() if p.name.startswith('reply-'))

    def test_adopted_pushback_counts_from_what_was_sent(self):
        self.first_send_fails('--pushback')
        self.routes(comments=json.dumps([self.comment(6991, created=NOW)]))
        # The retry has other text and no --pushback, but the reply that arrived was a pushback.
        proc = self.reply(now='2026-12-05T10:05:00Z')
        self.assertEqual(proc.stdout, f'replied {URL}#discussion_r6991 6991\n')
        self.assertEqual(self.posts(), [])
        thread_101 = self.state()['threads'][0]
        self.assertEqual((thread_101['status'], thread_101['pushbacks']), ('pushed-back', 1))
        # So a later pushback on the thread is refused.
        self.body_file.write_bytes(b'Third text.\n')
        self.assertEqual(self.reply('--pushback', code=7).stdout, 'refused: pushback limit on thread 101\n')

    def test_found_pushback_holds_a_new_pushback(self):
        # The first pushback arrived and the author answered it: a new pushback would be the second.
        self.first_send_fails('--pushback')
        self.routes(comments=json.dumps([self.comment(6991, created=NOW),
                                         self.comment(6995, login='builder', created='2026-12-05T10:02:00Z')]))
        proc = self.reply('--pushback', code=7, now='2026-12-05T10:05:00Z')
        self.assertEqual(proc.stdout, 'refused: pushback limit on thread 101\n')
        self.assertEqual(self.posts(), [])
        state = self.state()
        self.assertEqual(state['replies'], [dict(self.pending(at=NOW), id=6991)])
        self.assertEqual((state['threads'][0]['status'], state['threads'][0]['pushbacks']), ('pushed-back', 1))
        # A plain answer still goes out, and counts no pushback.
        self.routes(comments=json.dumps([self.comment(6991, created=NOW),
                                         self.comment(6995, login='builder', created='2026-12-05T10:02:00Z')]))
        self.reply(now='2026-12-05T10:06:00Z')
        self.assertEqual(len(self.posts()), 1)
        self.assertEqual(self.state()['threads'][0]['pushbacks'], 1)

    def test_stale_entry_files_are_removed(self):
        self.first_send_fails('--pushback')
        a = f'reply-101-{sha256(REPLY_TEXT)[:16]}'
        b = f'reply-101-{sha256(OTHER_TEXT)[:16]}'
        self.assertEqual(self.reply_files(), [f'{a}.json', f'{a}.meta.json'])
        self.assertEqual(json.loads((self.dir / f'{a}.meta.json').read_text(encoding='utf-8')), {'pushback': True})
        self.assertEqual((self.dir / f'{a}.meta.json').stat().st_mode & 0o077, 0)
        # The first send never arrived: its entry and its two files go, and the new reply keeps its own.
        self.routes(comments='[]')
        self.reply(now='2026-12-05T10:05:00Z')
        self.assertEqual(self.reply_files(), [f'{b}.json', f'{b}.meta.json'])
        self.assertEqual(json.loads((self.dir / f'{b}.meta.json').read_text(encoding='utf-8')), {'pushback': False})
        self.assertEqual(self.state()['threads'], base_state()['threads'])

    def test_reply_to_an_unknown_thread(self):
        before = self.state()
        self.reply(thread_id='999', code=2)
        self.reply(thread_id='x', code=2)
        self.run_pr('reply', '--dir', str(self.dir), '--thread', '101', '--body-file', str(self.tmp / 'no.txt'),
                    code=2)
        self.run_pr('reply', '--dir', str(self.dir), '--thread', '101', code=2)
        for content in (b'\xff\xfe', b''):
            with self.subTest(content=content):
                self.body_file.write_bytes(content)
                self.reply(code=2)
        self.assertEqual(fakegh.calls(self.tmp), [])
        self.assertEqual(self.state(), before)
        self.body_file.write_bytes(REPLY_TEXT.encode('utf-8'))
        self.state_file.unlink()
        self.reply(code=2)
        self.state_file.write_text('{"version": 2}', encoding='utf-8')
        self.reply(code=3)
        self.assertEqual(fakegh.calls(self.tmp), [])


def shell_quote(text):
    return "'" + text.replace("'", "'\\''") + "'"


def kickoff_text(handoff, name='pr o/r#12', sid='sess-1'):
    return (f'pr relay kickoff: {URL}, from session {name} ({sid}).\n\n'
            'The handoff relay started this session, and the session named above has stopped working. '
            f'Invoke the monet:pr skill with the arguments `{URL}`. It finds the saved state and resumes the '
            f'review. First read the handoff at {handoff}.')


# The env keys through which a run could read the job, the hook state, or the transcript of a real session.
SESSION_KEYS = ('CLAUDE_CODE_SESSION_ID', 'MONET_PR_NOW', 'CLAUDE_JOB_DIR', 'CLAUDE_CONFIG_DIR',
                'CLAUDE_RELAY_STATE_DIR', 'CLAUDE_EFFORT')


@unittest.skipUnless(NODE, 'node is not on PATH')
class DriverCommands(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.dir = self.tmp / 'state'
        self.dir.mkdir()
        self.state_file = self.dir / 'state.json'
        self.config_dir = self.tmp / 'config'
        self.relay_dir = self.tmp / 'relay'
        self.relay_dir.mkdir()
        self.payload_file = self.tmp / 'payload.json'
        self.write_state(base_state(driver={'session': 'sess-1', 'name': 'first', 'at': NOW}))
        view = {'state': 'OPEN', 'isDraft': False, 'headRefOid': HEAD, 'author': {'login': 'builder'}}
        self.gh_env = fakegh.install(self.tmp, [
            {'match': '--method POST', 'stdout': POSTED},
            {'match': 'api user', 'stdout': 'reviewer\n'},
            {'match': 'pr view 12', 'stdout': json.dumps(view)},
        ])

    def run_pr(self, *args, sid='sess-1', code=0, now=NOW):
        env = {k: v for k, v in os.environ.items() if k not in SESSION_KEYS}
        env.update(self.gh_env)
        env.update({'CLAUDE_CODE_SESSION_ID': sid, 'MONET_PR_NOW': now, 'CLAUDE_CONFIG_DIR': str(self.config_dir),
                    'CLAUDE_RELAY_STATE_DIR': str(self.relay_dir)})
        proc = subprocess.run([NODE, str(SCRIPT), *args], capture_output=True, text=True, env=env, cwd=self.tmp,
                              timeout=30, check=False)
        self.assertEqual(proc.returncode, code, proc.stdout + proc.stderr)
        return proc

    def driver(self, verb, *extra, sid='sess-1', code=0, now=NOW):
        return self.run_pr('driver', verb, '--dir', str(self.dir), *extra, sid=sid, code=code, now=now)

    def state(self):
        return json.loads(self.state_file.read_text(encoding='utf-8'))

    def write_state(self, state):
        self.state_file.write_text(json.dumps(state), encoding='utf-8')

    def edit_state(self, **fields):
        state = self.state()
        state.update(fields)
        self.write_state(state)

    def transcript(self, sid, name):
        path = self.config_dir / 'projects' / '-demo' / f'{sid}.jsonl'
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({'type': 'agent-name', 'agentName': name}) + '\n', encoding='utf-8')

    def assert_refused(self, proc, before, line):
        self.assertEqual((proc.stdout, proc.stderr), ('', line + '\n'))
        self.assertEqual(self.state(), before)

    def init(self, code=0):
        return self.run_pr('init', '--dir', str(self.dir), '--url', URL, '--skill-dir', '/skills/pr', code=code,
                           now='2026-12-05T11:00:00Z')

    def test_show_prints_the_driver(self):
        self.assertEqual(self.driver('show', sid='sess-9').stdout, 'driver sess-1 first\n')
        self.edit_state(driver={'session': 'sess-1', 'name': '', 'at': NOW})
        self.assertEqual(self.driver('show').stdout, 'driver sess-1\n')
        self.edit_state(driver=None)
        self.assertEqual(self.driver('show').stdout, 'driver none\n')

    def test_take_when_free(self):
        self.edit_state(driver=None)
        self.transcript('sess-2', 'pr helper')
        self.assertEqual(self.driver('take', sid='sess-2', now='2026-12-05T11:00:00Z').stdout, '')
        self.assertEqual(self.state()['driver'], {'session': 'sess-2', 'name': 'pr helper', 'at': '2026-12-05T11:00:00Z'})
        self.assertEqual(self.driver('show').stdout, 'driver sess-2 pr helper\n')
        # The driver takes again: it stays the driver, with a new time.
        self.driver('take', sid='sess-2', now='2026-12-05T12:00:00Z')
        self.assertEqual(self.state()['driver'], {'session': 'sess-2', 'name': 'pr helper', 'at': '2026-12-05T12:00:00Z'})
        # With no session id, nobody can take.
        before = self.state()
        self.driver('take', sid='', code=2)
        self.assertEqual(self.state(), before)

    def test_take_refuses_a_live_driver(self):
        before = self.state()
        self.assert_refused(self.driver('take', sid='sess-2', code=4), before, 'driver sess-1 first')
        self.edit_state(driver={'session': 'sess-1', 'name': '', 'at': NOW})
        before = self.state()
        self.assert_refused(self.driver('take', sid='sess-2', code=4), before, 'driver sess-1')

    def test_take_steals_the_named_driver(self):
        self.driver('take', '--steal', 'sess-1', sid='sess-2', now='2026-12-05T11:00:00Z')
        self.assertEqual(self.state()['driver'], {'session': 'sess-2', 'name': '', 'at': '2026-12-05T11:00:00Z'})
        # A steal when the driver is free is a take.
        self.edit_state(driver=None)
        self.driver('take', '--steal', 'sess-1', sid='sess-3')
        self.assertEqual(self.state()['driver']['session'], 'sess-3')

    def test_steal_of_a_stale_name_is_refused(self):
        # Two sessions steal from the same old driver, one after the other: the first wins.
        self.transcript('sess-2', 'second')
        self.driver('take', '--steal', 'sess-1', sid='sess-2')
        before = self.state()
        self.assert_refused(self.driver('take', '--steal', 'sess-1', sid='sess-3', code=4), before,
                            'driver sess-2 second')
        self.driver('take', '--steal', sid='sess-3', code=2)
        self.assertEqual(self.state(), before)

    def test_release_then_post_is_refused(self):
        before = self.state()
        self.assert_refused(self.driver('release', sid='sess-2', code=4), before, 'driver sess-1 first')
        self.assertEqual(self.driver('release').stdout, '')
        self.assertIsNone(self.state()['driver'])
        # A release of a free driver changes nothing.
        self.driver('release', sid='sess-2')
        self.assertIsNone(self.state()['driver'])
        self.payload_file.write_text(json.dumps({
            'review': {'commit_id': HEAD, 'event': 'COMMENT', 'body': 'b', 'comments': [BLOCKER]},
            'meta': [{'severity': 'blocker'}]}), encoding='utf-8')
        before = self.state()
        self.run_pr('post', '--dir', str(self.dir), '--payload', str(self.payload_file), code=4)
        self.assertEqual(fakegh.calls(self.tmp), [])
        self.assertEqual(self.state(), before)

    def test_kickoff_prints_the_command_and_the_text(self):
        (self.tmp / 'handoff').mkdir()
        (self.tmp / 'handoff' / 'h1.md').write_text('Done: round 1.\n', encoding='utf-8')
        absolute = str((self.tmp / 'handoff' / 'h1.md').resolve())
        before = self.state()
        # The handoff is given relative to the cwd, and the text names it absolute.
        proc = self.run_pr('kickoff', '--dir', str(self.dir), '--handoff', 'handoff/h1.md', '--mode', 'plan')
        text = kickoff_text(absolute)
        self.assertEqual(proc.stdout, f"claude --bg --name 'pr o/r#12 2' --permission-mode plan {shell_quote(text)}\n")
        # With no --mode, the mode of the hook state, and the name of the transcript.
        (self.relay_dir / 'monet-relay-sess-1.json').write_text(json.dumps({'permissionMode': 'auto'}),
                                                                 encoding='utf-8')
        self.transcript('sess-1', 'first')
        proc = self.run_pr('kickoff', '--dir', str(self.dir), '--handoff', absolute)
        text = kickoff_text(absolute, name='first')
        self.assertEqual(proc.stdout, f"claude --bg --name 'first 2' --permission-mode auto {shell_quote(text)}\n")
        # A released driver may start the next session too, as the relay releases first.
        self.edit_state(driver=None)
        self.run_pr('kickoff', '--dir', str(self.dir), '--handoff', absolute)
        # While another session drives, there is no next session to start.
        self.edit_state(driver={'session': 'sess-2', 'name': 'other', 'at': NOW})
        proc = self.run_pr('kickoff', '--dir', str(self.dir), '--handoff', absolute, code=4)
        self.assertEqual((proc.stdout, proc.stderr), ('', 'driver sess-2 other\n'))
        before['driver'] = {'session': 'sess-2', 'name': 'other', 'at': NOW}
        self.assertEqual(self.state(), before)
        self.assertEqual(fakegh.calls(self.tmp), [])

    def test_kickoff_needs_the_handoff(self):
        proc = self.run_pr('kickoff', '--dir', str(self.dir), '--handoff', 'none.md', '--mode', 'plan', code=2)
        self.assertEqual(proc.stdout, '')
        self.assertIn('none.md', proc.stderr)
        self.run_pr('kickoff', '--dir', str(self.dir), '--mode', 'plan', code=2)
        # No permission mode from any source, and no --mode.
        handoff = self.tmp / 'h1.md'
        handoff.write_text('Done.\n', encoding='utf-8')
        proc = self.run_pr('kickoff', '--dir', str(self.dir), '--handoff', str(handoff), code=2)
        self.assertEqual((proc.stdout, proc.stderr),
                         ('', 'relay: no permission mode found for this session, so pass --mode <mode>\n'))

    def test_kickoff_needs_a_session(self):
        handoff = self.tmp / 'h1.md'
        handoff.write_text('Done.\n', encoding='utf-8')
        take = self.driver('take', sid='', code=2)
        self.assertEqual(take.stdout, '')
        # With a free driver and with a driver, as driver take gives with no session id.
        for driver in (None, {'session': 'sess-1', 'name': 'first', 'at': NOW}):
            with self.subTest(driver=driver):
                self.edit_state(driver=driver)
                before = self.state()
                proc = self.run_pr('kickoff', '--dir', str(self.dir), '--handoff', str(handoff), '--mode', 'plan',
                                   sid='', code=2)
                self.assertEqual((proc.stdout, proc.stderr), ('', take.stderr))
                self.assertEqual(self.state(), before)

    def test_init_refuses_a_live_state(self):
        for status in ('reviewing', 'watching', 'waiting-owner', 'approved'):
            with self.subTest(status=status):
                self.edit_state(status=status)
                before = self.state()
                proc = self.init(code=4)
                self.assertEqual((proc.stdout, proc.stderr), ('', f'state exists: {status}\n'))
                self.assertEqual(self.state(), before)
                self.assertEqual(sorted(p.name for p in self.tmp.glob('state*')), ['state'])
        self.assertEqual(fakegh.calls(self.tmp), [])

    def test_init_refuses_an_unreadable_state(self):
        for text in ('{not json', '[]', '{"version": 2}', json.dumps(base_state(status='bogus'))):
            with self.subTest(text=text):
                self.state_file.write_text(text, encoding='utf-8')
                proc = self.init(code=4)
                self.assertEqual((proc.stdout, proc.stderr), ('', 'state exists: unreadable\n'))
                self.assertEqual(self.state_file.read_text(encoding='utf-8'), text)
                self.assertEqual(sorted(p.name for p in self.tmp.glob('state*')), ['state'])

    def test_init_replaces_a_done_state(self):
        self.edit_state(status='done')
        old = self.state()
        self.init()
        self.assertEqual(json.loads((self.tmp / 'state.20261205T110000Z' / 'state.json').read_text(encoding='utf-8')),
                         old)
        state = self.state()
        self.assertEqual((state['status'], state['driver']['at'], state['rounds']),
                         ('reviewing', '2026-12-05T11:00:00Z', []))

    def test_init_writes_into_a_dir_with_no_state(self):
        (self.dir / 'relay.md').write_text('procedure\n', encoding='utf-8')
        self.state_file.unlink()
        self.init()
        self.assertEqual(sorted(p.name for p in self.dir.iterdir()), ['relay.md', 'state.json'])
        self.assertEqual(sorted(p.name for p in self.tmp.glob('state*')), ['state'])
        self.assertEqual(self.state()['status'], 'reviewing')
        # No dir at all: init makes it.
        shutil.rmtree(self.dir)
        self.init()
        self.assertEqual(self.state()['status'], 'reviewing')

    def test_state_without_a_pr_is_refused(self):
        files = {'text': self.tmp / 'text.txt', 'handoff': self.tmp / 'h1.md'}
        for f in files.values():
            f.write_text('ok\n', encoding='utf-8')
        self.payload_file.write_text(json.dumps({
            'review': {'commit_id': HEAD, 'event': 'COMMENT', 'body': 'b', 'comments': [BLOCKER]},
            'meta': [{'severity': 'blocker'}]}), encoding='utf-8')
        d = str(self.dir)
        commands = [
            ['status', '--dir', d],
            ['set', '--dir', d, '--status', 'watching'],
            ['thread', 'set', '--dir', d, '--thread', '101', '--status', 'fixed'],
            ['decide', '--dir', d, '--text-file', str(files['text'])],
            ['ready', '--dir', d],
            ['post', '--dir', d, '--payload', str(self.payload_file)],
            ['reply', '--dir', d, '--thread', '101', '--body-file', str(files['text'])],
            ['delta-base', '--dir', d, '--clone', str(self.tmp)],
            ['watch', '--dir', d, '--once'],
            ['driver', 'show', '--dir', d],
            ['driver', 'take', '--dir', d],
            ['driver', 'release', '--dir', d],
            ['kickoff', '--dir', d, '--handoff', str(files['handoff']), '--mode', 'plan'],
        ]
        bad = [None, {}, 'o/r#12', {'owner': 'o', 'repo': 'r'}, {'owner': 'o', 'repo': 'r', 'number': '12'},
               {'owner': 'o', 'repo': 'r', 'number': 1.5}, {'owner': 5, 'repo': 'r', 'number': 12},
               {'owner': 'o', 'repo': None, 'number': 12}, {'owner': 'o', 'repo': 'r', 'number': 0},
               {'owner': 'o', 'repo': 'r', 'number': -12}]
        for pr in [*bad, 'missing']:
            state = base_state()
            if pr == 'missing':
                del state['pr']
            else:
                state['pr'] = pr
            self.write_state(state)
            for args in commands:
                with self.subTest(pr=pr, args=args[:2]):
                    proc = self.run_pr(*args, code=3)
                    self.assertEqual((proc.stdout, proc.stderr), ('', f'pr: {self.state_file} has no valid pr\n'))
                    self.assertEqual(self.state(), state)
        self.assertEqual(fakegh.calls(self.tmp), [])


def git_env():
    """An env for git that reads no config of this machine and needs no identity from it."""
    env = {k: v for k, v in os.environ.items() if not k.startswith('GIT_')}
    env.update({'GIT_CONFIG_GLOBAL': os.devnull, 'GIT_CONFIG_NOSYSTEM': '1', 'GIT_TERMINAL_PROMPT': '0',
                'GIT_AUTHOR_NAME': 'tester', 'GIT_AUTHOR_EMAIL': 'tester',
                'GIT_COMMITTER_NAME': 'tester', 'GIT_COMMITTER_EMAIL': 'tester'})
    return env


@unittest.skipUnless(NODE, 'node is not on PATH')
@unittest.skipUnless(shutil.which('git'), 'git is not on PATH')
class DeltaBase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.dir = self.tmp / 'state'
        self.dir.mkdir()
        self.state_file = self.dir / 'state.json'
        self.remote = self.tmp / 'remote.git'
        self.work = self.tmp / 'work'
        self.clone = self.tmp / 'clone'
        self.env = git_env()
        self.git('-c', 'init.defaultBranch=main', 'init', '-q', '--bare', str(self.remote))
        self.git('-c', 'init.defaultBranch=main', 'init', '-q', str(self.work))
        self.git('-C', str(self.work), 'remote', 'add', 'origin', self.remote.as_uri())
        self.base = self.commit('base')
        self.push('main', 'refs/pull/12/head')

    def git(self, *args, code=0):
        proc = subprocess.run(['git', *args], capture_output=True, text=True, env=self.env, timeout=30,
                              check=False)
        self.assertEqual(proc.returncode, code, proc.stdout + proc.stderr)
        return proc.stdout.strip()

    def commit(self, message):
        self.git('-C', str(self.work), 'commit', '-q', '--allow-empty', '-m', message)
        return self.git('-C', str(self.work), 'rev-parse', 'HEAD')

    def push(self, *refs):
        """Force-push the HEAD of the work repo to each ref of the remote (a branch name or a full ref)."""
        self.git('-C', str(self.work), 'push', '-q', '--force', 'origin',
                 *[f'HEAD:{r if r.startswith("refs/") else "refs/heads/" + r}' for r in refs])

    def rewrite(self):
        """Make a commit on the base that does not descend from the work HEAD of now."""
        self.git('-C', str(self.work), 'reset', '-q', '--hard', self.base)
        return self.commit('rewritten')

    def do_clone(self):
        # A file:// URL makes git use its transport, so the clone gets only the objects that a ref reaches.
        self.git('clone', '-q', self.remote.as_uri(), str(self.clone))

    def delta_base(self, reviewed_head, code=0, env=None):
        self.state_file.write_text(json.dumps(base_state(reviewed_head=reviewed_head)), encoding='utf-8')
        env = dict(env or self.env)
        env.update({'CLAUDE_CODE_SESSION_ID': 'sess-1', 'MONET_PR_NOW': NOW})
        proc = subprocess.run([NODE, str(SCRIPT), 'delta-base', '--dir', str(self.dir), '--clone', str(self.clone)],
                              capture_output=True, text=True, env=env, timeout=30, check=False)
        self.assertEqual(proc.returncode, code, proc.stdout + proc.stderr)
        return proc.stdout

    def has(self, sha):
        return subprocess.run(['git', '-C', str(self.clone), 'cat-file', '-e', f'{sha}^{{commit}}'],
                              capture_output=True, env=self.env, check=False).returncode == 0

    def test_prints_the_reviewed_head(self):
        self.do_clone()
        reviewed = self.commit('reviewed')
        self.commit('more work')
        # The PR ref moved forward past the reviewed head, and the clone has fetched neither.
        self.push('refs/pull/12/head')
        self.assertFalse(self.has(reviewed))
        self.assertEqual(self.delta_base(reviewed), reviewed + '\n')
        self.assertTrue(self.has(reviewed))

    def test_force_push_gives_whole(self):
        # Review Focus 2: the reviewed commit exists in no ref and was never fetched.
        reviewed = self.commit('reviewed')
        self.push('main', 'refs/pull/12/head')
        self.rewrite()
        self.push('main', 'refs/pull/12/head')
        self.do_clone()
        self.assertFalse(self.has(reviewed))
        self.assertEqual(self.delta_base(reviewed), 'WHOLE\n')
        self.assertFalse(self.has(reviewed))

    def test_force_push_gives_whole_when_the_clone_holds_the_old_head(self):
        # Review Focus 2 in the real flow: the review clone fetched and checked out the reviewed head.
        self.do_clone()
        reviewed = self.commit('reviewed')
        self.push('refs/pull/12/head')
        self.git('-C', str(self.clone), 'fetch', '-q', 'origin', 'refs/pull/12/head')
        self.git('-C', str(self.clone), 'checkout', '-q', '--detach', reviewed)
        self.rewrite()
        self.push('refs/pull/12/head')
        self.assertEqual(self.delta_base(reviewed), 'WHOLE\n')
        self.assertTrue(self.has(reviewed))

    def test_reviewed_head_on_another_branch_gives_whole(self):
        reviewed = self.commit('reviewed')
        self.push('keep', 'refs/pull/12/head')
        self.rewrite()
        self.push('refs/pull/12/head')
        self.do_clone()
        # The clone holds the commit through origin/keep, but the PR no longer does.
        self.assertTrue(self.has(reviewed))
        self.assertEqual(self.delta_base(reviewed), 'WHOLE\n')

    def test_stale_fetch_head_does_not_change_the_result(self):
        # A git on PATH that, after each fetch, writes FETCH_HEAD as a second fetch in the clone would:
        # it names the base, of which the reviewed head is no ancestor.
        self.do_clone()
        reviewed = self.commit('reviewed')
        self.commit('more work')
        self.push('refs/pull/12/head')
        bin_dir = self.tmp / 'gitbin'
        bin_dir.mkdir()
        wrapper = bin_dir / 'git'
        wrapper.write_text('#!/bin/sh\n'
                           f'{shell_quote(shutil.which("git"))} "$@"\n'
                           'rc=$?\n'
                           'case " $* " in\n'
                           f'  *" fetch "*) printf \'%s\\t\\tstale\\n\' {self.base} '
                           f'> {shell_quote(str(self.clone / ".git" / "FETCH_HEAD"))} ;;\n'
                           'esac\n'
                           'exit $rc\n', encoding='utf-8')
        wrapper.chmod(0o755)
        env = dict(self.env)
        env['PATH'] = str(bin_dir) + os.pathsep + env.get('PATH', '')
        self.assertEqual(self.delta_base(reviewed, env=env), reviewed + '\n')
        self.assertEqual(self.git('-C', str(self.clone), 'rev-parse', 'refs/monet/pr-12'),
                         self.git('-C', str(self.work), 'rev-parse', 'HEAD'))
        # A second run moves the private ref to the new head, also after a force-push.
        self.rewrite()
        self.push('refs/pull/12/head')
        self.assertEqual(self.delta_base(reviewed, env=env), 'WHOLE\n')
        self.assertEqual(self.git('-C', str(self.clone), 'rev-parse', 'refs/monet/pr-12'),
                         self.git('-C', str(self.work), 'rev-parse', 'HEAD'))

    def test_delta_base_prints_the_recorded_head(self):
        # A round that posted nothing records its head with set, and the next delta starts there.
        self.do_clone()
        quiet = self.commit('quiet round')
        self.commit('more work')
        self.push('refs/pull/12/head')
        self.state_file.write_text(json.dumps(base_state(reviewed_head=self.base)), encoding='utf-8')
        env = dict(self.env)
        env.update({'CLAUDE_CODE_SESSION_ID': 'sess-1', 'MONET_PR_NOW': NOW})
        run = [NODE, str(SCRIPT)]
        proc = subprocess.run([*run, 'set', '--dir', str(self.dir), '--reviewed-head', quiet],
                              capture_output=True, text=True, env=env, timeout=30, check=False)
        self.assertEqual((proc.returncode, proc.stdout), (0, ''), proc.stderr)
        proc = subprocess.run([*run, 'delta-base', '--dir', str(self.dir), '--clone', str(self.clone)],
                              capture_output=True, text=True, env=env, timeout=30, check=False)
        self.assertEqual((proc.returncode, proc.stdout), (0, quiet + '\n'), proc.stderr)

    def test_no_reviewed_head_gives_whole(self):
        self.do_clone()
        self.assertEqual(self.delta_base(''), 'WHOLE\n')

    def test_bad_input_and_failed_fetch(self):
        self.do_clone()
        # A reviewed head that is not a commit id is a broken state: git never sees it as an option.
        self.assertEqual(self.delta_base('--upload-pack=touch x', code=3), '')
        # A PR ref that the remote does not hold is a failed fetch, not WHOLE.
        self.git('-C', str(self.work), 'push', '-q', 'origin', ':refs/pull/12/head')
        self.assertEqual(self.delta_base(self.base, code=3), '')
        shutil.rmtree(self.remote)
        self.assertEqual(self.delta_base(self.base, code=3), '')
        self.state_file.unlink()
        proc = subprocess.run([NODE, str(SCRIPT), 'delta-base', '--dir', str(self.dir), '--clone', str(self.clone)],
                              capture_output=True, text=True, env=self.env, timeout=30, check=False)
        self.assertEqual(proc.returncode, 2)
        proc = subprocess.run([NODE, str(SCRIPT), 'delta-base', '--dir', str(self.dir)],
                              capture_output=True, text=True, env=self.env, timeout=30, check=False)
        self.assertEqual(proc.returncode, 2)


if __name__ == '__main__':
    unittest.main()

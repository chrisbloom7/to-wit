# tests/helpers/towit_show_test.py
# Tests for libexec/towit/towit_show.py and Database.get_messages
#
# Run with: python3 tests/helpers/towit_show_test.py

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

HELPERS_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..', 'libexec', 'towit'))
SHOW_SCRIPT = os.path.join(HELPERS_DIR, 'towit_show.py')

sys.path.insert(0, HELPERS_DIR)
from towit_db import Database

CONV = {
    'id': 'conv-show', 'folder': '/f', 'cwd': '/work/proj',
    'started_at': '2026-01-15T10:00:00Z', 'last_active': '2026-01-15T11:00:00Z',
    'repo_key': 'proj', 'source_path': '/f/conv-show.jsonl',
}


def make_messages(n):
    return [{'role': 'user' if i % 2 == 0 else 'assistant',
             'ts': f'2026-01-15T10:{i:02d}:00Z', 'text': f'message number {i}'}
            for i in range(n)]


class ShowTestBase(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.mkdtemp()
        self.db_path = os.path.join(self.tmpdir, 'test.db')
        self.config_path = os.path.join(self.tmpdir, 'config.toml')
        with open(self.config_path, 'w') as f:
            f.write(f'[database]\npath = "{self.db_path}"\n')
        self.db = Database(self.db_path)
        self.db.create_schema()

    def tearDown(self):
        shutil.rmtree(self.tmpdir, ignore_errors=True)

    def archive(self, messages, conv_id='conv-show', **overrides):
        self.db.archive_session({**CONV, 'id': conv_id, **overrides}, messages)

    def run_show(self, args):
        return subprocess.run(
            ['python3', SHOW_SCRIPT] + args,
            env={**os.environ, 'TOWIT_CONFIG_PATH': self.config_path},
            capture_output=True, text=True,
        )


class TestGetMessages(ShowTestBase):
    def setUp(self):
        super().setUp()
        self.archive(make_messages(20))

    def seqs(self, **kw):
        return [m['seq'] for m in self.db.get_messages('conv-show', **kw)]

    def test_all_messages_in_seq_order(self):
        msgs = self.db.get_messages('conv-show')
        self.assertEqual([m['seq'] for m in msgs], list(range(20)))
        self.assertEqual(set(msgs[0]), {'seq', 'role', 'ts', 'text'})
        self.assertEqual(msgs[3]['text'], 'message number 3')

    def test_around_with_context(self):
        self.assertEqual(self.seqs(around=10, context=2), [8, 9, 10, 11, 12])

    def test_default_context_is_five(self):
        self.assertEqual(self.seqs(around=10), list(range(5, 16)))

    def test_clamps_at_start(self):
        self.assertEqual(self.seqs(around=1, context=3), [0, 1, 2, 3, 4])

    def test_clamps_at_end(self):
        self.assertEqual(self.seqs(around=18, context=3), [15, 16, 17, 18, 19])

    def test_around_beyond_end_partial_window(self):
        self.assertEqual(self.seqs(around=22, context=3), [19])

    def test_window_entirely_out_of_range_is_empty(self):
        self.assertEqual(self.seqs(around=40, context=2), [])

    def test_context_zero_returns_only_target(self):
        self.assertEqual(self.seqs(around=7, context=0), [7])

    def test_unknown_conversation_is_empty(self):
        self.assertEqual(self.db.get_messages('nope'), [])

    def test_other_conversations_not_mixed_in(self):
        self.archive(make_messages(3), conv_id='other')
        self.assertEqual(len(self.db.get_messages('conv-show')), 20)

    def test_show_header_unknown_is_none(self):
        self.assertIsNone(self.db.get_show_header('nope'))

    def test_show_header_title_falls_back_to_first_user_message(self):
        header = self.db.get_show_header('conv-show')
        self.assertEqual(header['title'], 'message number 0')
        self.assertTrue(header['archived'])
        self.assertEqual(header['repo_key'], 'proj')


class TestShowCli(ShowTestBase):
    def test_full_conversation_human_output(self):
        self.archive(make_messages(4))
        r = self.run_show(['conv-show'])
        self.assertEqual(r.returncode, 0, r.stderr)
        lines = r.stdout.splitlines()
        self.assertIn('conv-show', lines[0])
        self.assertIn('message number 0', lines[0])  # title fallback
        self.assertIn('proj', lines[0])
        self.assertIn('2026-01-15', lines[0])
        self.assertIn('[0] user (2026-01-15T10:00:00Z)', r.stdout)
        self.assertIn('[3] assistant (2026-01-15T10:03:00Z)', r.stdout)
        self.assertLess(r.stdout.index('[0]'), r.stdout.index('[3]'))
        self.assertNotIn('>>', r.stdout)

    def test_around_marks_target(self):
        self.archive(make_messages(20))
        r = self.run_show(['conv-show', '--around', '10', '--context', '1'])
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn('>> [10]', r.stdout)
        self.assertIn('[9] ', r.stdout)
        self.assertIn('[11] ', r.stdout)
        self.assertNotIn('[8] ', r.stdout)
        self.assertNotIn('[12] ', r.stdout)
        self.assertEqual(r.stdout.count('>>'), 1)

    def test_json_is_valid_array(self):
        self.archive(make_messages(4))
        r = self.run_show(['conv-show', '--format', 'json'])
        self.assertEqual(r.returncode, 0, r.stderr)
        data = json.loads(r.stdout)
        self.assertEqual([m['seq'] for m in data], [0, 1, 2, 3])
        self.assertEqual(set(data[0]), {'seq', 'role', 'ts', 'text'})

    def test_json_around(self):
        self.archive(make_messages(20))
        r = self.run_show(['conv-show', '--around', '10', '--context', '2', '--format', 'json'])
        self.assertEqual([m['seq'] for m in json.loads(r.stdout)], [8, 9, 10, 11, 12])

    def test_unknown_id_not_found(self):
        r = self.run_show(['nope'])
        self.assertEqual(r.returncode, 1)
        self.assertIn('not found', r.stderr)

    def test_known_id_without_archive_points_to_backfill(self):
        self.db.upsert_conversation({
            'id': 'legacy', 'folder': '/f', 'cwd': '/x', 'started_at': '2026-01-01T00:00:00Z',
            'last_active': '2026-01-01T00:00:00Z', 'title': 'Legacy', 'summary': 's',
            'topics': [], 'keywords': [],
        })
        r = self.run_show(['legacy'])
        self.assertEqual(r.returncode, 1)
        self.assertIn('towit backfill', r.stderr)
        self.assertNotIn('not found', r.stderr)

    def test_around_out_of_range_exits_1(self):
        self.archive(make_messages(3))
        r = self.run_show(['conv-show', '--around', '50', '--context', '1'])
        self.assertEqual(r.returncode, 1)
        self.assertIn('50', r.stderr)

    def test_bad_around_values_exit_1(self):
        self.archive(make_messages(3))
        for bad in ('-1', 'abc', '1.5'):
            r = self.run_show(['conv-show', '--around', bad])
            self.assertEqual(r.returncode, 1, bad)
            self.assertIn('--around', r.stderr)

    def test_bad_context_values_exit_1(self):
        self.archive(make_messages(3))
        for bad in ('-1', 'x'):
            r = self.run_show(['conv-show', '--around', '1', '--context', bad])
            self.assertEqual(r.returncode, 1, bad)
            self.assertIn('--context', r.stderr)

    def test_context_without_around_is_ignored(self):
        self.archive(make_messages(4))
        r = self.run_show(['conv-show', '--context', '1'])
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn('[0] ', r.stdout)
        self.assertIn('[3] ', r.stdout)

    def test_human_output_strips_terminal_escapes(self):
        evil = ('plain \x1b[31mred\x1b[0m \x1b]0;pwned title\x07 \x1b]8;;http://x\x1b\\link\x1b]8;;\x1b\\ '
                'bell\x07 nul\x00 bs\x08 cr\rX c1\x9b31m \x85 ok\tTab\nline2 \x1bP dcs\x1b\\ end')
        self.archive([{'role': 'user', 'ts': '2026-01-15T10:00:00Z\x1b[2J', 'text': evil},
                      {'role': 'assistant', 'ts': None, 'text': 'fine'}])
        r = self.run_show(['conv-show'])
        self.assertEqual(r.returncode, 0, r.stderr)
        for ch in r.stdout:
            if ch not in '\n\t':
                self.assertGreaterEqual(ord(ch), 0x20, repr(ch))
                self.assertFalse(0x7f <= ord(ch) <= 0x9f, repr(ch))
        for leaked in ('[31m', '[0m', 'pwned', ']8;;', '[2J'):
            self.assertNotIn(leaked, r.stdout)
        self.assertIn('plain red', r.stdout)
        self.assertIn('ok\tTab\nline2', r.stdout)
        self.assertIn('link', r.stdout)

    def test_json_preserves_exact_text(self):
        evil = 'a \x1b[31mred\x1b[0m \x07 b'
        self.archive([{'role': 'user', 'ts': None, 'text': evil},
                      {'role': 'assistant', 'ts': None, 'text': 'x'}])
        r = self.run_show(['conv-show', '--format', 'json'])
        self.assertEqual(json.loads(r.stdout)[0]['text'], evil)
        self.assertNotIn('\x1b', r.stdout)  # json.dumps escapes it

    def test_header_is_fully_sanitized(self):
        self.archive(make_messages(2), started_at='\x1b[2Jabcdefgh', last_active='\x1b]0;x\x07zzzzzzzzzzzz',
                     folder='/f\x1b[31m', cwd='/w\x1b[2J', repo_key=None)
        with self.db.connect() as conn:
            conn.execute("UPDATE conversations SET title = ? WHERE id = 'conv-show'", ('t\x1b[31mitle\x9b',))
        r = self.run_show(['conv-show'])
        self.assertEqual(r.returncode, 0, r.stderr)
        header = r.stdout.splitlines()[0]
        self.assertNotIn('\x1b', header)
        self.assertFalse([c for c in header if ord(c) < 0x20 or 0x7f <= ord(c) <= 0x9f])
        self.assertIn('title', header)

    def test_huge_numbers_rejected_cleanly(self):
        self.archive(make_messages(3))
        for flag, val in (('--around', '9223372036854775808'), ('--around', '9223372036854775807'),
                          ('--context', '99999999999999999999')):
            r = self.run_show(['conv-show', '--around', '1', flag, val] if flag == '--context'
                              else ['conv-show', flag, val])
            self.assertEqual(r.returncode, 1, (flag, val))
            self.assertIn('between 0 and 4611686018427387904', r.stderr)
            self.assertNotIn('Traceback', r.stderr)

    def test_json_ascii_escapes_dangerous_characters(self):
        text = 'a\x9bb\x7fc\u202ed'
        self.archive([{'role': 'user', 'ts': None, 'text': text}, {'role': 'assistant', 'ts': None, 'text': 'x'}])
        r = self.run_show(['conv-show', '--format', 'json'])
        for ch in ('\x9b', '\x7f', '\u202e'):
            self.assertNotIn(ch, r.stdout)
        self.assertEqual(json.loads(r.stdout)[0]['text'], text)

    def test_text_strips_bidi_controls(self):
        self.archive([{'role': 'user', 'ts': None, 'text': 'a\u202eb\u2066c\u2069d\u202ae'},
                      {'role': 'assistant', 'ts': None, 'text': 'x'}])
        r = self.run_show(['conv-show'])
        self.assertIn('abcde', r.stdout)

    def test_help_mentions_context_requires_around(self):
        r = self.run_show(['--help'])
        self.assertRegex(' '.join(r.stdout.split()), r'only (applies|used|has effect).*--around')


class TestGetMessagesFilters(ShowTestBase):
    TEXTS = ['Plan the Migration', 'Migrating now\n[Bash] ./migrate.sh', 'the café menu',
             'my migration plan again', '100% done', 'snake_case here', 'plain', 'migration ok']

    def setUp(self):
        super().setUp()
        self.archive([{'role': 'user' if i % 2 == 0 else 'assistant', 'ts': None, 'text': t}
                      for i, t in enumerate(self.TEXTS)])

    def seqs(self, **kw):
        return [m['seq'] for m in self.db.get_messages('conv-show', **kw)]

    def test_role_filters_and_preserves_seq(self):
        self.assertEqual(self.seqs(role='user'), [0, 2, 4, 6])
        self.assertEqual(self.seqs(role='assistant'), [1, 3, 5, 7])

    def test_invalid_role_raises(self):
        for bad in ('system', '', "user' OR 1=1 --"):
            with self.assertRaises(ValueError, msg=bad):
                self.db.get_messages('conv-show', role=bad)

    def test_around_window_is_by_seq_then_role(self):
        self.assertEqual(self.seqs(around=3, context=2, role='user'), [2, 4])
        self.assertEqual(self.seqs(around=3, context=2, role='assistant'), [1, 3, 5])
        self.assertEqual(self.seqs(around=3, context=0, role='user'), [])

    def test_match_is_case_insensitive_substring(self):
        self.assertEqual(self.seqs(match=['MIGRAT']), [0, 1, 3, 7])
        self.assertEqual(self.seqs(match=['igrat']), [0, 1, 3, 7])

    def test_match_folds_diacritics_both_ways(self):
        self.assertEqual(self.seqs(match=['cafe']), [2])
        self.assertEqual(self.seqs(match=['CAFÉ']), [2])

    def test_match_all_terms_in_the_same_message(self):
        self.assertEqual(self.seqs(match=['migration', 'plan']), [0, 3])
        self.assertEqual(self.seqs(match=['migration', 'again']), [3])
        self.assertEqual(self.seqs(match=['plan', 'menu']), [])

    def test_percent_and_underscore_are_literal(self):
        self.assertEqual(self.seqs(match=['%']), [4])
        self.assertEqual(self.seqs(match=['_']), [5])
        self.assertEqual(self.seqs(match=['e_c']), [5])
        self.assertEqual(self.seqs(match=['n%']), [])

    def test_tool_stub_text_is_matchable(self):
        self.assertEqual(self.seqs(match=['[bash]']), [1])
        self.assertEqual(self.seqs(match=['migrate.sh']), [1])

    def test_no_match_is_empty(self):
        self.assertEqual(self.seqs(match=['zzz']), [])

    def test_role_and_match_combine(self):
        self.assertEqual(self.seqs(role='user', match=['migration']), [0])
        self.assertEqual(self.seqs(role='assistant', match=['migration']), [3, 7])

    def test_match_inside_around_window(self):
        self.assertEqual(self.seqs(around=3, context=2, match=['migrat']), [1, 3])


class TestShowFilterCli(ShowTestBase):
    def setUp(self):
        super().setUp()
        self.archive([
            {'role': 'user', 'ts': '2026-01-15T10:00:00Z', 'text': 'start the Migration'},
            {'role': 'assistant', 'ts': None, 'text': 'migration done\n[Bash] migrate.sh'},
            {'role': 'user', 'ts': None, 'text': 'now the plan'},
            {'role': 'assistant', 'ts': None, 'text': 'plan ready'},
            {'role': 'user', 'ts': None, 'text': 'migration plan again'},
            {'role': 'assistant', 'ts': None, 'text': 'ok'},
        ])

    def seqs(self, args):
        r = self.run_show(['conv-show', '--format', 'json'] + args)
        self.assertEqual(r.returncode, 0, r.stderr)
        return [m['seq'] for m in json.loads(r.stdout)]

    def test_role_user_outline(self):
        r = self.run_show(['conv-show', '--role', 'user'])
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn('[0] user', r.stdout)
        self.assertIn('[4] user', r.stdout)
        self.assertNotIn('assistant', r.stdout.split('\n', 2)[2])
        self.assertNotIn('[Bash]', r.stdout)

    def test_repeated_match_requires_every_term(self):
        self.assertEqual(self.seqs(['--match', 'migration', '--match', 'plan']), [4])
        self.assertEqual(self.seqs(['--match', 'migration']), [0, 1, 4])
        self.assertEqual(self.seqs(['--role', 'user', '--match', 'migration']), [0, 4])

    def test_match_before_session_id_is_not_swallowed(self):
        r = self.run_show(['--match', 'migration', 'conv-show', '--format', 'json'])
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual([m['seq'] for m in json.loads(r.stdout)], [0, 1, 4])

    def test_marker_only_when_around_target_survives(self):
        r = self.run_show(['conv-show', '--around', '2', '--context', '1', '--role', 'user'])
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn('>> [2] user', r.stdout)
        self.assertNotIn('[1] ', r.stdout)
        r = self.run_show(['conv-show', '--around', '3', '--context', '1', '--role', 'user'])
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn('[2] user', r.stdout)
        self.assertIn('[4] user', r.stdout)
        self.assertNotIn('>>', r.stdout)
        r = self.run_show(['conv-show', '--around', '1', '--context', '1', '--match', 'plan'])
        self.assertNotIn('>>', r.stdout)

    def test_json_keeps_keys_and_original_seq(self):
        r = self.run_show(['conv-show', '--role', 'user', '--format', 'json'])
        data = json.loads(r.stdout)
        self.assertEqual([m['seq'] for m in data], [0, 2, 4])
        for m in data:
            self.assertEqual(set(m), {'seq', 'role', 'ts', 'text'})

    def test_empty_result_exits_1_with_filter_message(self):
        for fmt in ('text', 'json'):
            r = self.run_show(['conv-show', '--match', 'zzz', '--format', fmt])
            self.assertEqual(r.returncode, 1, fmt)
            self.assertIn('No messages match the given filters.', r.stderr)
            self.assertEqual(r.stdout, '')
        r = self.run_show(['conv-show', '--around', '3', '--context', '0', '--role', 'user'])
        self.assertEqual(r.returncode, 1)
        self.assertIn('No messages match the given filters.', r.stderr)

    def test_empty_match_term_exits_1(self):
        for bad in ('', '   '):
            r = self.run_show(['conv-show', '--match', bad])
            self.assertEqual(r.returncode, 1, repr(bad))
            self.assertIn('--match', r.stderr)
            self.assertNotIn('Traceback', r.stderr)

    def test_bad_role_exits_2(self):
        r = self.run_show(['conv-show', '--role', 'system'])
        self.assertEqual(r.returncode, 2)
        self.assertIn('--role', r.stderr)

    def test_filtered_output_is_still_sanitized(self):
        self.archive([{'role': 'user', 'ts': None, 'text': 'migration \x1b[31mred\x1b[0m \x07'},
                      {'role': 'assistant', 'ts': None, 'text': 'x'}], conv_id='evil')
        r = self.run_show(['evil', '--role', 'user', '--match', 'migration'])
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertNotIn('\x1b', r.stdout)
        self.assertNotIn('\x07', r.stdout)
        self.assertIn('migration red', r.stdout)

    def test_unfiltered_empty_message_is_unchanged(self):
        r = self.run_show(['conv-show', '--around', '50', '--context', '1'])
        self.assertEqual(r.returncode, 1)
        self.assertIn('no archived messages within 1 of --around 50', r.stderr)

    def test_help_mentions_flags(self):
        out = ' '.join(self.run_show(['--help']).stdout.split())
        self.assertIn('--role', out)
        self.assertIn('--match', out)


class TestGetMessagesHugeInts(ShowTestBase):
    def test_huge_values_do_not_raise(self):
        self.archive(make_messages(10))
        self.assertEqual(len(self.db.get_messages('conv-show', around=2**70, context=2**70)), 10)
        self.assertEqual([m['seq'] for m in self.db.get_messages('conv-show', around=5, context=2**70)],
                         list(range(10)))
        self.assertEqual(self.db.get_messages('conv-show', around=2**70, context=1), [])


class TestGetMessagesLast(ShowTestBase):
    def setUp(self):
        super().setUp()
        self.archive(make_messages(10))

    def seqs(self, **kw):
        return [m['seq'] for m in self.db.get_messages('conv-show', **kw)]

    def test_last_returns_tail_in_seq_order(self):
        self.assertEqual(self.seqs(last=3), [7, 8, 9])

    def test_last_one(self):
        self.assertEqual(self.seqs(last=1), [9])

    def test_last_larger_than_count_returns_everything(self):
        self.assertEqual(self.seqs(last=50), list(range(10)))

    def test_last_huge_value_does_not_raise(self):
        self.assertEqual(self.seqs(last=2**70), list(range(10)))

    def test_last_counts_after_role_filter(self):
        self.assertEqual(self.seqs(last=2, role='user'), [6, 8])

    def test_last_counts_after_match_filter(self):
        self.assertEqual(self.seqs(last=2, match=['number']), [8, 9])
        self.assertEqual(self.seqs(last=2, match=['number 3']), [3])

    def test_last_unknown_conversation_is_empty(self):
        self.assertEqual(self.db.get_messages('nope', last=3), [])


class TestShowLastCli(ShowTestBase):
    def setUp(self):
        super().setUp()
        self.archive(make_messages(10))

    def seqs(self, args):
        r = self.run_show(['conv-show', '--format', 'json'] + args)
        self.assertEqual(r.returncode, 0, r.stderr)
        return [m['seq'] for m in json.loads(r.stdout)]

    def test_last_keeps_original_message_numbers(self):
        self.assertEqual(self.seqs(['--last', '3']), [7, 8, 9])

    def test_last_with_role_is_the_last_prompts(self):
        self.assertEqual(self.seqs(['--last', '2', '--role', 'user']), [6, 8])

    def test_last_text_output(self):
        r = self.run_show(['conv-show', '--last', '1'])
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn('[9] assistant', r.stdout)
        self.assertNotIn('[8] user', r.stdout)

    def test_last_zero_rejected(self):
        r = self.run_show(['conv-show', '--last', '0'])
        self.assertEqual(r.returncode, 1)
        self.assertIn('--last', r.stderr)

    def test_last_bad_values_rejected(self):
        for bad in ('-1', 'abc', '1.5', ''):
            r = self.run_show(['conv-show', '--last', bad])
            self.assertEqual(r.returncode, 1, bad)
            self.assertIn('--last', r.stderr)

    def test_last_huge_value_rejected_cleanly(self):
        r = self.run_show(['conv-show', '--last', str(2**70)])
        self.assertEqual(r.returncode, 1)
        self.assertNotIn('Traceback', r.stderr)

    def test_last_with_around_rejected(self):
        r = self.run_show(['conv-show', '--last', '2', '--around', '5'])
        self.assertEqual(r.returncode, 1)
        self.assertIn('--last', r.stderr)
        self.assertIn('--around', r.stderr)

    def test_last_with_no_match_exits_1_with_filter_message(self):
        r = self.run_show(['conv-show', '--last', '2', '--match', 'zzz'])
        self.assertEqual(r.returncode, 1)
        self.assertIn('No messages match the given filters.', r.stderr)

    def test_help_mentions_last(self):
        self.assertIn('--last', ' '.join(self.run_show(['--help']).stdout.split()))


GH_TOKEN = 'ghp_' + 'a1B2c3D4e5' * 4  # 44 chars, matches the github_token pattern
LATE_SECRET = 'ZZTOP-' + 'q' * 20     # only a pattern added after ingest knows this


def redact_again(text):
    from towit_redact import redact
    return redact(text)


class TestShowRedact(ShowTestBase):
    def write_config(self, extra=''):
        with open(self.config_path, 'w') as f:
            f.write(f'[database]\npath = "{self.db_path}"\n{extra}')

    def setUp(self):
        super().setUp()
        self.archive([
            {'role': 'user', 'ts': None, 'text': f'my token is {GH_TOKEN} ok'},
            {'role': 'assistant', 'ts': None, 'text': f'noted {LATE_SECRET} and [REDACTED:jwt]'},
            {'role': 'user', 'ts': None, 'text': 'nothing secret here'},
        ])

    def texts(self, args):
        r = self.run_show(['conv-show', '--format', 'json'] + args)
        self.assertEqual(r.returncode, 0, r.stderr)
        return [m['text'] for m in json.loads(r.stdout)]

    def test_without_flag_output_is_unchanged(self):
        texts = self.texts([])
        self.assertIn(GH_TOKEN, texts[0])
        self.assertIn(LATE_SECRET, texts[1])

    def test_redact_masks_secret_the_stored_row_still_holds(self):
        texts = self.texts(['--redact'])
        self.assertNotIn(GH_TOKEN, texts[0])
        self.assertIn('[REDACTED:github_token]', texts[0])
        self.assertEqual(texts[2], 'nothing secret here')

    def test_redact_does_not_change_the_stored_rows(self):
        self.texts(['--redact'])
        self.assertIn(GH_TOKEN, self.texts([])[0])

    def test_existing_markers_pass_through_unchanged(self):
        self.assertIn('[REDACTED:jwt]', self.texts(['--redact'])[1])

    def test_redact_is_idempotent(self):
        first = self.texts(['--redact'])
        self.assertEqual(first, [redact_again(t) for t in first])

    def test_extra_pattern_added_after_ingest_applies(self):
        self.write_config('[ingest]\nextra_patterns = ["ZZTOP-[a-z]{20}"]\n')
        self.assertNotIn(LATE_SECRET, self.texts(['--redact'])[1])
        self.assertIn(LATE_SECRET, self.texts([])[1])

    def test_redact_applies_even_when_ingest_redact_is_off(self):
        self.write_config('[ingest]\nredact = false\n')
        self.assertNotIn(GH_TOKEN, self.texts(['--redact'])[0])
        self.assertIn(GH_TOKEN, self.texts([])[0])

    def test_text_output_and_header_title_are_redacted(self):
        r = self.run_show(['conv-show', '--redact'])
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertNotIn(GH_TOKEN, r.stdout)
        # The title falls back to the first user message, which holds the token
        self.assertIn('[REDACTED:github_token]', r.stdout.splitlines()[0])

    def test_redact_with_last_and_role(self):
        self.assertEqual(self.texts(['--redact', '--last', '1', '--role', 'user']),
                         ['nothing secret here'])

    def test_redact_with_match_matches_stored_text_then_redacts(self):
        texts = self.texts(['--redact', '--match', 'my token'])
        self.assertEqual(len(texts), 1)
        self.assertNotIn(GH_TOKEN, texts[0])

    def test_help_mentions_redact(self):
        self.assertIn('--redact', ' '.join(self.run_show(['--help']).stdout.split()))

    def test_help_says_match_reads_the_stored_text(self):
        self.assertIn('still reads the stored text', ' '.join(self.run_show(['--help']).stdout.split()))


class TestShowRedactEdgeCases(ShowTestBase):
    def test_escape_sequence_inside_a_secret_does_not_hide_it_from_text_output(self):
        # sanitize() strips the escape afterwards, so redaction has to see the stripped text
        split = GH_TOKEN[:20] + '\x1b[0m' + GH_TOKEN[20:]
        self.archive([{'role': 'user', 'ts': None, 'text': f'first\n{split}'},
                      {'role': 'assistant', 'ts': None, 'text': 'ok'}])
        r = self.run_show(['conv-show', '--redact'])
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertNotIn(GH_TOKEN, r.stdout)
        self.assertNotIn(GH_TOKEN[:20], r.stdout)
        self.assertIn('[REDACTED:github_token]', r.stdout)

    def test_secret_straddling_the_title_cut_is_redacted_before_truncating(self):
        self.archive([{'role': 'user', 'ts': None, 'text': 'x' * 59 + ' ' + GH_TOKEN},
                      {'role': 'assistant', 'ts': None, 'text': 'ok'}])
        plain = self.run_show(['conv-show']).stdout.splitlines()[0]
        self.assertIn('ghp_', plain)  # the unredacted title does cut inside the token
        first = self.run_show(['conv-show', '--redact']).stdout.splitlines()[0]
        self.assertNotIn('ghp_', first)
        self.assertIn('[REDACTED:', first)  # the marker itself may be cut by the 80-char limit

    def test_header_location_is_redacted(self):
        self.archive([{'role': 'user', 'ts': None, 'text': 'hello'},
                      {'role': 'assistant', 'ts': None, 'text': 'ok'}],
                     repo_key='org/' + GH_TOKEN)
        self.assertIn(GH_TOKEN, self.run_show(['conv-show']).stdout.splitlines()[0])
        first = self.run_show(['conv-show', '--redact']).stdout.splitlines()[0]
        self.assertNotIn(GH_TOKEN, first)
        self.assertIn('[REDACTED:github_token]', first)


class TestShowSummary(ShowTestBase):
    def setUp(self):
        super().setUp()
        self.archive([{'role': 'user', 'ts': None, 'text': 'start'},
                      {'role': 'assistant', 'ts': None, 'text': 'ok'}])

    def index(self, title='Migration plan', summary='We planned the migration.'):
        self.db.upsert_conversation({**CONV, 'title': title, 'summary': summary, 'topics': []})

    def test_text_prints_header_then_summary_and_no_messages(self):
        self.index()
        r = self.run_show(['conv-show', '--summary'])
        self.assertEqual(r.returncode, 0, r.stderr)
        lines = r.stdout.splitlines()
        self.assertIn('Migration plan', lines[0])
        self.assertIn('We planned the migration.', r.stdout)
        self.assertNotIn('[0] user', r.stdout)

    def test_json_is_an_object_with_id_title_summary(self):
        self.index()
        r = self.run_show(['conv-show', '--summary', '--format', 'json'])
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(json.loads(r.stdout),
                         {'id': 'conv-show', 'title': 'Migration plan', 'summary': 'We planned the migration.'})

    def test_no_summary_exits_1(self):
        r = self.run_show(['conv-show', '--summary'])
        self.assertEqual(r.returncode, 1)
        self.assertIn('No summary', r.stderr)

    def test_blank_summary_exits_1(self):
        self.index(summary='  ')
        self.assertEqual(self.run_show(['conv-show', '--summary']).returncode, 1)

    def test_unknown_session_not_found(self):
        r = self.run_show(['nope', '--summary'])
        self.assertEqual(r.returncode, 1)
        self.assertIn('not found', r.stderr)

    def test_works_for_a_session_with_no_archived_messages(self):
        self.db.upsert_conversation({**CONV, 'id': 'meta-only', 'title': 'T', 'summary': 'Only metadata.',
                                     'topics': []})
        r = self.run_show(['meta-only', '--summary'])
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn('Only metadata.', r.stdout)

    def test_cannot_be_combined_with_message_selectors(self):
        self.index()
        for extra in (['--around', '1'], ['--role', 'user'], ['--match', 'x'], ['--last', '2']):
            r = self.run_show(['conv-show', '--summary'] + extra)
            self.assertEqual(r.returncode, 1, extra)
            self.assertIn('--summary', r.stderr)

    def test_redact_masks_title_and_summary(self):
        self.index(title='token ' + GH_TOKEN, summary=f'we leaked {GH_TOKEN} once')
        plain = self.run_show(['conv-show', '--summary']).stdout
        self.assertIn(GH_TOKEN, plain)
        for fmt in ('text', 'json'):
            out = self.run_show(['conv-show', '--summary', '--redact', '--format', fmt]).stdout
            self.assertNotIn(GH_TOKEN, out)
            self.assertIn('[REDACTED:github_token]', out)

    def test_text_output_is_sanitized(self):
        self.index(summary='clean\x1b[31m red\x1b[0m')
        out = self.run_show(['conv-show', '--summary']).stdout
        self.assertNotIn('\x1b', out)

    def test_escape_sequence_inside_a_summary_secret_does_not_hide_it(self):
        self.index(summary=GH_TOKEN[:20] + '\x1b[0m' + GH_TOKEN[20:])
        out = self.run_show(['conv-show', '--summary', '--redact']).stdout
        self.assertNotIn(GH_TOKEN[:20], out)

    def test_help_mentions_summary(self):
        self.assertIn('--summary', ' '.join(self.run_show(['--help']).stdout.split()))


class TestShowClosedPipe(ShowTestBase):
    def test_closed_pipe_exits_141_without_traceback(self):
        self.archive(make_messages(400))
        # No reader at all: the first write fails with EPIPE whatever the output size
        read_end, write_end = os.pipe()
        os.close(read_end)
        proc = subprocess.Popen(
            ['python3', SHOW_SCRIPT, 'conv-show'],
            env={**os.environ, 'TOWIT_CONFIG_PATH': self.config_path},
            stdout=write_end, stderr=subprocess.PIPE,
        )
        os.close(write_end)
        _, stderr = proc.communicate(timeout=60)
        self.assertNotIn('BrokenPipeError', stderr.decode())
        self.assertNotIn('Traceback', stderr.decode())
        self.assertEqual(proc.returncode, 141)


if __name__ == '__main__':
    unittest.main()

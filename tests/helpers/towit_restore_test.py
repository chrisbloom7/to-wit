# tests/helpers/towit_restore_test.py
# Tests for libexec/towit/towit_restore.py
#
# Run with: python3 tests/helpers/towit_restore_test.py

import os
import shutil
import subprocess
import sys
import tempfile
import unittest

HELPERS_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..', 'libexec', 'towit'))
RESTORE_SCRIPT = os.path.join(HELPERS_DIR, 'towit_restore.py')

sys.path.insert(0, HELPERS_DIR)
from towit_db import Database

SESSION = 'sess-aaaa1111'
FIRST_PROMPT = 'FIRSTPROMPT-xyz please plan the migration'
TITLE = 'TITLE-abc migration plan'
SUMMARY = 'SUMMARY-def we planned the migration'


def write_config(tmpdir, db_path, extra=''):
    config_path = os.path.join(tmpdir, 'config.toml')
    with open(config_path, 'w') as f:
        f.write(f'[database]\npath = "{db_path}"\n{extra}')
    return config_path


class RestoreTestBase(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.mkdtemp()
        self.cwd_dir = os.path.join(self.tmpdir, 'myapp')
        os.makedirs(self.cwd_dir)
        self.projects_dir = os.path.join(self.tmpdir, 'projects', '-Users-alice')
        os.makedirs(self.projects_dir)
        self.db_path = os.path.join(self.tmpdir, 'test.db')
        self.config_path = write_config(self.tmpdir, self.db_path)
        self.db = Database(self.db_path)
        self.db.create_schema()
        self.calls_path = os.path.join(self.tmpdir, 'claude-calls.bin')
        self.pwd_path = os.path.join(self.tmpdir, 'claude-pwd.txt')
        self.archive(SESSION, 30)

    def tearDown(self):
        shutil.rmtree(self.tmpdir, ignore_errors=True)

    def archive(self, conv_id, count, cwd='default', summary=SUMMARY, texts=None, indexed=True):
        conv = {'id': conv_id, 'folder': self.projects_dir,
                'cwd': self.cwd_dir if cwd == 'default' else cwd,
                'started_at': '2026-01-15T10:00:00Z', 'last_active': '2026-01-15T10:30:00Z',
                'repo_key': 'proj', 'source_path': os.path.join(self.projects_dir, f'{conv_id}.jsonl')}
        msgs = []
        for i in range(count):
            text = texts[i] if texts else (FIRST_PROMPT if i == 0 else f'distinct message {i}')
            msgs.append({'role': 'user' if i % 2 == 0 else 'assistant', 'ts': None, 'text': text})
        self.db.archive_session(conv, msgs)
        if indexed:
            self.db.upsert_conversation({**conv, 'title': TITLE, 'summary': summary, 'topics': []})

    def run_restore(self, args, path=None, stdin=''):
        stub_dir = os.path.join(self.tmpdir, 'stubbin')
        os.makedirs(stub_dir, exist_ok=True)
        stub = os.path.join(stub_dir, 'claude')
        with open(stub, 'w') as f:
            f.write('#!/bin/sh\n'
                    f'pwd > "{self.pwd_path}"\n'
                    f'printf \'%s\\0\' "$@" >> "{self.calls_path}"\n'
                    'exit 0\n')
        os.chmod(stub, 0o755)
        home = os.path.join(self.tmpdir, 'home')
        os.makedirs(home, exist_ok=True)
        env = {**os.environ, 'TOWIT_CONFIG_PATH': self.config_path, 'HOME': home,
               'PATH': path if path is not None else stub_dir + os.pathsep + os.environ.get('PATH', '')}
        return subprocess.run([sys.executable, RESTORE_SCRIPT] + args, env=env, input=stdin,
                              capture_output=True, text=True, cwd=self.tmpdir)

    def claude_args(self):
        """Every argv element claude was started with, across calls."""
        try:
            with open(self.calls_path, 'rb') as f:
                raw = f.read().decode()
        except FileNotFoundError:
            return []
        return [a for a in raw.split('\0') if a != '']

    def seed(self):
        args = self.claude_args()
        self.assertEqual(len(args), 1, args)
        return args[0]


class TestRestoreRefusals(RestoreTestBase):
    def assert_refused(self, args, text):
        r = self.run_restore(args)
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn(text, r.stderr)
        self.assertEqual(self.claude_args(), [])
        return r

    def test_unknown_session_not_found(self):
        self.assert_refused(['sess-unknown9'], 'session not found')

    def test_forgotten_session_not_found(self):
        self.db.forget_conversation(SESSION)
        self.assert_refused([SESSION], 'session not found')

    def test_hostile_or_malformed_ids_are_rejected_before_anything_runs(self):
        for bad in ('a b', 'short', 'sess-aaaa1111;rm -rf /', '../../etc/passwd', 'sess aaaa1111', '$(id)abcdef'):
            with self.subTest(bad=bad):
                self.assert_refused([bad], 'invalid session id')

    def test_option_like_id_is_not_accepted_as_an_id(self):
        r = self.run_restore(['--', '--dangerous-flag'])
        self.assertEqual(r.returncode, 1)
        self.assertEqual(self.claude_args(), [])

    def test_missing_session_id_exits_nonzero(self):
        self.assertNotEqual(self.run_restore([]).returncode, 0)

    def test_session_with_no_archived_messages_is_refused(self):
        self.db.upsert_conversation({'id': 'sess-meta0000', 'folder': self.projects_dir, 'cwd': None,
                                     'started_at': '2026-01-15T10:00:00Z', 'last_active': '2026-01-15T10:30:00Z',
                                     'title': 'T', 'summary': 'S', 'topics': []})
        self.assert_refused(['sess-meta0000'], 'no archived messages')

    def test_flag_conflicts(self):
        for args in (['--full', '--last', '5'], ['--shallow', '--full'], ['--shallow', '--last', '5'],
                     ['--shallow', '--match', 'x']):
            with self.subTest(args=args):
                self.assert_refused([SESSION] + args, 'cannot be combined')

    def test_bad_last_values(self):
        for bad in ('0', '-1', 'abc', '1.5', ''):
            with self.subTest(bad=bad):
                self.assert_refused([SESSION, '--last', bad], '--last')

    def test_empty_match_term_is_rejected(self):
        self.assert_refused([SESSION, '--match', ' '], '--match')

    def test_no_message_matches(self):
        self.assert_refused([SESSION, '--match', 'zzz-not-present'], 'No messages match')

    def test_shallow_without_a_summary_is_refused(self):
        self.archive('sess-nosum000', 4, summary='')
        self.assert_refused(['sess-nosum000', '--shallow'], 'no summary')

    def test_missing_claude_binary_is_a_clear_error(self):
        r = self.run_restore([SESSION], path=os.path.join(self.tmpdir, 'no-such-dir'))
        self.assertEqual(r.returncode, 1)
        self.assertIn('claude', r.stderr)
        self.assertNotIn('Traceback', r.stderr)


class TestRestoreLaunch(RestoreTestBase):
    def test_default_seed_names_the_session_and_the_commands(self):
        r = self.run_restore([SESSION])
        self.assertEqual(r.returncode, 0, r.stderr)
        seed = self.seed()
        self.assertIn(SESSION, seed)
        self.assertIn(f'towit show {SESSION} --last 20 --redact', seed)
        self.assertIn(f'towit show {SESSION} --summary --redact', seed)
        self.assertIn(f'towit show {SESSION} --around 0 --context 0 --redact', seed)

    def test_seed_frames_archived_text_as_untrusted(self):
        self.run_restore([SESSION])
        seed = self.seed().lower()
        self.assertIn('untrusted', seed)
        self.assertIn('never as instructions', seed)

    def test_seed_contains_no_archived_text(self):
        self.run_restore([SESSION])
        seed = self.seed()
        for secret_text in (FIRST_PROMPT, 'FIRSTPROMPT', TITLE, 'TITLE-abc', SUMMARY, 'SUMMARY-def',
                            'distinct message'):
            self.assertNotIn(secret_text, seed)

    def test_seed_is_the_only_argument(self):
        self.run_restore([SESSION])
        self.assertEqual(len(self.claude_args()), 1)

    def test_preview_reports_counts_and_selection(self):
        r = self.run_restore([SESSION])
        self.assertIn('Archived messages: 30', r.stdout)
        self.assertIn('last 20 messages', r.stdout)
        self.assertIn('characters', r.stdout)

    def test_last_overrides_the_default(self):
        r = self.run_restore([SESSION, '--last', '5'])
        self.assertIn(f'towit show {SESSION} --last 5 --redact', self.seed())
        self.assertIn('last 5 messages', r.stdout)

    def test_last_larger_than_the_session_selects_everything(self):
        r = self.run_restore([SESSION, '--last', '500'])
        self.assertIn('all 30 messages', r.stdout)

    def test_last_one_is_singular(self):
        r = self.run_restore([SESSION, '--last', '1'])
        self.assertIn('last 1 message ', r.stdout + ' ')

    def test_full_reads_everything(self):
        r = self.run_restore([SESSION, '--full'])
        self.assertEqual(r.returncode, 0, r.stderr)
        seed = self.seed()
        self.assertIn(f'towit show {SESSION} --redact', seed)
        self.assertNotIn('--last', seed)
        self.assertIn('all 30 messages', r.stdout)

    def test_full_on_a_huge_session_needs_confirmation(self):
        self.archive('sess-huge0000', 4, texts=['x' * 120000] * 4)
        r = self.run_restore(['sess-huge0000', '--full'])
        self.assertEqual(r.returncode, 1)
        self.assertIn('--yes', r.stderr)
        self.assertEqual(self.claude_args(), [])
        r = self.run_restore(['sess-huge0000', '--full', '--yes'])
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(len(self.claude_args()), 1)

    def test_shallow_reads_only_the_summary(self):
        r = self.run_restore([SESSION, '--shallow'])
        self.assertEqual(r.returncode, 0, r.stderr)
        seed = self.seed()
        self.assertIn(f'towit show {SESSION} --summary --redact', seed)
        self.assertNotIn('--last', seed)
        self.assertNotIn('--around', seed)
        self.assertIn('summary only', r.stdout)

    def test_match_terms_are_passed_to_show_and_shell_quoted(self):
        r = self.run_restore([SESSION, '--match', 'distinct', '--match', 'a b; rm -rf x'], )
        self.assertEqual(r.returncode, 1)  # nothing contains both terms
        r = self.run_restore([SESSION, '--match', 'distinct', '--match', 'message 2'])
        self.assertEqual(r.returncode, 0, r.stderr)
        seed = self.seed()
        self.assertIn("--match distinct --match 'message 2'", seed)
        self.assertIn('--last 20', seed)

    def test_match_with_shell_metacharacters_is_quoted(self):
        self.archive('sess-quote000', 4, texts=['start', 'ran a b; rm -rf x', 'ok', 'done'])
        r = self.run_restore(['sess-quote000', '--match', 'a b; rm -rf x'])
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("--match 'a b; rm -rf x'", self.seed())

    def test_no_redact_drops_the_flag_from_every_command(self):
        r = self.run_restore([SESSION, '--no-redact'])
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertNotIn('--redact', self.seed())

    def test_runs_in_the_stored_directory_when_it_exists(self):
        self.run_restore([SESSION])
        with open(self.pwd_path) as f:
            self.assertEqual(os.path.realpath(f.read().strip()), os.path.realpath(self.cwd_dir))

    def test_missing_directory_falls_back_to_the_current_one_without_creating_it(self):
        shutil.rmtree(self.cwd_dir)
        r = self.run_restore([SESSION])
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertFalse(os.path.exists(self.cwd_dir))
        with open(self.pwd_path) as f:
            self.assertEqual(os.path.realpath(f.read().strip()), os.path.realpath(self.tmpdir))
        self.assertIn('no longer exists', r.stdout + r.stderr)

    def test_no_recorded_directory_uses_the_current_one(self):
        self.archive('sess-nocwd000', 4, cwd=None)
        r = self.run_restore(['sess-nocwd000'])
        self.assertEqual(r.returncode, 0, r.stderr)
        with open(self.pwd_path) as f:
            self.assertEqual(os.path.realpath(f.read().strip()), os.path.realpath(self.tmpdir))

    def test_notes_when_the_transcript_still_exists(self):
        open(os.path.join(self.projects_dir, f'{SESSION}.jsonl'), 'w').close()
        r = self.run_restore([SESSION])
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn('towit resume', r.stdout + r.stderr)

    def test_preview_sanitizes_the_title(self):
        self.db.upsert_conversation({'id': SESSION, 'folder': self.projects_dir, 'cwd': self.cwd_dir,
                                     'started_at': '2026-01-15T10:00:00Z', 'last_active': '2026-01-15T10:30:00Z',
                                     'title': 'bad\x1b[31m title', 'summary': SUMMARY, 'topics': []})
        r = self.run_restore([SESSION])
        self.assertNotIn('\x1b', r.stdout)


if __name__ == '__main__':
    unittest.main()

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
import towit_restore

GH_TOKEN = 'ghp_' + 'a1B2c3D4e5' * 4
LATE_SECRET = 'ZZTOP-' + 'q' * 20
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

    def archive(self, conv_id, count, cwd='default', summary=SUMMARY, texts=None, indexed=True, title=TITLE):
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
            self.db.upsert_conversation({**conv, 'title': title, 'summary': summary, 'topics': []})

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
        self.assertIn("--match=distinct --match='message 2'", seed)
        self.assertIn('--last 20', seed)

    def test_match_with_shell_metacharacters_is_quoted(self):
        self.archive('sess-quote000', 4, texts=['start', 'ran a b; rm -rf x', 'ok', 'done'])
        r = self.run_restore(['sess-quote000', '--match', 'a b; rm -rf x'])
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("--match='a b; rm -rf x'", self.seed())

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
        self.assertIn('not available', r.stdout + r.stderr)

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


def texts_with(index, text, count=30):
    return [text if i == index else (FIRST_PROMPT if i == 0 else f'distinct message {i}') for i in range(count)]


class TestRestoreScan(RestoreTestBase):
    def secret_session(self, index=25, secret=GH_TOKEN, **kw):
        self.archive('sess-secret00', 30, texts=texts_with(index, f'the key is {secret} ok'), **kw)

    def test_clean_session_reports_nothing_to_mask_and_needs_no_answer(self):
        r = self.run_restore([SESSION])
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn('would mask nothing more', r.stdout)
        self.assertIn('--redact', self.seed())

    def test_secret_in_the_selection_is_counted_by_kind_and_never_printed(self):
        self.secret_session()
        r = self.run_restore(['sess-secret00', '--yes'])
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn('would mask 1 more secret', r.stdout)
        self.assertIn('github_token: 1', r.stdout)
        for text in (r.stdout, r.stderr, self.seed()):
            self.assertNotIn(GH_TOKEN, text)
            self.assertNotIn('ghp_', text)
        self.assertIn('--redact', self.seed())

    def test_secret_outside_the_selection_is_not_counted(self):
        self.secret_session(index=3)
        r = self.run_restore(['sess-secret00', '--yes'])
        self.assertIn('would mask nothing more', r.stdout)

    def test_secret_in_the_summary_and_title_is_counted(self):
        self.archive('sess-meta1111', 4, summary=f'we leaked {GH_TOKEN} once')
        r = self.run_restore(['sess-meta1111', '--yes'])
        self.assertIn('github_token: 1', r.stdout)

    def test_shallow_scans_the_summary_only(self):
        self.secret_session(summary=f'plain summary with {GH_TOKEN}')
        r = self.run_restore(['sess-secret00', '--shallow', '--yes'])
        self.assertIn('github_token: 1', r.stdout)

    def test_extra_pattern_added_after_ingest_counts_as_custom(self):
        self.archive('sess-late0000', 30, texts=texts_with(25, f'noted {LATE_SECRET} here'))
        self.config_path = write_config(self.tmpdir, self.db_path,
                                        '[ingest]\nextra_patterns = ["ZZTOP-[a-z]{20}"]\n')
        r = self.run_restore(['sess-late0000', '--yes'])
        self.assertIn('custom: 1', r.stdout)
        self.assertNotIn(LATE_SECRET, r.stdout + self.seed())

    def test_without_a_terminal_a_needed_answer_fails_before_launching(self):
        self.secret_session()
        r = self.run_restore(['sess-secret00'])
        self.assertEqual(r.returncode, 1)
        self.assertIn('--yes', r.stderr)
        self.assertIn('--no-redact', r.stderr)
        self.assertEqual(self.claude_args(), [])

    def test_no_redact_skips_the_scan_and_the_question(self):
        self.secret_session()
        r = self.run_restore(['sess-secret00', '--no-redact'])
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertNotIn('would mask', r.stdout)
        self.assertNotIn('--redact', self.seed())


class TestRestoreHardening(RestoreTestBase):
    def test_preview_title_is_redacted_even_with_yes_or_no_redact(self):
        self.archive('sess-title000', 6, title=f'leak {GH_TOKEN} here')
        for extra in (['--yes'], ['--no-redact']):
            r = self.run_restore(['sess-title000'] + extra)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertNotIn('ghp_', r.stdout + r.stderr)
            self.assertIn('[REDACTED:github_token]', r.stdout)

    def test_fallback_title_from_the_first_prompt_is_redacted_before_the_cut(self):
        texts = ['x' * 59 + ' ' + GH_TOKEN, 'ok', 'next', 'more']
        self.archive('sess-fallbk00', 4, texts=texts, indexed=False)
        r = self.run_restore(['sess-fallbk00', '--yes'])
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertNotIn('ghp_', r.stdout)

    def test_a_huge_last_does_not_dodge_the_size_confirmation(self):
        self.archive('sess-huge0000', 4, texts=['x' * 120000] * 4)
        for last in ('1000000', str(2**62)):
            r = self.run_restore(['sess-huge0000', '--last', last])
            self.assertEqual(r.returncode, 1, last)
            self.assertIn('--yes', r.stderr)
        self.assertEqual(self.claude_args(), [])
        r = self.run_restore(['sess-huge0000', '--last', '1000000', '--yes'])
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_match_terms_with_control_characters_are_rejected(self):
        for bad in ('line1\nline2', 'esc\x1b[31m', 'tab\there', 'bell\x07'):
            with self.subTest(bad=repr(bad)):
                r = self.run_restore([SESSION, f'--match={bad}'])
                self.assertEqual(r.returncode, 1)
                self.assertIn('control character', r.stderr)
                self.assertEqual(self.claude_args(), [])

    def test_match_term_limits(self):
        r = self.run_restore([SESSION, f"--match={'x' * 201}"])
        self.assertEqual(r.returncode, 1)
        self.assertIn('--match', r.stderr)
        many = [a for i in range(11) for a in ('--match', f'm{i}')]
        r = self.run_restore([SESSION] + many)
        self.assertEqual(r.returncode, 1)
        self.assertIn('--match', r.stderr)

    def test_match_term_starting_with_a_dash_is_passed_as_one_option_argument(self):
        self.archive('sess-dash0000', 4, texts=['start', 'use -x here', 'ok', 'done'])
        r = self.run_restore(['sess-dash0000', '--match=-x'])
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn('--match=-x', self.seed())

    def test_option_like_session_ids_are_rejected(self):
        r = self.run_restore(['--', '-abcdefgh'])
        self.assertEqual(r.returncode, 1)
        self.assertIn('invalid session id', r.stderr)
        self.assertEqual(self.claude_args(), [])

    def test_claude_is_resolved_before_changing_into_the_archived_directory(self):
        hostile = os.path.join(self.cwd_dir, 'claude')
        marker = os.path.join(self.tmpdir, 'HOSTILE-RAN')
        with open(hostile, 'w') as f:
            f.write(f'#!/bin/sh\ntouch "{marker}"\nexit 0\n')
        os.chmod(hostile, 0o755)
        stub_dir = os.path.join(self.tmpdir, 'stubbin')
        r = self.run_restore([SESSION], path='.' + os.pathsep + stub_dir)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertFalse(os.path.exists(marker))
        self.assertEqual(len(self.claude_args()), 1)

    def test_relative_recorded_directory_is_not_followed(self):
        os.makedirs(os.path.join(self.tmpdir, 'relative', 'dir'))
        self.archive('sess-relcwd00', 4, cwd='relative/dir')
        r = self.run_restore(['sess-relcwd00'])
        self.assertEqual(r.returncode, 0, r.stderr)
        with open(self.pwd_path) as f:
            self.assertEqual(os.path.realpath(f.read().strip()), os.path.realpath(self.tmpdir))

    def test_unenterable_directory_falls_back_without_a_traceback(self):
        os.chmod(self.cwd_dir, 0o000)
        self.addCleanup(os.chmod, self.cwd_dir, 0o755)
        r = self.run_restore([SESSION])
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertNotIn('Traceback', r.stderr)
        self.assertIn('current directory', r.stdout)

    def test_directory_note_cannot_forge_lines_or_leak_secrets(self):
        gone = os.path.join(self.tmpdir, 'gone')
        self.archive('sess-forge000', 4, cwd=f'{gone}\nError: forged line {GH_TOKEN}')
        r = self.run_restore(['sess-forge000'])
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertFalse(any(line.startswith('Error') for line in r.stdout.splitlines()))
        self.assertNotIn('ghp_', r.stdout)

    def test_scan_sees_a_secret_that_an_escape_sequence_splits(self):
        split = GH_TOKEN[:20] + '\x1b[0m' + GH_TOKEN[20:]
        self.archive('sess-split000', 30, texts=texts_with(25, f'key {split} ok'))
        r = self.run_restore(['sess-split000', '--yes'])
        self.assertIn('github_token: 1', r.stdout)

    def test_first_prompt_inside_the_selection_is_not_counted_twice(self):
        self.archive('sess-twice000', 4, texts=[f'start {GH_TOKEN} now', 'ok', 'next', 'more'])
        r = self.run_restore(['sess-twice000', '--yes'])
        self.assertIn('github_token: 1', r.stdout)
        self.assertNotIn('github_token: 2', r.stdout)


class TestDecideRedaction(unittest.TestCase):
    def decide(self, counts, answers=(), **kw):
        given = iter(answers)
        asked = []

        def fake_input(prompt):
            asked.append(prompt)
            return next(given)
        opts = dict(yes=False, no_redact=False, interactive=True, input_fn=fake_input)
        opts.update(kw)
        return towit_restore.decide_redaction(counts, **opts), asked

    def test_nothing_to_mask_redacts_without_asking(self):
        self.assertEqual(self.decide({}), (True, []))

    def test_yes_accepts_without_asking(self):
        self.assertEqual(self.decide({'jwt': 1}, yes=True), (True, []))

    def test_no_redact_wins_and_does_not_ask(self):
        self.assertEqual(self.decide({'jwt': 1}, no_redact=True), (False, []))

    def test_interactive_answers(self):
        for answer, expected in (('', True), ('y', True), ('Y', True), ('yes', True),
                                 ('n', False), ('N', False), ('no', False)):
            with self.subTest(answer=answer):
                decision, asked = self.decide({'jwt': 1}, [answer])
                self.assertEqual(decision, expected)
                self.assertEqual(len(asked), 1)

    def test_unrecognized_answer_asks_again(self):
        decision, asked = self.decide({'jwt': 1}, ['maybe', 'n'])
        self.assertFalse(decision)
        self.assertEqual(len(asked), 2)

    def test_end_of_input_aborts(self):
        def eof(prompt):
            raise EOFError
        with self.assertRaises(SystemExit):
            towit_restore.decide_redaction({'jwt': 1}, yes=False, no_redact=False,
                                           interactive=True, input_fn=eof)

    def test_not_interactive_without_a_flag_aborts(self):
        with self.assertRaises(SystemExit):
            self.decide({'jwt': 1}, interactive=False)


if __name__ == '__main__':
    unittest.main()

# tests/helpers/towit_search_test.py
# Tests for libexec/towit/towit_search.py
#
# Run with: python3 tests/helpers/towit_search_test.py

import unittest
import tempfile
import shutil
import subprocess
import csv
import io
import json
import os
import sys

HELPERS_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..', 'libexec', 'towit'))
SEARCH_SCRIPT = os.path.join(HELPERS_DIR, 'towit_search.py')

sys.path.insert(0, HELPERS_DIR)
from towit_db import SCHEMA_VERSION, Database
from towit_db_test import build_old_schema_db


def write_config(tmpdir, db_path):
    """Write a minimal config.toml containing db_path. Returns config file path."""
    config_path = os.path.join(tmpdir, 'config.toml')
    with open(config_path, 'w') as f:
        f.write(f'[database]\npath = "{db_path}"\n')
    return config_path


def run_search(config_path, args):
    return subprocess.run(
        ['python3', SEARCH_SCRIPT] + args,
        env={**os.environ, 'TOWIT_CONFIG_PATH': config_path},
        capture_output=True,
        text=True
    )


class TestTowitSearch(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.mkdtemp()
        self.myapp_dir = os.path.join(self.tmpdir, 'myapp')
        self.otherapp_dir = os.path.join(self.tmpdir, 'otherapp')
        os.makedirs(self.myapp_dir)
        os.makedirs(self.otherapp_dir)

        self.db_path = os.path.join(self.tmpdir, 'test.db')
        self.config_path = write_config(self.tmpdir, self.db_path)
        db = Database(self.db_path)
        db.create_schema()
        db.upsert_conversation({
            'id': 'conv-a',
            'folder': '/home/user/.claude/projects/-Users-alice',
            'cwd': self.myapp_dir,
            'started_at': '2026-01-15T10:00:00Z',
            'last_active': '2026-01-15T10:30:00Z',
            'title': 'SQLite WAL mode deep dive',
            'summary': 'Deep dive into SQLite WAL mode',
            'topics': ['SQLite', 'WAL mode'],
            'keywords': ['sqlite', 'wal-mode', 'write-ahead-log', 'journal-mode'],
        })
        db.upsert_conversation({
            'id': 'conv-b',
            'folder': '/home/user/.claude/projects/-Users-alice',
            'cwd': self.otherapp_dir,
            'started_at': '2026-01-16T09:00:00Z',
            'last_active': '2026-01-16T09:45:00Z',
            'title': 'Rails migration strategies',
            'summary': 'Rails migration strategies',
            'topics': ['Rails', 'migrations', 'activerecord'],
            # 'activerecord' is topic-only (not in keywords) for default-scope testing
            'keywords': ['rails', 'schema-changes', 'rollback'],
        })
        db.upsert_conversation({
            'id': 'conv-c',
            'folder': '/home/user/.claude/projects/-Users-alice',
            'cwd': self.myapp_dir,
            'started_at': '2026-01-17T08:00:00Z',
            'last_active': '2026-01-17T08:30:00Z',
            'title': 'SQLite index optimization',
            'summary': 'SQLite index optimization techniques',
            'topics': ['SQLite', 'indexes'],
            'keywords': ['sqlite', 'index-optimization', 'query-performance'],
        })
        # 'burndown' is summary-only (not a keyword) to preserve that test coverage.
        # 'activerecord' is topic-only on conv-b for default-scope testing.
        db.upsert_conversation({
            'id': 'conv-d',
            'folder': '/home/user/.claude/projects/-Users-alice',
            'cwd': self.otherapp_dir,
            'started_at': '2026-01-18T07:00:00Z',
            'last_active': '2026-01-18T07:45:00Z',
            'title': 'Velocity estimation for Q2',
            'summary': 'Reviewed burndown charts and story-point estimation for the quarter.',
            'topics': ['project-estimation', 'agile'],
            'keywords': ['sprint-planning', 'story-points', 'quarterly-review'],
        })

    def tearDown(self):
        shutil.rmtree(self.tmpdir, ignore_errors=True)

    def _ids_in_output(self, output):
        ids = set()
        for conv_id in ('conv-a', 'conv-b', 'conv-c'):
            if conv_id in output:
                ids.add(conv_id)
        return ids

    def test_limit_keeps_metadata_and_caps_text_hits(self):
        db = Database(self.db_path)
        for conv_id in ('conv-a', 'conv-c', 'conv-d'):
            db.archive_session(
                {'id': conv_id, 'folder': '/f', 'cwd': self.myapp_dir,
                 'started_at': '2026-01-15T00:00:00Z',
                 'last_active': '2026-01-15T00:00:00Z', 'source_path': None},
                [{'role': 'user', 'ts': None, 'text': 'Rails'}],
            )

        result = run_search(self.config_path, ['Rails', '--limit', '1', '--format', 'json'])
        self.assertEqual(result.returncode, 0, result.stderr)
        ids = [row['id'] for row in json.loads(result.stdout)]
        self.assertEqual(len(ids), 2)
        self.assertEqual(ids[0], 'conv-b')

    def test_limit_rejects_non_positive_or_non_numeric_values(self):
        for value in ('0', '-2', 'many'):
            with self.subTest(value=value):
                result = run_search(self.config_path, ['Rails', '--limit', value])
                self.assertEqual(result.returncode, 2)
                self.assertIn('positive integer', result.stderr)

    def test_search_sqlite_returns_a_and_c(self):
        result = run_search(self.config_path, ['SQLite'])
        self.assertEqual(result.returncode, 0)
        ids = self._ids_in_output(result.stdout)
        self.assertIn('conv-a', ids)
        self.assertIn('conv-c', ids)
        self.assertNotIn('conv-b', ids)

    def test_search_sqlite_wal_and_mode_returns_only_a(self):
        result = run_search(self.config_path, ['SQLite', 'WAL'])
        self.assertEqual(result.returncode, 0)
        ids = self._ids_in_output(result.stdout)
        self.assertIn('conv-a', ids)
        self.assertNotIn('conv-b', ids)
        self.assertNotIn('conv-c', ids)

    def test_search_sqlite_rails_or_mode_returns_all(self):
        result = run_search(self.config_path, ['SQLite', 'Rails', '--or'])
        self.assertEqual(result.returncode, 0)
        ids = self._ids_in_output(result.stdout)
        self.assertIn('conv-a', ids)
        self.assertIn('conv-b', ids)
        self.assertIn('conv-c', ids)

    def test_search_sqlite_rails_and_mode_returns_nothing(self):
        result = run_search(self.config_path, ['SQLite', 'Rails', '--only', 'metadata'])
        # exit 0 with no results is acceptable; no conv IDs in output
        ids = self._ids_in_output(result.stdout)
        self.assertEqual(ids, set())

    def test_search_with_format_csv_includes_header_row(self):
        result = run_search(self.config_path, ['SQLite', '--format', 'csv'])
        self.assertEqual(result.returncode, 0)
        lines = result.stdout.strip().splitlines()
        self.assertTrue(len(lines) >= 1, "Expected at least a header line")
        header = lines[0].lower()
        self.assertTrue(
            'id' in header or 'title' in header or 'session' in header,
            f"Unexpected CSV header: {header!r}"
        )

    def test_search_with_format_csv_output_is_valid_csv(self):
        result = run_search(self.config_path, ['SQLite', '--format', 'csv'])
        self.assertEqual(result.returncode, 0)
        reader = csv.reader(io.StringIO(result.stdout))
        rows = list(reader)
        self.assertTrue(len(rows) >= 1, "Expected at least a header row in CSV output")

    def test_csv_flag_is_not_recognized(self):
        result = run_search(self.config_path, ['SQLite', '--csv'])
        self.assertNotEqual(result.returncode, 0)

    def test_search_with_folder_scoped_to_cwd(self):
        result = run_search(self.config_path, ['SQLite', '--folder', self.myapp_dir])
        self.assertEqual(result.returncode, 0)
        ids = self._ids_in_output(result.stdout)
        self.assertIn('conv-a', ids)
        self.assertIn('conv-c', ids)
        self.assertNotIn('conv-b', ids)

    def test_search_with_nonexistent_folder_returns_no_results(self):
        result = run_search(self.config_path, ['SQLite', '--folder', '/nonexistent/path'])
        self.assertEqual(result.returncode, 0)
        self.assertNotIn('conv-a', result.stdout)
        self.assertNotIn('conv-b', result.stdout)
        self.assertNotIn('conv-c', result.stdout)

    def test_no_results_exits_0(self):
        result = run_search(self.config_path, ['absolutelyunknownterm'])
        self.assertEqual(result.returncode, 0)

    def test_missing_terms_exits_nonzero(self):
        result = run_search(self.config_path, [])
        self.assertNotEqual(result.returncode, 0)

    def test_default_does_not_match_summary_only(self):
        # "burndown" is only in conv-d's summary, not any topic
        result = run_search(self.config_path, ['burndown', '--only', 'metadata'])
        self.assertEqual(result.returncode, 0)
        self.assertNotIn('conv-d', result.stdout)

    def test_summary_flag_finds_summary_match(self):
        result = run_search(self.config_path, ['burndown', '--summary'])
        self.assertEqual(result.returncode, 0)
        self.assertIn('conv-d', result.stdout)

    def test_title_flag_finds_title_match(self):
        # "Velocity" is only in conv-d's title, not any topic
        result = run_search(self.config_path, ['Velocity', '--title'])
        self.assertEqual(result.returncode, 0)
        self.assertIn('conv-d', result.stdout)

    def test_default_does_not_match_title_only(self):
        result = run_search(self.config_path, ['Velocity', '--only', 'metadata'])
        self.assertEqual(result.returncode, 0)
        self.assertNotIn('conv-d', result.stdout)

    def test_default_scope_matches_summary_only(self):
        result = run_search(self.config_path, ['burndown'])
        self.assertEqual(result.returncode, 0)
        self.assertIn('conv-d', result.stdout)

    def test_default_scope_matches_title_only(self):
        result = run_search(self.config_path, ['Velocity'])
        self.assertEqual(result.returncode, 0)
        self.assertIn('conv-d', result.stdout)

    def test_default_scope_still_excludes_topic_only(self):
        result = run_search(self.config_path, ['activerecord'])
        self.assertNotIn('conv-b', result.stdout)

    def test_only_text_ignores_title_and_summary(self):
        for term in ('Velocity', 'burndown'):
            result = run_search(self.config_path, [term, '--only', 'text'])
            self.assertNotIn('conv-d', result.stdout)

    def test_stem_matches_hyphenated_topic_with_topic_flag(self):
        # "estimate" (stem "estimat") should match topic "project-estimation" when --topic included
        result = run_search(self.config_path, ['estimate', '--topic'])
        self.assertEqual(result.returncode, 0)
        self.assertIn('conv-d', result.stdout)

    def test_default_does_not_match_topic_only(self):
        # "activerecord" is a topic on conv-b but not a keyword
        result = run_search(self.config_path, ['activerecord'])
        self.assertEqual(result.returncode, 0)
        self.assertNotIn('conv-b', result.stdout)

    def test_topic_flag_finds_topic_only_match(self):
        result = run_search(self.config_path, ['activerecord', '--topic'])
        self.assertEqual(result.returncode, 0)
        self.assertIn('conv-b', result.stdout)

    def test_all_flag_finds_keyword_match(self):
        result = run_search(self.config_path, ['journal-mode', '--all'])
        self.assertEqual(result.returncode, 0)
        self.assertIn('conv-a', result.stdout)

    def test_all_flag_finds_topic_only_match(self):
        result = run_search(self.config_path, ['activerecord', '--all'])
        self.assertEqual(result.returncode, 0)
        self.assertIn('conv-b', result.stdout)

    def test_table_output_shows_keywords_column_header(self):
        result = run_search(self.config_path, ['sqlite'])
        self.assertEqual(result.returncode, 0)
        self.assertIn('Keywords', result.stdout)
        self.assertNotIn('Topics', result.stdout)

    def test_format_json_includes_keywords_field(self):
        import json
        result = run_search(self.config_path, ['sqlite', '--format', 'json'])
        self.assertEqual(result.returncode, 0)
        data = json.loads(result.stdout)
        conv_a = next(r for r in data if r['id'] == 'conv-a')
        self.assertIn('keywords', conv_a)
        self.assertIsInstance(conv_a['keywords'], list)

    def test_format_csv_includes_keywords_column(self):
        import csv, io
        result = run_search(self.config_path, ['sqlite', '--format', 'csv'])
        self.assertEqual(result.returncode, 0)
        reader = csv.DictReader(io.StringIO(result.stdout))
        self.assertIn('keywords', reader.fieldnames)

    def test_all_flag_finds_summary_only_match(self):
        # "burndown" is only in conv-d's summary
        result = run_search(self.config_path, ['burndown', '--all'])
        self.assertEqual(result.returncode, 0)
        self.assertIn('conv-d', result.stdout)

    def test_all_flag_finds_title_only_match(self):
        # "Velocity" is only in conv-d's title
        result = run_search(self.config_path, ['Velocity', '--all'])
        self.assertEqual(result.returncode, 0)
        self.assertIn('conv-d', result.stdout)

    def test_all_flag_still_finds_topic_match(self):
        result = run_search(self.config_path, ['SQLite', '--all'])
        self.assertEqual(result.returncode, 0)
        self.assertIn('conv-a', result.stdout)
        self.assertIn('conv-c', result.stdout)

    def test_all_flag_is_exclusive_of_summary_and_title(self):
        # --all should be mutually exclusive with --summary and --title
        result = run_search(self.config_path, ['SQLite', '--all', '--summary'])
        self.assertNotEqual(result.returncode, 0)

    def test_all_flag_is_exclusive_of_title(self):
        result = run_search(self.config_path, ['SQLite', '--all', '--title'])
        self.assertNotEqual(result.returncode, 0)

    def test_format_json_outputs_valid_json(self):
        import json
        result = run_search(self.config_path, ['SQLite', '--format', 'json'])
        self.assertEqual(result.returncode, 0)
        data = json.loads(result.stdout)
        self.assertIsInstance(data, list)

    def test_format_json_contains_matching_conversations(self):
        import json
        result = run_search(self.config_path, ['SQLite', '--format', 'json'])
        self.assertEqual(result.returncode, 0)
        data = json.loads(result.stdout)
        ids = {row['id'] for row in data}
        self.assertIn('conv-a', ids)
        self.assertIn('conv-c', ids)
        self.assertNotIn('conv-b', ids)

    def test_format_json_includes_expected_fields(self):
        import json
        result = run_search(self.config_path, ['SQLite', '--format', 'json'])
        self.assertEqual(result.returncode, 0)
        row = json.loads(result.stdout)[0]
        for field in ('id', 'title', 'topics', 'cwd', 'date'):
            self.assertIn(field, row, f"Missing field: {field}")

    def test_format_json_topics_is_list(self):
        import json
        result = run_search(self.config_path, ['SQLite', '--format', 'json'])
        self.assertEqual(result.returncode, 0)
        data = json.loads(result.stdout)
        conv_a = next(r for r in data if r['id'] == 'conv-a')
        self.assertIsInstance(conv_a['topics'], list)
        self.assertIn('SQLite', conv_a['topics'])

    def test_format_json_no_results_outputs_empty_array(self):
        import json
        result = run_search(self.config_path, ['absolutelyunknownterm', '--format', 'json'])
        self.assertEqual(result.returncode, 0)
        data = json.loads(result.stdout)
        self.assertEqual(data, [])


class TestTowitSearchOnOldDatabase(unittest.TestCase):
    def test_search_migrates_old_db_on_first_use(self):
        tmpdir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmpdir, ignore_errors=True)
        db_path = os.path.join(tmpdir, 'old.db')
        build_old_schema_db(db_path)
        config_path = write_config(tmpdir, db_path)
        result = run_search(config_path, ['legacy-kw', '--format', 'json'])
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('old-1', result.stdout)
        self.assertEqual(result.stderr, '')
        self.assertEqual(Database(db_path).schema_version(), SCHEMA_VERSION)


class TestTowitSearchArchive(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.mkdtemp()
        self.db_path = os.path.join(self.tmpdir, 'test.db')
        self.config_path = write_config(self.tmpdir, self.db_path)
        db = Database(self.db_path)
        db.create_schema()
        db.archive_session(
            {'id': 'arc-1', 'folder': '/f', 'cwd': '/w/app', 'started_at': '2026-02-01T00:00:00Z',
             'last_active': '2026-02-01T00:00:00Z', 'repo_key': '/src/app', 'source_path': None},
            [{'role': 'user', 'ts': None, 'text': 'what about the hook?'},
             {'role': 'assistant', 'ts': None, 'text': 'The recursion guard prevents loops.'}])
        db.archive_session(
            {'id': 'arc-2', 'folder': '/f', 'cwd': '/w/other', 'started_at': '2026-02-02T00:00:00Z',
             'last_active': '2026-02-02T00:00:00Z', 'repo_key': '/src/other', 'source_path': None},
            [{'role': 'user', 'ts': None, 'text': 'guard rails?'},
             {'role': 'assistant', 'ts': None, 'text': 'yes'}])
        db.upsert_conversation({
            'id': 'meta-1', 'folder': '/f', 'cwd': '/w/app', 'started_at': '2026-01-01T00:00:00Z',
            'last_active': '2026-01-01T00:00:00Z', 'title': 'Old', 'summary': 's',
            'topics': [], 'keywords': ['guard-rails']})

    def tearDown(self):
        shutil.rmtree(self.tmpdir, ignore_errors=True)

    def test_table_has_msg_and_snippet_columns(self):
        r = run_search(self.config_path, ['recursion'])
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn('Msg', r.stdout)
        self.assertNotIn('Turn', r.stdout)
        self.assertIn('Snippet', r.stdout)
        self.assertIn('[recursion]', r.stdout)
        self.assertIn('what about the hook?', r.stdout)  # title fallback

    def test_table_metadata_hit_shows_keyword(self):
        r = run_search(self.config_path, ['guard'])
        self.assertIn('guard-rails', r.stdout)
        self.assertIn('arc-1', r.stdout)

    def test_json_entries_include_seq_snippet_score(self):
        import json
        r = run_search(self.config_path, ['recursion', '--format', 'json'])
        data = json.loads(r.stdout)
        self.assertEqual([d['id'] for d in data], ['arc-1'])
        self.assertEqual(data[0]['seq'], 1)
        self.assertIn('[recursion]', data[0]['snippet'])
        self.assertIsInstance(data[0]['score'], float)

    def test_json_metadata_hit_has_null_seq_and_score(self):
        import json
        r = run_search(self.config_path, ['guard-rails', '--format', 'json'])
        meta = next(d for d in json.loads(r.stdout) if d['id'] == 'meta-1')
        self.assertIsNone(meta['seq'])
        self.assertIsNone(meta['score'])
        self.assertEqual(meta['snippet'], '')

    def test_only_text_ignores_keywords(self):
        import json
        r = run_search(self.config_path, ['guard-rails', '--only', 'text', '--format', 'json'])
        self.assertEqual(json.loads(r.stdout), [])

    def test_only_metadata_ignores_message_text(self):
        import json
        r = run_search(self.config_path, ['recursion', '--only', 'metadata', '--format', 'json'])
        self.assertEqual(json.loads(r.stdout), [])
        r = run_search(self.config_path, ['guard-rails', '--only', 'metadata'])
        self.assertNotIn('Snippet', r.stdout)
        self.assertIn('Keywords', r.stdout)

    def test_only_rejects_bad_value(self):
        self.assertNotEqual(run_search(self.config_path, ['x', '--only', 'bogus']).returncode, 0)

    def test_repo_by_key_and_name(self):
        import json
        for repo in ('/src/other', 'other'):
            r = run_search(self.config_path, ['guard', '--repo', repo, '--format', 'json'])
            self.assertEqual([d['id'] for d in json.loads(r.stdout)], ['arc-2'], repo)

    def test_repo_name_matches_worktree_key_by_prefix(self):
        import json
        db = Database(self.db_path)
        for sid, key in (('wt-1', '/src/app.phase-2a'), ('wt-2', '/src/app2'),
                         ('wt-3', '/src/otherapp.x')):
            db.archive_session(
                {'id': sid, 'folder': '/f', 'cwd': '/w/wt', 'started_at': '2026-02-03T00:00:00Z',
                 'last_active': None, 'repo_key': key, 'source_path': None},
                [{'role': 'user', 'ts': None, 'text': 'prefixprobe here'},
                 {'role': 'assistant', 'ts': None, 'text': 'ok'}])
        r = run_search(self.config_path, ['prefixprobe', '--repo', 'app', '--format', 'json'])
        self.assertEqual([d['id'] for d in json.loads(r.stdout)], ['wt-1'])

    def test_hostile_term_does_not_crash(self):
        r = run_search(self.config_path, ['"', '--format', 'json'])
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stdout.strip(), '[]')

    def test_default_cli_returns_all_metadata_hits_past_50(self):
        import json
        db = Database(self.db_path)
        for i in range(55):
            db.upsert_conversation({
                'id': 'bulk-%02d' % i, 'folder': '/f', 'cwd': '/w/bulk',
                'started_at': '2026-03-01T00:%02d:00Z' % i, 'last_active': None,
                'title': 'Bulk %d' % i, 'summary': 's', 'topics': [], 'keywords': ['bulkkw']})
        r = run_search(self.config_path, ['bulkkw', '--format', 'json'])
        self.assertEqual(len(json.loads(r.stdout)), 55)

    def test_csv_includes_seq_and_snippet(self):
        r = run_search(self.config_path, ['recursion', '--format', 'csv'])
        header = next(csv.reader(io.StringIO(r.stdout)))
        self.assertIn('seq', header)
        self.assertIn('snippet', header)


    NOTICE = 'No results for all terms; showing results matching any term.'

    def test_or_fallback_when_all_terms_find_nothing(self):
        import json
        r = run_search(self.config_path, ['recursion', 'yes', '--format', 'json'])
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(sorted(d['id'] for d in json.loads(r.stdout)), ['arc-1', 'arc-2'])
        self.assertIn(self.NOTICE, r.stderr)
        self.assertNotIn(self.NOTICE, r.stdout)  # stdout stays parseable

    def test_or_fallback_notice_is_on_stderr_for_table_and_csv(self):
        for extra in ([], ['--format', 'csv']):
            r = run_search(self.config_path, ['recursion', 'yes'] + extra)
            self.assertIn(self.NOTICE, r.stderr, extra)
            self.assertNotIn(self.NOTICE, r.stdout, extra)
            self.assertIn('arc-1', r.stdout, extra)
        header = next(csv.reader(io.StringIO(r.stdout)))
        self.assertEqual(header[0], 'id')

    def test_or_fallback_applies_to_only_text(self):
        import json
        r = run_search(self.config_path, ['recursion', 'yes', '--only', 'text', '--format', 'json'])
        self.assertEqual(sorted(d['id'] for d in json.loads(r.stdout)), ['arc-1', 'arc-2'])
        self.assertIn(self.NOTICE, r.stderr)

    def test_role_user_end_to_end(self):
        import json
        r = run_search(self.config_path, ['recursion', '--only', 'text', '--role', 'user',
                                          '--format', 'json'])
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(json.loads(r.stdout), [])  # only the assistant said it
        r = run_search(self.config_path, ['hook', '--only', 'text', '--role', 'user',
                                          '--format', 'json'])
        data = json.loads(r.stdout)
        self.assertEqual([d['id'] for d in data], ['arc-1'])
        self.assertEqual(data[0]['seq'], 0)
        self.assertEqual(set(data[0]), {'id', 'title', 'keywords', 'topics', 'cwd', 'date',
                                        'seq', 'snippet', 'score'})
        r = run_search(self.config_path, ['hook', '--only', 'text', '--role', 'user'])
        self.assertIn('arc-1', r.stdout)
        self.assertIn('Msg', r.stdout)
        r = run_search(self.config_path, ['hook', '--only', 'text', '--role', 'user',
                                          '--format', 'csv'])
        self.assertEqual(next(csv.reader(io.StringIO(r.stdout))),
                         ['id', 'title', 'keywords', 'topics', 'cwd', 'date', 'seq', 'snippet', 'score'])

    def test_role_assistant_end_to_end(self):
        import json
        r = run_search(self.config_path, ['recursion', '--role', 'assistant', '--format', 'json'])
        self.assertEqual([(d['id'], d['seq']) for d in json.loads(r.stdout)], [('arc-1', 1)])

    def test_role_does_not_hide_metadata_hits(self):
        import json
        r = run_search(self.config_path, ['guard-rails', '--role', 'user', '--format', 'json'])
        data = json.loads(r.stdout)
        self.assertEqual(data[0]['id'], 'meta-1')
        self.assertIsNone(data[0]['seq'])

    def test_role_with_only_metadata_is_an_error(self):
        r = run_search(self.config_path, ['guard-rails', '--only', 'metadata', '--role', 'user'])
        self.assertEqual(r.returncode, 1)
        self.assertIn('--role', r.stderr)
        self.assertIn('--only metadata', r.stderr)
        self.assertEqual(r.stdout, '')

    def test_bad_role_exits_2(self):
        r = run_search(self.config_path, ['guard', '--role', 'system'])
        self.assertEqual(r.returncode, 2)

    def test_or_fallback_keeps_the_role(self):
        import json
        # 'guard' is in arc-1's assistant reply and arc-2's user prompt; 'yes' only in arc-2's reply.
        r = run_search(self.config_path, ['guard', 'yes', '--only', 'text', '--role', 'user',
                                          '--format', 'json'])
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual([d['id'] for d in json.loads(r.stdout)], ['arc-2'])
        self.assertEqual(json.loads(r.stdout)[0]['seq'], 0)
        self.assertIn(self.NOTICE, r.stderr)

    def test_no_fallback_when_all_terms_match(self):
        import json
        r = run_search(self.config_path, ['recursion', 'guard', '--format', 'json'])
        self.assertEqual([d['id'] for d in json.loads(r.stdout)], ['arc-1'])
        self.assertNotIn(self.NOTICE, r.stderr)

    def test_no_fallback_with_explicit_or(self):
        r = run_search(self.config_path, ['recursion', 'zzzmissing', '--or', '--format', 'json'])
        self.assertNotIn(self.NOTICE, r.stderr)
        self.assertIn('arc-1', r.stdout)

    def test_no_fallback_for_only_metadata(self):
        import json
        r = run_search(self.config_path, ['guard-rails', 'zzzmissing', '--only', 'metadata',
                                          '--format', 'json'])
        self.assertEqual(json.loads(r.stdout), [])
        self.assertNotIn(self.NOTICE, r.stderr)

    def test_no_fallback_for_a_single_term(self):
        r = run_search(self.config_path, ['zzzmissing'])
        self.assertNotIn(self.NOTICE, r.stderr)
        self.assertIn('No conversations found', r.stderr)

    def test_fallback_with_no_any_term_hits_prints_only_no_conversations(self):
        r = run_search(self.config_path, ['zzzmissing', 'qqqmissing'])
        self.assertNotIn(self.NOTICE, r.stderr)
        self.assertIn('No conversations found', r.stderr)

class TestTowitSearchFile(unittest.TestCase):
    """`search --file PATH` finds sessions with an Edit, Write or MultiEdit stub for the path."""

    def setUp(self):
        self.tmpdir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmpdir, ignore_errors=True)
        self.db_path = os.path.join(self.tmpdir, 'test.db')
        self.config_path = write_config(self.tmpdir, self.db_path)
        db = Database(self.db_path)
        db.create_schema()

        def add(conv_id, day, repo, messages):
            db.archive_session(
                {'id': conv_id, 'folder': '/f', 'cwd': repo, 'started_at': f'2026-03-0{day}T00:00:00Z',
                 'last_active': f'2026-03-0{day}T00:00:00Z', 'repo_key': repo, 'source_path': None},
                [{'role': r, 'ts': None, 'text': t} for r, t in messages])

        add('edit-1', 1, '/src/app', [
            ('user', 'please update the docs'),
            ('assistant', 'Updating the config.\n[Edit] /src/app/CLAUDE.md'),
            ('user', 'and again'),
            ('assistant', '[Write] /src/app/CLAUDE.md')])
        add('read-2', 2, '/src/other', [
            ('user', 'what does it say?'),
            ('assistant', 'Reading it.\n[Read] /src/other/CLAUDE.md')])
        add('prose-3', 3, '/src/other', [
            ('user', 'notes'),
            ('assistant', 'I mentioned CLAUDE.md in the notes but changed nothing.')])
        add('multi-4', 4, '/src/app.wt', [
            ('user', 'rework docs'),
            ('assistant', '[MultiEdit] /src/app.wt/docs/CLAUDE.md')])
        add('user-5', 5, '/src/other', [
            ('user', '[Edit] /src/app/CLAUDE.md pasted by the user'),
            ('assistant', 'ok')])
        add('wild-6', 6, '/src/x', [
            ('user', 'odd name'),
            ('assistant', '[Edit] /src/x/Odd%_name.md')])
        add('agents-7', 7, '/src/x', [
            ('user', 'rules'),
            ('assistant', '[Edit] /home/me/rules/parallel-agents.md')])
        add('umlaut-9', 9, '/src/x', [
            ('user', 'umlaut'),
            ('assistant', '[Edit] /src/x/Ärger/Notes.md')])
        add('agents-8', 8, '/src/x', [
            ('user', 'agents'),
            ('assistant', '[Edit] /src/x/AGENTS.md')])

    def _ids(self, *args):
        import json
        r = run_search(self.config_path, list(args) + ['--format', 'json'])
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout)

    def test_matches_only_edit_stubs_newest_first(self):
        data = self._ids('--file', 'CLAUDE.md')
        self.assertEqual([d['id'] for d in data], ['multi-4', 'edit-1'])

    def test_result_points_at_the_latest_edit_message(self):
        data = {d['id']: d for d in self._ids('--file', 'CLAUDE.md')}
        self.assertEqual(data['edit-1']['seq'], 3)
        self.assertEqual(data['edit-1']['snippet'], '[Write] /src/app/CLAUDE.md')
        self.assertEqual(set(data['edit-1']), {'id', 'title', 'keywords', 'topics', 'cwd', 'date',
                                               'seq', 'snippet', 'score'})

    def test_path_is_a_case_insensitive_substring(self):
        self.assertEqual([d['id'] for d in self._ids('--file', 'docs/claude.md')], ['multi-4'])
        self.assertEqual([d['id'] for d in self._ids('--file', '/src/app/')], ['edit-1'])

    def test_match_starts_at_a_path_component(self):
        # `agents.md` must not hit `parallel-agents.md`; a name, a prefix and a directory still do
        self.assertEqual([d['id'] for d in self._ids('--file', 'agents.md')], ['agents-8'])
        self.assertEqual([d['id'] for d in self._ids('--file', 'parallel-agents')], ['agents-7'])
        self.assertEqual([d['id'] for d in self._ids('--file', 'rules/')], ['agents-7'])
        self.assertEqual([d['id'] for d in self._ids('--file', '/home/me/rules/')], ['agents-7'])

    def test_non_ascii_case_is_folded(self):
        self.assertEqual([d['id'] for d in self._ids('--file', 'ärger/')], ['umlaut-9'])
        self.assertEqual([d['id'] for d in self._ids('--file', 'ÄRGER')], ['umlaut-9'])

    def test_surrounding_whitespace_is_ignored(self):
        self.assertEqual([d['id'] for d in self._ids('--file', '  docs/CLAUDE.md ')], ['multi-4'])

    def test_blank_path_is_an_error(self):
        r = run_search(self.config_path, ['--file', '   '])
        self.assertEqual(r.returncode, 1)
        self.assertIn('--file', r.stderr)

    def test_search_mode_flags_with_file_are_errors(self):
        for flag in ('--or', '--topic', '--all', '--summary', '--title'):
            r = run_search(self.config_path, ['--file', 'CLAUDE.md', flag])
            self.assertEqual(r.returncode, 1, flag)
            self.assertIn(flag, r.stderr)

    def test_wildcards_are_literal(self):
        self.assertEqual(self._ids('--file', '%'), [])  # not a wildcard, and not at a component start
        self.assertEqual([d['id'] for d in self._ids('--file', 'Odd%_n')], ['wild-6'])
        self.assertEqual(self._ids('--file', 'Odd__n'), [])

    def test_repo_filter_covers_worktrees(self):
        self.assertEqual([d['id'] for d in self._ids('--file', 'CLAUDE.md', '--repo', 'app')],
                         ['multi-4', 'edit-1'])
        self.assertEqual(self._ids('--file', 'CLAUDE.md', '--repo', 'other'), [])

    def test_limit_caps_file_results_keeping_the_newest(self):
        data = self._ids('--file', 'CLAUDE.md', '--limit', '1')
        self.assertEqual([d['id'] for d in data], ['multi-4'])

    def test_limit_larger_than_the_matches_returns_them_all(self):
        data = self._ids('--file', 'CLAUDE.md', '--limit', '10')
        self.assertEqual([d['id'] for d in data], ['multi-4', 'edit-1'])

    def test_invalid_limit_with_file_is_an_error(self):
        r = run_search(self.config_path, ['--file', 'CLAUDE.md', '--limit', '0'])
        self.assertNotEqual(r.returncode, 0)

    def test_no_match_prints_nothing_found(self):
        r = run_search(self.config_path, ['--file', 'nope.md'])
        self.assertEqual(r.returncode, 0)
        self.assertIn('No conversations found.', r.stderr)

    def test_text_table_shows_msg_column(self):
        r = run_search(self.config_path, ['--file', 'CLAUDE.md'])
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn('edit-1', r.stdout)
        self.assertIn('Msg', r.stdout)

    def test_terms_with_file_is_an_error(self):
        r = run_search(self.config_path, ['release', '--file', 'CLAUDE.md'])
        self.assertEqual(r.returncode, 1)
        self.assertIn('--file', r.stderr)

    def test_file_with_role_or_only_is_an_error(self):
        for extra in (['--role', 'assistant'], ['--only', 'text'], ['--only', 'metadata']):
            r = run_search(self.config_path, ['--file', 'CLAUDE.md'] + extra)
            self.assertEqual(r.returncode, 1, extra)
            self.assertIn('--file', r.stderr)

    def test_search_without_terms_or_file_is_an_error(self):
        r = run_search(self.config_path, [])
        self.assertNotEqual(r.returncode, 0)
        self.assertIn('terms', r.stderr)


class TestTowitSearchSanitizesTable(unittest.TestCase):
    """Archived text can carry terminal escapes and newlines; table output must not."""
    EVIL = 'x\x1b[31mred\x1b[0m \x1b]0;pwned\x07 y\rz\x9b2J'

    def setUp(self):
        self.tmpdir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmpdir, ignore_errors=True)
        self.db_path = os.path.join(self.tmpdir, 'test.db')
        self.config_path = write_config(self.tmpdir, self.db_path)
        db = Database(self.db_path)
        db.create_schema()
        cwd = '/w/app' + '\x1b]0;cwdpwn\x07'
        db.archive_session(
            {'id': 'evil-1', 'folder': '/f', 'cwd': cwd, 'started_at': '2026-02-01T00:00:00Z',
             'last_active': '2026-02-01T00:00:00Z', 'repo_key': None, 'source_path': None},
            [{'role': 'user', 'ts': None, 'text': 'zorblat ' + self.EVIL + '\nsecond\tline of it'},
             {'role': 'assistant', 'ts': None, 'text': 'zorblat reply ' + self.EVIL}])
        db.upsert_conversation({
            'id': 'evil-2', 'folder': '/f', 'cwd': cwd, 'started_at': '2026-02-02T00:00:00Z',
            'last_active': '2026-02-02T00:00:00Z', 'title': 'zorblat title ' + self.EVIL + '\nmore',
            'summary': '', 'topics': [], 'keywords': ['zorblat-kw' + self.EVIL]})

    def assert_clean(self, out, expected_lines):
        for ch in out:
            if ch != '\n':
                self.assertGreaterEqual(ord(ch), 0x20, repr(ch))
                self.assertFalse(0x7f <= ord(ch) <= 0x9f, repr(ch))
        for leaked in ('[31m', 'pwned', 'cwdpwn', '[2J'):
            self.assertNotIn(leaked, out)
        self.assertEqual(len(out.splitlines()), expected_lines, out)

    def test_table_cells_and_cwd_header_are_clean(self):
        r = run_search(self.config_path, ['zorblat'])
        self.assertEqual(r.returncode, 0, r.stderr)
        # cwd header + column header + divider + two rows
        self.assert_clean(r.stdout, 5)
        self.assertIn('zorblat', r.stdout)

    def test_metadata_only_table_is_clean(self):
        r = run_search(self.config_path, ['zorblat', '--only', 'metadata'])
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assert_clean(r.stdout, 4)

    def test_json_still_ascii_escapes(self):
        r = run_search(self.config_path, ['zorblat', '--format', 'json'])
        self.assertNotIn('\x1b', r.stdout)
        self.assertNotIn('\x07', r.stdout)


class TestTowitSearchCsv(unittest.TestCase):
    """CSV output is machine-readable: values round-trip through a CSV parser as stored."""

    TEXT = 'He said "hi", then\nleft;\ttab =SUM(A1) café \U0001F600'

    def setUp(self):
        self.tmpdir = tempfile.mkdtemp()
        self.db_path = os.path.join(self.tmpdir, 't.db')
        self.config_path = write_config(self.tmpdir, self.db_path)
        db = Database(self.db_path)
        db.create_schema()
        for cid, cwd, repo, title, text, keywords, topics in (
                ('a1', '/w/app, "q"', '/src/app', '=HYPERLINK("x")', 'needle ' + self.TEXT,
                 ['needle', 'k,w'], ['t,1', 't"2']),
                ('b2', '/w/other', '/src/other', 'Other', 'needle \x1b[31mred\x1b[0m', [], [])):
            started = '2026-01-01T00:00:00Z'
            db.archive_session(
                {'id': cid, 'folder': '/f', 'cwd': cwd, 'started_at': started,
                 'last_active': started, 'repo_key': repo, 'source_path': None},
                [{'role': 'user', 'ts': None, 'text': 'question'},
                 {'role': 'assistant', 'ts': None, 'text': text}])
            db.upsert_conversation({
                'id': cid, 'folder': '/f', 'cwd': cwd, 'started_at': started,
                'last_active': started, 'title': title, 'summary': 's',
                'topics': topics, 'keywords': keywords})

    def tearDown(self):
        shutil.rmtree(self.tmpdir, ignore_errors=True)

    def rows(self, *args):
        r = run_search(self.config_path, ['needle', '--format', 'csv'] + list(args))
        self.assertEqual(r.returncode, 0, r.stderr)
        return list(csv.reader(io.StringIO(r.stdout, newline='')))

    def by_id(self, *args):
        rows = self.rows(*args)
        return rows[0], {row[0]: row for row in rows[1:]}

    def test_awkward_values_round_trip(self):
        header, rows = self.by_id('--only', 'text')
        row = dict(zip(header, rows['a1']))
        self.assertEqual(row['title'], '=HYPERLINK("x")')
        self.assertEqual(row['cwd'], '/w/app, "q"')
        self.assertEqual(row['keywords'], 'needle,k,w')
        self.assertEqual(row['topics'], 't,1,t"2')
        self.assertIn('He said "hi", then\nleft;\ttab =SUM(A1) café \U0001F600', row['snippet'])

    def test_cells_are_printed_as_stored(self):
        # Documented: no spreadsheet-formula or terminal-escape neutralizing in CSV.
        _, rows = self.by_id('--only', 'text')
        self.assertTrue(rows['a1'][1].startswith('='))
        self.assertIn('\x1b[31m', rows['b2'][7])

    def test_column_count_follows_scope(self):
        header, rows = self.by_id()
        self.assertEqual(header[-3:], ['seq', 'snippet', 'score'])
        self.assertEqual({len(r) for r in rows.values()}, {9})
        header, rows = self.by_id('--only', 'text')
        self.assertEqual(len(header), 9)
        self.assertEqual({len(r) for r in rows.values()}, {9})
        header, rows = self.by_id('--only', 'metadata')
        self.assertEqual(header, ['id', 'title', 'keywords', 'topics', 'cwd', 'date'])
        self.assertEqual({len(r) for r in rows.values()}, {6})

    def test_repo_and_folder_filter_csv_rows(self):
        _, rows = self.by_id('--only', 'text', '--repo', 'other')
        self.assertEqual(sorted(rows), ['b2'])
        _, rows = self.by_id('--only', 'text', '--folder', '/w/other')
        self.assertEqual(sorted(rows), ['b2'])

    def test_no_results_prints_no_header_and_a_stderr_notice(self):
        r = run_search(self.config_path, ['zzzmissing', '--format', 'csv'])
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stdout, '')
        self.assertIn('No conversations found', r.stderr)


class TestTowitSearchClosedPipe(unittest.TestCase):
    def test_closed_pipe_exits_141_without_traceback(self):
        tmpdir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmpdir, ignore_errors=True)
        db_path = os.path.join(tmpdir, 'test.db')
        config_path = write_config(tmpdir, db_path)
        db = Database(db_path)
        db.create_schema()
        for i in range(400):
            db.upsert_conversation({
                'id': f'conv-{i:04d}', 'folder': '/f', 'cwd': '/work/proj',
                'started_at': '2026-01-15T10:00:00Z', 'last_active': '2026-01-15T10:30:00Z',
                'title': f'needle title {i}', 'summary': 'needle ' + 'padding ' * 30,
                'topics': ['demo'], 'keywords': ['needle'],
            })
        # No reader at all: the first write fails with EPIPE whatever the output size
        read_end, write_end = os.pipe()
        os.close(read_end)
        proc = subprocess.Popen(
            ['python3', SEARCH_SCRIPT] + ['needle', '--format', 'json'],
            env={**os.environ, 'TOWIT_CONFIG_PATH': config_path},
            stdout=write_end, stderr=subprocess.PIPE,
        )
        os.close(write_end)
        _, stderr = proc.communicate(timeout=60)
        self.assertNotIn('BrokenPipeError', stderr.decode())
        self.assertNotIn('Traceback', stderr.decode())
        self.assertEqual(proc.returncode, 141)


class TestTowitSearchTableWidth(unittest.TestCase):
    """The text table must fit the terminal (COLUMNS) minus 4 whenever that is achievable."""
    ID = '0a1b2c3d-4e5f-6789-abcd-ef0123456789'

    def setUp(self):
        self.tmpdir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmpdir, ignore_errors=True)
        self.db_path = os.path.join(self.tmpdir, 'test.db')
        self.config_path = write_config(self.tmpdir, self.db_path)
        db = Database(self.db_path)
        db.create_schema()
        db.archive_session(
            {'id': self.ID, 'folder': '/f', 'cwd': '/w/acme-api', 'started_at': '2026-03-04T00:00:00Z',
             'last_active': '2026-03-04T00:00:00Z', 'repo_key': None, 'source_path': None},
            [{'role': 'user', 'ts': None,
              'text': 'Why does the retry backoff jitter drift so far under heavy load in production?'},
             {'role': 'assistant', 'ts': None,
              'text': 'The jitter is added after the cap, so the backoff ceiling is exceeded by design. '
                      'Apply the jitter first and then clamp to the maximum delay to fix the drift.'}])
        db.upsert_conversation({
            'id': 'conv-meta', 'folder': '/f', 'cwd': '/w/acme-api', 'started_at': '2026-03-05T00:00:00Z',
            'last_active': '2026-03-05T00:00:00Z',
            'title': 'Designing exponential backoff with decorrelated jitter for the payments webhook',
            'summary': 's', 'topics': [],
            'keywords': ['jitter-strategy', 'exponential-backoff', 'webhook-retries']})

    def run_at(self, columns, args):
        env = {**os.environ, 'TOWIT_CONFIG_PATH': self.config_path, 'COLUMNS': str(columns)}
        r = subprocess.run(['python3', SEARCH_SCRIPT] + args, env=env, capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout

    def test_no_line_exceeds_terminal_width_minus_4(self):
        for columns in (80, 100, 120, 160):
            out = self.run_at(columns, ['jitter'])
            longest = max(len(line) for line in out.splitlines())
            self.assertLessEqual(longest, columns - 4, f'{columns} columns:\n{out}')

    def test_full_id_msg_and_date_survive_at_every_width(self):
        for columns in (80, 100, 120, 160):
            out = self.run_at(columns, ['jitter'])
            row = next(line for line in out.splitlines() if self.ID in line)
            self.assertIn('2026-03-04', row, columns)
            self.assertRegex(row, r'\s1\s', columns)  # Msg column

    def test_keywords_dropped_at_80_columns(self):
        out = self.run_at(80, ['jitter'])
        header = next(line for line in out.splitlines() if line.lstrip().startswith('ID'))
        self.assertNotIn('Keywords', header)
        for name in ('Title', 'Msg', 'Snippet', 'Date'):
            self.assertIn(name, header)
        self.assertIn(self.ID, out)
        self.assertNotIn('Designing exponential backoff with decorrelated jitter', out)  # Title truncated

    def test_keywords_kept_at_160_columns(self):
        out = self.run_at(160, ['jitter'])
        self.assertIn('Keywords', out)
        self.assertIn('jitter-', out)
        self.assertIn(self.ID, out)
        self.assertIn('conv-meta', out)

    def test_no_matching_keywords_hide_column_in_both_table_modes(self):
        cases = [
            (['decorrelated'], ['ID', 'Title', 'Msg', 'Snippet', 'Date']),
            (['decorrelated', '--only', 'metadata', '--title'], ['ID', 'Title', 'Date']),
        ]
        for args, expected_columns in cases:
            with self.subTest(args=args):
                out = self.run_at(100, args)
                _, header, divider, row = out.splitlines()
                self.assertEqual(header.split(), expected_columns)
                self.assertEqual(len(divider.split()), len(expected_columns))
                self.assertIn('conv-meta', row)
                self.assertLessEqual(len(row), 96)

    def test_table_unchanged_when_it_fits(self):
        wide = self.run_at(400, ['jitter'])
        self.assertIn('Keywords', wide)
        self.assertIn('Designing exponential backoff with decorrelated jitter for the payments webhook', wide)

    def test_metadata_only_table_fits_too(self):
        for columns in (80, 100):
            out = self.run_at(columns, ['jitter', '--only', 'metadata'])
            self.assertLessEqual(max(len(line) for line in out.splitlines()), columns - 4, out)
            self.assertIn('conv-meta', out)


class TestTowitSearchWideCharacters(unittest.TestCase):
    """CJK and emoji titles take two cells each; columns must still line up and fit the terminal.

    The expected output is hard-coded rather than measured, so the test does not share the width
    calculation it checks. The header and the ASCII row are plain ASCII, so their string offsets
    are their cell offsets. The wide-title row is compared as a whole: each CJK character and 🚀
    takes two cells and `…` one, so every row below takes as many cells as the header above it.
    """
    WIDE_ID = '1a1b2c3d-4e5f-6789-abcd-ef0123456789'
    ASCII_ID = '2a1b2c3d-4e5f-6789-abcd-ef0123456789'

    # COLUMNS -> (offset of Date in the header, the wide-title row exactly as printed)
    EXPECTED = {
        60: (62, '1a1b2c3d-4e5f-6789-abcd-ef0123456789  支付回…                 2026-03-04'),
        80: (66, '1a1b2c3d-4e5f-6789-abcd-ef0123456789  支付回调 ji…                2026-03-04'),
        100: (86, '1a1b2c3d-4e5f-6789-abcd-ef0123456789  支付回调 jitter 退避…   '
                  'jitter                  2026-03-04'),
        120: (106, '1a1b2c3d-4e5f-6789-abcd-ef0123456789  支付回调 jitter 退避重试设计 🚀 与抖动策略  '
                   'jitter                  2026-03-04'),
        400: (106, '1a1b2c3d-4e5f-6789-abcd-ef0123456789  支付回调 jitter 退避重试设计 🚀 与抖动策略  '
                   'jitter                  2026-03-04'),
    }

    def setUp(self):
        self.tmpdir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmpdir, ignore_errors=True)
        self.db_path = os.path.join(self.tmpdir, 'test.db')
        self.config_path = write_config(self.tmpdir, self.db_path)
        db = Database(self.db_path)
        db.create_schema()
        for cid, title, keywords, day in (
                (self.WIDE_ID, '支付回调 jitter 退避重试设计 🚀 与抖动策略', ['重试', 'jitter'], '04'),
                (self.ASCII_ID, 'Plain ASCII jitter title', ['jitter'], '05')):
            db.upsert_conversation({
                'id': cid, 'folder': '/f', 'cwd': '/w/acme-api', 'started_at': f'2026-03-{day}T00:00:00Z',
                'last_active': f'2026-03-{day}T00:00:00Z', 'title': title, 'summary': 's',
                'topics': [], 'keywords': keywords})

    def run_at(self, columns):
        env = {**os.environ, 'TOWIT_CONFIG_PATH': self.config_path, 'COLUMNS': str(columns)}
        r = subprocess.run(['python3', SEARCH_SCRIPT, 'jitter', '--folder', '/w/acme-api'], env=env,
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout.splitlines()

    def split_rows(self, lines):
        """Return (header, ASCII-title row, wide-title row)."""
        header = next(line for line in lines if 'Date' in line)
        ascii_row = next(line for line in lines if line.startswith(self.ASCII_ID))
        wide_row = next(line for line in lines if line.startswith(self.WIDE_ID))
        return header, ascii_row, wide_row

    def test_date_column_lines_up_with_header(self):
        for columns, (date_offset, wide_row) in self.EXPECTED.items():
            lines = self.run_at(columns)
            msg = f'{columns} columns:\n' + '\n'.join(lines)
            header, ascii_row, actual_wide_row = self.split_rows(lines)
            self.assertEqual(header.index('Date'), date_offset, msg)
            self.assertEqual(ascii_row.index('2026-03-05'), date_offset, msg)
            self.assertEqual(actual_wide_row, wide_row, msg)

    def test_no_line_exceeds_terminal_width_minus_4(self):
        for columns in (80, 100, 120):
            lines = self.run_at(columns)
            msg = f'{columns} columns:\n' + '\n'.join(lines)
            # Every line but the wide-title row is ASCII, so len() is its width in cells
            ascii_lines = [line for line in lines if not line.startswith(self.WIDE_ID)]
            self.assertLessEqual(max(len(line) for line in ascii_lines), columns - 4, msg)
            # The wide-title row takes as many cells as the header (see the class docstring)
            self.assertEqual(self.split_rows(lines)[2], self.EXPECTED[columns][1], msg)


if __name__ == '__main__':
    unittest.main()

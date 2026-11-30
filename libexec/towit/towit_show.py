#!/usr/bin/env python3
"""
towit_show — Print the archived messages of a conversation.

Usage:
    python3 towit_show.py <session-id> [--around <msg>] [--context <n>] [--role user|assistant]
                             [--match <term>]... [--last <n>] [--redact] [--format text|json]
    python3 towit_show.py <session-id> --summary [--redact] [--format text|json]

Reads from the archive, so it works after the original transcript is deleted.
--around windows are counted by message number before --role and --match filter them;
--last counts after they have filtered. --redact re-applies the current redaction rules to the
output (the stored rows are not changed).
"""

import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from towit_config import config
from towit_db import Database
from towit_pipe import run_cli
from towit_redact import redact
from towit_sanitize import sanitize

DEFAULT_CONTEXT = 5
MAX_NUMBER = 2**62


def _non_negative_int(parser_name: str, value: str) -> int:
    try:
        number = int(value)
    except ValueError:
        number = -1
    if not 0 <= number <= MAX_NUMBER:
        print(f"Error: {parser_name} must be an integer between 0 and {MAX_NUMBER}, got '{value}'.",
              file=sys.stderr)
        sys.exit(1)
    return number


def _header_line(header: dict) -> str:
    title = ' '.join((header['title'] or '(untitled)').split())
    where = header['repo_key'] or header['cwd'] or header['folder']
    start = (header['started_at'] or '')[:10]
    end = (header['last_active'] or '')[:10]
    dates = start if start == end or not end else f"{start} to {end}"
    return sanitize(f"{header['id']}  {title}  [{where}]  {dates}").replace('\n', ' ').replace('\t', ' ')


def _print_text(header: dict, messages: list, around) -> None:
    print(_header_line(header))
    print()
    for msg in messages:
        marker = '>> ' if around is not None and msg['seq'] == around else ''
        stamp = f" ({sanitize(msg['ts'])})" if msg['ts'] else ''
        print(f"{marker}[{msg['seq']}] {msg['role']}{stamp}")
        print(sanitize(msg['text']))
        print()


def main():
    parser = argparse.ArgumentParser(description='Show archived messages of a conversation.')
    parser.add_argument('session_id', metavar='SESSION_ID', help='Session ID to show')
    parser.add_argument('--around', metavar='MSG',
                        help='Show only messages near this message number (0-based; '
                             'the Msg column in `towit search` results)')
    parser.add_argument('--context', metavar='N', default=str(DEFAULT_CONTEXT),
                        help=f'Messages either side of --around (default: {DEFAULT_CONTEXT}); '
                             'only applies with --around')
    parser.add_argument('--role', choices=['user', 'assistant'], metavar='user|assistant',
                        help='Show only messages of this role (alone, an outline of the session\'s '
                             'prompts with their Msg numbers). Under `--role user` an [error] row '
                             '(a failed tool result) can still appear; under `--role assistant` '
                             '[Bash]-style tool stubs remain, as they sit inside assistant messages')
    parser.add_argument('--match', metavar='TERM', action='append',
                        help='Show only messages containing TERM (literal substring, ignoring case '
                             'and diacritics; not whole-word; search stems words, this does not). Repeat to require every term in the '
                             'same message')
    parser.add_argument('--last', metavar='N',
                        help='Show only the last N messages, counted after --role and --match '
                             'have filtered (not with --around)')
    parser.add_argument('--redact', action='store_true',
                        help='Re-apply the current redaction rules (including ingest.extra_patterns) '
                             'to the output, for secrets the rules did not catch at ingest; the '
                             'stored messages are not changed, and --match still reads the stored text')
    parser.add_argument('--summary', action='store_true',
                        help='Print only the stored title and summary, no messages (not with --around, '
                             '--role, --match or --last); exits 1 when the session has no summary')
    parser.add_argument('--format', dest='format', choices=['text', 'json'], default='text',
                        help='Output format (default: text)')
    args = parser.parse_args()

    around = _non_negative_int('--around', args.around) if args.around is not None else None
    context = _non_negative_int('--context', args.context)
    if args.summary and (args.around is not None or args.role or args.match or args.last is not None):
        print("Error: --summary cannot be combined with --around, --role, --match or --last.",
              file=sys.stderr)
        sys.exit(1)
    last = None
    if args.last is not None:
        last = _non_negative_int('--last', args.last)
        if last == 0:
            print("Error: --last must be at least 1.", file=sys.stderr)
            sys.exit(1)
        if around is not None:
            print("Error: --last cannot be combined with --around.", file=sys.stderr)
            sys.exit(1)

    for term in args.match or []:
        if not term.strip():
            print("Error: --match needs a non-empty term.", file=sys.stderr)
            sys.exit(1)

    db = Database()
    db.validate()

    patterns = config.ingest_extra_patterns if args.redact else ()
    # Sanitizing first matters: it strips an escape sequence that could be splitting a secret, which
    # would otherwise hide it from redaction and then be removed, leaving the secret readable.
    def scrub(text):
        return redact(sanitize(text), patterns) if args.format == 'text' else redact(text, patterns)

    header = db.get_show_header(args.session_id, title_transform=scrub if args.redact else None)
    if header is None:
        print(f"Error: session '{args.session_id}' not found in catalog.", file=sys.stderr)
        sys.exit(1)
    if args.summary:
        summary = (header['summary'] or '').strip()
        if not summary:
            print(f"No summary is stored for session '{args.session_id}'.", file=sys.stderr)
            sys.exit(1)
        if args.redact:
            header = {**header, **{k: scrub(header[k]) for k in ('title', 'repo_key', 'cwd', 'folder')
                                   if header.get(k)}}
            summary = scrub(summary)
        if args.format == 'json':
            print(json.dumps({'id': header['id'], 'title': header['title'], 'summary': summary},
                             indent=2, ensure_ascii=True))
        else:
            print(_header_line(header))
            print()
            print(sanitize(summary))
        return

    if not header['archived']:
        print(
            f"Error: session '{args.session_id}' has no archived messages.\n"
            "Run 'towit backfill' to archive it.",
            file=sys.stderr
        )
        sys.exit(1)

    messages = db.get_messages(args.session_id, around=around, context=context,
                               role=args.role, match=args.match, last=last)
    if not messages:
        if args.role or args.match:
            print("No messages match the given filters.", file=sys.stderr)
        elif around is None:
            print(f"Error: session '{args.session_id}' has no archived messages.", file=sys.stderr)
        else:
            print(f"Error: no archived messages within {context} of --around {around}.", file=sys.stderr)
        sys.exit(1)

    if args.redact:
        messages = [{**m, 'text': scrub(m['text'])} for m in messages]
        header = {**header, **{k: scrub(header[k]) for k in ('title', 'repo_key', 'cwd', 'folder')
                               if header.get(k)}}

    if args.format == 'json':
        print(json.dumps(messages, indent=2, ensure_ascii=True))
    else:
        _print_text(header, messages, around)


if __name__ == '__main__':
    run_cli(main)

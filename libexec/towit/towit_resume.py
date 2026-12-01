#!/usr/bin/env python3
"""
towit_resume — Resume a cataloged Claude conversation.

Usage:
    python3 towit_resume.py [--force] <session-id>

Changes to the conversation's working directory and resumes the session with
`claude --resume <session-id>`, replacing the current process.

If the working directory no longer exists but the transcript is intact, use
--force to recreate it and resume. If the transcript itself is gone (Claude Code
purged it), the session cannot be resumed; when towit has archived its messages the
error says so and points at `towit restore` and `towit show`.
"""

import argparse
import os
import shutil
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from towit_db import Database


def jsonl_path(conv):
    return os.path.join(conv['folder'], f"{conv['id']}.jsonl")


def archive_hint(conv):
    """Lines that point at the archive when it holds this session's messages, else ''."""
    if not conv.get('archived'):
        return ''
    count = conv.get('archived_message_count') or 0
    noun = 'message' if count == 1 else 'messages'
    return (f"\ntowit still has {count} archived {noun}. Start a new session from them with:\n"
            f"  towit restore {conv['id']}\n"
            f"or read them with:\n"
            f"  towit show {conv['id']} --role user")


def main():
    parser = argparse.ArgumentParser(
        description='Resume a cataloged Claude conversation.'
    )
    parser.add_argument('session_id', metavar='SESSION_ID',
                        help='Session ID to resume')
    parser.add_argument('--force', action='store_true',
                        help='Recreate missing working directory and resume')
    args = parser.parse_args()

    db = Database()
    db.validate()

    conv = db.get_show_header(args.session_id)
    if not conv:
        print(f"Error: session not found: {args.session_id}", file=sys.stderr)
        sys.exit(1)

    cwd = conv.get('cwd')
    transcript = jsonl_path(conv)
    if not os.path.isfile(transcript):
        # Checked before the directory: a purged transcript fails the same way whether or
        # not the directory is still there, and `claude --resume` would only say "not found".
        gone = f"  Directory:  {cwd}\n" if cwd and not os.path.isdir(cwd) else ''
        what = "working directory and transcript are both gone" if gone else "the Claude transcript is gone"
        print(
            f"Error: {what}.\n"
            f"{gone}"
            f"  Transcript: {transcript}\n"
            f"This session is no longer resumable.{archive_hint(conv)}",
            file=sys.stderr
        )
        sys.exit(1)

    # Resolved before any directory is created or entered, and made absolute, so a
    # relative PATH entry such as "." cannot pick up a `claude` from the archived directory.
    claude = shutil.which('claude')
    if claude is None:
        print("Error: the claude CLI was not found on PATH.", file=sys.stderr)
        sys.exit(1)
    claude = os.path.abspath(claude)

    if cwd and not os.path.isdir(cwd):
        if not args.force:
            print(
                f"Error: working directory no longer exists: {cwd}\n"
                f"\n"
                f"The transcript is intact. If the directory was renamed or moved,\n"
                f"cd there and run:\n"
                f"  claude --resume {args.session_id}\n"
                f"\n"
                f"To recreate the original directory and resume:\n"
                f"  towit resume --force {args.session_id}",
                file=sys.stderr
            )
            sys.exit(1)

        os.makedirs(cwd, exist_ok=True)
        print(f"Warning: recreated missing directory: {cwd}", file=sys.stderr)

    if cwd:
        os.chdir(cwd)

    os.execv(claude, ['claude', '--resume', args.session_id])


if __name__ == '__main__':
    main()

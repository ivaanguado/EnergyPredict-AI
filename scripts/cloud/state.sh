#!/usr/bin/env bash
# Encrypted worker state (SQLite) kept in the worker-state branch.
#
#   STATE_ENCRYPTION_KEY=... scripts/cloud/state.sh restore <database>
#   STATE_ENCRYPTION_KEY=... scripts/cloud/state.sh save <database>
#
# restore: first run (branch absent) leaves <database> untouched; any other
#          failure (remote unreachable, wrong key, corrupt file, failed
#          integrity check) exits non-zero without writing <database>.
# save:    refuses a database that fails PRAGMA integrity_check, encrypts it
#          (AES-256, SHA-512 S2K), verifies that it decrypts back to the same
#          bytes and pushes it as a single orphan commit.
# Uses a private, temporary GNUPGHOME. The key is read from the environment
# and passed to gpg through a file descriptor, never as an argument.
set -euo pipefail

here="$(cd "$(dirname "$0")" && pwd)"
# shellcheck source=scripts/cloud/lib.sh
. "$here/lib.sh"

usage() { echo "usage: $0 restore|save <database>" >&2; exit 64; }
[ $# -eq 2 ] || usage
command="$1"
database="$2"

key="${STATE_ENCRYPTION_KEY:-}"
if [ "${#key}" -lt 32 ]; then
  echo "STATE_ENCRYPTION_KEY is missing or shorter than 32 characters." >&2
  exit 1
fi

python_bin="${PYTHON:-python}"
work="$(mktemp -d)"
export GNUPGHOME="$work/gnupg"
mkdir -p "$GNUPGHOME"
chmod 700 "$GNUPGHOME" 2> /dev/null || true
cleanup() {
  gpgconf --kill gpg-agent > /dev/null 2>&1 || true
  rm -rf "$work"
}
trap cleanup EXIT

gpg_base=(--batch --yes --quiet --no-tty --pinentry-mode loopback --passphrase-fd 3)

check_database() {
  "$python_bin" - "$1" << 'PY'
import sqlite3, sys
connection = sqlite3.connect(f"file:{sys.argv[1]}?mode=ro", uri=True)
try:
    result = connection.execute("PRAGMA integrity_check").fetchone()[0]
    tables = {row[0] for row in connection.execute(
        "SELECT name FROM sqlite_master WHERE type = 'table'")}
finally:
    connection.close()
missing = {"predictions", "recent_history", "service_status"} - tables
if result != "ok" or missing:
    sys.exit(f"Invalid state database: {result}; missing tables: {sorted(missing)}")
PY
}

restore() {
  local rc=0
  git_remote ls-remote --exit-code --heads origin "$STATE_BRANCH" > /dev/null || rc=$?
  case "$rc" in
    0) ;;
    2) echo "No previous state: first run."; return 0 ;;
    *) echo "Cannot query $STATE_BRANCH (git exit $rc); not starting empty." >&2; exit 1 ;;
  esac

  git_remote fetch --quiet --depth=1 origin "$STATE_BRANCH"
  git show "FETCH_HEAD:$STATE_FILE" > "$work/$STATE_FILE"
  gpg "${gpg_base[@]}" --decrypt --output "$work/restored.db" \
    "$work/$STATE_FILE" 3<<< "$key"
  check_database "$work/restored.db"

  mkdir -p "$(dirname "$database")"
  mv -f "$work/restored.db" "$database"
  echo "State restored."
}

save() {
  [ -f "$database" ] || { echo "Missing database: $database" >&2; exit 1; }
  check_database "$database"

  mkdir -p "$work/state"
  gpg "${gpg_base[@]}" --symmetric --cipher-algo AES256 \
    --s2k-mode 3 --s2k-digest-algo SHA512 --s2k-count 65011712 \
    --output "$work/state/$STATE_FILE" "$database" 3<<< "$key"

  gpg "${gpg_base[@]}" --decrypt --output "$work/verify.db" \
    "$work/state/$STATE_FILE" 3<<< "$key"
  cmp -s "$database" "$work/verify.db" || { echo "Encryption check failed." >&2; exit 1; }
  rm -f "$work/verify.db"

  bash "$here/push_snapshot.sh" "$STATE_BRANCH" "$work/state" \
    "Worker state $(date -u +%Y-%m-%dT%H:%MZ)"
}

case "$command" in
  restore) restore ;;
  save) save ;;
  *) usage ;;
esac

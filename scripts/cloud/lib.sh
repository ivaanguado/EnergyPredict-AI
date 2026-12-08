# Shared helpers for scripts/cloud/*.sh (sourced, not executed).

# Branches the cloud scripts may write to.
STATE_BRANCH="worker-state"
PUBLICATION_BRANCH="published-data"
STATE_FILE="state.db.gpg"

# Git command for the remote. With GITHUB_TOKEN set (GitHub Actions), the
# token goes through environment-based git config: it is not stored in
# .git/config (checkout runs with persist-credentials: false) and does not
# appear in process arguments.
git_remote() {
  if [ -n "${GITHUB_TOKEN:-}" ]; then
    local basic
    basic="$(printf 'x-access-token:%s' "$GITHUB_TOKEN" | base64 | tr -d '\n')"
    if [ -n "${GITHUB_ACTIONS:-}" ]; then echo "::add-mask::$basic"; fi
    GIT_CONFIG_COUNT=1 \
      GIT_CONFIG_KEY_0="http.https://github.com/.extraheader" \
      GIT_CONFIG_VALUE_0="AUTHORIZATION: basic $basic" \
      git "$@"
  else
    git "$@"
  fi
}

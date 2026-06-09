#!/usr/bin/env bash
set -euo pipefail

: "${TARGET_REPO:?TARGET_REPO is required, e.g. owner/repo}"
: "${BASE_BRANCH:=main}"
: "${BOT_BRANCH:=bitbot/pin-modular-lockfiles}"
: "${PACKAGES:=mojo max}"
: "${UPDATE_COMMAND:=pixi update $PACKAGES --no-install}"
: "${TEST_COMMAND:=}"
: "${GH_TOKEN:?GH_TOKEN is required}"

BOT_NAME="${BOT_NAME:-bitbotbyte}"
BOT_EMAIL="${BOT_EMAIL:-bitbotbyte@users.noreply.github.com}"

WORKDIR="$(mktemp -d)"
TARGET_DIR="$WORKDIR/target"

cleanup() {
  rm -rf "$WORKDIR"
}
trap cleanup EXIT

echo "Target repo:    $TARGET_REPO"
echo "Base branch:    $BASE_BRANCH"
echo "Bot branch:     $BOT_BRANCH"
echo "Packages:       $PACKAGES"
echo "Update command: $UPDATE_COMMAND"

echo "Cloning target repo..."
git clone "https://x-access-token:${GH_TOKEN}@github.com/${TARGET_REPO}.git" "$TARGET_DIR"

cd "$TARGET_DIR"

git config user.name "$BOT_NAME"
git config user.email "$BOT_EMAIL"

echo "Checking out base branch..."
git fetch origin "$BASE_BRANCH"
git checkout "$BASE_BRANCH"
git reset --hard "origin/$BASE_BRANCH"

if [[ ! -f pixi.toml ]]; then
  echo "error: no pixi.toml found in $TARGET_REPO"
  exit 1
fi

if [[ ! -f pixi.lock ]]; then
  echo "No pixi.lock found. Creating one with pixi install..."
  pixi install
fi

OLD_LOCK="/tmp/old-pixi.lock"
VERSION_TABLE="/tmp/version-table.md"
PR_BODY="/tmp/pr-body.md"

git show HEAD:pixi.lock > "$OLD_LOCK"

echo "Old versions:"
python "$GITHUB_WORKSPACE/scripts/lock_versions.py" "$OLD_LOCK" $PACKAGES || true

echo "Running update command..."
bash -lc "$UPDATE_COMMAND"

if git diff --quiet -- pixi.toml pixi.lock; then
  echo "No update available."
  exit 0
fi

echo "New versions:"
python "$GITHUB_WORKSPACE/scripts/lock_versions.py" pixi.lock $PACKAGES || true

TITLE="$(
  python "$GITHUB_WORKSPACE/scripts/lock_versions.py" \
    --title "$OLD_LOCK" pixi.lock $PACKAGES
)"

python "$GITHUB_WORKSPACE/scripts/lock_versions.py" \
  --markdown "$OLD_LOCK" pixi.lock $PACKAGES > "$VERSION_TABLE"

TEST_RESULT="Skipped"

if [[ -n "$TEST_COMMAND" ]]; then
  echo "Running test command: $TEST_COMMAND"

  if bash -lc "$TEST_COMMAND"; then
    TEST_RESULT="Passed"
  else
    TEST_RESULT="Failed"
  fi
fi

cat > "$PR_BODY" <<EOF
Automated Pixi lockfile update for the Modular stack.

$(cat "$VERSION_TABLE")
EOF

if [[ "$TEST_RESULT" == "Failed" ]]; then
  cat >> "$PR_BODY" <<EOF

## Update check failed

A test command was configured and failed while preparing this update.

\`\`\`bash
$TEST_COMMAND
\`\`\`

The PR was still opened so the normal repository CI can report the full failure.
EOF
fi

echo "PR title:"
echo "$TITLE"

echo "PR body:"
cat "$PR_BODY"

echo "Committing update..."
git checkout -B "$BOT_BRANCH"

git add pixi.toml pixi.lock

if git diff --cached --quiet; then
  echo "No staged changes after update."
  exit 0
fi

git commit -m "$TITLE"

echo "Pushing branch..."
git push --force origin "$BOT_BRANCH"

echo "Checking for existing PR..."
EXISTING_PR="$(
  gh pr list \
    --repo "$TARGET_REPO" \
    --head "$BOT_BRANCH" \
    --base "$BASE_BRANCH" \
    --json number \
    --jq '.[0].number // empty'
)"

if [[ -n "$EXISTING_PR" ]]; then
  echo "Updating existing PR #$EXISTING_PR"

  gh pr edit "$EXISTING_PR" \
    --repo "$TARGET_REPO" \
    --title "$TITLE" \
    --body-file "$PR_BODY"
else
  echo "Creating new PR"

  gh pr create \
    --repo "$TARGET_REPO" \
    --base "$BASE_BRANCH" \
    --head "$BOT_BRANCH" \
    --title "$TITLE" \
    --body-file "$PR_BODY"
fi

if [[ "$TEST_RESULT" == "Failed" ]]; then
  echo "Tests failed. PR was still opened/updated so the failure is visible."
  exit 1
fi

#!/usr/bin/env bash
set -euo pipefail

COMMANDS=()
WORKING_DIR="$(pwd)"

while [ $# -gt 0 ]; do
  case "$1" in
    --cmd|--command) COMMANDS+=("$2"); shift 2 ;;
    --cwd) WORKING_DIR="$2"; shift 2 ;;
    -h|--help)
      echo "Usage: $0 --cmd \"<command>\" [--cmd \"<command>\" ...] [--cwd PATH]"
      exit 0
      ;;
    *) echo "Unknown argument: $1" >&2; exit 1 ;;
  esac
done

if [ "${#COMMANDS[@]}" -eq 0 ]; then
  echo "Error: at least one --cmd argument is required." >&2
  exit 1
fi

echo "=== SelfStack Verification Gate ==="
echo "WorkingDir: $WORKING_DIR"
cd "$WORKING_DIR"

SUMMARY=()

# 1. Run commands sequentially
for cmd_text in "${COMMANDS[@]}"; do
  printf '\n[RUN] %s\n' "$cmd_text"
  if bash -lc "$cmd_text"; then
    printf '[PASS] Exit 0: %s\n' "$cmd_text"
    SUMMARY+=("  - \`${cmd_text}\` -> PASS (exit 0)")
  else
    code=$?
    printf '[FAIL] Exit %d: %s\n' "$code" "$cmd_text" >&2
    printf '\nVERIFICATION GATE FAILED.\n' >&2
    exit "$code"
  fi
done

# 2. Quick secret-pattern scan on tracked/modified files (fallback: working dir)
p1='sk-''[A-Za-z0-9]{16,}'
p2='ghp_''[A-Za-z0-9]{16,}'
p3='AI''za[0-9A-Za-z_-]{20,}'
p4='AK''IA[0-9A-Z]{16}'
p5='-----BEGIN ''(RSA |EC |OPENSSH |PRIVATE )?KEY'
secret_pattern="(${p1}|${p2}|${p3}|${p4}|${p5})"

hits=""
if git rev-parse --is-inside-work-tree >/dev/null 2>&1; then
  count="$(git ls-files --cached --others --exclude-standard | wc -l | tr -d ' ')"
  hits="$(git ls-files --cached --others --exclude-standard -z | xargs -0 -r grep -lE "$secret_pattern" 2>/dev/null || true)"
  scan_label="secret scan (${count} git files)"
else
  count="$(find . -type f -not -path '*/.git/*' | wc -l | tr -d ' ')"
  hits="$(grep -rlE --exclude-dir=.git "$secret_pattern" . 2>/dev/null || true)"
  scan_label="secret scan (${count} files)"
fi

if [ -n "$hits" ]; then
  printf '\n[FAIL] Secret scan matched:\n%s\n' "$hits" >&2
  printf 'VERIFICATION GATE FAILED.\n' >&2
  exit 1
fi
printf '\n[PASS] %s — 0 matches\n' "$scan_label"
SUMMARY+=("  - \`${scan_label}\` -> PASS (exit 0)")

# 3. Print SESSION.md-ready PASS summary block
ts="$(date -u '+%Y-%m-%d %H:%M UTC')"
printf '\n--- Paste into .ai/SESSION.md ---\n'
printf -- '- **Verified:** %s\n' "$ts"
printf -- '- **Outcome:** PASS (%d checks)\n' "${#SUMMARY[@]}"
for line in "${SUMMARY[@]}"; do
  printf '%s\n' "$line"
done
printf '---------------------------------\n'

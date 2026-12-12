#!/usr/bin/env bash
set -euo pipefail
# Windows/MSYS uses different quote rules from native Python. Recover the exact
# prevalidated argument vector without parsing a command string.
if [[ $# == 1 && $1 == --run-prepared && -n ${AGCM_ARGV_FILE:-} ]]; then
  prepared=()
  while IFS= read -r -d '' value; do prepared+=("$value"); done < "$AGCM_ARGV_FILE"
  exec "${prepared[@]}"
fi
target='' prompt='' prompt_file='' resume='' mode=write effort=medium model='' in_place=0 sandbox='' speed=inherit
dispatch_id='' dispatch_supplied=0 codex=''
while (($#)); do
  case "$1" in
    --target-path) target=${2?}; shift 2;; --prompt) prompt=${2:?}; shift 2;;
    --prompt-file) prompt_file=${2:?}; shift 2;; --resume) resume=${2:?}; shift 2;;
    --mode) mode=${2:?}; shift 2;; --effort) effort=${2:?}; shift 2;;
    --model) model=${2?}; shift 2;; --in-place) in_place=1; shift;;
    --speed) speed=${2:?}; shift 2;;
    --codex-path) codex=${2:?}; shift 2;;
    --sandbox) sandbox=${2?}; shift 2;;
    --dispatch-id) dispatch_id=${2?}; dispatch_supplied=1; shift 2;;
    *) printf 'Unknown argument: %s\n' "$1" >&2; exit 2;;
  esac
done
case "$mode" in read-only|write) ;; *) exit 2;; esac
case "$effort" in low|medium|high|xhigh|max|ultra|persistent) ;; *) exit 2;; esac
case "$speed" in inherit|fast|standard) ;; *) printf 'Invalid Codex speed: %s\n' "$speed" >&2; exit 2;; esac
case "$sandbox" in
  '') sandbox=read-only
      if [[ "$mode" == write ]]; then
        sandbox=${ANTIGRAVITY_MONITOR_WRITE_SANDBOX-full-access}
        case "$sandbox" in
          workspace-write|full-access) ;;
          *) printf 'ANTIGRAVITY_MONITOR_WRITE_SANDBOX must be workspace-write or full-access\n' >&2; exit 2;;
        esac
      fi;;
  read-only|workspace-write|full-access) ;;
  *) printf 'Sandbox must be read-only, workspace-write, or full-access\n' >&2; exit 2;;
esac
if [[ "$mode" == read-only && "$sandbox" != read-only ]]; then
  printf 'Read-only mode requires the read-only sandbox\n' >&2
  exit 2
fi
if [[ -n "$prompt_file" ]]; then prompt=$(cat "$prompt_file"); fi
[[ -n "$prompt" ]] || { printf 'Prompt is required\n' >&2; exit 2; }
if [[ -z "$codex" ]]; then codex=$(command -v codex || true); fi
if [[ -z "$codex" ]]; then for p in "$HOME/.local/bin/codex" "$HOME/.npm-global/bin/codex" /usr/local/bin/codex /opt/homebrew/bin/codex; do if [[ -x "$p" ]]; then codex=$p; break; fi; done; fi
[[ -n "$codex" ]] || { printf 'codex not found\n' >&2; exit 2; }
python=${ANTIGRAVITY_MONITOR_PYTHON:-$(command -v python3 || command -v python || true)}
[[ -n "$python" ]] || { printf 'Python 3 is required to record dispatches\n' >&2; exit 2; }
if ((dispatch_supplied)); then
  printf '%s' "$dispatch_id" | "$python" -c 'import sys, unicodedata
value = sys.stdin.buffer.read().decode("utf-8")
if not value or len(value) > 128 or any(c.isspace() or unicodedata.category(c) == "Cc" for c in value):
    sys.exit("Invalid dispatch ID")'
else
  dispatch_id=$("$python" -c 'import uuid; print(uuid.uuid4())')
fi
scratch_task=0
if [[ -z "$target" ]]; then scratch_task=1; fi
if [[ -d "$target" ]]; then
  target=$(CDPATH= cd -- "$target" && pwd -P)
else
  scratch_root=${ANTIGRAVITY_SCRATCH_DIR:-$HOME/.gemini/antigravity/scratch}
  target=$("$python" -c '
from datetime import datetime
from pathlib import Path
import sys, uuid

scratch = Path(sys.argv[1]).resolve()
requested = sys.argv[2]
target = (Path(requested) if requested else scratch / "codex-tasks").resolve()
if not target.is_relative_to(scratch):
    sys.exit("Target directory is required")
if not requested:
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    target /= f"task-{stamp}-{uuid.uuid4().hex[:8]}"
try:
    target.mkdir(parents=True, exist_ok=bool(requested))
except (FileExistsError, NotADirectoryError):
    sys.exit("Target directory is required")
print(target.as_posix())
' "$scratch_root" "$target")
fi
export CODEX_HOME="${CODEX_HOME:-$HOME/.codex}"
mkdir -p "$CODEX_HOME"
is_git=0
if (( ! scratch_task )); then
  root=$(git -C "$target" rev-parse --show-toplevel 2>/dev/null || true)
  if [[ -n "$root" ]]; then
    is_git=1
    if (( ! in_place )); then target=$root; fi
  fi
fi
if [[ -n ${MSYSTEM:-} ]]; then
  # Pass the same drive-qualified path to native Python and Codex on Git Bash.
  target=$(cygpath -am -- "$target")
fi
args=(exec)
if [[ -z "$resume" ]] || (( in_place )); then args+=(-C "$target"); fi
if [[ "$sandbox" == full-access ]]; then args+=(--dangerously-bypass-approvals-and-sandbox); else args+=(-s "$sandbox"); fi
args+=(-c "model_reasoning_effort=\"$effort\"")
if (( ! is_git )); then args+=(--skip-git-repo-check); fi
case "$speed" in
  fast) args+=(-c 'service_tier=fast');;
  standard) args+=(-c 'service_tier=default');;
esac
if (( is_git && ! in_place )) && [[ "$mode" == write && -z "$resume" ]]; then args+=(--worktree); fi
if [[ -n "$model" ]]; then args+=(-m "$model"); fi
if [[ -n "$resume" ]]; then args+=(resume "$resume"); fi
args+=(--json -)
script_dir=$(CDPATH= cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
# Dispatch/session IDs are opaque even if they start with a slash on Git Bash.
export MSYS2_ENV_CONV_EXCL="${MSYS2_ENV_CONV_EXCL:-};AGCM_DISPATCH_ID;AGCM_SESSION_ID;AGCM_MODEL"
export AGCM_DISPATCH_ID="$dispatch_id" AGCM_SESSION_ID="$resume" AGCM_TARGET_ROOT="$target"
export AGCM_MODE="$mode" AGCM_SANDBOX="$sandbox" AGCM_MODEL="$model" AGCM_EFFORT="$effort" AGCM_CODEX_SPEED="$speed"
exec "$python" "$script_dir/supervise_codex.py" "$BASH" "$codex" "${args[@]}" < <(printf '%s' "$prompt")

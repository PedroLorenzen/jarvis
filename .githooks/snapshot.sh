#!/bin/sh

# Sourced by the hooks. Only disposable indexes are used for materialization.
snapshot_error() {
    echo "ERROR: $*" >&2
    exit 1
}

snapshot_cleanup() {
    snapshot_status=$?
    trap - 0
    if ! rm -rf -- "$snapshot_root"; then
        echo "ERROR: Snapshot cleanup failed: $snapshot_root" >&2
        [ "$snapshot_status" -ne 0 ] || snapshot_status=1
    fi
    exit "$snapshot_status"
}

snapshot_init() {
    umask 077
    snapshot_root=$(mktemp -d "${TMPDIR:-/tmp}/jarvis-security.XXXXXX") ||
        snapshot_error "Cannot create snapshot directory."
    trap snapshot_cleanup 0
    trap 'exit 129' HUP
    trap 'exit 130' INT
    trap 'exit 143' TERM
    snapshot_root=$(cd "$snapshot_root" && pwd -P)
    snapshot_git_dir=$(git rev-parse --absolute-git-dir)
}

snapshot_staged() {
    snapshot_tree="$snapshot_root/staged"
    snapshot_source_index=$(git rev-parse --git-path index)
    # Copy first: even sparse/split index expansion must never touch the original.
    if [ -f "$snapshot_source_index" ]; then
        cp -- "$snapshot_source_index" "$snapshot_root/staged.index" ||
            snapshot_error "Cannot copy active Git index."
    fi
    (
        export GIT_INDEX_FILE="$snapshot_root/staged.index"
        if [ ! -f "$GIT_INDEX_FILE" ]; then
            git read-tree --empty || snapshot_error "Cannot create empty snapshot index."
        fi
        snapshot_materialize
    )
}

snapshot_commit() {
    snapshot_tree="$snapshot_root/$1"
    (
        export GIT_INDEX_FILE="$snapshot_root/$1.index"
        git read-tree "$1" || snapshot_error "Cannot read pushed commit tree."
        snapshot_materialize
    )
}

snapshot_materialize() {
    export GIT_OPTIONAL_LOCKS=0
    mkdir -- "$snapshot_tree" || snapshot_error "Cannot create snapshot tree."
    git ls-files --stage >"$snapshot_root/entries" || snapshot_error "Cannot inspect snapshot index."
    # Reject gitlinks, symlinks, unmerged entries and sparse directory entries.
    if LC_ALL=C grep -Ev '^(100644|100755) [0-9a-f]+ 0	' "$snapshot_root/entries"; then
        snapshot_error "Unsupported index entries (symlinks, submodules or unresolved entries)."
    else
        [ "$?" -eq 1 ] || snapshot_error "Cannot validate snapshot entries."
    fi
    # Git's quoted line protocol is decoded by check-attr and hash-object;
    # filenames never become shell words. Unsupported filesystem names block.
    git ls-files >"$snapshot_root/paths" || snapshot_error "Cannot list snapshot paths."
    git check-attr --cached --stdin filter ident working-tree-encoding <"$snapshot_root/paths" \
        >"$snapshot_root/attributes" || snapshot_error "Cannot inspect checkout attributes."
    if LC_ALL=C grep -Ev ': (filter|ident|working-tree-encoding): (unspecified|unset)$' "$snapshot_root/attributes"; then
        snapshot_error "Content-changing checkout attributes are unsupported."
    else
        [ "$?" -eq 1 ] || snapshot_error "Cannot validate checkout attributes."
    fi
    git -c core.autocrlf=false -c core.eol=lf --work-tree="$snapshot_tree" \
        checkout-index --all --ignore-skip-worktree-bits --prefix="$snapshot_tree/" ||
        snapshot_error "Snapshot materialization failed."
    # Also detect newline conversions, missing files and incomplete checkouts.
    awk '{print $2}' "$snapshot_root/entries" >"$snapshot_root/expected"
    (
        cd "$snapshot_tree"
        git --git-dir="$snapshot_git_dir" hash-object --no-filters --stdin-paths \
            <"$snapshot_root/paths" >"$snapshot_root/actual"
    ) || snapshot_error "Cannot verify snapshot contents."
    cmp -s "$snapshot_root/expected" "$snapshot_root/actual" ||
        snapshot_error "Snapshot differs from Git blobs (checkout conversion or missing content)."
}

# Git review inputs

Load this reference only for a confirmed Git target. The shared input and spec
rules remain in [REVIEW-INPUTS.md](REVIEW-INPUTS.md).

For a committed range, use the upstream fixed-point and commit-list steps with an
explicit `git diff <fixed-point>...HEAD` three-dot diff (excluding uncommitted work
in a dirty worktree). For an explicitly requested staged or working-tree review,
pin that scope (including complete added/untracked file content) and the requested
base instead. Do not silently replace uncommitted scope with HEAD or invent a
missing base.

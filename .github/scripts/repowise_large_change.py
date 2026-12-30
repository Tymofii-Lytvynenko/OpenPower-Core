"""Evaluate an oversized Repowise change in its own tool environment.

Repowise 0.64 limits two-sided analysis to 300 files. Keep the entire
comparison together for cross-file findings. Only increase capacity in this
worker. Use the CLI's merge base, rules, diff-risk and verdict thresholds.
"""

from pathlib import Path

from repowise.cli.ci import ci_revspec
from repowise.core.analysis.change_health import service
from repowise.core.analysis.change_health.check import run_health_check
from repowise.core.analysis.change_health.sources import (
    FileChange,
    GitRevisionSource,
    RevisionPair,
    untracked_diffs,
)


class LiveChange(GitRevisionSource):
    """Include local fixes and new files in the same merge-base comparison."""

    def resolve(self, revspec: str | None) -> RevisionPair:
        pair = super().resolve(revspec)
        if pair.head_sha != self.commit_sha("HEAD"):
            raise ValueError("Expected the current checkout as review head")
        changes = self._changes(["diff", "-M50%", pair.base_sha])
        for path, diff in untracked_diffs(self.repo_path).items():
            changes.append(
                FileChange(head_path=path, base_path=None, status="added", diff=diff)
            )
        return RevisionPair(pair.base_ref, "WORKTREE", pair.base_sha, "", True, changes)


def main() -> int:
    root = str(Path.cwd())
    ref = ci_revspec(root, None)
    source = LiveChange(root)
    count = len(source.resolve(ref).changes)
    service.MAX_CHANGED_FILES = max(service.MAX_CHANGED_FILES, count)
    print(f"Repowise {ref} including working tree, {count} files", flush=True)
    check = run_health_check(root, ref, source=source)
    for finding in check.result.findings:
        print(finding)
    print(check.result.verdict)
    return 0 if check.result.passed else 1


if __name__ == "__main__":
    raise SystemExit(main())

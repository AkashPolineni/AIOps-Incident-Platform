"""Git/Deployment Investigator — real `git log` against the configured repo."""
from __future__ import annotations

import subprocess

from app.config import settings
from app.graph.investigators.scope import scope_note
from app.graph.state import IncidentState


def get_recent_commits(repo_path: str, window_minutes: int) -> list[str]:
    try:
        result = subprocess.run(
            [
                "git", "-C", repo_path, "log",
                f"--since={window_minutes}.minutes.ago",
                "--pretty=format:%h %ad %an: %s",
                "--date=format:%Y-%m-%d %H:%M",
            ],
            capture_output=True, text=True, timeout=15, check=True,
        )
    except (subprocess.CalledProcessError, FileNotFoundError, subprocess.TimeoutExpired) as e:
        detail = (getattr(e, "stderr", None) or str(e)).strip()  # stderr has git's own explanation
        raise RuntimeError(f"git log failed: {detail}") from e

    return [line for line in result.stdout.splitlines() if line.strip()]


def git_agent(state: IncidentState) -> dict:
    window = state["time_window_minutes"]
    try:
        commits = get_recent_commits(settings.git_repo_path, window)
    except RuntimeError as e:
        return {"findings": [{"agent": "git", "summary": "", "raw_data": "", "error": str(e)}]}

    summary = (
        f"No commits in the last {window} minutes in the configured repository."
        if not commits
        else f"{len(commits)} commit(s) in the last {window} minutes — worth checking as a possible cause."
    )
    summary += scope_note(state["service"], "the configured repository (GIT_REPO_PATH)")
    return {
        "findings": [{"agent": "git", "summary": summary, "raw_data": "\n".join(commits), "error": None}]
    }

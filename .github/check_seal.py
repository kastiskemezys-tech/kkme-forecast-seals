"""Is tomorrow's seal in the public hash repository? (package T47, part 2; also used by
the VPS watchdog, part 1, so both sides mean the same thing by "tomorrow's seal").

Standard library only: the operator copies this file to `.github/check_seal.py` in the
hash repository, where `check-seal.yml` runs it at 08:30 UTC from a full checkout.

    delivery day d = (UTC date of now) + 1        the batch issued and sealed today
    path           = YYYY/MM/DD/seal.json of d    seal.public_path(d, "seal.json")

Tomorrow's seal exists when that file is there, is JSON, names `delivery_day` d, lists at
least one leaf and carries a 64-hex fingerprint (the shape seal.seal pushes), and (repository
check only) the commit that added it has a committer time before 08:30:00 UTC on d − 1 (the
seal deadline; the VPS sets the committer time to the seal's own instant). Anything else
fails: exit 1 and one line saying why, so the scheduled run fails and GitHub notifies.

    python3 .github/check_seal.py [--repo .] [--day YYYY-MM-DD] [--now ISO-8601]
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path

SEAL_DEADLINE_UTC = time(8, 30)
_HEX64 = re.compile(r"[0-9a-f]{64}")


def utc(now: datetime) -> datetime:
    if not isinstance(now, datetime) or now.utcoffset() is None:
        raise ValueError("now must be a timezone-aware datetime")
    return now.astimezone(timezone.utc)


def delivery_day(now: datetime) -> date:
    """Tomorrow, in UTC: the batch whose seal is due today."""
    return utc(now).date() + timedelta(days=1)


def seal_relpath(d: date) -> str:
    return f"{d:%Y/%m/%d}/seal.json"


def deadline(d: date) -> datetime:
    """08:30:00 UTC on the issue day d − 1."""
    return datetime.combine(d - timedelta(days=1), SEAL_DEADLINE_UTC, tzinfo=timezone.utc)


def seal_problem(body: bytes | None, d: date) -> str | None:
    """None if `body` is a seal of delivery day d, else why not."""
    if body is None:
        return "absent"
    try:
        obj = json.loads(bytes(body).decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        return "not_json"
    if not isinstance(obj, dict) or obj.get("delivery_day") != d.isoformat():
        return "wrong_day"
    if not isinstance(obj.get("leaves"), list) or not obj["leaves"]:
        return "no_leaves"
    if not isinstance(obj.get("fingerprint"), str) or not _HEX64.fullmatch(obj["fingerprint"]):
        return "bad_fingerprint"
    return None


def committed_at(repo: Path, rel: str) -> datetime | None:
    """Committer time of the commit that added `rel` (None if git cannot say)."""
    r = subprocess.run(["git", "log", "--diff-filter=A", "--format=%cI", "--", rel], cwd=repo,
                       capture_output=True, text=True)
    lines = r.stdout.split()
    if r.returncode != 0 or not lines:
        return None
    return utc(datetime.fromisoformat(lines[-1].replace("Z", "+00:00")))


def check(repo, *, now: datetime, day: date | None = None, commit_time=committed_at) -> tuple[bool, str]:
    """(passed, one line). `day` overrides the delivery day (manual runs)."""
    repo = Path(repo)
    d = day or delivery_day(now)
    rel = seal_relpath(d)
    p = repo / rel
    problem = seal_problem(p.read_bytes() if p.is_file() else None, d)
    if problem:
        return False, f"FAIL {d.isoformat()} seal {problem}: {rel}"
    t = commit_time(repo, rel)
    if t is None:
        return False, f"FAIL {d.isoformat()} seal commit time unreadable: {rel}"
    if t >= deadline(d):
        return False, f"FAIL {d.isoformat()} seal committed {t:%Y-%m-%dT%H:%M:%SZ}, deadline {deadline(d):%H:%M} UTC"
    return True, f"OK {d.isoformat()} seal committed {t:%Y-%m-%dT%H:%M:%SZ}: {rel}"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Fail unless tomorrow's seal is in this repository.")
    ap.add_argument("--repo", default=".")
    ap.add_argument("--day", help="delivery day to check (default: UTC today + 1)")
    ap.add_argument("--now", help="tests only: the instant of the check (ISO 8601 with a zone)")
    a = ap.parse_args(argv)
    try:
        now = utc(datetime.fromisoformat(a.now.replace("Z", "+00:00"))) if a.now else datetime.now(timezone.utc)
        day = date.fromisoformat(a.day) if a.day else None
    except ValueError as e:
        print(f"FAIL bad argument: {e}")
        return 1
    ok, line = check(a.repo, now=now, day=day)
    print(line)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())

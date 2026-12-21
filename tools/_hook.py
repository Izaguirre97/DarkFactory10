"""Git hooks of the factory (installed by install-hooks).

A refusal exits with code 10 and a message that starts with "refused:". Any failure of the hook
itself (an exception, a missing helper) lets the commit pass and prints WARN: the hook never stops
a run because of its own fault."""
import os, re, subprocess, sys

REFUSE = 10


def refuse(msg):
    sys.stderr.write(msg.rstrip() + "\n")
    sys.exit(REFUSE)


def run(*args):
    p = subprocess.run(["git", *args], capture_output=True, text=True, errors="replace")
    return p.returncode, p.stdout


def index_stage(n):
    """{path: blob} of the index under stage-n/ outside its tests folder."""
    rc, o = run("-c", "core.quotepath=off", "ls-files", "-s", "--", f"stage-{n}")
    if rc:
        raise RuntimeError("index unreadable")
    rows = (l.split("\t", 1) for l in o.splitlines() if "\t" in l)
    return {p: meta.split()[1] for meta, p in rows if not p.startswith(f"stage-{n}/tests/")}


def rev_stage(rev, n):
    rc, o = run("-c", "core.quotepath=off", "ls-tree", "-r", rev, "--", f"stage-{n}")
    if rc:
        return None
    rows = (l.split("\t", 1) for l in o.splitlines() if "\t" in l)
    return {p: meta.split()[2] for meta, p in rows if not p.startswith(f"stage-{n}/tests/")}


def define_before_code(files):
    """'Define before code': a builder commit that touches stage-N/ outside tests/ needs the line
    'Defined: stage N' in plan/stage-N.md (in HEAD or in this same commit). Admitted by content without it:
    the stage copy (every file equals HEAD:stage-(N-1)/) and a return to a committed state of the stage.
    Returns the refusal text, or None."""
    stages = sorted({int(m.group(1)) for f in files for m in [re.match(r"^stage-(\d+)/(?!tests/)", f)] if m})
    for n in stages:
        rc, plan = run("show", f":plan/stage-{n}.md")  # the index: HEAD plus what this commit stages
        if rc == 0 and re.search(rf"^Defined: stage {n}\b", plan, re.M):
            continue
        idx = index_stage(n)
        prev = rev_stage("HEAD", n - 1) if n > 1 else None
        if idx and prev and all(prev.get(f"stage-{n-1}/" + p[len(f"stage-{n}/"):]) == b for p, b in idx.items()):
            continue  # the copy of the previous stage: nothing new yet
        rc, revs = run("rev-list", "-n", "60", "HEAD", "--", f"stage-{n}")
        if rc == 0 and any(rev_stage(r, n) == idx for r in revs.split()):
            continue  # back to a state of this stage that is already in history (restore)
        return (f"refused: stage {n} is not defined yet (no 'Defined: stage {n}' line in plan/stage-{n}.md).\n"
                f"next: dfdefine plan {n}; dfgate 1 {n} --wait 100 --record; commit plan/stage-{n}.md; then commit "
                f"the product. An unchanged copy of the previous stage passes without it.")
    return None


def main():
    sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
    from _dflib import SEATS, WORK_KINDS, COMMIT_HEADER, STAGE_DIR, owner_ok, closed_stages
    seat = os.environ.get("DF_SEAT", "")
    if sys.argv[1] == "pre-commit":
        if seat not in SEATS:
            refuse("refused: commit with dfcommit SEAT -m MESSAGE -- PATHS (no seat identity on this commit)")
        repo = run("rev-parse", "--show-toplevel")[1].strip()
        files = [f for f in run("diff", "--cached", "--name-only", "-z")[1].split("\0") if f]  # names as they are
        bad = [f for f in files if not owner_ok(seat, f)]
        if bad:
            refuse(f"refused: {seat} does not own {', '.join(bad)}")
        # a seat's session carries DF_SEAT itself, so only the identity dfcommit sets tells its commits apart
        if os.environ.get("GIT_COMMITTER_EMAIL") != f"{seat}@factory.local":
            refuse("refused: commit with dfcommit SEAT -m MESSAGE -- PATHS (a plain git commit carries no seat identity)")
        closed = closed_stages(repo, "HEAD")
        for f in files:
            m = STAGE_DIR.match(f)
            if m and int(m.group(1)) in closed:
                refuse(f"refused: stage {m.group(1)} is closed in STATUS.md ({f})")
        if seat == "builder":
            try:
                verdict = define_before_code(files)
            except Exception as e:  # the rule could not be evaluated: let the commit pass
                verdict = None
                sys.stderr.write(f"WARN define-before-code rule not evaluated ({type(e).__name__}: {str(e)[:120]}); commit allowed\n")
            if verdict:
                refuse(verdict)
            try:   # MODELO_V12 §11.55(b): no builder commit in the stage folder between a READY and its verdict
                import _dflib as L
                for n in sorted({int(m.group(1)) for f in files for m in [STAGE_DIR.match(f)] if m}):
                    r = L.ready_hold(repo, n)
                    if r and not L.restore_exempt(repo, n):   # the judge's answer to F6 (3): dfstage restore is exempt
                        why, nxt = L.ready_hold_text(n, r)
                        refuse(f"refused: {why}.\nnext: {nxt}")
            except SystemExit:
                raise
            except Exception as e:  # the rule could not be evaluated: let the commit pass
                sys.stderr.write(f"WARN READY hold not evaluated ({type(e).__name__}: {str(e)[:120]}); commit allowed\n")
    elif sys.argv[1] == "commit-msg":
        first = (open(sys.argv[2]).read().splitlines() or [""])[0].strip()
        kind = first.split(" ", 1)[0]
        if kind in WORK_KINDS and not COMMIT_HEADER.match(first):
            refuse(f"refused: '{first}' is not 'READY|STAGE|REPORT stage N' or 'VERDICT stage N rev FULLHASH PASS|BLOCK' or 'AUDIT stage N rev FULLHASH'")


if __name__ == "__main__":
    try:
        main()
    except SystemExit:
        raise
    except Exception as e:
        sys.stderr.write(f"WARN hook could not be evaluated ({type(e).__name__}: {str(e)[:120]}); commit allowed\n")
        sys.exit(0)

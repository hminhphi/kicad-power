"""Installs the skills of this repository for one or more coding agents by copying (or linking) each skill folder
into the folder the agent reads skills from.

    python install.py                          # every agent, user scope (all your projects)
    python install.py --agent codex opencode   # only these
    python install.py --project PATH           # into one project instead of your user folders
    python install.py --link                   # symlink instead of copy (edits here show up at once; may need
                                               # Developer Mode or an admin shell on Windows)
    python install.py --uninstall              # remove what this script installed

Where each agent reads skills (from their docs, 2026-11):

  agent        user scope                       project scope
  claude       ~/.claude/skills/                .claude/skills/       (or the plugin: see README)
  codex        ~/.agents/skills/                .agents/skills/
  opencode     ~/.config/opencode/skills/       .opencode/skills/     (also reads ~/.claude/skills, ~/.agents/skills)
  antigravity  ~/.gemini/config/skills/         .agents/skills/       (older IDE builds: ~/.gemini/antigravity/skills)

OpenCode also reads the Claude and .agents folders, so with --agent all it is served by those and gets no copy of
its own (one copy per skill, no duplicates). Any Python 3.8+ runs this script; the skills themselves need KiCad's
Python (see README).
"""
import argparse
import os
import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SKILLS = sorted(p for p in (HERE / "skills").iterdir() if (p / "SKILL.md").is_file())
HOME = Path.home()
USER = {
    "claude": HOME / ".claude" / "skills",
    "codex": HOME / ".agents" / "skills",
    "opencode": HOME / ".config" / "opencode" / "skills",
    "antigravity": HOME / ".gemini" / "config" / "skills",
}
PROJECT = {"claude": ".claude/skills", "codex": ".agents/skills", "opencode": ".opencode/skills", "antigravity": ".agents/skills"}
MARK = ".installed-by-kicad-power"

ap = argparse.ArgumentParser(description="Install the kicad-power skills for Claude Code, Codex, OpenCode, Antigravity")
ap.add_argument("--agent", nargs="+", default=["all"], choices=["all", *USER])
ap.add_argument("--project", help="install into this project folder instead of the user folders")
ap.add_argument("--link", action="store_true", help="symlink the skill folders instead of copying them")
ap.add_argument("--uninstall", action="store_true")
ap.add_argument("--dry-run", action="store_true")
a = ap.parse_args()

agents = list(USER) if "all" in a.agent else list(dict.fromkeys(a.agent))
if "all" in a.agent and not a.uninstall:
    agents.remove("opencode")  # reads ~/.claude/skills and ~/.agents/skills (or .claude / .agents in a project)
if a.project:
    root = Path(a.project).resolve()
    targets = {ag: root / PROJECT[ag] for ag in agents}
else:
    targets = dict((ag, USER[ag]) for ag in agents)
dests = {}
for ag, d in targets.items():
    dests.setdefault(d, []).append(ag)  # codex and antigravity share .agents/skills in a project

for d, ags in dests.items():
    for skill in SKILLS:
        dst = d / skill.name
        what = f"{'/'.join(ags):20} {dst}"
        if a.uninstall:
            if dst.is_symlink():
                a.dry_run or dst.unlink()
            elif (dst / MARK).exists():
                a.dry_run or shutil.rmtree(dst)
            else:
                print(f"skip   {what} (not installed by this script)")
                continue
            print(f"remove {what}")
            continue
        if dst.exists() or dst.is_symlink():
            if not (dst.is_symlink() or (dst / MARK).exists()):
                print(f"skip   {what} (a folder of that name exists and was not installed by this script)")
                continue
            if not a.dry_run:
                dst.unlink() if dst.is_symlink() else shutil.rmtree(dst)
        if not a.dry_run:
            d.mkdir(parents=True, exist_ok=True)
            if a.link:
                os.symlink(skill, dst, target_is_directory=True)
            else:
                shutil.copytree(skill, dst, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
                (dst / MARK).write_text(f"copied from {skill}\n", encoding="utf-8")
        print(f"{'link' if a.link else 'copy':6} {what}")
if not a.uninstall:
    print("restart the agent (or start a new session) if it does not list the skill")
sys.exit(0)

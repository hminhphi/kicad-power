# kicad-power

Agent skills for the power copper of KiCad boards. One skill so far:

**`pcb-current-check`**: will this copper carry the current? From the `.kicad_pcb` it takes each power net's copper
(filled zones, tracks, pads on F.Cu and B.Cu, with vias and plated holes joining the layers) and solves the DC current
flow for a load case you write down. Per net it reports:

- the voltage drop;
- the copper loss;
- the current per mm of copper width, and where it runs too high;
- a heat-map picture.

This is the DC IR-drop analysis that commercial PDN tools do, for two-layer boards, and it runs with KiCad's own
Python.

```
board sm3_hat.kicad_pcb, copper 2 oz (board stackup), 1.6 mm, grid 0.1 mm, zones refilled
case              I  drop mV  loss W  max A/mm   >3.7 A/mm    >7 A/mm  worst spot
RAIL_IN        30.0      8.4    0.25      13.5       3.1mm2      0.4mm2  B.Cu (144.0,138.7)
VSERVO_L       15.0      7.5    0.10       7.5       0.9mm2      0.0mm2  B.Cu (138.9,151.9)
GND            30.0     20.2    0.68      17.6      12.3mm2      0.8mm2  F.Cu (157.2,154.3)
```

It is written as an [Agent Skill](https://agentskills.io) (`SKILL.md` plus scripts), so the same folder works in
Claude Code, OpenAI Codex, OpenCode and Google Antigravity. The agent reads `SKILL.md` and then:

1. lists the power nets and their pads;
2. writes the load cases with you;
3. runs the check;
4. reads the pictures and reports.

## What it shows

Each net gets a map of current per mm of copper width, F.Cu on the left and B.Cu on the right, both seen from the
top. On the scale, grey means no current, blue and green are fine, yellow is "watch", red is the limit and magenta is
above it. These maps are from a 95 x 60 mm two-layer robot controller with 2 oz copper.

![GND current map](docs/map_GND.png)

It finds necks a design review misses. Here, a battery pour narrowed to 1.8 mm between two parts. Widening it to
4.5 mm brought the peak down from 19.2 to 8.7 A/mm:

![VBAT neck before and after](docs/current_vbat_neck.png)

It also compares two ways of doing the same job. A 30 A input on a 5.08 mm screw terminal crowded the current around
the terminal's pin. Stacked plated wire pads cut the drop from 15.1 to 8.4 mV and the loss from 0.45 to
0.25 W, and the copper above 3.7 A/mm from 29.5 to 3.1 mm²:

![RAIL_IN screw terminal vs wire pads](docs/current_rail_in.png)

These are computed values (DC, sheet resistance), not measurements.

## Requirements

- **KiCad** and its Python, which has `pcbnew`. Tested on KiCad 10.0.8 / Windows; KiCad 8 and 9 have the same API
  calls but are not tested.
  - Windows: `C:\Program Files\KiCad\<version>\bin\python.exe`
  - macOS: `/Applications/KiCad/KiCad.app/Contents/Frameworks/Python.framework/Versions/Current/bin/python3`
  - Linux: the system `python3` that can `import pcbnew`
- **PyMuPDF and numpy** in that Python. Install them with `"<KiCad python>" -m pip install pymupdf numpy`.

## Install

Clone the repository first; every agent below starts from it:

```
git clone https://github.com/hminhphi/kicad-power.git
cd kicad-power
```

`install.py` copies the skill into the folder each agent reads skills from. Any Python 3.8 or later can run it.

```
python install.py                                  # all four agents, user scope
python install.py --agent codex antigravity        # only some of them
python install.py --project path/to/your/project   # one project instead of user scope
python install.py --link                           # symlink instead of copy, so a git pull updates it
python install.py --uninstall                      # remove what it installed
```

| agent | user scope | project scope | notes |
|---|---|---|---|
| Claude Code | `~/.claude/skills/` | `.claude/skills/` | or install it as a plugin (below) |
| OpenAI Codex | `~/.agents/skills/` | `.agents/skills/` | |
| OpenCode | `~/.config/opencode/skills/` | `.opencode/skills/` | also reads `~/.claude/skills` and `~/.agents/skills` |
| Google Antigravity | `~/.gemini/config/skills/` | `.agents/skills/` | older IDE builds read `~/.gemini/antigravity/skills/` |

Because OpenCode also reads the Claude and `.agents` folders, `--agent all` gives it no third copy. That way each
skill appears only once. To copy by hand instead, put `skills/pcb-current-check/` into the folder from the table.
Restart the agent, or open a new session, if it does not list the skill.

### Claude Code

**As a plugin.** This keeps it updatable with `/plugin update`. At the Claude Code prompt in a terminal, run:

```
/plugin marketplace add hminhphi/kicad-power
/plugin install kicad-power@kicad-power
```

In the desktop app:

1. Click **+** next to the prompt box, then **Plugins**.
2. Choose **Add marketplace** and enter `hminhphi/kicad-power`.
3. Choose **Add plugin**.

For a private repository, Claude Code uses your git credentials.

To share it with a project team, add this to the project's `.claude/settings.json`:

```json
{
  "extraKnownMarketplaces": { "kicad-power": { "source": { "source": "github", "repo": "hminhphi/kicad-power" } } },
  "enabledPlugins": { "kicad-power@kicad-power": true }
}
```

**As a plain skill:** `python install.py --agent claude`.

Use it by asking for it, for example "check the current capacity of the 6.8 V rail at 20 A". You can also call it
directly with `/pcb-current-check`.

### OpenAI Codex

```
python install.py --agent codex          # -> ~/.agents/skills/pcb-current-check
```

Codex picks up new skills automatically; restart it if the skill is not listed. Call it with `$pcb-current-check`,
or just ask.

### OpenCode

```
python install.py --agent opencode       # -> ~/.config/opencode/skills/pcb-current-check
```

If you have already installed it for Claude Code or Codex, OpenCode sees it there and needs nothing more.

### Google Antigravity

```
python install.py --agent antigravity    # -> ~/.gemini/config/skills/pcb-current-check
```

For one workspace, use `python install.py --agent antigravity --project <workspace>`, which installs to
`.agents/skills/`. The **Customizations** menu in the agent side panel lists the active skills.

## Using the scripts without an agent

```
"<KiCad python>" skills/pcb-current-check/scripts/net_pads.py BOARD.kicad_pcb            # power nets
"<KiCad python>" skills/pcb-current-check/scripts/net_pads.py BOARD.kicad_pcb /GND       # pads of a net
"<KiCad python>" skills/pcb-current-check/scripts/current_check.py BOARD.kicad_pcb CASES.json [--oz 2] [--res 0.2]
```

`examples/sm3_hat_cases.json` is a complete cases file: a 12-servo robot controller with a 30 A, 6.8 V servo rail and
a 20 A battery side. The file format, how to read the results and the model's limits are in
[`skills/pcb-current-check/SKILL.md`](skills/pcb-current-check/SKILL.md).

The results are computed, not measured: DC only, no temperature model. Thresholds are IPC-2221 outer-layer widths
for a 20 °C rise, read as current per mm of width.

## License

MIT, see [LICENSE](LICENSE).

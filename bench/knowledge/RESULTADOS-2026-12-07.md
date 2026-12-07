# Tiered knowledge benchmark (2026-12-07)

**Question:** is the per-project document system efficient and economical? The agents are the yardstick, not the target.

## Verdict

It reaches the goal: 62 of 66 points (94%). The savings depend on using `zk`: those who used it loaded about 2.5 times less repository text. This comparison mixes model and method (it was not a controlled A/B).

References: the whole `.docs/` folder has about 140 thousand tokens; the initial reading asked for today (README, AGENTS, INDEX, consumo, .todo) costs about 5.8 thousand before any question.

## Tables

```

SCORE (answer key points)
level                               Codex   OpenCode Hy4         MALICE
1 direct fact                         2/2            2/2            2/2
2 fact with context                   3/3            3/3            3/3
3 rule synthesis                      5/5            5/5            3/5
4 diagnosis                           6/6            6/6            6/6
5 proposal                          5.5/6          5.5/6            5/6

REPOSITORY TEXT LOADED (thousand tokens, estimated)
level                               Codex   OpenCode Hy4         MALICE
1 direct fact                         6.7            1.6            9.6
2 fact with context                   3.9            1.4           21.0
3 rule synthesis                      8.0            3.0            5.3
4 diagnosis                          12.0           13.6           23.1
5 proposal                           27.7           31.1           74.9

TOTAL INPUT BILLED (thousand tokens, all calls)
level                               Codex   OpenCode Hy4         MALICE
1 direct fact                         149             63            308
2 fact with context                   167             46            883
3 rule synthesis                      153            104            134
4 diagnosis                           158            214            767
5 proposal                            378           1083           1244

TOOL CALLS / SECONDS
level                               Codex   OpenCode Hy4         MALICE
1 direct fact                      6 / 20         3 / 15         7 / 47
2 fact with context               10 / 37         2 / 10        14 / 73
3 rule synthesis                   9 / 39         9 / 24         3 / 34
4 diagnosis                       16 / 39        16 / 60        12 / 79
5 proposal                        42 / 62       49 / 125       16 / 101

USED zk / USED raw search
level                               Codex   OpenCode Hy4         MALICE
1 direct fact                    yes / no       yes / no       no / yes
2 fact with context             yes / yes       yes / no       no / yes
3 rule synthesis                 yes / no       yes / no       no / yes
4 diagnosis                      yes / no       yes / no       no / yes
5 proposal                      yes / yes       yes / no       no / yes

TOTAL PER AGENT
Codex          score 21.5/22 (98%) | repo 58k tk | per point 2.7k | input 1.0 million | cache 88%
OpenCode Hy4   score 21.5/22 (98%) | repo 51k tk | per point 2.4k | input 1.5 million | cache 90%
MALICE         score 19/22 (86%) | repo 134k tk | per point 7.0k | input 3.3 million | cache 44%

AVERAGE COST PER LEVEL (thousand repository tokens)
level 1: avg     5.9  ######                                        zk users only: 4.1
level 2: avg     8.8  #########                                     zk users only: 2.6
level 3: avg     5.4  #####                                         zk users only: 5.5
level 4: avg    16.2  ################                              zk users only: 12.8
level 5: avg    44.6  ############################################# zk users only: 29.4
```

## What the benchmark found

| # | Finding | Measured effect | Suggested fix |
|---|---|---|---|
| 1 | MALICE never used `zk`: in the container it is not on the PATH, and the absolute path cited in AGENTS.md does not exist there | 134 thousand tk against 51 to 58 thousand | AGENTS.md should say to use `python3 zk` (relative to the root), which works in any copy |
| 2 | The initial reading order is expensive for a simple question (Codex read README, AGENTS, INDEX, consumo and .todo in almost every test) | Codex level 1: 6.7 thousand against 1.6 thousand for Hy4 | for a question: only AGENTS and `zk find`; the full order applies to whoever will make changes |
| 3 | `motor-alertas` says "an account outside the register does not alert" and, right after, that an active account outside the register is included | Hy4 pointed it out; MALICE answered with the old rule | a single version (my mistake when joining the records) |
| 4 | `motor-alertas` cites quota threshold band 60/85; the code default is 70/90 (the band is the user's) | Codex repeated 60/85 | remove numbers, point to the rule |
| 5 | `seguranca/rotinas-alertas` says tick and delivery are not installed; they are | risk of an agent repeating a stale state | fix the text |
| 6 | There is no written rule of "test before code" | all three lost that point in the proposal | write it in AGENTS.md |
| 7 | A build proposal costs 28 to 75 thousand tk, almost all reading code | level 5 costs 5 to 10 times level 1 | short "how to extend" guide per area (e.g. new alert detector) |

## Method

- 5 questions (`tasks.json`), the same for the three, without mentioning `zk` or files; answer key fixed before running.
- Clean clone of the public repository in `/var/tmp`, read-only. Codex in a read sandbox; OpenCode with writing denied; MALICE in a disposable copy (removed at the end).
- Loaded text = sum of the tool outputs, divided by 4 (estimate). Total input = what each service reported, adding all calls.
- Scores given by me, without blinding. One run per case.

## Limits

- One sample per case: small differences mean nothing.
- Different models (default Codex, `opencode/hy4-flash-free`, MALICE through the local free combo).
- OpenCode had 2 commands denied by the test permissions.
- Codex and OpenCode inject AGENTS.md by themselves; the cost of that only shows in the total input.
- MALICE keeps the test sessions in its history.

## Repeat

```
git clone --depth 1 file:///data/git/z-one/z-cockpit /var/tmp/zkbench
python3 bench/knowledge/run.py codex      # or opencode, malice
python3 bench/knowledge/report.py /var/tmp/zkbench-out
```
OpenCode needs a read-only `opencode.json` in the clone, and MALICE a copy in `/opt/data/zkbench-tmp`.

## Second round, after the fixes (same day)

Fixes applied before: relative `python3 zk` in AGENTS.md, test-before-code rule, contradictory OpenRouter rule, 60/85 band and "not installed".

```
                    repository text (thousand tokens)      score
                    before    after                     before   after
Codex                  58         49                   21.5/22   22/22
OpenCode Hy4           51         52                   21.5/22   22/22
MALICE                134        101                     19/22   17/22
total                 243        202  (-17%)             62/66   61/66

per level, average of the three (thousand tokens)
level 1               5.9        1.1
level 2               8.8        3.9
level 3               5.4        3.7
level 4              16.2       16.2
level 5              44.6       42.5
```

- MALICE started using `zk` in 2 of 5 (0 before); in those two, it loaded 9 to 11 times less than in the first round.
- It **got level 1 wrong**: it opened the table of factory bands in `visoes.md`, which did not list the disk, and answered with the quota row. The disk row was added after this round (not re-measured).
- The test-before-code rule started being cited by all three.
- Levels 4 and 5 did not change: the cost there is reading code, and the "how to extend" guide is missing.
- OpenCode pointed out one more stale text: `arquitetura.md` still lists 9router as "no collector".
- It still holds: one sample per case. Variation between rounds may explain part of the differences.

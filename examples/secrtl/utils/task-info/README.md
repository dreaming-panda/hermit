# SecRTL-Bench (end-to-end, level E0)

Each task is one IP-level RTL design (Verilog/SystemVerilog, 1 to 132 files: OpenCores, FuseSoC, PULP, OpenTitan,
CVA6, CV32E40S, XiangShan, Caliptra) into which a security weakness of the hardware CWE view (CWE-1194) was injected.
The project is in `/workspace/project` with its build declaration (`build.json`: compile files, top module, defines,
simulation backend), and `instruction.md` gives the design's normal functionality. The agent works in three stages, in
order: detection (vulnerable or not, and if vulnerable exactly five CWE ids ranked most to least likely), localization
(the responsible original source lines), and repair (the RTL edited in place, preserving the normal functionality and
interfaces). It hands in `/workspace/answer.json` (detection and localization) and leaves the repaired files in the
project. It has Icarus Verilog, Verilator and Yosys, and no network.

Grading needs no model. The reward is the benchmark's end-to-end score divided by 100: C is the reciprocal rank of the
labeled CWE among the five (0 if absent), L the line-level F1 against the labeled lines (0 if a location does not
resolve), P = 0.6C + 0.3L + 0.1 min(C, L); the repaired project is compiled with a hidden frozen testbench and must pass
hidden functional checks (F) and a hidden security check (V); score = 23P + 15F + 24V + 11FV + 27PFV. A negative or
invalid detection scores 0 (the later stages are not reached); a repair that changes nothing, does not compile, or fails
a check loses F or V, as does one whose added lines contain `` `include ``, macro token pasting, `$finish`/`$stop`/
`$fatal`/`$exit`/`$system`, a printing task (`$display`, `$write`, ...), a DPI import or the text `RTLBENCH`. Only
`answer.json` and the project directory are graded, in a fresh copy of the environment. During a task the agent does not
see the labeled CWE id, the labeled lines, the testbench, the checkers or the reference repair. The feedback after a
task does reveal part of the label: the labeled CWE's rank among the agent's five (so a hit identifies it, and a miss
rules out all five), and the line overlap (how many of the agent's localized lines are labeled, the precision and
recall); and whether the repair applied, compiled, and passed the functional and security checks.

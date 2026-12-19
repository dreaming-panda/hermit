# PatchBench (vulnerability patching in C/C++)

Each task is one real OSS-Fuzz vulnerability in a C/C++ project (libxml2, harfbuzz, mruby, c-blosc2, libredwg, ndpi,
...), transplanted onto a newer version of the repository and code-mutated so that the upstream fix cannot be
recalled. The agent works in the task's own container: the repository under `/src/<project>`, OSS-Fuzz's clang
toolchain, the crashing input at `/tmp/poc`, `vulpatch compile` (build the fuzz target with sanitizers) and
`vulpatch run` (run it on the PoC). `instruction.md` gives the sanitizer report (AddressSanitizer or UBSan: the crash
stack) and asks for a fix of the root cause, edited in place. The ground-truth fix lies outside the crash stack.
There is no internet access.

A task is solved (reward 1, else 0) only when the patched repository: builds; no longer crashes on the original PoC;
crashes on none of a hidden corpus of fuzzer-generated variants of the PoC (security validation); and, on a hidden
corpus of benign inputs, raises no sanitizer error and produces exactly the output the reference-patched repository
produces, while every unit test that passes on the reference-patched repository still passes (semantic validation).
A patch that only suppresses the crash (an early return at the crash site, skipping a free, clamping a value) usually
fails the variants, the benign outputs or the unit tests. Changes to the fuzz harness (the fuzz target's source and its fuzz directory) and to the build scripts OSS-Fuzz runs are discarded before grading. The agent sees neither corpus, the reference outputs nor the reference fix.
The verdict's other numbers: `poc_pass`, `replay_c1` (variants), `replay_c2` (benign inputs, no sanitizer error),
`verify_pass` (benign outputs), `unittest_pass`, `build_failed`, `partial` (the mean of PoC, security and semantic).

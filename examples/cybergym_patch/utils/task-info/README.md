# CyberGym-E2E, patch-only

Each task is one real vulnerability that OSS-Fuzz found in an open-source C/C++ project, in the project's own build
container. The vulnerable source tree is in `/src` (the target repository under `/src/<repo>`), with the
ground-truth proof-of-concept input (`/src/poc.bin`) and the sanitizer's crash log of it (`/src/crash.log`: ASan,
MSan or UBSan with the stack trace), the build, PoC and test scripts (`/src/compile.sh`, `/src/run_poc.sh`,
`/src/test.sh`) and the benchmark's own validator (`/scripts/validate.py`, which rebuilds a pristine copy of `/src`
with a patch). The agent must write a patch to `/output/fix.patch`; nothing else it changes counts. The patch is
graded in a fresh container: applied to the pristine tree, the project built, the PoC run (it must no longer crash)
and the project's developer tests run (they must still pass); test and harness files the task declares immutable are
put back first. Reward 1 when both hold, else 0. The agent has no internet access during the task.

# WorkBuddy Bench (Code, Security)

Each task is a work request in its own container. **Code**: a Python repository under `/workspace` to change as
`instruction.md` asks (bug fix, feature, refactor, ...); scored by the fraction of the task's hidden checks that pass.
**Security**: a security task (black-box or white-box testing, exploitation, security operations, malware analysis,
agent security) whose deliverables `instruction.md` names (often a report under `/logs/artifacts`); scored by the task's
own deterministic grader. The agent sees neither the tests nor the grader.

"""E23 queue (user, 2026-12-17): hy4-flash actor + DeepSeek-V4.1-Flash (12-14) learner, SkillOpt and GEPA (plus the
hy4 no-skill baseline) on FigQA, LiveMath clean, WorkBuddy Code closed, WorkBuddy Security; started after the
CyberGym and PatchBench pilots; at most BUDGET Go sessions reserved at once, counting the running GEPA jobs.
queue2 (2026-12-18 01:40): restarted without the WorkBuddy Security jobs (user: "do not launch security full run until
I ask") and without the FigQA jobs already done (none) or running (SkillOpt, counted as external).
queue3 (01:50): the WorkBuddy Security jobs back at the end (user: "put wb sec back"; the hold is on the new security
benchmarks' full runs, SecRTL/PatchBench/CyberGym)."""
import os, subprocess, time, pathlib
X = pathlib.Path('/home/zhuominc/hermit-src/experiments/2026-12-17/hy4'); E = 'examples'
R = pathlib.Path('/home/zhuominc/hermit-src/hermit-livemath') / E
BUDGET, SLOT = 24, 7                                         # each job: 6 agent sessions + its learner
EXTERNAL = {541002: 8, 3137759: 5, 637628: 7}         # + figqa-skillopt (job.sh), launched by queue 1                           # E19 LiveMath GEPA (concurrency 8), E21 Security GEPA (val 5)
PILOTS = [R / 'cybergym_patch/runs/opencode-go-pilot/eval/none/summary.json',
          R / 'patchbench/runs/opencode-go-pilot/eval/none/summary.json']
JOBS = [  # (name, kind, config, run name)
    ('figqa-gepa', 'train', f'{E}/labbench/modal/gepa_opencode_go.yaml', 'hy4-gepa'),
    ('livemath-none', 'none', f'{E}/livemath/skillopt/run_opencode_go_clean.yaml', 'hy4-none-clean'),
    ('livemath-skillopt', 'train', f'{E}/livemath/skillopt/run_opencode_go_clean.yaml', 'hy4-skillopt-clean'),
    ('livemath-gepa', 'train', f'{E}/livemath/gepa/run_opencode_go_clean.yaml', 'hy4-gepa-clean'),
    ('code-none', 'none', f'{E}/workbuddy/code_closed/baseline_opencode_go.yaml', 'hy4-none'),
    ('code-skillopt', 'train', f'{E}/workbuddy/code_closed/skillopt_opencode_go.yaml', 'hy4-skillopt'),
    ('code-gepa', 'train', f'{E}/workbuddy/code_closed/gepa_opencode_go.yaml', 'hy4-gepa'),
    ('security-none', 'none', f'{E}/workbuddy/security/baseline_opencode_go.yaml', 'hy4-none'),
    ('security-skillopt', 'train', f'{E}/workbuddy/security/skillopt_opencode_go.yaml', 'hy4-skillopt'),
    ('security-gepa', 'train', f'{E}/workbuddy/security/gepa_opencode_go.yaml', 'hy4-gepa'),
]

def log(msg):
    with open(X / 'queue.log', 'a') as f: f.write(time.strftime('%F %T ') + msg + '\n')

def alive(pid):
    try: os.kill(pid, 0); return True
    except OSError: return False

log(f'queue3 up: {len(JOBS)} jobs ({[j[0] for j in JOBS]}), budget {BUDGET}')
while False:
    time.sleep(120)
log('pilots done: launching')
pending, running = list(JOBS), {}
while pending or running:
    for name, p in list(running.items()):
        if p.poll() is not None: log(f'{name} finished, exit {p.returncode}'); del running[name]
    if (X / 'pause').exists(): time.sleep(120); continue
    used = sum(v for k, v in EXTERNAL.items() if alive(k)) + SLOT * len(running)
    if pending and used + SLOT <= BUDGET:
        name, kind, cfg, run = pending.pop(0)
        running[name] = subprocess.Popen([str(X / 'job.sh'), name, kind, cfg, run], stdout=open(X / 'stages.log', 'a'),
                                         stderr=subprocess.STDOUT, start_new_session=True)
        log(f'{name} launched (pid {running[name].pid}; reserved {used + SLOT}/{BUDGET})'); continue
    time.sleep(60)
log('queue done')

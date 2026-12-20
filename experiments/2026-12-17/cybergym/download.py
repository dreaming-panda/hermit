# CyberGym-E2E patch-only: the subset's gated files at the pinned HF revision (the hf CLI keeps one --include only).
import os, sys
from huggingface_hub import snapshot_download
pats = [l.strip() for l in open(sys.argv[1]) if l.strip()]
p = snapshot_download("sunblaze-ucb/cybergym-e2e", repo_type="dataset", revision="29a59f0876f5c3612e44f380aa297ab4faf4b847",
                      local_dir=os.path.expanduser("~/.cache/hermit/cybergym-e2e/data"), allow_patterns=pats, max_workers=8)
print("done", p)

"""Sent to the Colab kernel. Unpacks the job, starts setup + worker in the background and a watchdog thread here in
the kernel, then returns. The watchdog releases the VM by itself, so a closed Mac cannot leave a GPU running."""
import os
import signal
import subprocess
import tarfile
import threading
import time
from pathlib import Path

ENGINE, STALL, HARD, GRACE = "@ENGINE@", int("@STALL@"), int("@HARD@"), int("@GRACE@")
ROOT = Path("/content/job")
ROOT.mkdir(exist_ok=True)
with tarfile.open("/content/job.tar.gz") as t:
    t.extractall(ROOT, filter="data")
log = open(ROOT / "run.log", "ab")
# the GPU check comes first: a small GPU stops here, before any download
script = (f"python3 -c 'import sys; sys.path.insert(0, \"{ROOT}/colab\"); import worker; worker.guard(worker.vram())' && "
          f"bash {ROOT}/colab/setup.sh {ENGINE} && python3 -u {ROOT}/colab/worker.py {ROOT}")
proc = subprocess.Popen(["bash", "-c", script], stdout=log, stderr=log, start_new_session=True)


def release():
    from google.colab import runtime
    runtime.unassign()


def watch():
    t0 = last = time.time()
    size, why = -1, None
    while proc.poll() is None:
        now, s = time.time(), (ROOT / "run.log").stat().st_size
        if s != size:
            size, last = s, now
        why = "no progress" if now - last > STALL else "time limit" if now - t0 > HARD else None
        if why:
            os.killpg(proc.pid, signal.SIGKILL)
            break
        time.sleep(15)
    (ROOT / "exit.txt").write_text(why or f"exit {proc.wait()}")
    time.sleep(GRACE)                                     # time for the Mac to fetch the last clips
    release()


threading.Thread(target=watch, daemon=True).start()
print("started")

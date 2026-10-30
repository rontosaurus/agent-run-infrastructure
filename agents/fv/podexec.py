"""podexec — the ONLY place in agents/fv/ that executes generated text, and only inside the fv-sandbox pod: one `kubectl exec` of the fixed in-pod
runner (agents/fv/in-pod/run.sh). The generated command travels on STDIN as data; the runner hands it to `bash -c` inside the pod (see ORACLE.md)."""
import subprocess, time

NS, POD = "fv-sandbox", "oracle"
POD_SECONDS = 0.0   # wall time spent inside the pod: the CPU-time cap's meter (oracle.py --pod-secs)

def run_in_pod(cmd: str, cwd: str, tmo: int = 8) -> str:
    global POD_SECONDS
    t0 = time.monotonic()
    r = subprocess.run(["kubectl", "-n", NS, "exec", "-i", POD, "-c", "oracle", "--", "bash", "/oracle/scripts/run.sh", cwd, str(tmo)],   # kubectl exec: the only generated-text execution
                       input=cmd.encode("utf-8", "surrogateescape"), capture_output=True, timeout=tmo + 90)
    POD_SECONDS += time.monotonic() - t0
    return r.stdout.decode("utf-8", "replace")

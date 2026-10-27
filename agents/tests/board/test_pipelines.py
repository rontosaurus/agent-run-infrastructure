"""Tests for the Pipelines block (agents/lib/pipelines.py, pipelines_romm.py, romm_scan_probe.py, board --pipelines-only, the band).
   python3 -m unittest discover -s agents/tests/board -v
Every source is a fixture: no kubectl, no cluster. The probe is run for real against a fake redis socket, and the band's JS is
executed for real when `quickjs` is importable (otherwise those tests skip, like test_agents)."""
import importlib.machinery, importlib.util, json, os, pickle, re, shutil, socket, subprocess, sys, tempfile, threading, time, unittest, zlib

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.normpath(os.path.join(HERE, "../../.."))
BOARD = os.path.join(ROOT, "agents/bin/board")
sys.path.insert(0, os.path.join(ROOT, "agents/lib"))
import pipelines as P  # noqa: E402
import pipelines_romm as R  # noqa: E402

loader = importlib.machinery.SourceFileLoader("board_pl", BOARD)
board = importlib.util.module_from_spec(importlib.util.spec_from_loader("board_pl", loader))
loader.exec_module(board)
try:
    import quickjs  # noqa: E402
except ImportError:
    quickjs = None

NOW = 1792970000.0
SECRET = ("sk-ant-api03-") + "A1b2C3d4" * 6

TORRENTS = [
    {"name": "Vendor - Handheld One (Set-A USA)", "size": 394956718970, "progress": 0.12, "dlspeed": 4300000, "eta": 33000, "state": "downloading", "num_seeds": 9, "num_leechs": 26, "category": "manual"},
    {"name": "Loader Console Three GDI", "size": 169030881063, "progress": 0.0155, "dlspeed": 0, "eta": 8640000, "state": "stalledDL", "num_seeds": 0, "num_leechs": 0, "category": "manual"},
    {"name": "Some.Show.S01E01.1080p", "size": 1, "progress": 0.5, "dlspeed": 1, "eta": 1, "state": "downloading", "num_seeds": 1, "num_leechs": 1, "category": "tv-sonarr"},
]
SPEC = json.dumps([{"name": "hh2", "mountPath": "/romm/library/roms/hh2"}, {"name": "c2", "mountPath": "/romm/library/roms/c2"},
                   {"name": "bios", "mountPath": "/romm/library/bios"}]) + "\n" + json.dumps(
    [{"name": "hh2", "hostPath": {"path": "@RO@/HH2"}}, {"name": "c2", "hostPath": {"path": "@RO@/C2"}}, {"name": "bios", "hostPath": {"path": "@RO@/bios"}}])
DB = "1\thh2\t3\t2\t0\n"
PROBE_IDLE = {"running": [], "queued": 0}
PROBE_RUN = {"running": [{"task": "Unmatched Scan", "stats": {"total_platforms": 2, "scanned_platforms": 1, "total_roms": 200, "scanned_roms": 50}, "platform_ids": [1], "scan_type": None}], "queued": 1}


class Fx(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="pl-test-")
        self.ro = os.path.join(self.tmp, "ROMs")
        for d, n in (("HH2", 3), ("C2", 2), ("bios", 1)):
            os.makedirs(os.path.join(self.ro, d))
            for i in range(n):
                open(os.path.join(self.ro, d, "g%d.zip" % i), "w").close()
            open(os.path.join(self.ro, d, ".hidden"), "w").close()
        self.calls = []
        self.failing = set()
        self.torrents, self.probe, self.db = TORRENTS, PROBE_IDLE, DB
        self.jobs_doc = {"items": [{"metadata": {"name": "romm-backup-1"}, "status": {"succeeded": 1}}]}

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def run_(self, argv, stdin=None, timeout=0):
        self.calls.append(argv)
        key = {id(R.QBT_ARGV): "qbt", id(R.ROMM_SPEC_ARGV): "spec", id(R.DB_ARGV): "db", id(R.PROBE_ARGV): "probe", id(R.JOBS_ARGV): "jobs"}[id(argv)]
        if key in self.failing:
            raise P.SourceError("exit 1")
        return {"qbt": lambda: json.dumps(self.torrents), "spec": lambda: SPEC.replace("@RO@", self.ro), "db": lambda: self.db,
                "probe": lambda: json.dumps(self.probe), "jobs": lambda: json.dumps(self.jobs_doc)}[key]()

    def ctx(self, jobs=None):
        return {"run": self.run_, "cache": os.path.join(self.tmp, "cache"), "ro_root": self.ro,
                "jobs": jobs or (lambda: {"initiatives": [{"id": "40-romm", "status": "REOPENED", "last": "10-25 18:32"}], "activity": [{"ts": "10-25 18:32", "what": "scan queued"}]})}

    def build(self, ctx=None, now=NOW):
        return P.build_pipelines(now, ctx or self.ctx(), [R.read], keep_raw=True)["groups"][0]

    def items(self, g):
        return {i["kind"]: i for i in g["items"]}


class Sources(Fx):
    def test_downloads_only_manual_and_formats(self):
        it = self.items(self.build())["downloads"]
        self.assertEqual(it["status"], "ok")
        self.assertEqual(len(it["rows"]), 2)
        self.assertNotIn("Some.Show", json.dumps(it))
        t = it["rows"][0]["text"]
        self.assertTrue(t.startswith("Vendor - Handheld One (Set-A USA) · 12% · 4.1 MB/s · ETA 9h"), t)
        self.assertEqual(it["rows"][0]["pct"], 12.0)
        self.assertNotIn("ETA", it["rows"][1]["text"])            # eta 8640000 = infinity
        self.assertEqual(it["rows"][1]["tone"], "warn")           # stalledDL

    def test_library_joins_disk_db_and_unimported(self):
        rows = {r["platform"]: r for r in self.items(self.build())["library"]["raw"]["platforms"]}
        self.assertEqual(rows["hh2"], {"platform": "hh2", "disk": 3, "rows": 3, "matched": 2, "missing": 0})
        self.assertEqual(rows["c2"]["rows"], 0)
        self.assertNotIn("bios", rows)                            # not under /romm/library/roms/
        texts = [r["text"] for r in self.items(self.build())["library"]["rows"]]
        self.assertIn("hh2 3/3 files · matched 2 (67%)", texts)
        self.assertIn("c2 0/2 files · not imported yet", texts)  # dotfile not counted

    def test_disk_count_is_cached_by_dir_mtime(self):
        self.build()
        os.utime(os.path.join(self.ro, "HH2"), (NOW, NOW))        # mtime moved, content did not -> recount (same n)
        cached = json.load(open(os.path.join(self.tmp, "cache", "romm-disk.json")))["v"]
        cached["hh2"]["n"] = 99                                   # poison: a cache hit would show 99
        json.dump({"at": NOW, "v": cached}, open(os.path.join(self.tmp, "cache", "romm-disk.json"), "w"))
        st = os.stat(os.path.join(self.ro, "HH2")).st_mtime
        cached["hh2"]["mtime"], cached["hh2"]["at"] = st, NOW
        json.dump({"at": NOW, "v": cached}, open(os.path.join(self.tmp, "cache", "romm-disk.json"), "w"))
        g = self.build(now=NOW + 5)
        self.assertEqual([r for r in g["items"][1]["raw"]["platforms"] if r["platform"] == "hh2"][0]["disk"], 99)   # hit
        os.utime(os.path.join(self.ro, "HH2"), (NOW + 9, NOW + 9))
        g = self.build(now=NOW + 10)
        self.assertEqual([r for r in g["items"][1]["raw"]["platforms"] if r["platform"] == "hh2"][0]["disk"], 3)    # mtime moved: recounted

    def test_hostpath_outside_ro_root_is_never_listed(self):
        self.ctx_ro = None
        c = self.ctx()
        c["ro_root"] = os.path.join(self.tmp, "elsewhere")
        rows = self.items(self.build(c))["library"]["raw"]["platforms"]
        self.assertTrue(all(r["disk"] is None for r in rows))

    def test_scan_idle_and_running(self):
        self.assertEqual(self.items(self.build())["scan"]["rows"][0]["text"], "scan: idle")
        self.probe = PROBE_RUN
        it = self.items(self.build())["scan"]
        self.assertEqual(it["rows"][0]["text"], "scan: unmatched running · hh2 · platforms 1/2 · roms 50/200 (25%) · 1 queued")
        self.assertEqual(it["rows"][0]["pct"], 25.0)

    def test_db_cached_when_idle_fresh_when_scanning(self):
        self.build()
        n = sum(1 for c in self.calls if c is R.DB_ARGV)
        self.build(now=NOW + 30)
        self.assertEqual(sum(1 for c in self.calls if c is R.DB_ARGV), n)          # idle: cache hit
        self.probe = PROBE_RUN
        self.build(now=NOW + 60)
        self.assertEqual(sum(1 for c in self.calls if c is R.DB_ARGV), n + 1)      # scanning: re-read

    # ---- conversion (80-adjutant-mod r2) ----
    def convert_fx(self, hour=14, psp_lines=None, psx=False):
        d = os.path.join(self.ro, "_romm-convert")
        os.makedirs(d, exist_ok=True)
        day = "2026-10-26T%02d:" % hour
        lines = ["2026-10-26T09:00:00 HH1 start: 10 zips, 2 skipped (demo/beta/proto/sample/kiosk), 8 to do",
                 "2026-10-26T09:01:00 ok Old (USA).iso crc=1 5 bytes 1s"]          # before the last start: the first run, replayed below
        lines += ["%s00:00 HH1 start: 10 zips, 2 skipped (demo/beta/proto/sample/kiosk), 8 to do" % day,
                  "%s00:01 ok-exists Old (USA).iso (5 bytes, size match)" % day]
        lines += psp_lines if psp_lines is not None else [
            "%s01:00 ok Alpha (USA).iso crc=1 5 bytes 1s" % day, "%s02:00 ok Beta (USA).iso crc=1 5 bytes 1s" % day,
            "%s03:00 ok Gamma (USA).iso crc=1 5 bytes 1s" % day, "%s04:00 ok-dup-of-existing Delta (USA).iso == pre-existing X.iso (CRC+size equal)" % day,
            "%s05:00 FAIL Eps (USA).zip: size mismatch" % day]
        open(os.path.join(d, "hh1.log"), "w").write("\n".join(lines) + "\n")
        open(os.path.join(d, "hh1.skipped.txt"), "w").write("a (Demo).zip\nb (Beta).zip\n")
        if psx:
            open(os.path.join(d, "psx.drop.txt"), "w").write("Some Demo CD (USA)\n")
        self.jobs_doc = {"items": [{"metadata": {"name": "romm-convert-20261026", "creationTimestamp": "2026-10-26T14:00:00Z"}, "status": {"active": 1}}]}
        return time.mktime(time.strptime("2026-10-26T%02d:30:00" % hour, "%Y-%m-%dT%H:%M:%S"))

    def test_convert_absent_without_a_job(self):
        self.convert_fx()
        self.jobs_doc = {"items": [{"metadata": {"name": "romm-convert-old"}, "status": {"succeeded": 1, "completionTime": "2026-10-20T01:00:00Z",
                                                                                        "conditions": [{"type": "Complete", "status": "True", "lastTransitionTime": "2026-10-20T01:00:00Z"}]}}]}
        g = self.build(now=time.mktime(time.strptime("2026-10-26T14:30:00", "%Y-%m-%dT%H:%M:%S")))
        self.assertNotIn("convert", self.items(g))

    def test_convert_row_counts_fail_skipped_and_queued_phase(self):
        now = self.convert_fx(psx=True)
        g = self.build(now=now)
        it = self.items(g)["convert"]
        self.assertEqual(it["title"], "Conversion · romm-convert-20261026")
        r = it["rows"][0]
        self.assertTrue(r["text"].startswith("HH1 · 6/8 · 3 new · 1 had · 1 dup · 1 fail · 2 demos skipped · last: "), r["text"])   # Old (USA) replayed as had; run 1 not counted
        self.assertIn("ETA ", r["text"])
        self.assertEqual(r["tone"], "warn")                                                   # a fail line
        self.assertEqual(r["pct"], 75.0)
        self.assertEqual(it["rows"][1]["text"], "C1 · queued (after HH1)")
        self.assertNotIn("paused", r["text"])

    def test_convert_pause_window_is_read_from_run_py(self):
        self.assertEqual(R.pause_window(), (18, 22))
        now = self.convert_fx(hour=19)
        r = self.items(self.build(now=now))["convert"]["rows"][0]["text"]
        self.assertIn("paused for evening streaming", r)
        self.assertNotIn("ETA", r)

    def test_convert_stopped_and_done_phases(self):
        now = self.convert_fx(psp_lines=["2026-10-26T14:01:00 ok A.iso crc=1 5 bytes 1s", "2026-10-26T14:02:00 HH1 done: ok=1 fail=0 of 8"])
        self.assertTrue(self.items(self.build(now=now))["convert"]["rows"][0]["text"].endswith("done"))
        self.convert_fx(psp_lines=["2026-10-26T14:01:00 ok A.iso crc=1 5 bytes 1s"])
        self.jobs_doc = {"items": [{"metadata": {"name": "romm-convert-1"}, "status": {"failed": 1, "conditions": [{"type": "Failed", "status": "True", "lastTransitionTime": "2026-10-26T19:00:00Z"}]}}]}
        r = self.items(self.build(now=time.mktime(time.strptime("2026-10-26T14:30:00", "%Y-%m-%dT%H:%M:%S"))))["convert"]["rows"][0]
        self.assertIn("stopped", r["text"])
        self.assertEqual(r["tone"], "warn")

    def test_library_rows_say_converting_and_add_the_unmounted_phase(self):
        now = self.convert_fx(psx=True)
        self.db = "1\thh2\t3\t2\t0\n2\tc2\t2\t2\t0\n"
        rows = [r["text"] for r in self.items(self.build(now=now))["library"]["rows"]]
        self.assertIn("C1 · not in RomM yet · queued", rows)
        self.assertTrue(any(t.startswith("hh2 3/3 files") for t in rows))                    # no conversion for hh2: unchanged
        self.assertIn("HH1 · not in RomM yet · converting", rows)                            # hh1 is not mounted in the fixture
        shutil.copy(os.path.join(self.ro, "_romm-convert", "hh1.log"), os.path.join(self.ro, "_romm-convert", "c2.log"))
        rows = [r["text"] for r in self.items(self.build(now=now))["library"]["rows"]]
        self.assertIn("c2 2/2 in RomM · converting, scan after", rows)                      # mounted + converting: the bare count is replaced

    def test_convert_unavailable_when_jobs_read_fails(self):
        self.failing = {"jobs"}
        self.assertEqual(self.items(self.build())["convert"]["status"], "unavailable")

    def test_each_source_failing_is_its_own_unavailable_item(self):
        for k, kind in (("qbt", "downloads"), ("db", "library"), ("probe", "scan"), ("spec", "library")):
            self.failing = {k}
            shutil.rmtree(os.path.join(self.tmp, "cache"), ignore_errors=True)
            its = self.items(self.build())
            self.assertEqual(its[kind]["status"], "unavailable", k)
            self.assertEqual(its[kind]["error"], "exit 1")
            self.assertEqual(len(its), 4)
            self.assertEqual(sum(1 for i in its.values() if i["status"] == "ok"), 3 if k != "spec" else 3, k)

    def test_secret_straddling_the_cut_is_withheld_not_truncated(self):
        h3 = board.load_h3(ROOT)
        R.SCANNER[0] = lambda t: board.secretish(h3, t)
        try:
            long = ("x" * 20 + " " + SECRET)
            it = self.items(self.build(self.ctx(jobs=lambda: {"initiatives": [{"id": "40-romm", "status": long, "last": None}], "activity": [{"ts": "t", "what": "y" * 40 + SECRET}]})))["jobs"]
            self.assertNotIn("sk-ant", json.dumps(it["rows"]))
            self.assertIn("withheld", it["rows"][0]["text"])
        finally:
            R.SCANNER[0] = None

    def test_published_object_has_no_raw(self):
        d = P.build_pipelines(NOW, self.ctx(), [R.read])
        self.assertTrue(all("raw" not in i for i in d["groups"][0]["items"]))

    def test_jobs_failure_and_garbage(self):
        def boom():
            raise ValueError("secret " + SECRET)
        it = self.items(self.build(self.ctx(jobs=boom)))["jobs"]
        self.assertEqual((it["status"], it["error"]), ("unavailable", "ValueError"))   # class only, never the message
        self.assertNotIn(SECRET, json.dumps(it))
        self.torrents = "not a list"
        it = self.items(self.build())["downloads"]
        self.assertEqual(it["status"], "unavailable")

    def test_only_fixed_argvs_are_run_and_no_secret_in_them(self):
        self.probe = PROBE_RUN
        self.build()
        for c in self.calls:
            self.assertTrue(any(c is a for a in (R.QBT_ARGV, R.ROMM_SPEC_ARGV, R.DB_ARGV, R.PROBE_ARGV, R.JOBS_ARGV)))
        flat = json.dumps([R.QBT_ARGV, R.ROMM_SPEC_ARGV, R.DB_ARGV, R.PROBE_ARGV])
        self.assertIn("$MARIADB_PASSWORD", flat)                  # expanded inside the pod, not here
        self.assertIn("MYSQL_PWD=", flat)                         # so it is not on the mariadb command line either
        self.assertNotRegex(flat, r"(?i)\b(insert|update|delete|drop|alter|create|truncate|grant)\b")
        self.assertIn("category=manual", flat)
        self.assertNotRegex(open(R.PROBE_SRC).read(), r"""["'](SET|DEL|ZADD|ZREM|HSET|LPUSH|RPUSH|FLUSH\w*|SADD|EXPIRE)["']""")

    def test_run_argv_failures_have_fixed_words(self):
        with self.assertRaises(P.SourceError) as e:
            P.run_argv([sys.executable, "-c", "import sys;sys.stderr.write('%s');sys.exit(3)" % SECRET])
        self.assertEqual(str(e.exception), "exit 3")
        with self.assertRaises(P.SourceError) as e:
            P.run_argv([sys.executable, "-c", "import time;time.sleep(5)"], timeout=0.3)
        self.assertEqual(str(e.exception), "timeout")
        with self.assertRaises(P.SourceError) as e:
            P.run_argv(["/nonexistent/nope"])
        self.assertEqual(str(e.exception), "cannot run")


class FakeRedis(threading.Thread):
    """Just enough RESP for the probe: ZRANGE/HGET/LLEN. Records every command name it was sent."""
    def __init__(self, member, meta, data):
        super().__init__(daemon=True)
        self.s = socket.socket(); self.s.bind(("127.0.0.1", 0)); self.s.listen(1)
        self.port = self.s.getsockname()[1]
        self.member, self.meta, self.data, self.seen = member, meta, data, []

    def run(self):
        c, _ = self.s.accept()
        f = c.makefile("rwb")
        while True:
            h = f.readline()
            if not h:
                return
            args = []
            for _ in range(int(h[1:])):
                n = int(f.readline()[1:]); args.append(f.read(n + 2)[:-2])
            self.seen.append(args[0].decode())
            if args[0] == b"AUTH":
                r = b"+OK\r\n"
            elif args[0] == b"ZRANGE":
                r = b"*1\r\n$%d\r\n%s\r\n" % (len(self.member), self.member)
            elif args[0] == b"HGET":
                b = self.meta if args[2] == b"meta" else self.data
                r = b"$%d\r\n%s\r\n" % (len(b), b)
            elif args[0] == b"LLEN":
                r = b":0\r\n"
            else:
                r = b"-ERR unknown\r\n"
            f.write(r); f.flush()


class Probe(unittest.TestCase):
    def test_probe_reads_job_without_importing_anything(self):
        meta = pickle.dumps({"task_name": "Unmatched Scan", "task_type": "scan",
                             "scan_stats": {"total_roms": 10, "scanned_roms": 4}}, protocol=4)
        # a pickle that references a global the probe's interpreter has never heard of must not import or run it
        evil = b"\x80\x04\x8c\x02os\x94\x8c\x06system\x94\x93\x94\x8c\x0ctouch /tmp/pwn\x94\x85\x94R\x94."
        data = zlib.compress(pickle.dumps(("endpoints.sockets.scan.scan_platforms", None, (), {"platform_ids": [1, 2], "scan_type": "x"}), protocol=4))
        for m in (meta,):
            fr = FakeRedis(b"job-1:exec-1", m, data)
            fr.start()
            r = subprocess.run([sys.executable, "-I", "-"], input=open(R.PROBE_SRC).read(), capture_output=True, text=True,
                               env={"REDIS_HOST": "127.0.0.1", "REDIS_PORT": str(fr.port), "PATH": os.environ["PATH"]})
            self.assertEqual(r.returncode, 0, r.stderr)
            d = json.loads(r.stdout)
            self.assertEqual(d["running"][0]["stats"]["scanned_roms"], 4)
            self.assertEqual(d["running"][0]["platform_ids"], [1, 2])
            self.assertEqual(set(fr.seen), {"ZRANGE", "HGET", "LLEN"})
            fr2 = FakeRedis(b"job-1:exec-1", m, data)
            fr2.start()
            r = subprocess.run([sys.executable, "-I", "-"], input=open(R.PROBE_SRC).read(), capture_output=True, text=True,
                               env={"REDIS_HOST": "127.0.0.1", "REDIS_PORT": str(fr2.port), "REDIS_PASSWORD": "x", "PATH": os.environ["PATH"]})
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertEqual(set(fr2.seen), {"AUTH", "ZRANGE", "HGET", "LLEN"})
            self.assertNotIn("hunter2", r.stdout + r.stderr)
        fr = FakeRedis(b"job-1:exec-1", evil, data)
        fr.start()
        if os.path.exists("/tmp/pwn"):
            os.unlink("/tmp/pwn")
        r = subprocess.run([sys.executable, "-I", "-"], input=open(R.PROBE_SRC).read(), capture_output=True, text=True,
                           env={"REDIS_HOST": "127.0.0.1", "REDIS_PORT": str(fr.port), "PATH": os.environ["PATH"]})
        self.assertFalse(os.path.exists("/tmp/pwn"))             # the stub never calls the callable's real target


class Wiring(Fx):
    def repo(self):
        repo = os.path.join(self.tmp, "repo")
        os.makedirs(os.path.join(repo, "agents/state/runs"))
        shutil.copy(os.path.join(HERE, "overlord.fixture.md"), os.path.join(repo, "agents/state/overlord.md"))
        shutil.copytree(os.path.join(ROOT, "agents/hooks"), os.path.join(repo, "agents/hooks"))
        with open(os.path.join(repo, "agents/state/activity.tsv"), "w") as f:
            f.write("ts\twho\tinitiative\twhat\tundo\tproof\n")
            f.write("2026-10-25T18:00:00-05:00\tx\t40-music-library\tran inventory\tn/a\t-\n")
            f.write("2026-10-25T18:10:00-05:00\tx\t40-other\tnot ours\tn/a\t-\n")
        return repo

    def test_jobs_reader_uses_overlord_md_and_activity(self):
        j = board.pipelines_jobs(self.repo(), None, prefix="40-music")
        self.assertEqual([i["id"] for i in j["initiatives"]], ["40-music-library"])
        self.assertEqual(j["initiatives"][0]["last"], "10-25 18:00")
        self.assertEqual([a["what"] for a in j["activity"]], ["ran inventory"])

    def test_pipelines_only_writes_just_pipelines_json_and_full_render_keeps_and_draws_it(self):
        repo, out = self.repo(), os.path.join(self.tmp, "www")
        env = dict(os.environ, BOARD_CLAUDE_HOME=os.path.join(self.tmp, "ch"), BOARD_AGENTS_CACHE=os.path.join(self.tmp, "ac/idx.json"),
                   BOARD_PIPELINES_CACHE=os.path.join(self.tmp, "pc"))
        cmd = [sys.executable, BOARD, "--repo", repo, "--out", out]
        self.assertNotEqual(subprocess.run(cmd + ["--pipelines-only"], capture_output=True, text=True, env=env).returncode, 0)   # no marker yet
        r = subprocess.run(cmd, capture_output=True, text=True, env=env)
        self.assertIn(r.returncode, (0, 2), r.stderr)
        self.assertFalse(os.path.exists(os.path.join(out, "pipelines.json")))     # the full render never runs the execs
        before = sorted(os.listdir(out))
        # the unit's real command would call kubectl; here every exec fails fast -> every item "unavailable", file still written
        env["PATH"] = "/nonexistent"
        r = subprocess.run([sys.executable, BOARD, "--repo", repo, "--out", out, "--pipelines-only"], capture_output=True, text=True, env=env)
        self.assertEqual(r.returncode, 0, r.stderr)
        d = json.load(open(os.path.join(out, "pipelines.json")))
        kinds = {i["kind"]: i for i in d["groups"][0]["items"]}
        self.assertEqual({k: v["status"] for k, v in kinds.items()}, {"downloads": "unavailable", "convert": "unavailable", "library": "unavailable", "scan": "unavailable", "jobs": "ok"})
        self.assertEqual(sorted(os.listdir(out)), sorted(before + ["pipelines.json"]))
        env["PATH"] = os.environ["PATH"]
        r = subprocess.run(cmd, capture_output=True, text=True, env=env)
        self.assertIn(r.returncode, (0, 2), r.stderr)
        self.assertTrue(os.path.exists(os.path.join(out, "pipelines.json")))     # not pruned
        page = open(os.path.join(out, "index.html")).read()
        self.assertIn("c-pipelines", page)
        self.assertIn("unavailable (cannot run)", page)

    def test_render_html_bars_and_secret_names_withheld(self):
        h3 = board.load_h3(self.repo())
        pl = P.build_pipelines(NOW, self.ctx(), [R.read])
        self.torrents = [dict(TORRENTS[0], name="Leaked " + SECRET)]
        pl2 = board.scrub_any(P.build_pipelines(NOW, self.ctx(), [R.read]), h3)
        self.assertNotIn(SECRET, json.dumps(pl2))
        self.assertIn("withheld", json.dumps(pl2["groups"][0]["items"][0]))
        html_ = board.render_pipelines({"pipelines": pl})
        self.assertIn('<span class="bar"><i style="width:66.7%"></i></span>', html_)
        self.assertNotIn("<script", html_)

    def test_serve_allow_list(self):
        yml = open(os.path.join(ROOT, "k8s/board/board.yaml")).read()
        rx = re.compile(re.search(r'OK = re\.compile\(r"(.*)"\)', yml).group(1))
        for ok in ("/pipelines.json", "/agents.json", "/board.json", "/band", "/"):
            self.assertTrue(rx.fullmatch(ok), ok)
        for bad in ("/pipelines.json.bak", "/.pipelines.json", "/pipelines.json/x", "/PIPELINES.json", "/cache/romm-db.json"):
            self.assertFalse(rx.fullmatch(bad), bad)


@unittest.skipUnless(quickjs, "quickjs not installed (pip install quickjs in a venv to execute the band JS)")
class BandJs(unittest.TestCase):
    sys.path.insert(0, HERE)

    def run_js(self, pl, fail=False):
        import test_agents
        ctx = quickjs.Context()
        ctx.eval(test_agents.BandJs.DOM)
        ctx.eval("__resp={}")
        if not fail:
            ctx.eval("__resp['/pipelines.json']=%s" % json.dumps(pl))
        ctx.eval("__resp['/board.json']={rendered_epoch:%d,cards:[],strategist:{}}" % int(time.time()))
        ctx.eval(board.BAND_JS)
        while ctx.execute_pending_job():
            pass
        return ctx.eval("__els['main'].textContent"), ctx

    def groups(self):
        h = Fx("run_")
        h.setUp()
        try:
            h.probe = PROBE_RUN
            g = P.build_pipelines(time.time() - 5, h.ctx(), [R.read])
        finally:
            h.tearDown()
        return g

    def test_block_draws_rows_and_bars(self):
        text, ctx = self.run_js(self.groups())
        self.assertIn("Pipelines", text)
        self.assertIn("Vendor - Handheld One (Set-A USA) · 12% · 4.1 MB/s · ETA 9h", text)
        self.assertIn("hh2 3/3 files · matched 2 (67%)", text)
        self.assertIn("scan: unmatched running", text)
        self.assertIn("as of", text)
        self.assertNotIn("Some.Show", text)

    def test_unavailable_item_has_its_own_line_and_fetch_failure_says_so(self):
        g = self.groups()
        g["groups"][0]["items"][0] = P.item("downloads", "Downloads · qBittorrent (manual)", error="timeout")
        text, _ = self.run_js(g)
        self.assertIn("Downloads · qBittorrent (manual) — unavailable (timeout)", text)
        self.assertIn("hh2 3/3", text)                           # the others still drawn
        text, _ = self.run_js({}, fail=True)
        self.assertIn("Pipelines", text)
        self.assertIn("no data", text)

    def test_garbage_and_hostile_strings(self):
        text, _ = self.run_js({"groups": "nope", "generated_epoch": "x"})
        self.assertIn("Pipelines", text)
        text, _ = self.run_js({"generated_epoch": int(time.time()), "groups": [{"title": "<b>g</b>", "items": [{"title": "t", "status": "ok", "rows": [{"text": "<img src=x onerror=alert(1)>", "pct": "NaN"}, {"text": "x", "pct": 999}]}]}]})
        self.assertIn("<img src=x onerror=alert(1)>", text)
        self.assertNotRegex(board.BAND_JS, r"innerHTML|outerHTML|insertAdjacentHTML|document\.write|eval\(|new Function")


if __name__ == "__main__":
    unittest.main()

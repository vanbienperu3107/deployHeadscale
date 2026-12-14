import os, pathlib, subprocess, tempfile, unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
PROBE = ROOT / "scripts/edge-regression-probe.sh"
ISSUE = ROOT / "scripts/edge-regression-issue.sh"

class RegressionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.bin = pathlib.Path(self.tmp.name)
        self.env = dict(os.environ, PATH=str(self.bin)+":"+os.environ["PATH"],
                        CLIPROXY_PROBE_KEY="secret-test-unique", GITHUB_REPOSITORY="test/repo",
                        RUN_URL="https://example.test/run", TEST_DIR=self.tmp.name)
        self.stub("sleep", "#!/bin/sh\nexit 0\n")
    def stub(self, name, data):
        p = self.bin / name
        p.write_text(data)
        p.chmod(0o755)
    def run_script(self, path):
        return subprocess.run(["bash", str(path)], env=self.env, text=True, capture_output=True)
    def test_probe_transient_and_key_not_logged(self):
        self.stub("curl", """#!/usr/bin/env python3
import os, pathlib, sys
p=pathlib.Path(os.environ['TEST_DIR'])/'calls'
n=int(p.read_text()) if p.exists() else 0
p.write_text(str(n+1))
url=sys.argv[-1]
code='401' if ('cliproxy' in url and '-H' not in sys.argv) or 'opencode' in url else '200'
if n==0:
 print('http=000 dns=0 tcp=0 tls=0 ttfb=0 total=20',end='')
 sys.exit(28)
print('http='+code+' dns=0.01 tcp=0.02 tls=0.03 ttfb=0.04 total=0.05',end='')
""")
        result=self.run_script(PROBE)
        self.assertEqual(result.returncode,0,result.stdout+result.stderr)
        self.assertIn("curl_rc=28",result.stdout)
        self.assertIn("attempt=2",result.stdout)
        self.assertIn("ttfb=0.04",result.stdout)
        self.assertNotIn("secret-test-unique",result.stdout+result.stderr)
        self.assertEqual((self.bin/"calls").read_text(),"6")
    def test_probe_permanent_failure_bounded(self):
        self.stub("curl", "#!/bin/sh\nprintf 'http=000 dns=0 tcp=0 tls=0 ttfb=0 total=20'\nexit 28\n")
        r=self.run_script(PROBE)
        self.assertNotEqual(r.returncode,0)
        self.assertEqual(r.stdout.count("curl_rc=28"),15)
        self.assertIn("failed after 3 attempts",r.stdout)
    def test_missing_key_fails_closed(self):
        self.env["CLIPROXY_PROBE_KEY"]=""
        self.stub("curl", "#!/bin/sh\nprintf 'http=200 dns=0 tcp=0 tls=0 ttfb=0 total=0'\n")
        r=self.run_script(PROBE)
        self.assertNotEqual(r.returncode,0)
        self.assertIn("key missing or invalid",r.stdout)
    def test_issue_exists_or_inventory_error_never_creates(self):
        self.stub("gh", """#!/bin/sh
if [ "$1 $2" = "issue list" ]; then
  if [ "${FAIL_LIST:-0}" = 1 ]; then exit 1; fi
  echo 220
else
  echo created >> "$TEST_DIR/created"
fi
""")
        self.assertEqual(self.run_script(ISSUE).returncode,0)
        self.assertFalse((self.bin/"created").exists())
        self.env["FAIL_LIST"]="1"
        self.assertNotEqual(self.run_script(ISSUE).returncode,0)
        self.assertFalse((self.bin/"created").exists())
    def test_issue_created_when_none_exists(self):
        self.stub("gh", """#!/bin/sh
if [ "$1 $2" = "issue list" ]; then exit 0; fi
echo created >> "$TEST_DIR/created"
""")
        self.assertEqual(self.run_script(ISSUE).returncode,0)
        self.assertEqual((self.bin/"created").read_text().strip(),"created")

if __name__ == "__main__":
    unittest.main()

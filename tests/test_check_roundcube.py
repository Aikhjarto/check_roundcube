"""Tests for check_roundcube: the plugin runs against a mock release list on localhost and a temporary Roundcube directory."""
import json
import os
import subprocess
import sys
import tempfile
import threading
import unittest
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
PLUGIN = os.path.join(os.path.dirname(HERE), "check_roundcube")

OK, WARNING, CRITICAL, UNKNOWN = 0, 1, 2, 3


def release(tag, days_ago=1, name=None, body="", prerelease=False, draft=False):
    when = datetime.now(timezone.utc) - timedelta(days=days_ago)
    return {"tag_name": tag, "name": name or "Roundcube %s" % tag, "body": body, "prerelease": prerelease,
            "draft": draft, "published_at": when.strftime("%Y-%m-%dT%H:%M:%SZ")}


class Mock:
    def __init__(self):
        self.releases = []
        self.status = 200
        self.raw = None
        mock = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                data = mock.raw if mock.raw is not None else json.dumps(mock.releases).encode()
                self.send_response(mock.status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = "http://127.0.0.1:%d/releases" % self.httpd.server_address[1]
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def close(self):
        self.httpd.shutdown()
        self.httpd.server_close()


class Base(unittest.TestCase):
    def setUp(self):
        self.mock = Mock()
        self.temp = tempfile.TemporaryDirectory()
        self.root = self.temp.name

    def tearDown(self):
        self.mock.close()
        self.temp.cleanup()

    def install(self, version):
        directory = os.path.join(self.root, "program", "include")
        os.makedirs(directory, exist_ok=True)
        with open(os.path.join(directory, "iniset.php"), "w") as handle:
            handle.write("<?php\n\ndefine('RCMAIL_VERSION', '%s');\n" % version)

    def run_check(self, *args, path=True):
        command = [sys.executable, "-B", PLUGIN, "-u", self.mock.url, "-t", "5"]
        if path:
            command += ["-p", self.root]
        result = subprocess.run(command + list(args), capture_output=True, text=True)
        return result.returncode, result.stdout.strip()


class VersionTests(Base):
    def test_current(self):
        self.install("1.7.5")
        self.mock.releases = [release("1.7.5"), release("1.7.4", 40), release("1.6.11", 20)]
        code, out = self.run_check()
        self.assertEqual(code, OK, out)
        self.assertIn("1.7.5 is the latest 1.7.x release", out)
        self.assertIn("releases_behind=0;;;0 days_behind=0;;;0", out)

    def test_update_available_is_warning(self):
        self.install("1.7.4")
        self.mock.releases = [release("1.7.6", 2), release("1.7.5", 9), release("1.7.4", 60)]
        code, out = self.run_check()
        self.assertEqual(code, WARNING, out)
        self.assertIn("1.7.4 is installed, 1.7.6 is available (2 releases behind)", out)
        self.assertIn("releases_behind=2;;;0 days_behind=9;;;0", out)

    def test_security_update_is_critical(self):
        self.install("1.7.4")
        self.mock.releases = [release("1.7.5", 1, name="Security update 1.7.5"), release("1.7.4", 30)]
        code, out = self.run_check()
        self.assertEqual(code, CRITICAL, out)
        self.assertIn("security update 1.7.5", out)

    def test_security_in_the_notes(self):
        self.install("1.7.4")
        self.mock.releases = [release("1.7.5", 1, body="## Fixed\n- Security: XSS in the message view\n- Fix a typo in Cybersecurity text")]
        self.assertEqual(self.run_check()[0], CRITICAL)
        self.assertEqual(self.run_check("--security-pattern", "does-not-occur")[0], WARNING)

    def test_word_security_alone_is_no_security_update(self):
        self.install("1.7.4")
        self.mock.releases = [release("1.7.5", 1, body="Improved the security of nothing; thanks to a Cybersecurity team")]
        self.assertEqual(self.run_check()[0], WARNING)

    def test_critical_days(self):
        self.install("1.7.4")
        self.mock.releases = [release("1.7.5", 20)]
        self.assertEqual(self.run_check()[0], WARNING)
        self.assertEqual(self.run_check("-c", "30")[0], WARNING)
        code, out = self.run_check("-c", "14")
        self.assertEqual(code, CRITICAL, out)
        self.assertIn("waiting for 20 days", out)

    def test_other_series_only_reported(self):
        self.install("1.6.10")
        self.mock.releases = [release("1.7.5", 3), release("1.6.10", 50)]
        code, out = self.run_check()
        self.assertEqual(code, OK, out)
        self.assertIn("a new series is available: 1.7.5", out)
        self.assertEqual(self.run_check("--warn-new-series")[0], WARNING)

    def test_older_series_does_not_count(self):
        self.install("1.7.5")
        self.mock.releases = [release("1.6.12", 1), release("1.7.5", 9)]
        self.assertEqual(self.run_check()[0], OK)

    def test_prerelease_draft_and_rc_are_ignored(self):
        self.install("1.7.5")
        self.mock.releases = [release("1.7.6", 1, prerelease=True), release("1.7.7", 1, draft=True),
                              release("1.7.8-rc", 1), release("1.7.5", 9)]
        self.assertEqual(self.run_check()[0], OK)

    def test_installed_option_and_git_suffix(self):
        self.mock.releases = [release("1.7.6", 1), release("1.7.5", 9)]
        self.assertEqual(self.run_check("-i", "1.7.5", path=False)[0], WARNING)
        self.install("1.7-git")
        self.assertEqual(self.run_check()[0], WARNING)


class ErrorTests(Base):
    def test_no_path_is_unknown(self):
        self.mock.releases = [release("1.7.5")]
        self.assertEqual(self.run_check(path=False)[0], UNKNOWN)

    def test_missing_version_file(self):
        code, out = self.run_check()
        self.assertEqual(code, UNKNOWN, out)
        self.assertIn("cannot read", out)

    def test_version_not_found_in_file(self):
        self.install("1.7.5")
        with open(os.path.join(self.root, "program", "include", "iniset.php"), "w") as handle:
            handle.write("<?php\n")
        self.assertIn("no RCMAIL_VERSION", self.run_check()[1])

    def test_rate_limit_and_errors_are_unknown(self):
        self.install("1.7.5")
        self.mock.status = 403
        code, out = self.run_check()
        self.assertEqual(code, UNKNOWN, out)
        self.assertIn("rate limit", out)
        self.mock.status = 500
        self.assertEqual(self.run_check()[0], UNKNOWN)

    def test_garbage_answer(self):
        self.install("1.7.5")
        self.mock.raw = b"<html>no json</html>"
        self.assertEqual(self.run_check()[0], UNKNOWN)
        self.mock.raw = b"[]"
        self.assertIn("no release found", self.run_check()[1])

    def test_unreachable_server(self):
        self.install("1.7.5")
        command = [sys.executable, "-B", PLUGIN, "-p", self.root, "-u", "http://127.0.0.1:9/releases", "-t", "3"]
        result = subprocess.run(command, capture_output=True, text=True)
        self.assertEqual(result.returncode, UNKNOWN, result.stdout)


class CommandLineTests(unittest.TestCase):
    def test_usage_error_is_unknown(self):
        result = subprocess.run([sys.executable, "-B", PLUGIN, "--bogus"], capture_output=True, text=True)
        self.assertEqual(result.returncode, UNKNOWN)

    def test_bad_pattern_is_unknown(self):
        result = subprocess.run([sys.executable, "-B", PLUGIN, "-i", "1.7.5", "--security-pattern", "("],
                                capture_output=True, text=True)
        self.assertEqual(result.returncode, UNKNOWN, result.stdout)

    def test_version(self):
        result = subprocess.run([sys.executable, "-B", PLUGIN, "-V"], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0)
        self.assertIn("check_roundcube", result.stdout)


if __name__ == "__main__":
    unittest.main()

"""Unit and integration tests for HN Freelance & Remote Radar Apify Actor."""

from __future__ import annotations

import asyncio
import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT_DIR))

from src import main as actor_main  # noqa: E402


def _mock_fetcher(url: str, timeout: int = 10):
    if url.endswith("/user/whoishiring.json"):
        return {"id": "whoishiring", "submitted": [1001, 1002, 1003]}
    if url.endswith("/item/1001.json"):
        return {
            "id": 1001,
            "type": "story",
            "title": "Ask HN: Who is hiring? (November 2026)",
            "kids": [2001, 2002, 2003, 2004],
        }
    if url.endswith("/item/1002.json"):
        return {
            "id": 1002,
            "type": "story",
            "title": "Ask HN: Who wants to be hired? (November 2026)",
            "kids": [],
        }
    if url.endswith("/item/1003.json"):
        return {
            "id": 1003,
            "type": "story",
            "title": "Ask HN: Freelancer? Seeking freelancer? (November 2026)",
            "kids": [3001, 3002],
        }
    if url.endswith("/jobstories.json"):
        return [4001, 4002]
    if url.endswith("/item/2001.json"):
        return {
            "id": 2001,
            "by": "acme_cto",
            "time": 1700000300,
            "text": (
                "Acme Labs | REMOTE | Python &amp; AI Automation Engineer (Contract)"
                "<p>We build LLM automation workflows with Python, FastAPI, Docker, and PostgreSQL."
                "<p>Email: hiring [at] acmelabs [dot] io "
                '<a href="https:&#x2F;&#x2F;acmelabs.io&#x2F;jobs&#x2F;python-ai" rel="nofollow">'
                "https:&#x2F;&#x2F;acmelabs.io&#x2F;jobs&#x2F;pyth...</a>"
            ),
        }
    if url.endswith("/item/2002.json"):
        return {
            "id": 2002,
            "by": "onsite_corp",
            "time": 1700000200,
            "text": (
                "OnsiteCorp | San Francisco | Onsite only | Python Engineer"
                "<p>No remote option. Stack: Python, AWS, React. "
                'Apply at jobs.onsitecorp.com or <a href="mailto:jobs@onsitecorp.com">jobs@onsitecorp.com</a>.'
            ),
        }
    if url.endswith("/item/2003.json"):
        return {"id": 2003, "deleted": True, "text": "Deleted"}
    if url.endswith("/item/2004.json"):
        return {
            "id": 2004,
            "by": "chef_co",
            "time": 1700000100,
            "text": "Culinary Startup | REMOTE | Pastry Chef<p>No tech keywords here.",
        }
    if url.endswith("/item/3001.json"):
        return {
            "id": 3001,
            "by": "indie_builder",
            "time": 1700000400,
            "text": (
                "SEEKING FREELANCER | Remote | Python Automation Script"
                "<p>Need a contractor for Playwright and AI scraping pipelines. "
                "Contact founder(at)indiebuilder.dev or https://indiebuilder.dev/brief"
            ),
        }
    if url.endswith("/item/3002.json"):
        return {
            "id": 3002,
            "by": "rust_dev",
            "time": 1700000050,
            "text": "SEEKING WORK | Remote | Rust & Go systems contractor<p>reach me at dev at rustshop dot net",
        }
    if url.endswith("/item/4001.json"):
        return {
            "id": 4001,
            "by": "yc_founder",
            "time": 1700000500,
            "title": "AutoFlow (YC W26) is hiring an AI Automation Engineer (Remote)",
            "url": "https://autoflow.example.com/careers",
            "text": "Tech stack: Python, TypeScript, Go, Docker.",
        }
    if url.endswith("/item/4002.json"):
        return {
            "id": 4002,
            "by": "dead_post",
            "dead": True,
            "title": "Dead job post",
        }
    raise ValueError(f"Unexpected URL in mock fetcher: {url}")


class TestHNFreelanceRadarActor(unittest.TestCase):
    def test_extract_email_handles_standard_mailto_and_obfuscated(self):
        self.assertEqual(
            actor_main.extract_email(
                '<a href="mailto:Talent@Company.IO">email</a>',
                "Contact us.",
            ),
            "talent@company.io",
        )
        self.assertEqual(
            actor_main.extract_email(
                "",
                "Reach out to hiring [at] acmelabs [dot] io for details.",
            ),
            "hiring@acmelabs.io",
        )
        self.assertEqual(
            actor_main.extract_email(
                "",
                "Ping dev at rustshop dot net anytime.",
            ),
            "dev@rustshop.net",
        )
        # Ensure normal English prose "Apply at domain.com" is not misparsed as an email.
        self.assertIsNone(
            actor_main.extract_email("", "Apply at careers.example.com today.")
        )

    def test_extract_urls_prefers_untruncated_href_and_deduplicates(self):
        raw = (
            'See <a href="https:&#x2F;&#x2F;acmelabs.io&#x2F;jobs&#x2F;python-ai">'
            "https:&#x2F;&#x2F;acmelabs.io&#x2F;jobs&#x2F;pyth...</a> "
            "and https://acmelabs.io/jobs/python-ai."
        )
        clean = actor_main.html_to_text(raw)
        urls = actor_main.extract_urls(
            raw,
            clean,
            extra_url="https://acmelabs.io/jobs/python-ai",
            self_id=2001,
        )
        self.assertEqual(urls, ["https://acmelabs.io/jobs/python-ai"])

    def test_extract_tech_stack_boundaries(self):
        text = "Going to build an email tool in Python, C++, .NET, PostgreSQL, and Go."
        stack = actor_main.extract_tech_stack(text)
        self.assertEqual(stack, ["Python", "Go", "C++", ".NET", "PostgreSQL"])
        self.assertNotIn("AI", stack)

    def test_detect_remote(self):
        self.assertTrue(actor_main.detect_remote("Acme | REMOTE (EU/US) | Python"))
        self.assertFalse(actor_main.detect_remote("San Francisco | Onsite only | No remote"))
        self.assertTrue(actor_main.detect_remote("Hybrid or remote ok for senior hires"))

    def test_normalize_config(self):
        cfg = actor_main.normalize_config(
            {"keywords": "python, ai , ", "remoteOnly": 1, "maxItems": 999}
        )
        self.assertEqual(cfg["keywords"], ["python", "ai"])
        self.assertTrue(cfg["remoteOnly"])
        self.assertEqual(cfg["maxItems"], 500)

    def test_scan_hn_opportunities_all_sources_and_remote_filter(self):
        all_matches = actor_main.scan_hn_opportunities(
            keywords=["python", "automation", "ai"],
            remote_only=False,
            max_items=10,
            fetcher=_mock_fetcher,
        )
        ids = {item["id"] for item in all_matches}
        self.assertEqual(ids, {"hn:2001", "hn:2002", "hn:3001", "hn:4001"})

        remote_matches = actor_main.scan_hn_opportunities(
            keywords=["python", "automation", "ai"],
            remote_only=True,
            max_items=10,
            fetcher=_mock_fetcher,
        )
        remote_ids = {item["id"] for item in remote_matches}
        self.assertEqual(remote_ids, {"hn:2001", "hn:3001", "hn:4001"})
        by_id = {item["id"]: item for item in remote_matches}
        self.assertEqual(by_id["hn:2001"]["email"], "hiring@acmelabs.io")
        self.assertEqual(by_id["hn:3001"]["email"], "founder@indiebuilder.dev")
        self.assertIn("Playwright", by_id["hn:3001"]["tech_stack"])
        self.assertIn("https://autoflow.example.com/careers", by_id["hn:4001"]["urls"])

    def test_standalone_cli_outputs_valid_json_and_required_fields(self):
        with tempfile.TemporaryDirectory() as tmp:
            out_file = Path(tmp) / "opportunities.json"
            stdout_buf = io.StringIO()
            stderr_buf = io.StringIO()
            with (
                patch.object(actor_main, "fetch_json", side_effect=_mock_fetcher),
                contextlib.redirect_stdout(stdout_buf),
                contextlib.redirect_stderr(stderr_buf),
            ):
                rc = actor_main.main(
                    [
                        "--standalone",
                        "--keywords",
                        "python",
                        "automation",
                        "ai",
                        "--remote-only",
                        "--max-items",
                        "2",
                        "--out",
                        str(out_file),
                    ]
                )
            self.assertEqual(rc, 0)
            self.assertTrue(out_file.exists())
            stdout_items = json.loads(stdout_buf.getvalue())
            file_items = json.loads(out_file.read_text(encoding="utf-8"))
            self.assertEqual(stdout_items, file_items)
            self.assertEqual(len(file_items), 2)
            required_keys = (
                "title",
                "author",
                "email",
                "urls",
                "tech_stack",
                "remote",
                "text_snippet",
                "hn_url",
                "created_utc",
            )
            for item in file_items:
                for key in required_keys:
                    self.assertIn(key, item)

    def test_apify_actor_runtime_pushes_dataset(self):
        pushed: list[list[dict]] = []

        class FakeLog:
            def info(self, msg: str) -> None:
                return None

        class FakeActor:
            log = FakeLog()

            async def __aenter__(self):
                return self

            async def __aexit__(self, exc_type, exc, tb):
                return False

            async def get_input(self):
                return {
                    "keywords": ["python", "automation", "ai"],
                    "remoteOnly": True,
                    "maxItems": 3,
                }

            async def push_data(self, items):
                pushed.append(items)

        with (
            patch.object(actor_main, "Actor", FakeActor()),
            patch.object(actor_main, "fetch_json", side_effect=_mock_fetcher),
        ):
            rc = asyncio.run(actor_main.run_apify_actor())

        self.assertEqual(rc, 0)
        self.assertEqual(len(pushed), 1)
        self.assertEqual(len(pushed[0]), 3)
        self.assertTrue(all(item["remote"] for item in pushed[0]))

    def test_actor_metadata_and_utf8_no_bom(self):
        files_to_check = [
            ROOT_DIR / ".actor" / "actor.json",
            ROOT_DIR / ".actor" / "input_schema.json",
            ROOT_DIR / "Dockerfile",
            ROOT_DIR / "requirements.txt",
            ROOT_DIR / "README.md",
            ROOT_DIR / "src" / "__init__.py",
            ROOT_DIR / "src" / "main.py",
            ROOT_DIR / "tests" / "test_hn_actor.py",
        ]
        for path in files_to_check:
            raw = path.read_bytes()
            self.assertFalse(raw.startswith(b"\xef\xbb\xbf"), f"BOM found in {path}")
            raw.decode("utf-8")

        actor_json = json.loads((ROOT_DIR / ".actor" / "actor.json").read_text(encoding="utf-8"))
        input_schema = json.loads(
            (ROOT_DIR / ".actor" / "input_schema.json").read_text(encoding="utf-8")
        )
        self.assertEqual(actor_json["actorSpecification"], 1)
        self.assertEqual(actor_json["input"], "./input_schema.json")
        self.assertEqual(actor_json["dockerfile"], "../Dockerfile")
        for field in ("keywords", "remoteOnly", "maxItems"):
            self.assertIn(field, input_schema["properties"])


if __name__ == "__main__":
    unittest.main()

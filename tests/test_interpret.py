"""Tests for Tier 2b INTERPRET (docs/design/RECORD-PROTOCOL.md).

These are deterministic: the model is stubbed (`call_model` is injected), so no live
provider is needed. The live small-model call (local llama-swap `flint`) is exercised
manually; see the note in `hive/interpret.py`. The point of the stub is to prove the
*contract*: a model that returns verbatim values produces findings that `verify`
accepts, and the shared write path stores them (superseding by key).
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from hive.core.store import init_hive
from hive.research import interpret, record
from hive.research.commands import write_record as _write_record


@pytest.fixture
def root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    for key, value in {
        "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.com",
        "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.com",
        "HIVE_CACHE": str(tmp_path / "cache"),
    }.items():
        monkeypatch.setenv(key, value)
    path = tmp_path / "hive"
    init_hive(path)
    return path


def _work(tmp_path: Path) -> None:
    (tmp_path / "config.yaml").write_text("CACHE_HOST: cache-02.payments.internal:6381\nRETRY_LIMIT: 3\n")
    (tmp_path / "worker.py").write_text("TIMEOUT = 90\nMAX_RETRIES = 5\n")


def _caps() -> list[dict[str, object]]:
    return [
        {"key": "config.yaml", "claim": "read", "evidence": ["config.yaml"], "values": []},
        {"key": "worker.py", "claim": "read", "evidence": ["worker.py"], "values": []},
    ]


# ── the bounded prompt ────────────────────────────────────────────────────────

def test_build_prompt_includes_bounded_sources(tmp_path: Path) -> None:
    _work(tmp_path)
    p = interpret.build_prompt(_caps(), tmp_path, max_bytes=100)
    assert "config.yaml" in p and "CACHE_HOST" in p and "TIMEOUT" in p


def test_build_prompt_truncates_each_file(tmp_path: Path) -> None:
    (tmp_path / "big.py").write_text("X = 1\n" + "# pad\n" * 500)
    p = interpret.build_prompt([{"key": "big.py", "evidence": ["big.py"], "values": []}], tmp_path, max_bytes=40)
    assert p.count("# pad") < 20  # the file is capped, not dumped whole (500 -> a handful)


# ── the model-output parser ───────────────────────────────────────────────────

def test_parse_findings_plain() -> None:
    assert interpret.parse_findings('[{"key": "a", "claim": "x"}]') == [{"key": "a", "claim": "x"}]


def test_parse_findings_tolerates_code_fence() -> None:
    assert interpret.parse_findings('```json\n[{"key": "a"}]\n```') == [{"key": "a"}]


def test_parse_findings_garbage_is_empty() -> None:
    assert interpret.parse_findings("sorry, I cannot produce JSON") == []


# ── the contract: verbatim values -> verify accepts ───────────────────────────

def _stub_model(prompt: str) -> str:
    """Mimic a (perfect) model: verbatim values copied from the sources."""
    return json.dumps([
        {"key": "config.yaml", "claim": "cache host", "evidence": ["config.yaml"],
         "values": [{"key": "CACHE_HOST", "value": "cache-02.payments.internal:6381", "source": "config.yaml"}]},
        {"key": "worker.py", "claim": "timeout", "evidence": ["worker.py"],
         "values": [{"key": "TIMEOUT", "value": "90", "source": "worker.py"}]},
    ])


def test_interpret_stub_yields_verifiable_findings(tmp_path: Path) -> None:
    _work(tmp_path)
    findings = interpret.interpret(_caps(), tmp_path, call_model=_stub_model)
    assert len(findings) == 2
    for f in findings:
        assert record.verify(f, tmp_path) == [], f


def test_interpret_rejects_a_paraphrased_value(tmp_path: Path) -> None:
    # the model paraphrases instead of copying verbatim -> verify catches it
    _work(tmp_path)
    bad = json.dumps([
        {"key": "config.yaml", "claim": "cache host", "evidence": ["config.yaml"],
         "values": [{"key": "CACHE_HOST", "value": "the payments cache on port 6381", "source": "config.yaml"}]},
    ])
    findings = interpret.interpret(_caps(), tmp_path, call_model=lambda _p: bad)
    assert record.verify(findings[0], tmp_path) != []  # not a verbatim substring


def test_interpret_then_write_stores_and_supersedes(root: Path, tmp_path: Path) -> None:
    _work(tmp_path)
    findings = interpret.interpret(_caps(), tmp_path, call_model=_stub_model)
    doc = {"project": "payments", "findings": findings}
    report = _write_record(doc, root, tmp_path)
    assert report["verified"] == 2 and report["failed"] == 0
    assert set(report["written"]) == {"config.yaml", "worker.py"}
    # a re-interpret of the same captures supersedes in place (updated), never duplicates
    report2 = _write_record(doc, root, tmp_path)
    assert report2["updated"] == ["config.yaml", "worker.py"]
    from hive.research import api
    assert "cache-02.payments.internal:6381" in api.read_text(root, "config.yaml")

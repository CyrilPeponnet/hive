"""Tests for the record kernel: `verify` makes a record checkable.

Honest scope: `verify` catches the *mechanical* failures — a missing slot, dangling
evidence, a value that doesn't match its source. It does NOT catch a
confidently-wrong claim with valid evidence (the semantic limit, noted in
docs/design/RECORD-PROTOCOL.md). These tests pin the mechanical contract.

`verify` lives in hive (it validates *hive* records); the context manager consumes it.
"""
import os
from pathlib import Path

from hive.research.record import verify

VALUE = "cache-02.payments.internal:6381"


def _setup(tmp_path: Path) -> Path:
    os.environ.update(
        GIT_AUTHOR_NAME="t", GIT_COMMITTER_NAME="t",
        GIT_AUTHOR_EMAIL="t@e.com", GIT_COMMITTER_EMAIL="t@e.com",
    )
    from hive.core import store
    from hive.research import api

    hive = tmp_path / "hive"
    store.init_hive(hive)
    (tmp_path / "config.yaml").write_text(f"CACHE_HOST: {VALUE}\n")
    api.add(hive, "payments/cache-host", "Cache moved", "desc", "repoint CACHE_HOST", trigger="t")
    return hive


def test_good_record_passes(tmp_path):
    hive = _setup(tmp_path)
    rec = {
        "claim": "cache host is cache-02",
        "evidence": ["payments/cache-host", "config.yaml"],
        "values": [{"key": "CACHE_HOST", "value": VALUE, "source": "config.yaml"}],
    }
    assert verify(rec, tmp_path, hive=hive) == []


def test_missing_claim_is_flagged(tmp_path):
    hive = _setup(tmp_path)
    rec = {"evidence": ["payments/cache-host"]}
    assert any("missing: claim" in f for f in verify(rec, tmp_path, hive=hive))


def test_dangling_evidence_is_flagged(tmp_path):
    hive = _setup(tmp_path)
    rec = {"claim": "x", "evidence": ["nope/missing"]}
    assert any("evidence does not resolve" in f for f in verify(rec, tmp_path, hive=hive))


def test_value_not_in_source_is_flagged(tmp_path):
    hive = _setup(tmp_path)
    rec = {
        "claim": "x",
        "evidence": ["payments/cache-host"],
        "values": [{"key": "CACHE_HOST", "value": "cache-99.wrong", "source": "config.yaml"}],
    }
    assert any("value not in source" in f for f in verify(rec, tmp_path, hive=hive))


def test_value_from_a_hive_item(tmp_path):
    hive = _setup(tmp_path)
    rec = {
        "claim": "x",
        "evidence": ["payments/cache-host"],
        "values": [{"key": "k", "value": "repoint CACHE_HOST", "source": "payments/cache-host"}],
    }
    assert verify(rec, tmp_path, hive=hive) == []


def test_file_evidence_with_line_anchor(tmp_path):
    hive = _setup(tmp_path)
    rec = {"claim": "x", "evidence": ["config.yaml:1"]}
    assert verify(rec, tmp_path, hive=hive) == []

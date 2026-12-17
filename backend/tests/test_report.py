import csv
import io
import json

import pytest

from deplens.report import build_report_data, render_csv, render_json, render_markdown


@pytest.fixture
def report(db):
    pid = db.upsert_project("fictional-app", "/synthetic/app")
    summary = {"total": 2, "direct": 1, "transitive": 1, "vulnerable_packages": 1,
               "outdated": 1}
    sid = db.execute(
        "INSERT INTO scans(project_id, created_at, status, online, lockfile_format, "
        "health_score, health_grade, health_confidence, summary_json) "
        "VALUES (?,?,?,?,?,?,?,?,?)",
        (pid, 1700000000, "completed", 0, "v3", 72, "B", "low", json.dumps(summary)),
    ).lastrowid
    db.executemany(
        "INSERT INTO packages(scan_id, node_id, name, version, is_direct, scope, depth, "
        "dependents, latest, update_type, max_severity, vuln_count) "
        "VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
        [
            (sid, "z@1", "z-direct", "1.0.0", 1, "prod", 1, 0, None, None, None, 0),
            (sid, "a@1", "a-child", "1.0.0", 0, "prod", 2, 1, "1.0.1", "patch", "high", 1),
        ],
    )
    db.execute(
        "INSERT INTO vulnerabilities(scan_id, package, installed_version, osv_id, severity, "
        "summary, fixed_version) VALUES (?,?,?,?,?,?,?)",
        (sid, "a-child", "1.0.0", "TEST-ADVISORY", "high", "Synthetic finding", "1.0.1"),
    )
    return build_report_data(db, sid)


def test_build_report_data(report):
    assert report["project"]["name"] == "fictional-app"
    assert report["scan"]["online"] is False
    assert report["scan"]["health_score"] == 72
    assert report["summary"]["total"] == 2
    assert [p["name"] for p in report["packages"]] == ["z-direct", "a-child"]
    assert report["vulnerabilities"][0]["osv_id"] == "TEST-ADVISORY"
    assert any("UNKNOWN (not secure)" in item for item in report["limitations"])


def test_report_markdown(report):
    rendered = render_markdown(report)
    assert "# DepLens Report — fictional-app" in rendered
    assert "| Total dependencies | 2 |" in rendered
    assert "| Direct | 1 |" in rendered
    assert "| Transitive | 1 |" in rendered
    assert "| a-child | 1.0.0 | high | TEST-ADVISORY | 1.0.1 |" in rendered
    assert "## Limitations" in rendered
    assert "UNKNOWN (not secure)" in rendered


def test_report_csv(report):
    reader = csv.DictReader(io.StringIO(render_csv(report)))
    rows = list(reader)
    assert reader.fieldnames == [
        "name", "version", "latest", "type", "scope", "depth", "dependents",
        "license", "license_verdict", "update_type", "usage_status",
        "maintenance_status", "max_severity", "vuln_count",
    ]
    assert len(rows) == 2
    assert rows[0]["type"] == "direct"
    assert rows[0]["latest"] == ""
    assert rows[1]["name"] == "a-child"
    assert rows[1]["type"] == "transitive"
    assert rows[1]["max_severity"] == "high"
    assert rows[1]["vuln_count"] == "1"


def test_report_json(report):
    decoded = json.loads(render_json(report))
    assert decoded == report
    assert decoded["summary"]["vulnerable_packages"] == 1
    assert decoded["vulnerabilities"][0]["fixed_version"] == "1.0.1"


def test_unknown_scan(db):
    with pytest.raises(ValueError, match="Scan #999 not found"):
        build_report_data(db, 999)

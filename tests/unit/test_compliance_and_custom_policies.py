"""Self-check for HIPAA/RBI rule packs and custom user-authored policies."""
from pathlib import Path

from common.config import load_config, list_available_rule_packs
from agents.a2_well_architected.checks import run_deterministic_checks
from parser.canonical.model import CanonicalModel, Node

PROJECT_ROOT = Path(__file__).resolve().parents[2]


def test_hipaa_and_rbi_packs_listed():
    ids = {p["pack_id"] for p in list_available_rule_packs(PROJECT_ROOT)}
    assert {"aws_well_architected", "hipaa", "rbi"} <= ids


def test_hipaa_pack_flags_unencrypted_datastore():
    config = load_config(PROJECT_ROOT, pack_ids=["hipaa"])
    model = CanonicalModel(nodes=[
        Node(id="db1", label="Patient DB", type="datastore", aws_service="rds", encryption_at_rest=False),
    ])
    model.build_index()
    findings = run_deterministic_checks(model, config.all_rules())
    assert any(f.rule_id == "HIPAA-164.312-a2iv-enc" for f in findings)


def test_custom_policy_is_enforced():
    custom_rules = [{
        "id": "CUSTOM-1",
        "title": "No public compute nodes",
        "severity": "HIGH",
        "check_type": "deterministic",
        "check_attribute": "public_exposure",
        "check_node_types": ["compute"],
        "condition": "must be false",
        "recommendation": "Make it private.",
    }]
    config = load_config(PROJECT_ROOT, pack_ids=["aws_well_architected"], custom_rules=custom_rules)
    model = CanonicalModel(nodes=[
        Node(id="web1", label="Web Server", type="compute", aws_service="ec2", public_exposure=True),
    ])
    model.build_index()
    findings = run_deterministic_checks(model, config.all_rules())
    assert any(f.rule_id == "CUSTOM-1" and f.rule_pack == "custom" for f in findings)


if __name__ == "__main__":
    test_hipaa_and_rbi_packs_listed()
    test_hipaa_pack_flags_unencrypted_datastore()
    test_custom_policy_is_enforced()
    print("OK")

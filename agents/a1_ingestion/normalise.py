"""Label/icon → canonical normalisation for the A1 ingestion agent.

Applies post-parse enrichment: marks UNKNOWN attributes, resolves
ambiguous types using the ontology, and flags items for LLM review.
"""
from __future__ import annotations

import re
from typing import List

from parser.canonical.model import CanonicalModel, Node
from common.types import Finding, Severity


_SENSITIVE_DATA_PATTERNS = [
    re.compile(r"\bpii\b|\bpersonal\b|\bcustomer.?data\b", re.I),
    re.compile(r"\bcredit.?card\b|\bpayment\b|\bpci\b", re.I),
    re.compile(r"\bhealth\b|\bphi\b|\bhipaa\b", re.I),
    re.compile(r"\bpassword\b|\bsecret\b|\bcredential\b", re.I),
]

_PUBLIC_PATTERNS = re.compile(r"\bpublic\b|\binternet.?facing\b|\bopen\b", re.I)
_PRIVATE_PATTERNS = re.compile(r"\bprivate\b|\binternal\b", re.I)


def enrich_node(node: Node, model: CanonicalModel) -> List[Finding]:
    """Apply normalisation rules to a node, returning any ingestion-level findings."""
    findings: List[Finding] = []

    # Infer data classification from label
    if node.data_classification_handled is None:
        for pattern in _SENSITIVE_DATA_PATTERNS:
            if pattern.search(node.label):
                node.data_classification_handled = "sensitive"
                break

    # Propagate public/private from label if ontology didn't set it
    if node.public_exposure is None:
        if _PUBLIC_PATTERNS.search(node.label):
            node.public_exposure = True
        elif _PRIVATE_PATTERNS.search(node.label):
            node.public_exposure = False
        else:
            # Remain UNKNOWN — already recorded in model.unknowns by parser
            pass

    return findings


def normalise_model(model: CanonicalModel) -> List[Finding]:
    """Run all normalisation over the full model.

    Returns ingestion-level findings (e.g., unlabelled node warnings).
    Does NOT produce security findings — that's A2's job.
    """
    findings: List[Finding] = []
    for node in model.nodes:
        findings.extend(enrich_node(node, model))
    return findings

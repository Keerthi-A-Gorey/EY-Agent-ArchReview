"""Ontology mapping: icon/label → AWS service type.

Covers ~20 core AWS services.  All matching is case-insensitive and uses
substring / keyword matching so partial labels still resolve.
"""
from __future__ import annotations

import re
from typing import Optional, Tuple

# (node_type, aws_service_id)
_LABEL_RULES: list[Tuple[re.Pattern, str, str]] = [
    # compute
    (re.compile(r"\bec2\b|\binstance\b|\bweb.?server\b|\bapp.?server\b", re.I), "compute", "ec2"),
    (re.compile(r"\blambda\b|\bfunction\b", re.I), "compute", "lambda"),
    (re.compile(r"\becs\b|\bfargate\b|\bcontainer\b", re.I), "compute", "ecs"),
    (re.compile(r"\beks\b|\bkubernetes\b|\bk8s\b", re.I), "compute", "eks"),
    (re.compile(r"\bbeanstalk\b", re.I), "compute", "elasticbeanstalk"),
    # storage
    (re.compile(r"\bs3\b|\bbucket\b|\bobject.?stor", re.I), "storage", "s3"),
    (re.compile(r"\befs\b|\belastic.?file\b", re.I), "storage", "efs"),
    (re.compile(r"\bebs\b|\belastic.?block\b", re.I), "storage", "ebs"),
    (re.compile(r"\bglacier\b", re.I), "storage", "glacier"),
    # datastore
    (re.compile(r"\brds\b|\brelational.?db\b|\bmysql\b|\bpostgres\b|\baurora\b", re.I), "datastore", "rds"),
    (re.compile(r"\bdynamo\b|\bdynamodb\b", re.I), "datastore", "dynamodb"),
    (re.compile(r"\belasticache\b|\bredis\b|\bmemcached\b", re.I), "datastore", "elasticache"),
    (re.compile(r"\bredshift\b|\bdata.?warehouse\b", re.I), "datastore", "redshift"),
    (re.compile(r"\bopensearch\b|\belasticsearch\b|\bes\b", re.I), "datastore", "opensearch"),
    # network
    (re.compile(r"\bvpc\b|\bvirtual.?private.?cloud\b", re.I), "network", "vpc"),
    (re.compile(r"\bsubn?et\b", re.I), "network", "subnet"),
    (re.compile(r"\balb\b|\bnlb\b|\bload.?bal", re.I), "network", "elb"),
    (re.compile(r"\bcloudfront\b|\bcdn\b", re.I), "network", "cloudfront"),
    (re.compile(r"\bapi.?gateway\b|\bapigw\b", re.I), "network", "apigateway"),
    (re.compile(r"\broute.?53\b|\bdns\b", re.I), "network", "route53"),
    (re.compile(r"\bnat.?gateway\b|\bnat\b", re.I), "network", "nat"),
    (re.compile(r"\binternet.?gateway\b|\bigw\b", re.I), "network", "igw"),
    # identity
    (re.compile(r"\biam\b|\bidentity\b|\brole\b", re.I), "identity", "iam"),
    (re.compile(r"\bcognito\b", re.I), "identity", "cognito"),
    # queue / messaging
    (re.compile(r"\bsqs\b|\bqueue\b", re.I), "queue", "sqs"),
    (re.compile(r"\bsns\b|\btopic\b|\bnotif", re.I), "queue", "sns"),
    (re.compile(r"\bkinesis\b|\bstream\b", re.I), "queue", "kinesis"),
    (re.compile(r"\bmsk\b|\bkafka\b", re.I), "queue", "msk"),
    # external
    (re.compile(r"\binternet\b|\buser\b|\bclient\b|\bbrowser\b|\bexternal\b", re.I), "external", "internet"),
    # managed-service catch-alls
    (re.compile(r"\bcloudwatch\b|\bmonitoring\b", re.I), "managed-service", "cloudwatch"),
    (re.compile(r"\bsecretsmanager\b|\bsecrets.?manager\b", re.I), "managed-service", "secretsmanager"),
    (re.compile(r"\bkms\b|\bkey.?management\b", re.I), "managed-service", "kms"),
    (re.compile(r"\bwaf\b", re.I), "managed-service", "waf"),
    (re.compile(r"\bshield\b", re.I), "managed-service", "shield"),
]

# draw.io shape style → (node_type, aws_service)  (partial key matching)
_STYLE_RULES: list[Tuple[str, str, str]] = [
    ("mxgraph.aws4.resourceIcon;resIcon=mxgraph.aws4.rds", "datastore", "rds"),
    ("mxgraph.aws4.resourceIcon;resIcon=mxgraph.aws4.s3", "storage", "s3"),
    ("mxgraph.aws4.resourceIcon;resIcon=mxgraph.aws4.ec2", "compute", "ec2"),
    ("mxgraph.aws4.resourceIcon;resIcon=mxgraph.aws4.lambda", "compute", "lambda"),
    ("mxgraph.aws4.resourceIcon;resIcon=mxgraph.aws4.dynamo_db", "datastore", "dynamodb"),
    ("mxgraph.aws4.resourceIcon;resIcon=mxgraph.aws4.elb", "network", "elb"),
    ("mxgraph.aws4.resourceIcon;resIcon=mxgraph.aws4.cloudfront", "network", "cloudfront"),
    ("mxgraph.aws4.resourceIcon;resIcon=mxgraph.aws4.api_gateway", "network", "apigateway"),
    ("mxgraph.aws4.resourceIcon;resIcon=mxgraph.aws4.sqs", "queue", "sqs"),
    ("mxgraph.aws4.resourceIcon;resIcon=mxgraph.aws4.sns", "queue", "sns"),
    ("mxgraph.aws4.resourceIcon;resIcon=mxgraph.aws4.iam", "identity", "iam"),
    ("mxgraph.aws4.resourceIcon;resIcon=mxgraph.aws4.kinesis_streams", "queue", "kinesis"),
    ("mxgraph.aws4.resourceIcon;resIcon=mxgraph.aws4.cloudwatch", "managed-service", "cloudwatch"),
    ("mxgraph.aws4.resourceIcon;resIcon=mxgraph.aws4.kms", "managed-service", "kms"),
    ("shape=mxgraph.aws4.internet_gateway", "network", "igw"),
    ("shape=mxgraph.aws4.internet_alt1", "external", "internet"),
    ("shape=mxgraph.aws4.internet_alt2", "external", "internet"),
    ("shape=mxgraph.aws4.user", "external", "internet"),
]


def classify_by_label(label: str) -> Tuple[str, Optional[str]]:
    """Return (node_type, aws_service) from a node label.

    Falls back to ("unknown", None) if no rule matches.
    """
    for pattern, node_type, aws_service in _LABEL_RULES:
        if pattern.search(label):
            return node_type, aws_service
    return "unknown", None


def classify_by_style(style: str) -> Tuple[str, Optional[str]]:
    """Return (node_type, aws_service) from a draw.io style string."""
    style_lower = style.lower()
    for style_key, node_type, aws_service in _STYLE_RULES:
        if style_key.lower() in style_lower:
            return node_type, aws_service
    return "unknown", None


def classify_node(label: str, style: str = "") -> Tuple[str, Optional[str]]:
    """Classify a node using style first, then label.

    Returns (node_type, aws_service).
    """
    if style:
        node_type, aws_service = classify_by_style(style)
        if node_type != "unknown":
            return node_type, aws_service
    return classify_by_label(label)

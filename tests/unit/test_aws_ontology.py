"""Unit tests for the AWS service ontology classifier."""
from __future__ import annotations

import pytest

from ontology.aws_services import classify_by_label, classify_by_style, classify_node


class TestClassifyByLabel:
    @pytest.mark.parametrize("label,expected_type,expected_svc", [
        ("RDS Database", "datastore", "rds"),
        ("rds-prod", "datastore", "rds"),
        ("Aurora MySQL Cluster", "datastore", "rds"),
        ("S3 Bucket", "storage", "s3"),
        ("S3-Unencrypted", "storage", "s3"),
        ("EC2 Instance", "compute", "ec2"),
        ("Web Server", "compute", "ec2"),
        ("Lambda Function", "compute", "lambda"),
        ("SQS Queue", "queue", "sqs"),
        ("SNS Topic", "queue", "sns"),
        ("Internet", "external", "internet"),
        ("Client Browser", "external", "internet"),
        ("DynamoDB Table", "datastore", "dynamodb"),
        ("ElastiCache Redis", "datastore", "elasticache"),
        ("EKS Cluster", "compute", "eks"),
        ("ALB Load Balancer", "network", "elb"),
        ("CloudFront CDN", "network", "cloudfront"),
        ("API Gateway", "network", "apigateway"),
        ("IAM Role", "identity", "iam"),
        ("KMS Key", "managed-service", "kms"),
    ])
    def test_label_classification(self, label, expected_type, expected_svc):
        node_type, aws_service = classify_by_label(label)
        assert node_type == expected_type, f"Expected type {expected_type} for '{label}', got {node_type}"
        assert aws_service == expected_svc, f"Expected service {expected_svc} for '{label}', got {aws_service}"

    def test_unknown_label_returns_unknown(self):
        node_type, aws_service = classify_by_label("Some Unknown Box")
        assert node_type == "unknown"
        assert aws_service is None


class TestClassifyByStyle:
    def test_rds_style(self):
        style = "shape=mxgraph.aws4.resourceIcon;resIcon=mxgraph.aws4.rds;fillColor=#C7131F"
        node_type, svc = classify_by_style(style)
        assert node_type == "datastore"
        assert svc == "rds"

    def test_s3_style(self):
        style = "shape=mxgraph.aws4.resourceIcon;resIcon=mxgraph.aws4.s3"
        node_type, svc = classify_by_style(style)
        assert node_type == "storage"
        assert svc == "s3"

    def test_unknown_style(self):
        node_type, svc = classify_by_style("shape=rectangle")
        assert node_type == "unknown"


class TestClassifyNode:
    def test_style_takes_priority_over_label(self):
        # Style says EC2, label says "Database" — style wins
        style = "shape=mxgraph.aws4.resourceIcon;resIcon=mxgraph.aws4.ec2"
        node_type, svc = classify_node("Database Server", style)
        assert node_type == "compute"
        assert svc == "ec2"

    def test_falls_back_to_label_on_unknown_style(self):
        node_type, svc = classify_node("RDS Database", "shape=rectangle")
        assert node_type == "datastore"
        assert svc == "rds"

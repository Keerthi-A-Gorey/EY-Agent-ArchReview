from reporting.cost_estimator import build_cost_report, extract_components


def test_extract_components_from_architecture_nodes():
    architecture = {
        "nodes": [
            {"label": "EC2 Web Server", "type": "compute", "aws_service": "ec2"},
            {"label": "RDS Database", "type": "datastore", "aws_service": "rds"},
            {"label": "S3 Bucket", "type": "storage", "aws_service": "s3"},
        ]
    }

    components = extract_components(architecture)

    assert len(components) == 3
    assert components[0]["type"] == "compute"
    assert any(component["name"] == "RDS Database" for component in components)


def test_build_cost_report_scales_with_user_count():
    architecture = {
        "nodes": [
            {"label": "API Gateway", "type": "network"},
            {"label": "App Server", "type": "compute"},
            {"label": "Managed PostgreSQL", "type": "datastore"},
            {"label": "Object Storage", "type": "storage"},
        ]
    }

    report = build_cost_report(architecture, estimated_users=10000)

    assert report["estimated_users"] == 10000
    assert report["monthly_costs"]["aws"]["total"] > 0
    assert report["yearly_costs"]["azure"]["total"] == report["monthly_costs"]["azure"]["total"] * 12
    assert report["multi_cloud_strategy"]["summary"]

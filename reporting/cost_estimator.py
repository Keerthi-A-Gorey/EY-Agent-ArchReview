# Complete cost_estimator.py
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List

BASE_DIR = Path(__file__).parent

def load_pricing(filename: str) -> Dict[str, Any]:
    with open(BASE_DIR / filename, "r", encoding="utf-8") as f:
        return json.load(f)

PRICING = {
    "aws": load_pricing("aws_pricing.json"),
    "azure": load_pricing("azure_pricing.json"),
    "gcp": load_pricing("gcp_pricing.json"),
}

SERVICE_MAPPING = {
    "ec2":{"aws":"EC2","azure":"Virtual Machine","gcp":"Compute Engine"},
    "s3":{"aws":"S3","azure":"Blob Storage","gcp":"Cloud Storage"},
    "rds":{"aws":"RDS","azure":"Azure SQL Database","gcp":"Cloud SQL"},
    "dynamodb":{"aws":"DynamoDB","azure":"Cosmos DB","gcp":"Firestore"},
    "lambda":{"aws":"Lambda","azure":"Azure Functions","gcp":"Cloud Functions"},
    "eks":{"aws":"EKS","azure":"AKS","gcp":"GKE"},
    "ecs":{"aws":"ECS","azure":"Container Apps","gcp":"Cloud Run"},
    "cloudfront":{"aws":"CloudFront","azure":"Azure CDN","gcp":"Cloud CDN"},
    "alb":{"aws":"Application Load Balancer","azure":"Application Gateway","gcp":"HTTP Load Balancer"},
    "elb":{"aws":"Elastic Load Balancer","azure":"Load Balancer","gcp":"Network Load Balancer"},
    "apigateway":{"aws":"API Gateway","azure":"API Management","gcp":"API Gateway"},
    "elasticache":{"aws":"ElastiCache","azure":"Azure Cache for Redis","gcp":"Memorystore"},
    "glue":{"aws":"Glue","azure":"Data Factory","gcp":"Dataflow"},
    "athena":{"aws":"Athena","azure":"Synapse Serverless","gcp":"BigQuery"},
}

def extract_components(architecture: Dict[str, Any]) -> List[Dict[str, Any]]:
    components=[]
    for node in architecture.get("nodes",[]):
        if not isinstance(node,dict):
            continue
        components.append({
            "name":node.get("label") or node.get("id") or "Unnamed Component",
            "type":node.get("type","unknown"),
            "service":(node.get("aws_service") or "").strip().lower()
        })
    return components

def estimate_service_cost(cloud:str,service_name:str,estimated_users:int)->float:
    multiplier=max(1.0,estimated_users/1000)
    service_name=(service_name or "").strip().lower()
    if service_name not in SERVICE_MAPPING:
        return round(50*multiplier,2)
    cloud_service=SERVICE_MAPPING[service_name][cloud]
    service=PRICING[cloud]["services"].get(cloud_service)
    if service is None:
        return round(50*multiplier,2)
    pricing=service["pricing"]
    if "monthly" in pricing:
        base=pricing["monthly"]
    elif "cluster_monthly" in pricing:
        base=pricing["cluster_monthly"]
    elif "hourly" in pricing:
        base=pricing["hourly"]*730
    else:
        base=25
    return round(base*multiplier,2)

def build_cost_report(architecture:Dict[str,Any],estimated_users:int)->Dict[str,Any]:
    components=extract_components(architecture)
    monthly_costs={}
    yearly_costs={}
    for cloud in ["aws","azure","gcp"]:
        total=0
        breakdown=[]
        for component in components:
            monthly=estimate_service_cost(cloud,component["service"],estimated_users)
            yearly=monthly*12
            display=SERVICE_MAPPING.get(
                component["service"],
                {"aws":component["service"] or "Unknown",
                 "azure":component["service"] or "Unknown",
                 "gcp":component["service"] or "Unknown"}
            )[cloud]
            breakdown.append({
                "name":component["name"],
                "service":display,
                "monthly":round(monthly,2),
                "yearly":round(yearly,2)
            })
            total+=monthly
        monthly_costs[cloud]={"total":round(total,2),"components":breakdown}
        yearly_costs[cloud]={"total":round(total*12,2),"components":breakdown}
    cheapest=min(monthly_costs,key=lambda c:monthly_costs[c]["total"])
    return {
        "estimated_users":estimated_users,
        "components":components,
        "monthly_costs":monthly_costs,
        "yearly_costs":yearly_costs,
        "recommended_cloud":cheapest,
        "multi_cloud_strategy":{
            "summary":f"{cheapest.upper()} offers the lowest estimated monthly cost.",
            "approach":"Run compute and databases on the recommended cloud while using managed storage, CDN, and analytics services where they provide the best price-performance ratio."
        }
    }

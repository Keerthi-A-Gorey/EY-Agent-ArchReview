from parser.custom_vision.ocr import canonicalize_service

class CanonicalBuilder:
    def __init__(self):
        pass

    def get_confidence_level(self, score: float) -> str:
        """Classifies the float confidence score into high, medium, or low."""
        if score >= 0.85:
            return "high"
        elif score >= 0.60:
            return "medium"
        else:
            return "low"

    def build_graph(self, nodes: list, edges: list, boundaries: list, metrics: dict = None) -> dict:
        """
        Builds the final structured canonical graph representing the architecture diagram.
        Cleans and formats all fields according to the ArchGuard canonical schema.
        """
        canonical_nodes = []
        canonical_edges = []
        canonical_boundaries = []
        
        # Sort raw nodes deterministically by centroid (y, x) first
        def get_node_centroid(n):
            x, y, w, h = n.get("bbox", (0, 0, 0, 0))
            return (y + h / 2.0, x + w / 2.0)
            
        sorted_raw_nodes = sorted(nodes, key=get_node_centroid)
        
        # 1. Build Nodes
        for node in sorted_raw_nodes:
            aws_service = str(node.get("aws_service", "UNKNOWN")).strip()
            conf_score = float(node.get("confidence", 0.5))
            
            # Format and sanitize label
            label = str(node.get("label", "UNKNOWN")).strip()
            if not label or label.upper() == "UNKNOWN":
                label = "UNKNOWN"
                
            # Check if refiner has already processed the node
            is_already_refined = "source_detections" in node
            
            if not is_already_refined:
                # Legacy / fallback path
                aws_service_lower = aws_service.lower()
                if label != "UNKNOWN" and aws_service_lower not in ["unknown", "unknown_service"]:
                    matched_service = canonicalize_service(label)
                    if matched_service != "UNKNOWN" and matched_service.lower() != aws_service_lower:
                        # Mismatch penalty: reduce confidence by 0.3
                        conf_score = max(0.0, conf_score - 0.30)
                
                # If confidence drops below 0.5, fall back aws_service to UNKNOWN
                if conf_score < 0.50:
                    aws_service = "UNKNOWN"
                    node_type = "unknown"
                else:
                    aws_service = aws_service.upper() if aws_service_lower == "unknown" else aws_service
                    node_type = str(node.get("type", "unknown")).lower()
                    if node_type not in ["compute", "storage", "database", "network", "unknown"]:
                        node_type = "unknown"
            else:
                # Refined path (preserve exact service, type, and recalibrated confidence from refiner)
                node_type = str(node.get("type", "unknown")).lower()
                if node_type not in ["compute", "storage", "database", "network", "unknown"]:
                    node_type = "unknown"
            
            conf_level = self.get_confidence_level(conf_score)
                
            canonical_node = {
                "id": str(node["id"]),
                "label": label,
                "type": node_type,
                "aws_service": aws_service,
                "confidence": round(conf_score, 3),
                "confidence_level": conf_level,
                "public_exposure": str(node.get("public_exposure", "UNKNOWN")),
                "encryption_at_rest": str(node.get("encryption_at_rest", "UNKNOWN")),
                "low_confidence_flag": conf_level == "low"
            }
            # Provenance and source detections
            if "source_detections" in node:
                canonical_node["source_detections"] = node["source_detections"]
            canonical_nodes.append(canonical_node)
            
        # 2. Build Edges
        # Ensure we only include edges between existing nodes
        existing_node_ids = {node["id"] for node in canonical_nodes}
        
        for idx, edge in enumerate(edges):
            src = str(edge["source"])
            tgt = str(edge["target"])
            
            if src in existing_node_ids and tgt in existing_node_ids:
                conf_score = float(edge.get("confidence", 0.8))
                conf_level = self.get_confidence_level(conf_score)
                
                canonical_edge = {
                    "source": src,
                    "target": tgt,
                    "confidence": round(conf_score, 3),
                    "confidence_level": conf_level,
                    "low_confidence_flag": conf_level == "low"
                }
                canonical_edges.append(canonical_edge)
                
        # Sort edges deterministically by (source, target)
        canonical_edges = sorted(canonical_edges, key=lambda e: (e["source"], e["target"]))
                
        # 3. Build Boundaries
        # Sort raw boundaries by area descending to ensure containment hierarchy
        sorted_raw_boundaries = sorted(boundaries, key=lambda b: b["bbox"][2] * b["bbox"][3], reverse=True)
        
        for boundary in sorted_raw_boundaries:
            b_type = str(boundary.get("type", "zone")).lower()
            if b_type not in ["vpc", "subnet", "zone", "region"]:
                b_type = "zone"
                
            label = str(boundary.get("label", "UNKNOWN")).strip()
            if not label or label.upper() == "UNKNOWN":
                label = "UNKNOWN"
                
            # Filter enclosed nodes to only those that exist in our graph
            enclosed_nodes = [node_id for node_id in boundary["nodes"] if node_id in existing_node_ids]
            
            if enclosed_nodes:
                canonical_boundary = {
                    "id": str(boundary["id"]),
                    "type": b_type,
                    "label": label,
                    "nodes": enclosed_nodes
                }
                canonical_boundaries.append(canonical_boundary)
                
        # Sort boundaries by area descending
        canonical_boundaries = sorted(canonical_boundaries, key=lambda b: b.get("bbox", (0, 0, 1000000, 1000000))[2] * b.get("bbox", (0, 0, 1000000, 1000000))[3] if "bbox" in b else 0, reverse=True)
        
        # Format metrics
        if metrics is not None:
            graph_metrics = {
                "nodes_detected": len(canonical_nodes),
                "nodes_unknown": sum(1 for n in canonical_nodes if n["aws_service"] == "UNKNOWN"),
                "edges_detected": len(canonical_edges),
                "ocr_tokens": metrics.get("ocr_tokens", 0),
                "ocr_cleaned": metrics.get("ocr_cleaned", 0),
                "processing_time_ms": metrics.get("processing_time_ms", 0)
            }
            # Merge additional refiner metrics if present
            for k, v in metrics.items():
                if k not in graph_metrics:
                    graph_metrics[k] = v
        else:
            graph_metrics = {
                "nodes_detected": len(canonical_nodes),
                "nodes_unknown": sum(1 for n in canonical_nodes if n["aws_service"] == "UNKNOWN"),
                "edges_detected": len(canonical_edges)
            }
                
        return {
            "graph_version": "1.0",
            "nodes": canonical_nodes,
            "edges": canonical_edges,
            "boundaries": canonical_boundaries,
            "metrics": graph_metrics
        }

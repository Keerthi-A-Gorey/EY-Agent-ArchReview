import os
import re
import time
import yaml
import difflib
import hashlib
import numpy as np
from parser.custom_vision.utils import get_distance

class GraphRefiner:
    def __init__(self, provider="aws", config_dir=None):
        if config_dir is None:
            config_dir = os.path.join(os.path.dirname(__file__), "config")
        
        vision_cfg_path = os.path.join(config_dir, "vision.yaml")
        provider_cfg_path = os.path.join(config_dir, f"{provider}.yaml")
        
        with open(vision_cfg_path, "r") as f:
            self.config = yaml.safe_load(f)
            
        with open(provider_cfg_path, "r") as f:
            self.provider_config = yaml.safe_load(f)
            
        self.provider = provider

    def _normalize_label(self, label: str) -> str:
        if not label or label.upper() == "UNKNOWN":
            return "unknown"
        # Keep alphanumeric, lowercase, strip
        cleaned = re.sub(r'[^a-zA-Z0-9]+', ' ', label.lower()).strip()
        return cleaned if cleaned else "unknown"

    def _normalize_ocr_label(self, label: str) -> str:
        if not label or label.upper() == "UNKNOWN":
            return "UNKNOWN"
            
        cleaned = label.strip()
        # Case-insensitive synonym mapping substitution
        for syn_key, syn_val in self.provider_config["synonyms"].items():
            pattern = re.compile(re.escape(syn_key), re.IGNORECASE)
            cleaned = pattern.sub(syn_val, cleaned)
            
        # Clean individual words
        words = cleaned.split()
        corrected_words = []
        vocabulary = self.provider_config["vocabulary"]
        for word in words:
            if len(word) >= self.config["min_ocr_length"]:
                matches = difflib.get_close_matches(word.lower(), vocabulary, n=1, cutoff=0.7)
                if matches:
                    corrected_words.append(matches[0].upper() if len(matches[0]) <= 3 else matches[0].title())
                    continue
            corrected_words.append(word)
        return " ".join(corrected_words)

    def _canonicalize_label_to_service(self, label: str) -> str:
        if not label or label.upper() == "UNKNOWN":
            return "UNKNOWN"
            
        label_lower = label.lower()
        # 1. Check service mappings
        for key, val in self.provider_config.get("service_mappings", {}).items():
            if key in label_lower:
                return val.lower()
                
        # 2. Synonym check
        for syn_key, syn_val in self.provider_config.get("synonyms", {}).items():
            if syn_key in label_lower:
                # Find matching service name key from service_types
                svc = syn_val.lower()
                for vocab in self.provider_config["vocabulary"]:
                    if vocab in svc or svc in vocab:
                        return vocab
                return syn_val.lower()
                
        vocabulary = self.provider_config["vocabulary"]
        words = re.sub(r'[^a-zA-Z0-9\s]+', ' ', label_lower).split()
        for word in words:
            matches = difflib.get_close_matches(word, vocabulary, n=1, cutoff=0.7)
            if matches:
                return matches[0]
                
        matches = difflib.get_close_matches(label_lower, vocabulary, n=1, cutoff=0.6)
        if matches:
            return matches[0]
            
        return "UNKNOWN"

    def _generate_stable_id(self, label: str, service: str, bbox: tuple) -> str:
        x, y, w, h = bbox
        cx = x + w / 2.0
        cy = y + h / 2.0
        
        # Clean strings
        norm_label = re.sub(r'[^a-zA-Z0-9]+', '_', label.lower()).strip('_')
        if not norm_label or norm_label == "unknown":
            norm_label = "node"
            
        norm_service = re.sub(r'[^a-zA-Z0-9]+', '_', service.lower()).strip('_')
        if not norm_service or norm_service == "unknown":
            norm_service = "unknown"
            
        # Create deterministic stable suffix based on coordinates hash
        coord_str = f"{norm_service}_{norm_label}_{int(round(cx))}_{int(round(cy))}"
        h_hash = hashlib.md5(coord_str.encode('utf-8')).hexdigest()[:6]
        return f"{norm_service}_{norm_label}_{h_hash}"

    def _calculate_iou(self, bbox1: tuple, bbox2: tuple) -> float:
        x1, y1, w1, h1 = bbox1
        x2, y2, w2, h2 = bbox2
        
        ix = max(x1, x2)
        iy = max(y1, y2)
        iw = min(x1 + w1, x2 + w2) - ix
        ih = min(y1 + h1, y2 + h2) - iy
        
        if iw > 0 and ih > 0:
            inter_area = iw * ih
            area1 = w1 * h1
            area2 = w2 * h2
            union_area = area1 + area2 - inter_area
            return inter_area / union_area if union_area > 0 else 0.0
        return 0.0

    def _contains(self, bboxA: tuple, bboxB: tuple, tolerance: int = 12) -> bool:
        ax, ay, aw, ah = bboxA
        bx, by, bw, bh = bboxB
        return (ax - tolerance <= bx and 
                ay - tolerance <= by and 
                ax + aw + tolerance >= bx + bw and 
                ay + ah + tolerance >= by + bh)

    def refine(self, nodes: list, edges: list, boundaries: list, text_blocks: list) -> dict:
        """
        Refines nodes, edges, and boundaries deterministically.
        Stateless: does not modify self fields.
        """
        timing = {}
        warnings = []
        
        # 1. OCR Canonicalization stage
        t0 = time.time()
        for node in nodes:
            node["label"] = self._normalize_ocr_label(node.get("label", "UNKNOWN"))
        timing["ocr_ms"] = int((time.time() - t0) * 1000)
        
        # 2. Duplicate Node Resolution stage
        t0 = time.time()
        # Find which nodes should merge
        n_count = len(nodes)
        merge_parent = list(range(n_count))
        
        def find_root(i):
            path = []
            while merge_parent[i] != i:
                path.append(i)
                i = merge_parent[i]
            for node_idx in path:
                merge_parent[node_idx] = i
            return i
            
        def union_roots(i, j):
            root_i = find_root(i)
            root_j = find_root(j)
            if root_i != root_j:
                merge_parent[root_i] = root_j

        merge_dist = self.config["node_merge_distance"]
        for i in range(n_count):
            for j in range(i + 1, n_count):
                n1, n2 = nodes[i], nodes[j]
                if n1["aws_service"].lower() != n2["aws_service"].lower():
                    continue
                # Overlap check
                iou = self._calculate_iou(n1["bbox"], n2["bbox"])
                should_merge = False
                if iou > self.config["node_merge_iou"]:
                    should_merge = True
                else:
                    # Centroid distance + same normalized label check
                    x1, y1, w1, h1 = n1["bbox"]
                    x2, y2, w2, h2 = n2["bbox"]
                    cx1, cy1 = x1 + w1/2.0, y1 + h1/2.0
                    cx2, cy2 = x2 + w2/2.0, y2 + h2/2.0
                    dist = ((cx1 - cx2)**2 + (cy1 - cy2)**2)**0.5
                    
                    lbl1 = self._normalize_label(n1["label"])
                    lbl2 = self._normalize_label(n2["label"])
                    if lbl1 == lbl2 and dist < merge_dist:
                        should_merge = True
                        
                if should_merge:
                    union_roots(i, j)
                    
        # Group node indices by root
        groups = {}
        for i in range(n_count):
            root = find_root(i)
            if root not in groups:
                groups[root] = []
            groups[root].append(i)
            
        refined_nodes = []
        duplicates_removed = 0
        
        # ID map from old raw ID to new stable ID
        id_map = {}
        
        for root_idx, idx_list in groups.items():
            if len(idx_list) == 1:
                node = dict(nodes[idx_list[0]])
                node["source_detections"] = [node["id"]]
                node["is_merged"] = False
                refined_nodes.append(node)
                continue
                
            duplicates_removed += len(idx_list) - 1
            warnings.append(f"{len(idx_list)} duplicate nodes merged for service {nodes[idx_list[0]]['aws_service']}")
            
            # Merge cluster logic
            # Sort by confidence descending to pick highest confidence node as anchor
            cluster_nodes = [nodes[idx] for idx in idx_list]
            cluster_nodes = sorted(cluster_nodes, key=lambda n: n["confidence"], reverse=True)
            
            anchor = cluster_nodes[0]
            merged_node = dict(anchor)
            merged_node["source_detections"] = [n["id"] for n in cluster_nodes]
            merged_node["is_merged"] = True
            
            # Bounding box union
            x_min = min(n["bbox"][0] for n in cluster_nodes)
            y_min = min(n["bbox"][1] for n in cluster_nodes)
            x_max = max(n["bbox"][0] + n["bbox"][2] for n in cluster_nodes)
            y_max = max(n["bbox"][1] + n["bbox"][3] for n in cluster_nodes)
            merged_node["bbox"] = (x_min, y_min, x_max - x_min, y_max - y_min)
            
            # Merge labels (join distinct terms)
            labels = []
            for n in cluster_nodes:
                lbl = n.get("label", "UNKNOWN")
                if lbl != "UNKNOWN" and lbl not in labels:
                    labels.append(lbl)
            merged_node["label"] = " ".join(labels) if labels else "UNKNOWN"
            
            # Weighted average confidence: sum(c_i^2) / sum(c_i)
            conf_sum = sum(n["confidence"] for n in cluster_nodes)
            conf_sq_sum = sum(n["confidence"]**2 for n in cluster_nodes)
            merged_node["confidence"] = conf_sq_sum / conf_sum if conf_sum > 0 else 0.0
            
            refined_nodes.append(merged_node)
            
        # Assign Stable IDs to refined nodes
        for node in refined_nodes:
            stable_id = self._generate_stable_id(node["label"], node["aws_service"], node["bbox"])
            # Record map for edges and boundaries
            for src_id in node["source_detections"]:
                id_map[src_id] = stable_id
            node["id"] = stable_id
            
        timing["merge_ms"] = int((time.time() - t0) * 1000)
        
        # 3. Confidence Recalibration & Node Validation stage
        t0 = time.time()
        valid_refined_nodes = []
        discarded_nodes = []
        
        w_cfg = self.config["confidence_weights"]
        for node in refined_nodes:
            tpl_score = node["confidence"]
            
            # OCR agreement score
            matched_service = self._canonicalize_label_to_service(node["label"])
            label_norm = self._normalize_label(node["label"])
            
            if label_norm == "unknown":
                ocr_score = 0.85 # no label contradiction
            elif matched_service.lower() == node["aws_service"].lower():
                ocr_score = 1.0 # agreement
            elif matched_service == "UNKNOWN":
                ocr_score = 0.9 # unknown service in label
            else:
                ocr_score = 0.7 # mismatch
                
            # Validation penalty
            val_score = 1.0
            if matched_service != "UNKNOWN" and matched_service.lower() != node["aws_service"].lower():
                val_score = self.config["confidence_penalty"]
                warnings.append(f"Label-service mismatch detected on '{node['id']}': Label implies {matched_service}, Service is {node['aws_service']}")
                
            # Cluster support
            cluster_score = 1.15 if node["is_merged"] else 1.0
            
            # Weighted sum formula: confidence = 0.45*template + 0.25*ocr + 0.20*validation + 0.10*cluster
            recalibrated_conf = (
                w_cfg["template"] * tpl_score +
                w_cfg["ocr"] * ocr_score +
                w_cfg["validation"] * val_score +
                w_cfg["cluster"] * cluster_score
            )
            recalibrated_conf = float(np.clip(recalibrated_conf, 0.0, 1.0))
            node["confidence"] = recalibrated_conf
            
            # Check validation fallback
            if recalibrated_conf < self.config["min_node_confidence"]:
                node["aws_service"] = "UNKNOWN"
                node["type"] = "unknown"
                warnings.append(f"Node '{node['id']}' confidence fell below {self.config['min_node_confidence']}; fallback to UNKNOWN")
                
            # Populate classification fields
            if recalibrated_conf >= 0.85:
                node["confidence_level"] = "high"
            elif recalibrated_conf >= 0.60:
                node["confidence_level"] = "medium"
            else:
                node["confidence_level"] = "low"
                
            node["low_confidence_flag"] = (node["confidence_level"] == "low")
            
        timing["canonical_ms"] = int((time.time() - t0) * 1000)
        
        # 4. Boundary Hierarchy Builder stage
        t0 = time.time()
        refined_boundaries = []
        
        b_lbl_dist = self.config["boundary_label_distance"]
        for b_idx, b in enumerate(boundaries):
            bx, by, bw, bh = b["bbox"]
            b_type = b.get("type", "zone").lower()
            
            # Find label ABOVE or near top edge of the rectangle
            best_text = "UNKNOWN"
            min_score = float('inf')
            
            for block in text_blocks:
                tx, ty, tw, th = block["bbox"]
                tcx = tx + tw / 2
                
                # Horizontal range check with margin
                if bx - 50 <= tcx <= bx + bw + 50:
                    # Allow text block top to be up to 50px above or 45px below boundary top
                    if by - 50 <= ty <= by + 45:
                        dist_metric = abs(ty - by)
                        
                        # Apply keyword matching priority boost
                        text_lower = block["text"].lower()
                        priority_boost = 0
                        
                        if b_type in text_lower:
                            priority_boost += 1000
                        elif b_type == "zone" and ("az" in text_lower or "zone" in text_lower):
                            priority_boost += 1000
                        
                        for kw in ["vpc", "subnet", "zone", "region", "az"]:
                            if kw in text_lower:
                                priority_boost += 300
                                break
                                
                        score = dist_metric - priority_boost
                        if score < min_score and dist_metric < b_lbl_dist:
                            min_score = score
                            best_text = block["text"]
                            
            b_label = self._normalize_ocr_label(best_text)
            
            # Map enclosed nodes using new stable IDs
            b_nodes = []
            for raw_nid in b["nodes"]:
                if raw_nid in id_map:
                    b_nodes.append(id_map[raw_nid])
            # Remove duplicates from node list
            b_nodes = list(set(b_nodes))
            
            refined_boundaries.append({
                "id": b["id"],
                "bbox": b["bbox"],
                "label": b_label,
                "nodes": b_nodes,
                "type": b.get("type", "zone").lower()
            })
            
        # Build boundary containment forest to assign levels
        # Sort boundaries by area descending
        refined_boundaries = sorted(refined_boundaries, key=lambda b: b["bbox"][2] * b["bbox"][3], reverse=True)
        boundary_parents = {b["id"]: None for b in refined_boundaries}
        
        for i in range(len(refined_boundaries)):
            for j in range(i + 1, len(refined_boundaries)):
                parent = refined_boundaries[i]
                child = refined_boundaries[j]
                if self._contains(parent["bbox"], child["bbox"]):
                    # Smallest containing boundary wins
                    current_parent = boundary_parents[child["id"]]
                    if current_parent is None:
                        boundary_parents[child["id"]] = parent["id"]
                    else:
                        # Compare areas
                        curr_parent_boundary = next(b for b in refined_boundaries if b["id"] == current_parent)
                        if parent["bbox"][2] * parent["bbox"][3] < curr_parent_boundary["bbox"][2] * curr_parent_boundary["bbox"][3]:
                            boundary_parents[child["id"]] = parent["id"]
                            
        # Classify boundary types based on level/depth in containment tree and labels
        def get_boundary_depth(b_id):
            depth = 0
            curr = boundary_parents[b_id]
            while curr is not None:
                depth += 1
                curr = boundary_parents[curr]
            return depth
            
        for b in refined_boundaries:
            depth = get_boundary_depth(b["id"])
            lbl_lower = b["label"].lower()
            
            # Type classification priority: keywords first, then depth level
            if "region" in lbl_lower or "us-" in lbl_lower or "eu-" in lbl_lower:
                b["type"] = "region"
            elif "vpc" in lbl_lower:
                b["type"] = "vpc"
            elif "subnet" in lbl_lower:
                b["type"] = "subnet"
            elif "zone" in lbl_lower or "az" in lbl_lower:
                b["type"] = "zone"
            else:
                # Level mapping: depth 0 = region, depth 1 = vpc/zone, depth 2 = subnet
                if depth == 0:
                    b["type"] = "region"
                elif depth == 1:
                    b["type"] = "vpc"
                else:
                    b["type"] = "subnet"
                    
        # 5. Boundary Membership Validation stage (nested hierarchy checks)
        # Verify nodes belong to a strict chain of nested boundaries, reject disjoint container overlap
        for node in refined_nodes:
            nid = node["id"]
            node_b_list = [b for b in refined_boundaries if nid in b["nodes"]]
            if len(node_b_list) <= 1:
                continue
                
            # Sort by area ascending
            node_b_sorted = sorted(node_b_list, key=lambda b: b["bbox"][2] * b["bbox"][3])
            valid_b = [node_b_sorted[0]]
            for idx in range(1, len(node_b_sorted)):
                parent = node_b_sorted[idx]
                child = valid_b[-1]
                if self._contains(parent["bbox"], child["bbox"]):
                    valid_b.append(parent)
                else:
                    # Remove node membership from disjoint parent
                    warnings.append(f"Impossible membership: Node '{nid}' in disjoint boundaries '{parent['id']}' and '{child['id']}'. Rejecting parent boundary membership.")
                    
            valid_b_ids = {b["id"] for b in valid_b}
            for b in refined_boundaries:
                if nid in b["nodes"] and b["id"] not in valid_b_ids:
                    b["nodes"].remove(nid)
                    
        timing["boundary_ms"] = int((time.time() - t0) * 1000)
        
        # 6. Edge Repair Engine stage
        t0 = time.time()
        refined_edges = []
        
        # Remap raw edge nodes to stable IDs
        for e in edges:
            src = e["source"]
            tgt = e["target"]
            # Map raw IDs to stable IDs if exists, else keep
            stable_src = id_map.get(src, src)
            stable_tgt = id_map.get(tgt, tgt)
            
            # Don't keep self-loops
            if stable_src == stable_tgt:
                continue
                
            refined_edges.append({
                "source": stable_src,
                "target": stable_tgt,
                "confidence": e.get("confidence", 0.8),
                "path": e.get("path", []),
                "direction": e.get("direction", "UNKNOWN")
            })
            
        # Perform Conservative Edge Repair
        # Iterate over pairs of refined edges that connect to a routing/network node
        routing_svcs = ["elb", "alb", "apigateway", "route53", "vpc", "cloudfront", "sns", "ses"]
        
        node_lookup = {n["id"]: n for n in refined_nodes}
        repaired_edges = []
        
        # Helper to check if two paths are continuous near the routing node
        def check_path_proximity(p1, p2, max_dist):
            if not p1 or not p2:
                return False
            set1 = set(p1)
            set2 = set(p2)
            if set1.intersection(set2):
                return True
            # Check closest endpoints
            for pt1 in [p1[0], p1[-1]]:
                for pt2 in [p2[0], p2[-1]]:
                    if abs(pt1[0] - pt2[0]) <= max_dist and abs(pt1[1] - pt2[1]) <= max_dist:
                        d = ((pt1[0] - pt2[0])**2 + (pt1[1] - pt2[1])**2)**0.5
                        if d <= max_dist:
                            return True
            return False
            
        repair_max_dist = self.config["edge_repair_max_dist"]
        
        # Scan routing nodes
        for r_id, r_node in node_lookup.items():
            is_routing = (
                r_node["type"] == "network" or 
                r_node["aws_service"].lower() in routing_svcs
            )
            if not is_routing:
                continue
                
            # Find edges connecting to this routing node
            incoming_edges = [e for e in refined_edges if e["target"] == r_id]
            outgoing_edges = [e for e in refined_edges if e["source"] == r_id]
            
            # We can also treat undirected edges (direction="UNKNOWN") as potential candidates
            undirected_edges = [e for e in refined_edges if e["direction"] == "UNKNOWN" and (e["source"] == r_id or e["target"] == r_id)]
            
            # Combine paths to trace A -> Router -> B
            candidates = []
            # 1. Incoming -> Outgoing
            for e_in in incoming_edges:
                for e_out in outgoing_edges:
                    candidates.append((e_in["source"], e_out["target"], e_in, e_out))
            # 2. Incoming/Outgoing with Undirected
            for e1 in refined_edges:
                if e1["source"] == r_id or e1["target"] == r_id:
                    for e2 in refined_edges:
                        if e1 == e2:
                            continue
                        if e2["source"] == r_id or e2["target"] == r_id:
                            # Extract external node IDs
                            node_a = e1["target"] if e1["source"] == r_id else e1["source"]
                            node_b = e2["target"] if e2["source"] == r_id else e2["source"]
                            if node_a != node_b:
                                candidates.append((node_a, node_b, e1, e2))
                                
            # Repair paths
            for na, nb, e1, e2 in candidates:
                # Avoid duplicates
                if any(x for x in refined_edges if (x["source"] == na and x["target"] == nb) or (x["source"] == nb and x["target"] == na)):
                    continue
                if any(x for x in repaired_edges if (x["source"] == na and x["target"] == nb) or (x["source"] == nb and x["target"] == na)):
                    continue
                    
                # Proximity check of skeleton paths
                if check_path_proximity(e1["path"], e2["path"], repair_max_dist):
                    # Compute confidence as average
                    rep_conf = (e1["confidence"] + e2["confidence"]) / 2.0
                    
                    # Truncate direction: if both are directed na -> R and R -> nb, flow is forward.
                    if e1["target"] == r_id and e2["source"] == r_id and e1["direction"] == "forward" and e2["direction"] == "forward":
                        flow_dir = "forward"
                    else:
                        flow_dir = "UNKNOWN"
                        
                    # Build combined skeleton path
                    combined_path = list(e1["path"]) + list(e2["path"])
                    
                    repaired_edges.append({
                        "source": na,
                        "target": nb,
                        "confidence": rep_conf,
                        "path": combined_path,
                        "direction": flow_dir,
                        "is_repaired": True
                    })
                    warnings.append(f"Repaired missing edge between '{na}' and '{nb}' through router '{r_id}'")
                    
        refined_edges.extend(repaired_edges)
        timing["edge_ms"] = int((time.time() - t0) * 1000)
        
        # 7. Non-Destructive Cleanup & Info Preservation stage
        t0 = time.time()
        # Separate valid nodes from low-confidence isolated UNKNOWN false positives
        cleaned_nodes = []
        
        # Build active node IDs referenced in edges
        active_edge_nodes = set()
        for e in refined_edges:
            active_edge_nodes.add(e["source"])
            active_edge_nodes.add(e["target"])
            
        for node in refined_nodes:
            # Drop UNKNOWN nodes ONLY if isolated and confidence < 0.5 (or config min_node_confidence)
            is_unknown = (node["aws_service"] == "UNKNOWN")
            is_isolated = (node["id"] not in active_edge_nodes)
            
            # Tiny OCR fragment rule
            norm_lbl = self._normalize_label(node["label"])
            is_tiny = len(norm_lbl) < 3 and norm_lbl not in ["s3", "az", "db", "ec2", "elb", "vpc", "sns", "ses", "iam", "alb", "eks", "ecs"]
            
            should_discard = False
            if is_unknown and is_isolated and node["confidence"] < 0.50:
                should_discard = True
            elif is_unknown and is_tiny and node["confidence"] < 0.60:
                should_discard = True
                
            if should_discard:
                discarded_nodes.append(node)
                warnings.append(f"Discarded isolated raw detection '{node['id']}' as noise")
            else:
                cleaned_nodes.append(node)
                
        # Filter edges to only those connecting active cleaned nodes
        valid_node_ids = {n["id"] for n in cleaned_nodes}
        cleaned_edges = [e for e in refined_edges if e["source"] in valid_node_ids and e["target"] in valid_node_ids]
        
        # Remove empty boundaries or filter nodes list
        cleaned_boundaries = []
        for b in refined_boundaries:
            b_nodes_filtered = [nid for nid in b["nodes"] if nid in valid_node_ids]
            if b_nodes_filtered:
                b["nodes"] = b_nodes_filtered
                cleaned_boundaries.append(b)
                
        timing["cleanup_ms"] = int((time.time() - t0) * 1000)
        
        # 8. Deterministic Ordering
        # Nodes: top-left to bottom-right (y center, then x center)
        def node_centroid_key(n):
            x, y, w, h = n["bbox"]
            return (y + h / 2.0, x + w / 2.0)
        cleaned_nodes = sorted(cleaned_nodes, key=node_centroid_key)
        
        # Edges: source, target
        cleaned_edges = sorted(cleaned_edges, key=lambda e: (e["source"], e["target"]))
        
        # Boundaries: area descending
        cleaned_boundaries = sorted(cleaned_boundaries, key=lambda b: b["bbox"][2] * b["bbox"][3], reverse=True)
        
        # Format parse report
        parse_report = {
            "warnings": warnings,
            "discarded_detections": discarded_nodes
        }
        
        return {
            "nodes": cleaned_nodes,
            "edges": cleaned_edges,
            "boundaries": cleaned_boundaries,
            "metrics": {
                "nodes_before": n_count,
                "nodes_after": len(cleaned_nodes),
                "duplicates_removed": duplicates_removed,
                "edges_before": len(edges),
                "edges_after": len(cleaned_edges),
                "unknown_nodes": sum(1 for n in cleaned_nodes if n["aws_service"] == "UNKNOWN"),
                "boundaries_detected": len(cleaned_boundaries),
                "timing": timing
            },
            "parse_report": parse_report
        }

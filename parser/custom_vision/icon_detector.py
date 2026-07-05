import os
import cv2
import numpy as np
from pathlib import Path
from parser.custom_vision.utils import to_grayscale, non_max_suppression, preprocess_for_contours, spatial_clustering
from parser.custom_vision.ocr import canonicalize_service


# Normalized icon metadata registry for version independence
ICON_REGISTRY = [
    {"service": "ec2", "aliases": ["ec2", "elastic-compute-cloud", "compute-cloud"], "provider": "aws", "template_filename": "ec2.png", "version": "v1.0"},
    {"service": "rds", "aliases": ["rds", "relational-database-service"], "provider": "aws", "template_filename": "rds.png", "version": "v1.0"},
    {"service": "s3", "aliases": ["s3", "simple-storage-service", "bucket"], "provider": "aws", "template_filename": "s3.png", "version": "v1.0"},
    {"service": "vpc", "aliases": ["vpc", "virtual-private-cloud"], "provider": "aws", "template_filename": "vpc.png", "version": "v1.0"},
    {"service": "route53", "aliases": ["route53", "route-53"], "provider": "aws", "template_filename": "route53.png", "version": "v1.0"},
    {"service": "elb", "aliases": ["elb", "load-balancer", "load-balancing"], "provider": "aws", "template_filename": "elb.png", "version": "v1.0"},
    {"service": "cloudfront", "aliases": ["cloudfront"], "provider": "aws", "template_filename": "cloudfront.png", "version": "v1.0"},
    {"service": "apigateway", "aliases": ["apigateway", "api-gateway"], "provider": "aws", "template_filename": "apigateway.png", "version": "v1.0"},
    {"service": "elasticache", "aliases": ["elasticache"], "provider": "aws", "template_filename": "elasticache.png", "version": "v1.0"},
    {"service": "cloudwatch", "aliases": ["cloudwatch"], "provider": "aws", "template_filename": "cloudwatch.png", "version": "v1.0"},
    {"service": "sns", "aliases": ["sns", "simple-notification-service"], "provider": "aws", "template_filename": "sns.png", "version": "v1.0"},
    {"service": "ses", "aliases": ["ses", "simple-email-service"], "provider": "aws", "template_filename": "ses.png", "version": "v1.0"},
    {"service": "lambda", "aliases": ["lambda"], "provider": "aws", "template_filename": "lambda.png", "version": "v1.0"},
    {"service": "sqs", "aliases": ["sqs", "simple-queue-service"], "provider": "aws", "template_filename": "sqs.png", "version": "v1.0"},
    {"service": "iam", "aliases": ["iam"], "provider": "aws", "template_filename": "iam.png", "version": "v1.0"},
    {"service": "alb", "aliases": ["alb", "application-load-balancer"], "provider": "aws", "template_filename": "alb.png", "version": "v1.0"},
    {"service": "eks", "aliases": ["eks", "elastic-kubernetes-service"], "provider": "aws", "template_filename": "eks.png", "version": "v1.0"},
    {"service": "ecs", "aliases": ["ecs", "elastic-container-service"], "provider": "aws", "template_filename": "ecs.png", "version": "v1.0"},
    {"service": "aurora", "aliases": ["aurora"], "provider": "aws", "template_filename": "aurora.png", "version": "v1.0"}
]


# Map canonical services to types
SERVICE_TYPE_MAP = {
    "ec2": "compute",
    "lambda": "compute",
    "rds": "database",
    "dynamodb": "database",
    "s3": "storage",
    "vpc": "network",
    "route53": "network",
    "elb": "network",
    "cloudfront": "network",
    "apigateway": "network",
    "elasticache": "database",
    "cloudwatch": "network",
    "sns": "network",
    "ses": "network"
}

class IconDetector:
    def __init__(self, provider: str = "aws"):
        self.provider = provider.lower()
        self.templates = {}
        self.load_templates()

    def load_templates(self):
        """Loads PNG templates, applying alpha blending with white background for transparency."""
        try:
            import diagrams
            basedir = Path(os.path.abspath(os.path.dirname(diagrams.__file__)))
            provider_res_dir = os.path.join(basedir.parent, "resources", self.provider)
        except Exception:
            provider_res_dir = None

        if not provider_res_dir or not os.path.exists(provider_res_dir):
            provider_res_dir = os.path.join(os.getcwd(), "templates", self.provider)

        if not os.path.exists(provider_res_dir):
            return

        def process_template_img(path):
            img = cv2.imread(path, cv2.IMREAD_UNCHANGED)
            if img is None:
                return None
            if img.shape[2] == 4:
                # Alpha blend with white background
                b, g, r, a = cv2.split(img)
                overlay = cv2.merge((b, g, r))
                mask = a.astype(float) / 255.0
                mask = cv2.merge((mask, mask, mask))
                white_bg = np.ones(overlay.shape, dtype=float) * 255
                blended = white_bg * (1.0 - mask) + overlay.astype(float) * mask
                return cv2.cvtColor(blended.astype(np.uint8), cv2.COLOR_BGR2GRAY)
            else:
                return cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)

        # Walk the provider directory and dynamically load matching icons
        for root, _, files in os.walk(provider_res_dir):
            for file in files:
                if file.lower().endswith(".png"):
                    filename_lower = file.lower()
                    service_name = None
                    
                    if self.provider == "aws":
                        for entry in ICON_REGISTRY:
                            if entry["template_filename"] == filename_lower or any(alias in filename_lower for alias in entry["aliases"]):
                                service_name = entry["service"]
                                break
                    else:
                        service_name = Path(file).stem.lower()
                        
                    if service_name:
                        if service_name not in self.templates:
                            self.templates[service_name] = []
                        if len(self.templates[service_name]) < 2:
                            full_path = os.path.join(root, file)
                            tpl_gray = process_template_img(full_path)
                            if tpl_gray is not None:
                                self.templates[service_name].append(tpl_gray)

    def detect_candidates(self, image: np.ndarray, text_blocks: list = None) -> list:
        """
        Finds candidate component boxes in the image using contour detection and OCR text blocks.
        Returns a list of dicts: {"bbox": [x, y, w, h], "source": "contour"|"ocr"}
        """
        thresh = preprocess_for_contours(image)
        contours, _ = cv2.findContours(thresh, cv2.RETR_TREE, cv2.CHAIN_APPROX_SIMPLE)
        
        candidates = []
        # 1. Add Contour-based candidates
        for c in contours:
            x, y, w, h = cv2.boundingRect(c)
            if 20 <= w <= 180 and 20 <= h <= 180:
                aspect_ratio = w / float(h)
                if 0.7 <= aspect_ratio <= 1.4:
                    candidates.append({"bbox": [x, y, w, h], "source": "contour"})
                    
        # 2. Add OCR-guided candidate proposals (above, below, and centered)
        if text_blocks:
            OCR_SERVICE_KEYWORDS_LIST = [
                "route 53", "route53", "load balancer", "elb", "web server", "app server", 
                "ec2", "rds", "database", "cache", "elasticache", "s3", "bucket", 
                "cloudfront", "cloudwatch", "alarm", "sns", "notification", "dynamodb", 
                "ses", "email", "lambda", "api gateway", "apigateway"
            ]
            for block_idx, block in enumerate(text_blocks):
                text_lower = block["text"].lower()
                has_kw = False
                for kw in OCR_SERVICE_KEYWORDS_LIST:
                    if kw in text_lower:
                        has_kw = True
                        break
                if not has_kw:
                    continue
                tx, ty, tw, th = block["bbox"]
                tcx = tx + tw // 2
                
                # Propose box above text
                candidates.append({"bbox": [tcx - 30, ty - 75, 60, 60], "source": f"ocr_{block_idx}"})
                # Propose box below text
                candidates.append({"bbox": [tcx - 30, ty + th + 15, 60, 60], "source": f"ocr_{block_idx}"})
                # Propose box centered (for text inside icons)
                candidates.append({"bbox": [tcx - 30, ty + th // 2 - 30, 60, 60], "source": f"ocr_{block_idx}"})

        # Clip candidates to image boundaries and format as list of lists for NMS
        img_h, img_w = image.shape[:2]
        processed_candidates = []
        for cand in candidates:
            x, y, w, h = cand["bbox"]
            cx = max(0, min(x, img_w - 10))
            cy = max(0, min(y, img_h - 10))
            cw = max(10, min(w, img_w - cx))
            ch = max(10, min(h, img_h - cy))
            # Format: [x, y, w, h, score, source]
            processed_candidates.append([cx, cy, cw, ch, cw * ch, cand["source"]])
            
        # Filter contour candidates using NMS to merge overlapping contour detections
        contour_candidates = [c for c in processed_candidates if c[5] == "contour"]
        merged_contours = non_max_suppression(contour_candidates, iou_threshold=0.30, containment_threshold=0.6)
        
        # Keep all OCR proposals so they can compete within their groups during template matching
        ocr_candidates = [c for c in processed_candidates if c[5].startswith("ocr_")]
        
        merged = merged_contours + ocr_candidates
        
        # Convert back to list of dicts for upstream consistency
        return [{"bbox": [box[0], box[1], box[2], box[3]], "source": box[5]} for box in merged]

    def match_candidates(self, image: np.ndarray, candidates: list, text_blocks: list = None) -> list:
        """
        Matches detected candidate regions against known service templates.
        Uses sliding template matching with offsets to align bounding boxes exactly.
        Groups OCR proposals by parent text block, selects the single best spatial candidate,
        and falls back to OCR-based keyword classification for version-resilient mapping.
        """
        gray = to_grayscale(image)
        img_h, img_w = gray.shape[:2]
        raw_matches = []
        
        OCR_SERVICE_KEYWORDS = {
            "route 53": "route53",
            "route53": "route53",
            "load balancer": "elb",
            "elb": "elb",
            "web server": "ec2",
            "app server": "ec2",
            "ec2": "ec2",
            "rds": "rds",
            "database": "rds",
            "cache": "elasticache",
            "elasticache": "elasticache",
            "s3": "s3",
            "bucket": "s3",
            "cloudfront": "cloudfront",
            "cloudwatch": "cloudwatch",
            "alarm": "cloudwatch",
            "sns": "sns",
            "notification": "sns",
            "dynamodb": "dynamodb",
            "ses": "ses",
            "email": "ses",
            "lambda": "lambda",
            "api gateway": "apigateway",
            "apigateway": "apigateway"
        }
        
        for idx, cand in enumerate(candidates):
            x, y, w, h = cand["bbox"]
            source = cand["source"]
            
            # Pad the candidate crop slightly to allow template matching to slide and align
            pad = 35
            px = max(0, x - pad)
            py = max(0, y - pad)
            pw = min(img_w - px, w + 2 * pad)
            ph = min(img_h - py, h + 2 * pad)
            
            crop = gray[py:py+ph, px:px+pw]
            if crop.shape[0] < 10 or crop.shape[1] < 10:
                continue
                
            best_service = "UNKNOWN"
            best_score = -1.0
            best_bbox = (x, y, w, h)
            best_size = w
            
            # Check a fixed range of standard template target sizes
            base_sizes = [40, 45, 50, 55, 60, 65, 70, 75, 80]
            
            # Match against each service template
            for service, tpl_list in self.templates.items():
                for tpl in tpl_list:
                    for target_size in base_sizes:
                        if target_size > pw or target_size > ph:
                            continue
                            
                        resized_tpl = cv2.resize(tpl, (target_size, target_size))
                        res = cv2.matchTemplate(crop, resized_tpl, cv2.TM_CCOEFF_NORMED)
                        _, max_val, _, max_loc = cv2.minMaxLoc(res)
                        
                        if max_val > best_score:
                            best_score = max_val
                            best_service = service
                            best_size = target_size
                            dx, dy = max_loc
                            best_bbox = (px + dx, py + dy, target_size, target_size)
            
            # Run local refinement sweep if a decent match is found
            if best_score > 0.40 and best_service != "UNKNOWN":
                refine_sizes = [best_size - 2, best_size - 1, best_size + 1, best_size + 2]
                for service_tpl in self.templates[best_service]:
                    for target_size in refine_sizes:
                        if target_size > pw or target_size > ph:
                            continue
                        resized_tpl = cv2.resize(service_tpl, (target_size, target_size))
                        res = cv2.matchTemplate(crop, resized_tpl, cv2.TM_CCOEFF_NORMED)
                        _, max_val, _, max_loc = cv2.minMaxLoc(res)
                        if max_val > best_score:
                            best_score = max_val
                            dx, dy = max_loc
                            best_bbox = (px + dx, py + dy, target_size, target_size)
            
            raw_matches.append({
                "bbox": best_bbox,
                "template_score": float(best_score),
                "aws_service": best_service,
                "source": source
            })
            
        # Group OCR proposals by block index to run competition
        ocr_groups = {}
        non_ocr_matches = []
        
        for match in raw_matches:
            source = match["source"]
            if source.startswith("ocr_"):
                parts = source.split("_")
                block_idx = int(parts[1])
                pos = parts[2] if len(parts) > 2 else "above"
                if block_idx not in ocr_groups:
                    ocr_groups[block_idx] = []
                match["pos"] = pos
                ocr_groups[block_idx].append(match)
            else:
                non_ocr_matches.append(match)
                
        processed_nodes = []
        
        # 1. Process OCR proposal groups
        for block_idx, group in ocr_groups.items():
            # Find candidate with highest template score in the group
            best_match = max(group, key=lambda m: m["template_score"])
            score = best_match["template_score"]
            
            # If the template score is low, default to the "above" candidate (which is standard for labels)
            if score < 0.40:
                above_match = next((m for m in group if m["pos"] == "above"), None)
                if above_match:
                    best_match = above_match
                    score = best_match["template_score"]
                    
            service = best_match["aws_service"]
            
            if score < 0.50 and text_blocks:
                # OCR fallback classification using the canonicalization layer
                block = text_blocks[block_idx]
                matched_svc = canonicalize_service(block["text"])
                if matched_svc != "UNKNOWN":
                    service = matched_svc
                    score = 0.85 # High confidence due to OCR verification
                else:
                    # Discard since it didn't match template or text keyword
                    continue
            
            node_type = "unknown"
            if service != "UNKNOWN":
                if service in SERVICE_TYPE_MAP:
                    node_type = SERVICE_TYPE_MAP[service]
                    
            processed_nodes.append({
                "bbox": best_match["bbox"],
                "confidence": score,
                "aws_service": service,
                "type": node_type
            })
            
        # 2. Process non-OCR matches (contour-based)
        for match in non_ocr_matches:
            score = match["template_score"]
            service = match["aws_service"]
            node_type = "unknown"
            
            if score < 0.50:
                service = "UNKNOWN"
                score = 0.50
            else:
                if service in SERVICE_TYPE_MAP:
                    node_type = SERVICE_TYPE_MAP[service]
                    
            processed_nodes.append({
                "bbox": match["bbox"],
                "confidence": score,
                "aws_service": service,
                "type": node_type
            })

        # Group node proposals using spatial clustering for consensus boost
        if processed_nodes:
            cluster_indices_list = spatial_clustering([n["bbox"] for n in processed_nodes], distance_threshold=45.0, iou_threshold=0.3)
            
            clustered_proposals = []
            for cluster_indices in cluster_indices_list:
                if not cluster_indices:
                    continue
                cluster_nodes = [processed_nodes[idx] for idx in cluster_indices]
                
                # Group cluster nodes by service type
                service_groups = {}
                for cn in cluster_nodes:
                    svc = cn["aws_service"]
                    if svc not in service_groups:
                        service_groups[svc] = []
                    service_groups[svc].append(cn)
                    
                # Merge same-service nodes in the cluster
                for svc, group_nodes in service_groups.items():
                    best_cn = max(group_nodes, key=lambda n: n["confidence"])
                    
                    # Boost confidence score based on cluster consensus
                    num_detections = len(group_nodes)
                    if num_detections > 1:
                        best_cn["confidence"] = float(np.clip(best_cn["confidence"] + 0.05 * (num_detections - 1), 0.0, 1.0))
                        
                    clustered_proposals.append(best_cn)
            processed_nodes = clustered_proposals
            
        # Format nodes and run final NMS to merge overlapping nodes of different services
        detected_nodes = []
        for idx, node in enumerate(processed_nodes):
            detected_nodes.append({
                "id": f"node_{idx}",
                "label": "UNKNOWN",
                "type": node["type"],
                "aws_service": node["aws_service"].upper() if node["aws_service"] == "UNKNOWN" else node["aws_service"],
                "confidence": node["confidence"],
                "public_exposure": "UNKNOWN",
                "encryption_at_rest": "UNKNOWN",
                "bbox": node["bbox"]
            })
            
        nodes_for_nms = []
        for node in detected_nodes:
            bx, by, bw, bh = node["bbox"]
            nodes_for_nms.append([bx, by, bw, bh, node["confidence"], node])
            
        merged_nodes_info = non_max_suppression(nodes_for_nms, iou_threshold=0.30, containment_threshold=0.6)
        
        final_nodes = []
        for idx, info in enumerate(merged_nodes_info):
            node = info[5]
            node["id"] = f"node_{idx}"
            final_nodes.append(node)
            
        return final_nodes

    def detect_boundaries(self, image: np.ndarray, nodes: list) -> list:
        """
        Detects large containment boundary boxes (VPCs, Subnets, Zones) in the image.
        Returns a list of dicts representing detected boundaries and their enclosed nodes.
        """
        gray = to_grayscale(image)
        # Apply median blur to filter noise before thresholding
        denoised = cv2.medianBlur(gray, 3)
        # Use simple thresholding to preserve thin dashed boundary lines, slightly lower to be noise-tolerant
        _, thresh = cv2.threshold(denoised, 240, 255, cv2.THRESH_BINARY_INV)
        
        # Apply morphological closing to bridge dashed boundary lines
        kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (21, 21))
        thresh = cv2.morphologyEx(thresh, cv2.MORPH_CLOSE, kernel)
        
        # Use cv2.RETR_TREE to detect nested boundary boxes
        contours, _ = cv2.findContours(thresh, cv2.RETR_TREE, cv2.CHAIN_APPROX_SIMPLE)
        
        boundaries = []
        boundary_idx = 0
        
        # Collect candidate large bounding boxes
        candidates = []
        for c in contours:
            x, y, w, h = cv2.boundingRect(c)
            img_h, img_w = image.shape[:2]
            if 120 <= w < img_w * 0.98 and 120 <= h < img_h * 0.98:
                candidates.append([x, y, w, h, w * h])
                
        # Merge overlapping boundaries (disable containment suppression with threshold 2.0 to allow nested VPC/Subnets)
        merged_candidates = non_max_suppression(candidates, iou_threshold=0.80, containment_threshold=2.0)
        
        for x, y, w, h, area in merged_candidates:
            # Check which nodes are contained within this boundary
            enclosed_nodes = []
            for node in nodes:
                nx, ny, nw, nh = node["bbox"]
                cx, cy = nx + nw / 2, ny + nh / 2
                if x <= cx <= x + w and y <= cy <= y + h:
                    enclosed_nodes.append(node["id"])
                    
            if len(enclosed_nodes) > 0:
                boundaries.append({
                    "id": "",
                    "type": "zone",
                    "nodes": enclosed_nodes,
                    "bbox": (x, y, w, h)
                })
                
        # Sort boundaries by area descending to ensure Region > VPC > Subnet containment order
        boundaries = sorted(boundaries, key=lambda b: b["bbox"][2] * b["bbox"][3], reverse=True)
        for idx, boundary in enumerate(boundaries):
            boundary["id"] = f"boundary_{idx}"
                
        return boundaries

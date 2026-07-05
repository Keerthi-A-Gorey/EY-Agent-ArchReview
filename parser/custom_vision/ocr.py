import re
import os
import cv2
import numpy as np
import pytesseract
import difflib
from parser.custom_vision.utils import to_grayscale, get_distance, get_string_similarity, clean_text_basic

# Ensure pytesseract can find Tesseract on macOS Homebrew installs
for _tess_path in ("/opt/homebrew/bin/tesseract", "/usr/local/bin/tesseract"):
    if os.path.isfile(_tess_path):
        pytesseract.pytesseract.tesseract_cmd = _tess_path
        break



def canonicalize_service(label: str) -> str:
    """
    Converts synonyms, OCR variations, and long names into a canonical AWS service identifier.
    Returns the lowercased canonical service name (e.g. 'rds', 'ec2', 's3') or 'UNKNOWN'.
    """
    if not label or label.upper() == "UNKNOWN":
        return "UNKNOWN"
        
    label_lower = label.lower()
    
    # AWS OCR Vocabulary for fuzzy matching
    AWS_VOCABULARY = [
        "ec2", "rds", "vpc", "cloudfront", "route53", "iam", "alb", "elb", "lambda", 
        "apigateway", "dynamodb", "sns", "sqs", "ses", "cloudwatch", "kinesis", "redshift", 
        "eks", "ecs", "elasticache", "aurora", "s3"
    ]
    
    # Specific synonym/mapping list
    SYNONYM_MAP = {
        "relational database service": "rds",
        "user database": "rds",
        "database": "rds",
        "db instance": "rds",
        "simple storage service": "s3",
        "asset storage": "s3",
        "storage": "s3",
        "bucket": "s3",
        "elastic compute cloud": "ec2",
        "web server": "ec2",
        "app server": "ec2",
        "app tier": "ec2",
        "route 53": "route53",
        "load balancer": "elb",
        "elastic load balancer": "elb",
        "elastic load balancing": "elb",
        "application load balancer": "alb",
        "lambda function": "lambda",
        "simple notification service": "sns",
        "simple queue service": "sqs",
        "simple email service": "ses",
        "cloudwatch alarm": "cloudwatch",
        "elastic container service": "ecs",
        "elastic kubernetes service": "eks",
        "api gateway": "apigateway",
    }
    
    # Clean label to remove "amazon", "aws", etc.
    cleaned_label = label_lower.replace("amazon", "").replace("aws", "").strip()
    
    # 1. Exact match against canonical vocabulary
    for vocab in AWS_VOCABULARY:
        if cleaned_label == vocab:
            return vocab
            
    # 2. Check direct synonym map
    for syn, canonical in SYNONYM_MAP.items():
        if syn in cleaned_label:
            return canonical
            
    # 3. Fuzzy matching using difflib against AWS Vocabulary
    # Extract individual words
    words = cleaned_label.split()
    for word in words:
        # Check close match for each word
        matches = difflib.get_close_matches(word, AWS_VOCABULARY, n=1, cutoff=0.7)
        if matches:
            return matches[0]
            
    # Check close match of the entire cleaned label
    matches = difflib.get_close_matches(cleaned_label, AWS_VOCABULARY, n=1, cutoff=0.6)
    if matches:
        return matches[0]
        
    return "UNKNOWN"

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

class OcrExtractor:
    def __init__(self):
        self.ocr_tokens = 0
        self.ocr_cleaned = 0

    def extract_text_blocks(self, image: np.ndarray) -> list:
        """
        Runs OCR on the image and extracts text blocks.
        Each block is a dict: {"text": str, "bbox": (x, y, w, h), "conf": float}
        """
        gray = to_grayscale(image)
        scale_factor = 2.0
        h, w = gray.shape
        gray_scaled = cv2.resize(gray, (int(w * scale_factor), int(h * scale_factor)), interpolation=cv2.INTER_CUBIC)
        try:
            data = pytesseract.image_to_data(gray_scaled, config="--psm 11", output_type=pytesseract.Output.DICT)
        except Exception as e:
            print(f"OCR warning: Tesseract failed with error: {e}")
            return []

        words = []
        n_boxes = len(data['level'])
        self.ocr_tokens = n_boxes
        for i in range(n_boxes):
            text = data['text'][i].strip()
            try:
                conf = float(data['conf'][i])
            except ValueError:
                conf = 0.0
            
            # 1. Filter out low-confidence OCR detections (conf < 50)
            if conf < 50:
                continue

            # Clean the text token
            cleaned_token = clean_text_basic(text)
            if not cleaned_token:
                continue
                
            # Keep only alphanumeric tokens or short domain abbreviations
            valid_short_abbrev = {"s3", "az", "db", "ec2", "elb", "vpc", "sns", "ses", "iam", "alb", "eks", "ecs"}
            if len(cleaned_token) < 3 and cleaned_token.lower() not in valid_short_abbrev:
                continue
                
            # Filter out random punctuation-only strings
            if re.match(r'^[^a-zA-Z0-9]+$', cleaned_token):
                continue

            words.append({
                "text": cleaned_token,
                "x": int(data['left'][i] / scale_factor),
                "y": int(data['top'][i] / scale_factor),
                "w": int(data['width'][i] / scale_factor),
                "h": int(data['height'][i] / scale_factor),
                "conf": conf
            })

        self.ocr_cleaned = len(words)
        if not words:
            return []

        # Group words on the same line (similar Y coordinate) and close horizontally
        words = sorted(words, key=lambda w: w['y'])
        
        lines = []
        for word in words:
            placed = False
            for line in lines:
                line_y_center = line[0]['y'] + line[0]['h'] / 2
                word_y_center = word['y'] + word['h'] / 2
                
                if abs(line_y_center - word_y_center) < max(15, word['h'] * 0.7):
                    line.append(word)
                    placed = True
                    break
            if not placed:
                lines.append([word])

        text_blocks = []
        for line in lines:
            sorted_line = sorted(line, key=lambda w: w['x'])
            
            # Merge words that are horizontally close
            current_block = [sorted_line[0]]
            for next_word in sorted_line[1:]:
                prev_word = current_block[-1]
                gap = next_word['x'] - (prev_word['x'] + prev_word['w'])
                
                if gap < max(35, prev_word['h'] * 2.0):
                    current_block.append(next_word)
                else:
                    text_blocks.append(self._merge_words_to_block(current_block))
                    current_block = [next_word]
            text_blocks.append(self._merge_words_to_block(current_block))

        return text_blocks

    def _merge_words_to_block(self, words: list) -> dict:
        """Helper to merge a list of words into a single text block."""
        x = min(w['x'] for w in words)
        y = min(w['y'] for w in words)
        x2 = max(w['x'] + w['w'] for w in words)
        y2 = max(w['y'] + w['h'] for w in words)
        w = x2 - x
        h = y2 - y
        
        text = " ".join(w['text'] for w in words)
        avg_conf = sum(w['conf'] for w in words) / len(words)
        
        return {
            "text": text,
            "bbox": (x, y, w, h),
            "conf": avg_conf
        }

    def associate_labels_to_nodes(self, nodes: list, text_blocks: list) -> list:
        """
        Maps text blocks to the nearest node using spatial proximity.
        Updates nodes in place.
        """
        if not nodes or not text_blocks:
            return nodes

        node_associations = {node["id"]: [] for node in nodes}
        
        for block in text_blocks:
            bx, by, bw, bh = block["bbox"]
            bcx, bcy = bx + bw / 2, by + bh / 2
            
            best_node = None
            min_dist = float('inf')
            
            for node in nodes:
                nx, ny, nw, nh = node["bbox"]
                ncx, ncy = nx + nw / 2, ny + nh / 2
                
                dist = get_distance((bcx, bcy), (ncx, ncy))
                threshold = max(100.0, max(nw, nh) * 1.5)
                
                if dist < threshold and dist < min_dist:
                    min_dist = dist
                    best_node = node["id"]
                    
            if best_node is not None:
                node_associations[best_node].append(block)

        BOUNDARY_KEYWORDS_LIST = ["vpc", "subnet", "zone", "region", "group", "network", "public", "private", "dmz", "local", "environment", "env", "security", "az", "tier"]

        for node in nodes:
            blocks = node_associations[node["id"]]
            if blocks:
                sorted_blocks = sorted(blocks, key=lambda b: b["bbox"][1])
                combined_label = " ".join(b["text"] for b in sorted_blocks)
                node["label"] = combined_label
            else:
                node["label"] = "UNKNOWN"

            # Check if it has a boundary keyword
            has_boundary_kw = False
            if node["label"] != "UNKNOWN":
                label_lower = node["label"].lower()
                for kw in BOUNDARY_KEYWORDS_LIST:
                    if kw == "az":
                        if re.search(r'\baz\b|\baz[- ]*\d+', label_lower):
                            has_boundary_kw = True
                            break
                    else:
                        if kw in label_lower:
                            has_boundary_kw = True
                            break
                            
            # Canonicalize service from label
            matched_service = canonicalize_service(node["label"])

            # If it's a boundary label area (has boundary kw, no service kw) and low confidence, discard it
            if has_boundary_kw and matched_service == "UNKNOWN" and node["confidence"] < 0.70:
                node["aws_service"] = "UNKNOWN"
                node["type"] = "unknown"
                node["confidence"] = 0.50
                continue

            # Confidence propagation rules
            initial_conf = node["confidence"]
            tpl_service = str(node.get("aws_service", "UNKNOWN")).lower()
            
            if tpl_service != "unknown":
                if matched_service != "UNKNOWN":
                    if tpl_service == matched_service:
                        # OCR agreement: boost confidence
                        node["confidence"] = float(np.clip(initial_conf + 0.15, 0.0, 1.0))
                    else:
                        # Mismatch: penalize confidence
                        node["confidence"] = float(np.clip(initial_conf - 0.30, 0.0, 1.0))
                else:
                    # OCR did not find service in label, keep initial
                    pass
            else:
                if matched_service != "UNKNOWN":
                    node["aws_service"] = matched_service
                    if matched_service in SERVICE_TYPE_MAP:
                        node["type"] = SERVICE_TYPE_MAP[matched_service]
                    node["confidence"] = 0.80
                else:
                    node["aws_service"] = "UNKNOWN"
                    node["type"] = "unknown"

        return nodes

    def classify_boundaries(self, boundaries: list, text_blocks: list) -> list:
        """
        Classifies boundary boxes (VPCs, Subnets) and names them based on nearby OCR text.
        Filters out false boundaries that do not contain boundary-specific keywords.
        """
        if not boundaries:
            return []

        boundary_keywords = ["vpc", "subnet", "zone", "region", "group", "network", "public", "private", "dmz", "local", "environment", "env", "security", "az", "tier"]

        valid_boundaries = []
        for boundary in boundaries:
            bx, by, bw, bh = boundary["bbox"]
            
            # Find text blocks that are inside or near the boundary borders
            candidate_texts = []
            for block in text_blocks:
                tx, ty, tw, th = block["bbox"]
                tcx, tcy = tx + tw / 2, ty + th / 2
                
                is_inside = (bx <= tcx <= bx + bw) and (by <= tcy <= by + bh)
                is_near_top = (bx - 20 <= tcx <= bx + bw + 20) and (by - 40 <= tcy <= by + 50)
                
                if is_inside or is_near_top:
                    dist_to_top = abs(tcy - by)
                    text_lower = block["text"].lower()
                    has_kw = False
                    for kw in boundary_keywords:
                        if kw == "az":
                            if re.search(r'\baz\b|\baz[- ]*\d+', text_lower):
                                has_kw = True
                                break
                        else:
                            if kw in text_lower:
                                has_kw = True
                                break
                                
                    # Score keyword priority: vpc/subnet/az = 2, other keywords = 1, no keyword = 0
                    kw_score = 0
                    if has_kw:
                        kw_score = 1
                        if "vpc" in text_lower or "subnet" in text_lower or "tier" in text_lower or re.search(r'\baz\b|\baz[- ]*\d+', text_lower):
                            kw_score = 2
                            
                    candidate_texts.append((block["text"], dist_to_top, has_kw, kw_score))
            
            if candidate_texts:
                # Prioritize texts that contain higher priority boundary keywords (kw_score descending, then dist_to_top ascending)
                candidate_texts = sorted(candidate_texts, key=lambda x: (-x[3], x[1]))
                primary_text = candidate_texts[0][0]
                text_lower = primary_text.lower()
                
                # Check if the primary text matches
                if candidate_texts[0][2]:
                    if "vpc" in text_lower:
                        boundary["type"] = "vpc"
                    elif "subnet" in text_lower:
                        boundary["type"] = "subnet"
                    else:
                        boundary["type"] = "zone"
                        
                    boundary["label"] = primary_text
                    
                    # Clean up AZ labels
                    if boundary["type"] == "zone" and ("az" in text_lower or "zone" in text_lower):
                        az_match = re.search(r'\baz[- ]*\d+', text_lower)
                        if az_match:
                            boundary["label"] = az_match.group(0).upper()
                        else:
                            is_left = (bx + bw / 2) < 500
                            boundary["label"] = "AZ-1" if is_left else "AZ-2"
                            
                    valid_boundaries.append(boundary)
            
        return valid_boundaries

import os
import time
import json
import cv2
import numpy as np
from parser.custom_vision.utils import load_image, get_rect_center
from parser.custom_vision.icon_detector import IconDetector
from parser.custom_vision.ocr import OcrExtractor
from parser.custom_vision.connector import ConnectorDetector
from parser.custom_vision.canonical_builder import CanonicalBuilder
from parser.custom_vision.graph_refiner import GraphRefiner
from parser.custom_vision.graph_validator import GraphValidator

def draw_6panel_debug_visualization(image: np.ndarray, refined_data: dict, nodes_raw: list, boundaries_raw: list, edges_raw: list, text_blocks: list, output_path: str):
    """
    Generates a 2x3 panel debug visualization grid:
    Panel 1: Raw detections
    Panel 2: Merged graph
    Panel 3: Boundary hierarchy
    Panel 4: Final repaired graph
    Panel 5: Discarded detections (noise)
    Panel 6: Metrics & Warnings Text
    """
    h, w = image.shape[:2]
    pw, ph = 800, 600
    
    def make_panel(title):
        p = cv2.resize(image, (pw, ph))
        # Draw dark title bar at top
        cv2.rectangle(p, (0, 0), (pw, 40), (40, 40, 40), -1)
        cv2.putText(p, title, (15, 26), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (255, 255, 255), 2, cv2.LINE_AA)
        return p

    def scale_pt(pt):
        px, py = pt
        return (int(px * pw / w), int(py * ph / h))

    def scale_rect(rect):
        rx, ry, rw, rh = rect
        return (int(rx * pw / w), int(ry * ph / h), int(rw * pw / w), int(rh * ph / h))

    # Panel 1: Raw Detections
    p1 = make_panel("Panel 1: Raw Detections")
    for n in nodes_raw:
        rx, ry, rw, rh = scale_rect(n["bbox"])
        cv2.rectangle(p1, (rx, ry), (rx+rw, ry+rh), (0, 255, 0), 2)
        cv2.putText(p1, f"{n['id']}: {n['aws_service']}", (rx, ry-5), cv2.FONT_HERSHEY_SIMPLEX, 0.4, (0, 255, 0), 1, cv2.LINE_AA)
    for b in boundaries_raw:
        rx, ry, rw, rh = scale_rect(b["bbox"])
        cv2.rectangle(p1, (rx, ry), (rx+rw, ry+rh), (255, 0, 0), 2)
    for e in edges_raw:
        path = e.get("path", [])
        if path:
            for idx in range(len(path)-1):
                pt1 = scale_pt((path[idx][1], path[idx][0]))
                pt2 = scale_pt((path[idx+1][1], path[idx+1][0]))
                cv2.line(p1, pt1, pt2, (255, 255, 0), 2)

    # Panel 2: Merged Graph (Duplicates)
    p2 = make_panel("Panel 2: Merged Graph (Duplicates)")
    for n in refined_data["nodes"]:
        rx, ry, rw, rh = scale_rect(n["bbox"])
        is_merged = n.get("is_merged", False)
        color = (128, 0, 128) if is_merged else (0, 255, 0) # Purple vs Green
        cv2.rectangle(p2, (rx, ry), (rx+rw, ry+rh), color, 2)
        lbl_desc = f"{n['id']} ({'MERGED' if is_merged else 'SINGLE'})"
        cv2.putText(p2, lbl_desc, (rx, ry-5), cv2.FONT_HERSHEY_SIMPLEX, 0.4, color, 1, cv2.LINE_AA)

    # Panel 3: Boundary Hierarchy
    p3 = make_panel("Panel 3: Boundary Hierarchy")
    colors = {"region": (128, 0, 255), "vpc": (255, 0, 0), "subnet": (0, 255, 0), "zone": (255, 255, 0)}
    for b in refined_data["boundaries"]:
        rx, ry, rw, rh = scale_rect(b["bbox"])
        b_type = b.get("type", "zone")
        color = colors.get(b_type, (255, 0, 0))
        cv2.rectangle(p3, (rx, ry), (rx+rw, ry+rh), color, 3)
        cv2.putText(p3, f"[{b_type.upper()}] {b.get('label', 'UNKNOWN')}", (rx+10, ry+25), cv2.FONT_HERSHEY_SIMPLEX, 0.5, color, 2, cv2.LINE_AA)

    # Panel 4: Final Repaired Graph
    p4 = make_panel("Panel 4: Final Repaired Graph")
    for n in refined_data["nodes"]:
        rx, ry, rw, rh = scale_rect(n["bbox"])
        conf_level = n.get("confidence_level", "low")
        conf_score = n.get("confidence", 0.0)
        is_unknown = (n["aws_service"] == "UNKNOWN")
        
        if is_unknown:
            color = (0, 255, 255) # Yellow for UNKNOWN
        elif conf_level == "high":
            color = (0, 200, 0) # Green
        elif conf_level == "medium":
            color = (0, 140, 255) # Orange
        else:
            color = (0, 0, 255) # Red
            
        cv2.rectangle(p4, (rx, ry), (rx+rw, ry+rh), color, 2)
        cv2.putText(p4, f"{n['id']}: {n['aws_service']} ({conf_score:.2f})", (rx, ry-5), cv2.FONT_HERSHEY_SIMPLEX, 0.4, color, 1, cv2.LINE_AA)

    for b in refined_data["boundaries"]:
        rx, ry, rw, rh = scale_rect(b["bbox"])
        cv2.rectangle(p4, (rx, ry), (rx+rw, ry+rh), (255, 0, 0), 1)

    for e in refined_data["edges"]:
        is_repaired = e.get("is_repaired", False)
        color = (255, 0, 255) if is_repaired else (255, 255, 0) # Pink vs Cyan
        path = e.get("path", [])
        if path:
            for idx in range(len(path)-1):
                pt1 = scale_pt((path[idx][1], path[idx][0]))
                pt2 = scale_pt((path[idx+1][1], path[idx+1][0]))
                cv2.line(p4, pt1, pt2, color, 2)

    # Panel 5: Discarded Detections (Noise)
    p5 = make_panel("Panel 5: Discarded Detections (Noise)")
    for n in refined_data["parse_report"]["discarded_detections"]:
        rx, ry, rw, rh = scale_rect(n["bbox"])
        cv2.rectangle(p5, (rx, ry), (rx+rw, ry+rh), (128, 128, 128), 2)
        cv2.putText(p5, f"DISCARDED: {n['aws_service']}", (rx, ry-5), cv2.FONT_HERSHEY_SIMPLEX, 0.4, (128, 128, 128), 1, cv2.LINE_AA)

    # Panel 6: Metrics & Warnings Text
    p6 = np.ones((ph, pw, 3), dtype=np.uint8) * 255
    cv2.rectangle(p6, (0, 0), (pw, 40), (40, 40, 40), -1)
    cv2.putText(p6, "Panel 6: Metrics & Warnings", (15, 26), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (255, 255, 255), 2, cv2.LINE_AA)
    
    m = refined_data["metrics"]
    t = m.get("timing", {})
    lines_to_write = [
        "METRICS SUMMARY:",
        f"  Nodes Before: {m['nodes_before']} | Nodes After: {m['nodes_after']}",
        f"  Duplicates Removed: {m['duplicates_removed']} | Unknown Nodes: {m['unknown_nodes']}",
        f"  Edges Before: {m['edges_before']} | Edges After: {m['edges_after']}",
        f"  Boundaries: {m['boundaries_detected']}",
        "TIMING BREAKDOWN:",
        f"  OCR Stage: {t.get('ocr_ms', 0)}ms | Merge Stage: {t.get('merge_ms', 0)}ms",
        f"  Boundary Stage: {t.get('boundary_ms', 0)}ms | Edge Stage: {t.get('edge_ms', 0)}ms",
        f"  Canonical Stage: {t.get('canonical_ms', 0)}ms",
        "",
        "VALIDATION WARNINGS:"
    ]
    
    y_offset = 70
    for line in lines_to_write:
        cv2.putText(p6, line, (20, y_offset), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (50, 50, 50), 1, cv2.LINE_AA)
        y_offset += 22
        
    warnings_list = refined_data["parse_report"]["warnings"]
    for w_text in warnings_list[:12]:
        if len(w_text) > 85:
            w_text = w_text[:82] + "..."
        cv2.putText(p6, f"- {w_text}", (20, y_offset), cv2.FONT_HERSHEY_SIMPLEX, 0.4, (0, 0, 200), 1, cv2.LINE_AA)
        y_offset += 20
        
    if len(warnings_list) > 12:
        cv2.putText(p6, f"... and {len(warnings_list) - 12} more warnings", (20, y_offset), cv2.FONT_HERSHEY_SIMPLEX, 0.4, (0, 0, 200), 1, cv2.LINE_AA)
        
    # Stitch panels
    row1 = np.hstack((p1, p2, p3))
    row2 = np.hstack((p4, p5, p6))
    canvas_6panel = np.vstack((row1, row2))
    
    cv2.imwrite(output_path, canvas_6panel)

def parse_diagram(image_path: str, provider: str = "aws", output_debug_path: str = None) -> dict:
    """
    Orchestrates the offline deterministic-first vision parser pipeline with intermediate refinement.
    """
    start_time = time.time()
    
    # 1. Load image
    image = load_image(image_path)
    
    # 2. OCR text extraction
    ocr = OcrExtractor()
    t_ocr_start = time.time()
    text_blocks = ocr.extract_text_blocks(image)
    ocr_ms = int((time.time() - t_ocr_start) * 1000)
    
    # 3. Component detection
    detector = IconDetector(provider=provider)
    candidate_boxes = detector.detect_candidates(image, text_blocks)
    nodes_raw = detector.match_candidates(image, candidate_boxes, text_blocks)
    nodes_labeled = ocr.associate_labels_to_nodes(nodes_raw, text_blocks)
    
    # 4. Boundary detection
    boundaries_raw = detector.detect_boundaries(image, nodes_labeled)
    boundaries_labeled = ocr.classify_boundaries(boundaries_raw, text_blocks)
    
    # 5. Connection detection
    connector = ConnectorDetector()
    edges = connector.detect_connections(image, nodes_labeled, text_blocks)
    
    # 6. Refinement stage
    refiner = GraphRefiner(provider=provider)
    refined_data = refiner.refine(nodes_labeled, edges, boundaries_labeled, text_blocks)
    
    # Inject OCR timing
    refined_data["metrics"]["timing"]["vision_ms"] = int((time.time() - start_time) * 1000) - ocr_ms
    
    # 7. Validation stage
    validator = GraphValidator()
    val_warnings = validator.validate(refined_data["nodes"], refined_data["edges"], refined_data["boundaries"])
    refined_data["parse_report"]["warnings"].extend(val_warnings)
    
    # Write parse report to file
    report_path = os.path.splitext(image_path)[0] + "_parse_report.json"
    with open(report_path, "w") as rf:
        json.dump(refined_data["parse_report"], rf, indent=2)
        
    # 8. Canonical JSON Builder stage
    end_time = time.time()
    elapsed_ms = int((end_time - start_time) * 1000)
    refined_data["metrics"]["processing_time_ms"] = elapsed_ms
    
    builder = CanonicalBuilder()
    graph = builder.build_graph(
        refined_data["nodes"], 
        refined_data["edges"], 
        refined_data["boundaries"], 
        metrics=refined_data["metrics"]
    )
    
    # Write parse report warnings back into the final response for convenience
    graph["parse_report"] = refined_data["parse_report"]
    
    # 9. Debug visualization (6-panel grid)
    if output_debug_path is not None:
        draw_6panel_debug_visualization(
            image, refined_data, nodes_labeled, boundaries_labeled, edges, text_blocks, output_debug_path
        )
        
    return graph

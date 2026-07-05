import os
import cv2
import numpy as np
import pytesseract
import re
import difflib


# Set Tesseract binary path for Windows environment
TESSERACT_DEFAULT_PATH = r"C:\Users\keert\AppData\Local\Programs\Tesseract-OCR\tesseract.exe"
if os.path.exists(TESSERACT_DEFAULT_PATH):
    pytesseract.pytesseract.tesseract_cmd = TESSERACT_DEFAULT_PATH

def load_image(image_path: str) -> np.ndarray:
    """Loads an image from the local filesystem, blending transparency with white."""
    if not os.path.exists(image_path):
        raise FileNotFoundError(f"Image not found at {image_path}")
    image = cv2.imread(image_path, cv2.IMREAD_UNCHANGED)
    if image is None:
        raise ValueError(f"Failed to read image at {image_path}")
        
    if len(image.shape) == 3 and image.shape[2] == 4:
        # Split channels
        b, g, r, a = cv2.split(image)
        overlay = cv2.merge((b, g, r))
        # Normalize mask
        mask = a.astype(float) / 255.0
        mask = cv2.merge((mask, mask, mask))
        # Create white background
        white_bg = np.ones(overlay.shape, dtype=float) * 255
        # Blend
        blended = white_bg * (1.0 - mask) + overlay.astype(float) * mask
        return blended.astype(np.uint8)
        
    return image

def to_grayscale(image: np.ndarray) -> np.ndarray:
    """Converts a BGR image to grayscale."""
    if len(image.shape) == 2:
        return image.copy()
    return cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)

def preprocess_for_contours(image: np.ndarray) -> np.ndarray:
    """Applies bilateral filtering and adaptive thresholding to find clean contours."""
    # Use min of B, G, R channels to keep colored lines/shapes high contrast
    min_rgb = np.min(image, axis=2)
    # Bilateral filter preserves edges while smoothing out flat areas and noise
    blurred = cv2.bilateralFilter(min_rgb, 9, 75, 75)
    # Adaptive thresholding handles lighting variations
    thresh = cv2.adaptiveThreshold(
        blurred, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, 
        cv2.THRESH_BINARY_INV, 11, 2
    )
    return thresh

def get_distance(p1, p2) -> float:
    """Calculates Euclidean distance between two 2D points (x, y)."""
    return float(np.sqrt((p1[0] - p2[0])**2 + (p1[1] - p2[1])**2))

def get_rect_center(rect) -> tuple:
    """Gets the center coordinates (cx, cy) of a rectangle (x, y, w, h)."""
    x, y, w, h = rect[:4]
    return (x + w / 2, y + h / 2)

def calculate_iou(box_a, box_b) -> float:
    """Calculates Intersection over Union (IoU) of two boxes (x, y, w, h)."""
    x1_a, y1_a, w_a, h_a = box_a[:4]
    x1_b, y1_b, w_b, h_b = box_b[:4]
    
    x2_a, y2_a = x1_a + w_a, y1_a + h_a
    x2_b, y2_b = x1_b + w_b, y1_b + h_b
    
    # Intersection coordinates
    x1_i = max(x1_a, x1_b)
    y1_i = max(y1_a, y1_b)
    x2_i = min(x2_a, x2_b)
    y2_i = min(y2_a, y2_b)
    
    if x1_i >= x2_i or y1_i >= y2_i:
        return 0.0
        
    intersection_area = (x2_i - x1_i) * (y2_i - y1_i)
    area_a = w_a * h_a
    area_b = w_b * h_b
    
    iou = intersection_area / float(area_a + area_b - intersection_area)
    return float(iou)

def calculate_containment(box_inner, box_outer) -> float:
    """Calculates the fraction of box_inner that is contained within box_outer."""
    x1_i, y1_i, w_i, h_i = box_inner[:4]
    x1_o, y1_o, w_o, h_o = box_outer[:4]
    
    x2_i, y2_i = x1_i + w_i, y1_i + h_i
    x2_o, y2_o = x1_o + w_o, y1_o + h_o
    
    # Intersection coordinates
    x1_intersect = max(x1_i, x1_o)
    y1_intersect = max(y1_i, y1_o)
    x2_intersect = min(x2_i, x2_o)
    y2_intersect = min(y2_i, y2_o)
    
    if x1_intersect >= x2_intersect or y1_intersect >= y2_intersect:
        return 0.0
        
    intersect_area = (x2_intersect - x1_intersect) * (y2_intersect - y1_intersect)
    inner_area = w_i * h_i
    return float(intersect_area / inner_area)

def non_max_suppression(boxes, iou_threshold=0.4, containment_threshold=0.7) -> list:
    """
    Performs Non-Maximum Suppression to merge overlapping and nested bounding boxes.
    Each box is expected to be [x, y, w, h, confidence, ...].
    """
    if len(boxes) == 0:
        return []
        
    # Sort boxes by confidence score descending
    # If confidence is missing, we sort by area (larger boxes first)
    has_confidence = len(boxes[0]) > 4
    if has_confidence:
        sorted_boxes = sorted(boxes, key=lambda x: x[4], reverse=True)
    else:
        sorted_boxes = sorted(boxes, key=lambda x: x[2] * x[3], reverse=True)
        
    keep = []
    
    while len(sorted_boxes) > 0:
        best_box = sorted_boxes[0]
        keep.append(best_box)
        sorted_boxes = sorted_boxes[1:]
        
        remaining = []
        for box in sorted_boxes:
            iou = calculate_iou(best_box, box)
            
            # Check containment (nested boxes)
            # If 'box' is mostly contained in 'best_box', suppress it
            containment_a = calculate_containment(box, best_box) # fraction of box inside best_box
            containment_b = calculate_containment(best_box, box) # fraction of best_box inside box
            
            if iou < iou_threshold and containment_a < containment_threshold and containment_b < containment_threshold:
                remaining.append(box)
                
        sorted_boxes = remaining
        
    return keep

def get_string_similarity(s1: str, s2: str) -> float:
    """Returns the similarity score [0.0, 1.0] between two strings using SequenceMatcher."""
    if not s1 or not s2:
        return 0.0
    return difflib.SequenceMatcher(None, s1.lower(), s2.lower()).ratio()

def clean_text_basic(text: str) -> str:
    """Basic text cleaning to remove noise characters, keeping only alphanumeric and basic spaces/dashes."""
    if not text:
        return ""
    # Keep only alphanumeric characters, spaces, dashes, dots, and forward slashes
    cleaned = re.sub(r'[^a-zA-Z0-9\s\-\.\/]', '', text)
    # Collapse multiple spaces
    cleaned = re.sub(r'\s+', ' ', cleaned)
    return cleaned.strip()

def find_connected_components(nodes_count: int, adjacency_list: dict) -> list:
    """Finds connected components in an adjacency list representing a graph."""
    visited = set()
    components = []
    for node in range(nodes_count):
        if node not in visited:
            component = []
            queue = [node]
            visited.add(node)
            while queue:
                curr = queue.pop(0)
                component.append(curr)
                for neighbor in adjacency_list.get(curr, []):
                    if neighbor not in visited:
                        visited.add(neighbor)
                        queue.append(neighbor)
            components.append(component)
    return components

def spatial_clustering(boxes: list, distance_threshold: float = 60.0, iou_threshold: float = 0.3) -> list:
    """
    Groups bounding boxes that are close spatially.
    Each box in the input is expected to have at least [x, y, w, h] as its first four elements.
    Constructs an adjacency list of connected boxes, finds connected components,
    and returns a list of lists where each inner list contains indices of boxes in the same cluster.
    """
    n = len(boxes)
    adj = {i: [] for i in range(n)}
    
    for i in range(n):
        box_i = boxes[i]
        c_i = get_rect_center(box_i[:4])
        for j in range(i + 1, n):
            box_j = boxes[j]
            c_j = get_rect_center(box_j[:4])
            
            # Check centroid distance
            dist = get_distance(c_i, c_j)
            # Check IoU
            iou = calculate_iou(box_i[:4], box_j[:4])
            
            # If they are close spatially or have high overlap, group them
            if dist < distance_threshold or iou > iou_threshold:
                adj[i].append(j)
                adj[j].append(i)
                
    return find_connected_components(n, adj)


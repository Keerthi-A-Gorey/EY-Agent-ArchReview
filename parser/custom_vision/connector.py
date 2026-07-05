import cv2
import numpy as np
from parser.custom_vision.utils import to_grayscale, get_distance, get_rect_center

class ConnectorDetector:
    def __init__(self, max_spatial_distance: float = 380.0, min_line_density: float = 0.15):
        self.max_spatial_distance = max_spatial_distance
        self.min_line_density = min_line_density

    def skeletonize(self, edge_mask: np.ndarray) -> np.ndarray:
        """
        Performs morphological thinning to generate a single-pixel skeleton of connection lines.
        100% offline and deterministic.
        """
        size = np.size(edge_mask)
        skel = np.zeros(edge_mask.shape, np.uint8)
        element = cv2.getStructuringElement(cv2.MORPH_CROSS, (3, 3))
        temp_img = edge_mask.copy()
        
        # Limit iterations to avoid infinite loops on noisy data
        max_iters = 100
        for _ in range(max_iters):
            eroded = cv2.erode(temp_img, element)
            temp = cv2.dilate(eroded, element)
            temp = cv2.subtract(temp_img, temp)
            skel = cv2.bitwise_or(skel, temp)
            temp_img = eroded.copy()
            
            if cv2.countNonZero(temp_img) == 0:
                break
                
        return skel

    def build_edge_mask(self, image: np.ndarray, nodes: list, text_blocks: list) -> np.ndarray:
        """
        Creates a clean edge mask by running adaptive thresholding and masking out
        node and text bounding boxes (with padding).
        """
        # Take the minimum of B, G, R channels to preserve high contrast for colored lines
        min_rgb = np.min(image, axis=2)
        # Adaptive thresholding to extract lines and drawings
        thresh = cv2.adaptiveThreshold(
            min_rgb, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, 
            cv2.THRESH_BINARY_INV, 11, 2
        )
        
        # Mask out detected nodes with minimal padding to preserve line endpoints
        for node in nodes:
            x, y, w, h = node["bbox"]
            pad = 1
            px = max(0, x - pad)
            py = max(0, y - pad)
            pw = min(image.shape[1] - px, w + 2 * pad)
            ph = min(image.shape[0] - py, h + 2 * pad)
            cv2.rectangle(thresh, (px, py), (px + pw, py + ph), 0, -1)
            
        # Mask out text blocks with minimal padding
        for block in text_blocks:
            x, y, w, h = block["bbox"]
            pad = 1
            px = max(0, x - pad)
            py = max(0, y - pad)
            pw = min(image.shape[1] - px, w + 2 * pad)
            ph = min(image.shape[0] - py, h + 2 * pad)
            cv2.rectangle(thresh, (px, py), (px + pw, py + ph), 0, -1)
            
        return thresh

    def find_ports(self, skel: np.ndarray, bbox: tuple, search_radius: int = 15) -> list:
        """Finds active pixels on the skeleton that are close to the node's bounding box."""
        x, y, w, h = bbox
        img_h, img_w = skel.shape[:2]
        
        # Bounding box coordinates with search padding
        x1 = max(0, x - search_radius)
        y1 = max(0, y - search_radius)
        x2 = min(img_w - 1, x + w + search_radius)
        y2 = min(img_h - 1, y + h + search_radius)
        
        ports = []
        # Walk the padded ring around the node bounding box
        for cy in range(y1, y2 + 1):
            for cx in range(x1, x2 + 1):
                # Only check pixels in the outer padded ring, not inside the original box
                is_inside_node = (x <= cx <= x + w) and (y <= cy <= y + h)
                if not is_inside_node and skel[cy, cx] == 255:
                    ports.append((cy, cx))
        return ports

    def check_connection_bfs(self, skel: np.ndarray, start_ports: list, target_ports: list, max_len: int = 600) -> tuple:
        """
        Runs a gap-tolerant BFS on the skeleton from start ports to target ports.
        Allows bridging small gaps (jumps) for dashed lines or low-res files.
        Returns: (connected: bool, path_coords: list, num_jumps: int, last_pixel: tuple)
        """
        if not start_ports or not target_ports:
            return False, [], 0, None
            
        target_set = set(target_ports)
        queue = []
        visited = set()
        
        # Parent mapping to reconstruct path coordinates at the end
        parent = {}
        
        for p in start_ports:
            queue.append((p[0], p[1], 0, 0)) # y, x, length, jumps
            visited.add(p)
            parent[p] = None
            
        img_h, img_w = skel.shape[:2]
        found = False
        last_pt = None
        final_jumps = 0
        
        while queue:
            cy, cx, length, jumps = queue.pop(0)
            
            if (cy, cx) in target_set:
                found = True
                last_pt = (cy, cx)
                final_jumps = jumps
                break
                
            if length > max_len:
                continue
                
            # Find neighbors
            neighbors = []
            # 1. 8-neighbors (immediate connected pixels)
            for dy in [-1, 0, 1]:
                for dx in [-1, 0, 1]:
                    if dy == 0 and dx == 0:
                        continue
                    ny, nx = cy + dy, cx + dx
                    if 0 <= ny < img_h and 0 <= nx < img_w:
                        if skel[ny, nx] == 255 and (ny, nx) not in visited:
                            neighbors.append((ny, nx, False))
                            
            # 2. Gap jumping (up to 3 pixels in a 7x7 window) if no immediate neighbors
            # Tolerates partially broken lines or low-res diagrams. Limit to 8 jumps.
            if not neighbors and jumps < 8:
                for dy in range(-3, 4):
                    for dx in range(-3, 4):
                        if abs(dy) <= 1 and abs(dx) <= 1:
                            continue
                        ny, nx = cy + dy, cx + dx
                        if 0 <= ny < img_h and 0 <= nx < img_w:
                            if skel[ny, nx] == 255 and (ny, nx) not in visited:
                                neighbors.append((ny, nx, True))
                                
            for ny, nx, is_jump in neighbors:
                visited.add((ny, nx))
                parent[(ny, nx)] = (cy, cx)
                new_len = length + 1
                new_jumps = jumps + (1 if is_jump else 0)
                queue.append((ny, nx, new_len, new_jumps))
                
        if found:
            # Reconstruct exact path coordinates from parent pointers
            path_coords = []
            curr = last_pt
            while curr is not None:
                path_coords.append(curr)
                curr = parent.get(curr)
            path_coords.reverse()
            return True, path_coords, final_jumps, last_pt
            
        return False, [], 0, None

    def detect_arrow_direction(self, edge_mask: np.ndarray, pt1: tuple, pt2: tuple) -> str:
        """
        Determines direction between two endpoint coordinates.
        Checks pixel density near pt1 vs pt2 in the edge_mask.
        Returns: "forward" (pt1 -> pt2), "reverse" (pt2 -> pt1), or "UNKNOWN".
        """
        h, w = edge_mask.shape[:2]
        
        def get_local_density(pt):
            py, px = pt
            # Compute sum of edge pixels in an 11x11 window around the point
            y1 = max(0, py - 5)
            y2 = min(h - 1, py + 5)
            x1 = max(0, px - 5)
            x2 = min(w - 1, px + 5)
            crop = edge_mask[y1:y2+1, x1:x2+1]
            return float(np.sum(crop) / 255.0)
            
        density1 = get_local_density(pt1)
        density2 = get_local_density(pt2)
        
        # The endpoint with the arrowhead will have significantly higher pixel density (thickness/branches)
        if density2 > 1.35 * density1:
            return "forward"
        elif density1 > 1.35 * density2:
            return "reverse"
        else:
            return "UNKNOWN"

    def detect_connections(self, image: np.ndarray, nodes: list, text_blocks: list) -> list:
        """
        Detects edges/connections between nodes.
        Returns a list of dicts: {"source": str, "target": str, "confidence": float, "path": list}
        """
        if len(nodes) < 2:
            return []
            
        edge_mask = self.build_edge_mask(image, nodes, text_blocks)
        skel = self.skeletonize(edge_mask)
        
        edges = []
        
        # Pre-find start and target ports for each node
        node_ports = {}
        for node in nodes:
            ports = self.find_ports(skel, node["bbox"])
            node_ports[node["id"]] = ports
            
        # Helper to compute path continuity in the edge mask
        def compute_path_continuity(path_coords):
            if not path_coords:
                return 0.0
            active_count = sum(1 for y, x in path_coords if edge_mask[y, x] == 255)
            return active_count / len(path_coords)
            
        # Iterate over node pairs
        # Spatial pre-filtering: check nodes within a distance limit to prevent O(n^2) slowdown
        for i in range(len(nodes)):
            node_a = nodes[i]
            center_a = get_rect_center(node_a["bbox"])
            
            for j in range(i + 1, len(nodes)):
                node_b = nodes[j]
                center_b = get_rect_center(node_b["bbox"])
                
                # Check spatial distance
                dist = get_distance(center_a, center_b)
                if dist > self.max_spatial_distance:
                    continue
                    
                ports_a = node_ports[node_a["id"]]
                ports_b = node_ports[node_b["id"]]
                
                # Run BFS tracing
                connected, path_coords, jumps, last_pt = self.check_connection_bfs(skel, ports_a, ports_b)
                
                if connected:
                    # Reconstruct true endpoints closest to node boundaries
                    closest_start_pt = path_coords[0]
                    
                    def dist_to_bbox(pt, bbox):
                        py, px = pt
                        nx, ny, nw, nh = bbox
                        cx = max(nx, min(px, nx + nw))
                        cy = max(ny, min(py, ny + nh))
                        return get_distance((px, py), (cx, cy))
                        
                    actual_start_pt = closest_start_pt
                    actual_end_pt = last_pt
                    
                    candidate_start_ports = [p for p in ports_a if get_distance(p, closest_start_pt) < 25]
                    if candidate_start_ports:
                        actual_start_pt = min(candidate_start_ports, key=lambda p: dist_to_bbox(p, node_a["bbox"]))
                        
                    candidate_end_ports = [p for p in ports_b if get_distance(p, last_pt) < 25]
                    if candidate_end_ports:
                        actual_end_pt = min(candidate_end_ports, key=lambda p: dist_to_bbox(p, node_b["bbox"]))
                    
                    # Detect arrowhead direction
                    direction = self.detect_arrow_direction(edge_mask, actual_start_pt, actual_end_pt)
                    
                    # Compute confidence based on path continuity and gap jumps
                    continuity = compute_path_continuity(path_coords)
                    confidence = continuity * (1.0 - 0.05 * jumps)
                    confidence = float(np.clip(confidence, 0.50, 1.0))
                    
                    if direction == "forward":
                        # Arrow points to node_b
                        edges.append({
                            "source": node_a["id"],
                            "target": node_b["id"],
                            "confidence": confidence,
                            "direction": "forward",
                            "path": path_coords
                        })
                    elif direction == "reverse":
                        # Arrow points to node_a
                        edges.append({
                            "source": node_b["id"],
                            "target": node_a["id"],
                            "confidence": confidence,
                            "direction": "reverse",
                            "path": path_coords
                        })
                    else:
                        # Ambiguous direction fallback: direction = UNKNOWN.
                        # Do not infer source/target from layout. Set in deterministic ID order.
                        if node_a["id"] < node_b["id"]:
                            src, tgt = node_a["id"], node_b["id"]
                        else:
                            src, tgt = node_b["id"], node_a["id"]
                            
                        edges.append({
                            "source": src,
                            "target": tgt,
                            "confidence": confidence * 0.85, # lower confidence due to ambiguous direction
                            "direction": "UNKNOWN",
                            "path": path_coords
                        })
                        
        return edges

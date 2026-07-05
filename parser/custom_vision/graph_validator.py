class GraphValidator:
    def __init__(self):
        pass

    def validate(self, nodes: list, edges: list, boundaries: list) -> list:
        """
        Validates the refined entities and returns a list of warning/error string reports.
        """
        warnings = []
        node_ids = set()
        
        # 1. Duplicate Node IDs
        for node in nodes:
            nid = node["id"]
            if nid in node_ids:
                warnings.append(f"Validation Error: Duplicate node ID '{nid}' detected.")
            node_ids.add(nid)
            
        # 2. Dangling Edges
        for edge in edges:
            src = edge["source"]
            tgt = edge["target"]
            if src not in node_ids:
                warnings.append(f"Validation Warning: Dangling edge source node '{src}' does not exist.")
            if tgt not in node_ids:
                warnings.append(f"Validation Warning: Dangling edge target node '{tgt}' does not exist.")
                
        # 3. Boundary validations
        boundary_ids = {b["id"] for b in boundaries}
        
        # We can reconstruct geometric containment to check for nesting cycles
        # Construct containment adjacency
        adj = {b["id"]: [] for b in boundaries}
        
        def contains_geom(bboxA, bboxB):
            ax, ay, aw, ah = bboxA
            bx, by, bw, bh = bboxB
            # tolerance of 10
            return (ax - 10 <= bx and 
                    ay - 10 <= by and 
                    ax + aw + 10 >= bx + bw and 
                    ay + ah + 10 >= by + bh)

        for b1 in boundaries:
            for b2 in boundaries:
                if b1["id"] != b2["id"]:
                    if contains_geom(b1["bbox"], b2["bbox"]):
                        # b1 contains b2 (b1 is parent of b2)
                        adj[b1["id"]].append(b2["id"])
                        
        # Detect cycles in containment using DFS
        visited = {} # state: 0 = unvisited, 1 = visiting, 2 = visited
        for bid in boundary_ids:
            visited[bid] = 0
            
        has_cycle = False
        def dfs(u):
            nonlocal has_cycle
            visited[u] = 1
            for v in adj[u]:
                if visited[v] == 1:
                    has_cycle = True
                    warnings.append(f"Validation Error: Cycle detected in boundary hierarchy containing '{u}' and '{v}'.")
                elif visited[v] == 0:
                    dfs(v)
            visited[u] = 2
            
        for bid in boundary_ids:
            if visited[bid] == 0:
                dfs(bid)
                
        # Orphan boundaries & missing node references
        for b in boundaries:
            b_nodes = b.get("nodes", [])
            if not b_nodes:
                warnings.append(f"Validation Warning: Orphan boundary '{b['id']}' has no enclosed nodes.")
            for nid in b_nodes:
                if nid not in node_ids:
                    warnings.append(f"Validation Warning: Boundary '{b['id']}' references missing node '{nid}'.")
                    
        return warnings

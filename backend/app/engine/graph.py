from typing import Dict, List, Optional
from collections import defaultdict, deque


class TreeNode:
    """Workflow graph node with execution state."""

    __slots__ = [
        "node_id",
        "node_type",
        "data",
        "children",
        "loop_info",
        "parents",
        "loop_next",
        "loop_parent",
        "condition",
        "loop_last",
        "loop_children",
        "debug_skip",
        "input_skip",
    ]

    def __init__(self, node_id: str, node_type: str, data: Dict, condition=None):
        self.node_id = node_id
        self.node_type = node_type
        self.data = data
        self.children: List["TreeNode"] = []
        self.loop_info: List["TreeNode"] = []
        self.parents: List["TreeNode"] = []
        self.loop_next: List["TreeNode"] = []
        self.loop_parent: Optional["TreeNode"] = None
        self.condition = condition
        self.loop_last: List["TreeNode"] = []
        self.loop_children: List["TreeNode"] = []
        self.debug_skip = False
        self.input_skip = False


class WorkflowGraph:
    """DAG representation with per-instance node registry."""

    def __init__(self, nodes: List[Dict], edges: List[Dict], start_node: str):
        self._instances: Dict[str, TreeNode] = {}
        self.nodes = {n["id"]: n for n in nodes}
        self.edges = edges
        self._validate_references(start_node)

        self.root = self._create_node(start_node, "start", {"name": "Start"})
        self._build_graph(self.root, parent=None, current_loop_parent=None)
        self._validate_hierarchy()
        self._check_directed_cycles()

    def _create_node(
        self, node_id: str, node_type: str, data: Dict, condition=None
    ) -> TreeNode:
        if node_id not in self._instances:
            self._instances[node_id] = TreeNode(node_id, node_type, data, condition)
        return self._instances[node_id]

    def get_node(self, node_id: str) -> Optional[TreeNode]:
        return self._instances.get(node_id)

    def all_nodes(self) -> List[TreeNode]:
        return list(self._instances.values())

    def clear(self) -> None:
        self._instances.clear()

    def _validate_references(self, start_node: str) -> None:
        """Fail fast on broken node/edge references.

        Without this, missing node ids can surface as KeyError deep in graph
        construction (hard to interpret when validating headlessly).
        """
        if start_node not in self.nodes:
            raise ValueError(f"start_node id not present in nodes: {start_node}")

        missing_sources: Dict[str, List[str]] = defaultdict(list)
        missing_targets: Dict[str, List[str]] = defaultdict(list)

        for idx, e in enumerate(self.edges):
            src = e.get("source")
            tgt = e.get("target")

            # Keep the representation stable and easy to grep in logs.
            edge_repr = f"edge[{idx}]({src}->{tgt})"

            if src is None or tgt is None:
                raise ValueError(f"edge[{idx}] missing required source/target fields")

            if src not in self.nodes:
                missing_sources[src].append(edge_repr)
            if tgt not in self.nodes:
                missing_targets[tgt].append(edge_repr)

        if missing_sources or missing_targets:
            parts: List[str] = []
            for node_id in sorted(missing_sources.keys()):
                parts.append(
                    f"missing source node '{node_id}' referenced by: {', '.join(missing_sources[node_id])}"
                )
            for node_id in sorted(missing_targets.keys()):
                parts.append(
                    f"missing target node '{node_id}' referenced by: {', '.join(missing_targets[node_id])}"
                )
            raise ValueError("Invalid workflow graph: " + "; ".join(parts))

    def _find_edges(self, source: str) -> List[Dict]:
        return [e for e in self.edges if e.get("source") == source]

    def _build_graph(
        self,
        node: TreeNode,
        parent: Optional[TreeNode],
        current_loop_parent: Optional[TreeNode],
    ):
        node.loop_parent = current_loop_parent
        if current_loop_parent:
            current_loop_parent.loop_children.append(node)

        if parent and parent not in node.parents:
            node.parents.append(parent)

        for edge in self._find_edges(node.node_id):
            self._process_edge(node, edge, current_loop_parent)

    def _process_edge(
        self, node: TreeNode, edge: Dict, current_loop_parent: Optional[TreeNode]
    ):
        source_handle = edge.get("sourceHandle", "")
        target_id = edge["target"]
        target_node = self._create_node(
            target_id, self.nodes[target_id]["type"], self.nodes[target_id]["data"]
        )

        try:
            if source_handle == "":
                self._validate_normal_edge(node, target_node, current_loop_parent)
                self._add_child(node, target_node, current_loop_parent)
            elif source_handle.startswith("condition"):
                try:
                    condition_index = int(source_handle.split("-")[-1])
                except (ValueError, TypeError):
                    raise ValueError(f"Invalid condition type: {source_handle}")
                self._validate_condition_edge(
                    node, target_node, current_loop_parent, condition_index
                )
                target_node.condition = condition_index
                self._add_child(node, target_node, current_loop_parent)
            elif source_handle == "loop_body":
                self._validate_loop_body_edge(node)
                self._add_loop_child(node, target_node)
            elif source_handle == "loop_next":
                self._validate_loop_next_edge(node, target_node)
                self._add_loop_exit(node, target_node)
            else:
                raise ValueError(f"Invalid edge type: {source_handle}")
        except ValueError as e:
            raise type(e)(
                f"Node {node.data['name']} -> {target_node.data['name']}: {str(e)}"
            ) from e

    def _validate_normal_edge(
        self,
        source: TreeNode,
        target: TreeNode,
        current_loop_parent: Optional[TreeNode],
    ):
        if target.loop_parent not in {None, current_loop_parent}:
            raise ValueError(
                f"Cross-hierarchy connection: {source.data['name']} "
                f"-> {target.data['name']}"
            )

    def _validate_condition_edge(
        self,
        source: TreeNode,
        target: TreeNode,
        current_loop_parent: Optional[TreeNode],
        condition_index: int,
    ):
        if source.node_type != "condition":
            raise ValueError("Condition edge used on non-condition node")
        if target.loop_parent not in {None, current_loop_parent}:
            raise ValueError(
                f"Cross-hierarchy connection: {source.data['name']} "
                f"-> {target.data['name']}"
            )

    def _validate_loop_body_edge(self, node: TreeNode):
        if node.node_type != "loop":
            raise ValueError("loop_body edge used on non-loop node")

    def _validate_loop_next_edge(self, node: TreeNode, target_node: TreeNode):
        if node.loop_parent != target_node:
            raise ValueError("loop_next edge does not point back to loop node")
        if node.node_type == "condition":
            raise ValueError("loop_next exit cannot be a condition node")
        if target_node.node_type != "loop":
            raise ValueError("loop_next edge used on non-loop node")
        if len(target_node.loop_next) >= 1:
            raise ValueError("Loop node can only have one loop_next exit")

    def _get_hierarchy_path(self, node: TreeNode) -> str:
        path = []
        current = node.loop_parent
        while current:
            path.append(current.data["name"])
            current = current.loop_parent
        return "->".join(reversed(path)) if path else "root"

    def _add_child(
        self,
        parent: TreeNode,
        child: TreeNode,
        current_loop_parent: Optional[TreeNode],
    ):
        if child not in parent.children:
            parent.children.append(child)
            self._build_graph(child, parent, current_loop_parent)

    def _add_loop_child(self, loop_node: TreeNode, child: TreeNode):
        if child not in loop_node.loop_info:
            loop_node.loop_info.append(child)
            if len(loop_node.loop_info) > 1:
                raise ValueError("Loop node can only have one loop_body entry")
            self._build_graph(child, None, loop_node)

    def _add_loop_exit(self, last_child_node: TreeNode, loop_node: TreeNode):
        if last_child_node not in loop_node.loop_last:
            loop_node.loop_last.append(last_child_node)

    def _validate_hierarchy(self):
        for node in self._instances.values():
            for child in node.children:
                if child.loop_parent != node.loop_parent:
                    raise ValueError(
                        f"Hierarchy break: {node.data['name']} -> {child.data['name']}"
                    )

    def _check_directed_cycles(self):
        visited = defaultdict(int)
        path = deque()
        path_name = deque()
        cycle = None
        cycle_name = None

        def dfs(current: TreeNode):
            nonlocal cycle, cycle_name
            if visited[current.node_id] == 1:
                cycle = list(path) + [current.node_id]
                cycle_name = list(path_name) + [current.data["name"]]
                raise ValueError("")
            if visited[current.node_id] == 2:
                return

            visited[current.node_id] = 1
            path.append(current.node_id)
            path_name.append(current.data["name"])

            for child in current.children + current.loop_info + current.loop_next:
                dfs(child)

            visited[current.node_id] = 2
            path.pop()
            path_name.pop()

        try:
            for node in self._instances.values():
                if visited[node.node_id] == 0:
                    dfs(node)
        except ValueError:
            if cycle_name:
                cycle_str = " -> ".join(cycle_name)
                raise ValueError(
                    f"Detected directed cycle: {cycle_str}. "
                    "Use loop nodes for iteration."
                )

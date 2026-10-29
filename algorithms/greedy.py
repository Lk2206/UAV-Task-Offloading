"""
Greedy Task Offloading Algorithm

Complexity Analysis:
    - Time Complexity: O(N * (1 + E + C)), where N is the number of tasks,
      E is the number of Edge servers, and C is the number of Cloud servers.
      For each task, we evaluate feasibility across candidate locations and select the minimum delay.
    - Space Complexity: O(N + U + E + C) for deep copies of resources and storing allocations.

Heuristic Note:
    Greedy makes locally optimal decisions per task without backtracking or considering
    future task demands. It does NOT guarantee a global optimum.
"""

from cost import (
    calculate_uav_cost,
    calculate_edge_cost,
    calculate_cloud_cost
)


class AllocationList(list):
    """List of allocations with attached aggregate metrics for backward compatibility."""
    def __init__(self, items, metrics=None):
        super().__init__(items)
        self.metrics = metrics or {}


def resolve_network_route(network, source_node, target_node, route_cache=None):
    """
    Resolve network latency and path between source_node and target_node.
    Uses an optional per-source cache of Dijkstra results to avoid recomputing
    shortest paths on every task-server pair.
    Returns (float('inf'), []) when network is provided and target is unreachable.
    """
    if network is None:
        return 0.0, [source_node, target_node]

    if route_cache is not None:
        if source_node not in route_cache:
            route_cache[source_node] = network.dijkstra(source_node, return_paths=True)
        distances, paths = route_cache[source_node]
        dist = distances.get(target_node, float("inf"))
        path = paths.get(target_node, [])
    else:
        dist, path = network.get_shortest_path(source_node, target_node)

    if dist == float("inf"):
        return float("inf"), []
    return dist, (path if path else [source_node, target_node])


def compute_tier_utilization(nodes):
    """Compute aggregate CPU utilization percentage for a collection of compute nodes."""
    total_cap = sum(n.cpu_capacity for n in nodes)
    if total_cap <= 0:
        return 0.0
    used_cpu = sum(n.used_cpu for n in nodes)
    return round((used_cpu / total_cap) * 100.0, 2)


def _build_remote_option(task, server, target_type, label_prefix, cost_fn, uav_node, network, route_cache):
    """Evaluate a remote Edge/Cloud server candidate for a task, or return None if infeasible."""
    if not server.has_capacity(task):
        return None
    target_node = f"{label_prefix} {server.server_id}"
    latency, path = resolve_network_route(network, uav_node, target_node, route_cache=route_cache)
    if latency == float("inf"):
        return None
    cost = cost_fn(task, server, network_latency=latency)
    if cost["total_delay"] == float("inf"):
        return None
    return {
        "target_type": target_type,
        "target_obj": server,
        "location": target_node,
        "transmission_delay": cost["transmission_time"],
        "network_latency": latency,
        "processing_delay": cost["processing_time"],
        "total_delay": cost["total_delay"],
        "energy": cost["uav_energy"],
        "path": path
    }


def greedy_offloading(
    tasks,
    uavs,
    edge_servers,
    cloud_servers,
    network=None,
    clone_resources=True
):
    """
    Greedy task offloading with resource constraints.

    For every task:
    1. Clone resources (if clone_resources=True) to prevent mutation of shared state.
    2. Identify candidate locations: local originating UAV, Edge servers, Cloud servers.
    3. Query network graph (via Dijkstra) for communication latencies.
    4. Compute processing, transmission, and total delay.
    5. Filter out infeasible options (capacity exceeded or infinite delay).
    6. Select the feasible option with minimum total delay.
    7. Allocate resources and update remaining capacities.
    8. Mark task as 'Not Allocated' if no feasible option exists.
    """
    # Normalize inputs to lists
    uav_list = list(uavs) if isinstance(uavs, (list, tuple)) else [uavs]
    edge_list = list(edge_servers) if isinstance(edge_servers, (list, tuple)) else [edge_servers]
    cloud_list = list(cloud_servers) if isinstance(cloud_servers, (list, tuple)) else [cloud_servers]

    # Create isolated resource copies to prevent side effects
    if clone_resources:
        uav_map = {u.uav_id: u.clone() for u in uav_list}
        edge_map = {e.server_id: e.clone() for e in edge_list}
        cloud_map = {c.server_id: c.clone() for c in cloud_list}
    else:
        uav_map = {u.uav_id: u for u in uav_list}
        edge_map = {e.server_id: e for e in edge_list}
        cloud_map = {c.server_id: c for c in cloud_list}

    allocations = []
    route_cache = {}
    total_delay = 0.0
    total_energy = 0.0
    total_tx_delay = 0.0
    total_proc_delay = 0.0
    allocated_count = 0
    unallocated_count = 0
    deadline_misses = 0

    for task in tasks:
        source_uav = uav_map.get(task.uav_id)
        uav_node = f"UAV {task.uav_id}"

        # Evaluate candidate options
        options = []

        # 1. Local UAV
        if source_uav is not None and source_uav.has_capacity(task):
            uav_cost = calculate_uav_cost(task, source_uav)
            if uav_cost["total_delay"] != float("inf"):
                options.append({
                    "target_type": "uav",
                    "target_obj": source_uav,
                    "location": f"UAV {source_uav.uav_id}",
                    "transmission_delay": 0.0,
                    "network_latency": 0.0,
                    "processing_delay": uav_cost["processing_time"],
                    "total_delay": uav_cost["total_delay"],
                    "energy": uav_cost["uav_energy"],
                    "path": [uav_node]
                })

        # 2. Edge & 3. Cloud Servers
        remote_specs = [
            (edge_map.values(), "edge", "Edge", calculate_edge_cost),
            (cloud_map.values(), "cloud", "Cloud", calculate_cloud_cost),
        ]
        for servers, target_type, label_prefix, cost_fn in remote_specs:
            for server in servers:
                opt = _build_remote_option(
                    task, server, target_type, label_prefix, cost_fn, uav_node, network, route_cache
                )
                if opt is not None:
                    options.append(opt)

        # Decision rule: Select option with minimum total delay
        if not options:
            unallocated_count += 1
            allocations.append({
                "task_id": task.task_id,
                "uav_id": task.uav_id,
                "task_type": task.task_type,
                "priority": task.priority,
                "location": "Not Allocated",
                "transmission_delay": 0.0,
                "network_latency": 0.0,
                "processing_delay": 0.0,
                "delay": float("inf"),
                "deadline": task.deadline,
                "status": "Infeasible",
                "uav_energy": 0.0,
                "path": []
            })
            continue

        best_option = min(options, key=lambda opt: opt["total_delay"])

        # Commit resource allocation
        best_option["target_obj"].allocate(task)
        allocated_count += 1

        is_deadline_met = best_option["total_delay"] <= task.deadline
        if not is_deadline_met:
            deadline_misses += 1

        total_delay += best_option["total_delay"]
        total_energy += best_option["energy"]
        total_tx_delay += best_option["transmission_delay"]
        total_proc_delay += best_option["processing_delay"]

        allocations.append({
            "task_id": task.task_id,
            "uav_id": task.uav_id,
            "task_type": task.task_type,
            "priority": task.priority,
            "location": best_option["location"],
            "transmission_delay": round(best_option["transmission_delay"], 4),
            "network_latency": round(best_option["network_latency"], 4),
            "processing_delay": round(best_option["processing_delay"], 4),
            "delay": round(best_option["total_delay"], 4),
            "deadline": task.deadline,
            "status": "On-Time" if is_deadline_met else "Missed Deadline",
            "uav_energy": round(best_option["energy"], 4),
            "path": best_option["path"]
        })

    # Compute resource utilizations
    edge_util = compute_tier_utilization(edge_map.values())
    cloud_util = compute_tier_utilization(cloud_map.values())
    uav_util = compute_tier_utilization(uav_map.values())

    metrics = {
        "algorithm": "Greedy",
        "total_delay": round(total_delay, 4),
        "mean_delay": round(total_delay / allocated_count, 4) if allocated_count > 0 else 0.0,
        "total_tx_delay": round(total_tx_delay, 4),
        "total_proc_delay": round(total_proc_delay, 4),
        "total_energy": round(total_energy, 4),
        "tasks_completed": allocated_count,
        "tasks_unallocated": unallocated_count,
        "deadline_misses": deadline_misses,
        "on_time_tasks": allocated_count - deadline_misses,
        "edge_cpu_utilization": edge_util,
        "cloud_cpu_utilization": cloud_util,
        "uav_cpu_utilization": uav_util,
        "is_optimal": False
    }

    return AllocationList(allocations, metrics)
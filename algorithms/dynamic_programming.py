"""
Dynamic Programming (DP) for Optimal UAV Task Offloading

Optimization Model:
    Formulated as a Multiple-Choice Multidimensional Knapsack Problem (MMKP).
    - Given N tasks T_1, ..., T_N.
    - Each task must be assigned to exactly one option from:
        * Local execution on originating UAV (respecting UAV CPU and task slot limits)
        * Offloading to Edge server (respecting Edge CPU capacity and task slot limits)
        * Offloading to Cloud server (respecting Cloud CPU capacity and task slot limits)
        * Unallocated / Dropped (incurs a documented penalty P to prioritize feasibility)
    - Objective:
        Minimize: Sum of task completion delays + Penalty * (Number of Unallocated Tasks)
        Subject to:
            sum_{i in UAV_k} cpu_i <= UAV_k.cpu_capacity
            sum_{i in Edge} cpu_i <= Edge.cpu_capacity
            sum_{i in Cloud} cpu_i <= Cloud.cpu_capacity
            Slot constraints: tasks on server <= server.max_tasks

Complexity Analysis:
    - State Space: (N + 1) * (W_Edge + 1) * (W_Cloud + 1) * prod_{k}(W_UAV_k + 1)
      where W represents the discretized CPU capacity (Capacity / Delta).
    - Time Complexity: O(N * W_Edge * W_Cloud * prod_{k} W_UAV_k * |Locations|).
      For 1 Edge, 1 Cloud, and small instances, this runs in pseudo-polynomial time O(N * W_E * W_C).
    - Space Complexity: O(N * W_Edge * W_Cloud) storing DP stage transitions.

Optimality Guarantee:
    Because this problem exhibits optimal substructure and overlapping subproblems under
    additive costs and independent resource budgets, Bellman's principle of optimality holds.
    The solution is mathematically GUARANTEED to be optimal for the stated discretized MMKP model.
    Limitations: Does not model dynamic task arrivals or time-varying queue dynamics during execution.
"""

import math
from cost import (
    calculate_uav_cost,
    calculate_edge_cost,
    calculate_cloud_cost
)
from algorithms.greedy import AllocationList, resolve_network_route

# Penalty for leaving a task unallocated (seconds)
UNALLOCATED_PENALTY = 1000.0

# Safety threshold to prevent out-of-memory errors on large instances
MAX_DP_STATES = 150000
MAX_RECOMMENDED_TASKS = 25


class DPInstanceTooLargeError(ValueError):
    """Raised when an instance exceeds exact DP computational limits."""
    pass


def dynamic_programming_offloading(
    tasks,
    uavs,
    edge_servers,
    cloud_servers,
    network=None,
    discretization_step=1.0,
    max_states=MAX_DP_STATES
):
    """
    Exact Dynamic Programming solver for UAV Task Offloading.

    Parameters:
        tasks: list of Task objects
        uavs: list of UAV objects
        edge_servers: list or single EdgeServer object
        cloud_servers: list or single CloudServer object
        network: Graph instance for shortest path latencies (optional)
        discretization_step: CPU discretization quantum in GC (default 1.0 GC)
        max_states: maximum number of reachable states allowed before aborting

    Returns:
        AllocationList of task allocations with aggregate metrics.
    """
    if not tasks:
        metrics = {
            "algorithm": "Dynamic Programming",
            "total_delay": 0.0,
            "mean_delay": 0.0,
            "total_tx_delay": 0.0,
            "total_proc_delay": 0.0,
            "total_energy": 0.0,
            "tasks_completed": 0,
            "tasks_unallocated": 0,
            "deadline_misses": 0,
            "on_time_tasks": 0,
            "edge_cpu_utilization": 0.0,
            "cloud_cpu_utilization": 0.0,
            "uav_cpu_utilization": 0.0,
            "dp_states_evaluated": 0,
            "is_optimal": True
        }
        return AllocationList([], metrics)

    # Discretization and state-bound validation
    step = float(discretization_step)
    if step <= 0 or not math.isfinite(step):
        raise ValueError("discretization_step must be a positive finite number.")
    if int(max_states) < 1:
        raise ValueError("max_states must be at least 1.")

    num_tasks = len(tasks)
    if num_tasks > MAX_RECOMMENDED_TASKS:
        raise DPInstanceTooLargeError(
            f"Task count ({num_tasks}) exceeds DP threshold ({MAX_RECOMMENDED_TASKS}). "
            f"The multidimensional knapsack state space grows exponentially with N. "
            f"Use Greedy for larger instances."
        )

    uav_list = list(uavs) if isinstance(uavs, (list, tuple)) else [uavs]
    edge_list = list(edge_servers) if isinstance(edge_servers, (list, tuple)) else [edge_servers]
    cloud_list = list(cloud_servers) if isinstance(cloud_servers, (list, tuple)) else [cloud_servers]

    # Map UAV, Edge, and Cloud IDs
    uav_map = {u.uav_id: u for u in uav_list}
    sorted_uav_ids = sorted(uav_map.keys())
    uav_index_map = {uid: idx for idx, uid in enumerate(sorted_uav_ids)}

    edge_map = {e.server_id: e for e in edge_list}
    sorted_edge_ids = sorted(edge_map.keys())
    edge_index_map = {eid: idx for idx, eid in enumerate(sorted_edge_ids)}

    cloud_map = {c.server_id: c for c in cloud_list}
    sorted_cloud_ids = sorted(cloud_map.keys())
    cloud_index_map = {cid: idx for idx, cid in enumerate(sorted_cloud_ids)}

    # Compute discrete capacity bounds and slot limits
    edge_caps_disc = tuple(
        int(math.floor(edge_map[eid].cpu_capacity / step))
        for eid in sorted_edge_ids
    )
    cloud_caps_disc = tuple(
        int(math.floor(cloud_map[cid].cpu_capacity / step))
        for cid in sorted_cloud_ids
    )
    uav_caps_disc = tuple(
        int(math.floor(uav_map[uid].cpu_capacity / step))
        for uid in sorted_uav_ids
    )

    edge_slots_max = tuple(edge_map[eid].max_tasks for eid in sorted_edge_ids)
    cloud_slots_max = tuple(cloud_map[cid].max_tasks for cid in sorted_cloud_ids)
    uav_slots_max = tuple(uav_map[uid].max_tasks for uid in sorted_uav_ids)

    # Track slot usage in DP state only when max_tasks can actually bind (< num_tasks)
    edge_track_slots = tuple(cap < num_tasks for cap in edge_slots_max)
    cloud_track_slots = tuple(cap < num_tasks for cap in cloud_slots_max)
    uav_track_slots = tuple(cap < num_tasks for cap in uav_slots_max)

    # Precalculate costs and latencies for each task across candidate options
    task_options = []
    route_cache = {}
    for task in tasks:
        opts = []
        uav_node = f"UAV {task.uav_id}"
        source_uav = uav_map.get(task.uav_id)
        r_disc = 0 if task.cpu_required == 0 else max(1, int(math.ceil((task.cpu_required / step) - 1e-9)))

        # Option 1: Local UAV
        if (
            source_uav is not None
            and source_uav.max_tasks >= 1
            and task.cpu_required <= source_uav.cpu_capacity
        ):
            u_cost = calculate_uav_cost(task, source_uav)
            if u_cost["total_delay"] != float("inf"):
                u_idx = uav_index_map[task.uav_id]
                opts.append({
                    "loc_type": "uav",
                    "loc_id": task.uav_id,
                    "loc_name": f"UAV {task.uav_id}",
                    "edge_idx": None,
                    "r_edge": 0,
                    "cloud_idx": None,
                    "r_cloud": 0,
                    "uav_idx": u_idx,
                    "r_uav": r_disc,
                    "tx_delay": 0.0,
                    "net_latency": 0.0,
                    "proc_delay": u_cost["processing_time"],
                    "total_delay": u_cost["total_delay"],
                    "energy": u_cost["uav_energy"],
                    "cost": u_cost["total_delay"],
                    "path": [uav_node]
                })

        # Option 2: Edge Servers
        for eid in sorted_edge_ids:
            edge = edge_map[eid]
            if edge.max_tasks < 1 or task.cpu_required > edge.cpu_capacity:
                continue
            edge_node = f"Edge {edge.server_id}"
            edge_latency, edge_path = resolve_network_route(
                network, uav_node, edge_node, route_cache=route_cache
            )
            if edge_latency == float("inf"):
                continue

            e_cost = calculate_edge_cost(task, edge, network_latency=edge_latency)
            if e_cost["total_delay"] != float("inf"):
                opts.append({
                    "loc_type": "edge",
                    "loc_id": edge.server_id,
                    "loc_name": edge_node,
                    "edge_idx": edge_index_map[eid],
                    "r_edge": r_disc,
                    "cloud_idx": None,
                    "r_cloud": 0,
                    "uav_idx": None,
                    "r_uav": 0,
                    "tx_delay": e_cost["transmission_time"],
                    "net_latency": edge_latency,
                    "proc_delay": e_cost["processing_time"],
                    "total_delay": e_cost["total_delay"],
                    "energy": e_cost["uav_energy"],
                    "cost": e_cost["total_delay"],
                    "path": edge_path
                })

        # Option 3: Cloud Servers
        for cid in sorted_cloud_ids:
            cloud = cloud_map[cid]
            if cloud.max_tasks < 1 or task.cpu_required > cloud.cpu_capacity:
                continue
            cloud_node = f"Cloud {cloud.server_id}"
            cloud_latency, cloud_path = resolve_network_route(
                network, uav_node, cloud_node, route_cache=route_cache
            )
            if cloud_latency == float("inf"):
                continue

            c_cost = calculate_cloud_cost(task, cloud, network_latency=cloud_latency)
            if c_cost["total_delay"] != float("inf"):
                opts.append({
                    "loc_type": "cloud",
                    "loc_id": cloud.server_id,
                    "loc_name": cloud_node,
                    "edge_idx": None,
                    "r_edge": 0,
                    "cloud_idx": cloud_index_map[cid],
                    "r_cloud": r_disc,
                    "uav_idx": None,
                    "r_uav": 0,
                    "tx_delay": c_cost["transmission_time"],
                    "net_latency": cloud_latency,
                    "proc_delay": c_cost["processing_time"],
                    "total_delay": c_cost["total_delay"],
                    "energy": c_cost["uav_energy"],
                    "cost": c_cost["total_delay"],
                    "path": cloud_path
                })

        # Option 4: Unallocated option (Fallback penalty)
        opts.append({
            "loc_type": "unallocated",
            "loc_id": None,
            "loc_name": "Not Allocated",
            "edge_idx": None,
            "r_edge": 0,
            "cloud_idx": None,
            "r_cloud": 0,
            "uav_idx": None,
            "r_uav": 0,
            "tx_delay": 0.0,
            "net_latency": 0.0,
            "proc_delay": 0.0,
            "total_delay": float("inf"),
            "energy": 0.0,
            "cost": UNALLOCATED_PENALTY,
            "path": []
        })

        task_options.append(opts)

    def _advance_resource(used_cpu, used_slots, idx, cpu_req, cap_cpu, track_slot, max_slots):
        if idx is None:
            return used_cpu, used_slots
        new_cpu_val = used_cpu[idx] + cpu_req
        if new_cpu_val > cap_cpu[idx]:
            return None
        new_cpu = list(used_cpu)
        new_cpu[idx] = new_cpu_val
        if track_slot[idx]:
            new_slot_val = used_slots[idx] + 1
            if new_slot_val > max_slots[idx]:
                return None
            new_slots = list(used_slots)
            new_slots[idx] = new_slot_val
            return tuple(new_cpu), tuple(new_slots)
        return tuple(new_cpu), used_slots

    # Initial state: 0 CPU and 0 task slots used per Edge, Cloud, and UAV
    initial_edge_state = tuple(0 for _ in sorted_edge_ids)
    initial_cloud_state = tuple(0 for _ in sorted_cloud_ids)
    initial_uav_state = tuple(0 for _ in sorted_uav_ids)
    initial_state = (
        initial_edge_state,
        initial_cloud_state,
        initial_uav_state,
        initial_edge_state,
        initial_cloud_state,
        initial_uav_state,
    )

    # dp_table maps state -> (min_total_cost, parent_state, choice_dict)
    current_dp = {initial_state: (0.0, None, None)}
    history = []
    total_states_evaluated = 1

    for t_idx, task in enumerate(tasks):
        next_dp = {}
        for state, (cost_so_far, _, _) in current_dp.items():
            e_used, c_used, u_used, e_slots, c_slots, u_slots = state

            for opt in task_options[t_idx]:
                res_e = _advance_resource(
                    e_used, e_slots, opt["edge_idx"], opt["r_edge"],
                    edge_caps_disc, edge_track_slots, edge_slots_max
                )
                if res_e is None:
                    continue

                res_c = _advance_resource(
                    c_used, c_slots, opt["cloud_idx"], opt["r_cloud"],
                    cloud_caps_disc, cloud_track_slots, cloud_slots_max
                )
                if res_c is None:
                    continue

                res_u = _advance_resource(
                    u_used, u_slots, opt["uav_idx"], opt["r_uav"],
                    uav_caps_disc, uav_track_slots, uav_slots_max
                )
                if res_u is None:
                    continue

                new_e, new_e_slots = res_e
                new_c, new_c_slots = res_c
                new_u, new_u_slots = res_u

                new_state = (new_e, new_c, new_u, new_e_slots, new_c_slots, new_u_slots)
                new_cost = cost_so_far + opt["cost"]

                if new_state not in next_dp or new_cost < next_dp[new_state][0]:
                    next_dp[new_state] = (new_cost, state, opt)

        total_states_evaluated += len(next_dp)
        if len(next_dp) > max_states:
            raise DPInstanceTooLargeError(
                f"DP reached {len(next_dp)} states in stage {t_idx + 1}, exceeding max_states={max_states}. "
                f"Increase discretization_step (currently {discretization_step}) or reduce task workload."
            )

        history.append(next_dp)
        current_dp = next_dp

    # Select final optimal state with lowest cost
    if not current_dp:
        raise ValueError("DP could not find any feasible states.")

    best_final_state = min(current_dp.keys(), key=lambda st: current_dp[st][0])
    best_cost = current_dp[best_final_state][0]

    # Reconstruct allocation decisions
    reversed_allocations = []
    total_delay = 0.0
    total_energy = 0.0
    total_tx_delay = 0.0
    total_proc_delay = 0.0
    curr_state = best_final_state
    for t_idx in range(len(tasks) - 1, -1, -1):
        cost_so_far, prev_state, choice = history[t_idx][curr_state]
        task = tasks[t_idx]

        is_allocated = choice["loc_type"] != "unallocated"
        delay_val = choice["total_delay"] if is_allocated else float("inf")
        is_deadline_met = (delay_val <= task.deadline) if is_allocated else False

        if is_allocated:
            total_delay += delay_val
            total_energy += choice["energy"]
            total_tx_delay += choice["tx_delay"]
            total_proc_delay += choice["proc_delay"]

        reversed_allocations.append({
            "task_id": task.task_id,
            "uav_id": task.uav_id,
            "task_type": task.task_type,
            "priority": task.priority,
            "location": choice["loc_name"],
            "transmission_delay": round(choice["tx_delay"], 4),
            "network_latency": round(choice["net_latency"], 4),
            "processing_delay": round(choice["proc_delay"], 4),
            "delay": round(delay_val, 4) if is_allocated else float("inf"),
            "deadline": task.deadline,
            "status": ("On-Time" if is_deadline_met else "Missed Deadline") if is_allocated else "Infeasible",
            "uav_energy": round(choice["energy"], 4),
            "path": choice["path"]
        })
        curr_state = prev_state

    allocations = list(reversed(reversed_allocations))

    # Calculate metrics
    completed_tasks = [a for a in allocations if a["location"] != "Not Allocated"]
    unallocated_count = len(allocations) - len(completed_tasks)
    deadline_misses = sum(1 for a in completed_tasks if a["status"] == "Missed Deadline")

    edge_used_cpu = sum(
        t.cpu_required for t, a in zip(tasks, allocations)
        if a["location"].startswith("Edge")
    )
    cloud_used_cpu = sum(
        t.cpu_required for t, a in zip(tasks, allocations)
        if a["location"].startswith("Cloud")
    )
    uav_used_cpu = sum(
        t.cpu_required for t, a in zip(tasks, allocations)
        if a["location"].startswith("UAV")
    )

    edge_total_cap = sum(e.cpu_capacity for e in edge_list)
    cloud_total_cap = sum(c.cpu_capacity for c in cloud_list)
    edge_util = (edge_used_cpu / edge_total_cap * 100.0) if edge_total_cap > 0 else 0.0
    cloud_util = (cloud_used_cpu / cloud_total_cap * 100.0) if cloud_total_cap > 0 else 0.0
    uav_total_cap = sum(u.cpu_capacity for u in uav_list)
    uav_util = (uav_used_cpu / uav_total_cap * 100.0) if uav_total_cap > 0 else 0.0

    metrics = {
        "algorithm": "Dynamic Programming",
        "total_delay": round(total_delay, 4),
        "mean_delay": round(total_delay / len(completed_tasks), 4) if completed_tasks else 0.0,
        "total_tx_delay": round(total_tx_delay, 4),
        "total_proc_delay": round(total_proc_delay, 4),
        "total_energy": round(total_energy, 4),
        "tasks_completed": len(completed_tasks),
        "tasks_unallocated": unallocated_count,
        "deadline_misses": deadline_misses,
        "on_time_tasks": len(completed_tasks) - deadline_misses,
        "edge_cpu_utilization": round(edge_util, 2),
        "cloud_cpu_utilization": round(cloud_util, 2),
        "uav_cpu_utilization": round(uav_util, 2),
        "dp_states_evaluated": total_states_evaluated,
        "discretization_step": step,
        "is_optimal": True
    }

    return AllocationList(allocations, metrics)

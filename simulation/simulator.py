"""
Unified Simulation Engine for UAV Task Offloading

Integrates:
- Workload generation with configurable deterministic seeds
- Network topology construction with Dijkstra shortest-latency routing
- Execution of Greedy and Dynamic Programming (MMKP) offloading algorithms
- Comprehensive metric collection and fair algorithm comparison
"""

import time
import random
from models import Task, UAV, EdgeServer, CloudServer
from algorithms.graph import Graph
from algorithms.greedy import greedy_offloading
from algorithms.dynamic_programming import (
    dynamic_programming_offloading,
    DPInstanceTooLargeError,
    MAX_RECOMMENDED_TASKS
)


TASK_TYPES = [
    {"name": "Image Processing", "size_range": (300, 600), "cpu_range": (3.0, 5.0), "priority": "High", "deadline_range": (4.0, 7.0)},
    {"name": "Object Detection", "size_range": (150, 350), "cpu_range": (2.0, 4.0), "priority": "High", "deadline_range": (3.0, 6.0)},
    {"name": "Mapping", "size_range": (600, 950), "cpu_range": (4.0, 6.5), "priority": "Medium", "deadline_range": (6.0, 10.0)},
    {"name": "Surveillance", "size_range": (50, 150), "cpu_range": (0.8, 2.0), "priority": "Low", "deadline_range": (8.0, 14.0)},
    {"name": "Video Analytics", "size_range": (400, 750), "cpu_range": (3.5, 6.0), "priority": "Medium", "deadline_range": (5.0, 9.0)},
]


def generate_benchmark_workload():
    """Generates the canonical 4-task academic benchmark workload."""
    return [
        Task(1, 1, "Image Processing", 500.0, 4.0, "High", 5.0),
        Task(2, 2, "Object Detection", 250.0, 3.0, "High", 4.0),
        Task(3, 3, "Mapping", 800.0, 5.0, "Medium", 8.0),
        Task(4, 1, "Surveillance", 100.0, 1.0, "Low", 10.0)
    ]


def generate_random_workload(
    num_tasks=8,
    num_uavs=3,
    seed=42,
    size_multiplier=1.0,
    cpu_multiplier=1.0
):
    """
    Generates a deterministic synthetic workload based on seed and parameter bounds.
    """
    if int(num_tasks) < 0:
        raise ValueError("num_tasks must be nonnegative.")
    if int(num_uavs) < 1:
        raise ValueError("num_uavs must be at least 1.")
    if float(size_multiplier) <= 0:
        raise ValueError("size_multiplier must be positive.")
    if float(cpu_multiplier) <= 0:
        raise ValueError("cpu_multiplier must be positive.")

    rng = random.Random(seed)
    tasks = []

    for task_id in range(1, num_tasks + 1):
        uav_id = rng.randint(1, num_uavs)
        t_template = rng.choice(TASK_TYPES)

        size = round(rng.uniform(*t_template["size_range"]) * size_multiplier, 1)
        cpu = round(rng.uniform(*t_template["cpu_range"]) * cpu_multiplier, 1)
        deadline = round(rng.uniform(*t_template["deadline_range"]), 1)
        priority = t_template["priority"]

        tasks.append(
            Task(
                task_id=task_id,
                uav_id=uav_id,
                task_type=t_template["name"],
                size=size,
                cpu_required=cpu,
                priority=priority,
                deadline=deadline
            )
        )

    return tasks


class Simulator:
    def __init__(self, config=None):
        merged = self.get_default_config()
        if config is not None:
            merged.update(config)
        self.config = merged
        self.uavs = []
        self.edge_servers = []
        self.cloud_servers = []
        self.network = Graph()
        self.tasks = []
        self.setup_environment()

    @staticmethod
    def get_default_config():
        return {
            "num_uavs": 3,
            "num_tasks": 4,
            "num_edge": 1,
            "num_cloud": 1,
            "uav_cpu_capacity": 2.5,   # GC/s average
            "edge_cpu_capacity": 10.0, # GC/s
            "cloud_cpu_capacity": 50.0,# GC/s
            "edge_max_tasks": 8,
            "cloud_max_tasks": 20,
            "uav_max_tasks": 5,
            "uav_bandwidth": 12.0,     # Mbps
            "edge_bandwidth": 300.0,   # Mbps (local MEC link)
            "cloud_bandwidth": 80.0,   # Mbps (WAN backhaul to Cloud)
            "random_seed": 42,
            "use_benchmark_workload": True,
            "discretization_step": 1.0
        }

    def setup_environment(self, custom_config=None):
        """Constructs computing nodes and network graph."""
        cfg = custom_config or self.config

        for key in ("num_uavs", "num_edge", "num_cloud"):
            if int(cfg[key]) < 1:
                raise ValueError(f"{key} must be at least 1.")
        if int(cfg["num_tasks"]) < 0:
            raise ValueError("num_tasks must be nonnegative.")

        # 1. Instantiate UAVs
        self.uavs = []
        uav_capacities = [2.0, 3.0, 2.5, 2.8, 3.2]
        uav_bandwidths = [10.0, 15.0, 12.0, 14.0, 11.0]
        uav_batteries = [80.0, 70.0, 90.0, 85.0, 75.0]
        custom_uavs = {
            int(u["uav_id"]): u
            for u in cfg.get("custom_uavs", [])
            if isinstance(u, dict) and "uav_id" in u
        }
        default_uav_max_tasks = int(cfg.get("uav_max_tasks", 5))
        for i in range(1, cfg["num_uavs"] + 1):
            override = custom_uavs.get(i, {})
            cpu = float(override.get("cpu_capacity", uav_capacities[(i - 1) % len(uav_capacities)]))
            bw = float(override.get("bandwidth", uav_bandwidths[(i - 1) % len(uav_bandwidths)]))
            battery = float(override.get("battery", uav_batteries[(i - 1) % len(uav_batteries)]))
            max_tasks = int(override.get("max_tasks", default_uav_max_tasks))
            self.uavs.append(
                UAV(
                    uav_id=i,
                    cpu_capacity=cpu,
                    battery=battery,
                    bandwidth=bw,
                    max_tasks=max_tasks
                )
            )

        # 2. Instantiate Edge Servers
        self.edge_servers = []
        for i in range(1, cfg["num_edge"] + 1):
            self.edge_servers.append(
                EdgeServer(
                    server_id=i,
                    cpu_capacity=float(cfg["edge_cpu_capacity"]),
                    max_tasks=int(cfg["edge_max_tasks"]),
                    bandwidth=float(cfg["edge_bandwidth"])
                )
            )

        # 3. Instantiate Cloud Servers
        self.cloud_servers = []
        for i in range(1, cfg["num_cloud"] + 1):
            self.cloud_servers.append(
                CloudServer(
                    server_id=i,
                    cpu_capacity=float(cfg["cloud_cpu_capacity"]),
                    max_tasks=int(cfg["cloud_max_tasks"]),
                    bandwidth=float(cfg["cloud_bandwidth"])
                )
            )

        # 4. Construct Network Graph
        self.network = Graph()
        # Add UAV -> Edge links with realistic latencies (1.0 - 2.5s)
        base_latencies = [2.0, 1.5, 2.2, 1.8, 2.4]
        for u in self.uavs:
            u_node = f"UAV {u.uav_id}"
            for e_idx, e in enumerate(self.edge_servers):
                e_node = f"Edge {e.server_id}"
                lat = base_latencies[(u.uav_id + e_idx - 1) % len(base_latencies)]
                self.network.add_edge(u_node, e_node, lat)

        # Add Edge -> Cloud links with backbone latency (2.0 - 3.0s)
        for e in self.edge_servers:
            e_node = f"Edge {e.server_id}"
            for c in self.cloud_servers:
                c_node = f"Cloud {c.server_id}"
                self.network.add_edge(e_node, c_node, 2.5)

        # 5. Workload setup
        if cfg.get("use_benchmark_workload", False) and cfg["num_tasks"] == 4 and cfg["num_uavs"] == 3:
            self.tasks = generate_benchmark_workload()
        else:
            self.tasks = generate_random_workload(
                num_tasks=cfg["num_tasks"],
                num_uavs=cfg["num_uavs"],
                seed=cfg.get("random_seed", 42)
            )

    def get_network_topology(self):
        """Returns JSON-serializable nodes and edges for network visualization."""
        nodes = []
        for u in self.uavs:
            nodes.append({
                "id": f"UAV {u.uav_id}",
                "label": f"UAV {u.uav_id}",
                "type": "uav",
                "cpu": u.cpu_capacity,
                "bandwidth": u.bandwidth,
                "battery": u.battery
            })
        for e in self.edge_servers:
            nodes.append({
                "id": f"Edge {e.server_id}",
                "label": f"Edge {e.server_id}",
                "type": "edge",
                "cpu": e.cpu_capacity,
                "bandwidth": e.bandwidth,
                "max_tasks": e.max_tasks
            })
        for c in self.cloud_servers:
            nodes.append({
                "id": f"Cloud {c.server_id}",
                "label": f"Cloud {c.server_id}",
                "type": "cloud",
                "cpu": c.cpu_capacity,
                "bandwidth": c.bandwidth,
                "max_tasks": c.max_tasks
            })

        edges = []
        for src, adj in self.network.graph.items():
            for dst, weight in adj:
                edges.append({
                    "source": src,
                    "target": dst,
                    "latency": weight
                })

        dijkstra_routes = []
        target_nodes = [f"Edge {e.server_id}" for e in self.edge_servers] + [
            f"Cloud {c.server_id}" for c in self.cloud_servers
        ]
        for u in self.uavs:
            u_node = f"UAV {u.uav_id}"
            distances, paths = self.network.dijkstra(u_node, return_paths=True)
            for target in target_nodes:
                dist = distances.get(target, float("inf"))
                dijkstra_routes.append({
                    "source": u_node,
                    "target": target,
                    "latency": round(dist, 4) if dist != float("inf") else None,
                    "path": paths.get(target, [])
                })

        return {
            "nodes": nodes,
            "edges": edges,
            "dijkstra_routes": dijkstra_routes
        }

    def get_workload_summary(self, custom_tasks=None):
        """Return aggregate demand and priority breakdown for the active or custom workload."""
        tasks_list = custom_tasks if custom_tasks is not None else self.tasks
        priority_counts = {"High": 0, "Medium": 0, "Low": 0}
        for task in tasks_list:
            if task.priority in priority_counts:
                priority_counts[task.priority] += 1
            else:
                priority_counts[task.priority] = priority_counts.get(task.priority, 0) + 1
        return {
            "task_count": len(tasks_list),
            "total_size_mb": round(sum(t.size for t in tasks_list), 2),
            "total_cpu_gc": round(sum(t.cpu_required for t in tasks_list), 2),
            "priority_counts": priority_counts
        }

    def get_environment_snapshot(self, custom_tasks=None):
        """Returns serialized UAVs, Edge/Cloud servers, network topology, and workload."""
        tasks_list = custom_tasks if custom_tasks is not None else self.tasks
        return {
            "uavs": [u.to_dict() for u in self.uavs],
            "edge_servers": [e.to_dict() for e in self.edge_servers],
            "cloud_servers": [c.to_dict() for c in self.cloud_servers],
            "network": self.get_network_topology(),
            "workload": [t.to_dict() for t in tasks_list]
        }

    def run_algorithm(self, algorithm_name, custom_tasks=None):
        """
        Runs a single offloading algorithm on the current or provided tasks.
        Guarantees isolation of resource states.
        """
        if not isinstance(algorithm_name, str) or not algorithm_name.strip():
            raise ValueError(
                "Algorithm name must be a non-empty string. "
                "Supported offloading algorithms: greedy, dp."
            )
        source_tasks = custom_tasks if custom_tasks is not None else self.tasks
        tasks_to_run = [t.clone() for t in source_tasks]
        algo = algorithm_name.lower().strip()

        start_time = time.perf_counter()

        if algo == "greedy":
            result = greedy_offloading(
                tasks_to_run,
                self.uavs,
                self.edge_servers,
                self.cloud_servers,
                network=self.network,
                clone_resources=True
            )
        elif algo in ("dp", "dynamic_programming"):
            step = float(self.config.get("discretization_step", 1.0))
            result = dynamic_programming_offloading(
                tasks_to_run,
                self.uavs,
                self.edge_servers,
                self.cloud_servers,
                network=self.network,
                discretization_step=step
            )
        else:
            raise ValueError(
                f"Unknown algorithm: {algorithm_name}. "
                f"Supported offloading algorithms: greedy, dp."
            )

        exec_time_ms = round((time.perf_counter() - start_time) * 1000.0, 3)

        metrics = dict(result.metrics)
        metrics["execution_time_ms"] = exec_time_ms

        return {
            "algorithm": metrics.get("algorithm", algorithm_name),
            "allocations": list(result),
            "metrics": metrics,
            "execution_time_ms": exec_time_ms
        }

    @staticmethod
    def _unsupported_dp_result(reason):
        """Build a standardized unsupported DP comparison entry."""
        return {
            "algorithm": "Dynamic Programming",
            "status": "unsupported",
            "reason": reason,
            "allocations": [],
            "metrics": {
                "algorithm": "Dynamic Programming",
                "status": "Instance too large",
                "total_delay": None,
                "mean_delay": None,
                "tasks_completed": None,
                "tasks_unallocated": None,
                "deadline_misses": None,
                "execution_time_ms": None
            }
        }

    def compare_all(self, custom_tasks=None):
        """
        Executes Greedy and Dynamic Programming against the identical workload and Dijkstra topology.
        Calculates fair performance comparisons.
        """
        source_tasks = custom_tasks if custom_tasks is not None else self.tasks
        tasks_pool = [t.clone() for t in source_tasks]
        results = {}

        # 1. Run Greedy offloading heuristic
        results["greedy"] = self.run_algorithm("greedy", tasks_pool)

        # 2. Run Dynamic Programming if within tractable limits
        dp_supported = len(tasks_pool) <= MAX_RECOMMENDED_TASKS
        if dp_supported:
            try:
                results["dp"] = self.run_algorithm("dp", tasks_pool)
            except DPInstanceTooLargeError as ex:
                results["dp"] = self._unsupported_dp_result(str(ex))
        else:
            results["dp"] = self._unsupported_dp_result(
                f"Instance contains {len(tasks_pool)} tasks (limit: {MAX_RECOMMENDED_TASKS}). "
                f"Multidimensional knapsack DP state space O(N * W_E * W_C) grows exponentially."
            )

        # 3. Calculate comparative percentage improvement over Greedy
        greedy_delay = results["greedy"]["metrics"]["total_delay"]
        for key, res in results.items():
            if res.get("status") == "unsupported":
                res["metrics"]["delay_improvement_pct"] = None
                continue
            delay = res["metrics"]["total_delay"]
            if greedy_delay > 0 and delay is not None:
                imp = ((greedy_delay - delay) / greedy_delay) * 100.0
                res["metrics"]["delay_improvement_pct"] = round(imp, 2)
            else:
                res["metrics"]["delay_improvement_pct"] = 0.0

        return {
            "workload": [t.to_dict() for t in tasks_pool],
            "results": results,
            "network": self.get_network_topology()
        }

"""
Flask Application for Optimal UAV Task Offloading Simulator

Endpoints:
    - GET  /              : Web Dashboard UI
    - GET  /api/health    : Health check
    - GET  /api/config    : Default configuration and presets
    - POST /api/simulate  : Execute single algorithm with chosen parameters
    - POST /api/compare   : Execute fair comparison across all algorithms
"""

import sys
import os
import math
from flask import Flask, render_template, request, jsonify

# Ensure local modules can be imported
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from simulation.simulator import Simulator, generate_benchmark_workload, generate_random_workload
from models import Task
from algorithms.dynamic_programming import DPInstanceTooLargeError

app = Flask(__name__)

# Algorithm complexity and theory metadata
ALGORITHM_THEORY = {
    "greedy": {
        "name": "Greedy Heuristic",
        "category": "Heuristic Optimization",
        "time_complexity": "O(N * (E + C))",
        "space_complexity": "O(N + U + E + C)",
        "optimality": "Local optimum only (No global optimality guarantee)",
        "explanation": (
            "Greedy iterates sequentially through tasks. For each task, it queries network latencies via Dijkstra, "
            "evaluates feasible execution locations (local UAV, Edge, Cloud) respecting remaining CPU and slot constraints, "
            "and assigns the task to the location offering the minimum instantaneous total delay."
        )
    },
    "dp": {
        "name": "Dynamic Programming (MMKP)",
        "category": "Exact Dynamic Programming",
        "time_complexity": "O(N * W_Edge * W_Cloud * ∏ W_UAV)",
        "space_complexity": "O(N * W_Edge * W_Cloud)",
        "optimality": "Guaranteed Global Optimum for the stated discretized MMKP model",
        "explanation": (
            "Formulated as a Multiple-Choice Multidimensional Knapsack Problem (MMKP). Capacities are discretized by quantum Δ. "
            "DP state: S_i = (w_e, w_c, u_1, ..., u_K). Recurrence: DP[i, S] = min_{loc} { DP[i-1, S - r_i(loc)] + Delay(i, loc) }. "
            "Guaranteed optimal allocation reconstructed via backwards pointer tracing."
        )
    },
    "dijkstra": {
        "name": "Dijkstra Shortest-Path Routing",
        "category": "Shortest-Latency Network Routing",
        "time_complexity": "O((V + E) log V)",
        "space_complexity": "O(V + E)",
        "optimality": "Globally optimal shortest-latency routing paths for nonnegative link weights",
        "explanation": (
            "Uses a binary min-heap priority queue over the UAV–Edge–Cloud adjacency graph to compute minimum-latency "
            "routing paths and end-to-end network delays dynamically used by Greedy and Dynamic Programming."
        )
    }
}


@app.route("/")
def index():
    """Renders dashboard."""
    return render_template("index.html")


@app.route("/api/health", methods=["GET"])
def health():
    """Health check endpoint."""
    return jsonify({
        "status": "healthy",
        "app": "UAV-Task-Offloading-Optimizer",
        "version": "1.0.0"
    })


@app.route("/api/config", methods=["GET"])
def get_config():
    """Returns default configuration and available presets."""
    default_config = Simulator.get_default_config()
    presets = {
        "benchmark": {
            "name": "Default Benchmark",
            "description": "Standard 4-task workload with 3 UAVs, 1 Edge, and 1 Cloud.",
            "num_uavs": 3,
            "num_tasks": 4,
            "num_edge": 1,
            "num_cloud": 1,
            "edge_cpu_capacity": 10.0,
            "cloud_cpu_capacity": 50.0,
            "random_seed": 42,
            "use_benchmark_workload": True,
            "discretization_step": 1.0
        },
        "edge_congestion": {
            "name": "Edge Capacity Stress Test",
            "description": "Heavy compute workload with constrained Edge capacity (6 GC/s) to force offloading decisions to Cloud or local UAVs.",
            "num_uavs": 3,
            "num_tasks": 8,
            "num_edge": 1,
            "num_cloud": 1,
            "edge_cpu_capacity": 6.0,
            "cloud_cpu_capacity": 40.0,
            "random_seed": 101,
            "use_benchmark_workload": False,
            "discretization_step": 1.0
        },
        "deadline_critical": {
            "name": "Strict Deadlines Scenario",
            "description": "High-load scenario with constrained deadlines comparing Greedy vs. Exact DP offloading compliance.",
            "num_uavs": 4,
            "num_tasks": 10,
            "num_edge": 1,
            "num_cloud": 1,
            "edge_cpu_capacity": 12.0,
            "cloud_cpu_capacity": 60.0,
            "random_seed": 777,
            "use_benchmark_workload": False,
            "discretization_step": 1.0
        },
        "dp_optimal_verification": {
            "name": "Small DP Instance",
            "description": "Compact 5-task workload for Dynamic Programming evaluation.",
            "num_uavs": 2,
            "num_tasks": 5,
            "num_edge": 1,
            "num_cloud": 1,
            "edge_cpu_capacity": 8.0,
            "cloud_cpu_capacity": 30.0,
            "random_seed": 12,
            "use_benchmark_workload": False,
            "discretization_step": 0.5
        }
    }
    return jsonify({
        "default_config": default_config,
        "presets": presets,
        "algorithms": ALGORITHM_THEORY
    })


def _sanitize_json_numbers(obj):
    """Recursively convert non-finite floats (inf, -inf, nan) to None for strict JSON."""
    if isinstance(obj, float):
        return obj if math.isfinite(obj) else None
    if isinstance(obj, dict):
        return {k: _sanitize_json_numbers(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_sanitize_json_numbers(v) for v in obj]
    return obj


def _parse_simulation_request(data):
    """Parse and validate simulation configuration and optional custom tasks."""
    config = Simulator.get_default_config()
    if "config" in data and isinstance(data["config"], dict):
        config.update(data["config"])

    try:
        config["num_uavs"] = max(1, min(10, int(config["num_uavs"])))
        config["num_tasks"] = max(1, min(50, int(config["num_tasks"])))
        config["num_edge"] = max(1, min(5, int(config["num_edge"])))
        config["num_cloud"] = max(1, min(3, int(config["num_cloud"])))
        config["edge_cpu_capacity"] = max(1.0, float(config["edge_cpu_capacity"]))
        config["cloud_cpu_capacity"] = max(5.0, float(config["cloud_cpu_capacity"]))
        config["edge_max_tasks"] = max(1, min(50, int(config.get("edge_max_tasks", 8))))
        config["cloud_max_tasks"] = max(1, min(100, int(config.get("cloud_max_tasks", 20))))
        config["edge_bandwidth"] = max(1.0, float(config.get("edge_bandwidth", 100.0)))
        config["cloud_bandwidth"] = max(1.0, float(config.get("cloud_bandwidth", 1000.0)))
        config["random_seed"] = int(config.get("random_seed", 42))
        config["discretization_step"] = max(0.1, min(5.0, float(config.get("discretization_step", 1.0))))
    except (ValueError, TypeError) as ex:
        raise ValueError(f"Invalid configuration parameter: {str(ex)}")

    if "custom_uavs" in config and isinstance(config["custom_uavs"], list):
        validated_uavs = []
        try:
            for u in config["custom_uavs"]:
                validated_uavs.append({
                    "uav_id": int(u["uav_id"]),
                    "cpu_capacity": max(0.2, float(u["cpu_capacity"])),
                    "battery": max(1.0, min(100.0, float(u.get("battery", 80.0)))),
                    "bandwidth": max(1.0, float(u.get("bandwidth", 12.0))),
                    "max_tasks": max(1, min(20, int(u.get("max_tasks", 5))))
                })
        except (ValueError, TypeError, KeyError) as ex:
            raise ValueError(f"Invalid custom UAV format: {str(ex)}")
        config["custom_uavs"] = validated_uavs

    custom_tasks = None
    if "custom_tasks" in data and isinstance(data["custom_tasks"], list):
        try:
            custom_tasks = []
            for t in data["custom_tasks"]:
                raw_size = t["size"]
                if isinstance(raw_size, bool):
                    raise ValueError("Task size must be a positive number.")
                size_val = float(raw_size)
                if not math.isfinite(size_val) or size_val <= 0 or size_val > 5000:
                    raise ValueError("Task size must be a positive number up to 5000 MB.")
                custom_tasks.append(
                    Task(
                        task_id=int(t["task_id"]),
                        uav_id=int(t["uav_id"]),
                        task_type=str(t["task_type"]),
                        size=size_val,
                        cpu_required=max(0.1, float(t["cpu_required"])),
                        priority=str(t["priority"]),
                        deadline=max(0.1, float(t["deadline"]))
                    )
                )
        except Exception as ex:
            raise ValueError(f"Invalid custom task format: {str(ex)}")

    return config, custom_tasks


@app.route("/api/environment", methods=["POST"])
def get_environment():
    """Returns current UAVs, Edge/Cloud servers, Dijkstra topology, and generated workload."""
    data = request.get_json(silent=True) or {}
    try:
        config, custom_tasks = _parse_simulation_request(data)
    except ValueError as ex:
        return jsonify({"error": str(ex)}), 400

    sim = Simulator(config)
    snapshot = sim.get_environment_snapshot(custom_tasks=custom_tasks)
    snapshot["config"] = config
    return jsonify(_sanitize_json_numbers(snapshot))


@app.route("/api/simulate", methods=["POST"])
def simulate():
    """
    Executes a single offloading algorithm on requested configuration.
    JSON payload:
        {
            "algorithm": "greedy" | "dp",
            "config": {...},
            "custom_tasks": [...] (optional)
        }
    """
    data = request.get_json(silent=True) or {}
    algo_key = data.get("algorithm", "greedy").lower().strip()

    try:
        config, custom_tasks = _parse_simulation_request(data)
    except ValueError as ex:
        return jsonify({"error": str(ex)}), 400

    sim = Simulator(config)

    try:
        result = sim.run_algorithm(algo_key, custom_tasks=custom_tasks)
    except DPInstanceTooLargeError as ex:
        return jsonify({
            "error": "DP_INSTANCE_TOO_LARGE",
            "message": str(ex),
            "algorithm": "Dynamic Programming",
            "recommendation": "Reduce task count (<= 25) or increase discretization step, or select Greedy."
        }), 400
    except ValueError as ex:
        return jsonify({"error": str(ex)}), 400
    except Exception as ex:
        return jsonify({"error": f"Simulation failure: {str(ex)}"}), 500

    theory = ALGORITHM_THEORY.get(algo_key, {})
    snapshot = sim.get_environment_snapshot(custom_tasks=custom_tasks)

    return jsonify(_sanitize_json_numbers({
        "algorithm": result["algorithm"],
        "allocations": result["allocations"],
        "metrics": result["metrics"],
        "execution_time_ms": result["execution_time_ms"],
        "network": snapshot["network"],
        "workload": snapshot["workload"],
        "uavs": snapshot["uavs"],
        "edge_servers": snapshot["edge_servers"],
        "cloud_servers": snapshot["cloud_servers"],
        "theory": theory
    }))


@app.route("/api/compare", methods=["POST"])
def compare():
    """
    Executes all algorithms against the identical workload.
    """
    data = request.get_json(silent=True) or {}
    try:
        config, custom_tasks = _parse_simulation_request(data)
    except ValueError as ex:
        return jsonify({"error": str(ex)}), 400

    sim = Simulator(config)
    try:
        comparison_data = sim.compare_all(custom_tasks=custom_tasks)
        snapshot = sim.get_environment_snapshot(custom_tasks=custom_tasks)
    except ValueError as ex:
        return jsonify({"error": str(ex)}), 400
    except Exception as ex:
        return jsonify({"error": f"Comparison failure: {str(ex)}"}), 500

    comparison_data["theories"] = ALGORITHM_THEORY
    comparison_data["uavs"] = snapshot["uavs"]
    comparison_data["edge_servers"] = snapshot["edge_servers"]
    comparison_data["cloud_servers"] = snapshot["cloud_servers"]

    return jsonify(_sanitize_json_numbers(comparison_data))


if __name__ == "__main__":
    print("\nStarting UAV Task Offloading Optimizer Web Server on http://127.0.0.1:5000 ...")
    app.run(host="127.0.0.1", port=5000, debug=True)

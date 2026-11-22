"""
Unit tests for the Unified Simulator and Comparison engine
"""

import pytest
from simulation.simulator import Simulator, generate_random_workload


def test_workload_generator_deterministic_seed():
    tasks1 = generate_random_workload(num_tasks=6, num_uavs=3, seed=123)
    tasks2 = generate_random_workload(num_tasks=6, num_uavs=3, seed=123)
    tasks3 = generate_random_workload(num_tasks=6, num_uavs=3, seed=999)

    assert len(tasks1) == 6
    assert [t.size for t in tasks1] == [t.size for t in tasks2]
    assert [t.cpu_required for t in tasks1] == [t.cpu_required for t in tasks2]
    # Different seed produces different workload
    assert [t.size for t in tasks1] != [t.size for t in tasks3]


def test_compare_all_uses_identical_workload():
    sim = Simulator()
    comp = sim.compare_all()

    assert set(comp["results"].keys()) == {"greedy", "dp"}

    # Both offloading algorithms should have executed on the same number of tasks
    workload_len = len(comp["workload"])
    assert len(comp["results"]["greedy"]["allocations"]) == workload_len
    assert len(comp["results"]["dp"]["allocations"]) == workload_len

    # Priority and deadline metadata are preserved
    for task_dict in comp["workload"]:
        assert "priority" in task_dict
        assert "deadline" in task_dict


@pytest.mark.parametrize("removed_algo", ["edf", "priority", "combined"])
def test_removed_scheduling_algorithms_raise_value_error(removed_algo):
    sim = Simulator()
    with pytest.raises(ValueError, match="Unknown algorithm"):
        sim.run_algorithm(removed_algo)


def test_simulator_network_topology():
    sim = Simulator()
    topo = sim.get_network_topology()

    assert "nodes" in topo
    assert "edges" in topo
    assert "dijkstra_routes" in topo
    assert len(topo["nodes"]) >= 5  # 3 UAVs, 1 Edge, 1 Cloud
    assert len(topo["edges"]) >= 3  # Links connecting UAVs to Edge and Edge to Cloud
    assert len(topo["dijkstra_routes"]) == 6  # 3 UAVs x (1 Edge + 1 Cloud)


def test_dynamic_allocation_responds_to_capacity_changes():
    cfg_tight = Simulator.get_default_config()
    cfg_tight["edge_cpu_capacity"] = 2.0
    sim_tight = Simulator(cfg_tight)
    res_tight = sim_tight.run_algorithm("greedy")

    cfg_wide = Simulator.get_default_config()
    cfg_wide["edge_cpu_capacity"] = 50.0
    cfg_wide["edge_bandwidth"] = 2000.0
    sim_wide = Simulator(cfg_wide)
    res_wide = sim_wide.run_algorithm("greedy")

    locs_tight = [a["location"] for a in res_tight["allocations"]]
    locs_wide = [a["location"] for a in res_wide["allocations"]]
    assert locs_tight != locs_wide


def test_default_benchmark_utilizes_edge_server():
    sim = Simulator()
    greedy_res = sim.run_algorithm("greedy")
    dp_res = sim.run_algorithm("dp")

    assert greedy_res["metrics"]["edge_cpu_utilization"] > 0
    assert dp_res["metrics"]["edge_cpu_utilization"] > 0
    assert any(a["location"].startswith("Edge") for a in greedy_res["allocations"])
    assert any(a["location"].startswith("Edge") for a in dp_res["allocations"])


def test_multi_edge_dp_allocation():
    cfg = Simulator.get_default_config()
    cfg["num_edge"] = 2
    cfg["edge_cpu_capacity"] = 5.0
    sim = Simulator(cfg)
    dp_res = sim.run_algorithm("dp")
    edge_locs = {a["location"] for a in dp_res["allocations"] if a["location"].startswith("Edge")}
    assert len(edge_locs) == 2


def test_dp_matches_greedy_total_delay_without_rounding_drift():
    sim = Simulator()
    comp = sim.compare_all()
    g = comp["results"]["greedy"]
    d = comp["results"]["dp"]

    assert [a["location"] for a in g["allocations"]] == [a["location"] for a in d["allocations"]]
    assert g["metrics"]["total_delay"] == d["metrics"]["total_delay"]
    assert g["metrics"]["total_energy"] == d["metrics"]["total_energy"]
    assert g["metrics"]["total_tx_delay"] == d["metrics"]["total_tx_delay"]
    assert g["metrics"]["total_proc_delay"] == d["metrics"]["total_proc_delay"]


def test_simulator_respects_uav_max_tasks_config():
    cfg = Simulator.get_default_config()
    cfg["uav_max_tasks"] = 1
    sim = Simulator(cfg)
    assert all(u.max_tasks == 1 for u in sim.uavs)


def test_compare_all_marks_dp_unsupported_above_task_threshold():
    cfg = Simulator.get_default_config()
    cfg["num_tasks"] = 26
    cfg["use_benchmark_workload"] = False
    sim = Simulator(cfg)

    comp = sim.compare_all()
    assert comp["results"]["greedy"]["metrics"]["tasks_completed"] > 0
    assert comp["results"]["dp"]["status"] == "unsupported"
    assert comp["results"]["dp"]["metrics"]["delay_improvement_pct"] is None


def test_generate_random_workload_validates_bounds():
    with pytest.raises(ValueError, match="num_tasks"):
        generate_random_workload(num_tasks=-1, num_uavs=3)

    with pytest.raises(ValueError, match="num_uavs"):
        generate_random_workload(num_tasks=4, num_uavs=0)

    assert generate_random_workload(num_tasks=0, num_uavs=2) == []


def test_simulator_respects_explicit_empty_custom_tasks():
    sim = Simulator()
    greedy_empty = sim.run_algorithm("greedy", custom_tasks=[])
    dp_empty = sim.run_algorithm("dp", custom_tasks=[])
    comp_empty = sim.compare_all(custom_tasks=[])

    assert greedy_empty["allocations"] == []
    assert dp_empty["allocations"] == []
    assert comp_empty["workload"] == []
    assert comp_empty["results"]["greedy"]["metrics"]["tasks_completed"] == 0
    assert comp_empty["results"]["dp"]["metrics"]["tasks_completed"] == 0


def test_simulator_merges_partial_config_and_validates_inputs():
    sim = Simulator({"num_uavs": 2, "use_benchmark_workload": False})
    assert len(sim.uavs) == 2
    assert len(sim.edge_servers) == 1
    assert len(sim.cloud_servers) == 1

    with pytest.raises(ValueError, match="size_multiplier"):
        generate_random_workload(num_tasks=2, num_uavs=1, size_multiplier=0)

    with pytest.raises(ValueError, match="cpu_multiplier"):
        generate_random_workload(num_tasks=2, num_uavs=1, cpu_multiplier=-1.0)

    with pytest.raises(ValueError, match="non-empty string"):
        sim.run_algorithm(None)


def test_simulator_validates_node_counts_and_summarizes_workload():
    for key in ("num_uavs", "num_edge", "num_cloud"):
        with pytest.raises(ValueError, match=key):
            Simulator({key: 0})

    sim = Simulator()
    summary = sim.get_workload_summary()
    assert summary["task_count"] == 4
    assert summary["total_size_mb"] == 1650.0
    assert summary["total_cpu_gc"] == 13.0
    assert summary["priority_counts"] == {"High": 2, "Medium": 1, "Low": 1}
    assert sim.get_workload_summary(custom_tasks=[])["task_count"] == 0

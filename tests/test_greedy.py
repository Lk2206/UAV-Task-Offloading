"""
Unit tests for Greedy Task Offloading Heuristic
"""

import pytest
from models import Task, UAV, EdgeServer, CloudServer
from algorithms.greedy import greedy_offloading


def test_greedy_allocates_lowest_feasible_delay():
    uav = UAV(1, cpu_capacity=2.0, bandwidth=10.0)
    edge = EdgeServer(1, cpu_capacity=10.0, max_tasks=5, bandwidth=100.0)
    cloud = CloudServer(1, cpu_capacity=50.0, max_tasks=20, bandwidth=1000.0)

    # Task requiring 1 GC: Local takes 1 / 2 = 0.5s. Edge takes (100*8)/100 + 1/10 = 8.1s.
    # Local UAV is much faster due to zero transmission delay.
    task = Task(1, 1, "Quick Task", size=100, cpu_required=1.0, priority="Low", deadline=5.0)

    results = greedy_offloading([task], [uav], edge, cloud)
    assert len(results) == 1
    assert results[0]["location"] == "UAV 1"
    assert results[0]["delay"] == 0.5


def test_greedy_capacity_constraints_and_unallocated_reporting():
    # UAV with very small capacity (0.5 GC/s)
    uav = UAV(1, cpu_capacity=0.5, bandwidth=10.0)
    # Edge with max_tasks=1 and capacity 2.0 GC
    edge = EdgeServer(1, cpu_capacity=2.0, max_tasks=1, bandwidth=100.0)
    # Cloud with max_tasks=1 and capacity 2.0 GC
    cloud = CloudServer(1, cpu_capacity=2.0, max_tasks=1, bandwidth=1000.0)

    # 3 tasks requiring 2 GC each
    tasks = [
        Task(1, 1, "Task A", size=10, cpu_required=2.0, priority="High", deadline=5.0),
        Task(2, 1, "Task B", size=10, cpu_required=2.0, priority="High", deadline=5.0),
        Task(3, 1, "Task C", size=10, cpu_required=2.0, priority="High", deadline=5.0),
    ]

    results = greedy_offloading(tasks, [uav], edge, cloud)
    assert len(results) == 3

    allocated = [r for r in results if r["location"] != "Not Allocated"]
    unallocated = [r for r in results if r["location"] == "Not Allocated"]

    # At most 2 tasks can be placed (1 on Edge, 1 on Cloud); 3rd must be Not Allocated
    assert len(allocated) == 2
    assert len(unallocated) == 1
    assert results.metrics["tasks_unallocated"] == 1


def test_greedy_does_not_mutate_original_resource_states():
    uav = UAV(1, cpu_capacity=2.0)
    edge = EdgeServer(1, cpu_capacity=10.0, max_tasks=5, bandwidth=100.0)
    cloud = CloudServer(1, cpu_capacity=50.0, max_tasks=20, bandwidth=1000.0)

    task = Task(1, 1, "Task", size=50, cpu_required=3.0, priority="High", deadline=5.0)

    greedy_offloading([task], [uav], edge, cloud, clone_resources=True)

    # Verify input server objects remain unchanged
    assert edge.used_cpu == 0.0
    assert edge.current_tasks == 0
    assert cloud.used_cpu == 0.0
    assert cloud.current_tasks == 0
    assert uav.used_cpu == 0.0


def test_greedy_unreachable_network_node_is_infeasible():
    from algorithms.graph import Graph

    uav = UAV(1, cpu_capacity=1.0, max_tasks=1)
    edge = EdgeServer(1, cpu_capacity=10.0, max_tasks=1, bandwidth=300.0)
    cloud = CloudServer(1, cpu_capacity=50.0, max_tasks=5, bandwidth=80.0)

    g = Graph()
    g.add_edge("UAV 1", "Edge 1", 1.5)
    g.add_node("Cloud 1")  # Unreachable from UAV 1

    tasks = [
        Task(1, 1, "T1", size=10, cpu_required=2.0, priority="High", deadline=10.0),
        Task(2, 1, "T2", size=10, cpu_required=2.0, priority="High", deadline=10.0),
    ]

    results = greedy_offloading(tasks, [uav], edge, cloud, network=g)
    locations = [r["location"] for r in results]
    assert "Cloud 1" not in locations
    assert locations == ["Edge 1", "Not Allocated"]


def test_greedy_empty_workload_and_metrics_flags():
    uav = UAV(1, cpu_capacity=2.0)
    edge = EdgeServer(1, cpu_capacity=10.0, max_tasks=5, bandwidth=300.0)
    cloud = CloudServer(1, cpu_capacity=50.0, max_tasks=20, bandwidth=80.0)

    res = greedy_offloading([], [uav], edge, cloud)
    assert list(res) == []
    assert res.metrics["total_delay"] == 0.0
    assert res.metrics["tasks_completed"] == 0
    assert res.metrics["is_optimal"] is False


def test_greedy_caches_dijkstra_routes_per_uav(monkeypatch):
    from algorithms.graph import Graph

    uav = UAV(1, cpu_capacity=1.0, max_tasks=1)
    edges = [EdgeServer(1, cpu_capacity=10.0, max_tasks=5, bandwidth=300.0),
             EdgeServer(2, cpu_capacity=10.0, max_tasks=5, bandwidth=300.0)]
    cloud = CloudServer(1, cpu_capacity=50.0, max_tasks=20, bandwidth=80.0)

    g = Graph()
    g.add_edge("UAV 1", "Edge 1", 1.0)
    g.add_edge("UAV 1", "Edge 2", 3.0)
    g.add_edge("Edge 1", "Cloud 1", 2.0)

    call_count = 0
    orig_dijkstra = g.dijkstra

    def counting_dijkstra(start, return_paths=False):
        nonlocal call_count
        call_count += 1
        return orig_dijkstra(start, return_paths=return_paths)

    monkeypatch.setattr(g, "dijkstra", counting_dijkstra)

    tasks = [
        Task(i, 1, f"T{i}", size=10, cpu_required=2.0, priority="High", deadline=10.0)
        for i in range(1, 5)
    ]
    res = greedy_offloading(tasks, [uav], edges, cloud, network=g)
    assert call_count == 1
    assert all(r["location"] == "Edge 1" for r in res)


def test_greedy_deadline_miss_and_clone_false_updates_state():
    uav = UAV(1, cpu_capacity=1.0, max_tasks=1)
    edge = EdgeServer(1, cpu_capacity=4.0, max_tasks=1, bandwidth=100.0)
    cloud = CloudServer(1, cpu_capacity=10.0, max_tasks=1, bandwidth=1000.0)

    # Tight deadline 0.01s ensures deadline_misses is counted
    tasks = [
        Task(1, 1, "T1", size=10, cpu_required=2.0, priority="High", deadline=0.01),
    ]
    res = greedy_offloading(tasks, [uav], edge, cloud, clone_resources=False)
    assert res[0]["status"] == "Missed Deadline"
    assert res.metrics["deadline_misses"] == 1
    assert res.metrics["on_time_tasks"] == 0
    assert cloud.used_cpu == 2.0
    assert cloud.current_tasks == 1

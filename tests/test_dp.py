"""
Unit tests for Dynamic Programming (MMKP Formulation)
"""

import pytest
from models import Task, UAV, EdgeServer, CloudServer
from algorithms.dynamic_programming import (
    dynamic_programming_offloading,
    DPInstanceTooLargeError
)


def test_dp_empty_workload():
    uav = UAV(1, cpu_capacity=2.0)
    edge = EdgeServer(1, cpu_capacity=10.0, max_tasks=5, bandwidth=100.0)
    cloud = CloudServer(1, cpu_capacity=50.0, max_tasks=20, bandwidth=1000.0)

    result = dynamic_programming_offloading([], [uav], edge, cloud)
    assert len(result) == 0
    assert result.metrics["total_delay"] == 0.0
    assert result.metrics["tasks_completed"] == 0


def test_dp_manually_verifiable_optimal_instance():
    """
    Manually verifiable 2-task instance:
    - Task 1: cpu_required = 3 GC, size = 10 MB
    - Task 2: cpu_required = 3 GC, size = 10 MB
    - UAV has capacity 2 GC/s -> Local capacity 2 GC (neither task can run locally)
    - Edge has capacity 4 GC -> Can only fit ONE task (3 <= 4, but 3 + 3 = 6 > 4)
    - Cloud has capacity 10 GC -> Can fit remaining task

    On Edge: delay is (10*8)/100 + 3/10 = 0.8 + 0.3 = 1.1s.
    On Cloud: delay is (10*8)/1000 + 3/50 = 0.08 + 0.06 = 0.14s.
    Wait: On Cloud bandwidth is faster, so Cloud delay is 0.14s, Edge delay is 1.1s.
    Therefore, the optimal DP assignment will place one task on Cloud (0.14s)
    and one on Edge (1.1s), with sum = 1.24s.
    Both tasks cannot be placed on Cloud if Cloud capacity was limited, but here Cloud has 10 GC.
    Let's constrain Cloud capacity to 3 GC as well!
    If Cloud capacity = 3 GC, and Edge capacity = 3 GC:
    Exactly 1 task on Edge and 1 task on Cloud!
    """
    uav = UAV(1, cpu_capacity=2.0)
    edge = EdgeServer(1, cpu_capacity=3.0, max_tasks=5, bandwidth=100.0)
    cloud = CloudServer(1, cpu_capacity=3.0, max_tasks=5, bandwidth=1000.0)

    t1 = Task(1, 1, "Task1", size=10, cpu_required=3.0, priority="High", deadline=5.0)
    t2 = Task(2, 1, "Task2", size=10, cpu_required=3.0, priority="High", deadline=5.0)

    res = dynamic_programming_offloading([t1, t2], [uav], edge, cloud, discretization_step=1.0)

    assert len(res) == 2
    locations = {res[0]["location"], res[1]["location"]}
    # Must use both Edge and Cloud because neither alone has capacity for 6 GC
    assert "Edge 1" in locations
    assert "Cloud 1" in locations
    assert res.metrics["tasks_completed"] == 2
    assert res.metrics["tasks_unallocated"] == 0


def test_dp_unallocated_reporting_when_capacity_exceeded():
    uav = UAV(1, cpu_capacity=1.0)
    edge = EdgeServer(1, cpu_capacity=1.0, max_tasks=1, bandwidth=100.0)
    cloud = CloudServer(1, cpu_capacity=1.0, max_tasks=1, bandwidth=1000.0)

    # 4 tasks requiring 2 GC each; no node can fit any task
    tasks = [
        Task(i, 1, f"Task{i}", size=10, cpu_required=2.0, priority="Low", deadline=5.0)
        for i in range(1, 5)
    ]

    res = dynamic_programming_offloading(tasks, [uav], edge, cloud, discretization_step=1.0)
    assert len(res) == 4
    # All tasks must be reported as unallocated
    for alloc in res:
        assert alloc["location"] == "Not Allocated"
        assert alloc["status"] == "Infeasible"
    assert res.metrics["tasks_unallocated"] == 4


def test_dp_rejects_excessively_large_instances():
    uav = UAV(1, cpu_capacity=2.0)
    edge = EdgeServer(1, cpu_capacity=10.0, max_tasks=5, bandwidth=100.0)
    cloud = CloudServer(1, cpu_capacity=50.0, max_tasks=20, bandwidth=1000.0)

    # 30 tasks exceeds MAX_RECOMMENDED_TASKS
    tasks = [
        Task(i, 1, f"Task{i}", size=10, cpu_required=1.0, priority="Low", deadline=5.0)
        for i in range(1, 35)
    ]

    with pytest.raises(DPInstanceTooLargeError, match="exceeds DP threshold"):
        dynamic_programming_offloading(tasks, [uav], edge, cloud)


def test_dp_enforces_max_tasks_slot_limit():
    uav = UAV(1, cpu_capacity=1.0, max_tasks=1)
    edge = EdgeServer(1, cpu_capacity=10.0, max_tasks=1, bandwidth=300.0)
    cloud = CloudServer(1, cpu_capacity=50.0, max_tasks=1, bandwidth=80.0)

    # All 3 tasks fit within Edge+Cloud CPU capacity, but max_tasks=1 allows at most 1 on Edge and 1 on Cloud
    tasks = [
        Task(i, 1, f"Task{i}", size=10, cpu_required=2.0, priority="High", deadline=10.0)
        for i in range(1, 4)
    ]

    res = dynamic_programming_offloading(tasks, [uav], edge, cloud, discretization_step=1.0)
    locations = [a["location"] for a in res]
    assert locations.count("Edge 1") <= 1
    assert locations.count("Cloud 1") <= 1
    assert locations.count("Not Allocated") == 1
    assert res.metrics["tasks_completed"] == 2
    assert res.metrics["tasks_unallocated"] == 1


def test_dp_unreachable_network_node_is_infeasible():
    from algorithms.graph import Graph

    uav = UAV(1, cpu_capacity=1.0, max_tasks=1)
    edge = EdgeServer(1, cpu_capacity=10.0, max_tasks=5, bandwidth=300.0)
    cloud = CloudServer(1, cpu_capacity=50.0, max_tasks=5, bandwidth=80.0)

    g = Graph()
    g.add_node("UAV 1")
    g.add_edge("UAV 1", "Edge 1", 1.5)
    g.add_node("Cloud 1")  # Disconnected from UAV 1 and Edge 1

    # Two 2.0 GC tasks: UAV 1 cannot run locally, Edge fits both, Cloud is unreachable
    tasks = [
        Task(1, 1, "T1", size=10, cpu_required=2.0, priority="High", deadline=10.0),
        Task(2, 1, "T2", size=10, cpu_required=2.0, priority="High", deadline=10.0),
    ]
    edge.max_tasks = 1  # Force second task to need Cloud or remain unallocated

    res = dynamic_programming_offloading(tasks, [uav], edge, cloud, network=g, discretization_step=1.0)
    locations = [a["location"] for a in res]
    assert "Cloud 1" not in locations
    assert locations.count("Edge 1") == 1
    assert locations.count("Not Allocated") == 1


def test_dp_validates_step_and_state_bounds():
    uav = UAV(1, cpu_capacity=3.0)
    edge = EdgeServer(1, cpu_capacity=10.0, max_tasks=5, bandwidth=300.0)
    cloud = CloudServer(1, cpu_capacity=50.0, max_tasks=20, bandwidth=80.0)
    tasks = [
        Task(i, 1, f"T{i}", size=10, cpu_required=1.0, priority="Medium", deadline=5.0)
        for i in range(1, 5)
    ]

    with pytest.raises(ValueError, match="discretization_step"):
        dynamic_programming_offloading(tasks, [uav], edge, cloud, discretization_step=0.0)

    with pytest.raises(ValueError, match="max_states"):
        dynamic_programming_offloading(tasks, [uav], edge, cloud, max_states=0)

    with pytest.raises(DPInstanceTooLargeError, match="max_states=2"):
        dynamic_programming_offloading(tasks, [uav], edge, cloud, max_states=2)

    ok = dynamic_programming_offloading(tasks[:1], [uav], edge, cloud, discretization_step=0.5)
    assert ok.metrics["discretization_step"] == 0.5


def test_dp_caches_dijkstra_routes_and_handles_zero_cpu_task(monkeypatch):
    from algorithms.graph import Graph

    uav = UAV(1, cpu_capacity=1.0, max_tasks=5)
    edge = EdgeServer(1, cpu_capacity=1.0, max_tasks=5, bandwidth=300.0)
    cloud = CloudServer(1, cpu_capacity=1.0, max_tasks=5, bandwidth=80.0)

    g = Graph()
    g.add_edge("UAV 1", "Edge 1", 1.0)
    g.add_edge("Edge 1", "Cloud 1", 2.0)

    call_count = 0
    orig_dijkstra = g.dijkstra

    def counting_dijkstra(start, return_paths=False):
        nonlocal call_count
        call_count += 1
        return orig_dijkstra(start, return_paths=return_paths)

    monkeypatch.setattr(g, "dijkstra", counting_dijkstra)

    tasks = [
        Task(1, 1, "Control", size=1, cpu_required=0.0, priority="High", deadline=5.0),
        Task(2, 1, "Compute", size=1, cpu_required=1.0, priority="High", deadline=5.0),
    ]
    res = dynamic_programming_offloading(tasks, [uav], edge, cloud, network=g, discretization_step=1.0)
    assert call_count == 1
    assert res.metrics["tasks_completed"] == 2
    assert all(a["location"] == "UAV 1" for a in res)


def test_dp_strictly_outperforms_greedy_on_capacity_tradeoff():
    from algorithms.greedy import greedy_offloading

    uav = UAV(1, cpu_capacity=1.0, max_tasks=1)
    edge = EdgeServer(1, cpu_capacity=2.0, max_tasks=1, bandwidth=100.0)
    cloud = CloudServer(1, cpu_capacity=2.0, max_tasks=1, bandwidth=1000.0)

    # Task 1 greedily grabs Cloud (1.08s vs 1.8s on Edge), forcing heavy Task 2 onto slow Edge (81.0s).
    # Exact DP assigns Task 1 -> Edge (1.8s) and Task 2 -> Cloud (9.0s) for 10.8s total.
    tasks = [
        Task(1, 1, "Light", size=10.0, cpu_required=2.0, priority="High", deadline=10.0),
        Task(2, 1, "Heavy", size=1000.0, cpu_required=2.0, priority="High", deadline=10.0),
    ]

    greedy_res = greedy_offloading(tasks, [uav], edge, cloud)
    dp_res = dynamic_programming_offloading(tasks, [uav], edge, cloud, discretization_step=1.0)

    assert [a["location"] for a in greedy_res] == ["Cloud 1", "Edge 1"]
    assert [a["location"] for a in dp_res] == ["Edge 1", "Cloud 1"]
    assert dp_res.metrics["total_delay"] == pytest.approx(10.8)
    assert dp_res.metrics["total_delay"] < greedy_res.metrics["total_delay"]

"""
Unit tests for UAV, Task, EdgeServer, and CloudServer domain models
"""

import pytest
from models import Task, UAV, EdgeServer, CloudServer


def test_task_clone_and_to_dict():
    task = Task(1, 2, "Mapping", size=150.0, cpu_required=3.5, priority="High", deadline=6.0)
    cloned = task.clone()
    assert cloned is not task
    assert cloned.to_dict() == task.to_dict()
    cloned.size = 999.0
    assert task.size == 150.0


def test_uav_capacity_allocation_reset_and_clone():
    uav = UAV(1, cpu_capacity=3.0, battery=85.0, bandwidth=12.0, max_tasks=1)
    t1 = Task(1, 1, "T1", size=10.0, cpu_required=2.0, priority="High", deadline=5.0)
    t2 = Task(2, 1, "T2", size=10.0, cpu_required=1.0, priority="Low", deadline=5.0)

    assert uav.has_capacity(t1) is True
    uav.allocate(t1)
    assert uav.used_cpu == 2.0
    assert uav.current_tasks == 1
    assert uav.has_capacity(t2) is False  # Slot limit reached

    cloned = uav.clone()
    assert cloned is not uav
    assert cloned.used_cpu == 2.0
    assert cloned.current_tasks == 1

    uav.reset()
    assert uav.used_cpu == 0.0
    assert uav.current_tasks == 0
    assert cloned.used_cpu == 2.0


def test_edge_and_cloud_server_behavior():
    edge = EdgeServer(1, cpu_capacity=5.0, max_tasks=2, bandwidth=300.0)
    cloud = CloudServer(2, cpu_capacity=20.0, max_tasks=4, bandwidth=80.0)

    t_ok = Task(1, 1, "T1", size=50.0, cpu_required=3.0, priority="Medium", deadline=5.0)
    t_too_big = Task(2, 1, "T2", size=50.0, cpu_required=3.0, priority="Medium", deadline=5.0)

    assert edge.has_capacity(t_ok) is True
    edge.allocate(t_ok)
    assert edge.has_capacity(t_too_big) is False  # 3 + 3 > 5
    assert str(edge).startswith("Edge 1 |")

    edge_copy = edge.clone()
    assert isinstance(edge_copy, EdgeServer)
    assert edge_copy.used_cpu == 3.0
    edge.reset()
    assert edge.used_cpu == 0.0
    assert edge_copy.used_cpu == 3.0

    cloud.allocate(t_ok)
    assert str(cloud).startswith("Cloud 2 |")
    assert cloud.to_dict()["current_tasks"] == 1


def test_float_capacity_precision_and_remaining_properties():
    edge = EdgeServer(1, cpu_capacity=0.3, max_tasks=3, bandwidth=100.0)
    tasks = [
        Task(i, 1, "T", size=1.0, cpu_required=0.1, priority="Low", deadline=5.0)
        for i in range(1, 4)
    ]

    for task in tasks:
        assert edge.has_capacity(task) is True
        edge.allocate(task)

    assert edge.remaining_cpu == pytest.approx(0.0)
    assert edge.remaining_slots == 0
    assert edge.utilization_pct == 100.0
    assert edge.has_capacity(Task(4, 1, "Neg", size=1.0, cpu_required=-0.1, priority="Low", deadline=5.0)) is False


def test_task_from_dict_equality_and_deadline_helper():
    raw = {
        "task_id": 7,
        "uav_id": 2,
        "task_type": "Detection",
        "size": 120.0,
        "cpu_required": 2.5,
        "priority": "High",
        "deadline": 4.0,
    }
    task = Task.from_dict(raw)
    assert task == Task.from_dict(task.to_dict())
    assert task.is_deadline_met(4.0) is True
    assert task.is_deadline_met(4.01) is False
    assert task.is_deadline_met(float("inf")) is False
    assert task.is_deadline_met(None) is False

    with pytest.raises(TypeError, match="dictionary"):
        Task.from_dict(["not", "a", "dict"])

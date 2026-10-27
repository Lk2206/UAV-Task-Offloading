"""
Integration tests for Flask Web API
"""

import pytest
import json
from app import app


@pytest.fixture
def client():
    app.config["TESTING"] = True
    with app.test_client() as client:
        yield client


def test_index_route(client):
    res = client.get("/")
    assert res.status_code == 200
    assert b"UAV Task Offloading Optimizer" in res.data


def test_health_api(client):
    res = client.get("/api/health")
    assert res.status_code == 200
    data = res.get_json()
    assert data["status"] == "healthy"
    assert data["app"] == "UAV-Task-Offloading-Optimizer"


def test_config_api(client):
    res = client.get("/api/config")
    assert res.status_code == 200
    data = res.get_json()
    assert "default_config" in data
    assert "presets" in data
    assert "algorithms" in data
    assert set(data["algorithms"].keys()) == {"greedy", "dp", "dijkstra"}


def test_simulate_greedy(client):
    payload = {
        "algorithm": "greedy",
        "config": {
            "num_uavs": 3,
            "num_tasks": 4,
            "use_benchmark_workload": True
        }
    }
    res = client.post("/api/simulate", json=payload)
    assert res.status_code == 200
    data = res.get_json()
    assert "allocations" in data
    assert "metrics" in data
    assert len(data["allocations"]) == 4
    for alloc in data["allocations"]:
        assert "priority" in alloc
        assert "deadline" in alloc


def test_simulate_dp(client):
    payload = {
        "algorithm": "dp",
        "config": {
            "num_uavs": 3,
            "num_tasks": 4,
            "use_benchmark_workload": True
        }
    }
    res = client.post("/api/simulate", json=payload)
    assert res.status_code == 200
    data = res.get_json()
    assert data["metrics"]["is_optimal"] is True
    assert len(data["allocations"]) == 4


@pytest.mark.parametrize("removed_algo", ["edf", "priority", "combined"])
def test_simulate_removed_scheduling_algorithms_rejected(client, removed_algo):
    payload = {
        "algorithm": removed_algo,
        "config": {
            "num_uavs": 3,
            "num_tasks": 4,
            "use_benchmark_workload": True
        }
    }
    res = client.post("/api/simulate", json=payload)
    assert res.status_code == 400
    data = res.get_json()
    assert "error" in data


def test_simulate_invalid_params_validation(client):
    payload = {
        "algorithm": "greedy",
        "config": {
            "num_uavs": "invalid_number"
        }
    }
    res = client.post("/api/simulate", json=payload)
    assert res.status_code == 400
    data = res.get_json()
    assert "error" in data


def test_compare_endpoint(client):
    payload = {
        "config": {
            "num_uavs": 3,
            "num_tasks": 4,
            "use_benchmark_workload": True
        }
    }
    res = client.post("/api/compare", json=payload)
    assert res.status_code == 200
    data = res.get_json()
    assert "results" in data
    assert set(data["results"].keys()) == {"greedy", "dp"}
    assert "dijkstra_routes" in data["network"]
    assert "uavs" in data
    assert "edge_servers" in data
    assert "cloud_servers" in data


def test_environment_endpoint_and_custom_uavs(client):
    payload = {
        "config": {
            "num_uavs": 2,
            "num_tasks": 3,
            "use_benchmark_workload": False,
            "custom_uavs": [
                {"uav_id": 1, "cpu_capacity": 4.5, "battery": 92.0, "bandwidth": 20.0, "max_tasks": 4},
                {"uav_id": 2, "cpu_capacity": 3.5, "battery": 65.0, "bandwidth": 15.0, "max_tasks": 5}
            ]
        }
    }
    res = client.post("/api/environment", json=payload)
    assert res.status_code == 200
    data = res.get_json()
    assert len(data["uavs"]) == 2
    assert data["uavs"][0]["cpu_capacity"] == 4.5
    assert data["uavs"][0]["battery"] == 92.0
    assert len(data["workload"]) == 3
    assert len(data["network"]["dijkstra_routes"]) == 4


def test_simulate_with_custom_tasks(client):
    payload = {
        "algorithm": "dp",
        "config": {"num_uavs": 2, "num_tasks": 1, "edge_cpu_capacity": 10.0, "cloud_cpu_capacity": 50.0},
        "custom_tasks": [
            {
                "task_id": 99,
                "uav_id": 1,
                "task_type": "Mapping",
                "size": 120.0,
                "cpu_required": 2.0,
                "priority": "High",
                "deadline": 6.0
            }
        ]
    }
    res = client.post("/api/simulate", json=payload)
    assert res.status_code == 200
    data = res.get_json()
    assert len(data["allocations"]) == 1
    assert data["allocations"][0]["task_id"] == 99
    assert data["allocations"][0]["priority"] == "High"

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


@pytest.mark.parametrize("valid_size", [1, 2, 3.4, 2.5, 1.75, 5.25, 10.8, 11])
def test_simulate_with_decimal_custom_task_size(client, valid_size):
    payload = {
        "algorithm": "greedy",
        "config": {"num_uavs": 1, "num_tasks": 1, "edge_cpu_capacity": 10.0, "cloud_cpu_capacity": 50.0},
        "custom_tasks": [
            {
                "task_id": 1,
                "uav_id": 1,
                "task_type": "Image Processing",
                "size": valid_size,
                "cpu_required": 2.0,
                "priority": "Medium",
                "deadline": 6.0
            }
        ]
    }
    res = client.post("/api/simulate", json=payload)
    assert res.status_code == 200
    data = res.get_json()
    assert data["workload"][0]["size"] == pytest.approx(float(valid_size))
    alloc = data["allocations"][0]
    if alloc["location"].startswith("Edge"):
        edge_bw = data["edge_servers"][0]["bandwidth"]
        assert alloc["transmission_delay"] == pytest.approx((float(valid_size) * 8.0) / edge_bw)


@pytest.mark.parametrize("invalid_size", [0, -1, -2.5, "abc", True, 5001])
def test_simulate_rejects_invalid_custom_task_size(client, invalid_size):
    payload = {
        "algorithm": "greedy",
        "config": {"num_uavs": 1, "num_tasks": 1},
        "custom_tasks": [
            {
                "task_id": 1,
                "uav_id": 1,
                "task_type": "Image Processing",
                "size": invalid_size,
                "cpu_required": 2.0,
                "priority": "Medium",
                "deadline": 6.0
            }
        ]
    }
    res = client.post("/api/simulate", json=payload)
    assert res.status_code == 400
    data = res.get_json()
    assert "error" in data


def test_compare_with_infeasible_tasks_returns_strict_json(client):
    import json

    payload = {
        "config": {
            "num_uavs": 3,
            "num_edge_servers": 1,
            "num_cloud_servers": 1,
            "edge_cpu_capacity": 10.0,
            "edge_bandwidth": 100.0,
            "edge_max_tasks": 1,
            "cloud_cpu_capacity": 50.0,
            "cloud_bandwidth": 1000.0,
            "cloud_max_tasks": 2,
            "num_tasks": 6,
            "seed": 42,
            "use_benchmark_workload": False
        },
        "custom_tasks": [
            {"task_id": 1, "uav_id": 1, "task_type": "Image Processing", "priority": "Medium", "size": 2, "cpu_required": 4, "deadline": 5},
            {"task_id": 2, "uav_id": 2, "task_type": "Object Detection", "priority": "Medium", "size": 2, "cpu_required": 5, "deadline": 5},
            {"task_id": 3, "uav_id": 3, "task_type": "Mapping", "priority": "Medium", "size": 3, "cpu_required": 5, "deadline": 5},
            {"task_id": 4, "uav_id": 1, "task_type": "Video Analytics", "priority": "High", "size": 1, "cpu_required": 14, "deadline": 4},
            {"task_id": 5, "uav_id": 2, "task_type": "Surveillance", "priority": "High", "size": 3, "cpu_required": 18, "deadline": 4},
            {"task_id": 6, "uav_id": 3, "task_type": "Image Processing", "priority": "High", "size": 5, "cpu_required": 25, "deadline": 4},
        ]
    }
    res = client.post("/api/compare", json=payload)
    assert res.status_code == 200
    parsed = json.loads(
        res.data.decode("utf-8"),
        parse_constant=lambda x: (_ for _ in ()).throw(ValueError(f"Invalid JSON constant: {x}"))
    )
    dp_t6 = parsed["results"]["dp"]["allocations"][5]
    assert dp_t6["task_id"] == 6
    assert dp_t6["status"] == "Infeasible"
    assert dp_t6["delay"] is None


def test_environment_accepts_config_key_aliases(client):
    payload = {
        "config": {
            "num_uavs": 2,
            "num_edge_servers": 2,
            "num_cloud_servers": 2,
            "num_tasks": 3,
            "seed": 123,
            "use_benchmark_workload": False
        }
    }
    res = client.post("/api/environment", json=payload)
    assert res.status_code == 200
    data = res.get_json()
    assert len(data["edge_servers"]) == 2
    assert len(data["cloud_servers"]) == 2
    assert data["config"]["random_seed"] == 123


@pytest.mark.parametrize("bad_field,bad_value", [
    ("cpu_required", 0),
    ("cpu_required", -2.0),
    ("cpu_required", True),
    ("deadline", 0),
    ("deadline", -1.5),
    ("deadline", False),
])
def test_simulate_rejects_invalid_cpu_or_deadline(client, bad_field, bad_value):
    task = {
        "task_id": 1,
        "uav_id": 1,
        "task_type": "Mapping",
        "size": 100.0,
        "cpu_required": 2.0,
        "priority": "High",
        "deadline": 5.0
    }
    task[bad_field] = bad_value
    res = client.post("/api/simulate", json={"algorithm": "greedy", "custom_tasks": [task]})
    assert res.status_code == 400
    assert "error" in res.get_json()


def test_rejects_invalid_custom_uavs_and_compare_invalid_tasks(client):
    res_env = client.post("/api/environment", json={
        "config": {"num_uavs": 1, "custom_uavs": [{"cpu_capacity": 2.0}]}
    })
    assert res_env.status_code == 400
    assert "error" in res_env.get_json()

    res_cmp = client.post("/api/compare", json={
        "custom_tasks": [{"task_id": 1, "uav_id": 1, "task_type": "T", "size": -5, "cpu_required": 1, "priority": "Low", "deadline": 5}]
    })
    assert res_cmp.status_code == 400
    assert "error" in res_cmp.get_json()


def test_simulate_empty_custom_tasks_and_is_optimal_flags(client):
    res_empty = client.post("/api/simulate", json={"algorithm": "greedy", "custom_tasks": []})
    assert res_empty.status_code == 200
    empty_data = res_empty.get_json()
    assert empty_data["allocations"] == []
    assert empty_data["metrics"]["tasks_completed"] == 0
    assert empty_data["metrics"]["is_optimal"] is False

    res_cmp = client.post("/api/compare", json={"config": {"use_benchmark_workload": True}})
    assert res_cmp.status_code == 200
    cmp_data = res_cmp.get_json()
    assert cmp_data["results"]["greedy"]["metrics"]["is_optimal"] is False
    assert cmp_data["results"]["dp"]["metrics"]["is_optimal"] is True


def test_simulate_handles_null_or_nonstring_algorithm(client):
    res_null = client.post("/api/simulate", json={"algorithm": None})
    assert res_null.status_code == 200
    assert res_null.get_json()["metrics"]["is_optimal"] is False

    for bad_algo in [123, "", "   "]:
        res_bad = client.post("/api/simulate", json={"algorithm": bad_algo})
        assert res_bad.status_code == 400
        assert "error" in res_bad.get_json()


def test_api_rejects_non_object_body_and_invalid_config_types(client):
    res_list = client.post("/api/simulate", json=[1, 2, 3])
    assert res_list.status_code == 400
    assert "JSON object" in res_list.get_json()["error"]

    res_bool = client.post("/api/environment", json={"config": {"num_uavs": True}})
    assert res_bool.status_code == 400
    assert "boolean" in res_bool.get_json()["error"]

    res_bad_tasks = client.post("/api/compare", json={"custom_tasks": "not-a-list"})
    assert res_bad_tasks.status_code == 400
    assert "custom_tasks must be a list" in res_bad_tasks.get_json()["error"]

    res_bad_cfg = client.post("/api/environment", json={"config": "not-an-object"})
    assert res_bad_cfg.status_code == 400
    assert "config must be a JSON object" in res_bad_cfg.get_json()["error"]


def test_api_dp_limit_and_task_entry_validation(client):
    res_dp_large = client.post("/api/simulate", json={
        "algorithm": "dp",
        "config": {"num_tasks": 26, "use_benchmark_workload": False}
    })
    assert res_dp_large.status_code == 400
    assert res_dp_large.get_json()["error"] == "DP_INSTANCE_TOO_LARGE"

    res_bad_item = client.post("/api/simulate", json={
        "algorithm": "greedy",
        "custom_tasks": ["not-an-object"]
    })
    assert res_bad_item.status_code == 400
    assert "JSON object" in res_bad_item.get_json()["error"]

    res_bad_flag = client.post("/api/environment", json={
        "config": {"use_benchmark_workload": "yes"}
    })
    assert res_bad_flag.status_code == 400
    assert "boolean" in res_bad_flag.get_json()["error"]


def test_api_environment_workload_summary_and_custom_uav_validation(client):
    res_env = client.post("/api/environment", json={"config": {"use_benchmark_workload": True}})
    assert res_env.status_code == 200
    summary = res_env.get_json()["workload_summary"]
    assert summary["task_count"] == 4
    assert summary["total_cpu_gc"] == 13.0
    assert summary["priority_counts"] == {"High": 2, "Medium": 1, "Low": 1}

    res_bad_uav = client.post("/api/environment", json={
        "config": {"custom_uavs": ["not-an-object"]}
    })
    assert res_bad_uav.status_code == 400
    assert "JSON object" in res_bad_uav.get_json()["error"]

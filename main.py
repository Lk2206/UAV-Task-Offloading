"""Standalone CLI demonstration for UAV Task Offloading."""

from models import Task, UAV, EdgeServer, CloudServer
from cost import (
    calculate_uav_cost,
    calculate_edge_cost,
    calculate_cloud_cost
)
from algorithms.graph import Graph
from algorithms.greedy import greedy_offloading
from algorithms.dynamic_programming import dynamic_programming_offloading


def main():
    uav1 = UAV(uav_id=1, cpu_capacity=2, battery=80, bandwidth=10)
    uav2 = UAV(uav_id=2, cpu_capacity=3, battery=70, bandwidth=15)
    uav3 = UAV(uav_id=3, cpu_capacity=2.5, battery=90, bandwidth=12)
    uavs = [uav1, uav2, uav3]
    uav_by_id = {u.uav_id: u for u in uavs}

    edge1 = EdgeServer(server_id=1, cpu_capacity=10, max_tasks=8, bandwidth=300)
    cloud1 = CloudServer(server_id=1, cpu_capacity=50, max_tasks=20, bandwidth=80)

    tasks = [
        Task(1, 1, "Image Processing", 500, 4, "High", 5),
        Task(2, 2, "Object Detection", 250, 3, "High", 4),
        Task(3, 3, "Mapping", 800, 5, "Medium", 8),
        Task(4, 1, "Surveillance", 100, 1, "Low", 10),
    ]

    print("\n===== UAV TASK OFFLOADING SIMULATION =====\n")
    print("UAVs:")
    for uav in uavs:
        print(uav)

    print("\nServers:")
    print(edge1)
    print(cloud1)

    print("\nTasks:")
    for task in tasks:
        print(task)

    print("\n===== COST AND DELAY ANALYSIS =====")
    for task in tasks:
        source_uav = uav_by_id[task.uav_id]
        uav_cost = calculate_uav_cost(task, source_uav)
        edge_cost = calculate_edge_cost(task, edge1)
        cloud_cost = calculate_cloud_cost(task, cloud1)

        print(f"\nTask {task.task_id}: {task.task_type}")
        print(f"  {uav_cost['location']}: {uav_cost['total_delay']:.2f} s")
        print(f"  {edge_cost['location']}: {edge_cost['total_delay']:.2f} s")
        print(f"  {cloud_cost['location']}: {cloud_cost['total_delay']:.2f} s")

    network = Graph()
    network.add_edge("UAV 1", "Edge 1", 2.0)
    network.add_edge("UAV 2", "Edge 1", 1.5)
    network.add_edge("UAV 3", "Edge 1", 2.2)
    network.add_edge("Edge 1", "Cloud 1", 2.5)
    network.display()

    shortest_paths = network.dijkstra("UAV 1")
    print("\n===== DIJKSTRA SHORTEST PATHS =====")
    for node, distance in shortest_paths.items():
        if distance == float("inf"):
            print(f"UAV 1 -> {node}: Not reachable")
        else:
            print(f"UAV 1 -> {node}: {distance:.2f} seconds")

    greedy_results = greedy_offloading(tasks, uavs, edge1, cloud1, network=network)
    print("\n===== GREEDY OFFLOADING RESULTS =====")
    for result in greedy_results:
        print(
            f"Task {result['task_id']} "
            f"({result['task_type']} | Priority: {result['priority']} | Deadline: {result['deadline']}s) "
            f"-> {result['location']} "
            f"| Delay: {result['delay']:.2f} s "
            f"| Route: {' -> '.join(result['path'])}"
        )
    print(
        f"\nTotal Greedy Delay: {greedy_results.metrics['total_delay']:.2f} seconds "
        f"(Energy: {greedy_results.metrics['total_energy']:.2f} J)"
    )

    dp_results = dynamic_programming_offloading(
        tasks, uavs, edge1, cloud1, network=network, discretization_step=1.0
    )
    print("\n===== DYNAMIC PROGRAMMING (MMKP) RESULTS =====")
    for result in dp_results:
        print(
            f"Task {result['task_id']} "
            f"({result['task_type']} | Priority: {result['priority']} | Deadline: {result['deadline']}s) "
            f"-> {result['location']} "
            f"| Delay: {result['delay']:.2f} s "
            f"| Route: {' -> '.join(result['path'])}"
        )
    print(
        f"\nTotal DP Delay: {dp_results.metrics['total_delay']:.2f} seconds "
        f"(Energy: {dp_results.metrics['total_energy']:.2f} J, "
        f"DP States Evaluated: {dp_results.metrics['dp_states_evaluated']})"
    )


if __name__ == "__main__":
    main()

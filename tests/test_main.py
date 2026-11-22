"""
Smoke tests for the standalone CLI demonstration entry point
"""

import main


def test_main_cli_demo_runs_cleanly(capsys):
    main.main()
    captured = capsys.readouterr()

    assert "UAV TASK OFFLOADING SIMULATION" in captured.out
    assert "DIJKSTRA SHORTEST PATHS" in captured.out
    assert "GREEDY OFFLOADING RESULTS" in captured.out
    assert "DYNAMIC PROGRAMMING (MMKP) RESULTS" in captured.out
    assert "Total Greedy Delay: 41.27 seconds" in captured.out
    assert "Total DP Delay: 41.27 seconds" in captured.out

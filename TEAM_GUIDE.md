# Team Collaboration & Project Onboarding Guide

> **Project Title**: Optimal UAV Task Offloading in Edge–Cloud Computing  
> **Repository**: `Lk2206/UAV-Task-Offloading`  
> **Primary Technologies**: Python 3, Flask, Vanilla JavaScript, HTML5/CSS3, Chart.js, pytest

---

## 1. Executive Summary for Team Members

### What is this project?
This project is an **optimization and simulation platform** designed to solve the **UAV Task Offloading Problem**. 

When Unmanned Aerial Vehicles (UAVs / drones) fly real-world missions (e.g., surveillance, terrain mapping, emergency response), they generate computationally heavy tasks (e.g., object detection, high-resolution image processing).
However, drones have:
- **Low battery reserves**
- **Weak onboard compute capacity**
- **Strict real-time deadlines** (e.g., obstacle collision avoidance in 3–5 seconds)

Our system decides **where** each task should execute to **minimize total delay and meet deadlines**:
1. **Locally on the originating UAV**: Zero network transmission delay, but slow processing and high drone battery drain.
2. **On an Edge Server (MEC)**: Base station close to the UAV with moderate compute power and low network latency.
3. **On a Central Cloud Server**: High processing capacity, but subject to long transmission delays and core backbone latency.

---

## 2. Architecture & Codebase Map

Here is where everything lives and what each module does:

```
UAV-Task-Offloading/
│
├── app.py                      # Flask backend Web Server (REST API + dashboard routes)
├── main.py                     # Standalone CLI demonstration script
├── models.py                   # Data models (Task, UAV, EdgeServer, CloudServer)
├── cost.py                     # Mathematical delay & energy formulas
├── requirements.txt            # Python dependencies (Flask, pytest)
├── README.md                   # Formal academic documentation & mathematical model
├── TEAM_GUIDE.md               # Team onboarding guide (this document)
│
├── algorithms/                 # Core DAA Algorithms
│   ├── graph.py                # Graph data structure & Dijkstra's Algorithm (Min-Heap)
│   ├── greedy.py               # Greedy Heuristic (Fast, local optimum)
│   └── dynamic_programming.py  # Exact DP solver (MMKP Knapsack formulation)
│
├── simulation/                 # Simulation Engine
│   └── simulator.py            # Workload generator (with random seed) & comparative runner
│
├── templates/
│   └── index.html              # Modern dark navy dashboard UI
│
├── static/
│   ├── css/style.css           # Styling (responsive grid, glowing accents, badges)
│   └── js/app.js               # Client controller (Chart.js charts + Canvas topology)
│
└── tests/                      # Automated Test Suite
    ├── test_api.py             # Flask endpoint tests
    ├── test_cost.py            # Delay & energy calculation tests
    ├── test_dp.py              # Dynamic programming correctness tests
    ├── test_graph.py           # Dijkstra & graph validation tests
    ├── test_greedy.py          # Greedy capacity & non-mutation tests
    ├── test_main.py            # Standalone CLI demonstration smoke tests
    ├── test_models.py          # Domain model capacity, clone, and reset tests
    └── test_simulator.py       # Fair workload comparison tests
```

---

## 3. How the Algorithms Work (Viva / Demo Explanation)

When explaining this project to professors, evaluators, or team members:

### 1. Dijkstra’s Algorithm (`algorithms/graph.py`)
- **Purpose**: Computes the shortest transmission latency path through the simulated network topology (UAV $\to$ Edge $\to$ Cloud).
- **Implementation**: Uses Python's `heapq` (binary min-heap).
- **Time Complexity**: $\mathcal{O}((V + E) \log V)$
- **Key Detail**: Validates that edge weights are nonnegative and reconstructs the actual routing path.

### 2. Greedy Heuristic (`algorithms/greedy.py`)
- **Purpose**: Evaluates candidate locations for each task one-by-one and greedily selects the location with the lowest instantaneous total delay.
- **Time Complexity**: $\mathcal{O}(N \cdot (1 + E + C))$
- **Key Detail**: Clones server resources before execution so it never corrupts subsequent runs. Ignores unreachable servers (`inf` latency) and marks tasks with no feasible capacity as `"Not Allocated"`.

### 3. Dynamic Programming (`algorithms/dynamic_programming.py`)
- **Purpose**: Solves the exact global optimum for offloading decisions.
- **Formulation**: Formulated as a **Multiple-Choice Multidimensional Knapsack Problem (MMKP)**.
- **State Space**: Tracks discretized CPU capacities and task slot limits across Edge, Cloud, and each UAV: $\text{DP}(i, w_e, w_c, \mathbf{u})$.
- **Optimality**: Guaranteed mathematically optimal for the discrete model. Backpointers reconstruct the exact chosen locations.
- **Safety Guard**: Bounded to instances ($N \le 25$, `max_states <= 150,000`) to prevent exponential memory consumption.

---

## 4. How to Run Locally on Windows

### Step 1: Open Terminal (PowerShell or Command Prompt)
Navigate to the project folder:
```powershell
cd UAV-Task-Offloading
```

### Step 2: Set Up Virtual Environment
```powershell
# Create venv
python -m venv .venv

# Activate venv in PowerShell:
.\.venv\Scripts\Activate.ps1

# Or activate venv in Command Prompt (cmd.exe):
.venv\Scripts\activate.bat
```

### Step 3: Install Required Libraries
```powershell
python -m pip install -r requirements.txt
```

### Step 4: Run the Interactive Web Dashboard
```powershell
python app.py
```
Open your browser and visit: **`http://127.0.0.1:5000/`**

### Step 5: Run the CLI Demonstration
```powershell
python main.py
```

### Step 6: Run All Automated Tests
```powershell
python -m pytest -v
```

---

## 5. Web Dashboard Guide for Team Members

When you open **`http://127.0.0.1:5000/`**, the multi-view dashboard is backed by `/api/health`, `/api/config`, `/api/environment`, `/api/simulate`, and `/api/compare`:

1. **Overview Dashboard**: Displays active UAVs, tasks, Edge/Cloud servers, key metrics, and live utilization summary.
2. **UAV & Infrastructure**: Configure fleet size, CPU capacities, Edge/Cloud task slots, bandwidths, and custom UAV parameters.
3. **Task Management**: Load presets, generate deterministic seeded workloads, or add/edit/delete custom tasks with priority and deadline bounds.
4. **Algorithm Execution**: Run **Greedy Heuristic** or **Exact DP (MMKP)** and inspect per-task allocation routes and delays.
5. **Performance Comparison**: Runs both offloading algorithms on the **exact same workload** and renders 4 comparative Chart.js charts (total delay, runtime, completed vs. deadline misses, and CPU utilization).
6. **Network Visualization**: Shows live visual nodes (UAVs, Edge, Cloud), Dijkstra communication links, and shortest-latency routing paths.

---

## 6. How to Push Changes to GitHub

To push your latest commits to your remote GitHub repository:

```powershell
git push origin main
```

If you or a teammate pull updates on another machine:
```powershell
git pull origin main
```

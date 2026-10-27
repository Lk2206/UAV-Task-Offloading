/**
 * UAV Task Offloading Optimizer — Multi-View Client Controller
 * Connected to Flask REST APIs (/api/health, /api/config, /api/environment, /api/simulate, /api/compare)
 */

const VIEWS = {
  overview: {
    title: 'Overview Dashboard',
    subtitle: 'Fleet telemetry, server status, and live resource utilization'
  },
  infrastructure: {
    title: 'UAV & Infrastructure',
    subtitle: 'Configure UAV fleet parameters, Edge/Cloud servers, and link latencies'
  },
  tasks: {
    title: 'Task Management',
    subtitle: 'Generate workloads, add custom tasks, and edit priorities & deadlines'
  },
  execution: {
    title: 'Algorithm Execution',
    subtitle: 'Execute Greedy or Dynamic Programming task offloading'
  },
  comparison: {
    title: 'Performance Comparison',
    subtitle: 'Compare Greedy vs. Dynamic Programming across delay, energy, runtime, and CPU'
  },
  network: {
    title: 'Network Visualization',
    subtitle: 'Interactive UAV–Edge–Cloud topology and Dijkstra shortest paths'
  }
};

const state = {
  currentView: 'overview',
  defaultConfig: {},
  config: {},
  presets: {},
  theories: {},
  uavs: [],
  edgeServers: [],
  cloudServers: [],
  workload: [],
  isCustomWorkload: false,
  network: { nodes: [], edges: [], dijkstra_routes: [] },
  activeAlgorithm: 'greedy',
  activeResult: null,
  lastComparison: null,
  resultsStale: false,
  charts: {},
  canvasNodePositions: {},
  selectedNodeId: null,
  backendOnline: true
};

// ==========================================
// Initialization
// ==========================================
document.addEventListener('DOMContentLoaded', async () => {
  setupNavigation();
  setupEventListeners();

  const initialHash = window.location.hash.replace('#', '');
  if (VIEWS[initialHash]) {
    switchView(initialHash, false);
  } else {
    switchView('overview', false);
  }

  await checkHealth(false);
  await loadInitialConfiguration();
  await refreshSimulationAll('greedy');
});

// ==========================================
// Navigation & Routing
// ==========================================
function setupNavigation() {
  document.querySelectorAll('.nav-item[data-view]').forEach(btn => {
    btn.addEventListener('click', () => {
      const view = btn.getAttribute('data-view');
      switchView(view, true);
      closeMobileSidebar();
    });
  });

  document.querySelectorAll('[data-goto]').forEach(btn => {
    btn.addEventListener('click', () => {
      const view = btn.getAttribute('data-goto');
      switchView(view, true);
    });
  });

  window.addEventListener('hashchange', () => {
    const view = window.location.hash.replace('#', '');
    if (VIEWS[view] && view !== state.currentView) {
      switchView(view, false);
    }
  });

  const menuBtn = document.getElementById('btnMenuToggle');
  const backdrop = document.getElementById('sidebarBackdrop');
  if (menuBtn) {
    menuBtn.addEventListener('click', () => {
      document.getElementById('appSidebar').classList.toggle('open');
      backdrop.classList.toggle('hidden');
    });
  }
  if (backdrop) {
    backdrop.addEventListener('click', closeMobileSidebar);
  }
}

function closeMobileSidebar() {
  document.getElementById('appSidebar').classList.remove('open');
  document.getElementById('sidebarBackdrop').classList.add('hidden');
}

function switchView(viewKey, updateHash = true) {
  if (!VIEWS[viewKey]) return;
  state.currentView = viewKey;

  document.querySelectorAll('.page-view').forEach(sec => sec.classList.remove('active'));
  const targetSection = document.getElementById(`view-${viewKey}`);
  if (targetSection) targetSection.classList.add('active');

  document.querySelectorAll('.nav-item').forEach(btn => {
    btn.classList.toggle('active', btn.getAttribute('data-view') === viewKey);
  });

  document.getElementById('pageTitle').textContent = VIEWS[viewKey].title;
  document.getElementById('pageSubtitle').textContent = VIEWS[viewKey].subtitle;

  if (updateHash && window.location.hash !== `#${viewKey}`) {
    window.location.hash = viewKey;
  }

  // Re-render view-specific visual elements after becoming visible
  if (viewKey === 'network' && state.network.nodes.length) {
    requestAnimationFrame(() => drawNetwork());
  }
  if (viewKey === 'comparison' && state.lastComparison) {
    requestAnimationFrame(() => renderComparisonView(state.lastComparison));
  }
}

// ==========================================
// Event Listeners
// ==========================================
function setupEventListeners() {
  document.getElementById('presetSelect').addEventListener('change', onPresetChange);
  document.getElementById('btnHealth').addEventListener('click', () => checkHealth(true));
  document.getElementById('alertClose').addEventListener('click', hideAlert);

  // Infrastructure view
  document.getElementById('infraForm').addEventListener('submit', async e => {
    e.preventDefault();
    applyInfraFormToConfig();
    state.config.custom_uavs = []; // Reset per-UAV overrides when fleet topology changes
    invalidateResults();
    await refreshEnvironment();
    await refreshSimulationAll(state.activeAlgorithm);
    showAlert('Infrastructure configuration updated and simulations refreshed.', 'info');
  });

  document.getElementById('infraForm').addEventListener('input', () => markResultsOutdated());
  document.getElementById('generatorForm').addEventListener('input', () => markResultsOutdated());
  document.getElementById('inputDPStep').addEventListener('input', () => markResultsOutdated());

  document.getElementById('btnResetInfra').addEventListener('click', async () => {
    state.config = { ...state.defaultConfig };
    state.isCustomWorkload = false;
    document.getElementById('presetSelect').value = 'benchmark';
    syncFormsFromConfig();
    invalidateResults();
    await refreshSimulationAll('greedy');
    showAlert('Restored default configuration.', 'info');
  });

  document.getElementById('btnApplyUavOverrides').addEventListener('click', async () => {
    collectUavOverrides();
    invalidateResults();
    await refreshEnvironment();
    await refreshSimulationAll(state.activeAlgorithm);
    showAlert('UAV fleet parameters saved and applied to simulation.', 'info');
  });

  // Task Management view
  document.getElementById('btnGenerateWorkload').addEventListener('click', async () => {
    applyGeneratorFormToConfig();
    state.isCustomWorkload = false;
    cancelTaskEdit();
    invalidateResults();
    await refreshEnvironment();
    await refreshSimulationAll(state.activeAlgorithm);
    showAlert(`Generated ${state.workload.length} tasks from simulator.`, 'info');
  });

  document.getElementById('taskEditorForm').addEventListener('submit', async e => {
    e.preventDefault();
    await saveTaskFromEditor();
  });

  document.getElementById('btnCancelTaskEdit').addEventListener('click', cancelTaskEdit);

  // Algorithm Execution view
  document.getElementById('btnRunGreedy').addEventListener('click', async () => {
    await runAlgorithm('greedy');
  });

  document.getElementById('btnRunDP').addEventListener('click', async () => {
    state.config.discretization_step = parseFloat(document.getElementById('inputDPStep').value) || 1.0;
    await runAlgorithm('dp');
  });

  // Performance Comparison view
  document.getElementById('btnCompareAll').addEventListener('click', async () => {
    state.config.discretization_step = parseFloat(document.getElementById('inputDPStep').value) || 1.0;
    await runComparison();
  });

  // Network Visualization view
  document.getElementById('netSourceFilter').addEventListener('change', () => {
    drawNetwork();
    renderDijkstraTable();
  });

  document.getElementById('netOverlayMode').addEventListener('change', () => {
    drawNetwork();
  });

  document.getElementById('networkCanvas').addEventListener('click', onCanvasClick);

  window.addEventListener('resize', () => {
    if (state.currentView === 'network' && state.network.nodes.length) {
      drawNetwork();
    }
  });
}

// ==========================================
// API Communication
// ==========================================
async function loadInitialConfiguration() {
  try {
    const res = await fetch('/api/config');
    const data = await res.json();
    state.defaultConfig = { ...data.default_config };
    state.config = { ...data.default_config };
    state.presets = data.presets || {};
    state.theories = data.algorithms || {};

    syncFormsFromConfig();
  } catch (err) {
    showAlert('Failed to load configuration from Flask backend.', 'error');
  }
}

async function checkHealth(showToast = true) {
  const statusEl = document.getElementById('healthStatus');
  const dotEl = document.getElementById('healthDot');
  const ovBadge = document.getElementById('ovServerStatusBadge');
  try {
    const res = await fetch('/api/health');
    const data = await res.json();
    if (res.ok && data.status === 'healthy') {
      state.backendOnline = true;
      statusEl.textContent = 'Online';
      dotEl.classList.remove('offline');
      if (ovBadge) {
        ovBadge.textContent = 'Online';
        ovBadge.className = 'badge badge-success';
      }
      if (showToast) {
        showAlert(`Backend healthy: ${data.app} v${data.version}`, 'info');
      }
    }
  } catch (err) {
    state.backendOnline = false;
    statusEl.textContent = 'Offline';
    dotEl.classList.add('offline');
    if (ovBadge) {
      ovBadge.textContent = 'Offline';
      ovBadge.className = 'badge badge-warning';
    }
    if (showToast) {
      showAlert('Backend unreachable. Verify Flask server is running.', 'error');
    }
  }
}

function buildApiPayload(extra = {}) {
  const payload = {
    config: { ...state.config },
    ...extra
  };
  if (state.isCustomWorkload) {
    payload.custom_tasks = state.workload;
  }
  return payload;
}

async function refreshEnvironment() {
  try {
    const res = await fetch('/api/environment', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(buildApiPayload())
    });
    const data = await res.json();
    if (!res.ok) {
      showAlert(data.error || 'Failed to update environment.', 'error');
      return;
    }
    applyEnvironmentSnapshot(data);
  } catch (err) {
    showAlert(`Environment sync error: ${err.message}`, 'error');
  }
}

async function refreshSimulationAll(algoKey) {
  const simRes = await runAlgorithm(algoKey, false);
  if (!simRes && algoKey === 'dp') {
    // Fall back to Greedy if DP exceeds state/task limit on the updated workload
    await runAlgorithm('greedy', false);
  }
  await runComparison(false);
}

function markResultsOutdated() {
  state.resultsStale = true;
  updateSyncBadge();
}

function invalidateResults() {
  state.activeResult = null;
  state.lastComparison = null;
  state.resultsStale = true;
  updateSyncBadge();
  renderOverviewView();
  clearExecutionView();
  clearComparisonView();
}

function updateSyncBadge() {
  const badge = document.getElementById('resultsSyncBadge');
  if (!badge) return;
  if (state.resultsStale || !state.activeResult) {
    badge.textContent = 'Outdated';
    badge.className = 'badge badge-warning';
  } else {
    badge.textContent = 'Synced';
    badge.className = 'badge badge-success';
  }
}

async function runAlgorithm(algoKey, showErrorAlert = true) {
  state.activeAlgorithm = algoKey;
  try {
    const res = await fetch('/api/simulate', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(buildApiPayload({ algorithm: algoKey }))
    });
    const data = await res.json();

    if (!res.ok) {
      if (showErrorAlert) {
        if (data.error === 'DP_INSTANCE_TOO_LARGE') {
          showAlert(`DP Limit Reached: ${data.message} ${data.recommendation}`, 'warning');
        } else {
          showAlert(data.error || 'Simulation execution failed.', 'error');
        }
      }
      return null;
    }

    state.activeResult = data;
    state.resultsStale = false;
    updateSyncBadge();
    applyEnvironmentSnapshot(data);
    renderExecutionView(data);
    renderOverviewView();
    if (state.currentView === 'network') {
      drawNetwork();
    }
    return data;
  } catch (err) {
    if (showErrorAlert) {
      showAlert(`Network communication error: ${err.message}`, 'error');
    }
    return null;
  }
}

async function runComparison(showErrorAlert = true) {
  try {
    const res = await fetch('/api/compare', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(buildApiPayload())
    });
    const data = await res.json();
    if (!res.ok) {
      if (showErrorAlert) {
        showAlert(data.error || 'Comparison failed.', 'error');
      }
      return null;
    }
    state.lastComparison = data;
    state.resultsStale = false;

    // Keep activeResult synchronized with the latest comparison run
    const syncedAlgoRes = data.results?.[state.activeAlgorithm];
    if (syncedAlgoRes && syncedAlgoRes.status !== 'unsupported') {
      state.activeResult = {
        ...syncedAlgoRes,
        network: data.network,
        workload: data.workload,
        uavs: data.uavs,
        edge_servers: data.edge_servers,
        cloud_servers: data.cloud_servers
      };
      renderExecutionView(state.activeResult);
    } else if (data.results?.greedy) {
      state.activeAlgorithm = 'greedy';
      state.activeResult = {
        ...data.results.greedy,
        network: data.network,
        workload: data.workload,
        uavs: data.uavs,
        edge_servers: data.edge_servers,
        cloud_servers: data.cloud_servers
      };
      renderExecutionView(state.activeResult);
    }

    updateSyncBadge();
    applyEnvironmentSnapshot(data);
    renderComparisonView(data);
    renderOverviewView();
    return data;
  } catch (err) {
    if (showErrorAlert) {
      showAlert(`Comparison request failed: ${err.message}`, 'error');
    }
    return null;
  }
}

function applyEnvironmentSnapshot(data) {
  if (data.uavs) state.uavs = data.uavs;
  if (data.edge_servers) state.edgeServers = data.edge_servers;
  if (data.cloud_servers) state.cloudServers = data.cloud_servers;
  if (data.network) state.network = data.network;
  if (data.workload) state.workload = data.workload;

  updateGlobalTelemetryBadges();
  renderInfrastructureView();
  renderTaskManagerView();
  renderNetworkFilters();
  renderDijkstraTable();
  if (state.currentView === 'network') {
    drawNetwork();
  }
}

// ==========================================
// Config & Form Synchronization
// ==========================================
function syncFormsFromConfig() {
  const c = state.config;
  document.getElementById('inputNumUAVs').value = c.num_uavs ?? 3;
  document.getElementById('inputNumEdge').value = c.num_edge ?? 1;
  document.getElementById('inputNumCloud').value = c.num_cloud ?? 1;
  document.getElementById('inputEdgeCpu').value = c.edge_cpu_capacity ?? 10.0;
  document.getElementById('inputEdgeBw').value = c.edge_bandwidth ?? 100.0;
  document.getElementById('inputEdgeMaxTasks').value = c.edge_max_tasks ?? 8;
  document.getElementById('inputCloudCpu').value = c.cloud_cpu_capacity ?? 50.0;
  document.getElementById('inputCloudBw').value = c.cloud_bandwidth ?? 1000.0;
  document.getElementById('inputCloudMaxTasks').value = c.cloud_max_tasks ?? 20;
  document.getElementById('inputNumTasks').value = c.num_tasks ?? 4;
  document.getElementById('inputSeed').value = c.random_seed ?? 42;
  document.getElementById('inputDPStep').value = c.discretization_step ?? 1.0;
  document.getElementById('checkBenchmarkWorkload').checked = !!c.use_benchmark_workload;
}

function applyInfraFormToConfig() {
  state.config.num_uavs = parseInt(document.getElementById('inputNumUAVs').value, 10) || 3;
  state.config.num_edge = parseInt(document.getElementById('inputNumEdge').value, 10) || 1;
  state.config.num_cloud = parseInt(document.getElementById('inputNumCloud').value, 10) || 1;
  state.config.edge_cpu_capacity = parseFloat(document.getElementById('inputEdgeCpu').value) || 10.0;
  state.config.edge_bandwidth = parseFloat(document.getElementById('inputEdgeBw').value) || 100.0;
  state.config.edge_max_tasks = parseInt(document.getElementById('inputEdgeMaxTasks').value, 10) || 8;
  state.config.cloud_cpu_capacity = parseFloat(document.getElementById('inputCloudCpu').value) || 50.0;
  state.config.cloud_bandwidth = parseFloat(document.getElementById('inputCloudBw').value) || 1000.0;
  state.config.cloud_max_tasks = parseInt(document.getElementById('inputCloudMaxTasks').value, 10) || 20;

  // Ensure custom tasks stay bound to valid UAV IDs
  if (state.isCustomWorkload) {
    state.workload = state.workload.map(t => ({
      ...t,
      uav_id: Math.min(t.uav_id, state.config.num_uavs)
    }));
  }
}

function applyGeneratorFormToConfig() {
  state.config.num_tasks = parseInt(document.getElementById('inputNumTasks').value, 10) || 4;
  state.config.random_seed = parseInt(document.getElementById('inputSeed').value, 10) || 42;
  state.config.use_benchmark_workload = document.getElementById('checkBenchmarkWorkload').checked;
}

async function onPresetChange(e) {
  const preset = state.presets[e.target.value];
  if (!preset) return;
  state.config = {
    ...state.defaultConfig,
    ...preset,
    custom_uavs: []
  };
  state.isCustomWorkload = false;
  cancelTaskEdit();
  syncFormsFromConfig();
  invalidateResults();
  await refreshSimulationAll(state.activeAlgorithm);
  showAlert(`Loaded preset: ${preset.name}`, 'info');
}

function updateGlobalTelemetryBadges() {
  const uavCount = state.uavs.length || state.config.num_uavs || 0;
  const taskCount = state.workload.length || state.config.num_tasks || 0;
  document.getElementById('sidebarFleetSummary').textContent = `${uavCount} UAVs • ${taskCount} Tasks`;

  const modeBadge = document.getElementById('workloadModeBadge');
  if (state.isCustomWorkload) {
    modeBadge.textContent = 'Custom Workload';
    modeBadge.className = 'badge badge-warning';
  } else if (state.config.use_benchmark_workload && taskCount === 4 && uavCount === 3) {
    modeBadge.textContent = 'Benchmark';
    modeBadge.className = 'badge badge-info';
  } else {
    modeBadge.textContent = `Seed #${state.config.random_seed ?? 42}`;
    modeBadge.className = 'badge badge-neutral';
  }
}

// ==========================================
// View 1: Overview Dashboard
// ==========================================
function renderOverviewView() {
  const uavs = state.uavs;
  const tasks = state.workload;
  const edges = state.edgeServers;
  const clouds = state.cloudServers;
  const res = state.activeResult;

  // KPI 1: UAVs
  document.getElementById('ovUavCount').textContent = uavs.length;
  const totalUavCpu = uavs.reduce((acc, u) => acc + u.cpu_capacity, 0);
  const avgBat = uavs.length ? (uavs.reduce((acc, u) => acc + u.battery, 0) / uavs.length) : 0;
  document.getElementById('ovUavMeta').textContent = `Total CPU: ${totalUavCpu.toFixed(1)} GC/s • Avg Bat: ${avgBat.toFixed(0)}%`;

  // KPI 2: Tasks
  document.getElementById('ovTaskCount').textContent = tasks.length;
  const hi = tasks.filter(t => t.priority === 'High').length;
  const med = tasks.filter(t => t.priority === 'Medium').length;
  const lo = tasks.filter(t => t.priority === 'Low').length;
  document.getElementById('ovTaskMeta').textContent = `High: ${hi} • Med: ${med} • Low: ${lo}`;

  // KPI 3: Servers
  document.getElementById('ovServerCount').textContent = `${edges.length}E / ${clouds.length}C`;
  const totalEdgeCpu = edges.reduce((acc, e) => acc + e.cpu_capacity, 0);
  const totalCloudCpu = clouds.reduce((acc, c) => acc + c.cpu_capacity, 0);
  document.getElementById('ovServerMeta').textContent = `Edge: ${totalEdgeCpu.toFixed(1)} GC/s • Cloud: ${totalCloudCpu.toFixed(1)} GC/s`;

  // KPI 4 & Utilization
  if (res && res.metrics) {
    const m = res.metrics;
    const totalTasks = m.tasks_completed + m.tasks_unallocated;
    const slaPct = totalTasks > 0 ? Math.round((m.on_time_tasks / totalTasks) * 100) : 0;

    document.getElementById('ovActiveAlgoBadge').textContent = m.algorithm === 'Dynamic Programming' ? 'DP' : 'Greedy';
    document.getElementById('ovTotalDelay').textContent = `${m.total_delay.toFixed(2)} s`;
    document.getElementById('ovRunMeta').textContent = `Executed: ${m.tasks_completed} • Dropped: ${m.tasks_unallocated} • On-Time: ${m.on_time_tasks}`;
    document.getElementById('ovUtilSource').textContent = state.resultsStale ? `${m.algorithm} (Outdated)` : m.algorithm;

    setUtilBar('ovEdgeUtilPct', 'ovEdgeUtilBar', m.edge_cpu_utilization);
    setUtilBar('ovCloudUtilPct', 'ovCloudUtilBar', m.cloud_cpu_utilization);
    setUtilBar('ovUavUtilPct', 'ovUavUtilBar', m.uav_cpu_utilization);
    setUtilBar('ovSlaPct', 'ovSlaBar', slaPct);
  } else {
    document.getElementById('ovActiveAlgoBadge').textContent = 'Outdated';
    document.getElementById('ovTotalDelay').textContent = '-- s';
    document.getElementById('ovRunMeta').textContent = 'Run simulation to refresh metrics';
    document.getElementById('ovUtilSource').textContent = 'Outdated';
    setUtilBar('ovEdgeUtilPct', 'ovEdgeUtilBar', 0);
    setUtilBar('ovCloudUtilPct', 'ovCloudUtilBar', 0);
    setUtilBar('ovUavUtilPct', 'ovUavUtilBar', 0);
    setUtilBar('ovSlaPct', 'ovSlaBar', 0);
  }

  // Node status table (compute real allocated CPU & tasks per node from latest allocations)
  const allocations = res ? (res.allocations || []) : [];
  const taskMap = {};
  tasks.forEach(t => { taskMap[t.task_id] = t; });

  const nodeUsage = {};
  allocations.forEach(a => {
    if (!a.location || a.location === 'Not Allocated') return;
    if (!nodeUsage[a.location]) nodeUsage[a.location] = { cpu: 0, count: 0 };
    const t = taskMap[a.task_id];
    nodeUsage[a.location].cpu += t ? t.cpu_required : 0;
    nodeUsage[a.location].count += 1;
  });

  const rows = [];
  uavs.forEach(u => {
    const id = `UAV ${u.uav_id}`;
    const uUsed = nodeUsage[id] || { cpu: 0, count: 0 };
    rows.push({ id, tier: 'UAV', cap: `${u.cpu_capacity.toFixed(1)} GC/s`, used: `${uUsed.cpu.toFixed(1)} GC`, tasks: `${uUsed.count}/${u.max_tasks}` });
  });
  edges.forEach(e => {
    const id = `Edge ${e.server_id}`;
    const eUsed = nodeUsage[id] || { cpu: 0, count: 0 };
    rows.push({ id, tier: 'Edge', cap: `${e.cpu_capacity.toFixed(1)} GC/s`, used: `${eUsed.cpu.toFixed(1)} GC`, tasks: `${eUsed.count}/${e.max_tasks}` });
  });
  clouds.forEach(c => {
    const id = `Cloud ${c.server_id}`;
    const cUsed = nodeUsage[id] || { cpu: 0, count: 0 };
    rows.push({ id, tier: 'Cloud', cap: `${c.cpu_capacity.toFixed(1)} GC/s`, used: `${cUsed.cpu.toFixed(1)} GC`, tasks: `${cUsed.count}/${c.max_tasks}` });
  });

  const nodeBody = document.getElementById('ovNodeStatusBody');
  nodeBody.innerHTML = rows.map(r => `
    <tr>
      <td><strong>${r.id}</strong></td>
      <td>${r.tier}</td>
      <td class="mono">${r.cap}</td>
      <td class="mono">${r.used}</td>
      <td class="mono">${r.tasks}</td>
    </tr>
  `).join('');

  // Task allocation snapshot
  const allocByTask = {};
  allocations.forEach(a => { allocByTask[a.task_id] = a; });

  const snapBody = document.getElementById('ovTaskSnapshotBody');
  if (!tasks.length) {
    snapBody.innerHTML = '<tr><td colspan="8" class="empty-state">No tasks in workload.</td></tr>';
    return;
  }

  snapBody.innerHTML = tasks.map(t => {
    const a = allocByTask[t.task_id];
    const loc = a ? a.location : 'Pending';
    const delayStr = a ? (a.delay !== null && a.delay !== Infinity ? `${a.delay.toFixed(2)}s` : '∞') : '--';
    const status = a ? a.status : 'Pending';
    return `
      <tr>
        <td><strong>Task ${t.task_id}</strong></td>
        <td>UAV ${t.uav_id}</td>
        <td>${escapeHtml(t.task_type)}</td>
        <td>${renderPriorityBadge(t.priority)}</td>
        <td class="mono">${t.deadline.toFixed(1)}s</td>
        <td><span class="location-tag">${escapeHtml(loc)}</span></td>
        <td class="mono">${delayStr}</td>
        <td>${renderStatusBadge(status)}</td>
      </tr>
    `;
  }).join('');
}

function setUtilBar(pctId, barId, val) {
  const clamped = Math.max(0, Math.min(100, Number(val) || 0));
  document.getElementById(pctId).textContent = `${clamped.toFixed(1)}%`;
  document.getElementById(barId).style.width = `${clamped}%`;
}

// ==========================================
// View 2: UAV & Infrastructure
// ==========================================
function renderInfrastructureView() {
  // UAV editable rows
  const uavsBody = document.getElementById('infraUavsBody');
  if (!state.uavs.length) {
    uavsBody.innerHTML = '<tr><td colspan="5" class="empty-state">No UAVs configured.</td></tr>';
  } else {
    uavsBody.innerHTML = state.uavs.map(u => `
      <tr data-uav-id="${u.uav_id}">
        <td><strong>UAV ${u.uav_id}</strong></td>
        <td><input type="number" step="0.1" min="0.2" max="50" value="${u.cpu_capacity}" class="form-input form-input-sm uav-cpu-input"></td>
        <td><input type="number" step="1" min="1" max="100" value="${u.battery}" class="form-input form-input-sm uav-bat-input"></td>
        <td><input type="number" step="1" min="1" max="1000" value="${u.bandwidth}" class="form-input form-input-sm uav-bw-input"></td>
        <td><input type="number" step="1" min="1" max="20" value="${u.max_tasks}" class="form-input form-input-sm uav-slots-input"></td>
      </tr>
    `).join('');
  }

  // Edge + Cloud servers table
  const serversBody = document.getElementById('infraServersBody');
  const serverRows = [
    ...state.edgeServers.map(e => ({ name: `Edge ${e.server_id}`, tier: 'Edge (MEC)', cpu: e.cpu_capacity, bw: e.bandwidth, max: e.max_tasks })),
    ...state.cloudServers.map(c => ({ name: `Cloud ${c.server_id}`, tier: 'Cloud Center', cpu: c.cpu_capacity, bw: c.bandwidth, max: c.max_tasks }))
  ];
  serversBody.innerHTML = serverRows.map(s => `
    <tr>
      <td><strong>${s.name}</strong></td>
      <td>${s.tier}</td>
      <td class="mono">${s.cpu.toFixed(1)}</td>
      <td class="mono">${s.bw.toFixed(0)} Mbps</td>
      <td class="mono">${s.max}</td>
    </tr>
  `).join('');

  // Network link latencies
  const linksBody = document.getElementById('infraLinksBody');
  const edges = state.network.edges || [];
  if (!edges.length) {
    linksBody.innerHTML = '<tr><td colspan="3" class="empty-state">No network links defined.</td></tr>';
  } else {
    linksBody.innerHTML = edges.map(edge => `
      <tr>
        <td>${escapeHtml(edge.source)}</td>
        <td>${escapeHtml(edge.target)}</td>
        <td class="mono text-cyan">${edge.latency.toFixed(2)} s</td>
      </tr>
    `).join('');
  }
}

function collectUavOverrides() {
  const overrides = [];
  document.querySelectorAll('#infraUavsBody tr[data-uav-id]').forEach(row => {
    const uavId = parseInt(row.getAttribute('data-uav-id'), 10);
    overrides.push({
      uav_id: uavId,
      cpu_capacity: parseFloat(row.querySelector('.uav-cpu-input').value) || 2.0,
      battery: parseFloat(row.querySelector('.uav-bat-input').value) || 80.0,
      bandwidth: parseFloat(row.querySelector('.uav-bw-input').value) || 10.0,
      max_tasks: parseInt(row.querySelector('.uav-slots-input').value, 10) || 5
    });
  });
  state.config.custom_uavs = overrides;
}

// ==========================================
// View 3: Task Management
// ==========================================
function renderTaskManagerView() {
  // Populate UAV dropdown in task editor
  const uavSelect = document.getElementById('taskOriginUav');
  const prevVal = uavSelect.value;
  uavSelect.innerHTML = state.uavs.map(u => `<option value="${u.uav_id}">UAV ${u.uav_id} (${u.cpu_capacity} GC/s)</option>`).join('');
  if (prevVal && state.uavs.some(u => String(u.uav_id) === String(prevVal))) {
    uavSelect.value = prevVal;
  }

  document.getElementById('taskManagerCountBadge').textContent = `${state.workload.length} Tasks`;
  const tbody = document.getElementById('taskManagerBody');

  if (!state.workload.length) {
    tbody.innerHTML = '<tr><td colspan="8" class="empty-state">No tasks in workload. Generate or add a task above.</td></tr>';
    return;
  }

  tbody.innerHTML = state.workload.map(t => `
    <tr>
      <td><strong>Task ${t.task_id}</strong></td>
      <td>UAV ${t.uav_id}</td>
      <td>${escapeHtml(t.task_type)}</td>
      <td class="mono">${Number(Number(t.size).toFixed(4))}</td>
      <td class="mono">${Number(t.cpu_required).toFixed(1)}</td>
      <td>${renderPriorityBadge(t.priority)}</td>
      <td class="mono">${Number(t.deadline).toFixed(1)}</td>
      <td>
        <div class="action-cell">
          <button type="button" class="btn btn-secondary btn-xs" onclick="startTaskEdit(${t.task_id})">Edit</button>
          <button type="button" class="btn btn-danger-ghost btn-xs" onclick="deleteTask(${t.task_id})">Delete</button>
        </div>
      </td>
    </tr>
  `).join('');
}

window.startTaskEdit = function (taskId) {
  const task = state.workload.find(t => t.task_id === taskId);
  if (!task) return;

  document.getElementById('editTaskId').value = String(task.task_id);
  document.getElementById('taskOriginUav').value = String(task.uav_id);
  const typeSelect = document.getElementById('taskTypeInput');
  if ([...typeSelect.options].some(o => o.value === task.task_type)) {
    typeSelect.value = task.task_type;
  }
  document.getElementById('taskPriorityInput').value = task.priority;
  document.getElementById('taskSizeInput').value = task.size;
  document.getElementById('taskCpuInput').value = task.cpu_required;
  document.getElementById('taskDeadlineInput').value = task.deadline;

  document.getElementById('taskEditorTitle').textContent = `Edit Task ${task.task_id}`;
  document.getElementById('btnSaveTask').textContent = 'Save Task Changes';
  document.getElementById('btnCancelTaskEdit').classList.remove('hidden');
};

function cancelTaskEdit() {
  document.getElementById('editTaskId').value = '';
  document.getElementById('taskEditorTitle').textContent = 'Add Custom Task';
  document.getElementById('btnSaveTask').textContent = 'Add Task to Workload';
  document.getElementById('btnCancelTaskEdit').classList.add('hidden');
}

async function saveTaskFromEditor() {
  const editIdRaw = document.getElementById('editTaskId').value;
  const uavId = parseInt(document.getElementById('taskOriginUav').value, 10) || 1;
  const taskType = document.getElementById('taskTypeInput').value;
  const priority = document.getElementById('taskPriorityInput').value;
  const sizeRaw = document.getElementById('taskSizeInput').value.trim();
  const size = Number(sizeRaw);
  if (!sizeRaw || !Number.isFinite(size) || size <= 0 || size < 1 || size > 5000) {
    showAlert('Data Size (MB) must be a valid positive number between 1 and 5000.', 'error');
    return;
  }
  const cpuReq = parseFloat(document.getElementById('taskCpuInput').value) || 1.0;
  const deadline = parseFloat(document.getElementById('taskDeadlineInput').value) || 5.0;

  if (editIdRaw) {
    const editId = parseInt(editIdRaw, 10);
    state.workload = state.workload.map(t => (
      t.task_id === editId
        ? { task_id: editId, uav_id: uavId, task_type: taskType, size, cpu_required: cpuReq, priority, deadline }
        : t
    ));
    showAlert(`Updated Task ${editId} and refreshed simulation results.`, 'info');
  } else {
    const nextId = state.workload.length ? Math.max(...state.workload.map(t => t.task_id)) + 1 : 1;
    state.workload = [
      ...state.workload,
      { task_id: nextId, uav_id: uavId, task_type: taskType, size, cpu_required: cpuReq, priority, deadline }
    ];
    showAlert(`Added Task ${nextId} to workload and refreshed simulation results.`, 'info');
  }

  state.isCustomWorkload = true;
  state.config.num_tasks = state.workload.length;
  document.getElementById('inputNumTasks').value = state.workload.length;
  cancelTaskEdit();
  renderTaskManagerView();
  invalidateResults();

  await refreshSimulationAll(state.activeAlgorithm);
}

window.deleteTask = async function (taskId) {
  if (state.workload.length <= 1) {
    showAlert('At least 1 task must remain in the workload.', 'warning');
    return;
  }
  state.workload = state.workload.filter(t => t.task_id !== taskId);
  state.isCustomWorkload = true;
  state.config.num_tasks = state.workload.length;
  document.getElementById('inputNumTasks').value = state.workload.length;
  cancelTaskEdit();
  renderTaskManagerView();
  invalidateResults();

  await refreshSimulationAll(state.activeAlgorithm);
  showAlert(`Removed Task ${taskId} from workload.`, 'info');
};

// ==========================================
// View 4: Algorithm Execution
// ==========================================
function clearExecutionView() {
  document.getElementById('optimalityBadge').textContent = 'Outdated';
  document.getElementById('optimalityBadge').className = 'badge badge-warning';
  document.getElementById('metricTotalDelay').textContent = '-- s';
  document.getElementById('metricMeanDelay').textContent = 'Mean: -- s';
  document.getElementById('metricTasksSummary').textContent = '-- / --';
  document.getElementById('metricOnTime').textContent = 'Total Tasks: --';
  document.getElementById('metricDeadlineMisses').textContent = '-- / --';
  document.getElementById('metricOnTimeRate').textContent = 'On-Time Rate: --%';
  document.getElementById('metricServerUtil').textContent = 'E: --% | C: --%';
  document.getElementById('metricUavUtil').textContent = 'UAV CPU: --%';
  document.getElementById('metricExecTime').textContent = '-- ms';
  document.getElementById('metricStates').textContent = '--';
  document.getElementById('metricEnergy').textContent = '-- J';
  document.getElementById('allocationCountBadge').textContent = '0 Tasks';
  document.getElementById('allocationTableBody').innerHTML =
    '<tr><td colspan="12" class="empty-state">Configuration or workload changed. Execute Greedy or Dynamic Programming to refresh.</td></tr>';
}

function renderExecutionView(data) {
  const m = data.metrics;
  const allocations = data.allocations || [];

  document.getElementById('activeAlgorithmTitle').textContent = data.algorithm;

  const badge = document.getElementById('optimalityBadge');
  if (m.is_optimal) {
    badge.textContent = 'Dynamic Programming';
    badge.className = 'badge badge-indigo';
  } else {
    badge.textContent = 'Greedy';
    badge.className = 'badge badge-info';
  }

  document.getElementById('metricTotalDelay').textContent = m.total_delay !== null ? `${m.total_delay.toFixed(2)} s` : '--';
  document.getElementById('metricMeanDelay').textContent = m.mean_delay !== null ? `Mean: ${m.mean_delay.toFixed(2)} s` : 'Mean: --';

  const totalTasks = m.tasks_completed + m.tasks_unallocated;
  const onTimeRate = totalTasks > 0 ? Math.round((m.on_time_tasks / totalTasks) * 100) : 0;

  document.getElementById('metricTasksSummary').textContent = `${m.tasks_completed} / ${m.tasks_unallocated}`;
  document.getElementById('metricOnTime').textContent = `Total Tasks: ${totalTasks}`;

  document.getElementById('metricDeadlineMisses').textContent = `${m.on_time_tasks} / ${m.deadline_misses}`;
  document.getElementById('metricOnTimeRate').textContent = `On-Time Rate: ${onTimeRate}%`;

  document.getElementById('metricServerUtil').textContent = `E: ${m.edge_cpu_utilization}% | C: ${m.cloud_cpu_utilization}%`;
  document.getElementById('metricUavUtil').textContent = `UAV CPU: ${m.uav_cpu_utilization}%`;

  document.getElementById('metricExecTime').textContent = `${m.execution_time_ms} ms`;
  document.getElementById('metricStates').textContent = m.dp_states_evaluated ? `DP States: ${m.dp_states_evaluated}` : 'Evaluated in 1-pass';
  document.getElementById('metricEnergy').textContent = `${(m.total_energy || 0).toFixed(2)} J`;

  document.getElementById('allocationCountBadge').textContent = `${allocations.length} Tasks`;
  const tbody = document.getElementById('allocationTableBody');

  if (!allocations.length) {
    tbody.innerHTML = '<tr><td colspan="12" class="empty-state">No allocations returned.</td></tr>';
    return;
  }

  tbody.innerHTML = allocations.map(item => {
    const delayStr = item.delay !== null && item.delay !== Infinity ? `${item.delay.toFixed(2)}s` : '∞ (Drop)';
    const routeStr = item.path && item.path.length ? item.path.join(' → ') : '—';
    return `
      <tr>
        <td><strong>Task ${item.task_id}</strong></td>
        <td>UAV ${item.uav_id}</td>
        <td>${escapeHtml(item.task_type)}</td>
        <td>${renderPriorityBadge(item.priority || 'Medium')}</td>
        <td><span class="location-tag">${escapeHtml(item.location)}</span></td>
        <td class="mono">${escapeHtml(routeStr)}</td>
        <td class="mono">${item.transmission_delay.toFixed(2)}s</td>
        <td class="mono">${item.network_latency.toFixed(2)}s</td>
        <td class="mono">${item.processing_delay.toFixed(2)}s</td>
        <td class="mono"><strong>${delayStr}</strong></td>
        <td class="mono">${item.deadline.toFixed(1)}s</td>
        <td>${renderStatusBadge(item.status)}</td>
      </tr>
    `;
  }).join('');
}

// ==========================================
// View 5: Performance Comparison
// ==========================================
function clearComparisonView() {
  document.getElementById('dpUnsupportedNotice').classList.add('hidden');
  document.getElementById('comparisonSummaryBody').innerHTML =
    '<tr><td colspan="8" class="empty-state">Workload or infrastructure changed. Click "Run Side-by-Side Comparison" to refresh.</td></tr>';
  document.getElementById('verGreedyDelay').textContent = '-- s';
  document.getElementById('verDpDelay').textContent = '-- s';
  document.getElementById('verOptimalityGap').textContent = '--';
  document.getElementById('verDpStates').textContent = '--';
  const verBadge = document.getElementById('verStatusBadge');
  verBadge.textContent = 'Outdated';
  verBadge.className = 'badge badge-warning';
}

function renderComparisonView(compData) {
  const results = compData.results || {};
  const workload = compData.workload || [];
  document.getElementById('compWorkloadSummary').textContent =
    `${workload.length} tasks • ${state.uavs.length} UAVs • Edge ${state.config.edge_cpu_capacity} GC/s • Cloud ${state.config.cloud_cpu_capacity} GC/s`;

  const dpNotice = document.getElementById('dpUnsupportedNotice');
  if (results.dp && results.dp.status === 'unsupported') {
    dpNotice.textContent = `Dynamic Programming skipped: ${results.dp.reason}`;
    dpNotice.classList.remove('hidden');
  } else {
    dpNotice.classList.add('hidden');
  }

  const keys = ['greedy', 'dp'];
  const summaryBody = document.getElementById('comparisonSummaryBody');

  summaryBody.innerHTML = keys.map(k => {
    const res = results[k];
    if (!res) return '';
    const label = k === 'dp' ? 'Dynamic Programming' : 'Greedy';

    if (res.status === 'unsupported') {
      return `
        <tr>
          <td><strong>${label}</strong></td>
          <td colspan="7" class="text-warning">${escapeHtml(res.metrics.status || 'Unsupported')}</td>
        </tr>
      `;
    }

    const m = res.metrics;
    const imp = m.delay_improvement_pct !== null && m.delay_improvement_pct !== undefined
      ? `${m.delay_improvement_pct > 0 ? '+' : ''}${m.delay_improvement_pct.toFixed(2)}%`
      : '—';

    return `
      <tr>
        <td><strong>${label}</strong></td>
        <td class="mono text-cyan">${m.total_delay.toFixed(2)} s</td>
        <td class="mono">${imp}</td>
        <td class="mono">${(m.total_energy || 0).toFixed(2)} J</td>
        <td class="mono">${m.execution_time_ms} ms</td>
        <td class="mono">${m.tasks_completed} / ${m.tasks_unallocated}</td>
        <td class="mono">${m.on_time_tasks} / ${m.deadline_misses}</td>
        <td class="mono">${m.edge_cpu_utilization}% / ${m.cloud_cpu_utilization}% / ${m.uav_cpu_utilization}%</td>
      </tr>
    `;
  }).join('');

  renderVerificationCard(results);

  const labels = [];
  const delayData = [];
  const energyData = [];
  const runtimeData = [];
  const edgeUtil = [];
  const cloudUtil = [];
  const uavUtil = [];

  keys.forEach(k => {
    const res = results[k];
    if (!res) return;
    labels.push(k === 'dp' ? 'Dynamic Programming' : 'Greedy');
    if (res.status === 'unsupported') {
      delayData.push(0);
      energyData.push(0);
      runtimeData.push(0);
      edgeUtil.push(0);
      cloudUtil.push(0);
      uavUtil.push(0);
    } else {
      const m = res.metrics;
      delayData.push(m.total_delay || 0);
      energyData.push(m.total_energy || 0);
      runtimeData.push(m.execution_time_ms || 0);
      edgeUtil.push(m.edge_cpu_utilization || 0);
      cloudUtil.push(m.cloud_cpu_utilization || 0);
      uavUtil.push(m.uav_cpu_utilization || 0);
    }
  });

  updateChart('chartDelay', {
    type: 'bar',
    data: {
      labels,
      datasets: [{
        label: 'Total Completion Delay (s)',
        data: delayData,
        backgroundColor: ['#00d2ff', '#6366f1'],
        borderRadius: 5
      }]
    },
    options: getChartOptions('Seconds (s)')
  });

  updateChart('chartEnergy', {
    type: 'bar',
    data: {
      labels,
      datasets: [{
        label: 'UAV Energy Consumed (J)',
        data: energyData,
        backgroundColor: ['#f59e0b', '#38bdf8'],
        borderRadius: 5
      }]
    },
    options: getChartOptions('Joules (J)')
  });

  updateChart('chartRuntime', {
    type: 'bar',
    data: {
      labels,
      datasets: [{
        label: 'Execution Time (ms)',
        data: runtimeData,
        backgroundColor: ['#10b981', '#818cf8'],
        borderRadius: 5
      }]
    },
    options: getChartOptions('Milliseconds (ms)')
  });

  updateChart('chartUtilization', {
    type: 'bar',
    data: {
      labels,
      datasets: [
        { label: 'Edge CPU %', data: edgeUtil, backgroundColor: '#10b981', borderRadius: 4 },
        { label: 'Cloud CPU %', data: cloudUtil, backgroundColor: '#6366f1', borderRadius: 4 },
        { label: 'UAV CPU %', data: uavUtil, backgroundColor: '#00d2ff', borderRadius: 4 }
      ]
    },
    options: getChartOptions('Utilization (%)')
  });
}

function renderVerificationCard(results) {
  const greedy = results.greedy;
  const dp = results.dp;

  const greedyDelayEl = document.getElementById('verGreedyDelay');
  const dpDelayEl = document.getElementById('verDpDelay');
  const gapEl = document.getElementById('verOptimalityGap');
  const statesEl = document.getElementById('verDpStates');
  const statusBadge = document.getElementById('verStatusBadge');

  if (!greedy || !greedy.metrics) {
    greedyDelayEl.textContent = '-- s';
    dpDelayEl.textContent = '-- s';
    gapEl.textContent = '--';
    statesEl.textContent = '--';
    statusBadge.textContent = 'Not Verified';
    statusBadge.className = 'badge badge-neutral';
    return;
  }

  const gDelay = greedy.metrics.total_delay;
  greedyDelayEl.textContent = `${gDelay.toFixed(4)} s`;

  if (!dp || dp.status === 'unsupported' || !dp.metrics || dp.metrics.total_delay === null) {
    dpDelayEl.textContent = '-- s';
    gapEl.textContent = '--';
    statesEl.textContent = '--';
    statusBadge.textContent = 'Not Verified (DP Limit Exceeded)';
    statusBadge.className = 'badge badge-warning';
    return;
  }

  const dDelay = dp.metrics.total_delay;
  const gap = gDelay - dDelay;
  const states = dp.metrics.dp_states_evaluated;
  const gCompleted = greedy.metrics.tasks_completed;
  const dCompleted = dp.metrics.tasks_completed;

  dpDelayEl.textContent = `${dDelay.toFixed(4)} s`;
  statesEl.textContent = states !== undefined && states !== null ? `${states}` : '--';

  if (dCompleted > gCompleted) {
    gapEl.textContent = `+${dCompleted - gCompleted} task(s)`;
    statusBadge.textContent = 'Verified (DP Admitted More Tasks)';
    statusBadge.className = 'badge badge-success';
  } else if (dCompleted < gCompleted) {
    gapEl.textContent = `${dCompleted - gCompleted} task(s)`;
    statusBadge.textContent = 'Discretization Gap (Reduce Δ)';
    statusBadge.className = 'badge badge-warning';
  } else if (gap > 1e-4) {
    const pct = gDelay > 0 ? ((gap / gDelay) * 100).toFixed(2) : '0.00';
    gapEl.textContent = `${gap.toFixed(4)} s (${pct}%)`;
    statusBadge.textContent = 'Verified (DP Lower Delay)';
    statusBadge.className = 'badge badge-success';
  } else if (Math.abs(gap) <= 1e-4) {
    gapEl.textContent = '0.0000 s (0.00%)';
    statusBadge.textContent = 'Verified (Greedy Matched DP)';
    statusBadge.className = 'badge badge-info';
  } else {
    gapEl.textContent = `${gap.toFixed(4)} s`;
    statusBadge.textContent = 'Discretization Gap (Reduce Δ)';
    statusBadge.className = 'badge badge-warning';
  }
}

function getChartOptions(yTitle) {
  return {
    responsive: true,
    maintainAspectRatio: false,
    animation: false,
    plugins: {
      legend: {
        labels: { color: '#94a3b8', font: { family: 'Inter', size: 11 } }
      }
    },
    scales: {
      x: {
        ticks: { color: '#cbd5e1', font: { family: 'Inter', size: 11 } },
        grid: { color: 'rgba(255, 255, 255, 0.04)' }
      },
      y: {
        beginAtZero: true,
        title: { display: true, text: yTitle, color: '#94a3b8', font: { size: 11 } },
        ticks: { color: '#94a3b8', font: { family: 'JetBrains Mono', size: 10 } },
        grid: { color: 'rgba(255, 255, 255, 0.05)' }
      }
    }
  };
}

function updateChart(canvasId, config) {
  if (state.charts[canvasId]) {
    state.charts[canvasId].destroy();
  }
  const canvas = document.getElementById(canvasId);
  if (!canvas) return;
  state.charts[canvasId] = new Chart(canvas, config);
}

// ==========================================
// View 6: Network Visualization
// ==========================================
function renderNetworkFilters() {
  const select = document.getElementById('netSourceFilter');
  if (!select) return;
  const current = select.value;
  const options = ['<option value="all">All UAV Sources</option>']
    .concat(state.uavs.map(u => `<option value="UAV ${u.uav_id}">Source: UAV ${u.uav_id}</option>`));
  select.innerHTML = options.join('');
  if ([...select.options].some(o => o.value === current)) {
    select.value = current;
  }
}

function renderDijkstraTable() {
  const tbody = document.getElementById('dijkstraTableBody');
  if (!tbody) return;
  const filterVal = document.getElementById('netSourceFilter')?.value || 'all';
  const routes = (state.network.dijkstra_routes || []).filter(
    r => filterVal === 'all' || r.source === filterVal
  );

  if (!routes.length) {
    tbody.innerHTML = '<tr><td colspan="5" class="empty-state">No Dijkstra routes computed.</td></tr>';
    return;
  }

  tbody.innerHTML = routes.map(r => {
    const reachable = r.latency !== null;
    const pathStr = r.path && r.path.length ? r.path.join(' → ') : 'Unreachable';
    return `
      <tr>
        <td><strong>${escapeHtml(r.source)}</strong></td>
        <td>${escapeHtml(r.target)}</td>
        <td class="mono">${escapeHtml(pathStr)}</td>
        <td class="mono text-cyan">${reachable ? `${r.latency.toFixed(2)} s` : '∞'}</td>
        <td><span class="status-badge ${reachable ? 'status-on-time' : 'status-infeasible'}">${reachable ? 'Reachable' : 'Unreachable'}</span></td>
      </tr>
    `;
  }).join('');
}

function drawNetwork() {
  const canvas = document.getElementById('networkCanvas');
  if (!canvas) return;
  const ctx = canvas.getContext('2d');
  const rect = canvas.getBoundingClientRect();
  if (!rect.width) return;

  const dpr = window.devicePixelRatio || 1;
  const w = rect.width;
  const h = 400;
  canvas.width = w * dpr;
  canvas.height = h * dpr;
  ctx.scale(dpr, dpr);
  ctx.clearRect(0, 0, w, h);

  const nodes = state.network.nodes || [];
  const edges = state.network.edges || [];
  const uavNodes = nodes.filter(n => n.type === 'uav');
  const edgeNodes = nodes.filter(n => n.type === 'edge');
  const cloudNodes = nodes.filter(n => n.type === 'cloud');

  const positions = {};
  const leftX = Math.max(85, w * 0.14);
  const midX = w * 0.5;
  const rightX = Math.min(w - 85, w * 0.86);

  uavNodes.forEach((n, i) => {
    positions[n.id] = { x: leftX, y: (h / (uavNodes.length + 1)) * (i + 1) };
  });
  edgeNodes.forEach((n, i) => {
    positions[n.id] = { x: midX, y: (h / (edgeNodes.length + 1)) * (i + 1) };
  });
  cloudNodes.forEach((n, i) => {
    positions[n.id] = { x: rightX, y: (h / (cloudNodes.length + 1)) * (i + 1) };
  });
  state.canvasNodePositions = positions;

  // Determine highlighted edges from filter & overlay mode
  const filterVal = document.getElementById('netSourceFilter')?.value || 'all';
  const overlayMode = document.getElementById('netOverlayMode')?.value || 'active';
  const highlightedEdges = new Set();

  if (overlayMode === 'dijkstra') {
    (state.network.dijkstra_routes || []).forEach(r => {
      if (filterVal !== 'all' && r.source !== filterVal) return;
      const p = r.path || [];
      for (let i = 0; i < p.length - 1; i++) {
        highlightedEdges.add(`${p[i]}->${p[i + 1]}`);
      }
    });
  } else {
    const allocs = state.activeResult?.allocations || [];
    allocs.forEach(a => {
      const p = a.path || [];
      if (filterVal !== 'all' && p[0] !== filterVal) return;
      for (let i = 0; i < p.length - 1; i++) {
        highlightedEdges.add(`${p[i]}->${p[i + 1]}`);
      }
    });
  }

  // Draw edges
  edges.forEach(edge => {
    const p1 = positions[edge.source];
    const p2 = positions[edge.target];
    if (!p1 || !p2) return;

    const isHighlighted = highlightedEdges.has(`${edge.source}->${edge.target}`);
    ctx.beginPath();
    ctx.moveTo(p1.x, p1.y);
    ctx.lineTo(p2.x, p2.y);
    ctx.strokeStyle = isHighlighted ? '#00d2ff' : '#1e3359';
    ctx.lineWidth = isHighlighted ? 2.4 : 1.4;
    if (!isHighlighted) ctx.setLineDash([5, 4]);
    ctx.stroke();
    ctx.setLineDash([]);

    // Latency label
    const mx = (p1.x + p2.x) / 2;
    const my = (p1.y + p2.y) / 2;
    ctx.fillStyle = isHighlighted ? '#bae6fd' : '#64748b';
    ctx.font = '11px "JetBrains Mono"';
    ctx.textAlign = 'center';
    ctx.fillText(`${edge.latency.toFixed(1)}s`, mx, my - 7);
  });

  // Draw nodes
  nodes.forEach(node => {
    const pos = positions[node.id];
    if (!pos) return;

    const isSelected = state.selectedNodeId === node.id;
    let color = '#38bdf8';
    let radius = 20;
    let subLabel = `${node.cpu} GC/s`;

    if (node.type === 'edge') {
      color = '#10b981';
      radius = 23;
    } else if (node.type === 'cloud') {
      color = '#6366f1';
      radius = 25;
    } else {
      subLabel = `${node.cpu} GC/s • ${node.battery}%`;
    }

    if (isSelected) {
      ctx.beginPath();
      ctx.arc(pos.x, pos.y, radius + 7, 0, Math.PI * 2);
      ctx.strokeStyle = '#00d2ff';
      ctx.lineWidth = 2;
      ctx.stroke();
    }

    ctx.beginPath();
    ctx.arc(pos.x, pos.y, radius, 0, Math.PI * 2);
    ctx.fillStyle = '#0b1322';
    ctx.fill();
    ctx.strokeStyle = color;
    ctx.lineWidth = 2.5;
    ctx.stroke();

    ctx.fillStyle = color;
    ctx.font = '600 11px "Inter"';
    ctx.textAlign = 'center';
    ctx.textBaseline = 'middle';
    const shortTag = node.type === 'uav' ? 'UAV' : (node.type === 'edge' ? 'MEC' : 'CLD');
    ctx.fillText(shortTag, pos.x, pos.y);

    ctx.fillStyle = '#f1f5f9';
    ctx.font = '600 12px "Inter"';
    ctx.fillText(node.label, pos.x, pos.y + radius + 15);

    ctx.fillStyle = '#94a3b8';
    ctx.font = '10px "JetBrains Mono"';
    ctx.fillText(subLabel, pos.x, pos.y + radius + 29);
  });
}

function onCanvasClick(e) {
  const canvas = document.getElementById('networkCanvas');
  const rect = canvas.getBoundingClientRect();
  const x = e.clientX - rect.left;
  const y = e.clientY - rect.top;

  let clickedNode = null;
  for (const node of state.network.nodes || []) {
    const pos = state.canvasNodePositions[node.id];
    if (!pos) continue;
    const dist = Math.hypot(x - pos.x, y - pos.y);
    if (dist <= 28) {
      clickedNode = node;
      break;
    }
  }

  const inspector = document.getElementById('selectedNodeInspector');
  if (!clickedNode) {
    state.selectedNodeId = null;
    inspector.textContent = 'Click a node in the topology to inspect its capacity and Dijkstra routes.';
    drawNetwork();
    return;
  }

  state.selectedNodeId = clickedNode.id;
  if (clickedNode.type === 'uav') {
    const routes = (state.network.dijkstra_routes || [])
      .filter(r => r.source === clickedNode.id && r.latency !== null)
      .map(r => `${r.target}: ${r.latency.toFixed(2)}s`)
      .join(' | ');
    inspector.textContent = `${clickedNode.id} — CPU ${clickedNode.cpu} GC/s, Bat ${clickedNode.battery}%, BW ${clickedNode.bandwidth} Mbps | Routes: ${routes || 'None'}`;
  } else {
    inspector.textContent = `${clickedNode.id} — CPU ${clickedNode.cpu} GC/s, BW ${clickedNode.bandwidth} Mbps, Max Slots ${clickedNode.max_tasks}`;
  }
  drawNetwork();
}

// ==========================================
// Helpers
// ==========================================
function renderPriorityBadge(priority) {
  const val = String(priority || 'Medium');
  return `<span class="priority-badge priority-${val.toLowerCase()}">${escapeHtml(val)}</span>`;
}

function renderStatusBadge(status) {
  let cls = 'status-on-time';
  if (status === 'Missed Deadline') cls = 'status-missed';
  else if (status === 'Infeasible' || status === 'Pending') cls = 'status-infeasible';
  return `<span class="status-badge ${cls}">${escapeHtml(status)}</span>`;
}

function escapeHtml(str) {
  return String(str)
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;');
}

function showAlert(message, type = 'error') {
  const banner = document.getElementById('alertBanner');
  const icon = document.getElementById('alertIcon');
  const msg = document.getElementById('alertMessage');

  banner.classList.remove('hidden', 'info-style', 'warning-style');
  if (type === 'info') {
    banner.classList.add('info-style');
    icon.textContent = 'ℹ️';
  } else if (type === 'warning') {
    banner.classList.add('warning-style');
    icon.textContent = '⚠️';
  } else {
    icon.textContent = '❌';
  }
  msg.textContent = message;
}

function hideAlert() {
  document.getElementById('alertBanner').classList.add('hidden');
}

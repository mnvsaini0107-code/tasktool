'use strict';

/* ── WebSocket ─────────────────────────────────────────── */
const socket   = io();
const wsBadge  = document.getElementById('ws-status');

socket.on('connect',    () => { socket.emit('join'); });
socket.on('connected',  () => {
  wsBadge.textContent = '● Live';
  wsBadge.className   = 'ws-badge ws-connected';
});
socket.on('disconnect', () => {
  wsBadge.textContent = '● Offline';
  wsBadge.className   = 'ws-badge ws-error';
});

socket.on('task_added',   task  => { prependTask(task);        refreshAnalytics(); showToast('✅ New task added!'); });
socket.on('task_updated', task  => { replaceTask(task);        refreshAnalytics(); showToast('✏️ Task updated'); });
socket.on('task_deleted', data  => { removeTaskEl(data.id);   refreshAnalytics(); showToast('🗑️ Task deleted'); });

/* ── Helpers ───────────────────────────────────────────── */
function showToast(msg, duration = 2800) {
  const el = document.getElementById('toast');
  el.textContent = msg;
  el.classList.remove('hidden');
  clearTimeout(el._timer);
  el._timer = setTimeout(() => el.classList.add('hidden'), duration);
}

function priorityIcon(p) {
  return p === 'high' ? '🔴' : p === 'medium' ? '🟡' : '🟢';
}

function statusLabel(s) {
  return s === 'in_progress' ? 'In Progress' : s.charAt(0).toUpperCase() + s.slice(1);
}

/* ── Render a task card ────────────────────────────────── */
function buildCard(task) {
  const div = document.createElement('div');
  div.className = `task-card priority-${task.priority}`;
  div.id = `task-${task.id}`;
  div.innerHTML = `
    <div class="task-body">
      <div class="task-title">${escHtml(task.title)}</div>
      ${task.description ? `<div class="task-desc">${escHtml(task.description)}</div>` : ''}
      <div class="task-meta">
        <span class="badge badge-status-${task.status}">${statusLabel(task.status)}</span>
        <span class="badge badge-priority-${task.priority}">${priorityIcon(task.priority)} ${task.priority}</span>
        <span class="task-date">${task.created_at}</span>
      </div>
    </div>
    <div class="task-actions">
      <button class="btn-icon" title="Edit"   onclick="handleEditClick(${task.id})">✏️</button>
      <button class="btn-icon" title="Delete" onclick="deleteTask(${task.id})">🗑️</button>
    </div>
  `;
  // Store task data for editing
  div._taskData = task;
  return div;
}

function handleEditClick(id) {
  const el = document.getElementById(`task-${id}`);
  if (el && el._taskData) {
    openEdit(id, el._taskData);
  }
}

function escHtml(str) {
  return String(str).replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;');
}

function prependTask(task) {
  const list = document.getElementById('task-list');
  const empty = list.querySelector('.empty-state');
  if (empty) empty.remove();
  list.prepend(buildCard(task));
}

function replaceTask(task) {
  const old = document.getElementById(`task-${task.id}`);
  if (old) old.replaceWith(buildCard(task));
}

function removeTaskEl(id) {
  const el = document.getElementById(`task-${id}`);
  if (el) el.remove();
  if (!document.getElementById('task-list').children.length) {
    document.getElementById('task-list').innerHTML = '<div class="empty-state">No tasks yet. Add one!</div>';
  }
}

/* ── Load tasks ────────────────────────────────────────── */
async function loadTasks() {
  const status   = document.getElementById('filter-status').value;
  const priority = document.getElementById('filter-priority').value;
  let   url      = '/api/tasks?';
  if (status)   url += `status=${status}&`;
  if (priority) url += `priority=${priority}&`;

  const res  = await fetch(url);
  const data = await res.json();
  const list = document.getElementById('task-list');
  list.innerHTML = '';

  if (!data.tasks || !data.tasks.length) {
    list.innerHTML = '<div class="empty-state">No tasks yet. Add one!</div>';
    return;
  }
  data.tasks.forEach(t => list.appendChild(buildCard(t)));
}

/* ── Analytics ─────────────────────────────────────────── */
async function refreshAnalytics() {
  const res  = await fetch('/api/analytics');
  const d    = await res.json();
  document.getElementById('s-total').textContent     = d.total;
  document.getElementById('s-completed').textContent = d.completed;
  document.getElementById('s-pending').textContent   = d.pending;
  document.getElementById('s-inprog').textContent    = d.in_progress;
  document.getElementById('s-pct').textContent       = d.completion_pct + '%';
  document.getElementById('progress-fill').style.width = d.completion_pct + '%';
}

/* ── Add task ──────────────────────────────────────────── */
document.getElementById('add-task-btn').addEventListener('click', async () => {
  const title    = document.getElementById('t-title').value.trim();
  const desc     = document.getElementById('t-desc').value.trim();
  const priority = document.getElementById('t-priority').value;
  const status   = document.getElementById('t-status').value;

  if (!title) { showToast('⚠️ Title is required'); return; }

  const res = await fetch('/api/tasks', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ title, description: desc, priority, status }),
  });

  if (res.ok) {
    document.getElementById('t-title').value = '';
    document.getElementById('t-desc').value  = '';
    document.getElementById('t-priority').value = 'medium';
    document.getElementById('t-status').value   = 'pending';
    // socket event will update the list
  } else {
    const d = await res.json();
    showToast('❌ ' + (d.error || 'Failed to add task'));
  }
});

/* ── Delete task ───────────────────────────────────────── */
async function deleteTask(id) {
  if (!confirm('Delete this task?')) return;
  const res = await fetch(`/api/tasks/${id}`, { method: 'DELETE' });
  if (!res.ok) { const d = await res.json(); showToast('❌ ' + d.error); }
  // socket event handles DOM update
}

/* ── Edit modal ────────────────────────────────────────── */
function openEdit(id, task) {
  document.getElementById('edit-id').value          = id;
  document.getElementById('edit-title').value       = task.title;
  document.getElementById('edit-desc').value        = task.description || '';
  document.getElementById('edit-priority').value    = task.priority;
  document.getElementById('edit-status').value      = task.status;
  document.getElementById('edit-modal').classList.remove('hidden');
}

document.getElementById('cancel-edit').addEventListener('click', () => {
  document.getElementById('edit-modal').classList.add('hidden');
});

document.getElementById('save-edit').addEventListener('click', async () => {
  const id       = document.getElementById('edit-id').value;
  const title    = document.getElementById('edit-title').value.trim();
  const desc     = document.getElementById('edit-desc').value.trim();
  const priority = document.getElementById('edit-priority').value;
  const status   = document.getElementById('edit-status').value;

  const res = await fetch(`/api/tasks/${id}`, {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ title, description: desc, priority, status }),
  });

  document.getElementById('edit-modal').classList.add('hidden');
  if (!res.ok) { const d = await res.json(); showToast('❌ ' + d.error); }
});

/* ── Filters ───────────────────────────────────────────── */
document.getElementById('filter-status').addEventListener('change',   loadTasks);
document.getElementById('filter-priority').addEventListener('change', loadTasks);

/* ── Logout ────────────────────────────────────────────── */
document.getElementById('logout-btn').addEventListener('click', async () => {
  await fetch('/api/logout', { method: 'POST' });
  window.location.href = '/login';
});

/* ── Init ──────────────────────────────────────────────── */
loadTasks();
refreshAnalytics();

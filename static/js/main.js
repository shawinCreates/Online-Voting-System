// iVote - Main JavaScript
const API_BASE = '/api';

function getToken() { return localStorage.getItem('ivote_token'); }
function setToken(t) { localStorage.setItem('ivote_token', t); }
function removeToken() { localStorage.removeItem('ivote_token'); }
function getUser() { try { return JSON.parse(localStorage.getItem('ivote_user') || 'null'); } catch { return null; } }
function setUser(u) { localStorage.setItem('ivote_user', JSON.stringify(u)); }
function removeUser() { localStorage.removeItem('ivote_user'); }

function showAlert(msg, type = 'info', container = null) {
    const icons = { success: '✓', danger: '✕', warning: '⚠', info: 'ℹ' };
    const div = document.createElement('div');
    div.className = `alert alert-${type}`;
    div.innerHTML = `<span>${icons[type] || 'ℹ'}</span> <span>${msg}</span>`;
    const c = container || document.querySelector('.page-content') || document.querySelector('.auth-card') || document.body;
    c.insertBefore(div, c.firstChild);
    setTimeout(() => div.remove(), 5000);
}

function showSpinner() {
    if (document.getElementById('app-spinner')) return;
    const d = document.createElement('div');
    d.id = 'app-spinner';
    d.className = 'spinner-overlay';
    d.innerHTML = '<div class="spinner"></div>';
    document.body.appendChild(d);
}

function hideSpinner() {
    const s = document.getElementById('app-spinner');
    if (s) s.remove();
}

async function apiCall(endpoint, options = {}) {
    const token = getToken();
    const headers = {};
    if (!(options.body instanceof FormData)) {
        headers['Content-Type'] = 'application/json';
    }
    if (token) headers['Authorization'] = `Bearer ${token}`;
    try {
        const res = await fetch(`${API_BASE}${endpoint}`, { ...options, headers: { ...headers, ...options.headers } });
        if (res.status === 401) { logout(); return; }
        const data = res.headers.get('content-type')?.includes('json') ? await res.json() : await res.text();
        if (!res.ok) throw new Error((data && data.detail) || 'An error occurred');
        return data;
    } catch (e) {
        console.error('API Error:', e);
        throw e;
    }
}

async function login(email, password) {
    const formData = new FormData();
    formData.append('username', email);
    formData.append('password', password);
    const res = await fetch(`${API_BASE}/auth/login`, { method: 'POST', body: formData });
    if (!res.ok) { const e = await res.json(); throw new Error(e.detail || 'Login failed'); }
    const data = await res.json();
    setToken(data.access_token);
    const user = await apiCall('/auth/me');
    setUser(user);
    return data;
}

function logout() {
    removeToken();
    removeUser();
    window.location.href = '/';
}

async function register(formData) {
    const res = await fetch(`${API_BASE}/auth/register`, { method: 'POST', body: formData });
    if (!res.ok) { const e = await res.json(); throw new Error(e.detail || 'Registration failed'); }
    return await res.json();
}

// --- Student API ---
const api = {
    elections: { getAll: () => apiCall('/elections'), getActive: () => apiCall('/elections/active'), get: id => apiCall(`/elections/${id}`) },
    candidates: { forPosition: id => apiCall(`/positions/${id}/candidates`), get: id => apiCall(`/candidates/${id}`), myCandidacy: () => apiCall('/my-candidacy') },
    voting: { cast: ballot => apiCall('/vote', { method: 'POST', body: JSON.stringify(ballot) }), hasVoted: id => apiCall(`/elections/${id}/has-voted`), results: id => apiCall(`/elections/${id}/results`) },
    admin: {
        stats: () => apiCall('/admin/stats'),
        students: { pending: () => apiCall('/admin/students/pending'), all: () => apiCall('/admin/students/all'), verify: id => apiCall(`/admin/students/${id}/verify`, { method: 'POST' }), reject: (id, reason) => apiCall(`/admin/students/${id}/reject`, { method: 'POST', body: JSON.stringify({ reason }) }) },
        candidates: { pending: (eid) => apiCall(`/admin/candidates/pending${eid ? '?election_id='+eid : ''}`), all: (eid) => apiCall(`/admin/candidates/all${eid ? '?election_id='+eid : ''}`), approve: id => apiCall(`/admin/candidates/${id}/approve`, { method: 'POST' }), reject: (id, reason) => apiCall(`/admin/candidates/${id}/reject`, { method: 'POST', body: JSON.stringify({ reason }) }) },
        elections: { getAll: () => apiCall('/admin/elections'), create: data => apiCall('/admin/elections', { method: 'POST', body: JSON.stringify(data) }), updateStatus: (id, status) => apiCall(`/admin/elections/${id}/status`, { method: 'PUT', body: JSON.stringify({ status }) }), lockCandidates: id => apiCall(`/admin/elections/${id}/lock-candidates`, { method: 'POST' }), publishResults: id => apiCall(`/admin/elections/${id}/publish-results`, { method: 'POST' }), results: id => apiCall(`/admin/elections/${id}/results`) },
        auditLogs: (skip, limit) => apiCall(`/admin/audit-logs?skip=${skip||0}&limit=${limit||100}`)
    },
    notifications: { get: () => apiCall('/auth/notifications'), markRead: () => apiCall('/auth/notifications/read', { method: 'POST' }) }
};

// --- UI Utils ---
function formatDate(d) {
    if (!d) return '-';
    return new Date(d).toLocaleString('en-US', { year: 'numeric', month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' });
}

function formatDateShort(d) {
    if (!d) return '-';
    return new Date(d).toLocaleDateString('en-US', { month: 'short', day: 'numeric', year: 'numeric' });
}

function getTimeRemaining(end) {
    const diff = new Date(end) - new Date();
    if (diff <= 0) return 'Ended';
    const d = Math.floor(diff / 86400000), h = Math.floor((diff % 86400000) / 3600000), m = Math.floor((diff % 3600000) / 60000);
    if (d > 0) return `${d}d ${h}h remaining`;
    return `${h}h ${m}m remaining`;
}

function statusBadge(status) {
    const labels = { draft: 'Draft', nomination_open: 'Nominations Open', voting_open: 'Voting Open', closed: 'Closed', results_published: 'Results Published' };
    return `<span class="badge badge-${status}">${labels[status] || status}</span>`;
}

function approvalBadge(status) {
    const labels = { pending: 'Pending', approved: 'Approved', rejected: 'Rejected' };
    return `<span class="badge badge-${status}">${labels[status] || status}</span>`;
}

function initTabs() {
    document.querySelectorAll('.tab-btn').forEach(btn => {
        btn.addEventListener('click', () => {
            const target = btn.dataset.tab;
            document.querySelectorAll('.tab-btn').forEach(b => b.classList.remove('active'));
            document.querySelectorAll('.tab-content').forEach(c => c.classList.remove('active'));
            btn.classList.add('active');
            const tc = document.getElementById(target);
            if (tc) tc.classList.add('active');
        });
    });
}

function openModal(id) { const m = document.getElementById(id); if (m) m.classList.add('active'); }
function closeModal(id) { const m = document.getElementById(id); if (m) m.classList.remove('active'); }

document.addEventListener('click', e => {
    if (e.target.classList.contains('modal-overlay')) {
        e.target.classList.remove('active');
    }
    if (e.target.classList.contains('modal-close')) {
        e.target.closest('.modal-overlay').classList.remove('active');
    }
});

function initSidebar() {
    const user = getUser();
    if (!user) return;
    const nameEl = document.getElementById('sidebar-user-name');
    const roleEl = document.getElementById('sidebar-user-role');
    const avatarEl = document.getElementById('sidebar-avatar');
    if (nameEl) nameEl.textContent = user.full_name;
    if (roleEl) roleEl.textContent = user.role === 'election_head' ? 'Election Head' : 'Student';
    if (avatarEl) avatarEl.textContent = user.full_name?.[0]?.toUpperCase() || '?';
    // Mark active nav item
    const path = window.location.pathname;
    document.querySelectorAll('.nav-item').forEach(a => {
        a.classList.toggle('active', a.getAttribute('href') === path);
    });
}

async function loadNotifications() {
    try {
        const notifs = await api.notifications.get();
        const unread = notifs.filter(n => !n.is_read).length;
        const dot = document.getElementById('notif-dot');
        const count = document.getElementById('notif-count');
        if (dot) dot.style.display = unread > 0 ? 'block' : 'none';
        if (count) { count.style.display = unread > 0 ? 'block' : 'none'; count.textContent = unread > 0 ? (unread > 9 ? '9+' : unread) : ''; }
        const list = document.getElementById('notif-list');
        if (list) {
            if (notifs.length === 0) {
                list.innerHTML = '<div style="padding:20px;text-align:center;color:var(--gray-400);font-size:13px;">No notifications</div>';
            } else {
                list.innerHTML = notifs.slice(0, 8).map(n => `
                    <div style="padding:12px 16px;border-bottom:1px solid var(--gray-100);${!n.is_read ? 'background:rgba(192,57,43,0.03)' : ''}">
                        <div style="font-size:13px;font-weight:600;color:var(--navy)">${n.title}</div>
                        <div style="font-size:12px;color:var(--gray-400);margin-top:2px">${n.message}</div>
                        <div style="font-size:11px;color:var(--gray-400);margin-top:4px">${formatDate(n.created_at)}</div>
                    </div>`).join('');
            }
        }
    } catch (e) { console.error(e); }
}

function setupNotifBtn() {
    const btn = document.getElementById('notif-btn');
    const panel = document.getElementById('notif-panel');
    if (!btn || !panel) return;
    btn.addEventListener('click', async e => {
        e.stopPropagation();
        const isOpen = panel.style.display === 'block';
        panel.style.display = isOpen ? 'none' : 'block';
        if (!isOpen) {
            await loadNotifications();
            await api.notifications.markRead();
            const dot = document.getElementById('notif-dot');
            if (dot) dot.style.display = 'none';
        }
    });
    document.addEventListener('click', () => { panel.style.display = 'none'; });
    panel.addEventListener('click', e => e.stopPropagation());
}

window.iVote = { apiCall, login, logout, register, api, showAlert, showSpinner, hideSpinner, openModal, closeModal, formatDate, formatDateShort, getTimeRemaining, statusBadge, approvalBadge, initTabs, initSidebar, loadNotifications, setupNotifBtn, getUser, getToken };

document.addEventListener('DOMContentLoaded', () => {
    initSidebar();
    setupNotifBtn();
    if (document.querySelector('[data-page]')) loadNotifications();
});

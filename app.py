from flask import Flask, request, jsonify, session, render_template, redirect, url_for
from flask_socketio import SocketIO, emit
import psycopg2
import psycopg2.extras
from werkzeug.security import generate_password_hash, check_password_hash
import pandas as pd
import numpy as np
from datetime import datetime
from functools import wraps
import os

app = Flask(__name__)
app.secret_key = os.environ.get('SECRET_KEY', 'your-secret-key-change-in-production')
socketio = SocketIO(app, cors_allowed_origins="*")

# ─── Database Configuration ───────────────────────────────────────────────────

DB_CONFIG = {
    "host": os.environ.get('DB_HOST', 'localhost'),
    "database": os.environ.get('DB_NAME', 'task_manager'),
    "user": os.environ.get('DB_USER', 'postgres'),
    "password": os.environ.get('DB_PASSWORD', 'YOUR_PASSWORD'),
    "port": os.environ.get('DB_PORT', 5432),
    "connect_timeout": 5
}

def get_db():
    """Return a new database connection with RealDictCursor."""
    conn = psycopg2.connect(**DB_CONFIG)
    return conn

def init_db():
    """Create tables if they don't exist using PostgreSQL schema."""
    try:
        conn = get_db()
        cur = conn.cursor()
        cur.execute("""
            CREATE TABLE IF NOT EXISTS users (
                id        SERIAL PRIMARY KEY,
                username  VARCHAR(80)  UNIQUE NOT NULL,
                email     VARCHAR(120) UNIQUE NOT NULL,
                password  TEXT NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
        """)
        cur.execute("""
            CREATE TABLE IF NOT EXISTS tasks (
                id          SERIAL PRIMARY KEY,
                user_id     INTEGER REFERENCES users(id) ON DELETE CASCADE,
                title       VARCHAR(200) NOT NULL,
                description TEXT,
                priority    VARCHAR(20)  NOT NULL DEFAULT 'medium',
                status      VARCHAR(20)  NOT NULL DEFAULT 'pending',
                created_at  TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_at  TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                CHECK (priority IN ('low','medium','high')),
                CHECK (status IN ('pending','in_progress','completed'))
            );
        """)
        conn.commit()
        cur.close()
        conn.close()
        print("PostgreSQL Database initialized successfully.")
    except Exception as e:
        print(f"Error initializing database: {e}")

# ─── Auth Decorator ────────────────────────────────────────────────────────────

def login_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if 'user_id' not in session:
            if request.is_json:
                return jsonify({'error': 'Unauthorized'}), 401
            return redirect(url_for('login_page'))
        return f(*args, **kwargs)
    return decorated

# ─── Page Routes ───────────────────────────────────────────────────────────────

@app.route('/')
def index():
    if 'user_id' in session:
        return redirect(url_for('dashboard'))
    return redirect(url_for('login_page'))

@app.route('/login')
def login_page():
    return render_template('login.html')

@app.route('/register')
def register_page():
    return render_template('register.html')

@app.route('/dashboard')
@login_required
def dashboard():
    return render_template('dashboard.html', username=session.get('username'))

# ─── Auth API ──────────────────────────────────────────────────────────────────

@app.route('/api/register', methods=['POST'])
def register():
    data = request.get_json()
    username = data.get('username', '').strip()
    email    = data.get('email', '').strip()
    password = data.get('password', '')

    if not all([username, email, password]):
        return jsonify({'error': 'All fields are required'}), 400
    if len(password) < 6:
        return jsonify({'error': 'Password must be at least 6 characters'}), 400

    hashed = generate_password_hash(password)
    try:
        conn = get_db()
        cur  = conn.cursor()
        cur.execute(
            "INSERT INTO users (username, email, password) VALUES (%s, %s, %s) RETURNING id",
            (username, email, hashed)
        )
        user_id = cur.fetchone()[0]
        conn.commit()
        cur.close(); conn.close()
        session['user_id']  = user_id
        session['username'] = username
        return jsonify({'message': 'Registration successful', 'username': username}), 201
    except psycopg2.errors.UniqueViolation:
        return jsonify({'error': 'Username or email already exists'}), 409
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@app.route('/api/login', methods=['POST'])
def login():
    data     = request.get_json()
    username = data.get('username', '').strip()
    password = data.get('password', '')

    if not all([username, password]):
        return jsonify({'error': 'Username and password required'}), 400

    try:
        conn = get_db()
        cur  = conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
        cur.execute("SELECT * FROM users WHERE username = %s", (username,))
        user = cur.fetchone()
        cur.close(); conn.close()

        if user and check_password_hash(user['password'], password):
            session['user_id']  = user['id']
            session['username'] = user['username']
            return jsonify({'message': 'Login successful', 'username': user['username']})
        return jsonify({'error': 'Invalid credentials'}), 401
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@app.route('/api/logout', methods=['POST'])
def logout():
    session.clear()
    return jsonify({'message': 'Logged out successfully'})

# ─── Task API ──────────────────────────────────────────────────────────────────

@app.route('/api/tasks', methods=['GET'])
@login_required
def get_tasks():
    user_id  = session['user_id']
    status   = request.args.get('status')
    priority = request.args.get('priority')

    try:
        conn = get_db()
        cur  = conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)

        query  = "SELECT * FROM tasks WHERE user_id = %s"
        params = [user_id]
        if status:
            query += " AND status = %s"; params.append(status)
        if priority:
            query += " AND priority = %s"; params.append(priority)
        query += " ORDER BY created_at DESC"

        cur.execute(query, params)
        tasks = cur.fetchall()
        cur.close(); conn.close()

        # Convert datetimes to strings for JSON serializability
        result = []
        for t in tasks:
            row = dict(t)
            row['created_at'] = row['created_at'].strftime('%Y-%m-%d %H:%M:%S') if row['created_at'] else None
            row['updated_at'] = row['updated_at'].strftime('%Y-%m-%d %H:%M:%S') if row['updated_at'] else None
            result.append(row)

        return jsonify({'tasks': result})
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@app.route('/api/tasks', methods=['POST'])
@login_required
def add_task():
    data    = request.get_json()
    user_id = session['user_id']

    title       = data.get('title', '').strip()
    description = data.get('description', '').strip()
    priority    = data.get('priority', 'medium')
    status      = data.get('status', 'pending')

    if not title:
        return jsonify({'error': 'Title is required'}), 400
    if priority not in ('low', 'medium', 'high'):
        return jsonify({'error': 'Invalid priority'}), 400
    if status not in ('pending', 'in_progress', 'completed'):
        return jsonify({'error': 'Invalid status'}), 400

    try:
        conn = get_db()
        cur  = conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
        cur.execute(
            """INSERT INTO tasks (user_id, title, description, priority, status)
               VALUES (%s, %s, %s, %s, %s) RETURNING *""",
            (user_id, title, description, priority, status)
        )
        task = dict(cur.fetchone())
        conn.commit()
        cur.close(); conn.close()

        task['created_at'] = task['created_at'].strftime('%Y-%m-%d %H:%M:%S')
        task['updated_at'] = task['updated_at'].strftime('%Y-%m-%d %H:%M:%S')

        # Broadcast via WebSocket
        socketio.emit('task_added', task, room=f"user_{user_id}")
        return jsonify({'message': 'Task created', 'task': task}), 201
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@app.route('/api/tasks/<int:task_id>', methods=['PUT'])
@login_required
def update_task(task_id):
    data    = request.get_json()
    user_id = session['user_id']

    fields, params = [], []
    for field in ('title', 'description', 'priority', 'status'):
        if field in data:
            fields.append(f"{field} = %s")
            params.append(data[field])

    if not fields:
        return jsonify({'error': 'No fields to update'}), 400

    fields.append("updated_at = CURRENT_TIMESTAMP")
    params += [task_id, user_id]

    try:
        conn = get_db()
        cur  = conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
        cur.execute(
            f"UPDATE tasks SET {', '.join(fields)} WHERE id = %s AND user_id = %s RETURNING *",
            params
        )
        task = cur.fetchone()
        if not task:
            cur.close(); conn.close()
            return jsonify({'error': 'Task not found'}), 404

        task = dict(task)
        conn.commit()
        cur.close(); conn.close()

        task['created_at'] = task['created_at'].strftime('%Y-%m-%d %H:%M:%S')
        task['updated_at'] = task['updated_at'].strftime('%Y-%m-%d %H:%M:%S')

        socketio.emit('task_updated', task, room=f"user_{user_id}")
        return jsonify({'message': 'Task updated', 'task': task})
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@app.route('/api/tasks/<int:task_id>', methods=['DELETE'])
@login_required
def delete_task(task_id):
    user_id = session['user_id']
    try:
        conn = get_db()
        cur  = conn.cursor()
        cur.execute(
            "DELETE FROM tasks WHERE id = %s AND user_id = %s RETURNING id",
            (task_id, user_id)
        )
        deleted = cur.fetchone()
        if not deleted:
            cur.close(); conn.close()
            return jsonify({'error': 'Task not found'}), 404
        conn.commit()
        cur.close(); conn.close()

        socketio.emit('task_deleted', {'id': task_id}, room=f"user_{user_id}")
        return jsonify({'message': 'Task deleted'})
    except Exception as e:
        return jsonify({'error': str(e)}), 500

# ─── Analytics API ─────────────────────────────────────────────────────────────

@app.route('/api/analytics', methods=['GET'])
@login_required
def analytics():
    user_id = session['user_id']
    try:
        conn = get_db()
        cur  = conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
        cur.execute("SELECT * FROM tasks WHERE user_id = %s", (user_id,))
        rows = cur.fetchall()
        cur.close(); conn.close()

        if not rows:
            return jsonify({
                'total': 0, 'completed': 0, 'pending': 0,
                'in_progress': 0, 'completion_pct': 0.0,
                'by_priority': {}, 'by_status': {}
            })

        df = pd.DataFrame([dict(r) for r in rows])

        total       = int(len(df))
        completed   = int(np.sum(df['status'] == 'completed'))
        pending     = int(np.sum(df['status'] == 'pending'))
        in_progress = int(np.sum(df['status'] == 'in_progress'))
        completion_pct = round(float(completed / total * 100), 2) if total else 0.0

        by_priority = df.groupby('priority').size().to_dict()
        by_status   = df.groupby('status').size().to_dict()

        return jsonify({
            'total': total,
            'completed': completed,
            'pending': pending,
            'in_progress': in_progress,
            'completion_pct': completion_pct,
            'by_priority': by_priority,
            'by_status': by_status,
        })
    except Exception as e:
        return jsonify({'error': str(e)}), 500

# ─── WebSocket Events ──────────────────────────────────────────────────────────

@socketio.on('join')
def on_join():
    if 'user_id' in session:
        from flask_socketio import join_room
        join_room(f"user_{session['user_id']}")
        emit('connected', {'message': 'Connected to real-time updates'})

@socketio.on('disconnect')
def on_disconnect():
    pass  # cleanup handled automatically

# ─── Entry Point ───────────────────────────────────────────────────────────────

if __name__ == '__main__':
    # Initializing DB only if it's not being imported
    init_db()
    socketio.run(app, debug=True, host='0.0.0.0', port=5000)


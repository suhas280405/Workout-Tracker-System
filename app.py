"""
Flask app for workout timer system: session/workout management, process control, pause/resume, and state persistence.
"""

import os
import signal
import time
import subprocess
from flask import Flask, render_template, request, redirect, url_for, flash, jsonify
import mysql.connector
from mysql.connector import errorcode
from datetime import datetime
from multiprocessing import Process, Manager, freeze_support
from timer_window import launch_timer_window
import platform
import psutil

timer_process = None

def cleanup_global_lock():
    """Remove global lock file if timer process is no longer running."""
    lock_file = os.path.join(LOCK_DIR, "global_timer.lock")
    if os.path.exists(lock_file):
        try:
            with open(lock_file, "r") as f:
                pid = f.read().strip()
            if pid.isdigit():
                pid_int = int(pid)
                # Check if process is running
                try:
                    os.kill(pid_int, 0)
                    # Still running, do not delete
                    return
                except ProcessLookupError:
                    # Not running, safe to delete
                    os.remove(lock_file)
                    print("[INFO] Cleaned up stale global_timer.lock file.")
            else:
                os.remove(lock_file)
                print("[INFO] Cleaned up corrupt global_timer.lock file.")
        except Exception as e:
            print(f"[ERROR] Could not clean up lock file: {e}")

app = Flask(__name__)
app.secret_key = "your_secret_key_here"

# ========== UTILITY FUNCTIONS ==========

def get_db_connection():
    """Establish and return a new database connection."""
    return mysql.connector.connect(
        host="localhost",
        user="root",
        password="suhas",
        database="student_db"
    )


def normalize(name):
    """Capitalize each part of a name string."""
    return ' '.join(part.capitalize() for part in name.strip().split())

# ========== PAUSE/RESUME ROUTES ==========
@app.route('/pause/<int:student_id>', methods=['POST'])

def pause_student(student_id):
    """Pause a student's timer."""
    app.pause_flags[student_id] = True
    return jsonify(success=True)

@app.route('/resume/<int:student_id>', methods=['POST'])

def resume_student(student_id):
    """Resume a student's timer."""
    app.pause_flags[student_id] = False
    return jsonify(success=True)

# ========== STUDENT STATUS HELPER ==========

def get_student_status(student_id, session_date, session_time):
    """Return the status of a student for a session."""
    from timer_window import load_state
    state, _ = load_state(session_date, session_time)
    s_state = state.get(str(student_id))
    if not s_state:
        return "Running"
    with get_db_connection() as conn:
        with conn.cursor() as cursor:
            cursor.execute("""
                SELECT COUNT(*) FROM sessions s
                JOIN workouts w ON s.id = w.session_id
                WHERE s.student_id = %s AND s.session_date = %s AND s.session_time = %s
            """, (student_id, session_date, session_time))
            total_workouts = cursor.fetchone()[0]
    if s_state['workout_index'] >= total_workouts:
        return "Completed"
    return "Paused" if app.pause_flags.get(student_id) else "Running"


# ========== SESSION CONTROL ROUTE ==========

# Store the timer process globally
import os, time, signal

LOCK_DIR = "locks"  # store separate locks for each session
os.makedirs(LOCK_DIR, exist_ok=True)


def get_lock_file(session_date, session_type):
    """Return lock file path for this session."""
    return os.path.join(LOCK_DIR, f"session_{session_date}_{session_type}.lock")


def acquire_session_lock(session_date, session_type):
    """Ensure only one timer process for the session is running."""
    lock_file = os.path.join(LOCK_DIR, "global_timer.lock")
    # If lock file exists, try to terminate old timer process gracefully
    if os.path.exists(lock_file):
        try:
            with open(lock_file, "r") as f:
                old_pid = f.read().strip()
            if old_pid.isdigit():
                old_pid_int = int(old_pid)
                # Don't kill self, parent Flask process, or system processes
                if old_pid_int not in (os.getpid(), os.getppid(), 0, 1):
                    try:
                        proc = psutil.Process(old_pid_int)
                        # Only terminate if it's a Python process (likely our timer)
                        if "python" in proc.name().lower():
                            proc.terminate()
                            print(f"[INFO] Sent SIGTERM to old timer process {old_pid}")
                            proc.wait(timeout=10)
                            print("[INFO] Old timer process exited after SIGTERM.")
                        else:
                            print(f"[WARN] PID {old_pid_int} is not a Python process. Not terminating.")
                    except (psutil.NoSuchProcess, ProcessLookupError):
                        print("[INFO] Old timer process not found (already dead).")
                    except Exception as e:
                        print(f"[ERROR] Could not terminate process {old_pid_int}: {e}")
                else:
                    print(f"[WARN] Lock file PID {old_pid_int} matches current, parent, or system process. Not terminating.")
            else:
                print("[WARN] Lock file corrupt or empty.")
        except Exception as e:
            print(f"[ERROR] Could not process lock file: {e}.")
        # Remove lock file after process exit or error
        try:
            os.remove(lock_file)
        except Exception as e:
            print(f"[ERROR] Could not remove lock file: {e}")
    # Do not write PID here; will be written after timer process is started


@app.route('/session_control')
def session_control():
    session_date = request.args.get('date')
    session_time = request.args.get('session_type')
    if not session_date or not session_time:
        flash("Session date or type missing", "danger")
        return redirect(url_for('index'))
    with get_db_connection() as conn:
        with conn.cursor(dictionary=True) as cursor:
            cursor.execute("""
                SELECT DISTINCT st.id, st.first_name
                FROM sessions s
                JOIN students st ON s.student_id = st.id
                JOIN workouts w ON s.id = w.session_id
                WHERE s.session_date = %s AND s.session_time = %s AND st.status = 'active'
            """, (session_date, session_time))
            students = cursor.fetchall()
    for s in students:
        s['status'] = get_student_status(s['id'], session_date, session_time)
    return render_template('session_control.html', students=students, session_date=session_date, session_type=session_time)

# Route to stop/interrupt the running timer process
@app.route('/stop_timers', methods=['POST'])
def stop_timers():
    global timer_process
    try:
        if timer_process and timer_process.is_alive():
            timer_process.terminate()
            timer_process.join(timeout=5)  # Wait for process to exit
            timer_process = None
            cleanup_global_lock()
            flash("Timers stopped/interrupted.", "info")
        else:
            cleanup_global_lock()
            flash("No running timer process found.", "warning")
    except Exception as e:
        print(f"[ERROR] Exception while stopping timer process: {e}")
        flash("Error stopping timer process.", "danger")
    return redirect(request.referrer or url_for('session_control'))

@app.route('/shutdown')
def shutdown():
    if platform.system() == "Linux":
        subprocess.run(['sudo', 'shutdown', '-h', 'now'])
    return "Shutting down Raspberry Pi..."

@app.route('/toggle_status/<int:student_id>', methods=['POST'])
def toggle_status(student_id):
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT status FROM students WHERE id = %s", (student_id,))
    current_status = cursor.fetchone()[0]
    new_status = 'inactive' if current_status == 'active' else 'active'
    cursor.execute("UPDATE students SET status = %s WHERE id = %s", (new_status, student_id))
    conn.commit()
    cursor.close()
    conn.close()
    return redirect(url_for('index'))

@app.route('/')
def index():
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)
    cursor.execute("SELECT * FROM students ORDER BY first_name")
    students = cursor.fetchall()
    cursor.close()
    conn.close()
    return render_template('index.html', students=students)

@app.route('/add_student', methods=['GET', 'POST'])
def add_student():
    if request.method == 'POST':
        data = {key: request.form.get(key) for key in ['first_name','middle_name','last_name','gender','call_sign','runner_type']}
        dob = request.form.get('dob')
        data['dob'] = dob if dob else None 
        conn = get_db_connection()
        cursor = conn.cursor()
        try:
            cursor.execute("""
                INSERT INTO students (first_name, middle_name, last_name, gender, dob, call_sign, runner_type)
                VALUES (%s, %s, %s, %s, %s, %s, %s)
            """, (
                data['first_name'], data['middle_name'], data['last_name'], data['gender'],
                data['dob'], data['call_sign'], data['runner_type']
            ))
            conn.commit()
            flash('Student added successfully.', 'success')
        except mysql.connector.Error as err:
            flash(f"Error: {err}", 'danger')
        finally:
            cursor.close()
            conn.close()
        return redirect(url_for('index'))
    return render_template('add_student.html')


@app.route('/delete_student/<int:student_id>', methods=['POST'])
def delete_student(student_id):
    conn = get_db_connection()
    cursor = conn.cursor()

    try:
        # Just mark the student as inactive instead of deleting
        cursor.execute("UPDATE students SET status = 'inactive' WHERE id = %s", (student_id,))
        conn.commit()
        flash("Student marked as inactive successfully.", "info")
    except Exception as e:
        conn.rollback()
        flash("Error marking student inactive: " + str(e), "danger")
    finally:
        cursor.close()
        conn.close()

    return redirect(url_for('index'))


@app.route('/sessions/<int:student_id>')
def sessions(student_id):
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)
    cursor.execute("SELECT * FROM students WHERE id = %s", (student_id,))
    student = cursor.fetchone()

    cursor.execute("SELECT * FROM sessions WHERE student_id = %s ORDER BY session_date DESC, session_time DESC", (student_id,))
    sessions = cursor.fetchall()

    cursor.execute("SELECT * FROM students ORDER BY first_name")
    all_students = cursor.fetchall()

    cursor.close()
    conn.close()
    return render_template('sessions.html', student=student, sessions=sessions, all_students=all_students)

@app.route('/duplicate_session', methods=['POST'])
def duplicate_session():
    original_session_id = int(request.form['original_session_id'])
    selected_student_ids = request.form.getlist('student_ids')

    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)

    cursor.execute("SELECT * FROM sessions WHERE id = %s", (original_session_id,))
    original_session = cursor.fetchone()
    if not original_session:
        flash("Original session not found.", "danger")
        return redirect(request.referrer)

    cursor.execute("SELECT * FROM workouts WHERE session_id = %s", (original_session_id,))
    original_workouts = cursor.fetchall()

    for student_id in selected_student_ids:
        student_id = int(student_id)
        cursor.execute("""
            SELECT * FROM sessions
            WHERE session_date = %s AND session_time = %s AND student_id = %s
        """, (original_session['session_date'], original_session['session_time'], student_id))
        existing = cursor.fetchone()
        if existing:
            continue

        cursor.execute("""
            INSERT INTO sessions (student_id, session_date, session_time)
            VALUES (%s, %s, %s)
        """, (student_id, original_session['session_date'], original_session['session_time']))
        conn.commit()
        new_session_id = cursor.lastrowid

        for workout in original_workouts:
            cursor.execute("""
                INSERT INTO workouts (session_id, sequence_number, workout_type, duration, repetitions, notes)
                VALUES (%s, %s, %s, %s, %s, %s)
            """, (
                new_session_id,
                workout['sequence_number'],
                workout['workout_type'],
                workout['duration'],
                workout['repetitions'],
                workout['notes']
            ))
        conn.commit()

    cursor.close()
    conn.close()
    flash("Session duplicated successfully!", "success")
    return redirect(request.referrer)

@app.route('/add_session/<int:student_id>', methods=['GET','POST'])
def add_session(student_id):
    if request.method == 'POST':
        session_date = request.form['session_date']
        session_time = request.form['session_time']

        conn = get_db_connection()
        cursor = conn.cursor()
        try:
            cursor.execute("""
                INSERT INTO sessions (student_id, session_date, session_time)
                VALUES (%s, %s, %s)
            """, (student_id, session_date, session_time))
            conn.commit()
            flash('Session added.', 'success')
        except mysql.connector.IntegrityError as e:
            if e.errno == errorcode.ER_DUP_ENTRY:
                flash("Session already exists for this date and time.", "warning")
            else:
                flash(f"Error: {e}", "danger")
        finally:
            cursor.close()
            conn.close()
        return redirect(url_for('sessions', student_id=student_id))

    return render_template('add_session.html', student_id=student_id)

@app.route('/workouts/<int:session_id>')
def workouts(session_id):
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)

    cursor.execute("SELECT * FROM sessions WHERE id = %s", (session_id,))
    session = cursor.fetchone()

    cursor.execute("SELECT * FROM students WHERE id = %s", (session['student_id'],))
    student = cursor.fetchone()

    cursor.execute("SELECT * FROM workouts WHERE session_id = %s ORDER BY sequence_number", (session_id,))
    workouts = cursor.fetchall()

    existing_sequences = {w['sequence_number'] for w in workouts}
    sequences = []
    for seq in range(1, 16):
        if seq in existing_sequences:
            workout = next(w for w in workouts if w['sequence_number'] == seq)
            sequences.append({'sequence': seq, 'filled': True, 'workout': workout})
        else:
            sequences.append({'sequence': seq, 'filled': False})

    cursor.close()
    conn.close()
    return render_template('workouts.html', session=session, student=student, sequences=sequences)

@app.route('/delete_session', methods=['POST'])
def delete_session():
    session_id = request.form['session_id']
    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        # Delete workouts first (because of foreign key constraint)
        cursor.execute("DELETE FROM workouts WHERE session_id = %s", (session_id,))
        # Delete the session itself
        cursor.execute("DELETE FROM sessions WHERE id = %s", (session_id,))
        conn.commit()
        flash('Session deleted successfully.', 'success')
    except Exception as e:
        conn.rollback()
        flash('Error deleting session.', 'danger')
    finally:
        cursor.close()
        conn.close()
    return redirect(request.referrer or url_for('index'))

@app.route('/add_workout/<int:session_id>/<int:sequence_number>', methods=['GET', 'POST'])
def add_workout(session_id, sequence_number):
    if request.method == 'POST':
        workout_type = request.form['workout_type']
        critical_velocity = 'critical_velocity' in request.form
        distance = request.form.get('distance') or None
        repetitions = int(request.form.get('repetitions') or 1)
        notes = request.form.get('notes')

        conn = get_db_connection()
        cursor = conn.cursor()

        try:
            if critical_velocity:
                # Read individual rep durations
                durations = []
                for i in range(repetitions):
                    d = request.form.get(f'duration_{i+1}')
                    if not d:
                        raise ValueError(f"Duration missing for rep {i+1}")
                    if len(d.split(':')) == 2:
                        d = '00:' + d
                    duration_obj = datetime.strptime(d, '%H:%M:%S').time()
                    durations.append(duration_obj)

                # Use first duration just for workouts table display
                display_duration = durations[0]

                cursor.execute("""
                    INSERT INTO workouts (session_id, sequence_number, workout_type, duration, repetitions, notes, distance, critical_velocity)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                """, (session_id, sequence_number, workout_type, display_duration, repetitions, notes, distance, True))
                workout_id = cursor.lastrowid

                # Insert into rep_durations table
                for i, dur in enumerate(durations):
                    cursor.execute("""
                        INSERT INTO rep_durations (workout_id, rep_number, duration)
                        VALUES (%s, %s, %s)
                    """, (workout_id, i+1, dur))

            else:
                # Parse single duration
                d = request.form['duration']
                if len(d.split(':')) == 2:
                    d = '00:' + d
                duration_obj = datetime.strptime(d, '%H:%M:%S').time()

                cursor.execute("""
                    INSERT INTO workouts (session_id, sequence_number, workout_type, duration, repetitions, notes, distance, critical_velocity)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                """, (session_id, sequence_number, workout_type, duration_obj, repetitions, notes, distance, False))

            conn.commit()
            flash(f"Workout #{sequence_number} added.", "success")
        except Exception as e:
            conn.rollback()
            flash(f"Error: {str(e)}", "danger")
        finally:
            cursor.close()
            conn.close()

        return redirect(url_for('workouts', session_id=session_id))

    return render_template('add_workout.html', session_id=session_id, sequence_number=sequence_number)


@app.route('/workout_detail/<int:workout_id>')
def workout_detail(workout_id):
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)

    cursor.execute("SELECT * FROM workouts WHERE id = %s", (workout_id,))
    workout = cursor.fetchone()

    if not workout:
        flash("Workout not found.", "danger")
        return redirect(url_for('index'))

    session_id = workout['session_id']
    cursor.execute("SELECT * FROM sessions WHERE id = %s", (session_id,))
    session = cursor.fetchone()

    student_id = session['student_id']
    cursor.execute("SELECT * FROM students WHERE id = %s", (student_id,))
    student = cursor.fetchone()

    rep_durations = []
    if workout['critical_velocity']:
        cursor.execute("SELECT duration FROM rep_durations WHERE workout_id = %s ORDER BY rep_number", (workout_id,))
        rep_durations = [row['duration'] for row in cursor.fetchall()]

    cursor.close()
    conn.close()

    return render_template('workout_detail.html', workout=workout, session=session, student=student, rep_durations=rep_durations)




# --- UPDATED edit_workout route using mysql.connector (not SQLAlchemy) ---

@app.route('/edit_workout/<int:workout_id>', methods=['GET', 'POST'])
def edit_workout(workout_id):
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)

    # Get workout details
    cursor.execute("SELECT * FROM workouts WHERE id = %s", (workout_id,))
    workout = cursor.fetchone()
    if not workout:
        flash("Workout not found.", "danger")
        return redirect(url_for('index'))

    session_id = workout['session_id']
    cursor.execute("SELECT * FROM sessions WHERE id = %s", (session_id,))
    session = cursor.fetchone()
    cursor.execute("SELECT * FROM students WHERE id = %s", (session['student_id'],))
    student = cursor.fetchone()

    cursor.execute("SELECT duration FROM rep_durations WHERE workout_id = %s ORDER BY rep_number", (workout_id,))
    rep_durations = [str(row['duration']) for row in cursor.fetchall()]

    if request.method == 'POST':
        workout_type = request.form['workout_type']
        distance = request.form.get('distance') or None
        repetitions = int(request.form.get('repetitions', 1))
        notes = request.form.get('notes')
        critical_velocity = 'critical_velocity' in request.form

        try:
            cursor.execute("""
                UPDATE workouts SET
                    workout_type = %s,
                    distance = %s,
                    repetitions = %s,
                    notes = %s,
                    critical_velocity = %s
                WHERE id = %s
            """, (workout_type, distance, repetitions, notes, critical_velocity, workout_id))

            # Clear old rep_durations
            cursor.execute("DELETE FROM rep_durations WHERE workout_id = %s", (workout_id,))

            if critical_velocity:
                for i in range(1, repetitions + 1):
                    d = request.form.get(f'duration_{i}')
                    if len(d.split(':')) == 2:
                        d = '00:' + d
                    t = datetime.strptime(d, '%H:%M:%S').time()
                    cursor.execute("""
                        INSERT INTO rep_durations (workout_id, rep_number, duration)
                        VALUES (%s, %s, %s)
                    """, (workout_id, i, t))
                display_duration = request.form.get('duration_1')
                if len(display_duration.split(':')) == 2:
                    display_duration = '00:' + display_duration
                duration_obj = datetime.strptime(display_duration, '%H:%M:%S').time()
                cursor.execute("UPDATE workouts SET duration = %s WHERE id = %s", (duration_obj, workout_id))
            else:
                d = request.form.get('duration')
                if len(d.split(':')) == 2:
                    d = '00:' + d
                t = datetime.strptime(d, '%H:%M:%S').time()
                cursor.execute("UPDATE workouts SET duration = %s WHERE id = %s", (t, workout_id))

            conn.commit()
            flash("Workout updated successfully.", "success")
            return redirect(url_for('workout_detail', workout_id=workout_id))
        except Exception as e:
            conn.rollback()
            flash("Error updating workout: " + str(e), "danger")
    
    cursor.close()
    conn.close()
    return render_template('edit_workout.html', workout=workout, session=session, student=student, rep_durations=rep_durations)


@app.route('/delete_workout/<int:workout_id>', methods=['POST'])
def delete_workout(workout_id):
    conn = get_db_connection()
    cursor = conn.cursor()

    # Get the session ID for redirection
    cursor.execute("SELECT session_id FROM workouts WHERE id = %s", (workout_id,))
    result = cursor.fetchone()
    if not result:
        flash("Workout not found.", "danger")
        return redirect(url_for('index'))
    session_id = result[0]

    try:
        # Delete rep_durations if present
        cursor.execute("DELETE FROM rep_durations WHERE workout_id = %s", (workout_id,))
        # Then delete the workout itself
        cursor.execute("DELETE FROM workouts WHERE id = %s", (workout_id,))
        conn.commit()
        flash("Workout deleted successfully.", "success")
    except Exception as e:
        conn.rollback()
        flash("Error deleting workout: " + str(e), "danger")
    finally:
        cursor.close()
        conn.close()

    return redirect(url_for('workouts', session_id=session_id))


@app.route('/select_session', methods=['GET', 'POST'])
def select_session():
    if request.method == 'POST':
        session_date = request.form['session_date']
        session_type = request.form['session_time']
        return redirect(url_for('start_timers', date=session_date, session_type=session_type))
    return render_template('select_session.html')

@app.route('/start_timers')
def start_timers():
    global timer_process
    session_date = request.args.get('date')
    session_type = request.args.get('session_type')
    acquire_session_lock(session_date, session_type)
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)

    cursor.execute("""
        SELECT s.*, st.id as student_id, st.first_name, st.last_name, st.status, w.id as workout_id, w.sequence_number, w.workout_type,
               w.duration, w.repetitions, w.distance, w.notes, w.critical_velocity
        FROM sessions s
        JOIN students st ON s.student_id = st.id
        JOIN workouts w ON s.id = w.session_id
        WHERE s.session_date = %s AND s.session_time = %s AND st.status = 'active'
        ORDER BY s.student_id, w.sequence_number
    """, (session_date, session_type))
    all_data = cursor.fetchall()

    workout_ids = [w['workout_id'] for w in all_data if w['critical_velocity']]
    if workout_ids:
        format_strings = ','.join(['%s'] * len(workout_ids))
        cursor.execute(f"""
            SELECT workout_id, duration FROM rep_durations
            WHERE workout_id IN ({format_strings})
        """, workout_ids)
        rep_durations_map = {}
        for row in cursor.fetchall():
            rep_durations_map.setdefault(row['workout_id'], []).append(row['duration'])
        for w in all_data:
            if w['critical_velocity']:
                w['rep_durations'] = rep_durations_map.get(w['workout_id'], [])

    for row in all_data:
        row['name'] = f"{row['first_name'].strip().capitalize()} {row['last_name'].strip().capitalize()}"
    cursor.close()
    conn.close()
    if all_data:
        app.pause_flags.clear()
        for row in all_data:
            app.pause_flags[row['student_id']] = False

        timer_process = Process(target=launch_timer_window, args=(all_data, app.pause_flags, session_date, session_type))
        timer_process.start()
        # Write timer process PID to lock file
        lock_file = os.path.join(LOCK_DIR, "global_timer.lock")
        with open(lock_file, "w") as f:
            f.write(str(timer_process.pid))
        flash("Timer window launched.", "success")
        return redirect(url_for('session_control', date=session_date, session_type=session_type))
    else:
        flash("No workouts found for selected session.", "danger")
        cleanup_global_lock()
        return redirect(url_for('index'))


import os
import csv


@app.route('/clear_session_state', methods=['POST'])
def clear_session_state():
    """Clear session state for a given session date and type."""
    session_date = request.form.get('session_date')
    session_type = request.form.get('session_type')
    state_file = "session_state.csv"
    if os.path.exists(state_file):
        rows = []
        with open(state_file, 'r') as f:
            reader = csv.DictReader(f)
            for row in reader:
                if not (row['session_date'] == session_date and row['session_type'] == session_type):
                    rows.append(row)
        with open(state_file, 'w', newline='') as f:
            writer = csv.DictWriter(f, fieldnames=["session_date", "session_type", "student_id", "workout_index", "reps_left", "time_left"])
            writer.writeheader()
            writer.writerows(rows)
    return "Session state cleared.", 200


@app.route('/session_state_exists', methods=['GET'])
def session_state_exists():
    """Check if session state exists for a given session date and type."""
    session_date = request.args.get('session_date')
    session_type = request.args.get('session_type')
    state_file = "session_state.csv"
    exists = False
    if os.path.exists(state_file):
        with open(state_file, 'r') as f:
            reader = csv.DictReader(f)
            for row in reader:
                if row['session_date'] == session_date and row['session_type'] == session_type:
                    exists = True
                    break
    return jsonify({'exists': exists})
# ---------- MAIN ----------



@app.route('/get_session_state', methods=['GET'])
def get_session_state():
    """Get session state for a given session date and type."""
    session_date = request.args.get('session_date')
    session_type = request.args.get('session_type')
    state_file = "session_state.csv"
    data = []
    if os.path.exists(state_file):
        with open(state_file, 'r') as f:
            reader = csv.DictReader(f)
            for row in reader:
                if row['session_date'] == session_date and row['session_type'] == session_type:
                    data.append(row)
    return jsonify(data)



if __name__ == '__main__':
    """Main entry point for Flask app."""
    from multiprocessing import freeze_support
    freeze_support()

    manager = Manager()
    pause_flags = manager.dict()
    app.pause_flags = pause_flags

    app.run(host='0.0.0.0', port=5000, debug=True, use_reloader=False)
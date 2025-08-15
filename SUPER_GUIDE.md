# Flask Workout Session Manager – Documentation

## Overview

This project is a Flask-based web application for managing student workout sessions, with a real-time timer window (Tkinter GUI) and persistent session state. It is designed for use in environments like a Raspberry Pi, supporting both web and local display.

---

## Features

- **Student Management:** Add, edit, and mark students as inactive.
- **Session Management:** Create, duplicate, and delete workout sessions for students.
- **Workout Management:** Add, edit, and delete workouts (including critical velocity workouts with per-rep durations).
- **Timer Window:** Launch a fullscreen Tkinter window showing real-time timers for each student’s workout.
- **Pause/Resume:** Pause or resume individual student timers from the web interface.
- **Stop All Timers:** Interrupt and close the timer window from the web interface.
- **Session State Persistence:** All timer and workout progress is saved to a CSV file, allowing sessions to resume after interruption or reboot.
- **Auto-Clear State:** When all students finish, the session state is automatically removed from the CSV.
- **Live Status:** The session control page auto-refreshes to show real-time status for each student.

---

## Architecture

- **Flask Web Server:** Handles all web routes, student/session/workout management, and launches the timer window.
- **Tkinter Timer Window:** Runs in a separate process, displays timers, and saves state to CSV.
- **Multiprocessing:** Used to run the timer window independently of the Flask server.
- **Shared State:** Uses `Manager().dict()` for pause/resume flags between Flask and the timer process.
- **CSV State File:** Stores session progress for all students and sessions.

---

## Key Files

- `app.py` – Main Flask application and all web routes.
- `timer_window.py` – Tkinter GUI for timers, state management logic.
- `session_state.csv` – Persistent state for all running/incomplete sessions.
- `templates/` – HTML templates for the web interface.

---

## How It Works

### 1. Student/Session/Workout Management

- **Add/Edit Students:** Via web forms, stored in a MySQL database.
- **Add/Edit Sessions:** Each session is linked to a student and has a date and type (e.g., AM/PM).
- **Add/Edit Workouts:** Each workout belongs to a session and can be a standard or critical velocity workout.

### 2. Launching the Timer Window

When you start a session from the web, Flask launches a new process:
```python
from multiprocessing import Process
# ...
timer_process = Process(target=launch_timer_window, args=(all_data, app.pause_flags, session_date, session_type))
timer_process.start()
```
The timer window displays each student’s workout, timer, and progress.

### 3. Pause/Resume/Stop

- **Pause/Resume:** The web UI sends a POST to `/pause/<student_id>` or `/resume/<student_id>`, updating `pause_flags` (a shared dictionary).
- **Stop Timers:** The “Stop Timers” button posts to `/stop_timers`, which terminates the timer process.

### 4. State Persistence

Every second, the timer window saves all progress to `session_state.csv`:
```python
save_state(session_date, session_type, student_ids, workout_idx, reps_left, time_left, elapsed)
```
If interrupted, the next launch resumes from the last saved state.

### 5. Auto-Clear

When all students finish, the timer window calls:
```python
clear_state(session_date, session_type)
```
This removes the session from the CSV.

---

## Example Code Explanations

### Saving State (timer_window.py)
```python
def save_state(session_date, session_type, student_ids, workout_index, reps_left, time_left, session_elapsed):
    # ...existing code...
    with open(STATE_FILE, 'w', newline='') as file:
        writer = csv.DictWriter(file, fieldnames=[...])
        writer.writeheader()
        writer.writerows(rows)
```
Saves each student’s progress and the session timer to CSV.

### Loading State (timer_window.py)
```python
def load_state(session_date, session_type):
    # ...existing code...
    for row in reader:
        if row['session_date'] == session_date and row['session_type'] == session_type:
            # ...load state...
```
Loads progress for the given session, allowing resume.

### Timer Loop (timer_window.py)
```python
def update_timers():
    # ...existing code...
    for i, sid in enumerate(student_ids):
        if workout_idx[i] >= len(sequences[i]):
            # Show big DONE label
            continue
        # ...timer logic...
    save_state(...)
    if all_done:
        clear_state(...)
```
Updates timers, saves state, and clears when done.

### Flask Route to Stop Timers (app.py)
```python
@app.route('/stop_timers', methods=['POST'])
def stop_timers():
    global timer_process
    if timer_process and timer_process.is_alive():
        timer_process.terminate()
        timer_process = None
        flash("Timers stopped/interrupted.", "info")
    else:
        flash("No running timer process found.", "warning")
    return redirect(request.referrer or url_for('session_control'))
```
Allows the web UI to interrupt/close the timer window.

---

## Deployment Notes

- Works on Raspberry Pi and standard Linux/Windows.
- For production, set `debug=False` and use a strong `secret_key`.
- Use a process supervisor (like `systemd`) to keep Flask running on reboot.

---

## Security

- All SQL queries are parameterized.
- No sensitive data is exposed.
- Only local users can access the Tkinter window.

---

## Extending the Project

- Add user authentication for web access.
- Add reporting/export features.
- Support multiple concurrent timer windows (requires managing multiple processes).

---


"""
Tkinter timer window for workout sessions with pause/resume and state persistence.
"""

import tkinter as tk
import time as time_module
import math, os, csv, signal, sys


# === Constants ===
STATE_FILE = "session_state.csv"
LOCK_DIR = "locks"
os.makedirs(LOCK_DIR, exist_ok=True)

# Font and color constants
HEADER_FONT = ("Arial", 38, "bold")
SESSION_FONT = ("Arial", 80, "bold")
WORKOUT_FONT = ("Arial", 50, "bold")
TIMER_FONT = ("Arial", 150, "bold")
DONE_FONT = ("Arial", 60, "bold")
PAUSED_TEXT = "⏸ Paused"

# ----------------- STATE MANAGEMENT -----------------



def fetch_latest_workouts(session_date, session_type):
    import mysql.connector
    conn = mysql.connector.connect(
        host="localhost",
        user="root",
        password="suhas",  # replace with a secure method if needed
        database="student_db"
    )
    cursor = conn.cursor(dictionary=True)
    cursor.execute("""
        SELECT s.*, st.id as student_id, st.first_name, st.last_name, st.status, w.id as workout_id, 
               w.sequence_number, w.workout_type, w.duration, w.repetitions, w.distance, w.notes, w.critical_velocity
        FROM sessions s
        JOIN students st ON s.student_id = st.id
        JOIN workouts w ON s.id = w.session_id
        WHERE s.session_date = %s AND s.session_time = %s AND st.status = 'active'
        ORDER BY s.student_id, w.sequence_number
    """, (session_date, session_type))
    all_data = cursor.fetchall()
    cursor.close()
    conn.close()
    return all_data

def save_state(session_date, session_type, student_ids, workout_index, reps_left, time_left, session_elapsed):
    """Save the current session and student workout state to CSV."""
    rows = []
    if os.path.exists(STATE_FILE):
        with open(STATE_FILE, 'r', newline='') as f:
            reader = csv.DictReader(f)
            for row in reader:
                if not (row['session_date'] == session_date and row['session_type'] == session_type):
                    rows.append(row)
    for i in range(len(student_ids)):
        rows.append({
            "session_date": session_date,
            "session_type": session_type,
            "student_id": student_ids[i],
            "workout_index": workout_index[i],
            "reps_left": reps_left[i],
            "time_left": time_left[i],
            "session_elapsed": ""
        })
    rows.append({
        "session_date": session_date,
        "session_type": session_type,
        "student_id": "session",
        "workout_index": "",
        "reps_left": "",
        "time_left": "",
        "session_elapsed": session_elapsed
    })
    with open(STATE_FILE, 'w', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=[
            "session_date", "session_type", "student_id",
            "workout_index", "reps_left", "time_left", "session_elapsed"
        ])
        writer.writeheader()
        writer.writerows(rows)

def load_state(session_date, session_type):
    """Load session and student workout state from CSV."""
    state, session_elapsed = {}, 0
    if not os.path.exists(STATE_FILE):
        return state, session_elapsed
    with open(STATE_FILE, 'r') as f:
        reader = csv.DictReader(f)
        for row in reader:
            if row['session_date'] == session_date and row['session_type'] == session_type:
                if row['student_id'] == "session":
                    session_elapsed = int(row.get('session_elapsed', 0) or 0)
                else:
                    def safe_int(val):
                        return int(val) if val and val.isdigit() else 0
                    state[row['student_id']] = {
                        'workout_index': safe_int(row['workout_index']),
                        'reps_left': safe_int(row['reps_left']),
                        'time_left': safe_int(row['time_left'])
                    }
    return state, session_elapsed

def clear_state(session_date, session_type):
    """Remove session and student workout state from CSV."""
    if not os.path.exists(STATE_FILE):
        return
    rows = []
    with open(STATE_FILE, 'r') as f:
        reader = csv.DictReader(f)
        for row in reader:
            if not (row['session_date'] == session_date and row['session_type'] == session_type):
                rows.append(row)
    with open(STATE_FILE, 'w', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=[
            "session_date", "session_type", "student_id",
            "workout_index", "reps_left", "time_left", "session_elapsed"
        ])
        writer.writeheader()
        writer.writerows(rows)

# ----------------- LAUNCH TIMER -----------------


def update_workout_label(lbl, workout_type, distance=None, paused=False):
    """Update the workout label text, showing pause if needed."""
    if paused:
        lbl.config(text=PAUSED_TEXT)
    else:
        lbl.config(text=f"{workout_type} ({distance}m)" if distance else workout_type)

def launch_timer_window(workouts, pause_flags, session_date, session_type):
    """Fullscreen Tkinter timer with global lock managed by Flask app."""

    def fmt_time(sec): return time_module.strftime("%M:%S", time_module.gmtime(sec))
    def fmt_session(sec): return f"{sec // 3600:02d}:{(sec % 3600) // 60:02d}:{sec % 60:02d}"

    # === Group workouts ===
    grouped = {}
    for w in workouts:
        grouped.setdefault(w['student_id'], []).append(w)

    saved_state, loaded_elapsed = load_state(session_date, session_type)

    # === UI ===
    root = tk.Tk()
    root.title("Workout Timers")
    root.configure(bg="black")
    root.attributes("-fullscreen", True)
    root.bind('<Escape>', lambda e: root.destroy())

    session_start = time_module.time() - loaded_elapsed
    sw, sh = root.winfo_screenwidth(), root.winfo_screenheight()

    # === Apply your custom rows/cols logic ===
    total = len(grouped)
    if total <= 4:
        cols, rows = 2, 2
    elif total <= 6:
        cols, rows = 3, 2
    elif total in (7, 8):
        cols, rows = 4, 2
    elif total <= 9:
        cols, rows = 3, 3
    elif total <= 12:
        cols, rows = 4, 3
    elif total <= 16:
        cols, rows = 4, 4
    elif total <= 20:
        cols, rows = 5, 4
    else:
        cols, rows = 6, math.ceil(total / 6)

    box_w, box_h = max((sw // cols) - 15, 250), max((sh // rows) - 15, 180)

    # === Header ===
    header = tk.Frame(root, bg="black", height=100)
    header.pack(fill="x")
    tk.Label(header, text="WORKOUT TIMERS", font=HEADER_FONT, fg="red", bg="black").pack(side="left", padx=20)
    session_lbl = tk.Label(header, text="00:00:00", font=SESSION_FONT, fg="red", bg="black")
    session_lbl.pack(side="right", padx=20)

    # === Grid ===
    main = tk.Frame(root, bg="black")
    main.pack(fill="both", expand=True, padx=10, pady=10)
    for i in range(cols):
        main.grid_columnconfigure(i, weight=1)
    for i in range(rows):
        main.grid_rowconfigure(i, weight=1)

    # === Dynamic Font Sizes ===
    # Adjust font sizes based on box size and number of cards
    workout_font_size = max(18, box_w // 14)
    #timer_font_size = max(32, min(box_w // 4, box_h // 3))
    #done_font_size = timer_font_size
    # Timer font size scaled with height
    timer_font_size = max(32, min(box_w // 4, box_h // 3))
    done_font_size = timer_font_size
    #lbls['timer'][i].config(text=fmt_time(time_left[i]))
    reps_font_size = max(16, box_w // 18)
    name_font_size = max(24, box_w // 10)
    note_font_size = max(14, box_w // 20)

    # === Data Structures ===
    student_ids, sequences, workout_idx, reps_left, time_left = [], [], [], [], []
    lbls = {'timer': [], 'reps': [], 'workout': [], 'notes': [], 'done': [], 'done_big': []}

    # === Cards ===
    r = c = 0
    for sid, wlist in grouped.items():
        if c >= cols:
            r, c = r + 1, 0
        student_ids.append(sid)

        box = tk.Frame(main, bg="white", bd=1, relief="solid", width=box_w, height=box_h)
        box.grid(row=r, column=c, padx=2, pady=2, sticky="nsew")
        box.grid_propagate(False)

        tk.Label(box, text=wlist[0].get('name', f"ID: {sid}"),
                 font=("Arial", name_font_size, "bold"), bg="#1e3a8a", fg="white").pack(fill="x")

        cont = tk.Frame(box, bg="white")
        cont.pack(expand=True, fill="both")

        sequences.append(wlist)
        state = saved_state.get(str(sid), {})
        wi = min(state.get('workout_index', 0), len(wlist) - 1)
        workout_idx.append(wi)
        reps_left.append(state.get('reps_left', wlist[wi]['repetitions']))
        time_left.append(state.get('time_left', wlist[wi]['duration'].seconds))

        current = wlist[wi]
        workout_text = f"{current['workout_type']} ({current['distance']}m)" \
               if current.get('distance') else current['workout_type']
        lbl_w = tk.Label(cont, text=current['workout_type'], font=("Arial", workout_font_size, "bold"), bg="white")
        lbl_r = tk.Label(cont, text=f"Reps: {current['repetitions'] - reps_left[-1] + 1}/{current['repetitions']}",
                         font=("Arial", reps_font_size), bg="white", fg="green")
        lbl_t = tk.Label(cont, text=fmt_time(time_left[-1]), font=("Arial", max(32, min(box_w // 4, box_h // 3)), "bold"), bg="white", fg="red")
        lbl_t.pack(expand=True)
        lbl_d = tk.Label(cont, text="", font=("Arial", 18, "bold"), bg="white", fg="green")
        done_big = tk.Label(cont, text="DONE", font=("Arial", done_font_size, "bold"), bg="white", fg="#059669")

        lbl_w.pack()
        lbl_r.pack()
        lbl_t.pack()
        lbl_d.pack()
        # Only use workout label for pause indication
        # Notes label
        note_lbl = tk.Label(cont, text="", font=("Arial", note_font_size, "italic"), bg="white", fg="black", wraplength=box_w - 40, justify="center")
        note_lbl.pack()
        lbls['workout'].append(lbl_w)
        lbls['reps'].append(lbl_r)
        lbls['timer'].append(lbl_t)
        lbls['done'].append(lbl_d)
        lbls['done_big'].append(done_big)
        lbls['notes'].append(note_lbl)
        c += 1

    # === Timer Update ===
    last_checked = time_module.time()
    def update_timers():
        print("[DEBUG] Timer tick")
        nonlocal last_checked  # Allow modification of the outer variable
        elapsed = int(time_module.time() - session_start)
        # --- Dynamic workout refresh every 5 seconds ---
        if time_module.time() - last_checked >= 5:
            try:
                new_data = fetch_latest_workouts(session_date, session_type)
                for w in new_data:
                    sid = w['student_id']
                    if sid in student_ids:
                        idx = student_ids.index(sid)
                        existing_seq = {wk['sequence_number'] for wk in sequences[idx]}
                        if w['sequence_number'] not in existing_seq:
                            sequences[idx].append(w)
                            print(f"[INFO] Detected new workout #{w['sequence_number']} for student {sid}")
                            # If student was already marked as "done", bring them back
                            if workout_idx[idx] >= len(sequences[idx]) - 1:
                                workout_idx[idx] = len(sequences[idx]) - 1
                                reps_left[idx] = sequences[idx][-1]['repetitions']
                                time_left[idx] = sequences[idx][-1]['duration'].seconds
                                lbls['done_big'][idx].pack_forget()
                                lbls['timer'][idx].pack()
                                lbls['reps'][idx].pack()
                                lbls['workout'][idx].pack()
                                lbls['workout'][idx].config(text=sequences[idx][-1]['workout_type'])
                                lbls['reps'][idx].config(text=f"Reps: 1/{reps_left[idx]}")
                                lbls['timer'][idx].config(text=fmt_time(time_left[idx]))
                                print(f"[INFO] Restarted execution for student {sid}")
                last_checked = time_module.time()
            except Exception as e:
                print(f"[ERROR] Could not refresh workouts: {e}")
        elapsed = int(time_module.time() - session_start)
        session_lbl.config(text=fmt_session(elapsed))
        all_done = True
        for i, sid in enumerate(student_ids):
            # If student is done, hide their widgets
            if workout_idx[i] >= len(sequences[i]):
                lbls['timer'][i].pack_forget()
                lbls['workout'][i].pack_forget()
                lbls['reps'][i].pack_forget()
                lbls['notes'][i].pack_forget()
                lbls['done_big'][i].pack(expand=True)
                continue

            paused = pause_flags.get(sid)
            current = sequences[i][workout_idx[i]]
            update_workout_label(lbls['workout'][i], current['workout_type'], current.get('distance'), paused)

            if paused:
                lbls['notes'][i].pack_forget()
                all_done = False
                continue

            # Show notes for current workout
            note_text = current.get('notes', "")
            if note_text:
                lbls['notes'][i].config(text=f"Note: {note_text}")
                if not lbls['notes'][i].winfo_ismapped():
                    lbls['notes'][i].pack()
            else:
                lbls['notes'][i].pack_forget()

            # Timer logic
            if reps_left[i] > 0:
                time_left[i] = max(0, time_left[i] - 1)
                lbls['timer'][i].config(text=fmt_time(time_left[i]))
                if time_left[i] == 0:
                    reps_left[i] -= 1
                    lbls['reps'][i].config(text=f"Reps: {current['repetitions'] - reps_left[i]}/{current['repetitions']}")
                    if reps_left[i] > 0:
                        time_left[i] = current['duration'].seconds
            else:
                workout_idx[i] += 1
                if workout_idx[i] < len(sequences[i]):
                    nxt = sequences[i][workout_idx[i]]
                    reps_left[i], time_left[i] = nxt['repetitions'], nxt['duration'].seconds
                    update_workout_label(lbls['workout'][i], nxt['workout_type'], nxt.get('distance'), False)
                    lbls['reps'][i].config(text=f"Reps: 1/{reps_left[i]}")
                    lbls['timer'][i].config(text=fmt_time(time_left[i]))
                    # Update notes for next workout
                    note_text = nxt.get('notes', "")
                    if note_text:
                        lbls['notes'][i].config(text=f"Note: {note_text}")
                        if not lbls['notes'][i].winfo_ismapped():
                            lbls['notes'][i].pack()
                    else:
                        lbls['notes'][i].pack_forget()
                else:
                    lbls['timer'][i].pack_forget()
                    lbls['workout'][i].pack_forget()
                    lbls['reps'][i].pack_forget()
                    lbls['notes'][i].pack_forget()
                    lbls['done_big'][i].pack(expand=True)
            all_done = False

        save_state(session_date, session_type, student_ids, workout_idx, reps_left, time_left, elapsed)
        # Only end session when all students (including paused) are done
        if all(workout_idx[i] >= len(sequences[i]) for i in range(len(student_ids))):
            session_lbl.config(fg="green")
            clear_state(session_date, session_type)
        else:
            root.after(1000, update_timers)

    # === SIGTERM Handler (Graceful Exit) ===
    def handle_sigterm(signum, frame):
        """Handle SIGTERM for graceful exit and state save."""
        save_state(session_date, session_type, student_ids, workout_idx, reps_left, time_left, int(time_module.time() - session_start))
        try:
            root.quit()
        except Exception:
            pass
        # Removed sys.exit(0) to prevent killing the whole Flask app

    signal.signal(signal.SIGTERM, handle_sigterm)

    # Start Loop
    update_timers()
    root.mainloop()
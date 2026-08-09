# 🏊 Student Workout Tracker

A full-featured Flask application to manage and track swim workouts for students, with a responsive web interface and fullscreen timer using `tkinter`.

## 📌 Features

- 👨‍🎓 Student and Session Management
- 🏋️‍♂️ Add/Edit/Delete Workouts per Session
- 🧠 Critical Velocity (CV) Mode with per-rep durations
- ⏱ Fullscreen Live Workout Timer for up to 20 students
- 📱 Mobile-friendly UI with Bootstrap
- 💾 MySQL Database Integration
- 🎯 Repetition-wise and Session-wise Tracking



### Tables

- `students(id, first_name, last_name, age, gender, ...)`
- `sessions(id, date, coach_name, notes, ...)`
- `workouts(id, session_id, student_id, sequence_number, workout_type, distance, duration, repetitions, critical_velocity, notes)`
- `rep_durations(id, workout_id, rep_index, duration)`

## 🚀 Tech Stack

| Layer         | Tech                          |
|---------------|-------------------------------|
| Backend       | Python, Flask                 |
| Frontend      | HTML, Jinja2, Bootstrap 5     |
| Timer Module  | Python `tkinter`              |
| Database      | MySQL (`mysql.connector`)     |

## 🖥 Screenshots
![Timer View](timer_window)

<p align="center">
  <img src="img1.jpg" width="30%" />
  <img src="img2.jpg" width="30%" />
  <img src="img3.jpg" width="30%" />
  <img src="img4.jpg" width="30%" />
  <img src="img5.jpg" width="30%" />
  <img src="img6.jpg" width="30%" />
</p>




## ▶️ How to run

### 1) Prerequisites

Make sure you have:

- Python 3.9+
- MySQL Server running
- Tkinter support available for your Python install

### 2) Install dependencies

```bash
pip install flask mysql-connector-python psutil
```

### 3) Prepare the database

Create a MySQL database named `student_db` and make sure the credentials in the app match your local setup.

The connection settings are currently defined in:

- [app.py](app.py)
- [timer_window.py](timer_window.py)

### 4) Start the app

```bash
python app.py
```

Then open your browser at:

```text
http://127.0.0.1:5000/
```

## 🧱 Project structure

- [app.py](app.py) – main Flask application and routes
- [timer_window.py](timer_window.py) – fullscreen timer logic
- [templates/](templates) – HTML templates for the web UI
- [static/](static) – CSS and JavaScript assets
- [screenshots/](screenshots) – project screenshots

## 📝 Notes

- The timer window uses Tkinter and is designed for a local display or a Raspberry Pi-style setup.
- Session progress is saved so workouts can continue after a restart or interruption.
- For production use, it is recommended to replace hard-coded secrets and database credentials with environment variables.

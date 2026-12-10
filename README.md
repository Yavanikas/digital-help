# Digital Literacy Portal for Elderly Citizens

A warm, accessible, self-paced web application built with **Python Flask**, **SQLite**, **Bootstrap 5**, **HTML5**, **CSS3**, and **JavaScript** to help senior citizens learn smartphones, calling, messaging, browsing, everyday digital tasks, and online scam protection.

## Key Features

- **Homepage & Learning Dashboard**: Calm warm-cream interface with large typography, generous buttons, clear learning categories, and accessibility shortcuts.
- **5 Complete Learning Modules (25 Lessons)**:
  1. **Smartphone Basics**: Buttons, touchscreen gestures, Wi-Fi, volume & brightness, basic settings.
  2. **Calling and Messaging**: Saving contacts, making/receiving calls, SMS, WhatsApp, photos & voice notes.
  3. **Internet and Browsing**: Opening a browser, Google search & voice search, website clues, YouTube, safe downloads.
  4. **Online Safety and Scam Awareness**: Suspicious links, OTP scams, fake messages, password safety, scam calls, fake UPI payment requests.
  5. **Everyday Digital Tasks**: Google Maps, ticket booking walkthrough (demonstration only), `.gov.in` portals, and safe digital payment education.
- **Individual Lesson Pages**: Estimated time, custom SVG illustrations, numbered steps with helpful tips, Repeat Lesson button, Practice Activity, Previous/Next navigation, and Mark as Completed persistence.
- **Interactive Quizzes**: 5 multiple-choice questions per module (25 total), immediate right/wrong feedback with explanations, server-calculated scores saved in SQLite, and Retake Quiz support.
- **Scam Awareness Simulator**: Clearly labeled educational simulations (SMS, WhatsApp, phone call, UPI request) plus Safe Digital Payment (UPI) screen practice.
- **Multilingual Support**: Instant switching between **English**, **Kannada (ಕನ್ನಡ)**, and **Hindi (हिन्दी)** for both UI and core lesson/quiz/simulator content.
- **Accessibility Tools**: Text size controls (`A-`, `A`, `A+`), High Contrast Mode, and Read Aloud with Pause / Resume / Stop using browser Speech Synthesis.
- **User Accounts & Admin Dashboard**: Role-based authentication (`learner` and `admin`), secure password hashing, learner-scoped progress tracking, and full Admin CRUD for modules, lessons, quiz questions, and learner progress inspection.

## Project Structure

```text
digital-literacy-portal/
├── app.py
├── database.py
├── seed_data.py
├── translations.py
├── requirements.txt
├── README.md
├── .gitignore
├── instance/
├── templates/
│   ├── _illustrations.html
│   ├── admin.html
│   ├── base.html
│   ├── dashboard.html
│   ├── error.html
│   ├── index.html
│   ├── lesson.html
│   ├── login.html
│   ├── modules.html
│   ├── progress.html
│   ├── quiz.html
│   ├── register.html
│   └── simulator.html
└── static/
    ├── css/style.css
    ├── js/main.js
    └── images/hero-learning.svg
```

## Local Setup & Running Instructions (Windows / VS Code)

1. Open the `digital-literacy-portal` folder in VS Code.
2. Create a virtual environment:
   ```bash
   python -m venv venv
   ```
3. Activate the virtual environment on Windows:
   ```bash
   venv\Scripts\activate
   ```
4. Install dependencies:
   ```bash
   pip install -r requirements.txt
   ```
5. (Optional) Initialize or reset the SQLite database manually (also runs automatically on app startup):
   ```bash
   python database.py
   ```
6. Start the Flask development server:
   ```bash
   python app.py
   ```
7. Open your browser and visit:
   `http://127.0.0.1:5000`

## Default Login Credentials

### Administrator Account
- **Username**: `admin`
- **Email**: `admin@digitalliteracy.local`
- **Password**: `Admin@2026!`

> **Security Notice:** Change the default administrator password and set a strong `FLASK_SECRET_KEY` environment variable before deploying or sharing this application beyond local testing.

### Sample Learner Account
- **Username**: `learner`
- **Email**: `learner@digitalliteracy.local`
- **Password**: `Learn@123`

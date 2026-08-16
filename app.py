from flask import Flask, render_template, request, redirect, url_for, session, flash
from werkzeug.security import generate_password_hash, check_password_hash
from openai import OpenAI
import os
import pymupdf
import markdown
import sqlite3
import datetime

app = Flask(__name__)
app.secret_key = "my_super_secret_key"
app.config['MAX_CONTENT_LENGTH'] = 16 * 1024 * 1024  # 16 MB Max Limit

UPLOAD_FOLDER = "uploads"
os.makedirs(UPLOAD_FOLDER, exist_ok=True)
app.config["UPLOAD_FOLDER"] = UPLOAD_FOLDER

client = OpenAI(
    base_url="https://openrouter.ai/api/v1",
    api_key=os.getenv("OPENROUTER_API_KEY")  # API Key सुरक्षित ठेवण्यासाठी Environment Variable वापरला आहे
)

def init_db():
    conn = sqlite3.connect("database.db", timeout=20)
    cursor = conn.cursor()
    cursor.execute("PRAGMA journal_mode=WAL;")
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            email TEXT UNIQUE NOT NULL,
            password TEXT NOT NULL
        )
    """)
    conn.commit()
    conn.close()

init_db()

@app.route("/")
def home():
    if "email" not in session:
        return redirect(url_for("login"))
    return render_template("index.html", email=session["email"])

@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        email = request.form["email"]
        password = request.form["password"]
        hashed_password = generate_password_hash(password)

        try:
            with sqlite3.connect("database.db", timeout=20) as conn:
                cursor = conn.cursor()
                cursor.execute("INSERT INTO users (email, password) VALUES (?, ?)", (email, hashed_password))
                conn.commit()
            flash("Registration Successful! Please login.", "success")
            return redirect(url_for("login"))
        except sqlite3.IntegrityError:
            flash("Email is already registered! Please login.", "error")
            return redirect(url_for("register"))

    return render_template("register.html")

@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        email = request.form["email"]
        password = request.form["password"]

        with sqlite3.connect("database.db", timeout=20) as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM users WHERE email = ?", (email,))
            user = cursor.fetchone()

        if user and check_password_hash(user[2], password):
            session["email"] = user[1]
            flash("Login Successful! Welcome back.", "success")
            return redirect(url_for("home"))
        else:
            flash("Invalid Email or Password! Please try again.", "error")
            return redirect(url_for("login"))

    return render_template("login.html")

@app.route("/logout")
def logout():
    session.pop("email", None)
    flash("Logged out successfully!", "info")
    return redirect(url_for("login"))

@app.route("/upload", methods=["POST"])
def upload():
    if "email" not in session:
        return redirect(url_for("login"))

    file = request.files.get("pdf")
    if not file:
        flash("Please select a PDF file!", "error")
        return redirect(url_for("home"))

    filepath = os.path.join(app.config["UPLOAD_FOLDER"], file.filename)
    file.save(filepath)

    doc = pymupdf.open(filepath)
    text = ""
    for page in doc:
        text += page.get_text()
    doc.close()

    if not text.strip():
        flash("या PDF मध्ये वाचण्याजोगा टेक्स्ट सापडला नाही! (Scanned Image PDF असावी)", "error")
        return redirect(url_for("home"))

    prompt = f"""
Analyze this chapter and generate response structured EXACTLY into 5 sections with these markers:

===SECTION_SUMMARY===
Provide a rich, structured summary with key points, sub-headings, and clear bullet points or comparison tables where applicable.

===SECTION_ROADMAP===
Generate a structured study roadmap formatted as a Markdown table (Columns: Week/Stage | Topic | Learning Objective | Recommended Action/Resource).

===SECTION_QUESTIONS===
List EXACTLY 10 Study Questions.
CRITICAL INSTRUCTION: Number them strictly from 1 to 10 in a simple flat list (1., 2., 3., ... 10.). Do NOT group them into categories, sections, or sub-numbers like 1.1, 1.2, 2.1.

===SECTION_ANSWERS===
Provide detailed, clear answers for all 10 questions above, strictly numbered from 1 to 10 corresponding to each question.

===SECTION_MCQ===
Create 5 Multiple Choice Questions (MCQs).
Format each question strictly like:
Q1: Question Text?
A) Option 1
B) Option 2
C) Option 3
D) Option 4
Answer: Correct Option (Explanation)

Chapter Content:
{text[:10000]}
"""

    try:
        response = client.chat.completions.create(
            model="openai/gpt-oss-20b",
            messages=[{"role": "user", "content": prompt}]
        )
        raw_output = response.choices[0].message.content
    except Exception as e:
        flash(f"AI Processing Error: {str(e)}", "error")
        return redirect(url_for("home"))

    # Extract Sections
    summary_raw = ""
    roadmap_raw = ""
    questions_raw = ""
    answers_raw = ""
    mcq_raw = ""

    parts = raw_output.split("===SECTION_")
    for part in parts:
        if part.startswith("SUMMARY==="):
            summary_raw = part.replace("SUMMARY===", "").strip()
        elif part.startswith("ROADMAP==="):
            roadmap_raw = part.replace("ROADMAP===", "").strip()
        elif part.startswith("QUESTIONS==="):
            questions_raw = part.replace("QUESTIONS===", "").strip()
        elif part.startswith("ANSWERS==="):
            answers_raw = part.replace("ANSWERS===", "").strip()
        elif part.startswith("MCQ==="):
            mcq_raw = part.replace("MCQ===", "").strip()

    # Markdown Conversion
    summary_html = markdown.markdown(summary_raw or raw_output, extensions=['tables', 'fenced_code'])
    roadmap_html = markdown.markdown(roadmap_raw, extensions=['tables', 'fenced_code'])
    questions_html = markdown.markdown(questions_raw, extensions=['tables', 'fenced_code'])
    answers_html = markdown.markdown(answers_raw, extensions=['tables', 'fenced_code'])
    mcq_html = markdown.markdown(mcq_raw, extensions=['tables', 'fenced_code'])

    gen_time = datetime.datetime.now().strftime("%d %B %Y, %I:%M %p")
    user_email = session.get('email', 'Student')

    return f"""
    <!DOCTYPE html>
    <!-- Developed & Engineered by Krishna Takalkar | AI Study Pilot -->
    <html lang="en">
    <head>
        <meta charset="UTF-8">
        <meta name="viewport" content="width=device-width, initial-scale=1.0">
        <title>AI Study Pilot - Workspace Dashboard</title>
        <link href="https://fonts.googleapis.com/css2?family=Plus+Jakarta+Sans:wght@400;500;600;700;800&display=swap" rel="stylesheet">
        <style>
            * {{
                box-sizing: border-box;
                margin: 0;
                padding: 0;
                font-family: 'Plus Jakarta Sans', sans-serif;
            }}
            body {{
                background-color: #f8fafc;
                color: #0f172a;
                line-height: 1.6;
            }}
            .header-banner {{
                background: linear-gradient(135deg, #4f46e5 0%, #7c3aed 100%);
                color: white;
                padding: 24px 30px;
                box-shadow: 0 4px 20px rgba(79, 70, 229, 0.15);
            }}
            .header-container {{
                max-width: 1100px;
                margin: 0 auto;
                display: flex;
                justify-content: space-between;
                align-items: center;
                flex-wrap: wrap;
                gap: 15px;
            }}
            .brand-title {{
                font-size: 24px;
                font-weight: 800;
                display: flex;
                align-items: center;
                gap: 10px;
            }}
            .user-meta {{
                font-size: 13px;
                opacity: 0.9;
            }}
            .action-btns {{
                display: flex;
                gap: 12px;
            }}
            .btn {{
                padding: 9px 18px;
                border-radius: 8px;
                font-size: 14px;
                font-weight: 600;
                border: none;
                cursor: pointer;
                text-decoration: none;
                transition: all 0.2s ease;
                display: inline-flex;
                align-items: center;
                gap: 6px;
            }}
            .btn-print {{
                background: #ffffff;
                color: #4f46e5;
                box-shadow: 0 2px 8px rgba(0,0,0,0.1);
            }}
            .btn-print:hover {{
                background: #f1f5f9;
            }}
            .btn-back {{
                background: rgba(255, 255, 255, 0.2);
                color: white;
            }}
            .btn-back:hover {{
                background: rgba(255, 255, 255, 0.3);
            }}

            /* Tab Navigation */
            .main-container {{
                max-width: 1100px;
                margin: 30px auto;
                padding: 0 20px;
            }}
            .nav-tabs {{
                display: flex;
                gap: 10px;
                background: #ffffff;
                padding: 8px;
                border-radius: 12px;
                box-shadow: 0 2px 10px rgba(0, 0, 0, 0.04);
                margin-bottom: 25px;
                overflow-x: auto;
                border: 1px solid #e2e8f0;
            }}
            .tab-btn {{
                flex: 1;
                padding: 12px 16px;
                border: none;
                background: transparent;
                border-radius: 8px;
                font-size: 14px;
                font-weight: 600;
                color: #64748b;
                cursor: pointer;
                transition: all 0.2s ease;
                white-space: nowrap;
                text-align: center;
            }}
            .tab-btn:hover {{
                color: #4f46e5;
                background: #f1f5f9;
            }}
            .tab-btn.active {{
                background: #4f46e5;
                color: #ffffff;
                box-shadow: 0 4px 12px rgba(79, 70, 229, 0.25);
            }}

            /* Content Sections */
            .tab-pane {{
                display: none;
                background: #ffffff;
                padding: 35px;
                border-radius: 16px;
                box-shadow: 0 4px 20px rgba(0, 0, 0, 0.03);
                border: 1px solid #e2e8f0;
                animation: fadeIn 0.3s ease-in-out;
            }}
            .tab-pane.active {{
                display: block;
            }}
            @keyframes fadeIn {{
                from {{ opacity: 0; transform: translateY(6px); }}
                to {{ opacity: 1; transform: translateY(0); }}
            }}

            /* Section Headers */
            .section-badge {{
                display: inline-block;
                padding: 4px 12px;
                background: #e0e7ff;
                color: #4338ca;
                border-radius: 20px;
                font-size: 12px;
                font-weight: 700;
                margin-bottom: 10px;
                text-transform: uppercase;
                letter-spacing: 0.5px;
            }}
            .section-title {{
                font-size: 22px;
                font-weight: 800;
                color: #1e293b;
                margin-bottom: 20px;
                padding-bottom: 12px;
                border-bottom: 2px solid #f1f5f9;
            }}

            /* Tables Design */
            table {{
                width: 100%;
                border-collapse: separate;
                border-spacing: 0;
                margin: 20px 0;
                border-radius: 10px;
                overflow: hidden;
                border: 1px solid #e2e8f0;
            }}
            th, td {{
                padding: 14px 18px;
                text-align: left;
            }}
            th {{
                background-color: #f8fafc;
                color: #334155;
                font-weight: 700;
                font-size: 14px;
                border-bottom: 1px solid #e2e8f0;
            }}
            td {{
                border-bottom: 1px solid #f1f5f9;
                font-size: 14px;
                color: #475569;
            }}
            tr:last-child td {{
                border-bottom: none;
            }}
            tr:hover td {{
                background-color: #f8fafc;
            }}

            /* Typography Inside Content */
            h1, h2, h3 {{ color: #1e293b; margin-top: 20px; margin-bottom: 10px; font-weight: 700; }}
            ul, ol {{ padding-left: 22px; margin-bottom: 15px; }}
            li {{ margin-bottom: 8px; color: #334155; }}
            p {{ margin-bottom: 15px; color: #334155; }}
            code {{
                background: #f1f5f9;
                color: #0f172a;
                padding: 3px 8px;
                border-radius: 6px;
                font-family: monospace;
                font-size: 13px;
            }}

            /* Print Styles */
            @media print {{
                .header-banner, .nav-tabs, .action-btns {{ display: none !important; }}
                body {{ background: white; color: black; }}
                .main-container {{ max-width: 100%; margin: 0; padding: 0; }}
                .tab-pane {{
                    display: block !important;
                    box-shadow: none;
                    border: none;
                    padding: 0;
                    margin-bottom: 40px;
                    page-break-after: always;
                }}
                .print-header {{
                    display: block !important;
                    padding-bottom: 15px;
                    margin-bottom: 20px;
                    border-bottom: 2px solid #000;
                }}
            }}
            .print-header {{ display: none; }}
            
            .sys-footer {{
                text-align: center;
                margin-top: 40px;
                padding: 20px;
                font-size: 12.5px;
                color: #94a3b8;
            }}
        </style>
    </head>
    <body>

        <!-- Top Navigation Header -->
        <div class="header-banner">
            <div class="header-container">
                <div>
                    <div class="brand-title">🚀 AI Study Pilot</div>
                    <div class="user-meta">Generated for: <b>{user_email}</b> • {gen_time}</div>
                </div>
                <div class="action-btns">
                    <button class="btn btn-print" onclick="window.print()">📥 Download Full PDF</button>
                    <a href="/" class="btn btn-back">⬅ Upload New</a>
                </div>
            </div>
        </div>

        <div class="main-container">
            <!-- Print Header -->
            <div class="print-header">
                <h2>📚 AI Study Pilot - Complete Study Package</h2>
                <p>Generated for: <b>{user_email}</b> | Date: {gen_time}</p>
            </div>

            <!-- Tab Navigation Buttons -->
            <div class="nav-tabs">
                <button class="tab-btn active" onclick="switchTab(event, 'summary-tab')">📌 1. Summary</button>
                <button class="tab-btn" onclick="switchTab(event, 'roadmap-tab')">🗺️ 2. Study Roadmap</button>
                <button class="tab-btn" onclick="switchTab(event, 'questions-tab')">❓ 3. Top 10 Questions</button>
                <button class="tab-btn" onclick="switchTab(event, 'answers-tab')">💡 4. Detailed Answers</button>
                <button class="tab-btn" onclick="switchTab(event, 'mcq-tab')">📝 5. MCQ Quiz</button>
            </div>

            <!-- Tab 1: Summary -->
            <div id="summary-tab" class="tab-pane active">
                <span class="section-badge">Module 1</span>
                <div class="section-title">Chapter Summary & Core Concepts</div>
                {summary_html}
            </div>

            <!-- Tab 2: Study Roadmap -->
            <div id="roadmap-tab" class="tab-pane">
                <span class="section-badge">Module 2</span>
                <div class="section-title">Structured Study Roadmap</div>
                {roadmap_html}
            </div>

            <!-- Tab 3: Top 10 Questions -->
            <div id="questions-tab" class="tab-pane">
                <span class="section-badge">Module 3</span>
                <div class="section-title">Top 10 Exam & Practice Questions</div>
                {questions_html}
            </div>

            <!-- Tab 4: Answers -->
            <div id="answers-tab" class="tab-pane">
                <span class="section-badge">Module 4</span>
                <div class="section-title">Comprehensive Answers & Solutions</div>
                {answers_html}
            </div>

            <!-- Tab 5: MCQ Quiz -->
            <div id="mcq-tab" class="tab-pane">
                <span class="section-badge">Module 5</span>
                <div class="section-title">Multiple Choice Quiz (Practice)</div>
                {mcq_html}
            </div>

          <div class="sys-footer">
    Created & Designed by <b>KT Digital Studio</b> • AI Study Pilot Platform
</div>
        </div>

        <script>
            function switchTab(evt, tabId) {{
                const tabPanes = document.querySelectorAll('.tab-pane');
                tabPanes.forEach(pane => pane.classList.remove('active'));

                const tabBtns = document.querySelectorAll('.tab-btn');
                tabBtns.forEach(btn => btn.classList.remove('active'));

                document.getElementById(tabId).classList.add('active');
                evt.currentTarget.classList.add('active');
            }}
        </script>
    </body>
    </html>
    """

if __name__ == "__main__":
    app.run(debug=True)
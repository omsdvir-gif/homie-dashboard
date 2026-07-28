from fastapi import FastAPI, UploadFile, File, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
import csv, io
from datetime import datetime
from backend.database import get_db_connection, init_db
app = FastAPI()
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_credentials=True, allow_methods=["*"], allow_headers=["*"])
app.mount("/frontend", StaticFiles(directory="frontend"), name="frontend")
@app.on_event("startup")
def startup_event(): init_db()
@app.get("/", response_class=HTMLResponse)
async def root():
    with open("frontend/index.html", "r", encoding="utf-8") as f:
        return f.read()
@app.post("/upload-transactions")
async def upload_transactions(file: UploadFile = File(...), mode: str = "append"):
    if not file.filename.endswith('.csv'): raise HTTPException(400, "Please upload a CSV file")
    content = await file.read()
    csv_data = content.decode('utf-8')
    csv_reader = csv.DictReader(io.StringIO(csv_data))
    conn = get_db_connection()
    cursor = conn.cursor()
    first_row = next(csv_reader)
    date_str = first_row['Date'].strip()
    target_month = datetime.strptime(date_str, '%Y-%m-%d').strftime('%Y-%m')
    if mode == "replace":
        cursor.execute('DELETE FROM transactions WHERE month_year = ?', (target_month,))
    existing = set()
    if mode == "append":
        cursor.execute('SELECT date, description, amount FROM transactions WHERE month_year = ?', (target_month,))
        for row in cursor.fetchall():
            existing.add(f"{row['date']}|{row['description']}|{row['amount']}")
    count = 0
    total_spent = 0
    skipped = 0
    for row in [first_row] + list(csv_reader):
        try:
            date_str = row['Date'].strip()
            description = row['Description'].strip()
            category = row['Category'].strip()
            amount = float(row['Amount (NIS)'].strip().replace(',', ''))
            payment_method = row['Payment Method / Notes'].strip()
            key = f"{date_str}|{description}|{amount}"
            if mode == "append" and key in existing:
                skipped += 1
                continue
            cursor.execute('INSERT INTO transactions (date, description, category, amount, payment_method, month_year) VALUES (?, ?, ?, ?, ?, ?)', (date_str, description, category, amount, payment_method, target_month))
            count += 1
            total_spent += amount
        except Exception as e:
            continue
    conn.commit()
    conn.close()
    msg = f"✅ Added {count} new, skipped {skipped} duplicates" if mode == "append" else f"✅ Replaced with {count} transactions"
    return {"message": msg, "count": count, "total_spent": round(total_spent, 2), "currency": "₪"}
@app.get("/summary")
async def get_summary(month: str = None):
    if not month: month = datetime.now().strftime('%Y-%m')
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute('SELECT SUM(amount) as total FROM transactions WHERE month_year = ?', (month,))
    total = cursor.fetchone()['total'] or 0
    cursor.execute('SELECT category, SUM(amount) as total FROM transactions WHERE month_year = ? GROUP BY category ORDER BY total DESC', (month,))
    categories = [dict(row) for row in cursor.fetchall()]
    for cat in categories:
        cat['percentage'] = round((cat['total'] / total) * 100, 1) if total > 0 else 0
    conn.close()
    return {"month": month, "total_spent": round(total, 2), "categories": categories, "currency": "₪"}
@app.get("/tasks")
async def get_tasks():
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute('SELECT * FROM tasks ORDER BY due_date ASC, created_at DESC')
    tasks = [dict(row) for row in cursor.fetchall()]
    conn.close()
    return tasks
@app.post("/tasks")
async def create_task(title: str, description: str = "", due_date: str = None):
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute('INSERT INTO tasks (title, description, due_date, status) VALUES (?, ?, ?, "pending")', (title, description, due_date))
    conn.commit()
    task_id = cursor.lastrowid
    conn.close()
    return {"message": "Task created", "id": task_id}
@app.put("/tasks/{task_id}")
async def update_task_status(task_id: int, status: str):
    if status not in ['pending', 'done']: raise HTTPException(400, "Status must be 'pending' or 'done'")
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute('UPDATE tasks SET status = ? WHERE id = ?', (status, task_id))
    conn.commit()
    conn.close()
    return {"message": f"Task updated to {status}"}
@app.delete("/tasks/{task_id}")
async def delete_task(task_id: int):
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute('DELETE FROM tasks WHERE id = ?', (task_id,))
    conn.commit()
    conn.close()
    return {"message": "Task deleted"}
if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)

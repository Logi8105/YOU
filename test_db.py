import sqlite3

conn = sqlite3.connect("you_ai.db")
c = conn.cursor()

print("\n📜 Fetching stored messages...\n")

c.execute("SELECT id, user_text, bot_reply FROM audio_history")
rows = c.fetchall()

if not rows:
    print("❌ No data found in database.")
else:
    for row in rows:
        print(f"ID: {row[0]}")
        print(f"USER: {row[1]}")
        print(f"BOT: {row[2]}")
        print("--------")

conn.close()

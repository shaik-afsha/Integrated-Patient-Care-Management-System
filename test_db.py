from my_db import get_connection

try:
    conn = get_connection()
    print("SUCCESS")
    conn.close()
except Exception as e:
    print("ERROR:", e)
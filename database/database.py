
import sqlite3
from pathlib import Path


class Database:

    def __init__(self, db_name="ai_platform.db"):
        self.db_path = Path(__file__).resolve().parent / db_name
        self.create_tables()

    def connect(self):
        return sqlite3.connect(self.db_path)

    def create_tables(self):
        with self.connect() as connection:
            cursor = connection.cursor()

            cursor.execute("""
                CREATE TABLE IF NOT EXISTS users (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            """)

            cursor.execute("""
                CREATE TABLE IF NOT EXISTS conversations (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER,
                    agent TEXT,
                    message TEXT,
                    response TEXT,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    FOREIGN KEY (user_id) REFERENCES users(id)
                )
            """)

            cursor.execute("""
                CREATE TABLE IF NOT EXISTS agent_tasks (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    agent TEXT,
                    task TEXT,
                    status TEXT DEFAULT 'pending',
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            """)

            connection.commit()

    def execute(self, query, params=()):
        with self.connect() as connection:
            cursor = connection.cursor()
            cursor.execute(query, params)
            return cursor.lastrowid

    def get_all(self, query, params=()):
        with self.connect() as connection:
            cursor = connection.cursor()
            cursor.execute(query, params)
            return cursor.fetchall()


if __name__ == "__main__":
    db = Database()
    print("AI Platform database initialized successfully!")

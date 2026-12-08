import sqlite3
import os

# Define the data directory and database path
DATA_DIR = os.path.join(os.path.dirname(__file__), "..", "..", "data")
DB_PATH = os.path.join(DATA_DIR, "openconcierge.db")


def get_connection():
    """Establish and return a connection to the SQLite database."""
    # Ensure the data directory exists before connecting
    os.makedirs(DATA_DIR, exist_ok=True)

    conn = sqlite3.connect(DB_PATH)
    # Enable dictionary-like access to columns
    conn.row_factory = sqlite3.Row
    # Enforce foreign key constraints in SQLite
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db():
    """Initialize the database schema reflecting the 7-table E-R diagram."""
    conn = get_connection()
    cursor = conn.cursor()

    # 1. user
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS user (
            user_id INTEGER PRIMARY KEY AUTOINCREMENT,
            first_name TEXT NOT NULL,
            last_name TEXT NOT NULL,
            email TEXT UNIQUE NOT NULL,
            password_hash TEXT NOT NULL,
            phone TEXT
        )
    ''')

    # 2. room_category
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS room_category (
            category_id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            max_occupancy INTEGER NOT NULL,
            base_rate REAL NOT NULL,
            description TEXT
        )
    ''')

    # 3. room
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS room (
            room_id INTEGER PRIMARY KEY AUTOINCREMENT,
            room_number TEXT UNIQUE NOT NULL,
            category_id INTEGER NOT NULL,
            FOREIGN KEY (category_id) REFERENCES room_category (category_id)
        )
    ''')

    # 4. booking
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS booking (
            booking_id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            room_id INTEGER NOT NULL,
            check_in_date TEXT NOT NULL,
            check_out_date TEXT NOT NULL,
            status TEXT NOT NULL,
            total_amount REAL NOT NULL,
            FOREIGN KEY (user_id) REFERENCES user (user_id),
            FOREIGN KEY (room_id) REFERENCES room (room_id)
        )
    ''')

    # 5. extra_service
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS extra_service (
            service_id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            price REAL NOT NULL,
            description TEXT
        )
    ''')

    # 6. booking_service
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS booking_service (
            booking_id INTEGER NOT NULL,
            service_id INTEGER NOT NULL,
            quantity INTEGER NOT NULL,
            added_at TEXT DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY (booking_id, service_id),
            FOREIGN KEY (booking_id) REFERENCES booking (booking_id),
            FOREIGN KEY (service_id) REFERENCES extra_service (service_id)
        )
    ''')

    # 7. activity_log
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS activity_log (
            log_id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            timestamp TEXT NOT NULL,
            requested_action TEXT NOT NULL,
            outcome TEXT NOT NULL,
            input_tokens INTEGER NOT NULL,
            output_tokens INTEGER NOT NULL,
            FOREIGN KEY (user_id) REFERENCES user (user_id) ON DELETE SET NULL
        )
    ''')

    conn.commit()
    conn.close()


if __name__ == "__main__":
    init_db()
    print("Database schema initialized successfully.")

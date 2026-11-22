from .database import initialize, db_path

if __name__ == "__main__":
    initialize()
    print("Database initialized:", ascii(str(db_path())))
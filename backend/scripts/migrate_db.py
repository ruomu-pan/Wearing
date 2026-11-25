from app.db.migration_runner import upgrade_database


if __name__ == "__main__":
    upgrade_database()
    print("migration_ok")

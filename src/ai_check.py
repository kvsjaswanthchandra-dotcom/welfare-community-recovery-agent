"""Command-line check of the live AI connection: python -m src.ai_check

Makes one small REAL call and prints the outcome. Without a key it prints how to configure one
and makes no call. The key itself is never printed or logged.
"""

import sys

from src import ai_service, database


def main() -> int:
    status = ai_service.connection_status()
    print(f"Provider: {status['provider_label']}  Model: {status['model']}")
    if not status["configured"]:
        print("NOT CONNECTED. " + status["how_to_connect"])
        return 2
    print(f"Key found in: {status['key_source']}")
    connection = database.connect(database.DATABASE_PATH)
    try:
        result = ai_service.test_connection(connection, None)
    finally:
        connection.close()
    if result["status"] == "OK":
        print(f"SUCCESS: a real call to {result['model']} succeeded (usage: {result['usage']}).")
        return 0
    print(f"FAILED: {result['status']}: {result['message']}")
    return 1


if __name__ == "__main__":
    sys.exit(main())

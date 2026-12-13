import asyncio
from getpass import getpass

import asyncpg

from app.core.config import settings


async def test_connection(label: str, password: str) -> None:
    print(f"\nTesting: {label}")

    try:
        connection = await asyncpg.connect(
            host="127.0.0.1",
            port=settings.POSTGRES_PORT,
            user=settings.POSTGRES_USER,
            password=password,
            database=settings.POSTGRES_DB,
            timeout=5,
        )

        result = await connection.fetchrow(
            """
            SELECT
                current_user,
                current_database(),
                inet_server_addr()::text AS server_ip,
                version()
            """
        )

        print("Connection: SUCCESS")
        print("User:", result["current_user"])
        print("Database:", result["current_database"])
        print("Server IP:", result["server_ip"])
        print("Version:", result["version"])

        await connection.close()

    except Exception as error:
        print("Connection: FAILED")
        print("Error:", type(error).__name__, str(error))


async def main():
    print("Backend configuration:")
    print("Host: 127.0.0.1")
    print("Port:", settings.POSTGRES_PORT)
    print("Database:", settings.POSTGRES_DB)
    print("User:", settings.POSTGRES_USER)

    manual_password = getpass(
        "\nEnter the same password that succeeded in your psql test: "
    )

    print(
        "\nDoes manually entered password match .env?",
        settings.POSTGRES_PASSWORD == manual_password,
    )

    await test_connection(
        "Password loaded from .env",
        settings.POSTGRES_PASSWORD,
    )

    await test_connection(
        "Manually entered password",
        manual_password,
    )


if __name__ == "__main__":
    asyncio.run(main())
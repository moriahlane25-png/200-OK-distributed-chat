import asyncio
from node import Node


async def main():
    server = Node(
        server_id="server1",
        host="localhost",
        port=8765,
        peer_uri="ws://localhost:8766"
    )

    try:
        await server.start()
    except KeyboardInterrupt:
        await server.stop()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("\nServer 1 shut down.")

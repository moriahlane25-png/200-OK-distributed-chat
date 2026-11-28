import asyncio
from node import Node


async def main():
    server = Node(
        server_id="server2",
        host="localhost",
        port=8766,
        peer_uri="ws://localhost:8765"
    )

    try:
        await server.start()
    except KeyboardInterrupt:
        await server.stop()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("\nServer 2 shut down.")

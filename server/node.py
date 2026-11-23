import asyncio
import json
import time
import uuid
import websockets

class Node:
    def __init__(self, server_id, host, port, peer_uri):
        # Server Information
        self.server_id = server_id
        self.host = host
        self.port = port
        self.peer_uri = peer_uri
        #Connected Browser Clients: websocket -> username
        self.clients = {}
        #Users connected to the other server
        self.remote_users = {}
        #Connection to the other server
        self.peer = None
        #Message Tracking
        self.sequence = 0
        self.seen_messages = set()

        #Locks Preventing Conflicting Updates
        self.client_lock = asyncio.Lock()
        self.peer_lock = asyncio.Lock()

        self.running = True

    #---------------------------------------------
    # 1. START THE SERVER
    #---------------------------------------------

    async def start(self):
        print(
            f"Server {self.server_id} starting "
            f"on {self.host}:{self.port}"
        )

        # Start accepting browser connection
        async with websockets.serve(
            self.handle_client,
            self.host,
            self.port
        ):
            # Start connecting to the other server
            peer_task = asyncio.create_task(
                self.connect_to_peer()
            )

            try:
                await asyncio.Future()
            finally:
                self.running = False
                peer_task.cancel()

    #---------------------------------------------
    # 2. HANDLE BROWSER CONNECTIONS
    #---------------------------------------------

    async def handle_client(self, websocket):
        username = None

        try:
            # First message must contain the username
            raw_message = await websocket.recv()
            data = json.loads(raw_message)
            if data.get("type") == "peer_hello":
                await self.handle_peer_connection(websocket, data)
                return
            
            if data.get("type") != "join":
                await websocket.close(
                    code=1008,
                    reason="Username registration required"
                )
                return
            username = data.get("username", "").strip()

            if not username or len(username) > 30:
                await websocket.close(
                    code=1008,
                    reason="Invalid username"
                )
                return
            async with self.client_lock:
                if username in self.clients.values():
                    await websocket.close(code=1008, reason="Username already taken")
                    return 
                self.clients[websocket] = username

            print(f"{username} connected to Server {self.server_id}")

            #confirm successful connection
            await websocket.send(json.dumps({
                "type": "connected",
                "username": username,
                "server_id": self.server_id
            }))

            #Update online users
            await self.sync_presence()

            # Receive messages from this client
            async for raw_message in websocket:
                try:
                    message = json.loads(raw_message)

                    if message.get("type") == "chat":
                        await self.handle_message(
                            websocket,
                            message
                        )
                except json.JSONDecodeError:
                    print("Received invalid JSON from client")
        except websockets.exceptions.ConnectionClosed: 
            pass

        finally:
            #Remove disconnected users 
            if username is not None:
                async with self.client_lock:
                    self.clients.pop(websocket,None)

                print(
                    f"{username} disconnected "
                    f"from Server {self.server_id}"      
                )

                await self.sync_presence()

    async def handle_peer_connection(self, websocket, data):
        peer_id = data.get("server_id")

        if peer_id == self.server_id:
            await websocket.close()
            return

        async with self.peer_lock:
            self.peer = websocket

        print(f"Connected to peer Server {peer_id}")

        await websocket.send(json.dumps({
            "type": "peer_hello_ack",
            "server_id": self.server_id
        }))

        await self.send_presence_to_peer()

        try:
            async for raw_message in websocket:
                try:
                    message = json.loads(raw_message)
                    await self.handle_peer_message(message)

                except json.JSONDecodeError:
                    print("Invalid JSON received from peer")

        except websockets.exceptions.ConnectionClosed:
            pass

        finally:
            async with self.peer_lock:
                if self.peer is websocket:
                    self.peer = None

            self.remote_users.clear()
            await self.sync_presence()
            
    #---------------------------------------------
    # 3. HANDLE CHAT MESSAGES
    #---------------------------------------------

    async def handle_message(self, websocket, data):
        username = self.clients.get(websocket)

        if username is None:
            return

        message_text = data.get("message", "").strip()

        if not message_text:
            return

        #Generate a unique message ID 
        self.sequence += 1

        message = {
            "type": "chat",
            "message_id": f"{self.server_id}-{uuid.uuid4()}",
            "sender": username,
            "message": message_text,
            "server_id": self.server_id,
            "sequence": self.sequence,
            "timestamp": time.time()
        }

        self.seen_messages.add(message["message_id"])

        print(f"[Server {self.server_id}] {username}: {message_text}")

        #Deliver to users on this server
        await self.broadcast_local(message)

        #Forward to the other server
        await self.forward_message(message)

    #----------------------------------------------
    # 4. BROADCAST TO LOCAL CLIENTS
    #----------------------------------------------

    async def broadcast_local(self, message):
        disconnected = []

        async with self.client_lock:
            clients = list(self.clients.keys())

        for client in clients:
            try:
                await client.send(json.dumps(message))

            except websockets.exceptions.ConnectionClosed:
                disconnected.append(client)

        #Clean up disconnected clients
        if disconnected:
            async with self.client_lock:
                for client in disconnected:
                    self.clients.pop(client, None)

    #----------------------------------------------------------
    # 5. CONNECT TO THE OTHER SERVER
    #----------------------------------------------------------

    async def connect_to_peer(self):
        while self.running and self.peer_uri is not None:
            try:
                print(
                    f"Server {self.server_id} connecting "
                    f"to peer {self.peer_uri}"
                )

                async with websockets.connect(
                    self.peer_uri,
                    open_timeout=5
                ) as peer:
                    await peer.send(json.dumps({
                        "type": "peer_hello",
                        "server_id": self.server_id
                    }))

                    response = json.loads(await peer.recv())

                    if response.get("type") != "peer_hello_ack":
                        raise ConnectionError("Peer handshake failed")
                    
                    async with self.peer_lock:
                        self.peer = peer

                    print(
                        f"Server {self.server_id} connected "
                        f"to its peer"
                    )

                    #Send current user list
                    await self.send_presence_to_peer()

                    #listen for messages from the peer
                    async for raw_message in peer:
                        try:
                            data = json.loads(raw_message)
                            await self.handle_peer_message(data)

                        except json.JSONDecodeError:
                            print("Invalid JSON received from peer")

            except asyncio.CancelledError:
                raise

            except Exception as error:
                print(f"Peer connection error: {error}")

            finally:
                async with self.peer_lock:
                    self.peer = None

            if self.running:
                print("Retrying peer connection in 3 seconds...")
                await asyncio.sleep(3)

    #----------------------------------------------------------
    # 6. HANDLE MESSAGES FROM THE OTHER SERVER
    #----------------------------------------------------------

    async def handle_peer_message(self, data):
        message_type = data.get("type")

        if message_type == "chat":
            message_id = data.get("message_id")

            if not message_id:
                return

            #Prevent duplicate message delivery
            if message_id in self.seen_messages:
                return

            self.seen_messages.add(message_id)

            print(
                f"Received message from server "
                f"{data.get('server_id')}"
            )

            #Deliver to local users only
            # Do not forward it back to the peer.
            await self.broadcast_local(data)

        elif message_type == "presence":
            users = data.get("users", [])

            self.remote_users = {
                user["username"]: user
                for user in users
                if isinstance(user, dict)
                and "username" in user 
                and "server_id" in user
            }

            await self.broadcast_local({
                "type": "user_list",
                "users": self.get_all_users()
            })

    #----------------------------------------------------------
    # 7. FORWARD MESSAGES TO THE PEER
    #----------------------------------------------------------

    async def forward_message(self, message):
        async with self.peer_lock:
            peer = self.peer

        if peer is None:
            print("Peer is unavailable. Message was not forwarded. ")
            return

        try:
            await peer.send(json.dumps(message))

        except websockets.exceptions.ConnectionClosed:
            print("Could not forward message: peer disconnected")

    #----------------------------------------------------------
    # 8. USER PRESENCE MANAGEMENT
    #----------------------------------------------------------
    
    def get_all_users(self):
        local_users = [
            {
                "username": username,
                "server_id": self.server_id
            }
            for username in self.clients.values()
        ]

        return local_users + list(self.remote_users.values())

    async def sync_presence(self):
        users = self.get_all_users()

        #Broadcast the complete user list locally 
        await self.broadcast_local({
            "type": "user_list",
            "users": users
        })

        #Share this server's users with its peer
        await self.send_presence_to_peer()

    async def send_presence_to_peer(self):
        local_users = [
            {
                "username": username,
                "server_id": self.server_id
            }
            for username in self.clients.values()
        ]

        message = {
            "type": "presence",
            "users": local_users
        }

        async with self.peer_lock:
            peer = self.peer

        if peer is not None:
            try:
                await peer.send(json.dumps(message))

            except websockets.exceptions.ConnectionClosed:
                print("Unable to synchronize presence")

    #----------------------------------------------------------
    # 9. SHUTDOWN
    #----------------------------------------------------------

    async def stop(self):
        self.running = False

        async with self.peer_lock:
            peer = self.peer
            self.peer = None

        if peer is not None:
            await peer.close()

        print(f"Server {self.server_id} stopped")

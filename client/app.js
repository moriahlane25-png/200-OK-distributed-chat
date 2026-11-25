
// =========================
// 1. DOM ELEMENTS
// =========================

const loginScreen = document.getElementById("login-screen");
const chatScreen = document.getElementById("chat-screen");

const loginForm = document.getElementById("login-form");
const usernameInput = document.getElementById("username");
const serverSelect = document.getElementById("server-select");

const currentUser = document.getElementById("current-user");
const currentServer = document.getElementById("current-server");
const connectionStatus = document.getElementById("connection-status");

const chatFeed = document.getElementById("chat-feed");
const messageForm = document.getElementById("message-form");
const messageInput = document.getElementById("message-input");

const onlineUsers = document.getElementById("online-users");
const logoutButton = document.getElementById("logout-button");


// =========================
// 2. APPLICATION VARIABLES
// =========================

let username = "";
let selectedServer = "";
let socket = null;

let manualLogout = false;
let hasConnected = false;

let retryCount = 0;
let reconnectTimer = null;
let connectionTimer = null;

let messageHistory = [];
let seenMessageIds = new Set();

const MAX_RETRIES_PER_SERVER = 2;
const CONNECTION_TIMEOUT = 8000;

// Three server addresses.
// Update these if your teammates choose different ports.

const servers = {
    server1: "ws://localhost:8765",
    server2: "ws://localhost:8766",
    server3: "ws://localhost:8767"
};

const serverNames = ["server1", "server2", "server3"];

let serverIndex = 0;


// =========================
// 3. CONNECTION STATUS
// =========================

function updateConnectionStatus(message, status) {

    connectionStatus.textContent = message;

    connectionStatus.className =
        "connection-status " + status;

}


// =========================
// 4. LOGIN
// =========================

loginForm.addEventListener("submit", function(event) {

    event.preventDefault();

    username = usernameInput.value.trim();
    selectedServer = serverSelect.value;

    if (!username || username.length > 30) {
        alert("Username must be between 1 and 30 characters.");
        return;
    }

    if (!servers[selectedServer]) {
        alert("Please select a valid server.");
        return;
    }

    // Reset connection and message information.

    manualLogout = false;
    hasConnected = false;

    retryCount = 0;

    clearTimeout(reconnectTimer);
    clearTimeout(connectionTimer);

    serverIndex = serverNames.indexOf(selectedServer);

    messageHistory = [];
    seenMessageIds.clear();

    chatFeed.innerHTML = "";
    onlineUsers.innerHTML = "";

    // Update chat header.

    currentUser.textContent = "User: " + username;

    currentServer.textContent = "Server: " + selectedServer;

    updateConnectionStatus("Connecting...", "connecting");

    // Display chat screen.

    loginScreen.classList.add("hidden");
    chatScreen.classList.remove("hidden");

    connectToServer();

});


// =========================
// 5. WEBSOCKET CONNECTION
// =========================

function connectToServer() {

    if (manualLogout) return;

    clearTimeout(connectionTimer);

    const serverName = serverNames[serverIndex];
    const serverAddress = servers[serverName];

    selectedServer = serverName;

    currentServer.textContent = "Server: " + serverName;

    let newSocket;

    try {

        newSocket = new WebSocket(serverAddress);

        socket = newSocket;

    } catch (error) {

        console.error("Connection error:", error);

        handleConnectionFailure();

        return;

    }

    // Detect a connection that takes too long.

    connectionTimer = setTimeout(function() {

        if (
            socket === newSocket &&
            newSocket.readyState !== WebSocket.OPEN
        ) {

            newSocket.close();

        }

    }, CONNECTION_TIMEOUT);


    // When connection opens.

    newSocket.addEventListener("open", function() {

        if (socket !== newSocket || manualLogout) return;

        clearTimeout(connectionTimer);

        // Match node.py's join format.

        newSocket.send(JSON.stringify({
            type: "join",
            username: username
        }));

    });


    // Receive messages from the server.

    newSocket.addEventListener("message", function(event) {

        if (socket !== newSocket) return;

        try {

            const data = JSON.parse(event.data);

            handleServerMessage(data);

        } catch (error) {

            console.error("Invalid server message:", error);

        }

    });


    // Connection error.

    newSocket.addEventListener("error", function(error) {

        console.error("WebSocket error:", error);

        // The close event handles reconnection.

    });


    // Connection closed.

    newSocket.addEventListener("close", function() {

        if (socket !== newSocket || manualLogout) return;

        clearTimeout(connectionTimer);

        socket = null;

        handleConnectionFailure();

    });

}


// =========================
// 6. RECONNECTION AND FAILOVER
// =========================

function handleConnectionFailure() {

    if (manualLogout) return;

    clearTimeout(reconnectTimer);

    // Update connection status.

    if (hasConnected) {

        updateConnectionStatus("Reconnecting...", "reconnecting");

    } else {

        updateConnectionStatus("Connecting...", "connecting");

    }

    // Retry the current server first.

    if (retryCount < MAX_RETRIES_PER_SERVER) {

        retryCount++;

        const delay = retryCount * 2000;

        reconnectTimer = setTimeout(function() {

            connectToServer();

        }, delay);

    } else {

        // Current server failed.
        // Move to the next server.

        retryCount = 0;

        serverIndex = (serverIndex + 1) % serverNames.length;

        const nextServer = serverNames[serverIndex];

        selectedServer = nextServer;

        currentServer.textContent = "Server: " + nextServer;

        reconnectTimer = setTimeout(function() {

            connectToServer();

        }, 1000);

    }

}


// =========================
// 7. HANDLE SERVER MESSAGES
// =========================

function handleServerMessage(data) {

    // Successful username registration.

    if (data.type === "connected") {

        hasConnected = true;

        retryCount = 0;

        selectedServer = data.server_id || selectedServer;

        currentServer.textContent = "Server: " + selectedServer;

        updateConnectionStatus("Connected", "connected");

    }

    // Incoming chat message.

    else if (data.type === "chat") {

        addChatMessage(data);

    }

    // Updated online user list.

    else if (data.type === "user_list") {

        updateOnlineUsers(data.users || []);

    }

    else {

        console.log("Unknown server message:", data);

    }

}


// =========================
// 8. MESSAGE ORDERING
// =========================

function addChatMessage(data) {

    // Prevent duplicate message delivery.

    if (data.message_id && seenMessageIds.has(data.message_id)) {
        return;
    }

    if (data.message_id) {
        seenMessageIds.add(data.message_id);
    }

    messageHistory.push(data);

    renderChatFeed();

}


function renderChatFeed() {

    chatFeed.innerHTML = "";

    // Sort incoming messages by timestamp.

    messageHistory.sort(function(a, b) {

        const timeDifference =
            (a.timestamp || 0) - (b.timestamp || 0);

        if (timeDifference !== 0) {
            return timeDifference;
        }

        // Use sequence numbers as a tie-breaker
        // when messages originate from the same server.

        if (a.server_id === b.server_id) {

            return (a.sequence || 0) - (b.sequence || 0);

        }

        // Tie-breaker for messages from different servers.

        return String(a.server_id).localeCompare(String(b.server_id));

    });


    // Display chat messages only.

    messageHistory.forEach(function(messageData) {

        const element = document.createElement("div");

        element.classList.add("chat-message");

        const sender = document.createElement("strong");

        sender.textContent = messageData.sender + ": ";

        const message = document.createElement("span");

        message.textContent = messageData.message;

        element.appendChild(sender);
        element.appendChild(message);

        chatFeed.appendChild(element);

    });

    chatFeed.scrollTop = chatFeed.scrollHeight;

}


// =========================
// 9. SEND CHAT MESSAGES
// =========================

messageForm.addEventListener("submit", function(event) {

    event.preventDefault();

    const message = messageInput.value.trim();

    if (!message) return;

    if (socket && socket.readyState === WebSocket.OPEN) {

        // Match node.py's chat format.

        try {

            socket.send(JSON.stringify({
                type: "chat",
                message: message
            }));

            messageInput.value = "";

        } catch (error) {

            console.error("Message sending failed:", error);

            updateConnectionStatus("Reconnecting...", "reconnecting");

        }

    } else {

        updateConnectionStatus("Reconnecting...", "reconnecting");

    }

});


// =========================
// 10. ONLINE USERS SIDEBAR
// =========================

function updateOnlineUsers(users) {

    onlineUsers.innerHTML = "";

    users.forEach(function(user) {

        const userElement = document.createElement("div");

        userElement.classList.add("online-user");

        const nameElement = document.createElement("strong");

        nameElement.textContent = user.username;

        const serverElement = document.createElement("small");

        serverElement.textContent = "Server: " + user.server_id;

        userElement.appendChild(nameElement);
        userElement.appendChild(serverElement);

        onlineUsers.appendChild(userElement);

    });

}


// =========================
// 11. LOGOUT
// =========================

logoutButton.addEventListener("click", function() {

    manualLogout = true;

    // Cancel scheduled reconnections.

    clearTimeout(reconnectTimer);
    clearTimeout(connectionTimer);

    if (socket) {

        const oldSocket = socket;

        socket = null;

        oldSocket.close();

    }

    // Reset application state.

    username = "";
    selectedServer = "";

    retryCount = 0;
    serverIndex = 0;

    hasConnected = false;

    messageHistory = [];
    seenMessageIds.clear();

    // Return to login screen.

    chatScreen.classList.add("hidden");
    loginScreen.classList.remove("hidden");

    usernameInput.value = "";
    messageInput.value = "";

    chatFeed.innerHTML = "";
    onlineUsers.innerHTML = "";

    updateConnectionStatus("Disconnected", "disconnected");

});

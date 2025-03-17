/**
 * Chat.js - Contract analysis chat functionality
 * Integrates with WebSocketManager for real-time communication
 */
document.addEventListener("DOMContentLoaded", function() {
    console.log("Chat.js initialized ✅");

    // Store DOM references
    const elements = {
        outputElement: document.getElementById("output"),
        messageInput: document.getElementById("messageInput"),
        sendButton: document.getElementById("sendButton"),
        chatMessages: document.getElementById("chat-messages"),
        contractIdElement: document.getElementById("CONTRACT_ID")
    };

    // Function to set up all chat functionality
    function initializeChat() {
        if (!window.WebSocketInstance) {
            console.warn("WebSocketInstance not available yet");
            return false;
        }

        // Listen for WebSocket messages
        window.WebSocketInstance.on("message", (data) => {
            console.log("New WebSocket Message:", data);
            handleNewMessage(data);
        });

        // Listen for connection events
        window.WebSocketInstance.on("open", () => {
            console.log("WebSocket connection established");
            updateConnectionStatus(true);
        });

        window.WebSocketInstance.on("close", () => {
            console.log("WebSocket connection closed");
            updateConnectionStatus(false);
        });

        window.WebSocketInstance.on("error", (error) => {
            console.error("WebSocket error:", error);
            updateConnectionStatus(false, "Connection error");
        });

        window.WebSocketInstance.on("max_reconnect_failed", () => {
            updateConnectionStatus(false, "Could not establish connection");
        });

        return true;
    }

    // Update UI based on connection status
    function updateConnectionStatus(isConnected, errorMessage = null) {
        const statusElement = document.getElementById("connection-status");
        if (statusElement) {
            statusElement.className = isConnected ? "text-success" : "text-danger";
            statusElement.innerHTML = isConnected 
                ? '<i class="fas fa-check-circle"></i> Connected'
                : `<i class="fas fa-exclamation-triangle"></i> ${errorMessage || 'Disconnected'}`;
        }
        
        // Update send button state
        if (elements.sendButton) {
            elements.sendButton.disabled = !isConnected;
        }
    }

    // Handle incoming messages
    function handleNewMessage(data) {
        if (!data || !data.message) return;
        
        // Display in output element if it exists
        if (elements.outputElement) {
            elements.outputElement.innerText += `\n${data.message}`;
        }
        
        // Add to chat UI if chat messages container exists
        if (elements.chatMessages) {
            const messageElement = document.createElement("div");
            messageElement.className = "message-bubble received";
            messageElement.innerHTML = `
                <div class="message-content">${data.message}</div>
                <div class="message-time">${new Date().toLocaleTimeString()}</div>
            `;
            elements.chatMessages.appendChild(messageElement);
            elements.chatMessages.scrollTop = elements.chatMessages.scrollHeight;
        }
    }

    // Function to send messages
    function sendMessage() {
        if (!elements.messageInput) {
            console.warn("Message input field not found in DOM.");
            return;
        }
        
        const message = elements.messageInput.value.trim();
        if (!message) return;
        
        if (window.WebSocketInstance && window.WebSocketInstance.sendMessage({ "message": message })) {
            // Message sent successfully
            elements.messageInput.value = "";  // Clear input after sending
            
            // Add user message to chat UI if chat messages container exists
            if (elements.chatMessages) {
                const messageElement = document.createElement("div");
                messageElement.className = "message-bubble sent";
                messageElement.innerHTML = `
                    <div class="message-content">${message}</div>
                    <div class="message-time">${new Date().toLocaleTimeString()}</div>
                `;
                elements.chatMessages.appendChild(messageElement);
                elements.chatMessages.scrollTop = elements.chatMessages.scrollHeight;
            }
        } else {
            console.warn("Failed to send message - WebSocket not connected");
            // Show error message to user
            if (elements.chatMessages) {
                const errorElement = document.createElement("div");
                errorElement.className = "alert alert-danger";
                errorElement.innerText = "Failed to send message. Please try again.";
                elements.chatMessages.appendChild(errorElement);
                
                // Remove error after 3 seconds
                setTimeout(() => {
                    errorElement.remove();
                }, 3000);
            }
        }
    }

    // Try to initialize immediately in case WebSocketInstance is already available
    if (!initializeChat()) {
        // If not available, listen for the custom event
        document.addEventListener('websocket-ready', function() {
            console.log("WebSocketInstance is now ready, initializing chat");
            initializeChat();
        });
    }

    // Attach event to button if it exists
    if (elements.sendButton) {
        elements.sendButton.addEventListener("click", sendMessage);
    } else {
        console.warn("Send button not found in DOM.");
    }

    // Also allow Enter key to send message
    if (elements.messageInput) {
        elements.messageInput.addEventListener("keydown", function(e) {
            if (e.key === "Enter" && !e.shiftKey) {
                e.preventDefault();
                sendMessage();
            }
        });
    }
});
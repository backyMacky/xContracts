import WebSocketManager from "./websocket.js";

// Get the contract ID dynamically from the page
const contractId = document.getElementById("CONTRACT_ID") ? 
                   document.getElementById("CONTRACT_ID").value : 
                   window.CONTRACT_ID || "default";
                   
// Check if we already have a WebSocket manager from ext_websocket.js
let WebSocket;
if (window.wsManager && typeof window.wsManager.sendMessage === 'function') {
    console.log("Using existing WebSocket manager from ext_websocket.js");
    WebSocket = window.wsManager;
} else {
    console.log("Creating new WebSocket manager");
    // Only auto-connect if we have a valid contract ID
    const hasValidContract = contractId && contractId !== "default";
    WebSocket = new WebSocketManager(contractId, {
        autoConnect: hasValidContract,
        reconnectOnFailure: hasValidContract
    });
    
    if (!hasValidContract) {
        console.log("No valid contract ID available - WebSocket connections disabled");
    }
}

// Wait until DOM is fully loaded
document.addEventListener("DOMContentLoaded", function () {
    console.log("Chat.js initialized ✅");
    console.log("Using contract ID:", contractId);

    // Check if this page uses chat functionality
    const hasChatFunctionality = document.getElementById("output") || 
                                document.getElementById("messageInput") || 
                                document.getElementById("sendButton") ||
                                document.getElementById("chat-messages");
    
    // Only set up chat if elements exist
    if (hasChatFunctionality) {
        // Listen for WebSocket messages
        WebSocket.on("message", (data) => {
            console.log("New WebSocket Message:", data);
            const outputElement = document.getElementById("output");
            if (outputElement) {
                outputElement.innerText += `\n${data.message}`;
            } else {
                console.debug("Output element not found in DOM - this may be expected on this page.");
            }
        });

        // Function to send messages
        function sendMessage() {
            const messageInput = document.getElementById("messageInput");
            if (messageInput) {
                const message = messageInput.value.trim();
                if (message) {
                    WebSocket.sendMessage({ "message": message });
                    messageInput.value = "";  // Clear input after sending
                }
            } else {
                console.debug("Message input field not found in DOM - this may be expected on this page.");
            }
        }

        // Attach event to button (prevent errors if button doesn't exist)
        const sendButton = document.getElementById("sendButton");
        if (sendButton) {
            sendButton.addEventListener("click", sendMessage);
        } else {
            console.debug("Send button not found in DOM - this may be expected on this page.");
        }
    } else {
        console.log("Chat functionality not used on this page - skipping initialization");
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
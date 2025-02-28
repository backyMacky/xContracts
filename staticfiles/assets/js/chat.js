import WebSocketInstance from "./websocket.js";

// Set a contract ID dynamically (or fetch it from the page)
const contractId = "12345";  // Replace with the actual contract ID
const WebSocket = new WebSocketInstance(contractId);

// Wait until DOM is fully loaded
document.addEventListener("DOMContentLoaded", function () {
    console.log("Chat.js initialized ✅");

    // Listen for WebSocket messages
    WebSocket.on("message", (data) => {
        console.log("New WebSocket Message:", data);
        const outputElement = document.getElementById("output");
        if (outputElement) {
            outputElement.innerText += `\n${data.message}`;
        } else {
            console.warn("Output element not found in DOM.");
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
            console.warn("Message input field not found in DOM.");
        }
    }

    // Attach event to button (prevent errors if button doesn't exist)
    const sendButton = document.getElementById("sendButton");
    if (sendButton) {
        sendButton.addEventListener("click", sendMessage);
    } else {
        console.warn("Send button not found in DOM.");
    }
});

class WebSocketManager {
    constructor(contractId = null) {
        this.contractId = contractId || "default";  // Set a default if not provided
        this.url = `${window.location.protocol === "https:" ? "wss://" : "ws://"}${window.location.host}/ws/metadata/${this.contractId}/`;
        this.socket = null;
        this.eventHandlers = {};
        this.connect();
    }

    connect() {
        this.socket = new WebSocket(this.url);

        this.socket.onopen = () => {
            console.log("WebSocket Connected ✅");
            this.triggerEvent("open");
        };

        this.socket.onmessage = (event) => {
            this.triggerEvent("message", JSON.parse(event.data));
        };

        this.socket.onclose = () => {
            console.warn("WebSocket Disconnected! Reconnecting in 3 seconds...");
            setTimeout(() => this.connect(), 3000);
        };

        this.socket.onerror = (error) => {
            console.error("WebSocket Error:", error);
            this.triggerEvent("error", error);
        };
    }

    sendMessage(message) {
        if (this.socket.readyState === WebSocket.OPEN) {
            this.socket.send(JSON.stringify(message));
        } else {
            console.warn("WebSocket is not connected. Message not sent.");
        }
    }

    on(event, callback) {
        if (!this.eventHandlers[event]) this.eventHandlers[event] = [];
        this.eventHandlers[event].push(callback);
    }

    triggerEvent(event, data = null) {
        if (this.eventHandlers[event]) {
            this.eventHandlers[event].forEach(callback => callback(data));
        }
    }
}

// ✅ Ensure the WebSocket is initialized with a valid contract ID
const contractId = "12345";  // Replace with the actual contract ID or dynamically fetch it
const WebSocketInstance = new WebSocketManager(contractId);

export default WebSocketInstance;

/**
 * WebSocketManager Class
 * Handles WebSocket connections with automatic reconnection.
 */
class WebSocketManager {
    constructor(contractId = null, options = {}) {
        this.contractId = contractId || "default";  // Set a default if not provided
        this.url = `${window.location.protocol === "https:" ? "wss://" : "ws://"}${window.location.host}/ws/metadata/${this.contractId}/`;
        this.socket = null;
        this.eventHandlers = {};
        this.options = {
            autoConnect: options.autoConnect !== undefined ? options.autoConnect : true,
            reconnectOnFailure: options.reconnectOnFailure !== undefined ? options.reconnectOnFailure : true,
            reconnectInterval: options.reconnectInterval || 3000
        };
        
        // Only connect if we have a valid contract ID and autoConnect is true
        if (this.options.autoConnect && this.contractId !== "default") {
            this.connect();
        } else if (this.contractId === "default") {
            console.log("No valid contract ID provided. WebSocket connection not established.");
        }
    }

    /**
     * Establish WebSocket connection with error handling
     */
    connect() {
        // Don't connect if contract ID is default
        if (this.contractId === "default") {
            console.log("Cannot connect WebSocket with 'default' contract ID.");
            return;
        }
        
        try {
            this.socket = new WebSocket(this.url);

            this.socket.onopen = () => {
                console.log("WebSocket Connected ✅");
                this.triggerEvent("open");
            };

            this.socket.onmessage = (event) => {
                this.triggerEvent("message", JSON.parse(event.data));
            };

            this.socket.onclose = () => {
                console.warn("WebSocket Disconnected!");
                
                if (this.options.reconnectOnFailure) {
                    console.log(`Reconnecting in ${this.options.reconnectInterval/1000} seconds...`);
                    setTimeout(() => this.connect(), this.options.reconnectInterval);
                }
            };

            this.socket.onerror = (error) => {
                console.error("WebSocket Error:", error);
                this.triggerEvent("error", error);
            };
        } catch (e) {
            console.error("Error creating WebSocket:", e);
        }
    }

    sendMessage(message) {
        if (!this.socket) {
            console.warn("WebSocket is not initialized. Message not sent.");
            return;
        }
        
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

    /**
     * Trigger event handlers
     * @param {string} event - Event name to trigger
     * @param {*} data - Event data
     */
    triggerEvent(event, data = null) {
        if (this.eventHandlers[event]) {
            this.eventHandlers[event].forEach(callback => callback(data));
        }
    }
    
    // Add a method to manually connect later if needed
    manualConnect() {
        if (!this.socket || this.socket.readyState === WebSocket.CLOSED) {
            this.connect();
        }
    }
    
    // Add a close method to properly clean up
    close() {
        if (this.socket) {
            this.socket.close();
        }
    }
}

// Make it available globally instead of using ES6 export
window.WebSocketManager = WebSocketManager;

// Also add ES6 export
export default WebSocketManager;

// Don't initialize a default instance - let individual pages handle this
// with their specific contract IDs

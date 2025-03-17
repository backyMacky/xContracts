/**
 * WebSocketManager Class
 * Handles WebSocket connections with automatic reconnection.
 */
class WebSocketManager {
    /**
     * Initialize WebSocket connection
     * @param {string} contractId - The contract ID to connect to, defaults to value from DOM if available
     */
    constructor(contractId = null) {
        // Try to get contract ID from the DOM if not explicitly provided
        if (!contractId) {
            const contractIdElement = document.getElementById('CONTRACT_ID');
            contractId = contractIdElement ? contractIdElement.value : 'default';
        }
        
        this.contractId = contractId;
        this.url = `${window.location.protocol === "https:" ? "wss://" : "ws://"}${window.location.host}/ws/metadata/${this.contractId}/`;
        this.socket = null;
        this.eventHandlers = {};
        this.reconnectAttempts = 0;
        this.maxReconnectAttempts = 5;
        this.reconnectInterval = 3000; // 3 seconds
        
        // Connection state
        this.isConnecting = false;
        
        // Connect immediately
        this.connect();
    }

    /**
     * Establish WebSocket connection with error handling
     */
    connect() {
        if (this.isConnecting) return;
        
        this.isConnecting = true;
        
        try {
            this.socket = new WebSocket(this.url);
            
            this.socket.onopen = () => {
                console.log(`WebSocket Connected to ${this.contractId} ✅`);
                this.reconnectAttempts = 0;
                this.isConnecting = false;
                this.triggerEvent("open");
            };
            
            this.socket.onmessage = (event) => {
                try {
                    const data = JSON.parse(event.data);
                    this.triggerEvent("message", data);
                } catch (error) {
                    console.error("Error parsing WebSocket message:", error);
                    this.triggerEvent("error", {
                        type: "parse_error",
                        message: "Failed to parse message data",
                        originalError: error
                    });
                }
            };
            
            this.socket.onclose = (event) => {
                this.isConnecting = false;
                
                if (this.reconnectAttempts < this.maxReconnectAttempts) {
                    console.warn(`WebSocket Disconnected! Reconnecting in ${this.reconnectInterval/1000} seconds... (Attempt ${this.reconnectAttempts + 1}/${this.maxReconnectAttempts})`);
                    this.reconnectAttempts++;
                    setTimeout(() => this.connect(), this.reconnectInterval);
                } else {
                    console.error("Max reconnection attempts reached. WebSocket connection failed.");
                    this.triggerEvent("max_reconnect_failed");
                }
                
                this.triggerEvent("close", event);
            };
            
            this.socket.onerror = (error) => {
                console.error("WebSocket Error:", error);
                this.triggerEvent("error", error);
            };
            
        } catch (e) {
            console.error("Error initializing WebSocket:", e);
            this.isConnecting = false;
            setTimeout(() => this.connect(), this.reconnectInterval);
        }
    }

    /**
     * Send message via WebSocket
     * @param {Object} message - The message to send
     * @returns {boolean} - Whether the message was sent
     */
    sendMessage(message) {
        if (!this.socket) {
            console.warn("Socket not initialized. Message not sent.");
            return false;
        }
        
        if (this.socket.readyState === WebSocket.OPEN) {
            try {
                this.socket.send(JSON.stringify(message));
                return true;
            } catch (error) {
                console.error("Error sending message:", error);
                return false;
            }
        } else {
            console.warn(`WebSocket is not connected (State: ${this.getReadyStateString()}). Message not sent.`);
            return false;
        }
    }

    /**
     * Get human-readable WebSocket state
     * @returns {string} - Current WebSocket state
     */
    getReadyStateString() {
        if (!this.socket) return "UNINITIALIZED";
        
        const states = {
            0: "CONNECTING",
            1: "OPEN",
            2: "CLOSING",
            3: "CLOSED"
        };
        
        return states[this.socket.readyState] || "UNKNOWN";
    }

    /**
     * Register event handler
     * @param {string} event - Event name to listen for
     * @param {Function} callback - Callback function
     */
    on(event, callback) {
        if (!this.eventHandlers[event]) {
            this.eventHandlers[event] = [];
        }
        this.eventHandlers[event].push(callback);
    }

    /**
     * Trigger event handlers
     * @param {string} event - Event name to trigger
     * @param {*} data - Event data
     */
    triggerEvent(event, data = null) {
        if (this.eventHandlers[event]) {
            this.eventHandlers[event].forEach(callback => {
                try {
                    callback(data);
                } catch (error) {
                    console.error(`Error executing ${event} handler:`, error);
                }
            });
        }
    }
    
    /**
     * Manually close the connection
     */
    close() {
        if (this.socket) {
            this.socket.close();
        }
    }
}

// Create a global instance that can be accessed by other scripts
window.WebSocketInstance = null;

document.addEventListener("DOMContentLoaded", function() {
    // Get contract ID from the page if available
    const contractIdElement = document.getElementById('CONTRACT_ID');
    const contractId = contractIdElement ? contractIdElement.value : null;
    
    // Initialize WebSocket with contract ID
    window.WebSocketInstance = new WebSocketManager(contractId);
    console.log("WebSocket initialized with contract ID:", window.WebSocketInstance.contractId);
    
    // Dispatch a custom event to notify other scripts that WebSocketInstance is ready
    document.dispatchEvent(new CustomEvent('websocket-ready'));
});
/**
 * Enhanced WebSocket Manager with heartbeat and reconnection
 * Handles WebSocket connections for contract extraction
 */
class EnhancedWebSocketManager {
    constructor(contractId = null, options = {}) {
        this.contractId = contractId || "default";
        
        // Numeric ID validation regex
        this.idRegex = /^\d+$/;
        
        // Better validation: Don't attempt to connect with invalid contract IDs
        if (this.contractId === "default" || this.contractId === "undefined" || this.contractId === "" || !this.contractId) {
            console.warn(`[WebSocket] No valid contract ID provided (${this.contractId}). WebSocket connection will not be established.`);
            this.url = null;
            this.isValid = false;
        } else if (!this.idRegex.test(this.contractId)) {
            console.warn(`[WebSocket] Invalid contract ID format (${this.contractId}). Must be a numeric ID.`);
            this.url = null;
            this.isValid = false;
        } else {
            // Ensure we handle the contract ID correctly
            const contractIdParam = this.contractId;
            this.url = `${window.location.protocol === "https:" ? "wss://" : "ws://"}${window.location.host}/ws/metadata/${contractIdParam}/`;
            this.isValid = true;
            console.log(`[WebSocket] Constructed WebSocket URL: ${this.url}`);
        }
        
        this.socket = null;
        this.eventHandlers = {};
        this.reconnectAttempts = 0;
        this.maxReconnectAttempts = options.maxReconnectAttempts || 20;
        this.reconnectInterval = options.reconnectInterval || 5000;
        this.heartbeatInterval = options.heartbeatInterval || 120000; // 120 seconds
        this.heartbeatTimer = null;
        this.connectionTimeout = options.connectionTimeout || 120000; // Increased from 10s to 20s
        this.connectionTimer = null;
        this.isConnecting = false;
        this.isNavigating = false; // Flag to track page navigation
        
        // Connect immediately only if we have a valid contract ID
        if (this.isValid) {
            this.connect();
        }
        
        // Setup navigation detection
        window.addEventListener('beforeunload', () => {
            this.isNavigating = true;
            this.close(true); // Close the connection cleanly before navigation
            console.log(`[WebSocket] Page navigation detected, closing connection cleanly`);
        });
    }

    connect() {
        if (!this.isValid) {
            console.warn(`[WebSocket] Cannot connect - invalid contract ID`);
            return;
        }
        
        if (this.isConnecting) {
            console.log(`[WebSocket] Already attempting to connect - skipping duplicate connect call`);
            return;
        }
        
        this.isConnecting = true;
        console.log(`[WebSocket] Connecting to ${this.url}`);
        
        try {
            this.socket = new WebSocket(this.url);
            
            // Set connection timeout
            this.connectionTimer = setTimeout(() => {
                if (this.isConnecting) {
                    console.warn(`[WebSocket] Connection timeout after ${this.connectionTimeout}ms`);
                    this.socket.close();
                }
            }, this.connectionTimeout);
            
            this.socket.onopen = () => {
                clearTimeout(this.connectionTimer);
                this.isConnecting = false;
                this.reconnectAttempts = 0;
                console.log(`[WebSocket] Connected successfully`);
                this.startHeartbeat();
                this.triggerEvent("connected");
            };
            
            this.socket.onmessage = (event) => {
                try {
                    const data = JSON.parse(event.data);
                    console.debug(`[WebSocket] Message received`, data);
                    
                    // If this is a heartbeat response, don't propagate
                    if (data.type === 'heartbeat') {
                        console.debug(`[WebSocket] Heartbeat response received`);
                        return;
                    }
                    
                    if (data.type === 'connection_established') {
                        console.log(`[WebSocket] Connection confirmed for contract ID: ${data.contract_id}`);
                    }
                    
                    this.triggerEvent("message", data);
                } catch (e) {
                    console.error(`[WebSocket] Error parsing message: ${e.message}`, event.data);
                }
            };
            
            this.socket.onclose = (event) => {
                clearTimeout(this.connectionTimer);
                this.isConnecting = false;
                this.stopHeartbeat();
                
                console.warn(`[WebSocket] Connection closed: Code ${event.code}, Reason: ${event.reason}, Clean: ${event.wasClean}`);
                
                this.triggerEvent("close", event);
                this.reconnect();
            };
            
            this.socket.onerror = (error) => {
                console.error(`[WebSocket] Connection error`, error);
                this.triggerEvent("error", error);
                
                // Clear connection timeout as the onerror will be followed by onclose
                clearTimeout(this.connectionTimer);
                this.isConnecting = false;
            };
        } catch (e) {
            console.error(`[WebSocket] Error creating WebSocket connection: ${e.message}`);
            this.isConnecting = false;
            this.reconnect();
        }
    }
    
    reconnect(delay = null) {
        if (this.reconnectAttempts >= this.maxReconnectAttempts) {
            console.warn(`[WebSocket] Max reconnection attempts (${this.maxReconnectAttempts}) reached`);
            this.triggerEvent("max_reconnect_attempts_reached");
            return;
        }
        
        this.reconnectAttempts++;
        const actualDelay = delay || this.reconnectInterval;
        
        console.log(`[WebSocket] Scheduling reconnection attempt ${this.reconnectAttempts}/${this.maxReconnectAttempts} in ${actualDelay}ms`);
        
        setTimeout(() => {
            // Check again if we're navigating away before attempting reconnect
            if (this.isNavigating) {
                console.log(`[WebSocket] Skipping scheduled reconnection as page is navigating away`);
                return;
            }
            
            if (this.socket && this.socket.readyState !== WebSocket.CLOSED) {
                try {
                    this.socket.close();
                } catch (e) {
                    console.warn(`[WebSocket] Error closing socket before reconnect: ${e.message}`);
                }
            }
            this.connect();
        }, actualDelay);
    }
    
    startHeartbeat() {
        this.stopHeartbeat(); // Clear any existing heartbeat
        
        console.debug(`[WebSocket] Starting heartbeat: interval ${this.heartbeatInterval}ms`);
        
        this.heartbeatTimer = setInterval(() => {
            if (this.socket && this.socket.readyState === WebSocket.OPEN) {
                console.debug(`[WebSocket] Sending heartbeat`);
                
                try {
                    this.sendMessage({ type: 'heartbeat', timestamp: new Date().toISOString() });
                } catch (e) {
                    console.error(`[WebSocket] Error sending heartbeat: ${e.message}`);
                }
            }
        }, this.heartbeatInterval);
    }
    
    stopHeartbeat() {
        if (this.heartbeatTimer) {
            clearInterval(this.heartbeatTimer);
            this.heartbeatTimer = null;
            console.debug(`[WebSocket] Heartbeat stopped`);
        }
    }
    
    sendMessage(message) {
        if (!this.socket) {
            console.warn(`[WebSocket] Cannot send message - no socket exists`);
            return false;
        }
        
        if (this.socket.readyState === WebSocket.OPEN) {
            try {
                const messageString = JSON.stringify(message);
                this.socket.send(messageString);
                console.debug(`[WebSocket] Message sent`, message);
                return true;
            } catch (e) {
                console.error(`[WebSocket] Error sending message: ${e.message}`, message);
                return false;
            }
        } else {
            console.warn(`[WebSocket] Cannot send message - socket not open (readyState: ${this.socket.readyState})`);
            return false;
        }
    }
    
    on(event, callback) {
        if (!this.eventHandlers[event]) this.eventHandlers[event] = [];
        this.eventHandlers[event].push(callback);
        return this; // Allow chaining
    }
    
    off(event, callback) {
        if (this.eventHandlers[event]) {
            if (callback) {
                this.eventHandlers[event] = this.eventHandlers[event].filter(cb => cb !== callback);
            } else {
                delete this.eventHandlers[event];
            }
        }
        return this; // Allow chaining
    }
    
    triggerEvent(event, data = null) {
        if (this.eventHandlers[event]) {
            this.eventHandlers[event].forEach(callback => {
                try {
                    callback(data);
                } catch (e) {
                    console.error(`[WebSocket] Error in ${event} event handler: ${e.message}`, e);
                }
            });
        }
    }
    
    close(isNavigating = false) {
        console.log(`[WebSocket] Manually closing connection ${isNavigating ? 'due to navigation' : ''}`);
        this.stopHeartbeat();
        
        if (isNavigating) {
            this.isNavigating = true;
        }
        
        if (this.socket) {
            try {
                // Use a clean close reason
                this.socket.close(1000, isNavigating ? 'Page navigation' : 'Manual close');
            } catch (e) {
                console.error(`[WebSocket] Error closing socket: ${e.message}`);
            }
            this.socket = null;
        }
        
        // Clear any pending reconnect timers
        if (this.reconnectTimer) {
            clearTimeout(this.reconnectTimer);
            this.reconnectTimer = null;
        }
        
        if (this.connectionTimer) {
            clearTimeout(this.connectionTimer);
            this.connectionTimer = null;
        }
    }
    
    getState() {
        return {
            readyState: this.socket ? this.socket.readyState : -1,
            reconnectAttempts: this.reconnectAttempts,
            isConnecting: this.isConnecting,
            url: this.url
        };
    }
}

// Export the WebSocketManager
window.EnhancedWebSocketManager = EnhancedWebSocketManager;
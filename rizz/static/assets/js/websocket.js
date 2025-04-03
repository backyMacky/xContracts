class WebSocketManager {
    constructor(contractId = null, options = {}) {
        this.contractId = contractId || "default";  // Set a default if not provided
        this.debug = (window.ContractDebug) ? window.ContractDebug : {
            log: (source, message, data) => { console.log(`[${source}] ${message}`, data || ''); },
            error: (source, message, error) => { console.error(`[${source}] ${message}`, error || ''); }
        };
        
        // Numeric ID validation regex
        this.idRegex = /^\d+$/;
        
        // Better validation of contract ID
        if (this.contractId === "undefined" || this.contractId === "" || !this.contractId) {
            this.debug.log('WS-BASIC', 'Invalid contract ID provided', this.contractId);
            this.contractId = "default";
        } else if (this.contractId !== "default" && !this.idRegex.test(this.contractId)) {
            this.debug.error('WS-BASIC', 'Invalid contract ID format. Must be a numeric ID', this.contractId);
            this.contractId = "default";
        }
        
        this.buildSocketUrl();
        this.socket = null;
        this.eventHandlers = {};
        this.options = {
            autoConnect: options.autoConnect !== undefined ? options.autoConnect : true,
            reconnectOnFailure: options.reconnectOnFailure !== undefined ? options.reconnectOnFailure : true,
            reconnectInterval: options.reconnectInterval || 3000,
            maxReconnectAttempts: options.maxReconnectAttempts || 5
        };
        
        this.reconnectAttempts = 0;
        this.isConnecting = false;
        
        // Only connect if we have a valid contract ID and autoConnect is true
        if (this.options.autoConnect && this.contractId !== "default") {
            this.debug.log('WS-BASIC', 'Auto-connecting WebSocket', { contractId: this.contractId, url: this.url });
            this.connect();
        } else if (this.contractId === "default") {
            this.debug.log('WS-BASIC', 'No valid contract ID provided. WebSocket connection not established.');
        }
    }
    
    buildSocketUrl() {
        // Ensure contractId is valid before building URL
        if (!this.contractId || this.contractId === "default" || this.contractId === "undefined") {
            console.error(`[WebSocket] Invalid contract ID for URL building: ${this.contractId}`);
            this.url = null;
            return null;
        }
        
        // Use the correct format matching your URL pattern
        this.url = `${window.location.protocol === "https:" ? "wss://" : "ws://"}${window.location.host}/ws/pages/${this.contractId}/`;
        
        console.log(`[WebSocket] Built WebSocket URL: ${this.url}`);
        return this.url;
    }

    updateContractId(newContractId) {
        if (!newContractId || newContractId === "default" || newContractId === "undefined" || newContractId === "") {
            this.debug.error('WS-BASIC', 'Cannot update to invalid contract ID', newContractId);
            return false;
        }
        
        if (this.contractId === newContractId) {
            this.debug.log('WS-BASIC', 'Contract ID unchanged', newContractId);
            return true;
        }
        
        this.debug.log('WS-BASIC', 'Updating contract ID', { 
            oldId: this.contractId, 
            newId: newContractId 
        });
        
        // Close existing connection if needed
        if (this.socket && this.socket.readyState !== WebSocket.CLOSED) {
            this.debug.log('WS-BASIC', 'Closing existing connection to update contract ID');
            this.close();
        }
        
        // Update the ID and URL
        this.contractId = newContractId;
        this.buildSocketUrl();
        
        // Reset connection state
        this.reconnectAttempts = 0;
        this.isConnecting = false;
        
        // Create new connection
        this.debug.log('WS-BASIC', 'Connecting with new contract ID', { 
            contractId: this.contractId, 
            url: this.url 
        });
        this.connect();
        
        return true;
    }

    // Update the WebSocket connect method in EnhancedWebSocketManager
connect() {
    if (this.contractId === "default") {
        console.warn(`[WebSocket] Cannot connect - no valid contract ID available`);
        this.triggerEvent("error", {message: "No valid contract ID available for WebSocket connection"});
        return;
    }
    
    if (!this.url) {
        this.buildSocketUrl();
    }
    
    if (this.isConnecting) {
        console.log(`[WebSocket] Already attempting to connect - skipping duplicate connect call`);
        return;
    }
    
    this.isConnecting = true;
    console.log(`[WebSocket] Connecting to ${this.url}`);
    
    try {
        // Clear any existing socket
        if (this.socket) {
            try {
                this.socket.close();
            } catch (e) {
                console.warn(`[WebSocket] Error closing existing socket: ${e.message}`);
            }
        }
        
        this.socket = new WebSocket(this.url);
        
        this.socket.onopen = () => {
            clearTimeout(this.connectionTimer);
            this.isConnecting = false;
            this.reconnectAttempts = 0;
            console.log(`[WebSocket] Connected successfully`);
            this.startHeartbeat();
            this.triggerEvent("connected");
            
            // Send an initial handshake message
            this.sendMessage({
                type: 'handshake',
                contract_id: this.contractId,
                client_info: {
                    timestamp: new Date().toISOString(),
                    url: window.location.href
                }
            });
        };
        
        this.socket.onmessage = (event) => {
            try {
                const data = JSON.parse(event.data);
                console.log(`[WebSocket] Message received`, data);
                this.triggerEvent("message", data);
            } catch (e) {
                console.error(`[WebSocket] Error parsing message:`, e);
                this.triggerEvent("error", {
                    message: "Error parsing WebSocket message",
                    details: e.message,
                    raw: event.data
                });
            }
        };
        
        this.socket.onclose = (event) => {
            this.isConnecting = false;
            this.stopHeartbeat();
            console.log(`[WebSocket] Connection closed`, {
                code: event.code,
                reason: event.reason,
                wasClean: event.wasClean
            });
            
            this.triggerEvent("disconnected", event);
            
            if (this.options.reconnectOnFailure && !this.isNavigating) {
                this.reconnect();
            }
        };
        
        this.socket.onerror = (error) => {
            console.error(`[WebSocket] Error:`, error);
            this.triggerEvent("error", error);
        };
        
        // Set connection timeout
        if (this.connectionTimer) clearTimeout(this.connectionTimer);
        this.connectionTimer = setTimeout(() => {
            if (this.isConnecting) {
                console.warn(`[WebSocket] Connection timeout after ${this.options.connectionTimeout}ms`);
                if (this.socket) {
                    try {
                        this.socket.close();
                    } catch (e) {
                        console.warn(`[WebSocket] Error closing timed out socket: ${e.message}`);
                    }
                }
                this.isConnecting = false;
                this.triggerEvent("timeout", {url: this.url, contractId: this.contractId});
                
                // Try to reconnect after timeout
                this.reconnect(1000);
            }
        }, this.options.connectionTimeout);
        
    } catch (e) {
        console.error(`[WebSocket] Error creating WebSocket connection: ${e.message}`);
        this.isConnecting = false;
        this.triggerEvent("error", {message: e.message, url: this.url});
        this.reconnect();
    }
}

    sendMessage(message) {
        if (!this.socket) {
            this.debug.error('WS-BASIC', 'WebSocket is not initialized. Message not sent.', message);
            return false;
        }
        
        if (this.socket.readyState === WebSocket.OPEN) {
            try {
                const messageJson = JSON.stringify(message);
                this.socket.send(messageJson);
                this.debug.log('WS-BASIC', 'Message sent successfully', message);
                return true;
            } catch (e) {
                this.debug.error('WS-BASIC', 'Error sending message', e);
                return false;
            }
        } else {
            this.debug.error('WS-BASIC', 'WebSocket is not connected. Message not sent.', {
                message,
                readyState: this.socket.readyState
            });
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
                    this.debug.error('WS-BASIC', `Error in ${event} event handler`, e);
                }
            });
        }
    }
    
    // Add a method to manually connect later if needed
    manualConnect() {
        if (!this.socket || this.socket.readyState === WebSocket.CLOSED) {
            this.connect();
            return true;
        }
        return false;
    }
    
    // Add a close method to properly clean up
    close() {
        if (this.socket) {
            try {
                this.socket.close(1000, "Manual close");
                this.debug.log('WS-BASIC', 'WebSocket manually closed');
            } catch (e) {
                this.debug.error('WS-BASIC', 'Error closing WebSocket', e);
            }
        }
        this.socket = null;
    }
    
    // Get current connection state
    getState() {
        return {
            contractId: this.contractId,
            url: this.url,
            readyState: this.socket ? this.socket.readyState : -1,
            reconnectAttempts: this.reconnectAttempts,
            isConnecting: this.isConnecting,
            options: this.options
        };
    }
}

// Make WebSocketManager available globally
window.WebSocketManager = WebSocketManager;

// Don't initialize a default instance - let individual pages handle this
// with their specific contract IDs
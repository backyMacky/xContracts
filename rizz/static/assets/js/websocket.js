// Modified version of websocket.js to fix connection issues and message duplication
class WebSocketManager {
    constructor(contractId = null, options = {}) {
        this.contractId = contractId || "default";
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
        
        this.socket = null;
        this.eventHandlers = {};
        this.options = {
            autoConnect: options.autoConnect !== undefined ? options.autoConnect : true,
            reconnectOnFailure: options.reconnectOnFailure !== undefined ? options.reconnectOnFailure : true,
            reconnectInterval: options.reconnectInterval || 3000,
            maxReconnectAttempts: options.maxReconnectAttempts || 2, // Reduced to 2 for faster fallback
            urlFormat: options.urlFormat || 'contracts', // Default to 'contracts' format
            heartbeatEnabled: true,  // Enable heartbeat by default
            heartbeatInterval: 30000 // 30 seconds
        };
        
        this.reconnectAttempts = 0;
        this.isConnecting = false;
        this.isNavigating = false;
        this.heartbeatTimer = null;
        
        // Store candidate routes for retry - simplify to just the most likely routes
        this.candidateRoutes = [
            '/ws/contracts',
            '/ws'
        ];
        this.currentRouteIndex = 0;
        
        // Only connect if we have a valid contract ID and autoConnect is true
        if (this.options.autoConnect && this.contractId !== "default") {
            this.buildSocketUrl();
            this.debug.log('WS-BASIC', 'Auto-connecting WebSocket', { contractId: this.contractId, url: this.url });
            this.connect();
        } else if (this.contractId === "default") {
            this.debug.log('WS-BASIC', 'No valid contract ID provided. WebSocket connection not established.');
        }
    }

    updateContractId(newContractId) {
        const validId = /^\d+$/.test(newContractId) ? newContractId : null;
        if (!validId || validId === this.contractId) {
            console.warn(`[WebSocket] Invalid or unchanged contract ID: ${newContractId}`);
            return false;
        }
        
        console.log(`[WebSocket] Updating contract ID from ${this.contractId} to ${validId}`);
        
        // Close existing connection
        if (this.socket && this.socket.readyState !== WebSocket.CLOSED) {
            try {
                this.socket.close(1000, "Contract ID changed");
            } catch (e) {
                console.warn(`[WebSocket] Error closing socket: ${e.message}`);
            }
        }
        
        // Update ID and reset state
        this.contractId = validId;
        this.reconnectAttempts = 0;
        this.isConnecting = false;
        
        // Rebuild URL and connect
        this.buildSocketUrl();
        this.connect();
        
        return true;
    }
    
    buildSocketUrl() {
        // Skip if WebSockets are disabled
        if (window._disableWebSockets) {
            this.url = null;
            return null;
        }
    
        // Skip if contract ID is invalid
        if (!this.contractId || this.contractId === "default" || this.contractId === "undefined") {
            this.url = null;
            return null;
        }
        
        // Check for a known working route first
        if (window._workingWebSocketRoute) {
            const route = window._workingWebSocketRoute;
            this.url = `${window.location.protocol === "https:" ? "wss://" : "ws://"}${window.location.host}${route}/${this.contractId}/`;
            return this.url;
        }
        
        // Simplified route selection - just try the main route
        const currentRoute = this.candidateRoutes[this.currentRouteIndex];
        this.url = `${window.location.protocol === "https:" ? "wss://" : "ws://"}${window.location.host}${currentRoute}/${this.contractId}/`;
        
        return this.url;
    }

    // Connect to WebSocket server
    connect() {
        if (this.contractId === "default") {
            this.debug.error('WS-BASIC', 'Cannot connect - no valid contract ID available');
            this.triggerEvent("error", {message: "No valid contract ID available for WebSocket connection"});
            return;
        }
        
        if (!this.url) {
            this.buildSocketUrl();
        }
        
        if (this.isConnecting) {
            this.debug.log('WS-BASIC', 'Already attempting to connect - skipping duplicate connect call');
            return;
        }
        
        this.isConnecting = true;
        this.debug.log('WS-BASIC', 'Connecting to', this.url);
        
        try {
            // Clear any existing socket
            if (this.socket) {
                try {
                    this.socket.close();
                } catch (e) {
                    this.debug.warn('WS-BASIC', 'Error closing existing socket', e);
                }
            }
            
            this.socket = new WebSocket(this.url);
            
            // Set a connection timeout
            this.connectionTimeout = setTimeout(() => {
                if (this.isConnecting) {
                    this.debug.warn('WS-BASIC', 'Connection timeout reached');
                    if (this.socket && this.socket.readyState !== WebSocket.OPEN) {
                        try {
                            this.socket.close();
                        } catch (e) {
                            // Ignore close errors
                        }
                    }
                    this.isConnecting = false;
                    this.tryNextRoute();
                }
            }, 5000);
            
            this.socket.onopen = () => {
                clearTimeout(this.connectionTimeout);
                this.isConnecting = false;
                this.reconnectAttempts = 0;
                this.debug.log('WS-BASIC', 'Connected successfully');
                
                // Store this as a working route for future connections
                if (!window._workingWebSocketRoute) {
                    const urlParts = this.url.split('/');
                    if (urlParts.length >= 3) {
                        const route = '/' + urlParts.slice(3, -2).join('/');
                        this.debug.log('WS-BASIC', 'Marking route as working', route);
                        window._workingWebSocketRoute = route;
                    }
                }
                
                // Start heartbeat
                if (this.options.heartbeatEnabled) {
                    this.startHeartbeat();
                }
                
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
                    this.debug.log('WS-BASIC', 'Message received', data);
                    // Avoid propagating handshake responses to prevent duplicate errors
                    if (data.type !== 'handshake') {
                        this.triggerEvent("message", data);
                    }
                } catch (e) {
                    this.debug.error('WS-BASIC', 'Error parsing message', e);
                    this.triggerEvent("error", {
                        message: "Error parsing WebSocket message",
                        details: e.message,
                        raw: event.data
                    });
                }
            };
            
            this.socket.onclose = (event) => {
                clearTimeout(this.connectionTimeout);
                this.isConnecting = false;
                this.debug.log('WS-BASIC', 'Connection closed', {
                    code: event.code,
                    reason: event.reason,
                    wasClean: event.wasClean
                });
                
                // Stop heartbeat
                this.stopHeartbeat();
                
                this.triggerEvent("disconnected", event);
                
                // If this was not a clean close and we should reconnect
                if (!event.wasClean && this.options.reconnectOnFailure && !this.isNavigating) {
                    this.tryNextRoute();
                }
            };
            
            this.socket.onerror = (error) => {
                this.debug.error('WS-BASIC', 'Socket error', error);
                this.triggerEvent("error", error);
            };
            
        } catch (e) {
            this.debug.error('WS-BASIC', 'Error creating WebSocket connection', e);
            this.isConnecting = false;
            this.triggerEvent("error", {message: e.message, url: this.url});
            
            // Try next route immediately
            this.tryNextRoute();
        }
    }
    
    // Start the heartbeat mechanism
    startHeartbeat() {
        this.stopHeartbeat(); // Clear any existing heartbeat
        
        this.debug.log('WS-BASIC', `Starting heartbeat: interval ${this.options.heartbeatInterval}ms`);
        
        this.heartbeatTimer = setInterval(() => {
            if (this.socket && this.socket.readyState === WebSocket.OPEN) {
                this.debug.log('WS-BASIC', 'Sending heartbeat');
                
                try {
                    this.sendMessage({ 
                        type: 'heartbeat', 
                        timestamp: new Date().toISOString() 
                    });
                } catch (e) {
                    this.debug.error('WS-BASIC', 'Error sending heartbeat', e);
                }
            }
        }, this.options.heartbeatInterval);
    }
    
    // Stop the heartbeat mechanism
    stopHeartbeat() {
        if (this.heartbeatTimer) {
            clearInterval(this.heartbeatTimer);
            this.heartbeatTimer = null;
            this.debug.log('WS-BASIC', 'Heartbeat stopped');
        }
    }
    
    // Try the next route in the list
    tryNextRoute() {
        if (this.reconnectAttempts >= this.options.maxReconnectAttempts) {
            this.debug.warn('WS-BASIC', `Max reconnection attempts (${this.options.maxReconnectAttempts}) reached`);
            this.triggerEvent("max_reconnect_attempts_reached");
            
            // Trigger a global fallback mode
            window._disableWebSockets = true;
            window.chatUsingFallback = true;
            return;
        }
        
        this.reconnectAttempts++;
        
        // Try the next route
        this.currentRouteIndex = (this.currentRouteIndex + 1) % this.candidateRoutes.length;
        this.debug.log('WS-BASIC', `Trying next route: ${this.candidateRoutes[this.currentRouteIndex]}`);
        
        // Rebuild URL with the new route
        this.buildSocketUrl();
        
        // Delay before reconnect with exponential backoff
        const delay = this.options.reconnectInterval * Math.pow(1.5, this.reconnectAttempts - 1);
        
        setTimeout(() => {
            this.connect();
        }, delay);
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
    close(isNavigating = false) {
        if (isNavigating) {
            this.isNavigating = true;
        }
        
        // Stop heartbeat
        this.stopHeartbeat();
        
        if (this.socket) {
            try {
                this.socket.close(1000, isNavigating ? "Navigation" : "Manual close");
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
            isNavigating: this.isNavigating,
            currentRoute: this.candidateRoutes[this.currentRouteIndex],
            options: this.options
        };
    }
    
    // Check if socket is connected
    isConnected() {
        return this.socket && this.socket.readyState === WebSocket.OPEN;
    }
}

// Define a global WebSocket factory for consistent management
window.WebSocketFactory = {
    // Create or get the singleton instance
    getInstance: function(contractId = null, options = {}) {
        if (!window._wsManagerInstance) {
            window._wsManagerInstance = new WebSocketManager(contractId, options);
        } else if (contractId && contractId !== "default" && contractId !== window._wsManagerInstance.contractId) {
            window._wsManagerInstance.updateContractId(contractId);
        }
        return window._wsManagerInstance;
    },
    
    // Cleanup function for proper WebSocket closure
    cleanup: function() {
        if (window._wsManagerInstance) {
            window._wsManagerInstance.close(true);
            window._wsManagerInstance = null;
        }
    }
};

// Make WebSocketManager available globally with backward compatibility
window.WebSocketManager = WebSocketManager;
window.getWebSocketManager = function(contractId, options) {
    return WebSocketFactory.getInstance(contractId, options);
};

// Setup cleanup on page unload
window.addEventListener('beforeunload', function() {
    WebSocketFactory.cleanup();
});
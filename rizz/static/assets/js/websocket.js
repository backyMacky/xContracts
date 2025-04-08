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
        
        this.socket = null;
        this.eventHandlers = {};
        this.options = {
            autoConnect: options.autoConnect !== undefined ? options.autoConnect : true,
            reconnectOnFailure: options.reconnectOnFailure !== undefined ? options.reconnectOnFailure : true,
            reconnectInterval: options.reconnectInterval || 3000,
            maxReconnectAttempts: options.maxReconnectAttempts || 5,
            urlFormat: options.urlFormat || 'contracts' // Default to 'contracts' format
        };
        
        this.reconnectAttempts = 0;
        this.isConnecting = false;
        this.isNavigating = false;
        
        // Store candidate routes for retry
        this.candidateRoutes = [
            '/ws/contracts',
            '/ws/pages',
            '/ws',
            '/ws/metadata'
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
        // Check if WebSockets should be disabled
        if (window._disableWebSockets) {
            console.warn(`[WebSocket] WebSockets disabled, not building URL`);
            this.url = null;
            return null;
        }
    
        // Ensure contractId is valid before building URL
        if (!this.contractId || this.contractId === "default" || this.contractId === "undefined") {
            console.error(`[WebSocket] Invalid contract ID for URL building: ${this.contractId}`);
            this.url = null;
            return null;
        }
        
        // Verify the contract ID matches the current stored one
        const currentContractId = window.CONTRACT_ID;
        if (currentContractId && this.contractId !== currentContractId) {
            console.warn(`[WebSocket] Contract ID mismatch, updating:`, {
                oldId: this.contractId,
                newId: currentContractId
            });
            this.contractId = currentContractId;
        }
        
        // Check if we have a working route
        if (window._workingWebSocketRoute) {
            const route = window._workingWebSocketRoute;
            this.url = `${window.location.protocol === "https:" ? "wss://" : "ws://"}${window.location.host}${route}/${this.contractId}/`;
            console.log(`[WebSocket] Using confirmed working route: ${this.url}`);
            return this.url;
        }
        
        // Try the format specified in options first
        if (this.options.urlFormat === 'custom' && this.options.customRoute) {
            const route = this.options.customRoute;
            this.url = `${window.location.protocol === "https:" ? "wss://" : "ws://"}${window.location.host}${route}/${this.contractId}/`;
        } else if (this.options.urlFormat === 'contracts') {
            this.url = `${window.location.protocol === "https:" ? "wss://" : "ws://"}${window.location.host}/ws/contracts/${this.contractId}/`;
        } else if (this.options.urlFormat === 'pages') {
            this.url = `${window.location.protocol === "https:" ? "wss://" : "ws://"}${window.location.host}/ws/pages/${this.contractId}/`;
        } else {
            // Default fallback
            this.url = `${window.location.protocol === "https:" ? "wss://" : "ws://"}${window.location.host}/ws/${this.contractId}/`;
        }
        
        console.log(`[WebSocket] Built WebSocket URL: ${this.url}`);
        return this.url;
    }

    // Connect to WebSocket server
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
                this.isConnecting = false;
                this.reconnectAttempts = 0;
                console.log(`[WebSocket] Connected successfully`);
                
                // Store this as a working route for future connections
                if (!window._workingWebSocketRoute) {
                    const urlParts = this.url.split('/');
                    if (urlParts.length >= 3) {
                        const route = '/' + urlParts.slice(3, -2).join('/');
                        console.log(`[WebSocket] Marking route as working: ${route}`);
                        window._workingWebSocketRoute = route;
                    }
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
                console.log(`[WebSocket] Connection closed`, {
                    code: event.code,
                    reason: event.reason,
                    wasClean: event.wasClean
                });
                
                this.triggerEvent("disconnected", event);
                
                // If this was not a clean close and we should reconnect
                if (!event.wasClean && this.options.reconnectOnFailure && !this.isNavigating) {
                    // Try next route if this one failed
                    this.currentRouteIndex = (this.currentRouteIndex + 1) % this.candidateRoutes.length;
                    this.reconnect();
                }
            };
            
            this.socket.onerror = (error) => {
                console.error(`[WebSocket] Error:`, error);
                this.triggerEvent("error", error);
                
                // Mark this route as not working
                const urlParts = this.url.split('/');
                if (urlParts.length >= 3) {
                    const route = '/' + urlParts.slice(3, -2).join('/');
                    if (!window._routeTestResults) {
                        window._routeTestResults = {};
                    }
                    window._routeTestResults[route] = false;
                }
            };
            
        } catch (e) {
            console.error(`[WebSocket] Error creating WebSocket connection: ${e.message}`);
            this.isConnecting = false;
            this.triggerEvent("error", {message: e.message, url: this.url});
            
            // Try next route immediately
            this.currentRouteIndex = (this.currentRouteIndex + 1) % this.candidateRoutes.length;
            this.reconnect();
        }
    }
    
    reconnect() {
        if (this.reconnectAttempts >= this.options.maxReconnectAttempts) {
            console.warn(`[WebSocket] Max reconnection attempts (${this.options.maxReconnectAttempts}) reached`);
            this.triggerEvent("max_reconnect_attempts_reached");
            
            // Disable WebSockets after max retries and fall back to polling
            window._disableWebSockets = true;
            return;
        }
        
        this.reconnectAttempts++;
        // Use exponential backoff for reconnection timing
        const delay = this.options.reconnectInterval * Math.pow(1.5, this.reconnectAttempts - 1);
        
        console.log(`[WebSocket] Scheduling reconnection attempt ${this.reconnectAttempts}/${this.options.maxReconnectAttempts} in ${delay}ms using route ${this.candidateRoutes[this.currentRouteIndex]}`);
        
        // Rebuild the URL with the new route
        this.buildSocketUrl();
        
        setTimeout(() => {
            if (this.socket && this.socket.readyState !== WebSocket.CLOSED) {
                try {
                    this.socket.close();
                } catch (e) {
                    console.warn(`[WebSocket] Error closing socket before reconnect: ${e.message}`);
                }
            }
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
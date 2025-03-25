/**
 * Enhanced WebSocket Manager with heartbeat and reconnection
 * Handles WebSocket connections for contract extraction
 */
class EnhancedWebSocketManager {
    constructor(contractId = null, options = {}) {
        // Enhanced contract ID validation
        this.contractId = this.validateContractId(contractId);
        this.options = Object.assign({
            autoConnect: options.autoConnect !== undefined ? options.autoConnect : true,
            reconnectOnFailure: options.reconnectOnFailure !== undefined ? options.reconnectOnFailure : true,
            reconnectInterval: options.reconnectInterval || 5000,
            maxReconnectAttempts: options.maxReconnectAttempts || 20,
            heartbeatInterval: options.heartbeatInterval || 120000, // 120 seconds
            connectionTimeout: options.connectionTimeout || 120000 // 2 minutes
        }, options);
        
        this.socket = null;
        this.eventHandlers = {};
        this.reconnectAttempts = 0;
        this.heartbeatTimer = null;
        this.connectionTimer = null;
        this.isConnecting = false;
        this.isNavigating = false; // Flag to track page navigation
        
        // Only build URL and connect if we have valid contract ID
        if (this.contractId !== "default") {
            this.buildSocketUrl();
            
            if (this.options.autoConnect) {
                console.log(`[WebSocket] Auto-connecting with contract ID: ${this.contractId}`);
                // Add slight delay to allow page to load completely
                setTimeout(() => this.connect(), 500);
            }
        } else {
            console.warn(`[WebSocket] No valid contract ID provided. WebSocket connection will not be established.`);
            this.url = null;
        }
        
        // Setup navigation detection
        window.addEventListener('beforeunload', () => {
            this.isNavigating = true;
            this.close(true); // Close the connection cleanly before navigation
            console.log(`[WebSocket] Page navigation detected, closing connection cleanly`);
        });
    }
    
    // Add this new method after constructor
    validateContractId(contractId) {
        // Numeric ID validation regex
        const idRegex = /^\d+$/;
        
        // Check for invalid values
        if (!contractId || contractId === "default" || contractId === "undefined" || contractId === "") {
            console.warn(`[WebSocket] Invalid contract ID provided: ${contractId}`);
            return "default";
        } 
        
        // Check numeric format
        if (!idRegex.test(contractId)) {
            console.warn(`[WebSocket] Contract ID must be numeric: ${contractId}`);
            return "default";
        }
        
        console.log(`[WebSocket] Valid contract ID: ${contractId}`);
        return contractId;
    }
    
    // Add this new method after validateContractId
    buildSocketUrl() {
        this.url = `${window.location.protocol === "https:" ? "wss://" : "ws://"}${window.location.host}/ws/metadata/${this.contractId}/`;
        console.log(`[WebSocket] Built WebSocket URL: ${this.url}`);
        return this.url;
    }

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
                    
                    // Try to resolve contract ID again - it might have changed
                    const newContractId = this.findAlternativeContractId();
                    if (newContractId && newContractId !== this.contractId) {
                        console.log(`[WebSocket] Found alternative contract ID: ${newContractId}, updating...`);
                        this.contractId = newContractId;
                        this.buildSocketUrl();
                        this.reconnect(1000); // Quick reconnect with new ID
                    }
                }
            }, this.options.connectionTimeout);
            
            this.socket.onopen = () => {
                clearTimeout(this.connectionTimer);
                this.isConnecting = false;
                this.reconnectAttempts = 0;
                console.log(`[WebSocket] Connected successfully`);
                this.startHeartbeat();
                this.triggerEvent("connected");
                
                // Visually indicate connection success if chat container exists
                this.updateConnectionStatusUI(true);
            };
            
            // Rest of the event handlers should stay the same
        } catch (e) {
            console.error(`[WebSocket] Error creating WebSocket connection: ${e.message}`);
            this.isConnecting = false;
            this.triggerEvent("error", {message: e.message, url: this.url});
            this.updateConnectionStatusUI(false);
            this.reconnect();
        }
    }
    
    // Add this new method after connect
    findAlternativeContractId() {
        // Try to find a contract ID from multiple sources
        const sources = [
            document.getElementById('contract-id-field')?.value,
            window.CONTRACT_ID,
            new URLSearchParams(window.location.search).get('contract_id'),
            document.querySelector('input[name="contract_id"]')?.value,
            localStorage.getItem('current_contract_id'),
            sessionStorage.getItem('current_contract_id')
        ];
        
        // Find first valid contract ID
        for (const id of sources) {
            if (id && /^\d+$/.test(id)) {
                return id;
            }
        }
        
        // Try to extract from URL path as last resort
        const urlMatch = window.location.pathname.match(/\/contracts\/(\d+)/);
        if (urlMatch && urlMatch[1]) {
            return urlMatch[1];
        }
        
        return null;
    }
    
    // Add this new method after findAlternativeContractId
    updateConnectionStatusUI(isConnected) {
        try {
            // Find chat container if it exists
            const chatContainer = document.getElementById('chat-messages');
            const statusIndicator = document.getElementById('ws-status');
            
            if (statusIndicator) {
                // Update existing status indicator
                statusIndicator.textContent = isConnected ? 'Connected' : 'Disconnected';
                statusIndicator.className = isConnected ? 'text-success' : 'text-danger';
            } else if (chatContainer) {
                // Create status indicator if it doesn't exist
                const indicator = document.createElement('div');
                indicator.id = 'ws-status';
                indicator.className = isConnected ? 'text-success' : 'text-danger';
                indicator.textContent = isConnected ? 'Connected' : 'Disconnected';
                indicator.style.cssText = 'position: absolute; top: 10px; right: 10px; font-size: 12px; z-index: 100;';
                chatContainer.parentElement.style.position = 'relative';
                chatContainer.parentElement.appendChild(indicator);
            }
        } catch (e) {
            console.warn(`[WebSocket] Error updating UI: ${e.message}`);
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
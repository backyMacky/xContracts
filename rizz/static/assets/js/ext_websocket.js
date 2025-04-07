/**
 * Enhanced WebSocket Manager with singleton pattern, heartbeat and reconnection
 * Handles WebSocket connections for contract extraction with proper resource management
 */
class EnhancedWebSocketManager {
    // Singleton instance
    static instance = null;
    
    /**
     * Get or create the singleton instance of the WebSocket manager
     * @param {string} contractId - The contract ID to connect for
     * @param {object} options - Connection options
     * @returns {EnhancedWebSocketManager} The singleton instance
     */
    static getInstance(contractId = null, options = {}) {
        if (!EnhancedWebSocketManager.instance) {
            console.log(`[WebSocket] Creating new WebSocketManager instance for contract: ${contractId}`);
            EnhancedWebSocketManager.instance = new EnhancedWebSocketManager(contractId, options);
        } else if (contractId && contractId !== "default" && contractId !== "undefined" && 
                  contractId !== EnhancedWebSocketManager.instance.contractId) {
            // If a different valid contract ID is provided, update the existing instance
            console.log(`[WebSocket] Updating existing instance from ${EnhancedWebSocketManager.instance.contractId} to ${contractId}`);
            EnhancedWebSocketManager.instance.updateContractId(contractId);
        }
        return EnhancedWebSocketManager.instance;
    }
    
    /**
     * Create a new WebSocket manager
     * @param {string} contractId - The contract ID to connect for
     * @param {object} options - Connection options
     */
    constructor(contractId = null, options = {}) {
        // Enhanced contract ID validation
        this.contractId = this.validateContractId(contractId);
        this.options = Object.assign({
            autoConnect: options.autoConnect !== undefined ? options.autoConnect : true,
            reconnectOnFailure: options.reconnectOnFailure !== undefined ? options.reconnectOnFailure : true,
            reconnectInterval: options.reconnectInterval || 5000,
            maxReconnectAttempts: options.maxReconnectAttempts || 20,
            heartbeatInterval: options.heartbeatInterval || 120000, // 120 seconds
            connectionTimeout: options.connectionTimeout || 120000, // 2 minutes
            urlFormat: options.urlFormat || 'contracts' // Default to 'contracts'
        }, options);
        
        this.socket = null;
        this.eventHandlers = {};
        this.reconnectAttempts = 0;
        this.heartbeatTimer = null;
        this.connectionTimer = null;
        this.reconnectTimer = null;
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
        
        // Setup navigation detection to properly close connections
        window.addEventListener('beforeunload', () => {
            this.isNavigating = true;
            this.close(true); // Close the connection cleanly before navigation
            console.log(`[WebSocket] Page navigation detected, closing connection cleanly`);
        });
    }
    
    /**
     * Validate contract ID format
     * @param {string} contractId - The contract ID to validate
     * @returns {string} The validated contract ID or "default" if invalid
     */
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
    
    /**
     * Update the contract ID for an existing connection
     * @param {string} newContractId - The new contract ID
     * @returns {boolean} Success status
     */
    updateContractId(newContractId) {
        const validContractId = this.validateContractId(newContractId);
        
        if (validContractId === "default") {
            console.warn(`[WebSocket] Cannot update to invalid contract ID: ${newContractId}`);
            return false;
        }
        
        if (this.contractId === validContractId) {
            console.log(`[WebSocket] Contract ID unchanged: ${validContractId}`);
            return true;
        }
        
        console.log(`[WebSocket] Updating contract ID from ${this.contractId} to ${validContractId}`);
        
        // Close existing connection if needed
        if (this.socket && this.socket.readyState !== WebSocket.CLOSED) {
            this.close();
        }
        
        // Update the ID and URL
        this.contractId = validContractId;
        this.buildSocketUrl();
        
        // Reset connection state
        this.reconnectAttempts = 0;
        this.isConnecting = false;
        
        // Create new connection
        this.connect();
        
        return true;
    }
    
    /**
     * Build the WebSocket URL from the contract ID
     * @returns {string} The WebSocket URL
     */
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
        const hasWorkingRoute = !!window._workingWebSocketRoute;
        
        try {
            // If we have a confirmed working route, use it
            if (hasWorkingRoute) {
                const route = window._workingWebSocketRoute;
                this.url = `${window.location.protocol === "https:" ? "wss://" : "ws://"}${window.location.host}${route}/${this.contractId}/`;
                console.log(`[WebSocket] Using confirmed working route: ${this.url}`);
                return this.url;
            }
            
            // Try different URL patterns to find one that works
            const candidateRoutes = [
                '/ws/contracts',       // Primary route format
                '/ws/extraction',      // Extraction-specific route
                '/ws/pages',           // Original route format
                '/ws',                 // Simpler route
                '/ws/metadata'         // Legacy route
            ];
            
            // First attempt: try the pattern specified in options
            const urlFormat = this.options && this.options.urlFormat ? this.options.urlFormat : 'contracts';
            
            if (urlFormat === 'pages') {
                this.url = `${window.location.protocol === "https:" ? "wss://" : "ws://"}${window.location.host}/ws/pages/${this.contractId}/`;
            } else if (urlFormat === 'contracts') {
                this.url = `${window.location.protocol === "https:" ? "wss://" : "ws://"}${window.location.host}/ws/contracts/${this.contractId}/`;
            } else if (urlFormat === 'extraction') {
                this.url = `${window.location.protocol === "https:" ? "wss://" : "ws://"}${window.location.host}/ws/extraction/${this.contractId}/`;
            } else {
                // If format is unrecognized, default to contracts
                this.url = `${window.location.protocol === "https:" ? "wss://" : "ws://"}${window.location.host}/ws/contracts/${this.contractId}/`;
            }
            
            // Save this route to use for other connections
            if (!window._attemptedWebSocketRoutes) {
                window._attemptedWebSocketRoutes = {};
            }
            window._attemptedWebSocketRoutes[this.url] = false; // Not confirmed working yet
            
            console.log(`[WebSocket] Built WebSocket URL: ${this.url}`);
            return this.url;
        
        } catch (error) {
            console.error(`[WebSocket] Error building socket URL: ${error.message}`);
            this.url = null;
            return null;
        }
    }
    
    /**
     * Connect to the WebSocket server
     */
    connect() {
        // Check if WebSockets are disabled due to previous errors
        if (window._disableWebSockets) {
            console.warn(`[WebSocket] WebSockets disabled due to previous errors, using polling instead`);
            this.triggerEvent("error", {message: "WebSockets disabled due to errors"});
            return;
        }
    
        // Verify contract ID is valid
        if (this.contractId === "default") {
            console.warn(`[WebSocket] Cannot connect - no valid contract ID available`);
            this.triggerEvent("error", {message: "No valid contract ID available for WebSocket connection"});
            return;
        }
        
        // Check for contract ID mismatch and update if needed
        const currentContractId = window.CONTRACT_ID;
        if (currentContractId && this.contractId !== currentContractId) {
            console.warn(`[WebSocket] Contract ID mismatch during connect, updating:`, {
                oldId: this.contractId,
                newId: currentContractId
            });
            this.contractId = currentContractId;
        }
        
        // Rebuild URL if needed
        if (!this.url) {
            this.buildSocketUrl();
        }
        
        // Skip duplicate connection attempts
        if (this.isConnecting) {
            console.log(`[WebSocket] Already attempting to connect - skipping duplicate connect call`);
            return;
        }
        
        this.isConnecting = true;
        console.log(`[WebSocket] Connecting to ${this.url}`);
        
        try {
            // Close any existing socket
            if (this.socket) {
                try {
                    this.socket.close();
                } catch (e) {
                    console.warn(`[WebSocket] Error closing existing socket: ${e.message}`);
                }
            }
            
            // Create new WebSocket
            this.socket = new WebSocket(this.url);
            
            // Set connection timeout
            if (this.connectionTimer) clearTimeout(this.connectionTimer);
            this.connectionTimer = setTimeout(() => {
                if (this.isConnecting) {
                    console.warn(`[WebSocket] Connection timeout after ${this.options.connectionTimeout || 10000}ms`);
                    
                    // Close the socket if it's still connecting
                    if (this.socket) {
                        try {
                            this.socket.close();
                        } catch (e) {
                            console.warn(`[WebSocket] Error closing timed out socket: ${e.message}`);
                        }
                    }
                    
                    this.isConnecting = false;
                    this.triggerEvent("timeout", {url: this.url, contractId: this.contractId});
                    
                    // If we have a working route, use it
                    if (window._workingWebSocketRoute) {
                        console.log(`[WebSocket] Using known working route for reconnection`);
                        this.options.urlFormat = 'custom';
                        this.options.customRoute = window._workingWebSocketRoute;
                        this.buildSocketUrl();
                    }
                    
                    // Try to reconnect
                    this.reconnect();
                }
            }, this.options.connectionTimeout || 10000);
            
            // Handle socket open
            this.socket.onopen = () => {
                clearTimeout(this.connectionTimer);
                this.isConnecting = false;
                this.reconnectAttempts = 0;
                console.log(`[WebSocket] Connected successfully`);
                
                // Record this as a working route
                if (!window._workingWebSocketRoute) {
                    const urlParts = this.url.split('/');
                    if (urlParts.length >= 3) {
                        const route = '/' + urlParts.slice(3, -2).join('/');
                        console.log(`[WebSocket] Marking route as working: ${route}`);
                        window._workingWebSocketRoute = route;
                    }
                }
                
                // Start heartbeat
                this.startHeartbeat();
                
                this.triggerEvent("connected");
                
                // Update UI if available
                this.updateConnectionStatusUI(true);
                
                // Send handshake message
                this.sendMessage({
                    type: 'handshake',
                    contract_id: this.contractId,
                    client_info: {
                        timestamp: new Date().toISOString(),
                        url: window.location.href
                    }
                });
            };
            
            // Handle socket messages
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
            
            // Handle socket close
            this.socket.onclose = (event) => {
                this.isConnecting = false;
                console.log(`[WebSocket] Connection closed`, {
                    code: event.code,
                    reason: event.reason,
                    wasClean: event.wasClean
                });
                
                // Stop heartbeat
                this.stopHeartbeat();
                
                this.triggerEvent("disconnected", event);
                
                // Update UI if available
                this.updateConnectionStatusUI(false);
                
                // Reconnect if appropriate
                if (this.options.reconnectOnFailure && !this.isNavigating) {
                    this.reconnect();
                }
            };
            
            // Handle socket errors
            this.socket.onerror = (error) => {
                console.error(`[WebSocket] Error:`, error);
                this.triggerEvent("error", error);
                
                // Check if this might be a 404 error (no way to know directly, but we can infer)
                // Mark this route as not working
                const urlParts = this.url.split('/');
                if (urlParts.length >= 3) {
                    const route = '/' + urlParts.slice(3, -2).join('/');
                    if (!window._routeTestResults) {
                        window._routeTestResults = {};
                    }
                    window._routeTestResults[route] = false;
                }
                
                // Update UI if available
                this.updateConnectionStatusUI(false);
            };
            
        } catch (e) {
            console.error(`[WebSocket] Error creating WebSocket connection: ${e.message}`);
            this.isConnecting = false;
            this.triggerEvent("error", {message: e.message, url: this.url});
            
            // Update UI if available
            this.updateConnectionStatusUI(false);
            
            // Attempt reconnect
            this.reconnect();
        }
    }
    
    /**
     * Find an alternative contract ID from multiple sources
     * @returns {string|null} The found contract ID or null
     */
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
    
    /**
     * Update the connection status indicator in the UI
     * @param {boolean} isConnected - Whether the connection is active
     */
    updateConnectionStatusUI(isConnected) {
        try {
            // Find chat container if it exists
            const chatContainer = document.getElementById('chat-messages');
            const statusIndicator = document.getElementById('ws-status');
            
            if (statusIndicator) {
                // Update existing status indicator
                const statusDot = statusIndicator.querySelector('.status-dot');
                const statusText = statusIndicator.querySelector('.status-text');
                
                // Check if elements exist before updating
                if (statusDot && statusText) {
                    statusDot.style.background = isConnected ? 'green' : 'red';
                    statusText.textContent = isConnected ? 'Connected' : 'Disconnected';
                }
            } else if (chatContainer && chatContainer.parentElement) {
                // Create status indicator if it doesn't exist
                const indicator = document.createElement('div');
                indicator.id = 'ws-status';
                indicator.className = 'ws-status-indicator';
                indicator.innerHTML = `
                    <span class="status-dot" style="width: 8px; height: 8px; border-radius: 50%; 
                    background: ${isConnected ? 'green' : 'red'}; display: inline-block;"></span>
                    <span class="status-text">${isConnected ? 'Connected' : 'Disconnected'}</span>
                `;
                indicator.style.cssText = 'position: absolute; top: 10px; right: 10px; font-size: 12px; padding: 5px; border-radius: 4px; background: rgba(0,0,0,0.1); display: flex; align-items: center; gap: 5px;';
                
                // Make sure parent has position for absolute positioning
                if (getComputedStyle(chatContainer.parentElement).position === 'static') {
                    chatContainer.parentElement.style.position = 'relative';
                }
                chatContainer.parentElement.appendChild(indicator);
            }
        } catch (e) {
            console.warn(`[WebSocket] Error updating UI: ${e.message}`);
        }
    }
    
    /**
     * Schedule a reconnection attempt with exponential backoff
     * @param {number} delay - Optional custom delay for reconnection
     */
    reconnect(delay = null) {
        if (this.reconnectAttempts >= this.options.maxReconnectAttempts) {
            console.warn(`[WebSocket] Max reconnection attempts (${this.options.maxReconnectAttempts}) reached`);
            this.triggerEvent("max_reconnect_attempts_reached");
            return;
        }
        
        this.reconnectAttempts++;
        // Use exponential backoff if no delay specified
        const baseDelay = delay || this.options.reconnectInterval;
        const actualDelay = delay || baseDelay * Math.pow(1.5, this.reconnectAttempts - 1);
        
        console.log(`[WebSocket] Scheduling reconnection attempt ${this.reconnectAttempts}/${this.options.maxReconnectAttempts} in ${actualDelay}ms`);
        
        // Clear any existing reconnect timer
        if (this.reconnectTimer) {
            clearTimeout(this.reconnectTimer);
        }
        
        // Store reconnection attempt in a variable for cleanup
        this.reconnectTimer = setTimeout(() => {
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
    
    /**
     * Start the heartbeat mechanism to keep connection alive
     */
    startHeartbeat() {
        this.stopHeartbeat(); // Clear any existing heartbeat
        
        console.log(`[WebSocket] Starting heartbeat: interval ${this.options.heartbeatInterval}ms`);
        
        this.heartbeatTimer = setInterval(() => {
            if (this.socket && this.socket.readyState === WebSocket.OPEN) {
                console.log(`[WebSocket] Sending heartbeat`);
                
                try {
                    this.sendMessage({ type: 'heartbeat', timestamp: new Date().toISOString() });
                } catch (e) {
                    console.error(`[WebSocket] Error sending heartbeat: ${e.message}`);
                }
            }
        }, this.options.heartbeatInterval);
    }
    
    /**
     * Stop the heartbeat mechanism
     */
    stopHeartbeat() {
        if (this.heartbeatTimer) {
            clearInterval(this.heartbeatTimer);
            this.heartbeatTimer = null;
            console.log(`[WebSocket] Heartbeat stopped`);
        }
    }
    
    /**
     * Send a message to the WebSocket server
     * @param {object} message - The message object to send
     * @returns {boolean} Success status
     */
    sendMessage(message) {
        if (!this.socket) {
            console.warn(`[WebSocket] Cannot send message - no socket exists`);
            return false;
        }
        
        if (this.socket.readyState === WebSocket.OPEN) {
            try {
                const messageString = JSON.stringify(message);
                this.socket.send(messageString);
                console.log(`[WebSocket] Message sent`, message);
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
    
    /**
     * Add an event listener
     * @param {string} event - The event name
     * @param {function} callback - The callback function
     * @returns {EnhancedWebSocketManager} This instance for chaining
     */
    on(event, callback) {
        if (!this.eventHandlers[event]) this.eventHandlers[event] = [];
        this.eventHandlers[event].push(callback);
        return this; // Allow chaining
    }
    
    /**
     * Remove an event listener
     * @param {string} event - The event name
     * @param {function} callback - The callback function to remove
     * @returns {EnhancedWebSocketManager} This instance for chaining
     */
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
    
    /**
     * Remove a listener (alias for off)
     * @param {string} event - The event name
     * @param {function} callback - The callback function to remove
     * @returns {EnhancedWebSocketManager} This instance for chaining
     */
    removeListener(event, callback) {
        return this.off(event, callback);
    }
    
    /**
     * Trigger an event
     * @param {string} event - The event name
     * @param {*} data - The event data
     */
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
    
    /**
     * Close the WebSocket connection
     * @param {boolean} isNavigating - Whether the connection is being closed due to navigation
     */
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
        
        // Clear any pending timers
        if (this.reconnectTimer) {
            clearTimeout(this.reconnectTimer);
            this.reconnectTimer = null;
        }
        
        if (this.connectionTimer) {
            clearTimeout(this.connectionTimer);
            this.connectionTimer = null;
        }
    }
    
    /**
     * Get the current state of the WebSocket connection
     * @returns {object} The connection state
     */
    getState() {
        return {
            contractId: this.contractId,
            readyState: this.socket ? this.socket.readyState : -1,
            reconnectAttempts: this.reconnectAttempts,
            isConnecting: this.isConnecting,
            isNavigating: this.isNavigating,
            url: this.url
        };
    }
    
    /**
     * Check if the WebSocket is connected
     * @returns {boolean} Whether the socket is open
     */
    isConnected() {
        return this.socket && this.socket.readyState === WebSocket.OPEN;
    }
}

// Define a global WebSocket factory for better management
window.WebSocketFactory = {
    // Create or get a singleton instance
    getInstance: function(contractId = null, options = {}) {
        return EnhancedWebSocketManager.getInstance(contractId, options);
    },
    
    // Cleanup function to ensure proper WebSocket closure
    cleanup: function() {
        if (EnhancedWebSocketManager.instance) {
            EnhancedWebSocketManager.instance.isNavigating = true;
            EnhancedWebSocketManager.instance.close(true);
        }
    }
};

// Export for simplified access with backward compatibility
window.EnhancedWebSocketManager = EnhancedWebSocketManager;
window.getWebSocketManager = EnhancedWebSocketManager.getInstance;

// Setup cleanup on page unload
window.addEventListener('beforeunload', function() {
    WebSocketFactory.cleanup();
});
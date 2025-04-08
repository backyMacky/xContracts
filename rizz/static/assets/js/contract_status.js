/**
 * Contract Status Management
 * Handles contract validation, navigation, and transition tracking.
 */

// Create a global transition logger
const TransitionLogger = {
    // Store important transition events
    events: [],
    
    // Maximum events to store
    maxEvents: 20,
    
    // Add a transition event with timestamp
    logEvent: function(eventType, details) {
        const event = {
            timestamp: new Date().toISOString(),
            eventType: eventType,
            details: details || {}
        };
        
        this.events.unshift(event); // Add to beginning
        
        // Keep events under max size
        if (this.events.length > this.maxEvents) {
            this.events.pop();
        }
        
        // Store in localStorage for cross-page access
        this.saveToStorage();
        
        // Log to console
        console.log(`[TRANSITION] ${eventType}`, details || {});
        
        return event;
    },
    
    // Save events to localStorage
    saveToStorage: function() {
        try {
            localStorage.setItem('transition_events', JSON.stringify(this.events));
        } catch (e) {
            console.error('Error saving transition events to localStorage:', e);
        }
    },
    
    // Load events from localStorage
    loadFromStorage: function() {
        try {
            const storedEvents = localStorage.getItem('transition_events');
            if (storedEvents) {
                this.events = JSON.parse(storedEvents);
                console.log(`[TRANSITION] Loaded ${this.events.length} transition events from storage`);
            }
        } catch (e) {
            console.error('Error loading transition events from localStorage:', e);
        }
    },
    
    // Get the transition history
    getEvents: function() {
        return this.events;
    },
    
    // Clear transition history
    clearEvents: function() {
        this.events = [];
        localStorage.removeItem('transition_events');
        console.log('[TRANSITION] Transition history cleared');
    }
};

// Initialize by loading any existing events
TransitionLogger.loadFromStorage();

// Contract Status object
const ContractStatus = {
    // Initialize navigation handling
    setupNavigation: function(selector) {
        const nextButton = document.querySelector(selector);
        
        if (!nextButton) {
            console.warn("ContractStatus: Next button not found with selector:", selector);
            return;
        }
        
        TransitionLogger.logEvent('button_found', { 
            selector: selector, 
            page: window.location.pathname 
        });
        
        nextButton.addEventListener("click", this.handleNextClick);
        console.log("ContractStatus: Navigation setup complete");
    },
    
    // Handle next button click with better WebSocket handling
handleNextClick: function(event) {
    const button = this;
    const contractId = window.CONTRACT_ID;
    
    // Log click event
    TransitionLogger.logEvent('button_clicked', { 
        contractId: contractId,
        currentUrl: window.location.href,
        targetUrl: button.getAttribute("href")
    });
    
    console.log("[ContractStatus] Next button clicked, validating contract ID:", contractId);
    
    if (!contractId) {
        TransitionLogger.logEvent('error', {
            message: 'No contract ID found',
            location: window.location.pathname
        });
        console.error("ContractStatus: No contract ID found");
        // Don't proceed with navigation
        event.preventDefault();
        return;
    }
    
    // Start validating the contract before navigation
    TransitionLogger.logEvent('validation_started', { contractId: contractId });
    
    // Prevent default navigation for now
    event.preventDefault();
    
    // Show loading indicator
    button.classList.add("loading");
    
    // If websocket connection exists, prepare it for navigation
    this.prepareWebSocketForNavigation();
    
    // Validate contract
    ContractStatus.validateContract(contractId)
        .then(isValid => {
            if (isValid) {
                // Contract is valid, proceed with navigation
                TransitionLogger.logEvent('navigation_authorized', { 
                    contractId: contractId,
                    destination: button.getAttribute("href")
                });
                
                // Store current page in localStorage for reference
                localStorage.setItem('last_page', window.location.pathname);
                
                // Ensure WebSocket is properly closed before navigation
                return this.finalizeWebSocketForNavigation().then(() => {
                    // Navigate to the target page
                    TransitionLogger.logEvent('navigation_starting', {
                        destination: button.getAttribute("href")
                    });
                    window.location.href = button.getAttribute("href");
                });
            } else {
                // Contract validation failed
                TransitionLogger.logEvent('validation_failed', { contractId: contractId });
                button.classList.remove("loading");
                console.error("ContractStatus: Contract validation failed");
                return Promise.resolve();
            }
        })
        .catch(error => {
            // Error during validation
            TransitionLogger.logEvent('validation_error', { 
                contractId: contractId,
                error: error.message
            });
            button.classList.remove("loading");
            console.error("ContractStatus: Error validating contract:", error);
            return Promise.resolve();
        });
    },
    
    // Prepare WebSocket for navigation to avoid 502 errors
    prepareWebSocketForNavigation: function() {
        // Signal to WebSocket manager that navigation is about to happen
        if (window.wsManager) {
            console.log("[ContractStatus] Preparing WebSocket for navigation");
            
            // Set the navigation flag but don't close yet to allow pending operations to complete
            if (typeof window.wsManager.isNavigating !== 'undefined') {
                window.wsManager.isNavigating = true;
            }
            
            // Use WebSocketFactory cleanup if available
            if (window.WebSocketFactory && typeof window.WebSocketFactory.cleanup === 'function') {
                // This is the proper way to clean up before navigation
                TransitionLogger.logEvent('websocket_preparation', {
                    message: "Using WebSocketFactory cleanup"
                });
            }
        }
    },
    
    // Finalize WebSocket before actual navigation
    finalizeWebSocketForNavigation: function() {
        return new Promise(resolve => {
            // Actually close the WebSocket connection cleanly
            if (window.wsManager && typeof window.wsManager.close === 'function') {
                console.log("[ContractStatus] Closing WebSocket before navigation");
                
                try {
                    // Set the navigation flag
                    if (typeof window.wsManager.isNavigating !== 'undefined') {
                        window.wsManager.isNavigating = true;
                    }
                    
                    // First check if WebSocketFactory is available for proper cleanup
                    if (window.WebSocketFactory && typeof window.WebSocketFactory.cleanup === 'function') {
                        window.WebSocketFactory.cleanup();
                        TransitionLogger.logEvent('websocket_cleanup', {
                            method: "WebSocketFactory.cleanup()"
                        });
                    } else {
                        // Fall back to direct close method
                        window.wsManager.close(true);
                    }
                    
                    // Log the WebSocket state
                    if (window.wsManager.getState) {
                        const state = window.wsManager.getState();
                        TransitionLogger.logEvent('websocket_closed', { 
                            state: state,
                            forNavigation: true
                        });
                    }
                    
                    // Remove WebSocket manager reference
                    TransitionLogger.logEvent('websocket_cleanup', {
                        message: "Removing WebSocket manager reference"
                    });
                    
                    // Give time for close event to be sent before navigation
                    setTimeout(() => {
                        // Final cleanup
                        window.wsManager = null;
                        resolve();
                    }, 100);
                } catch (e) {
                    console.error("[ContractStatus] Error closing WebSocket:", e);
                    TransitionLogger.logEvent('websocket_error', {
                        message: "Error closing WebSocket",
                        error: e.message
                    });
                    // Continue with navigation even if there's an error
                    resolve();
                }
            } else {
                resolve();
            }
        });
    },
    // Validate contract with server
    validateContract: function(contractId) {
        return new Promise((resolve, reject) => {
            // Make API call to validate contract
            fetch(`/pages/contracts/${contractId}/status/`)
                .then(response => {
                    if (!response.ok) {
                        throw new Error(`Server returned ${response.status}`);
                    }
                    return response.json();
                })
                .then(data => {
                    TransitionLogger.logEvent('validation_response', { 
                        contractId: contractId,
                        status: data.status,
                        isValid: data.status === 'success' 
                    });
                    
                    // Consider contract valid if server returned success status
                    resolve(data.status === 'success');
                })
                .catch(error => {
                    TransitionLogger.logEvent('validation_request_error', { 
                        contractId: contractId,
                        error: error.message
                    });
                    
                    // For demo purposes, assume validation succeeds even if API fails
                    console.warn("ContractStatus: Validation API error, proceeding anyway:", error);
                    resolve(true);
                });
        });
    }
};

// Export the ContractStatus object
window.ContractStatus = ContractStatus;
window.TransitionLogger = TransitionLogger;

// Track page load events
document.addEventListener('DOMContentLoaded', () => {
    TransitionLogger.logEvent('page_loaded', { 
        url: window.location.href,
        referrer: document.referrer,
        contractId: window.CONTRACT_ID || 'undefined'
    });
});

// Track page unload events
window.addEventListener('beforeunload', () => {
    TransitionLogger.logEvent('page_unloading', { 
        url: window.location.href,
        contractId: window.CONTRACT_ID || 'undefined'
    });
    
    // Force save to storage
    TransitionLogger.saveToStorage();
}); 
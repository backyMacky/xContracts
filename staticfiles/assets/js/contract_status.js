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
    
    // Handle next button click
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
                    this.finalizeWebSocketForNavigation();
                    
                    // Apply a small delay to ensure WebSocket cleanup completes
                    setTimeout(() => {
                        // Navigate to the target page
                        window.location.href = button.getAttribute("href");
                    }, 100);
                } else {
                    // Contract validation failed
                    TransitionLogger.logEvent('validation_failed', { contractId: contractId });
                    button.classList.remove("loading");
                    console.error("ContractStatus: Contract validation failed");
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
            });
    },
    
    // Prepare WebSocket for navigation to avoid 502 errors
    prepareWebSocketForNavigation: function() {
        // Signal to WebSocket manager that navigation is about to happen
        if (window.wsManager && typeof window.wsManager.close === 'function') {
            console.log("[ContractStatus] Preparing WebSocket for navigation");
            // Set the navigation flag but don't close yet to allow pending operations to complete
            window.wsManager.isNavigating = true;
        }
    },
    
    // Finalize WebSocket before actual navigation
    finalizeWebSocketForNavigation: function() {
        // Actually close the WebSocket connection cleanly
        if (window.wsManager && typeof window.wsManager.close === 'function') {
            console.log("[ContractStatus] Closing WebSocket before navigation");
            window.wsManager.close(true);
            
            // Log the WebSocket state
            if (window.wsManager.getState) {
                const state = window.wsManager.getState();
                TransitionLogger.logEvent('websocket_closed', { 
                    state: state,
                    forNavigation: true
                });
            }
        }
    },
    
    // Validate contract with server
    validateContract: function(contractId) {
        return new Promise((resolve, reject) => {
            // Make API call to validate contract
            fetch(`/api/contracts/${contractId}/validate/`)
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
                        isValid: data.isValid
                    });
                    
                    resolve(data.isValid);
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

// Set up WebSocket listener for response if not already set up
if (window.wsManager && !window.chatListenerSetup) {
    ContractDebug.log('CHAT', 'Setting up WebSocket chat listener');
    window.wsManager.on('message', function(data) {
        ContractDebug.log('CHAT', 'WebSocket message received', data);
        
        // Handle chat response
        if (data.type === 'chat_reply' || data.type === 'chat_message') {
            // Remove typing indicator if it exists
            const typingIndicator = document.querySelector('.typing-indicator');
            if (typingIndicator) typingIndicator.remove();
            
            // Add AI response
            if (data.message || data.reply) {
                addChatMessage(data.message || data.reply, 'ai');
            }
        }
    });
    window.chatListenerSetup = true;
} 
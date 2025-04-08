// Debug module for logging with enhanced error reporting
const debug = {
    enabled: true,
    log: function(category, message, data) {
        if (!this.enabled) return;
        console.log(`[${category}] ${message}`, data || '');
    },
    error: function(category, message, error) {
        console.error(`[${category}] ${message}`, error || '');
        // Add additional diagnostics for WebSocket errors
        if (category === 'WEBSOCKET' && error) {
            console.error(`[${category}] Additional error details:`, {
                errorType: error.name,
                errorMessage: error.message,
                stack: error.stack
            });
        }
    }
};


// Function to check if chat elements exist
function hasChatElements() {
    const chatForm = document.getElementById('context-form');
    const messagesContainer = document.getElementById('chat-messages');
    const userInput = document.getElementById('user-message');
    return !!(chatForm && messagesContainer && userInput);
}

// Function to extract contract ID from URL with improved error handling
function extractContractIdFromUrl() {
    try {
        debug.log('CHAT', 'Attempting to extract contract ID from URL');
        const matches = window.location.pathname.match(/\/contracts\/(\d+)/);
        if (matches) {
            debug.log('CHAT', 'Extracted contract ID from URL path', matches[1]);
            return matches[1];
        }
        return null;
    } catch (e) {
        debug.error('CHAT', 'Error extracting contract ID from URL', e);
        return null;
    }
}

// Function to resolve contract ID from multiple sources with better fallbacks
function resolveContractId() {
    debug.log('CHAT', 'Resolving contract ID from multiple sources');
    
    // Try all possible sources for contract ID
    const hiddenField = document.getElementById('contract-id-field')?.value;
    const chatConfig = window.ChatConfig?.contractId;
    const windowVar = window.CONTRACT_ID;
    const localStorageValue = localStorage.getItem('current_contract_id');
    const sessionStorageValue = sessionStorage.getItem('current_contract_id');
    const urlParam = new URLSearchParams(window.location.search).get('contract_id') || extractContractIdFromUrl();
    
    debug.log('CHAT', 'Available contract ID sources', {
        hiddenField,
        chatConfig,
        windowVar,
        localStorage: localStorageValue,
        sessionStorage: sessionStorageValue,
        urlParam
    });
    
    // Prioritize in this order
    const resolvedId = hiddenField || 
                      chatConfig || 
                      urlParam || 
                      windowVar || 
                      localStorageValue || 
                      sessionStorageValue;
    
    if (!resolvedId || resolvedId === "undefined" || resolvedId === "") {
        debug.error('CHAT', 'Failed to resolve valid contract ID from any source');
        return null;
    }
    
    debug.log('CHAT', 'Resolved contract ID', resolvedId);
    return resolvedId;
}

// Sound manager with graceful fallback for missing files
class SoundManager {
    constructor() {
        this.sounds = {};
        this.enabled = true;
    }

    load(name, url) {
        try {
            const audio = new Audio(url);
            
            // Add error handling for missing files
            audio.addEventListener('error', (e) => {
                debug.log('SOUND', `Could not load sound file: ${url}`, e);
                // Create dummy audio object that does nothing when played
                this.sounds[name] = { 
                    play: function() { return Promise.resolve(); },
                    _errored: true 
                };
            });
            
            this.sounds[name] = audio;
            return true;
        } catch (e) {
            debug.error('SOUND', `Error creating audio: ${name}`, e);
            // Create dummy audio object
            this.sounds[name] = { 
                play: function() { return Promise.resolve(); },
                _errored: true 
            };
            return false;
        }
    }

    play(name) {
        if (!this.enabled) return Promise.resolve();
        if (!this.sounds[name]) {
            debug.log('SOUND', `Sound not loaded: ${name}`);
            return Promise.resolve();
        }
        
        // Return a promise that resolves immediately for errored sounds
        if (this.sounds[name]._errored) {
            return Promise.resolve();
        }
        
        return this.sounds[name].play().catch(e => {
            debug.log('SOUND', `Error playing sound: ${name}`, e);
            return Promise.resolve();
        });
    }

    toggle() {
        this.enabled = !this.enabled;
        return this.enabled;
    }
}

// Create sound manager instance
const soundManager = new SoundManager();

// Add haptic feedback for mobile devices with error handling
function vibrate(duration = 50) {
    try {
        if ('vibrate' in navigator) {
            navigator.vibrate(duration);
        }
    } catch (e) {
        debug.error('HAPTIC', 'Error triggering vibration', e);
    }
}

// Enhanced message display function with error handling
function addMessageToChat(message, type, isError = false) {
    try {
        const messagesContainer = document.getElementById('chat-messages');
        if (!messagesContainer) {
            debug.error('CHAT', 'Chat messages container not found');
            return;
        }
        
        // Create message element
        const messageElement = document.createElement('div');
        messageElement.className = `chat-message ${type}-message`;
        
        // Create message content
        const contentElement = document.createElement('div');
        contentElement.className = 'message-content';
        
        // Add sender name with avatar for AI messages
        if (type === 'ai') {
            const senderContainer = document.createElement('div');
            senderContainer.className = 'd-flex align-items-center mb-2';
            
            const avatarElement = document.createElement('div');
            avatarElement.className = 'ai-avatar me-2';
            avatarElement.innerHTML = '<i class="fas fa-robot text-primary"></i>';
            
            const nameElement = document.createElement('div');
            nameElement.className = 'text-primary fw-bold';
            nameElement.textContent = 'AI Assistant';
            
            senderContainer.appendChild(avatarElement);
            senderContainer.appendChild(nameElement);
            contentElement.appendChild(senderContainer);
        } else {
            const nameElement = document.createElement('div');
            nameElement.className = 'fw-bold mb-1';
            nameElement.textContent = 'You';
            contentElement.appendChild(nameElement);
        }
        
        // Add message text
        const textElement = document.createElement('div');
        textElement.className = 'message-text';
        
        if (isError) {
            textElement.classList.add('text-danger');
        }
        
        // Add message text with typing effect for AI messages
        if (type === 'ai') {
            let currentIndex = 0;
            const typingSpeed = 20; // milliseconds per character
            
            function typeNextCharacter() {
                if (currentIndex < message.length) {
                    textElement.textContent += message[currentIndex];
                    currentIndex++;
                    setTimeout(typeNextCharacter, typingSpeed);
                }
            }
            
            typeNextCharacter();
        } else {
            // For user messages, display immediately
            textElement.textContent = message;
        }
        
        contentElement.appendChild(textElement);
        
        // Add timestamp
        const timeElement = document.createElement('small');
        timeElement.className = 'text-muted d-block mt-2';
        timeElement.textContent = new Date().toLocaleTimeString();
        contentElement.appendChild(timeElement);
        
        messageElement.appendChild(contentElement);
        messagesContainer.appendChild(messageElement);
        
        // Scroll to bottom
        messagesContainer.scrollTop = messagesContainer.scrollHeight;
    } catch (e) {
        debug.error('CHAT', 'Error adding message to chat', e);
        // Fallback to simple console message if UI fails
        console.log(`[Message ${type}]: ${message}`);
    }
}

// Improved typing indicator with error handling
function addTypingIndicator() {
    const messagesContainer = document.getElementById('chat-messages');
    if (!messagesContainer) {
        debug.error('CHAT', 'Chat messages container not found');
        return null;
    }
    
    try {
        // Remove any existing typing indicator
        removeTypingIndicator();
        
        // Create message wrapper like a regular message
        const messageElement = document.createElement('div');
        messageElement.className = 'chat-message ai-message typing-message';
        
        // Create message content element
        const contentElement = document.createElement('div');
        contentElement.className = 'message-content';
        
        // Add typing animation
        const typingContainer = document.createElement('div');
        typingContainer.className = 'typing-animation';
        
        // Add three dots for typing animation
        for (let i = 0; i < 3; i++) {
            const dot = document.createElement('span');
            dot.className = 'typing-dot';
            typingContainer.appendChild(dot);
        }
        
        contentElement.appendChild(typingContainer);
        messageElement.appendChild(contentElement);
        messagesContainer.appendChild(messageElement);
        
        // Scroll to bottom
        messagesContainer.scrollTop = messagesContainer.scrollHeight;
        
        return messageElement;
    } catch (error) {
        debug.error('CHAT', 'Error adding typing indicator', error);
        return null;
    }
}

// Improved typing indicator removal with error handling
function removeTypingIndicator() {
    try {
        const messagesContainer = document.getElementById('chat-messages');
        if (!messagesContainer) return;
        
        const indicators = messagesContainer.querySelectorAll('.typing-message');
        indicators.forEach(indicator => {
            indicator.remove();
        });
    } catch (error) {
        debug.error('CHAT', 'Error removing typing indicator', error);
    }
}

// Enhanced WebSocket connection status check
function isWebSocketReady() {
    // First check if wsManager exists
    if (!window.wsManager) {
        debug.log('CHAT', 'WebSocket manager does not exist');
        return false;
    }
    
    try {
        // If isConnected method exists, use it (preferred)
        if (typeof window.wsManager.isConnected === 'function') {
            const connected = window.wsManager.isConnected();
            debug.log('CHAT', `WebSocket connection check using isConnected(): ${connected}`);
            return connected;
        }
        
        // Fall back to manual readyState check
        const isReady = window.wsManager.socket && 
                      window.wsManager.socket.readyState === WebSocket.OPEN && 
                      typeof window.wsManager.sendMessage === 'function';
        
        debug.log('CHAT', `WebSocket connection check using manual method: ${isReady}`);
        return isReady;
    } catch (e) {
        debug.error('CHAT', 'Error checking WebSocket connection', e);
        return false;
    }
}

// Enhanced message handling function with improved fallback
function handleWebSocketMessage(data) {
    debug.log('CHAT', 'Received WebSocket message', data);
    
    // Remove typing indicator
    removeTypingIndicator();
    
    // Process different message types
    if (data.type === 'chat_reply' || data.type === 'message') {
        const message = data.message || data.reply || 'No response received';
        addMessageToChat(message, 'ai');
        
        // Play sound if available
        soundManager.play('messageReceived');
    } else if (data.type === 'error') {
        addMessageToChat(`Error: ${data.message || 'Unknown error'}`, 'ai', true);
    } else if (data.type === 'processing' || data.type === 'typing') {
        // Server indicates it's processing the message
        debug.log('CHAT', 'Server is processing message');
        // Keep typing indicator visible
    }
    
    // Re-enable form
    const submitButton = document.querySelector('#context-form button[type="submit"]');
    const userInput = document.getElementById('user-message');
    if (submitButton) submitButton.disabled = false;
    if (userInput) userInput.disabled = false;
}

// Initialize WebSocket with fallback polling mechanism
function initializeChat() {
    debug.log('CHAT', 'Initializing chat functionality');
    
    // Check if already initialized
    if (window.chatInitialized) {
        debug.log('CHAT', 'Chat already initialized, skipping');
        return;
    }
    
    // Check if chat elements exist
    if (!hasChatElements()) {
        debug.log('CHAT', 'Chat elements not found - skipping initialization');
        return;
    }
    
    // First, ensure we have a valid contract ID
    const contractId = resolveContractId();
    if (!contractId) {
        debug.error('CHAT', 'No valid contract ID available - chat functionality limited');
        showChatError("Chat functionality limited: No valid contract ID found");
        return;
    }
    
    // Ensure CONTRACT_ID is globally available for other components
    window.CONTRACT_ID = contractId;
    
    // Store in storage for persistence
    try {
        localStorage.setItem('current_contract_id', contractId);
        sessionStorage.setItem('current_contract_id', contractId);
    } catch (e) {
        debug.error('CHAT', 'Error storing contract ID in storage', e);
    }
    
    debug.log('CHAT', 'Using contract ID for chat', contractId);
    
    const chatForm = document.getElementById('context-form');
    const messagesContainer = document.getElementById('chat-messages');
    const userInput = document.getElementById('user-message');
    
    // Add visual indicator for WebSocket status
    addWebSocketStatusIndicator(messagesContainer);
    
    // Initialize sound effects with graceful fallback
    soundManager.load('messageSent', '/static/assets/sounds/message-sent.mp3');
    soundManager.load('messageReceived', '/static/assets/sounds/message-received.mp3');
    soundManager.load('typing', '/static/assets/sounds/typing.mp3');
    
    // Set up form submission handler with improved error handling
    if (chatForm) {
        chatForm.addEventListener('submit', handleChatSubmit);
    }
    
    // Set up WebSocket connection with fallback mechanism
    setupWebSocketConnection(contractId);
    
    // Set up polling fallback if needed
    setupPollingFallback(contractId);
    
    // Update WebSocket connection status display
    updateWebSocketStatus();
    
    // Periodically check WebSocket status
    if (window.chatStatusInterval) {
        clearInterval(window.chatStatusInterval);
    }
    window.chatStatusInterval = setInterval(updateWebSocketStatus, 5000);
    
    // Mark chat as initialized
    window.chatInitialized = true;
    window.chatUsingFallback = false; // Track if we're using fallback mode
    debug.log('CHAT', 'Chat initialized successfully');
}

// Set up WebSocket connection with better error handling
function setupWebSocketConnection(contractId) {
    try {
        // IMPORTANT: Set up the WebSocket manager with the correct URL format
        if (!window.wsManager) {
            debug.log('CHAT', 'WebSocket manager not found, initializing');
            
            // Try to use WebSocketFactory if available (preferred method)
            if (window.WebSocketFactory && typeof window.WebSocketFactory.getInstance === 'function') {
                debug.log('CHAT', 'Using WebSocketFactory to initialize WebSocket');
                window.wsManager = window.WebSocketFactory.getInstance(contractId, {
                    urlFormat: 'contracts', // Use contracts format to match server routing
                    autoConnect: true,
                    reconnectOnFailure: true
                });
            } 
            // Fall back to EnhancedWebSocketManager if available
            else if (window.EnhancedWebSocketManager && typeof window.EnhancedWebSocketManager.getInstance === 'function') {
                debug.log('CHAT', 'Using EnhancedWebSocketManager to initialize WebSocket');
                window.wsManager = window.EnhancedWebSocketManager.getInstance(contractId, {
                    urlFormat: 'contracts' // Use contracts format to match server routing
                });
            }
            // Fall back to basic WebSocketManager
            else if (window.WebSocketManager) {
                debug.log('CHAT', 'Using basic WebSocketManager to initialize WebSocket');
                window.wsManager = new window.WebSocketManager(contractId, {
                    urlFormat: 'contracts' // Use contracts format to match server routing
                });
            }
            else {
                debug.error('CHAT', 'No WebSocket manager implementation found');
                window.chatUsingFallback = true; // Mark that we need to use fallback
            }
        } else {
            debug.log('CHAT', 'Using existing WebSocket manager');
            
            // Ensure the existing manager has the correct contract ID
            if (window.wsManager.contractId !== contractId && typeof window.wsManager.updateContractId === 'function') {
                debug.log('CHAT', 'Updating existing WebSocket manager contract ID');
                window.wsManager.updateContractId(contractId);
            }
        }
        
        // Set up WebSocket message listener if manager exists
        if (window.wsManager) {
            debug.log('CHAT', 'Setting up WebSocket message listener');
            
            // Remove any existing handlers to prevent duplicates
            if (typeof window.wsManager.off === 'function' && window.chatMessageHandler) {
                window.wsManager.off('message', window.chatMessageHandler);
            }
            
            // Store handler reference for potential cleanup later
            window.chatMessageHandler = handleWebSocketMessage;
            
            // Add the handler
            window.wsManager.on('message', window.chatMessageHandler);
            
            // Set up connection event listeners
            window.wsManager.on('connected', function() {
                window.chatUsingFallback = false;
                updateWebSocketStatus();
                debug.log('CHAT', 'WebSocket connected successfully');
            });
            
            window.wsManager.on('disconnected', function() {
                updateWebSocketStatus();
                debug.log('CHAT', 'WebSocket disconnected');
            });
            
            window.wsManager.on('error', function(err) {
                debug.error('CHAT', 'WebSocket error, enabling fallback mode', err);
                window.chatUsingFallback = true;
                updateWebSocketStatus();
            });
        } else {
            window.chatUsingFallback = true;
            debug.log('CHAT', 'No WebSocket manager available, using HTTP fallback');
        }
    } catch (e) {
        debug.error('CHAT', 'Error setting up WebSocket connection', e);
        window.chatUsingFallback = true;
    }
}

// Setup polling fallback for WebSocket status
function setupPollingFallback(contractId) {
    if (window.statusCheckInterval) {
        clearInterval(window.statusCheckInterval);
    }
    
    // Only start polling if we're in fallback mode or WebSocket is having issues
    if (window.chatUsingFallback) {
        debug.log('CHAT', 'Setting up polling fallback for contract status');
        window.statusCheckInterval = setInterval(function() {
            fetch(`/pages/contracts/${contractId}/status/`)
                .then(response => response.json())
                .then(data => {
                    debug.log('CHAT', 'Polling status result:', data);
                    // Check if we should try to reconnect WebSocket
                    if (data.status === 'success' && !isWebSocketReady() && window.wsManager) {
                        debug.log('CHAT', 'Attempting to reconnect WebSocket from polling');
                        if (typeof window.wsManager.connect === 'function') {
                            window.wsManager.connect();
                        }
                    }
                })
                .catch(err => debug.error('CHAT', 'Error in status polling', err));
        }, 10000); // Poll every 10 seconds
    }
}

// Add visual indicator for WebSocket status
function addWebSocketStatusIndicator(container) {
    if (!container) {
        debug.log('CHAT', 'Cannot add WebSocket status indicator - container is null');
        return;
    }
    
    try {
        // Check if indicator already exists to avoid duplicates
        if (document.getElementById('ws-status')) {
            return;
        }
        
        const statusIndicator = document.createElement('div');
        statusIndicator.id = 'ws-status';
        statusIndicator.className = 'ws-status-indicator';
        statusIndicator.innerHTML = '<span class="status-dot"></span><span class="status-text">Connecting...</span>';
        statusIndicator.style.cssText = 'position: absolute; top: 10px; right: 10px; font-size: 12px; padding: 5px; border-radius: 4px; background: rgba(0,0,0,0.1); display: flex; align-items: center; gap: 5px;';
        
        const dot = statusIndicator.querySelector('.status-dot');
        if (dot) {
            dot.style.cssText = 'width: 8px; height: 8px; border-radius: 50%; background: orange; display: inline-block;';
        }
        
        // Add to parent container (with positioning)
        const parentContainer = container.parentElement;
        if (parentContainer) {
            if (getComputedStyle(parentContainer).position === 'static') {
                parentContainer.style.position = 'relative';
            }
            parentContainer.appendChild(statusIndicator);
        }
    } catch (error) {
        debug.error('CHAT', 'Error adding WebSocket status indicator', error);
    }
}

// Update WebSocket connection status display
function updateWebSocketStatus() {
    const statusIndicator = document.getElementById('ws-status');
    
    // Early return if element doesn't exist, instead of throwing error
    if (!statusIndicator) {
        debug.log('CHAT', 'WebSocket status indicator not found - skipping update');
        return;
    }
    
    try {
        const statusDot = statusIndicator.querySelector('.status-dot');
        const statusText = statusIndicator.querySelector('.status-text');
        
        // Additional safety check for child elements
        if (!statusDot || !statusText) {
            debug.log('CHAT', 'WebSocket status child elements not found');
            return;
        }
        
        let isConnected = false;
        let statusMessage = 'Disconnected (Using HTTP Fallback)';
        let color = 'orange'; // Default to orange for fallback mode
        
        if (window.wsManager && window.wsManager.socket) {
            switch(window.wsManager.socket.readyState) {
                case WebSocket.CONNECTING:
                    statusMessage = 'Connecting...';
                    color = 'orange';
                    break;
                case WebSocket.OPEN:
                    statusMessage = 'Connected';
                    color = 'green';
                    isConnected = true;
                    break;
                case WebSocket.CLOSING:
                    statusMessage = 'Closing...';
                    color = 'orange';
                    break;
                case WebSocket.CLOSED:
                    statusMessage = window.chatUsingFallback ? 
                        'Using HTTP Fallback' :
                        'Disconnected';
                    color = window.chatUsingFallback ? 'orange' : 'red';
                    break;
            }
        } else if (window.chatUsingFallback) {
            statusMessage = 'Using HTTP Fallback';
            color = 'orange';
        }
        
        // Only update DOM if elements exist and have style property
        if (statusDot && typeof statusDot.style !== 'undefined') {
            statusDot.style.background = color;
        }
        if (statusText) {
            statusText.textContent = statusMessage;
        }
        
        // Update form elements based on connection status - in fallback mode, we don't disable
        const submitButton = document.querySelector('#context-form button[type="submit"]');
        if (submitButton) {
            // Enable button if connected or in fallback mode
            submitButton.disabled = !(isConnected || window.chatUsingFallback);
            submitButton.title = isConnected ? 'Send message' : 
                window.chatUsingFallback ? 'Send message (HTTP fallback)' : 'Connection unavailable';
        }
    } catch (error) {
        debug.error('CHAT', 'Error updating WebSocket status', error);
    }
}

// Enhanced chat form submission handler with improved fallback
function handleChatSubmit(e) {
    e.preventDefault();
    e.stopPropagation();
    
    const form = e.target;
    const userInput = form.querySelector('#user-message');
    const submitButton = form.querySelector('button[type="submit"]');
    
    if (!userInput) {
        debug.error('CHAT', 'User input element not found');
        return;
    }
    
    const message = userInput.value.trim();
    if (!message) return;
    
    // Disable form while processing
    if (submitButton) submitButton.disabled = true;
    userInput.disabled = true;
    
    // Add user message to chat immediately
    addMessageToChat(message, 'user');
    
    // Play sound effect
    soundManager.play('messageSent');
    
    // Add haptic feedback for mobile
    vibrate(50);
    
    // Clear input
    userInput.value = '';
    
    // Show typing indicator
    addTypingIndicator();
    
    // Get contract ID with more robust checks
    const contractId = window.CONTRACT_ID || resolveContractId();
    
    debug.log('CHAT', 'Sending message', { contractId, messageLength: message.length });
    
    if (!contractId) {
        debug.error('CHAT', 'No valid contract ID found');
        removeTypingIndicator();
        addMessageToChat('Error: Unable to process message - contract ID not found', 'ai', true);
        
        // Re-enable form
        if (submitButton) submitButton.disabled = false;
        userInput.disabled = false;
        return;
    }
    
    // Try WebSocket first if available and not in fallback mode
    if (!window.chatUsingFallback && isWebSocketReady()) {
        debug.log('CHAT', 'Sending message via WebSocket', {contractId: contractId, messageLength: message.length});
        
        try {
            const success = window.wsManager.sendMessage({
                type: 'chat_message',
                message: message,
                contract_id: contractId,
                timestamp: new Date().toISOString()
            });
            
            debug.log('CHAT', 'WebSocket message sent status', { success });
            
            // If WebSocket message sending failed, fall back to HTTP
            if (!success) {
                debug.log('CHAT', 'WebSocket message send failed, falling back to HTTP');
                window.chatUsingFallback = true;
                useFallbackHttp(contractId, message, submitButton, userInput);
            }
        } catch (error) {
            debug.error('CHAT', 'Error sending WebSocket message', error);
            removeTypingIndicator();
            addMessageToChat('Using standard HTTP for chat instead of WebSocket...', 'ai');
            
            // Mark as using fallback and try HTTP fallback
            window.chatUsingFallback = true;
            useFallbackHttp(contractId, message, submitButton, userInput);
        }
    } else {
        // WebSocket not available or in fallback mode, use fetch API
        debug.log('CHAT', 'WebSocket not available, using fetch fallback');
        useFallbackHttp(contractId, message, submitButton, userInput);
    }
}

// Enhanced HTTP fallback function with improved error handling
function useFallbackHttp(contractId, message, submitButton, userInput) {
    debug.log('CHAT', 'Using HTTP fallback for message', { contractId, messageLength: message.length });
    
    fetch(`/pages/contracts/${contractId}/context/`, {
        method: 'POST',
        headers: {
            'Content-Type': 'application/json',
            'X-CSRFToken': getCsrfToken(),
            'X-Requested-With': 'XMLHttpRequest'
        },
        body: JSON.stringify({ 
            message: message,
            using_fallback: true,  // Indicate this is a fallback request
            timestamp: new Date().toISOString()
        })
    })
    .then(response => {
        if (!response.ok) {
            throw new Error(`Server responded with ${response.status}: ${response.statusText}`);
        }
        return response.json();
    })
    .then(data => {
        // Remove typing indicator
        removeTypingIndicator();
        
        // Add AI response
        if (data.status === 'success') {
            addMessageToChat(data.response || 'No response content received', 'ai');
        } else {
            addMessageToChat(data.message || 'Error processing your message', 'ai', true);
        }
    })
    .catch(error => {
        debug.error('CHAT', 'Error in fetch fallback', error);
        removeTypingIndicator();
        
        // Attempt retry with a simpler content-type if the first attempt failed
        if (error.message.includes('400') || error.message.includes('415')) {
            debug.log('CHAT', 'Retrying with form data instead of JSON');
            
            // Create form data for retry
            const formData = new FormData();
            formData.append('message', message);
            formData.append('using_fallback', 'true');
            
            fetch(`/pages/contracts/${contractId}/context/`, {
                method: 'POST',
                headers: {
                    'X-CSRFToken': getCsrfToken()
                },
                body: formData
            })
            .then(response => {
                if (!response.ok) {
                    throw new Error(`Server responded with ${response.status} on retry`);
                }
                return response.json();
            })
            .then(data => {
                addMessageToChat(data.response || data.message || 'Response received', 'ai');
            })
            .catch(retryError => {
                debug.error('CHAT', 'Error in fetch retry', retryError);
                addMessageToChat(`Error communicating with server. Please try again later.`, 'ai', true);
            })
            .finally(() => {
                // Re-enable form
                if (submitButton) submitButton.disabled = false;
                if (userInput) userInput.disabled = false;
            });
        } else {
            // Show error message for non-retry scenarios
            addMessageToChat(`Error: ${error.message}`, 'ai', true);
            
            // Re-enable form
            if (submitButton) submitButton.disabled = false;
            if (userInput) userInput.disabled = false;
        }
    })
    .finally(() => {
        // This will execute if we didn't enter the retry block
        if (!document.querySelector('.typing-message')) {
            // Only re-enable form if typing indicator is gone (meaning we didn't enter retry)
            if (submitButton) submitButton.disabled = false;
            if (userInput) userInput.disabled = false;
        }
    });
}

// Enhanced CSRF token retrieval with fallbacks
function getCsrfToken() {
    // Try to get from cookies first
    const csrfCookie = document.cookie.split(';').find(cookie => cookie.trim().startsWith('csrftoken='));
    if (csrfCookie) {
        return csrfCookie.split('=')[1];
    }
    
    // Try to get from hidden input
    const csrfInput = document.querySelector('[name=csrfmiddlewaretoken]');
    if (csrfInput) {
        return csrfInput.value;
    }
    
    // Try to get from meta tag
    const csrfMeta = document.querySelector('meta[name="csrf-token"]');
    if (csrfMeta) {
        return csrfMeta.getAttribute('content');
    }
    
    // Log warning if not found
    debug.error('CHAT', 'CSRF token not found - requests may fail');
    return '';
}

// Show visible error in chat container
function showChatError(message) {
    const chatContainer = document.getElementById('chat-messages');
    if (!chatContainer) return;
    
    try {
        const errorDiv = document.createElement('div');
        errorDiv.className = 'alert alert-danger';
        errorDiv.textContent = message;
        
        // Insert at top of container
        if (chatContainer.firstChild) {
            chatContainer.insertBefore(errorDiv, chatContainer.firstChild);
        } else {
            chatContainer.appendChild(errorDiv);
        }
        
        // Set a timeout to remove the error after some time
        setTimeout(() => {
            try {
                if (errorDiv.parentNode) {
                    errorDiv.parentNode.removeChild(errorDiv);
                }
            } catch (e) {
                debug.error('CHAT', 'Error removing error message', e);
            }
        }, 10000); // Remove after 10 seconds
    } catch (e) {
        debug.error('CHAT', 'Error showing chat error message', e);
        console.error(`Chat Error: ${message}`);
    }
}

// Add manual reconnect button to improve UX
function addReconnectButton(container) {
    if (!container) return;
    
    try {
        // Check if button already exists
        if (document.getElementById('ws-reconnect-btn')) {
            return;
        }
        
        const reconnectButton = document.createElement('button');
        reconnectButton.id = 'ws-reconnect-btn';
        reconnectButton.className = 'btn btn-sm btn-primary mt-2';
        reconnectButton.innerHTML = '<i class="fas fa-sync-alt me-1"></i>Reconnect';
        reconnectButton.style.cssText = 'position: absolute; top: 40px; right: 10px; font-size: 12px; z-index: 100;';
        reconnectButton.onclick = function() {
            this.disabled = true;
            this.innerHTML = '<i class="fas fa-spinner fa-spin me-1"></i>Connecting...';
            
            try {
                if (window.wsManager && typeof window.wsManager.connect === 'function') {
                    window.wsManager.reconnectAttempts = 0;
                    window.wsManager.connect();
                    
                    // Reset fallback mode to give WebSocket another chance
                    window.chatUsingFallback = false;
                    
                    // Update status
                    updateWebSocketStatus();
                    
                    setTimeout(() => {
                        this.disabled = false;
                        this.innerHTML = '<i class="fas fa-sync-alt me-1"></i>Reconnect';
                    }, 3000);
                } else {
                    // Try to reinitialize
                    setupWebSocketConnection(window.CONTRACT_ID);
                    this.disabled = false;
                    this.innerHTML = '<i class="fas fa-sync-alt me-1"></i>Reconnect';
                }
            } catch (e) {
                debug.error('CHAT', 'Error in manual reconnect', e);
                this.disabled = false;
                this.innerHTML = '<i class="fas fa-sync-alt me-1"></i>Reconnect';
            }
        };
        
        // Add to parentContainer - position it below the status indicator
        const parentContainer = container.parentElement;
        if (parentContainer) {
            if (getComputedStyle(parentContainer).position === 'static') {
                parentContainer.style.position = 'relative';
            }
            parentContainer.appendChild(reconnectButton);
        }
    } catch (e) {
        debug.error('CHAT', 'Error adding reconnect button', e);
    }
}

// Initialize robust chat system with fallbacks
document.addEventListener('DOMContentLoaded', function() {
    // Only proceed if chat elements exist
    if (!hasChatElements()) {
        debug.log('CHAT', 'Chat elements not found - skipping initialization');
        return;
    }
    
    // Add reconnect button
    const chatContainer = document.getElementById('chat-messages');
    if (chatContainer) {
        addReconnectButton(chatContainer);
    }
    
    // Check if WebSocket is already initialized
    if (window.wsManager) {
        initializeChat();
    } else {
        // Wait for WebSocket to be ready
        let attempts = 0;
        const maxAttempts = 10; // Try for 1 second before falling back
        
        const checkInterval = setInterval(function() {
            attempts++;
            
            if (window.wsManager) {
                clearInterval(checkInterval);
                initializeChat();
            } else if (attempts >= maxAttempts) {
                clearInterval(checkInterval);
                // Initialize chat in fallback mode even without WebSocket
                window.chatUsingFallback = true;
                initializeChat();
                
                debug.log('CHAT', 'Initialized chat in HTTP fallback mode');
                updateWebSocketStatus();
            }
        }, 100);
    }
    
    // Force enable all submit buttons after a delay
    setTimeout(function() {
        try {
            const submitButtons = document.querySelectorAll('button[type="submit"]');
            submitButtons.forEach(button => {
                button.disabled = false;
                button.title = 'Send message';
            });
            
            debug.log('CHAT', 'Forcibly enabled submit buttons');
        } catch (e) {
            debug.error('CHAT', 'Error enabling submit buttons', e);
        }
    }, 3000);
});

// Function to scroll to a section smoothly
window.scrollToSection = function(sectionId) {
    debug.log('SCROLL', `Scrolling to section: ${sectionId}`);
    const section = document.getElementById(sectionId);
    if (section) {
        section.scrollIntoView({ 
            behavior: 'smooth',
            block: 'start'
        });
    } else {
        debug.error('SCROLL', `Section not found: ${sectionId}`);
    }
};
// Debug module for logging
const debug = {
    enabled: true,
    log: function(category, message, data) {
        if (!this.enabled) return;
        console.log(`[${category}] ${message}`, data || '');
    },
    error: function(category, message, error) {
        console.error(`[${category}] ${message}`, error || '');
    }
};

// Function to check if chat elements exist
function hasChatElements() {
    const chatForm = document.getElementById('context-form');
    const messagesContainer = document.getElementById('chat-messages');
    const userInput = document.getElementById('user-message');
    return !!(chatForm && messagesContainer && userInput);
}

// Function to extract contract ID from URL
function extractContractIdFromUrl() {
    debug.log('CHAT', 'Attempting to extract contract ID from URL');
    const matches = window.location.pathname.match(/\/contracts\/(\d+)/);
    if (matches) {
        debug.log('CHAT', 'Extracted contract ID from URL path', matches[1]);
        return matches[1];
    }
    return null;
}

// Function to resolve contract ID from multiple sources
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

// Add sound effects for chat interactions
let chatSounds = null;

// Initialize sound effects only if chat elements exist
function initializeChatSounds() {
    if (!hasChatElements()) return;
    
    chatSounds = {
        messageSent: new Audio('/static/assets/sounds/message-sent.mp3'),
        messageReceived: new Audio('/static/assets/sounds/message-received.mp3'),
        typing: new Audio('/static/assets/sounds/typing.mp3')
    };
    
    // Add error handlers to prevent console errors for missing files
    Object.keys(chatSounds).forEach(key => {
        chatSounds[key].addEventListener('error', (e) => {
            console.log('Could not load sound file:', e.target.src);
            // Replace with dummy function to prevent future errors
            chatSounds[key] = { play: function() { return Promise.resolve(); } };
        });
    });
}

// Add haptic feedback for mobile devices
function vibrate(duration = 50) {
    if ('vibrate' in navigator) {
        navigator.vibrate(duration);
    }
}

// Add message to chat with typing effect
function addMessageToChat(message, type, isError = false) {
    const messagesContainer = document.getElementById('chat-messages');
    if (!messagesContainer) {
        console.error('Chat messages container not found');
        return;
    }
    
    // Create message element
    const messageElement = document.createElement('div');
    messageElement.className = `chat-message ${type}-message`;
    
    // Create message content
    const contentElement = document.createElement('div');
    contentElement.className = 'message-content';
    
    // Add message text with typing effect for AI messages
    if (type === 'ai') {
        const textElement = document.createElement('div');
        textElement.className = 'message-text';
        contentElement.appendChild(textElement);
        
        // Type out the message character by character
        let currentIndex = 0;
        const typingSpeed = 30; // milliseconds per character
        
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
        contentElement.textContent = message;
    }
    
    messageElement.appendChild(contentElement);
    messagesContainer.appendChild(messageElement);
    
    // Scroll to bottom
    messagesContainer.scrollTop = messagesContainer.scrollHeight;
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
        
        // Add sender name with avatar for AI messages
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

// Add message reactions
function addMessageReactions(messageDiv) {
    const reactions = ['👍', '👎', '❤️', '🤔', '💡'];
    const reactionsContainer = document.createElement('div');
    reactionsContainer.className = 'message-reactions';
    
    reactions.forEach(reaction => {
        const button = document.createElement('button');
        button.className = 'reaction-btn';
        button.innerHTML = reaction;
        button.onclick = () => {
            button.classList.toggle('active');
            // Animate the reaction
            button.style.transform = 'scale(1.2)';
            setTimeout(() => {
                button.style.transform = 'scale(1)';
            }, 200);
        };
        reactionsContainer.appendChild(button);
    });
    
    messageDiv.querySelector('.message-bubble').appendChild(reactionsContainer);
}

// Add WebSocket connection check function
function isWebSocketReady() {
    // First check if wsManager exists
    if (!window.wsManager) {
        debug.log('CHAT', 'WebSocket manager does not exist');
        return false;
    }
    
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
}

// Function to handle messages from WebSocket
function handleWebSocketMessage(data) {
    debug.log('CHAT', 'Received WebSocket message', data);
    
    // Remove typing indicator
    removeTypingIndicator();
    
    // Process different message types
    if (data.type === 'chat_reply' || data.type === 'message') {
        const message = data.message || data.reply || 'No response received';
        addMessageToChat(message, 'ai');
        
        // Play sound if available
        if (chatSounds && chatSounds.messageReceived) {
            chatSounds.messageReceived.play().catch(e => {
                debug.log('CHAT', 'Could not play message sound', e);
            });
        }
    } else if (data.type === 'error') {
        addMessageToChat(`Error: ${data.message || 'Unknown error'}`, 'ai', true);
    }
    
    // Re-enable form
    const submitButton = document.querySelector('#context-form button[type="submit"]');
    const userInput = document.getElementById('user-message');
    if (submitButton) submitButton.disabled = false;
    if (userInput) userInput.disabled = false;
}

// Update initializeChat to properly set up WebSocket listeners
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
    
    // Initialize sound effects
    initializeChatSounds();
    
    // Set up form submission handler with improved error handling
    if (chatForm) {
        chatForm.addEventListener('submit', handleChatSubmit);
    }
    
    // Update WebSocket connection status display
    updateWebSocketStatus();
    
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
        }
    } else {
        debug.log('CHAT', 'Using existing WebSocket manager');
        
        // Ensure the existing manager has the correct contract ID
        if (window.wsManager.contractId !== contractId && typeof window.wsManager.updateContractId === 'function') {
            debug.log('CHAT', 'Updating existing WebSocket manager contract ID');
            window.wsManager.updateContractId(contractId);
        }
    }
    
    // Set up WebSocket message listener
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
            updateWebSocketStatus();
            debug.log('CHAT', 'WebSocket connected successfully');
        });
        
        window.wsManager.on('disconnected', function() {
            updateWebSocketStatus();
            debug.log('CHAT', 'WebSocket disconnected');
        });
    } else {
        debug.error('CHAT', 'WebSocket manager not available');
    }
    
    // Periodically check WebSocket status
    if (window.chatStatusInterval) {
        clearInterval(window.chatStatusInterval);
    }
    window.chatStatusInterval = setInterval(updateWebSocketStatus, 5000);
    
    // Mark chat as initialized
    window.chatInitialized = true;
    debug.log('CHAT', 'Chat initialized successfully');
}

// Add visual indicator for WebSocket status
function addWebSocketStatusIndicator(container) {
    if (!container) {
        console.log('Cannot add WebSocket status indicator - container is null');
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
        console.error('Error adding WebSocket status indicator:', error);
    }
}

// Update WebSocket connection status display
function updateWebSocketStatus() {
    const statusIndicator = document.getElementById('ws-status');
    
    // Early return if element doesn't exist, instead of throwing error
    if (!statusIndicator) {
        console.log('[CHAT] WebSocket status indicator not found - skipping update');
        return;
    }
    
    try {
        const statusDot = statusIndicator.querySelector('.status-dot');
        const statusText = statusIndicator.querySelector('.status-text');
        
        // Additional safety check for child elements
        if (!statusDot || !statusText) {
            console.log('[CHAT] WebSocket status child elements not found');
            return;
        }
        
        let isConnected = false;
        let statusMessage = 'Disconnected';
        let color = 'red';
        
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
                    statusMessage = 'Disconnected';
                    color = 'red';
                    break;
            }
        }
        
        // Only update DOM if elements exist and have style property
        if (statusDot && typeof statusDot.style !== 'undefined') {
            statusDot.style.background = color;
        }
        if (statusText) {
            statusText.textContent = statusMessage;
        }
        
        // Update form elements based on connection status
        const submitButton = document.querySelector('#context-form button[type="submit"]');
        if (submitButton) {
            submitButton.disabled = !isConnected;
            submitButton.title = isConnected ? 'Send message' : 'Connection unavailable';
        }
    } catch (error) {
        console.error('[CHAT] Error updating WebSocket status', error);
    }
}

// Update the chat form submission handler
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
    if (chatSounds && chatSounds.messageSent) {
        chatSounds.messageSent.play().catch(e => {});
    }
    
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
    
    // Try WebSocket first
    if (isWebSocketReady()) {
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
                useFallbackHttp(contractId, message, submitButton, userInput);
            }
        } catch (error) {
            debug.error('CHAT', 'Error sending WebSocket message', error);
            removeTypingIndicator();
            addMessageToChat('Error sending message. Trying alternative method...', 'ai', true);
            
            // Try HTTP fallback
            useFallbackHttp(contractId, message, submitButton, userInput);
        }
    } else {
        // WebSocket not available, use fetch API as fallback
        debug.log('CHAT', 'WebSocket not available, using fetch fallback');
        useFallbackHttp(contractId, message, submitButton, userInput);
    }
}

// Separate function for HTTP fallback to avoid code duplication
function useFallbackHttp(contractId, message, submitButton, userInput) {
    debug.log('CHAT', 'Using HTTP fallback for message', { contractId, messageLength: message.length });
    
    fetch(`/pages/contracts/${contractId}/context/`, {
        method: 'POST',
        headers: {
            'Content-Type': 'application/json',
            'X-CSRFToken': getCsrfToken()
        },
        body: JSON.stringify({ message: message })
    })
    .then(response => {
        if (!response.ok) {
            throw new Error(`Server responded with ${response.status}`);
        }
        return response.json();
    })
    .then(data => {
        // Remove typing indicator
        removeTypingIndicator();
        
        // Add AI response
        if (data.response || data.message) {
            addMessageToChat(data.response || data.message, 'ai');
        } else {
            addMessageToChat('Received empty response from server', 'ai', true);
        }
    })
    .catch(error => {
        debug.error('CHAT', 'Error in fetch fallback', error);
        removeTypingIndicator();
        addMessageToChat(`Error: ${error.message}`, 'ai', true);
    })
    .finally(() => {
        // Re-enable form
        if (submitButton) submitButton.disabled = false;
        if (userInput) userInput.disabled = false;
    });
}

// Get CSRF token from cookies
function getCsrfToken() {
    const csrfCookie = document.cookie.split(';').find(cookie => cookie.trim().startsWith('csrftoken='));
    if (csrfCookie) {
        return csrfCookie.split('=')[1];
    }
    // Try to get from hidden input
    const csrfInput = document.querySelector('[name=csrfmiddlewaretoken]');
    return csrfInput ? csrfInput.value : '';
}

// Show visible error in chat container
function showChatError(message) {
    const chatContainer = document.getElementById('chat-messages');
    if (!chatContainer) return;
    
    const errorDiv = document.createElement('div');
    errorDiv.className = 'alert alert-danger';
    errorDiv.textContent = message;
    
    // Insert at top of container
    if (chatContainer.firstChild) {
        chatContainer.insertBefore(errorDiv, chatContainer.firstChild);
    } else {
        chatContainer.appendChild(errorDiv);
    }
}

// Add this right after the WebSocket is initialized
if (window.wsManager) {
    // Add manual connect method
    window.wsManager.manualConnect = function() {
        console.log('Manually connecting WebSocket...');
        this.reconnectAttempts = 0;
        this.connect();
    };
    
    // Add a retry button to the UI
    const chatContainer = document.querySelector('#chat-messages');
    if (chatContainer) {
        const retryButton = document.createElement('button');
        retryButton.className = 'btn btn-sm btn-warning mt-2';
        retryButton.innerHTML = '<i class="fas fa-sync-alt me-1"></i>Reconnect';
        retryButton.onclick = function() {
            if (window.wsManager && window.wsManager.manualConnect) {
                window.wsManager.manualConnect();
                this.disabled = true;
                setTimeout(() => this.disabled = false, 5000);
            }
        };
        chatContainer.parentElement.appendChild(retryButton);
    }
}

setTimeout(function() {
    // Force enable all form buttons
    const submitButtons = document.querySelectorAll('button[type="submit"]');
    submitButtons.forEach(button => {
        button.disabled = false;
        button.title = 'Send message';
    });
    
    console.log('Forcibly enabled submit buttons');
}, 3000);


// Wait for WebSocket to be ready before initializing chat
document.addEventListener('DOMContentLoaded', function() {
    // Only proceed if chat elements exist
    if (!hasChatElements()) {
        console.log('Chat elements not found - skipping initialization');
        return;
    }
    
    // Check if WebSocket is already initialized
    if (window.wsManager) {
        initializeChat();
    } else {
        // Wait for WebSocket to be ready
        const checkInterval = setInterval(function() {
            if (window.wsManager) {
                clearInterval(checkInterval);
                initializeChat();
            }
        }, 100);
        
        // Timeout after 5 seconds
        setTimeout(function() {
            clearInterval(checkInterval);
            // Initialize chat even without WebSocket
            initializeChat();
        }, 5000);
    }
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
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

// Add typing indicator
function addTypingIndicator() {
    const messagesContainer = document.getElementById('chat-messages');
    if (!messagesContainer) {
        console.error('Chat messages container not found');
        return null;
    }
    
    // Remove any existing typing indicator
    removeTypingIndicator();
    
    // Create typing indicator
    const indicator = document.createElement('div');
    indicator.className = 'typing-indicator';
    
    // Create dots container
    const dotsContainer = document.createElement('div');
    dotsContainer.className = 'typing-dots';
    
    // Add three dots
    for (let i = 0; i < 3; i++) {
        const dot = document.createElement('span');
        dot.className = 'typing-dot';
        dotsContainer.appendChild(dot);
    }
    
    indicator.appendChild(dotsContainer);
    messagesContainer.appendChild(indicator);
    
    // Scroll to bottom
    messagesContainer.scrollTop = messagesContainer.scrollHeight;
    
    return indicator;
}

// Remove typing indicator
function removeTypingIndicator() {
    const messagesContainer = document.getElementById('chat-messages');
    if (!messagesContainer) return;
    
    const indicator = messagesContainer.querySelector('.typing-indicator');
    if (indicator) {
        indicator.remove();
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
    return window.wsManager && 
           typeof window.wsManager.sendMessage === 'function' && 
           window.wsManager.socket && 
           window.wsManager.socket.readyState === WebSocket.OPEN;
}

// Initialize chat functionality
function initializeChat() {
    // Check if already initialized
    if (window.chatInitialized) {
        console.log('Chat already initialized');
        return;
    }
    
    // Check if chat elements exist
    if (!hasChatElements()) {
        console.log('Chat elements not found - skipping initialization');
        return;
    }
    
    const chatForm = document.getElementById('context-form');
    const messagesContainer = document.getElementById('chat-messages');
    const userInput = document.getElementById('user-message');
    
    // Initialize sound effects
    initializeChatSounds();
    
    // Set up form submission handler
    chatForm.addEventListener('submit', async function(e) {
        e.preventDefault();
        e.stopPropagation();
        
        const message = userInput.value.trim();
        if (!message) return;
        
        // Disable form while processing
        const submitButton = chatForm.querySelector('button[type="submit"]');
        submitButton.disabled = true;
        userInput.disabled = true;
        
        try {
            // Add user message to chat
            addMessageToChat(message, 'user');
            
            // Clear input
            userInput.value = '';
            
            // Show typing indicator immediately
            addTypingIndicator();
            
            // Get contract ID
            const contractId = window.CONTRACT_ID;
            if (!contractId) {
                throw new Error('Contract ID not found');
            }
            
            // Try WebSocket first
            if (isWebSocketReady()) {
                console.log('Sending message via WebSocket');
                window.wsManager.sendMessage({
                    type: 'chat_message',
                    message: message,
                    contract_id: contractId
                });
            } else {
                // Fallback to AJAX
                console.log('WebSocket not available, using AJAX fallback');
                const response = await fetch(`/pages/contracts/${contractId}/chat/`, {
                    method: 'POST',
                    headers: {
                        'Content-Type': 'application/json',
                        'X-CSRFToken': document.querySelector('[name=csrfmiddlewaretoken]').value
                    },
                    body: JSON.stringify({ message: message })
                });
                
                if (!response.ok) {
                    throw new Error('Failed to get response');
                }
                
                const data = await response.json();
                
                // Remove typing indicator before showing response
                removeTypingIndicator();
                
                // Add AI response with typing effect
                if (data.reply) {
                    addMessageToChat(data.reply, 'ai');
                }
            }
        } catch (error) {
            console.error('Chat error:', error);
            // Remove typing indicator
            removeTypingIndicator();
            // Add error message
            addMessageToChat('Sorry, I encountered an error processing your request. Please try again.', 'ai', true);
        } finally {
            // Re-enable form
            submitButton.disabled = false;
            userInput.disabled = false;
            userInput.focus();
        }
    });
    
    // Set up WebSocket message handler
    if (window.wsManager && !window.chatListenerSetup) {
        window.wsManager.on('message', function(data) {
            console.log('WebSocket message received:', data);
            
            // Remove typing indicator before showing response
            removeTypingIndicator();
            
            if (data.type === 'chat_reply' || data.type === 'chat_message') {
                if (data.message || data.reply) {
                    addMessageToChat(data.message || data.reply, 'ai');
                }
            } else if (data.message === 'Message received, but no AI response generated.') {
                addMessageToChat('I apologize, but I encountered an error generating a response. Please try again.', 'ai', true);
            }
            
            // Re-enable form
            const submitButton = chatForm.querySelector('button[type="submit"]');
            const userInput = document.getElementById('user-message');
            if (submitButton) submitButton.disabled = false;
            if (userInput) {
                userInput.disabled = false;
                userInput.focus();
            }
        });
        window.chatListenerSetup = true;
    }
    
    // Add input animations
    userInput.addEventListener('focus', () => {
        userInput.parentElement.classList.add('input-focused');
    });
    
    userInput.addEventListener('blur', () => {
        userInput.parentElement.classList.remove('input-focused');
    });
    
    // Add character counter
    const charCounter = document.createElement('div');
    charCounter.className = 'char-counter';
    userInput.parentElement.appendChild(charCounter);
    
    userInput.addEventListener('input', () => {
        const count = userInput.value.length;
        charCounter.textContent = `${count}/500`;
        if (count > 450) {
            charCounter.classList.add('warning');
        } else {
            charCounter.classList.remove('warning');
        }
    });
    
    // Add message suggestions
    const suggestions = [
        "What are the key deliverables?",
        "Explain the payment terms",
        "What are the risks?",
        "Summarize the contract"
    ];
    
    const suggestionsContainer = document.createElement('div');
    suggestionsContainer.className = 'message-suggestions';
    
    suggestions.forEach(suggestion => {
        const button = document.createElement('button');
        button.className = 'suggestion-btn';
        button.textContent = suggestion;
        button.onclick = () => {
            userInput.value = suggestion;
            userInput.focus();
            suggestionsContainer.style.display = 'none';
        };
        suggestionsContainer.appendChild(button);
    });
    
    chatForm.insertBefore(suggestionsContainer, chatForm.firstChild);
    
    // Show suggestions when input is empty
    userInput.addEventListener('input', () => {
        suggestionsContainer.style.display = userInput.value.trim() ? 'none' : 'flex';
    });
    
    // Mark chat as initialized
    window.chatInitialized = true;
    console.log('Chat initialized successfully');
}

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

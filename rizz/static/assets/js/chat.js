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

// Function to add message to chat with typing effect
function addMessageToChat(message, sender, isError = false) {
    const messagesContainer = document.getElementById('chat-messages');
    if (!messagesContainer) {
        debug.error('CHAT', 'Chat messages container not found');
        return null;
    }
    
    const messageDiv = document.createElement('div');
    messageDiv.className = 'd-flex';
    
    if (sender === 'user') {
        messageDiv.classList.add('justify-content-end');
        messageDiv.innerHTML = `
            <div class="rounded-3 p-3 bg-primary text-white shadow-sm" style="max-width: 80%;">
                <div class="fw-bold mb-1">You</div>
                <div>${message}</div>
                <small class="d-block mt-1">${new Date().toLocaleTimeString()}</small>
            </div>
        `;
        messagesContainer.appendChild(messageDiv);
    } else {
        messageDiv.innerHTML = `
            <div class="rounded-3 p-3 ${isError ? 'bg-danger text-white' : 'bg-white'} shadow-sm" style="max-width: 80%;">
                <div class="text-primary fw-bold mb-1">AI Assistant</div>
                <div class="message-content"></div>
                <small class="text-muted d-block mt-1">${new Date().toLocaleTimeString()}</small>
            </div>
        `;
        messagesContainer.appendChild(messageDiv);
        
        // Add typing effect for AI messages
        const messageContent = messageDiv.querySelector('.message-content');
        let currentIndex = 0;
        const typingSpeed = 30; // milliseconds per character
        
        function typeNextCharacter() {
            if (currentIndex < message.length) {
                messageContent.innerHTML += message[currentIndex];
                currentIndex++;
                setTimeout(typeNextCharacter, typingSpeed);
            }
        }
        
        typeNextCharacter();
    }
    
    messagesContainer.scrollTop = messagesContainer.scrollHeight;
    return messageDiv;
}

// Function to add typing indicator
function addTypingIndicator() {
    const messagesContainer = document.getElementById('chat-messages');
    if (!messagesContainer) return null;
    
    // Remove any existing typing indicators
    const existingIndicator = messagesContainer.querySelector('.typing-indicator');
    if (existingIndicator) {
        existingIndicator.remove();
    }
    
    const typingDiv = document.createElement('div');
    typingDiv.className = 'd-flex typing-indicator';
    typingDiv.innerHTML = `
        <div class="rounded-3 p-3 bg-white shadow-sm" style="max-width: 80%;">
            <div class="text-primary fw-bold mb-1">AI Assistant</div>
            <div class="d-flex gap-1">
                <div class="typing-dot"></div>
                <div class="typing-dot"></div>
                <div class="typing-dot"></div>
            </div>
        </div>
    `;
    
    messagesContainer.appendChild(typingDiv);
    messagesContainer.scrollTop = messagesContainer.scrollHeight;
    
    return typingDiv;
}

// Initialize chat functionality
function initializeChat() {
    // Check if already initialized
    if (window.chatInitialized) {
        console.log('Chat already initialized, skipping');
        return;
    }
    
    // Get chat elements
    const chatForm = document.getElementById('context-form');
    const messagesContainer = document.getElementById('chat-messages');
    const userInput = document.getElementById('user-message');
    
    if (!chatForm || !messagesContainer || !userInput) {
        console.error('Required chat elements not found');
        return;
    }

    // Get contract ID from form data attribute or hidden input
    const contractId = chatForm.dataset.contractId || 
                      chatForm.querySelector('input[name="contract_id"]')?.value ||
                      window.CONTRACT_ID;
    
    if (!contractId) {
        console.error('No contract ID found');
        return;
    }

    console.log('Initializing chat with contract ID:', contractId);
    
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
            
            // Show typing indicator
            const typingIndicator = addTypingIndicator();
            
            // Try WebSocket first
            if (window.wsManager && typeof window.wsManager.sendMessage === 'function' && window.wsManager.isConnected()) {
                console.log('Sending message via WebSocket');
                window.wsManager.sendMessage({
                    type: 'chat_message',
                    message: message,
                    contract_id: contractId
                });
            } else {
                // Fallback to AJAX
                console.log('Using AJAX fallback');
                const csrfToken = chatForm.querySelector('[name="csrfmiddlewaretoken"]').value;
                
                const response = await fetch(`/pages/contracts/${contractId}/chat/`, {
                    method: 'POST',
                    headers: {
                        'Content-Type': 'application/json',
                        'X-CSRFToken': csrfToken
                    },
                    body: JSON.stringify({ message: message })
                });
                
                if (!response.ok) {
                    throw new Error(`HTTP error! status: ${response.status}`);
                }
                
                const data = await response.json();
                
                // Remove typing indicator
                if (typingIndicator) typingIndicator.remove();
                
                // Add AI response
                if (data.reply) {
                    addMessageToChat(data.reply, 'ai');
                } else {
                    throw new Error('No reply in response');
                }
            }
            
        } catch (error) {
            console.error('Chat error:', error);
            // Remove typing indicator
            const typingIndicator = document.querySelector('.typing-indicator');
            if (typingIndicator) typingIndicator.remove();
            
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
            
            // Remove typing indicator
            const typingIndicator = document.querySelector('.typing-indicator');
            if (typingIndicator) typingIndicator.remove();
            
            if (data.type === 'chat_reply' || data.type === 'chat_message') {
                if (data.message || data.reply) {
                    addMessageToChat(data.message || data.reply, 'ai');
                }
            } else if (data.message === 'Message received, but no AI response generated.') {
                addMessageToChat('I apologize, but I encountered an error generating a response. Please try again.', 'ai', true);
            }
        });
        window.chatListenerSetup = true;
    }
    
    // Mark chat as initialized
    window.chatInitialized = true;
    console.log('Chat initialized successfully');
}

// Wait for WebSocket to be ready before initializing chat
document.addEventListener('DOMContentLoaded', function() {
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

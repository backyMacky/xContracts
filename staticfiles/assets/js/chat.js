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
    if (window.chatInitialized) {
        debug.log('CHAT', 'Chat already initialized, skipping');
        return;
    }
    
    const contractId = resolveContractId();
    if (!contractId) {
        debug.error('CHAT', 'Cannot initialize chat - no valid contract ID');
        return;
    }
    
    debug.log('CHAT', 'Chat.js initialized ✅');
    debug.log('CHAT', 'Using contract ID', contractId);
    
    const chatForm = document.getElementById('context-form');
    const messagesContainer = document.getElementById('chat-messages');
    const userInput = document.getElementById('user-message');
    
    if (!chatForm || !messagesContainer || !userInput) {
        debug.error('CHAT', 'Required chat elements not found', {
            form: !!chatForm,
            messages: !!messagesContainer,
            input: !!userInput
        });
        return;
    }
    
    debug.log('CHAT', 'Chat elements found, setting up event handlers');
    
    // Set up form submission handler
    chatForm.addEventListener('submit', async function(e) {
        e.preventDefault();
        e.stopPropagation();
        
        const message = userInput.value.trim();
        if (!message) return;
        
        // Disable the form while processing
        chatForm.disabled = true;
        userInput.disabled = true;
        
        try {
            // Add user message to chat
            addMessageToChat(message, 'user');
            
            // Clear input
            userInput.value = '';
            
            // Show typing indicator
            const typingIndicator = addTypingIndicator();
            
            // Send message via WebSocket if available
            if (window.wsManager && typeof window.wsManager.sendMessage === 'function') {
                debug.log('CHAT', 'Sending message via WebSocket');
                window.wsManager.sendMessage({
                    type: 'chat_message',
                    message: message,
                    contract_id: contractId
                });
            } else {
                // Fallback to regular AJAX
                debug.log('CHAT', 'WebSocket not available, using AJAX fallback');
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
                
                // Remove typing indicator
                if (typingIndicator) typingIndicator.remove();
                
                // Add AI response to chat
                if (data.reply) {
                    addMessageToChat(data.reply, 'ai');
                }
            }
            
        } catch (error) {
            debug.error('CHAT', 'Chat error', error);
            // Remove typing indicator if it exists
            const typingIndicator = document.querySelector('.typing-indicator');
            if (typingIndicator) typingIndicator.remove();
            // Add error message
            addMessageToChat('Sorry, I encountered an error processing your request. Please try again.', 'ai', true);
        } finally {
            // Re-enable the form
            chatForm.disabled = false;
            userInput.disabled = false;
            userInput.focus();
        }
    });
    
    // Set up WebSocket message handler if not already set up
    if (window.wsManager && !window.chatListenerSetup) {
        window.wsManager.on('message', function(data) {
            debug.log('CHAT', 'WebSocket message received', data);
            
            // Handle chat response
            if (data.type === 'chat_reply' || data.type === 'chat_message') {
                // Remove typing indicator if it exists
                const typingIndicator = document.querySelector('.typing-indicator');
                if (typingIndicator) typingIndicator.remove();
                
                // Add AI response
                if (data.message || data.reply) {
                    addMessageToChat(data.message || data.reply, 'ai');
                }
            }
        });
        window.chatListenerSetup = true;
    }
    
    // Mark chat as initialized
    window.chatInitialized = true;
}

// Initialize chat when DOM is ready
if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', initializeChat);
} else {
    initializeChat();
}

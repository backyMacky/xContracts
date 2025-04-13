// Initialize chat when DOM content is loaded
document.addEventListener('DOMContentLoaded', function() {
    // Initialize chat if chat elements exist
    if (hasChatElements()) {
        initializeChatSystem();
    }
});

// Function to check if chat elements exist
function hasChatElements() {
    const chatForm = document.getElementById('context-form');
    const messagesContainer = document.getElementById('chat-messages');
    const userInput = document.getElementById('user-message');
    return !!(chatForm && messagesContainer && userInput);
}

// Initialize the chat system with better UI and fixed duplicate messages
function initializeChatSystem() {
    console.log('Initializing chat system');
    
    // Get contract ID
    const contractId = resolveContractId();
    if (!contractId) {
        console.error('Contract ID not found - cannot initialize chat');
        showErrorMessage('Could not initialize chat - missing contract ID');
        return;
    }
    
    // Initialize WebSocket manager using the singleton pattern
    window.wsManager = WebSocketFactory.getInstance(contractId, {
        autoConnect: true,
        reconnectOnFailure: true,
        reconnectInterval: 3000,
        maxReconnectAttempts: 2,
        heartbeatEnabled: true,
        heartbeatInterval: 30000 // 30 seconds
    });
    
    // Get DOM elements
    const chatForm = document.getElementById('context-form');
    const userInput = document.getElementById('user-message');
    const messagesContainer = document.getElementById('chat-messages');
    const submitButton = chatForm.querySelector('button[type="submit"]');
    
    // Add connection status indicator with better visibility
    addConnectionStatusIndicator(messagesContainer);
    
    // Set up WebSocket event handlers - IMPORTANT: Track listener setup to prevent duplicates
    if (!window.chatListenerSetup) {
        window.wsManager.on('connected', function() {
            console.log('WebSocket connected successfully');
            updateConnectionStatus('connected');
            enableChatInterface();
            
            // Show welcome message only if there are no existing messages
            // FIX: Check for .welcome-message to avoid duplicate welcome messages
            const hasWelcomeMessage = messagesContainer.querySelector('.welcome-message');
            const hasUserMessages = messagesContainer.querySelector('.user-message');
            if (!hasWelcomeMessage && !hasUserMessages) {
                showWelcomeMessage();
            }
        });
        
        window.wsManager.on('disconnected', function() {
            console.log('WebSocket disconnected');
            updateConnectionStatus('disconnected');
            
            // Don't disable interface - we'll use fallback instead
            window.chatUsingFallback = true;
        });
        
        window.wsManager.on('message', function(data) {
            console.log('Message received:', data);
            removeTypingIndicator();
            
            // Process the message response
            // FIX: This prevents adding duplicate messages to the chat
            if ((data.type === 'chat_reply' || data.type === 'chat_message') && 
                (data.message || data.reply)) {
                
                const messageContent = data.message || data.reply;
                
                // Check if this message is already displayed (prevent duplicates)
                const lastAssistantMessage = messagesContainer.querySelector('.ai-message:last-child .message-text');
                if (!lastAssistantMessage || lastAssistantMessage.textContent !== messageContent) {
                    addMessageToChat(messageContent, 'ai');
                } else {
                    console.log('Duplicate message detected, not adding to chat');
                }
            }
            
            // Re-enable the form
            enableChatInterface();
        });
        
        window.wsManager.on('error', function(error) {
            console.error('WebSocket error:', error);
            updateConnectionStatus('error');
            window.chatUsingFallback = true;
            
            // Don't show error in chat - just enable fallback silently
            enableChatInterface();
        });
        
        // Mark that we've set up listeners to prevent duplicates
        window.chatListenerSetup = true;
    }
    
    // Set up form submission
    chatForm.addEventListener('submit', function(e) {
        e.preventDefault();
        
        const message = userInput.value.trim();
        if (!message) return;
        
        // Disable form while processing
        submitButton.disabled = true;
        userInput.disabled = true;
        
        // Add user message to chat
        addMessageToChat(message, 'user');
        
        // Clear input and focus
        userInput.value = '';
        
        // Show typing indicator
        addTypingIndicator();
        
        // Send message via WebSocket if connected, otherwise use HTTP fallback
        if (wsManager.isConnected() && !window.chatUsingFallback) {
            // Send via WebSocket
            const success = wsManager.sendMessage({
                type: 'chat_message',
                message: message,
                contract_id: contractId
            });
            
            // If WebSocket send fails, use HTTP fallback
            if (!success) {
                window.chatUsingFallback = true;
                sendMessageViaHttp(message, contractId);
            }
        } else {
            // Use HTTP fallback
            sendMessageViaHttp(message, contractId);
        }
    });
}

// Add connection status indicator with better visibility
function addConnectionStatusIndicator(container) {
    // Check if indicator already exists
    if (document.getElementById('ws-status')) {
        return;
    }
    
    const statusContainer = document.createElement('div');
    statusContainer.id = 'ws-status';
    statusContainer.className = 'd-flex align-items-center justify-content-end mb-2';
    statusContainer.style.opacity = '0.9'; // Increased opacity for better visibility
    statusContainer.style.transition = 'opacity 0.3s ease';
    
    // Create status indicator with dot
    const statusIndicator = document.createElement('div');
    statusIndicator.className = 'd-flex align-items-center gap-2 px-2 py-1 bg-light rounded-pill shadow-sm';
    
    const statusDot = document.createElement('div');
    statusDot.className = 'status-dot rounded-circle';
    statusDot.style.width = '10px'; // Increased size for better visibility
    statusDot.style.height = '10px'; // Increased size for better visibility
    statusDot.style.backgroundColor = '#FFA500'; // Orange for connecting
    
    const statusText = document.createElement('span');
    statusText.className = 'status-text text-dark small font-weight-bold'; // Make text darker and bold
    statusText.textContent = 'Connecting...';
    
    statusIndicator.appendChild(statusDot);
    statusIndicator.appendChild(statusText);
    statusContainer.appendChild(statusIndicator);
    
    // Add to the container
    const parent = container.parentElement;
    if (parent) {
        parent.insertBefore(statusContainer, container);
    }
}

// Update connection status indicator with enhanced visibility
function updateConnectionStatus(status) {
    const statusContainer = document.getElementById('ws-status');
    if (!statusContainer) return;
    
    const statusDot = statusContainer.querySelector('.status-dot');
    const statusText = statusContainer.querySelector('.status-text');
    
    if (!statusDot || !statusText) return;
    
    switch (status) {
        case 'connected':
            statusDot.style.backgroundColor = '#22c55e'; // Green
            statusText.textContent = 'Connected';
            statusText.style.color = '#22c55e'; // Match text color to dot for emphasis
            statusContainer.style.opacity = '0.9'; // Keep visible when connected
            break;
        case 'disconnected':
            statusDot.style.backgroundColor = '#ef4444'; // Red
            statusText.textContent = 'Disconnected (Using Fallback)';
            statusText.style.color = '#ef4444'; // Match text color to dot for emphasis
            statusContainer.style.opacity = '0.9'; // More visible when disconnected
            break;
        case 'connecting':
            statusDot.style.backgroundColor = '#FFA500'; // Orange
            statusText.textContent = 'Connecting...';
            statusText.style.color = '#FFA500'; // Match text color to dot for emphasis
            statusContainer.style.opacity = '0.9';
            break;
        case 'error':
            statusDot.style.backgroundColor = '#ef4444'; // Red
            statusText.textContent = 'Using Fallback Mode';
            statusText.style.color = '#ef4444'; // Match text color to dot for emphasis
            statusContainer.style.opacity = '0.9';
            break;
        default:
            statusDot.style.backgroundColor = '#3b82f6'; // Blue
            statusText.textContent = 'Status Unknown';
            statusText.style.color = '#3b82f6'; // Match text color to dot for emphasis
            statusContainer.style.opacity = '0.9';
    }
}

// Extract contract ID from various sources
function resolveContractId() {
    console.log('Resolving contract ID from multiple sources');
    
    // Try all possible sources for contract ID
    const hiddenField = document.getElementById('contract-id-field')?.value;
    const templateVar = document.querySelector('[data-contract-id]')?.dataset.contractId;
    const windowVar = window.CONTRACT_ID;
    const urlParam = new URLSearchParams(window.location.search).get('contract_id');
    const urlPath = window.location.pathname;
    const urlMatch = urlPath.match(/\/contracts\/(\d+)/);
    const pathContractId = urlMatch ? urlMatch[1] : null;
    const localStorageValue = localStorage.getItem('current_contract_id');
    const sessionStorageValue = sessionStorage.getItem('current_contract_id');
    
    console.log('Available sources', {
        hiddenField, templateVar, windowVar, urlParam, pathContractId, 
        localStorageValue, sessionStorageValue
    });
    
    // Prioritize in this order
    const resolvedId = hiddenField || 
                     pathContractId || 
                     urlParam || 
                     windowVar || 
                     localStorageValue || 
                     sessionStorageValue || 
                     templateVar;
    
    if (!resolvedId || resolvedId === "undefined" || resolvedId === "") {
        console.error('Failed to resolve valid contract ID from any source');
        return null;
    }
    
    // Success - store in all available storage mechanisms for redundancy
    console.log('Successfully resolved contract ID', resolvedId);
    
    // Store in window variable
    window.CONTRACT_ID = resolvedId;
    
    try {
        localStorage.setItem('current_contract_id', resolvedId);
        sessionStorage.setItem('current_contract_id', resolvedId);
    } catch (e) {
        console.error('Failed to save contract ID to storage', e);
    }
    
    return resolvedId;
}

// Add message to chat with improved visuals
function addMessageToChat(message, type, isError = false) {
    const messagesContainer = document.getElementById('chat-messages');
    if (!messagesContainer) return;
    
    // Create message element
    const messageElement = document.createElement('div');
    messageElement.className = `chat-message ${type}-message`;
    
    // Add welcome-message class if this is the first AI message
    if (type === 'ai' && !messagesContainer.querySelector('.ai-message')) {
        messageElement.classList.add('welcome-message');
    }
    
    messageElement.style.opacity = '0';
    messageElement.style.transform = 'translateY(10px)';
    messageElement.style.transition = 'opacity 0.3s ease, transform 0.3s ease';
    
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
    
    // Format the message (support for simple markdown)
    textElement.innerHTML = formatMessage(message);
    
    contentElement.appendChild(textElement);
    
    // Add timestamp
    const timeElement = document.createElement('small');
    timeElement.className = 'text-muted d-block mt-2';
    timeElement.textContent = new Date().toLocaleTimeString();
    contentElement.appendChild(timeElement);
    
    messageElement.appendChild(contentElement);
    messagesContainer.appendChild(messageElement);
    
    // Trigger reflow for animation
    messageElement.offsetHeight;
    
    // Animate in
    messageElement.style.opacity = '1';
    messageElement.style.transform = 'translateY(0)';
    
    // Scroll to bottom
    messagesContainer.scrollTop = messagesContainer.scrollHeight;
}

// Format message with simple markdown support
function formatMessage(message) {
    if (!message) return '';
    
    // Convert line breaks
    let formatted = message.replace(/\n/g, '<br>');
    
    // Convert bold
    formatted = formatted.replace(/\*\*(.*?)\*\*/g, '<strong>$1</strong>');
    
    // Convert italic
    formatted = formatted.replace(/\*(.*?)\*/g, '<em>$1</em>');
    
    // Convert bullet points
    formatted = formatted.replace(/^[\s]*•[\s]+(.*)/gm, '<li>$1</li>');
    formatted = formatted.replace(/^[\s]*-[\s]+(.*)/gm, '<li>$1</li>');
    
    // Wrap lists
    if (formatted.includes('<li>')) {
        formatted = formatted.replace(/(<li>.*<\/li>)+/g, '<ul>$&</ul>');
    }
    
    return formatted;
}

// Add typing indicator
function addTypingIndicator() {
    const messagesContainer = document.getElementById('chat-messages');
    if (!messagesContainer) return;
    
    // Remove any existing typing indicator
    removeTypingIndicator();
    
    // Create typing indicator
    const indicator = document.createElement('div');
    indicator.className = 'typing-indicator';
    
    // Create dots container
    const dotsContainer = document.createElement('div');
    dotsContainer.className = 'typing-dots d-flex align-items-center p-2 bg-light rounded-3 shadow-sm';
    dotsContainer.style.gap = '4px';
    dotsContainer.style.width = 'fit-content';
    
    // Add three dots
    for (let i = 0; i < 3; i++) {
        const dot = document.createElement('div');
        dot.className = 'typing-dot bg-primary rounded-circle';
        dot.style.width = '8px';
        dot.style.height = '8px';
        dot.style.opacity = '0.7';
        dot.style.animation = `typing-dot 1s infinite ease-in-out ${i * 0.2}s`;
        dotsContainer.appendChild(dot);
    }
    
    // Add animation keyframes if not already present
    if (!document.getElementById('typing-dot-animation')) {
        const style = document.createElement('style');
        style.id = 'typing-dot-animation';
        style.textContent = `
            @keyframes typing-dot {
                0%, 100% { transform: translateY(0); }
                50% { transform: translateY(-5px); }
            }
        `;
        document.head.appendChild(style);
    }
    
    indicator.appendChild(dotsContainer);
    messagesContainer.appendChild(indicator);
    
    // Scroll to bottom
    messagesContainer.scrollTop = messagesContainer.scrollHeight;
    
    return indicator;
}

// Remove typing indicator
function removeTypingIndicator() {
    const indicator = document.querySelector('.typing-indicator');
    if (indicator) {
        indicator.remove();
    }
}

// Enable chat interface
function enableChatInterface() {
    const chatForm = document.getElementById('context-form');
    const userInput = document.getElementById('user-message');
    const submitButton = chatForm?.querySelector('button[type="submit"]');
    
    if (submitButton) submitButton.disabled = false;
    if (userInput) {
        userInput.disabled = false;
        userInput.focus();
    }
}

// Show welcome message
function showWelcomeMessage() {
    const welcomeMessage = `
        Hello! I'm here to help you understand this contract better. I can:
        
        • Explain contract terms and conditions
        • Highlight important clauses and deadlines
        • Answer questions about deliverables
        • Provide insights about the agreement
    `;
    
    addMessageToChat(welcomeMessage, 'ai');
}

// Show error message
function showErrorMessage(message) {
    const errorContainer = document.createElement('div');
    errorContainer.className = 'alert alert-danger';
    errorContainer.textContent = message;
    
    const chatContainer = document.getElementById('chat-messages');
    if (chatContainer) {
        chatContainer.appendChild(errorContainer);
    }
}

// Send message via HTTP fallback
function sendMessageViaHttp(message, contractId) {
    console.log('Using HTTP fallback to send message');
    
    // Get CSRF token
    function getCsrfToken() {
        const tokenElement = document.querySelector('[name=csrfmiddlewaretoken]');
        if (tokenElement) return tokenElement.value;
        
        // Try to get from cookie
        const cookies = document.cookie.split('; ');
        for (const cookie of cookies) {
            const [name, value] = cookie.split('=');
            if (name === 'csrftoken') return value;
        }
        
        return '';
    }
    
    fetch(`/pages/contracts/${contractId}/context/`, {
        method: 'POST',
        headers: {
            'Content-Type': 'application/json',
            'X-CSRFToken': getCsrfToken(),
            'X-Requested-With': 'XMLHttpRequest'
        },
        body: JSON.stringify({
            message: message,
            using_fallback: true
        })
    })
    .then(response => {
        if (!response.ok) {
            throw new Error(`Server responded with ${response.status}`);
        }
        return response.json();
    })
    .then(data => {
        removeTypingIndicator();
        
        if (data.status === 'success') {
            addMessageToChat(data.response || 'No response received', 'ai');
        } else {
            addMessageToChat(data.message || 'Error processing your message', 'ai', true);
        }
        
        // Re-enable form
        enableChatInterface();
    })
    .catch(error => {
        console.error('Error in HTTP fallback:', error);
        removeTypingIndicator();
        addMessageToChat('Sorry, there was an error processing your message. Please try again.', 'ai', true);
        enableChatInterface();
    });
}
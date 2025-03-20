// Global debug module compatibility - use ContractDebug if available
const debug = {
    log: function(source, message, data) {
        if (window.ContractDebug && window.ContractDebug.log) {
            window.ContractDebug.log(source, message, data);
        } else {
            console.log(`[${source}] ${message}`, data || '');
        }
    },
    error: function(source, message, error) {
        if (window.ContractDebug && window.ContractDebug.error) {
            window.ContractDebug.error(source, message, error);
        } else {
            console.error(`[${source}] ${message}`, error || '');
        }
    }
};

// Helper function to extract contract ID from URL
function extractContractIdFromUrl() {
    debug.log('CHAT', 'Attempting to extract contract ID from URL');
    
    // Try to get from query param
    const params = new URLSearchParams(window.location.search);
    const queryParam = params.get('contract_id');
    if (queryParam) {
        debug.log('CHAT', 'Found contract ID in URL query param', queryParam);
        return queryParam;
    }
    
    // Try to extract from path like /contracts/46/extraction/
    const pathMatches = window.location.pathname.match(/\/contracts\/(\d+)/);
    if (pathMatches && pathMatches[1]) {
        debug.log('CHAT', 'Extracted contract ID from URL path', pathMatches[1]);
        return pathMatches[1];
    }
    
    debug.log('CHAT', 'No contract ID found in URL');
    return null;
}

// Multi-source contract ID resolution
function resolveContractId() {
    debug.log('CHAT', 'Resolving contract ID from multiple sources');
    
    // Try all possible sources (in order of preference)
    const sources = {
        hiddenField: document.getElementById("contract-id-field")?.value,
        chatConfig: window.ChatConfig?.contractId,
        oldHiddenField: document.getElementById("CONTRACT_ID")?.value,
        windowVar: window.CONTRACT_ID,
        localStorage: localStorage.getItem('current_contract_id'),
        sessionStorage: sessionStorage.getItem('current_contract_id'),
        urlParam: extractContractIdFromUrl()
    };
    
    debug.log('CHAT', 'Available contract ID sources', sources);
    
    // Find first valid source
    let resolvedId = null;
    for (const [source, value] of Object.entries(sources)) {
        if (value && value !== "undefined" && value !== "default" && value !== "") {
            resolvedId = value;
            debug.log('CHAT', `Using contract ID from ${source}`, resolvedId);
            break;
        }
    }
    
    if (!resolvedId) {
        debug.error('CHAT', 'Failed to resolve valid contract ID from any source');
        return "default";
    }
    
    // Store for redundancy
    try {
        if (typeof localStorage !== 'undefined') {
            localStorage.setItem('current_contract_id', resolvedId);
        }
        if (typeof sessionStorage !== 'undefined') {
            sessionStorage.setItem('current_contract_id', resolvedId);
        }
    } catch (e) {
        debug.error('CHAT', 'Error storing contract ID in storage', e);
    }
    
    return resolvedId;
}

// Get the contract ID dynamically from the page with multiple fallbacks
const contractId = resolveContractId();
debug.log('CHAT', 'Resolved contract ID', contractId);

// Check if we already have a WebSocket manager from ext_websocket.js
let wsManager;
if (window.wsManager && typeof window.wsManager.sendMessage === 'function') {
    debug.log('CHAT', 'Using existing WebSocket manager from ext_websocket.js');
    wsManager = window.wsManager;
    
    // Validate that the WebSocket has the right contract ID
    if (wsManager.contractId !== contractId && contractId !== "default") {
        debug.log('CHAT', 'Contract ID mismatch in WebSocket manager', {
            wsId: wsManager.contractId,
            resolvedId: contractId
        });
    }
} else {
    debug.log('CHAT', 'Creating new WebSocket manager');
    // Only auto-connect if we have a valid contract ID
    const hasValidContract = contractId && contractId !== "default" && contractId !== "undefined" && contractId !== "";
    // Use global WebSocketManager constructor
    if (typeof window.WebSocketManager === 'function') {
        wsManager = new window.WebSocketManager(contractId, {
            autoConnect: hasValidContract,
            reconnectOnFailure: hasValidContract
        });
    } else if (typeof WebSocketManager === 'function') {
        wsManager = new WebSocketManager(contractId, {
            autoConnect: hasValidContract,
            reconnectOnFailure: hasValidContract
        });
    } else {
        debug.error('CHAT', 'WebSocketManager constructor not found');
        wsManager = {
            sendMessage: () => { debug.error('CHAT', 'Mock WebSocket - cannot send messages'); },
            on: () => {}
        };
    }
    
    if (!hasValidContract) {
        debug.log('CHAT', 'No valid contract ID available - WebSocket connections disabled');
    }
}

// Function to add messages to chat
function addMessageToChat(role, content) {
    const chatMessages = document.getElementById("chat-messages");
    if (!chatMessages) return;

    const messageDiv = document.createElement('div');
    messageDiv.className = `d-flex ${role === 'user' ? 'justify-content-end' : ''} message-animation`;
    messageDiv.style.opacity = '0';
    messageDiv.style.transform = 'translateY(20px)';
    
    const bubble = document.createElement('div');
    bubble.className = `rounded-3 p-3 shadow-sm ${role === 'user' ? 'bg-primary text-white' : 'bg-white'}`;
    bubble.style.maxWidth = '80%';
    bubble.style.transition = 'all 0.3s ease';
    
    if (role === 'assistant') {
        const name = document.createElement('div');
        name.className = 'text-primary fw-bold mb-1';
        name.textContent = 'AI Assistant';
        bubble.appendChild(name);
    }
    
    const text = document.createElement('div');
    if (role === 'assistant') {
        // Add typing indicator first
        text.innerHTML = '<div class="typing-indicator"><span></span><span></span><span></span></div>';
        
        // Then replace with actual text character by character
        let index = 0;
        const typingEffect = setInterval(() => {
            if (index < content.length) {
                // Remove typing indicator if it exists
                if (text.querySelector('.typing-indicator')) {
                    text.innerHTML = '';
                }
                text.textContent += content[index];
                index++;
                chatMessages.scrollTop = chatMessages.scrollHeight;
            } else {
                clearInterval(typingEffect);
            }
        }, 20);
    } else {
        text.textContent = content;
    }
    bubble.appendChild(text);
    
    const time = document.createElement('small');
    time.className = `${role === 'user' ? 'text-white-50' : 'text-muted'} d-block mt-1`;
    time.textContent = new Date().toLocaleTimeString([], {hour: '2-digit', minute:'2-digit'});
    bubble.appendChild(time);
    
    messageDiv.appendChild(bubble);
    chatMessages.appendChild(messageDiv);
    
    // Animate appearance
    setTimeout(() => {
        messageDiv.style.opacity = '1';
        messageDiv.style.transform = 'translateY(0)';
    }, 10);
    
    chatMessages.scrollTop = chatMessages.scrollHeight;
}

// Add styles for typing animation
const style = document.createElement('style');
style.textContent = `
    .typing-indicator {
        display: flex;
        gap: 4px;
    }
    
    .typing-indicator span {
        display: inline-block;
        width: 8px;
        height: 8px;
        border-radius: 50%;
        background-color: #4F46E5;
        opacity: 0.6;
        animation: typing-animation 1.4s infinite ease-in-out both;
    }
    
    .typing-indicator span:nth-child(1) {
        animation-delay: 0s;
    }
    
    .typing-indicator span:nth-child(2) {
        animation-delay: 0.2s;
    }
    
    .typing-indicator span:nth-child(3) {
        animation-delay: 0.4s;
    }
    
    @keyframes typing-animation {
        0%, 80%, 100% { 
            transform: scale(0.6);
            opacity: 0.4;
        }
        40% { 
            transform: scale(1);
            opacity: 1;
        }
    }
    
    .message-animation {
        transition: all 0.5s ease;
    }
`;
document.head.appendChild(style);

// Wait until DOM is fully loaded
document.addEventListener("DOMContentLoaded", function () {
    debug.log('CHAT', 'Chat.js initialized ✅');
    debug.log('CHAT', 'Using contract ID', contractId);
    
    // Store contract ID in window.ChatConfig for other scripts
    if (typeof window.ChatConfig === 'undefined') {
        window.ChatConfig = {};
    }
    window.ChatConfig.contractId = contractId;
    
    // Log error if no valid contract ID but chat functionality is present
    if (!contractId || contractId === "default" || contractId === "undefined" || contractId === "") {
        debug.error('CHAT', 'Missing valid contract ID for chat functionality');
        
        // Try one more time with alternative methods
        const altId = extractContractIdFromUrl();
        if (altId) {
            debug.log('CHAT', 'Recovered contract ID from URL', altId);
            
            // Update WebSocket with new ID
            if (wsManager && wsManager.updateContractId && typeof wsManager.updateContractId === 'function') {
                wsManager.updateContractId(altId);
                debug.log('CHAT', 'Updated WebSocket with recovered ID', altId);
            }
        }
    }

    // Check if this page uses chat functionality
    const hasChatFunctionality = document.getElementById("chat-messages") || 
                               document.getElementById("user-message") || 
                               document.getElementById("context-form");
    
    // Only set up chat if elements exist
    if (hasChatFunctionality) {
        debug.log('CHAT', 'Chat elements found, setting up event handlers');
        
        // Listen for WebSocket messages
        wsManager.on("message", (data) => {
            debug.log('CHAT', 'New WebSocket message received', data);
            if (data.type === 'chat_reply' || data.type === 'chat_message') {
                const chatMessages = document.getElementById("chat-messages");
                if (chatMessages) {
                    const messageDiv = document.createElement('div');
                    messageDiv.className = 'd-flex justify-content-start message-animation';
                    messageDiv.style.opacity = '0';
                    messageDiv.style.transform = 'translateY(20px)';
                    
                    const bubble = document.createElement('div');
                    bubble.className = 'rounded-3 p-3 shadow-sm bg-white';
                    bubble.style.maxWidth = '80%';
                    bubble.style.transition = 'all 0.3s ease';
                    
                    const name = document.createElement('div');
                    name.className = 'text-primary fw-bold mb-1';
                    name.textContent = 'AI Assistant';
                    bubble.appendChild(name);
                    
                    const text = document.createElement('div');
                    text.textContent = data.message || data.reply;
                    bubble.appendChild(text);
                    
                    const time = document.createElement('small');
                    time.className = 'text-muted d-block mt-1';
                    time.textContent = new Date().toLocaleTimeString([], {hour: '2-digit', minute:'2-digit'});
                    bubble.appendChild(time);
                    
                    messageDiv.appendChild(bubble);
                    chatMessages.appendChild(messageDiv);
                    
                    setTimeout(() => {
                        messageDiv.style.opacity = '1';
                        messageDiv.style.transform = 'translateY(0)';
                    }, 10);
                    
                    chatMessages.scrollTop = chatMessages.scrollHeight;
                }
            }
        });

        // Set up form submission
        const chatForm = document.getElementById("context-form");
        if (chatForm) {
            debug.log('CHAT', 'Setting up form submission handler');
            chatForm.addEventListener("submit", function(e) {
                e.preventDefault();
                const messageInput = document.getElementById("user-message");
                if (messageInput) {
                    const message = messageInput.value.trim();
                    if (message) {
                        debug.log('CHAT', 'Sending message', message);
                        
                        // Add user message to UI immediately
                        const chatMessages = document.getElementById("chat-messages");
                        if (chatMessages) {
                            const messageDiv = document.createElement('div');
                            messageDiv.className = 'd-flex justify-content-end message-animation';
                            messageDiv.style.opacity = '0';
                            messageDiv.style.transform = 'translateY(20px)';
                            
                            const bubble = document.createElement('div');
                            bubble.className = 'rounded-3 p-3 shadow-sm bg-primary text-white';
                            bubble.style.maxWidth = '80%';
                            bubble.style.transition = 'all 0.3s ease';
                            
                            const text = document.createElement('div');
                            text.textContent = message;
                            bubble.appendChild(text);
                            
                            const time = document.createElement('small');
                            time.className = 'text-white-50 d-block mt-1';
                            time.textContent = new Date().toLocaleTimeString([], {hour: '2-digit', minute:'2-digit'});
                            bubble.appendChild(time);
                            
                            messageDiv.appendChild(bubble);
                            chatMessages.appendChild(messageDiv);
                            
                            setTimeout(() => {
                                messageDiv.style.opacity = '1';
                                messageDiv.style.transform = 'translateY(0)';
                            }, 10);
                            
                            chatMessages.scrollTop = chatMessages.scrollHeight;
                        }
                        
                        // Send to WebSocket
                        wsManager.sendMessage({ 
                            "message": message,
                            "type": "chat_message"
                        });
                        
                        // Clear input
                        messageInput.value = "";
                    }
                }
            });
        } else {
            debug.log('CHAT', 'Chat form not found in DOM - this may be expected on this page');
        }
    } else {
        debug.log('CHAT', 'Chat functionality not used on this page - skipping initialization');
    }
});

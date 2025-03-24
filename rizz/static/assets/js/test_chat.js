// Test Chat Implementation
class TestChat {
    constructor() {
        this.messages = [];
        this.ws = null;
        this.isConnected = false;
        this.typingIndicator = null;
        
        // DOM Elements
        this.chatForm = document.getElementById('chat-form');
        this.userInput = document.getElementById('user-message');
        this.messagesContainer = document.getElementById('chat-messages');
        this.wsStatus = document.getElementById('ws-status');
        this.toggleWsBtn = document.getElementById('toggle-ws');
        this.clearChatBtn = document.getElementById('clear-chat');
        
        // Bind event listeners
        this.chatForm.addEventListener('submit', this.handleSubmit.bind(this));
        this.toggleWsBtn.addEventListener('click', this.toggleWebSocket.bind(this));
        this.clearChatBtn.addEventListener('click', this.clearChat.bind(this));
        
        // Initialize
        this.initialize();
    }
    
    initialize() {
        // Set up WebSocket connection
        this.setupWebSocket();
        
        // Add test message
        this.addMessage('AI Assistant', 'Chat test environment initialized. You can start testing!', 'ai');
    }
    
    setupWebSocket() {
        try {
            // Create WebSocket connection
            this.ws = new WebSocket('ws://localhost:8000/ws/chat/');
            
            // WebSocket event handlers
            this.ws.onopen = () => {
                this.isConnected = true;
                this.updateWsStatus('Connected', 'success');
                this.toggleWsBtn.textContent = 'Disconnect WebSocket';
                console.log('WebSocket connected');
            };
            
            this.ws.onclose = () => {
                this.isConnected = false;
                this.updateWsStatus('Disconnected', 'danger');
                this.toggleWsBtn.textContent = 'Connect WebSocket';
                console.log('WebSocket disconnected');
            };
            
            this.ws.onerror = (error) => {
                console.error('WebSocket error:', error);
                this.updateWsStatus('Error', 'danger');
            };
            
            this.ws.onmessage = (event) => {
                try {
                    const data = JSON.parse(event.data);
                    console.log('Received message:', data);
                    
                    // Handle different message types
                    if (data.type === 'chat_reply' || data.type === 'chat_message') {
                        this.removeTypingIndicator();
                        this.addMessage('AI Assistant', data.message || data.reply, 'ai');
                    }
                } catch (error) {
                    console.error('Error processing message:', error);
                }
            };
        } catch (error) {
            console.error('Error setting up WebSocket:', error);
            this.updateWsStatus('Connection Error', 'danger');
        }
    }
    
    toggleWebSocket() {
        if (this.isConnected) {
            this.ws.close();
        } else {
            this.setupWebSocket();
        }
    }
    
    updateWsStatus(message, type) {
        this.wsStatus.className = `alert alert-${type}`;
        this.wsStatus.textContent = message;
    }
    
    async handleSubmit(e) {
        e.preventDefault();
        
        const message = this.userInput.value.trim();
        if (!message) return;
        
        // Add user message to chat
        this.addMessage('You', message, 'user');
        
        // Clear input
        this.userInput.value = '';
        
        // Show typing indicator
        this.showTypingIndicator();
        
        try {
            if (this.isConnected) {
                // Send via WebSocket
                this.ws.send(JSON.stringify({
                    type: 'chat_message',
                    message: message
                }));
            } else {
                // Fallback to mock response
                setTimeout(() => {
                    this.removeTypingIndicator();
                    this.addMessage('AI Assistant', 'This is a mock response (WebSocket disconnected)', 'ai');
                }, 1000);
            }
        } catch (error) {
            console.error('Error sending message:', error);
            this.removeTypingIndicator();
            this.addMessage('AI Assistant', 'Error sending message. Please try again.', 'ai', true);
        }
    }
    
    addMessage(sender, message, type, isError = false) {
        const messageDiv = document.createElement('div');
        messageDiv.className = 'd-flex';
        
        if (type === 'user') {
            messageDiv.classList.add('justify-content-end');
            messageDiv.innerHTML = `
                <div class="rounded-3 p-3 bg-primary text-white shadow-sm" style="max-width: 80%;">
                    <div class="fw-bold mb-1">${sender}</div>
                    <div>${message}</div>
                    <small class="d-block mt-1">${new Date().toLocaleTimeString()}</small>
                </div>
            `;
        } else {
            messageDiv.innerHTML = `
                <div class="rounded-3 p-3 ${isError ? 'bg-danger text-white' : 'bg-white'} shadow-sm" style="max-width: 80%;">
                    <div class="text-primary fw-bold mb-1">${sender}</div>
                    <div>${message}</div>
                    <small class="text-muted d-block mt-1">${new Date().toLocaleTimeString()}</small>
                </div>
            `;
        }
        
        this.messagesContainer.appendChild(messageDiv);
        this.messagesContainer.scrollTop = this.messagesContainer.scrollHeight;
        
        // Store message
        this.messages.push({
            sender,
            message,
            type,
            timestamp: new Date(),
            isError
        });
    }
    
    showTypingIndicator() {
        this.removeTypingIndicator();
        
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
        
        this.messagesContainer.appendChild(typingDiv);
        this.messagesContainer.scrollTop = this.messagesContainer.scrollHeight;
        this.typingIndicator = typingDiv;
    }
    
    removeTypingIndicator() {
        if (this.typingIndicator) {
            this.typingIndicator.remove();
            this.typingIndicator = null;
        }
    }
    
    clearChat() {
        this.messagesContainer.innerHTML = '';
        this.messages = [];
        this.addMessage('AI Assistant', 'Chat history cleared. You can start fresh!', 'ai');
    }
    
    // Utility function to convert markdown to HTML
    markdownToHtml(markdown) {
        if (!markdown) return '';
        
        // Convert headers
        let html = markdown
            .replace(/### (.*?)\n/g, '<h5>$1</h5>')
            .replace(/## (.*?)\n/g, '<h4>$1</h4>')
            .replace(/# (.*?)\n/g, '<h3>$1</h3>');
            
        // Convert lists
        html = html
            .replace(/- (.*?)(?:\n|$)/g, '<li>$1</li>')
            .replace(/<li>.*?<\/li>(?:\n|$)+/g, function(match) {
                return '<ul>' + match + '</ul>';
            });
            
        // Convert bold text
        html = html.replace(/\*\*(.*?)\*\*/g, '<strong>$1</strong>');
        
        // Convert italic text
        html = html.replace(/\*(.*?)\*/g, '<em>$1</em>');
        
        // Convert line breaks
        html = html.replace(/\n/g, '<br>');
        
        return html;
    }
}

// Initialize chat when DOM is loaded
document.addEventListener('DOMContentLoaded', () => {
    window.testChat = new TestChat();
}); 
constructor(contractId = null, options = {}) {
    this.contractId = contractId || "default";  // Set a default if not provided
    // Change the URL format back to what worked before
    this.url = `${window.location.protocol === "https:" ? "wss://" : "ws://"}${window.location.host}/ws/metadata/${this.contractId}/`;
    // ... rest of constructor remains the same ...
} 
import asyncio
import websockets
import json
import random
from datetime import datetime

# Store connected clients
connected_clients = set()

async def handle_message(websocket, message):
    """Handle incoming messages and generate responses."""
    try:
        data = json.loads(message)
        print(f"Received message: {data}")
        
        # Generate a mock response
        responses = [
            "I understand your message. This is a test response.",
            "Thank you for your message. I'm processing it in the test environment.",
            "This is a simulated AI response for testing purposes.",
            "I received your message and I'm analyzing it.",
            "Here's a test response with some **markdown** formatting:",
            "### Test Response\n- Point 1\n- Point 2\n- Point 3",
            "Let me help you with that. This is a test environment response."
        ]
        
        # Simulate processing time
        await asyncio.sleep(random.uniform(0.5, 2.0))
        
        # Send response
        response = {
            "type": "chat_reply",
            "message": random.choice(responses),
            "timestamp": datetime.now().isoformat()
        }
        
        await websocket.send(json.dumps(response))
        
    except json.JSONDecodeError:
        error_response = {
            "type": "error",
            "message": "Invalid JSON format",
            "timestamp": datetime.now().isoformat()
        }
        await websocket.send(json.dumps(error_response))
    except Exception as e:
        error_response = {
            "type": "error",
            "message": f"Error processing message: {str(e)}",
            "timestamp": datetime.now().isoformat()
        }
        await websocket.send(json.dumps(error_response))

async def handle_connection(websocket, path):
    """Handle new WebSocket connections."""
    client_id = id(websocket)
    connected_clients.add(websocket)
    print(f"New client connected. Total clients: {len(connected_clients)}")
    
    try:
        # Send welcome message
        welcome_message = {
            "type": "system",
            "message": "Welcome to the test chat server!",
            "timestamp": datetime.now().isoformat()
        }
        await websocket.send(json.dumps(welcome_message))
        
        # Handle messages
        async for message in websocket:
            await handle_message(websocket, message)
            
    except websockets.exceptions.ConnectionClosed:
        print(f"Client disconnected: {client_id}")
    finally:
        connected_clients.remove(websocket)
        print(f"Client removed. Total clients: {len(connected_clients)}")

async def main():
    """Start the WebSocket server."""
    server = await websockets.serve(
        handle_connection,
        "localhost",
        8000,
        ping_interval=None  # Disable ping to keep connection alive
    )
    print("Test WebSocket server started on ws://localhost:8000")
    await server.wait_closed()

if __name__ == "__main__":
    asyncio.run(main()) 
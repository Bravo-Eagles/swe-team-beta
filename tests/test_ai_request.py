import json
import os

from src.ai_request import AIRequest
from src.database import get_connection 

# Global Variables
readFromDatabase: bool = False
charInput: str = ''
aiProvider: str = 'OpenAI'
aiUrl: str = 'https://rocky.cs.kent.edu/v1'
aiKey: str = ''

# Check if user wants to read AI settings from the database
while True:
    charInput = input("Would you like to read AI settings from the database? Y/N: ")
    if charInput.lower() == 'y':
        readFromDatabase = True
        break
    elif charInput.lower() == 'n':
        break

# Assign aiProvider, aiUrl, aiKey
if readFromDatabase:
    conn = get_connection()
    aiProvider = conn.execute(
        """
        SELECT value FROM global_settings
        WHERE key = 'ai_provider'
        """
    ).fetchone()["value"]
    aiUrl = conn.execute(
        """
        SELECT value FROM global_settings
        WHERE key = 'ai_endpoint'
        """
    ).fetchone()["value"]
    aiKey = conn.execute(
        """
        SELECT value FROM global_settings
        WHERE key = 'ai_key'
        """
    ).fetchone()["value"]
else:
    while True:
        aiProvider = input("Ollama or OpenAI: ")
        if aiProvider.lower() == "ollama":
            aiProvider = "Ollama"
            break
        elif aiProvider.lower() == "openai":
            break
    aiUrl = input("AI Endpoint/Url: ")
    aiKey = input("AI API key: ")

if not aiUrl:
    print("Assuming default Url: https://rocky.cs.kent.edu/v1")
    AI = AIRequest(key=aiKey, debug=True, error=True, api_type=aiProvider)
else:
    AI = AIRequest(key=aiKey, url=aiUrl, debug=True, error=True, api_type=aiProvider)

response = AI.send("This is a test")
print(response, response.content)

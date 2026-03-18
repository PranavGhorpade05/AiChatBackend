import google.generativeai as genai
from app.config import GOOGLE_GEMINI_API_KEY
from typing import List, Dict
import time
import logging

logger = logging.getLogger(__name__)

genai.configure(api_key=GOOGLE_GEMINI_API_KEY)

class GeminiService:
    def __init__(self):
        self.model = genai.GenerativeModel('gemini-2.5-flash')
        self.max_retries = 3
        self.retry_delay = 1  # Start with 1 second

    def generate_response(self, prompt: str, history: List[Dict] = None) -> str:
        """
        Generate a response from Gemini API with chat history context
        Includes automatic retry logic for rate limiting
        """
        for attempt in range(self.max_retries):
            try:
                # Prepare conversation history for context
                messages = []
                
                if history:
                    for msg in history:
                        role = "user" if msg.get("role") == "user" else "model"
                        messages.append({
                            "role": role,
                            "parts": [{"text": msg.get("content", "")}]
                        })
                
                # Create chat session with history
                chat = self.model.start_chat(history=messages)
                
                # Send the new message and get response
                response = chat.send_message(prompt)
                
                logger.info(f"Successfully generated response on attempt {attempt + 1}")
                return response.text
                
            except Exception as e:
                error_str = str(e).lower()
                
                # Check if it's a rate limiting error
                is_rate_limit = any(keyword in error_str for keyword in [
                    'rate',
                    'quota',
                    'too many requests',
                    '429',
                    'resource exhausted'
                ])
                
                if is_rate_limit and attempt < self.max_retries - 1:
                    # Exponential backoff: 1s, 2s, 4s, etc.
                    wait_time = self.retry_delay * (2 ** attempt)
                    logger.warning(
                        f"Rate limited on attempt {attempt + 1}. "
                        f"Waiting {wait_time}s before retry..."
                    )
                    time.sleep(wait_time)
                    continue
                
                # Non-recoverable error or max retries reached
                error_msg = f"Error generating response from Gemini: {str(e)}"
                logger.error(f"{error_msg} (Attempt {attempt + 1}/{self.max_retries})")
                
                if is_rate_limit:
                    return (
                        "⏳ API Rate Limit Exceeded: Too many requests. "
                        "Please wait a moment and try again."
                    )
                else:
                    return f"Error: {str(e)}"
        
        return "Error: Failed to get response after multiple retries"

gemini_service = GeminiService()
